"""Plain text from an uploaded workshop report (.docx, .pdf, .md or text). No external service."""
from __future__ import annotations

import re
import zipfile
from io import BytesIO
from xml.etree import ElementTree as ET

MAX_CHARS = 60000
MAX_BYTES = 10 * 1024 * 1024
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ExtractError(ValueError):
    pass


def _docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise ExtractError("Ce fichier n'est pas un document Word (.docx) lisible.") from exc
    paras = []
    for p in root.iter(f"{W}p"):
        text = "".join(t.text or "" for t in p.iter(f"{W}t"))
        if text.strip():
            style = p.find(f"{W}pPr/{W}pStyle")
            heading = style is not None and (style.get(f"{W}val") or "").lower().startswith(("titre", "heading"))
            paras.append(("# " if heading else "") + text.strip())
    return "\n".join(paras)


def _pdf(data: bytes) -> str:
    try:
        import fitz  # PyMuPDF, already used for the work-stoppage scans
        with fitz.open(stream=data, filetype="pdf") as doc:
            return "\n".join(page.get_text() for page in doc)
    except Exception as exc:
        raise ExtractError("Ce fichier PDF n'a pas pu être lu.") from exc


def extract_text(name: str, data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ExtractError("Le fichier dépasse 10 Mo.")
    low = (name or "").lower()
    if low.endswith(".docx"):
        text = _docx(data)
    elif low.endswith(".pdf"):
        text = _pdf(data)
    elif low.endswith((".md", ".markdown", ".txt", ".text")):
        text = data.decode("utf-8", errors="replace")
    else:
        raise ExtractError("Format non pris en charge : déposez un .docx, .pdf, .md ou .txt, ou collez le texte.")
    text = re.sub(r"[ \t]+\n", "\n", text).strip()
    if len(text) < 30:
        raise ExtractError("Le compte rendu est vide ou trop court.")
    return text[:MAX_CHARS]
