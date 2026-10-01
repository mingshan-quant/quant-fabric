#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


HERE = Path(__file__).resolve().parent


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_jsonl(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")


def setup_root(root: Path) -> dict[str, Path]:
    candidates = root / "11_packages" / "strategy_family_candidates"
    ledgers = root / "14_ledgers"
    candidates.mkdir(parents=True)
    ledgers.mkdir(parents=True)
    for name in ("tasks.jsonl", "results.jsonl", "structured_backtest_results.jsonl"):
        (ledgers / name).write_text("", encoding="utf-8")
    write_json(candidates / "strategy_family_recipe_catalog.json", {
        "schema_version": "strategy_family_recipe_catalog_v1",
        "asset": "BNB/USDT:USDT",
        "policy": {
            "one_open_candidate": True,
            "deterministic_renderers_only": True,
            "arbitrary_runtime_code_generation": False,
            "forward_live_gates_untouched": True,
        },
        "recipes": [],
    })
    write_json(ledgers / "bnb_factory_state.json", {
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
    })
    write_json(ledgers / "strategy_scheduler.json", {
        "bnb_complete_status": {
            "temporal_failure_cluster": {
                "state": "STATIC_EXIT_FAMILY_4_OF_4_REJECTED",
                "all_rejected": True,
                "regime_state": "REGIME_CONCENTRATED_OR_UNSTABLE",
                "loss_cluster_counts": {
                    "stop_loss_dominant": 2,
                    "exit_signal_loss_dominant": 2,
                },
            }
        }
    })
    write_json(ledgers / "bnb_exploration_radar_state.json", {
        "asset": "BNB/USDT:USDT",
        "discovery_rows": 6,
        "eligible_rows": 0,
        "verified_positive": 0,
        "forward_candidate": 0,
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
    return {"candidates": candidates, "ledgers": ledgers, "freqtrade": fake}


def structured_row(**overrides):
    row = {
        "candidate_id": None,
        "candidate_stage": "historical_diagnostic",
        "strategy": "HistoricalParent",
        "pair": "BNB/USDT:USDT",
        "timeframe": "1h",
        "timerange": "20260630-20260703",
        "source_task_id": "historical-parent-task",
        "evidence_ref": "03_evidence/inbox/historical.json",
        "total_trades": 30,
        "net_pnl": -5.0,
        "profit_factor": 0.8,
        "max_drawdown": 0.02,
        "exit_reason_unknown_ratio": 0.0,
    }
    row.update(overrides)
    return row


def run_frontend(root: Path):
    env = dict(os.environ, QF_ROOT=str(root), PYTHONPATH=str(HERE))
    return subprocess.run(
        [sys.executable, str(HERE / "strategy_research_frontend.py")],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def governor_e2e() -> list[str]:
    with tempfile.TemporaryDirectory(prefix="qf-governor-test-") as raw:
        root = Path(raw)
        paths = setup_root(root)
        structured = paths["ledgers"] / "structured_backtest_results.jsonl"
        append_jsonl(structured, structured_row())

        first = run_frontend(root)
        check(first.returncode == 0, first.stderr or first.stdout)
        catalog = json.loads((paths["candidates"] / "strategy_family_recipe_catalog.json").read_text())
        check(len(catalog["recipes"]) == 1, catalog)
        recipe1 = catalog["recipes"][0]
        check(recipe1["generated_by"] == "strategy_family_proposer_v1", recipe1)
        check(recipe1["source_gaps"], "proposal did not cover a measured research gap")
        contract1_path = paths["candidates"] / f"{recipe1['candidate_id']}.contract.json"
        contract1 = json.loads(contract1_path.read_text())
        contract1_sha = hashlib.sha256(contract1_path.read_bytes()).hexdigest()
        check(contract1["oos_seal"]["state"] == "SEALED_UNOBSERVED", contract1)
        check(contract1["knowledge_cutoff"] == "20260703", contract1)
        check(contract1["windows"]["oos_validation"].split("-", 1)[0] > "20260703", contract1)
        check(contract1["validation_plan"]["walk_forward_min_passing_folds"] == 3, contract1)
        check(len(contract1["validation_plan"]["walk_forward_folds"]) == 4, contract1)
        trials = (paths["ledgers"] / "research_trial_ledger.jsonl").read_text().splitlines()
        check(len(trials) == 1, trials)
        trial_state = json.loads((paths["ledgers"] / "research_trial_ledger_state.json").read_text())
        check(trial_state["max_observed_window_end"] == "20260703", trial_state)

        rejection = structured_row(
            candidate_id=recipe1["candidate_id"],
            candidate_stage="discovery",
            strategy=recipe1["strategy_class"],
            strategy_artifact_sha256=contract1["artifact_sha256"],
            strategy_contract_sha256=contract1_sha,
            timerange=contract1["windows"]["discovery"],
            source_task_id="discovery-reject-1",
            evidence_ref="03_evidence/inbox/discovery-reject-1.json",
            total_trades=40,
            net_pnl=-8.0,
            profit_factor=0.7,
        )
        append_jsonl(structured, rejection)
        second = run_frontend(root)
        check(second.returncode == 0, second.stderr or second.stdout)
        catalog2 = json.loads((paths["candidates"] / "strategy_family_recipe_catalog.json").read_text())
        check(len(catalog2["recipes"]) == 2, catalog2)
        recipe2 = catalog2["recipes"][1]
        check(recipe2["candidate_id"] != recipe1["candidate_id"], catalog2)
        check(recipe2["orthogonality_score"] >= 0.60, recipe2)
        check(set(recipe2["feature_tags"]) != set(recipe1["feature_tags"]), catalog2)

        supply = json.loads((paths["ledgers"] / "strategy_hypothesis_supply_state.json").read_text())
        check(supply["global_trial_count"] == 2, supply)
        check(supply["daily_proposal_limit"] == 2, supply)
        check(supply["policy"]["sealed_oos_is_one_shot"] is True, supply)
        return [
            "trial_ledger_reconstructed",
            "failure_memory_to_orthogonal_recipe",
            "artifact_contract_hash_chain",
            "observed_windows_marked_historical",
            "future_oos_sealed",
            "daily_information_budget",
        ]


def thin_positive_and_oos_guard() -> list[str]:
    os.environ["QF_ROOT"] = tempfile.mkdtemp(prefix="qf-governor-unit-")
    sys.path.insert(0, str(HERE))
    import strategy_family_proposer as governor
    import strategy_family_candidate_engine as engine

    thin_state = {
        "hard_gates": {"verified_positive": 0, "forward_candidate": 0, "live_small_readiness": "NOT_READY"},
        "candidates": [{
            "candidate_id": "thin",
            "stage": "COLD_ARCHIVE_DISCOVERY_REJECT",
            "family_axis": "volatility_squeeze",
            "declared_novelty": "volatility_compression_release_before_breakout",
            "artifact_sha256": "a" * 64,
            "evaluations": {"discovery": {
                "passed": False,
                "checks": {"sample_thickness": False, "net_after_fee": True, "profit_factor": True},
                "metrics": {"total_trades": 9, "net_after_fee": 11.4, "profit_factor": 3.23},
            }},
        }],
    }
    memory = governor.build_failure_memory(
        thin_state,
        scheduler={},
        radar={},
        trial_state={"max_observed_window_end": "20260703", "state_fingerprint": "b" * 64},
    )
    check(memory["economic_reject_count"] == 0, memory)
    check(memory["inconclusive_thin_positive_count"] == 1, memory)

    contract = {
        "candidate_id": "strict",
        "generated_by": "strategy_family_proposer_v1",
        "loadable_contract": True,
        "artifact_sha256": "a" * 64,
        "artifact_sha256_actual": "a" * 64,
        "contract_sha256_actual": "c" * 64,
        "stake_amount": 100,
        "slippage_assumption": 0.0005,
        "windows": {"discovery": "20250601-20260704", "oos_validation": "20260704-20990101"},
        "oos_seal": {"state": "SEALED_UNOBSERVED", "not_before": "20990101", "one_shot": True},
        "gates": {
            "discovery": {"minimum_trades": 20, "minimum_profit_factor": 1.05, "minimum_net_pnl": 0, "minimum_slippage_stress_net": 0, "maximum_drawdown": 0.15, "maximum_unknown_exit_ratio": 0.05},
            "oos_validation": {"minimum_trades": 8, "minimum_profit_factor": 1.05, "minimum_net_pnl": 0, "minimum_slippage_stress_net": 0, "maximum_drawdown": 0.15, "maximum_unknown_exit_ratio": 0.05},
        },
    }
    discovery = {
        ("strict", "discovery"): {
            "candidate_id": "strict",
            "candidate_stage": "discovery",
            "strategy_artifact_sha256": "a" * 64,
            "strategy_contract_sha256": "c" * 64,
            "timerange": "20250601-20260704",
            "total_trades": 30,
            "net_pnl": 10,
            "profit_factor": 1.4,
            "max_drawdown": 0.02,
            "exit_reason_unknown_ratio": 0,
        }
    }
    stage = engine.stage_state(contract, {}, discovery)
    check(stage["stage"] == "OOS_SEALED_WAIT_FOR_WINDOW", stage)
    missing_provenance = {("strict", "discovery"): {**discovery[("strict", "discovery")], "strategy_contract_sha256": ""}}
    stage_missing = engine.stage_state(contract, {}, missing_provenance)
    check(stage_missing["stage"] == "DISCOVERY_READY", stage_missing)
    shutil.rmtree(os.environ["QF_ROOT"], ignore_errors=True)
    return ["thin_positive_is_inconclusive", "sealed_oos_wait", "missing_provenance_fail_closed"]


def main() -> None:
    checks = governor_e2e() + thin_positive_and_oos_guard()
    print(json.dumps({"status": "PASS", "checks": checks}, indent=2))


if __name__ == "__main__":
    main()
