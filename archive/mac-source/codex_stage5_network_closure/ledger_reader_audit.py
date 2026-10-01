#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Static reader audit required before results/evidence compaction apply."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORT = ROOT / "04_reports/ledger_reader_audit_latest.json"
SCAN_ROOTS = [
    ROOT / "10_scripts",
    ROOT / "06_services/cloud-hub-api",
    ROOT / "09_configs/hermes/scripts",
]
EXCLUDED = {"__pycache__", "venv", ".venv", "site-packages"}
SUFFIXES = {".py", ".sh"}

readers = []
for base in SCAN_ROOTS:
    for path in base.rglob("*"):
        if not path.is_file() or path.suffix not in SUFFIXES:
            continue
        if any(part in EXCLUDED for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if "results.jsonl" not in text and "evidence_index.jsonl" not in text:
            continue
        lines = text.splitlines()
        for number, line in enumerate(lines, 1):
            if "results.jsonl" not in line and "evidence_index.jsonl" not in line:
                continue
            nearby = "\n".join(lines[max(0, number - 8) : min(len(lines), number + 8)])
            if any(token in nearby for token in ("tail=", "reverse_tail", "read_tail", "max_bytes")):
                mode = "bounded_or_tail"
            elif any(token in nearby for token in ("readlines()", ".read_text(", "for line in", "for raw in")):
                mode = "full_or_unbounded"
            else:
                mode = "needs_manual_review"
            readers.append(
                {
                    "path": str(path),
                    "line": number,
                    "ledger_reference": line.strip()[:240],
                    "reader_mode": mode,
                }
            )

blocking = [
    row
    for row in readers
    if row["reader_mode"] in {"full_or_unbounded", "needs_manual_review"}
]
report = {
    "event": "ledger_reader_audit",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "readers": readers,
    "blocking_reader_count": len(blocking),
    "apply_ready": len(blocking) == 0,
    "compactor_decision": (
        "ready_to_apply" if not blocking else "blocked_pending_reader_migration"
    ),
    "blockers": blocking,
}
REPORT.write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(json.dumps(report, ensure_ascii=False))
