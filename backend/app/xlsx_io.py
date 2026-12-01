"""Multi-sheet .xlsx reader and styled writer, built on zipfile + xml (no third-party library, air-gap friendly)."""
from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime, timedelta
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS = {"m": M}
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
VIOLET = "FF6D13EC"


class XlsxError(ValueError):
    pass


# ── Reader ─────────────────────────────────────────────────────────────────

def _col_index(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):  # type: ignore[union-attr]
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _date_style_ids(z: zipfile.ZipFile) -> tuple[set[int], set[int]]:
    """Indexes of cell formats that display dates / percentages."""
    if "xl/styles.xml" not in z.namelist():
        return set(), set()
    root = ET.fromstring(z.read("xl/styles.xml"))
    custom: dict[int, str] = {}
    for nf in root.findall("m:numFmts/m:numFmt", NS):
        custom[int(nf.get("numFmtId", "0"))] = (nf.get("formatCode") or "").lower()
    dates: set[int] = set()
    pcts: set[int] = set()
    for i, xf in enumerate(root.findall("m:cellXfs/m:xf", NS)):
        fid = int(xf.get("numFmtId", "0"))
        code = custom.get(fid, "")
        if 14 <= fid <= 22 or fid in (45, 46, 47) or (code and re.search(r"[dy]", re.sub(r'"[^"]*"|\[[^\]]*\]', "", code)) and "%" not in code):
            dates.add(i)
        elif fid in (9, 10) or "%" in code:
            pcts.add(i)
    return dates, pcts


