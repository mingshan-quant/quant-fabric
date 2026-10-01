#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path


HERE = Path(__file__).resolve().parent


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def frontend_e2e():
    with tempfile.TemporaryDirectory(prefix="qf-frontend-test-") as raw:
        root = Path(raw)
        candidates = root / "11_packages" / "strategy_family_candidates"
        candidates.mkdir(parents=True)
        for name in (
            "BollingerMeanReversionBNBV1.py",
            "bollinger_mean_reversion_bnb_v1.contract.json",
            "strategy_family_recipe_catalog.json",
        ):
            shutil.copy2(HERE / name, candidates / name)
        (root / "14_ledgers").mkdir(parents=True)
        for name in ("tasks.jsonl", "results.jsonl", "structured_backtest_results.jsonl"):
            (root / "14_ledgers" / name).write_text("", encoding="utf-8")
        write_json(root / "14_ledgers" / "bnb_factory_state.json", {
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small_readiness": "NOT_READY",
        })
        fake = root / "06_services" / "freqtrade" / "venv" / "bin" / "freqtrade"
        fake.parent.mkdir(parents=True)
        fake.write_text(
            "#!/usr/bin/env python3\n"
            "import pathlib, re, sys\n"
            "p=pathlib.Path(sys.argv[sys.argv.index('--userdir')+1])/'strategies'\n"
            "print('\\n'.join(re.findall(r'class\\s+([A-Za-z_][A-Za-z0-9_]*)', '\\n'.join(x.read_text() for x in p.glob('*.py')))))\n",
            encoding="utf-8",
        )
        fake.chmod(0o755)
        env = dict(os.environ, QF_ROOT=str(root), PYTHONPATH=str(HERE))
        command = [sys.executable, str(HERE / "strategy_research_frontend.py")]
        first = subprocess.run(command, env=env, text=True, capture_output=True, check=False)
        check(first.returncode == 0, first.stderr or first.stdout)
        check("DUPLICATE NAME" not in first.stdout, "load smoke scanned the strategy directory twice")
        bollinger_contract = json.loads((candidates / "bollinger_mean_reversion_bnb_v1.contract.json").read_text())
        check(bollinger_contract["artifact_sha256"] == hashlib.sha256((candidates / "BollingerMeanReversionBNBV1.py").read_bytes()).hexdigest(), "placeholder not bound")
        check(bollinger_contract["artifact_lifecycle"]["state"] == "VALIDATED", "lifecycle missing")

        def reject(candidate_id, strategy, sha):
            row = {
                "candidate_id": candidate_id,
                "candidate_stage": "discovery",
                "strategy": strategy,
                "strategy_artifact_sha256": sha,
                "timerange": "20250601-20251201",
                "total_trades": 30,
                "net_pnl": -5.0,
                "profit_factor": 0.8,
                "max_drawdown": 0.02,
                "exit_reason_unknown_ratio": 0.0,
            }
            with (root / "14_ledgers" / "structured_backtest_results.jsonl").open("a") as handle:
                handle.write(json.dumps(row) + "\n")

        reject("bollinger_mean_reversion_bnb_v1", "BollingerMeanReversionBNBV1", bollinger_contract["artifact_sha256"])
        second = subprocess.run(command, env=env, text=True, capture_output=True, check=False)
        check(second.returncode == 0, second.stderr or second.stdout)
        trend_contract = json.loads((candidates / "bnb_trend_pullback_atr_v1.contract.json").read_text())
        check(trend_contract["artifact_lifecycle"]["state"] == "VALIDATED", "first autonomous recipe missing")
        reject("bnb_trend_pullback_atr_v1", "BNBTrendPullbackATRV1", trend_contract["artifact_sha256"])
        third = subprocess.run(command, env=env, text=True, capture_output=True, check=False)
        check(third.returncode == 0, third.stderr or third.stdout)
        check((candidates / "bnb_range_fade_adx_v1.contract.json").is_file(), "second autonomous recipe missing")
        receipts = (root / "14_ledgers" / "strategy_artifact_materialization_receipts.jsonl").read_text()
        check(receipts.count("MATERIALIZE_RECIPE") == 2, "materialization receipts mismatch")
        return "frontend_placeholder_plus_two_recipe_progression"


