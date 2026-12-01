"""Generated presentations kept on the server: one folder per presentation (plan, .pptx, metadata), purged after 30 days."""
from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "data" / "presentations"
RETENTION_DAYS = 30
_ID = re.compile(r"^[a-f0-9]{12}$")


class NotFound(LookupError):
    pass


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _dir(pid: str) -> Path:
    if not _ID.match(pid or ""):
        raise NotFound("Présentation introuvable.")
    d = ROOT / pid
    if not d.is_dir():
        raise NotFound("Présentation introuvable ou supprimée (les fichiers sont conservés 30 jours).")
    return d


def purge(now: float | None = None) -> int:
    """Delete presentations older than the retention. Returns how many."""
    if not ROOT.is_dir():
        return 0
    limit = (now or time.time()) - RETENTION_DAYS * 86400
    n = 0
    for d in ROOT.iterdir():
        try:
            if d.is_dir() and d.stat().st_mtime < limit:
                shutil.rmtree(d, ignore_errors=True); n += 1
        except OSError:
            continue
    return n


def save(pid: str, plan: dict, pptx: bytes, name: str, profile: str | None, slides: int, corrections: int, cover: dict | None = None) -> dict:
    purge()
    d = ROOT / pid
    d.mkdir(parents=True, exist_ok=True)
    (d / "deck.pptx").write_bytes(pptx)
    (d / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    meta = {"id": pid, "name": name, "created": datetime.now().isoformat(timespec="seconds"), "profile": (profile or "inconnu")[:40],
            "slides": slides, "corrections": corrections, "title": _title(plan)}
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    if cover is not None:
        (d / "cover.json").write_text(json.dumps(cover, ensure_ascii=False), encoding="utf-8")
    return meta


def meta(pid: str) -> dict:
    return json.loads((_dir(pid) / "meta.json").read_text(encoding="utf-8"))


def plan(pid: str) -> dict:
    return json.loads((_dir(pid) / "plan.json").read_text(encoding="utf-8"))


def pptx_path(pid: str) -> Path:
    return _dir(pid) / "deck.pptx"


def pdf_path(pid: str) -> Path:
    return _dir(pid) / "deck.pdf"


def duplicate(pid: str) -> dict:
    src = _dir(pid)
    new = new_id()
    shutil.copytree(src, ROOT / new)
    m = json.loads((ROOT / new / "meta.json").read_text(encoding="utf-8"))
    m.update({"id": new, "created": datetime.now().isoformat(timespec="seconds"), "copy_of": pid})
    (ROOT / new / "meta.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    (ROOT / new / "deck.pdf").unlink(missing_ok=True)
    return m


def _title(plan: dict) -> str:
    first = (plan.get("slides") or [{}])[0]
    return str(first.get("titre") or plan.get("client") or "Présentation")[:80]


def rewrite(pid: str, plan: dict, pptx: bytes, name: str, slides: int, corrections: int, cover: dict | None) -> dict:
    """New content for a stored presentation (after an edit): same id and creation date, the PDF cache is dropped."""
    d = _dir(pid)
    m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    m.update({"name": name, "slides": slides, "corrections": corrections, "title": _title(plan), "updated": datetime.now().isoformat(timespec="seconds")})
    (d / "deck.pptx").write_bytes(pptx)
    (d / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    (d / "meta.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    if cover is not None:
        (d / "cover.json").write_text(json.dumps(cover, ensure_ascii=False), encoding="utf-8")
    (d / "deck.pdf").unlink(missing_ok=True)
    (d / "deck.mode").unlink(missing_ok=True)
    return m


def cover(pid: str) -> dict | None:
    f = _dir(pid) / "cover.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def list_all() -> list[dict]:
    """Stored presentations, newest first, with their cover thumbnail model."""
    purge()
    out = []
    if ROOT.is_dir():
        for d in ROOT.iterdir():
            try:
                m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
                m["cover"] = json.loads((d / "cover.json").read_text(encoding="utf-8")) if (d / "cover.json").exists() else None
                out.append(m)
            except (OSError, ValueError):
                continue
    return sorted(out, key=lambda m: m.get("updated") or m.get("created", ""), reverse=True)


def delete(pid: str) -> None:
    shutil.rmtree(_dir(pid), ignore_errors=True)


# ── Journal of edits, one snapshot of the plan before each edit (undo of the last one) ──

def history(pid: str) -> list[dict]:
    f = _dir(pid) / "history.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def push_history(pid: str, kind: str, label: str, before_plan: dict) -> dict:
    d = _dir(pid)
    entry = {"id": uuid.uuid4().hex[:8], "at": datetime.now().isoformat(timespec="seconds"), "kind": kind, "label": label[:140]}
    (d / f"snap_{entry['id']}.json").write_text(json.dumps(before_plan, ensure_ascii=False), encoding="utf-8")
    (d / "history.json").write_text(json.dumps(history(pid) + [entry], ensure_ascii=False), encoding="utf-8")
    return entry


def last_snapshot(pid: str) -> tuple[dict, dict] | None:
    h = history(pid)
    if not h:
        return None
    return h[-1], json.loads((_dir(pid) / f"snap_{h[-1]['id']}.json").read_text(encoding="utf-8"))


def drop_last(pid: str) -> None:
    h = history(pid)
    if h:
        d = _dir(pid)
        (d / f"snap_{h[-1]['id']}.json").unlink(missing_ok=True)
        (d / "history.json").write_text(json.dumps(h[:-1], ensure_ascii=False), encoding="utf-8")
