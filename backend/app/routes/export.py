"""Payroll export: summary for the « Envoi en paie » screen + Excel / CSV files."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import date, datetime
from xml.sax.saxutils import escape

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.controls import validate_nir_key
from app.database import Action, Document, Export, ExtractedField, get_session, db_run

router = APIRouter(prefix="/api/export", tags=["export"])

MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]
HEADER = ["N° de sécurité sociale", "Salarié", "Nature", "Date de début", "Date de fin",
          "Jours d'arrêt", "Validé par"]
_FIELD_NOUN = {
    "nom": "nom", "prenom": "prénom", "nir": "n° de sécurité sociale", "type_avis": "nature",
    "date_prescription": "date de prescription", "date_debut": "date de début", "date_fin": "date de fin",
    "sorties": "sorties", "sorties_sans_restriction_a_partir": "sorties sans restriction",
    "temps_partiel_therapeutique": "temps partiel thérapeutique", "accident_tiers": "accident causé par un tiers",
    "medecin": "médecin", "medecin_rpps": "n° RPPS", "signature_medecin": "signature du médecin",
}


def _fr_date(iso: str | None) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d/%m/%Y") if iso else ""
    except ValueError:
        return ""


def _name(prenom: str | None, nom: str | None) -> str:
    n = (nom or "").strip().upper()
    p = " ".join(w.capitalize() for w in (prenom or "").split())
    return f"{n} {p}".strip()


def _collect(session, period: str | None, only_unsent: bool) -> dict:
    """All validated documents, grouped by month of their start date."""
    docs = session.query(Document).filter(Document.status == "done").all()
    rows_by_doc: dict[str, list[ExtractedField]] = {}
    for r in session.query(ExtractedField).all():
        rows_by_doc.setdefault(r.document_id, []).append(r)
    actions: dict[str, list[Action]] = {}
    for a in session.query(Action).filter(Action.action_type.in_(("correct", "confirm"))).all():
        actions.setdefault(a.document_id, []).append(a)

    validated: list[dict] = []
    not_ready = {"a_verifier": 0, "bloquant": 0}
    for d in docs:
        if d.doc_status in ("a_verifier", "bloquant"):
            not_ready[d.doc_status] += 1
            continue
        human = d.validated_at is not None
        if d.doc_status != "valide" and not human:
            continue
        f = {r.field_name: (r.corrected_value if r.is_corrected else r.value) for r in rows_by_doc.get(d.id, [])}
        debut, fin = f.get("date_debut"), f.get("date_fin")
        if not debut:
            continue
        nir = (f.get("nir") or "").replace(" ", "")
        nir_complete = len(nir) == 15 and nir.isdigit()
        # NIR written as on the scan but with an invalid key, confirmed by the manager: stays flagged.
        nir_alert = nir_complete and not validate_nir_key(nir)
        try:
            days = (date.fromisoformat(fin) - date.fromisoformat(debut)).days + 1 if fin else None
        except ValueError:
            days = None
        if human:
            kinds: dict[str, list[str]] = {}
            for a in actions.get(d.id, []):
                kinds.setdefault("corrigé" if a.action_type == "correct" else "confirmé", []).append(
                    _FIELD_NOUN.get(a.field_name or "", a.field_name or ""))
            bits = [f"{k} : {', '.join(dict.fromkeys(v))}" for k, v in kinds.items()]
            by = "GP · " + (" ; ".join(bits) if bits else "validé après revue")
        else:
            by = "Automatique"
        validated.append({
            "id": d.id, "filename": d.filename, "period": debut[:7],
            "nir": nir if len(nir) == 15 and nir.isdigit() else "",
            "salarie": _name(f.get("prenom"), f.get("nom")),
            "nature": {"initial": "Initial", "prolongation": "Prolongation"}.get(f.get("type_avis") or "", ""),
            "debut": _fr_date(debut), "fin": _fr_date(fin), "days": days,
            "alert": "NIR à régulariser" if nir_alert else None,
            "by": by, "auto": not human, "sent": d.sent_at is not None, "sort": (debut, _name(f.get("prenom"), f.get("nom"))),
        })

    counts: dict[str, int] = {}
    for v in validated:
        counts[v["period"]] = counts.get(v["period"], 0) + 1
    periods = [
        {"value": p, "label": f"{MONTHS[int(p[5:7]) - 1].capitalize()} {p[:4]}", "count": c}
        for p, c in sorted(counts.items(), reverse=True)
    ]
    chosen = period if period in counts else (periods[0]["value"] if periods else None)
    sel = [v for v in validated if v["period"] == chosen and not (only_unsent and v["sent"])]
    sel.sort(key=lambda v: v["sort"])
    return {"periods": periods, "period": chosen, "rows": sel, "not_ready": not_ready,
            "sent_in_period": sum(1 for v in validated if v["period"] == chosen and v["sent"])}


def _filename(period: str | None, ext: str) -> str:
    return f"export_paie_{period or datetime.utcnow().strftime('%Y-%m')}.{ext}"


def _mask(nir: str) -> str:
    return f"{nir[0]} {nir[1:3]} {nir[3:5]} •• ••• ••• {nir[13:]}" if len(nir) == 15 else "••••••••••"


@router.get("/summary")
async def export_summary(period: str | None = None, only_unsent: bool = False):
    def _run():
        with get_session() as session:
            c = _collect(session, period, only_unsent)
        rows = c["rows"]
        return {
            "periods": c["periods"],
            "period": c["period"],
            "ready": len(rows),
            "nir_alerts": sum(1 for r in rows if r["alert"]),
            "auto": sum(1 for r in rows if r["auto"]),
            "days": sum(r["days"] for r in rows if r["days"] and r["days"] > 0),
            "not_ready": c["not_ready"],
            "sent_in_period": c["sent_in_period"],
            "filenames": {"xlsx": _filename(c["period"], "xlsx"), "csv": _filename(c["period"], "csv")},
            "preview": [
                {"nir": _mask(r["nir"]), "salarie": r["salarie"], "nature": r["nature"], "debut": r["debut"],
                 "fin": r["fin"], "days": r["days"], "by": r["by"], "alert": r["alert"]}
                for r in rows[:7]
            ],
        }

    return await db_run(_run)


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def build_xlsx(header: list[str], rows: list[list]) -> bytes:
    """Minimal one-sheet .xlsx writer (no third-party library, air-gap friendly)."""
    def cell(ref: str, v, style: int = 0) -> str:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return f'<c r="{ref}" s="{style}"><v>{v}</v></c>'
        return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>'

    widths = [max(len(str(x)) for x in [header[i]] + [r[i] for r in rows]) + 3 for i in range(len(header))]
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{min(w, 60)}" customWidth="1"/>' for i, w in enumerate(widths))
    sheet_rows = ['<row r="1">' + "".join(cell(f"{_col(i)}1", h, 1) for i, h in enumerate(header)) + "</row>"]
    for n, r in enumerate(rows, start=2):
        sheet_rows.append(f'<row r="{n}">' + "".join(cell(f"{_col(i)}{n}", v) for i, v in enumerate(r)) + "</row>")
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<cols>{cols}</cols><sheetData>{''.join(sheet_rows)}</sheetData></worksheet>"
    )
    parts = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Arrêts" sheetId="1" r:id="rId1"/></sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            "</Relationships>"),
        "xl/styles.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
            "</styleSheet>"),
        "xl/worksheets/sheet1.xml": sheet,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in parts.items():
            z.writestr(name, content)
    return buf.getvalue()


class DownloadIn(BaseModel):
    period: str | None = None
    format: str = "xlsx"
    only_unsent: bool = False


@router.post("/download")
async def download_export(body: DownloadIn):
    """Build the file, trace it in the journal and mark the documents as sent."""
    if body.format not in ("xlsx", "csv"):
        raise HTTPException(status_code=422, detail="Format non pris en charge")

    def _run():
        with get_session() as session:
            c = _collect(session, body.period, body.only_unsent)
            rows = c["rows"]
            if not rows:
                raise HTTPException(status_code=409, detail="Aucun arrêt à envoyer pour cette période")
            filename = _filename(c["period"], body.format)
            table = [[r["nir"], r["salarie"], r["nature"], r["debut"], r["fin"],
                      r["days"] if r["days"] is not None else "", r["by"]] for r in rows]
            if body.format == "xlsx":
                payload = build_xlsx(HEADER, table)
            else:
                out = io.StringIO()
                w = csv.writer(out, delimiter=";", lineterminator="\r\n")
                w.writerow(HEADER)
                w.writerows(table)
                payload = ("\ufeff" + out.getvalue()).encode("utf-8")
            now = datetime.utcnow()
            ids = [r["id"] for r in rows]
            session.add(Export(created_at=now, document_ids=json.dumps(ids), filename=filename, document_count=len(ids)))
            for doc in session.query(Document).filter(Document.id.in_(ids)).all():
                doc.sent_at = now
                doc.sent_export = filename
                session.add(Action(
                    document_id=doc.id, user="Gestionnaire paie", action_type="export", timestamp=now,
                    details=f"Envoyé en paie dans {filename}",
                ))
            session.commit()
            return payload, filename, len(ids)

    payload, filename, n = await db_run(_run)
    media = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
             if body.format == "xlsx" else "text/csv; charset=utf-8")
    return Response(
        content=payload, media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Filename": filename,
            "X-Export-Rows": str(n),
            "Access-Control-Expose-Headers": "X-Export-Filename, X-Export-Rows, Content-Disposition",
        },
    )
