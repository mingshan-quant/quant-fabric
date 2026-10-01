"""Build isolated, machine-ready inputs. Never publish or allocate a program."""
import ast
import copy
import json
from pathlib import Path

from artifact_rebind import canonical, digest, rebind, sha

HERE = Path(__file__).resolve().parent
SNAP = HERE / "snapshot"
OUT = HERE / "package"
PROGRAM_ID = "economic-loop-btc-turnover-20260919"
REL = Path("11_packages/research_programs") / PROGRAM_ID
SAMPLE = "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS"
PARENT = "observer-organ-bnb_strategy_family_-btc_usdt_usd-20260915-lay074207"
WINDOW = "20250601-20260712"
CREATED = "2026-09-19T16:03:11.560455+00:00"
BASE_MANIFEST = "qf_research_artifact_backtest-data-btc-basis-20260915_v1.json"
BASE_BUNDLE_SHA = "f6b8116b9e24a78a956013d2822820bd81fa453bd286cb71e6966aaeadcb8ff2"
COST = {"fee_per_side": 0.0005, "slippage_per_side": 0.0005,
        "stress_slippage_per_side": 0.001, "funding": "native_actual_settlements_signed",
        "stake_amount_usdt": 100.0, "leverage": 1.0,
        "version": "actual-notional-fee-funding-slippage-v1"}
TRIALS = [
    ("throttle12", "QFBTCBasisThrottle12", None,
     "Retain only the first qualifying basis entry after 12h since the preceding accepted signal; no trade-return selection."),
    ("hold6", "QFBTCBasisThrottle12Hold6", "COST_OR_CARRY_DOMINATES",
     "Retain throttle12 entries; defer basis-normalization exit until trade age >=6h; parent stoploss and ROI remain active."),
    ("trend24", "QFBTCBasisThrottle12Trend", "PRICE_RISK_DOMINATES",
     "Retain throttle12 slots; keep longs only if previous close > previous 24h mean and shorts only if below; rejected slots still consume the shared signal calendar."),
]


def load(path):
    return json.loads(path.read_text())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode()
    path.write_bytes(raw)
    return sha(raw)


