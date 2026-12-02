"""Document upload, listing and status routes."""
from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from app.database import Document, ExtractedField, Action, get_session, db_run, UPLOAD_DIR
from app import worker
from app.controls import THRESHOLD_FIELDS, validate_nir_key, _try_single_digit_fix, _format_nir

router = APIRouter(prefix="/api/documents", tags=["documents"])

# Allowed MIME types and their canonical form
_EXT_TO_MIME: dict[str, str] = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
_ALLOWED_MIME = set(_EXT_TO_MIME.values())


@router.post("/upload")
async def upload_documents(files: list[UploadFile] = File(...)):
    """Accept one or more files and enqueue them for processing.

    Returns the list of created document IDs and any ignored files.
    """
    os.makedirs(UPLOAD_DIR, exist_ok=True)

    accepted: list[dict] = []
    ignored: list[str] = []

    for file in files:
        # Resolve MIME from extension (more reliable than Content-Type header)
        ext = Path(file.filename or "").suffix.lower()
        mime = _EXT_TO_MIME.get(ext) or (file.content_type or "")

        if mime not in _ALLOWED_MIME:
            ignored.append(file.filename or "unknown")
            continue

        # Read content and persist to disk
        content = await file.read()
        doc_id = str(uuid.uuid4())
        safe_name = f"{doc_id}_{Path(file.filename or 'file').name}"
        file_path = os.path.join(UPLOAD_DIR, safe_name)

        with open(file_path, "wb") as fh:
            fh.write(content)

        # Create DB record
        fn = file.filename
        fs = len(content)

        def _create(did=doc_id, fname=fn, fpath=file_path, fmime=mime, fsize=fs):
            with get_session() as session:
                doc = Document(
                    id=did,
                    filename=fname,
                    file_path=fpath,
                    file_size=fsize,
                    mime_type=fmime,
                    status="pending",
                    current_step="En attente",
                    uploaded_at=datetime.utcnow(),
                    source="manuel",
                    source_detail="Dépôt manuel",
                    received_at=datetime.utcnow(),
                )
                session.add(doc)
                action = Action(
                    document_id=did,
                    action_type="upload",
                    details=f"Fichier déposé : {fname}",
                    timestamp=datetime.utcnow(),
                )
                session.add(action)
                session.commit()

        await db_run(_create)
        await worker.enqueue(doc_id)

        accepted.append({
            "id": doc_id,
            "filename": file.filename,
            "status": "pending",
        })

    return {"documents": accepted, "ignored": ignored}


@router.get("")
async def list_documents():
    """Return all documents with their status and key extracted fields."""
    def _list():
        with get_session() as session:
            docs = (
                session.query(Document)
                .filter(Document.status != "en_boite")
                .order_by(Document.uploaded_at.desc())
                .all()
            )
            result = []
            for doc in docs:
                fields = (
                    session.query(ExtractedField)
                    .filter_by(document_id=doc.id)
                    .all()
                )
                fm = {f.field_name: f for f in fields}

                def fv(name: str) -> Optional[str]:
                    f = fm.get(name)
                    return f.value if f else None

                def fc(name: str) -> Optional[float]:
                    f = fm.get(name)
                    return f.confidence if f else None

                nom = fv("nom")
                prenom = fv("prenom")
                nir_raw = fv("nir")
                # RGPD safety: never expose a non-15-digit NIR value
                # (could be a partial read — treat it as illegible)
                if nir_raw is not None:
                    nir_clean = nir_raw.replace(" ", "").replace("-", "")
                    nir = nir_raw if len(nir_clean) == 15 else None
                else:
                    nir = None

                # Field with lowest confidence
                worst = None
                worst_conf = 1.0
                for name, field in fm.items():
                    if field.confidence is not None and field.value is not None:
                        if field.confidence < worst_conf:
                            worst_conf = field.confidence
                            worst = name

                req_confs = [
                    fm[n].confidence for n in THRESHOLD_FIELDS
                    if n in fm and fm[n].confidence is not None
                ]
                result.append({
                    "read_confidence": round(min(req_confs), 3) if req_confs else None,
                    "id": doc.id,
                    "filename": doc.filename,
                    "file_size": doc.file_size,
                    "status": doc.status,
                    "current_step": doc.current_step,
                    "error_message": doc.error_message,
                    "doc_status": doc.doc_status,
                    "doc_status_reason": doc.doc_status_reason,
                    "min_confidence": doc.min_confidence,
                    "mode_saisie": doc.mode_saisie,
                    "uploaded_at": doc.uploaded_at.isoformat() if doc.uploaded_at else None,
                    "processed_at": doc.processed_at.isoformat() if doc.processed_at else None,
                    "source": doc.source or "manuel",
                    "source_detail": doc.source_detail,
                    "received_at": (doc.received_at.isoformat() + "Z") if doc.received_at else None,
                    "salarie": f"{prenom or ''} {nom or ''}".strip() or None,
                    "nir": nir,
                    "date_debut": fv("date_debut"),
                    "date_fin": fv("date_fin"),
                    "type_avis": fv("type_avis"),
                    "medecin": fv("medecin"),
                    "worst_field": worst,
                    "worst_confidence": round(worst_conf, 2) if worst else None,
                })
            return result

    docs = await db_run(_list)
    return {"documents": docs, "total": len(docs)}


