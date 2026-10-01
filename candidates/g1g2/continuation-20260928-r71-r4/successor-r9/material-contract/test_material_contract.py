"""Read-only bounded engineering tests. Mocked custody is NOT real07 evidence."""
import copy
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
D = HERE.parents[1]
B = D.parent
sys.path[:0] = [str(HERE), str(D / "successor-r8/shadow04/candidate"),
    str(D / "parentless-publication-r7/candidate"),
    str(D / "parentless-publication-r7/source/10_scripts"),
    str(D / "transport-r4/bundle/g1g2-ascent-20260926/research/candidate"),
    str(B / "fresh-source/10_scripts"), str(B / "fresh-report/10_scripts")]

METRICS = {"network_attempts": 0, "write_attempts": 0, "subprocess_attempts": 0}


def audit(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system"}:
        key = "network_attempts" if event.startswith("socket.") else "subprocess_attempts"
        METRICS[key] += 1
        raise RuntimeError("offline test: " + event)
    if event == "open":
        _, mode, flags = args
        if (mode and any(c in mode for c in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024):
            METRICS["write_attempts"] += 1
            raise RuntimeError("read-only test")
    if event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir"}:
        METRICS["write_attempts"] += 1
        raise RuntimeError("read-only test")


sys.addaudithook(audit)
import research_material_contract as candidate
import research_proposal_interface as legacy
import research_development_materializer as materializer
import deterministic_hypothesis_dsl as dsl

spec = importlib.util.spec_from_file_location("retained_interface_tests", D / "successor-r8/interface/test_interface.py")
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)


class MaterialTests(old.InterfaceTests):
    # Override inherited writing test; the original remains untouched.
    @unittest.skip("original creates temporary files; out of this task's write scope")
    def test_unknown_interface_and_mutation_fail(self):
        pass

    def evidence(self):
        start = self.manifest["requested_window"]["start_inclusive_ms"]
        end = start + (9744 + 240) * candidate.HOUR
        from datetime import datetime, timezone
        timerange = "20250601-" + datetime.fromtimestamp(end / 1000, timezone.utc).strftime("%Y%m%d")
        rows = [[end - (48-i)*candidate.HOUR, 1, 1, 1, 1, 1] for i in range(48)]
        ref = {"path": "synthetic", "sha256": "1" * 64}
        member = {"artifact_path": "data.json", "component": "ohlcv", "sha256": "2" * 64,
                  "expected_cadence_ms": candidate.HOUR, "timestamp_alignment": "exact",
                  "coverage": {"start_inclusive_ms": start, "end_exclusive_ms": end},
                  "source": {"fixture": "synthetic only"}}
        manifest = {"requested_window": {"start_inclusive_ms": start, "end_exclusive_ms": end},
                    "components": [member], "source_identity": "synthetic", "source_provenance": "synthetic",
                    "producer_node": "synthetic", "acquisition": {"acquired_at_utc": "2025-06-01T00:00:00Z"}}
        proof = {"descriptor": {"source_inputs": {k: ref for k in ("bundle", "manifest", "task")},
                               "projection_reference": ref}, "projection": {
            "sample_class": candidate.SAMPLE, "time_semantics": {"no_fill": True},
            "feature_scope": self.scope,
            "ohlcv": {"member_path": "data.json", "member_sha256": "2" * 64,
                      "rows": rows, "full_member_rows": 999999999}}}
        return proof, manifest, {"params": {"timerange": timerange}}

    def test_preview_is_not_lookback_cap(self):
        summary = candidate._summary(*self.evidence(), self.limits)
        self.assertEqual(summary["model_preview"]["projection_rows"], 48)
        self.assertEqual(summary["verified_archive_coverage"]["research_bars"], 9744)
        self.assertEqual(summary["verified_archive_coverage"]["startup_history_bars"], 240)
        self.assertEqual(summary["verified_archive_coverage"]["total_member_bars"], 9984)
        for window in (44, 90, 239):
            self.value["features"][0]["transforms"] = [{"op": "rolling_z", "window": window, "baseline_lag": 1}]
            self.check()

    def test_missing_provenance_rejected(self):
        for key in ("source_identity", "source_provenance", "producer_node", "acquisition"):
            proof, manifest, task = self.evidence()
            del manifest[key]
            with self.assertRaisesRegex(ValueError, "provenance_missing"):
                candidate._summary(proof, manifest, task, self.limits)
        proof, manifest, task = self.evidence()
        manifest["components"][0]["source"] = {}
        with self.assertRaisesRegex(ValueError, "provenance_missing"):
            candidate._summary(proof, manifest, task, self.limits)

    def test_coverage_alignment_and_warmup(self):
        for field, value in (("sha256", "bad"), ("expected_cadence_ms", 1), ("timestamp_alignment", "filled")):
            proof, manifest, task = self.evidence()
            manifest["components"][0][field] = value
            with self.assertRaisesRegex(ValueError, "feature_coverage_binding"):
                candidate._summary(proof, manifest, task, self.limits)
        proof, manifest, task = self.evidence()
        manifest["requested_window"]["start_inclusive_ms"] += candidate.HOUR
        with self.assertRaisesRegex(ValueError, "startup_history_insufficient"):
            candidate._summary(proof, manifest, task, self.limits)

    def test_count_only_cannot_bypass_real_verifier(self):
        with patch.object(candidate, "verify_binding"):
            with self.assertRaises(legacy.InterfaceDrift):
                candidate.verified_material(HERE, {"risk_limits": self.limits}, {
                    "material_projection": {"ohlcv": {"full_member_rows": 9744}},
                    "verified": True})

    def test_source_reconstruction_failure_stops_request(self):
        for reason in ("reference_hash", "timestamp_grid_gap_duplicate_or_future", "row_nonfinite"):
            with patch.object(candidate, "verify_binding"), patch.object(candidate.reopen, "verify_initial_context", side_effect=ValueError(reason)), patch.object(candidate.projection, "build_initial_material_request") as build:
                with self.assertRaisesRegex(legacy.InterfaceDrift, reason):
                    candidate.build_request(HERE, {candidate.KEY: {}}, 1, {}, [])
                build.assert_not_called()

    def test_optin_and_legacy_delegation(self):
        for policy in ({}, {"proposal_interface": {"frozen07": True}}):
            with patch.object(legacy, "build_request", return_value=b"unchanged") as build:
                self.assertEqual(candidate.build_request(None, policy, 2, {}, []), b"unchanged")
                build.assert_called_once_with(None, policy, 2, {}, [])
            with patch.object(legacy, "validate_received") as validate:
                candidate.validate_received(None, policy, {}, None)
                validate.assert_called_once_with(None, policy, {}, None)
        with self.assertRaisesRegex(legacy.InterfaceDrift, "legacy_interface_pin_required"):
            candidate.build_request(HERE, {candidate.KEY: {}}, 1, {}, [])

    def test_version_drift(self):
        with patch.object(legacy, "verify_interface"), patch.object(candidate.reopen, "json_reference", return_value={"schema_version": "unknown"}), patch.object(candidate, "descriptor", return_value={"schema_version": candidate.SCHEMA}):
            with self.assertRaisesRegex(ValueError, "source_or_version_drift"):
                candidate.verify_binding(HERE, {"proposal_interface": {}, candidate.KEY: {}})

    def test_grammar_truth_not_prose_classifier(self):
        summary = candidate._summary(*self.evidence(), self.limits)
        text = candidate.grammar(self.scope, summary)
        self.assertEqual(set(candidate.TRANSFORMS), dsl.ALLOWED_TRANSFORMS)
        for token in ("NOT futures/mark ratio", "No full rows in prompt requirement", "NOT preview length", "abstain", "ddof=1", "general_prose_math_equivalence"):
            self.assertIn(token, text)

    def test_synthetic_real07_failure_class_preserved(self):
        for extras in (("basis_mean",), ("basis_mean", "basis_std")):
            value = copy.deepcopy(self.value)
            for name in extras:
                feature = copy.deepcopy(value["features"][0])
                feature["name"] = name
                value["features"].append(feature)
            with self.assertRaisesRegex(ValueError, "declared_features_not_executed:" + ",".join(extras)):
                self.check(value)
        for op in ("ratio", "divide", "subtract", "add"):
            value = copy.deepcopy(self.value)
            value["features"][0]["transforms"] = [{"op": op, "value": 1}]
            with self.assertRaises(ValueError):
                self.check(value)

    def test_optin_request_preserves_material_and_transport(self):
        base = D / "parentless-publication-r7/source/11_packages/research_supply/economic-loop-c01-governed-successor-06"
        policy = json.loads((base / "policy.json").read_bytes())
        request = json.loads((base / "requests/002/request.json").read_bytes())
        policy[candidate.KEY] = {"path": "synthetic-pin.json", "sha256": "3" * 64}
        observations = [r for r in request["task"]["params"]["input_artifact"]["observations"] if r.get("kind") != "frozen_material_projection"]
        summary = candidate._summary(*self.evidence(), self.limits)
        with patch.object(candidate, "verified_material", return_value=summary), patch.object(legacy, "validator_inputs", return_value=(dsl, self.params, self.manifest, self.limits)), patch.object(legacy, "strict_validate"):
            task = candidate.build_request(HERE, policy, 2, request["context"], observations)
        expected = candidate.projection.build_initial_material_request(policy, 2, request["context"], observations, legacy.grammar(request["context"]["material_projection"]["feature_scope"]))
        self.assertEqual(task["params"]["input_artifact"], expected["params"]["input_artifact"])
        self.assertEqual(task["params"]["challenge_nonce"], expected["params"]["challenge_nonce"])
        self.assertIn("verified_archive_coverage", task["params"]["research_request"])
        METRICS["synthetic_optin_transport"] = candidate.projection.request_transport_proof(task)

    def test_received_remains_strict_and_unmodified(self):
        model = {"freqtrade_followup": {"mechanism_relation": "ratio"}}
        before = copy.deepcopy(model)
        with patch.object(candidate, "verified_material"), patch.object(legacy, "validate_received", side_effect=ValueError("legacy_reject")) as validate:
            with self.assertRaisesRegex(ValueError, "legacy_reject"):
                candidate.validate_received(HERE, {candidate.KEY: {}}, {"context": {}}, model)
            validate.assert_called_once()
        self.assertEqual(model, before)

    def exact07(self, sequence):
        root = D / "successor-r9/handoff-r9-settlement-20260929"
        base = "sources/11_packages/research_supply/economic-loop-c01-governed-successor-07/"
        snapshot = json.loads((root / "snapshot.json").read_bytes())
        def read(member):
            raw = (root / member).read_bytes()
            expected = next(r["sha256"] for r in snapshot["sources"] if r["member"] == member)
            self.assertEqual(candidate.sha(raw), expected)
            METRICS.setdefault("real07_source_hashes", {})[member] = expected
            return json.loads(raw)
        policy = read(base + "policy.json")
        request = read(base + "requests/" + sequence + "/request.json")
        decision = read(base + "requests/" + sequence + "/decision.json")
        raw_member = "sources/" + str(Path(decision["source_reference"]["path"]).relative_to("/opt/quant-fabric"))
        raw = read(raw_member)
        self.assertEqual(METRICS["real07_source_hashes"][raw_member], decision["source_reference"]["sha256"])
        self.assertEqual(raw["model_response"], raw["research_artifact"]["parsed_response"])
        return policy, request, decision, raw

    def test_exact07_returns_retain_reachability_rejections(self):
        params = copy.deepcopy(self.params)
        params["strategy_file_content"] = "@informative('1h', candle_type='mark', fmt='mark_{column}')\ndef populate_informative_0(): pass\n"
        params["informative_pairs"] = [{"pair": "BTC/USDT:USDT", "timeframe": "1h", "candle_type": "mark"}]
        METRICS["validator_parameter_fixture"] = {
            "scope": "explicit synthetic mark template and startup manifest; exact raw contract unchanged; NOT full real07 custody"}
        for seq, unused in (("001", "basis_mean"), ("002", "basis_mean,basis_std")):
            policy, request, decision, raw = self.exact07(seq)
            model = raw["model_response"]
            value = model["freqtrade_followup"]["execution_contract"]
            before = copy.deepcopy(value)
            expected = "proposal_interface:declared_features_not_executed:" + unused
            self.assertEqual(decision["reason"], expected)
            with self.assertRaisesRegex(ValueError, expected):
                legacy.strict_validate(value, dsl, params, self.manifest, policy["risk_limits"])
            with patch.object(candidate, "verified_material"), patch.object(legacy, "verify_interface"), patch.object(legacy, "validator_inputs", return_value=(dsl, params, self.manifest, policy["risk_limits"])):
                with self.assertRaisesRegex(ValueError, expected):
                    candidate.validate_received(HERE, {**policy, candidate.KEY: {}}, request, model)
            self.assertEqual(before, value)
            METRICS.setdefault("real07_replay", {})[seq] = expected

    def test_synthetic_product_graph_is_reachable_not_a_ratio(self):
        params = copy.deepcopy(self.params)
        params["strategy_file_content"] = "@informative('1h', candle_type='mark', fmt='mark_{column}')\ndef populate_informative_0(): pass\n"
        params["informative_pairs"] = [{"pair": "BTC/USDT:USDT", "timeframe": "1h", "candle_type": "mark"}]
        scope = copy.deepcopy(self.scope)
        scope["informative"] = ["mark_close"]
        scope["informative_pairs"] = [{**params["informative_pairs"][0], "fmt": "mark_{column}", "method_name": "populate_informative_0"}]
        value = legacy.fixture(scope)
        value["features"] = [
            {"name": "mark", "source": {"kind": "informative", "column": "mark_close", "lag_buckets": 1}, "transforms": []},
            {"name": "product", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": [{"op": "multiply", "feature": "mark"}]},
            {"name": "shape_only", "source": {"kind": "feature", "feature": "product"}, "transforms": [{"op": "rolling_z", "window": 90, "baseline_lag": 1}]}]
        self.assertEqual(value, legacy.strict_validate(value, dsl, params, self.manifest, self.limits))

    def test_loaded_candidate_identity_not_canonical_alias(self):
        from types import SimpleNamespace
        pins = {"schema_version": candidate.SCHEMA, "sources": [
            {"path": "10_scripts/research_material_contract.py", "sha256": candidate.sha(Path(candidate.__file__).read_bytes())}]}
        with patch.object(legacy, "verify_interface"), patch.object(candidate.reopen, "json_reference", return_value=pins), patch.object(candidate, "descriptor", return_value=pins), patch.dict(sys.modules, {candidate.__name__: SimpleNamespace(__file__=legacy.__file__)}):
            with self.assertRaisesRegex(ValueError, "loaded_source_drift:research_material_contract"):
                candidate.verify_binding(HERE, {"proposal_interface": {}, candidate.KEY: {}})

    def test_exact07_frozen_request_bytes_and_preview(self):
        for seq in ("001", "002"):
            policy, request, _, _ = self.exact07(seq)
            context = request["context"]
            material = context["material_projection"]
            self.assertEqual(candidate.sha(candidate.encoded(material)), context["material_initial"]["projection_reference"]["sha256"])
            observations = [r for r in request["task"]["params"]["input_artifact"]["observations"] if r.get("kind") != "frozen_material_projection"]
            rebuilt = candidate.projection.build_initial_material_request(policy, int(seq), context, observations, legacy.grammar(material["feature_scope"]))
            self.assertEqual(candidate.encoded(rebuilt), candidate.encoded(request["task"]))
            shown = next(r["projection"] for r in rebuilt["params"]["input_artifact"]["observations"] if r.get("kind") == "frozen_material_projection")
            self.assertEqual(len(shown["ohlcv"]["rows"]), 48)
            self.assertEqual(len(shown["feature_materials"][0]["rows"]), 48)
            self.assertEqual(len(material["ohlcv"]["rows"]), 48)
            METRICS.setdefault("real07_preview", {})[seq] = {
                "frozen_task_bytes_reproduced": True, "prompt_rows": 48,
                "projection_sha256": context["material_initial"]["projection_reference"]["sha256"],
                "claimed_full_member_rows_not_independently_verified": material["ohlcv"]["full_member_rows"],
                "market": material["market"], "custody_hashes": material["custody"]}
            # Missing exact initial descriptor must fail even with a genuine
            # embedded projection carrying the large member-row count.
            source_root = D / "successor-r9/handoff-r9-settlement-20260929/sources"
            with self.assertRaisesRegex(ValueError, "reference_file"):
                candidate.reopen.verify_initial_context(source_root, policy, context)
            METRICS["real07_coverage_gap"] = context["material_initial"]["descriptor_reference"]


if __name__ == "__main__":
    modules = (candidate, legacy, materializer, dsl, candidate.projection, candidate.reopen, old.contract)
    before = {m.__name__: {"path": str(Path(m.__file__).resolve()), "sha256": candidate.sha(Path(m.__file__).read_bytes())} for m in modules}
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(MaterialTests))
    after = {m.__name__: candidate.sha(Path(m.__file__).read_bytes()) for m in modules}
    unchanged = all(row["sha256"] == after[name] for name, row in before.items())
    print(output.getvalue())
    print(json.dumps({"tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
        "skipped": len(result.skipped), "source_pins": before, "sources_unchanged": unchanged, "metrics": METRICS,
        "not_acceptance": True, "real07_raw_replay": "EXACT_RAW_WITH_VALIDATOR_PARAMETER_FIXTURE_NOT_FULL_CUSTODY",
        "real07_coverage": "BLOCKED_PENDING_SOURCE_CHAIN"}, sort_keys=True, indent=2))
    raise SystemExit(0 if result.wasSuccessful() and unchanged else 1)
