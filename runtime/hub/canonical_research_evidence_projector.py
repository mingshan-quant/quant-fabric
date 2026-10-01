#!/usr/bin/env python3
"""Materialize the deterministic current view of research evidence ledgers."""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import argparse
import fcntl
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from canonical_research_evidence import canonicalize_records, stable_hash
from jsonl_safe_reader import read_jsonl_tail


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
STRUCTURED = LEDGERS / "structured_backtest_results.jsonl"
EQ = LEDGERS / "execution_quality_ledger.jsonl"
STATE = LEDGERS / "canonical_research_evidence_state.json"
CORRECTIONS = LEDGERS / "canonical_research_evidence_corrections.jsonl"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
LOCK = LEDGERS / ".canonical_research_evidence.lock"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def existing_correction_ids() -> set[str]:
    rows = read_jsonl_tail(
        CORRECTIONS, limit=10000, max_bytes=16 * 1024 * 1024,
        include_recovered=True,
    )
    return {
        str(row.get("correction_id") or "")
        for row in rows.get("records") or []
        if row.get("correction_id")
    }


def projection_for(path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    source = read_jsonl_tail(
        path, limit=50000, max_bytes=256 * 1024 * 1024,
        include_recovered=True,
    )
    projection = canonicalize_records(source.get("records") or [])
    reader = {
        "records_read": len(source.get("records") or []),
        "parse_errors": len(source.get("errors") or []),
        "quarantined_records": len(source.get("quarantined") or []),
    }
    return projection, reader


def refresh(*, write: bool = True) -> dict[str, Any]:
    structured, structured_reader = projection_for(STRUCTURED)
    eq, eq_reader = projection_for(EQ)
    current_rows = (structured.get("current_control_plane") or {}).get(
        "records"
    ) or []
    semivariance = next(
        (
            row for row in reversed(current_rows)
            if row.get("candidate_id") == "bnb_semivariance_shock_reversal_v1"
            and row.get("candidate_stage") == "discovery"
        ),
        {},
    )
    superseded = (
        (structured.get("current_control_plane") or {}).get(
            "superseded_executions"
        )
        or []
    )
    core = {
        "event": "canonical_research_evidence_state",
        "schema_version": "v1",
        "source_ledgers": [str(STRUCTURED), str(EQ)],
        "structured_projection": structured.get("stats") or {},
        "execution_quality_projection": eq.get("stats") or {},
        "current_control_plane_count": len(current_rows),
        "cross_execution_superseded_count": len(superseded),
        "semivariance_current_discovery": {
            "candidate_id": semivariance.get("candidate_id"),
            "source_task_id": semivariance.get("source_task_id"),
            "evidence_ref": semivariance.get("evidence_ref"),
            "canonical_execution_id": semivariance.get(
                "canonical_execution_id"
            ),
            "total_trades": semivariance.get("total_trades"),
            "net_pnl": semivariance.get("net_pnl")
            if semivariance.get("net_pnl") is not None
            else semivariance.get("profit_total_abs"),
            "profit_factor": semivariance.get("profit_factor"),
            "slippage_stress_net": semivariance.get(
                "slippage_stress_net"
            ),
            "observed_at": semivariance.get("canonical_observed_at"),
            "semantics": "HISTORICAL_DISCOVERY_NOT_OOS_NOT_VERIFIED",
        },
        "reader": {
            "structured": structured_reader,
            "execution_quality": eq_reader,
        },
        "hard_gate_authority": "none",
    }
    core["state_fingerprint"] = stable_hash(core)
    state = {**core, "generated_at": now_iso()}
    if not write:
        return state

    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        previous = read_json(STATE)
        known = existing_correction_ids()
        for row in superseded:
            correction_id = stable_hash(row)
            if correction_id in known:
                continue
            append_jsonl(
                CORRECTIONS,
                {
                    "event": "canonical_research_execution_superseded",
                    "schema_version": "v1",
                    "correction_id": correction_id,
                    "recorded_at": now_iso(),
                    **row,
                    "append_only_source_preserved": True,
                    "hard_gate_authority": "none",
                },
            )
            known.add(correction_id)
        atomic_json(STATE, state)
        if previous.get("state_fingerprint") != state["state_fingerprint"]:
            append_jsonl(
                SELF_AUDIT,
                {
                    "event": "canonical_research_evidence_projection_changed",
                    "timestamp": now_iso(),
                    "state_fingerprint": state["state_fingerprint"],
                    "previous_fingerprint": previous.get("state_fingerprint"),
                    "current_control_plane_count": len(current_rows),
                    "cross_execution_superseded_count": len(superseded),
                    "evidence_path": str(STATE),
                    "no_trading_action": True,
                },
            )
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return state


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    print(json.dumps(refresh(write=not args.dry_run), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