class RejectIn(BaseModel):
    ids: list[str]
    reason: str


REJECT_REASONS = {"illisible", "incomplet", "pas un arrêt", "demander l'original"}


@router.post("/reject")
async def reject_documents(body: RejectIn):
    """Reject documents from the queue with one of the known reasons (audit-trailed)."""
    reason = body.reason.strip().lower()
    if reason not in REJECT_REASONS:
        raise HTTPException(status_code=422, detail="Motif de rejet inconnu")
    if not body.ids:
        raise HTTPException(status_code=422, detail="Aucun arrêt sélectionné")

    def _reject():
        n = 0
        now = datetime.utcnow()
        with get_session() as session:
            for doc in session.query(Document).filter(
                Document.id.in_(body.ids), Document.status == "done"
            ).all():
                doc.doc_status = "rejete"
                doc.doc_status_reason = f"Rejeté : {reason}"
                session.add(Action(
                    document_id=doc.id, action_type="reject", timestamp=now,
                    details=f"Arrêt rejeté — motif : {reason}",
                ))
                n += 1
            session.commit()
        return n

    return {"rejected": await db_run(_reject)}


@router.get("/queue/status")
async def get_queue_status():
    """Queue-level stats: pending, processing, done, error counts + queue depth."""
    def _stats():
        with get_session() as session:
            total = session.query(Document).filter(Document.status != "en_boite").count()
            pending = session.query(Document).filter(Document.status == "pending").count()
            processing = session.query(Document).filter(Document.status == "processing").count()
            done = session.query(Document).filter(Document.status == "done").count()
            error = session.query(Document).filter(Document.status == "error").count()
            return {
                "total": total,
                "pending": pending,
                "processing": processing,
                "done": done,
                "error": error,
                "queue_size": worker.queue_size(),
            }

    return await db_run(_stats)


@router.post("/{doc_id}/nir-reveal")
async def log_nir_reveal(doc_id: str):
    """Audit trail: a user clicked to reveal the full NIR."""
    def _log():
        with get_session() as session:
            action = Action(
                document_id=doc_id,
                action_type="nir_reveal",
                details="NIR affiché en clair par l'utilisateur",
                timestamp=datetime.utcnow(),
            )
            session.add(action)
            session.commit()

    await db_run(_log)
    return {"ok": True}


@router.get("/{doc_id}/status")
async def get_document_status(doc_id: str):
    """Detailed status for a single document."""
    def _get():
        with get_session() as session:
            doc = session.query(Document).filter_by(id=doc_id).first()
            if not doc:
                return None
            return {
                "id": doc.id,
                "filename": doc.filename,
                "status": doc.status,
                "current_step": doc.current_step,
                "error_message": doc.error_message,
                "doc_status": doc.doc_status,
                "doc_status_reason": doc.doc_status_reason,
                "uploaded_at": doc.uploaded_at.isoformat() if doc.uploaded_at else None,
                "processed_at": doc.processed_at.isoformat() if doc.processed_at else None,
            }

    result = await db_run(_get)
    if not result:
        raise HTTPException(status_code=404, detail="Document non trouvé")
    return result


