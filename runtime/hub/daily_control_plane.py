#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Render the canonical, evidence-backed control table for the daily report."""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import shutil
import subprocess
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from jsonl_safe_reader import iter_jsonl_tail

ROOT = Path("/opt/quant-fabric")
sys.path.insert(0, str(ROOT / "10_scripts"))
from topology_policy import active_worker_nodes, load_topology  # noqa: E402

ROOT_SEED = ROOT / "00_root_seed"
LEDGER = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
NOW = datetime.now(timezone.utc)
SINCE = NOW - timedelta(hours=24)
DIMENSIONS = ("profit", "efficiency", "stability", "evidence", "evolution")
CN = {
    "profit": "赚钱",
    "efficiency": "效率",
    "stability": "稳定",
    "evidence": "证据",
    "evolution": "进化",
}


def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(
            timezone.utc
        )
    except Exception:
        return None


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def active_root_rollback_audit():
    pointer_path = ROOT_SEED / "current_root_package.json"
    pointer = load_json(pointer_path, {})
    root_path = Path(pointer.get("path") or "")
    manifest_path = Path(pointer.get("source_manifest") or "")
    primary_rollback = Path(pointer.get("rollback_path") or "")
    manifest = load_json(manifest_path, {}) if manifest_path.is_file() else {}
    rollback_paths = [
        Path(value)
        for value in manifest.get("rollback_paths", [])
        if isinstance(value, str) and value
    ]
    closure = manifest.get("closure_checks") or {}
    checks = {
        "pointer_is_active": pointer.get("status") == "active_root_package",
        "root_exists": root_path.is_file(),
        "root_sha_matches_pointer": (
            root_path.is_file()
            and bool(pointer.get("sha256"))
            and sha256(root_path) == pointer.get("sha256")
        ),
        "manifest_exists": manifest_path.is_file(),
        "manifest_root_sha_matches_pointer": (
            manifest.get("root_sha256") == pointer.get("sha256")
        ),
        "primary_rollback_exists": primary_rollback.is_file(),
        "manifest_rollback_set_nonempty": bool(rollback_paths),
        "all_manifest_rollbacks_exist": (
            bool(rollback_paths) and all(path.is_file() for path in rollback_paths)
        ),
        "rollback_scripts_parse": closure.get("rollback_scripts_parse") is True,
        "preimage_sha_complete": closure.get("preimage_sha_complete") is True,
        "isolated_restore_byte_exact": (
            closure.get("isolated_restore_byte_exact") is True
        ),
    }
    status = "FULL" if all(checks.values()) else "PARTIAL"
    historical = load_json(
        REPORTS / "stage5_network_closure_rollback_audit_latest.json", {}
    )
    report = {
        "event": "active_root_rollback_audit",
        "timestamp": NOW.isoformat(),
        "scope": "active_root",
        "status": status,
        "non_destructive": (
            checks["preimage_sha_complete"]
            and checks["isolated_restore_byte_exact"]
        ),
        "root_revision": pointer.get("review_revision"),
        "root_sha256": pointer.get("sha256"),
        "pointer_path": str(pointer_path),
        "manifest_path": str(manifest_path),
        "primary_rollback_path": str(primary_rollback),
        "rollback_paths": [str(path) for path in rollback_paths],
        "checks": checks,
        "historical_stage5": {
            "status": historical.get("status"),
            "timestamp": historical.get("timestamp"),
            "authority": "historical_scope_only",
        },
    }
    output = REPORTS / "active_root_rollback_audit_latest.json"
    temporary = output.with_name(output.name + ".tmp")
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, output)
    return report


def iter_jsonl(path: Path, max_bytes: int = 32 * 1024 * 1024):
    yield from iter_jsonl_tail(path, max_bytes=max_bytes)


def row_ts(row: dict):
    for key in (
        "timestamp",
        "generated_at",
        "created_at",
        "completed_at",
        "updated_at",
        "absorbed_at",
        "observed_at",
    ):
        value = parse_ts(row.get(key))
        if value:
            return value
    return None


def count_since(path: Path, predicate=lambda row: True):
    count = 0
    for row in iter_jsonl(path):
        stamp = row_ts(row)
        if stamp and stamp >= SINCE and predicate(row):
            count += 1
    return count


