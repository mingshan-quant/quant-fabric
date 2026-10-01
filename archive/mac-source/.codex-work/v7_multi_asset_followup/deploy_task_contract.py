#!/usr/bin/env python3
"""Atomically install the V7 multi-asset task-contract follow-up."""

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
BASE = (
    ROOT
    / "08_backups/v7_multi_asset_continuity_contract_followup_20260717T155300Z"
)
PREIMAGE = BASE / "preimage"
STAGING = BASE / "staging"
RESULT = BASE / "deploy_result.json"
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


def main() -> int:
    started = datetime.now(timezone.utc)
    counts = active_task_counts()
    if counts["claimed"] or counts["running"]:
        raise SystemExit(
            "refusing deployment while claimed/running tasks exist: "
            + json.dumps(counts, sort_keys=True)
        )
    rows = []
    for name, live in MAPPINGS.items():
        before = PREIMAGE / name
        staged = STAGING / name
        if not before.is_file() or not staged.is_file() or not live.is_file():
            raise SystemExit(f"missing deployment input: {name}")
        if sha256(live) != sha256(before):
            raise SystemExit(f"preimage drift: {name}")
        py_compile.compile(str(staged), doraise=True)
        rows.append(
            {
                "file": name,
                "live_path": str(live),
                "before_sha256": sha256(before),
                "after_sha256": sha256(staged),
                "mode": stat.S_IMODE(live.stat().st_mode),
            }
        )
    installed = []
    try:
        for row in rows:
            name = row["file"]
            atomic_bytes(
                Path(row["live_path"]),
                (STAGING / name).read_bytes(),
                int(row["mode"]),
            )
            installed.append(name)
        for row in rows:
            live = Path(row["live_path"])
            py_compile.compile(str(live), doraise=True)
            if sha256(live) != row["after_sha256"]:
                raise RuntimeError(f"post-install hash mismatch: {row['file']}")
    except Exception:
        for row in rows:
            if row["file"] in installed:
                atomic_bytes(
                    Path(row["live_path"]),
                    (PREIMAGE / row["file"]).read_bytes(),
                    int(row["mode"]),
                )
        raise
    finished = datetime.now(timezone.utc)
    payload = {
        "event": "v7_multi_asset_continuity_contract_followup_deploy",
        "status": "APPLIED",
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "elapsed_seconds": round((finished - started).total_seconds(), 6),
        "task_counts_before": counts,
        "files": rows,
        "automatic_rollback_on_install_failure": True,
        "service_restart_required": False,
        "authorization_scope_changed": False,
        "forward_dry_run_triggered": False,
        "live_small_triggered": False,
        "live_trading_triggered": False,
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
