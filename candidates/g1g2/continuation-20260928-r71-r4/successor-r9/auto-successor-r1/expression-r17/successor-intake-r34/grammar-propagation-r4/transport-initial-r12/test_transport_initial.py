"""Offline replay of the exact captured policy/context/observations, no dispatch."""
import copy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
G = HERE.parent
sys.path.insert(0, str(HERE / "candidate"))
sys.path.insert(1, str(G / "candidate/10_scripts"))
sys.path.insert(2, str(G / "transition/candidate/10_scripts"))
sys.path.insert(3, str(G / "registration-recovery-r10"))

import research_material_projection as candidate
import research_material_contract as material_contract
import research_supply_migration as migration

spec = importlib.util.spec_from_file_location(
    "original_material_projection", G / "registration-recovery-r10/research_material_projection.py")
original = importlib.util.module_from_spec(spec)
spec.loader.exec_module(original)

CAPTURE = G / "closure-r12/blocked-request-inputs.actual.json"
CAPTURE_SHA = "de95ca669ff67b199e885fa296f14325f2b0bc5c342e05f8b41548cb6f678b18"


def actual():
    raw = CAPTURE.read_bytes()
    assert candidate.sha(raw) == CAPTURE_SHA
    data = candidate.load(raw)
    assert data["schema_version"] == "exact_prepaid_builder_capture_v1"
    assert data["not_dispatch"] is True and data["not_task_reservation"] is True
    return data


def grammar_prefix(data):
    """Rebuild MC's summary from captured hash-bound projection, without I/O."""
    projection = data["context"]["material_projection"]
    custody = projection["custody"]
    end = datetime.strptime(projection["market"]["research_timerange"].split("-")[1], "%Y%m%d")
    end_ms = int(end.replace(tzinfo=timezone.utc).timestamp() * 1000)
    start_ms = end_ms - projection["ohlcv"]["full_member_rows"] * 3600000
    selected = [projection["ohlcv"]] + projection["feature_materials"]
    components = []
    for i, item in enumerate(selected):
        components.append({
            "artifact_path": item["member_path"],
            "component": "ohlcv" if i == 0 else item["binding"]["component"],
            "sha256": item["member_sha256"], "expected_cadence_ms": 3600000,
            "timestamp_alignment": "exact",
            "coverage": {"start_inclusive_ms": start_ms, "end_exclusive_ms": end_ms},
            "source": {"capture": "retained"},
        })
    manifest = {
        "source_identity": "retained", "source_provenance": "retained",
        "producer_node": "cloud-hub-01", "acquisition": {"acquired_at_utc": "retained"},
        "requested_window": {"start_inclusive_ms": start_ms, "end_exclusive_ms": end_ms},
        "components": components,
    }
    refs = {name: {"sha256": custody[name + "_sha256"]} for name in ("bundle", "manifest", "task")}
    proof = {"projection": projection, "descriptor": {
        "source_inputs": refs,
        "projection_reference": data["context"]["material_initial"]["projection_reference"]}}
    task = {"params": {"timerange": projection["market"]["research_timerange"]}}
    summary = material_contract._summary(proof, manifest, task, data["policy"]["risk_limits"], False)
    return material_contract.grammar(
        projection["feature_scope"], summary, False, True, prospective=True)


def marked(data):
    context = copy.deepcopy(data["context"])
    context["initial_transport"] = {
        "schema_version": candidate.INITIAL_TRANSPORT,
        "sequence": data["sequence"], "prior_sequence": data["sequence"] - 1,
        "prior_status": context["material_reuse_basis"]["previous_status"],
        "policy_id": data["policy"]["policy_id"],
        "projection_reference": context["material_initial"]["projection_reference"],
        # This test is M-only; production must replace with SM's signed scope hash.
        "migration_scope_sha256": "0" * 64,
    }
    return context


