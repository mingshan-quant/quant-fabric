from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


BLUE = "1F4E79"
DARK_BLUE = "17365D"
PALE_BLUE = "EAF2F8"
PALE_GRAY = "F2F4F7"
MID_GRAY = "667085"
LIGHT_BORDER = "C9D2DC"
INK = "17202A"
RED = "9B1C1C"
GOLD = "7A5A00"
WHITE = "FFFFFF"

# Named override for Chinese text. LibreOffice on this Mac resolves the
# PostScript family name reliably only when it is also the run's primary font.
BODY_FONT = "STHeitiSC-Light"
CJK_FONT = "STHeitiSC-Light"
MONO_FONT = "Menlo"

CONTENT_DXA = 9360
TABLE_INDENT_DXA = 120


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=100, start=120, bottom=100, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_row_cant_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def set_table_geometry(table, widths: list[int]) -> None:
    assert sum(widths) == CONTENT_DXA, (widths, sum(widths))
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl = table._tbl
    tbl_pr = tbl.tblPr

    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(CONTENT_DXA))
    tbl_w.set(qn("w:type"), "dxa")

    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(TABLE_INDENT_DXA))
    tbl_ind.set(qn("w:type"), "dxa")

    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")

    grid = tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)

    for row in table.rows:
        set_row_cant_split(row)
        for idx, cell in enumerate(row.cells):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths[idx]))
            tc_w.set(qn("w:type"), "dxa")
            cell.width = Inches(widths[idx] / 1440)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            set_cell_margins(cell)


def infer_widths(rows: list[list[str]]) -> list[int]:
    cols = len(rows[0])
    max_lens = [1] * cols
    for row in rows:
        for i, text in enumerate(row):
            # Chinese glyphs need roughly one em each; cap very long prose columns.
            max_lens[i] = max(max_lens[i], min(42, len(text.strip())))
    if cols == 2:
        left = max_lens[0]
        if left <= 18:
            return [2400, 6960]
        return [3600, 5760]
    if cols == 3:
        # Most review tables use a compact metric/item column, a value column, and a narrative column.
        if max_lens[0] <= 16 and max_lens[1] <= 18:
            return [2400, 2100, 4860]
        return [3000, 3000, 3360]
    base = CONTENT_DXA // cols
    widths = [base] * cols
    widths[-1] += CONTENT_DXA - sum(widths)
    return widths


def add_bottom_border(paragraph, color=BLUE, size=10, space=7) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = p_pr.find(qn("w:pBdr"))
    if p_bdr is None:
        p_bdr = OxmlElement("w:pBdr")
        p_pr.append(p_bdr)
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), str(space))
    bottom.set(qn("w:color"), color)
    p_bdr.append(bottom)


def set_run_font(run, *, name=BODY_FONT, size=None, color=INK, bold=None, italic=None) -> None:
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), CJK_FONT if name != MONO_FONT else MONO_FONT)
    if size is not None:
        run.font.size = Pt(size)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


INLINE_RE = re.compile(r"(\*\*.+?\*\*|`.+?`)")


def add_inline(paragraph, text: str, *, size=None, color=INK, bold=False) -> None:
    parts = INLINE_RE.split(text)
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            run = paragraph.add_run(part[2:-2])
            set_run_font(run, size=size, color=color, bold=True)
        elif part.startswith("`") and part.endswith("`"):
            run = paragraph.add_run(part[1:-1])
            set_run_font(run, name=MONO_FONT, size=(size or 11) - 0.5, color=DARK_BLUE)
        else:
            run = paragraph.add_run(part)
            set_run_font(run, size=size, color=color, bold=bold)


def add_field(run, instruction: str) -> None:
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, end])


