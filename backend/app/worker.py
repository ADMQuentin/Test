"""Async document processing queue — up to MAX_WORKERS parallel workers.

Workers are started once at application startup (lifespan) and run
indefinitely, pulling document IDs from the shared asyncio.Queue.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Optional

log = logging.getLogger(__name__)

MAX_WORKERS = 4

_QUEUE: asyncio.Queue = asyncio.Queue()
_WORKERS: list[asyncio.Task] = []

# Stats
_processing_start: Optional[datetime] = None
pages_processed: int = 0


async def enqueue(doc_id: str) -> None:
    """Add a document to the processing queue."""
    global _processing_start
    if _processing_start is None:
        _processing_start = datetime.utcnow()
    await _QUEUE.put(doc_id)
    log.info("Enqueued %s (queue depth: %d)", doc_id, _QUEUE.qsize())


def queue_size() -> int:
    return _QUEUE.qsize()


async def start_workers() -> None:
    """Spawn MAX_WORKERS background coroutines."""
    global _WORKERS
    for i in range(MAX_WORKERS):
        task = asyncio.create_task(_worker(i), name=f"doc-worker-{i}")
        _WORKERS.append(task)
    log.info("Started %d document processing workers", MAX_WORKERS)


async def _worker(idx: int) -> None:
    """Consume document IDs from the queue indefinitely."""
    log.info("Worker %d started", idx)
    while True:
        doc_id = await _QUEUE.get()
        try:
            await _process_document(doc_id)
        except Exception as exc:
            log.error("Worker %d uncaught error for %s: %s", idx, doc_id, exc, exc_info=True)
        finally:
            _QUEUE.task_done()


async def _set_step(doc_id: str, step: str, status: str = "processing") -> None:
    """Quick helper — update current_step + status in DB."""
    from app.database import Document, get_session, db_run

    def _fn():
        with get_session() as session:
            doc = session.query(Document).filter_by(id=doc_id).first()
            if doc:
                if doc.processing_started_at is None:
                    doc.processing_started_at = datetime.utcnow()
                doc.current_step = step
                doc.status = status
                session.commit()

    await db_run(_fn)


async def _process_document(doc_id: str) -> None:
    """Full pipeline: read → extract → control → save → mark done."""
    global pages_processed
    from app.database import Document, ExtractedField, Action, get_session, db_run
    from app.extraction import extract_fields
    from app.controls import check_document
    from app.settings_store import get_threshold

    log.info("Processing document %s", doc_id)

    # ── Load document record ─────────────────────────────────────────────────
    def _get_doc():
        with get_session() as session:
            d = session.query(Document).filter_by(id=doc_id).first()
            if d:
                return {
                    "file_path": d.file_path,
                    "mime_type": d.mime_type,
                    "filename": d.filename,
                }
            return None

    doc_info = await db_run(_get_doc)
    if not doc_info:
        log.error("Document %s not found in DB", doc_id)
        return

    file_path = doc_info["file_path"]
    mime_type = doc_info["mime_type"]
    source_filename = doc_info["filename"]

    try:
        # ── Step 1: read file ────────────────────────────────────────────────
        await _set_step(doc_id, "Lecture du document")
        await asyncio.sleep(0)  # yield to event loop

        # ── Step 2: extract fields via AI ───────────────────────────────────
        await _set_step(doc_id, "Extraction des champs")
        fields = await extract_fields(file_path, mime_type)

        # ── Step 3: deterministic controls ──────────────────────────────────
        await _set_step(doc_id, "Contrôles qualité")

        def _get_existing_docs():
            with get_session() as session:
                docs = (
                    session.query(Document)
                    .filter(Document.id != doc_id, Document.status == "done")
                    .all()
                )
                result = []
                for d in docs:
                    ef_rows = (
                        session.query(ExtractedField)
                        .filter_by(document_id=d.id)
                        .all()
                    )
                    fd = {r.field_name: r.value for r in ef_rows}
                    # Include the source filename so controls.py can skip same-file dupes
                    fd["filename"] = d.filename
                    result.append(fd)
                return result

        existing = await db_run(_get_existing_docs)
        threshold = await db_run(get_threshold)
        doc_status, reason = check_document(
            fields, existing, threshold, source_filename=source_filename
        )

        # ── Step 4: compute metrics ──────────────────────────────────────────
        confidences = [
            v["confidence"]
            for v in fields.values()
            if isinstance(v, dict) and v.get("confidence") is not None
        ]
        min_conf = min(confidences) if confidences else 0.0
        mode_saisie = (fields.get("mode_saisie") or {}).get("value")

        # ── Step 5: persist ──────────────────────────────────────────────────
        def _save():
            with get_session() as session:
                # The document may have been wiped meanwhile (demo reset): never leave orphan rows.
                if session.query(Document).filter_by(id=doc_id).first() is None:
                    return
                # Upsert extracted fields
                session.query(ExtractedField).filter_by(document_id=doc_id).delete()
                for field_name, data in fields.items():
                    if isinstance(data, dict):
                        ef = ExtractedField(
                            document_id=doc_id,
                            field_name=field_name,
                            value=data.get("value"),
                            raw_value=data.get("raw"),
                            confidence=data.get("confidence"),
                            bbox=json.dumps(data["box"]) if data.get("box") else None,
                        )
                        session.add(ef)

                # Update document record
                doc_obj = session.query(Document).filter_by(id=doc_id).first()
                if doc_obj:
                    doc_obj.status = "done"
                    doc_obj.current_step = "Terminé"
                    doc_obj.processed_at = datetime.utcnow()
                    doc_obj.doc_status = doc_status
                    doc_obj.auto_status = doc_status
                    doc_obj.doc_status_reason = reason
                    doc_obj.min_confidence = min_conf
                    doc_obj.mode_saisie = mode_saisie

                # Audit trail
                action = Action(
                    document_id=doc_id,
                    action_type="extract",
                    details=f"Extraction IA terminée — statut : {doc_status}",
                    timestamp=datetime.utcnow(),
                )
                session.add(action)
                session.commit()

        await db_run(_save)
        pages_processed += 1
        log.info("Document %s done — %s", doc_id, doc_status)

    except Exception as exc:
        log.error("Failed to process %s: %s", doc_id, exc, exc_info=True)

        def _mark_error():
            with get_session() as session:
                doc_obj = session.query(Document).filter_by(id=doc_id).first()
                if doc_obj:
                    doc_obj.status = "error"
                    doc_obj.current_step = "Erreur"
                    doc_obj.error_message = str(exc)[:500]
                    session.commit()

        await db_run(_mark_error)
