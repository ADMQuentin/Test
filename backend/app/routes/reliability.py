"""Reading reliability: AI raw values vs verite_terrain.csv."""
from __future__ import annotations

import csv
import io
import os
import re
import unicodedata
from datetime import date

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response

from app import demo, settings_store
from app.database import DEMO_SEED_DIR, Document, ExtractedField, get_session, db_run
from app.routes.dashboard import speed_stats
from app.routes.documents import mask_nir_text

router = APIRouter(prefix="/api/reliability", tags=["reliability"])

LABELS = {
    "nom": "Nom", "prenom": "Prénom", "nir": "N° de sécurité sociale", "type_avis": "Nature",
    "employeur": "Employeur", "date_prescription": "Date de prescription", "date_debut": "Date de début",
    "date_fin": "Date de fin", "sorties": "Sorties",
    "sorties_sans_restriction_a_partir": "Sorties sans restriction à partir du",
    "temps_partiel_therapeutique": "Temps partiel thérapeutique", "accident_tiers": "Accident causé par un tiers",
    "medecin": "Médecin", "medecin_rpps": "N° RPPS", "signature_medecin": "Signature du médecin",
}
EVAL_FIELDS = list(LABELS)
DATE_FIELDS = {"date_prescription", "date_debut", "date_fin", "sorties_sans_restriction_a_partir"}
RANK = {"valide": 0, "a_verifier": 1, "bloquant": 2}
ANOMALY_LABELS = {
    "fin_avant_debut": "Date de fin avant le début", "nir_cle": "Clé NIR invalide", "nir_absent": "NIR absent",
    "debut_avant_prescription": "Début avant la prescription", "rupture_continuite": "Rupture de continuité",
    "doublon": "Doublon",
}
NO_ANOMALY = {"", "aucune", "aucun", "non", "-", "n/a", "ras", "néant", "neant"}


