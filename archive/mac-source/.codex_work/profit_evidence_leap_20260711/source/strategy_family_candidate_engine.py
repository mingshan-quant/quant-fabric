#!/usr/bin/env python3
"""Turn one declared strategy artifact into a bounded research progression.

The engine does not invent profitability and does not dispatch tasks.  It
validates candidate contracts, consumes canonical task/structured evidence,
and exposes at most one information-gain-positive next stage to the observer.
"""

from __future__ import annotations

import argparse
import ast
import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonl_safe_reader import read_jsonl_tail


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
CANDIDATES = ROOT / "11_packages" / "strategy_family_candidates"
TASKS = LEDGERS / "tasks.jsonl"
RESULTS = LEDGERS / "results.jsonl"
STRUCTURED = LEDGERS / "structured_backtest_results.jsonl"
FACTORY = LEDGERS / "bnb_factory_state.json"
STATE = LEDGERS / "strategy_family_candidate_state.json"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURES = LEDGERS / "failure_patterns.jsonl"
REPORT = REPORTS / "strategy_family_candidate_engine_latest.json"
HOT_ASSET = "BNB/USDT:USDT"
ACTIVE_TASK_STATES = {"pending", "claimed", "running"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def parse_window(value: Any) -> tuple[str, str] | None:
    raw = str(value or "")
    if len(raw) != 17 or raw[8] != "-":
        return None
    left, right = raw.split("-", 1)
    try:
        datetime.strptime(left, "%Y%m%d")
        datetime.strptime(right, "%Y%m%d")
    except ValueError:
        return None
    return (left, right) if left < right else None


def artifact_ast_checks(path: Path, class_name: str) -> tuple[bool, list[str]]:
    errors: list[str] = []
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, UnicodeError) as exc:
        return False, [f"artifact_parse_error:{exc}"]
    classes = {node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}
    if class_name not in classes:
        errors.append("strategy_class_missing")
    forbidden_import_roots = {
        "os", "subprocess", "socket", "requests", "urllib", "http", "ftplib",
        "paramiko", "shutil", "pathlib",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots = {alias.name.split(".", 1)[0] for alias in node.names}
            if roots & forbidden_import_roots:
                errors.append("forbidden_import:" + ",".join(sorted(roots & forbidden_import_roots)))
        elif isinstance(node, ast.ImportFrom):
            root = str(node.module or "").split(".", 1)[0]
            if root in forbidden_import_roots:
                errors.append(f"forbidden_import:{root}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"eval", "exec", "compile", "open", "__import__"}:
                errors.append(f"forbidden_call:{node.func.id}")
    return not errors, sorted(set(errors))


def validate_contract(path: Path) -> dict[str, Any]:
    contract = read_json(path)
    errors: list[str] = []
    required = (
        "candidate_id", "strategy_class", "artifact_file", "artifact_sha256",
        "hot_asset", "timeframe", "declared_novelty", "windows", "gates",
    )
    for key in required:
        if not contract.get(key):
            errors.append(f"missing:{key}")
    artifact = path.parent / str(contract.get("artifact_file") or "")
    artifact_hash = sha256_file(artifact) if artifact.is_file() else ""
    if not artifact.is_file():
        errors.append("artifact_missing")
    elif artifact_hash != str(contract.get("artifact_sha256") or ""):
        errors.append("artifact_sha256_mismatch")
    if contract.get("hot_asset") != HOT_ASSET:
        errors.append("hot_asset_mismatch")
    if contract.get("timeframe") != "1h":
        errors.append("timeframe_not_1h")
    for key in ("research_only", "live_forbidden", "deploy_forbidden", "dry_run_forbidden"):
        if contract.get(key) is not True:
            errors.append(f"{key}_must_be_true")
    windows = contract.get("windows") if isinstance(contract.get("windows"), dict) else {}
    discovery = parse_window(windows.get("discovery"))
    oos = parse_window(windows.get("oos_validation"))
    if not discovery:
        errors.append("discovery_window_invalid")
    if not oos:
        errors.append("oos_window_invalid")
    if discovery and oos and discovery[1] > oos[0]:
        errors.append("discovery_oos_overlap")
    if artifact.is_file() and contract.get("strategy_class"):
        _, ast_errors = artifact_ast_checks(artifact, str(contract["strategy_class"]))
        errors.extend(ast_errors)
    return {
        **contract,
        "contract_path": str(path),
        "artifact_path": str(artifact),
        "artifact_sha256_actual": artifact_hash,
        "loadable_contract": not errors,
        "validation_errors": sorted(set(errors)),
    }


def load_contracts() -> list[dict[str, Any]]:
    return [validate_contract(path) for path in sorted(CANDIDATES.glob("*.contract.json"))]


def latest_task_rows() -> dict[tuple[str, str], dict[str, Any]]:
    result = read_jsonl_tail(TASKS, limit=12000, max_bytes=32 * 1024 * 1024, include_recovered=True)
    by_task: dict[str, dict[str, Any]] = {}
    for row in result.get("records") or []:
        task_id = str(row.get("task_id") or "")
        if not task_id:
            continue
        previous = by_task.get(task_id) or {}
        merged = dict(previous)
        merged.update(row)
        if not isinstance(row.get("params"), dict) and isinstance(previous.get("params"), dict):
            merged["params"] = previous["params"]
        by_task[task_id] = merged
    result_rows = read_jsonl_tail(
        RESULTS, limit=12000, max_bytes=64 * 1024 * 1024, include_recovered=True
    )
    for row in result_rows.get("records") or []:
        task_id = str(row.get("task_id") or "")
        if task_id not in by_task:
            continue
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        result_status = str(
            row.get("result_status") or row.get("status") or details.get("result_status") or ""
        ).lower()
        if result_status:
            by_task[task_id]["status"] = result_status
            by_task[task_id]["result_seen"] = True
            by_task[task_id]["failure_reason"] = (
                row.get("failure_reason") or details.get("failure_reason") or ""
            )
            by_task[task_id]["result_details"] = details
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in by_task.values():
        params = row.get("params") if isinstance(row.get("params"), dict) else {}
        candidate_id = str(params.get("candidate_id") or row.get("candidate_id") or "")
        stage = str(params.get("candidate_stage") or row.get("candidate_stage") or "")
        if candidate_id and stage:
            grouped.setdefault((candidate_id, stage), []).append(row)
    for key, rows in grouped.items():
        rows.sort(key=lambda row: str(row.get("timestamp") or row.get("created_at") or ""))
        latest[key] = {**rows[-1], "_attempt_count": len(rows)}
    return latest


def latest_evidence_rows() -> dict[tuple[str, str], dict[str, Any]]:
    result = read_jsonl_tail(
        STRUCTURED, limit=12000, max_bytes=64 * 1024 * 1024, include_recovered=True
    )
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for row in result.get("records") or []:
        candidate_id = str(row.get("candidate_id") or "")
        stage = str(row.get("candidate_stage") or "")
        if candidate_id and stage:
            latest[(candidate_id, stage)] = row
    return latest


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def evaluate(row: dict[str, Any], contract: dict[str, Any], stage: str) -> dict[str, Any]:
    gates = (contract.get("gates") or {}).get(stage) or {}
    trades = int(row.get("total_trades") or row.get("closed_trades") or 0)
    net = safe_float(row.get("net_pnl") if row.get("net_pnl") is not None else row.get("profit_total_abs"))
    profit_factor = safe_float(row.get("profit_factor"))
    drawdown = safe_float(row.get("max_drawdown"))
    if drawdown > 1:
        drawdown /= 100.0
    unknown = safe_float(row.get("exit_reason_unknown_ratio"), 1.0)
    stake = safe_float(contract.get("stake_amount"), 100.0)
    slippage = safe_float(contract.get("slippage_assumption"), 0.0)
    stress_net = net - (trades * 2 * stake * slippage)
    checks = {
        "sample_thickness": trades >= int(gates.get("minimum_trades") or 0),
        "profit_factor": profit_factor >= safe_float(gates.get("minimum_profit_factor")),
        "net_after_fee": net > safe_float(gates.get("minimum_net_pnl")),
        "slippage_stress_net": stress_net > safe_float(gates.get("minimum_slippage_stress_net")),
        "drawdown": drawdown <= safe_float(gates.get("maximum_drawdown"), 1.0),
        "exit_reason_completeness": unknown <= safe_float(gates.get("maximum_unknown_exit_ratio"), 1.0),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": {
            "total_trades": trades,
            "net_after_fee": net,
            "profit_factor": profit_factor,
            "max_drawdown": drawdown,
            "unknown_exit_ratio": unknown,
            "slippage_stress_net": round(stress_net, 8),
        },
        "source_task_id": row.get("source_task_id") or row.get("task_id"),
        "evidence_ref": row.get("evidence_ref") or row.get("source_evidence"),
    }


def stage_state(contract: dict[str, Any], tasks: dict, evidence: dict) -> dict[str, Any]:
    candidate_id = str(contract.get("candidate_id") or "")
    if not contract.get("loadable_contract"):
        return {"stage": "BLOCKED_INVALID_ARTIFACT", "dispatch_ready": False}
    evaluations = {}
    for stage in ("discovery", "oos_validation"):
        row = evidence.get((candidate_id, stage))
        if row:
            evaluations[stage] = evaluate(row, contract, stage)
    discovery = evaluations.get("discovery")
    oos = evaluations.get("oos_validation")
    if not discovery:
        task = tasks.get((candidate_id, "discovery")) or {}
        status = str(task.get("status") or "").lower()
        if status in ACTIVE_TASK_STATES:
            stage = "DISCOVERY_ACTIVE"
        elif task and str(task.get("failure_reason") or "").lower() in {
            "no_data_found", "data_gap", "insufficient_history"
        }:
            backfill = tasks.get((candidate_id, "data_backfill")) or {}
            backfill_status = str(backfill.get("status") or "").lower()
            attempts = int(task.get("_attempt_count") or 1)
            if not backfill:
                return {
                    "stage": "DISCOVERY_DATA_BACKFILL_READY",
                    "dispatch_ready": True,
                    "candidate_stage": "data_backfill",
                    "retry_generation": attempts,
                    "evaluations": evaluations,
                    "dependency_reason": task.get("failure_reason"),
                }
            if backfill_status in ACTIVE_TASK_STATES:
                stage = "DISCOVERY_DATA_BACKFILL_ACTIVE"
            elif backfill_status in {"completed", "success"} and attempts < 2:
                return {
                    "stage": "DISCOVERY_RETRY_READY",
                    "dispatch_ready": True,
                    "candidate_stage": "discovery",
                    "retry_generation": attempts,
                    "evaluations": evaluations,
                    "dependency_evidence": backfill.get("result_details") or {},
                }
            elif backfill_status in {"completed", "success"}:
                stage = "DISCOVERY_DATA_COVERAGE_CONTRADICTION"
            else:
                stage = "DISCOVERY_DATA_BACKFILL_ENGINEERING_REPAIR"
        elif task:
            stage = "DISCOVERY_AWAITING_EVIDENCE" if status in {"completed", "success"} else "DISCOVERY_ENGINEERING_REPAIR"
        else:
            stage = "DISCOVERY_READY"
        return {"stage": stage, "dispatch_ready": stage == "DISCOVERY_READY", "candidate_stage": "discovery", "evaluations": evaluations}
    if not discovery["passed"]:
        return {"stage": "COLD_ARCHIVE_DISCOVERY_REJECT", "dispatch_ready": False, "candidate_stage": "discovery", "evaluations": evaluations}
    if not oos:
        task = tasks.get((candidate_id, "oos_validation")) or {}
        status = str(task.get("status") or "").lower()
        if status in ACTIVE_TASK_STATES:
            stage = "OOS_ACTIVE"
        elif task:
            stage = "OOS_AWAITING_EVIDENCE" if status in {"completed", "success"} else "OOS_ENGINEERING_REPAIR"
        else:
            stage = "OOS_READY"
        return {"stage": stage, "dispatch_ready": stage == "OOS_READY", "candidate_stage": "oos_validation", "evaluations": evaluations}
    if not oos["passed"]:
        return {"stage": "COLD_ARCHIVE_OOS_REJECT", "dispatch_ready": False, "candidate_stage": "oos_validation", "evaluations": evaluations}
    return {
        "stage": "BIAS_AND_WALK_FORWARD_REVIEW_READY",
        "dispatch_ready": False,
        "candidate_stage": "post_oos_review",
        "evaluations": evaluations,
        "hard_gate_note": "OOS pass cannot open forward or live; lookahead, recursive and rolling walk-forward remain required.",
    }


def build_state() -> dict[str, Any]:
    contracts = load_contracts()
    tasks = latest_task_rows()
    evidence = latest_evidence_rows()
    rows = []
    for contract in contracts:
        rows.append({**contract, **stage_state(contract, tasks, evidence)})
    ready = next((row for row in rows if row.get("dispatch_ready")), None)
    focus = ready or next(
        (
            row for row in rows
            if not str(row.get("stage") or "").startswith("COLD_ARCHIVE")
        ),
        rows[0] if rows else None,
    )
    factory = read_json(FACTORY)
    core = {
        "event": "strategy_family_candidate_state",
        "schema_version": "v1",
        "asset": HOT_ASSET,
        "status": "CANDIDATE_READY" if ready else "NO_DISPATCHABLE_CANDIDATE",
        "active_candidate": focus or {},
        "candidates": rows,
        "contract_count": len(contracts),
        "loadable_contract_count": sum(bool(row.get("loadable_contract")) for row in rows),
        "hard_gates": {
            "verified_positive": factory.get("verified_positive", 0),
            "forward_candidate": factory.get("forward_candidate", 0),
            "live_small_readiness": factory.get("live_small_readiness", "NOT_READY"),
        },
        "policy": {
            "one_active_candidate": True,
            "discovery_cannot_promote": True,
            "oos_window_must_be_disjoint": True,
            "oos_cannot_open_forward_gate": True,
            "no_broad_hyperopt_before_oos": True,
        },
        "source_paths": [str(CANDIDATES), str(TASKS), str(RESULTS), str(STRUCTURED), str(FACTORY)],
    }
    core["state_fingerprint"] = stable_hash(core)
    core["generated_at"] = now_iso()
    return core


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    state = build_state()
    previous = read_json(STATE)
    if args.dry_run:
        print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if state["loadable_contract_count"] else 2
    atomic_json(STATE, state)
    atomic_json(REPORT, state)
    if previous.get("state_fingerprint") != state["state_fingerprint"]:
        append_jsonl(SELF_AUDIT, {
            "event": "self_audit_action",
            "timestamp": state["generated_at"],
            "action_id": f"strategy-family-candidate-{state['state_fingerprint'][:16]}",
            "action_type": "strategy_family_candidate_state_refresh",
            "status": state["status"],
            "active_candidate": (state.get("active_candidate") or {}).get("candidate_id"),
            "output_path": str(STATE),
            "live_forbidden": True,
        })
        invalid = [row for row in state["candidates"] if not row.get("loadable_contract")]
        if invalid:
            append_jsonl(FAILURES, {
                "event": "failure_pattern_observed",
                "timestamp": state["generated_at"],
                "pattern_id": "strategy_family_artifact_contract_invalid",
                "invalid_candidates": [
                    {"candidate_id": row.get("candidate_id"), "errors": row.get("validation_errors")}
                    for row in invalid
                ],
                "immunity_rule": "No candidate enters observer dispatch before artifact AST/hash/window validation passes.",
            })
    print(json.dumps({
        "status": state["status"],
        "active_candidate": (state.get("active_candidate") or {}).get("candidate_id"),
        "candidate_stage": (state.get("active_candidate") or {}).get("candidate_stage"),
        "state_path": str(STATE),
        "hard_gates": state["hard_gates"],
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if state["loadable_contract_count"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
