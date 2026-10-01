#!/usr/bin/env python3
"""Quant Fabric self-operating daemon MVP.

This daemon is intentionally a small rules engine.  It keeps the system moving
from ledgers and lightweight snapshots, and it does not call a model in the hot
path.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import time
from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen


ROOT = Path("/opt/quant-fabric")
ROOT_SEED = ROOT / "00_root_seed"
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
LEGACY_TASKS = ROOT / "02_tasks" / "tasks.jsonl"
TASKS = LEDGERS / "tasks.jsonl"
RESULTS = LEDGERS / "results.jsonl"
EVIDENCE = LEDGERS / "evidence_index.jsonl"
HEARTBEATS = LEDGERS / "heartbeats.jsonl"
NODES = LEDGERS / "nodes.jsonl"
TASK_GENERATION = LEDGERS / "task_generation.jsonl"
WORKER_UTILIZATION = LEDGERS / "worker_utilization.jsonl"
FAILURE_PATTERNS = LEDGERS / "failure_patterns.jsonl"
FIVE_DIMENSION_METRICS = LEDGERS / "five_dimension_metrics.jsonl"
AUTH_SCOPES = LEDGERS / "authorization_scopes.jsonl"
DAEMON_DIR = LEDGERS / "self_operating_daemon"
POOLS_DIR = LEDGERS / "pools"
SNAPSHOT = REPORTS / "dashboard_public_snapshot.json"
LIVE_SNAPSHOT = REPORTS / "live_snapshot.json"
FRESHNESS_ALERT = REPORTS / "freshness_alert.json"
LOG_DIR = ROOT / "05_logs" / "self_operating_daemon"
STATE_PATH = DAEMON_DIR / "state.json"
HEARTBEAT_PATH = DAEMON_DIR / "heartbeat.json"
HEARTBEAT_LEDGER = DAEMON_DIR / "heartbeat.jsonl"
STATUS_PATH = REPORTS / "self_operating_daemon_status.json"
REPORT_PATH = REPORTS / "cloud-hub-01_self_operating_daemon_mvp_001.md"


TERMINAL_STATUSES = {"completed", "accepted", "failed", "superseded", "stale", "stale_claim", "need_worker_upgrade", "archived"}
ACTIVE_STATUSES = {"pending", "claimed", "running"}
WORKERS = ("local-01", "local-02")

CONFIG = {
    "cycle_id": "self_operating_daemon_mvp_001",
    "status_interval_seconds": 60,
    "decision_interval_seconds": 300,
    "task_generation_interval_seconds": 900,
    "experiment_interval_seconds": 3600,
    "snapshot_interval_seconds": 7200,
    "daily_review_interval_seconds": 86400,
    "heartbeat_stale_seconds": 180,
    "task_pool": {
        "minimum_pending": 4,
        "target_pending_min": 8,
        "target_pending_max": 12,
        "max_new_tasks_per_generation": 4,
        "signature_cooldown_hours": 6,
    },
    "freshness": {
        "warning_age_hours": 6,
        "probe_task_min_survival_seconds": 1800,
        "probe_required_worker_version": "1.1.21",
    },
    "llm_policy": {
        "status_60s": "disabled",
        "decision_5m": "disabled",
        "task_generation_10_15m": "rules_only",
        "strategy_experiment_30_60m": "worker_compute_only",
        "snapshot_1_3h": "template_summary_optional",
        "daily_review": "strong_model_allowed_if_available",
        "fallback": "daemon_runs_without_model_quota",
    },
}


def now() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now().isoformat()


def parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    try:
        return datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def json_default(obj: Any) -> str:
    if isinstance(obj, Path):
        return str(obj)
    return str(obj)


def ensure_dirs() -> None:
    for path in (DAEMON_DIR, POOLS_DIR, LOG_DIR, REPORTS, LEDGERS):
        path.mkdir(parents=True, exist_ok=True)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def atomic_write_json(path: Path, data: Any, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, default=json_default) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    if mode is not None:
        os.chmod(path, mode)


def atomic_write_text(path: Path, text: str, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    if mode is not None:
        os.chmod(path, mode)


def read_jsonl(path: Path, tail: int | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    source = path.open(encoding="utf-8", errors="replace")
    with source as fh:
        iterable = deque(fh, maxlen=tail) if tail else fh
        for line in iterable:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append(row)
            except Exception:
                continue
    return rows


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True, default=json_default) + "\n")
        fcntl.flock(lock, fcntl.LOCK_UN)


def sha_short(text: str, n: int = 12) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]


def latest_by_key(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        value = row.get(key)
        if value:
            out[str(value)] = row
    return out


def all_task_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if LEGACY_TASKS.exists():
        rows.extend(read_jsonl(LEGACY_TASKS))
    rows.extend(read_jsonl(TASKS))
    return rows


def latest_task_states() -> dict[str, dict[str, Any]]:
    return latest_by_key(all_task_rows(), "task_id")


def latest_worker(node_id: str) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for row in read_jsonl(NODES, tail=5000):
        if row.get("node_id") == node_id:
            merged.update(row)
    latest_hb: dict[str, Any] = {}
    latest_ts: datetime | None = None
    for row in read_jsonl(HEARTBEATS, tail=5000):
        if row.get("node_id") != node_id:
            continue
        ts = parse_ts(row.get("timestamp") or row.get("last_seen"))
        if latest_ts is None or (ts and ts >= latest_ts):
            latest_ts = ts
            latest_hb = row
    merged.update(latest_hb)
    hb_ts = parse_ts(merged.get("timestamp") or merged.get("last_seen"))
    age = (now() - hb_ts).total_seconds() if hb_ts else None
    merged["heartbeat_age_seconds"] = age
    merged["heartbeat_ok"] = bool(age is not None and age <= CONFIG["heartbeat_stale_seconds"])
    merged["status_class"] = "blocked" if merged.get("current_task") else ("idle" if merged.get("heartbeat_ok") else "offline")
    return merged


def service_status(name: str) -> str:
    try:
        proc = subprocess.run(["systemctl", "is-active", name], text=True, capture_output=True, timeout=5)
        return proc.stdout.strip() or proc.stderr.strip() or "unknown"
    except Exception:
        return "unknown"


def system_resources() -> dict[str, Any]:
    mem_total = mem_available = 0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                mem_total = int(line.split()[1]) * 1024
            elif line.startswith("MemAvailable:"):
                mem_available = int(line.split()[1]) * 1024
    except Exception:
        pass
    disk = shutil.disk_usage(str(ROOT))
    load1 = os.getloadavg()[0] if hasattr(os, "getloadavg") else 0.0
    return {
        "load1": round(load1, 3),
        "memory_total_mb": round(mem_total / 1024 / 1024, 1) if mem_total else None,
        "memory_available_mb": round(mem_available / 1024 / 1024, 1) if mem_available else None,
        "memory_percent": round((1 - mem_available / mem_total) * 100, 1) if mem_total and mem_available else None,
        "disk_total_mb": round(disk.total / 1024 / 1024, 1),
        "disk_free_mb": round(disk.free / 1024 / 1024, 1),
        "disk_percent": round((disk.used / disk.total) * 100, 1),
    }


def safe_http_json(url: str, timeout: int = 5) -> dict[str, Any]:
    try:
        req = Request(url, headers={"User-Agent": "quant-fabric-daemon/1.1.22", "Accept": "application/json"})
        with urlopen(req, timeout=timeout) as response:
            return {"ok": True, "status": int(getattr(response, "status", 200)), "url": url, "data": json.loads(response.read().decode("utf-8"))}
    except Exception as exc:
        return {"ok": False, "url": url, "error": str(exc)[:300]}


def dryrun_db_summary(db_path: Path) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "db_path": str(db_path),
        "exists": db_path.exists(),
        "open_trades": 0,
        "closed_trades": 0,
        "total_trades": 0,
        "profit_abs": 0.0,
        "first_trade": "",
        "last_trade": "",
        "error": "",
    }
    if not db_path.exists():
        return summary
    try:
        with sqlite3.connect(str(db_path), timeout=5) as conn:
            cur = conn.cursor()
            tables = [row[0] for row in cur.execute("select name from sqlite_master where type='table'").fetchall()]
            summary["tables"] = tables
            if "trades" not in tables:
                return summary
            cols = [row[1] for row in cur.execute("pragma table_info(trades)").fetchall()]
            summary["total_trades"] = int(cur.execute("select count(*) from trades").fetchone()[0])
            if "is_open" in cols:
                summary["open_trades"] = int(cur.execute("select count(*) from trades where is_open = 1").fetchone()[0])
            summary["closed_trades"] = max(int(summary["total_trades"]) - int(summary["open_trades"]), 0)
            for col in ("close_profit_abs", "realized_profit", "profit_abs"):
                if col in cols:
                    summary["profit_abs"] = float(cur.execute(f"select coalesce(sum({col}), 0) from trades").fetchone()[0] or 0)
                    break
            for col in ("open_date", "open_date_utc", "open_timestamp"):
                if col in cols:
                    summary["first_trade"] = str(cur.execute(f"select min({col}) from trades").fetchone()[0] or "")
                    break
            for col in ("close_date", "close_date_utc", "close_timestamp", "open_date", "open_date_utc", "open_timestamp"):
                if col in cols:
                    summary["last_trade"] = str(cur.execute(f"select max({col}) from trades").fetchone()[0] or "")
                    break
    except Exception as exc:
        summary["error"] = str(exc)[:500]
    return summary


def freqtrade_process_snapshot() -> list[dict[str, Any]]:
    try:
        proc = subprocess.run(["ps", "-eo", "pid,ppid,comm,args"], text=True, capture_output=True, timeout=5)
        rows = []
        for line in (proc.stdout or "").splitlines():
            if "freqtrade" not in line.lower():
                continue
            parts = line.split(None, 3)
            rows.append({
                "pid": parts[0] if len(parts) > 0 else "",
                "ppid": parts[1] if len(parts) > 1 else "",
                "comm": parts[2] if len(parts) > 2 else "",
                "args": parts[3] if len(parts) > 3 else line,
            })
        return rows[:30]
    except Exception as exc:
        return [{"error": str(exc)[:300]}]


def latest_worker_heartbeats() -> dict[str, Any]:
    return {node: latest_worker(node) for node in WORKERS}


def collect_live_snapshot(status: dict[str, Any] | None = None) -> dict[str, Any]:
    lab = ROOT / "15_strategy_lab"
    db_candidates = [
        lab / "user_data" / "tradesv3.dryrun.cloudhub.sqlite",
        lab / "user_data" / "tradesv3.dryrun.live_config.sqlite",
        lab / "user_data" / "tradesv3.dryrun.spot_btc.sqlite",
    ]
    for path in sorted(lab.rglob("*.sqlite"))[:20] if lab.exists() else []:
        if path not in db_candidates:
            db_candidates.append(path)
    db_summaries = [dryrun_db_summary(path) for path in db_candidates]
    btc = safe_http_json("https://api.binance.us/api/v3/ticker/price?symbol=BTCUSDT")
    eth = safe_http_json("https://api.binance.us/api/v3/ticker/price?symbol=ETHUSDT")
    snapshot = {
        "generated_at": now_iso(),
        "source": "self_operating_daemon_live_snapshot_v1122",
        "refresh_interval_seconds": CONFIG["status_interval_seconds"],
        "dry_run_databases": db_summaries,
        "freqtrade_processes": freqtrade_process_snapshot(),
        "market_tickers": {
            "BTC/USDT": btc,
            "ETH/USDT": eth,
            "endpoint": "https://api.binance.us/api/v3/ticker/price",
        },
        "workers": latest_worker_heartbeats(),
        "cloud_hub_services": {
            "cloud_hub_api": service_status("cloud-hub-api"),
            "self_operating_daemon": service_status("quant-fabric-self-operating-daemon"),
            "hermes_gateway": service_status("hermes-gateway-cloud-hub"),
        },
        "no_live_started_by_snapshot": True,
    }
    atomic_write_json(LIVE_SNAPSHOT, snapshot, 0o644)
    return snapshot


def task_summary(states: dict[str, dict[str, Any]]) -> dict[str, Any]:
    counts = Counter(str(row.get("status") or "unknown") for row in states.values())
    pending_like = sum(counts.get(s, 0) for s in ("pending", "claimed", "running"))
    pending_by_source = Counter()
    blocked_by_signature = 0
    seen_signatures = set()
    for row in states.values():
        params = row.get("params") or {}
        task_type = str(row.get("task_type") or "").lower().replace("-", "_")
        if task_type in {"worker_state_reset", "state_reset", "clear_stale_task", "worker_self_update", "self_update", "worker_update", "upgrade_worker"}:
            source = params.get("task_source") or row.get("task_source") or "recovery"
        else:
            source = params.get("task_source") or row.get("task_source") or ("daemon" if params.get("generated_by") == "self_operating_daemon" else "manual")
        if row.get("status") == "pending":
            pending_by_source[str(source)] += 1
        sig = params.get("governance_signature")
        if sig and row.get("status") in ACTIVE_STATUSES:
            if sig in seen_signatures:
                blocked_by_signature += 1
            seen_signatures.add(sig)
    return {
        "total": len(states),
        "counts": dict(counts),
        "active_count": pending_like,
        "pending": counts.get("pending", 0),
        "claimed": counts.get("claimed", 0),
        "running": counts.get("running", 0),
        "completed": counts.get("completed", 0),
        "failed": counts.get("failed", 0),
        "partial": counts.get("partial", 0),
        "stale_claim": counts.get("stale_claim", 0),
        "pending_manual": pending_by_source.get("manual", 0),
        "pending_daemon": pending_by_source.get("daemon", 0),
        "pending_experiment": pending_by_source.get("experiment", 0),
        "blocked_by_signature_count": blocked_by_signature,
    }


def recent_status_count(path: Path, status_values: set[str], hours: int = 24) -> int:
    cutoff = now() - timedelta(hours=hours)
    count = 0
    for row in read_jsonl(path, tail=5000):
        ts = parse_ts(row.get("timestamp") or row.get("created_at"))
        if ts and ts < cutoff:
            continue
        if str(row.get("status") or row.get("source_status") or "").lower() in status_values:
            count += 1
    return count


def latest_scores(snapshot: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    scores = snapshot.get("five_dimension_scores") or snapshot.get("five_dimension") or {}
    delta = snapshot.get("score_delta") or snapshot.get("five_dimension_score_delta") or {}
    if isinstance(scores, list):
        converted: dict[str, Any] = {}
        converted_delta: dict[str, Any] = {}
        for item in scores:
            if not isinstance(item, dict):
                continue
            key = item.get("key") or item.get("cn") or item.get("en")
            if not key:
                continue
            converted[str(key)] = item.get("score")
            if item.get("delta") is not None:
                converted_delta[str(key)] = item.get("delta")
        scores = converted
        if not delta and converted_delta:
            delta = converted_delta
    if not scores:
        rows = read_jsonl(FIVE_DIMENSION_METRICS, tail=20)
        if rows:
            latest = rows[-1]
            scores = latest.get("five_dimension_scores") or latest.get("scores") or {}
            if len(rows) >= 2:
                prev = rows[-2].get("five_dimension_scores") or rows[-2].get("scores") or {}
                delta = {
                    key: round(float(scores.get(key, 0) or 0) - float(prev.get(key, 0) or 0), 3)
                    for key in scores
                    if isinstance(scores, dict)
                }
    return scores if isinstance(scores, dict) else {}, delta if isinstance(delta, dict) else {}


def pool_documents(status: dict[str, Any]) -> dict[str, Any]:
    market_pool = {
        "updated_at": now_iso(),
        "observation_pool": ["BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT"],
        "data_pool": ["BTC/USDT", "ETH/USDT"],
        "backtest_pool": ["BTC/USDT", "ETH/USDT"],
        "dry_run_candidate_pool": ["BTC/USDT"],
        "live_small_candidate_pool": [],
        "capital_expansion_pool": [],
        "notes": "Only public market data and simulation/dry-run candidates are active. No live trading is enabled.",
    }
    strategy_pool = {
        "updated_at": now_iso(),
        "current_strategies": ["QuantFabricSampleStrategy"],
        "candidate_strategies": ["RSI/BB/MA diversified variants"],
        "promoted_strategies": [],
        "downweighted_strategies": [],
        "eliminated_strategies": [],
        "promotion_rule": "Backtest evidence + dry-run lifecycle/order evidence + stop rule evidence before promotion.",
    }
    parameter_pool = {
        "updated_at": now_iso(),
        "roi": ["baseline", "tight", "wide"],
        "stoploss": ["baseline", "conservative", "aggressive"],
        "signal_threshold": ["baseline", "strict"],
        "timeframe": ["5m", "15m", "1h", "4h"],
        "position_split": ["simulation_only_single", "simulation_only_split_2"],
        "hold_duration": ["short", "medium"],
        "fee_slippage_assumption": ["maker_taker_baseline", "slippage_stress"],
    }
    experiment_pool = {
        "updated_at": now_iso(),
        "experiments": [
            {
                "experiment_id": "exp-btc-5m-dryrun-lifecycle-001",
                "pair": "BTC/USDT",
                "strategy": "QuantFabricSampleStrategy",
                "timeframe": "5m",
                "parameters": {"mode": "tech_verify"},
                "expected_evidence": ["config", "log", "db", "order_or_effective_no_signal_proof"],
                "result_status": status.get("dry_run_status", {}).get("dry_run_status", "waiting"),
                "promotion_decision": "waiting_for_order_lifecycle_or_effective_no_signal_proof",
            },
            {
                "experiment_id": "exp-eth-15m-backtest-matrix-001",
                "pair": "ETH/USDT",
                "strategy": "QuantFabricSampleStrategy",
                "timeframe": "15m",
                "parameters": {"matrix": "small"},
                "expected_evidence": ["backtest_result", "resource_cost", "failure_reason_if_partial"],
                "result_status": "candidate",
                "promotion_decision": "not_evaluated",
            },
        ],
    }
    authorization_pool = {
        "updated_at": now_iso(),
        "dry_run": {"status": "active_candidate", "auto_execute_level": 3},
        "live_small": {"status": "draft_not_active", "capital_limit": 0, "requires_evidence_gate": True},
        "live_scaled": {"status": "disabled"},
        "simulation_only": {"status": "active"},
    }
    capital_pool = {
        "updated_at": now_iso(),
        "current_capital": 0,
        "per_trade_limit": 0,
        "daily_loss_limit": 0,
        "max_open_trades": 0,
        "scale_up_candidate": False,
        "scale_down_candidate": False,
        "freeze_condition": ["missing_live_small_scope", "missing_order_lifecycle_evidence", "missing_stop_rule_evidence"],
        "note": "Capital gates are draft only. No live or capital expansion is enabled by this daemon.",
    }
    freqai_capability = {
        "updated_at": now_iso(),
        "status": "not_blocking_mainline",
        "checks": {
            "dependency_installed": "unknown",
            "data_sufficient": "partial",
            "config_present": "unknown",
            "handler_present": False,
            "minimal_capability_check": "not_run",
            "resources_sufficient": "likely_for_small_check",
        },
        "classification": "needs_engineering_organ_or_alternative_experiment",
        "alternative_flow": "RSI/BB/MA strategy diversity x pairs x timeframes x small parameter matrix",
    }
    docs = {
        "market_pool": market_pool,
        "strategy_pool": strategy_pool,
        "parameter_pool": parameter_pool,
        "experiment_pool": experiment_pool,
        "authorization_pool": authorization_pool,
        "capital_pool": capital_pool,
        "freqai_capability": freqai_capability,
    }
    for name, doc in docs.items():
        atomic_write_json(POOLS_DIR / f"{name}.json", doc)
    return docs


def summarize_pool(doc: dict[str, Any], key: str) -> dict[str, Any]:
    if key == "market_pool":
        return {
            "observation": len(doc.get("observation_pool", [])),
            "data": len(doc.get("data_pool", [])),
            "backtest": len(doc.get("backtest_pool", [])),
            "dry_run_candidates": len(doc.get("dry_run_candidate_pool", [])),
            "live_small_candidates": len(doc.get("live_small_candidate_pool", [])),
        }
    if key == "strategy_pool":
        return {
            "current": len(doc.get("current_strategies", [])),
            "candidates": len(doc.get("candidate_strategies", [])),
            "promoted": len(doc.get("promoted_strategies", [])),
            "downweighted": len(doc.get("downweighted_strategies", [])),
            "eliminated": len(doc.get("eliminated_strategies", [])),
        }
    if key == "experiment_pool":
        return {
            "total": len(doc.get("experiments", [])),
            "waiting": sum(1 for item in doc.get("experiments", []) if "waiting" in str(item.get("promotion_decision", ""))),
        }
    return {}


def resource_tight(resources: dict[str, Any]) -> bool:
    mem = resources.get("memory_percent")
    disk = resources.get("disk_percent")
    load1 = resources.get("load1")
    return bool((mem is not None and mem > 85) or (disk is not None and disk > 88) or (load1 is not None and load1 > 2.0))


def governance_signature_seen(signature: str, task_states: dict[str, dict[str, Any]], hours: int) -> bool:
    cutoff = now() - timedelta(hours=hours)
    for task in task_states.values():
        params = task.get("params") or {}
        if params.get("governance_signature") != signature:
            continue
        if task.get("status") in ACTIVE_STATUSES:
            return True
        ts = parse_ts(task.get("timestamp") or task.get("completed_at") or task.get("created_at"))
        if ts and ts >= cutoff:
            return True
    return False


def worker_supports(worker: dict[str, Any], task_type: str) -> bool:
    supported = set(worker.get("supported_task_types") or [])
    caps = set(worker.get("capabilities") or [])
    return task_type in supported or task_type in caps


def candidate_tasks(status: dict[str, Any]) -> list[dict[str, Any]]:
    workers = status["workers"]
    candidates: list[dict[str, Any]] = []
    def add(node: str, task_type: str, slug: str, layer: str, source_dimension: str, source_metric: str, trigger: str, params: dict[str, Any], evidence: list[str], mode: str = "light", score: dict[str, float] | None = None) -> None:
        worker = workers.get(node, {})
        if not worker.get("heartbeat_ok") or worker.get("current_task"):
            return
        if not worker_supports(worker, task_type) and not params.get("allow_upgrade_path"):
            return
        signature_fields = {
            "task_family": params.get("task_family") or task_type,
            "task_source": params.get("task_source") or "daemon",
            "pair": params.get("pair") or ",".join(params.get("pairs") or []),
            "timeframe": params.get("timeframe") or "",
            "strategy": params.get("strategy") or "QuantFabricSampleStrategy",
            "parameter_set": params.get("parameter_set_id") or params.get("parameter_set") or "",
            "timerange": params.get("timerange") or "",
            "worker_target": node,
            "priority": params.get("priority", 5),
            "authorization_scope_id": params.get("authorization_scope_id") or "scope-v2-mvp-default-draft-001",
        }
        signature = "qf:" + sha_short(json.dumps(signature_fields, ensure_ascii=False, sort_keys=True), 20)
        candidates.append({
            "node": node,
            "task_type": task_type,
            "slug": slug,
            "task_layer": layer,
            "source_dimension": source_dimension,
            "source_metric": source_metric,
            "trigger_reason": trigger,
            "params": dict(params, governance_signature=signature, governance_signature_fields=signature_fields, generated_by="self_operating_daemon", task_source=params.get("task_source") or "daemon"),
            "expected_evidence": evidence,
            "mode": mode,
            "expected_score_delta": score or {source_dimension: 0.1},
            "signature": signature,
        })

    freshness = status.get("freshness_alert") or {}
    freshness_checks = freshness.get("checks") or {}
    for node in WORKERS:
        check = freshness_checks.get(node) or {}
        age_hours = check.get("age_hours")
        degraded = str(check.get("status") or "").lower() in {"stale", "missing", "degraded"} or (
            isinstance(age_hours, (int, float)) and age_hours >= CONFIG["freshness"]["warning_age_hours"]
        )
        if degraded:
            add(
                node,
                "worker_evidence_freshness_probe",
                f"{node}-freshness-recovery",
                "repair_task",
                "evidence",
                "evidence_freshness",
                f"{node} evidence freshness DEGRADED -> restore local evidence line",
                {
                    "check_type": "freshness_degraded_recovery",
                    "freshness_age_hours": age_hours,
                    "freshness_status_before": check.get("status") or "unknown",
                    "latest_file": check.get("latest_file") or "",
                    "task_family": "worker_evidence_freshness_probe",
                    "parameter_set": f"freshness-{node}-{now().strftime('%Y%m%d%H')}",
                    "priority": 30,
                    "require_worker_version": CONFIG["freshness"]["probe_required_worker_version"],
                    "required_capabilities": ["worker_evidence_freshness_probe"],
                    "enforce_capabilities": True,
                    "task_min_survival_seconds": CONFIG["freshness"]["probe_task_min_survival_seconds"],
                    "task_source": "daemon",
                    "allow_upgrade_path": True,
                },
                ["worker_health_snapshot", "no_trade_process", "freshness_recovery"],
                score={"evidence": 0.2, "stability": 0.1, "evolution": 0.1},
            )

    add(
        "local-01",
        "freqtrade_dry_run_lifecycle",
        "dryrun-status-btc-5m",
        "money_task",
        "profitability",
        "dry_run_lifecycle",
        "dry-run gate needs order lifecycle or effective no-signal proof",
        {
            "action": "status",
            "strategy": "QuantFabricSampleStrategy",
            "pair": "BTC/USDT",
            "timeframe": "5m",
            "exchange": "binanceus",
            "mode": "tech_verify",
        },
        ["dry_run_status", "no_live_process_confirmed", "log_path", "db_path"],
    )
    add(
        "local-01",
        "freqtrade_list_strategies",
        "strategy-audit-current",
        "evidence_task",
        "evidence",
        "strategy_inventory",
        "worker idle converted to strategy/evidence audit",
        {"purpose": "strategy_inventory_for_promotion_elimination"},
        ["strategy_list", "freqtrade_version", "no_trade_process"],
    )
    add(
        "local-01",
        "freqtrade_basic_doctor",
        "local01-doctor-light",
        "repair_task",
        "stability",
        "worker_health",
        "keep light worker ready for dry-run evidence",
        {"purpose": "worker_readiness_before_dry_run"},
        ["freqtrade_version", "dirs_ok", "no_trade_process"],
    )
    add(
        "local-02",
        "freqtrade_download_sample_data",
        "eth-usdt-1h-30d-incremental",
        "evidence_task",
        "profitability",
        "market_data_gap",
        "ETH 1h data gap blocks backtest matrix",
        {
            "pair": "ETH/USDT",
            "timeframe": "1h",
            "days": 30,
            "endpoint_preference": "binance_vision",
            "split_mode": True,
            "incremental": True,
        },
        ["download_files", "endpoint_used", "candles_count", "file_hash"],
        mode="medium",
    )
    add(
        "local-02",
        "freqtrade_download_sample_data",
        "eth-usdt-4h-30d-incremental",
        "evidence_task",
        "profitability",
        "market_data_gap",
        "ETH 4h data gap blocks multi-timeframe coverage",
        {
            "pair": "ETH/USDT",
            "timeframe": "4h",
            "days": 30,
            "endpoint_preference": "binance_vision",
            "split_mode": True,
            "incremental": True,
        },
        ["download_files", "endpoint_used", "candles_count", "file_hash"],
        mode="medium",
    )
    add(
        "local-02",
        "freqtrade_min_backtest",
        "btc-usdt-5m-min-backtest",
        "growth_task",
        "profitability",
        "backtest_coverage",
        "convert idle heavy worker to small backtest coverage",
        {
            "pair": "BTC/USDT",
            "timeframe": "5m",
            "strategy": "QuantFabricSampleStrategy",
            "mode": "light",
        },
        ["backtest_result", "returncode", "no_trade_process"],
        mode="medium",
    )
    add(
        "local-02",
        "freqtrade_min_backtest",
        "eth-usdt-15m-min-backtest",
        "growth_task",
        "profitability",
        "backtest_coverage",
        "convert idle heavy worker to small ETH backtest coverage",
        {
            "pair": "ETH/USDT",
            "timeframe": "15m",
            "strategy": "QuantFabricSampleStrategy",
            "mode": "light",
        },
        ["backtest_result", "returncode", "no_trade_process"],
        mode="medium",
    )
    add(
        "local-02",
        "freqtrade_basic_doctor",
        "local02-resource-feedback",
        "repair_task",
        "stability",
        "resource_feedback",
        "periodic resource feedback for task weight control",
        {"purpose": "resource_feedback_for_dynamic_task_weight"},
        ["resource_snapshot", "freqtrade_version", "no_trade_process"],
    )
    return candidates


def create_task(candidate: dict[str, Any], task_states: dict[str, dict[str, Any]], generation_id: str) -> str | None:
    cfg = CONFIG["task_pool"]
    signature = candidate["signature"]
    if governance_signature_seen(signature, task_states, int(cfg["signature_cooldown_hours"])):
        return None
    slug = candidate["slug"].replace("_", "-").replace("/", "-")
    seq = 1
    date_tag = now().strftime("%Y%m%d%H%M")
    base = f"auto-{candidate['node']}-{slug}-{date_tag}"
    task_id = f"{base}-{seq:03d}"
    while task_id in task_states:
        seq += 1
        task_id = f"{base}-{seq:03d}"
    rec = {
        "event": "task_created",
        "timestamp": now_iso(),
        "created_at": now_iso(),
        "task_id": task_id,
        "target_node": candidate["node"],
        "task_type": candidate["task_type"],
        "mode": candidate["mode"],
        "status": "pending",
        "dispatch_policy": "self_operating_watermark",
        "generation_id": generation_id,
        "cycle_id": CONFIG["cycle_id"],
        "task_layer": candidate["task_layer"],
        "source_dimension": candidate["source_dimension"],
        "source_metric": candidate["source_metric"],
        "trigger_reason": candidate["trigger_reason"],
        "expected_evidence": candidate["expected_evidence"],
        "expected_score_delta": candidate["expected_score_delta"],
        "params": candidate["params"],
        "live_forbidden": True,
    }
    append_jsonl(TASKS, rec)
    append_jsonl(TASK_GENERATION, {
        "event": "task_generation_task_created",
        "timestamp": now_iso(),
        "cycle_id": CONFIG["cycle_id"],
        "generation_id": generation_id,
        "task_layer": candidate["task_layer"],
        "source_dimension": candidate["source_dimension"],
        "source_metric": candidate["source_metric"],
        "trigger_reason": candidate["trigger_reason"],
        "target_node": candidate["node"],
        "task_type": candidate["task_type"],
        "created_task_id": task_id,
        "expected_evidence": candidate["expected_evidence"],
        "expected_score_delta": candidate["expected_score_delta"],
        "governance_signature": signature,
        "generated_by": "self_operating_daemon",
    })
    task_states[task_id] = rec
    return task_id


def generate_tasks_if_needed(status: dict[str, Any], state: dict[str, Any]) -> list[str]:
    summary = status["task_summary"]
    cfg = CONFIG["task_pool"]
    resources = status["resources"]
    if resource_tight(resources):
        return []
    if int(summary.get("pending_manual") or 0) or int(summary.get("pending_experiment") or 0):
        state["last_generation_skip_reason"] = "manual_or_experiment_pending_has_priority"
        return []
    active_count = int(summary.get("active_count") or 0)
    if active_count >= int(cfg["minimum_pending"]):
        return []
    task_states = status["task_states"]
    candidates = candidate_tasks(status)
    generation_id = f"daemon-gen-{now().strftime('%Y%m%dT%H%M%SZ')}-{sha_short(str(active_count) + now_iso(), 6)}"
    max_new = min(int(cfg["target_pending_min"]) - active_count, int(cfg["max_new_tasks_per_generation"]))
    created: list[str] = []
    for candidate in candidates:
        if len(created) >= max_new:
            break
        task_id = create_task(candidate, task_states, generation_id)
        if task_id:
            created.append(task_id)
    if created:
        state["last_task_generation_at"] = now_iso()
        state["last_task_generation_id"] = generation_id
        state["last_created_task_ids"] = created
    return created


def observe_failure_patterns() -> list[str]:
    rows = read_jsonl(RESULTS, tail=1000)
    known = {row.get("pattern_id") for row in read_jsonl(FAILURE_PATTERNS, tail=5000)}
    added: list[str] = []
    for row in rows:
        status = str(row.get("status") or "").lower()
        if status not in {"failed", "partial"}:
            continue
        task_id = row.get("task_id") or ""
        summary = str(row.get("summary") or row.get("failure_reason") or status)[:160]
        pattern_id = "observed_" + sha_short(f"{task_id}|{status}|{summary}", 16)
        if pattern_id in known:
            continue
        rec = {
            "event": "failure_pattern_observed",
            "created_at": now_iso(),
            "pattern_id": pattern_id,
            "root_version": "V2.0",
            "source_status": status,
            "source_task_id": task_id,
            "description": summary,
            "task_layer": "repair_task" if status == "failed" else "evidence_task",
            "immunity_rule": "split task, preserve outbox/evidence-first retry, avoid strategy judgment until evidence is complete",
            "detected_by": "self_operating_daemon",
        }
        append_jsonl(FAILURE_PATTERNS, rec)
        known.add(pattern_id)
        added.append(pattern_id)
    return added


def build_worker_utilization(status: dict[str, Any]) -> list[dict[str, Any]]:
    cutoff = now() - timedelta(minutes=15)
    hb_rows = read_jsonl(HEARTBEATS, tail=5000)
    result_rows = read_jsonl(RESULTS, tail=2000)
    evidence_rows = read_jsonl(EVIDENCE, tail=3000)
    records = []
    for node_id in WORKERS:
        rows = []
        for row in hb_rows:
            if row.get("node_id") != node_id:
                continue
            ts = parse_ts(row.get("timestamp") or row.get("last_seen"))
            if ts and ts >= cutoff:
                rows.append(row)
        total = len(rows)
        busy = sum(1 for row in rows if row.get("current_task"))
        blocked = sum(1 for row in rows if str(row.get("status") or "").lower() == "blocked")
        idle = max(0, total - busy - blocked)
        completed = 0
        evid = 0
        for row in result_rows:
            if row.get("node_id") != node_id:
                continue
            ts = parse_ts(row.get("timestamp") or row.get("completed_at"))
            if ts and ts >= cutoff and row.get("status") in {"success", "completed"}:
                completed += 1
        for row in evidence_rows:
            if row.get("node_id") != node_id:
                continue
            ts = parse_ts(row.get("timestamp"))
            if ts and ts >= cutoff:
                evid += 1
        latest = status["workers"].get(node_id, {})
        rec = {
            "event": "worker_utilization_window",
            "generated_at": now_iso(),
            "node_id": node_id,
            "window_minutes": 15,
            "heartbeat_count": total,
            "idle_ratio": round(idle / total, 3) if total else 0,
            "busy_ratio": round(busy / total, 3) if total else 0,
            "blocked_ratio": round(blocked / total, 3) if total else 0,
            "active_seconds": int(900 * (busy / total)) if total else 0,
            "idle_seconds": int(900 * (idle / total)) if total else 0,
            "blocked_seconds": int(900 * (blocked / total)) if total else 0,
            "tasks_completed": completed,
            "evidence_count": evid,
            "latest_current_task": latest.get("current_task") or "",
            "latest_status": latest.get("status") or latest.get("current_mode") or "",
            "latest_worker_version": latest.get("worker_version") or "",
            "growth_trigger": bool(total and idle / total > 0.6),
            "task_weight_signal": "too_light_or_idle" if total and idle / total > 0.6 else ("blocked" if blocked else "balanced"),
            "recommended_layer": "money_task" if node_id == "local-01" else "growth_task",
        }
        append_jsonl(WORKER_UTILIZATION, rec)
        records.append(rec)
    return records


def live_small_readiness(snapshot: dict[str, Any]) -> dict[str, Any]:
    dry = snapshot.get("dry_run_status") or {}
    has_order_or_proof = bool(dry.get("simulated_orders_count") or dry.get("closed_trades") or dry.get("effective_no_signal_proof"))
    blockers = []
    if not has_order_or_proof:
        blockers.append("missing_dry_run_order_lifecycle_or_effective_no_signal_proof")
    blockers.append("authorization_scope_live_small_not_active")
    blockers.append("capital_limits_are_zero")
    return {
        "status": "not_ready",
        "ready": False,
        "authorization_scope_id": "scope-v2-mvp-default-draft-001",
        "blockers": blockers,
        "next_action": "continue dry-run evidence and backtest matrix; generate拍板项 only after evidence gates are satisfied",
        "no_live_started_by_daemon": True,
    }


def collect_status() -> dict[str, Any]:
    snapshot = read_json(SNAPSHOT, {}) or {}
    freshness_alert = read_json(FRESHNESS_ALERT, {}) or {}
    states = latest_task_states()
    workers = {node: latest_worker(node) for node in WORKERS}
    scores, delta = latest_scores(snapshot)
    resources = system_resources()
    summary = task_summary(states)
    failure_rows = read_jsonl(FAILURE_PATTERNS, tail=5000)
    learned = len({row.get("pattern_id") or row.get("pattern_name") for row in failure_rows if row.get("pattern_id") or row.get("pattern_name")})
    active_incidents = recent_status_count(RESULTS, {"failed", "partial"}, hours=24)
    return {
        "generated_at": now_iso(),
        "snapshot": snapshot,
        "task_states": states,
        "task_summary": summary,
        "workers": workers,
        "resources": resources,
        "five_dimension_scores": scores,
        "five_dimension_score_delta": delta,
        "cloud_hub_status": {
            "cloud_hub_api": service_status("cloud-hub-api"),
            "hermes_gateway": service_status("hermes-gateway-cloud-hub"),
            "self_operating_daemon": service_status("quant-fabric-self-operating-daemon"),
            "hostname": os.uname().nodename,
        },
        "dry_run_status": snapshot.get("dry_run_status") or {},
        "freshness_alert": freshness_alert,
        "active_incidents_count": active_incidents,
        "learned_failure_patterns_count": learned,
    }


def update_dashboard_snapshot(status: dict[str, Any], pools: dict[str, Any], created_tasks: list[str], utilization: list[dict[str, Any]]) -> None:
    snapshot = dict(status["snapshot"])
    live_snapshot = read_json(LIVE_SNAPSHOT, {}) or {}
    next_cycle = now() + timedelta(seconds=CONFIG["status_interval_seconds"])
    workers = status["workers"]
    task_summary_data = status["task_summary"]
    current_growth_task = created_tasks[0] if created_tasks else ""
    snapshot.update({
        "generated_at": now_iso(),
        "data_source_timestamp": now_iso(),
        "daemon_status": "running",
        "daemon_last_heartbeat": now_iso(),
        "daemon_next_cycle": next_cycle.isoformat(),
        "daemon_cycle_id": CONFIG["cycle_id"],
        "daemon_layers": {
            "status_60s": "active_no_model",
            "decision_5m": "active_rules_only",
            "task_generation_10_15m": "active_rules_only",
            "strategy_experiment_30_60m": "planned_worker_compute",
            "snapshot_1_3h": "template_summary",
            "daily_review": "model_allowed_not_required",
        },
        "worker_idle_reason": {
            node: (
                "current_task_present" if workers[node].get("current_task") else
                ("heartbeat_stale" if not workers[node].get("heartbeat_ok") else "task_pool_waiting_or_ready_for_growth")
            )
            for node in WORKERS
        },
        "current_growth_task": current_growth_task or "waiting",
        "active_incidents_count": status["active_incidents_count"],
        "learned_failure_patterns_count": status["learned_failure_patterns_count"],
        "task_pool_watermark": {
            **CONFIG["task_pool"],
            "current_active": task_summary_data.get("active_count", 0),
            "current_pending": task_summary_data.get("pending", 0),
            "current_running": task_summary_data.get("running", 0),
            "resource_tight": resource_tight(status["resources"]),
            "last_created_task_ids": created_tasks,
            "pending_manual": task_summary_data.get("pending_manual", 0),
            "pending_daemon": task_summary_data.get("pending_daemon", 0),
            "pending_experiment": task_summary_data.get("pending_experiment", 0),
            "blocked_by_signature_count": task_summary_data.get("blocked_by_signature_count", 0),
        },
        "evidence_freshness": status.get("freshness_alert") or {},
        "freshness_recovery": {
            "status": (status.get("freshness_alert") or {}).get("aggregate_severity") or (status.get("freshness_alert") or {}).get("status") or "unknown",
            "checks": (status.get("freshness_alert") or {}).get("checks") or {},
            "auto_recovery_task_type": "worker_evidence_freshness_probe",
            "task_min_survival_seconds": CONFIG["freshness"]["probe_task_min_survival_seconds"],
            "required_worker_version": CONFIG["freshness"]["probe_required_worker_version"],
            "last_created_task_ids": [tid for tid in created_tasks if "freshness" in tid],
        },
        "pending_manual_tasks": task_summary_data.get("pending_manual", 0),
        "pending_daemon_tasks": task_summary_data.get("pending_daemon", 0),
        "pending_experiment_tasks": task_summary_data.get("pending_experiment", 0),
        "blocked_by_signature_count": task_summary_data.get("blocked_by_signature_count", 0),
        "five_dimension_score_delta": status["five_dimension_score_delta"],
        "five_dimension_scores": status["five_dimension_scores"] or snapshot.get("five_dimension_scores") or {},
        "live_small_readiness": live_small_readiness(snapshot),
        "live_snapshot": live_snapshot,
        "live_snapshot_path": str(LIVE_SNAPSHOT),
        "live_snapshot_generated_at": live_snapshot.get("generated_at", ""),
        "daily_report_realtime_source": "live_snapshot.json",
        "market_pool_summary": summarize_pool(pools["market_pool"], "market_pool"),
        "strategy_pool_summary": summarize_pool(pools["strategy_pool"], "strategy_pool"),
        "experiment_pool_summary": summarize_pool(pools["experiment_pool"], "experiment_pool"),
        "capital_scale_candidate": {
            "candidate": False,
            "reason": "capital gates are draft; missing live_small evidence chain",
            "authorization_scope": "scope-v2-mvp-default-draft-001",
        },
        "resource_request_candidate": {
            "candidate": False,
            "reason": "current resources are sufficient for lightweight daemon and small worker tasks",
        },
        "self_operating_daemon_report": str(REPORT_PATH),
        "worker_utilization_latest": utilization,
    })
    atomic_write_json(SNAPSHOT, snapshot, 0o644)


def update_continuity(status: dict[str, Any], created_tasks: list[str]) -> None:
    workers = status["workers"]
    summary = status["task_summary"]
    scores = status["five_dimension_scores"]
    ts = now_iso()
    continuity = f"""# 分布式量化协作组连续上下文包 V1

