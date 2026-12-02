"""Simulated IS connection: demo reset + mail sync helpers.

All timestamps are stored as naive UTC. "Today" and arrival times are
computed in Europe/Paris (own DST rule, no tzdata dependency).
"""
from __future__ import annotations

import csv
import json
import mimetypes
import os
import random
import shutil
import unicodedata
import uuid
from datetime import datetime, timedelta

from app.database import (
    DEMO_SEED_DIR, UPLOAD_DIR, Action, Document, ExtractedField, Export, get_session,
)

MAIL_ADDRESS = "arrets-travail@client-demo.fr"
SHAREPOINT_PATH = "Site RH › Documents › Arrêts de travail"
BOX_SIZE = 6  # documents left in the simulated mailbox
BOX_IMPRIME = 4
BOX_MANUSCRIT = 2


# ── Paris time helpers ──────────────────────────────────────────────────────

def _last_sunday(year: int, month: int) -> datetime:
    d = datetime(year, month, 31 if month in (3, 10) else 30, 1)
    while d.weekday() != 6:
        d -= timedelta(days=1)
    return d


def paris_offset(utc: datetime) -> timedelta:
    start = _last_sunday(utc.year, 3)
    end = _last_sunday(utc.year, 10)
    return timedelta(hours=2 if start <= utc < end else 1)


def paris_now() -> datetime:
    n = datetime.utcnow()
    return n + paris_offset(n)


def paris_to_utc(local: datetime) -> datetime:
    return local - paris_offset(local - timedelta(hours=1))


def start_of_today_utc() -> datetime:
    local = paris_now().replace(hour=0, minute=0, second=0, microsecond=0)
    return paris_to_utc(local)


