#!/usr/bin/env python3
"""Evidence-driven dispatch organ for Quant Fabric cloud-hub-01.

This script is intentionally Hub-side only. It reads existing evidence and
ledger summaries, classifies actionable evidence, and either writes a shadow
report or, when explicitly invoked with --apply, appends low-risk task
candidates. It never touches live authorization or worker host files.
"""

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path("/opt/quant-fabric")
EVIDENCE_DIR = ROOT / "03_evidence" / "inbox"
LEDGER_DIR = ROOT / "14_ledgers"
REPORT_DIR = ROOT / "04_reports"
TASKS = LEDGER_DIR / "tasks.jsonl"
SELF_AUDIT = LEDGER_DIR / "self_audit_actions.jsonl"
FAILURE_PATTERNS = LEDGER_DIR / "failure_patterns.jsonl"
ENGINEERING_MANIFEST = LEDGER_DIR / "engineering_manifest.jsonl"
LATEST_NODE_STATE = LEDGER_DIR / "latest_node_state.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def append_jsonl(path: Path, record: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, sort_keys=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def recent_jsonl_keys(path: Path, fields: Tuple[str, ...], max_bytes: int = 8000000) -> Set[str]:
    if not path.exists():
        return set()
    with path.open("rb") as fh:
        try:
            fh.seek(max(0, path.stat().st_size - max_bytes))
        except Exception:
            pass
        data = fh.read().decode("utf-8", errors="ignore")
    keys = set()
    for line in data.splitlines():
        try:
            obj = json.loads(line)
        except Exception:
            continue
        for field in fields:
            value = obj.get(field) or (obj.get("params") or {}).get(field)
            if value:
                keys.add(str(value))
    return keys


def nested_get(obj: Any, keys: Tuple[str, ...], default: Any = None) -> Any:
    cur = obj
    for key in keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(key)
    return cur if cur is not None else default


def evidence_summary(path: Path) -> Optional[Dict[str, Any]]:
    try:
        raw = path.read_bytes()
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    evidence = payload.get("evidence") if isinstance(payload.get("evidence"), dict) else payload
    structured = evidence.get("structured_backtest_result") or {}
    task_id = str(evidence.get("task_id") or payload.get("task_id") or payload.get("id") or path.stem)
    status = str(evidence.get("result_status") or payload.get("result_status") or "").lower()
    parse_error = str(evidence.get("parse_error") or "")
    failure_reason = str(evidence.get("failure_reason") or "")
    return {
        "path": str(path),
        "sha256": sha256_bytes(raw),
        "mtime": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
        "task_id": task_id,
        "evidence_type": evidence.get("evidence_type") or payload.get("evidence_type") or "",
        "task_type": evidence.get("task_type") or payload.get("task_type") or "",
        "target_node": evidence.get("target_node") or payload.get("target_node") or "",
        "result_status": status,
        "parse_error": parse_error,
        "failure_reason": failure_reason,
        "structured": structured if isinstance(structured, dict) else {},
        "pair": evidence.get("pair") or nested_get(structured, ("pair",), ""),
        "timeframe": evidence.get("timeframe") or nested_get(structured, ("timeframe",), ""),
        "strategy": evidence.get("strategy") or evidence.get("strategy_class") or nested_get(structured, ("strategy",), ""),
    }


def is_supported_evidence(item: Dict[str, Any]) -> bool:
    text = " ".join(str(item.get(key) or "") for key in ("task_id", "task_type", "evidence_type")).lower()
    supported = (
        "backtest",
        "freqtrade_min_backtest",
        "structured_backtest",
        "parameter_matrix",
        "freqtrade_parameter_matrix",
    )
    return any(token in text for token in supported)


