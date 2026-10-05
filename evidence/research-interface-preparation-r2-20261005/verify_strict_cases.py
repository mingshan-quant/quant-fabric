"""One synthetic positive and necessary counterexamples through the real strict closure."""
import argparse
import copy
import hashlib
import json
import platform
import sys
import time
from pathlib import Path

from strict_probe import real_validator_closure, call_real


def cases(base):
    rows = [("positive_connected_fragment", copy.deepcopy(base), None)]
    def add(name, modify, reason):
        f = copy.deepcopy(base); modify(f); rows.append((name, f, reason))
    def unused(f):
        for name, op in [("basis_mean", "rolling_mean"), ("basis_std", "rolling_std")]:
            f["contract"]["features"].append({"name": name,
                "source": {"kind": "feature", "feature": "basis_value"},
                "transforms": [{"op": op, "window": 90, "min_periods": 90, "baseline_lag": 1}]})
    add("declared_unused_mean_std", unused,
        "proposal_interface:declared_features_not_executed:basis_mean,basis_std")
    add("informative_column_binding_missing",
        lambda f: f["contract"]["runtime_inputs"].update(informative_columns=[]),
        "informative_column_undeclared")
    add("template_pair_binding_missing",
        lambda f: f["template_params"].update(informative_pairs=[]), "informative_not_in_template")
    add("template_fmt_source_binding_missing",
        lambda f: f["template_params"].update(strategy_file_content="def synthetic_binding_only(dataframe, metadata):\n    return dataframe\n"),
        "informative_fmt")
    add("partial_window_legacy36_not_current_contract",
        lambda f: f["contract"]["features"][-1]["transforms"][0].update(min_periods=36),
        "partial_rolling_window_forbidden")
    add("composed_lookback241_exceeds240",
        lambda f: f["contract"]["features"][-1]["transforms"][0].update(window=240, min_periods=240),
        "composed_lookback_exceeds_policy")
    add("synthetic_manifest_warmup239_insufficient",
        lambda f: f["manifest"]["requested_window"].update(start_inclusive_ms=946688400000),
        "startup_history_insufficient")
    add("signals_missing", lambda f: f["contract"].pop("signals"), "signals_missing")
    add("risk_missing", lambda f: f["contract"].pop("risk"), "risk_missing")
    add("prior_parser_risk_not_within_synthetic_limits",
        lambda f: f["contract"]["risk"].update(stoploss=-0.1), "risk_stoploss_bound")
    add("whole_preparation_metadata_is_not_execution_contract",
        lambda f: f["contract"].update(status="PREPARATION_ONLY"), "dsl_unknown_field")
    add("negated_missing_signal_forbidden",
        lambda f: f["contract"]["signals"].update(enter_long={"op": "not",
            "arg": {"op": "is_finite", "feature": "basis_z90_full_prior"}}),
        "negated_missing_signal_not_supported")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    base = json.loads(args.fixture.read_text())
    if base.get("scope") != "SYNTHETIC_NONPRODUCTION_INTERFACE_STRUCTURE_ONLY":
        raise ValueError("case_matrix:fixture_scope")
    start = time.perf_counter(); outcomes = []; failures = []
    with real_validator_closure(args.source_root) as (loaded, sources):
        for name, fixture, expected in cases(base):
            before = json.dumps(fixture, sort_keys=True)
            result = call_real(loaded, fixture)
            # These validators deep-copy and must not silently modify the caller.
            unchanged = json.dumps(fixture, sort_keys=True) == before
            traced = [r["function"] for r in result["trace"]]
            exact_chain = traced == ["research_proposal_interface.strict_validate",
                "research_development_materializer._validate_dsl",
                "deterministic_hypothesis_dsl.validate_execution_contract"]
            passed = (unchanged and (result["outcome"] == "STRUCTURE_VALIDATED_SYNTHETIC_ONLY"
                if expected is None else result["outcome"] == "REJECTED"
                and expected in result["reason"]))
            if name != "whole_preparation_metadata_is_not_execution_contract":
                passed = passed and exact_chain
            # Unknown root field legitimately fails before the DSL validator call.
            else:
                passed = passed and traced == ["research_proposal_interface.strict_validate",
                    "research_development_materializer._validate_dsl"]
            if expected is None:
                passed = passed and result["validated_feature_names"] == [
                    "futures_lag1", "mark_lag1", "basis_value", "basis_z90_full_prior"]
            row = {"case": name, "passed": passed, "expected_rejection": expected,
                   "fixture_sha256": hashlib.sha256(before.encode()).hexdigest(),
                   "fixture_mutated_by_validator": not unchanged, "actual": result}
            outcomes.append(row)
            if not passed: failures.append(name)
    seconds = time.perf_counter() - start
    report = {"status": "PREPARATION_ONLY", "result": "PASS" if not failures else "FAIL",
        "cases": len(outcomes), "positive_structure_cases": 1,
        "negative_cases": len(outcomes) - 1, "failed_cases": failures,
        "elapsed_seconds": seconds, "sources": sources, "outcomes": outcomes,
        "runtime": {"python": sys.version, "executable": sys.executable,
                    "platform": platform.platform(), "actual_model_routing": "NOT_EXPOSED"},
        "scope": "Exact strict_validate -> actual full materializer module _validate_dsl -> actual DSL module; interface function closure only, not complete module/governed material-context admission",
        "all_inputs_synthetic_except_pinned_source_and_previous_feature_fragment": True,
        "real_signals_evaluated": False, "real_risk_authorized": False,
        "full_archive_read_by_Cloud": False, "formal_material_context_verified": False,
        "formal_request_or_resource_admission": False,
        "provider_calls": 0, "Worker_runs": 0, "production_execution": False,
        "guard_modified": False, "validator_mocked": False,
        "new_mechanisms": 0, "economic_evidence": False}
    args.output.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    for row in outcomes:
        print(("PASS" if row["passed"] else "FAIL") + " " + row["case"]
              + ": " + row["actual"].get("reason", row["actual"]["outcome"]))
    print(json.dumps({"cases": len(outcomes), "failed": failures,
                      "elapsed_seconds": seconds, "status": "PREPARATION_ONLY"}))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
