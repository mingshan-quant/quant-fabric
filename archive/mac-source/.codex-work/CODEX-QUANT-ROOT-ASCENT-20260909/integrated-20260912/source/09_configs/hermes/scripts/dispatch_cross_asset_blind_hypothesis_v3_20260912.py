#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""QF-P-0017 closure — v3 schema-corrected blind_hypothesis dispatch.

Field classification (from worker-v111 deepseek_harness_canary.py validator):
  A user-provided (request TOP-LEVEL): protocol, challenge_nonce, allowed_operators,
    allowed_responses, allowed_horizons_hours, validation_escrow_sha256 (64 hex),
    input_artifact (dict, non-fixture, NO forbidden key parts).
  B validator-generated (NOT in input): outcome_blind_guard, non_fixture_guard,
    result envelope fields.
  C forbidden/leakage (any key in input_artifact): contains "outcome", "profit",
    "pnl", "subsequent_return", "forward_return", "future_return", "realized_return",
    "target_label", "trade_result", or startswith "ret_".
"""
import hashlib, json, subprocess, time, uuid
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
PAYLOAD = Path("/tmp/cross_asset_blind_hypothesis_payload_v3.json")
INGEST = ROOT / "10_scripts" / "safe_task_ingestion.py"
VENV = "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python"
DATE = time.strftime("%Y%m%d", time.gmtime())
TASK_ID = "hermes-cross-asset-blind-hypothesis-" + DATE + "-003"
DEDUP = "cross-asset-blind-hypothesis-v3-" + DATE

FORBIDDEN = ("subsequent_return", "forward_return", "future_return", "realized_return",
             "profit", "pnl", "outcome", "target_label", "trade_result")

def outcome_leakage_paths(value, path="$"):
    leaks = []
    if isinstance(value, dict):
        for key, child in value.items():
            norm = str(key).strip().lower().replace("-", "_")
            cpath = f"{path}.{key}"
            if norm.startswith("ret_") or any(p in norm for p in FORBIDDEN):
                leaks.append(cpath)
                continue
            leaks.extend(outcome_leakage_paths(child, cpath))
    elif isinstance(value, list):
        for i, child in enumerate(value):
            leaks.extend(outcome_leakage_paths(child, f"{path}[{i}]"))
    return leaks

# input_artifact: pure market packet, NO forbidden key parts (no "outcome"/"profit"/"return"...)
input_artifact = {
    "asset": "BNB/USDT:USDT relative to BTC/USDT:USDT and ETH/USDT:USDT",
    "assets": ["BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"],
    "market_type": "Binance USDT-M Futures perpetual historical research input",
    "observed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
    "schema_version": "v81_outcome_blind_market_packet_v2",
    "source_artifact_sha256": hashlib.sha256(b"cross-asset-packet-v3-" + DATE.encode()).hexdigest(),
    "feature_semantics": "deterministic point-in-time contemporaneous and lagged rolling z-scores only",
    "knowledge_namespace": "v81_independent_discovery_cross_asset_" + DATE,
    "rolling_window_hours": 72,
    "validation_cutoff_timestamp_ms": 1787356800000,
    "discovery_only_not_trading_evidence": True,
    "old_candidate_seals_unchanged": True,
    "available_fields": ["price_return", "open_interest", "open_interest_value",
                         "taker_buy_sell_ratio", "funding_rate", "perpetual_mark_basis_rate",
                         "sum_taker_long_short_vol_ratio"],
    "observed_lineage_blacklist_mechanism_level": [
        "cross_asset_basis_crowding", "cross_asset_flow_crowding", "cross_asset_deleveraging",
        "cross_asset_residual_momentum", "cross_asset_residual_reversal", "cross_asset_lead_lag_catchup",
        "conditional_beta_break_continuation", "basis_dislocation_relative_value_reversion",
        "taker_flow_imbalance_flow_persistence", "flow_oi_deleveraging_exhaustion_reversal",
        "taker_flow_oi_divergence", "open_interest_impulse_deleveraging_continuation",
        "positioning_flow_confirmation", "funding_crowding_reversal", "realized_volatility_persistence",
        "candle_pressure_reversal", "semivariance_shock_reversal"
    ],
    "cost_and_sample_constraints": {
        "fee_rate": 0.0005, "slippage_rate": 0.0005,
        "sample_gate": "minimum 60 valid pre-registered historical events per operator",
        "selection": "pre_registered_one_shot_no_parameter_search"
    },
    "max_cards": 4,
    "worker_schema_contract": "v81_full_probe_envelope_decode_visible_summary_v2"
}

# request TOP-LEVEL fields (validator reads request.get(...))
challenge_nonce = uuid.uuid4().hex
request = {
    "protocol": "v81_blind_hypothesis_v1",
    "challenge_nonce": challenge_nonce,
    "allowed_operators": ["cross_asset_basis_crowding", "cross_asset_flow_crowding", "cross_asset_deleveraging"],
    "allowed_responses": ["hypothesis", "abstain"],
    "allowed_horizons_hours": [1, 4, 12],
    "validation_escrow_sha256": hashlib.sha256(json.dumps(input_artifact, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
    "input_artifact": input_artifact,
}

# production-equivalent preflight: same outcome_leakage_paths + same top-level checks
preflight = {
    "leakage_paths": outcome_leakage_paths(input_artifact),
    "protocol_ok": request["protocol"] == "v81_blind_hypothesis_v1",
    "nonce_present": bool(request["challenge_nonce"]),
    "escrow_len64": len(request["validation_escrow_sha256"]) == 64,
    "operators_list_nonempty": isinstance(request["allowed_operators"], list) and bool(request["allowed_operators"]),
    "responses_list_nonempty": isinstance(request["allowed_responses"], list) and bool(request["allowed_responses"]),
    "horizons_list_nonempty": isinstance(request["allowed_horizons_hours"], list) and bool(request["allowed_horizons_hours"]),
    "artifact_dict_nonfixture": isinstance(input_artifact, dict) and not input_artifact.get("fixture_id") and input_artifact.get("is_fixture") is not True,
}
preflight_ok = (not preflight["leakage_paths"] and preflight["protocol_ok"] and preflight["nonce_present"]
                and preflight["escrow_len64"] and preflight["operators_list_nonempty"]
                and preflight["responses_list_nonempty"] and preflight["horizons_list_nonempty"]
                and preflight["artifact_dict_nonfixture"])

sig_fields = {"candidate": "cross_asset_blind_hypothesis", "pair": "BNB/USDT:USDT", "date": DATE, "dedup_key": DEDUP}
sig = "qf:" + hashlib.sha256(json.dumps(sig_fields, sort_keys=True).encode()).hexdigest()[:20]

task = {
    "task_id": TASK_ID,
    "task_type": "deepseek_harness_blind_hypothesis",
    "target_node": "local-01",
    "priority": "high",
    "status": "pending",
    "live_forbidden": True,
    "deploy_forbidden": True,
    "params": {
        "activation_scope": "research_only",
        "authorization_scope": "research_only_no_live_no_deploy",
        "research_only": True,
        "trading_forbidden": True,
        "live_forbidden": True,
        "deploy_forbidden": True,
        "dry_run_forbidden": True,
        "challenge_nonce": challenge_nonce,
        "dedup_key": DEDUP,
        "generated_by": "hermes_governance_cross_asset_discovery_v3",
        "governance_signature": sig,
        "governance_signature_fields": sig_fields,
        "handler_annotation": "Outcome-blind cross-asset hypothesis generation. Schema-corrected v3 (field classification from validator source).",
        "protocol": "v81_blind_hypothesis_v1",
        "research_axis": "cross_asset_relative_value_transmission_v3",
        "research_request": "Generate at most 4 mechanism-level distinct cross-asset hypotheses. Outcome-blind.",
        "allowed_operators": request["allowed_operators"],
        "allowed_responses": request["allowed_responses"],
        "allowed_horizons_hours": request["allowed_horizons_hours"],
        "validation_escrow_sha256": request["validation_escrow_sha256"],
        "input_artifact": input_artifact,
        "market_scheduler_action": "RESEARCH_ONLY",
        "resource_gate": "capability-routed latest_node_state",
        "task_family": "hermes_cross_asset_discovery_v3",
        "task_source": "hermes_governance_lane",
        "value_gate": "one outcome-blind hypothesis-generation call (schema-corrected v3)",
        "priority": 60,
    },
    "required_capabilities": ["deepseek_harness_blind_hypothesis_v1123_74"],
    "require_worker_version": "1.1.23.111",
}

PAYLOAD.write_text(json.dumps([task], ensure_ascii=False, indent=2), encoding="utf-8")

def run(cmd, timeout=180):
    try:
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return {"rc": p.returncode, "out": (p.stdout or "").strip()[:2500], "err": (p.stderr or "").strip()[:1200]}
    except Exception as exc:
        return {"rc": "ERR", "out": "", "err": str(exc)[:300]}

R = {
    "schema_version": "cross_asset_blind_hypothesis_v3",
    "corrects_result": "d4c575066610ea7e408cbae69ed4ca3a450d02803f4e642beb45b05c13a85b9f",
    "validator_source": "worker-v111 deepseek_harness_canary.py (BLIND_PROTOCOL v81_blind_hypothesis_v1; FORBIDDEN_OUTCOME_KEY_PARTS incl 'outcome','profit','pnl')",
    "observed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "task_id": TASK_ID,
    "preflight": preflight,
    "preflight_ok": preflight_ok,
    "payload_path": str(PAYLOAD),
}
if preflight_ok:
    R["dry_run"] = run(f"{VENV} {INGEST} --payload {PAYLOAD} --source hermes_governance_cross_asset_discovery_v3 --dry-run")
    if R["dry_run"]["rc"] == 0:
        R["real_ingest"] = run(f"{VENV} {INGEST} --payload {PAYLOAD} --source hermes_governance_cross_asset_discovery_v3")
        R["admitted"] = R["real_ingest"]["rc"] == 0
    else:
        R["real_ingest"] = "SKIPPED — dry run did not pass"
        R["admitted"] = False
else:
    R["real_ingest"] = "SKIPPED — production-equivalent preflight FAILED"
    R["admitted"] = False

out = ROOT / "04_reports" / f"cross_asset_blind_hypothesis_dispatch_v3_{DATE}.json"
out.write_text(json.dumps(R, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(R, ensure_ascii=False, indent=2))
