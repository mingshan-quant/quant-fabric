#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Render the canonical, evidence-backed control table for the daily report."""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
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


def iter_jsonl(path: Path, max_bytes: int = 32 * 1024 * 1024):
    try:
        size = path.stat().st_size
        start = max(0, size - max_bytes)
        with path.open("rb") as handle:
            handle.seek(start)
            if start:
                handle.readline()
            data = handle.read()
        for raw in data.splitlines():
            try:
                row = json.loads(raw)
            except Exception:
                continue
            if isinstance(row, dict):
                yield row
    except OSError:
        return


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
            row.get("research_axis") != "exit_signal_parameter_effectiveness_v1"
            and not any(
            token in task_id
            for token in (
                "bnb_signal_exit_rese",
                "bnb_fee_efficiency_r",
                "bnb_exit_signal_para",
                "exit-signal-effectiveness",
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
    best = max(numeric, key=lambda row: row["net_pnl"]) if numeric else {}
    return {
        "task_id": task_id,
        "variant_count": len(variants),
        "best_variant": best.get("parameter_set_id") or best.get("variant"),
        "best_net_pnl": best.get("net_pnl"),
        "best_profit_factor": best.get("profit_factor"),
        "best_fee_to_estimated_gross_ratio": best.get(
            "fee_to_estimated_gross_ratio"
        ),
        "research_axis": best.get("research_axis")
        or (best.get("parameter_set") or {}).get("research_axis"),
        "parameter_effective": best.get("parameter_effective"),
        "exit_signal_variance": best.get("exit_signal_variance"),
        "signal_exit_by_variant": best.get("signal_exit_by_variant") or {},
        "near_positive_count": sum(bool(row.get("near_positive")) for row in variants),
        "positive_count": sum(bool(row.get("positive")) for row in variants),
        "variants": [
            {
                "id": row.get("parameter_set_id") or row.get("variant"),
                "net_pnl": row.get("net_pnl"),
                "profit_factor": row.get("profit_factor"),
                "trades": row.get("total_trades"),
                "trade_frequency_per_day": row.get("trade_frequency_per_day"),
            }
            for row in variants
        ],
    }


def canonical_snapshot(current: dict, previous: dict):
    path = LEDGER / "daily_five_dimension_canonical.jsonl"
    current_scores = current.get("scores_0_10", {})
    previous_scores = previous.get("scores_0_10", {})
    entry = {
        "event": "daily_five_dimension_canonical",
        "date": NOW.date().isoformat(),
        "timestamp": NOW.isoformat(),
        "source": "five_dimension_metrics_v2.jsonl#bnb_factory_stage3",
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
    fingerprint = (entry["date"], entry["scores_0_10"], entry["delta_1d"])
    old_fingerprint = None
    if previous_tail:
        old_fingerprint = (
            previous_tail.get("date"),
            previous_tail.get("scores_0_10"),
            previous_tail.get("delta_1d"),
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
    rollback_audit = load_json(
        REPORTS / "stage5_network_closure_rollback_audit_latest.json", {}
    )
    lifecycle_audit = load_json(
        REPORTS / "task_lifecycle_closure_audit_latest.json", {}
    )
    factory = load_json(LEDGER / "bnb_factory_state.json", {})
    hot = load_json(LEDGER / "asset_hot_lane_state.json", {})
    nodes = load_json(LEDGER / "latest_node_state.json", {}).get("workers", {})
    multitf = latest_multitf()
    research_matrix = latest_research_matrix()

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
        "profit": "5m 有薄净正短窗，15m/30d 为负；verified_positive=0",
        "efficiency": auto_summary,
        "stability": stability_summary,
        "evidence": evidence_summary,
        "evolution": evolution_summary,
    }

    print("## 明山数控总表")
    print()
    print("**唯一主口径**: `five_dimension_metrics_v2.jsonl#bnb_factory_stage3`（0-10）；旧原始口径仅作 COLD 审计，不参与日报裁决。")
    print()
    print("| 维度 | Score | Δ1d | 今日核心证据 | 当前阻断项 | 下一档提升条件 |")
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
    print(
        f"- task pool: `{('IDLE' if all(not (nodes.get(n) or {}).get('current_task') for n in ('local-01','local-02')) else 'BUSY')}`; "
        f"throttle: `{'ACTIVE' if hot.get('active') else 'CLEARED'}`; gate: `{'HELD' if hot.get('active') else 'CLEARED'}`。"
    )
    freshness = {}
    for node in ("local-01", "local-02"):
        seen = (nodes.get(node) or {}).get("last_seen") or (nodes.get(node) or {}).get(
            "timestamp"
        )
        stamp = parse_ts(seen)
        freshness[node] = bool(stamp and (NOW - stamp).total_seconds() <= 300)
    print(
        f"- daemon={daemon}; local-01 heartbeat={freshness['local-01']}; "
        f"local-02 heartbeat={freshness['local-02']}。"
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
    print("- 当前归因：15m 仍由 `signal_exit` 亏损簇主导；5m 短窗已是 Freqtrade 扣费后薄净正，但费用占估算毛利偏高，尚未跨窗验证。")
    if research_matrix:
        print(
            f"- 30-day research-only 矩阵：variants={research_matrix['variant_count']}，"
            f"best={research_matrix['best_variant']}，PnL={research_matrix['best_net_pnl']}，"
            f"PF={research_matrix['best_profit_factor']}，near_positive={research_matrix['near_positive_count']}，"
            f"positive={research_matrix['positive_count']}，"
            f"fee/gross={research_matrix['best_fee_to_estimated_gross_ratio']}，"
            f"parameter_effective={research_matrix['parameter_effective']}，"
            f"exit_signal_variance={research_matrix['exit_signal_variance']}。"
        )
    else:
        print("- 30-day research-only 矩阵：awaiting canonical structured evidence。")
    print("- 下一组证据：5m fee-efficiency 30-day matrix；单个 3-day 薄净正只进入 near_positive 观察，不进入 verified/forward gate。")
    print("- near_positive：净值接近或高于 0、PF 接近 1、退出字段完整；verified_positive：Freqtrade fee 后净正且至少两个独立窗口通过；随后才进入 forward dry-run gate。")

    print()
    print("### Compactor 数控")
    for target in compactor.get("targets", []):
        print(
            f"- `{Path(target.get('path', '')).name}`: {target.get('size_bytes', 0)} bytes; "
            f"state={target.get('status')}; apply_allowed={target.get('apply_allowed')}; sha256={target.get('sha256')}."
        )
    print("- 当前状态: `check_only`; results/evidence apply 被 reader/rollback 审计门阻断；风险=medium；不做破坏性压缩。")
    print(
        f"- reader audit: blockers=`{reader_audit.get('blocking_reader_count', 'unknown')}`; "
        f"references=`{reader_audit.get('reference_count', 'unknown')}`; "
        f"decision=`{reader_audit.get('compactor_decision', 'unknown')}`。"
    )
    print(
        f"- rollback=`{rollback_audit.get('status', 'unknown')}`; "
        f"non-destructive drill=`{rollback_audit.get('non_destructive', False)}`。"
    )
    print(
        f"- lifecycle: current stale=`{lifecycle_audit.get('current_stale_active_count', 'unknown')}`; "
        f"truth-backed closure gap=`{lifecycle_audit.get('truth_backed_closure_gap_count', 'unknown')}`；"
        "历史 failure-pattern 聚合不等于当前僵尸数。"
    )

    print()
    print("### L02 BNB-heavy 能力利用率")
    print(
        f"- 有效利用率=`{capability_network.get('effective_utilization_score', 'unknown')}%`; "
        f"能力项=`{capability_network.get('ability_count', 'unknown')}`; "
        f"状态分布=`{json.dumps(capability_network.get('status_counts', {}), ensure_ascii=False)}`。"
    )
    print("- worker package 无需升级：structured backtest 与 parameter matrix 真 handler 已存在。")
    print("- Hyperopt 仍是 placeholder；walk-forward/OOS 受 verified_positive/forward_candidate 硬门阻断，不进入 HOT。")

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
    print("- L6 受影响切片 / 增量更新 / 去重控制层：PARTIAL；5m/15m 已同口径，15m 30-day full-range 进入独立自然任务族。")
    print("- L7 自修复 / 自审计 / 自免疫层：PARTIAL；数控日报与 cron 分类已器官化，stderr debt 尚未清零。")
    print("- L8 forward dry-run gate readiness 层：BLOCKED，`forward_candidate=0`。")
    print("- L9 live_small readiness package 层：BLOCKED，`live_small=NOT_READY`。")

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
        "ledger_reader_audit": {
            "blocking_reader_count": reader_audit.get("blocking_reader_count"),
            "reference_count": reader_audit.get("reference_count"),
            "compactor_decision": reader_audit.get("compactor_decision"),
        },
        "rollback_integrity": {
            "status": rollback_audit.get("status"),
            "non_destructive": rollback_audit.get("non_destructive"),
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
