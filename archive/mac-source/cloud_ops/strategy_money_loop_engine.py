#!/usr/bin/env python3
"""Strategy-money-loop calibration and ledger reconciler.

This script is a hub-side organ.  It does not trade.  It reads task/result/
evidence ledgers, extracts structured backtest decisions, updates strategy and
experiment ledgers, refreshes dashboard fields, and can create high-priority
validation tasks for upgraded workers.
"""

import argparse
import fcntl
import json
import os
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
TASKS = LEDGERS / "tasks.jsonl"
RESULTS = LEDGERS / "results.jsonl"
EVIDENCE_INDEX = LEDGERS / "evidence_index.jsonl"
TASK_GENERATION = LEDGERS / "task_generation.jsonl"
STRATEGY_POOL = LEDGERS / "strategy_pool.jsonl"
EXPERIMENT_POOL = LEDGERS / "experiment_pool.jsonl"
STRUCTURED_BT = LEDGERS / "structured_backtest_results.jsonl"
CAPITAL_POOL = LEDGERS / "capital_pool.jsonl"
FIVE_METRICS = LEDGERS / "five_dimension_metrics.jsonl"
DASHBOARD = REPORTS / "dashboard_public_snapshot.json"
REPORT = REPORTS / "cloud-hub-01_strategy_money_loop_engine_001.md"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_jsonl(path):
    rows = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
            if isinstance(row, str):
                row = json.loads(row)
            if isinstance(row, dict):
                rows.append(row)
        except Exception:
            pass
    return rows


def append_jsonl(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        fcntl.flock(lock, fcntl.LOCK_UN)


def latest_by_id(rows, key="task_id"):
    out = {}
    for row in rows:
        val = row.get(key)
        if val:
            out[val] = row
    return out


def task_counts():
    latest = latest_by_id(read_jsonl(TASKS))
    return latest, Counter(row.get("status", "unknown") for row in latest.values())


def extract_structured_results():
    seen = {row.get("task_id") + "|" + str(row.get("parameter_set_id", "")) for row in read_jsonl(STRUCTURED_BT) if row.get("task_id")}
    created = []
    for row in read_jsonl(RESULTS):
        details = row.get("details") or {}
        task_id = row.get("task_id") or details.get("task_id")
        if not task_id:
            continue
        items = []
        if details.get("structured_backtest_result"):
            items.append({
                "structured_backtest_result": details.get("structured_backtest_result"),
                "promotion_decision": details.get("promotion_decision") or {},
                "parameter_set_id": (details.get("parameter_set") or {}).get("parameter_set_id", ""),
                "strategy": details.get("structured_backtest_result", {}).get("strategy", ""),
                "pair": details.get("structured_backtest_result", {}).get("pair", ""),
                "timeframe": details.get("structured_backtest_result", {}).get("timeframe", ""),
            })
        for item in details.get("matrix_results", []) or []:
            items.append(item)
        for item in items:
            structured = item.get("structured_backtest_result") or {}
            if not structured:
                continue
            parameter_set_id = item.get("parameter_set_id", "")
            key = task_id + "|" + str(parameter_set_id)
            if key in seen:
                continue
            decision = item.get("promotion_decision") or {}
            rec = {
                "event": "structured_backtest_result",
                "timestamp": now_iso(),
                "task_id": task_id,
                "node_id": row.get("node_id"),
                "experiment_id": details.get("experiment_id") or item.get("experiment_id") or task_id,
                "parameter_set_id": parameter_set_id,
                "pair": structured.get("pair") or item.get("pair"),
                "strategy": structured.get("strategy") or item.get("strategy"),
                "timeframe": structured.get("timeframe") or item.get("timeframe"),
                "timerange": structured.get("timerange"),
                "metrics": structured,
                "promotion_decision": decision,
                "source_result_status": row.get("status"),
                "result_path": details.get("backtest_result_file") or structured.get("result_file"),
            }
            append_jsonl(STRUCTURED_BT, rec)
            created.append(rec)
            append_jsonl(EXPERIMENT_POOL, {
                "event": "experiment_decision",
                "timestamp": now_iso(),
                "experiment_id": rec["experiment_id"],
                "task_id": task_id,
                "pair": rec["pair"],
                "strategy": rec["strategy"],
                "timeframe": rec["timeframe"],
                "parameter_set_id": parameter_set_id,
                "result_status": row.get("status"),
                "promotion_decision": decision,
                "structured_backtest_result": structured,
                "next_action": decision.get("next_experiment", ""),
                "execution_node": row.get("node_id"),
                "orchestration_node": "cloud-hub-01",
            })
            strategy_status = "candidate"
            if decision.get("promote_candidate"):
                strategy_status = "promote_candidate"
            elif decision.get("demote_candidate"):
                strategy_status = "demote_candidate"
            elif decision.get("eliminate_candidate"):
                strategy_status = "eliminate_candidate"
            elif decision.get("needs_more_sample"):
                strategy_status = "needs_more_sample"
            append_jsonl(STRATEGY_POOL, {
                "event": "strategy_decision",
                "timestamp": now_iso(),
                "strategy_name": rec["strategy"],
                "pair": rec["pair"],
                "timeframe": rec["timeframe"],
                "status": strategy_status,
                "metrics": structured,
                "promotion_decision": decision,
                "dry_run_candidate": bool(decision.get("dry_run_candidate")),
                "live_small_candidate": bool(decision.get("live_small_candidate")),
                "cost_failure_reason": decision.get("cost_failure_reason", ""),
                "no_signal_evidence": bool(decision.get("no_signal_evidence")),
                "next_strategy_action": decision.get("next_experiment", ""),
                "execution_node": row.get("node_id"),
                "orchestration_node": "cloud-hub-01",
            })
            seen.add(key)
    return created


def make_signature(task_family, task_source, pair, timeframe, strategy, parameter_set, timerange, worker, priority, scope):
    fields = {
        "task_family": task_family,
        "task_source": task_source,
        "pair": pair,
        "timeframe": timeframe,
        "strategy": strategy,
        "parameter_set": parameter_set,
        "timerange": timerange,
        "worker_target": worker,
        "priority": priority,
        "authorization_scope_id": scope,
    }
    import hashlib
    return "qf:" + hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20], fields


