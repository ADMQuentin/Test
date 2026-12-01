"""Thumbnail model of a rendered slide: the shapes of the real .pptx (position, fill, text) as plain JSON.

The browser draws it as an SVG (thumbnails, full-screen preview) and the server draws it with Pillow (the preview PDF when no office
converter is installed). It is a faithful picture of the layout the engine produced (same shapes, same positions, same texts), not a
pixel copy of what PowerPoint would display (fonts and the template's own artwork are simplified)."""
from __future__ import annotations

EMU = 914400
NAVY = "#141A3A"
WHITE = "#FFFFFF"
ACCENT = {"ACCENT_1": "#4609BB", "ACCENT_2": "#8E18D1", "ACCENT_3": "#B63EBD", "ACCENT_4": "#154BC0", "ACCENT_5": "#2486E5", "ACCENT_6": "#33B8F3",
          "BACKGROUND_1": "#FFFFFF", "LIGHT_1": "#FFFFFF", "TEXT_1": "#000000", "DARK_1": "#000000", "TEXT_2": NAVY, "DARK_2": NAVY}
KIND = {"ROUNDED_RECTANGLE": "round", "RECTANGLE": "rect", "OVAL": "oval", "CHEVRON": "chevron", "PENTAGON": "pentagon", "DIAMOND": "diamond"}
ALIGN = {"LEFT": "l", "CENTER": "c", "RIGHT": "r"}