生成时间: {ts}
主根包: `/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v2.txt`
当前阶段: V2.0 自组织运营 daemon MVP 已落地，daemon 主循环负责状态观察、轻裁决、任务水位、池化闭环与 dashboard snapshot；cron 仅做 watchdog。

## 当前 Worker

| 节点 | 版本 | current_task | heartbeat | package_hash |
|---|---|---|---|---|
| local-01 | {workers['local-01'].get('worker_version', 'N/A')} | {workers['local-01'].get('current_task') or ''} | {'正常' if workers['local-01'].get('heartbeat_ok') else '异常'} | {str(workers['local-01'].get('package_hash') or '')[:12]} |
| local-02 | {workers['local-02'].get('worker_version', 'N/A')} | {workers['local-02'].get('current_task') or ''} | {'正常' if workers['local-02'].get('heartbeat_ok') else '异常'} | {str(workers['local-02'].get('package_hash') or '')[:12]} |

## 任务池

- pending: {summary.get('pending', 0)}
- claimed: {summary.get('claimed', 0)}
- running: {summary.get('running', 0)}
- completed: {summary.get('completed', 0)}
- 本轮 daemon 生成任务: {', '.join(created_tasks) if created_tasks else '无新增，等待下一水位周期'}

## 五维评分

```json
{json.dumps(scores, ensure_ascii=False, indent=2)}
```

