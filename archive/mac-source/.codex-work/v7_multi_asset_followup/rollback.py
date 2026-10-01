#!/usr/bin/env python3
"""Restore the byte-exact cross-asset novelty-dedup preimage."""

from __future__ import annotations

import hashlib
import json
import os
import py_compile
import stat
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BASE = ROOT / "08_backups/v7_multi_asset_research_identity_followup_20260717T154400Z"
PREIMAGE = BASE / "preimage/strategy_research_frontend.py"
LIVE = ROOT / "10_scripts/strategy_research_frontend.py"
RESULT = BASE / "rollback_result.json"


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
    for path in (PREIMAGE, LIVE):
        if not path.is_file():
            raise SystemExit(f"missing rollback input: {path}")
    mode = stat.S_IMODE(LIVE.stat().st_mode)
    atomic_bytes(LIVE, PREIMAGE.read_bytes(), mode)
    py_compile.compile(str(LIVE), doraise=True)
    restored_sha = sha256(LIVE)
    expected_sha = sha256(PREIMAGE)
    if restored_sha != expected_sha:
        raise SystemExit("rollback hash mismatch")
    payload = {
        "event": "v7_multi_asset_novelty_dedup_followup_rollback",
        "status": "ROLLED_BACK",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "file": str(LIVE),
        "restored_sha256": restored_sha,
        "expected_sha256": expected_sha,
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
