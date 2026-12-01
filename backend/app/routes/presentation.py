"""Générer une présentation au template HR Path: workshop report in, validated JSON plan out (rendering comes in the next phase)."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.parse import quote
from datetime import datetime
from pathlib import Path

import asyncio

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import ValidationError

from app import live
from app.presentation import editor, extract, planner, store, thumb
from app.presentation import plan_schema as ps

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/presentation", tags=["presentation"])

ASSETS = Path(__file__).resolve().parent.parent / "presentation" / "assets"
LOG = Path(__file__).resolve().parent.parent / "data" / "presentation_log.jsonl"
_lock = threading.Lock()
TEMPLATES = {"hrpath": {"id": "hrpath", "name": "HR Path", "map": "HR_Path_template_layout_map.json"}}


def _journal(profile: str | None, template: str, slides: int, qa_counts: dict | None = None) -> None:
    """Who, when, which template, how many slides (and how many layout corrections, by kind): never the content of the report."""
    entry = {"at": datetime.now().isoformat(timespec="seconds"), "profile": (profile or "inconnu")[:40], "template": template, "slides": slides}
    if qa_counts is not None:
        entry["controle_qualite"] = qa_counts
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with _lock, LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


@router.get("/templates")
async def templates():
    out = []
    for t in TEMPLATES.values():
        info = json.loads((ASSETS / t["map"]).read_text(encoding="utf-8"))
        out.append({"id": t["id"], "name": t["name"], "layouts": len(info.get("layouts", {})), "types": ps.SLIDE_TYPES})
    return {"items": out}


def _summary(plan: ps.Plan) -> dict:
    return {
        "client": plan.client, "date": plan.date,
        "slides": [{"type": s.type, "titre": s.titre, "count": ps.item_count(s)} for s in plan.slides],
        "plan": plan.model_dump(),
    }


REPORT_LIKE_CHARS = 600      # text pasted in the free field above this size is a report, not an instruction


async def _source(files: list[UploadFile], file: UploadFile | None, text: str, prompt: str, consignes: str) -> tuple[str, str]:
    """(report, wishes). Documents and/or a free prompt, either alone is enough.
    Documents: their text, one after the other. Prompt: the instruction for the plan; a long text pasted in the field
    (no document attached) is the report itself, as pasted text always was."""
    uploads = [f for f in ([file] if file is not None else []) + list(files or []) if f is not None and f.filename]
    parts: list[str] = []
    for f in uploads:
        try:
            body = extract.extract_text(f.filename, await f.read())
        except extract.ExtractError as exc:
            raise HTTPException(422, f"{f.filename} : {exc}") from exc
        parts.append(body if len(uploads) == 1 else f"=== Document : {f.filename} ===\n{body}")
    wishes = " ".join(x.strip() for x in (consignes, prompt) if x and x.strip())
    pasted = text.strip()
    if not pasted and not uploads and len(prompt.strip()) >= REPORT_LIKE_CHARS:
        pasted, wishes = prompt.strip(), consignes.strip()          # a pasted report
    if pasted:
        parts.append(pasted)
    report = "\n\n".join(parts)[: extract.MAX_CHARS]
    if not report and len(wishes) < 10:
        raise HTTPException(422, "Décrivez la présentation souhaitée ou joignez un document (.docx, .pdf, .md, .txt).")
    return report, wishes


@router.post("/plan-stream")
async def plan_stream(
    files: list[UploadFile] | None = File(None), file: UploadFile | None = File(None), text: str = Form(""), consignes: str = Form(""),
    prompt: str = Form(""), template: str = Form("hrpath"), profile: str = Form(""),
):
    if template not in TEMPLATES:
        raise HTTPException(422, "Template inconnu.")
    report, wishes = await _source(files or [], file, text, prompt, consignes)

    events: asyncio.Queue = asyncio.Queue()

    async def work() -> dict:
        try:
            plan = await planner.make_plan(report, wishes[:2000], emit=events.put_nowait)
        except planner.PlanError as exc:
            raise HTTPException(502, str(exc)) from exc
        _journal(profile, template, len(plan.slides))
        return _summary(plan)

    steps = [("lecture", "Lecture du compte rendu"), ("analyse", "Analyse des sujets abordés"), ("plan", "Rédaction du plan")]
    return live.stream_response(live.run_stream(steps, work(), lambda r: (r, []), wait_step=2, events=events))


@router.post("/plan-edit")
async def plan_edit(payload: dict = Body(...)):
    """Edits of a plan before rendering. Body: {"mode": "regenerate" | "add" | "adjust", "plan": {...}, "index": 3, "instruction": "...", "profile": "..."}.
    regenerate -> {"slide": {...}} (new content of slide `index`); add -> {"slide": {...}}; adjust -> {"plan": {...}} (manual edits kept)."""
    mode = payload.get("mode")
    instruction = str(payload.get("instruction") or "").strip()[:1000]
    if mode not in ("regenerate", "add", "adjust"):
        raise HTTPException(422, "Modification inconnue.")
    if mode in ("add", "adjust") and len(instruction) < 3:
        raise HTTPException(422, "Dites ce que la modification doit contenir.")
    try:
        plan = ps.Plan.model_validate(payload.get("plan") or {}).model_dump()
    except ValidationError as exc:
        first = exc.errors()[0]
        raise HTTPException(422, f"Plan invalide : {'.'.join(str(x) for x in first['loc'])} : {first['msg']}") from exc
    try:
        if mode == "adjust":
            out = {"plan": await editor.adjust_plan(plan, instruction)}
        else:
            index = payload.get("index") if mode == "regenerate" else None
            if mode == "regenerate" and not isinstance(index, int):
                raise HTTPException(422, "Numéro de slide manquant.")
            out = {"slide": await editor.edit_slide(plan, index, instruction)}
    except planner.PlanError as exc:
        raise HTTPException(502, str(exc)) from exc
    _journal(payload.get("profile"), "hrpath", len(plan["slides"]), {"edit_" + mode: 1})
    return out


PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


@router.post("/render")
async def render(payload: dict = Body(...)):
    """Plan JSON -> .pptx on the HR Path template. Body: {"plan": {...}, "template": "hrpath", "profile": "thomas"}."""
    template = payload.get("template", "hrpath")
    if template not in TEMPLATES:
        raise HTTPException(422, "Template inconnu.")
    try:
        plan = ps.Plan.model_validate(payload.get("plan") or {})
    except ValidationError as exc:
        first = exc.errors()[0]
        raise HTTPException(422, f"Plan invalide : {'.'.join(str(x) for x in first['loc'])} : {first['msg']}") from exc
    try:
        from app.presentation import renderer          # python-pptx is only needed here
    except ImportError as exc:                          # missing dependency (python-pptx or one of its libraries)
        missing = getattr(exc, "name", None) or "python-pptx"
        log.warning("presentation: rendering engine unavailable (missing module: %s)", missing)
        raise HTTPException(503, f"Le moteur de génération de présentations n'est pas installé sur ce serveur (module manquant : {missing}). "
                                 "Il sera disponible après la prochaine mise à jour du serveur.") from exc
    try:
        data, report = await asyncio.to_thread(renderer.render_plan_report, plan.model_dump(), template)
    except (renderer.UnsupportedSlide, renderer.PlanContentError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except renderer.qa.QualityError as exc:                 # the control failed even after correction: no file
        _journal(payload.get("profile"), template, len(plan.slides), {"refuse": len(exc.incidents)})
        raise HTTPException(422, f"Contrôle qualité : la présentation n'a pas été livrée ({exc}). Raccourcissez les textes concernés et réessayez.") from exc
    _journal(payload.get("profile"), template, len(plan.slides), report["counts"])
    return Response(data, media_type=PPTX_MIME,
                    headers={"Content-Disposition": f'attachment; filename="{renderer.filename(plan.client, plan.date)}"',
                             "X-QA-Incidents": str(report["total"]),
                             "X-QA-Report": quote(json.dumps(report, ensure_ascii=False, separators=(",", ":")))})


# ── Generation with progress per slide (SSE), stored presentations, downloads ──────────────────

PACE = 0.15          # seconds between two slide events, so the thumbnails can be followed (rendering itself takes well under a second per slide)


def _valid_plan(payload: dict) -> ps.Plan:
    try:
        return ps.Plan.model_validate(payload.get("plan") or {})
    except ValidationError as exc:
        first = exc.errors()[0]
        raise HTTPException(422, f"Plan invalide : {'.'.join(str(x) for x in first['loc'])} : {first['msg']}") from exc


def _engine():
    try:
        from app.presentation import renderer          # python-pptx is only needed here
    except ImportError as exc:
        missing = getattr(exc, "name", None) or "python-pptx"
        raise HTTPException(503, f"Le moteur de génération de présentations n'est pas installé sur ce serveur (module manquant : {missing}).") from exc
    return renderer


@router.post("/generate-stream")
async def generate_stream(payload: dict = Body(...)):
    """Plan JSON -> stored .pptx, with one event per rendered slide.
    Events: start {id, total} · slide {index, models} (thumbnail models of the slides of the file produced by plan slide `index`)
    · done {id, name, slides, corrections, refresh?} (refresh: all thumbnail models again when the quality control changed something) · error {message}."""
    template = payload.get("template", "hrpath")
    if template not in TEMPLATES:
        raise HTTPException(422, "Template inconnu.")
    plan = _valid_plan(payload)
    renderer = _engine()
    profile = payload.get("profile")
    plan_dict = plan.model_dump()
    pid = store.new_id()

    async def gen():
        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue()

        def on_slide(i, prs, first, last):                 # runs in the rendering thread
            models = [thumb.slide_model(prs.slides[j]) for j in range(first, last + 1)]
            loop.call_soon_threadsafe(q.put_nowait, {"type": "slide", "index": i, "models": models})
            time.sleep(PACE)

        yield live.sse({"type": "start", "id": pid, "total": len(plan.slides)})
        task = asyncio.ensure_future(asyncio.to_thread(renderer.render_plan_report, plan_dict, template, True, on_slide))
        try:
            while True:
                try:
                    yield live.sse(await asyncio.wait_for(q.get(), timeout=1))
                except asyncio.TimeoutError:
                    if task.done():
                        break
                    yield ": ping\n\n"
            while not q.empty():
                yield live.sse(q.get_nowait())
            data, report = task.result()
        except (renderer.UnsupportedSlide, renderer.PlanContentError) as exc:
            yield live.sse({"type": "error", "message": str(exc)})
            return
        except renderer.qa.QualityError as exc:
            _journal(profile, template, len(plan.slides), {"refuse": len(exc.incidents)})
            yield live.sse({"type": "error", "message": f"Contrôle qualité : la présentation n'a pas été livrée ({exc}). Raccourcissez les textes concernés et réessayez."})
            return
        except Exception:
            log.exception("presentation: generation failed")
            yield live.sse({"type": "error", "message": "La génération a échoué. Réessayez dans un instant."})
            return
        finally:
            if not task.done():
                task.cancel()
        from io import BytesIO
        from pptx import Presentation
        prs = Presentation(BytesIO(data))
        name = renderer.filename(plan.client, plan.date)
        models = await asyncio.to_thread(thumb.deck_models, prs)
        meta = await asyncio.to_thread(store.save, pid, plan_dict, data, name, profile, len(prs.slides), report["total"], models[0] if models else None)
        _journal(profile, template, len(plan.slides), report["counts"])
        done = {"type": "done", "id": pid, "name": meta["name"], "slides": meta["slides"], "corrections": report["total"], "plan": plan_dict, "history": []}
        if report["total"]:
            done["groups"] = [models[a:b + 1] for a, b in report["spans"]]
        yield live.sse(done)

    return live.stream_response(gen())


def _attachment(name: str) -> str:
    return f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}"


@router.get("/{pid}/file")
async def download_pptx(pid: str):
    try:
        meta = store.meta(pid)
        path = store.pptx_path(pid)
    except store.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(path, media_type=PPTX_MIME, headers={"Content-Disposition": _attachment(meta["name"])})


def _office_pdf(src: Path, out: Path) -> bool:
    """Faithful PDF through LibreOffice when it is installed."""
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        try:
            subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(src)], check=True, timeout=120,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            produced = Path(tmp) / (src.stem + ".pdf")
            if not produced.exists():
                return False
            shutil.copyfile(produced, out)
            return True
        except (subprocess.SubprocessError, OSError):
            return False


def _make_pdf(pid: str) -> str:
    """Builds deck.pdf once; returns the mode: « office » (faithful) or « apercu » (simplified layout drawn from the slide models)."""
    src, out = store.pptx_path(pid), store.pdf_path(pid)
    mode_file = out.with_suffix(".mode")
    if out.exists() and mode_file.exists():
        return mode_file.read_text().strip()
    mode = "office"
    if not _office_pdf(src, out):
        from io import BytesIO
        from pptx import Presentation
        out.write_bytes(thumb.models_to_pdf(thumb.deck_models(Presentation(BytesIO(src.read_bytes())))))
        mode = "apercu"
    mode_file.write_text(mode)
    return mode


@router.get("/{pid}/pdf")
async def download_pdf(pid: str):
    try:
        meta = store.meta(pid)
        _engine()
        mode = await asyncio.to_thread(_make_pdf, pid)
    except store.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except ImportError as exc:
        raise HTTPException(503, "Le PDF n'est pas disponible sur ce serveur pour le moment.") from exc
    return FileResponse(store.pdf_path(pid), media_type="application/pdf",
                        headers={"Content-Disposition": _attachment(meta["name"].rsplit(".", 1)[0] + ".pdf"), "X-PDF-Mode": mode})


@router.post("/{pid}/duplicate")
async def duplicate(pid: str):
    try:
        return await asyncio.to_thread(store.duplicate, pid)
    except store.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc


# ── Editing a stored presentation: one slide, a global instruction, undo; history of presentations ──────

import copy
from io import BytesIO

_edit_locks: dict[str, asyncio.Lock] = {}


def _edit_lock(pid: str) -> asyncio.Lock:
    return _edit_locks.setdefault(pid, asyncio.Lock())


def _plan_or_404(pid: str) -> dict:
    try:
        return store.plan(pid)
    except store.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc


def _checked(plan: dict) -> dict:
    """The plan after an edit, validated like any plan; the message names the slide and the field."""
    try:
        return ps.Plan.model_validate(plan).model_dump()
    except ValidationError as exc:
        e = exc.errors()[0]
        loc = [str(x) for x in e["loc"] if x != "tagged-union" and not str(x).startswith(("couverture", "synthese", "deux_", "participants", "trois_", "processus", "huit_", "integrations", "risques", "planning", "tableau", "merci"))]
        where = f"Slide {int(loc[1]) + 1}, " if len(loc) > 1 and loc[0] == "slides" and loc[1].isdigit() else ""
        raise HTTPException(422, f"Contenu invalide : {where}{' > '.join(loc[2:] if where else loc)} : {e['msg']}") from exc


def _build(plan: dict, on_slide=None):
    """(pptx bytes, report, groups): the models of the file's slides, grouped by plan slide."""
    from pptx import Presentation
    renderer = _engine()
    data, report = renderer.render_plan_report(plan, "hrpath", True, on_slide)
    models = thumb.deck_models(Presentation(BytesIO(data)))
    return data, report, [models[a:b + 1] for a, b in report["spans"]], renderer.filename(plan.get("client", ""), plan.get("date", ""))