## 当前卡点

- dry-run 仍需订单生命周期或有效无信号证明。
- live_small 授权域仍为 draft / simulation_only，capital_limit=0。
- FreqAI 不阻塞主线，先走 RSI / BB / MA 替代实验矩阵。

## 下一步

1. daemon 按水位持续生成 repair / evidence / growth / money / scale 五维正向任务。
2. local-01 优先 dry-run evidence、策略审计、回测解析。
3. local-02 优先数据补齐、多周期回测、小参数矩阵。
4. dashboard_public_snapshot 持续显示 daemon / pool / live_small 状态。

## 关键报告

- `/opt/quant-fabric/04_reports/cloud-hub-01_self_operating_daemon_mvp_001.md`
"""
    atomic_write_text(ROOT_SEED / "project_continuity_pack_v1.md", continuity, 0o644)

    current = f"""# cloud-hub-01 当前状态

**更新时间**: {ts}
**根包**: V2.0 五维进攻授权版
**daemon**: self_operating_daemon 已作为主循环运行
**cron**: watchdog，不再作为主任务生成器
**五维**: {json.dumps(scores, ensure_ascii=False)}

## 运行概览

| 项目 | 状态 |
|---|---|
| cloud-hub-api | {status['cloud_hub_status'].get('cloud_hub_api')} |
| Hermes Gateway | {status['cloud_hub_status'].get('hermes_gateway')} |
| local-01 | {'heartbeat 正常' if workers['local-01'].get('heartbeat_ok') else 'heartbeat 异常'} / {workers['local-01'].get('worker_version', 'N/A')} |
| local-02 | {'heartbeat 正常' if workers['local-02'].get('heartbeat_ok') else 'heartbeat 异常'} / {workers['local-02'].get('worker_version', 'N/A')} |
| pending/running | {summary.get('pending', 0)} / {summary.get('running', 0)} |
| live | 未启动 |