def read_workbook(data: bytes) -> list[tuple[str, list[list]]]:
    """All worksheets as (name, rows). Dates become 'dd/mm/yyyy' strings, percentages '12,5 %'."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise XlsxError("Ce fichier n'est pas un classeur Excel .xlsx valide.") from exc
    names = set(z.namelist())
    if "xl/workbook.xml" not in names:
        raise XlsxError("Ce fichier n'est pas un classeur Excel .xlsx valide.")
    shared: list[str] = []
    if "xl/sharedStrings.xml" in names:
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % M)))
    date_ids, pct_ids = _date_style_ids(z)
    rels = {r.get("Id"): r.get("Target", "") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))} if "xl/_rels/workbook.xml.rels" in names else {}
    out: list[tuple[str, list[list]]] = []
    for sh in ET.fromstring(z.read("xl/workbook.xml")).findall("m:sheets/m:sheet", NS):
        if sh.get("state") in ("hidden", "veryHidden"):
            continue
        target = rels.get(sh.get(RID), "").lstrip("/")
        path = target if target.startswith("xl/") else f"xl/{target}"
        if path not in names:
            continue
        rows: list[list] = []
        for row in ET.fromstring(z.read(path)).iter("{%s}row" % M):
            cells: dict[int, object] = {}
            for c in row.findall("m:c", NS):
                idx = _col_index(c.get("r", "A1"))
                t = c.get("t")
                if t == "inlineStr":
                    val: object = "".join(x.text or "" for x in c.iter("{%s}t" % M))
                else:
                    v = c.find("m:v", NS)
                    if v is None or v.text is None:
                        continue
                    if t == "s":
                        val = shared[int(v.text)]
                    elif t in ("str", "e"):
                        val = v.text
                    elif t == "b":
                        val = "Oui" if v.text == "1" else "Non"
                    else:
                        try:
                            num = float(v.text)
                        except ValueError:
                            val = v.text
                        else:
                            s = int(c.get("s", "0") or 0)
                            if s in date_ids and num > 0:
                                val = (datetime(1899, 12, 30) + timedelta(days=num)).strftime("%d/%m/%Y")
                            elif s in pct_ids:
                                val = f"{num * 100:.4g} %".replace(".", ",")
                            else:
                                val = num
                if val is not None and val != "":
                    cells[idx] = val
            if cells:
                rows.append([cells.get(i) for i in range(max(cells) + 1)])
        out.append((sh.get("name") or f"Feuille {len(out) + 1}", rows))
    return out


# ── Writer ─────────────────────────────────────────────────────────────────

def _col(i: int) -> str:
    s, i = "", i + 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _safe(text: str) -> str:
    # strip control characters that are illegal in XML 1.0
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)


def write_workbook(sheets: list[dict]) -> bytes:
    """sheets: [{name, rows, widths?, header?, freeze?, filter?, validations?: [(col_index, [options])]}].

    Row 1 is styled as a violet header when `header` is true; body cells wrap text, top aligned, thin borders."""
    def cell(ref: str, v, style: int) -> str:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return f'<c r="{ref}" s="{style}"><v>{v}</v></c>'
        if isinstance(v, tuple):          # (formula, cached value): shown even by viewers that do not recalculate
            return f'<c r="{ref}" s="{style}"><f>{escape(_safe(v[0]))}</f><v>{v[1]}</v></c>'
        if isinstance(v, str) and v.startswith("="):
            return f'<c r="{ref}" s="{style}"><f>{escape(_safe(v[1:]))}</f></c>'
        return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(_safe(str(v)))}</t></is></c>'

    parts: dict[str, str] = {}
    sheet_tags, rel_tags, ct_tags, defined = [], [], [], []
    for n, sh in enumerate(sheets, start=1):
        rows = sh["rows"]
        header = sh.get("header", False)
        ncols = max((len(r) for r in rows), default=1)
        body = []
        for r_i, r in enumerate(rows, start=1):
            style = 0 if not r else 1 if (header and r_i == 1) or r_i in sh.get("header_rows", ()) else 2 if sh.get("body_style", header) else 0
            cells = "".join(cell(f"{_col(c)}{r_i}", r[c] if c < len(r) and r[c] is not None else "", style) for c in range(ncols))
            body.append(f'<row r="{r_i}">{cells}</row>')
        widths = sh.get("widths") or [18] * ncols
        cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths))
        pane = ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
                '<selection pane="bottomLeft"/></sheetView></sheetViews>') if sh.get("freeze") else '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
        last = f"{_col(ncols - 1)}{len(rows)}"
        flt = f'<autoFilter ref="A1:{last}"/>' if sh.get("filter") and len(rows) > 1 else ""
        dv = ""
        vals = sh.get("validations") or []
        if vals and len(rows) > 1:
            items = "".join(
                f'<dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="{_col(ci)}2:{_col(ci)}{len(rows)}">'
                f'<formula1>"{escape(",".join(opts))}"</formula1></dataValidation>' for ci, opts in vals)
            dv = f'<dataValidations count="{len(vals)}">{items}</dataValidations>'
        parts[f"xl/worksheets/sheet{n}.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<worksheet xmlns="{M}">{pane}<cols>{cols}</cols><sheetData>{"".join(body)}</sheetData>{flt}{dv}</worksheet>')
        name = escape(sh["name"], {'"': "&quot;"})
        sheet_tags.append(f'<sheet name="{name}" sheetId="{n}" r:id="rId{n}"/>')
        rel_tags.append(f'<Relationship Id="rId{n}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{n}.xml"/>')
        ct_tags.append(f'<Override PartName="/xl/worksheets/sheet{n}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
        if flt:
            defined.append(f'<definedName name="_xlnm._FilterDatabase" localSheetId="{n - 1}" hidden="1">\'{sh["name"]}\'!$A$1:${_col(ncols - 1)}${len(rows)}</definedName>')
    k = len(sheets) + 1
    parts["[Content_Types].xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        + "".join(ct_tags) +
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
    parts["_rels/.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    parts["xl/workbook.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{M}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{"".join(sheet_tags)}</sheets>' + (f'<definedNames>{"".join(defined)}</definedNames>' if defined else "")
        + '<calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>')
    parts["xl/_rels/workbook.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(rel_tags) +
        f'<Relationship Id="rId{k}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    parts["xl/styles.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<styleSheet xmlns="{M}">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
        f'<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
        f'<fill><patternFill patternType="solid"><fgColor rgb="{VIOLET}"/><bgColor indexed="64"/></patternFill></fill></fills>'
        '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
        '<border><left style="thin"><color rgb="FFD0D3E0"/></left><right style="thin"><color rgb="FFD0D3E0"/></right>'
        '<top style="thin"><color rgb="FFD0D3E0"/></top><bottom style="thin"><color rgb="FFD0D3E0"/></bottom><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="left" vertical="center" wrapText="1"/></xf>'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="top" wrapText="1"/></xf></cellXfs></styleSheet>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in parts.items():
            zf.writestr(name, content)
    return buf.getvalue()
