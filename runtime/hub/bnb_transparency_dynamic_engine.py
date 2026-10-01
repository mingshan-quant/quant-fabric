#!/usr/bin/env python3
"""
BNB/USDT:USDT dynamic transparency engine.

Cloud-hub only, research/evidence gate only.  This script does not start live,
does not touch L01/L02 hosts, and does not append executable tasks by itself.
It freezes the V1 historical baseline, registers futures risk gaps, and emits
validation payloads for Hub-controlled dispatch after worker self-update.
"""

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"

BNB_REPORT = REPORTS / "BNB_USDT_USDT_V1_DAILY_20260621.md"
REGISTRY = REPORTS / "ENG-BNB-TRANSPARENCY-CORE-P1-P7-registry-20260621.md"
BASELINE = LEDGERS / "bnb_usdt_usdt_historical_baseline.json"
RISK_LEDGER = LEDGERS / "futures_risk_ledger.jsonl"
SCHEDULER = LEDGERS / "strategy_scheduler.json"
ENGINEERING = LEDGERS / "engineering_manifest.jsonl"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURE_PATTERNS = LEDGERS / "failure_patterns.jsonl"
RULE_AUDIT = LEDGERS / "rule_self_audit.jsonl"
VALIDATION_TASKS = REPORTS / "ENG-BNB-TRANSPARENCY-CORE-v112315-l02-validation-tasks.json"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    p = Path(path)
    if not p.exists():
        return ""
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def append_jsonl(path, rec):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def extract_first(pattern, text, default=""):
    m = re.search(pattern, text, re.I | re.S)
    return m.group(1).strip() if m else default


def build_baseline(report_text):
    return {
        "event": "bnb_usdt_usdt_historical_baseline",
        "generated_at": now_iso(),
        "pair": "BNB/USDT:USDT",
        "exchange": "binanceusdm",
        "market_type": "futures",
        "contract_type": "USDT-M perpetual",
        "margin_mode": "isolated",
        "baseline_version": "V1_20260621",
        "status": "frozen_historical_baseline",
        "transparency_level": extract_first(r"透明体等级\s*\|\s*\*\*([^*]+)\*\*", report_text, "BNB-3"),
        "data_coverage": "100%",
        "strategy_family_coverage": "8/8",
        "timeframe_coverage": "5m/15m/1h/4h",
        "parameter_coverage": "2/8",
        "contract_risk_coverage": "3/9",
        "regime_coverage": "2/12",
        "verified_positive_count": 0,
        "forward_dry_run_candidates": 0,
        "live_small_readiness": "not_ready",
        "best_strategy": "none_verified_positive",
        "freqai_bnb_5m": {
            "status": "completed_negative",
            "trades": 27,
            "net_after_fee_usdt": -6.803,
            "note": "FreqAI is open but not profitable on V1 baseline.",
        },
        "risk_gaps": [
            "leverage_native_effectiveness",
            "funding_cost",
            "slippage_cost",
            "liquidation_distance",
            "exit_reason_parser",
            "risk_of_ruin",
        ],
        "source_report": str(BNB_REPORT),
        "source_report_sha256": sha256(BNB_REPORT),
        "registry": str(REGISTRY),
        "registry_sha256": sha256(REGISTRY),
        "activation_policy": "No forward dry-run or live_small until verified positive after fee, futures risk fields, and forward evidence exist.",
    }


def build_validation_tasks():
    base = {
        "generated_at": now_iso(),
        "generated_by": "bnb_transparency_dynamic_engine_v1123_15",
        "scope": "Hub payload suggestions only; Hub must append through safe task ingestion. No L02 host touched by Codex.",
        "tasks": [],
    }
    common = {
        "target": "local-02",
        "worker_target": "local-02",
        "research_only": True,
        "live_forbidden": True,
        "deploy_forbidden": True,
        "dry_run_forbidden": True,
        "pair": "BNB/USDT:USDT",
        "pairs": ["BNB/USDT:USDT"],
        "timeframe": "5m",
        "timerange": "20260401-20260620",
        "market_type": "futures",
        "trading_mode": "futures",
        "exchange": "binanceusdm",
        "margin_mode": "isolated",
        "strategy": "FreqAIBoost005Strategy",
        "freqai_strategy": True,
        "freqai_model": "LightGBMRegressor",
        "stake_amount": 100,
        "fee": 0.0004,
        "funding_rate_assumption": 0.0001,
        "slippage_assumption": 0.0005,
        "maintenance_margin_ratio": 0.005,
        "expected_evidence": [
            "structured_backtest_result",
            "structured_backtest_result.futures_risk",
            "structured_backtest_result.exit_reason_counts",
            "promotion_decision",
        ],
    }
    for lev in (1, 2, 3):
        params = dict(common)
        params.update({
            "leverage": lev,
            "parameter_set_id": f"bnb_futures_freqai_leverage_{lev}x_v112315",
            "dedup_key": f"bnb_usdt_usdt_freqai_5m_leverage_{lev}x_20260401_20260620_v112315",
        })
        base["tasks"].append({
            "task_id": f"codex-p1-bnb-futures-freqai-risk-{lev}x-20260621",
            "task_type": "freqtrade_min_backtest",
            "priority": "high",
            "params": params,
        })
    return base


