#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

LEDGER = Path("/opt/quant-fabric/14_ledgers/failure_patterns.jsonl")
CORRECTION_ID = "failure-pattern-correction-fast-fail-retired-local02-20260817"


def main() -> None:
    for line in LEDGER.open(encoding="utf-8"):
        try:
            if json.loads(line).get("correction_id") == CORRECTION_ID:
                print("already_present")
                return
        except ValueError:
            continue
    now = datetime.now(timezone.utc).isoformat()
    event = {
        "event": "failure_pattern_correction",
        "correction_id": CORRECTION_ID,
        "recorded_at": now,
        "pattern_id": "fast_fail_precheck",
        "pattern_name": "precheck_failure",
        "status": "superseded_for_current_control_plane",
        "severity": "INFO",
        "superseded_scope": {
            "retired_node": "local-02",
            "historical_event_count": 276029,
            "first_observed_at": "2026-07-29T09:05:01",
            "last_observed_at": "2026-08-16T19:52:16",
        },
        "root_cause": "fast_fail_precheck evaluated append-only retired local-02 task rows without applying the active topology gate",
        "correction": "fast_fail_precheck now skips pending rows whose target_node is not in quant_fabric_topology_v1.active_worker_nodes; self_operating_daemon ignores retired-node fast_fail rows in current capability-gap projection",
        "append_only_source_preserved": True,
        "current_control_plane": False,
        "rollback": "restore the guarded scripts only; do not delete historical failure rows",
    }
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
    print(json.dumps({"correction_id": CORRECTION_ID, "sha256": hashlib.sha256(json.dumps(event, ensure_ascii=False, sort_keys=True).encode()).hexdigest()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
