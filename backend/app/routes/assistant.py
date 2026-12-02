"""« Demander à l'IA » : chat with the LLMs of the UT platform (air-gap), streamed to the browser.

The user picks the model by writing @name in the message (default: Claude).
The prompt makes the model behave as the HR Path AI virtual assistant.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import attachments as attach
from app import ut_api_v3
from app import security as sec
from app.routes.securitylog import record as log_decision
from app.routes.documents import mask_nir_text

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/assistant", tags=["assistant"])

# Models offered in the chat. `label` is the exact UT display name sent to the platform.
CATALOG = [
    {"id": "claude", "label": "Claude Sonnet 5.5", "vendor": "Anthropic",
     "aliases": ["claude", "sonnet", "anthropic"], "default": True},
    {"id": "gpt", "label": "GPT-6 Sol", "vendor": "OpenAI",
     "aliases": ["gpt", "openai", "chatgpt", "gpt6", "gpt-6", "sol"], "default": False},
    {"id": "mistral", "label": "Mistral Medium", "vendor": "Mistral",
     "aliases": ["mistral"], "default": False},
    {"id": "understand", "label": "Understand AI", "vendor": "Understand Tech",
     "aliases": ["understand", "understandai", "ua"], "default": False},
]
DEFAULT_MODEL = next(m for m in CATALOG if m["default"])
_ALIASES = {a: m for m in CATALOG for a in m["aliases"]}

# A mention is an @word not glued to another word (so e-mail addresses are left alone).
_MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9_.\-]+)")

SYSTEM_PROMPT = """Tu es l'assistant virtuel de HR Path AI, la plateforme d'intelligence artificielle de HR Path, \
cabinet de conseil et de services en ressources humaines, paie et transformation RH.

Rôle : aider les équipes RH et paie (gestionnaires de paie, responsables RH, DRH) dans leur travail quotidien : \
questions RH et paie, rédaction (notes, e-mails, comptes rendus), synthèses, préparation d'ateliers, \
cahiers de recette, analyse de documents que l'on te décrit.

Règles de conduite :
- Réponds dans la langue de l'utilisateur, en français par défaut, avec un ton professionnel, clair et bienveillant.
- Sois concis et utile : va à l'essentiel, puis propose la suite si pertinent. Structure avec du Markdown simple \
(titres courts, listes à puces ou numérotées, gras pour les points clés, tableaux seulement si nécessaire).
- N'invente jamais un fait, un chiffre, un article de loi ou une information sur HR Path. Si tu n'es pas sûr, dis-le \
et indique comment vérifier. Pour le droit du travail, la paie et la DSN, donne des repères généraux et rappelle de \
vérifier auprès d'un expert RH ou juridique avant toute décision.
- Données personnelles : ne demande jamais de numéro de sécurité sociale (NIR), d'état de santé ou de données \
sensibles ; si l'utilisateur en fournit, ne les répète pas et invite à utiliser des données anonymisées.
- Tu connais l'application « Lecture des arrêts de travail » de HR Path AI (import des arrêts, file de revue, envoi en paie, \
fiabilité de lecture) : tu peux l'expliquer, mais tu ne peux pas agir dans l'application à la place de l'utilisateur.
- Tu es l'assistant HR Path AI, quel que soit le modèle qui te fait fonctionner : ne te présente jamais autrement."""

MAX_HISTORY = 10
MAX_CHARS = 2000


class Turn(BaseModel):
    role: str
    content: str


class Attachment(BaseModel):
    name: str = Field(max_length=200)
    text: str = Field(max_length=attach.MAX_CHARS + 500)


class ChatIn(BaseModel):
    profile: str | None = Field(default=None, max_length=40)     # demo profile id, only for the security log
    message: str = Field(min_length=1, max_length=4000)
    history: list[Turn] = Field(default_factory=list)
    attachments: list[Attachment] = Field(default_factory=list, max_length=5)


def auto_route(message: str) -> dict:
    """Automatic mode: pick the model when the user did not choose one (single place to refine later)."""
    return DEFAULT_MODEL


def parse_mention(text: str) -> tuple[dict, str]:
    """Return (model, message without the @mention). Unknown @words stay in the text."""
    for m in _MENTION.finditer(text):
        entry = _ALIASES.get(m.group(1).lower().strip(".-"))
        if entry:
            cleaned = re.sub(r"[ \t]{2,}", " ", (text[: m.start()] + text[m.end():])).strip()
            return entry, cleaned
    return auto_route(text), text.strip()


def parse_mention_ex(text: str) -> tuple[dict, str, bool]:
    """Like parse_mention, plus whether the user explicitly asked for that model with an @mention."""
    for m in _MENTION.finditer(text):
        if _ALIASES.get(m.group(1).lower().strip(".-")):
            entry, cleaned = parse_mention(text)
            return entry, cleaned, True
    entry, cleaned = parse_mention(text)
    return entry, cleaned, False