def iso_utc(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


# ── Demo reset (starts from demo_seed/) ─────────────────────────────────────

# Progress of the last reset: ids of the documents sent to real extraction.
_progress: dict = {"ids": [], "started_at": None}


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return t.strip().lower().replace(" ", "_").replace("-", "_")


def _norm_status(raw: str) -> str | None:
    v = _norm(raw)
    if "verif" in v:
        return "a_verifier"
    if "bloq" in v:
        return "bloquant"
    if v.startswith("valid") or v in ("ok", "non_signale", "aucun"):
        return "valide"
    return None


def _norm_mode(raw: str) -> str | None:
    v = _norm(raw)
    if "manus" in v:
        return "manuscrit"
    if "impr" in v:
        return "imprime"
    return None


def read_truth() -> dict[str, dict]:
    """Parse demo_seed/verite_terrain.csv -> {file stem (lower): {expected, mode}}.

    Columns are matched loosely: the key column is the first of
    fichier / filename / doc_id / id / ... (else the first column); the
    expected status comes from `statut_attendu_minimum`; the writing mode
    (imprimé / manuscrit) from a mode_saisie-like column when present.
    """
    path = DEMO_SEED_DIR / SEED_TRUTH_FILE
    if not path.is_file():
        return {}
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(raw[:2000], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(raw.splitlines(), dialect))
    if len(rows) < 2:
        return {}
    header = [_norm(h) for h in rows[0]]

    def col(*names: str) -> int | None:
        for n in names:
            if n in header:
                return header.index(n)
        return None

    key_i = col("fichier", "nom_fichier", "filename", "file", "document", "doc_id", "id", "avis")
    key_i = 0 if key_i is None else key_i
    exp_i = col("statut_attendu_minimum")
    mode_i = col("mode_saisie", "mode", "saisie", "type_saisie", "ecriture", "type")

    out: dict[str, dict] = {}
    for r in rows[1:]:
        if not r or key_i >= len(r):
            continue
        stem = os.path.splitext(r[key_i].strip())[0].lower()
        out[stem] = {
            "expected": _norm_status(r[exp_i]) if exp_i is not None and exp_i < len(r) else None,
            "mode": _norm_mode(r[mode_i]) if mode_i is not None and mode_i < len(r) else None,
        }
    return out


def reset_from_seed() -> dict:
    """Empty the database and the uploads, copy the seed files, put 6 in the
    mailbox (4 imprimé + 2 manuscrit, at least one expected "à vérifier") and
    create the others as arrived today (07:30-08:45, 60 % mail / 40 % SharePoint).
    Returns the ids to push into the REAL extraction queue."""
    seed = seed_status()
    if not seed["ready"]:
        raise FileNotFoundError("demo_seed vide")
    rng = random.Random(2026)
    truth = read_truth()

    def meta(fname: str) -> dict:
        stem = os.path.splitext(fname)[0].lower()
        if stem in truth:
            return truth[stem]
        for k, v in truth.items():  # loose match (e.g. "AAT_001" inside a longer name)
            if k and (k in stem or stem in k):
                return v
        return {"expected": None, "mode": None}

    files = seed["files"]

    # Choose the mailbox documents.
    def pick(mode: str, n: int, want_flag: bool) -> list[str]:
        pool = [f for f in files if meta(f)["mode"] == mode]
        flagged = [f for f in pool if meta(f)["expected"] == "a_verifier"]
        clean = [f for f in pool if meta(f)["expected"] in ("valide", None)]
        chosen: list[str] = []
        if want_flag and flagged:
            chosen.append(flagged[0])
        chosen += [f for f in clean if f not in chosen]
        chosen += [f for f in flagged if f not in chosen]
        return chosen[:n]

    box = pick("imprime", BOX_IMPRIME, False) + pick("manuscrit", BOX_MANUSCRIT, True)
    if not any(meta(f)["expected"] == "a_verifier" for f in box):
        flagged_any = [f for f in files if meta(f)["expected"] == "a_verifier" and f not in box]
        if flagged_any and box:
            box[0] = flagged_any[0]  # keep the 4+2 split by swapping within imprimé
    # Fill up if the CSV gave no writing mode.
    for f in files:
        if len(box) >= BOX_SIZE:
            break
        if f not in box and meta(f)["mode"] is None and meta(f)["expected"] != "bloquant":
            box.append(f)
    box = box[:BOX_SIZE]
    box_set = set(box)

    arrived = [f for f in files if f not in box_set]
    n_mail = round(len(arrived) * 0.6)
    flags = ["mail"] * n_mail + ["sharepoint"] * (len(arrived) - n_mail)
    rng.shuffle(flags)
    start_min, end_min = 7 * 60 + 30, 8 * 60 + 45
    minutes = sorted(rng.randint(start_min, end_min) for _ in arrived)
    today = paris_now().replace(hour=0, minute=0, second=0, microsecond=0)
    arrival_of = {f: (src, m) for f, src, m in zip(arrived, flags, minutes)}

    now = datetime.utcnow()
    to_extract: list[str] = []

    with get_session() as session:
        # 1. Empty everything.
        session.query(Action).delete()
        session.query(ExtractedField).delete()
        session.query(Export).delete()
        session.query(Document).delete()
        session.commit()
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    for name in os.listdir(UPLOAD_DIR):
        try:
            os.remove(os.path.join(UPLOAD_DIR, name))
        except OSError:
            pass

    # 2. Copy the seed files and create the documents.
    with get_session() as session:
        for fname in files:
            doc_id = str(uuid.uuid4())
            dest = os.path.join(UPLOAD_DIR, f"{doc_id}_{fname}")
            shutil.copyfile(DEMO_SEED_DIR / fname, dest)
            mime = mimetypes.guess_type(fname)[0] or "application/octet-stream"
            doc = Document(
                id=doc_id, filename=fname, file_path=dest,
                file_size=os.path.getsize(dest), mime_type=mime, uploaded_at=now,
            )
            if fname in box_set:
                doc.status = "en_boite"
                doc.current_step = "Dans la boîte"
                doc.source = "mail"
                doc.source_detail = MAIL_ADDRESS
            else:
                src, minute = arrival_of[fname]
                doc.status = "pending"
                doc.current_step = "En attente"
                doc.source = src
                doc.source_detail = MAIL_ADDRESS if src == "mail" else SHAREPOINT_PATH
                local = today + timedelta(minutes=minute, seconds=rng.randint(0, 59))
                doc.received_at = paris_to_utc(local)
                session.add(Action(
                    document_id=doc_id, action_type="upload", timestamp=now,
                    details=f"Reçu par mail ({MAIL_ADDRESS})" if src == "mail"
                    else f"Déposé sur SharePoint ({SHAREPOINT_PATH})",
                ))
                to_extract.append(doc_id)
            session.add(doc)
        session.commit()

    _progress["ids"] = list(to_extract)
    _progress["started_at"] = now
    return {"ids": to_extract, "arrived": len(arrived), "in_box": len(box)}


def reset_progress() -> dict:
    """k / total documents of the last reset that have been read for real."""
    ids = _progress["ids"]
    total = len(ids)
    if not total:
        return {"total": 0, "read": 0, "running": False, "started_at": None}
    with get_session() as session:
        read = session.query(Document).filter(
            Document.id.in_(ids), Document.status.in_(("done", "error"))
        ).count()
    return {
        "total": total,
        "read": read,
        "running": read < total,
        "started_at": iso_utc(_progress["started_at"]),
    }


# ── Demo seed (reference set kept on persistent storage) ────────────────────

SEED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
SEED_TRUTH_FILE = "verite_terrain.csv"


def seed_status() -> dict:
    """Content of backend/app/data/demo_seed: the scans + verite_terrain.csv."""
    DEMO_SEED_DIR.mkdir(parents=True, exist_ok=True)
    scans = sorted(
        p.name for p in DEMO_SEED_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in SEED_EXTENSIONS
    )
    return {
        "dir": str(DEMO_SEED_DIR),
        "scans": len(scans),
        "has_truth": (DEMO_SEED_DIR / SEED_TRUTH_FILE).is_file(),
        "files": scans,
        "ready": len(scans) > 0,
    }


# ── Demo bundle shipped with the app (scans + CSV + staging extractions) ─────

ASSETS_DIR = __import__("pathlib").Path(__file__).resolve().parent / "demo_assets"
SNAPSHOT_FILE = ASSETS_DIR / "extractions.json"


def bundle_status() -> dict:
    """Is the demo set shipped with the application available?"""
    scans = sorted(p.name for p in (ASSETS_DIR / "scans").glob("*") if p.suffix.lower() in SEED_EXTENSIONS) \
        if (ASSETS_DIR / "scans").is_dir() else []
    return {
        "scans": len(scans),
        "has_truth": (ASSETS_DIR / SEED_TRUTH_FILE).is_file(),
        "has_snapshot": SNAPSHOT_FILE.is_file(),
        "available": len(scans) > 0 and SNAPSHOT_FILE.is_file(),
    }


def load_bundle_into_seed() -> dict:
    """Recopy the shipped scans (and the CSV, only if missing) into the persistent demo_seed folder."""
    DEMO_SEED_DIR.mkdir(parents=True, exist_ok=True)
    copied = 0
    for src in sorted((ASSETS_DIR / "scans").glob("*")):
        if src.suffix.lower() in SEED_EXTENSIONS:
            # Always recopied, so the demo folder is the same after every reset.
            shutil.copyfile(src, DEMO_SEED_DIR / src.name)
            copied += 1
    truth_dest = DEMO_SEED_DIR / SEED_TRUTH_FILE
    if not truth_dest.exists() and (ASSETS_DIR / SEED_TRUTH_FILE).is_file():
        shutil.copyfile(ASSETS_DIR / SEED_TRUTH_FILE, truth_dest)
    return {"copied": copied}


def has_extractions() -> bool:
    with get_session() as session:
        return session.query(ExtractedField).count() > 0


def reset_from_snapshot() -> dict:
    """Same ready state as reset_from_seed, but the 44 arrived documents get the extractions
    exported from staging (fields, confidences, statuses, reasons, zones): no reading is run.
    The 6 mailbox documents get no extraction; the « en boîte » sync reads them for real."""
    from datetime import timedelta
    from app import settings_store

    snap = json.loads(SNAPSHOT_FILE.read_text(encoding="utf-8"))
    seed = seed_status()
    files = seed["files"]
    box = [f for f in snap["box"] if f in files]
    box_set = set(box)
    by_name = {d["filename"]: d for d in snap["documents"]}
    arrived = [f for f in files if f not in box_set]

    # Same arrival plan as reset_from_seed (same seed, same order): 60 % mail / 40 % SharePoint, 07:30-08:45.
    rng = random.Random(2026)
    n_mail = round(len(arrived) * 0.6)
    flags = ["mail"] * n_mail + ["sharepoint"] * (len(arrived) - n_mail)
    rng.shuffle(flags)
    minutes = sorted(rng.randint(7 * 60 + 30, 8 * 60 + 45) for _ in arrived)
    arrival_of = {f: (src, m) for f, src, m in zip(arrived, flags, minutes)}
    today = paris_now().replace(hour=0, minute=0, second=0, microsecond=0)

    now = datetime.utcnow()
    with get_session() as session:
        session.query(Action).delete()
        session.query(ExtractedField).delete()
        session.query(Export).delete()
        session.query(Document).delete()
        session.commit()
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    for name in os.listdir(UPLOAD_DIR):
        try:
            os.remove(os.path.join(UPLOAD_DIR, name))
        except OSError:
            pass

    loaded = 0
    base = now - timedelta(seconds=len(arrived) * 6)
    with get_session() as session:
        for fname in files:
            doc_id = str(uuid.uuid4())
            dest = os.path.join(UPLOAD_DIR, f"{doc_id}_{fname}")
            shutil.copyfile(DEMO_SEED_DIR / fname, dest)
            doc = Document(
                id=doc_id, filename=fname, file_path=dest, file_size=os.path.getsize(dest),
                mime_type=mimetypes.guess_type(fname)[0] or "application/octet-stream", uploaded_at=now,
            )
            if fname in box_set:
                doc.status, doc.current_step = "en_boite", "Dans la boîte"
                doc.source, doc.source_detail = "mail", MAIL_ADDRESS
                session.add(doc)
                continue
            src, minute = arrival_of[fname]
            doc.source = src
            doc.source_detail = MAIL_ADDRESS if src == "mail" else SHAREPOINT_PATH
            local = today + timedelta(minutes=minute, seconds=rng.randint(0, 59))
            doc.received_at = paris_to_utc(local)
            ex = by_name.get(fname)
            if ex is None:   # no extraction exported for this file: leave it to the real queue
                doc.status, doc.current_step = "pending", "En attente"
                session.add(doc)
                continue
            processed = base + timedelta(seconds=ex["order"] * 5.5)
            doc.status, doc.current_step = "done", "Terminé"
            doc.processed_at = processed
            doc.processing_started_at = processed - timedelta(seconds=ex.get("read_seconds") or 18)
            doc.mode_saisie = ex["mode_saisie"]
            doc.doc_status = ex["doc_status"]
            doc.auto_status = ex.get("auto_status") or ex["doc_status"]
            doc.doc_status_reason = ex["doc_status_reason"]
            doc.min_confidence = ex["min_confidence"]
            session.add(doc)
            for f in ex["fields"]:
                session.add(ExtractedField(
                    document_id=doc_id, field_name=f["name"], value=f["value"], raw_value=f["raw"],
                    confidence=f["confidence"], bbox=json.dumps(f["bbox"]) if f["bbox"] else None,
                ))
            session.add(Action(
                document_id=doc_id, action_type="upload", timestamp=now,
                details=f"Reçu par mail ({MAIL_ADDRESS})" if src == "mail"
                else f"Déposé sur SharePoint ({SHAREPOINT_PATH})",
            ))
            session.add(Action(
                document_id=doc_id, action_type="extract", timestamp=processed,
                details=f"Extraction IA terminée — statut : {ex['doc_status']}",
            ))
            loaded += 1
        session.commit()

    settings_store.set_threshold(snap.get("threshold", 0.9))
    settings_store.set_zones_enabled(False)     # same as staging: the zones are not reliable enough to show
    _progress["ids"] = []
    return {"arrived": loaded, "in_box": len(box), "instant": True}