def _state(pid: str, plan: dict, groups: list, meta: dict, changed: list[int] | None = None, entry: dict | None = None) -> dict:
    return {"id": pid, "name": meta["name"], "slides": meta["slides"], "corrections": meta.get("corrections", 0), "plan": plan, "groups": groups,
            "history": store.history(pid), "changed": changed if changed is not None else list(range(len(groups))), "entry": entry}


def _save(pid: str, plan: dict, data: bytes, name: str, report: dict, groups: list) -> dict:
    n = sum(len(g) for g in groups)
    return store.rewrite(pid, plan, data, name, n, report["total"], groups[0][0] if groups and groups[0] else None)


def _changed(old: list[dict], new: list[dict]) -> list[int]:
    """Indexes of the slides of `new` that are not an unchanged slide of `old` (matched by content, so moves and insertions are understood)."""
    pool: dict[str, int] = {}
    for s in old:
        k = json.dumps(s, sort_keys=True, ensure_ascii=False)
        pool[k] = pool.get(k, 0) + 1
    out = []
    for i, s in enumerate(new):
        k = json.dumps(s, sort_keys=True, ensure_ascii=False)
        if pool.get(k, 0) > 0:
            pool[k] -= 1
        else:
            out.append(i)
    return out


@router.post("/{pid}/slides/{index}")
async def edit_one_slide(pid: str, index: int, payload: dict = Body(...)):
    """Change ONE slide of a stored presentation. Body: {"op": "update" | "delete", "content": {...} | "instruction": "..."}.
    update with `content`: the edited slide (validated) · update with `instruction`: the model rewrites only that slide · delete: removes it.
    Only the model call concerns that slide; the file is then rebuilt by the (deterministic) engine and the answer carries the new thumbnails
    with `changed` = [index] (the other slides are identical)."""
    op = payload.get("op", "update")
    if op not in ("update", "delete"):
        raise HTTPException(422, "Modification inconnue.")
    async with _edit_lock(pid):
        plan = _plan_or_404(pid)
        n = len(plan["slides"])
        if not 0 <= index < n:
            raise HTTPException(404, "Numéro de slide inconnu.")
        before = copy.deepcopy(plan)
        title = str(plan["slides"][index].get("titre", ""))[:50]
        if op == "delete":
            if n <= 1:
                raise HTTPException(422, "Une présentation garde au moins une slide.")
            plan["slides"].pop(index)
            label, changed = f"Slide {index + 1} supprimée : {title}", None
        else:
            content, instruction = payload.get("content"), str(payload.get("instruction") or "").strip()[:1000]
            if isinstance(content, dict):
                plan["slides"][index] = content
                label = f"Slide {index + 1} modifiée : {title}"
            elif len(instruction) >= 3:
                try:
                    plan["slides"][index] = await editor.edit_slide(plan, index, instruction)
                except planner.PlanError as exc:
                    raise HTTPException(502, str(exc)) from exc
                label = f"Slide {index + 1} régénérée : {instruction[:60]}"
            else:
                raise HTTPException(422, "Donnez le contenu modifié ou une consigne.")
            changed = [index]
        plan = _checked(plan)
        try:
            data, report, groups, name = await asyncio.to_thread(_build, plan)
        except Exception as exc:
            renderer = _engine()
            if isinstance(exc, (renderer.UnsupportedSlide, renderer.PlanContentError)):
                raise HTTPException(422, str(exc)) from exc
            if isinstance(exc, renderer.qa.QualityError):
                raise HTTPException(422, f"Contrôle qualité : modification refusée ({exc}). Raccourcissez les textes concernés.") from exc
            raise
        meta = await asyncio.to_thread(_save, pid, plan, data, name, report, groups)
        entry = store.push_history(pid, op, label, before)
        _journal(None, "hrpath", len(plan["slides"]), {"edit_" + op: 1})
        return _state(pid, plan, groups, meta, changed, entry)


