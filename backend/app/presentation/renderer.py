"""Plan JSON -> .pptx on the HR Path template.

The helpers (ph, set_text, set_bullets, box, label, arrow, notes, table_slide, remove_empty_placeholders) are the ones of
reference_renderer_hrpath.py, ported unchanged except that the presentation and the layout map are passed in instead of being globals.
Each slide type is a function render_<type>(prs, slide_data, layout_map, ctx=None); `slide_data` is the validated plan slide as a dict."""
from __future__ import annotations

import json
from datetime import date as _date

from app.presentation import qa
from app.presentation.normalize import fit_title, fr_date, normalize_plan
from io import BytesIO
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Inches, Pt

ASSETS = Path(__file__).resolve().parent / "assets"
TEMPLATES = {"hrpath": {"pptx": "HR_Path_template.pptx", "map": "HR_Path_template_layout_map.json"}}

NAVY = RGBColor(0x14, 0x1A, 0x3A)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GREY = RGBColor(0x5A, 0x5F, 0x75)
LIGHT = RGBColor(0xF2, 0xF0, 0xFA)
ACC = [MSO_THEME_COLOR.ACCENT_1, MSO_THEME_COLOR.ACCENT_2, MSO_THEME_COLOR.ACCENT_3,
       MSO_THEME_COLOR.ACCENT_4, MSO_THEME_COLOR.ACCENT_5, MSO_THEME_COLOR.ACCENT_6]
# hex equivalents (for cells needing explicit colors)
HEX = {1: "4609BB", 2: "8E18D1", 3: "B63EBD", 4: "154BC0", 5: "2486E5", 6: "33B8F3"}
TABLE_WIDTH = 8.87      # total width of the tables in the reference deck (inches)


class UnsupportedSlide(NotImplementedError):
    pass


class PlanContentError(ValueError):
    pass


# ── Helpers of the reference script ────────────────────────────────────────

def ph(slide, idx):
    for s in slide.placeholders:
        if s.placeholder_format.idx == idx:
            return s
    raise KeyError(idx)


def set_text(shape, text, size=None, bold=None, color=None, align=None):
    tf = shape.text_frame
    tf.text = ""  # clear
    para = tf.paragraphs[0]
    run = para.add_run(); run.text = text
    if size: run.font.size = Pt(size)
    if bold is not None: run.font.bold = bold
    if color is not None: run.font.color.rgb = color
    if align: para.alignment = align
    return run


def set_bullets(shape, items=None, size=None, color=None, bold_prefix=False):
    tf = shape.text_frame
    tf.text = ""
    first = True
    for it in items:
        para = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        if bold_prefix and " : " in it:
            a, b = it.split(" : ", 1)
            r1 = para.add_run(); r1.text = a + " : "; r1.font.bold = True
            r2 = para.add_run(); r2.text = b
            runs = [r1, r2]
        else:
            r = para.add_run(); r.text = it; runs = [r]
        for r in runs:
            if size: r.font.size = Pt(size)
            if color is not None: r.font.color.rgb = color
        para.space_after = Pt(4)


def box(slide, x, y, w, h, shape=MSO_SHAPE.ROUNDED_RECTANGLE, fill_theme=None, fill_rgb=None, line=False, text=None,
        size=10, bold=False, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, name=None):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill_theme is not None:
        s.fill.solid(); s.fill.fore_color.theme_color = fill_theme
    elif fill_rgb is not None:
        s.fill.solid(); s.fill.fore_color.rgb = fill_rgb
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = line if isinstance(line, RGBColor) else GREY; s.line.width = Pt(0.75)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    if name: s.name = name
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.12
    if text is not None:
        tf = s.text_frame; tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.06); tf.margin_top = tf.margin_bottom = Inches(0.03)
        tf.vertical_anchor = anchor
        lines = text if isinstance(text, list) else [text]
        for i, t in enumerate(lines):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = align
            if isinstance(t, tuple):
                txt, sz, bd = t
            else:
                txt, sz, bd = t, size, bold
            r = para.add_run(); r.text = txt; r.font.size = Pt(sz); r.font.bold = bd; r.font.color.rgb = color
    return s


def label(slide, x, y, w, h, text, size=9, bold=False, color=NAVY, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.02); tf.margin_top = tf.margin_bottom = Inches(0.01)
    tf.vertical_anchor = anchor
    lines = text if isinstance(text, list) else [text]
    for i, t in enumerate(lines):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = align
        if isinstance(t, tuple):
            txt, sz, bd = t
        else:
            txt, sz, bd = t, size, bold
        r = para.add_run(); r.text = txt; r.font.size = Pt(sz); r.font.bold = bd; r.font.color.rgb = color
    return tb


def arrow(slide, x1, y1, x2, y2, theme=MSO_THEME_COLOR.ACCENT_1, width=1.5, head=True):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.theme_color = theme; c.line.width = Pt(width)
    if head:
        ln = c.line._get_or_add_ln()
        from pptx.oxml.ns import qn
        from lxml import etree
        tail = etree.SubElement(ln, qn('a:tailEnd')); tail.set('type', 'triangle'); tail.set('w', 'med'); tail.set('len', 'med')
    return c


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


STATUS_COLORS = {"À décider": "B63EBD", "Planifié": "154BC0", "En cours": "2486E5", "Fait": "33B8F3"}