# ── Review screen helpers ───────────────────────────────────────────────────

REVIEWER = "Gestionnaire paie"

_FIELD_LABELS_FR = {
    "type_avis": "Nature", "nom": "Nom", "prenom": "Prénom", "nir": "N° de sécurité sociale",
    "employeur": "Employeur", "date_prescription": "Date de prescription",
    "date_debut": "Date de début", "date_fin": "Date de fin", "sorties": "Sorties",
    "sorties_sans_restriction_a_partir": "Sorties sans restriction à partir du",
    "temps_partiel_therapeutique": "Temps partiel thérapeutique",
    "accident_tiers": "Accident causé par un tiers", "medecin": "Médecin",
    "medecin_rpps": "N° RPPS", "signature_medecin": "Signature du médecin",
}
_ENUMS = {
    "type_avis": {"initial", "prolongation"},
    "sorties": {"autorisees", "non_autorisees"},
    "temps_partiel_therapeutique": {"oui", "non"},
    "accident_tiers": {"oui", "non"},
    "signature_medecin": {"oui", "non"},
}
# The 14 fields a payroll manager must tick one by one before validating the cerfa.
CHECK_FIELDS = [
    "nom", "prenom", "nir", "type_avis", "date_prescription", "date_debut", "date_fin", "sorties",
    "sorties_sans_restriction_a_partir", "temps_partiel_therapeutique", "accident_tiers",
    "medecin", "medecin_rpps", "signature_medecin",
]
_DATE_FIELDS = {"date_prescription", "date_debut", "date_fin", "sorties_sans_restriction_a_partir"}


def mask_nir_text(text: str) -> str:
    """Never let a NIR (full or partial) appear in clear in a message."""
    text = re.sub(
        r"(?<!\d)(\d) ?(\d{2}) ?(\d{2}) ?\d{2} ?\d{3} ?\d{3} ?(\d{2})(?!\d)",
        lambda m: f"{m[1]} {m[2]} {m[3]} •• ••• ••• {m[4]}",
        text,
    )
    return re.sub(r"(?<!\d)\d(?:[ ]?\d){8,}(?!\d)", "••••••••••", text)


def _map_reasons(reason: str | None) -> tuple[dict[str, list[str]], list[str]]:
    """Split the status reason into per-field messages and document-level ones."""
    by_field: dict[str, list[str]] = {}
    doc_level: list[str] = []
    rev = {v: k for k, v in _FIELD_LABELS_FR.items()}
    rev.update({"NIR": "nir", "Type d'avis": "type_avis", "Médecin": "medecin"})
    for frag in [f.strip() for f in (reason or "").split("|") if f.strip()]:
        text = mask_nir_text(frag)
        fld: str | None = None
        m = re.match(r"^Champ obligatoire (?:absent|illisible) : (.+)$", frag)
        if m:
            fld = rev.get(m.group(1).strip())
        elif re.search(r"\bNIR\b|^Clé NIR", frag):
            fld = "nir"
        elif frag.startswith("Date de fin antérieure") or frag.startswith("Durée inhabituelle"):
            fld = "date_fin"
        elif frag.startswith("Date de début antérieure"):
            fld = "date_debut"
        elif frag.startswith("Sorties sans restriction"):
            fld = "sorties_sans_restriction_a_partir"
        elif frag.startswith("Signature du médecin"):
            fld = "signature_medecin"
        if fld:
            by_field.setdefault(fld, []).append(text)
        elif not frag.startswith("Confiance insuffisante"):
            doc_level.append(text)
    return by_field, doc_level


def _eff(r: ExtractedField) -> str | None:
    return r.corrected_value if r.is_corrected else r.value


