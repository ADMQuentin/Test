"""Persistent application settings + status recomputation."""
from __future__ import annotations

from app.controls import DEFAULT_THRESHOLD, THRESHOLD_FIELDS, check_document
from app.database import Document, ExtractedField, Setting, get_session

THRESHOLD_MIN = 0.80
THRESHOLD_MAX = 0.99


def get_threshold() -> float:
    with get_session() as session:
        row = session.query(Setting).filter_by(key="threshold").first()
        if row and row.value:
            try:
                return min(max(float(row.value), THRESHOLD_MIN), THRESHOLD_MAX)
            except ValueError:
                pass
    return DEFAULT_THRESHOLD


def set_threshold(value: float) -> float:
    value = round(min(max(float(value), THRESHOLD_MIN), THRESHOLD_MAX), 2)
    with get_session() as session:
        row = session.query(Setting).filter_by(key="threshold").first()
        if row:
            row.value = str(value)
        else:
            session.add(Setting(key="threshold", value=str(value)))
        session.commit()
    return value


def recompute_all(threshold: float) -> dict:
    """Re-run the deterministic controls on every read document (no AI call).

    Documents are replayed in processing order, so for duplicates the first
    processed one keeps its normal status. Rejected documents are left alone.
    """
    with get_session() as session:
        docs = (
            session.query(Document)
            .filter(Document.status == "done")
            .order_by(Document.processed_at, Document.id)
            .all()
        )
        rows = session.query(ExtractedField).all()
        by_doc: dict[str, list[ExtractedField]] = {}
        for r in rows:
            by_doc.setdefault(r.document_id, []).append(r)

        earlier: list[dict] = []
        earlier_raw: list[dict] = []
        changed = 0
        for doc in docs:
            ef_rows = by_doc.get(doc.id, [])
            fields = {
                r.field_name: {
                    "value": r.corrected_value if r.is_corrected else r.value,
                    "raw": r.raw_value,
                    # A confirmed or corrected field is certain by definition.
                    "confidence": 1.0 if (r.confirmed or r.is_corrected) else r.confidence,
                }
                for r in ef_rows
            }
            # Machine verdict on the raw AI values, before any human correction.
            raw_fields = {
                r.field_name: {"value": r.value, "raw": r.raw_value, "confidence": r.confidence}
                for r in ef_rows
            }
            doc.auto_status, _ = check_document(
                raw_fields, earlier_raw, threshold, source_filename=doc.filename
            )
            if doc.doc_status != "rejete" and doc.validated_at is None:
                status, reason = check_document(
                    fields, earlier, threshold, source_filename=doc.filename
                )
                if status != doc.doc_status or reason != doc.doc_status_reason:
                    doc.doc_status = status
                    doc.doc_status_reason = reason
                    changed += 1
                confs = [
                    float(fields[r.field_name]["confidence"]) for r in ef_rows
                    if r.field_name in THRESHOLD_FIELDS and fields[r.field_name]["confidence"] is not None
                ]
                doc.min_confidence = min(confs) if confs else None
            fd = {k: v["value"] for k, v in fields.items()}
            fd["filename"] = doc.filename
            earlier.append(fd)
            fr = {k: v["value"] for k, v in raw_fields.items()}
            fr["filename"] = doc.filename
            earlier_raw.append(fr)
        session.commit()
        return {"recomputed": len(docs), "changed": changed}


def get_zones_enabled() -> bool:
    with get_session() as session:
        row = session.query(Setting).filter_by(key="zones_enabled").first()
        return not (row and row.value == "0")


def set_zones_enabled(enabled: bool) -> bool:
    with get_session() as session:
        row = session.query(Setting).filter_by(key="zones_enabled").first()
        if row:
            row.value = "1" if enabled else "0"
        else:
            session.add(Setting(key="zones_enabled", value="1" if enabled else "0"))
        session.commit()
    return enabled