def candidate_state_machine_test():
    sys.path.insert(0, str(HERE))
    import strategy_family_candidate_engine as engine
    contract = {
        "candidate_id": "candidate",
        "loadable_contract": True,
        "artifact_sha256": "a" * 64,
        "artifact_sha256_actual": "a" * 64,
        "stake_amount": 100,
        "slippage_assumption": 0.0005,
        "windows": {"discovery": "20250601-20251201", "oos_validation": "20251201-20260301"},
        "gates": {
            "discovery": {"minimum_trades": 20, "minimum_profit_factor": 1.05, "minimum_net_pnl": 0, "minimum_slippage_stress_net": 0, "maximum_drawdown": 0.15, "maximum_unknown_exit_ratio": 0.05},
            "oos_validation": {"minimum_trades": 8, "minimum_profit_factor": 1.05, "minimum_net_pnl": 0, "minimum_slippage_stress_net": 0, "maximum_drawdown": 0.15, "maximum_unknown_exit_ratio": 0.05},
        },
    }
    evidence = {
        ("candidate", "discovery"): {"candidate_id": "candidate", "candidate_stage": "discovery", "strategy_artifact_sha256": "a"*64, "timerange": "20250601-20251201", "total_trades": 30, "net_pnl": 10, "profit_factor": 1.4, "max_drawdown": 0.02, "exit_reason_unknown_ratio": 0},
        ("candidate", "oos_validation"): {"candidate_id": "candidate", "candidate_stage": "oos_validation", "strategy_artifact_sha256": "a"*64, "timerange": "20251201-20260301", "total_trades": 12, "net_pnl": 6, "profit_factor": 1.3, "max_drawdown": 0.03, "exit_reason_unknown_ratio": 0},
    }
    state = engine.stage_state(contract, {}, evidence)
    check(state["stage"] == "LOOKAHEAD_READY", state)
    common = {"params": {"strategy_file_sha256": "a"*64, "timerange": "20251201-20260301"}, "status": "success", "task_id": "t"}
    tasks = {("candidate", "lookahead_analysis"): {**common, "result_details": {"analysis_completed": True, "analysis_passed": True}}}
    check(engine.stage_state(contract, tasks, evidence)["stage"] == "RECURSIVE_READY", "recursive stage not reached")
    tasks[("candidate", "recursive_analysis")] = {**common, "task_id": "r", "result_details": {"analysis_completed": True, "analysis_passed": True}}
    check(engine.stage_state(contract, tasks, evidence)["stage"] == "WALK_FORWARD_READY", "walk-forward stage not reached")
    tasks[("candidate", "walk_forward")] = {**common, "task_id": "w", "result_details": {"analysis_completed": True, "walk_forward_passed": True}}
    check(engine.stage_state(contract, tasks, evidence)["stage"] == "RESEARCH_VALIDATED_AWAITING_HUB_REVIEW", "final research state not reached")
    return "candidate_oos_bias_walk_forward_state_machine"


def worker_handler_test():
    worker_module = load_module("worker_test_module", HERE / "local_worker_client.py")
    worker = worker_module.LocalWorker.__new__(worker_module.LocalWorker)
    temp = tempfile.TemporaryDirectory(prefix="qf-worker-handler-test-")
    root = Path(temp.name)
    strategy = root / "Candidate.py"
    strategy.write_text("class Candidate: pass\n")
    layout = {"freqtrade_exe": root / "freqtrade", "user_data_path": root, "data_path": root, "strategies_path": root, "repo_dir": root}
    context = {"layout": layout, "strategy_name": "Candidate", "strategy_path": strategy, "strategy_precheck": {}, "pairs": ["BNB/USDT:USDT"], "pair": "BNB/USDT:USDT", "market_type": "futures", "timeframe": "1h", "timerange": "20251201-20260301", "config_path": root / "config.json", "data_prepare": {"all_ready": True}, "run_dir": root}
    worker._strategy_analysis_context = types.MethodType(lambda self, task_id, params: context, worker)
    worker._cleanup_ephemeral_strategy_artifact = types.MethodType(lambda self, *args: {"removed": True}, worker)
    worker._finalize_light_evidence = types.MethodType(lambda self, task_id, task_type, evidence, evidence_type=None: evidence, worker)
    def fake_process(self, command, run_dir, stem, cwd=None, timeout=1800):
        if stem == "lookahead":
            (Path(run_dir) / "lookahead-analysis.csv").write_text("filename,strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals\nCandidate.py,Candidate,No,20,0,0\n")
            stdout = "lookahead complete"
        else:
            stdout = "│ indicator │ 0.10% │ 0.20% │\n"
        return {"returncode": 0, "timeout": False, "stdout_tail": stdout, "stderr_tail": "", "_stdout_full": stdout, "_stderr_full": ""}
    worker._run_process_full_capture = types.MethodType(fake_process, worker)
    base = {"analysis_kind": "lookahead", "candidate_id": "candidate", "candidate_stage": "lookahead_analysis", "minimum_trade_amount": 8, "strategy_file_sha256": "a"*64}
    lookahead = worker._execute_freqtrade_bias_analysis("look", base)
    check(lookahead["analysis_passed"] is True and lookahead["has_bias"] is False, lookahead)
    recursive = worker._execute_freqtrade_bias_analysis("rec", {**base, "analysis_kind": "recursive", "candidate_stage": "recursive_analysis"})
    check(recursive["analysis_passed"] is True and recursive["max_indicator_variance_pct"] == 0.2, recursive)
    fold_metrics = {"20251201-20260101": (3, 2.0, 1.3), "20260101-20260201": (4, -1.0, 0.8), "20260201-20260301": (5, 3.0, 1.5)}
    def fake_backtest(self, task_id, params, **kwargs):
        trades, net, pf = fold_metrics[params["timerange"]]
        return {"status_ok": True, "structured_backtest_result": {"total_trades": trades, "profit_total_abs": net, "profit_factor": pf, "max_drawdown": 0.02, "exit_reason_counts": {}}, "ephemeral_artifact_cleanup": {"removed": True}}
    worker._run_structured_backtest = types.MethodType(fake_backtest, worker)
    walk = worker._execute_freqtrade_walk_forward_validation("walk", {"candidate_id": "candidate", "candidate_stage": "walk_forward", "oos_timerange": "20251201-20260301", "walk_forward_min_passing_folds": 2, "walk_forward_folds": [{"fold_id": key, "timerange": key} for key in fold_metrics]})
    check(walk["walk_forward_passed"] is True and walk["aggregate_net_pnl"] == 4.0, walk)
    temp.cleanup()
    return "worker_bias_and_frozen_walk_forward_handlers"


def main():
    checks = [frontend_e2e(), candidate_state_machine_test(), worker_handler_test()]
    print(json.dumps({"status": "PASS", "checks": checks}, indent=2))


if __name__ == "__main__":
    main()
