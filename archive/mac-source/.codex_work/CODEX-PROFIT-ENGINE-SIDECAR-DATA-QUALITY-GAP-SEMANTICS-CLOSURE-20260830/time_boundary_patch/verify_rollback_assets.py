#!/usr/bin/env python3
"""Verify rollback artifacts without reintroducing the corrected defect."""

from __future__ import annotations

import hashlib
import json
import os
import py_compile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
DELIVERY = ROOT / "04_reports" / "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def main() -> None:
    time_manifest = json.loads((DELIVERY / "TIME_BOUNDARY_PREIMAGE_MANIFEST.json").read_text())
    selection_manifest = json.loads((DELIVERY / "OBSERVER_SELECTION_PREIMAGE_MANIFEST.json").read_text())
    verified = []
    for target in time_manifest["targets"]:
        expected = target["expected_preimage_sha256"]
        if expected is None:
            continue
        backup = DELIVERY / "time_boundary_preimage" / Path(target["relative_path"]).name
        actual = sha256(backup)
        py_compile.compile(str(backup), doraise=True)
        verified.append({"path": str(backup), "expected_sha256": expected, "actual_sha256": actual, "compile": "PASS"})
        if actual != expected:
            raise RuntimeError(f"time preimage mismatch: {backup}")
    selection_target = selection_manifest["target"]
    backup = DELIVERY / "observer_selection_preimage" / "observer_candidate_bridge.py"
    actual = sha256(backup)
    py_compile.compile(str(backup), doraise=True)
    verified.append({"path": str(backup), "expected_sha256": selection_target["expected_preimage_sha256"], "actual_sha256": actual, "compile": "PASS"})
    if actual != selection_target["expected_preimage_sha256"]:
        raise RuntimeError("selection preimage mismatch")
    result = {
        "task_id": "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "mode": "non_destructive_rollback_asset_verification",
        "result": "PASS",
        "verified": verified,
        "not_executed": "Live rollback was intentionally not run because it would reintroduce an already corrected data-integrity defect during active canonical evidence handling.",
        "rollback_procedure": "Restore each verified preimage atomically, remove research_data_time_contract.py, compile the restored sources, and run observer_candidate_bridge.py --dry-run; append-only task/result/evidence ledgers remain untouched.",
    }
    write_json(DELIVERY / "ROLLBACK_ASSET_VERIFICATION.json", result)
    print("rollback_assets=PASS")


if __name__ == "__main__":
    main()