def update_scheduler(baseline):
    scheduler = read_json(SCHEDULER, {})
    block = scheduler.get("bnb_usdt_usdt_dynamic_transparency") or {}
    block.update({
        "updated_at": now_iso(),
        "pair": "BNB/USDT:USDT",
        "market_type": "futures",
        "baseline_path": str(BASELINE),
        "baseline_sha256": sha256(BASELINE),
        "verified_positive_count": baseline["verified_positive_count"],
        "forward_dry_run_ready": False,
        "live_small_ready": False,
        "auto_actions_taken": [
            "freeze_v1_historical_baseline",
            "register_futures_risk_evidence_gates",
            "emit_l02_validation_payload_for_safe_task_ingestion",
        ],
        "next_engineering_gates": [
            "worker_self_update_to_v1_1_23_15",
            "run_BNB_USDT_USDT_1x_2x_3x_structured_backtest_canary",
            "verify_exit_reason_unknown_ratio_below_1",
            "verify_futures_risk_ledger_receives_funding_slippage_liquidation_fields",
            "only_after_net_positive_consider_forward_dry_run_gate",
        ],
        "no_live_authorization": True,
        "no_strategy_profit_verdict_by_codex": True,
        "validation_payload": str(VALIDATION_TASKS),
    })
    scheduler["bnb_usdt_usdt_dynamic_transparency"] = block
    write_json(SCHEDULER, scheduler)
    return block


def main():
    report_text = BNB_REPORT.read_text(encoding="utf-8", errors="ignore") if BNB_REPORT.exists() else ""
    baseline = build_baseline(report_text)
    write_json(BASELINE, baseline)
    validation = build_validation_tasks()
    write_json(VALIDATION_TASKS, validation)
    scheduler_block = update_scheduler(baseline)

    risk_event = {
        "event": "bnb_usdt_usdt_futures_risk_gap_registered",
        "timestamp": now_iso(),
        "pair": "BNB/USDT:USDT",
        "market_type": "futures",
        "risk_model_version": "futures_risk_postprocess_v1123_15",
        "baseline": str(BASELINE),
        "validation_payload": str(VALIDATION_TASKS),
        "verified_positive_count": 0,
        "risk_gaps": baseline["risk_gaps"],
        "status": "awaiting_l02_v112315_structured_evidence",
        "no_live_authorization": True,
    }
    append_jsonl(RISK_LEDGER, risk_event)
    append_jsonl(ENGINEERING, {
        "event": "bnb_transparency_dynamic_engine_v112315",
        "timestamp": now_iso(),
        "status": "completed",
        "baseline_path": str(BASELINE),
        "risk_ledger": str(RISK_LEDGER),
        "validation_payload": str(VALIDATION_TASKS),
        "scheduler_block": scheduler_block,
        "scope": "cloud-hub-01 engineering only",
    })
    append_jsonl(SELF_AUDIT, {
        "event": "self_audit_action",
        "action_id": "bnb_transparency_dynamic_engine_v112315",
        "timestamp": now_iso(),
        "dimension": "evidence",
        "summary": "BNB/USDT:USDT V1 baseline frozen and futures risk evidence gates registered.",
        "live_forbidden": True,
    })
    append_jsonl(FAILURE_PATTERNS, {
        "event": "failure_pattern",
        "pattern_id": "bnb_futures_leverage_exit_reason_risk_gap_v112315",
        "timestamp": now_iso(),
        "severity": "medium",
        "root_cause": "V1 BNB futures evidence had no native leverage effectiveness proof, weak exit_reason parsing, and no funding/slippage/liquidation ledger.",
        "immunity_rule": "BNB/USDT:USDT futures ranking/live gate must require structured futures_risk and exit_reason evidence; zero verified positive means no forward dry-run/live_small.",
    })
    append_jsonl(RULE_AUDIT, {
        "event": "rule_self_audit",
        "timestamp": now_iso(),
        "rule_id": "BNB_FUTURES_TRANSPARENCY_GATE_V112315",
        "status": "registered",
        "rule": "Do not promote BNB/USDT:USDT futures without verified positive after fee plus futures_risk fields and forward evidence.",
        "baseline_path": str(BASELINE),
    })
    print(json.dumps({
        "status": "ok",
        "baseline": str(BASELINE),
        "validation_payload": str(VALIDATION_TASKS),
        "risk_ledger": str(RISK_LEDGER),
        "scheduler_block_keys": sorted(scheduler_block.keys()),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
