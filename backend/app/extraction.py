"""AI-powered extraction of arrêt-de-travail fields from scanned documents.

Two-pass strategy (rev 2):
  Pass 1 — NIR only, focused crop at 3× resolution (600 DPI or 3× matrix)
            Consigne: 15 cases, un chiffre par case, ou null si illisible.
            Rejects any response that doesn't have exactly 15 positions.
  Pass 2 — General extraction (200 DPI full page) for all other fields.
Both passes run concurrently (asyncio.gather).

Uses the UT platform's vision endpoint (ut_api_v3.process_image) so that
all AI calls stay within the Understand Tech infrastructure (air-gap).
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

# ── Field list ────────────────────────────────────────────────────────────────

FIELDS = [
    "type_avis",
    "nom",
    "prenom",
    "nir",
    "employeur",
    "date_prescription",
    "date_debut",
    "date_fin",
    "sorties",
    "sorties_sans_restriction_a_partir",
    "temps_partiel_therapeutique",
    "accident_tiers",
    "medecin",
    "medecin_rpps",
    "signature_medecin",
    "mode_saisie",
]

NULL_FIELD = {"value": None, "raw": None, "confidence": 0.05}

# ── NIR-focused prompt ────────────────────────────────────────────────────────
#
# This prompt is sent with a 3× magnified crop of the NIR zone only.
# Response must have exactly 15 positions or it is rejected entirely.

NIR_EXTRACTION_PROMPT = """Tu lis le champ « N° d'immatriculation » d'un avis d'arrêt de travail français (volet 3).
Ce champ contient 15 cases numérotées de gauche à droite :
- Cases 1 à 13 : les 13 chiffres de base du NIR
- Cases 14 à 15 : la clé de contrôle à 2 chiffres (séparée par un espace sur le formulaire)

Lis chaque case individuellement, de gauche à droite.
Pour chaque case lisible, donne le chiffre (0-9).
Pour chaque case illisible ou absente, donne null.
Ta confiance par case est entre 0.0 et 1.0.

Retourne UNIQUEMENT ce JSON (aucun texte avant ni après) :
{
  "digits": ["1","7","9","0","4","7","5","1","2","3","4","5","6","8","9"],
  "confidences": [0.99, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99]
}
Les deux listes doivent avoir exactement 15 éléments chacune. Pas moins, pas plus."""

# ── General extraction prompt ─────────────────────────────────────────────────

EXTRACTION_PROMPT = """Tu es un assistant spécialisé dans la lecture des avis d'arrêt de travail français (volet 3, destiné à l'employeur).

Analyse ce document et extrait exactement les informations ci-dessous. Pour chaque champ, indique :
- "value" : la valeur normalisée selon les règles
- "raw" : la valeur brute exactement telle qu'elle apparaît sur le document
- "confidence" : ta confiance entre 0.0 et 1.0

