"""Synthetic accounting tests only. Frozen input tests do not calculate returns."""

import copy
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[1]
HELPER_DIR = MISSION / "continuation-20260913/publication113/worker-v113"
PREPARED = MISSION / "continuation-20260913/research/preparation-successor"
sys.path.insert(0, str(HELPER_DIR))
import qf_paired_calibration as core

HOUR = 3600000
START = 10 * HOUR
HASH = "1" * 64
PAIRS = ["AAA/USDT:USDT", "BBB/USDT:USDT", "CCC/USDT:USDT"]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def artifact(value):
    raw = core.canonical_bytes(value)
    return {"sha256": sha(raw), "content": raw.decode()}


def replace_artifact(b, key, change):
    value = json.loads(b[key]["content"])
    change(value)
    b[key] = artifact(value)


def pack(b):
    raw = core.canonical_bytes(b)
    pins = dict(b["research"], consumer_node=b["consumer_node"], bundle_sha256=sha(raw),
                **{k + "_sha256": b[k]["sha256"] for k in ("spec", "schedule", "cost_spec")})
    return raw, pins


def bundle():
    identity = {"sample": "SYNTHETIC_INERT", "mechanism": "unit_test_only"}
    research = {"research_id": "SYNTHETIC-PAIR-001", "semantic_sha256": sha(core.canonical_bytes(identity)),
                "lineage_sha256": HASH}
    spec = {"schema_version": "qf_research_readiness_spec_v1", "spec_id": research["research_id"],
            "semantic_sha256": research["semantic_sha256"], "semantic_identity": identity,
            "arms": [{"arm": "control_spec"}, {"arm": "challenger_spec"}],
            "data": {"precommitted_events": 2},
            "costs": {"fee_per_side_assumption": "0.0005", "base_slippage_per_side_assumption": "0.0005",
                      "stress_slippage_per_side_assumption": "0.001"}}
    cost = {"native_cashflow_evidence_contract": {
        "schema": "cashflow_evidence_v1", "fee_rate_per_leg": "0.0005",
        "slippage": {"open_rate": "0.0005", "close_rate": "0.0005"},
        "preregistered_stress": {"registration_id": research["research_id"],
                               "open_slippage_rate": "0.001", "close_slippage_rate": "0.001",
                               "additional_fee_rate": "0", "adverse_funding_rate_once": "0"}}}
    events = []
    for offset in range(2):
        timestamp = START + offset * HOUR
        events.append({"event_timestamp_ms": timestamp, "feature_available_ms": timestamp + HOUR,
                       "entry_ms": timestamp + 2 * HOUR, "exit_ms": timestamp + 3 * HOUR,
                       "legacy_sign": 1, "corrected_sign": -1,
                       "signed_notionals_usdt": {
                           "legacy": dict(zip(PAIRS, (100, -50, -50))),
                           "corrected": dict(zip(PAIRS, (-100, 50, 50)))}})
    end = events[-1]["exit_ms"] + HOUR
    b = {"schema": core.SCHEMA, "research": research, "producer_node": "synthetic-producer",
         "consumer_node": "synthetic-worker", "window": {"start_ms": START, "end_ms": end, "cadence_ms": HOUR},
         "spec": artifact(spec), "schedule": artifact({"scope": "feature_only_no_returns", "events": events}),
         "cost_spec": artifact(cost), "execution": {
             "semantics": core.SEMANTICS, "funding_boundary": "(entry_ms,exit_ms]",
             "quantity_model": "fractional_theoretical_fixed_reference_quantity",
             "numeric_model": "exact_decimal_inputs_rational_results_no_rounding_v1",
             "classification": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
             "arms": ["legacy", "corrected"],
             "arm_sign_fields": {"legacy": "legacy_sign", "corrected": "corrected_sign"},
             "arm_spec_ids": {"legacy": "control_spec", "corrected": "challenger_spec"},
             "leg_weights": dict(zip(PAIRS, (100, -50, -50))), "feature_lag_bars": 1,
             "entry_lag_bars": 2, "exit_lag_bars": 3,
             "fee_rate": "0.0005", "base_slippage": "0.0005", "stress_slippage": "0.001"},
         "market": {"exchange": "binanceusdm", "product": "linear_perpetual", "settlement_asset": "USDT",
                    "metadata_source_sha256": HASH, "contracts": []}, "inputs": []}
    for index, pair in enumerate(PAIRS):
        base = pair.split("/")[0]
        symbol = base + "USDT"
        b["market"]["contracts"].append({"pair": pair, "symbol": symbol, "base": base, "quote": "USDT",
            "settlement": "USDT", "contract_type": "PERPETUAL", "multiplier": "1",
            "quantity_step": "0.01", "min_quantity": "0.01", "min_notional": "5"})
        for kind in ("ohlcv", "mark", "funding"):
            if kind == "funding":
                timestamps = [START + 2 * HOUR, START + 3 * HOUR, START + 3 * HOUR + 3,
                              START + 4 * HOUR]
                rows = [{"symbol": symbol, "fundingTime": t, "fundingRate": "0.001",
                         "markPrice": "101"} for t in timestamps]
            else:
                timestamps = None
                rows = [[t, str(100 + n + index), str(102 + n + index), str(99 + n + index),
                         str(101 + n + index), "10", t + HOUR - 1, "1000", 1, "5", "500", "0"]
                        for n, t in enumerate(range(START, end, HOUR))]
            b["inputs"].append({"pair": pair, "symbol": symbol, "kind": kind,
                "schema": "funding_events_utc_ms_v1" if kind == "funding" else "kline_utc_ms_v1",
                "source": {"identity": "synthetic_fixture_no_external_source", "provenance_sha256": HASH,
                           "acquired_at_ms": end, "producing_node": "synthetic-producer", "transform": "raw_json_identity_v1"},
                "coverage": {"start_ms": START, "end_ms": end, "time_zone": "UTC", "missing": "FAIL_CLOSED",
                             "duplicate": "FAIL_CLOSED", "complete": True, "receipt_sha256": HASH,
                             "funding_times_ms": timestamps}, "artifact": artifact(rows)})
    return b


