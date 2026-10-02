"""Real Source60 supplement byte/interface checks, offline and without admission.

Historical H60 signature bytes are inspected and cross-bound, not HMAC-validated.
Missing frozen originals are never replaced by synthetic authority. The renderer
probe uses real pinned code and the genuine request's feature scope; it does not
execute rendered strategy code or prove the full opted-in material interface.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import test_loader_interface as T

HERE = Path(__file__).resolve().parent
CACHE = Path(os.environ.get("QF_OFFLINE_SOURCE60_CACHE", str(HERE / "source60-supplement"))).resolve()
INDEX = json.loads((HERE / "supplement-inputs.json").read_bytes())
for row in INDEX["files"]:
    p = CACHE / row["path"].split("receipts/source60-supplement-20261003/", 1)[1]
    raw = p.read_bytes()
    if len(raw) != row["size_bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise RuntimeError("supplement_pin_drift:" + row["path"])


def read(name):
    return json.loads((CACHE / name).read_bytes())


MANIFEST = read("source60-manifest.json")
SCOPE = read("consumer_migration_scope.json")
PRE = read("preconditions.actual.json")
SIGNATURE = read("source60-acceptance-signature.json")
POLICY = read("policy.json")
REQUEST = read("request001/request.json")
INITIAL = read("initial-material.json")
PINS = SCOPE["replacement_source_pins"]


def pinned_code(name, expected=None):
    p = HERE / "source60-code" / name
    if not p.is_file():
        p = T.REPO / "runtime/hub" / name
    raw = p.read_bytes()
    expected = expected or PINS[name]
    if hashlib.sha256(raw).hexdigest() != expected:
        raise RuntimeError("source60_code_pin_drift:" + name)
    return p


ARTIFACT = T.load("artifact_rebind_template", pinned_code("artifact_rebind_template.py",
    "e70a30c81969c6a48cccd04d2a79573b76ad498a68c5aea2f8cfb6f705d9d6d6"))
MATERIALIZER = T.load("research_development_materializer",
    pinned_code("research_development_materializer.py"))
DSL = T.load("deterministic_hypothesis_dsl", pinned_code("deterministic_hypothesis_dsl.py"))
INTERFACE = T.load("research_proposal_interface", pinned_code("research_proposal_interface.py"))
CONTRACT = T.load("_offline_source60_material_contract", pinned_code("research_material_contract.py"))
VERSIONS = T.load("research_supply_versions", pinned_code("research_supply_versions.py"))


class GenuineSupplement(unittest.TestCase):
    def test_descriptor_reconstruction_matches_all_three_genuine_policy_pins(self):
        descriptors = {
            "consumer_version": {
                "schema_version": VERSIONS.SCHEMA, "version": VERSIONS.VERSION,
                "retired07": "HISTORICAL_DISPLAY_ONLY_NO_ADMISSION_OR_FALLBACK",
                "sources": [{"path": "10_scripts/" + n, "sha256": PINS[n]}
                            for n in VERSIONS.CURRENT_SOURCES]},
            "proposal_interface": {
                "schema_version": INTERFACE.SCHEMA, "rules": INTERFACE.RULES,
                "sources": [{"path": "10_scripts/" + n, "sha256": PINS[n]}
                            for n in INTERFACE.SOURCES],
                "does_not_guarantee_valid_model_output": True,
                "changes_old_requests": False,
                "request_grammar": INTERFACE.REQUEST_GRAMMAR},
            "material_contract": {
                "schema_version": CONTRACT.SCHEMA,
                "sources": [{"path": "10_scripts/" + n, "sha256": PINS[n]}
                            for n in CONTRACT.SOURCES],
                "request_grammar": INTERFACE.REQUEST_GRAMMAR},
        }
        for key, descriptor in descriptors.items():
            with self.subTest(descriptor=key):
                self.assertEqual(T.C.sha(T.C.encoded(descriptor)), POLICY[key]["sha256"])
        # These deterministic bytes match real frozen pins. This does not
        # authenticate loaded-source/registry qualification or v4 acceptance.

    def original_root(self):
        tmp = tempfile.TemporaryDirectory(prefix="source60-originals-OFFLINE-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        originals = {
            PRE["policy"]["path"]: (CACHE / "policy.json").read_bytes(),
            REQUEST["context"]["material_initial"]["descriptor_reference"]["path"]:
                (CACHE / "initial-material.json").read_bytes(),
            REQUEST["context"]["material_initial"]["projection_reference"]["path"]:
                T.G.encoded(REQUEST["context"]["material_projection"]),
        }
        for rel, body in originals.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        self.assertEqual(T.C.sha(originals[INITIAL["projection_reference"]["path"]]),
            INITIAL["projection_reference"]["sha256"])
        return root

    def test_exact_historical_scope_and_retained_pin_cross_bind(self):
        self.assertEqual(MANIFEST["consumer_migration_scope"], SCOPE)
        self.assertEqual(len(PINS), 24)
        self.assertEqual(PINS, PRE["source_proof"]["source_pins"])
        self.assertEqual(PINS, read("original001-interface-replay.actual.json")["source_proof"]["source_pins"])
        self.assertEqual(MANIFEST["source_scope_reference"]["sha256"],
            "ef292da24d19e2d0189f2522a67529493fc4373fb74062fbec471623a971ffa7")
        self.assertEqual(PINS["research_development_material_reopen.py"],
            T.C.sha((HERE / "fixtures/retained-research_development_material_reopen.py").read_bytes()))
        self.assertEqual(SIGNATURE["manifest_sha256"], T.C.sha((CACHE / "source60-manifest.json").read_bytes()))
        self.assertEqual(SIGNATURE["active_root_sha256"], PRE["source_proof"]["active_root_sha256"])
        self.assertEqual(SIGNATURE["review_id"], "44250cd685c640dabf8bd5d9d2193e8e")
        self.assertEqual(SIGNATURE["decision"], "ACCEPTED_WITH_NOTES")
        self.assertEqual(PRE["source_proof"]["signature"]["sha256"],
            T.C.sha((CACHE / "source60-acceptance-signature.json").read_bytes()))
        self.assertEqual(PRE["source_proof"]["registry_event_id"], T.M.SOURCE60_EVENT_ID)
        # This is byte/field consistency, not HMAC/state/ledger authentication.

    def test_real_source24_three_replacement_binding_without_authority_stub(self):
        candidate = copy.deepcopy(PINS)
        for name in T.M.INITIAL_TRANSPORT_CHANGED:
            candidate[name] = T.C.sha((T.P / "candidate" / name).read_bytes())
        scope = {"original_source_pins": PINS, "replacement_source_pins": candidate,
                 "original_descriptors": {k: POLICY[k] for k in T.M.DESCRIPTORS}}
        self.assertTrue(T.M.transport_source_binding(POLICY, scope, PINS))
        self.assertEqual(len(candidate), 24)
        self.assertEqual({n for n in candidate if candidate[n] != PINS[n]},
            T.M.INITIAL_TRANSPORT_CHANGED)

    def test_supplied_h60_scope_cannot_be_relabelled_v4(self):
        self.assertEqual(SCOPE["schema_version"], T.M.PROMPT_CAPABILITY_SCHEMA)
        self.assertEqual(SCOPE["policy_id"], "economic-loop-c01-finite-governed-successor-11")
        self.assertNotEqual(SCOPE["policy_id"], POLICY["policy_id"])
        with self.assertRaisesRegex(ValueError, "transport_source_epoch_policy12_descriptor_binding"):
            T.M.transport_source_binding(POLICY, SCOPE, PINS)

    def test_genuine_request_policy_context_and_material_fingerprint(self):
        context = REQUEST["context"]
        self.assertEqual(REQUEST["sequence"], 1)
        self.assertEqual(REQUEST["policy_sha256"], T.C.digest(POLICY))
        self.assertEqual(REQUEST["context_sha256"], T.C.digest(context))
        self.assertEqual(INITIAL["policy_sha256"], T.C.digest(POLICY))
        self.assertEqual(INITIAL["material_fingerprint"],
            T.G.material_fingerprint(context["material_projection"]))
        self.assertEqual(context["material_initial"]["descriptor_reference"]["sha256"],
            T.C.sha((CACHE / "initial-material.json").read_bytes()))
        self.assertEqual(context["material_initial"]["projection_reference"], INITIAL["projection_reference"])
        self.assertEqual(len(context["material_projection"]["ohlcv"]["rows"]), 48)
        self.assertEqual(len(context["material_projection"]["feature_materials"][0]["rows"]), 48)

    def test_pinned_v3_renderer_positive_with_real_feature_scope(self):
        scope = REQUEST["context"]["material_projection"]["feature_scope"]
        value = INTERFACE.fixture(scope, expression_v3=True)
        checked = DSL.validate_execution_contract(value)
        self.assertEqual(checked, value)
        source = DSL.render_strategy_source("OfflineSource60GrammarProbe", checked)
        self.assertTrue(source.strip())
        compile(source, "<offline-real-source60-renderer>", "exec")
        # Rendered code is compiled, never executed. Full strict_validate still
        # requires the original template task and input artifact manifest.

    def test_genuine001_old_and_candidate_construction_byte_exact(self):
        context = REQUEST["context"]
        scope = context["material_projection"]["feature_scope"]
        research = REQUEST["task"]["params"]["research_request"]
        marker = "Material summary: "
        summary, _ = json.JSONDecoder().raw_decode(research.split(marker, 1)[1])
        grammar = CONTRACT.grammar(scope, summary, expression_v3=True, prospective=True)
        observations = REQUEST["task"]["params"]["input_artifact"]["observations"][:-1]
        old = T.OLD.build_initial_material_request(POLICY, 1, copy.deepcopy(context), observations, grammar)
        new = T.G.build_initial_material_request(POLICY, 1, copy.deepcopy(context), observations, grammar)
        self.assertEqual(T.G.encoded(old), T.G.encoded(new))
        self.assertEqual(T.G.encoded(new), T.G.encoded(REQUEST["task"]))
        self.assertEqual(T.C.sha((CACHE / "request001/request.json").read_bytes()),
            "45142891ad6e5064e51749d1ce1b6f8157c914521c93e96990dd02787cae0aba")
        # Summary is the frozen request's historical summary, not independently
        # reverified archive coverage. No reservation or publication occurs.

    def test_actual_opted_in_grammar_stops_on_missing_frozen_registry(self):
        root = self.original_root()
        context = copy.deepcopy(REQUEST["context"])
        context.pop("request_grammar_projection")
        proof = {"descriptor": INITIAL, "context": context["material_initial"],
                 "projection": context["material_projection"]}
        # Proof is supplied frozen data, not a revalidated full-archive proof.
        # The actual candidate -> retained -> migration call stops before using
        # it or rendering, with no substituted pointer or acceptance callback.
        with self.assertRaisesRegex(VERSIONS.VersionDrift,
                "physical_file:.*09_configs/research_programs_v1.json"):
            T.S.bind_prospective_request_grammar(root, POLICY, context, proof)
        self.assertNotIn("request_grammar_projection", context)

    def test_actual_initial_verifier_stops_on_missing_owner_original(self):
        root = self.original_root()
        with self.assertRaisesRegex(ValueError, "material_reopen:reference_file"):
            T.R.verify_initial_context(root, POLICY, REQUEST["context"], for_admission=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