def _paie_block(session, doc: Document, eff: dict[str, str | None]) -> dict:
    """The « Pour la paie » box: initial stoppage, continuity, 48 h rule."""
    from app import demo
    from app.controls import _doc_short_id

    nir = (eff.get("nir") or "").replace(" ", "")
    type_avis = eff.get("type_avis")
    debut = eff.get("date_debut")
    initial = None
    continuity = None
    if nir:
        others = session.query(Document).filter(
            Document.id != doc.id, Document.status == "done", Document.doc_status != "rejete"
        ).all()
        rows = []
        for o in others:
            f = {r.field_name: _eff(r) for r in session.query(ExtractedField).filter_by(document_id=o.id).all()}
            if (f.get("nir") or "").replace(" ", "") == nir:
                rows.append((o, f))
        inits = [(o, f) for o, f in rows if f.get("type_avis") == "initial" and f.get("date_debut")]
        if type_avis == "prolongation":
            if inits:
                o, f = sorted(inits, key=lambda x: x[1]["date_debut"])[-1]
                initial = {"ref": _doc_short_id(o.filename), "debut": f.get("date_debut"), "fin": f.get("date_fin")}
            ends = [f["date_fin"] for _, f in rows if f.get("date_fin")]
            if ends and debut:
                from datetime import date, timedelta
                try:
                    last = date.fromisoformat(max(ends))
                    continuity = "ok" if last + timedelta(days=1) == date.fromisoformat(debut) else "rupture"
                except ValueError:
                    continuity = None

    envoi = None
    presc = eff.get("date_prescription")
    if presc and doc.received_at:
        from datetime import date
        try:
            recv_local = (doc.received_at + demo.paris_offset(doc.received_at)).date()
            delta = (recv_local - date.fromisoformat(presc)).days
            envoi = {"ok": delta <= 2, "received": recv_local.isoformat(), "delay_days": delta}
        except ValueError:
            envoi = None
    return {"initial": initial, "continuity": continuity, "envoi_48h": envoi,
            "is_initial": type_avis == "initial"}