## 当前卡点

- dry-run 需要继续形成订单生命周期或有效无信号证明。
- live_small 仍需证据阀门、资金阀门、停机/回滚机制全部归位后再进入授权域。

## 本轮 daemon 动作

{chr(10).join('- ' + tid for tid in created_tasks) if created_tasks else '- 本轮未新增任务，水位/去重规则生效。'}
"""
    atomic_write_text(REPORTS / "current_status.md", current, 0o644)

    next_actions = f"""# cloud-hub-01 下一步动作

**更新时间**: {ts}
**主循环**: self_operating_daemon

## 近期动作

1. 保持 daemon 60 秒状态层运行。
2. pending 低于 {CONFIG['task_pool']['minimum_pending']} 且 worker 健康时，补充五维正向任务。
3. local-01: dry-run 状态/证据、策略盘点、Freqtrade doctor。
4. local-02: ETH/BTC 数据缺口、多周期回测、小矩阵实验。
5. dashboard_public_snapshot 继续给驾驶舱提供小 JSON。

## live_small

当前仅维护授权域草案和 readiness，不启动 live，不配置新交易密钥。

## 资源

当前资源评估: {'偏紧，daemon 将降频/少派任务' if resource_tight(status['resources']) else '可支撑轻量 daemon 和小批量 worker 任务'}。
"""
    atomic_write_text(REPORTS / "next_actions.md", next_actions, 0o644)

    latest_pack = f"""分布式量化协作组连续包 latest