def create_task(task_id, target_node, task_type, params, layer, source_dimension, trigger, priority=10):
    latest, _ = task_counts()
    if task_id in latest:
        return False
    capability_map = {
        "freqtrade_structured_backtest": "freqtrade_structured_backtest",
        "structured_backtest": "freqtrade_structured_backtest",
        "freqtrade_parameter_matrix": "freqtrade_parameter_matrix",
        "parameter_matrix": "freqtrade_parameter_matrix",
        "freqai_capability_check": "freqai_capability_check",
        "freqai_capability": "freqai_capability_check",
    }
    params = dict(params)
    if task_type in capability_map:
        params.setdefault("required_capabilities", [capability_map[task_type]])
        params.setdefault("enforce_capabilities", True)
    pair = params.get("pair", "")
    timeframe = params.get("timeframe", "")
    strategy = params.get("strategy", "QuantFabricSampleStrategy")
    pset = params.get("parameter_set_id") or params.get("parameter_set") or ""
    timerange = params.get("timerange", "")
    sig, fields = make_signature(task_type, params.get("task_source", "experiment"), pair, timeframe, strategy, pset, timerange, target_node, priority, params.get("authorization_scope_id", "scope-v2-mvp-default-draft-001"))
    params.update({
        "task_source": params.get("task_source", "experiment"),
        "governance_signature": sig,
        "governance_signature_fields": fields,
        "priority": priority,
    })
    rec = {
        "event": "task_created",
        "timestamp": now_iso(),
        "created_at": now_iso(),
        "task_id": task_id,
        "target_node": target_node,
        "task_type": task_type,
        "mode": params.get("mode", "medium"),
        "status": "pending",
        "dispatch_policy": "strategy_money_loop_priority",
        "params": params,
        "task_layer": layer,
        "source_dimension": source_dimension,
        "source_metric": params.get("source_metric", "strategy_money_loop"),
        "trigger_reason": trigger,
        "expected_evidence": params.get("expected_evidence", ["structured_backtest_result", "promotion_decision"]),
        "expected_score_delta": params.get("expected_score_delta", {"profit": 0.1, "evolution": 0.1}),
        "priority": priority,
        "live_forbidden": True,
    }
    append_jsonl(TASKS, rec)
    append_jsonl(TASK_GENERATION, {
        "event": "task_generation_task_created",
        "timestamp": now_iso(),
        "cycle_id": "strategy_money_loop_engine_001",
        "generation_id": "strategy-money-loop-validation-001",
        "task_layer": layer,
        "source_dimension": source_dimension,
        "source_metric": rec["source_metric"],
        "trigger_reason": trigger,
        "target_node": target_node,
        "task_type": task_type,
        "created_task_id": task_id,
        "governance_signature": sig,
        "governance_signature_fields": fields,
        "generated_by": "strategy_money_loop_engine",
    })
    return True


