#!/usr/bin/env python3
"""
Fetch a lightweight, read-only dashboard snapshot from cloud-hub-01.

This script reads existing summary/report/ledger files and writes:
- remote: /opt/quant-fabric/04_reports/dashboard_public_snapshot.json
- local:  dashboard_cockpit_v1/data/dashboard_public_snapshot.json

It does not mutate tasks, results, evidence, workers, dry-run, or services.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "dashboard_public_snapshot.json"


REMOTE_CODE = r'''
import json
import hashlib
import os
import socket
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
SNAPSHOT_PATH = REPORTS / "dashboard_public_snapshot.json"

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def parse_iso(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        text = str(value).replace("Z", "+00:00")
        variants = [text]
        if len(text) >= 6 and text[-3] == ":" and text[-6] in "+-":
            variants.append(text[:-3] + text[-2:])
        variants.append(text.split("+")[0].split("Z")[0])
        for candidate in variants:
            for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
                try:
                    parsed = datetime.strptime(candidate, fmt)
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    return parsed
                except Exception:
                    pass
        return None

def age_seconds(value):
    dt = parse_iso(value)
    if not dt:
        return None
    return max(0, round((datetime.now(timezone.utc) - dt).total_seconds()))

def read_json(path, default=None):
    try:
        p = Path(path)
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        pass
    return {} if default is None else default

def read_text(path, limit=20000):
    try:
        p = Path(path)
        if p.exists():
            return p.read_text(encoding="utf-8", errors="replace")[:limit]
    except Exception:
        pass
    return ""

def read_jsonl(path):
    rows = []
    p = Path(path)
    if not p.exists():
        return rows
    with p.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append(row)
            except Exception:
                pass
    return rows

def latest_by_id(rows, key):
    out = {}
    for row in rows:
        item_key = row.get(key)
        if item_key:
            out[item_key] = row
    return out

def service_active(name):
    try:
        result = subprocess.run(["systemctl", "is-active", name], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=3)
        return result.stdout.strip() or "unknown"
    except Exception:
        return "unknown"

def command_json(command):
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=4)
        return result.stdout.strip()
    except Exception:
        return ""

def short_hash(value):
    if not value:
        return ""
    value = str(value)
    return value[:8] + "…" + value[-4:] if len(value) > 14 else value

def score_from_dashboard():
    public = read_json(REPORTS / "dashboard_public_snapshot.json")
    dash = read_json(REPORTS / "five_dimension_dashboard.json")
    dash_v2 = read_json(REPORTS / "five_dimension_dashboard_v2.json")
    source = public if public else (dash if dash else dash_v2)
    # Prefer the canonical V3 dashboard field.  `five_dim` is a legacy
    # compatibility alias and can lag behind, which makes the gauge number look
    # stuck even when the true score has changed.
    public_current = public.get("five_dimension_scores") or public.get("five_dim") or {}
    current = source.get("current_scores") or {}
    previous = source.get("previous_scores") or {}
    delta = source.get("score_delta") or source.get("five_dimension_score_delta") or {}
    labels = [
        ("profit", "赚钱", "Profitability"),
        ("efficiency", "效率", "Efficiency"),
        ("stability", "稳定", "Stability"),
        ("evidence", "证据", "Evidence"),
        ("evolution", "进化", "Evolution"),
    ]
    scores = []
    for key, cn, en in labels:
        value = current.get(key)
        if value is None and isinstance(public_current, dict):
            value = public_current.get(key)
        if value is None and isinstance(public_current, list):
            found = next((item for item in public_current if item.get("key") == key), {})
            value = found.get("score")
            prev = found.get("previous")
            computed_delta = found.get("delta")
            scores.append({"key": key, "cn": cn, "en": en, "score": value, "previous": prev, "delta": computed_delta, "source": "dashboard_public_snapshot.json"})
            continue
        prev = previous.get(key)
        if value is None:
            scores.append({"key": key, "cn": cn, "en": en, "score": None, "previous": None, "delta": None, "source": "missing"})
        else:
            computed_delta = delta.get(key)
            if computed_delta is None and prev is not None:
                try:
                    computed_delta = round(float(value) - float(prev), 2)
                except Exception:
                    computed_delta = None
            score_source = "dashboard_public_snapshot.json" if public else ("five_dimension_dashboard_v2.json" if dash_v2 else "five_dimension_dashboard.json")
            scores.append({"key": key, "cn": cn, "en": en, "score": value, "previous": prev, "delta": computed_delta, "source": score_source})
    return scores, source

def task_summary(tasks):
    states = latest_by_id(tasks, "task_id")
    summary = {
        "pending": 0,
        "running": 0,
        "completed": 0,
        "partial": 0,
        "failed": 0,
        "stale": 0,
        "need_worker_upgrade": 0,
        "self_healed": 0,
        "superseded": 0,
        "total": len(states),
    }
    current = {
        "pending": 0,
        "running": 0,
        "unclosed": 0,
        "current_failed": 0,
        "stale": 0,
        "need_worker_upgrade": 0,
    }
    history = {
        "completed": 0,
        "partial": 0,
        "failed": 0,
        "absorbed_failures": 0,
    }
    unresolved = []
    for row in states.values():
        status = str(row.get("status") or row.get("result_status") or "").lower()
        result_status = str(row.get("result_status") or "").lower()
        if status in {"claimed"}:
            status = "running"
        if status in summary:
            summary[status] += 1
        elif result_status == "partial":
            summary["partial"] += 1
        elif "stale" in status:
            summary["stale"] += 1
        if row.get("stale_current_task_recovered") or row.get("state_reset_completed") or row.get("result_status") == "stale_current_task_recovered":
            summary["self_healed"] += 1
        if status in {"pending", "planned"}:
            current["pending"] += 1
        elif status in {"running", "claimed"}:
            current["running"] += 1
        elif status in {"stale_claim", "need_worker_upgrade"} or "stale" in status:
            current["unclosed"] += 1
            if "stale" in status:
                current["stale"] += 1
            if status == "need_worker_upgrade":
                current["need_worker_upgrade"] += 1
            unresolved.append(row)
        elif status == "completed":
            history["completed"] += 1
        elif status == "partial":
            history["partial"] += 1
        elif status == "failed":
            history["failed"] += 1
        elif status in {"superseded", "archived"}:
            history["absorbed_failures"] += 1
    recent = []
    sorted_tasks = sorted(unresolved or list(states.values()), key=lambda r: r.get("timestamp") or r.get("created_at") or "", reverse=True)
    for row in sorted_tasks[:10]:
        recent.append({
            "task_id": row.get("task_id", ""),
            "task_type": row.get("task_type", ""),
            "target_node": row.get("target_node", ""),
            "status": row.get("status", ""),
            "result_status": row.get("result_status", ""),
            "summary": row.get("result_summary", "") or row.get("reason", ""),
            "timestamp": row.get("timestamp") or row.get("created_at", ""),
        })
    summary["current"] = current
    summary["history"] = history
    summary["display_note"] = "current reflects claimable/open work; failed/partial are historical latest task states unless also listed as unclosed"
    return summary, recent

def dry_run_lines_from_snapshot(live):
    rows = []
    processes = live.get("freqtrade_processes") or []
    pids_by_config = {}
    for proc in processes:
        args = str(proc.get("args") or "")
        config_name = ""
        for token in args.split():
            if token.endswith(".json") and "config_" in token:
                config_name = Path(token).name
                break
        if config_name:
            pids_by_config.setdefault(config_name, []).append(str(proc.get("pid") or ""))

    def line_label(db_path):
        name = Path(str(db_path or "")).name
        if "live_config" in name:
            return "Hub live-config dry-run", "BTC/USDT:USDT", "futures", "config_live_small.json"
        if "spot_btc" in name:
            return "Hub spot BTC dry-run", "BTC/USDT", "spot", "config_dryrun_spot_btc.json"
        if "cloudhub" in name:
            return "Hub cloud dry-run", "多交易对", "spot", "config_dryrun_cloudhub.json"
        if name:
            return name, "N/A", "dry-run", ""
        return "dry-run", "N/A", "dry-run", ""

    for row in live.get("dry_run_databases") or live.get("dryrun_dbs") or []:
        label, pair, market_type, config_name = line_label(row.get("db_path"))
        pids = [pid for pid in pids_by_config.get(config_name, []) if pid]
        if not pids and config_name == "config_live_small.json":
            pids = [str(proc.get("pid") or "") for proc in processes if "config_live_small.json" in str(proc.get("args") or "")]
        if not pids and config_name == "config_dryrun_cloudhub.json":
            pids = [str(proc.get("pid") or "") for proc in processes if "config_dryrun_cloudhub.json" in str(proc.get("args") or "")]
        rows.append({
            "line_id": label,
            "mode": "dry_run",
            "market_type": market_type,
            "pair": pair,
            "timeframe": "N/A",
            "strategy": "N/A",
            "db_path_summary": Path(str(row.get("db_path") or "")).name if row.get("db_path") else "N/A",
            "open_trades": row.get("open_trades"),
            "closed_trades": row.get("closed_trades"),
            "total_trades": row.get("total_trades"),
            "pnl_abs": row.get("profit_abs"),
            "first_trade": row.get("first_trade") or "",
            "last_trade": row.get("last_trade") or "",
            "exists": bool(row.get("exists")),
            "running": bool(pids),
            "pid": ",".join(pid for pid in pids if pid)[:64],
            "source": "live_snapshot.json",
        })
    return rows

def dry_run_from_results(results, tasks):
    live = read_json(REPORTS / "live_snapshot.json")
    dry_lines = dry_run_lines_from_snapshot(live)
    live_dbs = live.get("dry_run_databases") or live.get("dryrun_dbs") or []
    live_processes = live.get("freqtrade_processes") or []
    if live_dbs or live_processes:
        def db_weight(row):
            return (1 if row.get("exists") else 0, float(row.get("total_trades") or 0), abs(float(row.get("profit_abs") or 0)))
        primary_db = sorted(live_dbs, key=db_weight, reverse=True)[0] if live_dbs else {}
        running = any("freqtrade" in str(proc.get("comm") or proc.get("args") or "").lower() and "--dry-run" in str(proc.get("args") or "").lower() for proc in live_processes)
        live_time = str(live.get("generated_at") or "")[11:19]
        lifecycle = [{
            "time": live_time,
            "task_id": "live_snapshot",
            "action": "快照",
            "status": "已采集",
            "dry_run_status": "RUNNING" if running else "STOPPED",
            "failure_reason": "",
        }]
        return {
            "status": "RUNNING" if running else "STOPPED",
            "pid": ",".join(str(p.get("pid")) for p in live_processes if p.get("pid"))[:48],
            "strategy": "多线 dry-run",
            "pair": "多线",
            "timeframe": "多周期",
            "open_trades": primary_db.get("open_trades"),
            "closed_trades": primary_db.get("closed_trades"),
            "pnl_abs": primary_db.get("profit_abs"),
            "pnl_pct": None,
            "db_path_summary": Path(str(primary_db.get("db_path") or "")).name if primary_db.get("db_path") else "N/A",
            "log_path_summary": "live_snapshot.json",
            "last_lifecycle_event": lifecycle[0],
            "lifecycle": lifecycle,
            "pnl_curve": [row.get("profit_abs") for row in live_dbs if row.get("profit_abs") is not None],
            "order_lifecycle_status": "snapshot",
            "effective_no_signal_proof": None,
            "no_live_started": True,
            "real_exchange_keys_configured": None,
            "source": "live_snapshot.json",
            "source_generated_at": live.get("generated_at"),
            "lines": dry_lines,
        }
    dry_rows = []
    for row in results:
        tid = str(row.get("task_id") or "")
        details = row.get("details") or {}
        if "dryrun" in tid.lower() or details.get("task_type") == "freqtrade_dry_run_lifecycle" or details.get("action") in {"prepare_config", "start", "status", "snapshot", "stop", "collect_evidence"}:
            dry_rows.append(row)
    dry_rows = sorted(dry_rows, key=lambda r: r.get("timestamp") or "", reverse=True)
    latest = dry_rows[0] if dry_rows else {}
    details = latest.get("details") or {}
    lifecycle = []
    for row in dry_rows[:8]:
        d = row.get("details") or {}
        lifecycle.append({
            "time": (row.get("timestamp") or "")[11:19],
            "task_id": row.get("task_id", ""),
            "action": d.get("action", ""),
            "status": row.get("status", ""),
            "dry_run_status": d.get("dry_run_status", ""),
            "failure_reason": d.get("failure_reason", ""),
        })
    pnl_curve = []
    for row in reversed(dry_rows[:18]):
        d = row.get("details") or {}
        value = d.get("profit_abs")
        if value is None:
            value = d.get("profit_pct")
        if value is not None:
            try:
                pnl_curve.append(float(value))
            except Exception:
                pass
    return {
        "status": details.get("dry_run_status") or "N/A",
        "pid": details.get("process_id") or "",
        "strategy": details.get("strategy") or "N/A",
        "pair": details.get("pair") or "N/A",
        "timeframe": details.get("timeframe") or "N/A",
        "open_trades": details.get("open_trades_count"),
        "closed_trades": details.get("closed_trades_count"),
        "pnl_abs": details.get("profit_abs"),
        "pnl_pct": details.get("profit_pct"),
        "db_path_summary": Path(str(details.get("db_path") or "")).name if details.get("db_path") else "N/A",
        "log_path_summary": Path(str(details.get("log_path") or "")).name if details.get("log_path") else "N/A",
        "last_lifecycle_event": lifecycle[0] if lifecycle else {},
        "lifecycle": lifecycle,
        "pnl_curve": pnl_curve,
        "order_lifecycle_status": details.get("order_lifecycle_status") or "N/A",
        "effective_no_signal_proof": details.get("effective_no_signal_proof"),
        "no_live_started": details.get("no_live_started"),
        "real_exchange_keys_configured": details.get("real_exchange_keys_configured"),
    }

def node_status(node_id, heartbeats, evidence_rows):
    hb = {}
    for row in heartbeats:
        if row.get("node_id") == node_id:
            hb = row
    last_evidence = {}
    for row in evidence_rows:
        if row.get("node_id") == node_id:
            last_evidence = row
    status = hb.get("status") or "waiting"
    current_task = hb.get("current_task") or ""
    if current_task:
        mode = "busy"
    elif status in {"idle", "light", "medium"}:
        mode = "idle"
    else:
        mode = status
    return {
        "node_id": node_id,
        "status": status,
        "mode": mode,
        "worker_version": hb.get("worker_version") or "N/A",
        "package_hash": hb.get("package_hash") or "",
        "package_hash_short": short_hash(hb.get("package_hash") or ""),
        "current_task": current_task,
        "current_mode": hb.get("current_mode") or status,
        "last_heartbeat": hb.get("timestamp") or hb.get("last_seen") or "",
        "heartbeat_age_seconds": age_seconds(hb.get("timestamp") or hb.get("last_seen") or ""),
        "last_evidence": {
            "timestamp": last_evidence.get("timestamp", ""),
            "task_id": last_evidence.get("task_id", ""),
            "filename": last_evidence.get("filename") or last_evidence.get("stored_as", ""),
        } if last_evidence else {},
        "capabilities": hb.get("capabilities") or [],
        "supported_task_types": hb.get("supported_task_types") or [],
    }

def enrich_node_status(status, live_snapshot, public_snapshot):
    node = status.get("node_id")
    live_worker = (live_snapshot.get("workers") or {}).get(node, {})
    public_worker = {}
    if node == "local-01":
        public_worker = public_snapshot.get("local_01_status") or {}
    elif node == "local-02":
        public_worker = public_snapshot.get("local_02_status") or {}
    merged = dict(public_worker)
    merged.update(status)
    if live_worker:
        for key in ["hostname", "heartbeat_ok", "status_class", "governance_mode", "can_claim_task", "manual_update_required", "self_update_ready", "report_mode"]:
            if live_worker.get(key) is not None:
                merged[key] = live_worker.get(key)
        if live_worker.get("heartbeat_age_seconds") is not None:
            merged["heartbeat_age_seconds"] = live_worker.get("heartbeat_age_seconds")
        if live_worker.get("last_seen"):
            merged["last_heartbeat"] = live_worker.get("last_seen")
    age = merged.get("heartbeat_age_seconds")
    stale = age is None or age > 300
    merged["stale"] = bool(stale)
    merged["health_label"] = "stale/offline" if stale else ("busy" if merged.get("current_task") else "idle")
    merged["owner"] = "本机节点 + Hub 调度"
    if node == "local-01":
        merged["role_cn"] = "轻中工蜂 / dry-run 证据"
        merged["next_local_root"] = "保持 freshness 与 dry-run evidence"
    else:
        merged["role_cn"] = "中重工蜂 / 回测矩阵"
        merged["next_local_root"] = "多周期矩阵与参数实验"
    return merged

def failure_summary(patterns, results):
    open_statuses = {"active_debt", "active_blocker", "open", "unresolved"}
    absorbed_statuses = {"resolved", "fixed", "active_immunity", "monitor_landed", "policy_landed"}
    bucket_counts = {"open": 0, "resolved": 0, "archived": 0, "total": len(patterns)}
    category_counts = {
        "open": {},
        "resolved": {},
        "archived": {},
        "total": {},
    }
    def category(row):
        text = json.dumps(row, ensure_ascii=False).lower()
        if "state_reset" in text or "state reset" in text:
            return "state_reset"
        if "self_update" in text or "self update" in text or "ps1" in text:
            return "self_update"
        if "outbox" in text or "retry" in text:
            return "outbox"
        if "api_451" in text or "451" in text:
            return "api_451"
        if "vision" in text:
            return "vision"
        if "handler" in text:
            return "handler"
        return "other"
    open_recent = []
    for row in patterns:
        status = str(row.get("status") or "").lower()
        bucket = "archived"
        if status in open_statuses:
            bucket = "open"
        elif status in absorbed_statuses or row.get("immunity_rule") or row.get("self_immunity_rule"):
            bucket = "resolved"
        bucket_counts[bucket] += 1
        cat = category(row)
        category_counts[bucket][cat] = category_counts[bucket].get(cat, 0) + 1
        category_counts["total"][cat] = category_counts["total"].get(cat, 0) + 1
        if bucket == "open":
            open_recent.append(row)
    recent = []
    recent_source = (open_recent[-6:] if open_recent else patterns[-10:])[::-1]
    for row in recent_source:
        status = str(row.get("status") or "").lower()
        if status in open_statuses:
            status_label = "未闭合"
        elif status in absorbed_statuses or row.get("immunity_rule") or row.get("self_immunity_rule"):
            status_label = "已吸收"
        else:
            status_label = "历史样本"
        recent.append({
            "pattern_id": row.get("pattern_id") or row.get("pattern_name") or "",
            "pattern_name": row.get("pattern_name") or row.get("pattern_id") or "",
            "status": status_label,
            "root_cause": row.get("root_cause") or row.get("description") or "",
            "timestamp": row.get("created_at") or row.get("timestamp") or "",
        })
    names = ["state_reset", "stale", "self_update", "api_451", "vision", "outbox", "ps1", "handler"]
    counts = {name: 0 for name in names}
    all_text = "\n".join(json.dumps(row, ensure_ascii=False).lower() for row in patterns[-200:])
    for name in names:
        counts[name] = all_text.count(name.replace("_", " "))
        counts[name] += all_text.count(name)
    return {
        "recent": recent,
        "counts": counts,
        "bucket_counts": bucket_counts,
        "category_counts": category_counts,
        "open_patterns_count": bucket_counts["open"],
        "resolved_patterns_count": bucket_counts["resolved"],
        "archived_patterns_count": bucket_counts["archived"],
        "total_patterns": len(patterns),
        "display_note": "open/resolved/archived are status buckets; legacy counts are historical text frequencies and should not be read as current incidents",
    }

def evidence_summary(evidence_rows):
    by_node = {}
    for row in evidence_rows:
        node = row.get("node_id") or "unknown"
        by_node[node] = by_node.get(node, 0) + 1
    latest = evidence_rows[-1] if evidence_rows else {}
    return {
        "total": len(evidence_rows),
        "by_node": by_node,
        "latest": {
            "timestamp": latest.get("timestamp", ""),
            "node_id": latest.get("node_id", ""),
            "task_id": latest.get("task_id", ""),
            "filename": latest.get("filename") or latest.get("stored_as", ""),
        } if latest else {},
    }

def latest_strategy_summary(strategy_rows):
    valid = [row for row in strategy_rows if isinstance(row, dict)]
    latest = valid[-1] if valid else {}
    matrix = None
    for row in reversed(valid):
        if row.get("record_type") == "multi_timeframe_comparison" or isinstance(row.get("timeframes"), dict):
            matrix = row
            break
    rows = []
    if matrix:
        for key, val in (matrix.get("timeframes") or {}).items():
            if not isinstance(val, dict):
                continue
            rows.append({
                "line_id": key,
                "trades": val.get("trades"),
                "wins": val.get("wins"),
                "losses": val.get("losses"),
                "winrate": val.get("wr") if val.get("wr") is not None else val.get("win_rate"),
                "pnl": val.get("pnl") if val.get("pnl") is not None else val.get("pnl_net"),
                "pf": val.get("pf") or val.get("profit_factor"),
                "drawdown": val.get("drawdown"),
                "decision": matrix.get("decision") or "observe",
                "window": val.get("window"),
            })
    recent = []
    for row in valid[-8:][::-1]:
        recent.append({
            "strategy_name": row.get("strategy_name") or row.get("strategy") or "",
            "pair": row.get("pair") or "",
            "timeframe": row.get("timeframe") or "",
            "market_type": row.get("market_type") or "",
            "trade_count": row.get("trade_count"),
            "winrate": row.get("win_rate"),
            "pnl": row.get("pnl_net") if row.get("pnl_net") is not None else row.get("pnl_gross"),
            "profit_factor": row.get("profit_factor"),
            "status": row.get("status") or row.get("decision") or "",
            "timestamp": row.get("timestamp") or "",
        })
    return {
        "total": len(valid),
        "latest_timestamp": latest.get("timestamp") or "",
        "latest_status": latest.get("status") or latest.get("decision") or "",
        "matrix": rows,
        "matrix_decision": matrix.get("decision") if matrix else "",
        "matrix_trend": matrix.get("trend") if matrix else "",
        "best_line": matrix.get("best_line") if matrix else "",
        "recent": recent,
    }

def strategy_ranking_summary():
    ranking = read_json(LEDGERS / "strategy_pool_ranking.json")
    rows = ranking.get("rankings") or ranking.get("items") or []
    if not isinstance(rows, list):
        rows = []
    clean = []
    for row in rows[:24]:
        if not isinstance(row, dict):
            continue
        clean.append({
            "rank": row.get("rank"),
            "strategy": row.get("strategy") or row.get("strategy_name") or "",
            "pair": row.get("pair") or "",
            "timeframe": row.get("timeframe") or "",
            "score": row.get("score"),
            "net_pnl": row.get("net_pnl") if row.get("net_pnl") is not None else row.get("pnl"),
            "closed_trades": row.get("closed_trades"),
            "status": row.get("status") or "",
            "verdict": row.get("verdict") or "",
            "source": row.get("source") or "",
            "latest_evidence": row.get("latest_evidence") or "",
        })
    return {
        "generated_at": ranking.get("generated_at") or "",
        "methodology": ranking.get("ranking_methodology") or ranking.get("methodology") or "",
        "top": clean[:8],
        "all": clean,
        "source": str(LEDGERS / "strategy_pool_ranking.json"),
    }

def execution_quality_summary(rows):
    valid = [row for row in rows if isinstance(row, dict)]
    recent = []
    for row in valid[-10:][::-1]:
        refs = row.get("evidence_refs")
        if isinstance(refs, list) and refs:
            evidence_ref = refs[0]
        else:
            evidence_ref = row.get("evidence_ref") or ""
        recent.append({
            "timestamp": row.get("timestamp") or row.get("absorbed_at") or "",
            "strategy": row.get("strategy") or row.get("strategy_name") or "",
            "pair": row.get("pair") or "",
            "timeframe": row.get("timeframe") or "",
            "pnl": row.get("pnl") if row.get("pnl") is not None else row.get("net_pnl"),
            "closed_trades": row.get("closed_trades") or row.get("trades"),
            "verdict": row.get("verdict") or row.get("status") or "",
            "source": row.get("absorbed_by") or row.get("source") or "",
            "evidence_ref": evidence_ref,
        })
    positive = 0
    negative = 0
    awaiting = 0
    for row in valid:
        pnl = row.get("pnl") if row.get("pnl") is not None else row.get("net_pnl")
        try:
            pnl_val = float(pnl)
            if pnl_val > 0:
                positive += 1
            elif pnl_val < 0:
                negative += 1
            else:
                awaiting += 1
        except Exception:
            text = json.dumps(row, ensure_ascii=False).lower()
            if "await" in text or "no_closed" in text:
                awaiting += 1
    return {
        "total": len(valid),
        "positive": positive,
        "negative": negative,
        "awaiting": awaiting,
        "recent": recent,
        "source": str(LEDGERS / "execution_quality_ledger.jsonl"),
    }

def experiment_summary(experiment_rows):
    valid = [row for row in experiment_rows if isinstance(row, dict)]
    counts = {}
    for row in valid:
        status = row.get("result_status") or row.get("promotion_decision") or row.get("severity") or "unknown"
        counts[status] = counts.get(status, 0) + 1
    return {
        "total": len(valid),
        "counts": counts,
        "recent": [{
            "experiment_id": row.get("experiment_id") or row.get("event") or "",
            "pair": row.get("pair") or "",
            "timeframe": row.get("timeframe") or "",
            "status": row.get("result_status") or row.get("severity") or "",
            "decision": row.get("promotion_decision") or row.get("next_action") or "",
            "timestamp": row.get("timestamp") or "",
        } for row in valid[-8:][::-1]]
    }

def self_audit_summary(rows):
    valid = [row for row in rows if isinstance(row, dict)]
    by_organ = {}
    by_action = {}
    for row in valid[-500:]:
        organ = row.get("organ") or row.get("source") or "unknown"
        action = row.get("action") or row.get("event") or "unknown"
        by_organ[organ] = by_organ.get(organ, 0) + 1
        by_action[action] = by_action.get(action, 0) + 1
    recent = []
    for row in valid[-10:][::-1]:
        recent.append({
            "timestamp": row.get("timestamp") or row.get("created_at") or "",
            "organ": row.get("organ") or row.get("source") or "",
            "action": row.get("action") or row.get("event") or "",
            "status": row.get("status") or "",
            "summary": row.get("summary") or row.get("reason") or row.get("trigger_reason") or "",
            "report_path": row.get("report_path") or "",
        })
    return {
        "total": len(valid),
        "recent": recent,
        "top_organs": sorted(by_organ.items(), key=lambda item: item[1], reverse=True)[:8],
        "top_actions": sorted(by_action.items(), key=lambda item: item[1], reverse=True)[:8],
        "source": str(LEDGERS / "self_audit_actions.jsonl"),
    }

def five_dimension_details(scores, dry, task_counts, evidence_info, failure_info, strategy_info, live_small, data_health):
    def score_item(key):
        return next((row for row in scores if row.get("key") == key), {})
    matrix_rows = strategy_info.get("matrix") or []
    best_line = strategy_info.get("best_line") or "暂无正收益线"
    live_blockers = live_small.get("blockers") or []
    first_blocker = live_blockers[0] if live_blockers else None
    if isinstance(first_blocker, dict):
        first_blocker_text = first_blocker.get("detail") or first_blocker.get("id") or "等待 live_small 证据门"
    elif first_blocker:
        first_blocker_text = str(first_blocker)
    else:
        first_blocker_text = "等待 live_small 证据门"
    latest_evidence_ts = ((evidence_info.get("latest") or {}).get("timestamp") or "")
    open_failures = (failure_info.get("bucket_counts") or {}).get("open", 0)
    stale_sources = [row for row in data_health if row.get("stale")]
    entries = {
        "profit": {
            "support": f"dry-run PnL {dry.get('pnl_abs', 'N/A')}；矩阵 {len(matrix_rows)} 条",
            "drag": first_blocker_text,
            "next": best_line or "继续多周期/参数矩阵",
            "evidence": "/opt/quant-fabric/14_ledgers/strategy_pool.jsonl",
        },
        "efficiency": {
            "support": f"pending {task_counts.get('current',{}).get('pending', 0)} / running {task_counts.get('current',{}).get('running', 0)}",
            "drag": f"未闭合 {task_counts.get('current',{}).get('unclosed', 0)}",
            "next": "空闲转五维正向任务，避免只跑 recovery",
            "evidence": "/opt/quant-fabric/14_ledgers/tasks.jsonl",
        },
        "stability": {
            "support": "daemon / cloud-hub-api / Hermes 由 snapshot 只读跟踪",
            "drag": f"open failure_patterns {open_failures}",
            "next": "优先闭合 self_update post-health 与 stale task",
            "evidence": "/opt/quant-fabric/14_ledgers/failure_patterns.jsonl",
        },
        "evidence": {
            "support": f"evidence 总数 {evidence_info.get('total', 0)}；最新 {latest_evidence_ts or 'N/A'}",
            "drag": f"stale 数据源 {len(stale_sources)}",
            "next": "保持 evidence/result/ledger/dashboard 同步",
            "evidence": "/opt/quant-fabric/14_ledgers/evidence_index.jsonl",
        },
        "evolution": {
            "support": f"已吸收 {failure_info.get('bucket_counts',{}).get('resolved', 0)}；策略池 {strategy_info.get('total', 0)}",
            "drag": "赚钱器官仍需正收益样本",
            "next": "把失败转免疫，把矩阵转策略裁决",
            "evidence": "/opt/quant-fabric/14_ledgers/strategy_pool.jsonl",
        },
    }
    out = []
    for item in scores:
        key = item.get("key")
        out.append({**item, **entries.get(key, {})})
    return out

def derive_current_root(task_counts, failure_info, live_small, local_01, local_02, strategy_info):
    blockers = live_small.get("blockers") or []
    if blockers:
        first = blockers[0]
        if isinstance(first, dict):
            first_detail = first.get("detail") or first.get("id") or "证据门未通过"
        else:
            first_detail = str(first)
        return {
            "title": "live_small 未就绪",
            "detail": first_detail,
            "owner": "Hub / strategy_pool / 明山拍板",
            "needs_master": True,
            "source": "/opt/quant-fabric/04_reports/live_small_readiness.json",
        }
    for node in [local_01, local_02]:
        if node.get("stale"):
            return {
                "title": f"{node.get('node_id')} heartbeat stale",
                "detail": f"最后心跳 {node.get('last_heartbeat') or 'N/A'}",
                "owner": node.get("node_id"),
                "needs_master": False,
                "source": "/opt/quant-fabric/14_ledgers/heartbeats.jsonl",
            }
    if (failure_info.get("bucket_counts") or {}).get("open", 0):
        return {
            "title": "存在未闭合 failure_pattern",
            "detail": f"open={(failure_info.get('bucket_counts') or {}).get('open', 0)}",
            "owner": "Codex / Hub",
            "needs_master": False,
            "source": "/opt/quant-fabric/14_ledgers/failure_patterns.jsonl",
        }
    return {
        "title": "继续增厚赚钱证据",
        "detail": strategy_info.get("matrix_trend") or "等待下一轮策略/参数矩阵",
        "owner": "local-02 / Hub",
        "needs_master": False,
        "source": "/opt/quant-fabric/14_ledgers/strategy_pool.jsonl",
    }

def metrics_per_hour(rows, timestamp_key="timestamp"):
    now = datetime.now(timezone.utc)
    count = 0
    for row in rows:
        dt = parse_iso(row.get(timestamp_key) or "")
        if dt and (now - dt).total_seconds() <= 3600:
            count += 1
    return count

def cloud_resources():
    free = command_json(["bash", "-lc", "free -m | awk '/Mem:/ {print $3, $2}'"])
    disk = command_json(["bash", "-lc", "df -Pm /opt/quant-fabric | awk 'NR==2 {print $3, $2}'"])
    cpu = command_json(["bash", "-lc", "awk -v l=$(cut -d' ' -f1 /proc/loadavg) -v c=$(nproc) 'BEGIN {printf \"%.1f\", (l/c)*100}'"])
    def pct(pair):
        try:
            used, total = [float(x) for x in pair.split()[:2]]
            return round(used / total * 100, 1), int(total)
        except Exception:
            return None, None
    mem_pct, mem_total = pct(free)
    disk_pct, disk_total = pct(disk)
    try:
        cpu_pct = min(100.0, max(0.0, float(cpu)))
    except Exception:
        cpu_pct = None
    return {
        "cpu_percent": cpu_pct,
        "memory_percent": mem_pct,
        "memory_total_mb": mem_total,
        "disk_percent": disk_pct,
        "disk_total_mb": disk_total,
    }

def freshness_state(public):
    freshness = public.get("evidence_freshness") or read_json(REPORTS / "freshness_alert.json")
    return freshness if isinstance(freshness, dict) else {}

def source_health(public, live_snapshot, heartbeats):
    sources = []
    for label, ts, warn in [
        ("dashboard_public_snapshot", public.get("data_source_timestamp") or public.get("generated_at"), 180),
        ("live_snapshot", live_snapshot.get("generated_at"), 180),
    ]:
        age = age_seconds(ts)
        sources.append({
            "name": label,
            "timestamp": ts or "",
            "age_seconds": age,
            "stale": age is None or age > warn,
            "warn_after_seconds": warn,
        })
    latest_hb = {}
    for row in heartbeats:
        node = row.get("node_id")
        if node in {"local-01", "local-02"}:
            latest_hb[node] = row
    for node, row in latest_hb.items():
        ts = row.get("timestamp") or row.get("last_seen")
        age = age_seconds(ts)
        sources.append({
            "name": f"{node}_heartbeat",
            "timestamp": ts or "",
            "age_seconds": age,
            "stale": age is None or age > 300,
            "warn_after_seconds": 300,
        })
    return sources

def authorization_scope(dashboard):
    auth = dashboard.get("authorization_scope_status") or {}
    if auth:
        return auth
    default = read_json(ROOT / "09_configs/authorization_scope/authorization_scope_default_draft.json")
    return {
        "scope_id": default.get("scope_id", "N/A"),
        "mode": default.get("mode", "N/A"),
        "status": default.get("status", "N/A"),
        "capital_limit": default.get("capital_limit", 0),
    }

tasks = read_jsonl(LEDGERS / "tasks.jsonl")
results = read_jsonl(LEDGERS / "results.jsonl")
evidence = read_jsonl(LEDGERS / "evidence_index.jsonl")
heartbeats = read_jsonl(LEDGERS / "heartbeats.jsonl")
failure_patterns = read_jsonl(LEDGERS / "failure_patterns.jsonl")
worker_utilization = read_jsonl(LEDGERS / "worker_utilization.jsonl")
task_generation = read_jsonl(LEDGERS / "task_generation.jsonl")
five_dimension_metrics = read_jsonl(LEDGERS / "five_dimension_metrics.jsonl")
strategy_rows = read_jsonl(LEDGERS / "strategy_pool.jsonl")
experiment_rows = read_jsonl(LEDGERS / "experiment_pool.jsonl")
execution_quality_rows = read_jsonl(LEDGERS / "execution_quality_ledger.jsonl")
self_audit_rows = read_jsonl(LEDGERS / "self_audit_actions.jsonl")

scores, dashboard = score_from_dashboard()
public_snapshot = read_json(REPORTS / "dashboard_public_snapshot.json")
live_snapshot = read_json(REPORTS / "live_snapshot.json")
live_small = read_json(REPORTS / "live_small_readiness.json")
next_actions = read_json(REPORTS / "next_actions.json")
task_counts, recent_tasks = task_summary(tasks)
current_status = read_text(REPORTS / "current_status.md", limit=4000)
resources = cloud_resources()
evidence_info = evidence_summary(evidence)
failure_info = failure_summary(failure_patterns, results)
local_01 = enrich_node_status(node_status("local-01", heartbeats, evidence), live_snapshot, public_snapshot)
local_02 = enrich_node_status(node_status("local-02", heartbeats, evidence), live_snapshot, public_snapshot)
dry_run_status = dry_run_from_results(results, tasks)
strategy_info = latest_strategy_summary(strategy_rows)
strategy_ranking = strategy_ranking_summary()
execution_quality_info = execution_quality_summary(execution_quality_rows)
experiment_info = experiment_summary(experiment_rows)
self_audit_info = self_audit_summary(self_audit_rows)
data_health_rows = source_health(public_snapshot, live_snapshot, heartbeats)
dimension_details = five_dimension_details(scores, dry_run_status, task_counts, evidence_info, failure_info, strategy_info, live_small, data_health_rows)
current_root = derive_current_root(task_counts, failure_info, live_small, local_01, local_02, strategy_info)

def blocker_id(item):
    if isinstance(item, dict):
        return item.get("id", "")
    return str(item or "")

def data_revision(payload):
    selected = {
        "data_source_timestamp": payload.get("data_source_timestamp"),
        "five_dimension_scores": payload.get("five_dimension_scores"),
        "workers": {
        "local_01_status": payload.get("local_01_status"),
        "local_02_status": payload.get("local_02_status"),
        "strategy_pool_summary": payload.get("strategy_pool_summary"),
        "current_root": payload.get("current_root"),
        },
        "dry_run_status": payload.get("dry_run_status"),
        "task_summary": payload.get("task_summary"),
        "failure_patterns_summary": payload.get("failure_patterns_summary"),
        "live_small_readiness": payload.get("live_small_readiness"),
        "data_health": payload.get("data_health"),
    }
    return hashlib.sha256(json.dumps(selected, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

snapshot = {
    "schema_version": "dashboard_public_snapshot.v4-operational-cockpit",
    "generated_at": now_iso(),
    "data_source_timestamp": public_snapshot.get("data_source_timestamp") or public_snapshot.get("generated_at") or now_iso(),
    "system_status": public_snapshot.get("system_status") or ("running" if service_active("cloud-hub-api") == "active" else "degraded"),
    "cycle_id": public_snapshot.get("daemon_cycle_id") or dashboard.get("cycle_id") or (five_dimension_metrics[-1].get("cycle_id") if five_dimension_metrics else "N/A"),
    "refresh_policy": {"running_seconds": 10, "idle_seconds": 30, "hidden_seconds": 60},
    "five_dimension_scores": scores,
    "five_dimension_details": dimension_details,
    "score_delta": dashboard.get("score_delta") or {},
    "cloud_hub_status": {
        "node_id": "cloud-hub-01",
        "hostname": socket.gethostname(),
        "cloud_hub_api": service_active("cloud-hub-api"),
        "hermes_gateway": service_active("hermes-gateway-cloud-hub"),
        "resources": resources,
    },
    "local_01_status": local_01,
    "local_02_status": local_02,
    "dry_run_status": dry_run_status,
    "task_summary": task_counts,
    "recent_tasks": recent_tasks,
    "evidence_summary": evidence_info,
    "failure_patterns_summary": failure_info,
    "worker_utilization": {
        "latest": worker_utilization[-2:] if worker_utilization else [],
        "tasks_per_hour": metrics_per_hour(results),
        "evidence_per_hour": metrics_per_hour(evidence),
    },
    "task_generation_summary": {
        "total": len(task_generation),
        "recent": task_generation[-6:][::-1] if task_generation else [],
    },
    "strategy_pool_summary": strategy_info,
    "strategy_pool_ranking": strategy_ranking,
    "execution_quality_summary": execution_quality_info,
    "experiment_pool_summary": experiment_info,
    "self_audit_summary": self_audit_info,
    "authorization_scope_status": authorization_scope(dashboard),
    "market_snapshot": {
        "BTC/USDT": None,
        "ETH/USDT": None,
        "source": "N/A",
        "regime": "N/A",
    },
    "live_snapshot": {
        "generated_at": live_snapshot.get("generated_at", ""),
        "dry_run_database_count": len(live_snapshot.get("dry_run_databases") or live_snapshot.get("dryrun_dbs") or []),
        "freqtrade_process_count": len(live_snapshot.get("freqtrade_processes") or []),
        "path": str(REPORTS / "live_snapshot.json"),
    },
    "live_small_readiness": {
        "status": live_small.get("status") or live_small.get("readiness") or "N/A",
        "readiness": live_small.get("readiness") or live_small.get("status") or "N/A",
        "scope": live_small.get("scope") or "N/A",
        "next_step": live_small.get("next_step") or "",
        "blockers": (live_small.get("blockers") or [])[:4],
        "assessment_date": live_small.get("assessment_date") or "",
        "stale": (age_seconds(live_small.get("assessment_date") or "") or 10**9) > 7200,
    },
    "evidence_freshness": freshness_state(public_snapshot),
    "data_health": data_health_rows,
    "current_root": current_root,
    "roadmap": [
        {"stage": "基础设施稳定", "status": "运行中", "evidence": "/opt/quant-fabric/04_reports/current_status.md", "blocker": "", "next": "保持 daemon/watchdog"},
        {"stage": "自问验证", "status": "运行中", "evidence": "/opt/quant-fabric/14_ledgers/failure_patterns.jsonl", "blocker": f"open {failure_info.get('bucket_counts',{}).get('open', 0)}", "next": "故障继续沉淀为免疫"},
        {"stage": "赚钱器官成型", "status": "推进中", "evidence": "/opt/quant-fabric/14_ledgers/strategy_pool.jsonl", "blocker": blocker_id((live_small.get("blockers") or ["N/A"])[0]), "next": strategy_info.get("matrix_decision") or "继续矩阵"},
        {"stage": "live_small 前置证据", "status": live_small.get("readiness") or live_small.get("status") or "N/A", "evidence": "/opt/quant-fabric/04_reports/live_small_readiness.json", "blocker": ", ".join([blocker_id(b) for b in (live_small.get("blockers") or [])[:2]]), "next": live_small.get("next_step") or "等待证据门"},
        {"stage": "资金阀门扩大", "status": "未启动", "evidence": "authorization_scope + capital_scale_candidate", "blocker": "live_small NOT READY", "next": "只在授权域与拍板项后推进"},
    ],
    "next_actions": next_actions.get("actions") or [],
    "next_growth_points": public_snapshot.get("next_growth_points") or dashboard.get("next_growth_points") or [],
    "stagnation_points": dashboard.get("stagnation_points") or [],
    "current_status_excerpt": current_status,
    "report_paths": {
        "dashboard_public_snapshot": str(SNAPSHOT_PATH),
        "five_dimension_dashboard_v2": str(REPORTS / "five_dimension_dashboard_v2.json"),
        "current_status": str(REPORTS / "current_status.md"),
    },
    "source_files": {
        "dashboard_public_snapshot": str(REPORTS / "dashboard_public_snapshot.json"),
        "live_snapshot": str(REPORTS / "live_snapshot.json"),
        "live_small_readiness": str(REPORTS / "live_small_readiness.json"),
        "five_dimension_dashboard": str(REPORTS / "five_dimension_dashboard_v2.json"),
        "five_dimension_metrics": str(LEDGERS / "five_dimension_metrics.jsonl"),
        "worker_utilization": str(LEDGERS / "worker_utilization.jsonl"),
        "task_generation": str(LEDGERS / "task_generation.jsonl"),
        "failure_patterns": str(LEDGERS / "failure_patterns.jsonl"),
        "tasks": str(LEDGERS / "tasks.jsonl"),
        "results": str(LEDGERS / "results.jsonl"),
        "evidence_index": str(LEDGERS / "evidence_index.jsonl"),
        "strategy_pool_ranking": str(LEDGERS / "strategy_pool_ranking.json"),
        "execution_quality": str(LEDGERS / "execution_quality_ledger.jsonl"),
        "self_audit_actions": str(LEDGERS / "self_audit_actions.jsonl"),
    },
    "adapter_status": {"status": "ok", "mode": "read_only_cloud_snapshot_merge", "bad_jsonl_rows_ignored": True},
}

snapshot["data_revision"] = data_revision(snapshot)
print(json.dumps(snapshot, ensure_ascii=False))
'''


def fetch_snapshot(output: Path) -> dict:
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ssh", "cloud-hub-01", "python3", "-"]
    result = subprocess.run(cmd, input=REMOTE_CODE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=45)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or f"ssh exited {result.returncode}")
    text = result.stdout.strip()
    snapshot = json.loads(text)
    output.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return snapshot


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    output = Path(args.output)
    try:
      snapshot = fetch_snapshot(output)
    except Exception as exc:
      if output.exists():
          cached = json.loads(output.read_text(encoding="utf-8"))
          cached["adapter_status"] = {"status": "cached_after_fetch_error", "error": str(exc)}
          output.write_text(json.dumps(cached, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
          if not args.quiet:
              print(json.dumps(cached, ensure_ascii=False, indent=2))
          return 0
      print(f"fetch_snapshot_failed: {exc}", file=sys.stderr)
      return 1
    if not args.quiet:
        print(json.dumps(snapshot, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
