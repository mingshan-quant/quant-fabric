#!/usr/bin/env python3
"""Atomically install the cross-asset novelty-dedup follow-up."""

from __future__ import annotations

import hashlib
import json
import os
import py_compile
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BASE = ROOT / "08_backups/v7_multi_asset_research_identity_followup_20260717T154400Z"
PREIMAGE = BASE / "preimage/strategy_research_frontend.py"
STAGED = BASE / "staging/strategy_research_frontend.py"
LIVE = ROOT / "10_scripts/strategy_research_frontend.py"
RESULT = BASE / "deploy_result.json"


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
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def active_task_counts() -> dict[str, int]:
    sys.path.insert(0, str(ROOT / "10_scripts"))
    from jsonl_safe_reader import iter_jsonl_stream

    latest = {}
    for row in iter_jsonl_stream(
        ROOT / "14_ledgers/tasks.jsonl", include_recovered=True
    ):
        if row.get("task_id"):
            latest[str(row["task_id"])] = row
    return {
        status: sum(
            str(row.get("status") or "").lower() == status
            for row in latest.values()
        )
        for status in ("pending", "claimed", "running")
    }


def write_result(payload: dict) -> None:
    atomic_bytes(
        RESULT,
        (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(),
        0o644,
    )


def main() -> int:
    started = datetime.now(timezone.utc)
    task_counts = active_task_counts()
    if task_counts["claimed"] or task_counts["running"]:
        raise SystemExit(
            "refusing deployment while claimed/running tasks exist: "
            + json.dumps(task_counts, sort_keys=True)
        )
    for path in (PREIMAGE, STAGED, LIVE):
        if not path.is_file():
            raise SystemExit(f"missing deployment input: {path}")
    before_sha = sha256(PREIMAGE)
    if sha256(LIVE) != before_sha:
        raise SystemExit("preimage drift")
    py_compile.compile(str(STAGED), doraise=True)
    mode = stat.S_IMODE(LIVE.stat().st_mode)
    try:
        atomic_bytes(LIVE, STAGED.read_bytes(), mode)
        py_compile.compile(str(LIVE), doraise=True)
        if sha256(LIVE) != sha256(STAGED):
            raise RuntimeError("post-install hash mismatch")
    except Exception:
        atomic_bytes(LIVE, PREIMAGE.read_bytes(), mode)
        raise
    finished = datetime.now(timezone.utc)
    payload = {
        "event": "v7_multi_asset_novelty_dedup_followup_deploy",
        "status": "APPLIED",
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "elapsed_seconds": round((finished - started).total_seconds(), 6),
        "task_counts_before": task_counts,
        "file": str(LIVE),
        "before_sha256": before_sha,
        "after_sha256": sha256(LIVE),
        "automatic_rollback_on_install_failure": True,
        "service_restart_required": False,
        "authorization_scope_changed": False,
        "forward_dry_run_triggered": False,
        "live_small_triggered": False,
        "live_trading_triggered": False,
    }
    write_result(payload)
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
