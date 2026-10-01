#!/usr/bin/env python3
"""Deterministic structural checks for the V8.0 review deliverables."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from docx import Document


NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
REL_NS = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
EMU_PER_INCH = 914400
LETTER = (int(8.5 * EMU_PER_INCH), int(11 * EMU_PER_INCH))
ONE_INCH = EMU_PER_INCH


def inspect(path: Path, required_title: str, min_tables: int) -> dict[str, object]:
    result: dict[str, object] = {"path": str(path)}
    failures: list[str] = []

    with zipfile.ZipFile(path) as archive:
        corrupt_member = archive.testzip()
        document_xml = ET.fromstring(archive.read("word/document.xml"))
        rels_xml = ET.fromstring(archive.read("word/_rels/document.xml.rels"))

    document = Document(path)
    section = document.sections[0]
    body_text = "\n".join(paragraph.text for paragraph in document.paragraphs)

    page_size = (section.page_width, section.page_height)
    margins = (
        section.top_margin,
        section.bottom_margin,
        section.left_margin,
        section.right_margin,
    )
    tables = document_xml.findall(".//w:tbl", NS)
    fixed_tables = document_xml.findall('.//w:tblLayout[@w:type="fixed"]', NS)
    grid_columns = document_xml.findall(".//w:tblGrid/w:gridCol", NS)
    cell_widths = document_xml.findall(".//w:tcW", NS)
    numbered_paragraphs = document_xml.findall(".//w:pPr/w:numPr", NS)
    tracked_insertions = document_xml.findall(".//w:ins", NS)
    tracked_deletions = document_xml.findall(".//w:del", NS)
    external_links = [
        rel
        for rel in rels_xml.findall("r:Relationship", REL_NS)
        if rel.attrib.get("TargetMode") == "External"
    ]

    checks = {
        "zip_integrity": corrupt_member is None,
        "single_section": len(document.sections) == 1,
        "letter_page": page_size == LETTER,
        "one_inch_margins": margins == (ONE_INCH,) * 4,
        "core_title": document.core_properties.title == required_title,
        "review_status": "NOT_ACTIVE / NOT_AUTHORIZED" in body_text,
        "read_only_scope": (
            "READ_ONLY" in body_text
            or "V8_DESIGN_REVIEW_ONLY" in body_text
            or "DESIGN_ONLY" in body_text
        ),
        "minimum_tables": len(tables) >= min_tables,
        "fixed_table_layout": len(fixed_tables) == len(tables),
        "explicit_table_grid": len(grid_columns) > 0,
        "explicit_cell_widths": len(cell_widths) > 0,
        "real_numbering": len(numbered_paragraphs) > 0,
        "no_tracked_changes": not tracked_insertions and not tracked_deletions,
    }
    if "反方压力测试" in required_title:
        checks["source_urls_present"] = body_text.count("https://") >= 8

    for name, passed in checks.items():
        if not passed:
            failures.append(name)

    result.update(
        {
            "checks": checks,
            "failures": failures,
            "paragraphs": len(document.paragraphs),
            "tables": len(tables),
            "fixed_tables": len(fixed_tables),
            "numbered_paragraphs": len(numbered_paragraphs),
            "external_links": len(external_links),
            "page_size_emu": page_size,
            "margins_emu": margins,
        }
    )
    return result


def main() -> int:
    base = Path(__file__).resolve().parent
    reports = [
        inspect(
            base / "v8_root_final_candidate.docx",
            "分布式量化协作组 V8.0 双生产节点根级终审候选",
            1,
        ),
        inspect(
            base / "v8_adversarial_evidence.docx",
            "分布式量化协作组 V8.0 反方压力测试与取舍说明",
            3,
        ),
    ]
    output = {"status": "PASS", "documents": reports}
    if any(report["failures"] for report in reports):
        output["status"] = "FAIL"
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0 if output["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
