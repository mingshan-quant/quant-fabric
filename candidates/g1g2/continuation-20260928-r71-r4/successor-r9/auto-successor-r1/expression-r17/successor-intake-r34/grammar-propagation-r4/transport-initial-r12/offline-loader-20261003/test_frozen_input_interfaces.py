"""New checks enabled by Mac's exact three-input handoff; offline only.

Previous31/9 tests are imported as helpers, never run. No authority stub, accepted
v4 opt-in, model/Worker run, production access, queue write or signing occurs.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import test_source60_supplement as H

T = H.T
HERE = Path(__file__).resolve().parent
INDEX = json.loads((HERE / "frozen-inputs-index.json").read_bytes())
INPUTS = Path(os.environ.get("QF_OFFLINE_FROZEN_INPUTS", str(HERE / "frozen-inputs"))).resolve()
for row in INDEX["files"]:
    raw = (INPUTS / row["path"]).read_bytes()
    if len(raw) != row["size_bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise RuntimeError("frozen_input_pin_drift:" + row["path"])
manifest_raw = (INPUTS / "manifest.json").read_bytes()
if hashlib.sha256(manifest_raw).hexdigest() != INDEX["source_manifest_sha256"]:
    raise RuntimeError("frozen_alias_manifest_pin_drift")
REGISTRY = json.loads((INPUTS / "research_programs_v1.json").read_bytes())
TASK = json.loads((INPUTS / "throttle12.identity-r1.task.json").read_bytes())
ARTIFACT = json.loads((INPUTS / "qf_research_artifact_economic-loop-btc-turnover-20260919-throttle12_v1.json").read_bytes())


def descriptors():
    return {
        "consumer_version": {
            "schema_version": H.VERSIONS.SCHEMA, "version": H.VERSIONS.VERSION,
            "retired07": "HISTORICAL_DISPLAY_ONLY_NO_ADMISSION_OR_FALLBACK",
            "sources": [{"path": "10_scripts/" + n, "sha256": H.PINS[n]}
                        for n in H.VERSIONS.CURRENT_SOURCES]},
        "proposal_interface": {
            "schema_version": H.INTERFACE.SCHEMA, "rules": H.INTERFACE.RULES,
            "sources": [{"path": "10_scripts/" + n, "sha256": H.PINS[n]}
                        for n in H.INTERFACE.SOURCES],
            "does_not_guarantee_valid_model_output": True,
            "changes_old_requests": False,
            "request_grammar": H.INTERFACE.REQUEST_GRAMMAR},
        "material_contract": {
            "schema_version": H.CONTRACT.SCHEMA,
            "sources": [{"path": "10_scripts/" + n, "sha256": H.PINS[n]}
                        for n in H.CONTRACT.SOURCES],
            "request_grammar": H.INTERFACE.REQUEST_GRAMMAR},
    }


class FrozenInputInterfaces(unittest.TestCase):
    def original_root(self, *, candidate_sources=False):
        tmp = tempfile.TemporaryDirectory(prefix="source24-frozen-OFFLINE-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        def put(path, raw):
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        for row in INDEX["files"]:
            put(row["source"], (INPUTS / row["path"]).read_bytes())
        put(H.PRE["policy"]["path"], (H.CACHE / "policy.json").read_bytes())
        for key, value in descriptors().items():
            raw = T.C.encoded(value)
            self.assertEqual(T.C.sha(raw), H.POLICY[key]["sha256"])
            put(H.POLICY[key]["path"], raw)
        if candidate_sources:
            source_root = Path(os.environ.get("QF_OFFLINE_SOURCE60_CODE_ROOT",
                str(T.REPO / "runtime/hub"))).resolve()
            for name, expected in H.PINS.items():
                raw = (source_root / name).read_bytes()
                self.assertEqual(T.C.sha(raw), expected)
                if name in T.M.INITIAL_TRANSPORT_CHANGED:
                    raw = (T.P / "candidate" / name).read_bytes()
                put("10_scripts/" + name, raw)
        return root

    def validator_inputs(self):
        return H.DSL, TASK["params"], ARTIFACT, H.POLICY["risk_limits"]

    def test_strict_opted_in_v3_renderer_capability_with_genuine_template_inputs(self):
        self.assertTrue(H.INTERFACE.request_expression_v3(
            H.REQUEST["context"]["material_projection"]["feature_scope"],
            self.validator_inputs()))
        # This validates/render-compiles actual pinned code. It does not execute
        # a strategy or authenticate the full archive/registry/v4 scope.

    def test_strict_renderer_rejects_forward_feature_reference_with_real_inputs(self):
        value = H.INTERFACE.fixture(
            H.REQUEST["context"]["material_projection"]["feature_scope"], expression_v3=True)
        value["features"][0]["source"] = {"kind": "feature", "feature": "shape_only"}
        with self.assertRaisesRegex(H.DSL.ContractError, "feature_left.parent_not_prior:shape_only"):
            H.INTERFACE.strict_validate(value, *self.validator_inputs())

    def test_strict_renderer_rejects_insufficient_startup_history(self):
        manifest = copy.deepcopy(ARTIFACT)
        research_start = H.MATERIALIZER.datetime.strptime(TASK["params"]["timerange"].split("-")[0],
            "%Y%m%d").replace(tzinfo=H.MATERIALIZER.timezone.utc).timestamp() * 1000
        manifest["requested_window"]["start_inclusive_ms"] = int(research_start) - 239 * 3600000
        value = H.INTERFACE.fixture(
            H.REQUEST["context"]["material_projection"]["feature_scope"], expression_v3=True)
        with self.assertRaisesRegex(ValueError, "startup_history_insufficient"):
            H.INTERFACE.strict_validate(value, H.DSL, TASK["params"], manifest, H.POLICY["risk_limits"])
        # In-memory negative counterexample only; frozen manifest bytes unchanged.

    def test_real_registry_resolve_has_no_migration_and_does_not_modify_pointer(self):
        root = self.original_root()
        raw = (root / "09_configs/research_programs_v1.json").read_bytes()
        self.assertIs(REGISTRY["development_supply"]["enabled"], True)
        self.assertNotIn("consumer_migration", REGISTRY["development_supply"])
        self.assertEqual(REGISTRY["development_supply"]["sha256"], H.PRE["policy"]["sha256"])
        self.assertIsNone(T.M.resolve(root, H.POLICY))
        self.assertEqual((root / "09_configs/research_programs_v1.json").read_bytes(), raw)

    def test_real_absent_v4_cannot_construct_or_verify_an_injected_transport_marker(self):
        root = self.original_root()
        context = copy.deepcopy(H.REQUEST["context"])
        self.assertIsNone(T.M.initial_transport_marker(root, H.POLICY, 2, context))
        context["initial_transport"] = {"synthetic_negative_marker": True}
        with self.assertRaisesRegex(ValueError, "unqualified_initial_transport"):
            T.M.verify_initial_transport(root, H.POLICY, 2, context)

    def test_actual_candidate_prospective_grammar_stops_at_real_disk_version_guard(self):
        root = self.original_root(candidate_sources=True)
        context = copy.deepcopy(H.REQUEST["context"])
        context.pop("request_grammar_projection")
        proof = {"descriptor": H.INITIAL, "context": context["material_initial"],
                 "projection": context["material_projection"]}
        loaded = set(sys.modules)
        with self.assertRaisesRegex(H.VERSIONS.VersionDrift, "supply_version:current_disk_identity"):
            T.S.bind_prospective_request_grammar(root, H.POLICY, context, proof)
        self.assertEqual(set(sys.modules), loaded)
        self.assertNotIn("request_grammar_projection", context)
        # All24 body hashes were checked, exactly three candidate files used.
        # Unchanged real registry makes resolve return None; real original
        # descriptors must reject the changed on-disk sources before import.
        # The proof is frozen data, not a newly revalidated archive proof.

    def test_actual_candidate_interface_rejects_unmigrated_source_contract(self):
        root = self.original_root(candidate_sources=True)
        loaded = set(sys.modules)
        with self.assertRaisesRegex(H.INTERFACE.InterfaceDrift, "source_or_contract_drift"):
            H.INTERFACE.verify_interface(root, H.POLICY)
        self.assertEqual(set(sys.modules), loaded)


if __name__ == "__main__":
    unittest.main(verbosity=2)