def canonical_history():
    rows = []
    for row in iter_jsonl(LEDGER / "five_dimension_metrics_v2.jsonl"):
        if row.get("source") != "bnb_factory_stage3":
            continue
        stamp = row_ts(row)
        scores = row.get("scores_0_10")
        if stamp and isinstance(scores, dict):
            rows.append((stamp, row))
    rows.sort(key=lambda item: item[0])
    current = rows[-1][1] if rows else {}
    current_day = rows[-1][0].date() if rows else None
    previous = {}
    for stamp, row in reversed(rows):
        if current_day and stamp.date() < current_day:
            previous = row
            break
    if not previous:
        previous_report = REPORTS / (
            "daily_report_" + (NOW.date() - timedelta(days=1)).strftime("%Y%m%d") + ".md"
        )
        try:
            text = previous_report.read_text(encoding="utf-8", errors="replace")
            section = text.split("### Five Dimension v2 Stage3", 1)[1].split(
                "\n### ", 1
            )[0]
            scores = {}
            for key in DIMENSIONS:
                match = re.search(rf"^\| {key} \| ([0-9.]+) \|", section, re.MULTILINE)
                if match:
                    scores[key] = float(match.group(1))
            if len(scores) == len(DIMENSIONS):
                previous = {
                    "source": "previous_daily_report#Five Dimension v2 Stage3",
                    "scores_0_10": scores,
                }
        except Exception:
            previous = {}
    return current, previous


def service_state(unit: str):
    try:
        result = subprocess.run(
            ["systemctl", "is-active", unit],
            text=True,
            capture_output=True,
            timeout=3,
            check=False,
        )
        return result.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def latest_multitf():
    latest = {}
    for row in iter_jsonl(LEDGER / "execution_quality_ledger.jsonl"):
        if row.get("absorbed_by") != "evidence_index_bnb_min_backtest_absorber_v1":
            continue
        tf = str(row.get("timeframe") or "")
        if tf not in {"5m", "15m"}:
            continue
        stamp = row_ts(row) or datetime.min.replace(tzinfo=timezone.utc)
        if tf not in latest or stamp > latest[tf][0]:
            latest[tf] = (stamp, row)
    return {key: value[1] for key, value in latest.items()}