生成时间: {ts}
当前阶段: V2.0 self_operating_daemon MVP 主循环已落地。
当前卡点: dry-run 订单生命周期/有效无信号证明；live_small 仍为草案授权域。
五维评分: {json.dumps(scores, ensure_ascii=False)}
任务池: pending={summary.get('pending', 0)}, running={summary.get('running', 0)}, completed={summary.get('completed', 0)}
local-01: version={workers['local-01'].get('worker_version', 'N/A')}, heartbeat={'ok' if workers['local-01'].get('heartbeat_ok') else 'stale'}, current_task={workers['local-01'].get('current_task') or ''}
local-02: version={workers['local-02'].get('worker_version', 'N/A')}, heartbeat={'ok' if workers['local-02'].get('heartbeat_ok') else 'stale'}, current_task={workers['local-02'].get('current_task') or ''}
报告: /opt/quant-fabric/04_reports/cloud-hub-01_self_operating_daemon_mvp_001.md
"""
    atomic_write_text(REPORTS / "project_continuity_pack_for_chat_latest.txt", latest_pack, 0o644)


def write_report(status: dict[str, Any], created_tasks: list[str], pools: dict[str, Any], utilization: list[dict[str, Any]]) -> None:
    summary = status["task_summary"]
    workers = status["workers"]
    scores = status["five_dimension_scores"]
    content = f"""# cloud-hub-01 self_operating_daemon MVP 001

