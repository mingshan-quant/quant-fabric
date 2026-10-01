#!/usr/bin/env python3
"""Generate the concise V6 daily control report from canonical state."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
BJT = ZoneInfo("Asia/Shanghai")


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def parse_ts(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def worker_row(node_state: dict[str, Any], node: str) -> dict[str, Any]:
    direct = node_state.get(node)
    if isinstance(direct, dict):
        return direct
    workers = node_state.get("workers")
    if isinstance(workers, dict) and isinstance(workers.get(node), dict):
        return workers[node]
    return {}


def worker_heartbeat(row: dict[str, Any], now: datetime) -> str:
    explicit = row.get("heartbeat_ok")
    if explicit is not None:
        return "OK" if explicit else "STALE"
    timestamp = parse_ts(row.get("timestamp") or row.get("last_seen"))
    if not timestamp:
        return "UNKNOWN"
    age_seconds = (now - timestamp).total_seconds()
    return "OK" if age_seconds <= 1800 else f"STALE({age_seconds / 60:.0f}m)"


def service_status(name: str) -> str:
    result = subprocess.run(
        ["systemctl", "is-active", name],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() or f"rc={result.returncode}"


def fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "UNKNOWN"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def generate(output: Path, drilldown: Path) -> None:
    root = read_json(ROOT / "00_root_seed" / "current_root_package.json")
    factory_path = LEDGERS / "bnb_factory_state.json"
    factory = read_json(factory_path)
    multi_asset_path = LEDGERS / "multi_asset_factory_state_v7.json"
    multi_asset = read_json(multi_asset_path) or factory.get("multi_asset_v7") or {}
    node_path = LEDGERS / "latest_node_state.json"
    node_state = read_json(node_path)
    shadow_path = LEDGERS / "v6_evolution_shadow_state.json"
    shadow = read_json(shadow_path)
    model_path = REPORTS / "model_actual_usage_reconcile_latest.json"
    model = read_json(model_path)
    freqtrade_version_path = REPORTS / "freqtrade_version_view_20260703.json"
    freqtrade_version_view = read_json(freqtrade_version_path)
    freqtrade_workers = freqtrade_version_view.get("workers") or {}

    now = datetime.now(timezone.utc)
    local_now = now.astimezone(BJT)
    level = factory.get("level_gate") or {}
    next_trading_gate = level.get("next_gate") or {}
    autonomy = level.get("factory_autonomy_maturity") or {}
    scheduler = factory.get("scheduler") or {}
    temporal = factory.get("temporal_robustness") or {}
    radar = scheduler.get("strategy_family_radar") or {}
    cluster = scheduler.get("temporal_failure_cluster") or {}
    evolution = shadow.get("decision_to_evolution_loop") or {}
    candidate_state = factory.get("strategy_family_candidates") or {}
    frontend_state = factory.get("strategy_research_frontend") or {}
    governor_state = factory.get("strategy_hypothesis_governor") or {}
    failure_memory = factory.get("strategy_failure_memory") or {}
    trial_state = factory.get("research_trial_ledger") or {}
    active_candidate = candidate_state.get("active_candidate") or {}
    governor_candidates = [
        row for row in candidate_state.get("candidates") or []
        if row.get("generated_by") == "strategy_family_proposer_v1"
    ]
    governor_candidates.sort(
        key=lambda row: str((row.get("artifact_lifecycle") or {}).get("validated_at") or ""),
        reverse=True,
    )
    display_candidate = active_candidate or (governor_candidates[0] if governor_candidates else {})
    candidate_stage = (
        display_candidate.get("stage")
        or display_candidate.get("candidate_stage")
        or "NONE"
    )
    candidate_evaluations = display_candidate.get("evaluations") or {}
    candidate_evaluation = (
        candidate_evaluations.get("oos_validation")
        or candidate_evaluations.get("discovery")
        or {}
    )
    candidate_metrics = candidate_evaluation.get("metrics") or {}
    candidate_min_trades = (
        ((display_candidate.get("gates") or {}).get("discovery") or {}).get("minimum_trades")
    )
    scores = (factory.get("five_dimension") or {}).get("scores_0_10") or {}
    root_version = root.get("current_root_package_version") or root.get("version") or "UNKNOWN"
    report_generation = "V7" if str(root_version).upper().startswith("V7") else "V6"
    multi_asset_active = multi_asset.get("mode") == "ACTIVE"
    displayed_hot = multi_asset.get("hot_asset") if multi_asset_active else factory.get("asset")

    verified = factory.get("verified_positive", 0)
    forward = factory.get("forward_candidate", 0)
    live = factory.get("live_small_readiness", "NOT_READY")
    parent_state = (scheduler.get("next_experiment") or {}).get("state") or "UNKNOWN"
    next_direction = scheduler.get("next_direction") or "WAIT_WITH_REASON"
    if next_direction.startswith("The bounded ADX selector also failed"):
        next_direction_display = "bounded ADX selector 已证伪；冷归档当前父系，等待真正的新策略族假说。"
    else:
        next_direction_display = next_direction
    candidate_thin_positive = bool(
        candidate_metrics
        and float(candidate_metrics.get("net_after_fee") or 0) > 0
        and float(candidate_metrics.get("profit_factor") or 0) > 1.0
        and int(candidate_metrics.get("total_trades") or 0) < int(candidate_min_trades or 20)
    )
    if candidate_stage == "COLD_ARCHIVE_DISCOVERY_REJECT" and candidate_thin_positive:
        next_direction_display = (
            f"新策略族样本内为正，但仅 {candidate_metrics.get('total_trades', 'UNKNOWN')} 笔"
            f" < {candidate_min_trades or 'required'} 笔样本门；已冷归档，不进入 OOS。"
        )
    elif candidate_stage == "COLD_ARCHIVE_DISCOVERY_REJECT":
        next_direction_display = "新策略族未通过 fee 后 discovery gate；已经济证伪并进入 COLD，不复活同语义父系。"
    if governor_state.get("reason") == "DAILY_INFORMATION_BUDGET_EXHAUSTED":
        budget_day = governor_state.get("budget_day") or "LEGACY_STATE_PENDING_REFRESH"
        budget_timezone = governor_state.get("budget_timezone") or "Asia/Shanghai"
        next_direction_display += (
            f" 工厂日 {budget_day} 正交假说预算已用尽，"
            f"等待下一 {budget_timezone} 工厂日而非继续烧算力。"
        )
    factory_ts = parse_ts(factory.get("timestamp"))
    latency_min = round((now - factory_ts).total_seconds() / 60, 1) if factory_ts else None

    if verified:
        verdict = "已出现 verified_positive；仍需按独立证据门复验，不能自动进入 forward。"
    elif candidate_stage == "COLD_ARCHIVE_DISCOVERY_REJECT" and candidate_thin_positive:
        verdict = "新策略族只形成薄样本正值；样本门未过，已拒绝晋级并保持硬门关闭。"
    elif candidate_stage == "COLD_ARCHIVE_DISCOVERY_REJECT":
        verdict = "新策略族 discovery 已经济证伪；失败已入记忆，硬门保持关闭。"
    elif candidate_state.get("status") == "CANDIDATE_READY":
        verdict = "旧父系已证伪；一枚可加载新策略族 artifact 已过工程门，进入 research-only 固定窗口证伪。"
    elif parent_state == "PARENT_COLD_ARCHIVE_READY":
        verdict = "当前父系与 bounded selector 已证伪；保持硬门关闭，等待真正的新策略族假说。"
    else:
        verdict = "证据链运行中；尚无可晋级的 fee 后独立正 edge。"

    lines = [
        f"# 分布式量化协作组 {report_generation} 主日报 — {local_now:%Y-%m-%d}",
        "",
        f"**生成时间**: {local_now.isoformat()}",
        f"**一句话厂长裁决**: {verdict}",
        "",
        "## 核心控制面",
        "",
        "| 项目 | 当前值 |",
        "|---|---|",
        f"| Root | {root_version} |",
        f"| 交易证据等级 | {level.get('current_level') or 'UNKNOWN'} |",
        f"| 交易下一门 | {next_trading_gate.get('level') or 'UNKNOWN'} / {next_trading_gate.get('state') or 'UNKNOWN'} |",
        f"| 工程自治等级 | {autonomy.get('grade') or 'UNKNOWN'} ({fmt(autonomy.get('completion'))}) |",
        f"| HOT lease | {displayed_hot or 'BNB/USDT:USDT'} / Binance USDT-M Futures |",
        f"| 多资产机会器官 | {multi_asset.get('mode') or 'NOT_PRESENT'} / candidates={multi_asset.get('candidate_count', 0)} |",
        f"| verified_positive | {verified} |",
        f"| forward_candidate | {forward} |",
        f"| live_small | {live} |",
        f"| 父系状态 | {parent_state} |",
        f"| evidence-to-factory latency | {fmt(latency_min, 1)} min |",
        f"| 新策略族候选 | {display_candidate.get('candidate_id') or 'NONE'} / {candidate_stage} |",
        f"| 研究前端 | {frontend_state.get('status') or 'UNKNOWN'} / next={frontend_state.get('next_recipe_id') or 'NONE'} |",
        f"| Hypothesis Governor | {governor_state.get('status') or 'UNKNOWN'} / reason={governor_state.get('reason') or 'NONE'} |",
        f"| 全局试验账本 | trials={trial_state.get('source_record_count', 0)} / unique={trial_state.get('unique_experiment_count', 0)} / cutoff={trial_state.get('max_observed_window_end') or 'UNKNOWN'} |",
        "",
        "## 三机状态",
        "",
        "| 节点 | heartbeat | control version | Freqtrade | current_task |",
        "|---|---|---|---|---|",
    ]
    for node, role in (
        ("cloud-hub-01", "阿里云中枢 cloud-hub-01 / Hermes"),
        ("local-01", "local-01 / 一号机"),
        ("local-02", "local-02 / 二号机"),
    ):
        if node == "cloud-hub-01":
            heartbeat = (
                f"api={service_status('cloud-hub-api.service')},"
                f"daemon={service_status('quant-fabric-self-operating-daemon.service')},"
                f"gateway={service_status('hermes-gateway-cloud-hub.service')}"
            )
            version = root.get("current_root_package_version") or "UNKNOWN"
            freqtrade_version = (
                (freqtrade_workers.get("cloud-hub-01_local") or {}).get("freqtrade")
                or "UNKNOWN"
            )
            current_task = "-"
        else:
            row = worker_row(node_state, node)
            heartbeat = worker_heartbeat(row, now)
            version = row.get("worker_version") or row.get("version") or "UNKNOWN"
            freqtrade_version = (
                (freqtrade_workers.get(node) or {}).get("freqtrade") or "UNKNOWN"
            )
            current_task = row.get("current_task") or "-"
        lines.append(
            f"| {role} | {heartbeat} | {version} | {freqtrade_version} | {current_task} |"
        )

    if multi_asset:
        lines.extend([
            "",
            "## 资产角色与低成本证据缺口",
            "",
            "| 资产 | 角色 | score | identity | coverage | compute budget |",
            "|---|---|---:|---|---|---|",
        ])
        for asset, role in sorted((multi_asset.get("asset_roles") or {}).items()):
            identity = role.get("identity") or {}
            coverage = role.get("data_coverage") or {}
            lines.append(
                f"| {asset} | {role.get('role') or 'UNKNOWN'} | {fmt(role.get('role_score'))} | "
                f"{'PASS' if identity.get('identity_ok') else 'BLOCKED'} | "
                f"{coverage.get('status') or 'MISSING'} | {role.get('compute_budget') or 'UNKNOWN'} |"
            )

    lines.extend(
        [
            "",
            "## 赚钱证据主表",
            "",
            "| 证据 | trades | net PnL | PF | stress net | 判定 |",
            "|---|---:|---:|---:|---:|---|",
            (
                f"| temporal aggregate | {fmt(temporal.get('total_trades'), 0)} | "
                f"{fmt(temporal.get('aggregate_net_pnl'))} | "
                f"{fmt(temporal.get('aggregate_profit_factor'))} | "
                f"{fmt(temporal.get('aggregate_net_after_fee_slippage_stress'))} | "
                f"{temporal.get('classification') or 'UNKNOWN'} |"
            ),
        ]
    )
    for row in (radar.get("rows") or [])[-5:]:
        lines.append(
            f"| {row.get('parameter_set_id') or 'candidate'} | {fmt(row.get('total_trades'), 0)} | "
            f"{fmt(row.get('net_pnl'))} | {fmt(row.get('profit_factor'))} | "
            f"{fmt(row.get('cost_adjusted_net'))} | "
            f"{'ELIGIBLE' if row.get('eligible') else 'REJECT/INSUFFICIENT'} |"
        )
    if candidate_metrics:
        lines.append(
            f"| strategy-family discovery | {fmt(candidate_metrics.get('total_trades'), 0)} | "
            f"{fmt(candidate_metrics.get('net_after_fee'))} | "
            f"{fmt(candidate_metrics.get('profit_factor'))} | "
            f"{fmt(candidate_metrics.get('slippage_stress_net'))} | "
            f"{'PASS' if candidate_evaluation.get('passed') else 'REJECT/INSUFFICIENT'} |"
        )

    lines.extend(
        [
            "",
            f"## {report_generation} 进化链",
            "",
            f"- failure_cluster: `{cluster.get('state') or 'UNKNOWN'}`",
            f"- loss clusters: `{json.dumps(cluster.get('loss_cluster_counts') or {}, ensure_ascii=False)}`",
            f"- selector / affected-slice: `{(scheduler.get('next_experiment') or {}).get('type') or 'NONE'}`",
            f"- decision-to-evolution: `{evolution.get('status') or 'UNKNOWN'}`",
            f"- next_action: `{evolution.get('next_action') or 'WAIT_WITH_REASON'}`",
            f"- strategy artifact: `{display_candidate.get('candidate_id') or 'NONE'}`; stage=`{candidate_stage}`; novelty=`{display_candidate.get('declared_novelty') or 'NONE'}`",
            f"- strategy research frontend: `{frontend_state.get('status') or 'UNKNOWN'}`; active=`{frontend_state.get('active_candidate_id') or 'NONE'}`; next_recipe=`{frontend_state.get('next_recipe_id') or 'NONE'}`",
            f"- hypothesis governor: `{governor_state.get('status') or 'UNKNOWN'}`; reason=`{governor_state.get('reason') or 'NONE'}`; hypothesis=`{governor_state.get('selected_hypothesis_id') or 'NONE'}`",
            f"- failure memory: `{str(failure_memory.get('memory_fingerprint') or '')[:16] or 'NONE'}`; economic_rejects={failure_memory.get('economic_reject_count', 0)}; thin_positive_inconclusive={failure_memory.get('inconclusive_thin_positive_count', 0)}",
            f"- trial governance: observed windows=`historical_diagnostic`; sealed OOS=`{(display_candidate.get('oos_seal') or {}).get('state') or 'NONE'}`; knowledge_cutoff=`{display_candidate.get('knowledge_cutoff') or trial_state.get('max_observed_window_end') or 'UNKNOWN'}`",
            f"- artifact evaluation: `{json.dumps(candidate_evaluation, ensure_ascii=False, sort_keys=True)}`",
            "- artifact gate: fixed discovery -> disjoint OOS -> lookahead/recursive -> walk-forward review; no stage can auto-open forward/live.",
            f"- 当前唯一根: {next_direction_display}",
            "",
            "## Worker Value 与模型价值",
            "",
            f"- L01/L02 value policy: `{(shadow.get('worker_value_saturator') or {}).get('policy') or 'UNKNOWN'}`",
            f"- 模型真实会话(近{model.get('window_days', 'N/A')}天): {model.get('trace_sessions_in_window', 'UNKNOWN')}",
            f"- 估算成本(CNY, 官方快照): {fmt(model.get('estimated_cost_cny'))}",
            f"- Pro / Flash sessions: {model.get('pro_sessions', 'UNKNOWN')} / {model.get('flash_sessions', 'UNKNOWN')}",
            f"- value attribution pending: {model.get('value_attribution_pending', 'UNKNOWN')}",
            "- 模型时段口径: 官方当前无谷峰价格窗口；夜间仅作 Hub 负载错峰。",
            "",
            "## 五维",
            "",
            f"`{json.dumps(scores, ensure_ascii=False, sort_keys=True)}`",
            "",
            "## 归口",
            "",
            "- Hub: 保持证据吸收、硬门、COLD 隔离与 WAIT_WITH_REASON。",
            "- L01: 仅在出现可快速否决的一致性/轻量证据任务时承接。",
            "- L02: 仅在新策略族假说具备可证伪 affected-slice 时承接中重验证。",
            "- OpenAI Codex: 仅在出现可复现 handler/schema/runtime 工程根时接入。",
            "- 明山: 当前无 forward/live_small/实盘拍板项。",
            "",
            "## 下一处自然生长点",
            "",
            f"{next_direction_display}",
            "",
            "## Drilldown 与事实源",
            "",
            f"- 详细日报: `{drilldown}`",
            f"- factory_state: `{factory_path}`",
            f"- node_state: `{node_path}`",
            f"- Freqtrade version view: `{freqtrade_version_path}`",
            f"- V6 evolution shadow: `{shadow_path}`",
            f"- V7 multi-asset state: `{multi_asset_path}`",
            f"- model actual usage: `{model_path}`",
            "- 本报告只展示 canonical state，不成为新事实源。",
            "",
        ]
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(f".{output.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, output)


def main() -> int:
    parser = argparse.ArgumentParser()
    date = datetime.now(BJT).strftime("%Y%m%d")
    parser.add_argument("--output", default=str(REPORTS / f"daily_report_{date}.md"))
    parser.add_argument("--drilldown", default=str(REPORTS / f"daily_report_{date}_drilldown.md"))
    args = parser.parse_args()
    generate(Path(args.output), Path(args.drilldown))
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