def latest_research_matrix():
    grouped = defaultdict(list)
    latest_stamp = {}
    for row in iter_jsonl(LEDGER / "structured_backtest_results.jsonl"):
        task_id = str(row.get("source_task_id") or "")
        if (
            row.get("research_axis")
            not in {
                "exit_signal_parameter_effectiveness_v1",
                "entry_quality_buy_signal_v1",
                "entry_regime_adx_mtf_v1",
                "entry_regime_fee_aware_v1",
                "strategy_family_radar_discovery_v1",
                "strategy_family_radar_sample_expansion_v1",
                "strategy_family_radar_full_coverage_v1",
                "strategy_family_radar_oos_v1",
                "strategy_family_temporal_robustness_v1",
            }
            and not any(
            token in task_id
            for token in (
                "bnb_signal_exit_rese",
                "bnb_fee_efficiency_r",
                "bnb_exit_signal_para",
                "exit-signal-effectiveness",
                "bnb_buy_signal_entry",
                "bnb_entry_regime_adx",
                "bnb_entry_regime_fe",
                "bnb_strategy_family",
            )
            )
        ):
            continue
        grouped[task_id].append(row)
        stamp = row_ts(row) or datetime.min.replace(tzinfo=timezone.utc)
        latest_stamp[task_id] = max(latest_stamp.get(task_id, stamp), stamp)
    if not grouped:
        return {}
    task_id = max(grouped, key=lambda key: latest_stamp[key])
    latest_by_variant = {}
    for row in grouped[task_id]:
        variant_id = row.get("parameter_set_id") or row.get("variant") or "unknown"
        stamp = row_ts(row) or datetime.min.replace(tzinfo=timezone.utc)
        previous = latest_by_variant.get(variant_id)
        if previous is None or stamp >= previous[0]:
            latest_by_variant[variant_id] = (stamp, row)
    variants = [value[1] for value in latest_by_variant.values()]
    numeric = [row for row in variants if isinstance(row.get("net_pnl"), (int, float))]
    research_axis = next(
        (
            row.get("research_axis")
            or (row.get("parameter_set") or {}).get("research_axis")
            for row in variants
            if row.get("research_axis")
            or (row.get("parameter_set") or {}).get("research_axis")
        ),
        None,
    )
    minimum_trades = max(
        (
            int((row.get("success_gates") or {}).get("minimum_trades_per_variant") or 0)
            for row in variants
        ),
        default=0,
    )
    eligible = [
        row
        for row in numeric
        if int(row.get("total_trades") or 0) >= minimum_trades
    ]
    if research_axis in {
        "entry_regime_fee_aware_v1",
        "strategy_family_radar_discovery_v1",
        "strategy_family_radar_sample_expansion_v1",
        "strategy_family_radar_full_coverage_v1",
        "strategy_family_radar_oos_v1",
        "strategy_family_temporal_robustness_v1",
    }:
        best = (
            max(
                eligible or numeric,
                key=lambda row: (
                    float(row.get("profit_factor") or 0),
                    float(
                        row.get("radar_cost_adjusted_net")
                        if row.get("radar_cost_adjusted_net") is not None
                        else row.get("net_pnl")
                        or 0
                    ),
                ),
            )
            if eligible or numeric
            else {}
        )
    else:
        best = max(eligible or numeric, key=lambda row: row["net_pnl"]) if numeric else {}
    thin_positive = [
        row
        for row in numeric
        if float(row.get("net_pnl") or 0) > 0
        and int(row.get("total_trades") or 0) < minimum_trades
    ]
    return {
        "task_id": task_id,
        "variant_count": len(variants),
        "minimum_trades_per_variant": minimum_trades,
        "eligible_variant_count": len(eligible),
        "thin_positive_seed_count": len(thin_positive),
        "best_variant": best.get("parameter_set_id") or best.get("variant"),
        "best_net_pnl": best.get("net_pnl"),
        "best_profit_factor": best.get("profit_factor"),
        "best_fee_to_estimated_gross_ratio": best.get(
            "fee_to_estimated_gross_ratio"
        ),
        "research_axis": research_axis,
        "parameter_effective": best.get("parameter_effective"),
        "exit_signal_variance": best.get("exit_signal_variance"),
        "signal_exit_by_variant": best.get("signal_exit_by_variant") or {},
        "entry_parameter_effective": best.get("entry_parameter_effective"),
        "entry_count_variance": best.get("entry_count_variance"),
        "entry_count_variance_by_timeframe": best.get(
            "entry_count_variance_by_timeframe"
        )
        or {},
        "entry_count_by_variant": best.get("entry_count_by_variant") or {},
        "buy_rsi_by_variant": best.get("buy_rsi_by_variant") or {},
        "regime_effectiveness": best.get("regime_effectiveness") or {},
        "regime_filter_effective": best.get("regime_filter_effective"),
        "fee_aware_effectiveness": best.get("fee_aware_effectiveness") or {},
        "fee_aware_target_met": best.get("fee_aware_target_met"),
        "radar_effectiveness": best.get("radar_effectiveness") or {},
        "radar_stage": best.get("radar_stage"),
        "radar_window_id": best.get("radar_window_id"),
        "radar_candidate_count": sum(
            bool(row.get("radar_candidate_eligible")) for row in variants
        ),
        "best_strategy_family": best.get("strategy_family_label"),
        "best_cost_adjusted_net": best.get("radar_cost_adjusted_net"),
        "entry_filter_mode": best.get("entry_filter_mode"),
        "adx_threshold": best.get("adx_threshold"),
        "informative_timeframes": best.get("informative_timeframes") or [],
        "near_positive_count": sum(bool(row.get("near_positive")) for row in variants),
        "positive_count": sum(bool(row.get("positive")) for row in variants),
        "variants": [
            {
                "id": row.get("parameter_set_id") or row.get("variant"),
                "net_pnl": row.get("net_pnl"),
                "profit_factor": row.get("profit_factor"),
                "trades": row.get("total_trades"),
                "trade_frequency_per_day": row.get("trade_frequency_per_day"),
                "entry_filter_mode": row.get("entry_filter_mode"),
                "adx_threshold": row.get("adx_threshold"),
                "informative_timeframes": row.get("informative_timeframes")
                or [],
                "strategy_family": row.get("strategy_family_label"),
                "radar_candidate_eligible": row.get(
                    "radar_candidate_eligible"
                ),
                "cost_adjusted_net": row.get("radar_cost_adjusted_net"),
            }
            for row in variants
        ],
    }


def metrics_freshness(current: dict, now):
    """Daily measurements use source time, never the projection refresh time."""
    source_at = None
    raw = next((current.get(k) for k in ('timestamp', 'generated_at', 'created_at') if current.get(k)), None)
    try:
        parsed = datetime.fromisoformat(str(raw).replace('Z', '+00:00'))
        if parsed.tzinfo is not None:
            source_at = parsed.astimezone(timezone.utc)
    except (ValueError, TypeError):
        pass
    age = (now - source_at).total_seconds() if source_at else None
    status = ('UNKNOWN' if age is None else 'INVALID_FUTURE' if age < 0
              else 'STALE' if age > 36 * 3600 else 'FRESH')
    return {'status': status, 'source_timestamp': source_at.isoformat() if source_at else None,
            'source_date': current.get('date'), 'age_seconds': age,
            'max_age_seconds': 36 * 3600, 'basis': 'source_time_not_projection_time'}


