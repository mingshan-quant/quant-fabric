#!/usr/bin/env python3
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

REPORT = Path("/opt/quant-fabric/04_reports/hub_cleanup_reconciliation_20260817.json")
TEMP_FILES = [
    Path("/tmp/daily_report_v6.remote.py"),
    Path("/tmp/fast_fail_precheck.remote.sh"),
    Path("/tmp/self_operating_daemon.remote.py"),
    Path("/tmp/fast_fail_precheck_20260817.out"),
]
ROLLBACK_SET = [
    "/opt/quant-fabric/08_backups/CODEX-HUB-ENTRYPOINT-20260816T195026Z",
    "/opt/quant-fabric/08_backups/CODEX-FAST-FAIL-TOPOLOGY-GUARD-20260816T195411Z",
    "/opt/quant-fabric/08_backups/CODEX-DAEMON-RETIRED-FAILURE-FILTER-20260816T195641Z",
]


def main() -> None:
    before = [{"path": str(path), "exists": path.is_file(), "size_bytes": path.stat().st_size if path.is_file() else 0} for path in TEMP_FILES]
    dry = {"event": "DRY_RUN", "generated_at": datetime.now(timezone.utc).isoformat(), "scope": "one-shot staging files only", "candidates": before, "rollback_set": ROLLBACK_SET, "append_only_ledgers_touched": False, "trade_boundary_changed": False}
    REPORT.write_text(json.dumps(dry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    removed = []
    for item in before:
        path = Path(item["path"])
        if path.is_file():
            path.unlink()
            removed.append(item)
    result = {"event": "cleanup_reconciliation", "generated_at": datetime.now(timezone.utc).isoformat(), "dry_run": dry, "removed": removed, "remaining": [{"path": str(path), "exists": path.exists()} for path in TEMP_FILES], "rollback_set": ROLLBACK_SET, "append_only_ledgers_touched": False, "trade_boundary_changed": False}
    REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
