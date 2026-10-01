#!/usr/bin/env python3
"""Create the human-readable V8 root mirror and implementation record."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


BASE = Path(__file__).resolve().parent
ROOT_TEXT = BASE / "distributed_quant_self_operating_root_v8.txt"
FINAL_RECORD = BASE / "v8_final_activation_and_acceptance_20260820.json"
OUT = BASE / "docs"

ROOT_DOCX = OUT / "分布式量化协作组V8.0双生产节点根级落盘版_20260820.docx"
RECORD_DOCX = OUT / "分布式量化协作组V8.0实施与现场验收记录_20260820.docx"
ROOT_TXT = OUT / "分布式量化协作组V8.0双生产节点根级落盘版_20260820.txt"

FONT = "Noto Sans CJK SC"
MONO = "Arial"
INK = RGBColor(11, 37, 69)
BLUE = RGBColor(46, 116, 181)
TEAL = RGBColor(24, 113, 112)
GOLD = RGBColor(122, 90, 0)
RED = RGBColor(155, 28, 28)
GRAY = RGBColor(90, 99, 110)
LIGHT = "F2F4F7"
PALE_BLUE = "E8EEF5"
PALE_TEAL = "E8F3F2"
PALE_GOLD = "FFF6D8"
PALE_RED = "FCECEC"

PAGE_DXA = 9360
TABLE_INDENT_DXA = 120


def set_font(run, size=None, bold=None, color=None, italic=None, name=FONT):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    if italic is not None:
        run.italic = italic


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_cell_width(cell, width_dxa):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(width_dxa))
    tc_w.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths_dxa):
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths_dxa)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(TABLE_INDENT_DXA))
    tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            set_cell_width(cell, widths_dxa[index])
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    tr_pr.append(repeat)


def set_keep_with_next(paragraph, value=True):
    paragraph.paragraph_format.keep_with_next = value


def add_page_field(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    set_font(run, 8.5, color=GRAY)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, text, end])
    tail = paragraph.add_run(" 页")
    set_font(tail, 8.5, color=GRAY)


def configure_document(doc, running_title):
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.82)
    section.bottom_margin = Inches(0.78)
    section.left_margin = Inches(0.9)
    section.right_margin = Inches(0.9)
    section.header_distance = Inches(0.38)
    section.footer_distance = Inches(0.38)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = FONT
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(31, 37, 43)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1

    heading_tokens = {
        "Heading 1": (16, BLUE, 16, 8),
        "Heading 2": (13, BLUE, 12, 6),
        "Heading 3": (11.5, INK, 8, 4),
    }
    for style_name, (size, color, before, after) in heading_tokens.items():
        style = styles[style_name]
        style.font.name = FONT
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = color
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    header.paragraph_format.space_after = Pt(0)
    run = header.add_run(running_title)
    set_font(run, 8.5, color=GRAY)

    footer = section.footer.paragraphs[0]
    add_page_field(footer)

    core = doc.core_properties
    core.author = "OpenAI Codex"
    core.company = "分布式量化协作组"
    core.subject = "V8.0双生产节点根级实施与验收"
    core.keywords = "V8.0, cloud-hub-01, local-01, canonical, quant"


def add_title_block(doc, title, subtitle, metadata):
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(10)

    kicker = doc.add_paragraph()
    kicker.paragraph_format.space_after = Pt(7)
    run = kicker.add_run("分布式量化协作组")
    set_font(run, 10, bold=True, color=TEAL)

    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(5)
    run = paragraph.add_run(title)
    set_font(run, 23, bold=True, color=INK)

    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(15)
    run = paragraph.add_run(subtitle)
    set_font(run, 11.5, color=GRAY)

    for label, value in metadata:
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(2)
        label_run = paragraph.add_run(f"{label}：")
        set_font(label_run, 9.5, bold=True, color=INK)
        value_run = paragraph.add_run(value)
        set_font(value_run, 9.5, color=GRAY)

    rule = doc.add_paragraph()
    rule.paragraph_format.space_before = Pt(7)
    rule.paragraph_format.space_after = Pt(10)
    p_pr = rule._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "10")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "187170")
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def add_callout(doc, label, text, kind="info"):
    fills = {"info": PALE_BLUE, "success": PALE_TEAL, "warn": PALE_GOLD, "risk": PALE_RED}
    colors = {"info": INK, "success": TEAL, "warn": GOLD, "risk": RED}
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [PAGE_DXA])
    cell = table.cell(0, 0)
    set_cell_shading(cell, fills[kind])
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_before = Pt(2)
    paragraph.paragraph_format.space_after = Pt(2)
    run = paragraph.add_run(f"{label}  ")
    set_font(run, 10.2, bold=True, color=colors[kind])
    run = paragraph.add_run(text)
    set_font(run, 10.2, color=RGBColor(31, 37, 43))
    after = doc.add_paragraph()
    after.paragraph_format.space_after = Pt(1)


def add_bullet(doc, text, level=0):
    paragraph = doc.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.left_indent = Inches(0.5 + level * 0.25)
    paragraph.paragraph_format.first_line_indent = Inches(-0.25)
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.line_spacing = 1.12
    run = paragraph.add_run(text)
    set_font(run, 10.5)
    return paragraph


def add_numbered(doc, text):
    paragraph = doc.add_paragraph(style="List Number")
    paragraph.paragraph_format.left_indent = Inches(0.5)
    paragraph.paragraph_format.first_line_indent = Inches(-0.25)
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.line_spacing = 1.12
    run = paragraph.add_run(text)
    set_font(run, 10.5)
    return paragraph


def add_key_value_table(doc, rows, widths=(2700, 6660), header=None):
    row_count = len(rows) + (1 if header else 0)
    table = doc.add_table(rows=row_count, cols=2)
    table.style = "Table Grid"
    set_table_geometry(table, list(widths))
    offset = 0
    if header:
        offset = 1
        set_repeat_table_header(table.rows[0])
        for index, value in enumerate(header):
            set_cell_shading(table.cell(0, index), PALE_BLUE)
            paragraph = table.cell(0, index).paragraphs[0]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = paragraph.add_run(value)
            set_font(run, 9.5, bold=True, color=INK)
    for row_index, (label, value) in enumerate(rows, start=offset):
        label_cell, value_cell = table.rows[row_index].cells
        set_cell_shading(label_cell, LIGHT)
        label_run = label_cell.paragraphs[0].add_run(str(label))
        set_font(label_run, 9.2, bold=True, color=INK)
        value_run = value_cell.paragraphs[0].add_run(str(value))
        set_font(value_run, 9.2, color=RGBColor(31, 37, 43))
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(2)
    return table


def add_comparison_table(doc, rows):
    table = doc.add_table(rows=len(rows) + 1, cols=4)
    table.style = "Table Grid"
    widths = [2950, 1600, 1600, 3210]
    set_table_geometry(table, widths)
    headers = ["指标", "实施前", "实施后", "真实含义"]
    for index, value in enumerate(headers):
        set_cell_shading(table.cell(0, index), PALE_BLUE)
        paragraph = table.cell(0, index).paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = paragraph.add_run(value)
        set_font(run, 9.3, bold=True, color=INK)
    for row_index, row in enumerate(rows, start=1):
        for col_index, value in enumerate(row):
            cell = table.cell(row_index, col_index)
            paragraph = cell.paragraphs[0]
            paragraph.alignment = (
                WD_ALIGN_PARAGRAPH.LEFT if col_index in (0, 3) else WD_ALIGN_PARAGRAPH.CENTER
            )
            run = paragraph.add_run(str(value))
            set_font(run, 9.0, bold=(col_index == 0), color=INK if col_index == 0 else None)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(2)


def add_code_line(doc, text):
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Inches(0.2)
    paragraph.paragraph_format.right_indent = Inches(0.2)
    paragraph.paragraph_format.space_before = Pt(1)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.line_spacing = 1.0
    p_pr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), "F7F8FA")
    p_pr.append(shd)
    run = paragraph.add_run(text)
    set_font(run, 8.4, color=INK, name=MONO)


def add_source(doc, label, url):
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(3)
    run = paragraph.add_run(f"{label}：")
    set_font(run, 9.2, bold=True, color=INK)
    run = paragraph.add_run(url)
    set_font(run, 9.2, color=BLUE, name=MONO)


def build_root_doc(root_sha, pointer_sha, record_sha):
    doc = Document()
    configure_document(doc, "分布式量化协作组 | V8.0 根级落盘版")
    add_title_block(
        doc,
        "V8.0 双生产节点根级落盘版",
        "正式人类审议镜像 | 唯一机器 canonical root 的可读表达",
        [
            ("版本", "V8.0 / V8.0-20260820"),
            ("状态", "ACTIVE_ROOT_PACKAGE"),
            ("生产拓扑", "阿里云中枢 cloud-hub-01 → 工蜂一号机 local-01"),
            ("Canonical owner", "阿里云中枢 cloud-hub-01 / Hermes"),
            ("日期", "2026-08-20"),
        ],
    )
    add_callout(
        doc,
        "根级裁决",
        "V8.0 工程根已经激活。工程能力提升不等于盈利证据成立，不改变资金、凭据或交易授权。",
        "success",
    )

    doc.add_heading("1. 唯一事实源与文档身份", level=1)
    doc.add_paragraph(
        "阿里云中枢 cloud-hub-01 仅保留一个 active canonical root。本文是供明山审阅的正式人类镜像，"
        "不成为第二 active root，也不拥有任务、证据、等级或交易门的写入权。"
    )
    add_key_value_table(
        doc,
        [
            ("机器根路径", "/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v8.txt"),
            ("机器根 SHA256", root_sha),
            ("Pointer 路径", "/opt/quant-fabric/00_root_seed/current_root_package.json"),
            ("Pointer SHA256", pointer_sha),
            ("终证 SHA256", record_sha),
            ("事实优先级", "P0运行与原始证据 > P1 canonical > P2治理 > active root > 历史文本 > 聊天"),
        ],
    )

    doc.add_heading("2. 使命与成功标准", level=1)
    doc.add_paragraph(
        "系统优化单位是每计算小时、每单位运营成本所形成的独立、可复验、风险调整后、费用后的经济证据价值。"
        "任务数、trial 数、代码量、报告量、CPU占用或Agent数量只用于诊断，不作为进步代理。"
    )
    for item in [
        "盈利：独立 point-in-time 证据经手续费、滑点、资金费率、压力和选择偏差调整后仍为正。",
        "证据：任务、身份、输入、数据、制品、结果、成本和判决均可复算。",
        "稳定：服务、身份、lease、重启和故障恢复均有运行证明。",
        "效率：无价值时低成本等待，有价值时按信息增益调度。",
        "进化：负证据进入失败记忆、去重、下一假说与重开条件。",
    ]:
        add_bullet(doc, item)

    doc.add_heading("3. 双生产节点拓扑", level=1)
    add_key_value_table(
        doc,
        [
            ("阿里云中枢 cloud-hub-01", "唯一 canonical owner、任务签发者、风险门、证据吸收、判决、日报和 next_action 归口"),
            ("工蜂一号机 local-01", "受不可变任务身份与 lease 约束的可替换研究、数据和验证执行器"),
            ("MacBook", "明山工程控制面，不是生产节点"),
            ("local-02", "仅保留 append-only 历史审计，不进入 desired、容量、调度、阻断、日报或 next_action"),
        ],
    )
    add_callout(
        doc,
        "物理边界",
        "阿里云中枢不得把工蜂一号机文件系统当成本地路径。工蜂变化只经 package → manifest → credential binding → task → claim → handler → result → evidence → canonical absorption 生效。",
        "info",
    )

    doc.add_heading("4. 极简生产架构", level=1)
    doc.add_paragraph(
        "V8.0 选择嵌入式事务核心，而非新增分布式数据库、消息总线、对象服务或微服务集群。新增能力必须退出更多旧 owner 或显著减少故障面。"
    )
    add_key_value_table(
        doc,
        [
            ("Hermes Agent", "人机与Agent Gateway、定时编排、诊断提案；不是 canonical writer"),
            ("Freqtrade", "官方确定性行情、研究、回测、偏差分析及获授权后的 dry/live 引擎"),
            ("QuantFabric", "THIN，仅保留项目特有的任务身份、lease fence、节点绑定、制品哈希、证据上传、canonical gate 和投影"),
            ("Canonical core", "Hub本机 SQLite WAL + synchronous FULL，命令、提交和outbox在单事务内落盘"),
            ("兼容投影", "append-only JSONL 仅为审计与reader接口，不是第二writer"),
        ],
    )

    doc.add_heading("5. Canonical事务核心", level=1)
    for item in [
        "不可变 command_id、command_type 与 canonical payload hash 定义命令身份。",
        "commit_seq 单调递增，commit_sha256 唯一；同一 command_id 不同 payload 必须拒绝。",
        "outbox 投影具有路径、序号、payload hash、projected_at 和可见错误，并可幂等重放。",
        "tasks.jsonl、results.jsonl、evidence_index.jsonl 与 safe_task_ingestion_manifest.jsonl 是兼容投影。",
        "数据库备份使用 SQLite online backup API，并以独立恢复、integrity_check 和计数一致性验证。",
    ]:
        add_bullet(doc, item)

    doc.add_heading("6. 身份、任务与Lease", level=1)
    doc.add_paragraph(
        "运行身份由 node_id、worker_version、package_hash、source_hash、manifest_identity、runtime_instance_id 与 startup_owner 共同定义。"
        "版本字符串或新鲜 heartbeat 单独存在，均不足以证明身份一致。"
    )
    for item in [
        "任务必须包含 task_id、task_type、target_node、risk_class、created_at、priority、required_capabilities 和 authorization_flags。",
        "领取必须绑定 claim_id、worker_generation、lease token hash、expiry 和领取时身份复核。",
        "旧 generation 或 token 不匹配不得提交 canonical result。",
        "同 payload 的重复交付幂等，不同 payload 的同身份交付冲突并失败。",
        "终态 result 即释放 canonical active task；旧 heartbeat 的 current_task 残留按真值纠正，不误判为新失败。",
        "orphan result/evidence 必须显式进入 reconciliation，不能静默成功。",
    ]:
        add_bullet(doc, item)

    doc.add_heading("7. 风险分类调度门", level=1)
    add_key_value_table(
        doc,
        [
            ("低风险可运行", "OBSERVABILITY_READ_ONLY、DATA_BACKFILL、RECOVERY_SAFE、PACKAGE_ATTESTATION、RESEARCH_EXECUTION、TRADING_PREFLIGHT"),
            ("实盘高风险", "LIVE_TRADING 需要 durable supervisor proof、交易证据、authorization_scope 与风险门全部独立成立"),
            ("未知 task_type", "fail closed"),
            ("当前 supervisor pending", "安全任务允许运行；LIVE_TRADING=DEFER_EXTERNAL_BLOCKER"),
        ],
    )
    doc.add_paragraph(
        "风险类由不可变 task_type、执行节点、能力、版本、节点身份、干预状态和 supervisor 状态共同裁决，修改状态字符串不能改变风险。"
    )

    doc.add_heading("8. 研究与证据", level=1)
    doc.add_paragraph(
        "研究宇宙为 BNB/USDT:USDT、BTC/USDT:USDT、ETH/USDT:USDT，场所为 Binance USD-M Futures perpetual。"
        "研究单位同时绑定资产、经济机制、experiment、point-in-time窗口、成本模型和执行身份。"
    )
    for item in [
        "机制 lineage 不因参数、配置或源码哈希变化而自动分裂，除非经济机制确实改变。",
        "参数变体、数据修复重跑和无 beta 归因的跨资产复制，不计为新独立机制。",
        "future OOS 解封后不得按结果调参或换窗口。",
        "失败记忆是去重、否决、正交性和下一假说的主动先验，不只是归档。",
        "最低经济指标包括 gross PnL、fee后净值、slippage、funding、stress net、PF、样本、回撤和集中度。",
        "低样本 bias analysis 只能记为 INCONCLUSIVE，不能因未检出偏差而记为 PASS。",
    ]:
        add_bullet(doc, item)

    doc.add_heading("9. 交易硬门", level=1)
    add_callout(
        doc,
        "不可跨越",
        "F轴工程成熟度不能打开交易门。root 激活、凭据存在、公共数据可用、账户只读或工程 canary 均不等于交易授权。",
        "risk",
    )
    add_key_value_table(
        doc,
        [
            ("verified_positive", "独立正向OOS + 成本压力 + 样本厚度 + 选择调整 + 可复现性"),
            ("forward_candidate", "verified_positive + 风险包络 + forward协议 + stop/rollback"),
            ("live_small", "forward证据 + canonical authorization_scope + 资本上限 + 风控 + 明山批准"),
            ("无门实盘", "FORBIDDEN"),
        ],
    )

    doc.add_heading("10. 低成本等待与自动唤醒", level=1)
    doc.add_paragraph(
        "没有未观察、可执行、高信息价值机会时进入 LOW_COST_WAIT。该状态继续维护根完整性、市场身份、关键数据新鲜度、节点健康、证据吸收和资源守卫。"
    )
    for item in [
        "新 typed opportunity 或数据需求。",
        "OOS 时间门到期或数据缺口修复。",
        "canonical task、result、evidence 或 authorization 变化。",
        "worker 恢复、官方软件基线变化、运行身份变化或完整性失败。",
        "资源越线。",
    ]:
        add_bullet(doc, item)
    doc.add_paragraph("历史任务重放、COLD换名、未变化的负父系和纯报告变化不得唤醒。")

    doc.add_heading("11. 运维、恢复与安全", level=1)
    for item in [
        "健康必须同时满足 readiness、真实任务链、pending outbox为0和有界重启，不能只看进程存在。",
        "重要变更前必须有 DRY_RUN、消费者清单、pre-image 和 rollback；变更后必须有 diff、manifest、SHA、compile、schema、risk、canary、runtime hash 和恢复证明。",
        "rollback 不得截断 tasks、results、evidence_index、failure patterns 或事务journal。",
        "凭据只保存在受保护来源，文档与聊天只出现 fingerprint、scope、generation 和测试结论。",
        "节点凭据必须 node-bound、可轮换、受 generation 控制；Hub acceptance 使用受保护签名并留下不可变记录。",
    ]:
        add_bullet(doc, item)

    doc.add_heading("12. 当前非规范性事实快照", level=1)
    add_key_value_table(
        doc,
        [
            ("阿里云中枢 Hermes Agent", "0.20.4 / tag v2026.8.18 / commit e624e9fde561e1add9388384012b295fde669ade"),
            ("阿里云中枢 Freqtrade", "2026.7 / Python 3.11.15 / CCXT 4.5.70"),
            ("工蜂一号机 Worker", "1.1.23.59，package/source/manifest/runtime identity 一致"),
            ("工蜂持久监督", "SUPERVISOR_PROOF_PENDING"),
            ("交易证据", "L6；verified_positive=0；forward_candidate=0；live_small=NOT_READY"),
            ("独立OOS", "6 trades；net_after_fee=-0.76943188；PF=0.52603368；ECONOMIC_REJECT"),
            ("运营状态", "LOW_COST_WAIT / NO_UNOBSERVED_EXECUTABLE_TYPED_OPPORTUNITY"),
        ],
    )

    doc.add_heading("13. 兼容与退役规则", level=1)
    doc.add_paragraph(
        "名称中保留 v7 的 schema 或历史 task identity 仅为兼容，不形成第二 active root。strategy_scheduler.json 是诊断投影，不是 canonical 调度 owner。"
        "V7 及更早 root 只读保留，不能重新进入当前控制面。"
    )

    doc.add_heading("14. 成功与失败定义", level=1)
    add_callout(
        doc,
        "成功",
        "更少 active owner、事务核心真值、更快 fail-closed 判决、可复验的独立费用后证据和有界恢复成本。",
        "success",
    )
    add_callout(
        doc,
        "失败",
        "增加基础设施却未退役旧控制路径，增加 trials 却未增加独立机制，或绕过交易硬门。",
        "risk",
    )
    doc.add_paragraph("当前真实结论：工程事务核心已激活；盈利尚未实现。")

    doc.add_heading("15. 官方来源", level=1)
    add_source(doc, "Hermes Agent", "https://github.com/NousResearch/hermes-agent")
    add_source(doc, "Freqtrade", "https://github.com/freqtrade/freqtrade")
    add_source(doc, "Freqtrade stable docs", "https://www.freqtrade.io/en/stable/")
    add_source(doc, "SQLite WAL", "https://www.sqlite.org/wal.html")
    add_source(doc, "SQLite backup", "https://www.sqlite.org/backup.html")
    add_source(doc, "Binance USD-M", "https://developers.binance.com/docs/derivatives/usds-margined-futures")

    doc.add_heading("附录：机器根绑定", level=1)
    doc.add_paragraph(
        "本DOCX不复制机器根的写入权。随本文件交付的UTF-8 TXT与阿里云中枢 active root逐字一致，"
        "机器根SHA256如下；任何未来变更必须经新的原子pointer切换与Hub canonical验收。"
    )
    add_code_line(doc, root_sha)

    doc.core_properties.title = "分布式量化协作组V8.0双生产节点根级落盘版"
    doc.save(ROOT_DOCX)


def build_record_doc(record, record_sha):
    doc = Document()
    configure_document(doc, "分布式量化协作组 | V8.0 实施与验收")
    add_title_block(
        doc,
        "V8.0 实施与现场验收记录",
        "P0 / P1 / P2 同源终证 | 2026-08-20",
        [
            ("Active root", "V8.0 / V8.0-20260820"),
            ("Canonical verdict", record["canonical_acceptance"]["overall"]),
            ("生产拓扑", "阿里云中枢 cloud-hub-01 → 工蜂一号机 local-01"),
            ("事实截止", record["fact_cutoff_utc"]),
            ("终证 SHA256", record_sha),
        ],
    )
    add_callout(
        doc,
        "总裁决",
        "V8.0 工程根、事务核心和安全研究链已经进入生产并获Hub签名验收；盈利证据未通过，LIVE继续关闭。",
        "success",
    )

    doc.add_heading("1. 最终身份", level=1)
    active = record["active_root"]
    add_key_value_table(
        doc,
        [
            ("Active root", f"{active['version']} / {active['revision']}"),
            ("Root path", active["path"]),
            ("Root SHA256", active["sha256"]),
            ("Pointer SHA256", active["pointer_sha256"]),
            ("Canonical owner", record["canonical_owner"]),
            ("Active topology", " → ".join(record["active_topology"])),
            ("Retired topology", "local-02仅append-only历史审计"),
        ],
    )

    doc.add_heading("2. 实际完成的根级变化", level=1)
    for item in [
        "激活唯一 V8.0 机器根与受SHA约束的active pointer，V7退出当前控制面。",
        "建立Hub本机 SQLite WAL/FULL事务核心，命令、提交与outbox单事务落盘，JSONL降为append-only兼容投影。",
        "任务风险门从全局冻结改为按task_type、节点、能力和身份裁决，六类安全任务可运行，LIVE独立fail closed。",
        "Hermes Agent回归Gateway角色，Freqtrade作为官方研究引擎，QuantFabric裁决为THIN，未新增Postgres、broker、对象服务或微服务群。",
        "退役重复ICA guard cron owner，根级定时入口由14降为13。",
        "执行两条自然local-01任务链并完成task、claim、handler、result、evidence、index与canonical投影。",
        "发现并修复active root切换导致历史delivery identity被重绑的问题，66条append-only correction恢复原身份，未改写历史。",
        "仅清理可重建缓存与AppleDouble元数据，保护账本、证据、官方release、Hermes数据库和rollback。",
    ]:
        add_numbered(doc, item)

    doc.add_page_break()
    doc.add_heading("3. Before / After", level=1)
    ba = record["before_after"]
    add_comparison_table(
        doc,
        [
            ("可调度安全风险类", ba["dispatchable_safe_risk_classes"]["before"], ba["dispatchable_safe_risk_classes"]["after"], "解除全局DEFER自修复死锁"),
            ("自然任务证据链", ba["natural_v8_task_result_evidence_chains"]["before"], ba["natural_v8_task_result_evidence_chains"]["after"], "不是人工伪造输出"),
            ("V8事务命令", ba["kernel_commands"]["before"], ba["kernel_commands"]["after"], "单写入事务核心开始承载生产"),
            ("待投影outbox", ba["pending_outbox"]["before"], ba["pending_outbox"]["after"], "无积压、无静默投影失败"),
            ("root cron入口", ba["root_cron_entries"]["before"], ba["root_cron_entries"]["after"], "退出一个重复owner"),
            ("历史root误重绑", ba["false_historical_root_rebindings"]["before"], ba["false_historical_root_rebindings"]["after"], "delivery identity恢复根稳定"),
            ("交易门绕过", ba["trading_gate_bypasses"]["before"], ba["trading_gate_bypasses"]["after"], "工程升级未污染交易边界"),
        ],
    )

    doc.add_heading("4. Hub运行态", level=1)
    kernel = record["implemented_architecture"]["kernel"]
    service_ok = sum(1 for item in record["hub_services"] if item["ActiveState"] == "active")
    restart_total = sum(int(item["NRestarts"]) for item in record["hub_services"])
    add_key_value_table(
        doc,
        [
            ("核心服务", f"{service_ok}/{len(record['hub_services'])} active；总重启计数 {restart_total}"),
            ("HTTPS API", "127.0.0.1:18443 /health=ok；明文8000不监听"),
            ("Canonical kernel", f"schema {kernel['schema_version']}；integrity={kernel['integrity']}"),
            ("事务", f"commands={kernel['commands']}；commits={kernel['commits']}；outbox={kernel['outbox_rows']}；pending={kernel['pending_outbox']}"),
            ("Hermes Agent", "0.20.4 / tag v2026.8.18 / commit e624e9fde561e1add9388384012b295fde669ade"),
            ("Freqtrade", "2026.7 / Python 3.11.15 / CCXT 4.5.70"),
        ],
    )

    doc.add_heading("5. 工蜂一号机当前事实", level=1)
    worker = record["local01_runtime"]
    add_key_value_table(
        doc,
        [
            ("Worker", worker["worker_version"]),
            ("Package SHA256", worker["package_hash"]),
            ("Source/runtime SHA256", worker["runtime_source_hash"]),
            ("Manifest identity", worker["manifest_identity_hash"]),
            ("Runtime instance", worker["runtime_instance_id"]),
            ("Startup owner", worker["startup_owner"]),
            ("Credential", f"node_bound / fingerprint {worker['credential_id_fingerprint']}"),
            ("Canonical state", f"authoritative={worker['canonical_authoritative']}；heartbeat_fresh={worker['heartbeat_fresh']}；current_task为空"),
            ("Durable supervisor", worker["durable_supervisor_status"]),
        ],
    )
    add_callout(
        doc,
        "边界",
        "SUPERVISOR_PROOF_PENDING只阻断LIVE_TRADING。六类安全任务已经由正式链运行；不得把安全研究闭环写成无人值守实盘闭环。",
        "warn",
    )

    doc.add_page_break()
    doc.add_heading("6. 自然任务与证据链", level=1)
    chain = record["natural_task_result_evidence_chain"]
    for task_id in chain["task_ids"]:
        task = chain["tasks"]["matches"][task_id]
        result = chain["results"]["matches"][task_id]
        evidence = chain["evidence"]["matches"][task_id]
        add_key_value_table(
            doc,
            [
                ("Task ID", task_id),
                ("Task", f"status={task['status']} / line={task['line']}"),
                ("Result", f"status={result['status']} / line={result['line']}"),
                ("Evidence index", f"line={evidence['line']} / node={evidence['node_id']}"),
            ],
        )

    doc.add_heading("7. Canonical验收", level=1)
    acceptance = record["canonical_acceptance"]
    add_key_value_table(
        doc,
        [
            ("V8根实施", f"{acceptance['v8_root_delivery']['decision']} / {acceptance['v8_root_delivery']['delivery_identity']}"),
            ("V8根验收SHA", acceptance["v8_root_delivery"]["sha256"]),
            ("注册表根绑定修复", f"{acceptance['registry_root_binding_fix']['decision']} / {acceptance['registry_root_binding_fix']['delivery_identity']}"),
            ("修复验收SHA", acceptance["registry_root_binding_fix"]["sha256"]),
            ("Registry", f"delivery={acceptance['registry_projection']['delivery_count']}；accepted={acceptance['registry_projection']['canonical_accepted_count']}；changed_this_refresh=0"),
        ],
    )

    doc.add_page_break()
    doc.add_heading("8. 资源瘦身与恢复", level=1)
    cleanup = record["complexity_and_cleanup"]
    rollback = record["rollback_and_recovery"]
    add_key_value_table(
        doc,
        [
            ("释放空间", f"{cleanup['bytes_reclaimed']:,} bytes（约 {cleanup['bytes_reclaimed'] / 1024**3:.2f} GiB）"),
            ("磁盘实施后", f"used={cleanup['disk_after']['used_percent']:.1f}% / available={cleanup['disk_after']['available_bytes'] / 1024**3:.2f} GiB"),
            ("Root pre-image", rollback["root_preimage"]),
            ("Root rollback", rollback["root_rollback"]),
            ("Registry pre-image", rollback["registry_fix_preimage"]),
            ("SQLite恢复证明SHA", rollback["kernel_online_backup_restore_proof_sha256"]),
            ("Off-host immutable DR", rollback["off_host_immutable_disaster_recovery"]),
        ],
    )

    doc.add_page_break()
    doc.add_heading("9. 赚钱证据与实盘状态", level=1)
    trading = record["trading_evidence"]
    oos = trading["independent_oos"][0]
    add_key_value_table(
        doc,
        [
            ("L轴", trading["level"]),
            ("独立OOS", f"{oos['candidate_id']} / {oos['total_trades']} trades / net_after_fee={oos['net_after_fee']} / PF={oos['profit_factor']}"),
            ("经济裁决", trading["verdict"]),
            ("verified_positive", trading["verified_positive"]),
            ("forward_candidate", trading["forward_candidate"]),
            ("live_small", trading["live_small"]),
            ("授权/资金/凭据变化", "NONE / NONE / NONE"),
        ],
    )
    add_callout(
        doc,
        "盈利结论",
        "现有独立OOS为负。V8.0提升的是证据生产与裁决能力，不是伪造Alpha；当前没有首笔实盘订单，也没有LIVE_SMALL_READY。",
        "risk",
    )

    doc.add_heading("10. 自然运营与剩余风险", level=1)
    op = record["operating_state"]
    add_key_value_table(
        doc,
        [
            ("当前模式", f"{op['mode']} / {op['reason']}"),
            ("下一检查不晚于", op["next_check_not_after"]),
            ("允许风险类", ", ".join(record["dispatch_policy"]["allowed"])),
            ("阻断风险类", ", ".join(record["dispatch_policy"]["blocked"])),
        ],
    )
    for item in record["remaining_items"]:
        add_bullet(doc, item)
    add_callout(doc, "唯一 next_action", record["unique_next_action"], "info")
    add_callout(doc, "明山当前动作", record["human_action"], "success")

    doc.add_heading("11. 证据位置", level=1)
    evidence_rows = [
        ("机器终证", "/opt/quant-fabric/04_reports/v8_final_activation_and_acceptance_20260820.json"),
        ("V8 P0", "/opt/quant-fabric/04_reports/v8_root_implementation_p0_20260820.json"),
        ("V8 P1", "/opt/quant-fabric/04_reports/v8_root_implementation_p1_20260820.json"),
        ("V8 P2", "/opt/quant-fabric/04_reports/v8_root_implementation_p2_20260820.json"),
        ("Manifest", "/opt/quant-fabric/04_reports/v8_root_implementation_manifest_20260820.json"),
        ("Root rollback", rollback["root_rollback"]),
        ("Cache cleanup", cleanup["regenerable_cache_cleanup_path"]),
    ]
    add_key_value_table(doc, evidence_rows)

    doc.add_page_break()
    doc.add_heading("12. 官方基线", level=1)
    add_source(doc, "Hermes Agent v0.20.4", record["official_runtime_baseline"]["hermes"]["source"])
    add_source(doc, "Freqtrade 2026.7", record["official_runtime_baseline"]["freqtrade"]["source"])

    doc.core_properties.title = "分布式量化协作组V8.0实施与现场验收记录"
    doc.save(RECORD_DOCX)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    root_text = ROOT_TEXT.read_text(encoding="utf-8")
    record = json.loads(FINAL_RECORD.read_text(encoding="utf-8"))
    root_sha = record["active_root"]["sha256"]
    pointer_sha = record["active_root"]["pointer_sha256"]
    import hashlib

    actual_root_sha = hashlib.sha256(ROOT_TEXT.read_bytes()).hexdigest()
    record_sha = hashlib.sha256(FINAL_RECORD.read_bytes()).hexdigest()
    if actual_root_sha != root_sha:
        raise SystemExit(f"root SHA mismatch: {actual_root_sha} != {root_sha}")

    build_root_doc(root_sha, pointer_sha, record_sha)
    build_record_doc(record, record_sha)
    ROOT_TXT.write_text(root_text, encoding="utf-8")
    print(ROOT_DOCX)
    print(RECORD_DOCX)
    print(ROOT_TXT)


if __name__ == "__main__":
    main()