def table_slide(prs, lay, title, headers, rows, widths, status_col=None, font=10):
    s = prs.slides.add_slide(lay)
    set_text(ph(s, 0), title)
    tph = ph(s, 10)
    gf = tph.insert_table(len(rows) + 1, len(headers))
    t = gf.table
    total = sum(widths)
    for i, w in enumerate(widths):
        t.columns[i].width = Inches(w)
    for j, h in enumerate(headers):
        c = t.cell(0, j); c.text = ""
        r = c.text_frame.paragraphs[0].add_run(); r.text = h; r.font.bold = True; r.font.size = Pt(font); r.font.color.rgb = WHITE
        c.fill.solid(); c.fill.fore_color.theme_color = MSO_THEME_COLOR.ACCENT_1
        c.margin_top = c.margin_bottom = Inches(0.04)
    for i, row in enumerate(rows, start=1):
        for j, val in enumerate(row):
            c = t.cell(i, j); c.text = ""
            para = c.text_frame.paragraphs[0]
            r = para.add_run(); r.text = val; r.font.size = Pt(font); r.font.color.rgb = NAVY
            if j == 0 or (status_col is not None and j == status_col): r.font.bold = (j == 0)
            c.fill.solid(); c.fill.fore_color.rgb = LIGHT if i % 2 == 0 else WHITE
            c.margin_top = c.margin_bottom = Inches(0.04)
            if status_col is not None and j == status_col:
                col = STATUS_COLORS.get(val, "4609BB")
                c.fill.solid(); c.fill.fore_color.rgb = RGBColor.from_string(col); r.font.color.rgb = WHITE; r.font.bold = True
    return s


def remove_empty_placeholders(prs):
    """Remove empty placeholders so no prompt text remains in edit mode (same rule as the reference script)."""
    for sl in prs.slides:
        for shp in list(sl.placeholders):
            if shp.placeholder_format.type not in (None,) and not shp.has_text_frame:
                continue
            if shp.has_text_frame and shp.text_frame.text.strip() == "":
                shp._element.getparent().remove(shp._element)


# ── Template and layouts ───────────────────────────────────────────────────

def load_template(template: str = "hrpath"):
    """(presentation without the template's example slides, layout map)."""
    info = TEMPLATES[template]
    layout_map = json.loads((ASSETS / info["map"]).read_text(encoding="utf-8"))
    prs = Presentation(str(ASSETS / info["pptx"]))
    sld_id_lst = prs.slides._sldIdLst
    for sld_id in list(sld_id_lst):
        prs.part.drop_rel(sld_id.rId); sld_id_lst.remove(sld_id)
    return prs, layout_map


def _lay(prs, lm, key):
    return prs.slide_layouts[lm["layouts"][key]["index"]]


def _notes(slide, d):
    if d.get("notes"):
        notes(slide, d["notes"])


# ── Density rules: font steps of 2 pt (down to 8 pt) before splitting a slide in two « (1/2) » « (2/2) » ──
FONT_STEPS = (10, 8)
EMU = 914400


