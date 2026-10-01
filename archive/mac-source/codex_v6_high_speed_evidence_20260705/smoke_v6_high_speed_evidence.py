#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import jsonschema


STAGING = Path(
    "/opt/quant-fabric/08_backups/"
    "v6_high_speed_evidence_b11_b13_20260705/staging"
)
ROOT = Path("/opt/quant-fabric")


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    gate = load("hypothesis_execution_gate", STAGING / "hypothesis_execution_gate.py")
    worker_module = load("worker_v112327", STAGING / "local_worker_client.py")
    observer = load("observer_v112327", STAGING / "observer_candidate_bridge.py")
    daemon = load("daemon_v112327", STAGING / "self_operating_daemon.py")

    artifacts, lineages = gate.build_registries(write=True)
    lineage = gate.best_fee_lineage()
    assert lineage and lineage["fee_sensitivity_eligible"]

    candidate = {
        "candidate": "bnb_fee_sensitivity",
        "target_pair": "BNB/USDT:USDT",
        "timeframe": lineage["timeframe"],
        "timerange": lineage["timerange"],
        "strategy": lineage["strategy"],
        "strategy_artifact_id": lineage["strategy_artifact_id"],
        "baseline_lineage_id": lineage["baseline_lineage_id"],
        "baseline_total_trades": lineage["total_trades"],
        "baseline_net_pnl": lineage["net_pnl"],
        "baseline_profit_factor": lineage["profit_factor"],
        "samples": [
            {"sample_id": "taker_0005", "label": "taker", "fee": 0.0005},
            {"sample_id": "maker_0002", "label": "maker", "fee": 0.0002},
        ],
        "evidence_gate": {
            "data_ready": True,
            "export_locator": lineage["export_locator"],
        },
    }
    planned = observer.build_task(
        "bnb_fee_sensitivity",
        observer.HANDLER_MAP["bnb_fee_sensitivity"],
        datetime.now(timezone.utc).strftime("%Y%m%d"),
        market_context={},
        candidate=candidate,
    )
    gate_result = gate.annotate_task(planned)
    assert gate_result["status"] == "PASS", gate_result

    invalid = json.loads(json.dumps(planned))
    invalid["params"]["strategy"] = "temporal_regime_selector"
    invalid["params"]["strategy_class"] = "temporal_regime_selector"
    invalid_result = gate.validate_task(invalid)
    assert invalid_result["status"] == "REJECT"
    assert "strategy_artifact_not_loadable" in invalid_result["errors"]

    schema = json.loads(
        (STAGING / "freqtrade_fee_sensitivity_task_v1.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.validate(planned, schema)

    worker = object.__new__(worker_module.LocalWorker)

    def fake_run(self, task_id, params, strategy_name=None, strategy_path=None, parameter_set=None):
        fee = float(params["fee"])
        return {
            "status_ok": True,
            "result_status": "success",
            "backtest_result_file": f"C:/fixture/{task_id}.zip",
            "export_diagnostics": {"parser_stage": "post_backtest_export_discovery"},
            "structured_backtest_result": {
                "total_trades": 30,
                "profit_total_abs": -1.0 if fee == 0.0005 else 0.25,
                "profit_factor": 0.9 if fee == 0.0005 else 1.05,
                "exit_reason_counts": {"signal_exit": 22, "roi": 8},
                "fee_estimate": fee * 30,
            },
            "backtest_command": {
                "command": (
                    "freqtrade backtesting --export trades "
                    f"--fee {fee} --strategy {strategy_name}"
                ),
                "returncode": 0,
                "stdout": "fixture",
                "stderr": "",
            },
            "failure_reason": "",
            "parse_error": "",
        }

    def fake_finalize(self, task_id, evidence_type, evidence):
        return evidence

    worker._run_structured_backtest = types.MethodType(fake_run, worker)
    worker._finalize_light_evidence = types.MethodType(fake_finalize, worker)
    result = worker._execute_freqtrade_fee_sensitivity(
        planned["task_id"], planned["params"]
    )
    assert result["status_ok"] is True
    assert result["all_exports_ok"] is True
    assert all(row["fee_argument_injected"] for row in result["samples"])
    assert all(row["export_trades_requested"] for row in result["samples"])
    assert result["best_sample"]["sample_id"] == "maker_0002"

    invalid_samples = dict(planned["params"])
    invalid_samples["samples"] = [
        {"sample_id": "a", "fee": 0.0005, "buy_rsi": 40},
        {"sample_id": "b", "fee": 0.0002},
    ]
    rejected_non_fee_change = False
    try:
        worker._normalize_fee_sensitivity_samples(invalid_samples)
    except RuntimeError as exc:
        rejected_non_fee_change = "non-fee" in str(exc)
    assert rejected_non_fee_change

    defaults = worker._freqtrade_2026_required_config_defaults()
    assert defaults["telegram"]["enabled"] is False
    assert defaults["telegram"]["token"]
    assert defaults["telegram"]["chat_id"]
    api = worker._freqtrade_api_server_block(enabled=False)
    assert len(api["jwt_secret_key"]) >= 32 and len(api["ws_token"]) >= 32

    node_state = json.loads(
        (ROOT / "14_ledgers/latest_node_state.json").read_text(encoding="utf-8")
    )
    workers = node_state.get("workers") or {}
    for node in ("local-01", "local-02"):
        workers.setdefault(node, {})["heartbeat_ok"] = True
        workers[node]["current_task"] = ""
    daemon_state = {}
    candidates = daemon.candidate_tasks(
        {"workers": workers, "freshness_alert": {}}, daemon_state
    )
    assert not any(
        row["task_type"] == "freqtrade_min_backtest"
        and str((row.get("params") or {}).get("pair") or "").startswith("BNB/USDT")
        for row in candidates
    )
    assert any(
        row["task_type"] == "freqtrade_download_sample_data"
        and str((row.get("params") or {}).get("pair") or "").startswith("BNB/USDT")
        for row in candidates
    )

    output = {
        "status": "PASS",
        "artifact_count": len(artifacts["artifacts"]),
        "lineage_count": len(lineages["lineages"]),
        "fee_eligible_lineages": sum(
            bool(row.get("fee_sensitivity_eligible"))
            for row in lineages["lineages"]
        ),
        "pre_emit_valid": gate_result,
        "phantom_strategy_rejected": invalid_result,
        "fee_handler": {
            "status_ok": result["status_ok"],
            "sample_count": result["sample_count"],
            "all_exports_ok": result["all_exports_ok"],
            "best_sample": result["best_sample"]["sample_id"],
            "non_fee_change_rejected": rejected_non_fee_change,
        },
        "freqtrade_2026_6_schema_defaults": "PASS",
        "dead_parent_min_backtest_throttled": True,
        "data_freshness_preserved": True,
        "trading_triggered": False,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