def canonical_snapshot(current: dict, previous: dict):
    path = LEDGER / "daily_five_dimension_canonical.jsonl"
    current_scores = current.get("scores_0_10", {})
    previous_scores = previous.get("scores_0_10", {})
    entry = {
        "event": "daily_five_dimension_canonical",
        "date": NOW.date().isoformat(),
        "timestamp": NOW.isoformat(),
        "source": "five_dimension_metrics_v2.jsonl#bnb_factory_stage3",
        "source_freshness": metrics_freshness(current, NOW),
        "scores_0_10": current_scores,
        "delta_1d": {
            key: round(
                float(current_scores.get(key, 0))
                - float(previous_scores.get(key, current_scores.get(key, 0))),
                2,
            )
            for key in DIMENSIONS
        },
    }
    previous_tail = None
    try:
        previous_tail = list(iter_jsonl(path))[-1]
    except Exception:
        previous_tail = None
    entry['delta_interpretation'] = ('SOURCE_HISTORY_COMPARISON_NOT_CURRENT_1D'
        if entry['source_freshness']['status'] != 'FRESH' else 'SOURCE_HISTORY_COMPARISON')
    entry['current_metrics_usable'] = entry['source_freshness']['status'] == 'FRESH'
    fingerprint = (entry["date"], entry["scores_0_10"], entry["delta_1d"],
                   entry['source_freshness']['source_timestamp'], entry['source_freshness']['status'])
    old_fingerprint = None
    if previous_tail:
        old_fingerprint = (
            previous_tail.get("date"),
            previous_tail.get("scores_0_10"),
            previous_tail.get("delta_1d"),
            previous_tail.get('source_freshness', {}).get('source_timestamp'),
            previous_tail.get('source_freshness', {}).get('status'),
        )
    if fingerprint != old_fingerprint:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def main() -> int:
    current, previous = canonical_history()
    if not current:
        print("## 明山数控总表\n\n_CANONICAL_FIVE_DIMENSION_UNAVAILABLE_")
        return 2
    canonical = canonical_snapshot(current, previous)
    scores = canonical["scores_0_10"]
    deltas = canonical["delta_1d"]
    subs = current.get("subdimensions", {})

    task_rows = [row for row in iter_jsonl(LEDGER / "tasks.jsonl") if (row_ts(row) or datetime.min.replace(tzinfo=timezone.utc)) >= SINCE]
    completed_ids = {
        str(row.get("task_id"))
        for row in task_rows
        if str(row.get("status") or row.get("lifecycle") or row.get("event")).lower()
        in {"completed", "success", "task_completed", "result_submitted"}
    }
    generated = {
        str(row.get("task_id"))
        for row in task_rows
        if row.get("generated_by")
        or row.get("source") in {"self_operating_daemon", "observer"}
        or str(row.get("task_id") or "").startswith("auto-")
    }
    manual = {
        str(row.get("task_id"))
        for row in task_rows
        if any(
            token in str(row.get("generated_by") or row.get("source") or "").lower()
            for token in ("manual", "inject", "ming", "gpt")
        )
    }
    duplicate_state = load_json(LEDGER / "bnb_dedup_cooldown_state.json", {})
    duplicate_rate = duplicate_state.get("duplicate_rate_estimate")

    cron = load_json(REPORTS / "cron_operational_audit_latest.json", {})
    cron_stderr = load_json(REPORTS / "cron_stderr_audit_latest.json", {})
    compactor = load_json(REPORTS / "ledger_compactor_guard_latest.json", {})
    capability_network = load_json(
        REPORTS / "bnb_l02_capability_network_latest.json", {}
    )
    reader_audit = load_json(REPORTS / "ledger_reader_audit_latest.json", {})
    rollback_audit = active_root_rollback_audit()
    lifecycle_audit = load_json(
        REPORTS / "task_lifecycle_closure_audit_latest.json", {}
    )
    factory = load_json(LEDGER / "bnb_factory_state.json", {})
    data_coverage = load_json(
        LEDGER / "bnb_data_coverage_state.json", {}
    )
    temporal_robustness = load_json(
        LEDGER / "bnb_temporal_robustness_state.json", {}
    )
    capability_contract = load_json(
        LEDGER / "worker_capability_ledger.json", {}
    )
    worker_manifest = load_json(
        ROOT
        / "11_packages"
        / "local-worker-client_windows_v1_manifest.json",
        {},
    )
    hot = load_json(LEDGER / "asset_hot_lane_state.json", {})
    nodes = load_json(LEDGER / "latest_node_state.json", {}).get("workers", {})
    multitf = latest_multitf()
    research_matrix = latest_research_matrix()
    five_minute = multitf.get("5m", {})
    five_minute_pnl = five_minute.get(
        "net_profit_abs", five_minute.get("net_pnl")
    )
    try:
        five_minute_pnl = float(five_minute_pnl)
    except (TypeError, ValueError):
        five_minute_pnl = None
    if five_minute_pnl is None:
        five_minute_truth = "5m awaiting canonical evidence"
    elif five_minute_pnl > 0:
        five_minute_truth = "5m latest window is fee-after net positive"
    else:
        five_minute_truth = "5m latest window remains fee-after net negative"

    evidence_delta = count_since(LEDGER / "evidence_index.jsonl")
    structured_delta = count_since(LEDGER / "structured_backtest_results.jsonl")
    eq_delta = count_since(LEDGER / "execution_quality_ledger.jsonl")
    self_audit_delta = count_since(LEDGER / "self_audit_actions.jsonl")
    failure_delta = count_since(LEDGER / "failure_patterns.jsonl")

    disk = shutil.disk_usage("/")
    disk_percent = round(disk.used / disk.total * 100, 1)
    daemon = service_state("quant-fabric-self-operating-daemon.service")
    gateway = service_state("hermes-gateway-cloud-hub.service")
    api = service_state("cloud-hub-api.service")

    evidence_summary = (
        f"evidence +{evidence_delta}; structured +{structured_delta}; "
        f"EQ +{eq_delta}; factory={(factory.get('level_gate') or {}).get('current_level', 'UNKNOWN')}"
    )
    auto_summary = (
        f"完成 {len(completed_ids)}; 自动生成 {len(generated)}; "
        f"人工注入 {len(manual)}; 重复率 {duplicate_rate if duplicate_rate is not None else 'unknown'}"
    )
    stability_summary = (
        f"cron high_risk={cron_stderr.get('high_risk', 'unknown')}; "
        f"daemon={daemon}; gateway={gateway}; api={api}; disk={disk_percent}%"
    )
    evolution_summary = (
        f"self_audit +{self_audit_delta}; failure_patterns +{failure_delta}; "
        f"cron_open={cron.get('still_open_count', 'unknown')}"
    )
    proof = {
        "profit": f"{five_minute_truth}; verified_positive={factory.get('verified_positive', 0)}",
        "efficiency": auto_summary,
        "stability": stability_summary,
        "evidence": evidence_summary,
        "evolution": evolution_summary,
    }

    print("## 明山数控总表")
    print()
    print("**唯一主口径**: `five_dimension_metrics_v2.jsonl#bnb_factory_stage3`（0-10）；旧原始口径仅作 COLD 审计，不参与日报裁决。")
    freshness = canonical['source_freshness']
    print(f"指标源状态：{freshness['status']}；源时间：{freshness['source_timestamp']}；"
          "表中分数和差值为该源历史值，报告生成时间不证明指标已刷新。")
    print()
    print("| 维度 | Score | Δ历史源 | 今日核心证据 | 当前阻断项 | 下一档提升条件 |")
    print("|---|---:|---:|---|---|---|")
    for key in DIMENSIONS:
        sub = subs.get(key, {})
        blocker = sub.get("down_condition") or "无新增阻断"
        next_condition = sub.get("up_condition")
        if not next_condition:
            next_condition = {
                "profit": "形成 fee-verified positive，并补 forward evidence",
                "efficiency": "降低重复率且保持自动任务闭环",
                "stability": "cron high_risk 与 lineage conflict 继续下降",
                "evidence": "多周期证据持续进入 EQ/factory/report",
                "evolution": "待自修项无需人工追问即可闭合",
            }[key]
        print(
            f"| {CN[key]} | {float(scores.get(key, 0)):.1f} | "
            f"{float(deltas.get(key, 0)):+.1f} | {proof[key]} | "
            f"{blocker} | {next_condition} |"
        )

    print()
    print("### 今日硬门与主控拍板")
    print(
        f"- verified_positive=`{factory.get('verified_positive', 0)}`; "
        f"forward_candidate=`{factory.get('forward_candidate', 0)}`; "
        f"live_small=`{factory.get('live_small_readiness', 'NOT_READY')}`。"
    )
    print("- 明山拍板：当前无需资源、API、资金或实盘授权；证据未过门，不生成激活请求。")
    print()
    print("### HOT 运行语义")
    print("- HOT asset: **ACTIVE** — `BNB/USDT:USDT futures` 是唯一生产主线。")
    active_nodes = ("cloud-hub-01", *active_worker_nodes(ROOT))
    print(
        f"- task pool: `{('IDLE' if all(not (nodes.get(n) or {}).get('current_task') for n in active_nodes) else 'BUSY')}`; "
        f"throttle: `{'ACTIVE' if hot.get('active') else 'CLEARED'}`; gate: `{'HELD' if hot.get('active') else 'CLEARED'}`。"
    )
    freshness = {}
    for node in active_worker_nodes(ROOT):
        seen = (nodes.get(node) or {}).get("last_seen") or (nodes.get(node) or {}).get(
            "timestamp"
        )
        stamp = parse_ts(seen)
        freshness[node] = bool(stamp and (NOW - stamp).total_seconds() <= 300)
    print(
        f"- daemon={daemon}; "
        + "; ".join(f"{node} heartbeat={freshness.get(node, False)}" for node in active_worker_nodes(ROOT))
        + "；local-02 / 二号机已退出当前控制面，仅保留审计历史。"
    )

    print()
    print("### BNB 赚钱证据控制线")
    for tf in ("5m", "15m"):
        row = multitf.get(tf, {})
        exits = row.get("exit_reason_counts") or row.get("exit_reasons") or {}
        print(
            f"- {tf}: trades={row.get('total_trades', row.get('closed_trades', 0))}, "
            f"PnL={row.get('net_profit_abs', row.get('net_pnl'))}, "
            f"fee={row.get('fee_total', row.get('fee_estimate', row.get('fee')))}, "
            f"fee/PnL={row.get('fee_to_profit_ratio')}, exits={json.dumps(exits, ensure_ascii=False)}, "
            f"decision={row.get('promotion_decision', row.get('verdict', 'unknown'))}。"
        )
    if five_minute_pnl is None:
        five_minute_attribution = "5m 等待同口径 structured evidence"
    elif five_minute_pnl > 0:
        five_minute_attribution = "5m 最新窗口为 Freqtrade 扣费后净正，但仍需跨窗复验"
    else:
        five_minute_attribution = "5m 最新窗口仍为 Freqtrade 扣费后净负"
    print(f"- 当前归因：15m 仍由 `signal_exit` 亏损簇主导；{five_minute_attribution}。")
    if research_matrix:
        print(
            f"- 30-day research-only 矩阵：variants={research_matrix['variant_count']}，"
            f"best={research_matrix['best_variant']}，PnL={research_matrix['best_net_pnl']}，"
            f"PF={research_matrix['best_profit_factor']}，near_positive={research_matrix['near_positive_count']}，"
            f"positive={research_matrix['positive_count']}，"
            f"eligible={research_matrix['eligible_variant_count']}，"
            f"thin_positive_seed={research_matrix['thin_positive_seed_count']}，"
            f"axis={research_matrix['research_axis']}，"
            f"fee/gross={research_matrix['best_fee_to_estimated_gross_ratio']}，"
            f"parameter_effective={research_matrix['parameter_effective']}，"
            f"exit_signal_variance={research_matrix['exit_signal_variance']}，"
            f"entry_parameter_effective={research_matrix['entry_parameter_effective']}，"
            f"entry_count_variance={research_matrix['entry_count_variance']}，"
            f"regime_filter_effective={research_matrix['regime_filter_effective']}，"
            f"fee_aware_target_met={research_matrix['fee_aware_target_met']}，"
            f"radar_stage={research_matrix['radar_stage']}，"
            f"radar_candidates={research_matrix['radar_candidate_count']}，"
            f"family={research_matrix['best_strategy_family']}，"
            f"cost_adjusted_net={research_matrix['best_cost_adjusted_net']}。"
        )
    else:
        print("- 30-day research-only 矩阵：awaiting canonical structured evidence。")
    print(
        "- 冻结父系时序诊断："
        f"classification={temporal_robustness.get('classification', 'AWAITING_EVIDENCE')}，"
        f"folds={temporal_robustness.get('completed_folds', 0)}/"
        f"{temporal_robustness.get('expected_folds', 4)}，"
        f"pass={temporal_robustness.get('pass_folds', 0)}，"
        f"trades={temporal_robustness.get('total_trades', 0)}，"
        f"aggregate_pf={temporal_robustness.get('aggregate_profit_factor')}；"
        "仅作历史稳定性诊断，不构成 OOS / verified / forward / live 证据。"
    )
    print("- 下一组证据由 observer 按缺口选择 entry-quality、regime/ADX/多周期协频或 fee-efficiency affected-slice；单窗薄净正只进入 near_positive 观察，不进入 verified/forward gate。")
    print("- near_positive：净值接近或高于 0、PF 接近 1、退出字段完整；verified_positive：Freqtrade fee 后净正且至少两个独立窗口通过；随后才进入 forward dry-run gate。")

    print()
    print("### BNB Historical Data Coverage")
    if data_coverage:
        print(
            f"- backfill_complete={data_coverage.get('backfill_complete')}；"
            f"coverage_gate={data_coverage.get('coverage_gate_passed')}；"
            f"fingerprint={data_coverage.get('coverage_fingerprint')}；"
            f"evidence={data_coverage.get('evidence_ref')}。"
        )
        for timeframe, item in (
            data_coverage.get("timeframes") or {}
        ).items():
            print(
                f"- {timeframe}: {item.get('requested_start')} → "
                f"{item.get('requested_end')}；coverage="
                f"{item.get('coverage_pct')}%；missing="
                f"{len(item.get('missing_dates') or [])}。"
            )
    else:
        print("- awaiting data_backfill_historical evidence。")

    print()
    print("### Compactor 数控")
    for target in compactor.get("targets", []):
        target_path = Path(target.get("path", ""))
        try:
            current_size = target_path.stat().st_size
        except OSError:
            current_size = None
        audited_size = target.get("size_bytes", 0)
        print(
            f"- `{target_path.name}`: current={current_size} bytes; "
            f"audited_snapshot={audited_size} bytes; "
            f"snapshot_stale={current_size != audited_size}; "
            f"state={target.get('status')}; "
            f"apply_allowed={target.get('apply_allowed')}; "
            f"audited_sha256={target.get('sha256')}."
        )
    print("- 当前状态: `check_only`; results/evidence apply 被 reader/rollback 审计门阻断；风险=medium；不做破坏性压缩。")
    print(
        f"- reader audit: blockers=`{reader_audit.get('blocking_reader_count', 'unknown')}`; "
        f"references=`{reader_audit.get('reference_count', 'unknown')}`; "
        f"decision=`{reader_audit.get('compactor_decision', 'unknown')}`。"
    )
    print(
        f"- rollback scope=`{rollback_audit.get('scope', 'unknown')}`; "
        f"status=`{rollback_audit.get('status', 'unknown')}`; "
        f"non-destructive drill=`{rollback_audit.get('non_destructive', False)}`。"
    )
    print(
        f"- lifecycle: current stale=`{lifecycle_audit.get('current_stale_active_count', 'unknown')}`; "
        f"truth-backed closure gap=`{lifecycle_audit.get('truth_backed_closure_gap_count', 'unknown')}`；"
        "历史 failure-pattern 聚合不等于当前僵尸数。"
    )

    print()
    print("### Active worker / BNB capability")
    print(
        f"- 当前 active worker=`local-01 / 一号机`; 历史 L02 capability network 仅作 COLD 审计；"
        f"历史有效利用率=`{capability_network.get('effective_utilization_score', 'unknown')}%`; "
        f"能力项=`{capability_network.get('ability_count', 'unknown')}`; "
        f"状态分布=`{json.dumps(capability_network.get('status_counts', {}), ensure_ascii=False)}`。"
    )
    print(
        f"- worker package={worker_manifest.get('worker_version', 'unknown')}；"
        f"patch={worker_manifest.get('codex_patch', 'unknown')}；"
        "工蜂只按 manifest/self-update 标准链升级。"
    )
    print("- Hyperopt 仍是 placeholder；walk-forward/OOS 受 verified_positive/forward_candidate 硬门阻断，不进入 HOT。")
    active_contracts = capability_contract.get("workers") or {}
    print(
        "- active worker contract: "
        + json.dumps(
            {node: active_contracts.get(node, {}) for node in active_worker_nodes(ROOT)},
            ensure_ascii=False,
        )
        + "；local-02 contract is audit-only."
    )
    print(
        "- 哈希口径：heartbeat/package_hash=发布 ZIP；source_hash=local_worker_client.py；"
        "本机 CLI 能力不等于 Hub 已接线 handler。"
    )

    print()
    print("### Cron 运行态数控")
    print("| Job | Recorded error time | Owner | HOT | Risk | Effective status |")
    print("|---|---|---|---|---|---|")
    for row in cron.get("jobs", []):
        print(
            f"| {row.get('name')} | {row.get('last_error_time') or '-'} | "
            f"{row.get('owner')} | {str(row.get('affects_hot_lane')).lower()} | "
            f"{row.get('risk_level')} | {row.get('status')} |"
        )
    print(
        f"- stderr high_risk=`{cron_stderr.get('high_risk', 'unknown')}`; "
        f"仍开放 cron job=`{cron.get('still_open_count', 'unknown')}`。"
    )

    print()
    print("### Level 全称状态")
    print("- L5 合约风险 / fee / slippage / liquidation 透明层：PARTIAL；funding/mark/OI 为公开真实源，orderbook 为公开快照估算，真实成交滑点与持仓强平距离仍不可得。")
    regime_effective = bool(
        research_matrix and research_matrix.get("regime_filter_effective")
    )
    print(
        "- L6 受影响切片 / 增量更新 / 去重控制层：PARTIAL；"
        "5m/15m 已同口径，regime/ADX/多周期协频"
        f"{'已有有效性证据' if regime_effective else '等待有效性证据'}。"
    )
    stderr_risk = cron_stderr.get("high_risk")
    stderr_state = (
        "stderr high_risk 已清零"
        if stderr_risk == 0
        else f"stderr high_risk={stderr_risk if stderr_risk is not None else 'unknown'}"
    )
    print(
        "- L7 自修复 / 自审计 / 自免疫层：PARTIAL；"
        f"数控日报与 cron 分类已器官化，{stderr_state}。"
    )
    print("- L8 forward dry-run gate readiness 层：BLOCKED，`forward_candidate=0`。")
    print("- L9 live_small readiness package 层：BLOCKED，`live_small=NOT_READY`。")
    autonomy = factory.get("level_gate", {}).get("factory_autonomy_maturity") or {}
    print(
        f"- 工程工厂自治成熟度：`{autonomy.get('grade', 'UNKNOWN')}` "
        f"({autonomy.get('completion', 0):.0%})；与交易 L8/L9 硬门分开计量。"
    )

    state = {
        "event": "daily_control_plane",
        "timestamp": NOW.isoformat(),
        "canonical_source": "five_dimension_metrics_v2.jsonl#bnb_factory_stage3",
        "canonical": canonical,
        "tasks_24h": {
            "completed": len(completed_ids),
            "auto_generated": len(generated),
            "manual_injected": len(manual),
            "duplicate_rate": duplicate_rate,
        },
        "evidence_24h": {
            "evidence_index": evidence_delta,
            "structured_backtest": structured_delta,
            "execution_quality": eq_delta,
        },
        "self_audit_24h": self_audit_delta,
        "failure_patterns_24h": failure_delta,
        "services": {"daemon": daemon, "gateway": gateway, "api": api},
        "disk_percent": disk_percent,
        "hard_gates": {
            "verified_positive": factory.get("verified_positive", 0),
            "forward_candidate": factory.get("forward_candidate", 0),
            "live_small": factory.get("live_small_readiness", "NOT_READY"),
        },
        "l02_capability_network": {
            "effective_utilization_score": capability_network.get(
                "effective_utilization_score"
            ),
            "status_counts": capability_network.get("status_counts"),
        },
        "bnb_research_matrix": research_matrix,
        "data_coverage_state": data_coverage,
        "temporal_robustness": temporal_robustness,
        "ledger_reader_audit": {
            "blocking_reader_count": reader_audit.get("blocking_reader_count"),
            "reference_count": reader_audit.get("reference_count"),
            "compactor_decision": reader_audit.get("compactor_decision"),
        },
        "rollback_integrity": {
            "scope": rollback_audit.get("scope"),
            "status": rollback_audit.get("status"),
            "non_destructive": rollback_audit.get("non_destructive"),
            "checks": rollback_audit.get("checks"),
            "historical_stage5": rollback_audit.get("historical_stage5"),
        },
        "task_lifecycle": {
            "current_stale_active_count": lifecycle_audit.get(
                "current_stale_active_count"
            ),
            "truth_backed_closure_gap_count": lifecycle_audit.get(
                "truth_backed_closure_gap_count"
            ),
        },
    }
    (REPORTS / "daily_control_plane_latest.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
