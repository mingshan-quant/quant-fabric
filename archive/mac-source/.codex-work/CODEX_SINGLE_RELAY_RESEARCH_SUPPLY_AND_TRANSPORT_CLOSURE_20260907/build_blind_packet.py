#!/usr/bin/env python3
import hashlib
import json
import math
import secrets
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
SOURCE = ROOT / "14_ledgers/usdm_microstructure_1h.jsonl"
MEMORY = ROOT / "04_reports/strategy_family_candidate_engine_latest.json"
OUT = Path("/tmp/codex_single_relay_blind_payload.json")


def sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def quantile(values, fraction):
    ordered = sorted(values)
    if not ordered:
        return None
    position = (len(ordered) - 1) * fraction
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[low]
    return ordered[low] * (high - position) + ordered[high] * (position - low)


def describe(values):
    return {
        "count": len(values),
        "p10": round(quantile(values, 0.10), 8),
        "p50": round(quantile(values, 0.50), 8),
        "p90": round(quantile(values, 0.90), 8),
    }


rows = defaultdict(dict)
for line in SOURCE.read_text(encoding="utf-8").splitlines():
    try:
        item = json.loads(line)
    except json.JSONDecodeError:
        continue
    if item.get("event") != "usdm_microstructure_observation_v1":
        continue
    rows[(item["pair"], item["metric"])][int(item["timestamp_ms"])] = item

pairs = ["BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"]
metrics = ["basis", "open_interest", "taker_buy_sell"]
common = None
for pair in pairs:
    for metric in metrics:
        timestamps = set(rows[(pair, metric)])
        common = timestamps if common is None else common & timestamps
timestamps = sorted(common or [])
if len(timestamps) < 240:
    raise SystemExit("insufficient_aligned_microstructure_history")

features = defaultdict(list)
previous_oi = {}
for timestamp_ms in timestamps:
    basis = {}
    taker = {}
    oi = {}
    for pair in pairs:
        basis[pair] = float(rows[(pair, "basis")][timestamp_ms]["values"]["basisRate"])
        taker[pair] = math.log(float(rows[(pair, "taker_buy_sell")][timestamp_ms]["values"]["buySellRatio"]))
        oi[pair] = math.log(float(rows[(pair, "open_interest")][timestamp_ms]["values"]["sumOpenInterestValue"]))
    if previous_oi:
        features["bnb_relative_oi_log_change"].append(
            (oi[pairs[0]] - previous_oi[pairs[0]])
            - ((oi[pairs[1]] - previous_oi[pairs[1]]) + (oi[pairs[2]] - previous_oi[pairs[2]])) / 2
        )
    previous_oi = oi
    features["bnb_relative_basis_rate"].append(basis[pairs[0]] - (basis[pairs[1]] + basis[pairs[2]]) / 2)
    features["bnb_relative_log_taker_ratio"].append(taker[pairs[0]] - (taker[pairs[1]] + taker[pairs[2]]) / 2)
    features["cross_asset_taker_dispersion"].append(max(taker.values()) - min(taker.values()))
    features["cross_asset_basis_dispersion"].append(max(basis.values()) - min(basis.values()))

memory = json.loads(MEMORY.read_text(encoding="utf-8"))
observed = []
for card in memory.get("candidates", []):
    if str(card.get("stage") or "").startswith("COLD_ARCHIVE"):
        observed.append({
            "candidate_id": card.get("candidate_id"),
            "family_axis": card.get("family_axis"),
            "semantic_lineage_sha256": card.get("semantic_lineage_sha256") or "",
            "baseline_lineage_sha256": card.get("baseline_lineage_sha256") or "",
            "terminal_stage": card.get("stage"),
        })

observed_hashes = sorted({
    value
    for item in observed
    for value in (
        item.get("semantic_lineage_sha256"),
        item.get("baseline_lineage_sha256"),
    )
    if value
})
observed_families = sorted({
    str(item.get("family_axis") or item.get("candidate_id") or "")
    for item in observed
    if item.get("family_axis") or item.get("candidate_id")
})