def create_numbering(doc: Document, *, fmt: str, level_text: str, font: str) -> int:
    numbering = doc.part.numbering_part.element
    abstract_ids = [int(x.get(qn("w:abstractNumId"))) for x in numbering.findall(qn("w:abstractNum"))]
    num_ids = [int(x.get(qn("w:numId"))) for x in numbering.findall(qn("w:num"))]
    abstract_id = max(abstract_ids, default=0) + 1
    num_id = max(num_ids, default=0) + 1

    abstract = OxmlElement("w:abstractNum")
    abstract.set(qn("w:abstractNumId"), str(abstract_id))
    multi = OxmlElement("w:multiLevelType")
    multi.set(qn("w:val"), "singleLevel")
    abstract.append(multi)
    lvl = OxmlElement("w:lvl")
    lvl.set(qn("w:ilvl"), "0")
    start = OxmlElement("w:start")
    start.set(qn("w:val"), "1")
    lvl.append(start)
    num_fmt = OxmlElement("w:numFmt")
    num_fmt.set(qn("w:val"), fmt)
    lvl.append(num_fmt)
    text = OxmlElement("w:lvlText")
    text.set(qn("w:val"), level_text)
    lvl.append(text)
    suff = OxmlElement("w:suff")
    suff.set(qn("w:val"), "tab")
    lvl.append(suff)
    p_pr = OxmlElement("w:pPr")
    tabs = OxmlElement("w:tabs")
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "num")
    tab.set(qn("w:pos"), "720")
    tabs.append(tab)
    p_pr.append(tabs)
    ind = OxmlElement("w:ind")
    ind.set(qn("w:left"), "720")
    ind.set(qn("w:hanging"), "360")
    p_pr.append(ind)
    spacing = OxmlElement("w:spacing")
    spacing.set(qn("w:after"), "120")
    spacing.set(qn("w:line"), "280")
    spacing.set(qn("w:lineRule"), "auto")
    p_pr.append(spacing)
    lvl.append(p_pr)
    r_pr = OxmlElement("w:rPr")
    r_fonts = OxmlElement("w:rFonts")
    r_fonts.set(qn("w:ascii"), font)
    r_fonts.set(qn("w:hAnsi"), font)
    r_pr.append(r_fonts)
    lvl.append(r_pr)
    abstract.append(lvl)
    numbering.append(abstract)

    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(num_id))
    abstract_ref = OxmlElement("w:abstractNumId")
    abstract_ref.set(qn("w:val"), str(abstract_id))
    num.append(abstract_ref)
    numbering.append(num)
    return num_id


def apply_num(paragraph, num_id: int) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    num_pr = p_pr.find(qn("w:numPr"))
    if num_pr is None:
        num_pr = OxmlElement("w:numPr")
        p_pr.append(num_pr)
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    num_id_el = OxmlElement("w:numId")
    num_id_el.set(qn("w:val"), str(num_id))
    num_pr.extend([ilvl, num_id_el])


def configure_document(doc: Document) -> int:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1.0)
    section.bottom_margin = Inches(1.0)
    section.left_margin = Inches(1.0)
    section.right_margin = Inches(1.0)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = BODY_FONT
    normal._element.rPr.rFonts.set(qn("w:ascii"), BODY_FONT)
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), BODY_FONT)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    for style_name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 12, 6),
        ("Heading 2", 13, BLUE, 10, 5),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = styles[style_name]
        style.font.name = BODY_FONT
        style._element.rPr.rFonts.set(qn("w:ascii"), BODY_FONT)
        style._element.rPr.rFonts.set(qn("w:hAnsi"), BODY_FONT)
        style._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.keep_together = True

    # Named override: a compact source-list style for the appendix.
    if "Source List" not in [s.name for s in styles]:
        src = styles.add_style("Source List", WD_STYLE_TYPE.PARAGRAPH)
    else:
        src = styles["Source List"]
    src.font.name = BODY_FONT
    src._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
    src.font.size = Pt(9)
    src.font.color.rgb = RGBColor.from_string(MID_GRAY)
    src.paragraph_format.space_after = Pt(3)
    src.paragraph_format.line_spacing = 1.0

    header = section.header
    hp = header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    hp.paragraph_format.space_after = Pt(0)
    run = hp.add_run("分布式量化协作组 | V8.0 根级跃迁审议 | DRAFT")
    set_run_font(run, size=8.5, color=MID_GRAY, bold=True)

    footer = section.footer
    fp = footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    fp.paragraph_format.space_before = Pt(0)
    run = fp.add_run("V8_DESIGN_REVIEW_ONLY  |  ")
    set_run_font(run, size=8, color=MID_GRAY)
    page_run = fp.add_run()
    set_run_font(page_run, size=8, color=MID_GRAY)
    add_field(page_run, "PAGE")

    bullet_id = create_numbering(doc, fmt="bullet", level_text="•", font=BODY_FONT)
    return bullet_id


def add_masthead(doc: Document, title: str) -> None:
    kicker = doc.add_paragraph()
    kicker.paragraph_format.space_before = Pt(14)
    kicker.paragraph_format.space_after = Pt(4)
    run = kicker.add_run("DECISION MEMO / SYSTEM ARCHITECTURE REVIEW")
    set_run_font(run, size=9, color=BLUE, bold=True)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.keep_with_next = True
    add_inline(p, title, size=23, color=INK, bold=True)

    sub = doc.add_paragraph()
    sub.paragraph_format.space_after = Pt(12)
    add_inline(sub, "从脚本协调工厂到双节点因果证据编译器", size=13, color=MID_GRAY)
    add_bottom_border(sub)