@router.post("/{pid}/adjust")
async def adjust_presentation(pid: str, payload: dict = Body(...)):
    """A global instruction on a stored presentation (SSE). Events: plan {changed, total, plan} (as soon as the model has answered: the thumbnails
    of the slides concerned go grey) · slide {index, models} (each concerned slide, once rendered) · done {state} · error {message}."""
    instruction = str(payload.get("instruction") or "").strip()[:1000]
    if len(instruction) < 3:
        raise HTTPException(422, "Dites ce que la modification doit faire.")
    plan0 = _plan_or_404(pid)
    renderer = _engine()

    async def gen():
        async with _edit_lock(pid):
            loop = asyncio.get_running_loop()
            q: asyncio.Queue = asyncio.Queue()
            try:
                plan = _checked(await editor.adjust_plan(plan0, instruction))
            except planner.PlanError as exc:
                yield live.sse({"type": "error", "message": str(exc)}); return
            except HTTPException as exc:
                yield live.sse({"type": "error", "message": str(exc.detail)}); return
            changed = _changed(plan0["slides"], plan["slides"])
            yield live.sse({"type": "plan", "changed": changed, "total": len(plan["slides"]), "plan": plan})

            def on_slide(i, prs, first, last):
                if i in changed:
                    models = [thumb.slide_model(prs.slides[j]) for j in range(first, last + 1)]
                    loop.call_soon_threadsafe(q.put_nowait, {"type": "slide", "index": i, "models": models})
                    time.sleep(PACE)
            task = asyncio.ensure_future(asyncio.to_thread(_build, plan, on_slide))
            try:
                while True:
                    try:
                        yield live.sse(await asyncio.wait_for(q.get(), timeout=1))
                    except asyncio.TimeoutError:
                        if task.done():
                            break
                        yield ": ping\n\n"
                while not q.empty():
                    yield live.sse(q.get_nowait())
                data, report, groups, name = task.result()
            except (renderer.UnsupportedSlide, renderer.PlanContentError) as exc:
                yield live.sse({"type": "error", "message": str(exc)}); return
            except renderer.qa.QualityError as exc:
                yield live.sse({"type": "error", "message": f"Contrôle qualité : modification refusée ({exc}). Raccourcissez les textes concernés."}); return
            except Exception:
                log.exception("presentation: adjust failed")
                yield live.sse({"type": "error", "message": "La modification a échoué. Réessayez dans un instant."}); return
            finally:
                if not task.done():
                    task.cancel()
            meta = await asyncio.to_thread(_save, pid, plan, data, name, report, groups)
            entry = store.push_history(pid, "adjust", f"Consigne : {instruction[:80]}", plan0)
            _journal(None, "hrpath", len(plan["slides"]), {"edit_adjust": 1})
            yield live.sse({"type": "done", "state": _state(pid, plan, groups, meta, changed, entry)})

    return live.stream_response(gen())