def _build_detail(session, doc_id: str) -> dict | None:
    from app import settings_store
    from app.controls import REQUIRED_FIELDS

    doc = session.query(Document).filter_by(id=doc_id).first()
    if not doc or doc.status == "en_boite":
        return None
    rows = session.query(ExtractedField).filter_by(document_id=doc_id).all()
    actions = (
        session.query(Action).filter_by(document_id=doc_id)
        .order_by(Action.timestamp.desc(), Action.id.desc()).limit(80).all()
    )
    threshold = settings_store.get_threshold()
    eff = {r.field_name: _eff(r) for r in rows}
    by_field, doc_level = _map_reasons(doc.doc_status_reason)
    blocking = doc.doc_status == "bloquant"

    nir_raw = (eff.get("nir") or "").replace(" ", "").replace("-", "")
    nir_safe = nir_raw if len(nir_raw) == 15 and nir_raw.isdigit() else None
    # A NIR is usable only if complete AND its control key is valid.
    nir_valid = bool(nir_safe and validate_nir_key(nir_safe))
    # Only hard rule left: a NIR that is absent or incomplete (< 15 digits) blocks the validation and is never prefilled.
    nir_complete = nir_safe is not None
    nir_row = next((r for r in rows if r.field_name == "nir"), None)
    nir_confirmed = bool(nir_row and nir_row.verified_at is not None)
    # Complete NIR with an invalid key: the model's single-digit fix (if there is exactly one) is offered in clear.
    nir_proposal = None
    if nir_complete and not nir_valid:
        fixes = _try_single_digit_fix(nir_safe)
        if len(fixes) == 1:
            pos1, orig_d, new_d, fixed = fixes[0]
            nir_proposal = {"value": fixed, "formatted": _format_nir(fixed), "position": pos1, "read": orig_d, "proposed": new_d}
    nir_to_regularize = bool(nir_complete and not nir_valid and nir_confirmed)
    # A document blocked ONLY by its NIR key stops blocking once the manager confirmed the NIR as written.
    nir_only_block = blocking and set(by_field) == {"nir"} and not doc_level
    blocking_eff = blocking and not (nir_only_block and nir_confirmed and nir_complete)

    # Document-level controls point at the fields they compare.
    doc_flag_fields: set[str] = set()
    for msg in doc_level:
        if msg.startswith("Doublon"):
            doc_flag_fields |= {"nir", "date_debut", "date_fin"}
        elif "Rupture de continuité" in msg:
            doc_flag_fields.add("date_debut")

    fields = []
    for r in rows:
        if r.field_name == "mode_saisie":
            continue
        value = _eff(r)
        # Ticking the box of a flagged field is the human confirmation of that field.
        done_by_user = bool(r.confirmed or r.is_corrected or r.verified_at is not None)
        reasons = by_field.get(r.field_name, [])
        reasons_raw = list(reasons)
        empty = value is None or str(value).strip() == ""
        low = (
            r.field_name in THRESHOLD_FIELDS and not empty and not done_by_user
            and r.confidence is not None and r.confidence < threshold
        )
        missing = r.field_name in REQUIRED_FIELDS and empty and not r.is_corrected
        failed = bool(reasons) and blocking
        warn = bool(reasons) and not blocking
        is_nir = r.field_name == "nir"
        # Security: a NIR that is absent or whose key is invalid can never be
        # confirmed with a click: only a typed, complete NIR with a valid key.
        nir_unusable = is_nir and not nir_complete
        needs_confirm = ((not done_by_user) and (low or missing or warn)) or (nir_unusable and not r.is_corrected)
        # Low-certainty field: below the confidence threshold, or flagged by a control.
        # Judged on what the model READ (not on the human correction): a field the manager fixed keeps
        # its box (auto-ticked) if it was flagged, and a field that was not flagged never becomes so.
        orig_empty = r.value is None or str(r.value).strip() == ""
        needs_check = r.field_name in CHECK_FIELDS and (
            bool(reasons_raw)
            or (r.field_name in REQUIRED_FIELDS and orig_empty)
            or (is_nir and (nir_unusable or bool(r.is_corrected) or not nir_valid))
            or r.field_name in doc_flag_fields
            or (not orig_empty and r.confidence is not None and r.confidence < threshold)
        )
        if nir_unusable and not reasons:
            reasons = ["Clé de sécurité sociale invalide ou NIR absent : à saisir"]
        if missing and not reasons:
            reasons = ["Valeur non lue : à saisir"]
        if low and not reasons:
            reasons = [f"Confiance {round((r.confidence or 0) * 100)} %, sous le seuil de {round(threshold * 100)} %"]
        fields.append({
            "name": r.field_name,
            "label": _FIELD_LABELS_FR.get(r.field_name, r.field_name),
            "value": None if is_nir else value,        # NIR never leaves in this list
            "raw": None if is_nir else r.raw_value,
            "confidence": r.confidence,
            "confirmed": bool(r.confirmed),
            "corrected": bool(r.is_corrected),
            "verified": r.verified_at is not None,
            "verified_at": (r.verified_at.isoformat() + "Z") if r.verified_at else None,
            "verified_by": r.verified_by if r.verified_at else None,
            "bbox": json.loads(r.bbox) if r.bbox else None,
            "needs_confirm": needs_confirm,
            "needs_check": needs_check,
            "failed": failed,
            "reason": " · ".join(reasons) if (needs_confirm or failed) else None,
            "empty": empty,
            # No « Confirmer » button when there is nothing to confirm or, for the NIR, no valid key.
            "confirmable": (not empty) and (not is_nir or nir_complete),
        })

    to_confirm = sum(1 for f in fields if f["needs_confirm"])
    by_name = {f["name"]: f for f in fields}
    # N = low-certainty fields of this arrêt; only those carry a box and must be ticked.
    verified_total = sum(1 for n in CHECK_FIELDS if by_name.get(n, {}).get("needs_check"))
    verified_count = sum(1 for n in CHECK_FIELDS if by_name.get(n, {}).get("needs_check") and by_name[n]["verified"])
    read_seconds = None
    if doc.processing_started_at and doc.processed_at:
        read_seconds = max(round((doc.processed_at - doc.processing_started_at).total_seconds()), 0)

    return {
        "id": doc.id,
        "filename": doc.filename,
        "mime_type": doc.mime_type,
        "status": doc.status,
        "doc_status": doc.doc_status,
        "doc_status_reason": mask_nir_text(doc.doc_status_reason or ""),
        "doc_reasons": doc_level,
        "mode_saisie": doc.mode_saisie,
        "salarie": f"{eff.get('prenom') or ''} {eff.get('nom') or ''}".strip() or None,
        "type_avis": eff.get("type_avis"),
        "nir": nir_safe,
        "nir_valid": nir_valid,
        "nir_complete": nir_complete,
        "nir_proposal": nir_proposal,
        "nir_to_regularize": nir_to_regularize,
        "blocked_by_control": blocking_eff,
        "has_scan": bool(doc.file_path and os.path.exists(doc.file_path)),
        "received_at": (doc.received_at.isoformat() + "Z") if doc.received_at else None,
        "validated_at": (doc.validated_at.isoformat() + "Z") if doc.validated_at else None,
        "rejected": doc.doc_status == "rejete",
        "read_seconds": read_seconds,
        "threshold": threshold,
        "zones_enabled": settings_store.get_zones_enabled() and any(f["bbox"] for f in fields),
        "fields": fields,
        "to_confirm": to_confirm,
        "verified_count": verified_count,
        "verified_total": verified_total,
        "can_validate": (
            to_confirm == 0 and not blocking_eff and nir_complete and verified_count == verified_total
            and doc.doc_status != "rejete" and doc.validated_at is None
        ),
        "paie": _paie_block(session, doc, eff),
        "actions": [
            {
                "action_type": a.action_type,
                "user": a.user,
                "details": mask_nir_text(a.details or ""),
                "timestamp": (a.timestamp.isoformat() + "Z") if a.timestamp else None,
            }
            for a in actions
        ],
    }


