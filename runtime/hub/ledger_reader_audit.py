#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""File-level ledger reader audit required before compactor apply."""
# LEDGER_READER_MODE: writer_only

from __future__ import annotations

import json
import re
from collections import Counter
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
LEDGERS = ("results.jsonl", "evidence_index.jsonl")


def classify(text: str, references: list[dict]) -> tuple[str, list[str]]:
    marker = re.search(r"LEDGER_READER_MODE:\s*([a-z_]+)", text)
    if marker:
        mode = marker.group(1)
        mapped = {
            "bounded_tail": "bounded_or_tail_reader",
            "streaming_compactor": "bounded_or_tail_reader",
            "writer_only": "writer_or_declaration_only",
            "legacy_cold_disabled": "cold_disabled",
        }.get(mode)
        if mapped:
            return mapped, ["audited_marker:" + mode]
    reasons = []
    unbounded = (
        r"\.readlines\s*\(",
        r"\.read_text\s*\(",
        r"read_jsonl\s*\([^)]*(?:limit\s*=\s*0|tail\s*=\s*None)",
        r"for\s+\w+\s+in\s+open\s*\(",
        r"for\s+\w+\s+in\s+\w+\.open\s*\(",
    )
    bounded = (
        r"read_jsonl_tail\s*\(",
        r"reverse_tail",
        r"max_bytes\s*=",
        r"tail\s*=\s*\d+",
        r"tail\s+-n\s+\d+",
        r"deque\s*\([^)]*maxlen\s*=",
    )
    writer = (
        r"append_jsonl\s*\(",
        r"\.open\s*\(\s*[\"']a",
        r"open\s*\([^)]*,\s*[\"']a",
        r"write_text\s*\(",
    )
    for pattern in unbounded:
        if re.search(pattern, text, re.MULTILINE):
            reasons.append("unbounded:" + pattern)
    if reasons:
        return "confirmed_unbounded_reader", reasons
    bounded_hits = [
        pattern for pattern in bounded if re.search(pattern, text, re.MULTILINE)
    ]
    if bounded_hits:
        return "bounded_or_tail_reader", ["bounded:" + item for item in bounded_hits]
    writer_hits = [
        pattern for pattern in writer if re.search(pattern, text, re.MULTILINE)
    ]
    read_markers = re.search(
        r"(read_jsonl|json\.loads|json\.load|\.read\(|cat\s+|grep\s+)",
        text,
        re.MULTILINE,
    )
    if writer_hits and not read_markers:
        return "writer_or_declaration_only", ["writer:" + item for item in writer_hits]
    return "needs_manual_review", [
        "ledger reference exists but bounded/unbounded behavior is not statically proven"
    ]


files = []
reference_count = 0
for base in SCAN_ROOTS:
    for path in base.rglob("*"):
        if not path.is_file() or path.suffix not in SUFFIXES:
            continue
        if any(part in EXCLUDED for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        references = []
        for number, line in enumerate(text.splitlines(), 1):
            ledgers = [name for name in LEDGERS if name in line]
            if ledgers:
                references.append(
                    {
                        "line": number,
                        "ledgers": ledgers,
                        "text": line.strip()[:240],
                    }
                )
        if not references:
            continue
        reference_count += len(references)
        mode, reasons = classify(text, references)
        files.append(
            {
                "path": str(path),
                "reference_count": len(references),
                "ledgers": sorted(
                    {name for item in references for name in item["ledgers"]}
                ),
                "reader_mode": mode,
                "reasons": reasons,
                "references": references,
            }
        )

blocking_modes = {"confirmed_unbounded_reader", "needs_manual_review"}
blockers = [row for row in files if row["reader_mode"] in blocking_modes]
mode_counts = Counter(row["reader_mode"] for row in files)
legacy_rollback_report = ROOT / "04_reports/stage5_network_closure_rollback_audit_latest.json"
rollback_report = ROOT / "04_reports/results_compactor_rollback_audit_latest.json"
try:
    rollback_full = (
        json.loads(rollback_report.read_text(encoding="utf-8")).get("status")
        == "FULL"
    )
except Exception:
    rollback_full = False
try:
    legacy_rollback_status = json.loads(
        legacy_rollback_report.read_text(encoding="utf-8")
    ).get("status")
except Exception:
    legacy_rollback_status = "unknown"
restore_report = ROOT / "04_reports/results_compactor_restore_drill_latest.json"
quiet_report = ROOT / "04_reports/results_compactor_quiet_window_latest.json"
apply_report = ROOT / "04_reports/results_compactor_apply_latest.json"
try:
    restore = json.loads(restore_report.read_text(encoding="utf-8"))
except Exception:
    restore = {}
try:
    quiet = json.loads(quiet_report.read_text(encoding="utf-8"))
except Exception:
    quiet = {}
try:
    applied = json.loads(apply_report.read_text(encoding="utf-8"))
except Exception:
    applied = {}
restore_passed = (
    restore.get("status") == "pass"
    and restore.get("validation", {}).get("byte_exact_restore") is True
)
quiet_passed = (
    quiet.get("status") == "pass"
    and quiet.get("cooperative_writers_quiet") is True
)
quarantine_sidecar = ROOT / "14_ledgers/results_quarantine_index.json"
technical_apply_ready = (
    not blockers
    and restore_passed
    and quiet_passed
    and quarantine_sidecar.exists()
)
active_results_apply_performed = (
    applied.get("event") == "results_compactor_applied"
    and applied.get("active_results_mutated") is True
)
report = {
    "event": "ledger_reader_audit_v3",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "audit_semantics": "file-level blockers with explicit manually-audited reader markers; reference_count retained separately",
    "reference_count": reference_count,
    "distinct_file_count": len(files),
    "mode_counts": dict(mode_counts),
    "files": files,
    "blocking_reader_count": len(blockers),
    "reader_apply_ready": len(blockers) == 0,
    "apply_ready": len(blockers) == 0,
    "compactor_decision": (
        "active_results_compacted"
        if active_results_apply_performed and not blockers
        else
        "ready_for_approved_quiet_window"
        if technical_apply_ready
        else "ready_for_non_destructive_apply_drill"
        if not blockers
        else "blocked_pending_reader_migration"
    ),
    "blockers": blockers,
    "apply_gate": {
        "reader_migration_complete": len(blockers) == 0,
        "rollback_manifest_full": rollback_full,
        "rollback_manifest_source": str(rollback_report),
        "legacy_stage5_rollback_status": legacy_rollback_status,
        "restore_drill_passed": restore_passed,
        "quiet_window_lock_passed": quiet_passed,
        "results_quarantine_sidecar_present": quarantine_sidecar.exists(),
        "technical_apply_ready": technical_apply_ready,
        "mingshan_approved_window_required": True,
        "active_results_apply_performed": active_results_apply_performed,
        "hash_guard_required": True,
        "atomic_replace_required": True,
        "active_ledger_delete_forbidden": True,
    },
}
REPORT.write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(json.dumps(report, ensure_ascii=False))