def add_callout(doc: Document, lines: list[str]) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.18)
    p.paragraph_format.right_indent = Inches(0.08)
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(10)
    p.paragraph_format.line_spacing = 1.12
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), PALE_BLUE)
    p_pr.append(shd)
    borders = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "20")
    left.set(qn("w:space"), "8")
    left.set(qn("w:color"), BLUE)
    borders.append(left)
    p_pr.append(borders)
    text = " ".join(line.strip() for line in lines)
    add_inline(p, text, size=10.5, color=DARK_BLUE, bold=False)


def add_table(doc: Document, rows: list[list[str]]) -> None:
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Table Grid"
    widths = infer_widths(rows)
    for r_idx, row in enumerate(rows):
        for c_idx, text in enumerate(row):
            cell = table.cell(r_idx, c_idx)
            cell.text = ""
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            if r_idx == 0:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                add_inline(p, text, size=9.3, color=WHITE, bold=True)
                set_cell_shading(cell, BLUE)
            else:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if c_idx == 1 and len(text) < 28 else WD_ALIGN_PARAGRAPH.LEFT
                add_inline(p, text, size=9.2, color=INK)
                if r_idx % 2 == 0:
                    set_cell_shading(cell, PALE_GRAY)
    set_repeat_table_header(table.rows[0])
    set_table_geometry(table, widths)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(1)


def parse_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    rows: list[list[str]] = []
    i = start
    while i < len(lines) and lines[i].strip().startswith("|"):
        row = [c.strip() for c in lines[i].strip().strip("|").split("|")]
        if row and all(re.fullmatch(r":?-{3,}:?", c) for c in row):
            i += 1
            continue
        rows.append(row)
        i += 1
    if not rows or len({len(r) for r in rows}) != 1:
        raise ValueError(f"Malformed table at line {start + 1}")
    return rows, i


def build(source: Path, output: Path) -> None:
    lines = source.read_text(encoding="utf-8").splitlines()
    doc = Document()
    doc.core_properties.title = "分布式量化协作组 V8.0 双生产节点根级跃迁审议方案"
    doc.core_properties.subject = "V8_DESIGN_REVIEW_ONLY"
    doc.core_properties.author = "OpenAI Codex"
    doc.core_properties.keywords = "quant-fabric,V8,architecture,design-review,two-node"
    doc.core_properties.comments = "DRAFT / NOT_ACTIVE / NOT_AUTHORIZED"
    bullet_id = configure_document(doc)

    first_title = True
    source_section = False
    number_block_active = False
    decimal_id: int | None = None
    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        if not line:
            i += 1
            continue
        if line == "[[PAGE_BREAK]]":
            number_block_active = False
            doc.add_page_break()
            i += 1
            continue
        if line.startswith("|"):
            number_block_active = False
            rows, i = parse_table(lines, i)
            add_table(doc, rows)
            continue
        if line.startswith(">"):
            number_block_active = False
            block: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                block.append(lines[i].strip()[1:].strip())
                i += 1
            add_callout(doc, block)
            continue
        if line.startswith("# "):
            number_block_active = False
            title = line[2:].strip()
            if first_title:
                add_masthead(doc, title)
                first_title = False
            else:
                p = doc.add_paragraph(title, style="Heading 1")
                p.paragraph_format.page_break_before = True
            source_section = title.startswith("附录 C")
            i += 1
            continue
        if line.startswith("## "):
            number_block_active = False
            title = line[3:].strip()
            doc.add_paragraph(title, style="Heading 1")
            source_section = title.startswith("附录 C")
            i += 1
            continue
        if line.startswith("### "):
            number_block_active = False
            doc.add_paragraph(line[4:].strip(), style="Heading 2")
            i += 1
            continue
        if re.match(r"^\d+\.\s", line):
            if not number_block_active:
                decimal_id = create_numbering(doc, fmt="decimal", level_text="%1.", font=BODY_FONT)
                number_block_active = True
            assert decimal_id is not None
            text = re.sub(r"^\d+\.\s+", "", line)
            p = doc.add_paragraph(style="Source List" if source_section else None)
            apply_num(p, decimal_id)
            add_inline(p, text, size=9 if source_section else 11)
            i += 1
            continue
        if line.startswith("- "):
            number_block_active = False
            p = doc.add_paragraph()
            apply_num(p, bullet_id)
            add_inline(p, line[2:].strip(), size=11)
            i += 1
            continue

        number_block_active = False
        p = doc.add_paragraph(style="Source List" if source_section else None)
        # Opening metadata receives tighter rhythm.
        if len(doc.paragraphs) < 12:
            p.paragraph_format.space_after = Pt(3)
        add_inline(p, line, size=9 if source_section else 11)
        i += 1

    doc.save(output)
    print(f"WROTE {output} ({output.stat().st_size} bytes)")
    print(f"PARAGRAPHS={len(doc.paragraphs)} TABLES={len(doc.tables)}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: build_v8_review.py SOURCE.md OUTPUT.docx")
    build(Path(sys.argv[1]), Path(sys.argv[2]))