@router.get("/{doc_id}/detail")
async def get_document_detail(doc_id: str):
    """Everything the review screen needs for one document."""
    def _get():
        with get_session() as session:
            detail = _build_detail(session, doc_id)
            # The proposal is shown in clear: trace it once per document in the history.
            if detail and detail["nir_proposal"] and not session.query(Action).filter_by(
                document_id=doc_id, action_type="nir_proposal_shown"
            ).first():
                session.add(Action(
                    document_id=doc_id, user=REVIEWER, action_type="nir_proposal_shown", timestamp=datetime.utcnow(),
                    details="Proposition de NIR corrigé affichée en clair",
                ))
                session.commit()
                detail = _build_detail(session, doc_id)
            return detail

    result = await db_run(_get)
    if not result:
        raise HTTPException(status_code=404, detail="Document non trouvé")
    return result


class FieldValueIn(BaseModel):
    value: str
    verify: bool | None = None   # None: a correction ticks the box (except a NIR whose key is invalid)


def _load_field(session, doc_id: str, name: str):
    doc = session.query(Document).filter_by(id=doc_id).first()
    if not doc or doc.status != "done":
        raise HTTPException(status_code=404, detail="Document non trouvé")
    if doc.validated_at is not None or doc.doc_status == "rejete":
        raise HTTPException(status_code=409, detail="Cet arrêt est déjà traité. Annulez d'abord pour le modifier.")
    row = session.query(ExtractedField).filter_by(document_id=doc_id, field_name=name).first()
    if not row:
        raise HTTPException(status_code=404, detail="Champ introuvable")
    return doc, row


