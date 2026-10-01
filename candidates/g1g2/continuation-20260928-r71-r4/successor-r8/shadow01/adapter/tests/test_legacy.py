"""Local fixture tests, never live qualification, acceptance, or model evidence.

Positive registration tests stub ONLY the unavailable original intake payload
reads, captured controller terminal selection, and desired Worker readback.
Original decision/receiving bytes, policies, material bundle and verifiers are
retained real bytes. Historical requests and registrations are synthetic.
"""
import base64
import ast
import copy
from datetime import datetime, timedelta, timezone
import errno
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
B = HERE.parents[3]
D = B / "continuation-20260928-r71-r4"
LEGACY = D / "governance"
ADAPTER = HERE.parent
HUB = B / "continuation-20260927-r71/hub-governance"
FRESH = B / "fresh-dependencies"
OLD = B.parent / "economic-loop-ascent-20260919/continuation-01/r48-continuation/r55-successor-closure"
sys.dont_write_bytecode = True
sys.path[:0] = [str(ADAPTER), str(D / "observed-history-r5/candidate"), str(LEGACY / "candidate/10_scripts"), str(LEGACY), str(B / "research/candidate"),
                str(B / "fresh-source/10_scripts"), str(FRESH / "10_scripts"),
                str(B / "fresh-report/10_scripts"), str(OLD / "build-r9/candidate")]
import research_development_supply_contract as C
import research_development_governance as G
import research_development_supply as S
import research_development_material_reopen as M
import research_material_projection as P
import research_development_operational_allocation as A

DECISION_RAW = (B / "continuation-20260927-r71/hub-readback/governance/decision.json").read_bytes()
RECEIVING_RAW = (B / "continuation-20260927-r71/hub-readback/governance/receiving.json").read_bytes()
NATIVE = json.loads(DECISION_RAW)
MATERIAL = json.loads((OLD / "material-source.json").read_bytes())
NOW = C.timestamp("2026-09-28T07:00:00+00:00")