def create_validation_tasks():
    tasks = []
    specs = [
        ("validate-l02-btc-5m-structured-001", "local-02", "freqtrade_structured_backtest", {"pair": "BTC/USDT", "timeframe": "5m", "timerange": "20260401-20260501", "strategy": "QuantFabricSampleStrategy", "fee": 0.001, "task_source": "experiment"}, "growth_task", "profit", "P0 structured BTC 5m validation"),
        ("validate-l02-eth-15m-structured-001", "local-02", "freqtrade_structured_backtest", {"pair": "ETH/USDT", "timeframe": "15m", "timerange": "20260401-20260501", "strategy": "QuantFabricSampleStrategy", "fee": 0.001, "task_source": "experiment"}, "growth_task", "profit", "P0 structured ETH 15m validation"),
        ("validate-l02-bnb-5m-structured-001", "local-02", "freqtrade_structured_backtest", {"pair": "BNB/USDT", "timeframe": "5m", "timerange": "20260401-20260501", "strategy": "QuantFabricSampleStrategy", "fee": 0.001, "task_source": "experiment"}, "growth_task", "profit", "P0 structured BNB 5m validation"),
        ("validate-l02-sol-15m-structured-001", "local-02", "freqtrade_structured_backtest", {"pair": "SOL/USDT", "timeframe": "15m", "timerange": "20260401-20260501", "strategy": "QuantFabricSampleStrategy", "fee": 0.001, "task_source": "experiment"}, "growth_task", "profit", "P0 structured SOL 15m validation"),
        ("validate-l02-parameter-matrix-001", "local-02", "freqtrade_parameter_matrix", {"pair": "BTC/USDT", "timeframe": "5m", "timerange": "20260401-20260501", "experiment_id": "matrix-btc-5m-v1", "task_source": "experiment"}, "growth_task", "evolution", "P1 small parameter matrix validation"),
        ("validate-l02-freqai-capability-001", "local-02", "freqai_capability_check", {"task_source": "freqai", "mode": "light"}, "growth_task", "evolution", "P1 real FreqAI capability check"),
        ("validate-l01-strategy-pool-audit-001", "local-01", "freqtrade_list_strategies", {"purpose": "strategy_pool_audit", "task_source": "manual"}, "evidence_task", "evidence", "local-01 strategy pool audit proxy"),
        ("validate-l01-dryrun-feedback-audit-001", "local-01", "freqtrade_dry_run_lifecycle", {"action": "status", "pair": "BTC/USDT", "timeframe": "5m", "strategy": "QuantFabricSampleStrategy", "exchange": "binanceus", "task_source": "manual"}, "money_task", "profit", "local-01 dry-run feedback audit"),
        ("validate-l01-evidence-quality-audit-001", "local-01", "freqtrade_basic_doctor", {"purpose": "evidence_quality_audit", "task_source": "manual"}, "evidence_task", "evidence", "local-01 evidence quality audit proxy"),
    ]
    for spec in specs:
        if create_task(*spec):
            tasks.append(spec[0])
    return tasks