RÈGLES DE NORMALISATION :
- Dates : toujours au format YYYY-MM-DD. Formats manuscrits acceptés : 31/08/2026, 31/08/26 (→ 2026), 31.08.2026, 31 08 2026.
- NIR : 15 chiffres consécutifs, sans espace ni tiret.
- type_avis : "initial" ou "prolongation"
- sorties : "autorisees" ou "non_autorisees"
- temps_partiel_therapeutique, accident_tiers, signature_medecin : "oui" ou "non"
- mode_saisie : "imprime" si le nom, le prénom et les dates sont tous imprimés ou saisis numériquement ; "manuscrit" si au moins un parmi nom, prénom, date de début ou date de fin est écrit à la main (le tampon et la signature du médecin ne comptent pas)
- Noms et prénoms : recopie lettre par lettre, exactement comme écrit sur le document. Ne corrige JAMAIS vers un nom courant (ex : si tu lis LEROY, écris LEROY ; ne mets jamais LEROUX même si tu penses que c'est une faute).
- Si un champ est illisible, absent ou incertain, mets value=null, raw=null, confidence < 0.3
- Ne devine JAMAIS une valeur que tu ne peux pas lire clairement

Retourne UNIQUEMENT le JSON suivant (aucun texte avant ni après) :

{
  "type_avis": {"value": "initial ou prolongation", "raw": "texte brut", "confidence": 0.95},
  "nom": {"value": "NOM", "raw": "texte brut", "confidence": 0.95},
  "prenom": {"value": "Prénom", "raw": "texte brut", "confidence": 0.95},
  "nir": {"value": "179041234567892", "raw": "texte brut", "confidence": 0.95},
  "employeur": {"value": "Nom employeur", "raw": "texte brut", "confidence": 0.95},
  "date_prescription": {"value": "2026-08-01", "raw": "texte brut", "confidence": 0.95},
  "date_debut": {"value": "2026-08-02", "raw": "texte brut", "confidence": 0.95},
  "date_fin": {"value": "2026-08-09", "raw": "texte brut", "confidence": 0.95},
  "sorties": {"value": "autorisees ou non_autorisees", "raw": "texte brut", "confidence": 0.95},
  "sorties_sans_restriction_a_partir": {"value": null, "raw": null, "confidence": 0.90},
  "temps_partiel_therapeutique": {"value": "oui ou non", "raw": "texte brut", "confidence": 0.95},
  "accident_tiers": {"value": "oui ou non", "raw": "texte brut", "confidence": 0.95},
  "medecin": {"value": "Dr Nom Prénom", "raw": "texte brut", "confidence": 0.95},
  "medecin_rpps": {"value": "10123456789", "raw": "texte brut", "confidence": 0.95},
  "signature_medecin": {"value": "oui ou non", "raw": "texte brut", "confidence": 0.95},
  "mode_saisie": {"value": "imprime ou manuscrit", "raw": "texte brut", "confidence": 0.95}
}

Rappel : pour mode_saisie, le tampon et la signature du médecin ne comptent PAS.
Un document est "manuscrit" uniquement si nom, prénom ou une date est écrit à la main."""


# ── Localisation prompt (zones lues) ─────────────────────────────────────────
#
# A third, independent pass: it only returns WHERE each field is written, so
# the values extracted above are never influenced by it.

BOX_PROMPT = """Tu localises les informations sur un avis d'arrêt de travail français (volet 3).
Pour chacun des champs ci-dessous, donne le rectangle qui entoure LA VALEUR écrite ou imprimée sur l'image
(pas l'intitulé du champ). Les 4 nombres sont des proportions de l'image entière, entre 0 et 1,
l'origine étant le coin supérieur gauche :
  x = bord gauche, y = bord haut, w = largeur, h = hauteur.
Si le champ est absent ou introuvable, mets null.

Champs : type_avis (case cochée initial/prolongation), nom, prenom, nir (les cases du n° d'immatriculation),
employeur, date_prescription, date_debut, date_fin, sorties, sorties_sans_restriction_a_partir,
temps_partiel_therapeutique, accident_tiers, medecin, medecin_rpps, signature_medecin.

Retourne UNIQUEMENT ce JSON (aucun texte avant ni après) :
{
  "type_avis": {"x": 0.10, "y": 0.20, "w": 0.30, "h": 0.04},
  "nom": null
}"""

BOX_FIELDS = [f for f in FIELDS if f != "mode_saisie"]


def _clean_box(raw) -> Optional[list]:
    """Validate one box -> [x, y, w, h] in 0..1, or None."""
    if not isinstance(raw, dict):
        return None
    try:
        x, y, w, h = (float(raw[k]) for k in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 <= x <= 1 and 0 <= y <= 1) or w <= 0.005 or h <= 0.003 or w > 1 or h > 1:
        return None
    w = min(w, 1 - x)
    h = min(h, 1 - y)
    return [round(x, 4), round(y, 4), round(w, 4), round(h, 4)]


async def _extract_boxes(img_b64: str) -> dict:
    """Ask the model where each field is on the page. Never raises."""
    try:
        text = await _call_vision(img_b64, BOX_PROMPT)
        parsed = _extract_json_from_text(text) or {}
    except Exception as exc:
        log.warning("Box localisation failed: %s", exc)
        return {}
    boxes = {}
    for f in BOX_FIELDS:
        b = _clean_box(parsed.get(f))
        if b:
            boxes[f] = b
    return boxes


# ── Image helpers ─────────────────────────────────────────────────────────────

def _pdf_to_jpeg_base64(file_path: str, dpi: int = 200) -> str:
    """Convert the first page of a PDF to a JPEG base64 string using PyMuPDF."""
    import fitz
    doc = fitz.open(file_path)
    try:
        page = doc[0]
        mat = fitz.Matrix(dpi / 72, dpi / 72)
        pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB)
        img_bytes = pix.tobytes("jpeg")
    finally:
        doc.close()
    return base64.b64encode(img_bytes).decode()


def _image_to_base64(file_path: str) -> str:
    """Return base64-encoded content of an image file."""
    data = Path(file_path).read_bytes()
    return base64.b64encode(data).decode()


def _nir_zone_base64(file_path: str, mime_type: str) -> str:
    """Render the NIR zone at 3× resolution.

    For PDFs  : 600 DPI render, cropped to the top 45 % of the page.
    For images: 3× matrix render via PyMuPDF, same vertical crop.

    The top 45 % covers the "Identification de l'assuré(e)" section on
    all standard Cerfa volet-3 forms, where the NIR field is located.
    Grayscale JPEG at quality=70 keeps the file under ~1.5 MB.
    """
    import fitz
    doc = fitz.open(file_path)
    try:
        page = doc[0]
        rect = page.rect  # page dimensions in points

        # Crop to upper 45 % — the NIR row lives in this region on Cerfa forms.
        clip = fitz.Rect(0, 0, rect.width, rect.height * 0.45)

        if mime_type == "application/pdf":
            mat = fitz.Matrix(600 / 72, 600 / 72)  # true 3× vs the 200-DPI general pass
        else:
            mat = fitz.Matrix(3, 3)

        pix = page.get_pixmap(matrix=mat, clip=clip, colorspace=fitz.csGRAY)
        img_bytes = pix.tobytes("jpeg", jpg_quality=70)
    finally:
        doc.close()

    # Safety: if still oversized, compress harder
    if len(img_bytes) > 7_000_000:
        doc2 = fitz.open(file_path)
        try:
            page2 = doc2[0]
            rect2 = page2.rect
            clip2 = fitz.Rect(0, 0, rect2.width, rect2.height * 0.45)
            mat2 = fitz.Matrix(400 / 72, 400 / 72) if mime_type == "application/pdf" else fitz.Matrix(2, 2)
            pix2 = page2.get_pixmap(matrix=mat2, clip=clip2, colorspace=fitz.csGRAY)
            img_bytes = pix2.tobytes("jpeg", jpg_quality=60)
        finally:
            doc2.close()

    return base64.b64encode(img_bytes).decode()


def _extract_json_from_text(text: str) -> Optional[dict]:
    """Try to extract a JSON object from possibly-noisy text."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start: end + 1])
        except json.JSONDecodeError:
            pass
    return None


# ── Vision call ───────────────────────────────────────────────────────────────

async def _call_vision(img_b64: str, prompt: str) -> str:
    """Send an image + prompt to the UT vision endpoint and return raw text."""
    from app.ut_api_v3 import process_image
    return await process_image(img_b64, prompt, language="fr-FR")


# ── NIR-focused extraction ────────────────────────────────────────────────────

async def _extract_nir_focused(file_path: str, mime_type: str) -> dict:
    """Extract NIR using a dedicated high-resolution crop.

    Returns a field dict: {"value": "...", "raw": "...", "confidence": float}
    value is None if the response is not exactly 15 positions or any digit is null.
    """
    try:
        img_b64 = _nir_zone_base64(file_path, mime_type)
        raw_text = await _call_vision(img_b64, NIR_EXTRACTION_PROMPT)
        parsed = _extract_json_from_text(raw_text)
    except Exception as exc:
        log.warning("NIR focused extraction failed: %s", exc)
        return dict(NULL_FIELD)

    if not parsed:
        log.warning("NIR focused extraction: could not parse JSON — %r", (raw_text or "")[:200])
        return dict(NULL_FIELD)

    digits = parsed.get("digits") or []
    confidences = parsed.get("confidences") or []

    # Must have exactly 15 positions — reject otherwise
    if len(digits) != 15:
        log.info("NIR focused extraction: rejected (got %d positions, need 15)", len(digits))
        return {"value": None, "raw": None, "confidence": 0.1}

    # Any null digit → illegible NIR
    nir_chars: list[str] = []
    for d in digits:
        if d is None:
            nir_chars.append("?")
        else:
            nir_chars.append(str(d).strip())
    nir_value = "".join(nir_chars)

    if "?" in nir_value:
        log.info("NIR focused extraction: illegible (%s)", nir_value)
        return {"value": None, "raw": nir_value, "confidence": 0.1}

    # Min confidence across all 15 digits
    if len(confidences) == 15:
        digit_confs = []
        for c in confidences:
            try:
                digit_confs.append(float(c))
            except (TypeError, ValueError):
                digit_confs.append(0.1)
        min_conf = min(digit_confs)
    else:
        min_conf = 0.5

    log.info("NIR focused extraction: %s (conf=%.2f)", nir_value, min_conf)
    return {"value": nir_value, "raw": nir_value, "confidence": min_conf}


# ── General extraction ────────────────────────────────────────────────────────

async def _extract_general(img_b64: str) -> dict:
    """Run the general extraction prompt and return parsed fields dict."""
    raw_text = await _call_vision(img_b64, EXTRACTION_PROMPT)
    parsed = _extract_json_from_text(raw_text)
    if not parsed:
        log.warning("General extraction: could not parse JSON — %r", raw_text[:400])
        return {}
    return parsed


# ── Public entry point ────────────────────────────────────────────────────────

async def extract_fields(file_path: str, mime_type: str) -> dict:
    """Extract all 16 fields from a document image/PDF.

    Strategy:
      • NIR: dedicated focused pass (3× resolution crop) — authoritative.
        Rejects any result that isn't exactly 15 digits. If rejected, NIR = null.
      • All other fields: general full-page pass at 200 DPI.
      Both passes run concurrently.

    Returns dict: field_name → {"value": ..., "raw": ..., "confidence": float}
    """
    # Prepare full-page image for the general pass
    if mime_type == "application/pdf":
        img_b64 = _pdf_to_jpeg_base64(file_path, dpi=200)
    else:
        img_b64 = _image_to_base64(file_path)

    # Run both passes concurrently
    general_parsed, nir_field, boxes = await asyncio.gather(
        _extract_general(img_b64),
        _extract_nir_focused(file_path, mime_type),
        _extract_boxes(img_b64),
    )

    # Build result from general extraction
    result: dict = {}
    for field in FIELDS:
        entry = general_parsed.get(field)
        if isinstance(entry, dict):
            value = entry.get("value")
            raw   = entry.get("raw")
            conf  = entry.get("confidence")
            try:
                conf = float(conf) if conf is not None else 0.5
            except (TypeError, ValueError):
                conf = 0.5
            conf = max(0.0, min(1.0, conf))
            if value is not None and not isinstance(value, str):
                value = str(value)
            if raw is not None and not isinstance(raw, str):
                raw = str(raw)
            result[field] = {"value": value, "raw": raw, "confidence": conf}
        else:
            result[field] = dict(NULL_FIELD)

    # Override NIR with the focused extraction (authoritative)
    # If NIR focused extraction returned null, the NIR is illegible.
    result["nir"] = nir_field

    # Attach the read zones (position only; values are untouched).
    for field, box in boxes.items():
        if field in result:
            result[field]["box"] = box

    return result
