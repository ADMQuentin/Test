"""Recherche SuccessFactors : chat with the UT assistant « SAP SuccessFactors » (knowledge page), streamed."""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.routes.assistant import MAX_CHARS, MAX_HISTORY, Turn, stream_response

router = APIRouter(prefix="/api/successfactors", tags=["successfactors"])

# Name of the assistant on the UT platform (it carries its own instructions and knowledge base).
ASSISTANT_NAME = "SAP SuccessFactors"


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[Turn] = Field(default_factory=list)


def build_prompt(message: str, history: list[Turn]) -> str:
    """The assistant has its own system prompt: only the recent conversation is added for context."""
    lines = []
    for t in history[-MAX_HISTORY:]:
        if t.role in ("user", "assistant") and t.content.strip():
            who = "Utilisateur" if t.role == "user" else "Assistant"
            lines.append(f"{who} : {t.content.strip()[:MAX_CHARS]}")
    if not lines:
        return message
    return "Conversation jusqu'ici :\n" + "\n".join(lines) + f"\n\nNouvelle question de l'utilisateur :\n{message}"


@router.post("/chat")
async def chat(body: ChatIn):
    message = re.sub(r"\s+$", "", body.message).strip()
    if not message:
        raise HTTPException(status_code=422, detail="Écrivez votre question.")
    return stream_response(ASSISTANT_NAME, build_prompt(message, body.history), None, {"id": "successfactors", "message": message})
