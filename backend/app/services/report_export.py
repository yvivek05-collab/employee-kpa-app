"""Excel (.xlsx) and Word (.docx) rendering of a report model (Project Monitoring / PPM reports, 2026-11-21).

A report model is plain data, the same the screen renders:
    {"title": str, "subtitle": [str], "tables": [table], "footer": str}
    table = {"title": str | None, "head": [[{"t": text, "cs": colspan, "rs": rowspan}]],
             "cols": [{"fmt": "text|cr|pct|int|num|date", "w": width_in_chars}],
             "rows": [{"c": [cell values], "k": "item|section|group|sub|total|muted"}], "note": str | None}
Numbers stay numbers in Excel (₹ crore 2 decimals, % as 0.00"%"); Word gets the formatted text.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime

NAVY = "0F2A4A"
FILL = {"section": "DDEBF7", "group": "EEF2F6", "sub": "F7F9FB", "total": "FFF2CC", "muted": "FFFFFF", "item": "FFFFFF"}
BOLD = {"section", "group", "total"}


def fmt_value(v, fmt: str) -> str:
    """Text shown on screen / in Word."""
    if v is None or v == "":
        return ""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if fmt == "cr":
            return f"{v:,.2f}"
        if fmt == "pct":
            return f"{v:.2f}%"
        if fmt == "int":
            return f"{int(round(v)):,}"
        if fmt == "num":
            return f"{v:,.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v):,}"
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.strftime("%d/%m/%y")
    return str(v)


def safe_name(title: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")[:60] or "Report"


def _grid(head: list[list[dict]]) -> list[list[tuple]]:
    """Header cells placed on a grid: (row, col, rowspan, colspan, text)."""
    taken: set[tuple[int, int]] = set()
    out = []
    for r, row in enumerate(head):
        c = 0
        for cell in row:
            while (r, c) in taken:
                c += 1
            rs, cs = int(cell.get("rs", 1)), int(cell.get("cs", 1))
            out.append((r, c, rs, cs, cell.get("t", "")))
            for i in range(rs):
                for j in range(cs):
                    taken.add((r + i, c + j))
            c += cs
    return out


# ------------------------------------------------------------------ Excel
def to_xlsx(model: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = safe_name(model["title"])[:31] or "Report"
    thin = Side(style="thin", color="B8C4D1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    ncols = max((len(t["cols"]) for t in model["tables"]), default=1)
    row = 1
    ws.cell(row, 1, model["title"]).font = Font(bold=True, size=14, color=NAVY)
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=max(ncols, 1))
    row += 1
    for line in model.get("subtitle") or []:
        ws.cell(row, 1, line).font = Font(italic=True, size=9, color="555555")
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=max(ncols, 1))
        row += 1
    widths: dict[int, float] = {}
    for t in model["tables"]:
        row += 1
        if t.get("title"):
            ws.cell(row, 1, t["title"]).font = Font(bold=True, size=11, color=NAVY)
            row += 1
        top = row
        for r, c, rs, cs, text in _grid(t["head"]):
            cell = ws.cell(top + r, c + 1, text)
            cell.font = Font(bold=True, color="FFFFFF", size=9)
            cell.fill = PatternFill("solid", fgColor=NAVY)
            cell.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
            for i in range(rs):
                for j in range(cs):
                    x = ws.cell(top + r + i, c + 1 + j)
                    x.border, x.fill = border, PatternFill("solid", fgColor=NAVY)
            if rs > 1 or cs > 1:
                ws.merge_cells(start_row=top + r, start_column=c + 1, end_row=top + r + rs - 1, end_column=c + cs)
        row = top + len(t["head"])
        for rr in t["rows"]:
            kind = rr.get("k", "item")
            for j, v in enumerate(rr["c"]):
                col = t["cols"][j] if j < len(t["cols"]) else {"fmt": "text"}
                fmt = col.get("fmt", "text")
                cell = ws.cell(row, j + 1)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and fmt in ("cr", "num", "int"):
                    cell.value = v
                    cell.number_format = "#,##0.00" if fmt in ("cr", "num") else "#,##0"
                elif isinstance(v, (int, float)) and not isinstance(v, bool) and fmt == "pct":
                    cell.value = v
                    cell.number_format = '0.00"%"'
                elif isinstance(v, (date, datetime)):
                    cell.value = v
                    cell.number_format = "dd/mm/yy"
                else:
                    cell.value = "" if v is None else str(v)
                cell.border = border
                cell.font = Font(bold=kind in BOLD, italic=kind == "muted", size=9, color="666666" if kind == "muted" else "000000")
                cell.fill = PatternFill("solid", fgColor=FILL.get(kind, "FFFFFF"))
                cell.alignment = Alignment(wrap_text=True, vertical="top",
                                           horizontal="right" if fmt in ("cr", "pct", "int", "num") else "left")
            row += 1
        for j, col in enumerate(t["cols"]):
            widths[j] = max(widths.get(j, 0), float(col.get("w", 12)))
        if t.get("note"):
            ws.cell(row, 1, t["note"]).font = Font(italic=True, size=8, color="555555")
            row += 1
    if model.get("footer"):
        row += 1
        ws.cell(row, 1, model["footer"]).font = Font(italic=True, size=8, color="555555")
    for j, w in widths.items():
        ws.column_dimensions[get_column_letter(j + 1)].width = w
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------ Word
def to_docx(model: dict) -> bytes:
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Cm(42.0), Cm(29.7)  # A3 landscape: wide MoS / CAPEX tables stay readable
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Cm(1.2))
    style = doc.styles["Normal"]
    style.font.name, style.font.size = "Calibri", Pt(8)

    def shade(cell, hex_fill):
        tc = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hex_fill)
        tc.append(shd)

    def write(cell, text, bold=False, color=None, align=None, size=7.5, italic=False):
        cell.text = ""
        lines = str(text).split("\n")
        p = cell.paragraphs[0]
        for i, line in enumerate(lines):
            if i:
                p = cell.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.space_before = Pt(0)
            if align:
                p.alignment = align
            run = p.add_run(line)
            run.font.size, run.bold, run.italic = Pt(size), bold, italic
            if color:
                run.font.color.rgb = RGBColor.from_string(color)

    h = doc.add_paragraph()
    r = h.add_run(model["title"])
    r.bold, r.font.size, r.font.color.rgb = True, Pt(15), RGBColor.from_string(NAVY)
    for line in model.get("subtitle") or []:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        q = p.add_run(line)
        q.italic, q.font.size = True, Pt(8.5)
    for t in model["tables"]:
        if t.get("title"):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(8)
            q = p.add_run(t["title"])
            q.bold, q.font.size, q.font.color.rgb = True, Pt(11), RGBColor.from_string(NAVY)
        ncols = len(t["cols"])
        nhead = len(t["head"])
        table = doc.add_table(rows=nhead + len(t["rows"]), cols=ncols)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        total_w = sum(float(c.get("w", 12)) for c in t["cols"]) or 1
        usable = 39.6
        for j, c in enumerate(t["cols"]):
            for cell in table.columns[j].cells:
                cell.width = Cm(usable * float(c.get("w", 12)) / total_w)
        for rr, c, rs, cs, text in _grid(t["head"]):
            cell = table.cell(rr, c)
            if rs > 1 or cs > 1:
                cell = cell.merge(table.cell(rr + rs - 1, c + cs - 1))
            write(cell, text, bold=True, color="FFFFFF", align=WD_ALIGN_PARAGRAPH.CENTER)
            shade(cell, NAVY)
        for i in range(nhead):  # repeat the header on every page
            trPr = table.rows[i]._tr.get_or_add_trPr()
            el = OxmlElement("w:tblHeader")
            el.set(qn("w:val"), "true")
            trPr.append(el)
        for i, rrow in enumerate(t["rows"]):
            kind = rrow.get("k", "item")
            for j in range(ncols):
                v = rrow["c"][j] if j < len(rrow["c"]) else ""
                fmt = t["cols"][j].get("fmt", "text")
                cell = table.cell(nhead + i, j)
                write(cell, fmt_value(v, fmt), bold=kind in BOLD, italic=kind == "muted",
                      align=WD_ALIGN_PARAGRAPH.RIGHT if fmt in ("cr", "pct", "int", "num") else None)
                if kind != "item":
                    shade(cell, FILL.get(kind, "FFFFFF"))
        if t.get("note"):
            p = doc.add_paragraph()
            q = p.add_run(t["note"])
            q.italic, q.font.size = True, Pt(7.5)
    if model.get("footer"):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(6)
        q = p.add_run(model["footer"])
        q.italic, q.font.size = True, Pt(7.5)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