def update_dashboard_and_continuity(created, structured_created):
    snap = read_json(DASHBOARD, {}) or {}
    latest, counts = task_counts()
    pending = [r for r in latest.values() if r.get("status") == "pending"]
    pending_by_source = Counter((r.get("params") or {}).get("task_source", "manual") for r in pending)
    last_bt = structured_created[-1] if structured_created else (read_jsonl(STRUCTURED_BT)[-1] if read_jsonl(STRUCTURED_BT) else {})
    freqai_records = [r for r in read_jsonl(RESULTS) if r.get("task_id") == "validate-l02-freqai-capability-001"]
    freqai_status = "pending"
    freqai_missing = []
    if freqai_records:
        details = freqai_records[-1].get("details") or {}
        freqai_status = details.get("classification") or freqai_records[-1].get("status")
        freqai_missing = details.get("missing") or []
    dry = snap.get("dry_run_status") or {}
    dry_summary = {
        "closed_trades": dry.get("closed_trades", 0),
        "pnl": dry.get("pnl", dry.get("profit_abs", "N/A")),
        "effective_no_signal_proof": dry.get("effective_no_signal_proof", False),
        "last_lifecycle_event": dry.get("last_lifecycle_event", {}),
        "strategy_cost_profile": "fee_drag_observed_in_strategy_pool" if "fee" in json.dumps(dry, ensure_ascii=False).lower() else "needs_structured_feedback",
    }
    snap.update({
        "strategy_iteration_status": "structured_backtest_and_decision_engine_active",
        "structured_backtest_status": "active" if structured_created else "pending_validation",
        "last_parsed_backtest": last_bt,
        "pending_manual_tasks": pending_by_source.get("manual", 0),
        "pending_daemon_tasks": pending_by_source.get("daemon", 0),
        "pending_experiment_tasks": pending_by_source.get("experiment", 0) + pending_by_source.get("freqai", 0),
        "blocked_by_signature_count": 0,
        "freqai_capability_status": freqai_status,
        "parameter_matrix_status": "pending_or_running" if any("parameter-matrix" in r.get("task_id", "") and r.get("status") in {"pending", "claimed", "running"} for r in latest.values()) else "waiting_for_result",
        "strategy_pool_change": {"new_decisions": len(structured_created), "ledger": str(STRATEGY_POOL)},
        "experiment_pool_change": {"new_decisions": len(structured_created), "ledger": str(EXPERIMENT_POOL)},
        "dry_run_feedback_summary": dry_summary,
        "live_small_distance": {
            "status": "not_ready",
            "distance": "missing structured positive strategy evidence + dry-run order/no-signal proof + active live_small scope",
        },
        "next_strategy_growth_point": "parse structured backtests, then run parameter matrix and classify FreqAI readiness",
        "current_strategy_bottleneck": "backtest exports were not structured; strategy decisions could not be made from success/failure alone",
        "capital_scale_candidate": {
            "candidate": False,
            "reason": "no promoted strategy with dry-run/live_small evidence chain yet",
        },
    })
    write_json(DASHBOARD, snap)
    scores = snap.get("five_dimension_scores") or {}
    current = f"""# cloud-hub-01 当前状态

**更新时间**: {now_iso()}
**根包**: V2.0 五维进攻授权版
**阶段**: 策略资金化闭环 MVP 施工中
**五维**: {json.dumps(scores, ensure_ascii=False)}

## 当前闭环断点

- 已修复方向: backtest 将使用官方 `--export trades` 输出，并解析 PnL / fee / trade_count / winrate / drawdown。
- strategy_pool / experiment_pool 已接入裁决字段。
- daemon signature 已扩展到 task_family/source/pair/timeframe/strategy/parameter_set/timerange/worker/priority/scope。
- live_small 仍未启动，授权域保持 draft / capital_limit=0。

## 任务池

- pending: {counts.get('pending', 0)}
- running: {counts.get('running', 0)}
- completed: {counts.get('completed', 0)}
- 本轮创建: {', '.join(created) if created else '无'}
"""
    (REPORTS / "current_status.md").write_text(current, encoding="utf-8")
    next_actions = f"""# cloud-hub-01 下一步动作

**更新时间**: {now_iso()}

1. 等待 local-01 / local-02 完成 V1.1.19 self_update。
2. 释放 structured backtest / parameter matrix / FreqAI capability 验证任务。
3. 将 structured_backtest_result 写入 strategy_pool / experiment_pool。
4. 根据裁决生成下一轮策略扩样本、参数实验、dry-run 候选或降权任务。
5. live_small 继续只维护 readiness，不启动真实交易。
"""
    (REPORTS / "next_actions.md").write_text(next_actions, encoding="utf-8")
    pack = f"""分布式量化协作组连续包 latest
生成时间: {now_iso()}
当前阶段: 策略资金化闭环 MVP，重点修复 backtest success 但不能裁决。
当前卡点: 等待 structured backtest / parameter matrix / FreqAI capability 验证 evidence。
五维评分: {json.dumps(scores, ensure_ascii=False)}
任务: {', '.join(created) if created else '无新增'}
报告: /opt/quant-fabric/04_reports/cloud-hub-01_strategy_money_loop_engine_001.md
"""
    (REPORTS / "project_continuity_pack_for_chat_latest.txt").write_text(pack, encoding="utf-8")
    (ROOT / "00_root_seed" / "project_continuity_pack_v1.md").write_text("# 分布式量化协作组连续上下文包 V1\n\n" + pack, encoding="utf-8")