def _h(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return t.strip().lower().replace(" ", "_").replace("-", "_")


def _fold(text: str) -> str:
    """Comparison form: accents, case, spacing, dashes, quotes, ligatures and trailing punctuation ignored.

    Repeated letters are NOT collapsed: « DUPPONT » for « DUPONT » is a real misread."""
    t = unicodedata.normalize("NFKC", text or "")
    t = t.replace("œ", "oe").replace("Œ", "OE").replace("æ", "ae").replace("Æ", "AE").replace("ß", "ss")
    t = "".join(ch for ch in t if unicodedata.category(ch) not in ("Cf", "Cc") or ch.isspace())
    t = unicodedata.normalize("NFKD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = t.lower()
    t = re.sub(r"[’`´‘]", "'", t)
    t = re.sub(r"[‐‑‒–—−_\-]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r"[\s.,;:]+$", "", t)


_TITLE = re.compile(r"^(dr|docteur|pr|professeur)\.?\s+")


def _employer_name(ai: str, truth_name: str) -> str:
    """Employer name only: the AI often appends the address (it has its own CSV column)."""
    f = _fold(ai)
    t = _fold(truth_name)
    if t and (f == t or f.startswith(t + " ")):
        return t
    return f


def _norm_value(field: str, v: str | None) -> str:
    """Normalise a value for comparison (dates JJ/MM/AAAA, case ignored, NIR digits only)."""
    v = (v or "").strip()
    if not v:
        return ""
    if field in DATE_FIELDS:
        try:
            if "-" in v[:5] or v[4:5] == "-":
                return date.fromisoformat(v[:10]).strftime("%d/%m/%Y")
            parts = v.replace(".", "/").replace("-", "/").split("/")
            d, m, y = int(parts[0]), int(parts[1]), int(parts[2])
            y = y + 2000 if y < 100 else y
            return date(y, m, d).strftime("%d/%m/%Y")
        except (ValueError, IndexError):
            return _fold(v)
    if field in ("nir", "medecin_rpps"):
        return "".join(c for c in v if c.isdigit())
    if field == "medecin":
        return _TITLE.sub("", _fold(v))
    return _fold(v)


def _show(field: str, v: str | None) -> str:
    """Human-readable value; never a clear NIR."""
    if v is None or str(v).strip() == "":
        return "non lu"
    if field == "medecin_rpps":
        return str(v)
    if field == "nir":
        c = "".join(ch for ch in str(v) if ch.isdigit())
        return f"{c[0]} {c[1:3]} {c[3:5]} •• ••• ••• {c[13:]}" if len(c) == 15 else "••••••••••"
    if field in DATE_FIELDS:
        n = _norm_value(field, str(v))
        return n[:5] if n[6:] == str(date.today().year) else n
    return mask_nir_text(str(v))


def truth_path() -> str:
    return os.path.join(str(DEMO_SEED_DIR), demo.SEED_TRUTH_FILE)


def load_truth() -> dict | None:
    """Parse verite_terrain.csv -> {"rows": {stem: {...}}, "fields": [...]} or None."""
    path = truth_path()
    if not os.path.isfile(path):
        return None
    raw = open(path, encoding="utf-8-sig", errors="replace").read()
    try:
        dialect = csv.Sniffer().sniff(raw[:3000], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";"
    table = list(csv.reader(raw.splitlines(), dialect))
    if len(table) < 2:
        return None
    header = [_h(c) for c in table[0]]

    def idx(*names: str) -> int | None:
        for n in names:
            if n in header:
                return header.index(n)
        return None

    key_i = idx("doc_id", "fichier", "nom_fichier", "filename", "file", "document", "id", "avis")
    key_i = 0 if key_i is None else key_i
    field_idx: dict[str, int] = {}
    for f in EVAL_FIELDS:
        i = idx(f, f + "_attendu", f + "_attendue", "attendu_" + f, "expected_" + f)
        if i is not None and i != key_i:
            field_idx[f] = i
    mode_i = idx("mode_saisie", "mode")
    exp_i = idx("statut_attendu_minimum")
    ano_i = idx("anomalie", "anomalies")
    det_i = idx("detail_anomalie", "detail")

    rows: dict[str, dict] = {}
    for r in table[1:]:
        if not r or key_i >= len(r) or not r[key_i].strip():
            continue
        stem = os.path.splitext(r[key_i].strip())[0].lower()
        get = lambda i: r[i].strip() if i is not None and i < len(r) else ""
        rows[stem] = {
            "ref": os.path.splitext(r[key_i].strip())[0],
            "values": {f: get(i) for f, i in field_idx.items()},
            "mode": demo._norm_mode(get(mode_i)) if mode_i is not None else None,
            "expected": demo._norm_status(get(exp_i)) if exp_i is not None else None,
            "anomaly": get(ano_i),
            "detail": get(det_i),
        }
        # Control rows (« témoin, pas une anomalie ») have no anomaly code but are listed.
        if (not rows[stem]["anomaly"] or _fold(rows[stem]["anomaly"]) in NO_ANOMALY) and "moin" in _fold(rows[stem]["detail"]):
            rows[stem]["anomaly"] = "Témoin (pas une anomalie)"
            rows[stem]["expected"] = "valide"
        elif rows[stem]["anomaly"]:
            rows[stem]["anomaly"] = ANOMALY_LABELS.get(_h(rows[stem]["anomaly"]), rows[stem]["anomaly"].replace("_", " ").capitalize())
    return {"rows": rows, "fields": list(field_idx)} if rows else None


def _match(truth_rows: dict, filename: str) -> dict | None:
    stem = os.path.splitext(filename or "")[0].lower()
    if stem in truth_rows:
        return truth_rows[stem]
    for k, v in truth_rows.items():
        if k and (k in stem or stem in k):
            return v
    return None


def _pct(ok: int, total: int) -> float | None:
    return round(100 * ok / total, 1) if total else None


def compute() -> dict:
    threshold = settings_store.get_threshold()
    truth = load_truth()
    with get_session() as session:
        docs = session.query(Document).filter(Document.status == "done").all()
        fields_by_doc: dict[str, dict[str, ExtractedField]] = {}
        for r in session.query(ExtractedField).all():
            fields_by_doc.setdefault(r.document_id, {})[r.field_name] = r
        avg_s, ppm = speed_stats(session)

        # Per-doc machine verdict, before any human decision.
        def machine(d: Document) -> str:
            return d.auto_status or d.doc_status or "valide"

        flagged = [d for d in docs if machine(d) in ("a_verifier", "bloquant")]
        modes = {}
        for d in docs:
            t = _match(truth["rows"], d.filename) if truth else None
            modes[d.id] = (t or {}).get("mode") or d.mode_saisie
        n_imp = sum(1 for d in docs if modes[d.id] == "imprime")
        n_man = sum(1 for d in docs if modes[d.id] == "manuscrit")

        conf_sum: dict[str, list[float]] = {}
        for fm in fields_by_doc.values():
            for name, r in fm.items():
                if r.confidence is not None:
                    conf_sum.setdefault(name, []).append(r.confidence)

        out: dict = {
            "docs": len(docs), "imprime": n_imp, "manuscrit": n_man, "threshold": threshold,
            "has_truth": truth is not None,
            "avg_read_seconds": avg_s, "pages_per_min": ppm,
            "flagged": len(flagged),
            "avg_confidence": [
                {"field": f, "label": LABELS.get(f, f), "value": round(sum(v) / len(v), 3)}
                for f, v in conf_sum.items() if f in LABELS
            ],
        }
        if not truth:
            return out

        stats: dict[str, dict[str, list[int]]] = {f: {"imprime": [0, 0], "manuscrit": [0, 0]} for f in truth["fields"]}
        errors: list[dict] = []
        anomalies: list[dict] = []
        matched = 0
        for d in docs:
            t = _match(truth["rows"], d.filename)
            if not t:
                continue
            matched += 1
            mode = modes[d.id] or "imprime"
            fm = fields_by_doc.get(d.id, {})
            for f in truth["fields"]:
                ai = fm[f].value if f in fm else None            # raw AI value, never the corrected one
                truth_v = t["values"].get(f)
                if f == "employeur":
                    ok = _employer_name(ai or "", truth_v or "") == _fold(truth_v or "")
                    if ai and ok:
                        ai = truth_v
                    elif ai:  # show the name part only; the address has its own column
                        ai = re.split(r"\s+\d+[A-Za-z]?\b|,", ai, maxsplit=1)[0].strip()
                else:
                    ok = _norm_value(f, ai) == _norm_value(f, truth_v)
                st = stats[f].setdefault(mode, [0, 0])
                st[1] += 1
                if ok:
                    st[0] += 1
                    continue
                m = machine(d)
                errors.append({
                    "field": f, "label": LABELS.get(f, f), "file": d.filename, "mode": mode,
                    "confidence": fm[f].confidence if f in fm else None,
                    "truth": _show(f, t["values"].get(f)), "read": _show(f, ai),
                    "outcome": "passee" if m == "valide" else "bloquant" if m == "bloquant" else "revue",
                })
            if t["anomaly"] and _fold(t["anomaly"]) not in NO_ANOMALY:
                obtained = machine(d)
                exp = t["expected"] or "a_verifier"
                witness = exp == "valide" or "moin" in _fold(t["anomaly"])
                if witness:   # témoin: conforme s'il est validé ou à vérifier, jamais bloquant
                    exp, ok = "valide_ou_a_verifier", obtained in ("valide", "a_verifier")
                else:
                    ok = RANK.get(obtained, 0) >= RANK.get(exp, 1)
                anomalies.append({"ref": t["ref"], "anomaly": t["anomaly"], "obtained": obtained, "expected": exp, "ok": ok})
        for stem, t in truth["rows"].items():   # anomalies of files that were never read
            if t["anomaly"] and _fold(t["anomaly"]) not in NO_ANOMALY and not any(a["ref"] == t["ref"] for a in anomalies):
                witness = (t["expected"] or "") == "valide" or "moin" in _fold(t["anomaly"])
                anomalies.append({"ref": t["ref"], "anomaly": t["anomaly"], "obtained": None,
                                  "expected": "valide_ou_a_verifier" if witness else (t["expected"] or "a_verifier"),
                                  "ok": False})

        def totals(mode: str | None):
            ok = sum((v[mode] if mode else [a + b for a, b in zip(v["imprime"], v["manuscrit"])])[0] for v in stats.values())
            tot = sum((v[mode] if mode else [a + b for a, b in zip(v["imprime"], v["manuscrit"])])[1] for v in stats.values())
            return ok, tot

        ok_all, tot_all = totals(None)
        ok_i, tot_i = totals("imprime")
        ok_m, tot_m = totals("manuscrit")
        passed = [e for e in errors if e["outcome"] == "passee"]
        out.update({
            "matched": matched,
            "fields_read_ok": ok_all, "fields_total": tot_all, "rate": _pct(ok_all, tot_all),
            "rate_imprime": _pct(ok_i, tot_i), "rate_manuscrit": _pct(ok_m, tot_m),
            "rates": [
                {
                    "field": f, "label": LABELS.get(f, f),
                    "imprime": _pct(*stats[f]["imprime"]), "manuscrit": _pct(*stats[f]["manuscrit"]),
                    "all": _pct(stats[f]["imprime"][0] + stats[f]["manuscrit"][0], stats[f]["imprime"][1] + stats[f]["manuscrit"][1]),
                }
                for f in truth["fields"]
            ],
            "errors": errors,
            "errors_passed": len(passed),
            "errors_passed_fields": sorted({e["label"] for e in passed}),
            "anomalies": sorted(anomalies, key=lambda a: a["ref"]),
        })
        return out


@router.get("")
async def reliability():
    return await db_run(compute)


@router.post("/truth")
async def upload_truth(file: UploadFile = File(...)):
    """Import verite_terrain.csv (stored in demo_seed, so it survives restarts)."""
    content = await file.read()
    if not content.strip():
        raise HTTPException(status_code=422, detail="Fichier vide")
    DEMO_SEED_DIR.mkdir(parents=True, exist_ok=True)
    tmp = truth_path() + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(content)
    os.replace(tmp, truth_path())
    parsed = await db_run(load_truth)
    if not parsed:
        os.remove(truth_path())
        raise HTTPException(status_code=422, detail="CSV illisible : aucune ligne exploitable")
    return {"ok": True, "rows": len(parsed["rows"]), "fields": parsed["fields"]}


@router.get("/report.csv")
async def report_csv():
    data = await db_run(compute)
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(["section", "champ", "fichier", "mode", "valeur_ia", "verite_terrain", "resultat",
                "confiance", "taux_imprime", "taux_manuscrit", "taux_global"])
    for r in data.get("rates", []):
        w.writerow(["taux", r["label"], "", "", "", "", "", "", r["imprime"] if r["imprime"] is not None else "",
                    r["manuscrit"] if r["manuscrit"] is not None else "", r["all"] if r["all"] is not None else ""])
    names = {"revue": "Revue", "bloquant": "Bloquant", "passee": "Passée en validé"}
    for e in data.get("errors", []):
        w.writerow(["erreur", e["label"], e["file"], e["mode"], e["read"], e["truth"], names[e["outcome"]],
                    "" if e["confidence"] is None else round(e["confidence"], 2), "", "", ""])
    for a in data.get("anomalies", []):
        w.writerow(["anomalie", a["anomaly"], a["ref"], "", a["obtained"] or "non traité", a["expected"],
                    "OK" if a["ok"] else "Écart", "", "", "", ""])
    return Response(
        content=("﻿" + out.getvalue()).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="rapport_fiabilite.csv"'},
    )
