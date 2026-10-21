#!/usr/bin/env python3
"""Quant Fabric self-operating daemon MVP.

This daemon is intentionally a small rules engine.  It keeps the system moving
from ledgers and lightweight snapshots, and it does not call a model in the hot
path.
"""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import shutil
import sqlite3
import subprocess
import time
from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from capacity_guard import current_policy as capacity_policy
from typing import Any
from urllib.request import Request, urlopen

from jsonl_safe_reader import iter_jsonl_stream, read_jsonl_tail
from worker_dispatch_gate import evaluate_worker_dispatch
from safe_task_ingestion import ingest_tasks


ROOT = Path("/opt/quant-fabric")
sys.path.insert(0, str(ROOT / "10_scripts"))
sys.path.insert(0, str(ROOT / "06_services" / "cloud-hub-api"))
from topology_policy import active_worker_nodes, retired_worker_nodes  # noqa: E402

try:
    from main import reconcile_task_states as canonical_reconcile_task_states  # noqa: E402
except Exception:  # API dependencies must not stop the daemon's status loop.
    canonical_reconcile_task_states = None

ROOT_SEED = ROOT / "00_root_seed"
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
LEGACY_TASKS = ROOT / "02_tasks" / "tasks.jsonl"
READ_LEGACY_TASKS = os.environ.get("QF_READ_LEGACY_TASKS", "0") == "1"
TASKS = LEDGERS / "tasks.jsonl"
RESULTS = LEDGERS / "results.jsonl"
EVIDENCE = LEDGERS / "evidence_index.jsonl"
HEARTBEATS = LEDGERS / "heartbeats.jsonl"
NODES = LEDGERS / "nodes.jsonl"
TASK_GENERATION = LEDGERS / "task_generation.jsonl"
WORKER_UTILIZATION = LEDGERS / "worker_utilization.jsonl"
WORKER_UTILIZATION_LATEST = REPORTS / "worker_utilization_latest.json"
FAILURE_PATTERNS = LEDGERS / "failure_patterns.jsonl"
FIVE_DIMENSION_METRICS = LEDGERS / "five_dimension_metrics.jsonl"
AUTH_SCOPES = LEDGERS / "authorization_scopes.jsonl"
SELF_AUDIT_LEDGER = LEDGERS / "self_audit_organs.jsonl"
SELF_AUDIT_ACTIONS = LEDGERS / "self_audit_actions.jsonl"
SELF_AUDIT_ALERTS = LEDGERS / "self_audit_alerts.jsonl"
FIVE_DIMENSION_SELF_QUESTION = LEDGERS / "five_dimension_self_question.jsonl"
FIVE_DIMENSION_SELF_QUESTION_LATEST = REPORTS / "five_dimension_self_question_latest.json"
DAEMON_DIR = LEDGERS / "self_operating_daemon"
POOLS_DIR = LEDGERS / "pools"
SNAPSHOT = REPORTS / "dashboard_public_snapshot.json"
LIVE_SNAPSHOT = REPORTS / "live_snapshot.json"
FRESHNESS_ALERT = REPORTS / "freshness_alert.json"
SELF_AUDIT_SNAPSHOT = REPORTS / "self_audit_organs_snapshot.json"
SELF_AUDIT_COMPACT_LATEST = REPORTS / "self_audit_organs_compact_latest.json"
CURRENT_ROOT_PACKAGE = ROOT_SEED / "current_root_package.json"
V81_INFORMATION_GAIN_LATEST = REPORTS / "v81_information_gain_latest.json"
LOG_DIR = ROOT / "05_logs" / "self_operating_daemon"
STATE_PATH = DAEMON_DIR / "state.json"
LOW_CHURN_STATE_PATH = DAEMON_DIR / "low_churn_event_state.json"
HEARTBEAT_PATH = DAEMON_DIR / "heartbeat.json"
HEARTBEAT_LEDGER = DAEMON_DIR / "heartbeat.jsonl"
STATUS_PATH = REPORTS / "self_operating_daemon_status.json"
REPORT_PATH = REPORTS / "cloud-hub-01_self_operating_daemon_mvp_001.md"
SELF_AUDIT_REPORT_PATH = REPORTS / "cloud-hub-01_self_audit_organs_001.md"
STRATEGY_SCHEDULER = LEDGERS / "strategy_scheduler.json"
ASSET_HOT_LANE_STATE = LEDGERS / "asset_hot_lane_state.json"
L02_CAPABILITY_LEDGER = LEDGERS / "l02_capability_ledger.json"
LATEST_NODE_STATE = LEDGERS / "latest_node_state.json"
WORKER_UPGRADE_INTERVENTION_STATE = LEDGERS / "worker_upgrade_intervention_state.json"
DURABLE_WORKER_AUTONOMY_STATE = LEDGERS / "durable_worker_autonomy_state.json"
TERMINAL_STATUSES = {"completed", "accepted", "failed", "superseded", "stale", "stale_claim", "need_worker_upgrade", "archived"}
ACTIVE_STATUSES = {"pending", "claimed", "running"}
WORKERS = active_worker_nodes(ROOT)
RETIRED_WORKERS = retired_worker_nodes(ROOT)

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
        "max_new_tasks_per_generation": 6,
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

# These probes belonged to a retired Windows disk-migration experiment.  They
# add no BNB evidence and previously produced false negatives beside healthy
# dry-run sessions.  Keep the names explicit for audit, but never dispatch
# them from the V5 HOT factory.
COLD_DISABLED_PURPOSES = {
    "d_disk_migration_probe_and_validate",
}
DAEMON_MAINTENANCE_TASK_TYPES = {
    "worker_evidence_freshness_probe",
    "freqtrade_basic_doctor",
    "freqtrade_list_strategies",
}


def root_package_manifest() -> dict[str, Any]:
    manifest = read_json(CURRENT_ROOT_PACKAGE, {}) or {}
    version = manifest.get("current_root_package_version") or "V2.0"
    path = manifest.get("path") or str(ROOT_SEED / "distributed_quant_self_operating_root_v2.txt")
    title = manifest.get("current_root_package_title") or f"分布式量化协作组｜自组织运营根包 {version}"
    return {
        "version": version,
        "path": path,
        "title": title,
        "sha256": manifest.get("sha256") or "",
        "line_count": manifest.get("line_count") or 0,
        "landed_at": (
            manifest.get("activated_at")
            or manifest.get("landed_at")
            or manifest.get("updated_at")
            or ""
        ),
        "archive_path": (
            manifest.get("previous_root_archive_path")
            or manifest.get("old_v5_archive_path")
            or manifest.get("old_v4_archive_path")
            or manifest.get("v2_archive_path")
            or ""
        ),
        "v2_archive_path": manifest.get("v2_archive_path") or "",
        "boundary": manifest.get("boundary") or "root package is operating constitution, not task dispatch or live_small authorization",
        "live_small_default": manifest.get("live_small_default") or "NOT_READY_UNTIL_READINESS_AND_AUTHORIZATION_GATES_PASS",
    }


def active_root_supports_task_owner_contract() -> bool:
    return root_package_manifest()["version"].upper().startswith(("V7", "V8", "V9"))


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


def active_asset_hot_lane() -> dict[str, Any]:
    state = read_json(ASSET_HOT_LANE_STATE, {}) or {}
    if not isinstance(state, dict) or not state.get("active"):
        return {}
    expires = parse_ts(state.get("expires_at"))
    if expires and expires <= now():
        return {}
    return state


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


def read_jsonl(
    path: Path,
    tail: int | None = None,
    max_tail_bytes: int = 16 * 1024 * 1024,
) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    if tail:
        return read_jsonl_tail(
            path,
            limit=tail,
            max_bytes=max_tail_bytes,
            include_recovered=False,
        )["records"]
    return list(iter_jsonl_stream(path, include_recovered=False))


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True, default=json_default) + "\n")
        fcntl.flock(lock, fcntl.LOCK_UN)


def append_jsonl_on_change(
    path: Path,
    record: dict[str, Any],
    *,
    state_key: str,
    stable_payload: dict[str, Any],
    min_interval_seconds: int = 900,
) -> bool:
    """Append semantic changes immediately and stable heartbeats periodically."""
    state = read_json(LOW_CHURN_STATE_PATH, {}) or {}
    if not isinstance(state, dict):
        state = {}
    previous = state.get(state_key) or {}
    fingerprint = hashlib.sha256(
        json.dumps(
            stable_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=json_default,
        ).encode("utf-8")
    ).hexdigest()
    last_appended = parse_ts(previous.get("last_appended_at"))
    interval_due = bool(
        not last_appended
        or (now() - last_appended).total_seconds() >= min_interval_seconds
    )
    if fingerprint == previous.get("fingerprint") and not interval_due:
        return False
    append_jsonl(path, record)
    state[state_key] = {
        "fingerprint": fingerprint,
        "last_appended_at": now_iso(),
        "min_interval_seconds": min_interval_seconds,
    }
    atomic_write_json(LOW_CHURN_STATE_PATH, state, 0o644)
    return True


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
    if READ_LEGACY_TASKS and LEGACY_TASKS.exists():
        rows.extend(read_jsonl(LEGACY_TASKS))
    rows.extend(read_jsonl(TASKS))
    return rows


def latest_task_states() -> dict[str, dict[str, Any]]:
    states = latest_by_key(all_task_rows(), "task_id")
    terminal_map = {
        "success": "completed",
        "completed": "completed",
        "failed": "failed",
        "partial": "partial",
    }
    for result in read_jsonl(RESULTS, tail=5000):
        task_id = str(result.get("task_id") or "")
        terminal = terminal_map.get(str(result.get("status") or "").lower())
        if not task_id or not terminal:
            continue
        merged = dict(states.get(task_id) or {})
        merged.update({
            "task_id": task_id,
            "status": terminal,
            "terminal_status_source": "results.jsonl",
            "terminal_result_timestamp": result.get("timestamp") or result.get("completed_at"),
            "terminal_result_summary": result.get("summary") or result.get("failure_reason") or "",
        })
        states[task_id] = merged
    return states


def raw_latest_worker(node_id: str) -> dict[str, Any]:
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
    return merged


def active_worker_intervention(node_id: str) -> dict[str, Any]:
    state = read_json(WORKER_UPGRADE_INTERVENTION_STATE, {}) or {}
    item = ((state.get("nodes") or {}).get(node_id) or {})
    if str(item.get("status") or "").upper() in {
        "ADMIN_RECOVERY_REQUIRED",
        "BLOCKED",
        "PENDING_ADMIN_RECOVERY",
    }:
        return item
    return {}