生成时间: {now_iso()}

## 结论

self_operating_daemon 已实现为规则引擎 + 状态机 + 轻量循环。daemon 是主循环，cron 仅做 watchdog。高频状态层和任务生成层不调用大模型；没有模型额度时 daemon 仍可运行。

## 调度分层

| 层 | 频率 | 模型策略 | 职责 |
|---|---:|---|---|
| 状态层 | 60 秒 | 不调用 | cloud-hub、worker、dry-run、任务池、资源、incident |
| 轻裁决层 | 5 分钟 | 不调用 | idle、低水位、dashboard 过期、自愈复发 |
| task_generation | 10-15 分钟 | 规则优先 | 生成五维正向任务 |
| 策略实验 | 30-60 分钟 | worker/Freqtrade 为主 | 多币种、多周期、参数小矩阵 |
| 阶段快照 | 1-3 小时 | 可选模板摘要 | 五维阶段快照 |
| 每日复盘 | 每日 | 强模型可选 | 策略池、授权域、资金阀门、扩展建议 |

## 任务池水位

- minimum_pending: {CONFIG['task_pool']['minimum_pending']}
- target_pending: {CONFIG['task_pool']['target_pending_min']} - {CONFIG['task_pool']['target_pending_max']}
- max_new_tasks_per_generation: {CONFIG['task_pool']['max_new_tasks_per_generation']}
- 当前 pending: {summary.get('pending', 0)}
- 当前 running: {summary.get('running', 0)}
- 当前 completed: {summary.get('completed', 0)}
- 本轮新增: {', '.join(created_tasks) if created_tasks else '无'}

