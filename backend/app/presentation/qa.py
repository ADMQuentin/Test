"""Quality control of a rendered deck, run before the file is saved.

For every shape that holds text, the width of each line is estimated (characters x 0.55 x font size / 72) and compared with the width of the
shape. A line that cannot wrap (no word wrap, or a single word wider than the shape) is first reduced in half-point steps down to 8 pt, then
truncated with « … ». Empty placeholders and shapes outside the canvas are also checked. Everything that is corrected is written to the
generation report; whatever still fails afterwards raises QualityError and the file is not delivered."""
from __future__ import annotations

from dataclasses import dataclass, field

EMU = 914400
MIN_FONT = 8.0
GLYPH = 0.55
TOL = 0.01          # inches


class QualityError(Exception):
    def __init__(self, incidents: list[dict]):
        self.incidents = incidents
        kinds = sorted({i["kind"] for i in incidents})
        super().__init__(f"{len(incidents)} défaut(s) non corrigé(s) : " + ", ".join(kinds))


@dataclass
class Report:
    slides: int = 0
    incidents: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(i["fixed"] for i in self.incidents)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for i in self.incidents:
            out[i["kind"]] = out.get(i["kind"], 0) + 1
        return out

    def as_dict(self, limit: int = 20) -> dict:
        return {"slides": self.slides, "ok": self.ok, "total": len(self.incidents), "counts": self.counts(), "incidents": self.incidents[:limit]}


def width_in(text: str, size: float) -> float:
    return len(text) * GLYPH * size / 72


def _avail(shape) -> float:
    tf = shape.text_frame
    left = tf.margin_left if tf.margin_left is not None else 91440
    right = tf.margin_right if tf.margin_right is not None else 91440
    return (shape.width - left - right) / EMU


def _sizes(para):
    runs = [r for r in para.runs if r.text]
    if not runs or any(r.font.size is None for r in runs):
        return runs, None                                   # inherited size: cannot be estimated
    return runs, [r.font.size.pt for r in runs]


def _line_width(runs, sizes) -> float:
    return sum(width_in(r.text, s) for r, s in zip(runs, sizes))


def _longest_word(runs, sizes) -> tuple[float, int, str]:
    best = (0.0, 0, "")
    for k, (r, s) in enumerate(zip(runs, sizes)):
        for w in r.text.split():
            ww = width_in(w, s)
            if ww > best[0]:
                best = (ww, k, w)
    return best


def _log(rep: Report, slide: int, shape, kind: str, detail: str, action: str, fixed: bool, text: str = "") -> None:
    rep.incidents.append({"slide": slide, "shape": (shape.name or "")[:40], "kind": kind, "detail": detail, "action": action, "fixed": fixed,
                          "extrait": " ".join(text.split())[:40]})


def _fix_paragraph(rep: Report, n: int, shape, para, wrap: bool, avail: float) -> None:
    runs, sizes = _sizes(para)
    if sizes is None:
        return

    def over() -> float:
        return (_line_width(runs, sizes) if not wrap else _longest_word(runs, sizes)[0]) - avail
    if over() <= TOL:
        return
    text = "".join(r.text for r in runs)
    kind = "ligne_trop_large" if not wrap else "mot_trop_long"
    start = max(sizes)
    while over() > TOL and max(sizes) - 0.5 >= MIN_FONT:
        sizes = [max(s - 0.5, MIN_FONT) if s > MIN_FONT else s for s in sizes]
        if max(sizes) <= MIN_FONT and over() > TOL:
            break
    for r, s in zip(runs, sizes):
        from pptx.util import Pt
        r.font.size = Pt(s)
    if over() <= TOL:
        _log(rep, n, shape, kind, f"{width_in(text, start):.2f} in pour {avail:.2f} in disponibles", f"police {start:g} → {max(sizes):g} pt", True, text)
        return
    # still too wide at the minimum size: cut with « … »
    if wrap:
        _, k, word = _longest_word(runs, sizes)
        r = runs[k]
        cpl = max(int(avail * 72 / (sizes[k] * GLYPH)), 2)
        r.text = r.text.replace(word, word[: cpl - 1] + "…")
    else:
        while over() > TOL and any(len(r.text) > 1 for r in runs):
            last = [r for r in runs if len(r.text) > 1][-1]
            last.text = last.text.rstrip("… ")[:-1].rstrip() + "…"
    fixed = over() <= TOL
    _log(rep, n, shape, kind, f"{width_in(text, start):.2f} in pour {avail:.2f} in disponibles", f"police {start:g} → {max(sizes):g} pt puis texte tronqué", fixed, text)