def classify_evidence(item: Dict[str, Any]) -> List[Dict[str, Any]]:
    actions = []
    structured = item.get("structured") or {}
    status = str(item.get("result_status") or "").lower()
    parse_error = item.get("parse_error") or ""
    failure_reason = item.get("failure_reason") or ""
    total_trades = int(structured.get("total_trades", 0) or 0) if structured else 0
    profit = float(structured.get("profit_total_abs", 0) or 0) if structured else 0.0
    profit_factor = float(structured.get("profit_factor", 0) or 0) if structured else 0.0
    drawdown = abs(float(structured.get("max_drawdown", 0) or 0)) if structured else 0.0
    fee_ratio = float(structured.get("fee_ratio", 0) or 0) if structured else 0.0
    exit_reasons = structured.get("exit_reason_counts") if isinstance(structured, dict) else {}

    if status == "partial" or parse_error or not structured:
        actions.append({
            "kind": "PARSER_REPAIR_TASK",
            "reason": parse_error or failure_reason or "structured_backtest_result_empty",
            "dedup_key": f"parser_repair:{item['task_id']}:{item['sha256']}:{parse_error or failure_reason}",
        })
        return actions

    complete = total_trades >= 0 and "fee_ratio" in structured and "profit_factor" in structured and "exit_reason_counts" in structured
    if complete:
        actions.append({
            "kind": "VERDICT_CANDIDATE",
            "reason": "complete_structured_backtest_result",
            "dedup_key": f"verdict:{item['task_id']}:{item['sha256']}",
        })
    if total_trades >= 5 and profit > 0 and profit_factor > 1 and drawdown <= 15 and fee_ratio <= 0.55 and exit_reasons:
        actions.append({
            "kind": "ACCUMULATE_TASK",
            "reason": "positive_after_fee_edge_needs_cross_validation",
            "dedup_key": f"accumulate:{item['strategy']}:{item['pair']}:{item['timeframe']}:{item['sha256']}",
        })
    if total_trades >= 10 and (profit < 0 or fee_ratio > 0.7):
        actions.append({
            "kind": "COLD_ARCHIVE_CANDIDATE",
            "reason": "negative_or_fee_drag_with_sufficient_sample",
            "dedup_key": f"cold_archive:{item['strategy']}:{item['pair']}:{item['timeframe']}:{item['sha256']}",
        })
    if failure_reason in {"no_data_found", "insufficient_history", "data_gap"} or "no data" in failure_reason.lower():
        actions.append({
            "kind": "DOWNLOAD_DATA",
            "reason": failure_reason or "data_missing",
            "dedup_key": f"download_data:{item['pair']}:{item['timeframe']}:{item['sha256']}",
        })
    return actions


def worker_idle_actions() -> List[Dict[str, Any]]:
    if not LATEST_NODE_STATE.exists():
        return []
    try:
        state = load_json(LATEST_NODE_STATE)
    except Exception:
        return []
    actions = []
    for node_id, role in (("local-01", "light"), ("local-02", "heavy")):
        node = state.get(node_id) if isinstance(state, dict) else {}
        current_task = (node or {}).get("current_task") or ""
        heartbeat_ok = bool((node or {}).get("heartbeat_ok", True))
        if heartbeat_ok and not current_task:
            actions.append({
                "kind": "HIGH_VALUE_SCAN",
                "node_id": node_id,
                "worker_role": role,
                "reason": "worker_idle_with_heartbeat_ok",
                "dedup_key": f"worker_idle_scan:{node_id}:{datetime.now(timezone.utc).strftime('%Y%m%d%H')}",
            })
    return actions


