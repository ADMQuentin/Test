"""Plan normalisation, run on the plan before rendering (rules of code, not instructions to the model).

- dates written anywhere in a text are shown in short French (« 14 nov. 2026 », « 1er avr. 2027 »), never ISO;
- em and en dashes become « : » in titles and a comma in running text;
- slide titles are cut at 48 characters;
- a table keeps a status column only when the plan gives a real status."""
from __future__ import annotations

import copy
import re

SLIDE_TITLE_MAX = 48
MONTHS_SHORT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
# Fields that stay machine-readable: the renderer parses them (the timeline) and formats them itself when it draws.
RAW_DATE_KEYS = {"debut", "fin", "date"}      # `date` of a milestone; the plan's own date is handled apart

_DASH = re.compile(r"\s*[–—]\s*")
_ISO = re.compile(r"(?<![\d-])(\d{4})-(\d{1,2})(?:-(\d{1,2}))?(?![\d-])")
_FR = re.compile(r"(?<![\d/])(?:(\d{1,2})/)?(\d{1,2})/(\d{4})(?![\d/])")


def fr_date(year: int, month: int, day: int | None = None) -> str:
    """« 14 nov. 2026 », « 1er avr. 2027 », or « nov. 2026 » without a day."""
    if not 1 <= month <= 12:
        raise ValueError(f"mois invalide : {month}")
    mon = MONTHS_SHORT[month - 1]
    if not day:
        return f"{mon} {year}"
    return f"{'1er' if day == 1 else day} {mon} {year}"


def format_dates(text: str) -> str:
    """Rewrite every ISO (2026-11-14, 2026-11) or numeric French (14/11/2026, 11/2026) date found in `text`; anything else is left alone."""
    def iso(m: re.Match) -> str:
        y, mo, d = int(m[1]), int(m[2]), m[3]
        if not 1 <= mo <= 12 or (d and not 1 <= int(d) <= 31):
            return m[0]
        return fr_date(y, mo, int(d) if d else None)

    def fr(m: re.Match) -> str:
        d, mo, y = m[1], int(m[2]), int(m[3])
        if not 1 <= mo <= 12 or (d and not 1 <= int(d) <= 31):
            return m[0]
        return fr_date(y, mo, int(d) if d else None)

    return _FR.sub(fr, _ISO.sub(iso, text))


def dashes(text: str, title: bool = False) -> str:
    """Em / en dashes → « : » in a title, a comma in a text. A leading or trailing dash (bullet marker) is simply dropped."""
    if not any(c in text for c in "–—"):
        return text
    t = text.strip()
    t = re.sub(r"^[–—]\s*|\s*[–—]$", "", t)
    t = _DASH.sub(" : " if title else ", ", t)
    return re.sub(r"\s+,", ",", t)


def fit_title(title: str, limit: int = SLIDE_TITLE_MAX) -> str:
    """At most `limit` characters: cut at the last separator or space, then « … »."""
    t = title.strip()
    if len(t) <= limit:
        return t
    cut = t[: limit - 1]
    for sep in (" : ", ", ", " "):
        i = cut.rfind(sep)
        if i >= limit // 2:
            cut = cut[:i]
            break
    return cut.rstrip(" ,:;-") + "…"


def _walk(node, key: str = ""):
    if isinstance(node, dict):
        return {k: (v if k == "type" else _walk(v, k)) for k, v in node.items()}
    if isinstance(node, list):
        return [_walk(v, key) for v in node]
    if isinstance(node, str):
        if key in RAW_DATE_KEYS:
            return node
        return dashes(format_dates(node), title=(key == "titre"))
    return node


def normalize_plan(plan: dict) -> dict:
    """A normalised copy of the plan (the input is not modified). The `date` of the plan is shown in French; the file name uses the original."""
    out = copy.deepcopy(plan)
    out["slides"] = _walk(out.get("slides", []))
    for k in ("client", "date"):
        if isinstance(out.get(k), str):
            out[k] = dashes(format_dates(out[k]))
    for s in out.get("slides", []):
        if isinstance(s.get("titre"), str):
            s["titre"] = fit_title(s["titre"])
        if s.get("type") == "tableau":
            st = [x for x in (s.get("statuts") or [])]
            if not any(isinstance(x, str) and x.strip() for x in st):
                s["statuts"] = []
    return out
