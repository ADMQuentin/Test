"""Créer un outil de contrôle: the model writes the control logic, the page is assembled and stored here."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import live, tool_gen as tg
from app import ut_api_v3

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/tools", tags=["tools"])

MODEL = "Claude Sonnet 5.5"          # external model: it only ever receives the description and column names
STORE = Path(__file__).resolve().parent.parent / "data" / "tools"
INDEX = STORE / "index.json"


def _index() -> list[dict]:
    try:
        return json.loads(INDEX.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save_index(items: list[dict]) -> None:
    STORE.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")


class GenerateIn(BaseModel):
    description: str = Field(min_length=8, max_length=2000)
    columns: str = Field(default="", max_length=2000)
    tool_id: str | None = None             # set when modifying an existing tool
    modification: str = Field(default="", max_length=1000)


@router.post("/generate")
async def generate(body: GenerateIn):
    current = None
    if body.tool_id:
        current = next((t for t in _index() if t["id"] == body.tool_id), None)
        if current is None:
            raise HTTPException(404, "Outil introuvable.")
        if len(body.modification.strip()) < 3:
            raise HTTPException(422, "Décrivez l'ajustement à apporter.")
    description = current["description"] if current else body.description
    columns = current["columns"] if current else body.columns
    previous = current["code"] if current else ""

    title, code, last_err = "", "", "réponse vide"
    for attempt in range(2):
        extra = f"\n\nATTENTION, la tentative précédente a été rejetée : {last_err}. Respecte strictement les interdictions." if attempt else ""
        try:
            result = await asyncio.wait_for(
                ut_api_v3.chat(model=MODEL, prompt=tg.prompt(description, columns, previous, body.modification) + extra, language="fr-FR"),
                timeout=150,
            )
        except Exception as exc:
            log.warning("tools: generation failed: %s", exc)
            last_err = "le modèle n'a pas répondu"
            continue
        title, code = tg.parse_answer(ut_api_v3.extract_chat_text(result))
        try:
            page = tg.build_html(title or (current["name"] if current else "Outil de contrôle"), code)
            break
        except tg.ToolError as exc:
            last_err = str(exc)
    else:
        raise HTTPException(502, "L'IA n'a pas produit un outil conforme. Reformulez le contrôle ou réessayez.")

    name = title or (current["name"] if current else description.strip()[:80])
    now = datetime.now().isoformat(timespec="seconds")
    tool_id = current["id"] if current else uuid.uuid4().hex[:12]
    STORE.mkdir(parents=True, exist_ok=True)
    (STORE / f"{tool_id}.html").write_text(page, encoding="utf-8")
    items = [t for t in _index() if t["id"] != tool_id]
    items.append({"id": tool_id, "name": name, "description": description, "columns": columns, "code": code,
                  "created_at": current["created_at"] if current else now, "updated_at": now})
    _save_index(items)
    return {"id": tool_id, "name": name, "html": page, "updated_at": now}


@router.get("")
async def list_tools():
    items = [t for t in _index() if (STORE / f"{t['id']}.html").exists()]
    items.sort(key=lambda t: t.get("updated_at", ""), reverse=True)
    return {"items": [{k: t[k] for k in ("id", "name", "created_at", "updated_at")} for t in items]}


def _page(tool_id: str) -> tuple[dict, str]:
    meta = next((t for t in _index() if t["id"] == tool_id), None)
    path = STORE / f"{tool_id}.html"
    if not re.fullmatch(r"[0-9a-f]{12}", tool_id) or meta is None or not path.exists():
        raise HTTPException(404, "Outil introuvable.")
    page = path.read_text(encoding="utf-8")
    if meta.get("code"):                       # rebuild from the stored logic so older tools get the current page shell
        try:
            page = tg.build_html(meta["name"], meta["code"])
        except tg.ToolError:
            pass
    return meta, page


@router.get("/sample/{which}.csv")
async def sample(which: str):
    if which not in ("source", "cible"):
        raise HTTPException(404, "Fichier d'exemple inconnu.")
    return Response(tg.sample_csv(which), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="export-{which}-exemple.csv"'})


@router.get("/{tool_id}")
async def open_tool(tool_id: str):
    meta, page = _page(tool_id)
    return {"id": tool_id, "name": meta["name"], "html": page, "updated_at": meta.get("updated_at"),
            "description": meta.get("description", ""), "columns": meta.get("columns", "")}


@router.get("/{tool_id}/download")
async def download(tool_id: str):
    meta, page = _page(tool_id)
    slug = re.sub(r"[^a-z0-9]+", "-", meta["name"].lower().encode("ascii", "ignore").decode()).strip("-")[:50] or "outil-controle"
    return Response(page, media_type="text/html; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{slug}.html"'})


@router.post("/generate-stream")
async def generate_stream(body: GenerateIn):
    """Live version of /generate: the model call is the « Écriture du contrôle » step."""
    steps = [("analyse", "Analyse de la description"), ("ecriture", "Écriture du contrôle"),
             ("verification", "Vérification du code"), ("assemblage", "Assemblage de la page")]
    return live.stream_response(live.run_stream(steps, generate(body), lambda r: (r, []), wait_step=1))