def is_dark(hexcolor: str | None) -> bool:
    """True when white text reads better on this fill (relative luminance below 0.6)."""
    if not hexcolor or len(hexcolor) != 7:
        return False
    r, g, b = (int(hexcolor[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.6


def _inch(v) -> float:
    return round((v or 0) / EMU, 3)


def _color(fmt) -> str | None:
    """Solid colour of a fill or a font as #RRGGBB, or None."""
    try:
        if fmt.type is None:
            return None
        c = fmt.fore_color if hasattr(fmt, "fore_color") else fmt
        if c.type is None:
            return None
        if c.type == 1:                                   # MSO_COLOR_TYPE.RGB
            return f"#{c.rgb}"
        return ACCENT.get(str(c.theme_color).split(".")[-1].split(" ")[0])
    except Exception:
        return None


def _fill(shape) -> str | None:
    try:
        if shape.fill.type != 1:                          # MSO_FILL.SOLID
            return None
        return _color(shape.fill)
    except Exception:
        return None


def _paras(tf, default_size: float, default_bold: bool, default_color: str) -> list[dict]:
    out = []
    for p in tf.paragraphs:
        runs = [r for r in p.runs if r.text]
        text = "".join(r.text for r in runs) if runs else ""
        if not text.strip():
            continue
        r0 = runs[0]
        try:
            col = _color(r0.font.color) if r0.font.color and r0.font.color.type is not None else None
        except Exception:
            col = None
        al = ALIGN.get(str(p.alignment).split(".")[-1].split(" ")[0], "l") if p.alignment is not None else "l"
        out.append({"t": text, "s": r0.font.size.pt if r0.font.size else default_size,
                    "b": bool(r0.font.bold) if r0.font.bold is not None else default_bold, "c": col or default_color, "a": al})
    return out


def _va(tf) -> str:
    try:
        return {"MIDDLE": "m", "BOTTOM": "b"}.get(str(tf.vertical_anchor).split(".")[-1].split(" ")[0], "t")
    except Exception:
        return "t"


def _inside(panels: list[dict], x: float, y: float, w: float, h: float) -> str | None:
    cx, cy = x + w / 2, y + h / 2
    for p in panels:
        if p["x"] <= cx <= p["x"] + p["w"] and p["y"] <= cy <= p["y"] + p["h"]:
            return p["fill"]
    return None


def slide_model(slide) -> dict:
    prs_w, prs_h = 10.0, 5.625
    items: list[dict] = []
    panels: list[dict] = []
    for shp in slide.slide_layout.shapes:                  # background panels of the layout
        if shp.is_placeholder or shp.shape_type != 1:
            continue
        f = _fill(shp)
        if f and f not in ("#FFFFFF",):
            it = {"k": "rect", "x": _inch(shp.left), "y": _inch(shp.top), "w": _inch(shp.width), "h": _inch(shp.height), "fill": f}
            items.append(it)
            panels.append(it)
    title = ""
    for shp in slide.shapes:
        try:
            if shp.left is None or shp.width is None:
                continue
            x, y, w, h = _inch(shp.left), _inch(shp.top), _inch(shp.width), _inch(shp.height)
            if getattr(shp, "has_table", False) and shp.has_table:
                tbl = shp.table
                heights = [r.height or 1 for r in tbl.rows]
                scale = h / (sum(heights) / EMU) if heights else 1
                rows, yy = [], y
                for r_i, r in enumerate(tbl.rows):
                    rh = round(heights[r_i] / EMU * scale, 3)
                    cells, xx = [], x
                    for c_i, c in enumerate(r.cells):
                        cw = _inch(tbl.columns[c_i].width)
                        cells.append({"x": round(xx, 3), "y": round(yy, 3), "w": cw, "h": rh, "fill": _fill(c) if hasattr(c, "fill") else None,
                                      "paras": _paras(c.text_frame, 9, False, NAVY)[:1]})
                        xx += cw
                    rows.append(cells); yy += rh
                items.append({"k": "table", "x": x, "y": y, "w": w, "h": h, "rows": rows})
                continue
            if shp.shape_type == 9 or shp.__class__.__name__ == "Connector":       # line / connector
                from pptx.oxml.ns import qn
                ln = shp._element.find(".//" + qn("a:ln"))
                arrow = ln is not None and ln.find(qn("a:tailEnd")) is not None
                col = None
                try:
                    col = _color(shp.line.color) if shp.line.color and shp.line.color.type is not None else None
                except Exception:
                    pass
                items.append({"k": "line", "x": _inch(shp.begin_x), "y": _inch(shp.begin_y), "x2": _inch(shp.end_x), "y2": _inch(shp.end_y),
                              "line": col or "#5A5F75", "arrow": arrow, "dash": bool(ln is not None and ln.find(qn("a:prstDash")) is not None)})
                continue
            if shp.shape_type == 13:                       # pictures (logos): left out of the schematic picture
                continue
            is_ph = shp.is_placeholder
            idx = shp.placeholder_format.idx if is_ph else None
            text = shp.text_frame.text.strip() if shp.has_text_frame else ""
            if is_ph and not text:
                continue
            fill = _fill(shp) if not is_ph else None
            kind = "text"
            if shp.shape_type == 1:
                try:
                    kind = KIND.get(str(shp.auto_shape_type).split(".")[-1].split(" ")[0], "rect")
                except Exception:
                    kind = "rect"
            back = fill or (_inside(panels, x, y, w, h) if is_ph else None)
            default_color = WHITE if is_dark(back) else NAVY
            if is_ph and idx == 0:
                paras = _paras(shp.text_frame, 22, True, NAVY)
                if paras and not title:
                    title = " ".join(p["t"] for p in paras)
            elif is_ph:
                paras = _paras(shp.text_frame, 11, False, default_color)
            else:
                paras = _paras(shp.text_frame, 10, False, default_color) if shp.has_text_frame else []
            it = {"k": kind if (fill or kind != "text") else "text", "x": x, "y": y, "w": w, "h": h, "fill": fill, "paras": paras,
                  "va": _va(shp.text_frame) if shp.has_text_frame else "t"}
            if not fill and kind != "text" and shp.shape_type == 1:
                it["k"] = "text"                               # an outline-only shape: only its text matters
            if it["k"] == "text" and not paras:
                continue
            items.append(it)
        except Exception:                                     # a shape that cannot be read is simply not drawn
            continue
    return {"w": prs_w, "h": prs_h, "title": title, "items": items}


def deck_models(prs) -> list[dict]:
    return [slide_model(s) for s in prs.slides]


# ── Preview PDF (PyMuPDF) ───────────────────────────────────────────────────

def _rgb(hexcolor: str | None):
    if not hexcolor:
        return None
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _draw_page(page, model: dict) -> None:
    import math

    import fitz
    k = 72.0                                              # points per inch

    def rect(it):
        return fitz.Rect(it["x"] * k, it["y"] * k, (it["x"] + it["w"]) * k, (it["y"] + it["h"]) * k)

    def text(paras, r, va):
        blocks = []
        for p in paras:
            font = "hebo" if p["b"] else "helv"
            lines, cur = [], ""
            for word in p["t"].split():
                trial = f"{cur} {word}".strip()
                if cur and fitz.get_text_length(trial, fontname=font, fontsize=p["s"]) > r.width - 6:
                    lines.append(cur); cur = word
                else:
                    cur = trial
            lines.append(cur)
            blocks.append((p, font, lines, p["s"] * 1.25))
        total = sum(len(l) * lh for _, _, l, lh in blocks)
        y = r.y0 + 3 if va == "t" else (r.y1 - total - 3 if va == "b" else r.y0 + (r.height - total) / 2)
        for p, font, lines, lh in blocks:
            for line in lines:
                tw = fitz.get_text_length(line, fontname=font, fontsize=p["s"])
                x = r.x0 + 3 if p["a"] == "l" else (r.x1 - tw - 3 if p["a"] == "r" else r.x0 + (r.width - tw) / 2)
                page.insert_text((x, y + p["s"]), line, fontname=font, fontsize=p["s"], color=_rgb(p["c"]))
                y += lh

    for it in model["items"]:
        kind = it["k"]
        if kind == "line":
            a, b = fitz.Point(it["x"] * k, it["y"] * k), fitz.Point(it["x2"] * k, it["y2"] * k)
            page.draw_line(a, b, color=_rgb(it["line"]), width=1.2, dashes="[3] 0" if it.get("dash") else None)
            if it.get("arrow"):
                ang = math.atan2(b.y - a.y, b.x - a.x)
                pts = [b, fitz.Point(b.x - 7 * math.cos(ang - 0.45), b.y - 7 * math.sin(ang - 0.45)), fitz.Point(b.x - 7 * math.cos(ang + 0.45), b.y - 7 * math.sin(ang + 0.45))]
                page.draw_polyline(pts, color=_rgb(it["line"]), fill=_rgb(it["line"]), closePath=True)
            continue
        if kind == "table":
            for row in it["rows"]:
                for c in row:
                    r = fitz.Rect(c["x"] * k, c["y"] * k, (c["x"] + c["w"]) * k, (c["y"] + c["h"]) * k)
                    page.draw_rect(r, color=_rgb("#E1E1EB"), fill=_rgb(c.get("fill") or "#FFFFFF"), width=0.5)
                    text(c["paras"], r, "m")
            continue
        r = rect(it)
        f = _rgb(it.get("fill"))
        if f:
            if kind == "round":
                page.draw_rect(r, color=None, fill=f, radius=0.12)
            elif kind == "oval":
                page.draw_oval(r, color=None, fill=f)
            elif kind == "diamond":
                cx, cy = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
                page.draw_polyline([fitz.Point(cx, r.y0), fitz.Point(r.x1, cy), fitz.Point(cx, r.y1), fitz.Point(r.x0, cy)], color=None, fill=f, closePath=True)
            elif kind in ("chevron", "pentagon"):
                n = min(r.height / 2, r.width / 3)
                mid = (r.y0 + r.y1) / 2
                pts = [fitz.Point(r.x0, r.y0), fitz.Point(r.x1 - n, r.y0), fitz.Point(r.x1, mid), fitz.Point(r.x1 - n, r.y1), fitz.Point(r.x0, r.y1)]
                if kind == "chevron":
                    pts.append(fitz.Point(r.x0 + n, mid))
                page.draw_polyline(pts, color=None, fill=f, closePath=True)
            else:
                page.draw_rect(r, color=None, fill=f)
        if it.get("paras"):
            text(it["paras"], r, it.get("va", "t"))


def models_to_pdf(models: list[dict]) -> bytes:
    """Multi-page PDF of the slide models (one 16:9 page each). Used when no office converter is installed: simplified layout."""
    import fitz
    doc = fitz.open()
    for m in models:
        page = doc.new_page(width=m["w"] * 72, height=m["h"] * 72)
        _draw_page(page, m)
    return doc.tobytes()