class Transport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = actual()
        cls.prefix = grammar_prefix(cls.data)

    def build(self, module, context, *, skip_bound=False):
        run = lambda: module.compose_material_request(
            self.data["policy"], self.data["sequence"], context,
            self.data["observations"], self.prefix,
            context["material_projection"],
            context["material_initial"]["projection_reference"], "material_initial")
        if skip_bound:
            with patch.object(module, "request_transport_proof", return_value={}):
                return run()
        return run()

    def test_original_guard_exact_capture(self):
        with self.assertRaisesRegex(ValueError,
                r"utf8=27140/27000:argv_utf16=30381/30000"):
            self.build(original, self.data["context"])

    def test_old_no_opt_in_exact_task(self):
        old = self.build(original, self.data["context"], skip_bound=True)
        new = self.build(candidate, self.data["context"], skip_bound=True)
        self.assertEqual(original.encoded(old), candidate.encoded(new))

    def test_marked_full_roundtrip_and_transport(self):
        task = self.build(candidate, marked(self.data))
        view = task["params"]["input_artifact"]["observations"][-1]["projection"]
        restored = candidate.reconstruct_initial_grid(
            view, self.data["context"]["material_projection"])
        self.assertEqual(candidate.encoded(restored),
                         candidate.encoded(self.data["context"]["material_projection"]))
        self.assertEqual(restored["ohlcv"]["rows"],
                         self.data["context"]["material_projection"]["ohlcv"]["rows"])
        for item, source in zip(restored["feature_materials"],
                                self.data["context"]["material_projection"]["feature_materials"]):
            self.assertEqual(item["rows"], source["rows"])
        proof = candidate.request_transport_proof(task)
        self.assertLessEqual(proof["prompt_utf8_bytes"], candidate.MAX_PROMPT_UTF8)
        self.assertLess(proof["conservative_argv_utf16_units"], candidate.MAX_ARGV_UTF16)
        print(json.dumps({"candidate_transport": proof,
                          "ohlcv_rows": len(restored["ohlcv"]["rows"]),
                          "feature_rows": [len(x["rows"]) for x in restored["feature_materials"]]},
                         sort_keys=True))

    def test_equal_numeric_value_different_json_encoding_rejected(self):
        task = self.build(candidate, marked(self.data))
        view = copy.deepcopy(task["params"]["input_artifact"]["observations"][-1]["projection"])
        changed = False
        for row in view["ohlcv"]["rows"]:
            for index, value in enumerate(row):
                if type(value) is int:
                    row[index] = float(value)
                    changed = True
                    break
                if type(value) is float and value.is_integer():
                    row[index] = int(value)
                    changed = True
                    break
            if changed:
                break
        self.assertTrue(changed)
        with self.assertRaisesRegex(ValueError, "initial_grid_exact_source"):
            candidate.reconstruct_initial_grid(view, self.data["context"]["material_projection"])

    def test_wrong_grid_missing_row_and_marker_fail(self):
        for mutate in ("wrong_grid", "missing_row", "wrong_marker"):
            context = marked(self.data)
            if mutate == "wrong_grid":
                context["material_projection"]["feature_materials"][0]["rows"][1][0] += 1
            elif mutate == "missing_row":
                context["material_projection"]["feature_materials"][0]["rows"].pop()
            else:
                context["initial_transport"]["sequence"] += 1
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                self.build(candidate, context, skip_bound=True)

    def test_reconstructor_rejects_lossy_marker(self):
        task = self.build(candidate, marked(self.data))
        view = task["params"]["input_artifact"]["observations"][-1]["projection"]
        for mutate in ("omitted", "short", "clock"):
            bad = copy.deepcopy(view)
            if mutate == "omitted":
                bad["transport_view"]["omitted_values"] = 1
            elif mutate == "short":
                bad["feature_materials"][0]["rows"].pop()
            else:
                bad["transport_view"]["timestamp_ms"]["cadence_ms"] = 1
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                candidate.reconstruct_initial_grid(
                    bad, self.data["context"]["material_projection"])


