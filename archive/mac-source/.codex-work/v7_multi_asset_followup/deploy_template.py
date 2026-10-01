#!/usr/bin/env python3
"""Atomically install the V7 multi-asset research-supply patch."""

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
    / "08_backups"
    / "v7_multi_asset_research_identity_20260717T150034Z"
)
PREIMAGE = BASE / "preimage"
STAGING = BASE / "staging"
RESULT = BASE / "deploy_result.json"
MAPPINGS = {
    "strategy_family_proposer.py": ROOT / "10_scripts/strategy_family_proposer.py",
    "strategy_research_frontend.py": ROOT / "10_scripts/strategy_research_frontend.py",
    "strategy_family_candidate_engine.py": ROOT / "10_scripts/strategy_family_candidate_engine.py",
    "observer_candidate_bridge.py": ROOT / "10_scripts/observer_candidate_bridge.py",
    "v7_market_opportunity_engine.py": ROOT / "10_scripts/v7_market_opportunity_engine.py",
    "evidence_index_bnb_min_backtest_absorber.py": (
        ROOT / "10_scripts/evidence_index_bnb_min_backtest_absorber.py"
    ),
    "hypothesis_execution_gate.py": ROOT / "10_scripts/hypothesis_execution_gate.py",
    "bnb_factory_state_v2.py": ROOT / "10_scripts/bnb_factory_state_v2.py",
    "self_operating_daemon.py": ROOT / "10_scripts/self_operating_daemon.py",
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


def atomic_json(path: Path, payload: dict) -> None:
    encoded = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode()
    atomic_bytes(path, encoded, 0o644)


def active_task_counts() -> dict[str, int]:
    sys.path.insert(0, str(ROOT / "10_scripts"))
    from jsonl_safe_reader import iter_jsonl_stream

    latest = {}
    for row in iter_jsonl_stream(
        ROOT / "14_ledgers/tasks.jsonl",
        include_recovered=True,
    ):
        task_id = row.get("task_id")
        if task_id:
            latest[str(task_id)] = row
    return {
        status: sum(
            str(row.get("status") or "").lower() == status
            for row in latest.values()
        )
        for status in ("pending", "claimed", "running")
    }


def main() -> int:
    started = datetime.now(timezone.utc)
    task_counts = active_task_counts()
    if task_counts["claimed"] or task_counts["running"]:
        raise SystemExit(
            "refusing deployment while claimed/running tasks exist: "
            + json.dumps(task_counts, sort_keys=True)
        )

    rows = []
    for name, live in MAPPINGS.items():
        before = PREIMAGE / name
        staged = STAGING / name
        if not before.is_file() or not staged.is_file() or not live.is_file():
            raise SystemExit(f"missing deployment input: {name}")
        live_sha = sha256(live)
        before_sha = sha256(before)
        if live_sha != before_sha:
            raise SystemExit(
                f"preimage drift for {name}: live={live_sha} expected={before_sha}"
            )
        py_compile.compile(str(staged), doraise=True)
        rows.append(
            {
                "file": name,
                "live_path": str(live),
                "before_sha256": before_sha,
                "after_sha256": sha256(staged),
                "mode": stat.S_IMODE(live.stat().st_mode),
            }
        )

    installed = []
    try:
        for row in rows:
            name = row["file"]
            live = Path(row["live_path"])
            atomic_bytes(live, (STAGING / name).read_bytes(), int(row["mode"]))
            installed.append(name)
        for row in rows:
            live = Path(row["live_path"])
            py_compile.compile(str(live), doraise=True)
            if sha256(live) != row["after_sha256"]:
                raise RuntimeError(f"post-install hash mismatch: {row['file']}")
    except Exception:
        for row in rows:
            if row["file"] in installed:
                live = Path(row["live_path"])
                atomic_bytes(
                    live,
                    (PREIMAGE / row["file"]).read_bytes(),
                    int(row["mode"]),
                )
        raise

    finished = datetime.now(timezone.utc)
    payload = {
        "event": "v7_multi_asset_research_supply_deploy",
        "status": "APPLIED",
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "elapsed_seconds": round((finished - started).total_seconds(), 6),
        "task_counts_before": task_counts,
        "files": rows,
        "automatic_rollback_on_install_failure": True,
        "service_restart_required": True,
        "service_restart_scope": [
            "quant-fabric-self-operating-daemon.service"
        ],
        "authorization_scope_changed": False,
        "forward_dry_run_triggered": False,
        "live_small_triggered": False,
        "live_trading_triggered": False,
    }
    atomic_json(RESULT, payload)
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