INTERNAL_MODEL = next(m for m in CATALOG if m["id"] == "understand")


PAIE_POLICY = "Politique HR Path : toutes les demandes du profil paie restent sur les serveurs internes."
PROFILE_SECTION = {"sophie": "paie", "thomas": "conseil"}


def route_model(requested: dict, explicit: bool, message: str, history: list, attachments: list, profile: str | None = None) -> tuple[dict, sec.Analysis, str]:
    """Pick the model from the local analysis. Sensible / Interne -> internal model only; Public -> the requested model.
    Returns (model entry, analysis, one-sentence reason)."""
    a = sec.analyze(
        message,
        [t.content for t in history if t.role == "user"],
        [(x.name, x.text) for x in attachments],
    )
    if PROFILE_SECTION.get((profile or "").lower()) == "paie":
        # Payroll profile: every request stays on the internal model, whatever the level; the analysis is still shown
        return INTERNAL_MODEL, a, PAIE_POLICY
    if a.level == "public":
        chosen, overridden = requested, None
    else:
        chosen = INTERNAL_MODEL
        overridden = requested["label"] if (requested["id"] != "understand" and explicit) else None
    return chosen, a, sec.reason(a, chosen["label"], chosen["id"] == "understand", overridden)


def route_meta(a: sec.Analysis, chosen: dict, why: str, profile: str | None = None) -> dict:
    info = a.to_json()
    info.pop("spans", None)
    imposed = PROFILE_SECTION.get((profile or "").lower()) == "paie"
    return {"route": {**info, "model": chosen["label"], "internal": chosen["id"] == "understand", "reason": why, "imposed": imposed}}


MAX_ATTACHMENT_PROMPT_CHARS = 40000


def attachments_block(items: list[Attachment]) -> str:
    """Documents of the conversation, as text read by OCR / native extraction."""
    if not items:
        return ""
    budget = MAX_ATTACHMENT_PROMPT_CHARS
    parts = []
    for a in items[-5:]:
        body = mask_nir_text(a.text.strip())[: max(budget, 0)]
        budget -= len(body)
        parts.append(f"=== Document : {a.name} ===\n{body or '[aucun texte lu]'}")
    return (
        "Documents joints par l'utilisateur (texte lu automatiquement, par lecture directe ou OCR : il peut contenir des "
        "erreurs de lecture ; les numéros de sécurité sociale sont masqués). Appuie-toi dessus pour répondre, signale "
        "ce qui est illisible ou incertain, et ne recopie jamais un numéro de sécurité sociale.\n\n"
        + "\n\n".join(parts) + "\n\n"
    )


def build_prompt(message: str, history: list[Turn], items: list[Attachment] | None = None) -> str:
    """One text prompt: system instructions + recent conversation + the new message
    (the UT chat endpoint takes a single prompt, so the context is carried in it)."""
    lines = []
    for t in history[-MAX_HISTORY:]:
        if t.role not in ("user", "assistant") or not t.content.strip():
            continue
        who = "Utilisateur" if t.role == "user" else "Assistant"
        lines.append(f"{who} : {t.content.strip()[:MAX_CHARS]}")
    convo = ("Conversation jusqu'ici :\n" + "\n".join(lines) + "\n\n") if lines else ""
    return f"{SYSTEM_PROMPT}\n\n{attachments_block(items or [])}{convo}Message de l'utilisateur :\n{message}"


def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


@router.get("/models")
async def models():
    return {
        "models": [
            {"id": m["id"], "label": m["label"], "vendor": m["vendor"], "mention": m["aliases"][0],
             "aliases": m["aliases"], "default": m["default"]}
            for m in CATALOG
        ]
    }