## Worker 状态

| 节点 | version | heartbeat | current_task | idle_reason |
|---|---|---|---|---|
| local-01 | {workers['local-01'].get('worker_version', 'N/A')} | {'ok' if workers['local-01'].get('heartbeat_ok') else 'stale'} | {workers['local-01'].get('current_task') or ''} | {'current_task_present' if workers['local-01'].get('current_task') else 'task_pool_waiting_or_ready_for_growth'} |
| local-02 | {workers['local-02'].get('worker_version', 'N/A')} | {'ok' if workers['local-02'].get('heartbeat_ok') else 'stale'} | {workers['local-02'].get('current_task') or ''} | {'current_task_present' if workers['local-02'].get('current_task') else 'task_pool_waiting_or_ready_for_growth'} |

## 池化闭环

- market_pool: {json.dumps(summarize_pool(pools['market_pool'], 'market_pool'), ensure_ascii=False)}
- strategy_pool: {json.dumps(summarize_pool(pools['strategy_pool'], 'strategy_pool'), ensure_ascii=False)}
- experiment_pool: {json.dumps(summarize_pool(pools['experiment_pool'], 'experiment_pool'), ensure_ascii=False)}
- authorization_pool: dry_run active_candidate / live_small draft_not_active / live_scaled disabled
- capital_pool: capital_limit=0, scale_up_candidate=false

