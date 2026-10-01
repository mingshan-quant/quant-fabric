"""Local integration proof; public features and zero-return fixtures only.

Run with: python3 -B integration/test_sign.py
No production module import, network, subprocess, or production filesystem I/O.
Only test-sign-results.json is written. This is Builder evidence, not acceptance.
"""
import argparse
import copy
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import statistics
import types
from datetime import datetime, timezone
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent / "research"
FILES = {
    "test": Path(__file__).resolve(),
    "integrated": HERE / "v81_information_gain_controller.py",
    "preimage": RESEARCH / "preimage/v81_information_gain_controller.py",
    "public_features": RESEARCH / "public-data-authority.json",
    "synthetic_producer": RESEARCH / "behavior-operator-sign/synthetic-producer-raw.json",
}
RESULT = HERE / "test-sign-results.json"
FIELDS = {
    "cross_asset_basis_crowding": "relative_basis_z",
    "cross_asset_flow_crowding": "relative_taker_flow_z",
    "cross_asset_deleveraging": "lagged_relative_return_z",
}
CASES = []
IO = {"reads": [], "writes": [], "denied": []}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def audit(event, args):
    if event == "open":
        raw, mode, flags = args
        path = os.path.abspath(os.fsdecode(raw)) if not isinstance(raw, int) else str(raw)
        writing = bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        allowed = path == str(RESULT) if writing else path in {str(p) for p in FILES.values()}
        if not allowed:
            IO["denied"].append({"event": event, "path": path})
            raise AssertionError("unexpected_filesystem_access:" + path)
        IO["writes" if writing else "reads"].append(path)
    elif (event.startswith(("socket.", "subprocess.", "pty.", "os.exec", "os.spawn"))
          or event in {"os.system", "os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.listdir", "os.scandir"}):
        IO["denied"].append({"event": event})
        raise AssertionError("unexpected_external_effect:" + event)


def forbidden(*args, **kwargs):
    raise AssertionError("production_dependency_must_not_be_called")


def load(source, name):
    reader = types.ModuleType("jsonl_safe_reader")
    reader.iter_jsonl_stream = forbidden
    gate = types.ModuleType("worker_dispatch_gate")
    gate.evaluate_worker_dispatch = forbidden
    module = types.ModuleType("isolated_" + name)
    module.__file__ = str(FILES["preimage" if name == "preimage" else "integrated"])
    with patch.dict(sys.modules, {"jsonl_safe_reader": reader, "worker_dispatch_gate": gate}):
        exec(compile(source, module.__file__, "exec"), module.__dict__)
    return module


def check(name, action):
    try:
        detail = action()
        CASES.append({"case": name, "status": "PASS", "evidence": detail})
    except Exception as exc:
        CASES.append({"case": name, "status": "FAIL", "error_type": type(exc).__name__, "error": str(exc)})


def expect_error(action, message):
    try:
        action()
    except ValueError as exc:
        require(str(exc) == message, "unexpected rejection:" + str(exc))
        return {"rejection": str(exc)}
    raise AssertionError("invalid_input_not_rejected")


def traced_screen(module, model, escrow, trial=1):
    observed = []
    previous = sys.getprofile()

    def capture(frame, event, arg):
        if event == "return" and frame.f_code is module.fast_screen.__code__:
            observed.append({key: frame.f_locals.get(key) for key in ("direction", "signed", "gross", "net", "stress")})

    sys.setprofile(capture)
    try:
        result = module.fast_screen(model, escrow, trial)
    finally:
        sys.setprofile(previous)
    require(len(observed) == 1, "screen_execution_not_observed")
    return result, observed[0]


def model_for(operator, response="continuation", horizon=1):
    return {"operator_id": operator, "response": response, "horizon_hours": horizon, "minimum_events": 60}


class StateImage:
    """Immutable persisted bytes, reread by the real state parser on every call."""
    def __init__(self, raw):
        self.raw = raw
        self.reads = 0

    def exists(self):
        return True

    def read_text(self, encoding="utf-8"):
        self.reads += 1
        return self.raw.decode(encoding)


