"""Planner: asks Claude for a strict JSON plan, validates it with pydantic, and asks again once with the error.

The model never describes a layout; it only fills the content of the twelve slide types."""
from __future__ import annotations

import asyncio
import json
import logging

from pydantic import ValidationError

import anthropic

from app.claude_examples import _with_identity, get_client
from app.ut_usage import increment_prompt
from app.presentation import json_repair, plan_schema as ps

log = logging.getLogger(__name__)

# Claude, called directly (user's decision): faster and more reliable on strict JSON than the in-house model.
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 16000         # thinking + a 14-slide plan
THINKING_BUDGET = 4000     # extended reasoning before writing the plan
TOOL_NAME = "enregistrer_plan"


class PlanError(Exception):
    pass


def build_prompt(report: str, wishes: str) -> str:
    return (
        "Tu prépares le plan d'une présentation de restitution d'atelier pour HR Path (conseil RH et SIRH), à partir du compte rendu ci-dessous.\n"
        "RÈGLES :\n"
        "- Réponds par UN SEUL objet JSON strict (guillemets doubles, pas de virgule finale), sans aucun texte avant ou après, sans bloc Markdown. "
        "Ta réponse commence par le caractère { et se termine par }.\n"
        "- À l'intérieur d'un texte, n'utilise jamais de guillemet double (écris « ainsi ») et ne fais aucun retour à la ligne. N'oublie aucune virgule entre deux éléments d'une liste.\n"
        "- Le JSON respecte exactement ce format (champ `type` de chaque slide parmi : " + ", ".join(ps.SLIDE_TYPES) + "). N'ajoute aucun autre champ :\n"
        f"{ps.describe()}\n"
        "- N'invente AUCUNE information absente du compte rendu : si une donnée manque, écris « à compléter ».\n"
        f"- Français professionnel. Une idée par puce ({ps.BULLET_CHARS} caractères maximum). Titres courts ({ps.TITLE_MAX} caractères maximum).\n"
        "- Dates : écris-les au format AAAA-MM-JJ (ou AAAA-MM), en déduisant l'année du contexte du compte rendu (par exemple la date de l'atelier) ; écris « à compléter » seulement si la date est vraiment absente.\n"
        "- `notes` : notes du présentateur, rédigées comme des phrases à dire à l'oral.\n"
        "- Tu ne décris jamais de mise en page (ni position, ni couleur, ni taille) : tu choisis seulement le `type` de chaque slide et son contenu.\n"
        f"- Limites : {ps.BULLETS_MAX} puces, {ps.TABLE_ROWS_MAX} lignes de tableau, {ps.BOXES_MAX} boîtes, {ps.STEPS_MAX} étapes, "
        f"{ps.SYSTEMS_MAX} systèmes, {ps.RISKS_MAX} risques, {ps.WORK_PACKAGES_MAX} lots.\n"
        "- Tableaux : aucun statut si le document n'en donne pas. N'invente jamais de statut (champ `statuts` vide ou omis).\n"
        "- Commence par une slide `couverture` et termine par une slide `merci`. Choisis uniquement les types utiles au contenu. Vise 8 à 14 slides sauf demande contraire.\n\n"
        f"PLAN DEMANDÉ / CONSIGNES : {wishes.strip() or 'aucune : propose un plan de restitution cohérent.'}\n\n"
        + (f"COMPTE RENDU D'ATELIER :\n\"\"\"\n{report}\n\"\"\"\n" if report.strip() else
           "AUCUN DOCUMENT FOURNI : construis le plan uniquement à partir de la demande ci-dessus. N'invente aucun fait, chiffre, nom ni date : "
           "écris « à compléter » pour tout ce que la demande ne donne pas, et fais un plan de structure que l'utilisateur complétera.\n")
    )


def _parse(text: str) -> tuple[dict, bool]:
    """(plan object, repaired). Strict JSON first; otherwise a repair pass (fences, missing commas, stray quotes, cut-off answer)."""
    if "{" not in text:
        raise PlanError(f"la réponse ne contient aucun objet JSON (elle commence par : « {text.strip()[:120]} »)")
    try:
        data, repaired = json_repair.loads(text.strip())
    except json.JSONDecodeError as exc:
        near = text[max(exc.pos - 60, 0): exc.pos + 60].replace("\n", " ")
        raise PlanError(f"JSON invalide, même après réparation : {exc.msg} (colonne {exc.colno}), près de : « {near} »") from exc
    if not isinstance(data, dict):
        raise PlanError("la racine du JSON doit être un objet")
    return data, repaired


def _errors(exc: ValidationError) -> str:
    lines = []
    for e in exc.errors()[:12]:
        loc = ".".join(str(x) for x in e["loc"] if x not in ("tagged-union",))
        lines.append(f"- {loc} : {e['msg']}")
    return "\n".join(lines)


ATTEMPT_TIMEOUT = 140      # seconds for one model call
TOTAL_TIMEOUT = 290        # seconds for the whole plan (both attempts)
REPORT_CHARS = 24000       # a longer report is cut: the model's answer time grows with it


def _tool(schema: dict | None = None) -> dict:
    return {
        "name": TOOL_NAME,
        "description": "Enregistre le résultat. Il est validé par ce schéma : appelle cet outil une seule fois avec le résultat entier.",
        "input_schema": schema or ps.Plan.model_json_schema(),
    }


