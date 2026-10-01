from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


# Resolved preset: standard_business_brief.
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
PALE_BLUE = "EAF2F8"
PALE_GRAY = "F2F4F7"
MID_GRAY = "667085"
LIGHT_BORDER = "C9D2DC"
INK = "17202A"
WHITE = "FFFFFF"

# Named override: LibreOffice on this Mac resolves the local Chinese font
# reliably only when the PostScript family name is the primary run font.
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


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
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
    tr_pr.append(OxmlElement("w:cantSplit"))


def set_table_geometry(table, widths: list[int]) -> None:
    assert sum(widths) == CONTENT_DXA, (widths, sum(widths))
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr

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

    grid = table._tbl.tblGrid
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
        for idx, text in enumerate(row):
            max_lens[idx] = max(max_lens[idx], min(48, len(text.strip())))
    if cols == 2:
        return [2500, 6860] if max_lens[0] <= 20 else [3600, 5760]
    if cols == 3:
        return [2200, 2200, 4960]
    if cols == 4:
        return [1800, 2500, 2500, 2560]
    if cols == 5:
        return [1250, 2250, 2050, 2400, 1410]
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
    r_pr = run._element.get_or_add_rPr()
    r_pr.rFonts.set(qn("w:ascii"), name)
    r_pr.rFonts.set(qn("w:hAnsi"), name)
    r_pr.rFonts.set(qn("w:eastAsia"), CJK_FONT if name != MONO_FONT else MONO_FONT)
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
    for part in INLINE_RE.split(text):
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
    spacing.set(qn("w:after"), "160")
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


def configure_document(doc: Document, kind: str) -> int:
    # The default Word template on this host enables odd/even header parts.
    # This brief uses one quiet running header on every page.
    doc.settings.odd_and_even_pages_header_footer = False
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
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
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

    if "Source List" not in [s.name for s in styles]:
        src = styles.add_style("Source List", WD_STYLE_TYPE.PARAGRAPH)
    else:
        src = styles["Source List"]
    src.font.name = BODY_FONT
    src._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
    src.font.size = Pt(8.2)
    src.font.color.rgb = RGBColor.from_string(MID_GRAY)
    src.paragraph_format.space_after = Pt(1)
    src.paragraph_format.line_spacing = 0.95

    short = "V8.0 根级终审候选" if kind == "root" else "V8.0 反方压力测试"
    hp = section.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    hp.paragraph_format.space_after = Pt(0)
    run = hp.add_run(f"分布式量化协作组 | {short}")
    set_run_font(run, size=8.5, color=MID_GRAY, bold=True)

    fp = section.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    fp.paragraph_format.space_before = Pt(0)
    status = "DESIGN_ONLY" if kind == "root" else "REVIEW_EVIDENCE"
    run = fp.add_run(f"V8.0 | {status}  |  ")
    set_run_font(run, size=8, color=MID_GRAY)
    page_run = fp.add_run()
    set_run_font(page_run, size=8, color=MID_GRAY)
    add_field(page_run, "PAGE")

    return create_numbering(doc, fmt="bullet", level_text="•", font=BODY_FONT)


def add_masthead(doc: Document, title: str, kind: str) -> None:
    kicker = doc.add_paragraph()
    kicker.paragraph_format.space_before = Pt(14)
    kicker.paragraph_format.space_after = Pt(4)
    label = "FINAL REVIEW CANDIDATE / ROOT GOVERNANCE" if kind == "root" else "ADVERSARIAL REVIEW / EVIDENCE MEMO"
    run = kicker.add_run(label)
    set_run_font(run, size=9, color=BLUE, bold=True)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.keep_with_next = True
    add_inline(p, title, size=23, color=INK, bold=True)

    subtitle = "长期规则｜研究质量优先｜最小事务内核" if kind == "root" else "现场事实｜最强反例｜保留、推翻与延后"
    sub = doc.add_paragraph()
    sub.paragraph_format.space_after = Pt(12)
    add_inline(sub, subtitle, size=13, color=MID_GRAY)
    add_bottom_border(sub)


def add_callout(doc: Document, lines: list[str]) -> None:
    # Named override: restrained decision callout for executive scanability.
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
    add_inline(p, " ".join(line.strip() for line in lines), size=10.5, color=DARK_BLUE)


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
                add_inline(p, text, size=9.2, color=DARK_BLUE, bold=True)
                set_cell_shading(cell, PALE_GRAY)
            else:
                short_value = len(text) < 24 and c_idx > 0
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if short_value else WD_ALIGN_PARAGRAPH.LEFT
                add_inline(p, text, size=9.1, color=INK)
    set_repeat_table_header(table.rows[0])
    set_table_geometry(table, widths)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(1)