@router.patch("/{doc_id}/fields/{name}")
async def correct_field(doc_id: str, name: str, body: FieldValueIn):
    """Correct a value. A correction counts as a confirmation and is traced."""
    from app import settings_store

    value = body.value.strip()
    if name in _ENUMS and value not in _ENUMS[name]:
        raise HTTPException(status_code=422, detail="Valeur non reconnue")
    if name in _DATE_FIELDS and value and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise HTTPException(status_code=422, detail="Date attendue au format JJ/MM/AAAA")
    if name in _DATE_FIELDS and value:
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=422, detail="Cette date n'existe pas")
    if name == "nir":
        value = re.sub(r"[\s-]", "", value)
        if not re.fullmatch(r"\d{15}", value):
            raise HTTPException(status_code=422, detail="Le NIR doit comporter 15 chiffres")
        # A complete NIR is accepted even if its key is invalid: the manager must then confirm it explicitly.
    if len(value) > 200:
        raise HTTPException(status_code=422, detail="Valeur trop longue")

    def _apply():
        with get_session() as session:
            doc, row = _load_field(session, doc_id, name)
            old = _eff(row)
            row.corrected_value = value or None
            row.is_corrected = True
            row.confirmed = True
            key_ok = name != "nir" or validate_nir_key(value)
            do_verify = body.verify if body.verify is not None else key_ok
            row.verified_at = datetime.utcnow() if do_verify else None   # correcting a value counts as checking it
            row.verified_by = REVIEWER if do_verify else None
            label = _FIELD_LABELS_FR.get(name, name)
            old_s = mask_nir_text(old or "—") if name != "nir" else "••••••••••"
            new_s = mask_nir_text(value or "—") if name != "nir" else "••••••••••"
            session.add(Action(
                document_id=doc_id, user=REVIEWER, action_type="correct", field_name=name,
                old_value=old_s, new_value=new_s, timestamp=datetime.utcnow(),
                details=f"{REVIEWER} a corrigé {label} : {old_s} → {new_s}",
            ))
            if do_verify:
                session.add(Action(
                    document_id=doc_id, user=REVIEWER, action_type="verify", field_name=name,
                    timestamp=datetime.utcnow(), details=f"{REVIEWER} a vérifié {label} (valeur corrigée)",
                ))
            session.commit()
        settings_store.recompute_all(settings_store.get_threshold())
        with get_session() as session:
            return _build_detail(session, doc_id)

    return await db_run(_apply)


@router.post("/{doc_id}/fields/{name}/confirm")
async def confirm_field(doc_id: str, name: str):
    from app import settings_store

    def _apply():
        with get_session() as session:
            doc, row = _load_field(session, doc_id, name)
            if _eff(row) is None or str(_eff(row)).strip() == "":
                raise HTTPException(status_code=422, detail="Ce champ est vide : saisissez une valeur")
            if name == "nir" and not validate_nir_key(str(_eff(row))):
                raise HTTPException(
                    status_code=422,
                    detail="Un NIR dont la clé est invalide ne se confirme pas : saisissez les 15 chiffres lus sur le scan",
                )
            row.confirmed = True
            label = _FIELD_LABELS_FR.get(name, name)
            session.add(Action(
                document_id=doc_id, user=REVIEWER, action_type="confirm", field_name=name,
                timestamp=datetime.utcnow(), details=f"{REVIEWER} a confirmé {label}",
            ))
            session.commit()
        settings_store.recompute_all(settings_store.get_threshold())
        with get_session() as session:
            return _build_detail(session, doc_id)

    return await db_run(_apply)


class VerifyIn(BaseModel):
    verified: bool


@router.put("/{doc_id}/fields/{name}/verify")
async def verify_field(doc_id: str, name: str, body: VerifyIn):
    """Tick / untick the « vérifié » box of one field (who, when, which field are traced)."""
    if name not in CHECK_FIELDS:
        raise HTTPException(status_code=422, detail="Ce champ ne se coche pas")

    def _apply():
        with get_session() as session:
            doc, row = _load_field(session, doc_id, name)
            label = _FIELD_LABELS_FR.get(name, name)
            now = datetime.utcnow()
            if body.verified:
                if row.verified_at is not None:
                    return _build_detail(session, doc_id)
                nir_digits = re.sub(r"\D", "", str(_eff(row) or ""))
                if name == "nir" and len(nir_digits) != 15:
                    raise HTTPException(
                        status_code=422,
                        detail="NIR absent ou incomplet : saisissez les 15 chiffres lus sur le scan",
                    )
                row.verified_at, row.verified_by = now, REVIEWER
                if name == "nir" and not validate_nir_key(nir_digits):
                    details, kind = "NIR à clé invalide confirmé par GP", "verify"
                else:
                    details, kind = f"{REVIEWER} a vérifié {label}", "verify"
            else:
                if row.verified_at is None:
                    return _build_detail(session, doc_id)
                row.verified_at, row.verified_by = None, None
                details, kind = f"{REVIEWER} a décoché {label}", "unverify"
            session.add(Action(
                document_id=doc_id, user=REVIEWER, action_type=kind, field_name=name,
                timestamp=now, details=details,
            ))
            session.commit()
            return _build_detail(session, doc_id)

    return await db_run(_apply)