source_sha = sha256_bytes(SOURCE.read_bytes())
feature_summary = {key: describe(value) for key, value in sorted(features.items())}
artifact = {
    "schema_version": "v81_outcome_blind_market_packet_v2",
    "source_artifact_sha256": source_sha,
    "asset": "BNB/USDT:USDT relative to BTC/USDT:USDT and ETH/USDT:USDT",
    "source_path_role": "hub_append_only_research_input_ledger",
    "source_identity": "binance_usdm_public_1h_basis_open_interest_taker_buy_sell",
    "assets": pairs,
    "market_type": "Binance USDT-M perpetual public historical research input",
    "event_time_semantics": "hour bucket start in UTC milliseconds",
    "availability_semantics": "only observations acquired by Hub before task creation; no post-event outcome fields",
    "first_timestamp_ms": timestamps[0],
    "last_timestamp_ms": timestamps[-1],
    "observed_at_utc": datetime.now(timezone.utc).isoformat(),
    "aligned_complete_hours": len(timestamps),
    "duplicate_policy": "observation_id and pair/metric/timestamp unique; intersection alignment only",
    "missing_policy": "exclude non-common timestamps; no fill or interpolation",
    "feature_semantics": "contemporaneous or backward-looking transforms only; descriptive statistics contain no forward returns",
    "visible_summary": {
        "window_event_count": len(timestamps),
        "summary_contract": "descriptive statistics over aligned point-in-time inputs only; no returns or labels",
        "operators": {
            "cross_asset_positioning_dispersion_rotation": {
                "event_count": len(timestamps) - 1,
                "feature_summary": {
                    "cross_asset_taker_dispersion": feature_summary["cross_asset_taker_dispersion"],
                    "bnb_relative_oi_log_change": feature_summary["bnb_relative_oi_log_change"],
                },
            },
            "basis_flow_disagreement_resolution": {
                "event_count": len(timestamps) - 1,
                "feature_summary": {
                    "bnb_relative_basis_rate": feature_summary["bnb_relative_basis_rate"],
                    "bnb_relative_log_taker_ratio": feature_summary["bnb_relative_log_taker_ratio"],
                    "bnb_relative_oi_log_change": feature_summary["bnb_relative_oi_log_change"],
                },
            },
            "cross_asset_crowding_dispersion_persistence": {
                "event_count": len(timestamps),
                "feature_summary": {
                    "cross_asset_basis_dispersion": feature_summary["cross_asset_basis_dispersion"],
                    "cross_asset_taker_dispersion": feature_summary["cross_asset_taker_dispersion"],
                },
            },
        },
    },
    "observed_terminal_lineage_set_sha256": sha256_bytes(
        json.dumps(observed_hashes, separators=(",", ":")).encode()
    ),
    "observed_terminal_family_axes": observed_families,
    "observed_terminal_count": len(observed),
    "not_to_retest_policy": "terminal lineages are context for semantic exclusion; renames, asset/parameter/window variants, and replications are not independent",
    "discovery_only_not_trading_evidence": True,
}
artifact_sha = sha256_bytes(json.dumps(artifact, sort_keys=True, separators=(",", ":")).encode())
nonce = secrets.token_hex(16)
escrow_sha = sha256_bytes((artifact_sha + ":validation_outcomes_intentionally_absent").encode())
operators = [
    {
        "operator_id": "cross_asset_positioning_dispersion_rotation",
        "economic_axis": "relative positioning dispersion and capital rotation",
        "trigger": "joint extreme in cross-asset taker dispersion and BNB-relative OI change, using only lagged/current features",
    },
    {
        "operator_id": "basis_flow_disagreement_resolution",
        "economic_axis": "inventory absorption under disagreement between relative basis and aggressive flow",
        "trigger": "BNB relative basis and relative taker flow have opposite extreme signs with nonzero relative OI change",
    },
    {
        "operator_id": "cross_asset_crowding_dispersion_persistence",
        "economic_axis": "persistence or reversal after simultaneous basis and taker-flow cross-sectional dispersion",
        "trigger": "both cross-asset basis dispersion and taker dispersion are elevated without using future outcomes",
    },
]
params = {
    "protocol": "v81_blind_hypothesis_v1",
    "research_request": (
        "Select at most one genuinely independent, falsifiable mechanism from the bounded operators. "
        "Compare it against observed_terminal_lineages and abstain if it is merely a rename, replication, parameter/asset/window variant, "
        "or if the descriptive input is insufficient. Specify an outcome-blind minimum deterministic experiment, costs, data requirements, "
        "and stop conditions. Do not claim profitability or validation."
    ),
    "input_artifact": artifact,
    "challenge_nonce": nonce,
    "allowed_operators": operators,
    "allowed_responses": ["continuation", "reversal", "conditional_either"],
    "allowed_horizons_hours": [1, 4, 12, 24],
    "validation_escrow_sha256": escrow_sha,
    "expected_release_tag": "dsh-v0.1.2-rc.1",
    "task_source": "codex_single_relay_clean_context_blind_supply_20260907",
    "research_only": True,
    "trading_forbidden": True,
    "live_forbidden": True,
    "deploy_forbidden": True,
    "dry_run_forbidden": True,
    "activation_scope": "research_only",
    "authorization_scope": "research_only_no_live_no_deploy",
    "input_packet_sha256": artifact_sha,
}
task = {
    "task_id": "codex-single-relay-blind-supply-20260907-003",
    "task_type": "deepseek_harness_blind_hypothesis",
    "target_node": "local-01",
    "priority": 96,
    "require_worker_version": "V1.1.23.94",
    "required_capabilities": [
        "deepseek_harness_blind_hypothesis_v1123_74",
        "deepseek_harness_hypothesis_contract_v2_v1123_74",
        "deepseek_harness_outcome_blind_input_gate_v1123_74",
        "deepseek_harness_compact_blind_packet_v1123_75",
        "deepseek_harness_compact_blind_packet_handler_v1123_77",
        "deepseek_harness_batch_safe_blind_prompt_v1123_78",
        "deepseek_harness_full_stdout_json_capture_v1123_79",
        "deepseek_harness_full_probe_envelope_capture_v1123_81"
    ],
    "params": params,
    "expected_evidence": [
        "outcome_blind_guard",
        "validation_escrow_sha256",
        "hypothesis_contract_sha256",
        "model_response",
        "usage",
        "model_usage_observable",
    ],
    "live_forbidden": True,
    "deploy_forbidden": True,
    "task_risk_class": "RESEARCH_EXECUTION",
    "created_at": datetime.now(timezone.utc).isoformat(),
}
OUT.write_text(json.dumps([task], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({
    "output": str(OUT),
    "source_sha256": source_sha,
    "input_packet_sha256": artifact_sha,
    "aligned_complete_hours": len(timestamps),
    "first_timestamp_ms": timestamps[0],
    "last_timestamp_ms": timestamps[-1],
    "observed_terminal_count": len(observed),
}, ensure_ascii=False))