class SourceEpoch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        closure = G / "closure-r12"
        cls.source = json.loads((closure / "source60-manifest.actual.json").read_bytes())
        cls.preconditions = json.loads((closure / "preconditions.actual.json").read_bytes())
        cls.policy = json.loads((closure / "preimage/11_packages/research_supply/"
                                 "economic-loop-c01-finite-governed-successor-12/policy.json").read_bytes())
        cls.registry_raw = (closure / "preimage/09_configs/research_programs_v1.json").read_bytes()
        assert candidate.sha((closure / "source60-manifest.actual.json").read_bytes()) == (
            "a084a69e8c06bfe3c919e1d424c8b9b76a64e064cfc6254c1ced1665f076e5f6")
        assert candidate.sha((closure / "preconditions.actual.json").read_bytes()) == (
            "8d4ba68e5d778ed261e1dd73b0df47dd3aa800ae4fb2ba2bd14dee03a47ba96e")
        assert candidate.sha((closure / "preimage/11_packages/research_supply/"
                              "economic-loop-c01-finite-governed-successor-12/policy.json").read_bytes()) == (
            "cd29b64e4d4f4a1831650bc809f5407481ae3dfc70c61ef1e37a1600ee43821c")

    def source_scope(self):
        pins = copy.deepcopy(self.source["consumer_migration_scope"]["replacement_source_pins"])
        next_pins = copy.deepcopy(pins)
        for name in migration.INITIAL_TRANSPORT_CHANGED:
            next_pins[name] = candidate.sha((HERE / "candidate" / name).read_bytes())
        return {
            "original_source_pins": pins,
            "replacement_source_pins": next_pins,
            "original_descriptors": {key: self.policy[key] for key in migration.DESCRIPTORS},
        }

    def test_real_preimage_has_no_policy12_prior_migration(self):
        registry = json.loads(self.registry_raw)
        self.assertEqual(registry["development_supply"]["sha256"],
                         "cd29b64e4d4f4a1831650bc809f5407481ae3dfc70c61ef1e37a1600ee43821c")
        self.assertNotIn("consumer_migration", registry["development_supply"])
        self.assertEqual(self.source["consumer_migration_scope"]["policy_id"],
                         "economic-loop-c01-finite-governed-successor-11")
        self.assertNotEqual(self.source["consumer_migration_scope"]["policy_id"],
                            self.policy["policy_id"])
        stub = types.ModuleType("research_supply_versions")
        stub.raw_file = lambda path: self.registry_raw
        with patch.dict(sys.modules, {"research_supply_versions": stub}):
            self.assertIsNone(migration.resolve(Path("/opt/quant-fabric"), self.policy))
            self.assertIsNone(migration.initial_transport_marker(
                Path("/opt/quant-fabric"), self.policy, 2, actual()["context"]))
            forged = copy.deepcopy(actual()["context"])
            forged["initial_transport"] = marked(actual())["initial_transport"]
            with self.assertRaisesRegex(ValueError, "unqualified_initial_transport"):
                migration.initial_transport_marker(Path("/opt/quant-fabric"), self.policy, 2, forged)

    def test_source60_to_new_policy12_source_binding_and_rejections(self):
        pins = self.source["consumer_migration_scope"]["replacement_source_pins"]
        self.assertEqual(pins, self.preconditions["source_proof"]["source_pins"])
        self.assertTrue(migration.transport_source_binding(self.policy, self.source_scope(), pins))
        for bad in ("old_pin", "root", "bootstrap", "policy_descriptor"):
            scope = self.source_scope()
            if bad == "old_pin":
                scope["original_source_pins"]["research_material_projection.py"] = "0" * 64
            elif bad == "root":
                scope["replacement_source_pins"]["active_root_contract.py"] = "0" * 64
            elif bad == "bootstrap":
                scope["replacement_source_pins"]["research_consumer_bootstrap.py"] = "0" * 64
            else:
                scope["original_descriptors"]["material_contract"] = {
                    "path": "foreign", "sha256": "0" * 64}
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                migration.transport_source_binding(self.policy, scope, pins)


if __name__ == "__main__":
    unittest.main(verbosity=2)