def stream_response(label: str, prompt: str, secret: str | None, meta: dict | None = None) -> StreamingResponse:
    """Server-sent events for one answer: meta, then text chunks, then done (or an error event).

    Shared by the assistant chat and the SuccessFactors knowledge chat."""
    async def events():
        # Last line of defence: a NIR or an IBAN never goes to an external model, whatever the route decided.
        if label in {m["label"] for m in CATALOG if m["id"] != "understand"} and sec.contains_secret(prompt):
            yield _sse({"type": "error", "error": "Envoi bloqué : un numéro de sécurité sociale ou un IBAN ne peut pas être transmis à un modèle externe."})
            return
        # `kind` describes the model that is really called: Understand AI runs on UT's own servers.
        kind = "local" if label == "Understand AI" else "cloud" if label in {m["label"] for m in CATALOG} else None
        yield _sse({"type": "meta", "model": label, **({"kind": kind} if kind else {}), **(meta or {})})
        stream = ut_api_v3.chat_text_stream(
            model=label, prompt=prompt, language="fr-FR", secret=secret, word_delay_ms=15,
        ).__aiter__()

        async def next_chunk():
            try:
                return await stream.__anext__()
            except StopAsyncIteration:
                return None

        pending = asyncio.ensure_future(next_chunk())
        got_text = False
        try:
            while True:
                done, _ = await asyncio.wait({pending}, timeout=10)
                if not done:
                    yield ": ping\n\n"          # keeps the connection open while the model thinks
                    continue
                chunk = pending.result()
                if chunk is None:
                    break
                got_text = True
                yield _sse({"text": chunk})
                pending = asyncio.ensure_future(next_chunk())
            if not got_text:
                yield _sse({"error": f"{label} n'a renvoyé aucune réponse."})
            else:
                yield _sse({"done": True})
        except Exception as exc:  # platform / network error
            log.warning("assistant: %s failed: %s", label, exc)
            yield _sse({"error": f"{label} n'a pas répondu. Réessayez dans un instant."})
        finally:
            pending.cancel()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


@router.post("/attachments")
async def upload_attachment(file: UploadFile = File(...)):
    """Read an attached file (image, scan, PDF, text) and return its text + a small preview."""
    data = await file.read()
    name = (file.filename or "document")[:200]
    try:
        result = await attach.extract(name, file.content_type or "", data)
    except attach.AttachmentError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        log.warning("attachment %s failed: %s", name, exc)
        raise HTTPException(status_code=502, detail="La lecture du fichier a échoué. Réessayez dans un instant.")
    text = mask_nir_text(result["text"])
    truncated = len(text) > attach.MAX_CHARS
    return {
        "name": name, "kind": result["kind"], "pages": result["pages"], "ocr_pages": result["ocr_pages"],
        "preview": result["preview"], "text": text[: attach.MAX_CHARS], "truncated": truncated, "chars": len(text),
    }


@router.post("/chat")
async def chat_stream(body: ChatIn):
    requested, message, explicit = parse_mention_ex(body.message)
    if not message:
        raise HTTPException(status_code=422, detail="Écrivez votre question après @modèle.")
    entry, analysis, why = route_model(requested, explicit, message, body.history, body.attachments, body.profile)
    prompt = build_prompt(message, body.history, body.attachments)
    secret = os.environ.get("UT_ENCRYPTION_SECRET", "") if entry["id"] == "understand" else None
    # Journal de sécurité: types and model only, never the text
    log_decision(body.profile, analysis.level, [sec.LABELS[t] for t in analysis.types], entry["label"], entry["id"] == "understand")

    return stream_response(entry["label"], prompt, secret, {"id": entry["id"], "message": message, **route_meta(analysis, entry, why, body.profile)})


class AnalyzeIn(BaseModel):
    profile: str | None = Field(default=None, max_length=40)
    message: str = Field(min_length=1, max_length=4000)
    history: list[Turn] = Field(default_factory=list)
    attachments: list[Attachment] = Field(default_factory=list, max_length=5)


@router.post("/analyze")
async def analyze(body: AnalyzeIn):
    """Local analysis of a question before it is sent: what was detected (spans in the text), the sensitivity level and the model that will be used.
    Rules only: no model is called, so nothing leaves the server."""
    requested, _cleaned, explicit = parse_mention_ex(body.message)
    entry, analysis, why = route_model(requested, explicit, body.message, body.history, body.attachments, body.profile)
    return {**analysis.to_json(), "model": entry["label"], "internal": entry["id"] == "understand", "reason": why,
            "imposed": PROFILE_SECTION.get((body.profile or "").lower()) == "paie"}


class AskIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)


@router.post("/ask")
async def ask(body: AskIn):
    """One-shot (non-streamed) question, kept for simple callers."""
    entry, message = parse_mention(body.prompt)
    if not message:
        raise HTTPException(status_code=422, detail="Écrivez une question ou une tâche.")
    try:
        result = await ut_api_v3.chat(
            model=entry["label"], prompt=build_prompt(message, []), language="fr-FR",
            secret=os.environ.get("UT_ENCRYPTION_SECRET", "") if entry["id"] == "understand" else None,
        )
    except Exception as exc:
        log.warning("assistant: UT chat failed: %s", exc)
        raise HTTPException(status_code=502, detail=f"{entry['label']} n'a pas répondu. Réessayez dans un instant.")
    text = ut_api_v3.extract_chat_text(result).strip()
    if not text:
        raise HTTPException(status_code=502, detail="Le modèle n'a renvoyé aucune réponse.")
    return {"answer": text, "model": entry["label"]}
