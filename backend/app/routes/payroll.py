"""Contrôler ma paie avant clôture: compare two payroll journals (.xlsx) and flag abnormal gaps."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import date

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response, StreamingResponse

from app import live
from app import payroll_check as pc
from app import ut_api_v3
from app.routes.export import build_xlsx

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/payroll", tags=["payroll"])

MAX_BYTES = 10 * 1024 * 1024
EXPLAIN_MODEL = "Claude Sonnet 5.5"
SAMPLE_PERIOD = "2026-10"
HEADER = ["Matricule", "Nom", "Prénom", "Brut", "Net à payer", "Prime", "Type de prime", "Date de sortie", "Taux de cotisation", "Jours d'arrêt maladie"]

# (matricule, nom, prénom, brut, net, prime, type de prime, sortie, taux)
_BASE = [
    (1001, "Lambert", "Sophie", 3200, 2490, 0, "", "", 22.0),
    (1002, "Moreau", "Antoine", 2800, 2180, 0, "", "", 22.0),
    (1003, "Petit", "Nadia", 4100, 3190, 150, "Prime d'ancienneté", "", 22.0),
    (1004, "Martin", "Claire", 2750, 2150, 0, "", "", 22.0),
    (1005, "Garcia", "Lucas", 3600, 2800, 0, "", "", 22.0),
    (1006, "Roux", "Emma", 2500, 1950, 0, "", "", 22.0),
    (1007, "Dubois", "Karim", 3300, 2570, 800, "Prime exceptionnelle", "", 22.0),
    (1008, "Fournier", "Léa", 2950, 2300, 0, "", "", 22.0),
    (1009, "Girard", "Paul", 5200, 4010, 0, "", "", 22.0),
    (1010, "Bonnet", "Inès", 2600, 2030, 0, "", "", 22.0),
    (1011, "Lefebvre", "Hugo", 3100, 2410, 0, "", "", 22.0),
    (1012, "Leroy", "Julie", 2540, 1980, 0, "", "", 22.0),
    (1013, "Mercier", "Thomas", 3850, 2990, 0, "", "", 22.0),
    (1014, "Blanc", "Camille", 2700, 2100, 0, "", "", 22.0),
    (1015, "Bernard", "Hugo", 3000, 2340, 0, "", "", 22.0),
    (1016, "Faure", "Chloé", 2880, 2240, 0, "", "", 22.0),
    (1017, "Rousseau", "Maxime", 4400, 3420, 0, "", "", 22.0),
    (1018, "Vincent", "Manon", 2650, 2060, 0, "", "", 22.0),
    (1019, "Muller", "Jules", 3400, 2650, 0, "", "", 22.0),
    (1020, "Henry", "Sarah", 3150, 2450, 0, "", "", 22.0),
]


def _sample_rows(which: str) -> list[list]:
    rows = []
    for mat, nom, pre, brut, net, prime, tprime, sortie, taux in _BASE:
        if which == "previous":
            rows.append([mat, nom, pre, brut, net, prime, tprime, "", taux, 0])
            continue
        sick = {1006: 3, 1011: 5, 1019: 2}.get(mat, 0)
        # October journal: planted anomalies + a few harmless variations
        if mat == 1004:
            net = 3140                                    # net +46 %
        elif mat == 1012:
            sortie = "2026-08-31"                         # left in August, still paid
        elif mat == 1015:
            taux = 24.5                                   # rate changed
        elif mat == 1002:
            net = 2440                                    # +12 %: normal, not flagged
        elif mat == 1018:
            sortie = "2026-10-31"                         # leaves at month end: normal
        rows.append([mat, nom, pre, brut, net, prime, tprime, sortie, taux, sick])
    if which == "current":
        rows.append([1021, "Chevalier", "Ana", 2900, 2260, 0, "", "", 22.0, 0])   # new hire, absent last month
    return rows


def _xlsx(which: str) -> bytes:
    return build_xlsx(HEADER, _sample_rows(which))


@router.get("/sample/{which}.xlsx")
async def sample(which: str):
    if which not in ("current", "previous"):
        raise HTTPException(404, "Journal d'exemple inconnu.")
    name = "journal-paie-2026-10.xlsx" if which == "current" else "journal-paie-2026-09.xlsx"
    return Response(
        _xlsx(which),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _period_start(period: str | None) -> date:
    if period and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
        return date(int(period[:4]), int(period[5:7]), 1)
    today = date.today()
    return date(today.year, today.month, 1)


async def _explain(alerts: list[dict]) -> str:
    """Add the likely explanation to each alert. Returns the source: 'ia' or 'regles'."""
    for a in alerts:
        a["explication"] = pc.fallback_explanation(a)
    if not alerts:
        return "ia"
    try:
        result = await asyncio.wait_for(
            ut_api_v3.chat(model=EXPLAIN_MODEL, prompt=pc.build_prompt(alerts), language="fr-FR"), timeout=90,
        )
        found = pc.parse_explanations(ut_api_v3.extract_chat_text(result))
    except Exception as exc:  # platform error / timeout: keep the rule-based wording
        log.warning("payroll: explanations unavailable: %s", exc)
        return "regles"
    for a in alerts:
        if a["id"] in found:
            a["explication"] = found[a["id"]]
    return "ia" if found else "regles"


async def _run(current: bytes, previous: bytes, period: str | None) -> dict:
    try:
        cur = pc.parse_journal(current, "mois en cours")
        prev = pc.parse_journal(previous, "mois précédent")
    except pc.PayrollError as exc:
        raise HTTPException(422, str(exc)) from exc
    start = _period_start(period)
    alerts = pc.detect(cur, prev, start)
    source = await _explain(alerts)
    by_type = {k: sum(1 for a in alerts if a["type"] == k) for k in pc.TYPES}
    return {
        "period": f"{start.year}-{start.month:02d}",
        "employees_current": len(cur),
        "employees_previous": len(prev),
        "compared": len(set(cur) & set(prev)),
        "alerts": alerts,
        "by_type": by_type,
        "labels": pc.TYPES,
        "employees_flagged": len({a["matricule"] for a in alerts}),
        "explanations_source": source,
    }


async def _read(f: UploadFile, label: str) -> bytes:
    data = await f.read()
    if not data:
        raise HTTPException(422, f"Le fichier « {label} » est vide.")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"Le fichier « {label} » dépasse 10 Mo.")
    return data


@router.post("/check")
async def check(current: UploadFile = File(...), previous: UploadFile = File(...), period: str = Form("")):
    return await _run(await _read(current, "mois en cours"), await _read(previous, "mois précédent"), period)


@router.post("/check-sample")
async def check_sample():
    return await _run(_xlsx("current"), _xlsx("previous"), SAMPLE_PERIOD)


CHECK_STEPS = [
    ("lecture", "Lecture du journal de paie"),
    ("comparaison", "Comparaison avec le mois précédent"),
    ("detection", "Détection des écarts"),
    ("redaction", "Rédaction de l'analyse"),
]


async def _check_events(cur_b: bytes, prev_b: bytes, period: str | None):
    """Live version of the check: each step is announced, then the explanations are written word by word."""
    yield live.sse({"type": "steps", "steps": [{"id": i, "label": l} for i, l in CHECK_STEPS]})
    try:
        yield live.step("lecture", "active")
        cur = pc.parse_journal(cur_b, "mois en cours")
        prev = pc.parse_journal(prev_b, "mois précédent")
        await live.pause()
        yield live.step("lecture", "done")

        yield live.step("comparaison", "active")
        start = _period_start(period)
        compared = len(set(cur) & set(prev))
        await live.pause()
        yield live.step("comparaison", "done")

        yield live.step("detection", "active")
        alerts = pc.detect(cur, prev, start)
        await live.pause()
        yield live.step("detection", "done")

        yield live.step("redaction", "active")
        source = "ia"
        async for item in live.with_pings(_explain(alerts)):
            if isinstance(item, live.Done):
                source = item.value
            else:
                yield item
        yield live.step("redaction", "done")
    except pc.PayrollError as exc:
        yield live.sse({"type": "error", "message": str(exc)})
        return
    except Exception as exc:  # unexpected
        log.exception("payroll stream failed")
        yield live.sse({"type": "error", "message": "Le contrôle a échoué. Réessayez dans un instant."})
        del exc
        return

    texts = {a["id"]: a["explication"] for a in alerts}
    by_type = {k: sum(1 for a in alerts if a["type"] == k) for k in pc.TYPES}
    yield live.sse({"type": "result", "result": {
        "period": f"{start.year}-{start.month:02d}",
        "employees_current": len(cur), "employees_previous": len(prev), "compared": compared,
        "alerts": [{**a, "explication": ""} for a in alerts],
        "by_type": by_type, "labels": pc.TYPES,
        "employees_flagged": len({a["matricule"] for a in alerts}),
        "explanations_source": source,
    }})
    for a in alerts:
        async for chunk in live.words("explain", "id", texts[a["id"]], a["id"]):
            yield chunk
    yield live.sse({"type": "done"})


@router.post("/check-stream")
async def check_stream(
    current: UploadFile | None = File(None), previous: UploadFile | None = File(None),
    period: str = Form(""), sample: bool = Form(False),
):
    if sample:
        cur_b, prev_b, period = _xlsx("current"), _xlsx("previous"), SAMPLE_PERIOD
    else:
        if current is None or previous is None:
            raise HTTPException(422, "Déposez les deux journaux de paie.")
        cur_b, prev_b = await _read(current, "mois en cours"), await _read(previous, "mois précédent")
    return StreamingResponse(
        _check_events(cur_b, prev_b, period), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


# ── Réponse salarié & anomalies DSN ─────────────────────────────────────────
import json
import os

from pydantic import BaseModel, Field

from app.routes.documents import mask_nir_text

LOCAL_MODEL = "Understand AI"   # runs on UT's own servers: preferred, these texts hold personal data


async def _ai_json(prompt: str, opener: str) -> tuple[object, str, str]:
    """Ask the model for JSON. Understand AI first (personal data), Claude as a fallback.

    Returns (parsed JSON, model label, kind 'local'|'cloud')."""
    last: Exception | None = None
    for label, kind, secret in ((LOCAL_MODEL, "local", os.environ.get("UT_ENCRYPTION_SECRET", "")), (EXPLAIN_MODEL, "cloud", None)):
        try:
            result = await asyncio.wait_for(
                ut_api_v3.chat(model=label, prompt=prompt, language="fr-FR", secret=secret), timeout=120,
            )
            text = ut_api_v3.extract_chat_text(result)
            m = re.search(r"\[.*\]" if opener == "[" else r"\{.*\}", text, re.S)
            if m:
                return json.loads(m.group(0)), label, kind
            last = ValueError("réponse sans JSON")
        except Exception as exc:
            last = exc
            log.warning("payroll: %s failed: %s", label, exc)
    raise HTTPException(502, "L'IA n'a pas pu produire de réponse exploitable. Réessayez dans un instant.") from last


class EmployeeIn(BaseModel):
    current: str = Field(min_length=10, max_length=30000)
    previous: str = Field(default="", max_length=30000)
    question: str = Field(default="Pourquoi mon net a baissé ?", min_length=3, max_length=500)


def _s(v) -> str:
    return str(v).strip() if v is not None else ""


@router.post("/employee-answer")
async def employee_answer(body: EmployeeIn):
    prev = mask_nir_text(body.previous.strip())
    prompt = (
        "Tu es gestionnaire de paie expert (France). Un salarié pose une question sur son bulletin.\n"
        f"Question du salarié : {body.question.strip()}\n\n"
        f"BULLETIN DU MOIS :\n{mask_nir_text(body.current.strip())}\n\n"
        + (f"BULLETIN DU MOIS PRÉCÉDENT :\n{prev}\n\n" if prev else "Aucun bulletin précédent n'est fourni.\n\n")
        + "Compare les lignes (brut, cotisations, primes, absences, net à payer…) et réponds UNIQUEMENT par un objet JSON :\n"
        '{"cause_principale": "une phrase", '
        '"analyse": [{"element": "ligne du bulletin", "mois_precedent": "valeur ou —", "mois_en_cours": "valeur", "impact": "effet sur le net"}], '
        '"points_a_verifier": ["vérification utile pour la gestionnaire"], '
        '"reponse": "message prêt à envoyer au salarié : vouvoiement, clair, sans jargon, avec les chiffres utiles, signé « Votre gestionnaire paie »"}\n'
        "N'invente aucun chiffre absent des bulletins. Si une information manque, dis-le dans points_a_verifier."
    )
    data, model, kind = await _ai_json(prompt, "{")
    if not isinstance(data, dict) or not _s(data.get("reponse")):
        raise HTTPException(502, "L'IA n'a pas produit de réponse exploitable. Réessayez dans un instant.")
    analyse = [
        {k: _s(x.get(k)) for k in ("element", "mois_precedent", "mois_en_cours", "impact")}
        for x in (data.get("analyse") or []) if isinstance(x, dict)
    ]
    return {
        "cause": _s(data.get("cause_principale")),
        "analyse": analyse,
        "points": [_s(p) for p in (data.get("points_a_verifier") or []) if _s(p)],
        "reponse": _s(data.get("reponse")),
        "model": model, "kind": kind,
    }


class DsnIn(BaseModel):
    text: str = Field(min_length=10, max_length=30000)


@router.post("/dsn-explain")
async def dsn_explain(body: DsnIn):
    prompt = (
        "Tu es expert DSN (Déclaration Sociale Nominative, France). Voici un bilan d'anomalies / compte rendu de contrôle collé par une gestionnaire de paie.\n"
        "Pour CHAQUE anomalie, explique-la en clair, indique la correction concrète à faire dans le logiciel de paie ou le dossier, "
        "et précise si elle est bloquante (rejet de la déclaration) ou non. Si le texte indique lui-même « bloquant » ou « non bloquant », respecte-le.\n"
        'Réponds UNIQUEMENT par un tableau JSON : [{"reference": "code ou rubrique cités, sinon —", "resume": "anomalie en quelques mots", '
        '"explication": "explication claire en 1 à 2 phrases", "correction": "action à faire", "bloquant": true}]. '
        "N'invente pas d'anomalies absentes du texte.\n\n"
        f"BILAN :\n{mask_nir_text(body.text.strip())}"
    )
    data, model, kind = await _ai_json(prompt, "[")
    items = [
        {"reference": _s(x.get("reference")) or "—", "resume": _s(x.get("resume")), "explication": _s(x.get("explication")),
         "correction": _s(x.get("correction")), "bloquant": bool(x.get("bloquant")),
         "severity": "bloquant" if x.get("bloquant") else "a_verifier"}
        for x in (data if isinstance(data, list) else []) if isinstance(x, dict) and _s(x.get("explication"))
    ]
    if not items:
        raise HTTPException(422, "Aucune anomalie n'a pu être identifiée dans ce texte.")
    blocking = sum(1 for i in items if i["bloquant"])
    return {"items": items, "blocking": blocking, "stats": {"total": len(items), "bloquantes": blocking, "a_verifier": len(items) - blocking},
            "model": model, "kind": kind}


# ── Synthèse de clôture pour le client ──────────────────────────────────────

def _closing_prompt(client: str, start: date, stats: dict, alerts: list[dict]) -> str:
    months = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
    # Employees are referred to by matricule only (the client knows them), never by name.
    points = [{"type": a["label"], "matricule": a["matricule"], "constat": a["detail"]} for a in alerts]
    return (
        "Tu es gestionnaire de paie chez HR Path (paie externalisée). Rédige le mail de clôture mensuelle à envoyer au client "
        f"« {client} » pour la paie de {months[start.month - 1]} {start.year}.\n"
        f"Chiffres du mois (à reprendre tels quels, sans rien inventer) : {json.dumps(stats, ensure_ascii=False)}\n"
        f"Écarts détectés au contrôle avant clôture : {json.dumps(points, ensure_ascii=False) if points else 'aucun'}\n\n"
        "Le mail doit contenir, dans cet ordre : une phrase d'introduction ; l'effectif (effectif du mois, et évolution par rapport au mois précédent) ; "
        "les entrées et les sorties ; les arrêts maladie du mois (nombre de salariés et jours) ; les points d'attention (un par écart, par matricule, "
        "ton factuel et rassurant) ; les actions demandées au client, concrètes (par exemple confirmer une date de sortie, valider une prime) avec un délai "
        "avant clôture ; une formule de politesse. Vouvoiement, clair, concis, listes à puces pour les chiffres et les points. "
        "Signature : « Votre gestionnaire paie, HR Path ». Texte brut pour un mail : pas de Markdown, pas de gras.\n"
        'Réponds UNIQUEMENT par un objet JSON : {"objet": "objet du mail", "corps": "texte complet du mail"}'
    )


@router.post("/closing-summary")
async def closing_summary(
    current: UploadFile | None = File(None), previous: UploadFile | None = File(None),
    period: str = Form(""), client: str = Form("votre société"), sample: bool = Form(False),
):
    if sample:
        cur_b, prev_b, period = _xlsx("current"), _xlsx("previous"), SAMPLE_PERIOD
    else:
        if current is None or previous is None:
            raise HTTPException(422, "Déposez les deux journaux de paie.")
        cur_b, prev_b = await _read(current, "mois en cours"), await _read(previous, "mois précédent")
    return await _closing_work(cur_b, prev_b, period, client)


async def _closing_work(cur_b: bytes, prev_b: bytes, period: str, client: str) -> dict:
    try:
        cur = pc.parse_journal(cur_b, "mois en cours")
        prev = pc.parse_journal(prev_b, "mois précédent")
    except pc.PayrollError as exc:
        raise HTTPException(422, str(exc)) from exc
    start = _period_start(period)
    stats = pc.closing_stats(cur, prev, start)
    alerts = pc.detect(cur, prev, start)
    client = client.strip()[:80] or "votre société"
    data, model, kind = await _ai_json(_closing_prompt(client, start, stats, alerts), "{")
    if not isinstance(data, dict) or not _s(data.get("corps")):
        raise HTTPException(502, "L'IA n'a pas produit de mail exploitable. Réessayez dans un instant.")
    return {
        "period": f"{start.year}-{start.month:02d}",
        "stats": stats,
        "alerts": [{"label": a["label"], "salarie": a["salarie"], "matricule": a["matricule"], "detail": a["detail"]} for a in alerts],
        "objet": _s(data.get("objet")) or f"Clôture de paie {start.month:02d}/{start.year}",
        "corps": _s(data.get("corps")).replace("**", ""),
        "model": model, "kind": kind,
    }


# ── Live (streamed) versions: steps, then the text written word by word ──────

@router.post("/employee-answer-stream")
async def employee_answer_stream(body: EmployeeIn):
    steps = [("lecture", "Lecture du bulletin"),
             ("comparaison", "Comparaison avec le mois précédent" if body.previous.strip() else "Analyse des lignes du bulletin"),
             ("redaction", "Rédaction de la réponse")]
    return live.stream_response(live.run_stream(
        steps, employee_answer(body), lambda r: ({**r, "reponse": ""}, [({"field": "reponse"}, r["reponse"])])))


@router.post("/dsn-explain-stream")
async def dsn_explain_stream(body: DsnIn):
    steps = [("lecture", "Lecture du bilan"), ("anomalies", "Identification des anomalies"), ("redaction", "Rédaction des explications")]

    def split(r: dict):
        items = [{**i, "explication": "", "correction": ""} for i in r["items"]]
        chunks = []
        for n, i in enumerate(r["items"]):
            chunks.append(({"index": n, "field": "explication"}, i["explication"]))
            chunks.append(({"index": n, "field": "correction"}, i["correction"]))
        return {**r, "items": items}, chunks

    return live.stream_response(live.run_stream(steps, dsn_explain(body), split))


@router.post("/closing-summary-stream")
async def closing_summary_stream(
    current: UploadFile | None = File(None), previous: UploadFile | None = File(None),
    period: str = Form(""), client: str = Form("votre société"), sample: bool = Form(False),
):
    if sample:
        cur_b, prev_b, period = _xlsx("current"), _xlsx("previous"), SAMPLE_PERIOD
    else:
        if current is None or previous is None:
            raise HTTPException(422, "Déposez les deux journaux de paie.")
        cur_b, prev_b = await _read(current, "mois en cours"), await _read(previous, "mois précédent")
    steps = [("lecture", "Lecture des journaux de paie"), ("calcul", "Calcul des chiffres du mois"), ("redaction", "Rédaction du mail")]
    return live.stream_response(live.run_stream(
        steps, _closing_work(cur_b, prev_b, period, client), lambda r: ({**r, "corps": ""}, [({"field": "corps"}, r["corps"])])))
