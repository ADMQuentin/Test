"""Edits of a plan before it is rendered: regenerate one slide, add a slide, adjust the whole plan.

Same model, same strict-JSON safety net as the planner (tool call, JSON repair, one retry that quotes the error).
The current plan, including what the user changed by hand, is part of the prompt."""
from __future__ import annotations

import asyncio
import json
import logging

from pydantic import TypeAdapter, ValidationError

from app.presentation import plan_schema as ps
from app.presentation.planner import ATTEMPT_TIMEOUT, PlanError, _ask, _errors, _parse

log = logging.getLogger(__name__)

TOTAL_TIMEOUT = 200
_SLIDE = TypeAdapter(ps.Slide)


def slide_tool_schema() -> dict:
    """Tool schema for one slide: an object holding the slide (a tool input must be an object, the slide itself is a union)."""
    sch = _SLIDE.json_schema()
    defs = sch.pop("$defs", {})
    return {"type": "object", "properties": {"slide": sch}, "required": ["slide"], "$defs": defs, "additionalProperties": False}


def _outline(plan: dict) -> str:
    return "\n".join(f"{i + 1}. [{s.get('type')}] {s.get('titre')}" for i, s in enumerate(plan.get("slides", [])))


def _rules() -> str:
    return (
        "RÈGLES : réponds par un objet JSON strict, sans texte autour. Pas de guillemet double ni de retour à la ligne à l'intérieur d'un texte. "
        "Français professionnel, aucune information inventée (écris « à compléter » si elle manque). "
        f"Titres de {ps.TITLE_MAX} caractères au plus, puces de {ps.BULLET_CHARS} caractères au plus. Dates au format AAAA-MM-JJ. "
        "Tu ne décris jamais de mise en page : tu choisis le `type` de slide et son contenu. "
        "Le champ `type` est l'un de : " + ", ".join(ps.SLIDE_TYPES) + ".\n"
        f"Format des slides :\n{ps.describe()}\n"
    )


def slide_prompt(plan: dict, index: int | None, instruction: str) -> str:
    head = f"Tu retouches le plan d'une présentation HR Path pour le client « {plan.get('client', '')} ».\nPlan actuel :\n{_outline(plan)}\n\n"
    if index is not None:
        current = json.dumps(plan["slides"][index], ensure_ascii=False)
        task = (f"Réécris la slide n°{index + 1}. Slide actuelle : {current}\n"
                f"Consigne : {instruction.strip() or 'reformule et améliore cette slide en gardant son sujet et son type.'}\n"
                "Conserve les faits de la slide actuelle sauf si la consigne les change.\n")
    else:
        task = (f"Crée UNE nouvelle slide qui sera insérée dans ce plan. Contenu demandé : {instruction.strip()}\n"
                "Choisis le type de slide le plus adapté et ne répète pas ce qui figure déjà dans le plan.\n")
    return head + task + _rules() + 'Réponds par {"slide": {...}} : la slide complète.\n'


def adjust_prompt(plan: dict, instruction: str) -> str:
    return (
        "Tu ajustes le plan d'une présentation HR Path. Le plan actuel ci-dessous peut contenir des modifications faites à la main par l'utilisateur.\n"
        "Applique la consigne et CONSERVE À L'IDENTIQUE (même ordre, mêmes titres, même contenu) toutes les slides que la consigne ne concerne pas.\n"
        f"Consigne : {instruction.strip()}\n\nPLAN ACTUEL :\n{json.dumps(plan, ensure_ascii=False)}\n\n"
        + _rules() + 'Réponds par le plan complet : {"client": "...", "date": "...", "slides": [...]}.\n'
    )


async def _attempts(prompt: str, say, schema: dict | None, validate):
    started = asyncio.get_event_loop().time()
    last = ""
    for attempt in (1, 2):
        left = TOTAL_TIMEOUT - (asyncio.get_event_loop().time() - started)
        if left < 20:
            break
        ask = prompt if attempt == 1 else prompt + f"\n\nTA RÉPONSE PRÉCÉDENTE A ÉTÉ REJETÉE pour cette raison :\n{last}\nCorrige et renvoie le résultat complet, strict."
        say({"type": "progress", "message": "Rédaction…" if attempt == 1 else "Nouvelle tentative : correction…"})
        try:
            text = await _ask(ask, say, min(ATTEMPT_TIMEOUT, left), schema)
        except asyncio.TimeoutError:
            last = "l'IA a mis trop de temps à répondre"
            continue
        except Exception as exc:
            log.warning("editor: model call failed (attempt %s): %s", attempt, exc)
            last = "l'IA n'a pas répondu"
            continue
        try:
            data, _ = _parse(text)
            return validate(data)
        except ValidationError as exc:
            last = _errors(exc)
        except PlanError as exc:
            last = str(exc)
        log.info("editor: attempt %s rejected: %s", attempt, last.splitlines()[0] if last else "")
    raise PlanError(f"La modification n'a pas pu être produite : {last or 'délai dépassé'}. Réessayez avec une consigne plus précise.")


def _one_slide(data: dict) -> dict:
    raw = data.get("slide") if isinstance(data.get("slide"), dict) else data
    return _SLIDE.validate_python(raw).model_dump()


async def edit_slide(plan: dict, index: int | None, instruction: str, emit=None) -> dict:
    """The new content of slide `index` (regenerate) or of a slide to insert (index None)."""
    if index is not None and not 0 <= index < len(plan.get("slides", [])):
        raise PlanError("Numéro de slide inconnu.")
    return await _attempts(slide_prompt(plan, index, instruction), emit or (lambda _m: None), slide_tool_schema(), _one_slide)


async def adjust_plan(plan: dict, instruction: str, emit=None) -> dict:
    return await _attempts(adjust_prompt(plan, instruction), emit or (lambda _m: None), None, lambda d: ps.Plan.model_validate(d).model_dump())