def main():
    sys.dont_write_bytecode = True
    sys.addaudithook(audit)
    raw = {key: path.read_bytes() for key, path in FILES.items()}
    identities = {key: {"path": str(FILES[key]), "sha256": digest(value), "bytes": len(value)} for key, value in raw.items()}
    old = load(raw["preimage"], "preimage")
    new = load(raw["integrated"], "integrated")
    public = json.loads(raw["public_features"])
    fixtures = json.loads(raw["synthetic_producer"])
    legacy = fixtures["preimage"]["empty_price_change_synthetic_escrow"]
    modern = fixtures["candidate"]["empty_price_change_synthetic_escrow"]
    require(legacy["schema_version"] == "v81_hidden_validation_escrow_v1", "fixture_not_v1")
    require(modern["schema_version"] == "v81_hidden_validation_escrow_v2", "fixture_not_v2")
    for escrow in (legacy, modern):
        require(bool(escrow["records"]), "empty_synthetic_fixture")
        require(all(type(v) in (int, float) and v == 0 for row in escrow["records"]
                    for v in row["relative_returns"].values()), "fixture_not_zero_return")
    require(all("relative_returns" not in row for row in public["feature_rows"]), "public_fixture_contains_outcomes")

    def version():
        require(new.CONTROLLER_VERSION == "v81_information_gain_controller_v10_operator_sign", "incorrect_version_label")
        return {"preimage": old.CONTROLLER_VERSION, "integrated": new.CONTROLLER_VERSION}
    check("version_identity", version)

    for operator in FIELDS:
        def public_counts(operator=operator):
            rows = [r for r in public["feature_rows"] if operator in r["operator_candidates"]]
            require(bool(rows), "operator_not_covered_by_public_features")
            positive = sum(r[FIELDS[operator]] > 0 for r in rows)
            negative = sum(r[FIELDS[operator]] < 0 for r in rows)
            summary = new.compact_visible_summary(public["feature_rows"])["operators"][operator]
            before = old.compact_visible_summary(public["feature_rows"])["operators"][operator]
            require(summary["event_count"] == positive + negative == len(rows), "event_count_mismatch")
            require(summary["positive_sign_count"] == positive, "public_positive_count_mismatch")
            require(summary["negative_sign_count"] == negative, "public_negative_count_mismatch")
            require(summary["feature_summary"] == before["feature_summary"], "public_feature_statistics_drift")
            return {"event_count": len(rows), "expected_positive": positive, "expected_negative": negative,
                    "integrated": summary, "preimage_positive": before["positive_sign_count"],
                    "preimage_negative": before["negative_sign_count"],
                    "legacy_shared_sign_conflicts": sum(r["event_sign"] != (1 if r[FIELDS[operator]] > 0 else -1) for r in rows)}
        check("public_sign_counts:" + operator, public_counts)

        for response in ("continuation", "reversal"):
            for horizon in (1, 4, 12):
                def sealed(operator=operator, response=response, horizon=horizon):
                    escrow = copy.deepcopy(legacy)
                    before = canonical(escrow)
                    model = model_for(operator, response, horizon)
                    left, left_trace = traced_screen(old, model, escrow, 3)
                    right, right_trace = traced_screen(new, model, escrow, 3)
                    require(canonical(left) == canonical(right), "sealed_v1_output_drift")
                    require(canonical(left_trace) == canonical(right_trace), "sealed_v1_arithmetic_drift")
                    require(before == canonical(escrow), "sealed_v1_mutated")
                    return {"input_sha256": digest(before), "model": model, "trial": 3,
                            "exact_output_sha256": digest(canonical(left)), "output": right,
                            "last_direction": right_trace["direction"], "input_preserved": True}
                check(f"sealed_v1_exact:{operator}:{response}:{horizon}", sealed)

            for sign in (-1, 1):
                def direction(operator=operator, response=response, sign=sign):
                    feature = {name: -2 * sign for name in FIELDS.values()}
                    feature[FIELDS[operator]] = 2 * sign
                    require(new.operator_event_sign(operator, feature) == sign, "operator_feature_mapping_error")
                    escrow = copy.deepcopy(modern)
                    escrow["records"] = [copy.deepcopy(modern["records"][0])]
                    escrow["records"][0].update(operator_candidates=[operator], event_sign=-sign,
                                                operator_event_signs={operator: sign})
                    result, trace = traced_screen(new, model_for(operator, response), escrow)
                    expected = sign * (-1 if response == "reversal" else 1)
                    require(trace["direction"] == expected, "v2_used_shared_legacy_sign_or_wrong_response")
                    require(trace["signed"] == 0 and trace["gross"] == [0], "nonzero_synthetic_return")
                    require(result["passed"] is False, "zero_return_promoted")
                    require(result["metrics"]["net_mean"] < 0, "costs_not_applied")
                    return {"operator": operator, "feature": feature, "operator_sign": sign,
                            "contradictory_legacy_sign": -sign, "response": response,
                            "expected_direction": expected, "observed": trace, "output": result,
                            "observation_method": "Python return-frame profile; arithmetic code unmodified"}
                check(f"v2_direction:{operator}:{response}:{sign}", direction)

        mutations = {
            "missing_map": lambda row, op: row.pop("operator_event_signs"),
            "empty_map": lambda row, op: row.update(operator_event_signs={}),
            "missing_operator": lambda row, op: row["operator_event_signs"].pop(op),
            "bool_true": lambda row, op: row["operator_event_signs"].update({op: True}),
            "bool_false": lambda row, op: row["operator_event_signs"].update({op: False}),
            "zero": lambda row, op: row["operator_event_signs"].update({op: 0}),
            "float": lambda row, op: row["operator_event_signs"].update({op: 1.0}),
            "string": lambda row, op: row["operator_event_signs"].update({op: "1"}),
            "out_of_range": lambda row, op: row["operator_event_signs"].update({op: 2}),
        }
        for label, mutation in mutations.items():
            def invalid_sign(operator=operator, mutation=mutation, label=label):
                escrow = copy.deepcopy(modern)
                mutation(escrow["records"][0], operator)
                result = expect_error(lambda: new.fast_screen(model_for(operator), escrow), "operator_event_sign_missing_or_invalid")
                return {**result, "mutation": label, "operator": operator, "input_sha256": digest(canonical(escrow))}
            check(f"v2_invalid_sign:{operator}:{label}", invalid_sign)

    for empty in (False, True):
        for label, contract in (("missing", None), ("wrong", "wrong"), ("bool", True)):
            def bad_contract(empty=empty, label=label, contract=contract):
                escrow = copy.deepcopy(modern)
                if empty:
                    escrow["records"] = []
                if label == "missing":
                    escrow.pop("event_sign_contract")
                else:
                    escrow["event_sign_contract"] = contract
                result = expect_error(lambda: new.fast_screen(model_for(next(iter(FIELDS))), escrow), "operator_event_sign_contract_mismatch")
                return {**result, "records": len(escrow["records"]), "contract": contract}
            check(f"v2_invalid_contract:{label}:empty={empty}", bad_contract)
        for schema in (None, "", "v81_hidden_validation_escrow_v3", "unregistered"):
            def bad_schema(empty=empty, schema=schema):
                escrow = copy.deepcopy(modern)
                escrow["schema_version"] = schema
                if empty:
                    escrow["records"] = []
                return {**expect_error(lambda: new.fast_screen(model_for(next(iter(FIELDS))), escrow), "validation_escrow_schema_unsupported"),
                        "schema": schema, "records": len(escrow["records"])}
            check(f"schema_allowlist:{schema!r}:empty={empty}", bad_schema)

    for fixture_name, fixture in (("v1", legacy), ("v2", modern)):
        def empty_valid(fixture=fixture, fixture_name=fixture_name):
            escrow = copy.deepcopy(fixture)
            escrow["records"] = []
            result = new.fast_screen(model_for(next(iter(FIELDS))), escrow)
            require(result["status"] == "FAST_SCREEN_REJECT" and result["metrics"]["events"] == 0, "empty_valid_escrow_not_rejected")
            if fixture_name == "v1":
                require(result == old.fast_screen(model_for(next(iter(FIELDS))), escrow), "v1_empty_drift")
            return {"output": result, "semantics": "valid envelope, no events; rejects research eligibility, not schema"}
        check("valid_empty_reject:" + fixture_name, empty_valid)

    def producer_replay():
        panel = [{"timestamp_ms": 1788307200000 + i * 3600000,
                  "assets": {pair: {"price": 100.0, "basis_rate": 2.0 if j == 0 else 0.0,
                                    "taker_log_ratio": -2.0 if j == 0 else 0.0,
                                    "oi_change": -2.0 if j == 0 else 0.0,
                                    "price_return": 1.0 if j == 0 else 0.0}
                             for j, pair in enumerate(old.PAIRS)}} for i in range(120)]
        hashes = {}
        for name, module in (("preimage", old), ("candidate", new)):
            diagnostics = {"source_sha256": "1" * 64, "excluded_hours": [], "reader": "TEST_ONLY_panel_stub",
                           "records_read": 120, "parse_errors": 0, "structural_warnings": [], "duplicate_rows_removed": 0}
            with patch.object(module, "DATASET_READ_DIAGNOSTICS", diagnostics), patch.object(module, "load_panel", return_value=panel), patch.object(module, "zscore", side_effect=lambda history, current: current):
                visible, escrow, metadata = module.build_precommit()
            actual = {"visible": visible, "empty_price_change_synthetic_escrow": escrow, "metadata": metadata}
            expected = copy.deepcopy(fixtures[name])
            if name == "candidate":
                expected_visible = expected["visible"]
                expected_visible["legacy_event_sign_role"] = "precedence_diagnostic_not_operator_direction"
                expected_visible.pop("source_artifact_sha256")
                expected_visible["source_artifact_sha256"] = digest(canonical(expected_visible))
                expected["empty_price_change_synthetic_escrow"]["source_artifact_sha256"] = expected_visible["source_artifact_sha256"]
                expected["metadata"]["model_visible_packet_bytes"] = len(canonical(expected_visible))
            require(canonical(actual) == canonical(expected), "producer_fixture_replay_drift:" + name)
            require(all(v == 0 for row in escrow["records"] for v in row["relative_returns"].values()), "producer_return_not_zero")
            hashes[name] = {"output_sha256": digest(canonical(actual)), "records": len(escrow["records"])}
        return {"outputs": hashes, "declared_v2_metadata_delta": "legacy_event_sign_role and independently recomputed source hash / packet byte count only",
                "stubs": ["load_panel:120 constant-price synthetic rows", "zscore:fixture feature passthrough"],
                "not_proven": "source acquisition, zscore correctness or production economic outcomes"}
    check("whole_producer_exact_zero_fixture_replay", producer_replay)

    terminal_phases = ("HYPOTHESIS_FAILED", "ABSTAIN_DATA_REQUIREMENT", "FAST_SCREEN_ELIGIBLE_FOR_FREQTRADE",
                       "ESCROW_INTEGRITY_FAILURE", "ORTHOGONAL_FRONTIER_EXHAUSTED")
    for phase in terminal_phases:
        for reopen_at in ("2000-01-01T00:00:00+00:00", "", "DATA_DRIVEN"):
            def terminal(phase=phase, reopen_at=reopen_at):
                state = {"schema_version": "v81_information_gain_state_v1", "phase": phase,
                         "candidate_id": "TEST_ONLY_sealed", "task_id": "TEST_ONLY_never_dispatched",
                         "next_reopen_at": reopen_at, "updated_at": "2000-01-01T00:00:00+00:00",
                         "worker_evidence_path": "/TEST_ONLY/failed-worker.json",
                         "validation_escrow_sha256": "2" * 64, "source_artifact_sha256": "3" * 64,
                         "family_trials": [{"operator_id": op, "decision": "TEST_ONLY_REJECT", "task_id": "TEST_ONLY_" + op} for op in FIELDS],
                         "preserve_unknown_fields": {"nested": [1, {"immutable": True}]}}
                sealed = json.dumps(state, indent=3, sort_keys=False).encode() + b"\n"
                image = StateImage(sealed)
                outputs = []
                for boot in range(2):
                    module = load(raw["integrated"], "restart_" + str(boot))
                    reports = []
                    evidence_reads = []

                    def write_report(path, payload, **kwargs):
                        require(path == module.LATEST_REPORT, "terminal_attempted_state_or_other_write")
                        reports.append(copy.deepcopy(payload))

                    def read_failure(path, default=None):
                        require(str(path) == "/TEST_ONLY/failed-worker.json", "unexpected_terminal_evidence_read")
                        evidence_reads.append(str(path))
                        return {"status_ok": False, "failure_reason": "TEST_ONLY_non_reformulable_failure",
                                "input_artifact": {"schema_version": "v81_outcome_blind_market_packet_v1"}}

                    forbidden_names = ("build_precommit", "worker_ready", "append_event", "find_evidence",
                                       "emit_fast_screen_evidence", "canonical_accept_hub_evidence",
                                       "advance_after_fast_reject", "pending_handoff", "fast_screen")
                    replacements = {name: forbidden for name in forbidden_names}
                    replacements.update(STATE=image, write_json=write_report, read_json=read_failure,
                                        now_iso=lambda: "2030-01-01T00:00:00+00:00")
                    with patch.multiple(module, **replacements):
                        for replay in range(3):
                            result = module._refresh_locked()
                            require(result["status"] == phase and result["candidate"] is None, "terminal_reopened")
                            require(result["state"] == state, "terminal_state_semantic_mutation")
                            require(image.raw == sealed, "terminal_persisted_bytes_mutated")
                            outputs.append({"boot": boot, "replay": replay, "report_sha256": digest(canonical(result))})
                    require(len(reports) == 3, "report_not_produced_on_each_replay")
                require(image.reads == 6, "state_not_reread_each_cycle")
                require(len({r["report_sha256"] for r in outputs}) == 1, "restart_or_replay_nondeterminism")
                return {"state_fixture": state, "state_bytes_sha256_before": digest(sealed),
                        "state_bytes_sha256_after": digest(image.raw), "state_reads": image.reads,
                        "restarts": 1, "runs": outputs, "forbidden_calls": 0,
                        "isolation": "persisted bytes in immutable memory store; real parser and transition; report sink only"}
            check(f"terminal_restart_replay:{phase}:reopen={reopen_at!r}", terminal)

    def unchanged():
        for key, path in FILES.items():
            require(path.read_bytes() == raw[key], "input_changed_during_test:" + key)
        require(not IO["denied"], "unexpected_io_attempted")
        return {"unchanged_input_sha256": {key: entry["sha256"] for key, entry in identities.items()}, "external_effect_attempts": 0}
    check("input_identity_and_io_boundary", unchanged)

    failed = sum(case["status"] != "PASS" for case in CASES)
    output = {
        "schema_version": "local_operator_sign_integration_test_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "authority_class": "BUILDER_LOCAL_INTEGRATION_EVIDENCE_NOT_INDEPENDENT_ACCEPTANCE",
        "status": "PASS" if failed == 0 else "FAIL",
        "total": len(CASES), "passed": len(CASES) - failed, "failed": failed,
        "inputs": identities, "cases": CASES, "io": IO,
        "boundaries": {"protected_outcomes_read": False, "network_requests": 0, "model_calls": 0,
                       "economic_dispatches": 0, "cloud_writes": 0, "worker112_edits": 0},
        "coverage_limits": [
            "Local Builder proof only; no production deployment, Worker, lock acquisition, concurrency or canonical acceptance claim.",
            "Restart means fresh module with the identical serialized state; not an OS/service reboot.",
            "FAST_SCREEN_REJECT is an existing frontier-transition input, not an immutable settled terminal; excluded from no-reopen assertions.",
            "HYPOTHESIS_FAILED fixture is non-reformulable; pre-existing bounded transport/schema repair transitions are not disabled or reclassified.",
            "Valid empty v2 escrow rejects eligibility; invalid schema or contract fails before record traversal, including empty records.",
            "Direction observed on zero-return synthetic rows through Python profiling; no nonzero or protected returns used.",
        ],
    }
    RESULT.write_text(json.dumps(output, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": output["status"], "total": output["total"], "passed": output["passed"],
                      "failed": failed, "tested_sha256": identities["integrated"]["sha256"],
                      "failed_cases": [case for case in CASES if case["status"] == "FAIL"]}, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