def parse_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    rows: list[list[str]] = []
    idx = start
    while idx < len(lines) and lines[idx].strip().startswith("|"):
        row = [cell.strip() for cell in lines[idx].strip().strip("|").split("|")]
        if row and all(re.fullmatch(r":?-{3,}:?", cell) for cell in row):
            idx += 1
            continue
        rows.append(row)
        idx += 1
    if not rows or len({len(row) for row in rows}) != 1:
        raise ValueError(f"Malformed table at line {start + 1}")
    return rows, idx


def build(source: Path, output: Path, kind: str) -> None:
    if kind not in {"root", "evidence"}:
        raise ValueError("kind must be root or evidence")
    lines = source.read_text(encoding="utf-8").splitlines()
    doc = Document()
    title = "分布式量化协作组 V8.0 双生产节点根级终审候选" if kind == "root" else "分布式量化协作组 V8.0 反方压力测试与取舍说明"
    doc.core_properties.title = title
    doc.core_properties.subject = "V8.0 DESIGN REVIEW ONLY"
    doc.core_properties.author = "OpenAI Codex"
    doc.core_properties.keywords = "quant-fabric,V8,design-review,two-node,adversarial"
    doc.core_properties.comments = "NOT_ACTIVE / NOT_AUTHORIZED"
    bullet_id = configure_document(doc, kind)

    first_title = True
    source_section = False
    number_block_active = False
    decimal_id: int | None = None
    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        if not line:
            idx += 1
            continue
        if line == "[[PAGE_BREAK]]":
            number_block_active = False
            doc.add_page_break()
            idx += 1
            continue
        if line.startswith("|"):
            number_block_active = False
            rows, idx = parse_table(lines, idx)
            add_table(doc, rows)
            continue
        if line.startswith(">"):
            number_block_active = False
            block: list[str] = []
            while idx < len(lines) and lines[idx].strip().startswith(">"):
                block.append(lines[idx].strip()[1:].strip())
                idx += 1
            add_callout(doc, block)
            continue
        if line.startswith("# "):
            number_block_active = False
            heading = line[2:].strip()
            if first_title:
                add_masthead(doc, heading, kind)
                first_title = False
            else:
                p = doc.add_paragraph(heading, style="Heading 1")
                p.paragraph_format.page_break_before = True
            source_section = heading.startswith("附录")
            idx += 1
            continue
        if line.startswith("## "):
            number_block_active = False
            heading = line[3:].strip()
            doc.add_paragraph(heading, style="Heading 1")
            source_section = heading.startswith("附录")
            idx += 1
            continue
        if line.startswith("### "):
            number_block_active = False
            doc.add_paragraph(line[4:].strip(), style="Heading 2")
            idx += 1
            continue
        if re.match(r"^\d+\.\s", line):
            if not number_block_active:
                decimal_id = create_numbering(doc, fmt="decimal", level_text="%1.", font=BODY_FONT)
                number_block_active = True
            assert decimal_id is not None
            text = re.sub(r"^\d+\.\s+", "", line)
            p = doc.add_paragraph(style="Source List" if source_section else None)
            apply_num(p, decimal_id)
            if source_section:
                p.paragraph_format.space_after = Pt(1)
                p.paragraph_format.line_spacing = 0.95
            add_inline(p, text, size=8.2 if source_section else 11)
            idx += 1
            continue
        if line.startswith("- "):
            number_block_active = False
            p = doc.add_paragraph()
            apply_num(p, bullet_id)
            add_inline(p, line[2:].strip(), size=11)
            idx += 1
            continue

        number_block_active = False
        p = doc.add_paragraph(style="Source List" if source_section else None)
        if len(doc.paragraphs) < 12:
            p.paragraph_format.space_after = Pt(3)
        add_inline(p, line, size=8.2 if source_section else 11)
        idx += 1

    doc.save(output)
    print(f"WROTE {output} ({output.stat().st_size} bytes)")
    print(f"PARAGRAPHS={len(doc.paragraphs)} TABLES={len(doc.tables)}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: build_v8_final.py SOURCE.md OUTPUT.docx root|evidence")
    build(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
