"""Offline frozen-input assembler. Quality-only; never calculate real cashflows."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
PAIRED = HERE.parent
MISSION = PAIRED.parents[1]
SOURCE = MISSION / "continuation-20260913/research/preparation-successor"
HELPERS = MISSION / "continuation-20260913/publication113/worker-v113"
METADATA = MISSION / ("storage/initial-balance-audit/prospective-program/builder-v1/"
                      "activation/followup-v4/inputs/11_packages/"
                      "validator_metadata_bundle_v1_32c4a0b848a131d68ee6ce293f681dc2d63568a5f778e74da5e12cbf8d4dcbae.json")
sys.path[:0] = [str(PAIRED), str(HELPERS)]
import qf_paired_calibration as core

CORE_SHA = "324c02b1a488a9b5b4752037b784a0ec8da66f3779a2db6491587cc45efcb17f"
HELPER_SHA = "9b33a43e351e6c1674eb9da58e8cf50de32d496cd8d0ad47d1a3d2e17251bd6e"
MANIFEST_SHA = "c247f7df2f80459a13b37f43227f1216f5292c4a1b0b4fcf23c9f5e261065b79"
METADATA_SHA = "32c4a0b848a131d68ee6ce293f681dc2d63568a5f778e74da5e12cbf8d4dcbae"
SPEC_SHA = "014480a0d986a4d211b39cfb8bec1b2ed73340c3a3d2ba07cf6b317a8e67644e"
SCHEDULE_SHA = "0494c6badd71a8cf49574c1e3739c0e61f646836a953bab0409eac61b3529e1d"
SEMANTIC_SHA = "620b42b9e73a15f4e20c6219da2e7c3e59b9a58c3e3e87b55a58b8adc1c7cbab"
GUARD_SHA = "a15d34a733b5f066321ecba1f73ccb170f1a8b4a506c6241b77321eb306fd353"
PAIRS = ["BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"]
HOUR = 3600000


def require(ok, code):
    if not ok:
        raise ValueError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def dump(value):
    return core.canonical_bytes(value)


def read(path, expected=None, limit=2 * 1024 * 1024):
    require(not path.is_symlink() and path.is_file(), "regular_source_required:" + path.name)
    require(path.stat().st_size <= limit, "source_bound:" + path.name)
    raw = path.read_bytes()
    require(expected is None or sha(raw) == expected, "source_hash_mismatch:" + path.name)
    return raw


def parse(raw):
    return core._parse(raw, 2 * 1024 * 1024, time.monotonic() + 30)


def artifact(raw):
    return {"sha256": sha(raw), "content": raw.decode("utf-8")}


def ref(path, raw, role):
    return {"path": str(path.relative_to(MISSION)), "sha256": sha(raw), "bytes": len(raw), "role": role}


def utc_ms(text):
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    require(dt.tzinfo is not None and dt.utcoffset().total_seconds() == 0, "utc_required")
    delta = dt - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return delta.days * 86400000 + delta.seconds * 1000 + delta.microseconds // 1000


def validate_preimages():
    raw = read(SOURCE / "successor-manifest.json", MANIFEST_SHA)
    manifest = parse(raw)
    checked, seen = {}, set()
    for item in manifest["files"]:
        relative = item["path"]
        require(relative not in seen, "duplicate_manifest_member")
        seen.add(relative)
        path = SOURCE / relative
        require(path.resolve().is_relative_to(SOURCE.resolve()), "preimage_path_escape")
        body = read(path, item["sha256"])
        require(len(body) == item["bytes"], "preimage_size_mismatch:" + relative)
        checked[relative] = body
    require(sha(checked["PREPARED-INPUT.json"]) == manifest["entry"]["sha256"], "prepared_pin_mismatch")
    return checked, manifest


def make():
    read(PAIRED / "qf_paired_calibration.py", CORE_SHA)
    read(HELPERS / "qf_research_cashflow.py", HELPER_SHA)
    files, manifest = validate_preimages()
    prepared = parse(files["PREPARED-INPUT.json"])
    spec_raw, schedule_raw, cost_raw = (files[k] for k in
                                      ("frozen/research-spec.json", "frozen/schedule.json", "cashflow-contract.json"))
    require(sha(spec_raw) == SPEC_SHA and sha(schedule_raw) == SCHEDULE_SHA, "frozen_identity_mismatch")
    spec, schedule = parse(spec_raw), parse(schedule_raw)
    require(spec["semantic_sha256"] == SEMANTIC_SHA
            and sha(dump(spec["semantic_identity"])) == SEMANTIC_SHA, "frozen_semantic_mismatch")
    require(len(schedule["events"]) == prepared["fixed_event_count"] == 73, "frozen_event_count")
    start, end = (prepared["window"][k] for k in ("start_inclusive_ms", "end_exclusive_ms"))
    require(schedule["events"][0]["event_timestamp_ms"] == start
            and schedule["events"][-1]["exit_ms"] + HOUR == end, "frozen_window_mismatch")
    # Existing ancestor precommit identity is retained, not replaced with a new
    # mechanism ID or a hash invented by this adapter.
    lineage = spec["parent"]["old_precommit_sha256"]
    core._hash(lineage, "old_precommit_sha256")
    research = {"research_id": spec["spec_id"], "semantic_sha256": SEMANTIC_SHA, "lineage_sha256": lineage}
    execution = {
        "semantics": core.SEMANTICS,
        "funding_boundary": "(entry_ms,exit_ms]",
        "quantity_model": "fractional_theoretical_fixed_reference_quantity",
        "numeric_model": "exact_decimal_inputs_rational_results_no_rounding_v1",
        "classification": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
        "arms": ["legacy", "corrected"],
        "arm_sign_fields": {"legacy": "legacy_sign", "corrected": "corrected_sign"},
        "arm_spec_ids": {"legacy": spec["arms"][0]["arm"], "corrected": spec["arms"][1]["arm"]},
        "leg_weights": dict(zip(PAIRS, ("100", "-50", "-50"))),
        "feature_lag_bars": 1, "entry_lag_bars": 2, "exit_lag_bars": 3,
        "fee_rate": spec["costs"]["fee_per_side_assumption"],
        "base_slippage": spec["costs"]["base_slippage_per_side_assumption"],
        "stress_slippage": spec["costs"]["stress_slippage_per_side_assumption"],
    }
    require([execution[k] for k in ("fee_rate", "base_slippage", "stress_slippage")]
            == ["0.0005", "0.0005", "0.001"], "frozen_cost_mismatch")
    metadata_raw = read(METADATA, METADATA_SHA)
    metadata = parse(metadata_raw)
    require(metadata["exchange"]["ccxt_id"] == "binanceusdm"
            and metadata["historical_truth"] is False, "metadata_scope_mismatch")
    observed = {s["symbol"]: s for s in metadata["exchange"]["symbols"]}
    contracts, metadata_scopes = [], []
    for pair in PAIRS:
        base = pair.split("/")[0]
        symbol = base + "USDT"
        contract = {"pair": pair, "symbol": symbol, "base": base, "quote": "USDT", "settlement": "USDT",
                    "contract_type": "PERPETUAL", "multiplier": "1", "quantity_step": None,
                    "min_quantity": None, "min_notional": None}
        row = observed.get(symbol)
        if row is not None:
            require(row["baseAsset"] == base and row["quoteAsset"] == row["marginAsset"] == "USDT"
                    and row["contractType"] == "PERPETUAL", "observed_contract_mismatch")
            filters = {f["filterType"]: f for f in row["filters"]}
            lot = filters["MARKET_LOT_SIZE"]
            contract.update(quantity_step=lot["stepSize"], min_quantity=lot["minQty"],
                            min_notional=filters["MIN_NOTIONAL"]["notional"])
        contracts.append(contract)
        metadata_scopes.append({"pair": pair,
            "identity_basis": "OBSERVED_SNAPSHOT_PLUS_FROZEN_RESEARCH_CONTRACT" if row else "FROZEN_RESEARCH_CONTRACT_AND_USDM_FUNDING_SOURCE",
            "precision_basis": "OBSERVED_AS_OF_SNAPSHOT_NOT_HISTORICAL_EXECUTION_TRUTH" if row else "UNKNOWN",
            "current_exchange_metadata_verified": False,
            "snapshot_at": metadata["source"]["observed_at"] if row else None})
    market_projection = {
        "schema": "qf_paired_market_identity_projection_v1",
        "role": "DECLARED_RESEARCH_MARKET_CONTRACT_WITH_PARTIAL_OBSERVED_METADATA",
        "spec_sha256": SPEC_SHA, "spec_semantic_sha256": SEMANTIC_SHA,
        "source_snapshot": artifact(metadata_raw), "source_snapshot_original_ref": ref(METADATA, metadata_raw, "retained_as_of_metadata"),
        "source_snapshot_raw_exchangeinfo_ref": metadata["source"],
        "current_three_symbol_exchangeinfo_readback": "NOT_AVAILABLE_IN_THIS_OFFLINE_BRANCH",
        "contracts": contracts, "scopes": metadata_scopes,
        "limits": ["Raw exchangeInfo ancestor is referenced but not found as a local standalone file.",
                   "BTC/ETH lot precision and minimums are UNKNOWN, not copied from BNB.",
                   "Historical or current exchange execution conformance is not established.",
                   "No quantity adjustment is made to satisfy a current snapshot."]}
    projection_raw = dump(market_projection)
    adapter = {
        "schema": "qf_paired_execution_semantics_adapter_v1", "status": "GOVERNANCE_CANDIDATE_NOT_ADMITTED",
        "research": research, "old_spec_sha256": SPEC_SHA, "old_schedule_sha256": SCHEDULE_SHA,
        "old_cost_spec_sha256": sha(cost_raw), "old_semantics_preserved_in_original_bytes": True,
        "proposed_execution": execution,
        "differences": [
            {"subject": "funding inventory", "old": "native installed [open,close] inclusion, boundary still requires review",
             "proposed": "(entry,exit]; closing position owns a shared boundary, new position excludes it",
             "authority": "NEW_EXECUTIONSEMANTICS_GOVERNANCE_REVIEW_REQUIRED"},
            {"subject": "execution representation", "old": "prepared native-export template; exact pairing unsupported",
             "proposed": "explicit theoretical fixed-reference-quantity paired basket ledger, not native export",
             "unchanged": "all 73 events and order, both signs, three weights, t+2/t+3, base and stress cost assumptions"}],
        "review_required_before_admission": ["lawful same-lineage calibration REOPEN",
            "settlement-boundary and non-native execution interpretation", "metadata evidence strength", "one-shot allocation"],
        "owner_allocation": "NOT_GRANTED", "governance_reopen_receipt": None,
        "independent_mechanism_increment": False, "new_outcome_exposure": False,
        "no_dispatch_or_task_write": True}
    guard_raw = files["guarded-public-fetch-receipt.json"]
    require(sha(guard_raw) == GUARD_SHA, "guard_receipt_identity")
    guard = parse(guard_raw)
    require(len(guard["requests"]) == len(guard["guard_events"]) == 9
            and guard["all_nine_complete"] is True, "guard_coverage_missing")
    requests = {(r["symbol"], r["component"]): (i, r) for i, r in enumerate(guard["requests"])}
    require(len(requests) == 9, "guard_duplicate_request")
    inputs, source_refs = [], []
    for component in prepared["components"]:
        symbol, kind = component["symbol"], component["component"]
        index, request = requests[symbol, kind]
        response = guard["guard_events"][index]
        component_raw = files[component["path"]]
        require(sha(component_raw) == component["sha256"] == request["sha256"], "component_receipt_mismatch")
        require(request["path"] == component["path"] and request["window_complete"] is True
                and request["guard_completed"] is True, "component_guard_mismatch")
        require(response["status"] == 200 and response["category"] == "HTTP_OK"
                and response["response_observed"] is True and response["route"] in request["url"], "observed_response_mismatch")
        require(request["params"]["startTime"] == start and request["params"]["endTime"] == end - 1
                and request["params"]["symbol"] == symbol, "source_request_window_mismatch")
        rows = parse(component_raw)
        require(len(rows) == component["rows"] == request["rows"] < request["params"]["limit"], "possible_pagination_truncation")
        times = [r["fundingTime"] if kind == "funding" else r[0] for r in rows]
        require(times == sorted(set(times)), "duplicate_or_unsorted_raw_timestamp")
        pair = next(p for p in PAIRS if p.split("/")[0] + "USDT" == symbol)
        inputs.append({"kind": kind, "pair": pair, "symbol": symbol,
            "schema": "funding_events_utc_ms_v1" if kind == "funding" else "kline_utc_ms_v1",
            "source": {"identity": request["url"], "provenance_sha256": GUARD_SHA,
                       "acquired_at_ms": utc_ms(response["at"]), "producing_node": "cloud-hub-01",
                       "transform": "raw_json_identity_v1"},
            "coverage": {"start_ms": start, "end_ms": end, "time_zone": "UTC",
                         "missing": "FAIL_CLOSED", "duplicate": "FAIL_CLOSED", "complete": True,
                         "receipt_sha256": GUARD_SHA, "funding_times_ms": times if kind == "funding" else None},
            "artifact": artifact(component_raw)})
        source_refs.append(ref(SOURCE / component["path"], component_raw, "frozen_guarded_raw_" + kind))
    bundle = {"schema": core.SCHEMA, "research": research, "producer_node": "cloud-hub-01", "consumer_node": "local-01",
              "window": {"start_ms": start, "end_ms": end, "cadence_ms": HOUR},
              "execution": execution, "market": {"exchange": "binanceusdm", "product": "linear_perpetual",
                "settlement_asset": "USDT", "contracts": contracts, "metadata_source_sha256": sha(projection_raw)},
              "spec": artifact(spec_raw), "schedule": artifact(schedule_raw), "cost_spec": artifact(cost_raw), "inputs": inputs}
    raw = dump(bundle)
    pins = dict(research, consumer_node="local-01", bundle_sha256=sha(raw), spec_sha256=SPEC_SHA,
                schedule_sha256=SCHEDULE_SHA, cost_spec_sha256=sha(cost_raw))
    # This is the only core execution entry used by this assembler.
    try:
        quality = core.validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 30)
        require(quality["no_economic_results_computed"] is True, "unexpected_outcome")
        quality_pass = True
    except core.CashflowError as exc:
        quality_pass = False
        quality = {"status": "FAIL_CLOSED", "code": exc.code, "field": exc.field,
                   "no_economic_results_computed": True, "pins": pins}
    filename = "qf_research_artifact_" + sha(raw) + ".json"
    provenance = {"schema": "qf_paired_prepared_provenance_v1", "mode": "OFFLINE_REASSEMBLY_ONLY",
        "source_manifest": ref(SOURCE / "successor-manifest.json", read(SOURCE / "successor-manifest.json", MANIFEST_SHA), "complete_preimage_index"),
        "all_preimage_files_verified": manifest["files"], "preimage_files_verified_count": len(files),
        "source_root_ref": str(SOURCE.relative_to(MISSION)),
        "research": research, "lineage_semantics": "EXISTING_PARENT_OLD_PRECOMMIT_SHA256_FROM_FROZEN_SPEC",
        "lineage_parent": spec["parent"], "original_ancestor_content_readback": "NOT_ADDED_BY_THIS_BRANCH",
        "source_artifacts": source_refs, "guard_receipt": artifact(guard_raw),
        "guard_event_body_hash_limitation": "Guard events themselves have null body_sha256; collector receipt binds exact raw hashes.",
        "funding_coverage_strength": "bounded official request below limit + observed response + exact returned inventory; not proof that an exchange never omitted a historical event",
        "market_projection_sha256": sha(projection_raw), "execution_adapter_sha256": sha(dump(adapter)),
        "bytes_preserved": {"spec": SPEC_SHA, "schedule": SCHEDULE_SHA, "cost_spec": sha(cost_raw)},
        "no_network_requests": True, "no_new_acquisition": True, "no_real_cashflow_calculation": True,
        "prior_direct_request_history_retained": guard["prior_direct_fetch"]}
    report = {"schema": "qf_paired_prepared_quality_report_v1", "core_quality": quality,
        "new_compute": "QUALITY_ONLY_NO_PNL",
        "status": "CORE_QUALITY_PASS_WITH_DECLARED_METADATA_SCOPE_GAP" if quality_pass else "CORE_QUALITY_FAIL_CLOSED",
        "runtime_core_sha256": CORE_SHA, "helper_sha256": HELPER_SHA,
        "precommitted_events_preserved": 73, "adjacent_close_reopen_pairs_preserved": 25,
        "funding_raw_millisecond_offsets_preserved": True,
        "market_metadata_scopes": metadata_scopes, "economic_admission": "NOT_ADMITTED",
        "publication": "LOCAL_CANDIDATE_NOT_HUB_PUBLISHED", "owner_allocation": "NOT_GRANTED",
        "governance_reopen": "REQUIRED", "execution_semantics_review": "REQUIRED",
        "old_spec_mutated": False, "shared_core_mutated": False}
    handoff = {"schema": "qf_paired_inactive_program_handoff_v1", "receiver": "Gibbs / main Hub integration",
        "agent_reference": "01a0989e-8dd2-7740-bfc6-e1eb17a03728", "transport": "SHARED_LOCAL_ARTIFACT_NO_MESSAGE_RECEIPT_CLAIMED",
        "status": "INACTIVE_PROGRAM_PREPARATION_ONLY", "artifact_filename": filename,
        "artifact_sha256": sha(raw), "artifact_bytes": len(raw), "pins": pins,
        "formal_route_after_main_publication": "/api/research-artifact/" + filename,
        "hub_host_or_download_success_claimed": False,
        "program_research_semantic_identity": spec["semantic_identity"], "program_research_semantic_sha256": SEMANTIC_SHA,
        "core_sha256": CORE_SHA, "provenance_file": "provenance.json", "quality_file": "quality.json",
        "market_projection_file": "market-identity-projection-v1.json",
        "execution_adapter_file": "execution-semantics-adapter-v1.json",
        "task_or_claim_created": False, "allocation": "NOT_GRANTED", "reopen": "NOT_GRANTED",
        "core_quality_pass": quality_pass,
        "core_quality_failure": None if quality_pass else {k: quality[k] for k in ("code", "field")},
        "stop_before_execution": ["actual scoped allocation", "legal same-lineage REOPEN and new execution-semantics review",
            "formal provenance publication and authoritative task pins", "market metadata evidence-scope acceptance", "Worker package and claim fence"]}
    outputs = {filename: raw, "task-bound-pins.json": dump(pins), "provenance.json": dump(provenance),
        "market-identity-projection-v1.json": projection_raw, "execution-semantics-adapter-v1.json": dump(adapter),
        "quality.json": dump(report), "GIBBS-HANDOFF.json": dump(handoff)}
    receipt = {"schema": "qf_paired_offline_assembly_receipt_v1", "assembler_sha256": sha(read(HERE / "assemble.py")),
        "source_manifest_sha256": MANIFEST_SHA, "core_sha256": CORE_SHA, "helper_sha256": HELPER_SHA,
        "source_files_verified": len(files), "outputs": [{"path": k, "sha256": sha(v), "bytes": len(v)} for k, v in outputs.items()],
        "no_pnl": True, "no_network": True, "no_dispatch": True, "no_authority_granted": True}
    outputs["assembly-receipt.json"] = dump(receipt)
    return outputs


def publish(outputs, verify=False):
    for name, raw in outputs.items():
        path = HERE / name
        require(path.parent == HERE and not path.is_symlink(), "output_scope")
        if path.exists():
            require(path.read_bytes() == raw, "immutable_output_conflict:" + name)
        else:
            require(not verify, "missing_output:" + name)
            with path.open("xb") as handle:
                handle.write(raw)
        require(sha(read(path, limit=core.MAX_BYTES)) == sha(raw), "output_readback_mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    require(not (args.write and args.verify), "choose_one_mode")
    outputs = make()
    if args.write or args.verify:
        publish(outputs, args.verify)
    receipt = parse(outputs["assembly-receipt.json"])
    print(json.dumps({"status": "VERIFIED" if args.verify else "WRITTEN" if args.write else "DRY_RUN_CANDIDATE",
        "outputs": len(outputs), "source_files_verified": receipt["source_files_verified"],
        "bundle_sha256": parse(outputs["task-bound-pins.json"])["bundle_sha256"],
        "quality_status": parse(outputs["quality.json"])["status"],
        "no_pnl": True, "no_network": True, "admitted": False}, sort_keys=True))


if __name__ == "__main__":
    main()