@router.post("/{doc_id}/validate")
async def validate_document(doc_id: str):
    """Validate for the payroll export. Refused while a field is unconfirmed or a blocking control fails."""
    def _apply():
        with get_session() as session:
            detail = _build_detail(session, doc_id)
            if not detail:
                raise HTTPException(status_code=404, detail="Document non trouvé")
            missing = detail["verified_total"] - detail["verified_count"]
            if missing > 0:
                raise HTTPException(
                    status_code=422,
                    detail=f"{missing} champ{'s restent' if missing > 1 else ' reste'} à vérifier : cochez chaque champ à faible certitude avant de valider",
                )
            if not detail["can_validate"]:
                raise HTTPException(
                    status_code=409,
                    detail="Validation impossible : un champ reste à confirmer ou un contrôle bloquant échoue",
                )
            doc = session.query(Document).filter_by(id=doc_id).first()
            doc.validated_at = datetime.utcnow()
            doc.doc_status = "valide"
            session.add(Action(
                document_id=doc_id, user=REVIEWER, action_type="validate", timestamp=datetime.utcnow(),
                details=(
                    f"{REVIEWER} a validé le cerfa : {detail['verified_total']} champ(s) à faible certitude vérifié(s), ajouté à l'envoi en paie"
                    if detail["verified_total"] else
                    f"{REVIEWER} a validé le cerfa : lecture fiable, aucun champ à vérifier, ajouté à l'envoi en paie"
                ),
            ))
            session.commit()
        with get_session() as session:
            return _build_detail(session, doc_id)

    return await db_run(_apply)


@router.post("/{doc_id}/undo")
async def undo_decision(doc_id: str):
    """Cancel the last validation or rejection; statuses are recomputed."""
    from app import settings_store

    def _apply():
        with get_session() as session:
            doc = session.query(Document).filter_by(id=doc_id).first()
            if not doc:
                raise HTTPException(status_code=404, detail="Document non trouvé")
            if doc.validated_at is None and doc.doc_status != "rejete":
                raise HTTPException(status_code=409, detail="Rien à annuler")
            what = "la validation" if doc.validated_at else "le rejet"
            doc.validated_at = None
            if doc.doc_status == "rejete":
                doc.doc_status = None
            session.add(Action(
                document_id=doc_id, user=REVIEWER, action_type="undo", timestamp=datetime.utcnow(),
                details=f"{REVIEWER} a annulé {what}",
            ))
            session.commit()
        settings_store.recompute_all(settings_store.get_threshold())
        with get_session() as session:
            return _build_detail(session, doc_id)

    return await db_run(_apply)


@router.get("/{doc_id}/scan")
async def get_document_scan(doc_id: str):
    """Serve the original scan file for display in the review panel."""
    def _get_path():
        with get_session() as session:
            doc = session.query(Document).filter_by(id=doc_id).first()
            if not doc:
                return None, None
            return doc.file_path, doc.mime_type

    file_path, mime_type = await db_run(_get_path)
    if not file_path:
        raise HTTPException(status_code=404, detail="Document non trouvé")
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Fichier source introuvable")

    if mime_type == "application/pdf":
        # Browsers cannot show a PDF in <img>: serve the first page as PNG.
        def _render() -> bytes:
            import fitz
            pdf = fitz.open(file_path)
            try:
                pix = pdf[0].get_pixmap(matrix=fitz.Matrix(150 / 72, 150 / 72), colorspace=fitz.csRGB)
                return pix.tobytes("png")
            finally:
                pdf.close()

        return Response(content=await db_run(_render), media_type="image/png")

    return FileResponse(
        path=file_path,
        media_type=mime_type or "application/octet-stream",
        filename=os.path.basename(file_path),
    )
