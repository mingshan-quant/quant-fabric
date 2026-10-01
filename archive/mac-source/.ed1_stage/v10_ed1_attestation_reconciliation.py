#!/usr/bin/env python3
"""Append-free historical attestation classification for ED_1.

The source ledgers are never rewritten.  This report is a deterministic
projection that makes pre-ED1 rows explicitly LEGACY_UNATTESTED and counts
current conflict/verified states for independent review.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from producer_attestation import legacy_unattested_record


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORT = ROOT / "04_reports" / "v10_ed1_attestation_reconciliation_latest.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan(path: Path, record_type: str) -> dict:
    counts: Counter[str] = Counter()
    total = 0
    examples: list[dict] = []
    if not path.exists():
        return {"exists": False, "total": 0, "status_counts": {}, "examples": []}
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line_number, line in enumerate(handle, 1):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                counts["MALFORMED_UNATTESTED"] += 1
                continue
            if not isinstance(row, dict):
                counts["LEGACY_UNATTESTED"] += 1
                continue
            total += 1
            attestation = row.get("producer_attestation")
            status = attestation.get("attestation_status") if isinstance(attestation, dict) else row.get("producer_attestation_status")
            if not status:
                status = "LEGACY_UNATTESTED"
            status = str(status)
            counts[status] += 1
            if len(examples) < 5 and status in {"LEGACY_UNATTESTED", "IDENTITY_CONFLICT"}:
                examples.append(legacy_unattested_record(
                    record_type=record_type,
                    record_id=str(row.get("result_id") or row.get("evidence_id") or row.get("task_id") or f"line:{line_number}"),
                    timestamp=str(row.get("timestamp") or row.get("submitted_at") or ""),
                ) | {"source_line": line_number, "status_observed": status})
    return {
        "exists": True,
        "path": str(path),
        "sha256": sha256_file(path),
        "total": total,
        "status_counts": dict(sorted(counts.items())),
        "examples": examples,
    }


def main() -> int:
    report = {
        "schema_version": "v10_ed1_attestation_reconciliation_v1",
        "event": "v10_ed1_attestation_reconciliation",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_policy": "append_only_source_rows_unchanged",
        "results": scan(LEDGERS / "results.jsonl", "result"),
        "evidence_index": scan(LEDGERS / "evidence_index.jsonl", "evidence"),
        "legacy_semantics": "Rows without a producer_attestation are LEGACY_UNATTESTED; no identity is inferred from a prompt or filename.",
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    temporary = REPORT.with_name(REPORT.name + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, REPORT)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