def _lines(text: str, size: float, width_in: float) -> int:
    """Estimated number of lines of `text` in a box `width_in` wide (average glyph width of about half the font size)."""
    cpl = max(8, int(width_in * 72 / (size * 0.5)))
    return max(1, -(-len(text) // cpl))


def _bullets_fit(items: list[str], width_in: float, height_in: float) -> float | None:
    for size in FONT_STEPS:
        used = sum(_lines(t, size, width_in) for t in items) * size * 1.2 / 72 + len(items) * 4 / 72
        if used <= height_in:
            return size
    return None


def _table_fit(headers, rows, widths, height_in) -> float | None:
    for size in FONT_STEPS:
        used = 0.0
        for r in [headers] + rows:
            used += max(_lines(str(c), size, max(w - 0.2, 0.5)) for c, w in zip(r, widths)) * size * 1.2 / 72 + 0.1
        if used <= height_in:
            return size
    return None


def _placeholder_in(prs, lay, idx):
    for p_ in lay.placeholders:
        if p_.placeholder_format.idx == idx:
            return p_.width / EMU, p_.height / EMU
    raise KeyError(idx)


def _halves(seq):
    k = -(-len(seq) // 2)
    return seq[:k], seq[k:]


def _split_titles(d):
    return [{**d, "titre": f"{d['titre']} ({n}/2)"} for n in (1, 2)]


def _bullets_of(text: str) -> list[str]:
    parts = [p.strip(" -•\t") for p in text.replace("\r", "").split("\n") if p.strip()]
    return parts if len(parts) > 1 else [q.strip() for q in text.split(" ; ") if q.strip()] or [text]


# ── Slide types ────────────────────────────────────────────────────────────

SUBTITLE_MAX = 60
_SEPARATORS = (" · ", " : ", " ; ", ", ", " | ", " - ")


def fit_subtitle(text: str, limit: int = SUBTITLE_MAX) -> tuple[str, float]:
    """(text, font size). Up to `limit` characters: 12 pt. Longer: 11 pt, then cut at the last separator that keeps it within the limit."""
    t = text.strip()
    if len(t) <= limit:
        return t, 12
    cut = -1
    for sep in _SEPARATORS:
        cut = max(cut, t.rfind(sep, 0, limit + 1))
    if cut >= limit // 3:
        return t[:cut].rstrip(" ,;:-|·"), 11
    k = t.rfind(" ", 0, limit)                                 # no separator: last word that fits
    return (t[:k] if k >= limit // 3 else t[:limit - 1]).rstrip(" ,;:-|·") + "…", 11


def render_couverture(prs, d, lm, ctx=None):
    cfg = lm["layouts"]["couverture"]
    s = prs.slides.add_slide(_lay(prs, lm, "couverture"))
    set_text(ph(s, cfg["title_idx"]), d["titre"], size=cfg.get("title_size_pt", 34))
    sub = d.get("sous_titre") or " · ".join(x for x in [(ctx or {}).get("client"), "Restitution", (ctx or {}).get("date")] if x)
    if sub:
        text, size = fit_subtitle(sub)
        set_text(ph(s, cfg["subtitle_idx"]), text, size=size)
    _notes(s, d)
    return s


def render_synthese(prs, d, lm, ctx=None):
    cfg = lm["layouts"]["synthese_kpi"]
    s = prs.slides.add_slide(_lay(prs, lm, "synthese_kpi"))
    set_text(ph(s, cfg["title_idx"]), d["titre"])
    for k, (ni, li) in zip(d["chiffres_cles"], cfg["kpi"]):
        set_text(ph(s, ni), k["valeur"], size=cfg.get("kpi_size_pt", 26))
        set_text(ph(s, li), k["legende"], size=9)
    if d.get("message"):
        set_text(ph(s, cfg["message_idx"]), d["message"], size=11)
    if d.get("sous_message"):
        set_text(ph(s, cfg["sub_message_idx"]), d["sous_message"], size=9)
    _notes(s, d)
    return s


def render_deux_colonnes(prs, d, lm, ctx=None):
    cfg = lm["layouts"]["deux_colonnes"]
    lay = _lay(prs, lm, "deux_colonnes")
    sizes = []
    for col, (ti, bi) in zip(d["colonnes"], cfg["columns"]):
        w, h = _placeholder_in(prs, lay, bi)
        sizes.append(_bullets_fit(col["puces"], w - 0.2, h - 0.1))
    if None in sizes and max(len(c["puces"]) for c in d["colonnes"]) > 1:     # does not fit even at 8 pt: split in two slides
        first, second = _split_titles(d)
        for part, which in ((first, 0), (second, 1)):
            part["colonnes"] = [{**c, "puces": _halves(c["puces"])[which]} for c in d["colonnes"]]
        render_deux_colonnes(prs, first, lm, ctx)
        return render_deux_colonnes(prs, second, lm, ctx)
    size = min(x for x in sizes if x) if any(sizes) else FONT_STEPS[-1]
    s = prs.slides.add_slide(lay)
    set_text(ph(s, cfg["title_idx"]), d["titre"])
    for col, (ti, bi) in zip(d["colonnes"], cfg["columns"]):
        set_text(ph(s, ti), col["titre"])
        set_bullets(ph(s, bi), col["puces"], size=size)
    _notes(s, d)
    return s


# Grid layouts by number of items: (maximum, layout key, style). "titled": title + text placeholders; "numbered": « 01 » label + text.
GRIDS = [(3, "trois_boites", "titled"), (4, "quatre_boites", "titled"), (5, "cinq_boites", "titled"),
         (6, "six_boites", "numbered"), (8, "huit_boites", "numbered")]


def grid_for(n: int) -> tuple[str, str]:
    for top, key, style in GRIDS:
        if n <= top:
            return key, style
    raise PlanContentError(f"Trop de boîtes ({n}) : 8 au maximum.")


def _prune_unused(s, lay, idx_list):
    """Delete the placeholders of unused slots, and hide the background panel (a layout shape, so it cannot be deleted on the slide)
    that sits behind them, found by position: a plain rectangle in the background colour is drawn over it."""
    spots = [(p_.left, p_.top, p_.width, p_.height) for p_ in lay.placeholders if p_.placeholder_format.idx in idx_list]
    for i in idx_list:
        try:
            el = ph(s, i)._element
            el.getparent().remove(el)
        except KeyError:
            pass
    panels = {}
    for shp in lay.shapes:
        if shp.is_placeholder or shp.shape_type != 1:           # only the autoshape panels
            continue
        for (x, y, w, h) in spots:
            cx, cy = x + w // 2, y + h // 2
            if shp.left <= cx <= shp.left + shp.width and shp.top <= cy <= shp.top + shp.height:
                panels[shp.shape_id] = shp
    for shp in panels.values():
        m = int(0.02 * EMU)
        cover = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, shp.left - m, shp.top - m, shp.width + 2 * m, shp.height + 2 * m)
        cover.fill.solid(); cover.fill.fore_color.theme_color = MSO_THEME_COLOR.BACKGROUND_1
        cover.line.fill.background(); cover.shadow.inherit = False
        cover.name = "Emplacement inutilisé"


def render_boites(prs, d, lm, ctx=None):
    """Grid of boxes: the layout follows the number of items (3, 4, 5, 6, 7-8); unused slots are removed, never left empty."""
    items = d["boites"]
    key, style = grid_for(len(items))
    cfg = lm["layouts"][key]
    lay = _lay(prs, lm, key)
    s = prs.slides.add_slide(lay)
    set_text(ph(s, cfg["title_idx"]), d["titre"])
    sub = d.get("sous_titre")
    if sub and cfg.get("subtitle_idx") is not None:
        set_text(ph(s, cfg["subtitle_idx"]), sub, size=11)
    notes_text = d.get("notes", "")
    if sub and cfg.get("subtitle_idx") is None:                 # this layout has no subtitle slot: keep it in the notes
        notes_text = (sub + "\n" + notes_text).strip()
    for i, (b, (a_idx, b_idx)) in enumerate(zip(items, cfg["boxes"])):
        if style == "titled":
            set_text(ph(s, a_idx), b["titre"])
            set_bullets(ph(s, b_idx), _bullets_of(b.get("texte") or "à compléter"), size=10 if key == "trois_boites" else 9)
        else:
            set_text(ph(s, a_idx), f"0{i + 1}")
            set_text(ph(s, b_idx), b["titre"] + (f" : {b['texte']}" if b.get("texte") else ""), size=9)
    unused = [i for pair in cfg["boxes"][len(items):] for i in pair]
    if unused:
        _prune_unused(s, lay, unused)
    if notes_text:
        notes(s, notes_text)
    return s


render_trois_boites = render_huit_boites = render_boites


MIN_COL = 1.1


def _widths(headers: list[str], rows: list[list[str]], total: float = TABLE_WIDTH) -> list[float]:
    """Column widths: `total` shared in proportion to the average length of the cells of each column, never narrower than 1.1 in."""
    n = len(headers)
    mean = [sum(len(str(c)) for c in [headers[j]] + [r[j] for r in rows]) / (len(rows) + 1) for j in range(n)]
    mean = [max(m, 1.0) for m in mean]
    floor = min(MIN_COL, total / n)
    fixed: set[int] = set()
    while True:
        free = [j for j in range(n) if j not in fixed]
        room = total - floor * len(fixed)
        raw = {j: room * mean[j] / sum(mean[k] for k in free) for j in free}
        low = [j for j in free if raw[j] < floor]
        if not low:
            break
        fixed.update(low)
    out = [floor if j in fixed else raw[j] for j in range(n)]
    out = [round(x, 2) for x in out]
    out[max(range(n), key=lambda j: out[j])] = round(out[max(range(n), key=lambda j: out[j])] + total - sum(out), 2)
    return out


def _table_slide_fit(prs, lm, d, headers, rows, status_col, notes_text, widths_fn):
    """A table slide: font 10 pt, then 8 pt, then split the rows in two slides if it still overflows."""
    lay = _lay(prs, lm, "tableau")
    widths = widths_fn(headers, rows)
    _, height = _placeholder_in(prs, lay, lm["layouts"]["tableau"]["table_placeholder_idx"])
    size = _table_fit(headers, rows, widths, height - 0.1)
    if size is None and len(rows) > 1:
        a, b = _halves(rows)
        t1, t2 = (f"{fit_title(d['titre'], 42)} ({n}/2)" for n in (1, 2))
        sa = d.get("statuts") or []
        _table_slide_fit(prs, lm, {**d, "titre": t1, "statuts": sa[: len(a)]}, headers, a, status_col, notes_text, widths_fn)
        return _table_slide_fit(prs, lm, {**d, "titre": t2, "statuts": sa[len(a):]}, headers, b, status_col, notes_text, widths_fn)
    s = table_slide(prs, lay, d["titre"], headers, rows, widths, status_col=status_col, font=size or FONT_STEPS[-1])
    if notes_text:
        notes(s, notes_text)
    return s


def render_tableau(prs, d, lm, ctx=None):
    headers = list(d["entetes"])
    rows = [list(r) for r in d["lignes"]]
    status_col = None
    if d.get("statuts"):                       # one status per row -> last column, coloured like the reference deck
        headers.append("Statut")
        rows = [r + [d["statuts"][i] if i < len(d["statuts"]) else ""] for i, r in enumerate(rows)]
        status_col = len(headers) - 1
    return _table_slide_fit(prs, lm, d, headers, rows, status_col, d.get("notes", ""), lambda h, r: _widths(h, r))


def render_participants(prs, d, lm, ctx=None):
    """People as a table, like « Participants et rôles » in the reference deck (name, function, role in the project)."""
    people = d["personnes"]
    if any(p.get("fonction") for p in people):
        headers = ["Nom", "Fonction", "Rôle dans le projet"]
        rows = [[p["nom"], p.get("fonction", ""), p.get("role") or "à compléter"] for p in people]
    else:
        headers = ["Nom", "Fonction et rôle"]
        rows = [[p["nom"], p.get("role") or "à compléter"] for p in people]
    return _table_slide_fit(prs, lm, d, headers, rows, None, d.get("notes", ""), lambda h, r: _widths(h, r))


def render_merci(prs, d, lm, ctx=None):
    cfg = lm["layouts"]["merci"]
    s = prs.slides.add_slide(_lay(prs, lm, "merci"))
    set_text(ph(s, cfg["title_idx"]), d["titre"])
    for c, (ni, di) in zip(d.get("contacts", []), cfg["contacts"]):
        set_text(ph(s, ni), c["nom"])
        set_text(ph(s, di), c.get("role") or "à compléter")
    _notes(s, d)
    return s


# ── Native-shape slides (ported from the reference script) ────────────────

STEP_LABEL_MAX = 26
STEP_NOTE_MAX = 40
MIN_FONT = 8.0


def _wrap_lines(text: str, size: float, width_in: float) -> int | None:
    """Lines needed without ever breaking a word (average glyph width 0.55 em); None when a single word is wider than the box."""
    cpl = int(width_in * 72 / (size * 0.55))
    lines, cur = 1, 0
    for w in text.split():
        if len(w) > cpl:
            return None
        if cur and cur + 1 + len(w) > cpl:
            lines, cur = lines + 1, len(w)
        else:
            cur = cur + 1 + len(w) if cur else len(w)
    return lines


def fit_text(text: str, size: float, width_in: float, max_lines: int, min_size: float = MIN_FONT) -> tuple[str, float, bool]:
    """(text, font size, truncated). Font down in half-point steps to `min_size` until the text fits `max_lines` lines with no broken word;
    then truncated at a word with « … »."""
    t = " ".join(text.split())
    sz = float(size)
    while sz >= min_size:
        n = _wrap_lines(t, sz, width_in)
        if n is not None and n <= max_lines:
            return t, sz, False
        sz -= 0.5
    sz = min_size
    words = t.split()
    while words:
        cand = " ".join(words) + "…"
        n = _wrap_lines(cand, sz, width_in)
        if n is not None and n <= max_lines:
            return cand, sz, True
        words.pop()
    cpl = max(int(width_in * 72 / (sz * 0.55)), 2)                  # a single word wider than the box: cut it
    return t[: cpl - 1] + "…", sz, True


def render_processus(prs, d, lm, ctx=None):
    """Chevrons, four per row (rows 1.55 in apart). Label up to 26 characters, caption up to 40: beyond that the font shrinks, then the text is cut."""
    s = prs.slides.add_slide(_lay(prs, lm, "titre_seul_schemas"))
    set_text(ph(s, lm["layouts"]["titre_seul_schemas"]["title_idx"]), d["titre"])
    x0, y0, w, h, gap = 0.55, 2.05, 2.25, 0.62, 0.05
    for i, st in enumerate(d["etapes"]):
        row, col = divmod(i, 4)
        x = x0 + col * (w + gap); y = y0 + row * 1.55
        lab = st["libelle"].strip()
        if len(lab) > STEP_LABEL_MAX * 2:                          # far above the limit: cut before fitting
            lab = lab[: STEP_LABEL_MAX * 2 - 1].rstrip() + "…"
        txt, sz, _ = fit_text(f"{i + 1}. {lab}", 9.5 if len(lab) <= STEP_LABEL_MAX else 9.0, w - 0.62 - 0.12, 2)
        c = box(s, x, y, w, h, MSO_SHAPE.CHEVRON if col else MSO_SHAPE.PENTAGON, fill_theme=ACC[(i % 4)], text=[(txt, sz, True)])
        c.text_frame.word_wrap = True
        note = st.get("detail") or ("Validation requise" if st.get("validation") else "")
        if note:
            ntxt, nsz, _ = fit_text(note, 8.5, w - 0.3 - 0.04, 3 if len(note) > STEP_NOTE_MAX else 2)
            lb = label(s, x + 0.15, y + h + 0.08, w - 0.3, 0.5, ntxt, size=nsz, color=GREY, align=PP_ALIGN.CENTER)
            lb.text_frame.auto_size = MSO_AUTO_SIZE.NONE
            lb.height = Inches(0.5)
    if d.get("constat"):
        box(s, 0.55, 4.55, 9.15, 0.55, fill_rgb=LIGHT, text=[(d["constat"], 9, False)], color=NAVY, align=PP_ALIGN.LEFT)
    _notes(s, d)
    return s


def render_integrations(prs, d, lm, ctx=None):
    """Hub in the centre, up to six systems around it, an arrow per flow (dark = outgoing, light = incoming)."""
    s = prs.slides.add_slide(_lay(prs, lm, "titre_seul_schemas"))
    set_text(ph(s, lm["layouts"]["titre_seul_schemas"]["title_idx"]), d["titre"])
    cx, cy, cw, chh = 3.75, 2.95, 2.5, 1.0
    hub_text = [(d.get("hub") or "Système central", 10, True)] + ([(d["hub_module"], 12, True)] if d.get("hub_module") else [])
    box(s, cx, cy, cw, chh, fill_theme=ACC[0], text=hub_text)
    slots = [(0.5, 2.0), (3.75, 2.0), (7.0, 2.0), (0.5, 4.2), (3.75, 4.2), (7.0, 4.2)]
    # (outgoing arrow, incoming arrow) per slot: hub -> system, system -> hub
    flows = [
        ((cx, cy + 0.3, 3.0, 2.55), (3.0, 2.3, cx, cy + 0.1)),
        ((5.0, cy, 5.0, 2.78), (5.0, 2.78, 5.0, cy)),
        ((cx + cw, cy + 0.3, 7.0, 2.55), (7.0, 2.3, cx + cw, cy + 0.1)),
        ((cx, cy + 0.75, 3.0, 4.35), (3.0, 4.2, cx, cy + 0.95)),
        ((5.0, cy + chh, 5.0, 4.2), (5.0, 4.2, 5.0, cy + chh)),
        ((cx + cw, cy + 0.75, 7.0, 4.35), (7.0, 4.2, cx + cw, cy + 0.95)),
    ]
    systems = d["systemes"][: len(slots)]
    for sysd, (x, y) in zip(systems, slots):
        box(s, x, y, 2.5, 0.78, fill_rgb=LIGHT, text=[(sysd["nom"], 9.5, True), (sysd.get("frequence") or "", 8, False)], color=NAVY)
    for sysd, (out, inc) in zip(systems, flows):
        if sysd["sens"] in ("sortant", "bidirectionnel"):
            arrow(s, *out)
        if sysd["sens"] in ("entrant", "bidirectionnel"):
            arrow(s, *inc, theme=ACC[4])
    label(s, 0.5, 5.05, 9, 0.25, f"Flèches foncées : flux sortants de {d.get('hub_module') or d.get('hub') or 'la solution'}. Flèches claires : flux entrants.", size=8, color=GREY)
    _notes(s, d)
    return s


_LEVEL = {"faible": 0, "moyen": 1, "eleve": 2}
_RISK_COLORS = [["33B8F3", "2486E5", "154BC0"], ["2486E5", "154BC0", "8E18D1"], ["154BC0", "8E18D1", "B63EBD"]]


RISK_GRID_Y = 2.1          # content starts at 1.95 in on content layouts
RISK_IMPACT_Y = 1.82       # « Impact » just above the column of levels
RISK_LEGEND_Y = 2.05       # right-hand list


def render_risques(prs, d, lm, ctx=None):
    """3x3 impact x probability matrix with numbered risks, and the list of actions on the right."""
    s = prs.slides.add_slide(_lay(prs, lm, "titre_seul_schemas"))
    set_text(ph(s, lm["layouts"]["titre_seul_schemas"]["title_idx"]), d["titre"])
    risks = d["risques"]
    gx, gy, cell = 1.25, RISK_GRID_Y, 0.85
    for r in range(3):          # r = impact level, bottom to top
        for c in range(3):      # c = probability
            x = gx + c * cell; y = gy + (2 - r) * cell
            box(s, x, y, cell - 0.04, cell - 0.04, MSO_SHAPE.RECTANGLE, fill_rgb=RGBColor.from_string(_RISK_COLORS[r][c]))
    label(s, gx - 0.8, RISK_IMPACT_Y, 0.8, 0.25, "Impact", size=9, bold=True, color=NAVY)
    for i, t in enumerate(["Fort", "Moyen", "Faible"]):
        label(s, gx - 0.8, gy + i * cell + 0.28, 0.75, 0.3, t, size=8, color=GREY)
    label(s, gx, gy + 3 * cell + 0.02, 3 * cell, 0.25, "Probabilité", size=9, bold=True, color=NAVY, align=PP_ALIGN.CENTER)
    for i, t in enumerate(["Faible", "Moyenne", "Forte"]):
        label(s, gx + i * cell, gy + 3 * cell + 0.23, cell, 0.25, t, size=8, color=GREY, align=PP_ALIGN.CENTER)
    placed = {}
    for i, rk in enumerate(risks):
        c = _LEVEL[rk["probabilite"]]; r = _LEVEL[rk["impact"]]
        k = (r, c); n = placed.get(k, 0); placed[k] = n + 1
        x = gx + c * cell + 0.1 + n * 0.4; y = gy + (2 - r) * cell + 0.24
        box(s, x, y, 0.36, 0.36, MSO_SHAPE.OVAL, fill_rgb=WHITE, text=[(str(i + 1), 9, True)], color=NAVY)
    lx = 4.9
    label(s, lx, RISK_LEGEND_Y, 4.6, 0.3, "Risques et actions de maîtrise", size=10, bold=True, color=NAVY)
    step = min(0.57, (5.15 - (RISK_LEGEND_Y + 0.35)) / max(len(risks), 1))
    for i, rk in enumerate(risks):
        y = RISK_LEGEND_Y + 0.37 + i * step
        box(s, lx, y + 0.05, 0.34, 0.34, MSO_SHAPE.OVAL, fill_theme=ACC[0], text=[(str(i + 1), 9, True)])
        label(s, lx + 0.45, y, 4.3, step - 0.02, [(rk["libelle"], 9, True), (rk.get("action") or "", 8.5, False)], color=NAVY)
    _notes(s, d)
    return s


_MONTHS = ["Janv.", "Fév.", "Mars", "Avr.", "Mai", "Juin", "Juil.", "Août", "Sept.", "Oct.", "Nov.", "Déc."]
_SHORT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


_FR_MONTHS = {"janvier": 1, "janv": 1, "fevrier": 2, "fevr": 2, "mars": 3, "avril": 4, "avr": 4, "mai": 5, "juin": 6, "juillet": 7, "juil": 7,
              "aout": 8, "septembre": 9, "sept": 9, "octobre": 10, "oct": 10, "novembre": 11, "nov": 11, "decembre": 12, "dec": 12}


def _ymd(text: str, end: bool = False) -> tuple[int, int, int]:
    """(year, month, day) from 2026-11-03, 2026-11, 03/11/2026, 11/2026 or French text (« mai 2027 », « 1er avr. 2027 », « à partir de mai 2027 »).
    Without a day: the 1st (start) or the 30th (end)."""
    import re
    import unicodedata
    t = text.strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", t) or None
    if m:
        y, mo, dd = int(m[1]), int(m[2]), m[3]
    else:
        m = re.fullmatch(r"(?:(\d{1,2})/)?(\d{1,2})/(\d{4})", t)
        if m:
            y, mo, dd = int(m[3]), int(m[2]), m[1]
        else:
            plain = "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")
            m = re.search(r"(?:(\d{1,2})(?:er)?\s+)?([a-z]+)\.?\s+(\d{4})\b", plain)
            if not m or m[2] not in _FR_MONTHS:
                raise ValueError(f"Date illisible dans le planning : « {text} » (formats : 2026-11-03, 2026-11, 03/11/2026, mai 2027).")
            y, mo, dd = int(m[3]), _FR_MONTHS[m[2]], m[1]
    if not 1 <= mo <= 12:
        raise ValueError(f"Mois invalide dans le planning : « {text} ».")
    return y, mo, int(dd) if dd else (30 if end else 1)


BAR_TEXT_MIN = 1.2         # a bar shorter than this never holds text
AXIS_L, AXIS_R = 0.6, 9.4  # timeline, inches
LABEL_LIMIT = (0.5, 9.6)   # labels stay inside the content area


def _text_w(text: str, size: float) -> float:
    return len(text) * 0.55 * size / 72 + 0.1


def place_label(text, size, bar, bars, taken, limit=LABEL_LIMIT):
    """Position of a bar label as (mode, x, width): right of the bar, else left, else above it (7.5 pt).
    A side is refused when the label leaves the content area or touches another bar or label (rectangles are in the bar's row band)."""
    x, y, w, h = bar
    lw = _text_w(text, size)

    def clash(rx, ry, rw, rh):
        for (bx, by, bw, bh) in list(bars) + list(taken):
            if (bx, by, bw, bh) == bar:
                continue
            if rx < bx + bw and rx + rw > bx and ry < by + bh and ry + rh > by:
                return True
        return False
    band_y, band_h = y + (h - 0.2) / 2, 0.2
    if x + w + 0.06 + lw <= limit[1] and not clash(x + w + 0.06, band_y, lw, band_h):
        return "right", x + w + 0.06, lw
    if x - 0.06 - lw >= limit[0] and not clash(x - 0.06 - lw, band_y, lw, band_h):
        return "left", x - 0.06 - lw, lw
    lw = _text_w(text, 7.5)
    return "above", min(max(x, limit[0]), limit[1] - lw), lw


def render_planning(prs, d, lm, ctx=None):
    """Timeline: month header, one bar per work package, dashed milestone lines with diamonds.
    The scale covers every date (a work package with only a start is a one-month bar « à partir de »);
    labels never wrap and never overlap a bar; a bar under 1.2 in holds no text."""
    s = prs.slides.add_slide(_lay(prs, lm, "titre_seul_schemas"))
    set_text(ph(s, lm["layouts"]["titre_seul_schemas"]["title_idx"]), d["titre"])
    # Work packages and milestones whose dates are missing ("à compléter") cannot be placed: they are listed under the timeline instead
    lots, jalons, unplaced = [], [], []
    for l in d["lots"]:
        try:
            start = _ymd(l["debut"])
            fin = (l.get("fin") or "").strip()
            if fin:
                lots.append([l["libelle"], start, _ymd(fin, True), False])
            else:                                               # only a start: one month, « à partir de »
                lots.append([l["libelle"], start, (start[0], start[1], 30), True])
        except ValueError:
            unplaced.append(l["libelle"])
    for j in d.get("jalons", []):
        try:
            jalons.append((j["libelle"], _ymd(j["date"]), bool(j.get("bascule"))))
        except ValueError:
            unplaced.append(j["libelle"])
    if not lots:                       # nothing can be placed on an axis: list everything that still needs a date
        label(s, 0.6, 2.1, 8.8, 1.2, [("Dates à compléter", 11, True)] + [(f"• {n}", 10, False) for n in unplaced], color=NAVY)
        _notes(s, d)
        return s
    points = [x[1] for x in lots] + [x[2] for x in lots] + [j[1] for j in jalons]
    first = min(y * 12 + m - 1 for y, m, _ in points)
    last = max(y * 12 + m - 1 for y, m, _ in points)
    n = last - first + 1
    months = []
    for k in range(n):
        idx = first + k
        yy, mm = divmod(idx, 12)
        months.append(f"{_MONTHS[mm]} {str(yy)[2:]}" if (k == 0 or mm == 0) else _MONTHS[mm])
    tx, tw, ty = AXIS_L, AXIS_R - AXIS_L, 2.0
    mw = tw / len(months)
    for i, m in enumerate(months):
        box(s, tx + i * mw, ty, mw - 0.03, 0.3, MSO_SHAPE.RECTANGLE, fill_rgb=LIGHT, text=[(m, 8.5 if len(months) <= 8 else 7.5, True)], color=NAVY)

    def mpos(ymd):  # position on the axis
        y, mo, day = ymd
        return tx + ((y * 12 + mo - 1 - first) + (day - 1) / 30.0) * mw

    # pass 1: horizontal geometry and where each label goes (bars in rows of the same band height)
    cnt = len(lots)
    step = min(0.5, 2.0 / cnt)
    bar_h = min(0.34, step - 0.06)
    geo = []
    for i, (name, a, b, from_only) in enumerate(lots):
        x1 = mpos(a); bw = max(mpos(b) - x1, 0.35)
        text = f"{name} : à partir de {fr_date(a[0], a[1])}" if from_only else name
        geo.append({"i": i, "x": x1, "w": bw, "text": text, "name": name, "from_only": from_only})
    rows_y = [2.5 + i * step for i in range(cnt)]
    bars = [(g["x"], rows_y[g["i"]], g["w"], bar_h) for g in geo]
    taken: list = []
    for g in geo:
        bar = bars[g["i"]]
        inside = g["w"] >= BAR_TEXT_MIN and not g["from_only"] and _text_w(g["name"], 8) <= g["w"] - 0.04
        if inside:
            g["mode"] = "inside"
            continue
        g["mode"], g["lx"], g["lw"] = place_label(g["text"], 8.5, bar, bars, taken)
        if g["mode"] != "above":
            taken.append((g["lx"], bar[1] + (bar_h - 0.2) / 2, g["lw"], 0.2))
    # pass 2: a row whose label goes above its bar gets 0.17 in of room above
    extra = 0.17
    ys, y = [], 2.5
    for g in geo:
        if g["mode"] == "above":
            y += extra
        ys.append(y)
        y += step
    over = ys[-1] + bar_h - 4.5
    if over > 0:                                                # too tall: tighten the rows evenly
        k = (4.5 - 2.5 - bar_h) / max(ys[-1] - 2.5, 0.01)
        ys = [2.5 + (v - 2.5) * k for v in ys]
    for g, y in zip(geo, ys):
        i = g["i"]
        fill = {"fill_theme": ACC[i % 6]}
        if g["mode"] == "inside":
            box(s, g["x"], y, g["w"], bar_h, text=[(g["name"], 8 if g["w"] < 1.9 else 8.5, True)], **fill)
            continue
        box(s, g["x"], y, g["w"], bar_h, **fill)                # no text inside: short bar, or a « à partir de » bar
        if g["mode"] == "above":
            lb = label(s, g["lx"], y - 0.17, g["lw"], 0.16, g["text"], size=7.5, bold=True, color=NAVY)
        else:
            lb = label(s, g["lx"], y + (bar_h - 0.2) / 2, g["lw"], 0.2, g["text"], size=8.5, bold=True, color=NAVY,
                       align=PP_ALIGN.RIGHT if g["mode"] == "left" else PP_ALIGN.LEFT)
        lb.text_frame.word_wrap = False
    # milestones: dashed line, diamond, label centred under it (a second row when two labels would touch)
    last_end = {0: -9.0, 1: -9.0}
    for name, ymd, bascule in sorted(jalons, key=lambda j: j[1]):
        x = mpos(ymd)
        line = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(ty + 0.3), Inches(x), Inches(4.7))
        line.line.color.rgb = GREY; line.line.width = Pt(0.75); line.line.dash_style = 4
        box(s, x - 0.13, 4.62, 0.26, 0.26, MSO_SHAPE.DIAMOND, fill_theme=ACC[2] if bascule else ACC[0])
        text = f"{name} {fr_date(*ymd)}"
        lw = _text_w(text, 8)
        lx = min(max(x - lw / 2, LABEL_LIMIT[0]), LABEL_LIMIT[1] - lw)
        row = 0 if lx >= last_end[0] + 0.05 else 1
        last_end[row] = lx + lw
        lb = label(s, lx, 4.9 + row * 0.2, lw, 0.2, text, size=8, bold=bascule, color=NAVY, align=PP_ALIGN.CENTER)
        lb.text_frame.word_wrap = False
    if unplaced:
        label(s, 1.6, 5.3, 6.8, 0.2, "Dates à compléter : " + ", ".join(unplaced), size=8, color=GREY)
    _notes(s, d)
    return s


RENDERERS = {
    "couverture": render_couverture, "synthese": render_synthese, "deux_colonnes": render_deux_colonnes,
    "trois_boites": render_trois_boites, "huit_boites": render_huit_boites, "tableau": render_tableau,
    "participants": render_participants, "merci": render_merci,
    "processus": render_processus, "integrations": render_integrations, "risques": render_risques, "planning": render_planning,
}


def supported_types() -> list[str]:
    return list(RENDERERS)


def filename(client: str, date: str = "") -> str:
    safe = "".join(c if c.isalnum() else "_" for c in (client or "Client").strip()).strip("_") or "Client"
    return f"Restitution_{safe}_{date or _date.today().isoformat()}.pptx"


def render_plan_report(plan: dict, template: str = "hrpath", normalize: bool = True, on_slide=None) -> tuple[bytes, dict]:
    """Render a validated plan (dict) to .pptx bytes and the generation report of the quality control.
    `on_slide(i, prs, first, last)` is called after each plan slide. Raises UnsupportedSlide for types not available, PlanContentError for unreadable content, qa.QualityError when the control fails
    even after correction (the file is then not delivered)."""
    if normalize:
        plan = normalize_plan(plan)
    missing = sorted({s["type"] for s in plan["slides"] if s["type"] not in RENDERERS})
    if missing:
        raise UnsupportedSlide("Types de slide pas encore pris en charge : " + ", ".join(missing))
    prs, lm = load_template(template)
    ctx = {"client": plan.get("client", ""), "date": plan.get("date", "")}
    spans: list[list[int]] = []                        # for each plan slide, the first and last slide of the file it produced
    for i, sd in enumerate(plan["slides"]):
        before = len(prs.slides)
        try:
            RENDERERS[sd["type"]](prs, sd, lm, ctx)
        except ValueError as exc:                      # e.g. an unreadable date in the planning
            raise PlanContentError(str(exc)) from exc
        spans.append([before, len(prs.slides) - 1])
        if on_slide:                                   # progress: plan slide i is rendered (it may take two slides of the file)
            on_slide(i, prs, before, len(prs.slides) - 1)
    remove_empty_placeholders(prs)
    report = qa.check_and_fix(prs)
    buf = BytesIO()
    prs.save(buf)
    out = report.as_dict()
    out["spans"] = spans
    return buf.getvalue(), out


def render_plan(plan: dict, template: str = "hrpath", normalize: bool = True) -> bytes:
    """Same as render_plan_report, bytes only."""
    return render_plan_report(plan, template, normalize)[0]
