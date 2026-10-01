#!/usr/bin/env python3
"""Restore the byte-exact V7 multi-asset task-contract preimage."""

from __future__ import annotations

import hashlib
import json
import os
import py_compile
import stat
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BASE = (
    ROOT
    / "08_backups/v7_multi_asset_continuity_contract_followup_20260717T155300Z"
)
PREIMAGE = BASE / "preimage"
RESULT = BASE / "rollback_result.json"
MAPPINGS = {
    "safe_task_ingestion.py": ROOT / "10_scripts/safe_task_ingestion.py",
    "observer_candidate_bridge.py": ROOT / "10_scripts/observer_candidate_bridge.py",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_bytes(path: Path, payload: bytes, mode: int) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def main() -> int:
    rows = []
    for name, live in MAPPINGS.items():
        before = PREIMAGE / name
        if not before.is_file() or not live.is_file():
            raise SystemExit(f"missing rollback input: {name}")
        atomic_bytes(live, before.read_bytes(), stat.S_IMODE(live.stat().st_mode))
        py_compile.compile(str(live), doraise=True)
        rows.append(
            {
                "file": name,
                "live_path": str(live),
                "restored_sha256": sha256(live),
                "expected_sha256": sha256(before),
            }
        )
    if any(row["restored_sha256"] != row["expected_sha256"] for row in rows):
        raise SystemExit("rollback hash mismatch")
    payload = {
        "event": "v7_multi_asset_continuity_contract_followup_rollback",
        "status": "ROLLED_BACK",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "files": rows,
        "service_restart_required": False,
    }
    atomic_bytes(
        RESULT,
        (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(),
        0o644,
    )
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