@router.post("/{pid}/undo")
async def undo_last(pid: str):
    """Cancels the last edit: the plan as it was before is restored and the file rebuilt."""
    async with _edit_lock(pid):
        _plan_or_404(pid)
        last = store.last_snapshot(pid)
        if last is None:
            raise HTTPException(409, "Aucune modification à annuler.")
        entry, before = last
        current = store.plan(pid)
        data, report, groups, name = await asyncio.to_thread(_build, before)
        meta = await asyncio.to_thread(_save, pid, before, data, name, report, groups)
        store.drop_last(pid)
        return _state(pid, before, groups, meta, _changed(current["slides"], before["slides"]), None) | {"undone": entry}


@router.get("/item/{pid}")
async def open_presentation(pid: str):
    """Reopens a stored presentation: its plan, its thumbnails (the deterministic engine draws them again) and its journal of edits."""
    plan = _plan_or_404(pid)
    meta = store.meta(pid)
    _, _, groups, _ = await asyncio.to_thread(_build, plan)
    return _state(pid, plan, groups, meta)


@router.get("/list")
async def list_presentations():
    return {"items": await asyncio.to_thread(store.list_all)}


@router.delete("/item/{pid}")
async def delete_presentation(pid: str):
    try:
        store.meta(pid)
    except store.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    await asyncio.to_thread(store.delete, pid)
    return {"ok": True}