def _text_pass(rep: Report, prs) -> None:
    for n, slide in enumerate(prs.slides, start=1):
        for shape in slide.shapes:
            if not shape.has_text_frame or not shape.text_frame.text.strip():
                continue
            if shape.width is None:
                continue
            wrap = shape.text_frame.word_wrap is not False
            avail = _avail(shape)
            for para in shape.text_frame.paragraphs:
                _fix_paragraph(rep, n, shape, para, wrap, avail)


def _is_empty_placeholder(shape) -> bool:
    if not shape.is_placeholder:
        return False
    if shape.has_text_frame:
        return not shape.text_frame.text.strip()
    if getattr(shape, "has_table", False) or getattr(shape, "has_chart", False):
        return False
    return type(shape).__name__ in ("SlidePlaceholder", "PicturePlaceholder", "ChartPlaceholder", "TablePlaceholder")


def _empty_pass(rep: Report, prs) -> None:
    for n, slide in enumerate(prs.slides, start=1):
        for shape in list(slide.shapes):
            if _is_empty_placeholder(shape):
                shape._element.getparent().remove(shape._element)
                _log(rep, n, shape, "placeholder_vide", "emplacement sans contenu", "supprimé", True)


def _canvas_pass(rep: Report, prs) -> None:
    W, H = prs.slide_width, prs.slide_height
    tol = int(TOL * EMU)
    for n, slide in enumerate(prs.slides, start=1):
        for shape in slide.shapes:
            if shape.left is None or shape.width is None:
                continue
            l, t, w, h = shape.left, shape.top, shape.width, shape.height
            if l >= -tol and t >= -tol and l + w <= W + tol and t + h <= H + tol:
                continue
            nw, nh = min(w, W), min(h, H)
            nl, nt = max(0, min(l, W - nw)), max(0, min(t, H - nh))
            shape.left, shape.top, shape.width, shape.height = nl, nt, nw, nh
            _log(rep, n, shape, "hors_canevas", f"forme à ({l / EMU:.2f}, {t / EMU:.2f}) de {w / EMU:.2f} x {h / EMU:.2f} in", "recadrée dans le canevas", True,
                 shape.text_frame.text if shape.has_text_frame else "")


def verify(prs) -> list[dict]:
    """Checks without changing anything: the defects that remain."""
    left: list[dict] = []
    W, H = prs.slide_width, prs.slide_height
    tol = int(TOL * EMU)
    for n, slide in enumerate(prs.slides, start=1):
        for shape in slide.shapes:
            if _is_empty_placeholder(shape):
                left.append({"slide": n, "shape": shape.name, "kind": "placeholder_vide"})
            if shape.left is not None and shape.width is not None and not (
                    shape.left >= -tol and shape.top >= -tol and shape.left + shape.width <= W + tol and shape.top + shape.height <= H + tol):
                left.append({"slide": n, "shape": shape.name, "kind": "hors_canevas"})
            if shape.has_text_frame and shape.text_frame.text.strip() and shape.width is not None:
                wrap = shape.text_frame.word_wrap is not False
                avail = _avail(shape)
                for para in shape.text_frame.paragraphs:
                    runs, sizes = _sizes(para)
                    if sizes is None:
                        continue
                    w = _longest_word(runs, sizes)[0] if wrap else _line_width(runs, sizes)
                    if w - avail > TOL:
                        left.append({"slide": n, "shape": shape.name, "kind": "ligne_trop_large" if not wrap else "mot_trop_long"})
    return left


def check_and_fix(prs) -> Report:
    """Correct what can be corrected, then verify. Raises QualityError when something still fails."""
    rep = Report(slides=len(prs.slides))
    _empty_pass(rep, prs)
    _text_pass(rep, prs)
    _canvas_pass(rep, prs)
    remaining = verify(prs)
    if remaining:
        raise QualityError(remaining)
    return rep