def task_from_action(action: Dict[str, Any], item: Dict[str, Any]) -> Dict[str, Any]:
    task_type = {
        "PARSER_REPAIR_TASK": "engineering_parser_repair",
        "ACCUMULATE_TASK": "freqtrade_min_backtest",
        "DOWNLOAD_DATA": "freqtrade_download_sample_data",
    }.get(action["kind"], "strategy_verdict_candidate")
    target = "cloud-hub-01" if action["kind"] in {"PARSER_REPAIR_TASK", "VERDICT_CANDIDATE", "COLD_ARCHIVE_CANDIDATE"} else "local-02"
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return {
        "event": "task_created",
        "task_id": f"evidence-dispatch-{action['kind'].lower()}-{ts}-{item.get('task_id', 'unknown')[:48]}",
        "task_type": task_type,
        "target_node": target,
        "status": "pending",
        "task_layer": "evidence_dispatch",
        "source_dimension": "evidence",
        "source_metric": action["kind"].lower(),
        "mode": "light" if target == "cloud-hub-01" else "medium",
        "params": {
            "generated_by": "evidence_driven_dispatch_v1",
            "dedup_key": action["dedup_key"],
            "original_task_id": item.get("task_id"),
            "evidence_path": item.get("path"),
            "evidence_hash": item.get("sha256"),
            "pair": item.get("pair"),
            "timeframe": item.get("timeframe"),
            "strategy": item.get("strategy"),
            "dispatch_reason": action.get("reason"),
        },
        "expected_evidence": ["dispatch_decision", "repair_or_verdict_result"],
        "live_forbidden": True,
        "deploy_forbidden": True,
        "research_only": True,
        "dispatch_policy": "evidence_driven_dispatch_v1",
        "trigger_reason": action.get("reason"),
        "created_at": now_iso(),
        "timestamp": now_iso(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="append eligible task candidates")
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--max-age-hours", type=int, default=96)
    args = parser.parse_args()

    cutoff = datetime.now(timezone.utc) - timedelta(hours=args.max_age_hours)
    evidence_files = sorted(EVIDENCE_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[: args.limit]
    existing_keys = recent_jsonl_keys(TASKS, ("dedup_key",))
    existing_keys |= recent_jsonl_keys(SELF_AUDIT, ("action_key", "dedup_key"))

    decisions = []
    task_records = []
    for path in evidence_files:
        if datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc) < cutoff:
            continue
        item = evidence_summary(path)
        if not item:
            continue
        if not is_supported_evidence(item):
            continue
        for action in classify_evidence(item):
            action["duplicate"] = action["dedup_key"] in existing_keys
            decision = {"evidence": item, "action": action}
            decisions.append(decision)
            if args.apply and not action["duplicate"] and action["kind"] in {"PARSER_REPAIR_TASK", "ACCUMULATE_TASK", "DOWNLOAD_DATA"}:
                task = task_from_action(action, item)
                append_jsonl(TASKS, task)
                task_records.append(task)
                existing_keys.add(action["dedup_key"])
            if action["kind"] == "PARSER_REPAIR_TASK" and not action["duplicate"]:
                append_jsonl(FAILURE_PATTERNS, {
                    "event": "failure_pattern_observed",
                    "pattern_id": f"partial_backtest_parser_{item['sha256'][:16]}",
                    "pattern_name": "partial_backtest_export_or_parser_gap",
                    "created_at": now_iso(),
                    "detected_by": "evidence_driven_dispatch_v1",
                    "description": action.get("reason"),
                    "source_evidence": item.get("path"),
                    "immunity_rule": "structured backtest partials create parser repair candidates and do not enter formal ranking/pool/EQ",
                    "live_forbidden": True,
                })
    for action in worker_idle_actions():
        decisions.append({"evidence": {}, "action": action})

    report = {
        "event": "evidence_driven_dispatch_run",
        "timestamp": now_iso(),
        "mode": "active" if args.apply else "shadow",
        "evidence_files_scanned": len(evidence_files),
        "decisions": decisions[:200],
        "decision_count": len(decisions),
        "tasks_created": task_records,
        "tasks_created_count": len(task_records),
        "live_forbidden": True,
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORT_DIR / f"evidence_driven_dispatch_{'active' if args.apply else 'shadow'}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    audit_record = {
        "event": "self_audit_action",
        "organ": "evidence_driven_dispatch_v1",
        "action_type": "shadow_dispatch_scan" if not args.apply else "active_dispatch_scan",
        "timestamp": now_iso(),
        "report_path": str(report_path),
        "decision_count": len(decisions),
        "tasks_created_count": len(task_records),
        "live_forbidden": True,
    }
    append_jsonl(SELF_AUDIT, audit_record)
    append_jsonl(ENGINEERING_MANIFEST, {
        "event": "engineering_manifest",
        "component": "evidence_driven_dispatch_v1",
        "timestamp": now_iso(),
        "script_path": str(Path(__file__).resolve()),
        "mode": "active" if args.apply else "shadow",
        "report_path": str(report_path),
        "cron_candidate": "*/5 * * * * /usr/bin/python3 /opt/quant-fabric/09_configs/hermes/scripts/evidence_driven_dispatch.py >> /opt/quant-fabric/04_reports/evidence_driven_dispatch.cron.log 2>&1",
        "rollback": "rm /opt/quant-fabric/09_configs/hermes/scripts/evidence_driven_dispatch.py and remove cron candidate; append-only ledgers remain auditable",
    })
    print(json.dumps({"report_path": str(report_path), "decision_count": len(decisions), "tasks_created_count": len(task_records), "mode": report["mode"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