class OperationalAllocationTests(unittest.TestCase):
    def setUp(self):
        (HERE / "test-runs").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=HERE / "test-runs")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.real_original = A.original_decision
        self.stub(A, "original_decision", lambda root, decision, receiving: self.original_without_intake(root, decision, receiving))
        runtime = types.ModuleType("research_program_controller")
        self.selection = {"status": "BUDGET_COMPLETE", "fixture_only": True}
        runtime.program_runtime = lambda *args: (copy.deepcopy(self.selection), {})
        guard = patch.dict(sys.modules, {"research_program_controller": runtime})
        guard.start(); self.addCleanup(guard.stop)
        self.stub(G, "desired_worker_identity", lambda root: copy.deepcopy(self.prior["worker_identity"]))
        for name in A.MATERIAL_PINS:
            origin = Path(sys.modules[name[:-3]].__file__)
            self.write("10_scripts/" + name, origin.read_bytes())
        decision_ref = self.write("04_reports/fixture-original/decision.json", DECISION_RAW)
        receiving_ref = self.write("04_reports/fixture-original/receiving.json", RECEIVING_RAW)
        old_path = NATIVE["facts"]["F1_r10_envelope"]["path"]
        old_ref = self.retained(old_path)
        self.old = S.load(self.root / old_path)
        owner_ref = self.retained(self.old["owner_source"]["path"])
        base_ref = self.retained(self.old["base_policy"]["path"])
        base = S.load(self.root / base_ref["path"])
        for ref in self.old["history_policies"]:
            self.retained(ref["path"])
        history = list(self.old["history_policies"])
        for index in range(1, 7):
            child = G.make_bound_child(self.root, self.old, base, old_ref, index, history)
            ref = self.put("11_packages/research_supply/" + child["policy_id"] + "/policy.json", child)
            history.append(ref)
        prior_path = NATIVE["facts"]["F4_successor05_line"]["path"]
        prior_ref = self.retained(prior_path)
        self.prior = S.load(self.root / prior_path)
        for key in ("mission_source", "sop_source", "template"):
            self.retained(self.prior[key]["path"])
        for index in range(1, 5):
            value = copy.deepcopy(self.prior)
            value["policy_id"] = "economic-loop-c01-governed-successor-" + str(index).zfill(2)
            self.put("11_packages/research_supply/" + value["policy_id"] + "/policy.json", value)
        for path in (self.root / "11_packages/research_supply").glob("*/policy.json"):
            policy = S.load(path)
            self.put(str(path.parent.relative_to(self.root) / "requests/001/request.json"),
                     {"sequence": 1, "policy_sha256": C.digest(policy), "fixture_only": True,
                      "task": {"task_id": policy["policy_id"] + "-idea-01"}})
            self.put(str(path.parent.relative_to(self.root) / "requests/001/decision.json"),
                     {"status": "PROPOSAL_REJECTED", "fixture_only": True})
        blocker_ref = self.put(NATIVE["facts"]["F4_successor05_line"]["blocker_record"]["path"],
                               {"updated_at": "2026-09-24T08:52:32.858078+00:00", "fixture_only": True})
        settlement = self.put("04_reports/fixture/settlement.json", {"fixture_only": True, "actual_costs": None})
        inputs = MATERIAL["descriptor"]["source_inputs"]
        for ref in inputs.values():
            self.fixture_material(ref)
        spec_ref = MATERIAL["descriptor"]["specification_reference"]
        spec = json.loads(base64.b64decode(MATERIAL["files"][spec_ref["path"]]["base64"]))
        spec.update(contract=P.FEATURE_CONTRACT, authority_reference=self.prior["mission_source"],
                    feature_bindings=[dict(kind="informative", component="mark", pair="BTC/USDT:USDT",
                        timeframe="1h", candle_type="mark", fmt="mark_{column}",
                        method_name="populate_informative_0", columns=["close"])])
        spec["selector"]["bars"] = 48
        projection = P.build_material_projection(*(M.read_reference(self.root, inputs[k])
                         for k in ("bundle", "manifest", "task")), spec)
        material = dict(source_inputs=inputs, specification_reference=self.put("04_reports/fixture/specification.json", spec),
                        projection_reference=self.put("04_reports/fixture/projection.json", projection),
                        qualification_references=[self.put("04_reports/fixture/engineering-test.json", {"fixture_only": True})])
        self.bindings = dict(decision=decision_ref, receiving=receiving_ref, owner_source=owner_ref,
                             predecessor_policy=prior_ref, predecessor_envelope=old_ref,
                             blocker_record=blocker_ref, material=material, settlement_references=[settlement])
        program = self.put("11_packages/research_programs/fixture/program.json", {"fixture_only": True})
        self.registry = dict(schema_version="governed_research_program_registry_v1",
                             development_supply=dict(enabled=True, **prior_ref),
                             development_governance=dict(enabled=True, **old_ref),
                             programs=[dict(enabled=True, **program)], unrelated={"must_survive": True})
        self.put(str(S.REGISTRY), self.registry)
        db_path = self.root / "14_ledgers/v8_canonical_core.sqlite3"
        db_path.parent.mkdir(exist_ok=True)
        db = sqlite3.connect(db_path)
        db.execute("CREATE TABLE outbox(commit_seq INTEGER)")
        db.execute("INSERT INTO outbox VALUES (5005)")
        db.commit(); db.close()
        self.before_files = self.snapshot()

    def stub(self, target, key, value):
        guard = patch.object(target, key, value)
        guard.start(); self.addCleanup(guard.stop)

    def original_without_intake(self, root, decision, receiving):
        self.assertEqual(decision["sha256"], A.DECISION_SHA)
        self.assertEqual(receiving["sha256"], A.RECEIVING_SHA)
        self.assertEqual(M.read_reference(root, decision), DECISION_RAW)
        self.assertEqual(M.read_reference(root, receiving), RECEIVING_RAW)
        return copy.deepcopy(NATIVE)

    def write(self, path, raw):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        return {"path": path, "sha256": C.sha(raw)}

    def put(self, path, value):
        return self.write(path, C.encoded(value))

    def retained(self, path):
        for root in (HUB, FRESH):
            if (root / path).is_file():
                return self.write(path, (root / path).read_bytes())
        raise FileNotFoundError(path)

    def fixture_material(self, ref):
        raw = base64.b64decode(MATERIAL["files"][ref["path"]]["base64"])
        self.assertEqual(C.sha(raw), ref["sha256"])
        return self.write(ref["path"], raw)

    def snapshot(self):
        return {str(p.relative_to(self.root)): C.sha(p.read_bytes()) for p in self.root.rglob("*") if p.is_file()}

    def register(self, now=NOW):
        return G.register_successor06(self.root, self.bindings, now=now)

    def test_exact_original_quantities_and_term(self):
        result = A.operational_limits(NATIVE, NOW.isoformat())
        self.assertEqual(result["max_children"], 1)
        self.assertEqual(result["max_proposals"], result["max_model_calls"])
        self.assertEqual(result["max_model_calls"], 2)
        self.assertEqual(result["max_economic_runs"], 1)
        self.assertEqual(result["max_total_worker_seconds"], 2400)
        self.assertEqual(result["concurrency"], 1)
        self.assertEqual(C.timestamp(result["expires_at"]) - NOW, timedelta(hours=144))

    def test_pinned_original_bytes_and_missing_intake_fail_closed(self):
        self.assertEqual(C.sha(DECISION_RAW), A.DECISION_SHA)
        self.assertEqual(C.sha(RECEIVING_RAW), A.RECEIVING_SHA)
        with self.assertRaisesRegex(ValueError, "reference_file"):
            self.real_original(self.root, self.bindings["decision"], self.bindings["receiving"])
        for key in ("decision", "receiving"):
            refs = copy.deepcopy(self.bindings)
            refs[key]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "original_.*_pin"):
                self.real_original(self.root, refs["decision"], refs["receiving"])

    def test_nested_native_is_not_forged_legacy_parent(self):
        original = copy.deepcopy(NATIVE)
        with self.assertRaisesRegex(ValueError, "standalone_registration"):
            G.parent_limits(NATIVE)
        self.assertEqual(original, NATIVE)

    def test_successful_registration_and_existing_supply_consumer(self):
        receipt = self.register()
        self.assertEqual(receipt["status"], "REGISTERED_READ_BACK_NOT_ACCEPTANCE")
        after = S.load(self.root / S.REGISTRY)
        self.assertEqual(after["programs"], self.registry["programs"])
        self.assertEqual(after["development_governance"], self.registry["development_governance"])
        self.assertEqual(after["unrelated"], self.registry["unrelated"])
        current = S.load(self.root / A.POLICY_PATH)
        self.assertEqual(current["canonical_floor"], 5005)
        self.assertNotEqual(current["canonical_floor"], self.prior["canonical_floor"])
        class Clock:
            @staticmethod
            def now(tz):
                return NOW
        with patch.object(A, "datetime", Clock):
            selected, _ = S.policy_from_registry(self.root, NOW)
        self.assertEqual(selected, current)
        self.assertFalse((self.root / A.DIRECTORY / "requests").exists())
        for path, pin in self.before_files.items():
            if path != str(S.REGISTRY):
                self.assertEqual(C.sha((self.root / path).read_bytes()), pin, path)

    def test_replay_is_byte_identical_no_reenable_or_re_date(self):
        first = self.register()
        before = self.snapshot()
        second = self.register(now=NOW + timedelta(days=10))
        self.assertTrue(second["replay"])
        self.assertEqual(second["expires_at"], first["expires_at"])
        self.assertEqual(before, self.snapshot())
        registry = S.load(self.root / S.REGISTRY)
        registry["development_supply"]["enabled"] = False
        self.put(str(S.REGISTRY), registry)
        before = self.snapshot()
        self.register()
        self.assertEqual(before, self.snapshot())

    def test_restart_before_cas_reuses_same_intent(self):
        with patch.object(S, "replace_checked", side_effect=RuntimeError("fixture_crash_before_cas")):
            with self.assertRaisesRegex(RuntimeError, "fixture_crash"):
                self.register()
        intent = (self.root / A.INTENT_PATH).read_bytes()
        receipt = self.register(now=NOW + timedelta(seconds=10))
        self.assertEqual(intent, (self.root / A.INTENT_PATH).read_bytes())
        self.assertEqual(receipt["registered_at"], NOW.isoformat())
        self.assertFalse((self.root / A.DIRECTORY / "requests").exists())

    def test_restart_after_cas_requires_readback_before_admission(self):
        with patch.object(A, "finish_readback", side_effect=RuntimeError("fixture_crash_after_cas")):
            with self.assertRaisesRegex(RuntimeError, "fixture_crash"):
                self.register()
        with self.assertRaises(ValueError):
            S.policy_from_registry(self.root, NOW)
        before = (self.root / S.REGISTRY).read_bytes()
        self.register(now=NOW + timedelta(seconds=1))
        self.assertEqual(before, (self.root / S.REGISTRY).read_bytes())

    def test_expired_uncommitted_intent_cannot_re_date(self):
        with patch.object(S, "replace_checked", side_effect=RuntimeError("crash")):
            with self.assertRaises(RuntimeError):
                self.register()
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "expired"):
            self.register(now=NOW + timedelta(hours=144))
        self.assertEqual(before, self.snapshot())

    def test_foreign_registry_is_not_rewound(self):
        with patch.object(S, "replace_checked", side_effect=RuntimeError("crash")):
            with self.assertRaises(RuntimeError):
                self.register()
        registry = copy.deepcopy(self.registry)
        registry["unrelated"]["new_work"] = True
        self.put(str(S.REGISTRY), registry)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "cas_conflict"):
            self.register()
        self.assertEqual(before, self.snapshot())

    def test_new_nonexpired_standalone_even_disabled_blocks(self):
        policy = copy.deepcopy(self.prior)
        policy.update(policy_id="economic-loop-c01-other", enabled=False,
                      expires_at=(NOW + timedelta(hours=1)).isoformat())
        self.put("11_packages/research_supply/economic-loop-c01-other/policy.json", policy)
        with self.assertRaisesRegex(ValueError, "other_nonexpired_allocation"):
            self.register()
        self.assertFalse((self.root / A.INTENT_PATH).exists())

    def test_new_nonexpired_parent_blocks(self):
        value = copy.deepcopy(self.old)
        value.update(delegation_id="economic-loop-c01-new-parent", expires_at=(NOW + timedelta(hours=1)).isoformat())
        self.put("04_reports/" + A.MISSION + "/other/envelope.json", value)
        with self.assertRaisesRegex(ValueError, "other_nonexpired_envelope"):
            self.register()

    def test_expired_alias_cannot_reuse_original_decision(self):
        policy = copy.deepcopy(self.prior)
        policy.update(policy_id="economic-loop-c01-alias", operational_allocation={"decision": self.bindings["decision"]})
        self.put("11_packages/research_supply/economic-loop-c01-alias/policy.json", policy)
        with self.assertRaisesRegex(ValueError, "decision_already_consumed"):
            self.register()

    def test_material_baseline_is_not_unlock_or_dormant_registration(self):
        raw = (B / "fresh-source/10_scripts/research_material_projection.py").read_bytes()
        self.write("10_scripts/research_material_projection.py", raw)
        with self.assertRaisesRegex(ValueError, "reference_hash"):
            self.register()
        self.assertFalse((self.root / A.DIRECTORY).exists())

    def test_all_material_consumer_sources_must_match(self):
        self.write("10_scripts/research_development_supply.py",
                   (LEGACY / "baseline-hooks/10_scripts/research_development_supply.py").read_bytes())
        with self.assertRaisesRegex(ValueError, "reference_hash"):
            self.register()

    def test_projection_tamper_rehash_is_not_unlock(self):
        ref = self.bindings["material"]["projection_reference"]
        projection = S.load(self.root / ref["path"])
        projection["feature_materials"][0]["rows"][0][1] += 1
        projection["material_fingerprint"] = P.material_fingerprint(projection)
        self.bindings["material"]["projection_reference"] = self.put(ref["path"], projection)
        with self.assertRaisesRegex(ValueError, "recompute_mismatch"):
            self.register()

    def test_missing_qualification_and_settlement_bindings(self):
        for target, key in ((self.bindings["material"], "qualification_references"), (self.bindings, "settlement_references")):
            with self.subTest(key=key):
                before = target[key]
                target[key] = []
                with self.assertRaises(ValueError):
                    self.register()
                self.assertFalse((self.root / A.INTENT_PATH).exists())
                target[key] = before

    def test_omitted_intervening_standalone_fails(self):
        path = self.root / "11_packages/research_supply/economic-loop-c01-governed-successor-03/policy.json"
        path.unlink()
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.register()

    def test_open_old_request_fails(self):
        path = self.root / Path(self.bindings["predecessor_policy"]["path"]).parent / "requests/001/decision.json"
        path.unlink()
        with self.assertRaisesRegex(ValueError, "unsettled_old_request"):
            self.register()

    def test_nonterminal_decision_file_is_not_settlement(self):
        path = Path(self.bindings["predecessor_policy"]["path"]).parent / "requests/001/decision.json"
        self.put(str(path), {"status": "RECEIVED", "fixture_only": True})
        with self.assertRaisesRegex(ValueError, "unsettled_old_request"):
            self.register()
        self.assertFalse((self.root / A.INTENT_PATH).exists())

    def test_existing_supply_lock_serializes_registration(self):
        with S.lock(self.root / "14_ledgers/.research_development_supply.lock"):
            with self.assertRaises(BlockingIOError):
                self.register()
        self.assertFalse((self.root / A.INTENT_PATH).exists())

    def test_old_child_budget_cannot_be_reset(self):
        path = self.root / "11_packages/research_supply/economic-loop-c01-governed-r10-child-03/policy.json"
        value = S.load(path)
        value["budget"]["max_proposals"] = 3
        self.put(str(path.relative_to(self.root)), value)
        with self.assertRaises(ValueError):
            self.register()

    def test_old_charges_immutable_through_replay(self):
        self.register()
        path = self.root / Path(self.bindings["predecessor_policy"]["path"]).parent / "requests/001/decision.json"
        value = S.load(path)
        value["status"] = "PROGRAM_PUBLISHED"
        self.put(str(path.relative_to(self.root)), value)
        with self.assertRaisesRegex(ValueError, "reference_hash"):
            self.register()

    def test_running_program_blocks_without_new_allocation(self):
        self.selection["status"] = "RUNNING"
        with self.assertRaisesRegex(ValueError, "program_not_terminal"):
            self.register()
        self.assertFalse((self.root / A.INTENT_PATH).exists())

    def test_canonical_floor_drift_fails_recovery_without_new_term(self):
        with patch.object(S, "replace_checked", side_effect=RuntimeError("crash")):
            with self.assertRaises(RuntimeError):
                self.register()
        db = sqlite3.connect(self.root / "14_ledgers/v8_canonical_core.sqlite3")
        db.execute("INSERT INTO outbox VALUES (5006)"); db.commit(); db.close()
        with self.assertRaisesRegex(ValueError, "canonical_floor_changed"):
            self.register()

    def test_changed_bindings_on_replay_fail(self):
        self.register()
        self.bindings["material"]["qualification_references"].append(self.bindings["settlement_references"][0])
        with self.assertRaisesRegex(ValueError, "replay_changed_inputs"):
            self.register()

    def test_strip_policy_binding_cannot_bypass_consumer(self):
        self.register()
        policy = S.load(self.root / A.POLICY_PATH)
        policy.pop("operational_allocation")
        registry = S.load(self.root / S.REGISTRY)
        with self.assertRaisesRegex(ValueError, "registered_policy_identity"):
            G.verify_operational_policy(self.root, policy, registry, for_admission=False)

    def test_caps_time_scope_profile_and_history_mutations_rejected(self):
        self.register()
        plan = S.load(self.root / A.INTENT_PATH)
        changes = [lambda v: v["policy"]["budget"].update(max_proposals=3),
                   lambda v: v["policy"]["budget"].update(max_concurrent_executions=2),
                   lambda v: v["policy"].update(expires_at=(NOW + timedelta(hours=145)).isoformat()),
                   lambda v: v["policy"]["research_profile"]["policy"].update(max_tokens=10000),
                   lambda v: v["policy"].update(research_only=False),
                   lambda v: v["history"]["policy_accounting"].clear(),
                   lambda v: v["predecessor_reserved"]["old_charges"].update(proposals=0),
                   lambda v: v.update(canonical_floor=True)]
        for change in changes:
            altered = copy.deepcopy(plan); change(altered)
            with self.subTest(change=changes.index(change)), self.assertRaises(ValueError):
                A.validate_plan(self.root, altered)

    def test_archive_validation_after_expiry_never_admits(self):
        self.register()
        policy = S.load(self.root / A.POLICY_PATH)
        registry = S.load(self.root / S.REGISTRY)
        registry["development_supply"]["enabled"] = False
        G.verify_operational_policy(self.root, policy, registry, for_admission=False)
        with self.assertRaisesRegex(ValueError, "registration_revoked"):
            G.verify_operational_policy(self.root, policy, registry)

    def test_path_escape_symlink_hash_and_duplicate_json_fail(self):
        with self.assertRaisesRegex(ValueError, "duplicate_json_key"):
            A.decode('{"a": 1, "a": 2}')
        with self.assertRaisesRegex(ValueError, "reference_path"):
            M.read_reference(self.root, {"path": "../outside", "sha256": "0" * 64})
        alias = self.root / "alias.json"
        alias.symlink_to(self.root / self.bindings["decision"]["path"])
        with self.assertRaisesRegex(ValueError, "reference_file"):
            M.read_reference(self.root, {"path": "alias.json", "sha256": A.DECISION_SHA})

    def test_legacy_policy_is_unchanged_by_new_guard(self):
        before = copy.deepcopy(self.prior)
        G.verify_operational_policy(self.root, self.prior, self.registry)
        self.assertEqual(before, self.prior)

    def test_legacy_governance_functions_byte_semantics_unchanged(self):
        original = (HUB / "10_scripts/research_development_governance.py").read_bytes()
        self.assertEqual(C.sha(original), A.BASELINE_GOVERNANCE_SHA)
        before = {node.name: ast.dump(node) for node in ast.parse(original).body if isinstance(node, ast.FunctionDef)}
        after = {node.name: ast.dump(node) for node in ast.parse(Path(G.__file__).read_bytes()).body if isinstance(node, ast.FunctionDef)}
        for name, code in before.items():
            if name != "parent_limits":
                self.assertEqual(code, after[name], name)
        native = json.loads((HUB / self.old["governance_decision"]["path"]).read_bytes())
        self.assertEqual(G.parent_limits(native), self.old["parent_limits"])

    def test_recovery_rechecks_program_terminal_state(self):
        with patch.object(S, "replace_checked", side_effect=RuntimeError("crash")):
            with self.assertRaises(RuntimeError):
                self.register()
        self.selection["status"] = "RUNNING"
        with self.assertRaisesRegex(ValueError, "program_not_terminal"):
            self.register()

    def test_source_pin_refuses_unknown_baseline(self):
        import build_candidate
        source = self.root / "10_scripts/research_development_governance.py"
        with self.assertRaisesRegex(ValueError, "source_pin_mismatch"):
            build_candidate.read(source, A.BASELINE_GOVERNANCE_SHA)

    def test_registration_receipt_tamper_is_not_readback(self):
        self.register()
        receipt = S.load(self.root / A.RECEIPT_PATH)
        receipt["reserved_worker_seconds"] = 0
        self.put(str(A.RECEIPT_PATH), receipt)
        with self.assertRaisesRegex(ValueError, "receipt_changed"):
            self.register()

    def test_material_authority_rebinding_fails(self):
        ref = self.bindings["material"]["specification_reference"]
        spec = S.load(self.root / ref["path"])
        spec["authority_reference"] = self.bindings["owner_source"]
        self.bindings["material"]["specification_reference"] = self.put(ref["path"], spec)
        with self.assertRaisesRegex(ValueError, "material_authority"):
            self.register()

    def test_revoked_initial_material_is_not_reenabled(self):
        self.register()
        policy = S.load(self.root / A.POLICY_PATH)
        registry = S.load(self.root / S.REGISTRY)
        registry["development_supply"]["initial_material"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "registration_revoked"):
            G.verify_operational_policy(self.root, policy, registry)

    def test_boolean_quantities_and_naive_time_are_rejected(self):
        native = copy.deepcopy(NATIVE)
        native["successor_allocation_proposal"]["quantities"]["max_children"] = True
        with self.assertRaisesRegex(ValueError, "fixed_child_caps"):
            A.operational_limits(native, NOW.isoformat())
        with self.assertRaisesRegex(ValueError, "timezone_required"):
            A.operational_limits(NATIVE, "2026-09-28T07:00:00")


if __name__ == "__main__":
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(OperationalAllocationTests))
    (HERE / "test-results.log").write_text(log.getvalue())
    report = {"tests": result.testsRun, "passed": result.wasSuccessful(),
              "failures": len(result.failures), "errors": len(result.errors),
              "production_operations": 0, "model_calls": 0, "external_messages": 0,
              "fixtures": "retained source bytes plus isolated synthetic historical transactions",
              "stubs": ["unavailable original intake payloads (raw decision/receiving hashes still checked)",
                        "captured terminal program_runtime", "captured desired Worker identity"],
              "not_proven": ["live Hub registration", "independent material acceptance", "research/economic execution"],
              "sources": {name: C.sha(Path(mod.__file__).read_bytes()) for name, mod in
                          (("governance", G), ("supply", S), ("compatibility", A), ("projection", P), ("contract", C))}}
    (HERE / "test-results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(log.getvalue()); print(json.dumps(report, indent=2))
    raise SystemExit(not result.wasSuccessful())
