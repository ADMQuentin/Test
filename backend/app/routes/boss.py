"""Interroger le BOSS et les conventions: payroll rules answered only from official sources, with the article cited.

The model is Perplexity (through the Understand Tech API). The gateway has no domain filter, so the restriction to the
five official sites is enforced twice: in the prompt, and in code (every cited link is checked against the allow-list,
and an answer left without any valid source is replaced by the refusal)."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import live, ut_api_v3

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/boss", tags=["boss"])

MODEL = "Perplexity Sonar Pro"
ALLOWED_DOMAINS = ["legifrance.gouv.fr", "boss.gouv.fr", "code.travail.gouv.fr", "urssaf.fr", "service-public.fr"]
REFUSAL = "Je ne trouve pas cette règle dans les sources officielles."

SOURCES = {
    "boss": "BOSS (Bulletin officiel de la Sécurité sociale)",
    "syntec": "Syntec (IDCC 1486)",
    "metallurgie": "Métallurgie (IDCC 3248)",
    "commerce": "Commerce de détail et de gros à prédominance alimentaire (IDCC 2216)",
    "hcr": "Hôtels, cafés, restaurants (IDCC 1979)",
}


def _allowed(url: str) -> bool:
    try:
        u = urlparse(url.strip())
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS)


class Turn(BaseModel):
    question: str = Field(max_length=1000)
    regle: str = Field(default="", max_length=2000)


class AskIn(BaseModel):
    source: str
    question: str = Field(min_length=3, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=8)


def _prompt(source_id: str, question: str, history: list[Turn]) -> str:
    label = SOURCES[source_id]
    if source_id == "boss":
        scope = ("Source choisie : le BOSS. Cherche d'abord dans le BOSS (boss.gouv.fr), puis, si besoin, dans le Code de la sécurité sociale "
                 "sur legifrance.gouv.fr ou sur urssaf.fr.")
    else:
        scope = (f"Source choisie : la convention collective {label}. Cherche EN PRIORITÉ dans le texte de cette convention sur legifrance.gouv.fr, "
                 "puis dans le Code du travail (legifrance.gouv.fr ou code.travail.gouv.fr) pour comparer.")
    past = "".join(f"- Question précédente : {t.question}\n  Règle donnée : {t.regle}\n" for t in history[-4:])
    return (
        "Tu es un assistant de paie pour des gestionnaires de paie en France. Tu réponds UNIQUEMENT à partir de sources officielles.\n"
        f"{scope}\n"
        "Cherche uniquement sur ces sites : " + ", ".join(ALLOWED_DOMAINS) + ". N'utilise aucun autre site, aucun blog, aucun forum.\n"
        "Ne propose JAMAIS une règle sans source officielle. Si aucune source officielle ne répond, mets \"trouve\": false.\n"
        + (f"Conversation en cours (la question actuelle peut y faire référence) :\n{past}\n" if past else "")
        + f"QUESTION : {question.strip()}\n\n"
        "Réponds UNIQUEMENT par un objet JSON, sans texte autour :\n"
        '{"trouve": true, "regle": "deux ou trois phrases claires", "conditions": ["ancienneté, statut, carence, plafonds… liste courte"], '
        '"exemple": {"formule": "formule utilisée", "resultat": "résultat chiffré"} ou null si un exemple n\'est pas pertinent, '
        '"plus_favorable": {"reponse": "Oui" ou "Non" ou "Sans objet", "phrase": "une phrase"}, '
        '"sources": [{"texte": "nom du texte", "article": "numéro d\'article", "url": "https://page officielle exacte consultée"}]}\n'
        "Chaque source doit avoir l'URL réelle de la page officielle que tu as consultée. N'invente aucun lien ni aucun article."
    )


def _parse(text: str) -> dict | None:
    text = re.sub(r"```(?:json)?", "", text)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _s(v) -> str:
    return str(v).strip() if v is not None else ""


@router.post("/ask")
async def ask(body: AskIn):
    if body.source not in SOURCES:
        raise HTTPException(422, "Source inconnue.")
    data: dict | None = None
    for _ in range(2):
        try:
            result = await asyncio.wait_for(
                ut_api_v3.chat(model=MODEL, prompt=_prompt(body.source, body.question, body.history), language="fr-FR", enable_web_search=True),
                timeout=120,
            )
        except Exception as exc:
            log.warning("boss: search failed: %s", exc)
            continue
        data = _parse(ut_api_v3.extract_chat_text(result))
        if data is not None:
            break
    if data is None:
        raise HTTPException(502, "La recherche n'a pas abouti. Réessayez dans un instant.")

    sources = []
    for s in data.get("sources") or []:
        if isinstance(s, dict) and _allowed(_s(s.get("url"))) and _s(s.get("texte")):
            sources.append({"texte": _s(s["texte"]), "article": _s(s.get("article")), "url": _s(s["url"])})
    if not data.get("trouve") or not _s(data.get("regle")) or not sources:
        return {"found": False, "message": REFUSAL, "source_label": SOURCES[body.source]}

    ex = data.get("exemple")
    exemple = {"formule": _s(ex.get("formule")), "resultat": _s(ex.get("resultat"))} if isinstance(ex, dict) and _s(ex.get("formule")) else None
    pf = data.get("plus_favorable") if isinstance(data.get("plus_favorable"), dict) else {}
    return {
        "found": True,
        "source_label": SOURCES[body.source],
        "regle": _s(data["regle"]),
        "conditions": [_s(c) for c in (data.get("conditions") or []) if _s(c)][:8],
        "exemple": exemple,
        "plus_favorable": {"reponse": _s(pf.get("reponse")) or "Sans objet", "phrase": _s(pf.get("phrase"))},
        "sources": sources[:8],
    }


@router.post("/ask-stream")
async def ask_stream(body: AskIn):
    """Live version: search, source check, then the rule written word by word."""
    if body.source not in SOURCES:
        raise HTTPException(422, "Source inconnue.")
    steps = [("recherche", "Recherche dans les sources officielles"), ("sources", "Vérification des sources citées"), ("redaction", "Rédaction de la réponse")]

    def split(r: dict):
        if r.get("found"):
            return {**r, "regle": ""}, [({"field": "regle"}, r["regle"])]
        return {**r, "message": ""}, [({"field": "message"}, r["message"])]

    return live.stream_response(live.run_stream(steps, ask(body), split, wait_step=0))