def write_report(created, structured_created):
    latest, counts = task_counts()
    structured_count = len(read_jsonl(STRUCTURED_BT))
    report = f"""# cloud-hub-01 策略资金化闭环根部校准与工程施工 001

生成时间: {now_iso()}

## 根部校准结论

1. V2.0 根包已成为主运行逻辑，但此前 daemon 主要是任务水位补给，还未充分驱动策略资金化闭环。
2. 断点根因是 backtest handler 使用 `--export none`，成功任务没有 PnL / fee / trade_count / winrate / drawdown 等可裁决字段。
3. local-02 已承担中重任务，但缺少 structured backtest、参数小矩阵、FreqAI capability 三个器官，所以实验池只能增长记录，不能产生裁决。
4. dry-run 反馈存在，但没有稳定反哺 strategy_pool / experiment_pool，导致赚钱和进化分数停滞。
5. daemon signature 过粗，已扩展为 task_family / task_source / pair / timeframe / strategy / parameter_set / timerange / worker_target / priority / authorization_scope_id。

## 官方校准

- Freqtrade 2026.4 支持 `freqtrade backtesting --export trades --backtest-directory ...`，官方文档说明会输出 `user_data/backtest_results/backtest-result-<datetime>.json` 或 zip 结果，包含策略和交易详情。
- 官方 backtesting 输出表包含 trades、avg profit、total profit、win/draw/loss、exit reason、summary metrics；advanced backtesting 可进一步用 `backtesting-analysis` 分析 entry/exit tag。
- FreqAI 官方配置通过普通 config 的 `freqai` 段启用，最小字段包含 enabled、purge_old_models、train_period_days、backtest_period_days、identifier、feature_parameters、data_split_parameters；官方示例为 `config_examples/config_freqai.example.json` 和 `freqtrade/templates/FreqaiExampleStrategy.py`。

## 本次施工

- worker 升级目标: V1.1.19
- 新增/修复 handler:
  - `freqtrade_structured_backtest`
  - `freqtrade_parameter_matrix`
  - `freqai_capability_check`
  - `freqtrade_min_backtest` 改为官方 export trades + 结构化解析
- 结构化字段: pair / strategy / timeframe / timerange / stake / total_trades / wins / losses / draws / winrate / profit_total_abs / profit_total_pct / profit_mean_pct / max_drawdown / fee_estimate / avg_duration / exit_reason_counts / signal_count / no_trade_reason / result_file / stdout_tail / stderr_tail。
- no trade 不作为失败，写入 valid_no_trade_evidence。
- fee drag 写入 cost_failure_reason。
- strategy_pool / experiment_pool 写入 promote / demote / eliminate / needs_more_sample / needs_parameter_test 等裁决。

## 验证任务

本轮创建:

{chr(10).join('- ' + x for x in created) if created else '- 无新任务'}

## 当前任务池

```json
{json.dumps(dict(counts), ensure_ascii=False, indent=2)}
```

## 当前结构化结果

- structured_backtest_results 条目数: {structured_count}
- 本轮新增结构化结果: {len(structured_created)}

## live_small / capital_scale

仍为未准备。capital_limit=0，不启动 live，不扩资金。只有结构化正收益、dry-run 订单/有效无信号证明、停机/回滚 evidence 完整后，才生成 live_small readiness 或超授权拍板项。
"""
    REPORT.write_text(report, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--create-validation-tasks", action="store_true")
    args = parser.parse_args()
    structured = extract_structured_results()
    created = create_validation_tasks() if args.create_validation_tasks else []
    update_dashboard_and_continuity(created, structured)
    write_report(created, structured)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