def latest_worker(node_id: str) -> dict[str, Any]:
    snapshot = read_json(LATEST_NODE_STATE, {}) or {}
    canonical = ((snapshot.get("workers") or {}).get(node_id) or {})
    if canonical.get("canonical_authoritative"):
        merged = dict(canonical)
        merged["current_identity_source"] = "latest_node_state"
    else:
        merged = dict(raw_latest_worker(node_id))
        merged["current_identity_source"] = "raw_ledger_fallback"
    gate = evaluate_worker_dispatch(
        node_id,
        require_idle=False,
        heartbeat_fresh_seconds=CONFIG["heartbeat_stale_seconds"],
        task_risk_class="RESEARCH_EXECUTION",
    )
    dispatch_blockers = list(gate.get("blockers") or [])
    merged["dispatch_gate"] = gate
    merged["dispatch_blockers"] = dispatch_blockers
    merged["dispatch_eligible"] = bool(gate.get("dispatch_eligible"))
    merged["identity_conflict"] = "untrusted_runtime_identity_conflict" in dispatch_blockers
    merged["untrusted_latest_observation"] = merged.get("latest_transport_observation") or {}
    age = gate.get("canonical_runtime_age_seconds")
    merged["heartbeat_age_seconds"] = age
    merged["heartbeat_ok"] = bool(age is not None and age <= CONFIG["heartbeat_stale_seconds"])
    merged["status_class"] = (
        "blocked_external"
        if gate.get("decision") == "DEFER_EXTERNAL_BLOCKER"
        else "blocked"
        if dispatch_blockers or merged.get("current_task")
        else "idle"
        if merged.get("heartbeat_ok")
        else "offline"
    )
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
    capacity = capacity_policy(ROOT)
    disk = capacity.get("sample") or {}
    load1 = os.getloadavg()[0] if hasattr(os, "getloadavg") else 0.0
    return {
        "load1": round(load1, 3),
        "memory_total_mb": round(mem_total / 1024 / 1024, 1) if mem_total else None,
        "memory_available_mb": round(mem_available / 1024 / 1024, 1) if mem_available else None,
        "memory_percent": round((1 - mem_available / mem_total) * 100, 1) if mem_total and mem_available else None,
        "disk_total_mb": round(disk.get("total_bytes", 0) / 1024 / 1024, 1),
        "disk_free_mb": round(capacity.get("available_bytes", 0) / 1024 / 1024, 1),
        "disk_percent": capacity.get("usage_percent"),
        "capacity": capacity,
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


def _discover_active_dryrun_dbs() -> list[Path]:
    """Discover active dry-run SQLite DBs by inspecting running freqtrade process FDs.
    Falls back to static path scanning if no freqtrade process is running.
    """
    active_dbs: list[Path] = []
    # Scan /proc for freqtrade processes and their open .sqlite FDs
    try:
        for pid_dir in Path("/proc").iterdir():
            if not pid_dir.name.isdigit():
                continue
            try:
                cmdline = (pid_dir / "cmdline").read_text()
                if "freqtrade" not in cmdline:
                    continue
                fd_dir = pid_dir / "fd"
                if not fd_dir.exists():
                    continue
                for fd_link in fd_dir.iterdir():
                    try:
                        target = os.readlink(str(fd_link))
                        if target.endswith(".sqlite") and "dryrun" in target.lower():
                            db_path = Path(target).resolve()
                            if db_path.exists() and db_path not in active_dbs:
                                active_dbs.append(db_path)
                    except OSError:
                        continue
            except (OSError, IOError):
                continue
    except Exception:
        pass

    # Fallback: static paths + scan 15_strategy_lab
    lab = ROOT / "15_strategy_lab"
    static_candidates = [
        lab / "user_data" / "tradesv3.dryrun.cloudhub.sqlite",
        lab / "user_data" / "tradesv3.dryrun.live_config.sqlite",
        lab / "user_data" / "tradesv3.dryrun.spot_btc.sqlite",
    ]
    for p in static_candidates:
        if p.exists() and p not in active_dbs:
            active_dbs.append(p)
    # Also scan strategy_lab for any other SQLite files
    if lab.exists():
        for path in sorted(lab.rglob("*.sqlite"))[:20]:
            if path.exists() and path not in active_dbs:
                active_dbs.append(path)

    return active_dbs


def collect_live_snapshot(status: dict[str, Any] | None = None) -> dict[str, Any]:
    root_manifest = root_package_manifest()
    db_candidates = _discover_active_dryrun_dbs()
    db_summaries = [dryrun_db_summary(path) for path in db_candidates]
    btc = safe_http_json("https://api.binance.us/api/v3/ticker/price?symbol=BTCUSDT")
    eth = safe_http_json("https://api.binance.us/api/v3/ticker/price?symbol=ETHUSDT")
    snapshot = {
        "generated_at": now_iso(),
        "source": "self_operating_daemon_live_snapshot_v1122",
        "root_version": root_manifest["version"],
        "root_package_version": root_manifest["version"],
        "root_package": {
            "current_root_package_version": root_manifest["version"],
            "path": root_manifest["path"],
            "sha256": root_manifest["sha256"],
            "line_count": root_manifest["line_count"],
            "landed_at": root_manifest["landed_at"],
            "v2_archive_path": root_manifest["v2_archive_path"],
            "boundary": root_manifest["boundary"],
            "live_small_default": root_manifest["live_small_default"],
        },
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
    disk_blocked = not (resources.get("capacity") or {}).get("admission_allowed", False)
    load1 = resources.get("load1")
    return bool((mem is not None and mem > 85) or disk_blocked or (load1 is not None and load1 > 2.0))


def resource_tight_for_task_generation(resources: dict[str, Any]) -> bool:
    """Protect Hub health without blocking lightweight remote task creation.

    The daemon only appends task records here; L01/L02 perform the expensive
    work.  The former fixed load1 > 2 gate permanently starved generation on a
    two-vCPU Hub during ordinary daemon/API activity.
    """
    mem = resources.get("memory_percent")
    disk_blocked = not (resources.get("capacity") or {}).get("admission_allowed", False)
    load1 = resources.get("load1")
    cpu_count = max(1, os.cpu_count() or 1)
    load_limit = max(6.0, cpu_count * 3.0)
    return bool(
        (mem is not None and mem > 85)
        or disk_blocked
        or (load1 is not None and load1 > load_limit)
    )


def pair_timeframe_key(pair: Any, timeframe: Any) -> str:
    pair_key = str(pair or "").replace("/", "_").replace(":", "_").replace("-", "_").upper()
    tf = str(timeframe or "").strip()
    return f"{pair_key}_{tf}" if pair_key and tf else ""


def pair_timeframe_from_key(key: str) -> tuple[str, str]:
    parts = str(key or "").split("_")
    if len(parts) < 3:
        return "", ""
    timeframe = parts[-1]
    pair = f"{parts[0]}/{parts[1]}"
    return pair, timeframe


def l01_scheduler_sessions(scheduler: dict[str, Any]) -> dict[str, dict[str, Any]]:
    sessions = ((scheduler.get("l01_multi_session_map") or {}).get("sessions") or {})
    return sessions if isinstance(sessions, dict) else {}


def scheduler_gate_allows_candidate(
    node: str,
    task_type: str,
    params: dict[str, Any],
    scheduler: dict[str, Any],
    state: dict[str, Any] | None,
) -> tuple[bool, str]:
    key = pair_timeframe_key(params.get("pair"), params.get("timeframe"))
    if not key:
        return True, ""

    # ETH 15m waste gate: consume the Hub-side immunity ledger before generating
    # another low-value retry task.  This only suppresses new daemon candidates;
    # it never edits running/claimed tasks.
    if node == "local-02" and task_type == "freqtrade_min_backtest" and key == "ETH_USDT_15m":
        capability = read_json(L02_CAPABILITY_LEDGER, {}) or {}
        gate = (((capability.get("daemon_waste_gate") or {}).get("sub_gates") or {}).get("eth_15m_retry_limit") or {})
        status = str(gate.get("status") or "").upper()
        silence_until = parse_ts(gate.get("silence_until"))
        if "ACTIVE" in status and (not silence_until or silence_until > now()):
            return False, f"eth_15m_waste_gate_active_until_{gate.get('silence_until') or 'unknown'}"
        recent_failures = 0
        cutoff = now() - timedelta(hours=12)
        for task in read_jsonl(TASKS, tail=1000) + read_jsonl(RESULTS, tail=1000):
            text = json.dumps(task, ensure_ascii=False).lower()
            if "eth/usdt" not in text and "eth-usdt" not in text:
                continue
            if "15m" not in text or "freqtrade_min_backtest" not in text:
                continue
            if str(task.get("status") or "").lower() not in {"failed", "partial"}:
                continue
            ts = parse_ts(task.get("timestamp") or task.get("updated_at") or task.get("created_at") or task.get("completed_at"))
            if ts and ts >= cutoff:
                recent_failures += 1
        if recent_failures >= 3:
            return False, f"eth_15m_recent_failure_downfrequency_{recent_failures}_in_12h"

    # Scheduler frequency gate: consume l01_parallel_valve current_slots so BTC
    # 5m can be sampled every N cycles instead of every daemon generation.
    slots = ((scheduler.get("l01_parallel_valve") or {}).get("current_slots") or {})
    slot = slots.get(key) or {}
    freq = str(slot.get("frequency") or "").lower()
    if freq.startswith("every_") and freq.endswith("_cycles"):
        try:
            n = int(freq.split("_")[1])
        except Exception:
            n = 1
        if n > 1:
            loop_no = int((state or {}).get("loops") or 0)
            if loop_no % n != 0:
                return False, f"scheduler_frequency_{freq}_loop_{loop_no}"
    return True, ""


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


def semantic_task_seen(candidate: dict[str, Any], task_states: dict[str, dict[str, Any]], hours: int) -> bool:
    """Deduplicate equivalent work even when signature metadata changed."""
    cutoff = now() - timedelta(hours=hours)
    params = candidate.get("params") or {}
    wanted = (
        candidate.get("node"),
        candidate.get("task_type"),
        params.get("pair") or ",".join(params.get("pairs") or []),
        params.get("timeframe") or "",
        params.get("strategy") or "QuantFabricSampleStrategy",
        params.get("task_family") or candidate.get("task_type") or "",
        params.get("parameter_set_id") or params.get("parameter_set") or "",
        str(params.get("days") or ""),
    )
    for task in task_states.values():
        task_params = task.get("params") or {}
        actual = (
            task.get("target_node") or task.get("node_id"),
            task.get("task_type"),
            task_params.get("pair") or ",".join(task_params.get("pairs") or []),
            task_params.get("timeframe") or "",
            task_params.get("strategy") or "QuantFabricSampleStrategy",
            task_params.get("task_family") or task.get("task_type") or "",
            task_params.get("parameter_set_id") or task_params.get("parameter_set") or "",
            str(task_params.get("days") or ""),
        )
        if actual != wanted:
            continue
        if task.get("status") in ACTIVE_STATUSES:
            return True
        ts = parse_ts(
            task.get("terminal_result_timestamp")
            or task.get("timestamp")
            or task.get("completed_at")
            or task.get("created_at")
        )
        if ts and ts >= cutoff:
            return True
    return False


def worker_supports(worker: dict[str, Any], task_type: str) -> bool:
    supported = set(worker.get("supported_task_types") or [])
    caps = set(worker.get("capabilities") or [])
    return task_type in supported or task_type in caps


def healthy_orthogonal_sample_wait(status: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    information_gain = read_json(V81_INFORMATION_GAIN_LATEST, {}) or {}
    workers = status.get("workers") or {}
    worker_checks: dict[str, dict[str, Any]] = {}
    for node in WORKERS:
        worker = workers.get(node) or {}
        worker_checks[node] = {
            "heartbeat_ok": worker.get("heartbeat_ok") is True,
            "current_task": worker.get("current_task") or "",
            "dispatch_blockers": worker.get("dispatch_blockers") or [],
        }
    healthy = bool(
        str(information_gain.get("status") or "") == "ORTHOGONAL_SAMPLE_WAIT"
        and worker_checks
        and all(
            row["heartbeat_ok"]
            and not row["current_task"]
            and not row["dispatch_blockers"]
            for row in worker_checks.values()
        )
    )
    return healthy, {
        "controller_status": information_gain.get("status") or "UNKNOWN",
        "worker_checks": worker_checks,
        "controller_report": str(V81_INFORMATION_GAIN_LATEST),
    }


def candidate_tasks(status: dict[str, Any], state: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    workers = status["workers"]
    scheduler = read_json(STRATEGY_SCHEDULER, {}) or {}
    factory_state = read_json(LEDGERS / "bnb_factory_state.json", {}) or {}
    factory_scheduler = factory_state.get("scheduler") or {}
    parent_state = str(
        (factory_scheduler.get("next_experiment") or {}).get("state") or ""
    )
    dead_parent_min_backtest_throttle = (
        parent_state == "PARENT_COLD_ARCHIVE_READY"
        or str(factory_scheduler.get("next_action") or "") == "WAIT_WITH_REASON"
        and "cold" in str(factory_scheduler.get("next_direction") or "").lower()
    )
    healthy_wait, healthy_wait_evidence = healthy_orthogonal_sample_wait(status)
    if healthy_wait and active_root_supports_task_owner_contract():
        if state is not None:
            state["value_admission_gate"] = {
                "active": True,
                "decision": "NO_DAEMON_MAINTENANCE_TASK_EXPECTED",
                "reason": (
                    "orthogonal economic samples are accumulating while canonical "
                    "worker heartbeat, identity, and dispatch state are healthy"
                ),
                "health_contract": (
                    "worker health is canonical runtime identity plus heartbeat; "
                    "economic evidence is only expected after a value-bearing task"
                ),
                "suppressed_task_types": sorted(DAEMON_MAINTENANCE_TASK_TYPES),
                "reopen_conditions": [
                    "worker_heartbeat_or_identity_degrades",
                    "dispatch_blocker_appears",
                    "controller_leaves_orthogonal_sample_wait",
                    "explicit_incident_or_recovery_task",
                ],
                "evidence": healthy_wait_evidence,
                "updated_at": now_iso(),
            }
            state["task_owner_filter"] = {
                "active": True,
                "research_and_data_owner": "observer_candidate_bridge",
                "maintenance_owner": "self_operating_daemon",
                "task_ledger_admission_owner": "safe_task_ingestion_v7",
                "allowed_task_types": [],
                "suppressed_candidate_count": 0,
                "suppressed_task_types": sorted(DAEMON_MAINTENANCE_TASK_TYPES),
                "reason": "healthy expected-production wait has no maintenance work",
                "updated_at": now_iso(),
            }
        return []
    candidates: list[dict[str, Any]] = []
    def add(node: str, task_type: str, slug: str, layer: str, source_dimension: str, source_metric: str, trigger: str, params: dict[str, Any], evidence: list[str], mode: str = "light", score: dict[str, float] | None = None) -> None:
        if node not in WORKERS:
            if state is not None:
                skips = state.setdefault("retired_topology_candidate_skips", [])
                skips.append({
                    "timestamp": now_iso(),
                    "node": node,
                    "task_type": task_type,
                    "slug": slug,
                    "reason": "node_retired_from_active_topology",
                    "active_workers": list(WORKERS),
                    "retired_workers": list(RETIRED_WORKERS),
                })
                state["retired_topology_candidate_skips"] = skips[-100:]
            return
        if str(params.get("purpose") or "") in COLD_DISABLED_PURPOSES:
            if state is not None:
                skips = state.setdefault("cold_disabled_candidate_skips", [])
                skips.append({
                    "timestamp": now_iso(),
                    "node": node,
                    "task_type": task_type,
                    "slug": slug,
                    "purpose": params.get("purpose"),
                    "reason": "retired_non_bnb_disk_migration_probe",
                })
                state["cold_disabled_candidate_skips"] = skips[-50:]
            return
        if (
            dead_parent_min_backtest_throttle
            and node == "local-02"
            and task_type == "freqtrade_min_backtest"
            and str(params.get("pair") or "").startswith("BNB/USDT")
        ):
            if state is not None:
                skips = state.setdefault("dead_parent_churn_skips", [])
                skips.append({
                    "timestamp": now_iso(),
                    "node": node,
                    "task_type": task_type,
                    "slug": slug,
                    "pair": params.get("pair"),
                    "timeframe": params.get("timeframe"),
                    "parent_state": parent_state,
                    "reason": "dead_parent_min_backtest_throttled_keep_data_freshness",
                })
                state["dead_parent_churn_skips"] = skips[-50:]
                state["dead_parent_min_backtest_throttle"] = {
                    "active": True,
                    "parent_state": parent_state,
                    "suppressed_task_type": "freqtrade_min_backtest",
                    "preserved_task_types": [
                        "freqtrade_download_sample_data",
                        "worker_evidence_freshness_probe",
                        "freqtrade_basic_doctor",
                    ],
                    "updated_at": now_iso(),
                }
            return
        worker = workers.get(node, {})
        if worker.get("dispatch_blockers"):
            if state is not None:
                skips = state.setdefault("worker_dispatch_blocker_skips", [])
                skips.append({
                    "timestamp": now_iso(),
                    "node": node,
                    "task_type": task_type,
                    "slug": slug,
                    "reason": "worker_dispatch_fail_closed",
                    "blockers": worker.get("dispatch_blockers") or [],
                    "identity_source": worker.get("current_identity_source"),
                })
                state["worker_dispatch_blocker_skips"] = skips[-50:]
            return
        allowed, gate_reason = scheduler_gate_allows_candidate(node, task_type, params, scheduler, state)
        if not allowed:
            if state is not None:
                skips = state.setdefault("scheduler_gate_skips", [])
                skips.append({
                    "timestamp": now_iso(),
                    "node": node,
                    "task_type": task_type,
                    "pair": params.get("pair") or "",
                    "timeframe": params.get("timeframe") or "",
                    "strategy": params.get("strategy") or "",
                    "reason": gate_reason,
                })
                state["scheduler_gate_skips"] = skips[-50:]
            return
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
        worker = workers.get(node) or {}
        runtime_healthy = bool(
            worker.get("heartbeat_ok") is True
            and not worker.get("current_task")
            and not (worker.get("dispatch_blockers") or [])
        )
        if degraded and runtime_healthy:
            degraded = False
            if state is not None:
                skips = state.setdefault("evidence_age_probe_skips", [])
                skips.append({
                    "timestamp": now_iso(),
                    "node": node,
                    "evidence_age_hours": age_hours,
                    "evidence_status": check.get("status") or "unknown",
                    "reason": (
                        "no value-bearing task currently expects evidence; canonical "
                        "runtime heartbeat and dispatch identity are healthy"
                    ),
                })
                state["evidence_age_probe_skips"] = skips[-50:]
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
                    "parameter_set": (
                        f"freshness-{node}-"
                        f"{str(check.get('status') or 'unknown').lower()}"
                    ),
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

    sessions = l01_scheduler_sessions(scheduler)
    if sessions:
        for session_key, session in sorted(sessions.items()):
            pair, timeframe = pair_timeframe_from_key(session_key)
            if not pair or not timeframe or not isinstance(session, dict):
                continue
            add(
                "local-01",
                "freqtrade_dry_run_lifecycle",
                f"dryrun-status-{session_key.lower()}",
                "money_task",
                "profitability",
                "dry_run_lifecycle",
                f"L01 multi-session map query {pair} via port {session.get('port') or ''} strategy {session.get('strategy') or ''}",
                {
                    "action": "status",
                    "strategy": session.get("strategy") or "QuantFabricSampleStrategy",
                    "pair": pair,
                    "timeframe": timeframe,
                    "exchange": "binance",
                    "mode": "tech_verify",
                    "api_port": str(session.get("port") or ""),
                    "port": str(session.get("port") or ""),
                    "expected_pid": str(session.get("pid") or ""),
                    "db_path": session.get("db_path") or "",
                    "scheduler_session_key": session_key,
                    "scheduler_map_applied": True,
                    "task_family": "freqtrade_dry_run_lifecycle_multi_session_status",
                },
                ["dry_run_status", "no_live_process_confirmed", "log_path", "db_path", "scheduler_session_key"],
            )
    else:
        # V5.0 BNB-only HOT lane: fallback dry-run is BNB/USDT instead of BTC/USDT
        add(
            "local-01",
            "freqtrade_dry_run_lifecycle",
            "dryrun-status-bnb-5m",
            "money_task",
            "profitability",
            "dry_run_lifecycle",
            "dry-run gate needs order lifecycle or effective no-signal proof (BNB-only V5.0)",
            {
                "action": "status",
                "strategy": "QuantFabricSampleStrategy",
                "pair": "BNB/USDT",
                "timeframe": "5m",
                "exchange": "binance",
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
    # V5.0 BNB-only HOT lane: removed BTC/ETH idle conversion tasks
    # Previously: eth-usdt-1h-30d-incremental, eth-usdt-4h-30d-incremental,
    # btc-usdt-5m-min-backtest, eth-usdt-15m-min-backtest
    # Replaced with: BNB/USDT:USDT futures multi-timeframe data coverage +
    # BNB/USDT:USDT futures min-backtest.  Do not silently fall back to spot.
    add(
        "local-02",
        "freqtrade_download_sample_data",
        "bnb-usdt-1h-30d-incremental",
        "evidence_task",
        "profitability",
        "market_data_gap",
        "BNB 1h data gap — HOT lane coverage",
        {
            "pair": "BNB/USDT:USDT",
            "pairs": ["BNB/USDT:USDT"],
            "timeframe": "1h",
            "days": 30,
            "exchange": "binanceusdm",
            "market_type": "futures",
            "trading_mode": "futures",
            "margin_mode": "isolated",
            "stake_currency": "USDT",
            "endpoint_preference": "binance_vision",
            "split_mode": True,
            "incremental": True,
            "hot_asset": "BNB/USDT:USDT",
        },
        ["download_files", "endpoint_used", "candles_count", "file_hash"],
        mode="medium",
    )
    add(
        "local-02",
        "freqtrade_download_sample_data",
        "bnb-usdt-4h-30d-incremental",
        "evidence_task",
        "profitability",
        "market_data_gap",
        "BNB 4h data gap — multi-timeframe HOT lane coverage",
        {
            "pair": "BNB/USDT:USDT",
            "pairs": ["BNB/USDT:USDT"],
            "timeframe": "4h",
            "days": 30,
            "exchange": "binanceusdm",
            "market_type": "futures",
            "trading_mode": "futures",
            "margin_mode": "isolated",
            "stake_currency": "USDT",
            "endpoint_preference": "binance_vision",
            "split_mode": True,
            "incremental": True,
            "hot_asset": "BNB/USDT:USDT",
        },
        ["download_files", "endpoint_used", "candles_count", "file_hash"],
        mode="medium",
    )
    add(
        "local-02",
        "freqtrade_download_sample_data",
        "bnb-usdt-5m-30d-incremental",
        "evidence_task",
        "profitability",
        "market_data_gap",
        "BNB 5m data gap — backtest prerequisite for min_backtest export",
        {
            "pair": "BNB/USDT:USDT",
            "pairs": ["BNB/USDT:USDT"],
            "timeframe": "5m",
            "days": 30,
            "exchange": "binanceusdm",
            "market_type": "futures",
            "trading_mode": "futures",
            "margin_mode": "isolated",
            "stake_currency": "USDT",
            "endpoint_preference": "binance_vision",
            "split_mode": True,
            "incremental": True,
            "hot_asset": "BNB/USDT:USDT",
        },
        ["download_files", "endpoint_used", "candles_count", "file_hash"],
        mode="medium",
    )
    add(
        "local-02",
        "freqtrade_download_sample_data",
        "bnb-usdt-15m-30d-incremental",
        "evidence_task",
        "profitability",
        "market_data_gap",
        "BNB 15m data gap — backtest prerequisite for 15m min_backtest export",
        {
            "pair": "BNB/USDT:USDT",
            "pairs": ["BNB/USDT:USDT"],
            "timeframe": "15m",
            "days": 30,
            "exchange": "binanceusdm",
            "market_type": "futures",
            "trading_mode": "futures",
            "margin_mode": "isolated",
            "stake_currency": "USDT",
            "endpoint_preference": "binance_vision",
            "split_mode": True,
            "incremental": True,
            "hot_asset": "BNB/USDT:USDT",
            "priority": 92,
        },
        ["download_files", "endpoint_used", "candles_count", "file_hash"],
        mode="medium",
    )
    add(
        "local-02",
        "freqtrade_min_backtest",
        "bnb-usdt-5m-min-backtest",
        "growth_task",
        "profitability",
        "backtest_coverage",
        "convert idle heavy worker to BNB backtest coverage (V5.0 BNB-only)",
        {
            "pair": "BNB/USDT:USDT",
            "pairs": ["BNB/USDT:USDT"],
            "timeframe": "5m",
            "strategy": "QuantFabricSampleStrategy",
            "exchange": "binanceusdm",
            "market_type": "futures",
            "trading_mode": "futures",
            "margin_mode": "isolated",
            "stake_currency": "USDT",
            "config_profile": "bnb_usdt_futures_public",
            "timerange_source": "latest_available_download_evidence_required",
            "hot_asset": "BNB/USDT:USDT",
            "mode": "light",
        },
        ["backtest_result", "returncode", "no_trade_process", "config_effective_summary", "export_diagnostics"],
        mode="medium",
    )
    add(
        "local-02",
        "freqtrade_min_backtest",
        "bnb-usdt-15m-30d-fullrange",
        "growth_task",
        "profitability",
        "backtest_coverage",
        "build a 30-day BNB 15m full-range comparison on the same research-only evidence contract",
        {
            "pair": "BNB/USDT:USDT",
            "pairs": ["BNB/USDT:USDT"],
            "timeframe": "15m",
            "strategy": "QuantFabricSampleStrategy",
            "exchange": "binanceusdm",
            "market_type": "futures",
            "trading_mode": "futures",
            "margin_mode": "isolated",
            "stake_currency": "USDT",
            "config_profile": "bnb_usdt_futures_public",
            "timerange_source": "latest_available_download_evidence_required",
            "days": 30,
            "task_family": "bnb_15m_30d_fullrange_v1",
            "parameter_set_id": "fullrange_30d",
            "research_only": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
            "hot_asset": "BNB/USDT:USDT",
            "mode": "light",
            "priority": 94,
        },
        [
            "structured_backtest_result",
            "exit_reason_counts",
            "fee_to_profit_ratio",
            "promotion_decision",
            "returncode",
            "config_effective_summary",
            "export_diagnostics",
        ],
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
    # --- D: drive migration candidates (one-shot, high priority) ---
    add(
        "local-01",
        "freqtrade_basic_doctor",
        "d-migrate-l01-probe",
        "repair_task",
        "stability",
        "disk_migration",
        "D: drive migration Phase 1/4: probe D: paths, create dirs, validate config",
        {
            "purpose": "d_disk_migration_probe_and_validate",
            "phase": 1,
            "target_drive": "D:",
            "target_user_data_dir": "D:\\quant-fabric\\freqtrade\\user_data",
            "target_datadir": "D:\\quant-fabric\\freqtrade\\user_data\\data\\binance_vision_raw",
            "target_backtest_results": "D:\\quant-fabric\\freqtrade\\user_data\\backtest_results",
            "priority": 95,
            "task_source": "daemon",
        },
        ["d_drive_writable", "d_dirs_created", "d_free_space_gb", "config_validated"],
        score={"stability": 0.3, "evidence": 0.3},
    )
    add(
        "local-02",
        "freqtrade_basic_doctor",
        "d-migrate-l02-probe",
        "repair_task",
        "stability",
        "disk_migration",
        "D: drive migration Phase 1/4: probe D: paths, create dirs, validate config (payload_driven)",
        {
            "purpose": "d_disk_migration_probe_and_validate",
            "phase": 1,
            "target_drive": "D:",
            "target_user_data_dir": "D:\\quant-fabric\\freqtrade\\user_data",
            "target_datadir": "D:\\quant-fabric\\freqtrade\\user_data\\data\\binance_vision_raw",
            "target_backtest_results": "D:\\quant-fabric\\freqtrade\\user_data\\backtest_results",
            "use_payload_driven_config": True,
            "priority": 95,
            "task_source": "daemon",
        },
        ["d_drive_writable", "d_dirs_created", "d_free_space_gb", "payload_config_applied"],
        score={"stability": 0.3, "evidence": 0.3},
    )
    if active_root_supports_task_owner_contract():
        allowed = [
            row for row in candidates
            if row.get("task_type") in DAEMON_MAINTENANCE_TASK_TYPES
        ]
        suppressed = [
            row for row in candidates
            if row.get("task_type") not in DAEMON_MAINTENANCE_TASK_TYPES
        ]
        if state is not None:
            state.pop("v7_task_owner_filter", None)
            state["task_owner_filter"] = {
                "active": True,
                "research_and_data_owner": "observer_candidate_bridge",
                "maintenance_owner": "self_operating_daemon",
                "task_ledger_admission_owner": "safe_task_ingestion_v7",
                "allowed_task_types": sorted(DAEMON_MAINTENANCE_TASK_TYPES),
                "suppressed_candidate_count": len(suppressed),
                "suppressed_task_types": sorted({
                    str(row.get("task_type") or "") for row in suppressed
                }),
                "reason": (
                    "V7/V8 research and exact data tasks are identity-bearing observer work; "
                    "daemon watermarks may only maintain worker health."
                ),
                "updated_at": now_iso(),
            }
        return allowed
    return candidates


def create_task(
    candidate: dict[str, Any],
    task_states: dict[str, dict[str, Any]],
    generation_id: str,
) -> dict[str, Any] | None:
    cfg = CONFIG["task_pool"]
    signature = candidate["signature"]
    if governance_signature_seen(signature, task_states, int(cfg["signature_cooldown_hours"])):
        return None
    if semantic_task_seen(candidate, task_states, int(cfg["signature_cooldown_hours"])):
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
        "priority": int((candidate.get("params") or {}).get("priority") or 5),
        "live_forbidden": True,
    }
    task_states[task_id] = rec
    return rec


def generate_tasks_if_needed(status: dict[str, Any], state: dict[str, Any]) -> list[str]:
    hot_lane = active_asset_hot_lane()
    if hot_lane:
        state["last_generation_skip_reason"] = "asset_hot_lane_active"
        state["last_generation_skip_hot_lane"] = hot_lane
        append_jsonl(SELF_AUDIT_ACTIONS, {
            "event": "self_audit_action",
            "action_id": f"daemon-hot-lane-throttle-{now().strftime('%Y%m%d%H%M')}",
            "action_type": "A1",
            "dimension": "efficiency",
            "organ": "self_operating_daemon_task_generation",
            "status": "paused_by_asset_hot_lane",
            "summary": "daemon task_generation skipped routine waterline tasks while asset HOT validation lane is active",
            "hot_lane": hot_lane,
            "timestamp": now_iso(),
        })
        return []
    summary = status["task_summary"]
    cfg = CONFIG["task_pool"]
    resources = status["resources"]
    external_worker_blockers = {
        node_id: worker.get("dispatch_blockers") or []
        for node_id, worker in (status.get("workers") or {}).items()
        if (worker.get("dispatch_gate") or {}).get("decision") == "DEFER_EXTERNAL_BLOCKER"
    }
    if external_worker_blockers:
        state["last_generation_skip_reason"] = "external_worker_recovery_required"
        state["last_generation_worker_blockers"] = external_worker_blockers
        return []
    if resource_tight_for_task_generation(resources):
        state["last_generation_skip_reason"] = "hub_resource_tight_for_task_generation"
        state["last_generation_resource_snapshot"] = resources
        return []
    if int(summary.get("pending_manual") or 0) or int(summary.get("pending_experiment") or 0):
        state["last_generation_skip_reason"] = "manual_or_experiment_pending_has_priority"
        return []
    active_count = int(summary.get("dispatchable_active_count") or 0)
    if active_count >= int(cfg["minimum_pending"]):
        state["last_generation_skip_reason"] = "task_watermark_satisfied"
        return []
    task_states = status["task_states"]
    state["scheduler_gate_skips"] = []
    candidates = sorted(
        candidate_tasks(status, state),
        key=lambda candidate: int((candidate.get("params") or {}).get("priority") or 5),
        reverse=True,
    )
    generation_id = f"daemon-gen-{now().strftime('%Y%m%dT%H%M%SZ')}-{sha_short(str(active_count) + now_iso(), 6)}"
    max_new = min(int(cfg["target_pending_min"]) - active_count, int(cfg["max_new_tasks_per_generation"]))
    pending_records: list[dict[str, Any]] = []
    candidate_by_task_id: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        if len(pending_records) >= max_new:
            break
        record = create_task(candidate, task_states, generation_id)
        if record:
            pending_records.append(record)
            candidate_by_task_id[str(record["task_id"])] = candidate
    created: list[str] = []
    if pending_records:
        ingestion = ingest_tasks(
            pending_records,
            source="self_operating_daemon_v7",
            protect_hot=False,
            dry_run=False,
            payload_label=generation_id,
            write_evidence=True,
        )
        manifest = ingestion.get("manifest") or {}
        created = [
            str(row.get("task_id") or "")
            for row in manifest.get("ingested") or []
            if row.get("task_id")
        ]
        state["last_task_ingestion"] = {
            "generation_id": generation_id,
            "ingested": created,
            "skipped": manifest.get("skipped") or [],
            "errors": manifest.get("errors") or [],
            "post_write_confirmation_errors": (
                manifest.get("post_write_confirmation_errors") or []
            ),
            "evidence_path": ingestion.get("evidence_path"),
            "task_ledger_admission_owner": "safe_task_ingestion_v7",
            "timestamp": now_iso(),
        }
        for task_id in created:
            candidate = candidate_by_task_id.get(task_id) or {}
            append_jsonl(TASK_GENERATION, {
                "event": "task_generation_task_created",
                "timestamp": now_iso(),
                "cycle_id": CONFIG["cycle_id"],
                "generation_id": generation_id,
                "task_layer": candidate.get("task_layer"),
                "source_dimension": candidate.get("source_dimension"),
                "source_metric": candidate.get("source_metric"),
                "trigger_reason": candidate.get("trigger_reason"),
                "target_node": candidate.get("node"),
                "task_type": candidate.get("task_type"),
                "created_task_id": task_id,
                "expected_evidence": candidate.get("expected_evidence") or [],
                "expected_score_delta": candidate.get("expected_score_delta") or {},
                "governance_signature": candidate.get("signature"),
                "generated_by": "self_operating_daemon",
                "admitted_by": "safe_task_ingestion_v7",
            })
    if created:
        state["last_task_generation_at"] = now_iso()
        state["last_task_generation_id"] = generation_id
        state["last_created_task_ids"] = created
        state["last_generation_skip_reason"] = ""
    return created


def observe_failure_patterns() -> list[str]:
    root_manifest = root_package_manifest()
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
            "root_version": root_manifest["version"],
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
    task_rows = read_jsonl(TASKS, tail=5000)
    latest_tasks: dict[str, dict[str, Any]] = {}
    for row in task_rows:
        task_id = str(row.get("task_id") or "")
        if task_id:
            latest_tasks[task_id] = row
    task_rows = list(latest_tasks.values())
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
        active_for_node = sum(
            1
            for row in task_rows
            if str(row.get("status") or "").lower() in ACTIVE_STATUSES
            and str(
                row.get("target")
                or row.get("target_node")
                or row.get("node_id")
                or ""
            ) == node_id
        )
        high_value_work_available = bool(active_for_node)
        idle_ratio = round(idle / total, 3) if total else 0
        growth_trigger = bool(
            total and idle_ratio > 0.6 and high_value_work_available
        )
        rec = {
            "event": "worker_utilization_window",
            "generated_at": now_iso(),
            "node_id": node_id,
            "window_minutes": 15,
            "heartbeat_count": total,
            "idle_ratio": idle_ratio,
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
            "active_high_value_tasks": active_for_node,
            "dispatchable_candidate": None,
            "growth_trigger": growth_trigger,
            "task_weight_signal": (
                "eligible_work_waiting"
                if growth_trigger
                else "blocked"
                if blocked
                else "healthy_wait"
                if idle_ratio > 0.6
                else "balanced"
            ),
            "recommended_layer": (
                "research_only_heavy"
                if node_id == "local-02" and high_value_work_available
                else "light_audit"
                if node_id == "local-01" and high_value_work_available
                else "wait_with_reason"
            ),
        }
        records.append(rec)
    atomic_write_json(
        WORKER_UTILIZATION_LATEST,
        {
            "event": "worker_utilization_latest",
            "generated_at": now_iso(),
            "workers": {row["node_id"]: row for row in records},
            "append_policy": "state_change_or_15m_heartbeat",
        },
        0o644,
    )
    for rec in records:
        append_jsonl_on_change(
            WORKER_UTILIZATION,
            rec,
            state_key="worker_utilization:" + str(rec.get("node_id") or "unknown"),
            stable_payload={
                key: rec.get(key)
                for key in (
                    "node_id",
                    "busy_ratio",
                    "blocked_ratio",
                    "tasks_completed",
                    "evidence_count",
                    "latest_current_task",
                    "latest_status",
                    "latest_worker_version",
                    "growth_trigger",
                    "task_weight_signal",
                    "recommended_layer",
                )
            },
        )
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


def record_self_audit_action(
    organ: str,
    action: str,
    severity: str,
    details: dict[str, Any],
    identity: dict[str, Any] | None = None,
) -> None:
    identity = identity if isinstance(identity, dict) else details
    action_key = sha_short(
        json.dumps(
            {"organ": organ, "action": action, "identity": identity},
            ensure_ascii=False,
            sort_keys=True,
        ),
        20,
    )
    for row in read_jsonl(SELF_AUDIT_ACTIONS, tail=5000):
        if row.get("action_key") == action_key:
            return
    rec = {
        "event": "self_audit_action_candidate",
        "timestamp": now_iso(),
        "cycle_id": CONFIG["cycle_id"],
        "action_key": action_key,
        "organ": organ,
        "action": action,
        "severity": severity,
        "details": details,
        "live_forbidden": True,
        "generated_by": "self_operating_daemon_self_audit",
    }
    append_jsonl(SELF_AUDIT_ACTIONS, rec)


def record_self_audit_alert(organ: str, alert_type: str, severity: str, details: dict[str, Any]) -> None:
    """Queue a human-visible alert candidate without pushing during normal cycles."""
    alert_key = sha_short(json.dumps({"organ": organ, "alert_type": alert_type, "details": details}, ensure_ascii=False, sort_keys=True), 20)
    for row in read_jsonl(SELF_AUDIT_ALERTS, tail=300):
        if row.get("alert_key") == alert_key:
            return
    append_jsonl(SELF_AUDIT_ALERTS, {
        "event": "self_audit_alert_candidate",
        "timestamp": now_iso(),
        "cycle_id": CONFIG["cycle_id"],
        "alert_key": alert_key,
        "organ": organ,
        "alert_type": alert_type,
        "severity": severity,
        "details": details,
        "delivery_policy": "qq_only_for_exception_or_authorization; queue_only_here",
        "live_forbidden": True,
        "generated_by": "self_operating_daemon_self_audit",
    })


def failure_pattern_seen(pattern_name: str, recent_rows: list[dict[str, Any]]) -> bool:
    return any(row.get("pattern_name") == pattern_name or row.get("pattern_id") == pattern_name for row in recent_rows)


def append_failure_pattern_once(pattern_name: str, root_cause: str, immunity_rule: str, severity: str = "watch") -> None:
    recent = read_jsonl(FAILURE_PATTERNS, tail=5000)
    if failure_pattern_seen(pattern_name, recent):
        return
    append_jsonl(FAILURE_PATTERNS, {
        "event": "failure_pattern_observed",
        "timestamp": now_iso(),
        "pattern_name": pattern_name,
        "root_cause": root_cause,
        "immunity_rule": immunity_rule,
        "status": "open" if severity in {"critical", "warning"} else "observed",
        "severity": severity,
        "detected_by": "self_operating_daemon_self_audit",
    })


def latest_event_time_for_task(rows: list[dict[str, Any]], task_id: str) -> datetime | None:
    latest: datetime | None = None
    for row in rows:
        if row.get("task_id") != task_id:
            continue
        ts = parse_ts(row.get("timestamp") or row.get("completed_at") or row.get("created_at"))
        if ts and (latest is None or ts > latest):
            latest = ts
    return latest


def last_node_event(rows: list[dict[str, Any]], node_id: str) -> dict[str, Any]:
    latest: dict[str, Any] = {}
    latest_ts: datetime | None = None
    for row in rows:
        if row.get("node_id") != node_id:
            continue
        ts = parse_ts(row.get("timestamp") or row.get("completed_at") or row.get("created_at"))
        if ts and (latest_ts is None or ts > latest_ts):
            latest_ts = ts
            latest = row
    return latest


def scan_strategy_assets() -> list[dict[str, Any]]:
    roots = [
        ROOT / "15_strategy_lab" / "user_data" / "strategies",
        ROOT / "11_packages" / "local-worker-client_windows_v1" / "strategies_to_deploy",
    ]
    assets: list[dict[str, Any]] = []
    for base in roots:
        if not base.exists():
            continue
        for path in sorted(base.glob("*.py")):
            if path.name.startswith("__"):
                continue
            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                mtime = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
            except Exception:
                digest = ""
                mtime = ""
            assets.append({
                "strategy_name": path.stem,
                "path": str(path),
                "sha256": digest,
                "mtime": mtime,
            })
    return assets


def strategy_pool_names(rows: list[dict[str, Any]]) -> set[str]:
    names: set[str] = set()
    for row in rows:
        for key in ("strategy_name", "strategy", "base_strategy", "new_best_candidate"):
            value = row.get(key)
            if value:
                names.add(str(value))
    return names


def strategy_asset_audit(strategy_rows: list[dict[str, Any]]) -> dict[str, Any]:
    assets = scan_strategy_assets()
    known = strategy_pool_names(strategy_rows)
    unabsorbed = [a for a in assets if a["strategy_name"] not in known and a["strategy_name"] not in {"sample_strategy"}]
    for asset in unabsorbed[:5]:
        append_jsonl(LEDGERS / "strategy_pool.jsonl", {
            "event": "strategy_record",
            "timestamp": now_iso(),
            "strategy_name": asset["strategy_name"],
            "status": "asset_seen_needs_gate",
            "source": "strategy_asset_audit",
            "path": asset["path"],
            "sha256": asset["sha256"],
            "next_action": "strategy_gate_auto_verdict_or_backtest_candidate",
            "live_small_candidate": False,
            "note": "auto-absorbed into pool as asset metadata only; not a trade/live authorization",
        })
        record_self_audit_action(
            "strategy_asset_audit",
            "absorb_strategy_asset_candidate",
            "info",
            {"strategy_name": asset["strategy_name"], "path": asset["path"], "sha256": asset["sha256"][:16]},
        )
    return {
        "organ": "strategy_asset_audit",
        "status": "ok" if not unabsorbed else "attention",
        "cycle": "30m_or_on_strategy_dir_diff",
        "asset_count": len(assets),
        "known_in_strategy_pool": len(known),
        "unabsorbed_count": len(unabsorbed),
        "unabsorbed": unabsorbed[:10],
        "actions": ["new assets are written as candidate actions, not auto-traded"],
    }


def pool_health_probe(status: dict[str, Any], task_rows: list[dict[str, Any]], result_rows: list[dict[str, Any]]) -> dict[str, Any]:
    states = status["task_states"]
    now_dt = now()
    stale_pending: list[dict[str, Any]] = []
    stale_active: list[dict[str, Any]] = []
    truth_backed_closure_gaps: list[dict[str, Any]] = []
    signature_counts: Counter[str] = Counter()
    for task in states.values():
        task_status = str(task.get("status") or "")
        params = task.get("params") or {}
        signature = params.get("governance_signature")
        if signature and task_status in ACTIVE_STATUSES:
            signature_counts[str(signature)] += 1
        created = parse_ts(
            task.get("running_at")
            or task.get("claimed_at")
            or task.get("created_at")
            or task.get("timestamp")
        )
        age_minutes = round((now_dt - created).total_seconds() / 60, 1) if created else None
        if task_status == "pending" and age_minutes is not None and age_minutes > 180:
            stale_pending.append({
                "task_id": task.get("task_id"),
                "target_node": task.get("target_node"),
                "task_type": task.get("task_type"),
                "age_minutes": age_minutes,
            })
        if task_status in {"claimed", "running"} and age_minutes is not None and age_minutes > 120:
            tid = str(task.get("task_id") or "")
            latest_result = latest_event_time_for_task(result_rows, tid)
            if latest_result:
                truth_backed_closure_gaps.append({
                    "task_id": tid,
                    "target_node": task.get("target_node"),
                    "task_type": task.get("task_type"),
                    "status": task_status,
                    "age_minutes": age_minutes,
                    "result_timestamp": latest_result.isoformat(),
                    "recommended_action": "append terminal lifecycle from result truth; do not reset worker",
                })
                continue
            stale_active.append({
                "task_id": tid,
                "target_node": task.get("target_node"),
                "task_type": task.get("task_type"),
                "status": task_status,
                "age_minutes": age_minutes,
                "has_recent_result": bool(latest_result and (now_dt - latest_result).total_seconds() < 7200),
            })
    duplicate_signatures = {k: v for k, v in signature_counts.items() if v > 1}
    severity = "ok"
    if stale_active or len(stale_pending) > 5 or duplicate_signatures:
        severity = "warning"
    if stale_active:
        append_failure_pattern_once(
            "self_audit_detected_stale_active_task",
            "claimed/running task exceeded self-audit age threshold without clear closure",
            "mark stale_claim or generate targeted recovery only after evidence/result correlation",
            "warning",
        )
    return {
        "organ": "pool_health_probe",
        "status": severity,
        "cycle": "5m_light_decision",
        "pending_count": status["task_summary"].get("pending", 0),
        "running_count": status["task_summary"].get("running", 0),
        "stale_pending_count": len(stale_pending),
        "stale_active_count": len(stale_active),
        "truth_backed_closure_gap_count": len(truth_backed_closure_gaps),
        "duplicate_active_signature_count": len(duplicate_signatures),
        "stale_pending_sample": stale_pending[:10],
        "stale_active_sample": stale_active[:10],
        "truth_backed_closure_gap_sample": truth_backed_closure_gaps[:10],
        "actions": [
            "safe detection is active",
            "stale-active writes failure_pattern; archival remains guarded by task lifecycle evidence",
        ],
    }


def worker_blockage_detector(status: dict[str, Any], evidence_rows: list[dict[str, Any]], result_rows: list[dict[str, Any]]) -> dict[str, Any]:
    workers: dict[str, Any] = {}
    for node in WORKERS:
        worker = status["workers"].get(node, {})
        last_evidence = last_node_event(evidence_rows, node)
        last_result = last_node_event(result_rows, node)
        ev_ts = parse_ts(last_evidence.get("timestamp") or last_evidence.get("created_at"))
        res_ts = parse_ts(last_result.get("timestamp") or last_result.get("completed_at"))
        evidence_age_h = round((now() - ev_ts).total_seconds() / 3600, 2) if ev_ts else None
        result_age_h = round((now() - res_ts).total_seconds() / 3600, 2) if res_ts else None
        current_task = worker.get("current_task") or ""
        heartbeat_ok = bool(worker.get("heartbeat_ok"))
        status_code = "ok"
        owner = "worker"
        if not heartbeat_ok:
            status_code = "offline_or_stale"
            owner = node
        elif current_task and evidence_age_h is not None and evidence_age_h > 2:
            status_code = "suspect_busy_without_evidence"
            owner = "cloud-hub-01"
        elif evidence_age_h is not None and evidence_age_h > 6:
            status_code = "heartbeat_ok_but_evidence_stale"
            owner = "cloud-hub-01"
        workers[node] = {
            "status": status_code,
            "owner": owner,
            "heartbeat_ok": heartbeat_ok,
            "heartbeat_age_seconds": worker.get("heartbeat_age_seconds"),
            "current_task": current_task,
            "worker_version": worker.get("worker_version") or "",
            "package_hash": str(worker.get("package_hash") or "")[:16],
            "last_evidence_age_hours": evidence_age_h,
            "last_result_age_hours": result_age_h,
            "last_evidence": last_evidence.get("file_id") or last_evidence.get("evidence_id") or last_evidence.get("path") or "",
        }
        if status_code in {"suspect_busy_without_evidence", "heartbeat_ok_but_evidence_stale"}:
            record_self_audit_action("worker_blockage_detector", "recovery_probe_or_state_reset_candidate", "warning", workers[node])
    return {
        "organ": "worker_blockage_detector",
        "status": "warning" if any(w["status"] != "ok" for w in workers.values()) else "ok",
        "cycle": "60s_status_plus_5m_decision",
        "workers": workers,
        "actions": ["detect heartbeat-ok/no-evidence cases before主控追问"],
    }


def strategy_gate_auto_verdict(result_rows: list[dict[str, Any]], experiment_rows: list[dict[str, Any]], strategy_rows: list[dict[str, Any]]) -> dict[str, Any]:
    verdicts: list[dict[str, Any]] = []
    for row in reversed(result_rows[-500:]):
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        structured = details.get("structured_backtest_result") or details.get("backtest_structured_result") or details.get("backtest_result") or {}
        decision = details.get("promotion_decision") or structured.get("promotion_decision") or {}
        if not structured and not decision:
            continue
        verdicts.append({
            "task_id": row.get("task_id"),
            "node_id": row.get("node_id"),
            "status": row.get("status"),
            "pair": structured.get("pair") or details.get("pair") or "",
            "timeframe": structured.get("timeframe") or details.get("timeframe") or "",
            "strategy": structured.get("strategy") or details.get("strategy") or "",
            "total_trades": structured.get("total_trades"),
            "profit_total_abs": structured.get("profit_total_abs"),
            "winrate": structured.get("winrate"),
            "max_drawdown": structured.get("max_drawdown"),
            "decision": decision,
        })
        if len(verdicts) >= 8:
            break
    status_code = "ok" if verdicts else "needs_structured_result"
    if not verdicts:
        record_self_audit_action(
            "strategy_gate_auto_verdict",
            "structured_backtest_result_needed",
            "info",
            {"reason": "no recent result row carried structured verdict fields"},
        )
    return {
        "organ": "strategy_gate_auto_verdict",
        "status": status_code,
        "cycle": "on_new_result_or_15m",
        "recent_verdict_count": len(verdicts),
        "recent_verdicts": verdicts,
        "experiment_pool_rows": len(experiment_rows),
        "strategy_pool_rows": len(strategy_rows),
        "actions": ["verdicts update dashboard; future V1.1.24 can promote/demote automatically with stricter guards"],
    }


def next_gate_planner(strategy_rows: list[dict[str, Any]], experiment_rows: list[dict[str, Any]], task_states: dict[str, dict[str, Any]]) -> dict[str, Any]:
    pending_actions: list[dict[str, Any]] = []
    active_text = json.dumps(list(task_states.values())[-200:], ensure_ascii=False)
    for row in reversed(strategy_rows[-100:]):
        status_text = str(row.get("status") or "")
        strategy = row.get("strategy_name") or row.get("strategy") or ""
        if "multi_tf" in status_text and strategy and "15m" not in active_text:
            pending_actions.append({
                "next_gate": "multi_timeframe_backtest",
                "strategy": strategy,
                "reason": status_text,
                "task_layer": "growth_task",
            })
        if "parameter" in status_text and strategy:
            pending_actions.append({
                "next_gate": "parameter_sweep",
                "strategy": strategy,
                "reason": status_text,
                "task_layer": "growth_task",
            })
        if len(pending_actions) >= 6:
            break
    return {
        "organ": "next_gate_planner",
        "status": "ready" if pending_actions else "waiting",
        "cycle": "after_auto_verdict_or_15m",
        "candidate_count": len(pending_actions),
        "candidates": pending_actions,
        "actions": ["planner emits claimable task candidates after verdict; no live tasks are generated here"],
    }


def capability_gap_scanner(
    failure_rows: list[dict[str, Any]],
    pool_health: dict[str, Any] | None = None,
) -> dict[str, Any]:
    buckets: Counter[str] = Counter()
    examples: dict[str, str] = {}
    seen_patterns: set[str] = set()
    historical_filtered = 0
    for row in failure_rows[-500:]:
        status = str(row.get("status") or "open").lower()
        if status in {"resolved", "closed", "archived", "history", "historical", "cold", "superseded"} or status.startswith("resolved_"):
            historical_filtered += 1
            continue
        # Retired-node precheck rows are append-only history, not current
        # control-plane incidents. They must not recreate a live backlog after
        # the topology has moved to Hub -> local-01.
        row_text = json.dumps(row, ensure_ascii=False).lower()
        if (
            row.get("pattern_id") == "fast_fail_precheck"
            and any(str(node).lower() in row_text for node in RETIRED_WORKERS)
        ):
            historical_filtered += 1
            continue
        identity = str(
            row.get("pattern_id")
            or row.get("pattern_name")
            or row.get("pattern")
            or row.get("root_cause")
            or ""
        ).strip()
        if identity and identity in seen_patterns:
            continue
        if identity:
            seen_patterns.add(identity)
        text = " ".join(str(row.get(k, "")) for k in ("pattern_name", "description", "root_cause", "immunity_rule")).lower()
        if "self_update" in text or "restart" in text:
            key = "worker_self_update_restart_health"
        elif "stale" in text or "claim" in text or "pending" in text or "state_reset" in text:
            key = "staleness_task_lifecycle"
        elif "config" in text or "pitfall21" in text or "exchange" in text:
            key = "handler_config_preserve"
        elif "freqai" in text:
            key = "freqai_capability"
        elif "backtest" in text or "pnl" in text or "fee" in text:
            key = "structured_backtest_and_strategy_verdict"
        else:
            key = "misc_engineering_gap"
        if (
            key == "staleness_task_lifecycle"
            and int((pool_health or {}).get("stale_active_count") or 0) == 0
            and int((pool_health or {}).get("truth_backed_closure_gap_count") or 0)
            == 0
        ):
            historical_filtered += 1
            continue
        buckets[key] += 1
        examples.setdefault(key, text[:180])
    backlog = []
    for key, count in buckets.most_common():
        if count >= 3:
            backlog.append({"gap": key, "count": count, "example": examples.get(key, "")})
    for item in backlog[:5]:
        record_self_audit_action(
            "capability_gap_scanner",
            "codex_backlog_candidate",
            "info",
            item,
            identity={"gap": item["gap"], "state": "active"},
        )
    return {
        "organ": "capability_gap_scanner",
        "status": "attention" if backlog else "ok",
        "cycle": "30m_failure_pattern_aggregation",
        "backlog_count": len(backlog),
        "active_unique_pattern_count": len(seen_patterns),
        "historical_filtered_count": historical_filtered,
        "backlog": backlog[:10],
        "actions": ["turn repeated failures into Codex backlog instead of主控人工归因"],
    }


def live_small_status(readiness: dict[str, Any]) -> dict[str, Any]:
    if not readiness:
        return {
            "status": "unknown",
            "ready": False,
            "blockers": ["live_small_readiness.json missing"],
            "next_action": "restore readiness snapshot",
        }
    ready = bool(readiness.get("ready")) or str(readiness.get("status") or "").lower() in {"ready", "pass", "passed"}
    blockers = readiness.get("blockers") or readiness.get("blocking_gates") or readiness.get("gates_failed") or []
    if isinstance(blockers, dict):
        blockers = [key for key, value in blockers.items() if value is False or str(value).lower() in {"failed", "blocked", "false"}]
    return {
        "status": readiness.get("status") or readiness.get("readiness") or ("ready" if ready else "not_ready"),
        "ready": ready,
        "blockers": blockers[:8] if isinstance(blockers, list) else [str(blockers)],
        "next_action": readiness.get("next_action") or readiness.get("next_shortest_path") or readiness.get("recommendation") or "",
        "capital_limit": readiness.get("capital_limit"),
        "authorization_scope_id": readiness.get("authorization_scope_id") or readiness.get("scope_id") or "",
    }


def recent_event_triggers(
    result_rows: list[dict[str, Any]],
    failure_rows: list[dict[str, Any]],
    freshness: dict[str, Any],
    readiness: dict[str, Any],
    state: dict[str, Any],
) -> list[dict[str, Any]]:
    triggers: list[dict[str, Any]] = []
    cutoff = now() - timedelta(minutes=15)
    for row in result_rows[-200:]:
        ts = parse_ts(row.get("timestamp") or row.get("completed_at") or row.get("created_at"))
        if not ts or ts < cutoff:
            continue
        status = str(row.get("status") or "").lower()
        if status in {"failed", "partial"}:
            triggers.append({
                "trigger": "task_failed_or_partial",
                "task_id": row.get("task_id") or "",
                "node_id": row.get("node_id") or "",
                "status": status,
            })
    for row in failure_rows[-100:]:
        ts = parse_ts(row.get("timestamp") or row.get("created_at"))
        if ts and ts >= cutoff:
            triggers.append({
                "trigger": "new_failure_pattern",
                "pattern": row.get("pattern_name") or row.get("pattern_id") or "",
                "status": row.get("status") or "",
            })
    checks = (freshness.get("checks") or {}) if isinstance(freshness, dict) else {}
    for node, check in checks.items():
        if str(check.get("status") or "").upper() in {"DEAD", "STALE", "DEGRADED"}:
            triggers.append({
                "trigger": "evidence_freshness_attention",
                "node_id": node,
                "status": check.get("status"),
                "age_hours": check.get("age_hours"),
            })
    previous = state.get("last_live_small_readiness_status")
    current = str((readiness or {}).get("status") or (readiness or {}).get("readiness") or "")
    if current and previous and current != previous:
        triggers.append({
            "trigger": "live_small_readiness_changed",
            "previous": previous,
            "current": current,
        })
    if current:
        state["last_live_small_readiness_status"] = current
    return triggers[:20]


def five_dimension_self_question(
    status: dict[str, Any],
    organs: dict[str, Any],
    result_rows: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
    strategy_rows: list[dict[str, Any]],
    experiment_rows: list[dict[str, Any]],
    failure_rows: list[dict[str, Any]],
    state: dict[str, Any],
) -> dict[str, Any]:
    readiness = read_json(REPORTS / "live_small_readiness.json", {}) or {}
    dashboard = read_json(SNAPSHOT, {}) or {}
    freshness = read_json(FRESHNESS_ALERT, {}) or {}
    scores = status.get("five_dimension_scores") or dashboard.get("five_dimension_scores") or {}
    score_delta = status.get("five_dimension_delta") or dashboard.get("five_dimension_score_delta") or {}
    numeric_scores = {key: float(value) for key, value in scores.items() if isinstance(value, (int, float))}
    weakest_dimension = min(numeric_scores, key=numeric_scores.get) if numeric_scores else "unknown"
    workers = organs.get("worker_blockage_detector", {}).get("workers", {})
    l01 = workers.get("local-01", {})
    l02 = {}
    task_summary_map = status.get("task_summary") or {}
    live_small = live_small_status(readiness)
    structured_backtests = 0
    positive_candidates = []
    for row in result_rows[-500:]:
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        structured = details.get("structured_backtest_result") or details.get("backtest_structured_result") or details.get("backtest_result") or {}
        if structured:
            structured_backtests += 1
            profit = structured.get("profit_total_abs")
            if isinstance(profit, (int, float)) and profit > 0:
                positive_candidates.append({
                    "task_id": row.get("task_id"),
                    "pair": structured.get("pair") or details.get("pair") or "",
                    "timeframe": structured.get("timeframe") or details.get("timeframe") or "",
                    "profit_total_abs": profit,
                    "winrate": structured.get("winrate"),
                })
    l02_ready = bool(l02.get("heartbeat_ok")) and not l02.get("current_task")
    root_manifest = read_json(CURRENT_ROOT_PACKAGE, {}) or {}
    hypothesis_supply = read_json(
        LEDGERS / "strategy_hypothesis_supply_state.json", {}
    ) or {}
    supply_status = str(hypothesis_supply.get("status") or "")
    supply_reason = str(hypothesis_supply.get("reason") or "")
    v7_supply_owner_active = bool(
        str(
            root_manifest.get("current_root_package_version")
            or root_manifest.get("version")
            or ""
        ).upper().startswith(("V7", "V8"))
        and supply_status in {
            "WAIT_WITH_REASON",
            "CANDIDATE_READY",
            "ACTIVE_CANDIDATE_PRESENT",
            "PENDING_OBSERVER_REFRESH",
        }
    )
    high_value_l02_candidates = []
    if l02_ready and high_value_l02_candidates:
        record_self_audit_action(
            "five_dimension_self_question",
            "retired_local02_high_value_candidate_set",
            "info",
            {"node_id": "local-02", "candidates": [], "reason": "node_retired_from_active_topology"},
        )
    questions = {
        "赚钱": {
            "question": "赚钱证据门是否推进到可裁决策略与 live_small 候选？",
            "status": "attention" if not live_small.get("ready") or not positive_candidates else "improving",
            "evidence": {
                "live_small": live_small,
                "structured_backtest_count": structured_backtests,
                "positive_candidate_count": len(positive_candidates),
                "strategy_pool_rows": len(strategy_rows),
                "experiment_pool_rows": len(experiment_rows),
            },
            "next_action": live_small.get("next_action") or "继续参数小矩阵、多周期、手续费后净收益验证",
        },
        "效率": {
            "question": "工蜂是否把空闲转成高价值产证，而不是重复轻任务？",
            "status": (
                "canonical_wait"
                if v7_supply_owner_active and supply_status == "WAIT_WITH_REASON"
                else "canonical_candidate_ready"
                if v7_supply_owner_active and supply_status == "CANDIDATE_READY"
                else "candidate_ready"
                if l02_ready
                else "watch"
            ),
            "evidence": {
                "task_summary": {k: task_summary_map.get(k) for k in ("pending", "running", "claimed", "completed", "failed", "partial")},
                "local_01": {"status": l01.get("status"), "current_task": l01.get("current_task"), "last_evidence_age_hours": l01.get("last_evidence_age_hours")},
                "local_02": {"status": l02.get("status"), "current_task": l02.get("current_task"), "last_evidence_age_hours": l02.get("last_evidence_age_hours")},
                "hypothesis_supply_status": supply_status,
                "hypothesis_supply_reason": supply_reason,
                "canonical_supply_owner_active": v7_supply_owner_active,
            },
            "next_action": (
                f"由 V7 hypothesis supply / observer 决定下一刀；当前 {supply_status}: {supply_reason}"
                if v7_supply_owner_active
                else "local-02 可优先承接参数小矩阵 / futures matrix / FreqAI capability"
                if l02_ready
                else "保持 claim/pool 观测"
            ),
        },
        "稳定": {
            "question": "daemon、任务池、worker heartbeat 是否有隐藏阻塞？",
            "status": organs.get("pool_health_probe", {}).get("status", "unknown"),
            "evidence": {
                "daemon_status": status.get("daemon_status") or dashboard.get("daemon_status"),
                "pool_health": organs.get("pool_health_probe", {}),
                "worker_blockage": organs.get("worker_blockage_detector", {}),
            },
            "next_action": "仅在 stale active / evidence DEAD / worker blocked 时触发 recovery 候选",
        },
        "证据": {
            "question": "结果是否有 evidence/result/ledger/dashboard 四段闭环？",
            "status": "ok" if status.get("evidence_summary", {}).get("latest_timestamp") or evidence_rows else "attention",
            "evidence": {
                "recent_evidence_rows": len(evidence_rows),
                "freshness_status": freshness.get("status") or freshness.get("overall_status"),
                "freshness_checks": freshness.get("checks", {}),
            },
            "next_action": "freshness DEGRADED 时生成本机 evidence 恢复候选",
        },
        "进化": {
            "question": "重复问题是否沉淀成 failure_patterns / backlog / 自愈规则？",
            "status": organs.get("capability_gap_scanner", {}).get("status", "unknown"),
            "evidence": {
                "failure_pattern_tail_count": len(failure_rows),
                "capability_gaps": organs.get("capability_gap_scanner", {}).get("backlog", []),
                "next_gate_candidates": organs.get("next_gate_planner", {}).get("candidates", []),
            },
            "next_action": "高频故障归并为 Codex backlog，不让主控重复归因",
        },
    }
    event_triggers = recent_event_triggers(result_rows, failure_rows, freshness, readiness, state)
    push_alerts = [
        item for item in event_triggers
        if item.get("trigger") in {"evidence_freshness_attention", "live_small_readiness_changed", "task_failed_or_partial"}
    ]
    if live_small.get("ready") or positive_candidates:
        push_alerts.append({"trigger": "money_candidate_or_live_small_gate", "ready": live_small.get("ready"), "positive_candidate_count": len(positive_candidates)})
    for alert in push_alerts:
        record_self_audit_alert("five_dimension_self_question", str(alert.get("trigger")), "warning", alert)
    next_unique_root = (
        live_small.get("next_action")
        or ((organs.get("capability_gap_scanner", {}).get("backlog") or [{}])[0]).get("gap")
        or "维持自问自检，等待新 evidence/result 触发下一轮"
    )
    record = {
        "event": "five_dimension_self_question_cycle",
        "timestamp": now_iso(),
        "cycle_id": CONFIG["cycle_id"],
        "status": "attention" if push_alerts or str(weakest_dimension).lower() in {"profit", "profitability", "赚钱"} else "ok",
        "weakest_dimension": weakest_dimension,
        "scores": scores,
        "score_delta": score_delta,
        "questions": questions,
        "l02_high_value_candidates": high_value_l02_candidates if l02_ready else [],
        "hypothesis_supply": {
            "status": supply_status,
            "reason": supply_reason,
            "generated_at": hypothesis_supply.get("generated_at"),
            "canonical_owner_active": v7_supply_owner_active,
        },
        "l01_focus": "dry-run/lifecycle/heartbeat/evidence" if l01.get("status") != "ok" else "maintain dry-run evidence line",
        "hub_focus": "pool/daemon/dashboard/readiness/daily_report/strategy_pool_consistency",
        "event_triggers": event_triggers,
        "push_required": bool(push_alerts),
        "push_policy": "silent_normal; queue QQ alert candidates only for exception/net-positive/live_small/resource/auth cases",
        "next_unique_root": next_unique_root,
        "live_forbidden": True,
    }
    atomic_write_json(FIVE_DIMENSION_SELF_QUESTION_LATEST, record, 0o644)
    append_jsonl_on_change(
        FIVE_DIMENSION_SELF_QUESTION,
        record,
        state_key="five_dimension_self_question",
        stable_payload={
            "status": record.get("status"),
            "weakest_dimension": record.get("weakest_dimension"),
            "scores": record.get("scores"),
            "l02_high_value_candidates": record.get("l02_high_value_candidates"),
            "l01_focus": record.get("l01_focus"),
            "hub_focus": record.get("hub_focus"),
            "event_triggers": [
                str(item.get("trigger") or "")
                for item in (record.get("event_triggers") or [])
                if isinstance(item, dict)
            ],
            "push_required": record.get("push_required"),
            "next_unique_root": record.get("next_unique_root"),
            "live_forbidden": record.get("live_forbidden"),
        },
    )
    return record


def compact_self_audit_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    organs = snapshot.get("organs") or {}
    compact_organs = {}
    for name, organ in organs.items():
        compact_organs[name] = {
            "status": organ.get("status"),
            "cycle": organ.get("cycle"),
            "counts": {
                key: value for key, value in organ.items()
                if key.endswith("_count") or key in {"asset_count", "candidate_count", "recent_verdict_count", "backlog_count"}
            },
        }
    five = snapshot.get("five_dimension_self_question") or {}
    return {
        "event": "self_audit_organs_cycle",
        "generated_at": snapshot.get("generated_at"),
        "cycle_id": snapshot.get("cycle_id"),
        "root_package_version": snapshot.get("root_package_version"),
        "status": snapshot.get("status"),
        "open_attention_count": snapshot.get("open_attention_count"),
        "organs": compact_organs,
        "five_dimension": {
            "status": five.get("status"),
            "weakest_dimension": five.get("weakest_dimension"),
            "push_required": five.get("push_required"),
            "next_unique_root": five.get("next_unique_root"),
            "l02_candidate_count": len(five.get("l02_high_value_candidates") or []),
        },
    }


def write_self_audit_report(snapshot: dict[str, Any]) -> None:
    organs = snapshot.get("organs") or {}
    lines = [
        "# cloud-hub-01 self-audit organs 001",
        "",
        f"生成时间: {snapshot.get('generated_at')}",
        "",
        "## 工程判断",
        "",
        "现有 self_operating_daemon 已具备水位补任务、freshness recovery、worker_utilization、failure_patterns、pool 草案和 dashboard snapshot。此次补丁把主控/GPT 反复追问的 6 个镜照固化为 daemon 内部低耗自问器官。",
        "",
        "## 6 个镜照器官落点",
        "",
        "| 器官 | 当前落点 | 周期 | 状态 |",
        "|---|---|---|---|",
    ]
    for name in (
        "pool_health_probe",
        "worker_blockage_detector",
        "strategy_asset_audit",
        "strategy_gate_auto_verdict",
        "next_gate_planner",
        "capability_gap_scanner",
        "five_dimension_self_question",
    ):
        organ = organs.get(name, {})
        lines.append(f"| {name} | `/opt/quant-fabric/10_scripts/self_operating_daemon.py` | {organ.get('cycle', 'n/a')} | {organ.get('status', 'unknown')} |")
    five = snapshot.get("five_dimension_self_question") or {}
    lines.extend([
        "",
        "## 五维自问结果",
        "",
        f"- weakest_dimension: {five.get('weakest_dimension', 'unknown')}",
        f"- push_required: {five.get('push_required', False)}",
        f"- next_unique_root: {five.get('next_unique_root', '')}",
        f"- local-02 high-value candidates: {len(five.get('l02_high_value_candidates') or [])}",
        "",
        "## 新增账本 / 快照",
        "",
        "- `/opt/quant-fabric/14_ledgers/self_audit_organs.jsonl`",
        "- `/opt/quant-fabric/14_ledgers/self_audit_actions.jsonl`",
        "- `/opt/quant-fabric/14_ledgers/self_audit_alerts.jsonl`",
        "- `/opt/quant-fabric/14_ledgers/five_dimension_self_question.jsonl`",
        "- `/opt/quant-fabric/04_reports/self_audit_organs_snapshot.json`",
        "- `/opt/quant-fabric/04_reports/cloud-hub-01_self_audit_organs_001.md`",
        "",
        "## 低耗原则",
        "",
        "自审器官只读取尾部账本、snapshot 与策略目录轻量元数据；不查重 SQLite、不 SSH 扫本地 Windows、不触发交易、不调用大模型。",
        "",
        "## 立即施工与 V1.1.24 边界",
        "",
        "- 已立即施工: 发现、归口、入账、dashboard 标注、候选动作生成。",
        "- V1.1.24 候选: 自动 archive stale pending、策略文件跨节点部署器官、handler 子检查粒度、worker fallback bug 修复。",
        "",
        "## 总体状态",
        "",
        f"- open attention: {snapshot.get('open_attention_count')}",
        f"- dashboard field: `self_audit_organs`",
        "- live_small: 未触发，不改变授权域。",
        "",
    ])
    atomic_write_text(SELF_AUDIT_REPORT_PATH, "\n".join(lines) + "\n", 0o644)


def run_self_audit_organs(status: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    task_rows = read_jsonl(TASKS, tail=4000)
    result_rows = read_jsonl(RESULTS, tail=2000)
    evidence_rows = read_jsonl(EVIDENCE, tail=3000)
    failure_rows = read_jsonl(FAILURE_PATTERNS, tail=5000)
    strategy_rows = read_jsonl(LEDGERS / "strategy_pool.jsonl", tail=1000)
    experiment_rows = read_jsonl(LEDGERS / "experiment_pool.jsonl", tail=1000)
    pool_health = pool_health_probe(status, task_rows, result_rows)
    organs = {
        "pool_health_probe": pool_health,
        "worker_blockage_detector": worker_blockage_detector(status, evidence_rows, result_rows),
        "strategy_asset_audit": strategy_asset_audit(strategy_rows),
        "strategy_gate_auto_verdict": strategy_gate_auto_verdict(result_rows, experiment_rows, strategy_rows),
        "next_gate_planner": next_gate_planner(strategy_rows, experiment_rows, status["task_states"]),
        "capability_gap_scanner": capability_gap_scanner(failure_rows, pool_health),
    }
    five_question = five_dimension_self_question(
        status,
        organs,
        result_rows,
        evidence_rows,
        strategy_rows,
        experiment_rows,
        failure_rows,
        state,
    )
    organs["five_dimension_self_question"] = {
        "organ": "five_dimension_self_question",
        "status": five_question.get("status"),
        "cycle": "60s_status_plus_event_trigger_plus_daily_summary",
        "weakest_dimension": five_question.get("weakest_dimension"),
        "push_required": five_question.get("push_required"),
        "next_unique_root": five_question.get("next_unique_root"),
        "l02_high_value_candidate_count": len(five_question.get("l02_high_value_candidates") or []),
        "actions": ["normal cycles are silent; exception/net-positive/live_small/resource/auth cases are queued for QQ alerting"],
    }
    open_attention = sum(1 for organ in organs.values() if organ.get("status") not in {"ok", "ready", "waiting"})
    snapshot = {
        "generated_at": now_iso(),
        "cycle_id": CONFIG["cycle_id"],
        "root_package_version": root_package_manifest()["version"],
        "status": "attention" if open_attention else "ok",
        "open_attention_count": open_attention,
        "organs": organs,
        "five_dimension_self_question": five_question,
        "ledger_path": str(SELF_AUDIT_LEDGER),
        "actions_path": str(SELF_AUDIT_ACTIONS),
        "alerts_path": str(SELF_AUDIT_ALERTS),
        "five_dimension_self_question_path": str(FIVE_DIMENSION_SELF_QUESTION),
        "report_path": str(SELF_AUDIT_REPORT_PATH),
        "low_cost_policy": {
            "reads_tail_ledgers_only": True,
            "no_model_call": True,
            "no_trade_or_live_action": True,
            "no_windows_direct_access": True,
        },
    }
    compact = compact_self_audit_snapshot(snapshot)
    atomic_write_json(SELF_AUDIT_COMPACT_LATEST, compact, 0o644)
    append_jsonl_on_change(
        SELF_AUDIT_LEDGER,
        compact,
        state_key="self_audit_organs",
        stable_payload={
            key: value
            for key, value in compact.items()
            if key != "generated_at"
        },
    )
    atomic_write_json(SELF_AUDIT_SNAPSHOT, snapshot, 0o644)
    write_self_audit_report(snapshot)
    state["last_self_audit_at"] = snapshot["generated_at"]
    return snapshot


def collect_status() -> dict[str, Any]:
    snapshot = read_json(SNAPSHOT, {}) or {}
    freshness_alert = read_json(FRESHNESS_ALERT, {}) or {}
    states = latest_task_states()
    workers = {node: latest_worker(node) for node in WORKERS}
    scores, delta = latest_scores(snapshot)
    resources = system_resources()
    summary = task_summary(states)
    blocked_nodes = {
        node_id for node_id, worker in workers.items()
        if worker.get("dispatch_blockers")
    }
    externally_blocked = []
    for task in states.values():
        if str(task.get("status") or "") not in ACTIVE_STATUSES:
            continue
        params = task.get("params") or {}
        target = (
            task.get("target_node")
            or task.get("node_id")
            or (params.get("route_decision") or {}).get("selected_node")
            or (params.get("governance_signature_fields") or {}).get("worker_target")
        )
        if target in blocked_nodes:
            externally_blocked.append(str(task.get("task_id") or ""))
    summary["externally_blocked_active"] = len(externally_blocked)
    summary["externally_blocked_task_ids"] = externally_blocked
    summary["dispatchable_active_count"] = max(
        int(summary.get("active_count") or 0) - len(externally_blocked), 0
    )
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


def canonical_factory_next_direction(factory_state: dict[str, Any]) -> str:
    root_manifest = read_json(CURRENT_ROOT_PACKAGE, {}) or {}
    root_version = str(
        root_manifest.get("current_root_package_version")
        or root_manifest.get("version")
        or ""
    ).upper()
    information_gain = read_json(V81_INFORMATION_GAIN_LATEST, {}) or {}
    if (
        root_version in {"V8.1", "V9"}
        and information_gain.get("status") == "ORTHOGONAL_SAMPLE_WAIT"
    ):
        wake = information_gain.get("wake") or {}
        counts = wake.get("remaining_operator_event_counts") or {}
        threshold = wake.get("minimum_operator_events") or "UNKNOWN"
        flow = counts.get("cross_asset_flow_crowding", "UNKNOWN")
        deleveraging = counts.get("cross_asset_deleveraging", "UNKNOWN")
        return (
            "%s ORTHOGONAL_SAMPLE_WAIT: cross_asset_flow_crowding=%s, "
            "cross_asset_deleveraging=%s, pre-registered threshold=%s; "
            "wait for changed point-in-time data identity and exactly one untested operator "
            "to reach threshold before emitting one outcome-blind family trial."
        ) % (root_version, flow, deleveraging, threshold)
    durable = read_json(DURABLE_WORKER_AUTONOMY_STATE, {}) or {}
    if str(durable.get("status") or "").startswith("BLOCKED_ADMIN_RECOVERY"):
        blocked = [
            node_id
            for node_id, row in (durable.get("workers") or {}).items()
            if row.get("blockers")
        ]
        return (
            "ENGINEERING_RUNTIME_BLOCKED: %s 尚未完成 SHA 固定的管理员恢复；"
            "禁止重复派发更新、freshness 或研究任务。恢复后再执行 credential cutover、"
            "lease continuity 与 canonical absorption canary。"
        ) % (", ".join(sorted(blocked)) or "worker")
    governor = factory_state.get("strategy_hypothesis_governor") or {}
    candidate_state = factory_state.get("strategy_family_candidates") or {}
    scheduler = factory_state.get("scheduler") or {}
    eligible = [
        row for row in governor.get("blueprint_evaluations") or []
        if row.get("eligible")
    ]
    next_candidate = (eligible[0] if eligible else {}).get("candidate_id")
    if governor.get("status") == "PROPOSAL_READY":
        candidate_id = governor.get("selected_candidate_id") or next_candidate or "UNKNOWN"
        return "Governor 已形成可证伪正交假说 %s；等待 observer 通过标准链物化与派发。" % candidate_id
    reason = str(governor.get("reason") or "")
    if reason == "DAILY_INFORMATION_BUDGET_EXHAUSTED":
        budget_day = governor.get("budget_day") or "UNKNOWN"
        budget_timezone = governor.get("budget_timezone") or "Asia/Shanghai"
        suffix = "；待测正交蓝图=%s" % next_candidate if next_candidate else ""
        return "工厂日 %s 假说预算已用尽，等待下一 %s 工厂日%s。" % (
            budget_day,
            budget_timezone,
            suffix,
        )
    if reason in {
        "ORTHOGONAL_BLUEPRINT_SPACE_EXHAUSTED",
        "REVIEWED_PRIMITIVE_SPACE_EXHAUSTED",
    }:
        asset = governor.get("asset") or "BNB/USDT:USDT"
        return (
            "%s 当前已审阅机制语法已耗尽；这是资产内 WAIT_WITH_REASON，"
            "不代表三资产研究空间耗尽，也不复活 COLD 父系。"
        ) % asset
    dispatchable = (
        candidate_state.get("dispatchable_candidate")
        or candidate_state.get("active_candidate")
        or {}
    )
    if dispatchable:
        candidate_id = dispatchable.get("candidate_id") or "UNKNOWN"
        return "候选 %s 已进入标准研究链；等待当前阶段证据。" % candidate_id
    parked = candidate_state.get("parked_candidates") or []
    if parked:
        candidate_id = (parked[0] or {}).get("candidate_id") or "UNKNOWN"
        return (
            "候选 %s 仅处于独立 OOS 时间封印等待，不占执行槽；"
            "其他资产高价值研究可继续竞争。"
        ) % candidate_id
    direction = scheduler.get("next_direction") or "WAIT_WITH_REASON"
    if direction.startswith("The bounded ADX selector also failed"):
        return "bounded ADX selector 已证伪；冷归档当前父系，等待真正的新策略族假说。"
    return direction


def update_dashboard_snapshot(status: dict[str, Any], pools: dict[str, Any], created_tasks: list[str], utilization: list[dict[str, Any]]) -> None:
    snapshot = dict(status["snapshot"])
    live_snapshot = read_json(LIVE_SNAPSHOT, {}) or {}
    self_audit_snapshot = read_json(SELF_AUDIT_SNAPSHOT, {}) or {}
    root_manifest = root_package_manifest()
    factory_state = read_json(LEDGERS / "bnb_factory_state.json", {}) or {}
    v6_shadow = read_json(LEDGERS / "v6_evolution_shadow_state.json", {}) or {}
    model_cost_state = read_json(REPORTS / "v6_model_cost_routing_state.json", {}) or {}
    level_gate = factory_state.get("level_gate") or {}
    factory_next_direction = canonical_factory_next_direction(factory_state)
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
        "self_audit_organs": self_audit_snapshot,
        "self_audit_organs_report": str(SELF_AUDIT_REPORT_PATH),
        "root_version": root_manifest["version"],
        "root_package_version": root_manifest["version"],
        "root_package": {
            "current_root_package_version": root_manifest["version"],
            "path": root_manifest["path"],
            "sha256": root_manifest["sha256"],
            "line_count": root_manifest["line_count"],
            "landed_at": root_manifest["landed_at"],
            "v2_archive_path": root_manifest["v2_archive_path"],
            "boundary": root_manifest["boundary"],
            "live_small_default": root_manifest["live_small_default"],
        },
        "v6_operating_state": {
            "mode": "赚钱证据自治进化工厂",
            "hot_asset": factory_state.get("asset") or "BNB/USDT:USDT",
            "trading_evidence_level": level_gate.get("current_level") or "UNKNOWN",
            "factory_autonomy_level": (
                (level_gate.get("factory_autonomy_maturity") or {}).get("grade") or "UNKNOWN"
            ),
            "verified_positive": factory_state.get("verified_positive", 0),
            "forward_candidate": factory_state.get("forward_candidate", 0),
            "live_small_readiness": factory_state.get("live_small_readiness", "NOT_READY"),
            "decision_to_evolution": v6_shadow.get("decision_to_evolution_loop") or {},
            "model_cost_routing": model_cost_state,
            "daily_report_schedule": {
                "generator_owner": "system_cron",
                "generator_time_bjt": "06:00",
                "delivery_owner": "Hermes",
                "delivery_time_bjt": "06:05",
            },
        },
        "cron_governance": {
            "daily_report_generator": "system_cron_single_writer",
            "daily_report_time_bjt": "06:00",
            "hermes_delivery_time_bjt": "06:05",
            "duplicate_10am_generation": "RETIRED",
        },
        "current_strategy_bottleneck": (
            factory_next_direction
        ),
        "profit_note": (
            "Use canonical BNB factory_state only; historical live_snapshot and old strategy rows "
            "are drilldown/COLD and cannot open promotion gates."
        ),
        "hot_cold_policy": {
            "hot_asset": factory_state.get("asset") or "BNB/USDT:USDT",
            "cold_residuals_visible_in_main": False,
            "legacy_live_snapshot_role": "DRILLDOWN_ONLY",
            "cold_must_not_feed_ranking_scheduler": True,
        },
    })
    atomic_write_json(SNAPSHOT, snapshot, 0o644)


def worker_report_label(worker: dict[str, Any]) -> str:
    heartbeat = "heartbeat 正常" if worker.get("heartbeat_ok") else "heartbeat 异常"
    label = f"{heartbeat} / {worker.get('worker_version', 'N/A')}"
    blockers = worker.get("dispatch_blockers") or []
    if blockers:
        label += " / dispatch 阻断=" + ",".join(map(str, blockers))
    if worker.get("identity_conflict"):
        label += " / 存在未接纳影子身份"
    return label


def update_continuity(status: dict[str, Any], created_tasks: list[str]) -> None:
    workers = status["workers"]
    summary = status["task_summary"]
    scores = status["five_dimension_scores"]
    root_manifest = root_package_manifest()
    factory_state = read_json(LEDGERS / "bnb_factory_state.json", {}) or {}
    v6_shadow = read_json(LEDGERS / "v6_evolution_shadow_state.json", {}) or {}
    level_gate = factory_state.get("level_gate") or {}
    trading_level = level_gate.get("current_level") or "UNKNOWN"
    autonomy = (level_gate.get("factory_autonomy_maturity") or {}).get("grade") or "UNKNOWN"
    verified = factory_state.get("verified_positive", 0)
    forward = factory_state.get("forward_candidate", 0)
    live_ready = factory_state.get("live_small_readiness", "NOT_READY")
    hot_asset = factory_state.get("asset") or "BNB/USDT:USDT"
    next_direction = canonical_factory_next_direction(factory_state)
    evolution = v6_shadow.get("decision_to_evolution_loop") or {}
    ts = now_iso()
    continuity = f"""# 分布式量化协作组连续上下文包 V1

生成时间: {ts}
主根包: `{root_manifest['path']}`
当前阶段: {root_manifest['version']} 赚钱证据自治进化工厂；daemon 负责轻量状态与 dashboard 镜像，不替代 factory_state 裁决。
根包边界: 根包不是任务派发表，不直接触发 worker 升级、任务创建或 live_small。
HOT: {hot_asset} / Binance USDT-M Futures
交易证据等级: {trading_level}
工程自治等级: {autonomy}
硬门: verified_positive={verified}, forward_candidate={forward}, live_small={live_ready}

## 当前 Worker

| 节点 | 版本 | current_task | heartbeat | package_hash |
|---|---|---|---|---|
| local-01 | {workers['local-01'].get('worker_version', 'N/A')} | {workers['local-01'].get('current_task') or ''} | {'正常' if workers['local-01'].get('heartbeat_ok') else '异常'} | {str(workers['local-01'].get('package_hash') or '')[:12]} |
| retired | local-02 / 二号机 | 永久退出当前运行拓扑；仅保留审计历史 | - |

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

- 当前唯一根: {next_direction}
- decision-to-evolution: {evolution.get('status') or 'UNKNOWN'} / {evolution.get('next_action') or 'WAIT_WITH_REASON'}
- COLD 不回流 HOT；thin positive、历史诊断和单一失败切片不得晋级。
- live_small 保持 {live_ready}，不得由根包或 daemon 自动打开。

## 下一步

1. 有新策略族可证伪假说时，Hub 生成最小 affected-slice。
2. local-01 只承接轻量一致性、doctor 与快速否决。
3. local-02 / 二号机不再进入当前任务、调度、心跳或阻断面；历史证据仅供审计。
4. 无新假说时保持 WAIT_WITH_REASON，不为忙碌制造任务。
5. 每日北京时间 06:00 单写主报，Hermes 06:05 只读投递。

## 关键报告

- `/opt/quant-fabric/04_reports/daily_report_{datetime.now().strftime('%Y%m%d')}.md`
- `/opt/quant-fabric/14_ledgers/bnb_factory_state.json`
- `/opt/quant-fabric/14_ledgers/v6_evolution_shadow_state.json`
"""
    atomic_write_text(ROOT_SEED / "project_continuity_pack_v1.md", continuity, 0o644)

    current = f"""# cloud-hub-01 当前状态

**更新时间**: {ts}
**根包**: {root_manifest['version']} 赚钱证据自治进化工厂
**根包路径**: {root_manifest['path']}
**根包 SHA256**: {root_manifest['sha256']}
**daemon**: self_operating_daemon 已作为主循环运行
**日报**: system cron 06:00 BJT 单写入；Hermes 06:05 只读投递
**五维**: {json.dumps(scores, ensure_ascii=False)}

## 运行概览

| 项目 | 状态 |
|---|---|
| cloud-hub-api | {status['cloud_hub_status'].get('cloud_hub_api')} |
| Hermes Gateway | {status['cloud_hub_status'].get('hermes_gateway')} |
| local-01 | {worker_report_label(workers['local-01'])} |
| local-02 / 二号机 | 永久退出当前运行拓扑；仅保留审计历史 |
| pending/running | {summary.get('pending', 0)} / {summary.get('running', 0)}；external_blocked={summary.get('externally_blocked_active', 0)}；dispatchable={summary.get('dispatchable_active_count', 0)} |
| HOT | {hot_asset} |
| 交易/工程等级 | {trading_level} / {autonomy} |
| hard gates | verified={verified}, forward={forward}, live_small={live_ready} |

## 当前卡点

{next_direction}

## 本轮 daemon 动作

{chr(10).join('- ' + tid for tid in created_tasks) if created_tasks else '- 本轮未新增任务，水位/去重规则生效。'}
"""
    atomic_write_text(REPORTS / "current_status.md", current, 0o644)

    next_actions = f"""# cloud-hub-01 下一步动作

**更新时间**: {ts}
**主循环**: self_operating_daemon

## 近期动作

1. 保持 daemon 60 秒轻状态层。
2. 只在 BNB HOT 存在新证据缺口和可证伪假说时派发任务。
3. local-01: 轻量一致性、doctor、快速否决。
4. local-01按当前唯一工蜂能力承接任务；local-02历史不回流。
5. 无高价值任务时 WAIT_WITH_REASON；COLD 不回流 HOT。

## live_small

verified_positive={verified}, forward_candidate={forward}, live_small={live_ready}。不启动 live，不配置新交易密钥。

## 资源

当前资源评估: {'偏紧，daemon 将降频/少派任务' if resource_tight(status['resources']) else '可支撑轻量 daemon 和小批量 worker 任务'}。
"""
    atomic_write_text(REPORTS / "next_actions.md", next_actions, 0o644)
    atomic_write_json(REPORTS / "next_actions.json", {
        "generated_at": ts,
        "root_version": root_manifest["version"],
        "hot_asset": hot_asset,
        "trading_evidence_level": trading_level,
        "factory_autonomy_level": autonomy,
        "hard_gates": {
            "verified_positive": verified,
            "forward_candidate": forward,
            "live_small_readiness": live_ready,
        },
        "next_action": evolution.get("next_action") or "WAIT_WITH_REASON",
        "reason": next_direction,
        "owner": evolution.get("owner") or "Hub",
        "live_forbidden": True,
    }, 0o644)

    latest_pack = f"""分布式量化协作组连续包 latest
生成时间: {ts}
当前阶段: {root_manifest['version']} 主根包已落盘，self_operating_daemon 主循环持续运行。
HOT: {hot_asset}
当前等级: trading={trading_level}, factory={autonomy}
硬门: verified_positive={verified}, forward_candidate={forward}, live_small={live_ready}
当前卡点: {next_direction}
五维评分: {json.dumps(scores, ensure_ascii=False)}
任务池: pending={summary.get('pending', 0)}, running={summary.get('running', 0)}, completed={summary.get('completed', 0)}
local-01: version={workers['local-01'].get('worker_version', 'N/A')}, heartbeat={'ok' if workers['local-01'].get('heartbeat_ok') else 'stale'}, current_task={workers['local-01'].get('current_task') or ''}
local-02: retired_from_current_topology=true, audit_history_only=true
任务可执行性: active={summary.get('active_count', 0)}, external_blocked={summary.get('externally_blocked_active', 0)}, dispatchable={summary.get('dispatchable_active_count', 0)}
报告: /opt/quant-fabric/04_reports/daily_report_{datetime.now().strftime('%Y%m%d')}.md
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
| local-02 / 二号机 | retired | - | - | audit_history_only |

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
    root_manifest = root_package_manifest()
    append_jsonl(FIVE_DIMENSION_METRICS, {
        "event": "five_dimension_metrics",
        "generated_at": now_iso(),
        "cycle_id": CONFIG["cycle_id"],
        "root_version": root_manifest["version"],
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


"""Source-only fixed r12 hook, appended to the existing daemon; no generic CLI."""
_R9_SCOPE_SHA = 'aceda9ac017f389aa3bf5d9e073334f613417f6798652be3692a0819cf286536'
_R9_BUILD = '04_reports/r19-owned-v2-threeleaf-a3-900s-scope-20261021-r12/SCOPE_BUILD.json'
_R9_BUILD_SHA = 'e0b11e12f37085db0238ce24a229da9e6e6a4f8d2ca2471286af4afdda9f6dca'
_R9_FIRST = '2026-10-21T18:00:00+00:00'
_R9_SCOPE_END = '2026-10-21T19:30:00+00:00'
_R9_POLICY_PREFIX = 'economic-loop-c01-finite-det-r19v2-r19ft921k-e'
_R9_KEY = 'fixed_r12_original_advance'
_R9_EPOCH_SECONDS = 1800
# Only an exact revoked predecessor can represent pre-registration epoch0.
_R9_PREDECESSOR_REF = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921h-e1/policy.json',
    'sha256':'db432962f55c810ab51050b2f81f96a74bfe48e8b435b3f5f3e23c77f3757fe9'}
_R9_PREDECESSOR_REGISTRY_SHA = 'bd2530dda7e1a2d9be7d7e3c1e46ec6f2f41f108b73fb1c969c5758f19aec428'
# Exact actual Root receipts; a later Scope requires a new whole-pinned freeze.
_R9_RECEIPT_REF = {'path': '11_packages/research_supply/intake-53daaa2e2d622e9dd49cba3eb3aeb6eb0e2fd83e99361c488cc3e109d6e21b1e/delegation-receipt.json', 'sha256': '7aa5e512d752305ad89bbc5d21ca7da1e4b6dadbf47ad95a8019c5a8132f8422'}
_R9_BUDGET_REF = {'path':'MAIN_R10_SINGLE_ISSUER_MEASUREMENT_BUDGET_R2.json',
    'sha256':'ed4f1f6b83662953ac9fd51f151101853e5c01241d4aac887fd2deb03590cd4c'}
_R9_BUDGET_SHA = 'ed4f1f6b83662953ac9fd51f151101853e5c01241d4aac887fd2deb03590cd4c'
_R9_SCOPE_REF = {'path':'04_reports/r19-owned-v2-threeleaf-a3-900s-scope-20261021-r12/scope.json',
    'sha256':'aceda9ac017f389aa3bf5d9e073334f613417f6798652be3692a0819cf286536'}


def _r9_need(ok, code):
    if not ok:
        raise ValueError('fixed_r9_tick:' + code)


def _r9_read_json(relative, cap, expected_sha=None):
    """Only fixed/internal paths; no external command or file interface."""
    import stat
    _r9_need(type(relative) is str and not relative.startswith('/') and
             all(p not in ('', '.', '..') for p in relative.split('/')), 'PATH')
    path = ROOT / relative
    for part in (path, *path.parents):
        s = part.lstat()
        _r9_need(not stat.S_ISLNK(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022, 'PROTECTION')
    before = path.lstat()
    key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
    _r9_need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 < before.st_size <= cap, 'FILE_BOUND')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
        _r9_need(key(os.fstat(stream.fileno())) == key(before), 'OPEN_CHANGED')
        raw = stream.read(cap + 1)
        _r9_need(key(os.fstat(stream.fileno())) == key(before) == key(path.lstat()), 'READ_CHANGED')
    _r9_need(len(raw) == before.st_size and
             (expected_sha is None or hashlib.sha256(raw).hexdigest() == expected_sha), 'WHOLE')
    def unique(items):
        result = {}
        for k, v in items:
            _r9_need(k not in result, 'JSON_DUPLICATE')
            result[k] = v
        return result
    value = json.loads(raw, object_pairs_hook=unique,
                       parse_constant=lambda _: _r9_need(False, 'JSON_NONFINITE'))
    _r9_need(type(value) is dict, 'OBJECT')
    return value, hashlib.sha256(raw).hexdigest()


def _r9_next_action(snapshot, prior, at):
    """Pure scheduling hint. Only the original issuer can authorize/commit."""
    _r9_need(type(prior) is dict and type(snapshot) is dict and
             set(snapshot) == {'registered_epoch', 'publication', 'issued_epochs', 'consumer_hint', 'program_publication'} and
             type(at) is datetime and at.tzinfo is not None, 'INPUT_TYPES')
    start = datetime.fromisoformat(_R9_FIRST)
    if at < start - timedelta(seconds=300):
        return {'status': 'WAIT_FIRST_WINDOW'}
    if at >= datetime.fromisoformat(_R9_SCOPE_END):
        return {'status': 'FINITE_SCOPE_EXPIRED'}
    epoch = snapshot['registered_epoch']
    _r9_need(type(epoch) is int and 0 <= epoch <= 3, 'REGISTERED_EPOCH')
    _r9_need(type(snapshot['publication']) is bool, 'PUBLICATION_TYPE')
    _r9_need(type(snapshot['consumer_hint']) is str and re.fullmatch('[0-9a-f]{64}', snapshot['consumer_hint']), 'HINT_TYPE')
    # Epoch0 is produced only by the exact disabled predecessor cut below.
    if epoch == 0:
        _r9_need(snapshot['publication'] is False and snapshot['program_publication'] is False, 'EPOCH0_STATE')
        target, phase = 1, 'PREPARE'
    elif not snapshot['publication']:
        target = epoch
        phase = 'RECOVER_REGISTERED_RECEIPT'
    elif epoch == 3:
        return {'status': 'ALL_THREE_GRANTS_REGISTERED_NOT_RESULT_ACCEPTANCE'}
    else:
        target = epoch + 1
        phase = 'PREPARE'
    begin = start + timedelta(seconds=(target - 1) * _R9_EPOCH_SECONDS)
    if at >= begin + timedelta(seconds=_R9_EPOCH_SECONDS):
        return {'status': 'HOLD_MISSED_NEXT_EPOCH', 'epoch': target}
    if phase != 'RECOVER_REGISTERED_RECEIPT':
        if at < begin - timedelta(seconds=300):
            return {'status': 'WAIT_NEXT_PRESIGN_WINDOW', 'epoch': target}
        issued = snapshot['issued_epochs']
        _r9_need(type(issued) is list and len(issued) <= 3 and
                 all(type(e) is int and 1 <= e <= 3 for e in issued), 'ISSUED_TYPES')
        if target in issued:
            if at < begin:
                return {'status': 'ISSUED_WAITING_START', 'epoch': target}
            phase = 'REGISTER_SAME_GRANT'
        elif at >= begin:
            return {'status': 'HOLD_NO_PRESIGNED_GRANT', 'epoch': target}
    attempts = prior.get('advance_attempts', 0)
    last = prior.get('last_attempt_unix', 0)
    _r9_need(type(attempts) is int and 0 <= attempts <= 18 and
             type(last) in (int, float) and type(last) is not bool and 0 <= last <= at.timestamp(), 'STATE_TYPES')
    if attempts >= 18:
        return {'status': 'HOLD_FINITE_ATTEMPT_CAP'}
    if at.timestamp() - last < 60:
        return {'status': 'WAIT_MINIMUM_TICK_INTERVAL'}
    if prior.get('outcome') in {'STARTED_NOT_RECONCILED', 'UNKNOWN', 'HOLD'}:
        # Issued alone cannot reconcile an unknown registration or partial transaction.
        _r9_need(type(prior.get('target_epoch')) is int and 1 <= prior['target_epoch'] <= 3, 'PRIOR_TARGET_TYPE')
        recovered = snapshot['publication'] and epoch >= prior['target_epoch']
        if not recovered:
            return {'status': 'HOLD_UNRESOLVED_PRIOR_ACTION', 'epoch': target}
    return {'status': 'DUE_ORIGINAL_ADVANCE', 'epoch': target, 'phase': phase}


def _r9_choose_action(snapshot, prior, at):
    """Observe current policy too; grant registration is not task publication."""
    _r9_need(type(prior) is dict and type(at) is datetime and at.tzinfo is not None and
             type(snapshot) is dict and set(snapshot)=={'registered_epoch','publication','issued_epochs','consumer_hint','program_publication'}, 'ACTION_TYPES')
    _r9_need(type(snapshot['publication']) is bool and
             type(snapshot['program_publication']) is bool and
             type(snapshot['consumer_hint']) is str and re.fullmatch('[0-9a-f]{64}',snapshot['consumer_hint']), 'ACTION_SNAPSHOT_TYPES')
    issued=snapshot['issued_epochs']
    _r9_need(type(issued) is list and len(issued)<=3 and
             all(type(e) is int and 1<=e<=3 for e in issued) and len(set(issued))==len(issued),'ISSUED_TYPES')
    last = prior.get('last_attempt_unix', 0)
    _r9_need(type(last) in (int, float) and type(last) is not bool and 0 <= last <= at.timestamp(), 'ACTION_CLOCK')
    for key, bound in [('attempts', 63), ('advance_attempts', 18), ('observe_attempts', 45)]:
        value = prior.get(key, 0)
        _r9_need(type(value) is int and 0 <= value <= bound, 'ACTION_COUNTER')
    observed = prior.get('last_observe_unix', 0)
    _r9_need(type(observed) in (int, float) and type(observed) is not bool and
             0 <= observed <= at.timestamp(), 'OBSERVE_CLOCK')
    _r9_need(prior.get('outcome') in {None, 'STARTED_NOT_RECONCILED', 'UNKNOWN', 'HOLD',
                                    'WAIT_PREDECESSOR', 'ORIGINAL_RETURNED'}, 'OUTCOME_TYPE')
    if at.timestamp() - last < 60:
        return {'status': 'WAIT_MINIMUM_TICK_INTERVAL'}
    if prior.get('operation') == 'observe' and prior.get('outcome') in {'STARTED_NOT_RECONCILED', 'UNKNOWN', 'HOLD'}:
        return {'status': 'HOLD_UNRECONCILED_OBSERVE'}
    start = datetime.fromisoformat(_R9_FIRST)
    if at >= datetime.fromisoformat(_R9_SCOPE_END):
        return {'status':'FINITE_SCOPE_EXPIRED'}
    epoch = snapshot['registered_epoch']
    _r9_need(type(epoch) is int and 0 <= epoch <= 3 and
             type(snapshot['program_publication']) is bool, 'CURRENT_PROGRAM_STATE')
    if prior.get('operation') == 'advance' and prior.get('outcome') in {'STARTED_NOT_RECONCILED','UNKNOWN','HOLD'}:
        target = prior.get('target_epoch')
        _r9_need(type(target) is int and 1 <= target <= 3, 'PRIOR_TARGET_TYPE')
        if not (snapshot['publication'] and epoch >= target):
            return {'status':'HOLD_UNRESOLVED_PRIOR_ACTION','epoch':target}
    if epoch == 0 or not snapshot['publication']:
        action = _r9_next_action(snapshot,prior,at)
        return dict(action,operation='advance') if action['status']=='DUE_ORIGINAL_ADVANCE' else action
    current_start = start + timedelta(seconds=(epoch-1)*_R9_EPOCH_SECONDS)
    current_end = current_start + timedelta(seconds=_R9_EPOCH_SECONDS)
    observed_epoch=prior.get('last_successful_observe_epoch',0)
    _r9_need(type(observed_epoch) is int and 0<=observed_epoch<=3,'OBSERVED_EPOCH_TYPE')
    # This is a durable original-call ordering marker, never consumption proof.
    # An original observe rc0/null must occur for this exact current epoch before
    # any successor advance, even if another caller already published a program.
    if observed_epoch != epoch and snapshot['program_publication']:
        if at < current_start:
            return {'status':'WAIT_CURRENT_EPOCH_START','epoch':epoch}
        if at >= current_end:
            return {'status':'HOLD_CURRENT_EPOCH_OBSERVE_NOT_RECORDED','epoch':epoch}
        if prior.get('observe_attempts',0)>=45:
            return {'status':'HOLD_FINITE_OBSERVE_CAP','epoch':epoch}
        return {'status':'DUE_ORIGINAL_OBSERVE','epoch':epoch,
                'operation':'observe','phase':'CURRENT_POLICY_OBSERVE'}
    if not snapshot['program_publication']:
        if at < current_start:
            return {'status':'WAIT_CURRENT_EPOCH_START','epoch':epoch}
        if at >= current_end:
            return {'status':'HOLD_EXPIRED_UNMATERIALIZED_CURRENT_EPOCH','epoch':epoch}
        if prior.get('observe_attempts',0) >= 45:
            return {'status':'HOLD_FINITE_OBSERVE_CAP','epoch':epoch}
        return {'status':'DUE_ORIGINAL_OBSERVE','epoch':epoch,
                'operation':'observe','phase':'CURRENT_POLICY_OBSERVE'}
    action = _r9_next_action(snapshot, prior, at)
    if action['status'] in {'WAIT_FIRST_WINDOW', 'FINITE_SCOPE_EXPIRED', 'WAIT_MINIMUM_TICK_INTERVAL'}:
        return action
    if snapshot['program_publication'] and observed_epoch == epoch and action['status'] in {'WAIT_NEXT_PRESIGN_WINDOW','ISSUED_WAITING_START','ALL_THREE_GRANTS_REGISTERED_NOT_RESULT_ACCEPTANCE'}:
        return {'status':'WAIT_PUBLISHED_LEAF_UNTIL_NEXT_PREPARE','epoch':epoch}
    if action['status'] == 'DUE_ORIGINAL_ADVANCE' and not (
            prior.get('operation') == 'advance' and prior.get('outcome') == 'WAIT_PREDECESSOR'):
        return dict(action, operation='advance')
    epoch = snapshot['registered_epoch']
    end = datetime.fromisoformat(_R9_FIRST) + timedelta(seconds=epoch * _R9_EPOCH_SECONDS)
    count = prior.get('observe_attempts', 0)
    _r9_need(type(count) is int and 0 <= count <= 45, 'OBSERVE_COUNT')
    if snapshot['publication'] and at < end and count < 45 and action['status'] not in {
            'HOLD_UNRESOLVED_PRIOR_ACTION', 'HOLD_FINITE_ATTEMPT_CAP'}:
        if prior.get('last_observe_hint') == snapshot['consumer_hint'] and (
                at.timestamp() - observed < 300) and not (
                prior.get('operation') == 'advance' and prior.get('outcome') == 'WAIT_PREDECESSOR'):
            return {'status': 'WAIT_UNCHANGED_CONSUMER_HINT'}
        return {'status': 'DUE_ORIGINAL_OBSERVE', 'epoch': epoch,
                'operation': 'observe', 'phase': 'CURRENT_POLICY_OBSERVE'}
    return action


def _r9_target_cut(epoch):
    """Small exact status-first cut, not a task-ledger scan or acceptance proof."""
    _r9_need(type(epoch) is int and 1 <= epoch <= 3, 'CUT_EPOCH')
    base = '11_packages/research_supply/' + _R9_POLICY_PREFIX + str(epoch) + '/'
    paths = ['09_configs/deterministic_research_issuer.json', '09_configs/research_programs_v1.json']
    paths += [base + n for n in ('epoch-policy-input.json', 'issued-grant.json',
                               'registration-intent.json', 'policy.json', 'publication.json')]
    for kind, ident in [('decision', 'r19v2-r19ft921k-g' + str(epoch)),
                        ('resource', 'r19v2-r19ft921k-r' + str(epoch))]:
        paths.append('11_packages/research_supply/.finite-consumed/' + kind + '-' +
                     hashlib.sha256(ident.encode()).hexdigest() + '.json')
    result = {}
    for rel in paths:
        if (ROOT / rel).exists():
            _, result[rel] = _r9_read_json(rel, 16777216)
        else:
            result[rel] = None
    return result


def _r9_status_snapshot():
    current, _ = _r9_read_json('09_configs/deterministic_research_issuer.json', 1048576)
    _r9_need(type(_R9_RECEIPT_REF) is dict and set(_R9_RECEIPT_REF) == {'path','sha256'} and
             current == _R9_RECEIPT_REF, 'EXACT_NATIVE_RECEIPT_REQUIRED')
    build, _ = _r9_read_json(_R9_BUILD, 16384, _R9_BUILD_SHA)
    _r9_need({k:build['scope_ref'][k] for k in ('path','sha256')} == _R9_SCOPE_REF and
             build['scope_ref']['sha256'] == _R9_SCOPE_SHA and
             build['new_grant'] is False and build['native_executed'] is False, 'FIXED_BUILD')
    registry, registry_sha = _r9_read_json('09_configs/research_programs_v1.json', 16777216)
    pointer = registry.get('development_supply')
    _r9_need(type(pointer) is dict, 'R9_REGISTERED_POINTER_REQUIRED')
    bootstrap = (registry_sha == _R9_PREDECESSOR_REGISTRY_SHA and
                 pointer.get('enabled') is False and
                 {k:pointer.get(k) for k in ('path','sha256')} == _R9_PREDECESSOR_REF)
    epoch = 0 if bootstrap else pointer.get('epoch')
    if bootstrap:
        issued=[]
        for number in range(1,4):
            rel='11_packages/research_supply/'+_R9_POLICY_PREFIX+str(number)+'/issued-grant.json'
            if (ROOT/rel).exists():
                grant,_=_r9_read_json(rel,131072)
                _r9_need(grant.get('issuer_delegation')==current and
                         type(grant.get('policy',{}).get('epoch')) is int and
                         grant['policy']['epoch']==number and
                         grant['policy']['policy_id']==_R9_POLICY_PREFIX+str(number),'ISSUED_SCOPE_JOIN')
                issued.append(number)
        hint=hashlib.sha256(json.dumps([registry_sha,current],sort_keys=True).encode()).hexdigest()
        return {'registered_epoch':0,'publication':False,'issued_epochs':issued,
                'consumer_hint':hint,'program_publication':False},build['exact_original_RUN_advance_argv']
    _r9_need(pointer.get('enabled') is True,'R9_REGISTERED_POINTER_REQUIRED')
    _r9_need(type(epoch) is int and 1 <= epoch <= 3, 'R9_FIRST_REGISTRATION_REQUIRED')
    base = '11_packages/research_supply/' + _R9_POLICY_PREFIX + str(epoch)
    _r9_need(pointer.get('path') == base + '/policy.json', 'FIXED_POLICY_PATH')
    policy, _ = _r9_read_json(pointer['path'], 131072, pointer['sha256'])
    _r9_need(policy['schema_version'] == 'deterministic_research_allocation_v1' and
             policy['epoch'] == epoch and policy['delegation'] == current and
             policy['revocation_generation'] == 12, 'CURRENT_POLICY_JOIN')
    publication = ROOT / base / 'publication.json'
    registered = False
    if publication.exists():
        receipt, _ = _r9_read_json(base + '/publication.json', 131072)
        _r9_need(receipt.get('status') == 'REGISTERED_READ_BACK_NOT_ACCEPTANCE' and
                 receipt.get('policy') == {k: pointer[k] for k in ('path', 'sha256')} and
                 receipt.get('grant') == pointer.get('grant'), 'PUBLICATION_JOIN')
        registered = True
    issued = []
    for number in range(1, 4):
        relative = '11_packages/research_supply/' + _R9_POLICY_PREFIX + str(number) + '/issued-grant.json'
        if (ROOT / relative).exists():
            grant, _ = _r9_read_json(relative, 131072)
            _r9_need(grant.get('issuer_delegation') == current and
                     grant.get('policy', {}).get('epoch') == number and
                     type(grant['policy']['epoch']) is int and
                     grant['policy']['policy_id'] == _R9_POLICY_PREFIX + str(number), 'ISSUED_SCOPE_JOIN')
            issued.append(number)
    program_publication = False
    program_path = base + '/requests/001/publication.json'
    if (ROOT / program_path).exists():
        materialized, _ = _r9_read_json(program_path, 16777216)
        _r9_need(materialized.get('grant') == pointer.get('grant') and
                 materialized.get('catalog') == policy['catalog'][0], 'CURRENT_PROGRAM_PUBLICATION_JOIN')
        program_publication = True
    # A scheduling hint only: no ledgers/DB are scanned, no cached acceptance decision.
    # Dirty/unchanged hints never replace the original consumer/resource/terminal gates.
    marks = [registry_sha]
    for rel in ('14_ledgers/results.jsonl', '14_ledgers/v8_canonical_core.sqlite3',
                '14_ledgers/v8_canonical_core.sqlite3-wal', base + '/requests/001/publication.json'):
        path = ROOT / rel
        if path.exists():
            st = path.lstat()
            marks.append([st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns])
        else:
            marks.append(None)
    hint = hashlib.sha256(json.dumps(marks, separators=(',', ':')).encode()).hexdigest()
    return {'registered_epoch': epoch, 'publication': registered, 'issued_epochs': issued,
            'consumer_hint': hint, 'program_publication':program_publication}, build['exact_original_RUN_advance_argv']


def _r9_sample_phase(value, actor, at):
    """Protected-file scheduling hint only; original qualified FRESH60 remains."""
    _r9_need(type(value) is dict and type(actor) is dict and
             type(at) is datetime and at.tzinfo is not None, 'SAMPLE_PHASE_INPUT')
    workers = value.get('workers',value)
    if type(workers) is not dict:
        return None
    node = workers.get('local-01')
    if type(node) is not dict:
        return None
    sample = node.get('owned_leaf_native_sample')
    if type(sample) is not dict or sample.get('schema') != 'owned_leaf_native_resources_v1':
        return None
    if (type(node.get('runtime_instance_id')) is not str or
            type(node.get('runtime_pid')) is not int or
            node.get('runtime_instance_id') != actor.get('worker_generation') or
            node.get('runtime_pid') != actor.get('canonical_runtime_pid')):
        return None
    raw = sample.get('observed_at')
    if type(raw) is not str or not 0 < len(raw) <= 64:
        return None
    try:
        observed = datetime.fromisoformat(raw.replace('Z','+00:00'))
        if observed.tzinfo is None:
            return None
        age = (at-observed).total_seconds()
    except (ValueError,OverflowError):
        return None
    if not 5 <= age <= 20:
        return None
    return {'observed_at':raw,'age_seconds':age,'generation':node['runtime_instance_id'],
            'runtime_pid':node['runtime_pid'],'authority':'HINT_ONLY_ORIGINAL_FRESH60_UNCHANGED'}


def _r9_acquire_native_phase(build, deadline_UTC):
    """At most75s phase wait inside one existing tick; no business invocation."""
    ref = build['Main_record_refs']['qualification']
    qualification, _ = _r9_read_json(ref['path'], 131072, ref['sha256'])
    actor = qualification['canonical_runtime_actor']
    _r9_need(actor.get('node_id') == 'local-01' and
             type(actor.get('worker_generation')) is str and
             type(actor.get('canonical_runtime_pid')) is int, 'FIXED_SAMPLE_ACTOR')
    began = time.monotonic()
    for _ in range(39):
        at = datetime.now(timezone.utc)
        if at >= deadline_UTC or time.monotonic()-began >= 75:
            return None
        value, _ = _r9_read_json('14_ledgers/latest_node_state.json', 16777216)
        hint = _r9_sample_phase(value,actor,at)
        if hint is not None:
            return dict(hint,phase_wait_seconds=time.monotonic()-began)
        time.sleep(min(2,max(0,75-(time.monotonic()-began))))
    return None


def _r9_bounded_child(proc, deadline):
    """Bound both pipes of this newly owned, unreaped Popen/session only.

    Never poll/reap while pipes are open: the leader PID remains allocated,
    including as a zombie, so its verified session/group cannot be a reused PID.
    An overflow probe retains at most cap bytes and reads at most one extra byte.
    """
    import selectors, signal
    _r9_need(signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'DEFAULT_CHILD_REAPER_REQUIRED')
    pid=proc.pid
    _r9_need(type(pid) is int and pid>0 and proc.returncode is None and
             os.getpgid(pid)==pid and os.getsid(pid)==pid,'NEW_CHILD_SESSION_REQUIRED')
    owned_session=(pid,pid)
    selector=selectors.DefaultSelector();buffers={'stdout':bytearray(),'stderr':bytearray()}
    caps={'stdout':32768,'stderr':16384};reason=None;killed=False
    try:
        for name in ('stdout','stderr'):
            stream=getattr(proc,name)
            _r9_need(stream is not None,'NEW_CHILD_PIPE_REQUIRED')
            os.set_blocking(stream.fileno(),False)
            selector.register(stream,selectors.EVENT_READ,name)
        while selector.get_map():
            remaining=deadline-time.monotonic()
            if remaining<=0:
                reason='CHILD_WALL_LIMIT';break
            for entry,_ in selector.select(min(.25,remaining)):
                name=entry.data;left=caps[name]-len(buffers[name])
                try:chunk=os.read(entry.fd,min(4096,left+1))
                except BlockingIOError:continue
                if not chunk:
                    selector.unregister(entry.fileobj);entry.fileobj.close();continue
                buffers[name].extend(chunk[:left])
                if len(chunk)>left:
                    reason='CHILD_'+name.upper()+'_LIMIT';break
            if reason is not None:break
        if reason is None:
            while proc.returncode is None:
                remaining=deadline-time.monotonic()
                if remaining<=0:
                    reason='CHILD_WALL_LIMIT';break
                try:proc.wait(timeout=min(.1,remaining))
                except subprocess.TimeoutExpired:pass
        if reason is not None:
            # No caller supplied PID, no service or old process lookup. Only this
            # function's un-reaped session leader may identify the kill group.
            _r9_need(proc.pid==pid and proc.returncode is None,'OWN_CHILD_SESSION_CHANGED')
            try:current_session=(os.getpgid(pid),os.getsid(pid))
            except ProcessLookupError:
                # Some Unix kernels hide a zombie leader from getpgid/getsid.
                # We have never reaped it while its pipes remain open; this
                # Popen still owns the allocated PID and initially verified group.
                current_session=owned_session
            _r9_need(current_session==owned_session,'OWN_CHILD_SESSION_CHANGED')
            try:os.killpg(pid,signal.SIGKILL);killed=True
            except ProcessLookupError:pass  # The owned group already ended.
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:reason='CHILD_KILL_NOT_REAPED_UNKNOWN'
        return dict(stdout=bytes(buffers['stdout']),stderr=bytes(buffers['stderr']),
                    returncode=proc.returncode,status=reason or 'CHILD_RETURNED',
                    terminated_own_session=killed,owned_pid=pid)
    except Exception:
        reason='CHILD_CAPTURE_EXCEPTION_UNKNOWN'
        try:
            _r9_need(proc.pid==pid and proc.returncode is None,'OWN_CHILD_SESSION_CHANGED')
            try:current_session=(os.getpgid(pid),os.getsid(pid))
            except ProcessLookupError:current_session=owned_session
            _r9_need(current_session==owned_session,'OWN_CHILD_SESSION_CHANGED')
            try:os.killpg(pid,signal.SIGKILL);killed=True
            except ProcessLookupError:pass
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:reason='CHILD_KILL_NOT_REAPED_UNKNOWN'
        except Exception:reason='CHILD_IDENTITY_OR_KILL_UNKNOWN'
        return dict(stdout=bytes(buffers['stdout']),stderr=bytes(buffers['stderr']),
                    returncode=proc.returncode,status=reason,
                    terminated_own_session=killed,owned_pid=pid)
    finally:
        for entry in list(selector.get_map().values()):
            selector.unregister(entry.fileobj);entry.fileobj.close()
        selector.close()


def _r9_spawn_bounded(args, limits):
    """Custody from successful new Popen through every local exception/cleanup.

    The original durable intent is written before calling this function. There
    is no persistence or other fallible callback between spawn and this guard.
    """
    import signal
    _r9_need(signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'DEFAULT_CHILD_REAPER_REQUIRED')
    proc=None;owned_pid=None;deadline=time.monotonic()+90
    captured=dict(stdout=b'',stderr=b'',returncode=None,
                  status='CHILD_CUSTODY_EXCEPTION_UNKNOWN',terminated_own_session=False,owned_pid=None)
    try:
        proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,preexec_fn=limits,start_new_session=True,
                              cwd=ROOT,env={'PATH':'/usr/bin:/bin','PYTHONNOUSERSITE':'1'})
        owned_pid=proc.pid;captured['owned_pid']=owned_pid
        captured=_r9_bounded_child(proc,deadline)
    except Exception:
        captured=dict(stdout=b'',stderr=b'',returncode=None,
                      status='CHILD_CUSTODY_EXCEPTION_UNKNOWN',terminated_own_session=False,
                      owned_pid=owned_pid)
    finally:
        if proc is not None:
            if proc.returncode is None and not (captured or {}).get('terminated_own_session'):
                try:
                    _r9_need(proc.pid==owned_pid and type(owned_pid) is int and owned_pid>0 and
                             signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'OWN_CHILD_SESSION_CHANGED')
                    try:session=(os.getpgid(owned_pid),os.getsid(owned_pid))
                    except ProcessLookupError:session=(owned_pid,owned_pid)
                    _r9_need(session==(owned_pid,owned_pid),'OWN_CHILD_SESSION_CHANGED')
                    try:os.killpg(owned_pid,signal.SIGKILL);captured['terminated_own_session']=True
                    except ProcessLookupError:pass
                    try:proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:captured['status']='CHILD_KILL_NOT_REAPED_UNKNOWN'
                    captured['returncode']=proc.returncode
                except Exception:captured['status']='CHILD_IDENTITY_OR_KILL_UNKNOWN'
            for stream in (proc.stdout,proc.stderr):
                if stream is not None and not stream.closed:stream.close()
    return captured


def _r9_private_outputs(attempt, captured):
    """Create-only0600 bounded raw fragments; never public logs or mutable ledgers."""
    import stat
    _r9_need(type(attempt) is int and 1<=attempt<=63,'OUTPUT_ATTEMPT')
    for parent in (DAEMON_DIR,*DAEMON_DIR.parents):
        st=parent.lstat()
        _r9_need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and
                 not stat.S_ISLNK(st.st_mode) and not st.st_mode&0o022,'OUTPUT_PARENT_PROTECTION')
    refs={}
    for name,cap in (('stdout',32768),('stderr',16384)):
        raw=captured[name]
        _r9_need(type(raw) is bytes and len(raw)<=cap,'OUTPUT_FRAGMENT_BOUND')
        path=DAEMON_DIR/(_R9_KEY+'-attempt-'+str(attempt).zfill(2)+'.'+name+'.private')
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            st=os.fstat(fd)
            _r9_need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and
                     stat.S_IMODE(st.st_mode)==0o600,'OUTPUT_FILE_PROTECTION')
            with os.fdopen(fd,'wb',closefd=False) as stream:
                stream.write(raw);stream.flush();os.fsync(fd)
        finally:os.close(fd)
        refs[name]={'path':str(path.relative_to(ROOT)),'bytes':len(raw),
                    'sha256':hashlib.sha256(raw).hexdigest(),'private_mode':'0600'}
    fd=os.open(DAEMON_DIR,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
    return refs


def run_fixed_r9_advance_tick(state):
    """Existing daemon tick only; fixedr9, no tasks/credentials/financial writer."""
    import resource, signal, stat
    if datetime.now(timezone.utc) >= datetime.fromisoformat(_R9_SCOPE_END):
        state[_R9_KEY] = dict(state.get(_R9_KEY, {}), observed_status='FINITE_SCOPE_EXPIRED')
        return
    if os.geteuid() != 0:
        state[_R9_KEY] = dict(state.get(_R9_KEY, {}), observed_status='HOLD', public_code='ROOT_ISSUER_UID_REQUIRED')
        return
    lockpath = DAEMON_DIR / 'fixed-r12-original-advance.lock'
    fd = os.open(lockpath, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        lockstat = os.fstat(fd)
        _r9_need(stat.S_ISREG(lockstat.st_mode) and lockstat.st_uid == 0 and
                 lockstat.st_nlink == 1 and not lockstat.st_mode & 0o022, 'LOCK_PROTECTION')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        prior = state.get(_R9_KEY, {})
        snapshot, args = _r9_status_snapshot()
        action = _r9_choose_action(snapshot, prior, datetime.now(timezone.utc))
        if action['status'] not in {'DUE_ORIGINAL_ADVANCE', 'DUE_ORIGINAL_OBSERVE'}:
            state[_R9_KEY] = dict(prior, observed_status=action['status'], observed_epoch=action.get('epoch'))
            return
        # Phase wait is outside the child60CPU/90wall budget and bounded75s.
        # It never authorizes a task; the original g/resources recheck all gates.
        target_start = datetime.fromisoformat(_R9_FIRST) + timedelta(seconds=(action['epoch']-1)*_R9_EPOCH_SECONDS)
        deadline_UTC = target_start if action['phase'] == 'PREPARE' else target_start+timedelta(seconds=_R9_EPOCH_SECONDS)
        build, _ = _r9_read_json(_R9_BUILD, 16384, _R9_BUILD_SHA)
        sample_hint = _r9_acquire_native_phase(build,deadline_UTC)
        if sample_hint is None:
            state[_R9_KEY] = dict(prior,observed_status='WAIT_FRESH_NATIVE_SAMPLE_NO_BUSINESS_CALL')
            return
        fresh_snapshot, fresh_args = _r9_status_snapshot()
        fresh_action = _r9_choose_action(fresh_snapshot,prior,datetime.now(timezone.utc))
        if fresh_args != args or any(fresh_action.get(k) != action.get(k) for k in ('status','epoch','phase','operation')):
            state[_R9_KEY] = dict(prior,observed_status='WAIT_REEVALUATE_AFTER_SAMPLE_PHASE')
            return
        # No arbitrary argv input: immutable whole-pinned SCOPE_BUILD supplied these exact24 args.
        _r9_need(len(args) == 24 and args[-4:] == ['--root', '/opt/quant-fabric', '--operation', 'advance'] and
                 args[9] == '--profile-sha256' and args[10] == '1e8e9b06006927019b6868fc92b2d2fa7f9e0350f9ad185018259cde45b2fea6', 'FIXED_ARGV')
        _r9_need(action['operation'] in {'advance', 'observe'}, 'FIXED_OPERATION')
        args = [*args[:-1], action['operation']]
        _r9_need(type(_R9_BUDGET_REF) is dict and set(_R9_BUDGET_REF) == {'path','sha256'} and
                 _R9_BUDGET_REF['sha256'] == _R9_BUDGET_SHA, 'EXACT_MAIN_BUDGET_REQUIRED')
        budget, _ = _r9_read_json(_R9_BUDGET_REF['path'], 16384, _R9_BUDGET_SHA)
        _r9_need(budget['schema'] == 'Main_original_R10_finite_issuer_measurement_budget_v1' and
                 budget['Root_single_child_limits'] == {'AS_bytes':704643072,'CPU_seconds':60,
                    'concurrency':1,'stderr_max_bytes':16384,'stdout_max_bytes':32768,'wall_seconds':90} and
                 budget['conservative_tree_AS_reservation_bytes'] == 973078528,
                 'EXACT_MAIN_BUDGET_MAPPING')
        # Fixed fresh metadata/capacity reads within the original daemon hook.
        from urllib.request import build_opener, ProxyHandler
        opener = build_opener(ProxyHandler({}))
        metadata = {}
        for field in ('instance-id','region-id','eipv4'):
            with opener.open('http://100.100.100.200/latest/meta-data/'+field,timeout=2) as response:
                value = response.read(257)
            _r9_need(0 < len(value) <= 256, 'IMDS_BOUND')
            metadata[field] = value.decode('ascii').strip()
        _r9_need(metadata == {'instance-id':'i-j6c5p1lit9c8w4oq4wlr',
                 'region-id':'cn-hongkong','eipv4':'47.239.19.85'}, 'FIXED_CURRENT_HOST')
        disk = os.statvfs(ROOT)
        _r9_need(disk.f_bavail * disk.f_frsize >= 67108864, 'MAIN_DISK_HEADROOM')
        memory = {}
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.split(':')[0] in {'MemTotal', 'MemAvailable'}:
                memory[line.split(':')[0]] = int(line.split()[1]) * 1024
        _r9_need(memory['MemAvailable'] - 928 * 1024 * 1024 >= memory['MemTotal'] // 4, 'HEADROOM_25_PERCENT')
        item = dict(prior, attempts=prior.get('attempts', 0) + 1, last_attempt_unix=time.time(),
                    native_sample_phase_hint=sample_hint,
                    target_epoch=action['epoch'], phase=action['phase'], operation=action['operation'],
                    outcome='STARTED_NOT_RECONCILED')
        countkey = action['operation'] + '_attempts'
        item[countkey] = prior.get(countkey, 0) + 1
        if action['operation'] == 'observe':
            item.update(last_observe_hint=snapshot['consumer_hint'], last_observe_unix=item['last_attempt_unix'])
        before_cut = _r9_target_cut(action['epoch'])
        state[_R9_KEY] = item
        save_state(state)  # durable invocation intent before the original issuer can mutate anything
        def limits():
            resource.setrlimit(resource.RLIMIT_AS, (672 * 1024 * 1024, 672 * 1024 * 1024))
            resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
            if hasattr(os, 'sched_getaffinity'):
                os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
        try:
            captured=_r9_spawn_bounded(args,limits)
            item.update(owned_child_pid=captured['owned_pid'])
            item.update(private_output_fragments=_r9_private_outputs(item['attempts'],captured),
                        child_capture_status=captured['status'],
                        terminated_own_session=captured['terminated_own_session'])
            _r9_need(captured['status']=='CHILD_RETURNED','BOUNDED_CHILD_UNKNOWN_STATUS_FIRST')
            result = subprocess.CompletedProcess(args,captured['returncode'],captured['stdout'],captured['stderr'])
            item.update(stdout_sha256=hashlib.sha256(result.stdout).hexdigest(),
                        stderr_sha256=hashlib.sha256(result.stderr).hexdigest(), returncode=result.returncode)
            if result.returncode == 0:
                value = json.loads(result.stdout)
                if action['operation'] == 'observe':
                    _r9_need(value is None, 'ORIGINAL_OBSERVE_OUTPUT')
                    item.update(outcome='ORIGINAL_RETURNED', observed_status='OBSERVE_RETURNED_NOT_RESULT_ACCEPTANCE',
                                last_successful_observe_epoch=action['epoch'],
                                last_successful_observe_hint=snapshot['consumer_hint'])
                else:
                    _r9_need(type(value) is dict and value.get('status') in {'FINITE_EPOCH_ISSUED_WAITING_START',
                              'FINITE_EPOCH_REGISTERED', 'FINITE_EPOCH_REGISTRATION_RECOVERED'} and
                             type(value.get('epoch')) is int and value['epoch'] == action['epoch'], 'ORIGINAL_OUTPUT_JOIN')
                    item.update(outcome='ORIGINAL_RETURNED', observed_status=value['status'])
            else:
                # No raw stderr/nonce/key logging. Original status artifacts must reconcile a failure.
                item.update(outcome='HOLD', observed_status='ORIGINAL_ISSUER_REFUSED_OR_FAILED')
                waitcodes = ('epoch_plan_predecessor_not_consumed', 'epoch_plan_result_not_consumed',
                             'predecessor_unknown_work')
                matched = [code for code in waitcodes if result.stderr.endswith(
                    ('ValueError: deterministic_grant:' + code + '\n').encode())]
                if action['operation'] == 'advance' and len(matched) == 1 and _r9_target_cut(action['epoch']) == before_cut:
                    item.update(outcome='WAIT_PREDECESSOR', observed_status=matched[0])
        except Exception as exc:
            item.update(outcome='UNKNOWN', observed_status='STATUS_FIRST_REQUIRED', exception_class=type(exc).__name__)
        save_state(state)
    except Exception as exc:
        state[_R9_KEY] = dict(state.get(_R9_KEY, {}), observed_status='HOLD_PREFLIGHT', public_code=type(exc).__name__)
    finally:
        os.close(fd)


def run_cycle(force_generation: bool = False) -> dict[str, Any]:
    ensure_dirs()
    state = load_state()
    state["loops"] = int(state.get("loops", 0)) + 1
    run_fixed_r9_advance_tick(state)
    reconciled_stale_tasks: list[str] = []
    if canonical_reconcile_task_states is not None:
        try:
            reconciled_stale_tasks = canonical_reconcile_task_states()
        except Exception as exc:
            state["last_lease_reaper_error"] = str(exc)[:240]
    state["last_lease_reaper_at"] = now_iso()
    state["last_lease_reaped_task_ids"] = reconciled_stale_tasks[-20:]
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
    run_self_audit_organs(status, state)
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
    return {
        "status": status,
        "created_tasks": created_tasks,
        "pools": pools,
        "utilization": utilization,
        "stale_tasks_reconciled": reconciled_stale_tasks,
    }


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