def run(b=None):
    return core.calculate(*pack(bundle() if b is None else b), deadline_monotonic=time.monotonic() + 120)


def val(b=None):
    return core.validate_bundle(*pack(bundle() if b is None else b), deadline_monotonic=time.monotonic() + 120)


def ratio(value):
    return Fraction(int(value["numerator"]), int(value["denominator"]))


def mutate_rows(b, kind, fn):
    component = next(c for c in b["inputs"] if c["kind"] == kind)
    rows = json.loads(component["artifact"]["content"])
    fn(rows)
    component["artifact"] = artifact(rows)


class PairedTests(unittest.TestCase):
    def fails(self, b, code, calculate=False):
        with self.assertRaises(core.CashflowError) as error:
            run(b) if calculate else val(b)
        self.assertEqual(error.exception.code, code)

    def test_quality_never_calls_cashflow(self):
        with patch.object(core, "_leg", side_effect=AssertionError("outcome exposure")):
            q = val()
        self.assertTrue(q["no_economic_results_computed"])
        self.assertEqual(q["events"], 2)
        self.assertEqual(q["arms"], ["legacy", "corrected"])

    def test_complete_two_arms_three_legs(self):
        r = run()["result"]
        for case in r["cases"].values():
            self.assertEqual(len(case["events"]), 2)
            for event in case["events"]:
                self.assertEqual(set(event["arms"]), {"legacy", "corrected"})
                for arm in event["arms"].values():
                    self.assertEqual(len(arm["legs"]), 3)
                    self.assertTrue(arm["reconciled_exactly"])

    def test_exact_reference_quantity_and_adverse_fills(self):
        leg = run()["result"]["cases"]["base"]["events"][0]["arms"]["legacy"]["legs"][0]
        self.assertEqual(ratio(leg["quantity"]), Fraction(100, 102))
        self.assertIsNone(leg["quantity"]["exact_decimal"])
        self.assertEqual(ratio(leg["entry_fill"]), Fraction(102) * Fraction(2001, 2000))
        self.assertEqual(ratio(leg["exit_fill"]), Fraction(103) * Fraction(1999, 2000))
        self.assertFalse(leg["precision_conformance"]["quantity_step_conformant"])
        self.assertFalse(leg["precision_conformance"]["quantity_was_rounded"])

    def test_actual_fill_notional_fee_no_double_slippage(self):
        for arm in run()["result"]["cases"]["base"]["events"][0]["arms"].values():
            for leg in arm["legs"]:
                a = {k: ratio(v) for k, v in leg["amounts"].items()}
                self.assertEqual(a["entry_fee"], ratio(leg["entry_filled_notional"]) / 2000)
                self.assertEqual(a["exit_fee"], ratio(leg["exit_filled_notional"]) / 2000)
                self.assertEqual(a["net"], a["gross_reference"] - a["slippage_cost"] - a["fees"] + a["funding"])
                self.assertEqual(a["net"], a["gross_filled"] - a["fees"] + a["funding"])
                self.assertGreater(a["slippage_cost"], 0)

    def test_adjacent_same_direction_closes_and_reopens(self):
        events = run()["result"]["cases"]["base"]["events"]
        first = events[0]["arms"]["legacy"]["legs"][0]
        second = events[1]["arms"]["legacy"]["legs"][0]
        self.assertEqual(first["exit_ms"], second["entry_ms"])
        self.assertGreater(ratio(first["signed_quantity"]), 0)
        self.assertGreater(ratio(second["signed_quantity"]), 0)
        self.assertNotEqual(ratio(first["quantity"]), ratio(second["quantity"]))
        self.assertGreater(ratio(first["amounts"]["exit_fee"]), 0)
        self.assertGreater(ratio(second["amounts"]["entry_fee"]), 0)

    def test_boundary_funding_owned_once_by_closing_position(self):
        events = run()["result"]["cases"]["base"]["events"]
        for arm in ("legacy", "corrected"):
            first = events[0]["arms"][arm]["legs"][0]["funding_payments"]
            second = events[1]["arms"][arm]["legs"][0]["funding_payments"]
            self.assertEqual([p["timestamp_ms"] for p in first], [START + 3 * HOUR])
            self.assertEqual([p["timestamp_ms"] for p in second], [START + 3 * HOUR + 3, START + 4 * HOUR])
            self.assertEqual(len({p["timestamp_ms"] for p in first + second}), 3)

    def test_funding_uses_signed_quantity_and_actual_event_mark(self):
        e = run()["result"]["cases"]["base"]["events"][0]
        for arm, sign in (("legacy", 1), ("corrected", -1)):
            leg = e["arms"][arm]["legs"][0]
            self.assertEqual(ratio(leg["amounts"]["funding"]), -sign * Fraction(100, 102) * 101 / 1000)

    def test_negative_funding_rate(self):
        b = bundle()
        mutate_rows(b, "funding", lambda rows: rows[1].update(fundingRate="-0.001"))
        a = run(b)["result"]["cases"]["base"]["events"][0]["arms"]["legacy"]["legs"][0]
        self.assertGreater(ratio(a["amounts"]["funding"]), 0)

    def test_funding_optional_regular_type_preserves_cashflow(self):
        b = bundle()
        baseline = run(b)["result"]["cases"]
        for c in b["inputs"]:
            if c["kind"] == "funding":
                rows = json.loads(c["artifact"]["content"])
                for row in rows:
                    row["rateType"] = "Regular"
                c["artifact"] = artifact(rows)
        self.assertTrue(val(b)["no_economic_results_computed"])
        self.assertEqual(run(b)["result"]["cases"], baseline)

    def test_funding_unknown_rate_type_rejected(self):
        for rate_type in ("regular", "Special", "", None, True, 1, {"value": "Regular"}):
            with self.subTest(rate_type=rate_type):
                b = bundle()
                mutate_rows(b, "funding", lambda rows: rows[0].update(rateType=rate_type))
                self.fails(b, "unsupported_funding_rate_type")

    def test_funding_arbitrary_extra_field_rejected(self):
        for extra in ({"other": "Regular"}, {"rateType": "Regular", "other": 1}):
            with self.subTest(extra=extra):
                b = bundle()
                mutate_rows(b, "funding", lambda rows: rows[0].update(extra))
                self.fails(b, "schema_fields_mismatch")

    def test_actual_81_funding_rows_current_core_quality_only(self):
        root = HERE / "prepared"
        pins = json.loads((root / "task-bound-pins.json").read_bytes())
        raw = (root / ("qf_research_artifact_" + pins["bundle_sha256"] + ".json")).read_bytes()
        with patch.object(core, "calculate", side_effect=AssertionError("real PnL forbidden")), \
                patch.object(core, "_leg", side_effect=AssertionError("real leg PnL forbidden")):
            q = core.validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 120)
        self.assertTrue(q["no_economic_results_computed"])
        self.assertEqual(q["events"], 73)
        self.assertEqual(q["legs_per_arm"], 219)
        self.assertEqual(sum(c["rows"] for c in q["provenance"] if c["kind"] == "funding"), 81)
        self.assertEqual(q["pins"]["spec_sha256"], "014480a0d986a4d211b39cfb8bec1b2ed73340c3a3d2ba07cf6b317a8e67644e")
        self.assertEqual(q["pins"]["schedule_sha256"], "0494c6badd71a8cf49574c1e3739c0e61f646836a953bab0409eac61b3529e1d")

    def test_stress_and_base_pair_totals(self):
        r = run()["result"]
        for case in r["cases"].values():
            nets = {a: ratio(t["net"]) for a, t in case["arm_totals"].items()}
            self.assertEqual(ratio(case["second_minus_first_net"]), nets["corrected"] - nets["legacy"])
            self.assertEqual(ratio(case["second_minus_first_net"]),
                             sum(ratio(e["second_minus_first_net"]) for e in case["events"]))
        for arm in ("legacy", "corrected"):
            self.assertGreater(ratio(r["cases"]["base"]["arm_totals"][arm]["net"]),
                               ratio(r["cases"]["stress"]["arm_totals"][arm]["net"]))

    def test_no_native_independent_or_live_claim(self):
        r = run()["result"]
        for key in ("formal_acceptance", "native_freqtrade_export", "live_execution", "independent_mechanism_increment"):
            self.assertFalse(r[key])
        self.assertIn("GOVERNANCE_REVIEW_REQUIRED", r["quality"]["semantics_status"])

    def test_deterministic_replay_and_report_recompute(self):
        b = bundle()
        report = run(b)
        self.assertEqual(report, run(b))
        verification = core.verify_report(*pack(b), report, deadline_monotonic=time.monotonic() + 120)
        self.assertTrue(verification["recomputed"])
        self.assertEqual(report["result_sha256"], sha(core.canonical_bytes(report["result"])))

    def test_report_mutation_rejected(self):
        b = bundle()
        report = run(b)
        report["result"]["formal_acceptance"] = True
        with self.assertRaisesRegex(core.CashflowError, "report_mismatch"):
            core.verify_report(*pack(b), report, deadline_monotonic=time.monotonic() + 120)

    def test_restart_process_determinism(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=os.pathsep.join((str(HERE), str(HELPER_DIR))))
        command = [sys.executable, "-B", "-c", "import test_paired_calibration as t; print(t.run()['result_sha256'])"]
        first = subprocess.check_output(command, env=env, timeout=10)
        second = subprocess.check_output(command, env=env, timeout=10)
        self.assertEqual(first, second)

    def cli(self, directory, b=None, pins_change=None, extra=None, binding="a" * 64):
        root = Path(directory)
        raw, pins = pack(bundle() if b is None else b)
        if pins_change:
            pins_change(pins)
        (root / "input.json").write_bytes(raw)
        (root / "pins.json").write_bytes(core.canonical_bytes(pins))
        command = [sys.executable, "-B", str(HERE / "qf_paired_calibration.py"),
                   "--input", str(root / "input.json"), "--input-sha256", sha(raw),
                   "--pins", str(root / "pins.json"), "--output", str(root / "output.json"),
                   "--timeout-seconds", "60"]
        if binding is not None:
            command.extend(["--execution-binding-sha256", binding])
        if extra:
            command.extend(extra)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(HELPER_DIR))
        return subprocess.run(command, env=env, capture_output=True, timeout=10)

    def test_cli_bounded_output_metering_and_nonmonetary_stdout(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            p = self.cli(directory)
            self.assertEqual(p.returncode, 0, p.stderr)
            status = json.loads(p.stdout)
            self.assertEqual(set(status), {"status", "result_sha256", "output_sha256", "output_bytes"})
            raw = (Path(directory) / "output.json").read_bytes()
            output = json.loads(raw)
            self.assertEqual(status["output_sha256"], sha(raw))
            self.assertEqual(status["output_bytes"], len(raw))
            self.assertEqual(output["result_sha256"], sha(core.canonical_bytes(output["result"])))
            self.assertGreaterEqual(float(output["metering"]["cpu_seconds"]), 0)
            self.assertEqual(output["execution_binding_sha256"], "a" * 64)
            marker = json.loads((Path(directory) / "output.json.computing").read_bytes())
            self.assertEqual(marker["execution_binding_sha256"], output["execution_binding_sha256"])
            pure = {k: output[k] for k in ("result", "result_sha256", "result_bytes")}
            self.assertTrue(core.verify_report(*pack(bundle()), pure, deadline_monotonic=time.monotonic() + 120)["recomputed"])

    def cli_inprocess(self, directory):
        root = Path(directory)
        raw, pins = pack(bundle())
        (root / "input.json").write_bytes(raw)
        (root / "pins.json").write_bytes(core.canonical_bytes(pins))
        argv = ["paired", "--input", str(root / "input.json"), "--input-sha256", sha(raw),
                "--pins", str(root / "pins.json"), "--execution-binding-sha256", "a" * 64,
                "--output", str(root / "output.json"), "--timeout-seconds", "60"]
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(out), redirect_stderr(err):
            code = core._cli()
        return code, out.getvalue(), err.getvalue()

    def test_cli_completion_binds_exact_final_bytes_and_all_input_pins(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            self.assertEqual(self.cli(directory).returncode, 0)
            root = Path(directory)
            raw = (root / "output.json").read_bytes()
            completed = json.loads((root / "output.json.completed").read_bytes())
            self.assertEqual(completed, {
                "schema": "qf_paired_cli_completion_v1", "output_sha256": sha(raw), "output_bytes": len(raw),
                "execution_binding_sha256": "a" * 64,
                "input_sha256": sha((root / "input.json").read_bytes()),
                "pins_sha256": sha((root / "pins.json").read_bytes())})
            self.assertFalse((root / "output.json.completed.partial").exists())

    def test_cli_mutation_with_recomputed_selfdigest_breaks_completion(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            self.assertEqual(self.cli(directory).returncode, 0)
            root = Path(directory)
            completed_raw = (root / "output.json.completed").read_bytes()
            completed = json.loads(completed_raw)
            report = json.loads((root / "output.json").read_bytes())
            case = next(iter(report["result"]["cases"].values()))
            total = next(iter(case["arm_totals"].values()))
            total["net"]["numerator"] = "999999999"
            result_raw = core.canonical_bytes(report["result"])
            report.update(result_sha256=sha(result_raw), result_bytes=len(result_raw))
            tampered = core.canonical_bytes(report)
            (root / "output.json").write_bytes(tampered)
            self.assertEqual(report["result_sha256"], sha(core.canonical_bytes(report["result"])))
            self.assertNotEqual(sha(tampered), completed["output_sha256"])
            self.assertEqual((root / "output.json.completed").read_bytes(), completed_raw)

    def test_cli_metering_mutation_breaks_completion_not_pure_hash(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            self.assertEqual(self.cli(directory).returncode, 0)
            root = Path(directory)
            completed = json.loads((root / "output.json.completed").read_bytes())
            report = json.loads((root / "output.json").read_bytes())
            report["metering"]["cpu_seconds"] = "900.000000000"
            self.assertEqual(report["result_sha256"], sha(core.canonical_bytes(report["result"])))
            self.assertNotEqual(sha(core.canonical_bytes(report)), completed["output_sha256"])

    def test_cli_whitespace_mutation_breaks_exact_byte_completion(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            self.assertEqual(self.cli(directory).returncode, 0)
            root = Path(directory)
            raw = (root / "output.json").read_bytes()
            completed = json.loads((root / "output.json.completed").read_bytes())
            self.assertEqual(json.loads(raw), json.loads(raw + b" "))
            self.assertNotEqual(sha(raw + b" "), completed["output_sha256"])
            self.assertNotEqual(len(raw + b" "), completed["output_bytes"])

    def test_cli_orphan_completion_or_partial_prevents_calculation(self):
        for suffix in (".completed", ".completed.partial"):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
                root = Path(directory)
                (root / ("output.json" + suffix)).write_bytes(b"{}")
                p = self.cli(directory)
                self.assertEqual(p.returncode, 2)
                self.assertEqual(json.loads(p.stderr)["code"], "prior_attempt_recover_only")
                self.assertFalse((root / "output.json.computing").exists())

    def test_cli_missing_completion_never_recreated_from_output(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            self.assertEqual(self.cli(directory).returncode, 0)
            root = Path(directory)
            before = (root / "output.json").read_bytes()
            (root / "output.json.completed").unlink()
            self.assertEqual(self.cli(directory).returncode, 2)
            self.assertEqual((root / "output.json").read_bytes(), before)
            self.assertFalse((root / "output.json.completed").exists())

    def test_cli_crash_between_output_and_completion_is_gap_no_rerun(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            root = Path(directory)
            original_link = os.link
            def crash(source, destination, *args, **kwargs):
                if str(destination).endswith(".completed"):
                    raise OSError("injected completion publication interruption")
                return original_link(source, destination, *args, **kwargs)
            with patch.object(os, "link", side_effect=crash), patch.object(core, "calculate", wraps=core.calculate) as calc:
                code, out, err = self.cli_inprocess(directory)
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(err)["code"], "completion_custody_gap")
            self.assertEqual(out, "")
            calc.assert_called_once()
            before = (root / "output.json").read_bytes()
            self.assertFalse((root / "output.json.completed").exists())
            self.assertEqual(self.cli(directory).returncode, 2)
            self.assertEqual((root / "output.json").read_bytes(), before)
            self.assertFalse((root / "output.json.completed").exists())

    def test_cli_output_fsync_happens_before_atomic_completion_publication(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            root = Path(directory)
            real_fsync, real_link = os.fsync, os.link
            synced = []
            def fsync(fd):
                result = real_fsync(fd)
                path = root / "output.json"
                if path.exists() and os.fstat(fd).st_ino == path.stat().st_ino:
                    synced.append(path.read_bytes())
                return result
            def link(source, destination, *args, **kwargs):
                if str(destination).endswith(".completed"):
                    self.assertTrue(synced)
                    self.assertEqual(synced[-1], (root / "output.json").read_bytes())
                    self.assertFalse(Path(destination).exists())
                return real_link(source, destination, *args, **kwargs)
            with patch.object(os, "fsync", side_effect=fsync), patch.object(os, "link", side_effect=link):
                code, out, err = self.cli_inprocess(directory)
            self.assertEqual(code, 0, err)
            self.assertTrue((root / "output.json.completed").exists())

    def test_cli_output_fsync_failure_cannot_publish_completion(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            root = Path(directory)
            real_fsync = os.fsync
            def fail(fd):
                path = root / "output.json"
                if path.exists() and os.fstat(fd).st_ino == path.stat().st_ino:
                    raise OSError("injected final output fsync failure")
                return real_fsync(fd)
            with patch.object(os, "fsync", side_effect=fail):
                code, out, err = self.cli_inprocess(directory)
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(err)["code"], "completion_custody_gap")
            self.assertTrue((root / "output.json").exists())
            self.assertFalse((root / "output.json.completed").exists())

    def test_cli_missing_execution_binding_rejected(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            p = self.cli(directory, binding=None)
            self.assertEqual(p.returncode, 2)
            self.assertIn(b"--execution-binding-sha256", p.stderr)
            self.assertFalse((Path(directory) / "output.json.computing").exists())
            self.assertFalse((Path(directory) / "output.json").exists())

    def test_cli_invalid_execution_binding_rejected_before_marker(self):
        for invalid in ("", "abc", "g" * 64, "A" * 64, "a" * 63, "a" * 65):
            with self.subTest(binding=invalid):
                with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
                    p = self.cli(directory, binding=invalid)
                    self.assertEqual(p.returncode, 2)
                    self.assertEqual(json.loads(p.stderr)["code"], "invalid_sha256")
                    self.assertFalse((Path(directory) / "output.json.computing").exists())

    def test_cli_different_claim_binding_same_input_keeps_pure_hash(self):
        results = []
        for binding in ("a" * 64, "b" * 64):
            with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
                p = self.cli(directory, binding=binding)
                self.assertEqual(p.returncode, 0, p.stderr)
                report = json.loads((Path(directory) / "output.json").read_bytes())
                marker = json.loads((Path(directory) / "output.json.computing").read_bytes())
                self.assertEqual(report["execution_binding_sha256"], binding)
                self.assertEqual(marker["execution_binding_sha256"], binding)
                results.append(report)
        self.assertEqual(results[0]["result"], results[1]["result"])
        self.assertEqual(results[0]["result_sha256"], results[1]["result_sha256"])
        self.assertNotEqual(results[0]["execution_binding_sha256"], results[1]["execution_binding_sha256"])

    def test_cli_copied_old_output_and_marker_not_recomputed_or_rebound(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as first:
            self.assertEqual(self.cli(first, binding="a" * 64).returncode, 0)
            with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as second:
                for name in ("output.json", "output.json.computing"):
                    (Path(second) / name).write_bytes((Path(first) / name).read_bytes())
                p = self.cli(second, binding="b" * 64)
                self.assertEqual(p.returncode, 2)
                self.assertEqual(json.loads(p.stderr)["code"], "output_custody_conflict")
                for name in ("output.json", "output.json.computing"):
                    self.assertEqual(json.loads((Path(second) / name).read_bytes())["execution_binding_sha256"], "a" * 64)

    def test_cli_copied_marker_only_never_rebound_to_new_claim(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            marker = Path(directory) / "output.json.computing"
            original = core.canonical_bytes({"execution_binding_sha256": "a" * 64})
            marker.write_bytes(original)
            p = self.cli(directory, binding="b" * 64)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(json.loads(p.stderr)["code"], "prior_attempt_recover_only")
            self.assertEqual(marker.read_bytes(), original)
            self.assertFalse((Path(directory) / "output.json").exists())

    def test_cli_repeat_preserves_original_no_recompute(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            self.assertEqual(self.cli(directory).returncode, 0)
            path = Path(directory) / "output.json"
            before = path.read_bytes()
            second = self.cli(directory)
            self.assertEqual(second.returncode, 2)
            self.assertEqual(json.loads(second.stderr)["code"], "output_custody_conflict")
            self.assertEqual(path.read_bytes(), before)

    def test_cli_interrupted_marker_prevents_new_calculation(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            (Path(directory) / "output.json.computing").write_bytes(b"{}")
            p = self.cli(directory)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(json.loads(p.stderr)["code"], "prior_attempt_recover_only")
            self.assertFalse((Path(directory) / "output.json").exists())

    def test_cli_partial_prevents_new_calculation(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            (Path(directory) / "output.json.partial").write_bytes(b"{")
            self.assertEqual(self.cli(directory).returncode, 2)
            self.assertFalse((Path(directory) / "output.json").exists())

    def test_cli_wrong_task_pins_fail_before_marker(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            p = self.cli(directory, pins_change=lambda pins: pins.update(consumer_node="OTHER"))
            self.assertEqual(p.returncode, 2)
            self.assertEqual(json.loads(p.stderr)["code"], "consumer_mismatch")
            self.assertFalse((Path(directory) / "output.json.computing").exists())

    def test_cli_wrong_source_data_hash_no_output(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            b = bundle()
            b["inputs"][0]["artifact"]["content"] += " "
            p = self.cli(directory, b)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(json.loads(p.stderr)["code"], "hash_mismatch")
            self.assertFalse((Path(directory) / "output.json").exists())

    def test_cli_timeout_upper_bound(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            p = self.cli(directory, extra=["--timeout-seconds", "1801"])
            self.assertEqual(p.returncode, 2)
            self.assertFalse((Path(directory) / "output.json").exists())

    def test_cli_output_symlink_refused(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-cli-", dir=HERE) as directory:
            target = Path(directory) / "retained.json"
            target.write_bytes(b"retained")
            (Path(directory) / "output.json").symlink_to(target)
            p = self.cli(directory)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(target.read_bytes(), b"retained")

    def test_decimal_context_does_not_round_results(self):
        expected = run()
        with localcontext() as ctx:
            ctx.prec = 2
            self.assertEqual(run(), expected)

    def test_wrong_bundle_hash(self):
        raw, pins = pack(bundle())
        with self.assertRaisesRegex(core.CashflowError, "hash_mismatch"):
            core.validate_bundle(raw + b" ", pins, deadline_monotonic=time.monotonic() + 120)

    def test_wrong_artifact_hash(self):
        b = bundle()
        b["inputs"][0]["artifact"]["content"] += " "
        self.fails(b, "hash_mismatch")

    def test_wrong_pin(self):
        raw, pins = pack(bundle())
        pins["spec_sha256"] = HASH
        with self.assertRaisesRegex(core.CashflowError, "pin_mismatch"):
            core.validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 120)

    def test_wrong_research_identity(self):
        raw, pins = pack(bundle())
        pins["research_id"] = "OTHER"
        with self.assertRaisesRegex(core.CashflowError, "research_identity_mismatch"):
            core.validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 120)

    def test_wrong_lineage(self):
        raw, pins = pack(bundle())
        pins["lineage_sha256"] = "2" * 64
        with self.assertRaisesRegex(core.CashflowError, "research_identity_mismatch"):
            core.validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 120)

    def test_wrong_consumer(self):
        raw, pins = pack(bundle())
        pins["consumer_node"] = "OTHER"
        with self.assertRaisesRegex(core.CashflowError, "consumer_mismatch"):
            core.validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 120)

    def test_wrong_spec_semantic_hash(self):
        b = bundle()
        replace_artifact(b, "spec", lambda spec: spec["semantic_identity"].update(new=True))
        self.fails(b, "semantic_hash_mismatch")

    def test_missing_mark_component(self):
        b = bundle()
        b["inputs"].pop(1)
        self.fails(b, "component_count_mismatch")

    def test_duplicate_component(self):
        b = bundle()
        b["inputs"][1] = copy.deepcopy(b["inputs"][0])
        self.fails(b, "component_identity_mismatch")

    def test_gap_ohlcv(self):
        b = bundle()
        mutate_rows(b, "ohlcv", lambda rows: rows.pop(2))
        self.fails(b, "incomplete_source_coverage")

    def test_gap_mark(self):
        b = bundle()
        mutate_rows(b, "mark", lambda rows: rows.pop())
        self.fails(b, "incomplete_source_coverage")

    def test_gap_funding_receipt(self):
        b = bundle()
        mutate_rows(b, "funding", lambda rows: rows.pop(1))
        self.fails(b, "incomplete_source_coverage")

    def test_funding_explicit_empty_receipt_not_zero_fill(self):
        b = bundle()
        for c in b["inputs"]:
            if c["kind"] == "funding":
                c["artifact"] = artifact([])
                c["coverage"]["funding_times_ms"] = []
        self.assertIn("RECEIPT_ATTESTED", val(b)["data_completeness"])
        self.assertEqual(ratio(run(b)["result"]["cases"]["base"]["arm_totals"]["legacy"]["funding"]), 0)

    def test_duplicate_rows_all_kinds(self):
        for kind in ("ohlcv", "mark", "funding"):
            with self.subTest(kind=kind):
                b = bundle()
                mutate_rows(b, kind, lambda rows: rows.insert(1, rows[0]))
                self.fails(b, "row_duplicate_order_or_window")

    def test_missing_coverage_receipt(self):
        b = bundle()
        b["inputs"][0]["coverage"]["receipt_sha256"] = None
        self.fails(b, "invalid_sha256")

    def test_wrong_source_transform(self):
        b = bundle()
        b["inputs"][0]["source"]["transform"] = "forward_fill"
        self.fails(b, "source_provenance_mismatch")

    def test_wrong_source_schema(self):
        b = bundle()
        b["inputs"][0]["schema"] = "hourly-funding-innerjoin"
        self.fails(b, "source_schema_mismatch")

    def test_wrong_market(self):
        b = bundle()
        b["market"]["product"] = "spot"
        self.fails(b, "unsupported_market")

    def test_wrong_symbol(self):
        b = bundle()
        b["inputs"][0]["symbol"] = "WRONGUSDT"
        self.fails(b, "component_identity_mismatch")

    def test_wrong_contract(self):
        b = bundle()
        b["market"]["contracts"][0]["contract_type"] = "CURRENT_QUARTER"
        self.fails(b, "contract_identity_mismatch")

    def test_funding_wrong_symbol(self):
        b = bundle()
        mutate_rows(b, "funding", lambda rows: rows[0].update(symbol="WRONGUSDT"))
        self.fails(b, "funding_symbol_mismatch")

    def test_future_funding(self):
        b = bundle()
        mutate_rows(b, "funding", lambda rows: rows[-1].update(fundingTime=b["window"]["end_ms"]))
        self.fails(b, "row_duplicate_order_or_window")

    def test_future_bar(self):
        b = bundle()
        def append(rows):
            row = copy.deepcopy(rows[-1])
            row[0] += HOUR
            row[6] += HOUR
            rows.append(row)
        mutate_rows(b, "ohlcv", append)
        self.fails(b, "row_duplicate_order_or_window")

    def test_zero_lag_or_time_shift(self):
        b = bundle()
        replace_artifact(b, "schedule", lambda s: s["events"][0].update(entry_ms=START + HOUR))
        self.fails(b, "schedule_timing_mismatch")

    def test_timezone_misalignment(self):
        b = bundle()
        b["inputs"][0]["coverage"]["time_zone"] = "Asia/Shanghai"
        self.fails(b, "coverage_contract_mismatch")

    def test_inexact_bar_close(self):
        b = bundle()
        mutate_rows(b, "ohlcv", lambda rows: rows[0].__setitem__(6, START + HOUR))
        self.fails(b, "bar_time_mismatch")

    def test_empty_or_excess_schedule(self):
        b = bundle()
        replace_artifact(b, "schedule", lambda s: s.update(events=[]))
        self.fails(b, "event_count_bound")

    def test_duplicate_events(self):
        b = bundle()
        replace_artifact(b, "schedule", lambda s: s["events"].__setitem__(1, s["events"][0]))
        self.fails(b, "duplicate_unordered_or_overlapping_event")

    def test_reordered_schedule(self):
        b = bundle()
        replace_artifact(b, "schedule", lambda s: s["events"].reverse())
        self.fails(b, "duplicate_unordered_or_overlapping_event")

    def test_incomplete_basket(self):
        b = bundle()
        replace_artifact(b, "schedule", lambda s: s["events"][0]["signed_notionals_usdt"]["legacy"].pop(PAIRS[0]))
        self.fails(b, "incomplete_basket")

    def test_weight_mutation(self):
        b = bundle()
        replace_artifact(b, "schedule", lambda s: s["events"][0]["signed_notionals_usdt"]["legacy"].update({PAIRS[0]: 99}))
        self.fails(b, "notional_binding_mismatch")

    def test_bool_sign(self):
        b = bundle()
        replace_artifact(b, "schedule", lambda s: s["events"][0].update(legacy_sign=True))
        self.fails(b, "invalid_sign")

    def test_cost_change(self):
        b = bundle()
        b["execution"]["fee_rate"] = "0.0001"
        self.fails(b, "cost_mismatch")

    def test_inclusive_entry_rejected(self):
        b = bundle()
        b["execution"]["funding_boundary"] = "[entry_ms,exit_ms]"
        self.fails(b, "unsupported_execution_semantics")

    def test_float_and_nan_rejected(self):
        for bad in (0.0005, "NaN", "Infinity", "1e1000", True):
            with self.subTest(bad=bad):
                b = bundle()
                b["execution"]["fee_rate"] = bad
                with self.assertRaises(core.CashflowError):
                    val(b)

    def test_duplicate_json_keys(self):
        raw = b'{"schema":"a","schema":"b"}'
        _, pins = pack(bundle())
        pins["bundle_sha256"] = sha(raw)
        with self.assertRaisesRegex(core.CashflowError, "duplicate_json_key"):
            core.validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 120)

    def test_wrong_bundle_schema(self):
        b = bundle()
        b["schema"] = "v2"
        self.fails(b, "unsupported_schema")

    def test_unknown_fields_no_silent_fallback(self):
        b = bundle()
        b["self_fetch"] = True
        self.fails(b, "schema_fields_mismatch")

    def test_deadline_before_validation(self):
        with self.assertRaisesRegex(core.CashflowError, "deadline_exceeded"):
            core.validate_bundle(*pack(bundle()), deadline_monotonic=time.monotonic() - 1)

    def test_deadline_during_calculation(self):
        b = bundle()
        original = core._leg
        count = 0
        def interrupted(*args, **kwargs):
            nonlocal count
            count += 1
            result = original(*args, **kwargs)
            clock.return_value = 2000
            return result
        with patch.object(core.time, "monotonic", return_value=1000) as clock:
            with patch.object(core, "_leg", interrupted):
                self.fails(b, "deadline_exceeded", calculate=True)
        self.assertEqual(count, 2)

    def test_deadline_cannot_exceed_1800(self):
        with self.assertRaisesRegex(core.CashflowError, "deadline_bound"):
            core.validate_bundle(*pack(bundle()), deadline_monotonic=time.monotonic() + 1801)

    def test_artifact_byte_bound(self):
        raw = b" " * (core.MAX_BYTES + 1)
        _, pins = pack(bundle())
        pins["bundle_sha256"] = sha(raw)
        with self.assertRaisesRegex(core.CashflowError, "artifact_byte_limit"):
            core.validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 120)

    def test_output_bound(self):
        with patch.object(core, "MAX_OUTPUT_BYTES", 100):
            self.fails(bundle(), "serialized_byte_limit", calculate=True)

    def test_embedded_artifact_over_four_kib_allowed_bounded(self):
        b = bundle()
        spec = json.loads(b["spec"]["content"])
        spec["bounded_notes"] = ["x" * 4000, "y" * 4000]
        b["spec"] = artifact(spec)
        self.assertGreater(len(b["spec"]["content"]), 4096)
        self.assertEqual(val(b)["events"], 2)

    def test_embedded_artifact_one_mib_bound(self):
        b = bundle()
        b["spec"]["content"] = " " * (core.MAX_COMPONENT_BYTES + 1)
        b["spec"]["sha256"] = sha(b["spec"]["content"].encode())
        self.fails(b, "artifact_byte_limit")

    def test_semantic_nan_rejected(self):
        raw = b'{"x":NaN}'
        with self.assertRaisesRegex(core.CashflowError, "nonfinite_number"):
            core._parse(raw, 1024, time.monotonic() + 120)

    def test_mutated_source_fails_external_input_pin(self):
        b = bundle()
        _, pins = pack(b)
        b["inputs"][0]["source"]["identity"] = "other_source"
        raw, _ = pack(b)
        with self.assertRaisesRegex(core.CashflowError, "hash_mismatch"):
            core.validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 120)

    def test_quantity_precision_unknown_explicit(self):
        b = bundle()
        for c in b["market"]["contracts"]:
            c.update(quantity_step=None, min_quantity=None, min_notional=None)
        p = run(b)["result"]["cases"]["base"]["events"][0]["arms"]["legacy"]["legs"][0]["precision_conformance"]
        self.assertIsNone(p["quantity_step_conformant"])
        self.assertIsNone(p["entry_minimum_notional_conformant"])

    def test_semantic_definition_frozen_hash_quality_only(self):
        spec = json.loads((PREPARED / "frozen/research-spec.json").read_bytes())
        self.assertEqual(sha(core.canonical_bytes(spec["semantic_identity"])), spec["semantic_sha256"])

    def test_arithmetic_bound(self):
        with self.assertRaisesRegex(core.CashflowError, "exact_arithmetic_limit"):
            core.exact(Fraction(1, 1 << (core.MAX_BITS + 1)))

    def test_decimal_render_scale_bound(self):
        with self.assertRaisesRegex(core.CashflowError, "exact_decimal_scale_limit"):
            core.exact(Fraction(1, 2 ** 4097))

    def test_exact_encoding_finite_and_recurring(self):
        self.assertEqual(core.exact(Fraction(-1, 8))["exact_decimal"], "-0.125")
        self.assertEqual(core.exact(0)["exact_decimal"], "0")
        self.assertEqual(core.exact(Fraction(1, 40))["exact_decimal"], "0.025")
        self.assertIsNone(core.exact(Fraction(1, 3))["exact_decimal"])

    def test_seeded_synthetic_price_fuzz(self):
        rng = random.Random(713)
        for _ in range(12):
            b = bundle()
            for c in b["inputs"]:
                if c["kind"] in ("ohlcv", "mark"):
                    rows = json.loads(c["artifact"]["content"])
                    for row in rows:
                        p = rng.randrange(50, 500)
                        row[1:5] = [str(p), str(p + 3), str(p - 3), str(p + 1)]
                    c["artifact"] = artifact(rows)
            r = run(b)
            self.assertEqual(r, run(b))
            for case in r["result"]["cases"].values():
                self.assertTrue(case["reconciled_exactly"])

    def test_frozen_inputs_identity_only_no_outcome(self):
        pins = {"research-spec.json": "014480a0d986a4d211b39cfb8bec1b2ed73340c3a3d2ba07cf6b317a8e67644e",
                "schedule.json": "0494c6badd71a8cf49574c1e3739c0e61f646836a953bab0409eac61b3529e1d"}
        for name, digest in pins.items():
            self.assertEqual(sha((PREPARED / "frozen" / name).read_bytes()), digest)
        schedule = json.loads((PREPARED / "frozen/schedule.json").read_bytes())["events"]
        self.assertEqual(len(schedule), 73)
        self.assertEqual(len({e["event_timestamp_ms"] for e in schedule}), 73)
        self.assertEqual(sum(a["exit_ms"] == b["entry_ms"] for a, b in zip(schedule, schedule[1:])), 25)
        for e in schedule:
            self.assertEqual(e["entry_ms"] - e["event_timestamp_ms"], 2 * HOUR)
            self.assertEqual(e["exit_ms"] - e["event_timestamp_ms"], 3 * HOUR)
        prepared = json.loads((PREPARED / "PREPARED-INPUT.json").read_bytes())
        for c in prepared["components"]:
            self.assertEqual(sha((PREPARED / c["path"]).read_bytes()), c["sha256"])

    def test_frozen_raw_quality_only_no_cashflows(self):
        prepared = json.loads((PREPARED / "PREPARED-INPUT.json").read_bytes())
        start, end = prepared["window"]["start_inclusive_ms"], prepared["window"]["end_exclusive_ms"]
        with patch.object(core, "calculate", side_effect=AssertionError("no real outcome")):
            for c in prepared["components"]:
                raw = (PREPARED / c["path"]).read_bytes()
                rows = core._artifact({"sha256": c["sha256"], "content": raw.decode()}, time.monotonic() + 120)
                self.assertEqual(len(rows), c["rows"])
                if c["component"] == "funding":
                    timestamps = [r["fundingTime"] for r in rows]
                    self.assertEqual(timestamps, sorted(set(timestamps)))
                    self.assertTrue(all(start <= t < end for t in timestamps))
                    for row in rows:
                        self.assertEqual(row["symbol"], c["symbol"])
                        core._decimal(row["fundingRate"], "rate", Decimal(-1), Decimal(1))
                        self.assertGreater(core._decimal(row["markPrice"], "mark"), 0)
                else:
                    self.assertEqual([r[0] for r in rows], list(range(start, end, HOUR)))
                    for row in rows:
                        self.assertEqual(len(row), 12)
                        self.assertEqual(row[6], row[0] + HOUR - 1)
                        o, h, low, close = [core._decimal(v, "price") for v in row[1:5]]
                        self.assertTrue(0 < low <= min(o, close) <= max(o, close) <= h)


if __name__ == "__main__":
    unittest.main(verbosity=2)
