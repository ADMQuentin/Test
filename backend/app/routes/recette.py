"""Générer un cahier de recette: parameter workbook in, test book (.xlsx) out."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from app import recette_gen as rg
from app import ut_api_v3, xlsx_io

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/recette", tags=["recette"])

MAX_BYTES = 5 * 1024 * 1024
MODEL = "Claude Sonnet 5.5"
BATCH = 10
PARALLEL = 4
STORE = Path(__file__).resolve().parent.parent / "data" / "recettes"
JOBS: dict[str, dict] = {}
INDEX = STORE / "index.json"


def _history() -> list[dict]:
    try:
        return json.loads(INDEX.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _record(entry: dict) -> None:
    STORE.mkdir(parents=True, exist_ok=True)
    items = [e for e in _history() if e.get("id") != entry["id"]] + [entry]
    INDEX.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")


async def _word_batch(batch: list[rg.Case], precisions: str, sem: asyncio.Semaphore) -> dict[str, dict]:
    async with sem:
        for attempt in (1, 2):
            try:
                result = await asyncio.wait_for(
                    ut_api_v3.chat(model=MODEL, prompt=rg.batch_prompt(batch, precisions), language="fr-FR"), timeout=170,
                )
                text = ut_api_v3.extract_chat_text(result)
                m = re.search(r"\[.*\]", text, re.S)
                arr = json.loads(m.group(0)) if m else []
                out = {str(x.get("key")): x for x in arr if isinstance(x, dict) and x.get("key")}
                if out:
                    return out
            except Exception as exc:
                log.warning("recette: batch attempt %s failed: %s", attempt, exc)
    return {}


STEP_DEFS = [("lecture", "Lecture du classeur"), ("analyse", "Analyse des paramètres"),
             ("redaction", "Rédaction des cas de test"), ("fichier", "Génération du fichier Excel")]


def _set_step(job: dict, current: str | None, label: str | None = None) -> None:
    """Mark the steps before `current` done, `current` active, the rest pending (current=None: all done)."""
    ids = [i for i, _ in STEP_DEFS]
    pos = ids.index(current) if current else len(ids)
    job["steps"] = [{"id": i, "label": (label if i == current and label else l),
                     "state": "done" if n < pos else "active" if n == pos else "pending"} for n, (i, l) in enumerate(STEP_DEFS)]


async def _run(job_id: str, data: bytes, precisions: str):
    job = JOBS[job_id]
    try:
        _set_step(job, "lecture")
        params, notes = rg.parse_sheets(data)
        _set_step(job, "analyse")
        cases = rg.build_cases(params, date.today())
        await asyncio.sleep(0.4)
        job.update(total=len(cases), message=f"{len(params)} paramètres lus, {len(cases)} cas à rédiger…", notes=notes)
        _set_step(job, "redaction", f"Rédaction des cas de test (0 sur {len(cases)})")
        sem = asyncio.Semaphore(PARALLEL)
        batches = [cases[i:i + BATCH] for i in range(0, len(cases), BATCH)]
        wording: dict[str, dict] = {}
        generic = 0

        async def one(b: list[rg.Case]):
            nonlocal generic
            got = await _word_batch(b, precisions, sem)
            for c in b:
                if c.key not in got:
                    generic += 1
                wording[c.key] = rg.merge(c, got.get(c.key))
            job["done"] += len(b)
            _set_step(job, "redaction", f"Rédaction des cas de test ({job['done']} sur {job['total']})")

        await asyncio.gather(*(one(b) for b in batches))
        _set_step(job, "fichier")
        xlsx = rg.build_workbook(cases, wording)
        STORE.mkdir(parents=True, exist_ok=True)
        (STORE / f"{job_id}.xlsx").write_bytes(xlsx)
        summary = rg.counts(cases, wording)
        summary["statuses"] = {"À tester": len(cases), "OK": 0, "KO": 0, "Bloqué": 0}
        _record({"id": job_id, "source": job["source"], "created_at": datetime.now().isoformat(timespec="seconds"), "count": len(cases)})
        _set_step(job, None)
        job.update(state="done", message="Cahier de recette généré.", count=len(cases), generic=generic, **summary)
    except xlsx_io.XlsxError as exc:
        job.update(state="error", message=str(exc))
    except Exception as exc:  # unexpected: keep the job readable for the UI
        log.exception("recette job failed")
        job.update(state="error", message="La génération a échoué. Réessayez dans un instant.")
        del exc


@router.post("/generate")
async def generate(file: UploadFile = File(...), precisions: str = Form("")):
    name = (file.filename or "").lower()
    data = await file.read()
    if name.endswith(".xls") or data[:4] == b"\xd0\xcf\x11\xe0":
        raise HTTPException(422, "Le format .xls (ancien Excel) n'est pas lu : enregistrez le classeur au format .xlsx puis redéposez-le.")
    if not name.endswith(".xlsx"):
        raise HTTPException(422, "Format non pris en charge : déposez un classeur Excel .xlsx.")
    if not data:
        raise HTTPException(422, "Le fichier est vide.")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Le fichier dépasse 5 Mo.")
    try:
        xlsx_io.read_workbook(data)
    except xlsx_io.XlsxError as exc:
        raise HTTPException(422, str(exc)) from exc
    job_id = uuid.uuid4().hex[:12]
    JOBS[job_id] = {"state": "running", "done": 0, "total": 0, "message": "Lecture du classeur…", "steps": [{"id": i, "label": l, "state": "pending"} for i, l in STEP_DEFS], "source": (file.filename or "classeur.xlsx")[:120]}
    asyncio.create_task(_run(job_id, data, precisions.strip()[:1000]))
    return {"job_id": job_id}


@router.get("/jobs/{job_id}")
async def status(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Génération introuvable.")
    return job


@router.get("/history")
async def history():
    """Test books already produced, newest first (the files are kept on the server)."""
    items = [e for e in _history() if (STORE / f"{e.get('id')}.xlsx").exists()]
    return {"items": sorted(items, key=lambda e: e.get("created_at", ""), reverse=True)}


@router.get("/jobs/{job_id}/download")
async def download(job_id: str):
    entry = next((e for e in _history() if e.get("id") == job_id), None)
    path = STORE / f"{job_id}.xlsx"
    if not re.fullmatch(r"[0-9a-f]{12}", job_id) or entry is None or not path.exists():
        raise HTTPException(404, "Cahier de recette introuvable.")
    day = str(entry.get("created_at", ""))[:10] or f"{date.today():%Y-%m-%d}"
    return Response(
        path.read_bytes(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="cahier-de-recette-{day}.xlsx"'},
    )