def build():
    history = load(HERE / "development-read.json")
    parent_task = history["tasks"][PARENT]
    parent_params = parent_task["params"]
    parent_result = history["results"][PARENT][0]
    base = parent_params["strategy_file_content"]
    assert sha(base.encode()) == parent_params["strategy_file_sha256"]
    extension = (HERE / "strategy_extension.py.txt").read_text()
    nodes = {n.name: ast.get_source_segment(extension, n) for n in ast.parse(extension).body}
    worker = load(HERE / "current-read.json")["worker"]
    identity = {"version": worker["worker_version"], "source_hash": worker["runtime_source_hash"],
                "package_hash": worker["package_hash"], "manifest_identity_hash": worker["manifest_identity_hash"]}
    assert identity["version"] == "1.1.23.120"
    old_manifest_raw = (SNAP / "11_packages/research_artifacts" / BASE_MANIFEST).read_bytes()
    assert sha(old_manifest_raw) == parent_params["research_input_artifact"]["manifest_sha256"]
    old_raw = (SNAP / "11_packages/research_artifacts" / BASE_MANIFEST.replace(".json", ".zip")).read_bytes()
    metadata = parent_params["deterministic_validator_metadata"]
    metadata_raw = (SNAP / "11_packages" / metadata["bundle_filename"]).read_bytes()
    assert sha(metadata_raw) == metadata["bundle_sha256"]
    (OUT / "11_packages").mkdir(parents=True, exist_ok=True)
    (OUT / "11_packages" / metadata["bundle_filename"]).write_bytes(metadata_raw)
    program_dir = OUT / REL
    program_dir.mkdir(parents=True, exist_ok=True)
    (program_dir / "parent-source.received.py").write_text(base)
    trials, source_cards = [], []
    for tid, strategy, when in ((r[0], r[1], r[2]) for r in TRIALS):
        intervention = next(r[3] for r in TRIALS if r[0] == tid)
        candidate_id = PROGRAM_ID + "-" + tid
        selected = ["qf_entry_throttle_ms", "QFBTCBasisThrottle12"]
        if strategy != "QFBTCBasisThrottle12":
            selected.append(strategy)
        source = base.rstrip() + "\n\n\n" + "\n\n\n".join(nodes[n] for n in selected) + "\n"
        source_sha = sha(source.encode())
        (program_dir / (strategy + ".py")).write_text(source)
        semantics = {"mechanism": "basis_dislocation_relative_value_reversion",
            "information_source": "retained_BTC_ohlcv_mark_and_actual_settled_funding",
            "intervention": {"entry_gap_hours": 12, "variant": tid, "definition": intervention},
            "window": WINDOW, "cost_model": COST,
            "data_member_sha256": {c["component"]: c["sha256"] for c in json.loads(old_manifest_raw)["components"]},
            "sample_class": SAMPLE}
        parent_lineage = parent_params["mechanism_lineage_id"] if tid == "throttle12" else PROGRAM_ID + "-throttle12"
        contract = {"schema_version": "strategy_family_candidate_contract_v2",
            "candidate_id": candidate_id, "hypothesis_id": candidate_id,
            "artifact_file": strategy + ".py", "artifact_sha256": source_sha,
            "strategy_class": strategy, "generated_by": "governed_research_program_v1",
            "research_program_id": PROGRAM_ID, "dispatch_owner": "observer_candidate_bridge",
            "research_only": True, "no_real_funds": True, "live_forbidden": True,
            "dry_run_forbidden": True, "deploy_forbidden": True,
            "artifact_deploy_scope": "ephemeral_research_only", "sample_class": SAMPLE,
            "experiment_type": "PARAMETER", "independent_mechanism_increment": False,
            "economic_mechanism": semantics["mechanism"], "fresh_reason": intervention,
            "parent_lineage": parent_lineage, "parent_candidate_ids": [parent_params["candidate_id"]],
            "mechanism_family_lineage_sha256": parent_params["mechanism_family_lineage_sha256"],
            "mechanism_lineage_id": parent_params["mechanism_lineage_id"],
            "research_identity": semantics, "research_semantic_sha256": digest(semantics),
            "execution_asset": "BTC/USDT:USDT", "hot_asset": "BTC/USDT:USDT",
            "market_type": "futures", "timeframe": "1h", "cost_model": COST,
            "fee": 0.0005, "slippage_assumption": 0.0005, "stake_amount": 100,
            "max_open_trades": 1, "knowledge_cutoff": "20260711",
            "data_requirements": {"execution_pairs": ["BTC/USDT:USDT"],
                "data_pairs": ["BTC/USDT:USDT"], "timeframes": ["1h"],
                "startup_candle_count_1h": 240, "required_components": ["ohlcv", "mark", "funding"]},
            "time_semantics": {"window": WINDOW, "signal_spacing_hours": 12,
                "basis_inputs": "completed prior futures/mark closes with historical rolling baseline",
                "availability": "parent closed-bar behavior; next-bar native Freqtrade entry",
                "hold6_limit": "normalization exit only; original ROI/stoploss can exit sooner" if tid == "hold6" else None},
            "source_provenance": {"type": "model_authored_development_hypothesis_from_existing_code_and_failure",
                "external_literature_claimed": False, "parent_task_id": PARENT,
                "parent_result_details_sha256": parent_result["details_hash"],
                "parent_source_sha256": sha(base.encode()),
                "source_bundle_sha256": BASE_BUNDLE_SHA,
                "exposed_before_design": True, "new_independent_evidence": False},
            "gates": {"discovery": {"minimum_trades": 20, "minimum_net_pnl": 0.0,
                "minimum_profit_factor": 1.05, "minimum_slippage_stress_net": 0.0,
                "maximum_drawdown": 0.15, "maximum_unknown_exit_ratio": 0.05}},
            "no_automatic_promotion": True}
        contract_file = candidate_id + ".contract.json"
        contract_sha = write(program_dir / contract_file, contract)
        execution = copy.deepcopy(metadata)
        execution.update(candidate_id=candidate_id, strategy_contract_sha256=contract_sha)
        execution.pop("execution_contract_sha256")
        execution["execution_contract_sha256"] = digest(execution)
        artifact_identity = {"candidate_id": candidate_id, "strategy_artifact_sha256": source_sha,
            "strategy_contract_sha256": contract_sha,
            "execution_contract_sha256": execution["execution_contract_sha256"],
            "pair": "BTC/USDT:USDT", "pairs": ["BTC/USDT:USDT"], "timeframe": "1h", "timerange": WINDOW}
        manifest_raw, bundle_raw, artifact = rebind(old_raw, old_manifest_raw, BASE_BUNDLE_SHA,
                                                  artifact_identity, candidate_id, CREATED)
        artifacts_dir = OUT / "11_packages/research_artifacts"
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        for url_key, body in (("manifest_url", manifest_raw), ("bundle_url", bundle_raw)):
            (artifacts_dir / artifact[url_key].rsplit("/", 1)[1]).write_bytes(body)
        cashflow = load(SNAP / "11_packages/research_programs/carry-cashflow-development-20260909-v10/calendar_control.task.json")["params"]["cashflow_evidence_contract"]
        cashflow["max_trades"] = 1000
        cashflow["preregistered_stress"]["registration_id"] = candidate_id
        p = {"generated_by": "governed_research_program_v1", "research_only": True,
            "live_forbidden": True, "dry_run_forbidden": True, "deploy_forbidden": True,
            "external_fetch_forbidden": True, "auto_download_missing_data": False,
            "candidate_stage": "discovery", "evidence_authority_class": SAMPLE,
            "experiment_type": "PARAMETER", "independent_mechanism_increment": False,
            "candidate_contract_path": "/opt/quant-fabric/" + str(REL / contract_file),
            "strategy": strategy, "strategy_class": strategy, "strategy_artifact_id": candidate_id,
            "strategy_file_name": strategy + ".py", "strategy_file_content": source,
            "strategy_file_sha256": source_sha, **artifact_identity,
            "require_trade_cashflows": True, "require_native_execution_contract_v1": True,
            "require_cashflow_worker_identity": identity, "cashflow_evidence_contract": cashflow,
            "deterministic_validator_metadata": execution, "research_input_artifact": artifact,
            "required_components": ["ohlcv", "mark", "funding"],
            "data_fingerprint": digest(semantics["data_member_sha256"]),
            "data_pairs": ["BTC/USDT:USDT"], "feature_sidecars": [],
            "informative_pairs": [{"pair": "BTC/USDT:USDT", "timeframe": "1h", "candle_type": "mark"}],
            "data_requirements": contract["data_requirements"],
            "historical_ranges": {"1h": {"start_date": "2025-05-22", "end_date": "20260711"}},
            "config_profile": "bnb_usdt_futures_public", "market_type": "futures", "trading_mode": "futures",
            "exchange": "binanceusdm", "margin_mode": "isolated", "leverage": 1,
            "stake_amount": 100, "stake_currency": "USDT", "initial_balance": 10000,
            "max_open_trades": 1, "fee": 0.0005, "slippage_assumption": 0.0005,
            "stress_slippage_assumption": 0.001, "cost_model": COST,
            "cost_model_version": COST["version"], "freqtrade_version": "2026.8",
            "parameter_set": semantics["intervention"], "backtest_cache_policy": "none",
            "timeout_seconds": 1800, "artifact_deploy_scope": "ephemeral_research_only",
            "task_family": "bnb_strategy_family_artifact_v1", "research_axis": "cashflow_attribution_development",
            "hot_asset": "BTC/USDT:USDT", "execution_asset": "BTC/USDT:USDT",
            "economic_hypothesis": intervention, "economic_mechanism": semantics["mechanism"],
            "mechanism_family": semantics["mechanism"], "edge_class": "asset_specific_alpha",
            "knowledge_cutoff": "20260711", "parent_lineage": parent_lineage,
            "mechanism_family_lineage_sha256": parent_params["mechanism_family_lineage_sha256"],
            "mechanism_lineage_id": parent_params["mechanism_lineage_id"],
            "outcome_exposure": contract["source_provenance"]}
        task = {"task_id": candidate_id + "-001", "task_type": "freqtrade_min_backtest",
            "target_node": "local-01", "priority": 96, "require_worker_version": "V1.1.23.120",
            "required_capabilities": ["freqtrade_structured_backtest", "freqtrade_trade_cashflow_evidence_v1",
                "freqtrade_native_execution_conformance_v1123_108", "research_artifact_compact_workspace_v1",
                "freqtrade_offline_research_artifact_v1123_85"],
            "expected_evidence": ["freqtrade_min_backtest"], "params": p}
        task_file = tid + ".task.json"
        task_sha = write(program_dir / task_file, task)
        trial = {"trial_id": tid, "depends_on": ["throttle12"] if when else [],
            "experiment_kind": "MECHANISM_IMPROVEMENT", "parent_lineage": parent_lineage,
            "fresh_reason": intervention, "independent_mechanism_increment": False,
            "research_identity": semantics, "strategy_contract_path": str(REL / contract_file),
            "strategy_contract_sha256": contract_sha, "task_payload_path": str(REL / task_file),
            "task_payload_sha256": task_sha}
        if when:
            trial["when"] = {"trial_id": "throttle12", "class": when}
        trials.append(trial)
        source_cards.append({"trial_id": tid, "source": contract["source_provenance"],
                             "semantic_sha256": digest(semantics), "artifact_sha256": source_sha,
                             "intervention": intervention, "parent_lineage": parent_lineage})
    fragment = {"schema_version": "governed_research_program_v1", "program_id": PROGRAM_ID,
        "owner_contract": "CODEX-QUANT-ROOT-ASCENT-20260909", "research_only": True,
        "no_real_funds": True, "no_automatic_promotion": True, "sample_class": SAMPLE,
        "budget": {"max_executions": 3, "max_task_seconds": 1800}, "cost_model": COST,
        "transport_retry_policy": {"schema_version": "pre_execution_transport_retry_v1",
                                   "max_retries_per_trial": 1, "cooldown_seconds": 120},
        "review_consumer": "Hermes existing governed research result consumer",
        "trials": trials}
    write(program_dir / "trials.json", trials)
    write(HERE / "program.fragment.json", fragment)
    write(HERE / "source-cards.json", source_cards)
    write(HERE / "integration.json", {"status": "BUILDER_INPUTS_READY_NOT_REGISTERED",
        "program_id": PROGRAM_ID, "program_fragment": "program.fragment.json", "package_root": "package",
        "main_required_fields": ["new_batch_authority", "new_allocation", "expires_at", "effective_program_hash"],
        "old_grant_reuse_forbidden": True,
        "automatic_economic_retry": False,
        "pre_execution_transport_retry_only": True,
        "external_paid_calls": 0, "model_api_calls": 0, "market_source_requests": 0,
        "economic_executions_by_this_builder": 0, "worker_claims_by_this_builder": 0,
        "controller_patch_required_for_these_two_existing_branches": False,
        "max_new_attempts_requested": 3, "maximum_economic_trials": 2,
        "concurrency": 1, "main_publication_pending": True,
        "worker_identity_snapshot": identity, "worker_snapshot_at": worker["timestamp"],
        "parent_result_details_sha256": parent_result["details_hash"],
        "parent_source_sha256": sha(base.encode()), "preserved_market_bundle_sha256": BASE_BUNDLE_SHA,
        "acceptance": "BUILDER_TESTS_ONLY_NOT_INDEPENDENT_ACCEPTANCE"})
    manifest = [{"path": str(p.relative_to(OUT)), "sha256": sha(p.read_bytes()), "bytes": p.stat().st_size}
                for p in sorted(OUT.rglob("*")) if p.is_file()]
    write(HERE / "package-manifest.json", manifest)
    print(json.dumps({"program_id": PROGRAM_ID, "files": len(manifest), "trials": [t["trial_id"] for t in trials],
                      "max_new_attempts_requested": 3, "economic_executions": 0}))


if __name__ == "__main__":
    build()
