"""Files attached to the assistant chat: text extraction (native text or OCR) + a small preview.

Everything stays on the UT platform (air-gap): images and scanned pages are read with
`ut_api_v3.process_image`. Nothing is stored: the extracted text goes back to the browser, which sends it
with the next chat messages. A NIR found in a document is masked before it goes any further.
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging

from app import ut_api_v3

log = logging.getLogger(__name__)

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 10                 # pages read per PDF
MAX_CHARS = 30000              # text kept per attachment
NATIVE_TEXT_MIN = 40           # fewer characters on a page => it is a scan, OCR it
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".log"}

OCR_PROMPT = (
    "Tu fais de la lecture de documents (OCR). Transcris fidèlement et intégralement tout le texte visible "
    "dans cette image, dans l'ordre de lecture, en gardant les retours à la ligne, les tableaux (en Markdown) "
    "et les valeurs manuscrites. Si un passage est illisible, écris [illisible]. Si l'image ne contient pas de "
    "texte, décris-la en deux ou trois phrases. Réponds uniquement avec la transcription, sans commentaire."
)


class AttachmentError(ValueError):
    """A problem the user can understand (unsupported file, too large, unreadable)."""


def _jpeg(img, max_side: int, quality: int = 85) -> bytes:
    from PIL import Image
    img = img.convert("RGB")
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def _data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()


async def _ocr(jpeg: bytes) -> str:
    text = await ut_api_v3.process_image(base64.b64encode(jpeg).decode(), OCR_PROMPT, language="fr-FR")
    return (text or "").strip()


def _open_image(data: bytes):
    from PIL import Image, ImageOps
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:
        raise AttachmentError("Image illisible : formats acceptés JPG, PNG, WEBP, GIF, BMP, TIFF.") from exc
    return ImageOps.exif_transpose(img)


async def extract(name: str, mime: str, data: bytes) -> dict:
    """Return {kind, pages, ocr_pages, text, preview, truncated} for one attachment."""
    if len(data) > MAX_BYTES:
        raise AttachmentError("Fichier trop volumineux (15 Mo maximum).")
    if not data:
        raise AttachmentError("Fichier vide.")
    lower = name.lower()
    ext = lower[lower.rfind("."):] if "." in lower else ""

    # ── Image: OCR + description by the platform vision model ──────────────
    if mime.startswith("image/") or ext in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}:
        img = _open_image(data)
        text = await _ocr(_jpeg(img, 2000))
        return {"kind": "image", "pages": 1, "ocr_pages": 1, "text": text, "preview": _data_url(_jpeg(img, 360, 78))}

    # ── PDF: native text when there is some, OCR for scanned pages ─────────
    if mime == "application/pdf" or ext == ".pdf":
        import fitz
        try:
            pdf = fitz.open(stream=data, filetype="pdf")
        except Exception as exc:
            raise AttachmentError("PDF illisible ou protégé par un mot de passe.") from exc
        try:
            total = pdf.page_count
            if total == 0:
                raise AttachmentError("PDF sans page.")
            n = min(total, MAX_PAGES)
            native: dict[int, str] = {}
            to_ocr: dict[int, bytes] = {}
            for i in range(n):
                page = pdf[i]
                t = page.get_text().strip()
                if len(t) >= NATIVE_TEXT_MIN:
                    native[i] = t
                else:
                    pix = page.get_pixmap(matrix=fitz.Matrix(150 / 72, 150 / 72), colorspace=fitz.csRGB)
                    from PIL import Image
                    to_ocr[i] = _jpeg(Image.open(io.BytesIO(pix.tobytes("png"))), 2000)
            thumb = pdf[0].get_pixmap(matrix=fitz.Matrix(0.6, 0.6), colorspace=fitz.csRGB)
            from PIL import Image
            preview = _data_url(_jpeg(Image.open(io.BytesIO(thumb.tobytes("png"))), 360, 78))
        finally:
            pdf.close()

        sem = asyncio.Semaphore(3)

        async def run(i: int, jpg: bytes) -> tuple[int, str]:
            async with sem:
                return i, await _ocr(jpg)

        ocr_results = dict(await asyncio.gather(*(run(i, j) for i, j in to_ocr.items()))) if to_ocr else {}
        parts = []
        for i in range(n):
            body = native.get(i) or ocr_results.get(i) or ""
            parts.append(f"--- Page {i + 1} ---\n{body}" if n > 1 else body)
        text = "\n\n".join(parts)
        if total > n:
            text += f"\n\n[Seules les {n} premières pages sur {total} ont été lues.]"
        return {"kind": "pdf", "pages": total, "ocr_pages": len(to_ocr), "text": text, "preview": preview}

    # ── Plain text ─────────────────────────────────────────────────────────
    if mime.startswith("text/") or ext in TEXT_EXTENSIONS:
        text = data.decode("utf-8", errors="replace").strip()
        return {"kind": "text", "pages": 1, "ocr_pages": 0, "text": text, "preview": None}

    raise AttachmentError("Type de fichier non pris en charge : images (JPG, PNG, WEBP…), PDF (texte ou scan) ou fichier texte.")