async def _stream(prompt: str, say, tools: bool, thinking: bool, schema: dict | None = None) -> str:
    """One streamed Claude call. Returns the JSON text (tool input when the tool was used, else the text answer).
    Progress comes from the stream: reasoning, then slides written so far."""
    kwargs: dict = {
        "model": MODEL, "max_tokens": MAX_TOKENS, "stream": True,
        "system": _with_identity("Tu es un consultant HR Path qui structure des restitutions d'atelier."),
        "messages": [{"role": "user", "content": prompt}],
    }
    if tools:
        kwargs["tools"] = [_tool(schema)]       # forced tool_choice is not allowed with extended thinking: the prompt asks for the call
        if not thinking:
            kwargs["tool_choice"] = {"type": "tool", "name": TOOL_NAME}
    if thinking:
        kwargs["extra_body"] = {"thinking": {"type": "enabled", "budget_tokens": THINKING_BUDGET}}
    stream = await get_client().messages.create(**kwargs)
    tool_json: list[str] = []
    text: list[str] = []
    thought = 0
    last = 0.0
    loop = asyncio.get_event_loop()
    async for ev in stream:
        if ev.type != "content_block_delta":
            continue
        d = ev.delta
        kind = getattr(d, "type", "")
        if kind == "input_json_delta":
            tool_json.append(d.partial_json)
        elif kind == "text_delta":
            text.append(d.text)
        elif kind == "thinking_delta":
            thought += len(getattr(d, "thinking", ""))
        now = loop.time()
        if now - last >= 1.5:
            last = now
            written = "".join(tool_json or text)
            n = written.count('"notes"')
            if written:
                say({"type": "progress", "message": f"Rédaction du plan : {n} slide{'s' if n > 1 else ''} écrite{'s' if n > 1 else ''}…" if n else "Rédaction du plan en cours…"})
            elif thought:
                say({"type": "progress", "message": "Analyse du compte rendu et construction du plan…"})
    await increment_prompt()
    return "".join(tool_json) if tool_json else "".join(text)


# Capabilities are tried from the richest to the plainest, in case the gateway refuses one of them.
_MODES = [(True, True), (True, False), (False, False)]


async def _ask(prompt: str, say, timeout: float = ATTEMPT_TIMEOUT, schema: dict | None = None) -> str:
    deadline = asyncio.get_event_loop().time() + timeout
    err: Exception | None = None
    for tools, thinking in _MODES:
        left = deadline - asyncio.get_event_loop().time()
        if left < 10:
            raise asyncio.TimeoutError()
        ask = prompt if not tools else prompt + f"\n\nRéponds en appelant l'outil `{TOOL_NAME}` avec le résultat complet (une seule fois)."
        try:
            return await asyncio.wait_for(_stream(ask, say, tools, thinking, schema), timeout=left)
        except anthropic.BadRequestError as exc:
            log.warning("planner: mode tools=%s thinking=%s refused: %s", tools, thinking, exc)
            err = exc
    raise err or RuntimeError("no mode available")


async def make_plan(report: str, wishes: str = "", emit=None) -> ps.Plan:
    """Plan for a report. One retry that quotes the error; then PlanError. `emit(dict)` receives progress messages."""
    say = emit or (lambda _m: None)
    clipped = len(report) > REPORT_CHARS
    prompt = build_prompt(report[:REPORT_CHARS], wishes)
    if clipped:
        say({"type": "progress", "message": f"Compte rendu long : les {REPORT_CHARS // 1000} premiers milliers de caractères sont analysés."})
    started = asyncio.get_event_loop().time()
    last_error = ""
    for attempt in (1, 2):
        left = TOTAL_TIMEOUT - (asyncio.get_event_loop().time() - started)
        if left < 20:
            break
        ask = prompt if attempt == 1 else (
            prompt + f"\n\nTA RÉPONSE PRÉCÉDENTE A ÉTÉ REJETÉE pour cette raison :\n{last_error}\n"
            "Corrige ces points et renvoie le JSON complet, strict, sans aucun texte autour."
        )
        say({"type": "progress", "attempt": attempt, "message": "Rédaction du plan…" if attempt == 1 else "Nouvelle tentative : correction du plan…"})
        try:
            text = await _ask(ask, say, min(ATTEMPT_TIMEOUT, left))
        except asyncio.TimeoutError:
            log.warning("planner: model call timed out (attempt %s)", attempt)
            last_error = "l'IA a mis trop de temps à répondre"
            say({"type": "progress", "message": "L'IA met trop de temps à répondre."})
            continue
        except Exception as exc:
            log.warning("planner: model call failed (attempt %s): %s", attempt, exc)
            last_error = "l'IA n'a pas répondu"
            continue
        try:
            data, repaired = _parse(text)
            if repaired:
                log.info("planner: JSON repaired automatically (attempt %s)", attempt)
                say({"type": "progress", "message": "Plan mal formé : réparé automatiquement."})
            return ps.Plan.model_validate(data)
        except ValidationError as exc:
            last_error = _errors(exc)
        except PlanError as exc:
            last_error = str(exc)
        first = last_error.splitlines()[0] if last_error else ""
        log.info("planner: attempt %s rejected: %s", attempt, first)
        say({"type": "progress", "message": f"Plan rejeté ({first[:140]})."})
    raise PlanError(f"Le plan n'a pas pu être produit : {last_error or 'délai dépassé'}. Réessayez, ou raccourcissez le compte rendu.")
