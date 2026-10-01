#!/usr/bin/env python3
"""Freeze a bounded cashflow-development program using existing supply APIs.

No task writes or economic acceptance occur here. Publication becomes eligible
only after main installs the tested controller and explicitly enables registry.
"""
import copy
import hashlib
import json
import os
import sys
import fcntl
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
sys.path.insert(0, str(ROOT / "10_scripts"))
MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
PROGRAM = "carry-cashflow-development-20260909-v4"
DEST = ROOT / "11_packages/research_programs" / PROGRAM
REPORT = ROOT / "04_reports" / MISSION / "research"
OUT = REPORT / PROGRAM
PAIR = "BNB/USDT:USDT"
WINDOW = "20260401-20260701"
COST = {"version": "actual-notional-fee-funding-slippage-v1",
        "fee_per_side": 0.0005, "slippage_per_side": 0.0005,
        "stress_slippage_per_side": 0.001, "funding": "native_actual_settlements_signed",
        "leverage": 1.0, "stake_amount_usdt": 100.0}
VARIANTS = [("carry", "carry", 168), ("baseline", "baseline", 168),
            ("trend_guard", "trend_guard", 168), ("longer_hold", "carry", 336)]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(path, value):
    data = (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode() if not isinstance(value, str) else value.encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError("immutable_file_collision:" + str(path))
        return
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def iso_ms(value):
    return int(datetime.fromisoformat(value).replace(tzinfo=timezone.utc).timestamp() * 1000)


def publish_once(producer, binding):
    with producer.LOCK_PATH.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        previous = producer.read_json(producer.PUBLICATION_STATE, {})
        result = producer.publish(binding, previous, write=True)
        if result.get("latest") and result.get("status") in {"PUBLISHED", "UNCHANGED"}:
            state = copy.deepcopy(previous)
            state.setdefault("bindings", {})[binding["binding_id"]] = {
                **result, "published": True,
                "material_signature_sha256": result["latest"]["material_signature_sha256"],
            }
            producer.atomic_json(producer.PUBLICATION_STATE, state)
        return result


def build():
    from deterministic_validator_metadata_artifact_producer import ensure_contracts
    from safe_task_ingestion import lookup_deterministic_validator_metadata_contract
    import research_artifact_revision_producer as producer
    template = (REPORT / "FundingCarryTemplate.py").read_text()
    rows, contracts = [], {}
    for trial_id, mode, hold in VARIANTS:
        cid = PROGRAM + "-" + trial_id
        klass = "QFCarryDevelopment" + "".join(part.title() for part in trial_id.split("_"))
        code = template.replace("FundingCarryTemplate", klass).replace('MODE = "carry"', f'MODE = "{mode}"').replace("HOLD_HOURS = 168", f"HOLD_HOURS = {hold}")
        source = DEST / f"{klass}.py"
        freeze(source, code)
        contract = {
            "schema_version": "strategy_family_candidate_contract_v2", "candidate_id": cid,
            "strategy_class": klass, "artifact_file": source.name, "artifact_sha256": sha(source),
            "generated_by": "governed_research_program_v1", "dispatch_owner": "observer_candidate_bridge",
            "research_program_id": PROGRAM, "hot_asset": PAIR, "market_type": "futures",
            "research_only": True, "live_forbidden": True, "deploy_forbidden": True,
            "dry_run_forbidden": True, "sample_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
            "economic_mechanism": "settled_funding_persistence_carry_vs_directional_risk",
            "hypothesis_id": cid, "knowledge_cutoff": "2026-09-09T05:50:00Z",
            "experiment_type": "PARAMETER", "independent_mechanism_increment": False,
            "parent_lineage": "existing_carry_funding_research_family",
            "fresh_reason": "Trade-level cashflow attribution and weekly holding replace fast-screen proxy conclusions; no independent-mechanism claim.",
            "data_requirements": {"execution_pairs": [PAIR], "timeframes": ["1h"],
                                  "startup_candle_count_1h": 240},
            "time_semantics": {"window": WINDOW, "closed_bar_only": True,
                               "settled_funding_availability_lag_hours": 1,
                               "missing_settlement": "reject_artifact_no_fill",
                               "funding_memory_hours_max": 7, "holding_hours": hold},
            "cost_model": COST,
        }
        path = DEST / f"{cid}.contract.json"
        freeze(path, contract)
        contracts[trial_id] = (contract, path, source, hold, mode)
        rows.append({"candidate_id": cid, "contract_path": str(path), "loadable_contract": True,
                     "market_type": "futures", "execution_asset": PAIR,
                     "stage": "GOVERNED_DEVELOPMENT_PROGRAM", "candidate_stage": "discovery"})
    metadata_result = ensure_contracts(rows, write=True)
    freeze(OUT / ("metadata_publication_" + digest(metadata_result)[:12] + ".json"), metadata_result)
    base = json.loads((ROOT / "09_configs/research_artifact_bindings_v1.json").read_text())
    templates = [b for b in base["bindings"] if b["binding_id"] == "n1-cross-asset-funding-price-20260831"]
    if len(templates) != 1:
        raise ValueError("verified_source_template_missing")
    trials, bindings = [], []
    for trial_id, mode, hold in VARIANTS:
        contract, path, source, hold, mode = contracts[trial_id]
        cid = contract["candidate_id"]
        metadata = lookup_deterministic_validator_metadata_contract(cid, sha(path))
        if not metadata:
            raise ValueError("metadata_not_published:" + cid)
        identity = {"candidate_id": cid, "execution_contract_sha256": metadata["execution_contract_sha256"],
                    "pair": PAIR, "pairs": [PAIR], "strategy_artifact_sha256": sha(source),
                    "strategy_contract_sha256": sha(path), "timeframe": "1h", "timerange": WINDOW}
        binding = copy.deepcopy(templates[0])
        binding.update(binding_id=cid, artifact_id=cid, candidate_id=cid,
                       research_identity=identity,
                       requested_window={"start_inclusive_ms": iso_ms("2026-03-15"),
                                         "end_exclusive_ms": iso_ms("2026-07-01"),
                                         "research_timerange": WINDOW, "startup_history_included": True})
        binding.pop("current_run_protection", None)
        # These are public raw market inputs, not the outcome artifacts that
        # happen to share an historical source directory name.
        published = publish_once(producer, binding)
        freeze(OUT / f"{trial_id}_artifact_publication_{digest(published)[:12]}.json", published)
        if published.get("status") not in {"PUBLISHED", "UNCHANGED"} or not published.get("latest"):
            raise ValueError("research_input_not_complete:" + str(published))
        spec = published["latest"]
        bindings.append(binding)
        p = {
            "strategy": contract["strategy_class"], "strategy_class": contract["strategy_class"],
            "strategy_file_name": source.name, "strategy_file_content": source.read_text(),
            "strategy_file_sha256": sha(source), "strategy_artifact_sha256": sha(source),
            "strategy_contract_sha256": sha(path), "strategy_artifact_id": cid, "candidate_id": cid,
            "candidate_contract_path": str(path), "candidate_stage": "discovery",
            "generated_by": "governed_research_program_v1", "task_family": "bnb_strategy_family_artifact_v1",
            "artifact_deploy_scope": "ephemeral_research_only", "pair": PAIR, "pairs": [PAIR],
            "hot_asset": PAIR, "execution_asset": PAIR, "data_pairs": [PAIR], "timeframe": "1h",
            "timerange": WINDOW, "market_type": "futures", "trading_mode": "futures",
            "margin_mode": "isolated", "exchange": "binanceusdm", "stake_currency": "USDT",
            "config_profile": "bnb_usdt_futures_public", "fee": COST["fee_per_side"],
            "slippage_assumption": COST["slippage_per_side"], "stress_slippage_assumption": COST["stress_slippage_per_side"],
            "stake_amount": 100, "max_open_trades": 1, "leverage": 1, "timeout_seconds": 1800,
            "initial_balance": 1000, "backtest_cache_policy": "none", "require_trade_cashflows": True,
            "cashflow_evidence_contract": {
                "schema": "cashflow_evidence_v1", "evidence_class": "development", "freqtrade_version": "2026.8",
                "market_type": "futures", "stake_currency": "USDT", "amount_semantics": "freqtrade_base_currency",
                "position_model": "single_entry_single_exit", "max_trades": 500,
                "fee_rate_per_leg": "0.0005", "slippage": {"open_rate": "0.0005", "close_rate": "0.0005"},
                "preregistered_stress": {"registration_id": PROGRAM, "open_slippage_rate": "0.001",
                                         "close_slippage_rate": "0.001", "additional_fee_rate": "0",
                                         "adverse_funding_rate_once": "0"}},
            "require_cashflow_worker_identity": {
                "version": "1.1.23.103",
                "package_hash": "ddf7e18f9dac61b83056b2d0bd3eccf60321dd57fc353a16c8d29348a32b7e36",
                "source_hash": "cb8cfb18e732b17cbeb85021fa313bb004a090eb7bb1c39519df1c8a156e72cb",
                "manifest_identity_hash": "8eaa90ca1ba9d39ca8b46f3088164ed54e0f4d52ae4670b5f4e803944897c23e"},
            "research_only": True, "live_forbidden": True, "deploy_forbidden": True, "dry_run_forbidden": True,
            "external_fetch_forbidden": True, "research_input_artifact": spec,
            "deterministic_validator_metadata": metadata, "execution_contract_sha256": metadata["execution_contract_sha256"],
            "data_fingerprint": spec["bundle_sha256"], "freqtrade_version": "2026.8",
            "economic_mechanism": contract["economic_mechanism"], "economic_hypothesis": contract["economic_mechanism"],
            "mechanism_family": "carry_funding", "edge_class": "carry_funding",
            "experiment_type": "PARAMETER", "cost_model": COST, "cost_model_version": COST["version"],
            "parameter_set": {"mode": mode, "holding_hours": hold},
            "knowledge_cutoff": contract["knowledge_cutoff"], "research_axis": "cashflow_attribution_development",
        }
        task = {"task_id": "root-ascent-20260909-" + trial_id + "-001", "task_type": "freqtrade_min_backtest",
                "target_node": "local-01", "priority": 96, "require_worker_version": "V1.1.23.103",
                "required_capabilities": ["freqtrade_structured_backtest", "freqtrade_trade_cashflow_evidence_v1"],
                "expected_evidence": ["freqtrade_min_backtest"], "params": p}
        task_path = DEST / f"{trial_id}.task.json"
        freeze(task_path, task)
        trial = {"trial_id": trial_id, "experiment_kind": "BASELINE" if mode == "baseline" else "MECHANISM_IMPROVEMENT",
                 "independent_mechanism_increment": False, "parent_lineage": contract["parent_lineage"],
                 "fresh_reason": contract["fresh_reason"], "task_payload_path": str(task_path.relative_to(ROOT)),
                 "task_payload_sha256": sha(task_path), "strategy_contract_path": str(path.relative_to(ROOT)),
                 "strategy_contract_sha256": sha(path),
                 "research_identity": {"mechanism": contract["economic_mechanism"], "information_source": "existing_public_ohlcv_mark_settled_funding",
                                       "intervention": {"mode": mode, "holding_hours": hold}, "window": WINDOW, "cost_model": COST},
                 "depends_on": [] if trial_id == "carry" else ["carry"] if trial_id == "baseline" else ["carry", "baseline"]}
        if trial_id in {"trend_guard", "longer_hold"}:
            trial["when"] = {"trial_id": "carry", "class": "PRICE_RISK_DOMINATES" if trial_id == "trend_guard" else "COST_OR_CARRY_DOMINATES"}
        trials.append(trial)
    program = {
        "schema_version": "governed_research_program_v1", "program_id": PROGRAM, "owner_contract": MISSION,
        "supersedes_unexecuted_spec": "carry-cashflow-development-20260909-v3",
        "supersede_reason": "Use the actual authenticated structured-backtest capability rather than confusing its task-type alias with a capability name; no research or cost change and no prior execution.",
        "created_at": (json.loads((DEST / "program.json").read_text())["created_at"]
                       if (DEST / "program.json").exists() else datetime.now(timezone.utc).isoformat()),
        "expires_at": "2026-09-12T05:50:00Z",
        "research_only": True, "no_real_funds": True, "no_automatic_promotion": True,
        "sample_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS", "cost_model": COST,
        "budget": {"max_executions": 3, "max_task_seconds": 1800, "worker_concurrency": 1,
                   "model_calls_for_execution": 0, "maximum_development_trials": 3},
        "success_criteria": "Reproducible native trade cashflows and control comparison, not a profit or promotion threshold.",
        "stop_conditions": ["budget consumed", "input integrity failure", "cashflow reconciliation failure", "authorization expired"],
        "selection_protocol": "Freeze all branches before first outcome; compare carry with unconditional short; choose exactly one attribution-driven branch.",
        "review_consumer": "Hermes existing research governance via research_program_state.json",
        "trials": trials,
    }
    freeze(DEST / "program.json", program)
    freeze(OUT / "source_binding_additions.json", bindings)
    freeze(OUT / "program_registry_candidate.json", {"schema_version": "governed_research_program_registry_v1",
           "programs": [{"enabled": True, "path": str((DEST / "program.json").relative_to(ROOT)), "sha256": sha(DEST / "program.json")} ]})
    print(json.dumps({"program_path": str(DEST / "program.json"), "sha256": sha(DEST / "program.json"),
                      "trials": len(trials), "dispatch": "NOT_ENABLED"}))


if __name__ == "__main__":
    build()
