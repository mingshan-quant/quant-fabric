"""Synthetic offline parser tests of PR4's real loader/initial builders.

No signatures, acceptance, VerifiedFinder qualification, dispatch or Hub replay.
Only Source60 authority and successful acceptance/import boundaries are stubbed
in conditional-success tests. Rejection tests use the actual signed_receipt.
Governance source bodies are read as bytes and are never imported.
"""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import ExitStack
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
P = HERE.parent
REPO = next(parent for parent in P.parents
            if (parent / "runtime/hub/research_development_supply_contract.py").is_file())
INPUTS = json.loads((HERE / "source-inputs.json").read_text())
for row in INPUTS["files"]:
    raw = (REPO / row["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise RuntimeError("offline_exact_input_drift:" + row["path"])


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


C = load("research_development_supply_contract",
         REPO / "runtime/hub/research_development_supply_contract.py")
V = load("research_supply_versions", P.parents[2] / "candidate/10_scripts/research_supply_versions.py")
M = load("research_supply_migration", P / "candidate/research_supply_migration.py")
R = load("research_development_material_reopen",
         REPO / INPUTS["offline_retained_dependency"]["fixture_path"])
G = load("research_material_projection", P / "candidate/research_material_projection.py")
OLD = load("_offline_retained_projection", REPO / "runtime/hub/research_material_projection.py")
S = load("_offline_candidate_supply", P / "candidate/research_development_supply.py")
CHECK = load("_offline_prospective_check", P / "prospective_full_interface_check.py")


class Fixture:
    """A temporary, synthetic 24-source parser closure, never an accepted epoch."""
    def __init__(self, root):
        self.root = root
        fixed = ("active_root_contract.py", "canonical_delivery_registry.py",
                 "research_consumer_bootstrap.py")
        names = sorted(M.INITIAL_TRANSPORT_CHANGED) + list(fixed)
        names += ["research_development_material_reopen.py"]
        names += ["synthetic_parser_%02d.py" % i for i in range(17)]
        self.old, self.new, self.bodies = {}, {}, {}
        for name in names:
            if name in fixed:
                body = (REPO / "runtime/hub" / name).read_bytes()
                self.old[name] = C.sha(body)
            elif name in M.INITIAL_TRANSPORT_CHANGED:
                body = (P / "candidate" / name).read_bytes()
                self.old[name] = C.sha(("# synthetic old parser body " + name).encode())
            elif name == "research_development_material_reopen.py":
                body = (REPO / INPUTS["offline_retained_dependency"]["fixture_path"]).read_bytes()
                self.old[name] = C.sha(body)
            else:
                body = ("# SYNTHETIC inert parser input " + name + "\n").encode()
                self.old[name] = C.sha(body)
            self.new[name] = C.sha(body)
            self.bodies[name] = body
            path = root / "10_scripts" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        self.old_descriptors, self.new_descriptors = {}, {}
        for key in M.DESCRIPTORS:
            def descriptor(pins):
                return {"schema_version": "SYNTHETIC_" + key,
                        "sources": [{"path": "10_scripts/" + n, "sha256": v}
                                    for n, v in pins.items()]}
            self.old_descriptors[key] = self.ref("fixture/old-" + key + ".json", descriptor(self.old))
            self.new_descriptors[key] = self.ref("fixture/new-" + key + ".json", descriptor(self.new))
        self.policy = {"policy_id": "SYNTHETIC_OFFLINE_PARSER_POLICY",
                       "budget": {"max_proposals": 2}, **self.old_descriptors}
        self.policy_ref = self.ref("fixture/policy.json", self.policy)
        prior_path = "11_packages/research_supply/" + self.policy["policy_id"] + "/requests/001/"
        prior_context = {"synthetic": "not actual request001"}
        self.prior = self.ref(prior_path + "request.json", {
            "sequence": 1, "policy_sha256": C.digest(self.policy),
            "context": prior_context, "context_sha256": C.digest(prior_context),
            "task": {"task_id": self.policy["policy_id"] + "-idea-01"}})
        self.prior_bytes = (root / self.prior["path"]).read_bytes()
        self.decision = self.ref(prior_path + "decision.json", {"status": "PROPOSAL_REJECTED"})
        self.acceptance = self.ref("fixture/NONACCEPTED-receipt.json", {
            "synthetic": True, "acceptance": "NONE"})
        self.scope = {
            "schema_version": M.INITIAL_TRANSPORT_SCHEMA,
            "policy": self.policy_ref, "policy_id": self.policy["policy_id"],
            "original_descriptors": self.old_descriptors,
            "replacement_descriptors": self.new_descriptors,
            "original_source_pins": self.old, "replacement_source_pins": self.new,
            "effects": {**M.EFFECTS, "historical_negative_interpretation":
                        "verified_format_rejected_semantic_abstention_v2"},
            "source_authority": {"manifest": M.SOURCE60_MANIFEST,
                                "signature": M.SOURCE60_SIGNATURE,
                                "registry_event_id": M.SOURCE60_EVENT_ID},
            "prior_rejection": {"request": self.prior, "decision": self.decision}}
        self.calls = []
        self.save()

    def ref(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        body = C.encoded(value)
        path.write_bytes(body)
        return {"path": name, "sha256": C.sha(body)}

    def save(self, *, enabled=True, migration=True, reopen=False, schema=None):
        value = {"schema_version": schema or M.INITIAL_TRANSPORT_SCHEMA,
                 "scope": self.scope, "acceptance": self.acceptance}
        ref = self.ref("fixture/migration.json", value)
        pointer = {"enabled": enabled, **self.policy_ref,
                   "material_reopen_admission_enabled": reopen}
        if migration:
            pointer["consumer_migration"] = ref
        self.ref("09_configs/research_programs_v1.json", {"development_supply": pointer})

    def source_authority_stub(self, root, source):
        # Stubs ORIGINAL epoch authentication only, not transport_source_binding.
        assert Path(root) == self.root and source == self.scope["source_authority"]
        return self.old

    def imported(self, name):
        self.calls.append(name)
        return types.SimpleNamespace(
            __file__=str(self.root / "10_scripts" / (name + ".py")),
            _QF_VERIFIED_SOURCE_SHA=self.new[name + ".py"])

    def conditional_boundaries(self, stack):
        stack.enter_context(patch.object(M, "accepted_source60", side_effect=self.source_authority_stub))
        accept = stack.enter_context(patch.object(M, "signed_receipt",
            side_effect=lambda *a: self.calls.append("ACCEPTANCE_BOUNDARY_STUB_NO_SIGNATURE")))
        imports = stack.enter_context(patch.object(M.importlib, "import_module", side_effect=self.imported))
        return accept, imports

    def context(self):
        return {"material_reuse_basis": {
                    "previous_sequence": 1, "previous_status": "PROPOSAL_REJECTED",
                    "material_role": "REUSED_FROZEN_INPUT_NOT_NEW_INFORMATION"},
                "material_initial": {"projection_reference":
                    {"path": "fixture/projection.json", "sha256": "0" * 64}},
                "material_projection": {"synthetic": True}, "previous_proposals": [{}]}


def material_fixture():
    """48 synthetic OHLCV + 48 feature rows, including missing feature values."""
    authority = {"path": "fixture/authority.json", "sha256": "0" * 64}
    start = 1700000000000
    bars = [[start + i * 3600000, 100 + i, 101 + i, 99 + i, 100.5 + i, 10]
            for i in range(48)]
    features = [[row[0], None if i < 2 else i / 10] for i, row in enumerate(bars)]
    projection = {
        "contract": G.FEATURE_CONTRACT, "sample_class": G.SAMPLE,
        "authority_reference": authority,
        "market": {"pair": "SYNTHETIC/USDT:USDT", "timeframe": "1h",
                   "research_timerange": "20260101-20260103",
                   "market_type": "SYNTHETIC", "exchange": "SYNTHETIC"},
        "time_semantics": {"no_fill": True}, "selector": {"bars": 48},
        "ohlcv": {"columns": ["timestamp_ms", "open", "high", "low", "close", "volume"],
                  "rows": bars},
        "parent": {"excerpts": [{"source": "synthetic inert prior", "semantic_ast": "Module(body=[])"}],
                   "cost_model": {}, "informative_pairs": []},
        "feature_scope": {"candle": ["close"], "informative": ["synthetic_feature"], "sidecars": []},
        "feature_materials": [{
            "columns": ["timestamp_ms", "synthetic_feature"], "rows": features,
            "binding": {"kind": "SYNTHETIC", "component": "mark",
                        "pair": "SYNTHETIC/USDT:USDT", "timeframe": "1h",
                        "candle_type": "mark", "columns": ["synthetic_feature"]},
            "time_semantics": {"no_fill": True}, "sample_class": G.SAMPLE}]}
    projection["material_fingerprint"] = G.material_fingerprint(projection)
    pref = {"path": "fixture/projection.json", "sha256": G.sha(G.encoded(projection))}
    policy = {
        "policy_id": "SYNTHETIC_BUILDER_ONLY", "asset": "SYNTHETIC/USDT:USDT",
        "not_before": "2026-01-01T00:00:00Z", "sample_class": G.SAMPLE,
        "mission_source": authority, "worker_version": "1.1.23.132",
        "worker_identity": {"version": "1.1.23.132"},
        "research_profile": {"policy": {"max_requests": 1, "max_tokens": 8192,
            "timeout_seconds": 240, "tools": [], "retries": 0}},
        "budget": {"max_proposals": 2, "max_model_seconds": 240},
        "finite_allocation": {"schema_version": "research_finite_allocation_v1",
            "decision_id": "SYNTHETIC", "resource_id": "NO_RESOURCE"},
        "material_contract": {"path": "fixture/material.json", "sha256": "0" * 64}}
    context = {
        "material_projection": projection,
        "material_initial": {"schema_version": R.INITIAL_SCHEMA,
            "descriptor_reference": {"path": "fixture/initial.json", "sha256": "0" * 64},
            "projection_reference": pref, "authority_reference": authority,
            "material_fingerprint": projection["material_fingerprint"],
            "material_role": "REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION"}}
    return policy, context


def mark(policy, context):
    context["material_reuse_basis"] = {"previous_sequence": 1, "previous_status": "PROPOSAL_REJECTED",
        "material_role": "REUSED_FROZEN_INPUT_NOT_NEW_INFORMATION"}
    context["previous_proposals"] = [{"status": "PROPOSAL_REJECTED", "synthetic": True}]
    context["initial_transport"] = {"schema_version": G.INITIAL_TRANSPORT,
        "sequence": 2, "prior_sequence": 1, "prior_status": "PROPOSAL_REJECTED",
        "policy_id": policy["policy_id"],
        "projection_reference": context["material_initial"]["projection_reference"],
        "migration_scope_sha256": "0" * 64}  # Shape only; not an accepted scope.


class Loader(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="source24-SYNTHETIC-")
        self.addCleanup(self.tmp.cleanup)
        self.f = Fixture(Path(self.tmp.name).resolve())

    def test_missing_scope_retains_unmarked_path_but_rejects_marker(self):
        f = self.f; f.save(migration=False)
        with patch.object(M.importlib, "import_module") as imports:
            self.assertIsNone(M.resolve(f.root, f.policy))
            self.assertIsNone(M.initial_transport_marker(f.root, f.policy, 2, f.context()))
            with self.assertRaisesRegex(ValueError, "unqualified_initial_transport"):
                M.verify_initial_transport(f.root, f.policy, 2, {"initial_transport": {}})
            imports.assert_not_called()

    def test_nonaccepted_v4_receipt_fails_real_marker_before_import(self):
        f = self.f
        with patch.object(M, "accepted_source60", side_effect=f.source_authority_stub), \
                patch.object(M.importlib, "import_module") as imports:
            with self.assertRaisesRegex(ValueError, "acceptance_receipt"):
                M.initial_transport_marker(f.root, f.policy, 2, f.context())
            imports.assert_not_called()

    def test_incompatible_migration_schema_fails_before_authority_or_import(self):
        f = self.f; f.save(schema="SYNTHETIC_UNSUPPORTED_VERSION")
        with patch.object(M, "accepted_source60") as authority, \
                patch.object(M.importlib, "import_module") as imports:
            with self.assertRaisesRegex(ValueError, "migration_shape"):
                M.resolve(f.root, f.policy)
            authority.assert_not_called(); imports.assert_not_called()

    def test_source_pin_drift_fails_before_receipt_or_import(self):
        f = self.f
        target = f.root / "10_scripts/research_material_projection.py"
        target.write_bytes(target.read_bytes() + b"\n# offline drift\n")
        with patch.object(M, "accepted_source60", side_effect=f.source_authority_stub), \
                patch.object(M, "signed_receipt") as receipt, \
                patch.object(M.importlib, "import_module") as imports:
            with self.assertRaisesRegex(ValueError, "source_before_import:research_material_projection.py"):
                M.resolve(f.root, f.policy)
            receipt.assert_not_called(); imports.assert_not_called()

    def test_incompatible_descriptor_semantics_fail_before_receipt_or_import(self):
        f = self.f
        spec = V.reference(f.root, f.scope["replacement_descriptors"]["consumer_version"])
        spec["schema_version"] = "SYNTHETIC_INCOMPATIBLE_INTERFACE"
        f.scope["replacement_descriptors"]["consumer_version"] = f.ref("fixture/incompatible-descriptor.json", spec)
        f.save()
        with patch.object(M, "accepted_source60", side_effect=f.source_authority_stub), \
                patch.object(M, "signed_receipt") as receipt, \
                patch.object(M.importlib, "import_module") as imports:
            with self.assertRaisesRegex(ValueError, "descriptor_semantics:consumer_version"):
                M.resolve(f.root, f.policy)
            receipt.assert_not_called(); imports.assert_not_called()

    def test_wrong_loaded_marker_fails_after_receipt_before_return(self):
        f = self.f
        with ExitStack() as stack:
            receipt, imports = f.conditional_boundaries(stack)
            def bad_import(name):
                value = f.imported(name)
                if name == "research_material_projection":
                    value._QF_VERIFIED_SOURCE_SHA = "0" * 64
                return value
            imports.side_effect = bad_import
            with self.assertRaisesRegex(ValueError, "loaded_source:research_material_projection.py"):
                M.resolve(f.root, f.policy)
            receipt.assert_called_once()
            self.assertEqual(f.calls[0], "ACCEPTANCE_BOUNDARY_STUB_NO_SIGNATURE")

    def test_exact24_three_replacements_and_order_conditional_only(self):
        f = self.f
        self.assertTrue(M.transport_source_binding(f.policy, f.scope, f.old))
        self.assertEqual(len(f.new), 24)
        self.assertEqual({n for n in f.new if f.old[n] != f.new[n]}, M.INITIAL_TRANSPORT_CHANGED)
        with ExitStack() as stack:
            f.conditional_boundaries(stack)
            self.assertEqual(M.resolve(f.root, f.policy), f.scope)
        self.assertEqual(f.calls[0], "ACCEPTANCE_BOUNDARY_STUB_NO_SIGNATURE")
        self.assertEqual(len(f.calls[1:]), 24)

    def test_source_set_replacement_expansion_rejected(self):
        f = self.f
        for mutation in ("extra", "fourth_change", "missing"):
            scope = copy.deepcopy(f.scope)
            if mutation == "extra":
                scope["replacement_source_pins"]["extra.py"] = "0" * 64
            elif mutation == "fourth_change":
                scope["replacement_source_pins"]["active_root_contract.py"] = "0" * 64
            else:
                scope["replacement_source_pins"].pop("synthetic_parser_00.py")
            with self.subTest(mutation=mutation), self.assertRaisesRegex(
                    ValueError, "transport_source_epoch_policy12_descriptor_binding"):
                M.transport_source_binding(f.policy, scope, f.old)

    def test_reopen_hold_does_not_gate_initial_marker_conditional_only(self):
        f = self.f; f.save(reopen=False)
        with ExitStack() as stack:
            f.conditional_boundaries(stack)
            marker = M.initial_transport_marker(f.root, f.policy, 2, f.context())
            self.assertEqual(marker["schema_version"], M.INITIAL_TRANSPORT_MARKER)
            self.assertEqual(marker["migration_scope_sha256"], C.sha(C.encoded(f.scope)))
            self.assertNotIn("runtime_acceptance", marker)
            context = f.context()
            S.bind_prospective_initial_transport(f.root, f.policy, 2, context)
            self.assertEqual(context["initial_transport"], marker)

    def test_supply_disable_blocks_resolver_before_acceptance(self):
        f = self.f; f.save(enabled=False)
        with patch.object(M, "signed_receipt") as receipt:
            with self.assertRaisesRegex(ValueError, "inactive_pointer"):
                M.resolve(f.root, f.policy)
            receipt.assert_not_called()

    def test_incorrect_marker_rejected_at_real_verification_interface(self):
        f = self.f
        with ExitStack() as stack:
            f.conditional_boundaries(stack)
            context = f.context()
            marker = M.initial_transport_marker(f.root, f.policy, 2, context)
            context["initial_transport"] = {**marker, "migration_scope_sha256": "0" * 64}
            with self.assertRaisesRegex(ValueError, "transport_marker_binding"):
                M.verify_initial_transport(f.root, f.policy, 2, context)

    def test_sequence001_unchanged_without_marker_conditional_only(self):
        f = self.f
        with ExitStack() as stack:
            f.conditional_boundaries(stack)
            self.assertIsNone(M.initial_transport_marker(f.root, f.policy, 1, {}))
        self.assertEqual((f.root / f.prior["path"]).read_bytes(), f.prior_bytes)

    def test_reference_pin_drift_uses_actual_VersionDrift_exception(self):
        f = self.f
        with self.assertRaisesRegex(V.VersionDrift, "reference_hash"):
            V.reference(f.root, {**f.policy_ref, "sha256": "0" * 64})

    def test_signature_path_rejected_without_registry_import(self):
        f = self.f
        ref = f.ref("fixture/receipt-shape.json", {
            "schema_version": "research_supply_migration_acceptance_v1",
            "signature": {"path": "fixture/NOT_A_SIGNATURE.json", "sha256": "0" * 64},
            "registry_readback": {}})
        with self.assertRaisesRegex(ValueError, "signature_authority"):
            M.signed_receipt(f.root, ref, f.scope)

    def test_source60_identity_mismatch_rejected_without_registry_import(self):
        with self.assertRaisesRegex(ValueError, "source60_exact_identity"):
            M.accepted_source60(self.f.root, {"synthetic": "not accepted Source60"})

    def test_well_shaped_but_unsigned_receipt_rejected_by_real_receipt_parser(self):
        f = self.f
        signature = f.ref("15_hub_acceptance/SYNTHETIC_UNSIGNED.json", {"synthetic": True})
        receipt = f.ref("fixture/well-shaped-nonacceptance.json", {
            "schema_version": "research_supply_migration_acceptance_v1",
            "signature": signature, "registry_readback": {}})
        registry = types.ModuleType("canonical_delivery_registry")
        registry.ROOT = f.root
        # The external signature validator boundary explicitly REFUSES this input.
        # No accepting signature validator or signing implementation exists here.
        registry.acceptance_contract_errors = lambda value: ["SYNTHETIC_UNSIGNED_NOT_ACCEPTANCE"]
        with patch.dict(sys.modules, {"canonical_delivery_registry": registry}), \
                patch.object(M, "accepted_source60", side_effect=f.source_authority_stub), \
                patch.object(M.importlib, "import_module") as imports:
            f.acceptance = receipt; f.save()
            with self.assertRaisesRegex(ValueError, "signature_invalid"):
                M.initial_transport_marker(f.root, f.policy, 2, f.context())
            imports.assert_not_called()

    def test_reopen_hold_is_not_initial_reuse_branch_contract(self):
        tree = ast.parse((P / "candidate/research_development_supply.py").read_bytes())
        observer = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                        and n.name == "observer_candidate")
        branch = next(n for n in ast.walk(observer) if isinstance(n, ast.If)
                      and ast.unparse(n.test) == "initial is not None and (not rounds or previous_rejection)")
        self.assertNotIn("material_reopen_admission_enabled", ast.unparse(branch))
        self.assertIn("bind_prospective_initial_transport", ast.unparse(branch))
        reopen_tree = ast.parse((REPO / INPUTS["offline_retained_dependency"]["fixture_path"]).read_bytes())
        initial = next(n for n in reopen_tree.body if isinstance(n, ast.FunctionDef) and n.name == "initial_material")
        self.assertNotIn("admission_authority", ast.unparse(initial))
        # Byte-identical retained dependency alias; full Source60 authentication is absent.


class Builders(unittest.TestCase):
    def build(self, policy, context, sequence=2, module=G):
        return module.build_initial_material_request(policy, sequence, context, [], "Synthetic offline grammar. ")

    def test_synthetic001_old_and_candidate_builders_are_byte_exact(self):
        policy, context = material_fixture()
        old = self.build(policy, copy.deepcopy(context), sequence=1, module=OLD)
        new = self.build(policy, copy.deepcopy(context), sequence=1)
        self.assertEqual(OLD.encoded(old), G.encoded(new))
        # Real request001 bytes are absent and are NOT claimed by this parity test.

    def test_incompatible_worker_version_and_identity_fail_initial_interface(self):
        for worker, identity in (("UNSUPPORTED", "UNSUPPORTED"), ("1.1.23.132", "1.1.23.130")):
            policy, context = material_fixture()
            policy["worker_version"] = worker; policy["worker_identity"]["version"] = identity
            with self.subTest(worker=worker, identity=identity), self.assertRaisesRegex(ValueError, "initial_worker"):
                self.build(policy, context)

    def test_lossless48_ohlcv_and48_feature_rows_with_missing_values(self):
        policy, context = material_fixture(); mark(policy, context)
        before = G.encoded(context)
        task = self.build(policy, context)
        view = task["params"]["input_artifact"]["observations"][-1]["projection"]
        restored = G.reconstruct_initial_grid(view, context["material_projection"])
        self.assertEqual(G.encoded(restored), G.encoded(context["material_projection"]))
        self.assertEqual(len(restored["ohlcv"]["rows"]), 48)
        self.assertEqual(len(restored["feature_materials"][0]["rows"]), 48)
        self.assertIsNone(restored["feature_materials"][0]["rows"][0][1])
        self.assertEqual(G.encoded(context), before)
        G.request_transport_proof(task)

    def test_missing_or_misaligned_feature_rows_rejected_by_real_compose(self):
        for mutation in ("missing_feature", "missing_ohlcv", "wrong_clock"):
            policy, context = material_fixture(); mark(policy, context)
            projection = context["material_projection"]
            if mutation == "missing_feature":
                projection["feature_materials"][0]["rows"].pop()
            elif mutation == "missing_ohlcv":
                projection["ohlcv"]["rows"].pop()
            else:
                projection["feature_materials"][0]["rows"][1][0] += 1
            # Direct compose isolates transport shape; no fake hash-bound upstream validation.
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, "lossless_feature_grid_alignment"):
                G.compose_material_request(policy, 2, context, [], "", projection,
                    context["material_initial"]["projection_reference"], "material_initial")

    def test_bad_marker_rejected_by_initial_builder(self):
        policy, context = material_fixture(); mark(policy, context)
        context["initial_transport"]["sequence"] = 3
        with self.assertRaisesRegex(ValueError, "initial_transport_identity"):
            self.build(policy, context)

    def test_hub_only_check_cannot_become_local_production_evidence(self):
        with self.assertRaisesRegex(ValueError, "actual_Hub_only"):
            CHECK.main()

    def prompt_measure(self, task):
        params = task["params"]
        value = {"task_id": task["task_id"], "research_request": params["research_request"],
                 "input_artifact": params["input_artifact"], "freqtrade_reference": params["freqtrade_reference"],
                 "challenge_nonce": params["challenge_nonce"]}
        raw = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).replace("\n", "\r\n").encode()
        prompt = G.worker130_prompt(params, G.sha(raw))
        return len(prompt.encode()), len(subprocess.list2cmdline([prompt]).encode("utf-16-le")) // 2 + G.ARGV_PATH_ALLOWANCE + 1

    def boundary_task(self):
        return {"task_id": "SYNTHETIC", "params": {"research_request": "", "input_artifact": {},
            "freqtrade_reference": {}, "challenge_nonce": "SYNTHETIC"}}

    def test_utf8_exact_limit_ascii_and_multibyte_fail_closed(self):
        for seed in ("A", "\U0001f680"):
            task = self.boundary_task()
            task["params"]["research_request"] = seed
            base, _ = self.prompt_measure(task)
            task["params"]["research_request"] += "A" * (G.MAX_PROMPT_UTF8 - base)
            proof = G.request_transport_proof(task)
            self.assertEqual(proof["prompt_utf8_bytes"], 27000)
            task["params"]["research_request"] += "A"
            with self.subTest(seed=seed), self.assertRaisesRegex(ValueError, "utf8=27001/27000"):
                G.request_transport_proof(task)

    def test_argv_utf16_strict_limit_counts_quote_escaping(self):
        task = self.boundary_task()
        task["params"]["research_request"] = '"' * 10000
        _, units = self.prompt_measure(task)
        task["params"]["research_request"] += "A" * (29999 - units)
        proof = G.request_transport_proof(task)
        self.assertEqual(proof["conservative_argv_utf16_units"], 29999)
        self.assertLess(proof["prompt_utf8_bytes"], 27000)
        task["params"]["research_request"] += "A"
        with self.assertRaisesRegex(ValueError, "argv_utf16=30000/30000"):
            G.request_transport_proof(task)


if __name__ == "__main__":
    unittest.main(verbosity=2)
