"""Journal de sécurité: one line per question sent to « Demander à l'IA », with the routing decision and never the question itself.

Stored: date, profile, sensitivity level, types of data detected (labels only), model used.
Never stored: the text of the question, the documents, or any detected value."""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/api/security", tags=["security"])

LOG = Path(__file__).resolve().parent.parent / "data" / "security_log.jsonl"
_lock = threading.Lock()
PROFILES = {"thomas": "Thomas · Consultant SIRH", "sophie": "Sophie · Gestionnaire paie"}


def record(profile: str | None, level: str, labels: list[str], model: str, internal: bool) -> None:
    entry = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "profile": PROFILES.get((profile or "").lower(), (profile or "Inconnu")[:40]),
        "level": level, "types": labels, "model": model, "internal": internal,
    }
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with _lock, LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass   # logging must never break an answer


def _read() -> list[dict]:
    try:
        lines = LOG.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


@router.get("/log")
async def get_log(level: str = "", model: str = "", limit: int = 200):
    items = _read()
    levels = {"sensible": 0, "confidentiel": 0, "interne": 0, "public": 0}
    models: dict[str, int] = {}
    for e in items:
        levels[e["level"]] = levels.get(e["level"], 0) + 1
        models[e["model"]] = models.get(e["model"], 0) + 1
    if level:
        items = [e for e in items if e["level"] == level]
    if model:
        items = [e for e in items if e["model"] == model]
    items.sort(key=lambda e: e["at"], reverse=True)
    return {"items": items[: max(1, min(limit, 1000))], "total": len(items), "levels": levels, "models": models}
