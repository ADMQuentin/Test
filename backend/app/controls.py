"""Deterministic business-rule checks for extracted arrêt-de-travail fields.

All checks run in Python — no AI. Key design decisions (rev 4):

NIR digit count
  → if len(clean_nir) ≠ 15 → ALWAYS à vérifier (reading error, no matter the confidence)

NIR key validation (only reached when len == 15 and all digits)
  → VALID checksum → boost effective confidence to 0.99
    (a reading error that still yields a valid checksum has ~1/97 probability)
  → INVALID checksum → try all 150 single-digit substitutions:
      • exactly 1 substitution makes the key valid → à vérifier
        with proposed correction ("chiffre N lu X, probablement Y")
      • 0 or multiple substitutions → use mode/confidence rules:
          manuscrit + min_conf ≥ 0.95 → bloquant
          all other cases → à vérifier

Missing NIR (null/empty)
  → bloquant only if confidence ≥ NIR_HARD_THRESHOLD AND mode_saisie=manuscrit
    otherwise → à vérifier (reading failure, or AI couldn't locate the field)

Prolongation sans initial
  → manuscrit document + NIR valid (correct key) → bloquant
    (handwritten prolongation with no traceable initial is a strong anomaly)
  → all other cases → à vérifier (could be system gap, not document error)

Date inconsistency
  → bloquant only if BOTH date confidences ≥ DATE_HARD_THRESHOLD (0.95)
    otherwise → à vérifier

Duplicate
  → compared only against documents from a DIFFERENT source filename

Confidence threshold (for à vérifier)
  → applies ONLY to THRESHOLD_FIELDS (required + dates)
  → other fields: annotated in review but do NOT change document status

Mode de saisie
  → manuscrit if the AI reports handwriting on nom/prénom/dates
  → stamp and signature do not count (AI handles this via the revised prompt)
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

# Hard threshold: below this, a "structurally invalid" value is a reading
# error (→ à vérifier), not a genuine data problem (→ bloquant).
NIR_HARD_THRESHOLD = 0.95
DATE_HARD_THRESHOLD = 0.95

# Soft threshold for à vérifier: only applied to these fields.
# Other fields below threshold are highlighted in review but don't change status.
THRESHOLD_FIELDS = {
    "nom", "prenom", "nir", "type_avis",
    "date_prescription", "date_debut", "date_fin", "medecin",
}

# These must be present (non-null) for a document to be processable.
REQUIRED_FIELDS = {"nom", "prenom", "nir", "date_debut", "date_fin", "type_avis", "medecin"}

# Default soft threshold
DEFAULT_THRESHOLD = 0.90


def _fv(fields: dict, name: str) -> Optional[str]:
    """Normalized value of a field, or None."""
    entry = fields.get(name)
    if isinstance(entry, dict):
        return entry.get("value")
    return None


def _fc(fields: dict, name: str) -> float:
    """Confidence of a field (0.5 if missing)."""
    entry = fields.get(name)
    if isinstance(entry, dict):
        raw = entry.get("confidence")
        if raw is not None:
            try:
                return float(raw)
            except (TypeError, ValueError):
                pass
    return 0.5


# ---------------------------------------------------------------------------
# NIR helpers
# ---------------------------------------------------------------------------

def _nir_to_clean(nir: str) -> str:
    """Normalise a NIR string to a digit-only string (Corse 2A/2B handled)."""
    clean = re.sub(r"[\s  \-]", "", nir).upper()
    return clean.replace("2A", "19").replace("2B", "18")


def _clean_nir_valid(clean: str) -> bool:
    """Validate a pre-cleaned digit-only NIR string."""
    if len(clean) != 15 or not clean.isdigit():
        return False
    base = int(clean[:13])
    key = int(clean[13:])
    return (97 - (base % 97)) == key


def validate_nir_key(nir: Optional[str]) -> bool:
    """Validate NIR control key: 97 − (first 13 digits mod 97).
    Handles Corse (2A → 19, 2B → 18).
    """
    if not nir:
        return False
    return _clean_nir_valid(_nir_to_clean(nir))


def _format_nir(clean: str) -> str:
    """Format a 15-digit NIR for human display: 1 79 04 75 123 456 78."""
    if len(clean) != 15:
        return clean
    return (
        f"{clean[0]} {clean[1:3]} {clean[3:5]} {clean[5:7]} "
        f"{clean[7:10]} {clean[10:13]} {clean[13:15]}"
    )


def _try_single_digit_fix(clean: str) -> list[tuple[int, str, str, str]]:
    """Try all single-digit substitutions on a 15-digit NIR string.

    Returns list of (position_1based, original_digit, new_digit, fixed_clean).
    Only valid substitutions (checksum passes after substitution) are included.
    """
    fixes = []
    for pos in range(15):
        orig = clean[pos]
        for d in "0123456789":
            if d == orig:
                continue
            candidate = clean[:pos] + d + clean[pos + 1:]
            if _clean_nir_valid(candidate):
                fixes.append((pos + 1, orig, d, candidate))
    return fixes


# ---------------------------------------------------------------------------

def _doc_short_id(filename: str) -> str:
    """Extract a short document identifier from a filename for duplicate messages.

    Examples: "AAT_022.pdf" → "AAT_022", "AAT022.pdf" → "AAT022",
              "scan_arrêt.pdf" → "scan_arrêt"
    """
    import re as _re
    m = _re.search(r"(AAT[_-]?\d+)", filename or "", _re.IGNORECASE)
    if m:
        return m.group(1).upper().replace("-", "_")
    stem = Path(filename or "").stem
    return stem[:24] if stem else filename or "inconnu"


def _parse_date(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except (ValueError, TypeError):
        return None


def check_document(
    fields: dict,
    existing_docs: list[dict],
    threshold: float = DEFAULT_THRESHOLD,
    source_filename: Optional[str] = None,
) -> tuple[str, str]:
    """Run all deterministic checks on extracted fields.

    Args:
        fields:          field_name → {"value": ..., "raw": ..., "confidence": float}
        existing_docs:   already-processed docs; each has:
                         nir, date_debut, date_fin, filename (source file)
        threshold:       soft confidence threshold for THRESHOLD_FIELDS
        source_filename: filename of the document being checked (for dup exclusion)

    Returns:
        (status, reason) — status ∈ {"valide", "a_verifier", "bloquant"}
    """
    blocking: list[str] = []
    warnings: list[str] = []

    # Determine mode_saisie early (used in several checks below)
    mode_saisie = (_fv(fields, "mode_saisie") or "imprime").lower()
    is_manuscrit = (mode_saisie == "manuscrit")

    # ── 1. Required fields ─────────────────────────────────────────────────
    #   Missing with high confidence → truly absent → bloquant.
    #   Missing with low confidence  → reading failure → à vérifier.
    for fld in REQUIRED_FIELDS:
        if not _fv(fields, fld):
            conf = _fc(fields, fld)
            if conf >= NIR_HARD_THRESHOLD:
                blocking.append(f"Champ obligatoire absent : {_field_label(fld)}")
            else:
                warnings.append(f"Champ obligatoire illisible : {_field_label(fld)}")

    # ── 2. NIR key validation ──────────────────────────────────────────────
    #
    # nir_conf is the effective confidence used by subsequent checks.
    # It may be boosted to 0.99 when the checksum passes.
    nir = _fv(fields, "nir")
    nir_conf = _fc(fields, "nir")  # may be updated below

    if nir:
        nir_clean = _nir_to_clean(nir)

        if len(nir_clean) != 15:
            # Wrong digit count → reading error → à vérifier
            warnings.append(
                f"NIR illisible : {len(nir_clean)} chiffre(s) lu(s) au lieu de 15"
            )
        elif not nir_clean.isdigit():
            # Non-digit characters survive normalisation → à vérifier
            warnings.append("NIR illisible : caractères non numériques après normalisation")
        else:
            nir_is_structurally_valid = _clean_nir_valid(nir_clean)

            if nir_is_structurally_valid:
                # ── Valid checksum ──────────────────────────────────────────
                # Boost effective confidence: a mis-read digit that still
                # produces a valid checksum has probability ≈ 1/97.
                nir_conf = 0.99
            else:
                # ── Invalid checksum ────────────────────────────────────────
                # Try all 150 single-digit substitutions.
                fixes = _try_single_digit_fix(nir_clean)

                if len(fixes) == 1:
                    # Exactly one fix → probably a transcription / OCR error
                    pos1, orig_d, new_d, fixed_clean = fixes[0]
                    proposed = _format_nir(fixed_clean)
                    warnings.append(
                        f"NIR corrigé proposé : {proposed} "
                        f"(chiffre {pos1} lu {orig_d}, probablement {new_d})"
                    )
                    # Status stays à vérifier — NIR is plausible but not confirmed
                else:
                    # 0 or multiple fixes: ambiguous or genuinely wrong NIR
                    if is_manuscrit and nir_conf >= NIR_HARD_THRESHOLD:
                        blocking.append("Clé NIR invalide sur document manuscrit")
                    elif is_manuscrit:
                        warnings.append(
                            f"NIR à relire : clé incorrecte sur document manuscrit "
                            f"(confiance {round(nir_conf * 100)}%)"
                        )
                    else:
                        warnings.append(
                            f"NIR à relire : la clé ne correspond pas "
                            f"(confiance {round(nir_conf * 100)}%)"
                        )

    # ── 3. Date consistency ────────────────────────────────────────────────
    d_presc = _parse_date(_fv(fields, "date_prescription"))
    d_debut = _parse_date(_fv(fields, "date_debut"))
    d_fin   = _parse_date(_fv(fields, "date_fin"))
    conf_debut = _fc(fields, "date_debut")
    conf_fin   = _fc(fields, "date_fin")
    conf_presc = _fc(fields, "date_prescription")

    if d_debut and d_fin:
        if d_fin < d_debut:
            both_sure = conf_debut >= DATE_HARD_THRESHOLD and conf_fin >= DATE_HARD_THRESHOLD
            msg = "Date de fin antérieure à la date de début"
            if both_sure:
                blocking.append(msg)
            else:
                warnings.append(f"{msg} — dates à relire")
        else:
            duree = (d_fin - d_debut).days + 1
            if duree > 1100:
                warnings.append(f"Durée inhabituelle : {duree} jours")

    if d_presc and d_debut and d_debut < d_presc:
        both_sure = conf_debut >= DATE_HARD_THRESHOLD and conf_presc >= DATE_HARD_THRESHOLD
        msg = "Date de début antérieure à la date de prescription"
        if both_sure:
            blocking.append(msg)
        else:
            warnings.append(f"{msg} — dates à relire")

    # ── 4. Sorties consistency ─────────────────────────────────────────────
    sorties = _fv(fields, "sorties")
    sorties_date = _fv(fields, "sorties_sans_restriction_a_partir")
    if sorties_date and sorties != "autorisees":
        warnings.append(
            "Sorties sans restriction renseignées alors que sorties non autorisées"
        )

    # ── 5. Duplicate detection ─────────────────────────────────────────────
    #   Only compare with documents from a DIFFERENT source file.
    #   Same filename re-uploaded → replaces previous result, not a duplicate.
    #   The FIRST document processed keeps its normal status; the second gets
    #   bloquant with "Doublon de AAT_xxx" (or the matching filename stem).
    date_debut_val = _fv(fields, "date_debut")
    date_fin_val   = _fv(fields, "date_fin")
    if nir and date_debut_val and date_fin_val:
        for doc in existing_docs:
            if source_filename and doc.get("filename") == source_filename:
                continue
            if (
                doc.get("nir") == nir
                and doc.get("date_debut") == date_debut_val
                and doc.get("date_fin") == date_fin_val
            ):
                dup_id = _doc_short_id(doc.get("filename", ""))
                blocking.append(f"Doublon de {dup_id}")
                break

    # ── 6. Prolongation continuity ─────────────────────────────────────────
    # Only the CONTINUITY BREAK (initial present but non-consecutive) triggers
    # à vérifier. A missing initial is now informational only ("Arrêt initial
    # non trouvé dans ce lot") and does NOT affect the document status.
    type_avis = _fv(fields, "type_avis")
    if type_avis == "prolongation" and nir and d_debut:
        prev_fins = [
            _parse_date(doc.get("date_fin"))
            for doc in existing_docs
            if doc.get("nir") == nir
            and doc.get("date_fin")
            and (not source_filename or doc.get("filename") != source_filename)
        ]
        valid_fins = [d for d in prev_fins if d is not None]
        if valid_fins:
            latest_end = max(valid_fins)
            expected_start = latest_end + timedelta(days=1)
            if expected_start != d_debut:
                warnings.append(
                    "Rupture de continuité : prolongation non consécutive à l'arrêt précédent"
                )
        # else: no prior found — informational only ("Arrêt initial non trouvé dans ce lot")
        # This does not change the document status.

    # ── 7. Signature ───────────────────────────────────────────────────────
    sig = _fv(fields, "signature_medecin")
    if sig == "non":
        warnings.append("Signature du médecin absente")

    # ── 8. Soft confidence threshold — THRESHOLD_FIELDS only ───────────────
    below = [
        _field_label(k)
        for k in THRESHOLD_FIELDS
        if k in fields
        and isinstance(fields[k], dict)
        and fields[k].get("value") is not None
        and _fc(fields, k) < threshold
    ]
    if below:
        warnings.append(f"Confiance insuffisante sur : {', '.join(below)}")

    if blocking:
        return "bloquant", " | ".join(blocking)
    if warnings:
        return "a_verifier", " | ".join(warnings)
    return "valide", ""


_LABELS: dict[str, str] = {
    "type_avis":                        "Type d'avis",
    "nom":                              "Nom",
    "prenom":                           "Prénom",
    "nir":                              "NIR",
    "employeur":                        "Employeur",
    "date_prescription":                "Date de prescription",
    "date_debut":                       "Date de début",
    "date_fin":                         "Date de fin",
    "sorties":                          "Sorties",
    "sorties_sans_restriction_a_partir": "Sorties sans restriction à partir du",
    "temps_partiel_therapeutique":      "Temps partiel thérapeutique",
    "accident_tiers":                   "Accident tiers",
    "medecin":                          "Médecin",
    "medecin_rpps":                     "N° RPPS",
    "signature_medecin":                "Signature médecin",
    "mode_saisie":                      "Mode de saisie",
}


def _field_label(name: str) -> str:
    return _LABELS.get(name, name)
