"""Dashboard statistics and aggregation routes."""
from __future__ import annotations

from fastapi import APIRouter

from app.database import Document, ExtractedField, get_session, db_run

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

_FIELD_LABELS = {
    "type_avis": "Type d'avis",
    "nom": "Nom",
    "prenom": "Prénom",
    "nir": "NIR",
    "employeur": "Employeur",
    "date_prescription": "Date prescription",
    "date_debut": "Date début",
    "date_fin": "Date fin",
    "sorties": "Sorties",
    "sorties_sans_restriction_a_partir": "Sorties sans restriction",
    "temps_partiel_therapeutique": "Temps partiel thérap.",
    "accident_tiers": "Accident tiers",
    "medecin": "Médecin",
    "medecin_rpps": "N° RPPS",
    "signature_medecin": "Signature médecin",
    "mode_saisie": "Mode de saisie",
}


def speed_stats(session) -> tuple[float | None, float | None]:
    """Average seconds per document, and pages/min over the time the workers were busy
    (batches more than 5 min apart are counted separately so idle gaps do not dilute the rate)."""
    timed = session.query(Document).filter(
        Document.status == "done",
        Document.processing_started_at.isnot(None),
        Document.processed_at.isnot(None),
    ).all()
    if not timed:
        return None, None
    durs = [max((d.processed_at - d.processing_started_at).total_seconds(), 0) for d in timed]
    avg = round(sum(durs) / len(durs), 1)
    spans = sorted((d.processing_started_at, d.processed_at) for d in timed)
    busy = 0.0
    cur_start, cur_end = spans[0]
    for st, en in spans[1:]:
        if (st - cur_end).total_seconds() > 300:
            busy += (cur_end - cur_start).total_seconds()
            cur_start, cur_end = st, en
        else:
            cur_end = max(cur_end, en)
    busy += (cur_end - cur_start).total_seconds()
    return avg, (round(len(timed) / (busy / 60), 1) if busy > 0 else None)


@router.get("/stats")
async def get_stats():
    """Overall dashboard statistics."""
    def _compute():
        with get_session() as session:
            processed = session.query(Document).filter(
                Document.status.in_(["done", "error"])
            ).count()
            total_all = session.query(Document).filter(Document.status != "en_boite").count()
            valide = session.query(Document).filter(
                Document.doc_status == "valide"
            ).count()
            a_verifier = session.query(Document).filter(
                Document.doc_status == "a_verifier"
            ).count()
            bloquant = session.query(Document).filter(
                Document.doc_status == "bloquant"
            ).count()
            imprime = session.query(Document).filter(
                Document.mode_saisie == "imprime",
                Document.status == "done",
            ).count()
            manuscrit = session.query(Document).filter(
                Document.mode_saisie == "manuscrit",
                Document.status == "done",
            ).count()
            imprime_valide = session.query(Document).filter(
                Document.mode_saisie == "imprime",
                Document.doc_status == "valide",
            ).count()
            manuscrit_valide = session.query(Document).filter(
                Document.mode_saisie == "manuscrit",
                Document.doc_status == "valide",
            ).count()

            # Average confidence per field (across all done docs)
            field_conf: dict[str, list[float]] = {}
            rows = session.query(ExtractedField).join(
                Document,
                Document.id == ExtractedField.document_id,
            ).filter(Document.status == "done").all()
            for row in rows:
                if row.confidence is not None and row.field_name:
                    field_conf.setdefault(row.field_name, []).append(row.confidence)

            avg_by_field = {
                k: round(sum(v) / len(v), 3)
                for k, v in field_conf.items()
                if v
            }

            avg_read_seconds, pages_per_min = speed_stats(session)

            return {
                "avg_read_seconds": avg_read_seconds,
                "pages_per_min": pages_per_min,
                "total": total_all,
                "processed": processed,
                "valide": valide,
                "a_verifier": a_verifier,
                "bloquant": bloquant,
                "imprime": imprime,
                "manuscrit": manuscrit,
                "imprime_valide": imprime_valide,
                "manuscrit_valide": manuscrit_valide,
                "pct_valide": round(100 * valide / processed, 1) if processed > 0 else 0,
                "pct_a_verifier": round(100 * a_verifier / processed, 1) if processed > 0 else 0,
                "pct_bloquant": round(100 * bloquant / processed, 1) if processed > 0 else 0,
                "avg_confidence_by_field": avg_by_field,
                "field_labels": _FIELD_LABELS,
            }

    return await db_run(_compute)