## FreqAI

FreqAI capability 自检已固化为 pool 状态，不阻塞主线。未具备完整 handler 前，使用 RSI / BB / MA 策略多样化 × 多标的 × 多周期 × 参数小矩阵替代流。

## live_small

live_small authorization_scope 持续维护为草案状态。daemon 不启动 live，不配置新交易密钥，不扩资金。证据足够时生成 readiness 与拍板项；超授权域再交明山。

## dashboard_public_snapshot

已新增 daemon_status、daemon_last_heartbeat、daemon_next_cycle、worker_idle_reason、current_growth_task、active_incidents_count、learned_failure_patterns_count、task_pool_watermark、five_dimension_score_delta、live_small_readiness、market/strategy/experiment/capital/resource 字段。

## 五维评分

```json
{json.dumps(scores, ensure_ascii=False, indent=2)}
```

## failure_patterns / self_immunity

已从 failed / partial 结果自动沉淀 failure_pattern；已保留 state_reset、stale current_task、install 幂等、API 451、Vision 路径、handler missing、outbox/retry、旧任务抢占、self_update cascade 等既有免疫资产。

## Watchdog

cron 只检查 daemon heartbeat 是否过期，必要时记录 failure_pattern 并 restart systemd service，不负责生成主任务。

## 排队但不阻塞的工程器官

1. FreqAI 专用 handler 与最小 capability worker task。
2. account / market / risk / pnl / connectivity 快照体系。
3. live_small readiness 自动报告到 authorization_scope 拍板项。
4. evidence inbox 自瘦身与大文件归档索引。
"""
    atomic_write_text(REPORT_PATH, content, 0o644)


def write_heartbeat(status: dict[str, Any]) -> None:
    hb = {
        "event": "self_operating_daemon_heartbeat",
        "timestamp": now_iso(),
        "daemon_status": "running",
        "cycle_id": CONFIG["cycle_id"],
        "pid": os.getpid(),
        "next_cycle": (now() + timedelta(seconds=CONFIG["status_interval_seconds"])).isoformat(),
        "task_summary": {k: status["task_summary"].get(k) for k in ("pending", "claimed", "running", "completed", "failed", "partial", "active_count")},
        "workers": {
            node: {
                "heartbeat_ok": status["workers"][node].get("heartbeat_ok"),
                "worker_version": status["workers"][node].get("worker_version"),
                "current_task": status["workers"][node].get("current_task") or "",
            }
            for node in WORKERS
        },
    }
    atomic_write_json(HEARTBEAT_PATH, hb, 0o644)
    append_jsonl(HEARTBEAT_LEDGER, hb)


def append_five_dimension_metric(status: dict[str, Any]) -> None:
    scores = status.get("five_dimension_scores") or {}
    if not scores:
        return
    append_jsonl(FIVE_DIMENSION_METRICS, {
        "event": "five_dimension_metrics",
        "generated_at": now_iso(),
        "cycle_id": CONFIG["cycle_id"],
        "root_version": "V2.0",
        "source": "self_operating_daemon_snapshot_layer",
        "scores": scores,
        "delta": status.get("five_dimension_score_delta") or {},
        "evidence_sources": [
            {
                "metric": "self_operating_daemon_mvp",
                "path": str(REPORT_PATH),
                "task_id": "",
            }
        ],
        "automation_level": 3,
        "authorization_scope": "scope-v2-mvp-default-draft-001",
    })


def load_state() -> dict[str, Any]:
    state = read_json(STATE_PATH, {}) or {}
    state.setdefault("started_at", now_iso())
    state.setdefault("loops", 0)
    return state


def save_state(state: dict[str, Any]) -> None:
    atomic_write_json(STATE_PATH, state, 0o644)


def due(state: dict[str, Any], key: str, interval: int, force: bool = False) -> bool:
    if force:
        return True
    last = parse_ts(state.get(key))
    if not last:
        return True
    return (now() - last).total_seconds() >= interval


def run_cycle(force_generation: bool = False) -> dict[str, Any]:
    ensure_dirs()
    state = load_state()
    state["loops"] = int(state.get("loops", 0)) + 1
    status = collect_status()
    created_tasks: list[str] = []
    if due(state, "last_decision_at", CONFIG["decision_interval_seconds"]):
        state["last_decision_at"] = now_iso()
    snapshot_due = due(state, "last_snapshot_at", CONFIG["snapshot_interval_seconds"])
    if due(state, "last_task_generation_at", CONFIG["task_generation_interval_seconds"], force=force_generation):
        created_tasks = generate_tasks_if_needed(status, state)
        state.setdefault("last_task_generation_at", now_iso())
    if due(state, "last_experiment_at", CONFIG["experiment_interval_seconds"]):
        state["last_experiment_at"] = now_iso()
    if snapshot_due:
        state["last_snapshot_at"] = now_iso()
    observed_patterns = observe_failure_patterns()
    if observed_patterns:
        state["last_failure_patterns_observed"] = observed_patterns[-10:]
    utilization = build_worker_utilization(status)
    pools = pool_documents(status)
    # Refresh status after task creation so counts reflect this cycle.
    status = collect_status()
    collect_live_snapshot(status)
    update_dashboard_snapshot(status, pools, created_tasks, utilization)
    update_continuity(status, created_tasks)
    write_report(status, created_tasks, pools, utilization)
    if snapshot_due:
        append_five_dimension_metric(status)
    write_heartbeat(status)
    state["last_heartbeat_at"] = now_iso()
    state["last_cycle_at"] = now_iso()
    save_state(state)
    return {"status": status, "created_tasks": created_tasks, "pools": pools, "utilization": utilization}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    parser.add_argument("--force-generation", action="store_true", help="force the task generation layer this cycle")
    args = parser.parse_args()
    ensure_dirs()
    if args.once:
        run_cycle(force_generation=args.force_generation)
        return 0
    while True:
        try:
            run_cycle()
        except Exception as exc:  # keep daemon alive, leave evidence in logs.
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            with (LOG_DIR / "daemon_errors.log").open("a", encoding="utf-8") as fh:
                fh.write(f"{now_iso()} ERROR {exc!r}\n")
        time.sleep(CONFIG["status_interval_seconds"])


if __name__ == "__main__":
    raise SystemExit(main())
