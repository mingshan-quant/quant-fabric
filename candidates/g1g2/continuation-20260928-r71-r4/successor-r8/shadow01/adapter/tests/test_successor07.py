"""Offline transaction fixtures, not live qualification or acceptance.

The 07 transaction fixture re-pins a explicitly synthetic native settlement of
an actual legacy-fixture registration; it never fabricates the legacy schema.
Separate native tests verify unmodified Hermes 07 originals and production pins.
Only unavailable legacy intake, terminal controller/worker readbacks and Main's
independent qualification callback are stubbed. No validator/locks/CAS are stubbed
on the positive path. Fault tests explicitly inject failures.
"""
import copy
from datetime import timedelta
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import test_legacy as L
from test_legacy import A, C, G, M, P, S, D, HERE
import research_development_successor07 as R

sys.path.insert(0, str(D / "successor-r8/interface"))
import research_proposal_interface as I

RAW07 = (D / "successor06-settlement-governance/decision.json").read_bytes()
RECEIVING07 = (D / "successor06-settlement-governance/receiving.json").read_bytes()
NATIVE07 = json.loads(RAW07)
NOW = C.timestamp("2026-09-28T14:00:00+00:00")
Base = L.OperationalAllocationTests


class NativeDecisionTests(unittest.TestCase):
    def setUp(self):
        (HERE / "test-runs").mkdir(exist_ok=True)

    def test_real06_exhausted_before_expiry_with_zero_economic_runs(self):
        captured = D / "handoff-r7-20260928T1233Z/sources"
        with L.tempfile.TemporaryDirectory(dir=HERE / "test-runs") as temp:
            root = Path(temp).resolve()
            receiving_path = root / NATIVE07["receiving_artifact"]["path"]
            receiving_path.parent.mkdir(parents=True)
            receiving_path.write_bytes(RECEIVING07)
            names = ["policy.json", "requests/001/request.json", "requests/001/decision.json",
                     "requests/002/request.json", "requests/002/decision.json"]
            for name in names:
                rel = A.DIRECTORY / name
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((captured / rel).read_bytes())
            self.assertEqual(R.exhausted_reference(root, NATIVE07),
                {"path": str(A.POLICY_PATH), "sha256": R.PREDECESSOR_SHA})
            policy = S.load(root / A.POLICY_PATH)
            self.assertGreater(C.timestamp(policy["expires_at"]), NOW)
            self.assertEqual(C.decision(policy, S.rounds_at(root, policy), "BUDGET_COMPLETE", NOW)["status"],
                             "WAIT_BOUNDED_ALLOCATION_REVIEW")
            self.assertEqual(NATIVE07["settlement_consumed"]["actual_wire_consumption"]["economic_runs"], 0)
            self.assertEqual(sum(r["decision"]["status"] == "PROGRAM_PUBLISHED"
                                for r in S.rounds_at(root, policy)), 0)
            path = root / A.DIRECTORY / "requests/002/decision.json"
            altered = S.load(path)
            altered["reason"] = "changed_but_still_terminal"
            path.write_bytes(C.encoded(altered))
            with self.assertRaisesRegex(ValueError, "reference_hash"):
                R.exhausted_reference(root, NATIVE07)

    def test_retained_native_hashes_caps_and_no_rewrite(self):
        self.assertEqual(C.sha(RAW07), R.DECISION_SHA)
        self.assertEqual(C.sha(RECEIVING07), R.RECEIVING_SHA)
        with L.tempfile.TemporaryDirectory(dir=HERE / "test-runs") as temp:
            root = Path(temp)
            (root / "decision.json").write_bytes(RAW07)
            (root / "receiving.json").write_bytes(RECEIVING07)
            refs = [{"path": name, "sha256": C.sha(raw)} for name, raw in
                    (("decision.json", RAW07), ("receiving.json", RECEIVING07))]
            native = R.original_decision(root, *refs)
            self.assertEqual(native, NATIVE07)
            limits = R.operational_limits(native, NOW.isoformat())
            self.assertEqual([limits[k] for k in ("max_children", "max_proposals", "max_model_calls",
                "max_economic_runs", "max_total_worker_seconds", "concurrency")], [1, 2, 2, 1, 2400, 1])
            self.assertEqual(C.timestamp(limits["expires_at"]) - NOW, timedelta(hours=144))
            with self.assertRaisesRegex(ValueError, "standalone_registration"):
                G.parent_limits(native)
            self.assertEqual((root / "decision.json").read_bytes(), RAW07)
            for index in (0, 1):
                changed = copy.deepcopy(refs)
                changed[index]["sha256"] = "0" * 64
                with self.assertRaisesRegex(ValueError, "successor07_.*_pin"):
                    R.original_decision(root, *changed)

    def test_original06_pins_and_validator_functions_remain(self):
        import ast
        baseline = (D / "deployment-contract-r6/candidate/research_development_operational_allocation.py").read_bytes()
        self.assertEqual(C.sha(baseline), "57863d35ad40b7f6bc963460e284cf5b1a7ed6ebe6ea257ef4a4338035dcbcb3")
        old = {n.name: ast.dump(n) for n in ast.parse(baseline).body if isinstance(n, ast.FunctionDef)}
        new = {n.name: ast.dump(n) for n in ast.parse(Path(A.__file__).read_bytes()).body if isinstance(n, ast.FunctionDef)}
        for name in ("original_decision", "policy_view", "sources", "canonical_floor", "receipt_for"):
            self.assertEqual(new[name], old[name], name)
        self.assertEqual(A.DECISION_SHA, C.sha(L.DECISION_RAW))
        self.assertEqual(A.RECEIVING_SHA, C.sha(L.RECEIVING_RAW))
        self.assertEqual(A.MATERIAL_PINS["research_development_supply.py"],
            "2f3d49381175608017265cdea7eb302de0b1faf73abc097ba61bc9fc1b946043")


class Successor07Tests(unittest.TestCase):
    stub = Base.stub
    write = Base.write
    put = Base.put
    retained = Base.retained
    fixture_material = Base.fixture_material
    snapshot = Base.snapshot
    original_without_intake = Base.original_without_intake

    def setUp(self):
        Base.setUp(self)
        A.register_successor06(self.root, self.bindings, now=L.NOW)
        self.bindings06 = copy.deepcopy(self.bindings)
        self.prior06 = S.load(self.root / A.POLICY_PATH)
        for seq, reason in ((1, "execution_contract_schema_invalid"), (2, "dsl_unknown_field")):
            base = str(A.DIRECTORY / "requests" / str(seq).zfill(3))
            self.put(base + "/request.json", {"sequence": seq, "policy_sha256": C.digest(self.prior06),
                "task": {"task_id": A.POLICY_ID + "-idea-" + str(seq).zfill(2)}, "fixture_only": True})
            self.put(base + "/decision.json", {"status": "PROPOSAL_REJECTED", "reason": reason,
                "fixture_only": True, "economic_runs": 0})
        native = copy.deepcopy(NATIVE07)
        native["fixture_only"] = True
        pred = A.at_reference(self.root, A.POLICY_PATH)
        self.stub(R, "PREDECESSOR_SHA", pred["sha256"])
        native["settlement_consumed"].update(policy_sha256=pred["sha256"],
            registered_at_utc=self.prior06["not_before"], expires_at_utc=self.prior06["expires_at"])
        for key, ref in (("prior_decision", self.bindings06["decision"]),
                         ("prior_receiving", self.bindings06["receiving"])):
            native["continues"][key] = dict(ref, bytes=len(M.read_reference(self.root, ref)))
        receiving = copy.deepcopy(json.loads(RECEIVING07))
        receiving["fixture_only"] = True
        rows = []
        for path in sorted((self.root / A.DIRECTORY).rglob("*")):
            if path.is_file():
                rows.append(dict(A.reference(self.root, path), bytes=path.stat().st_size))
        receiving["sources_read_this_session"] = rows
        rec = self.put(native["receiving_artifact"]["path"], receiving)
        self.stub(R, "RECEIVING_SHA", rec["sha256"])
        dec = self.put("04_reports/fixture07/decision.json", native)
        self.stub(R, "DECISION_SHA", dec["sha256"])
        self.native = native
        self.bindings = dict(decision=dec, receiving=rec, predecessor_policy=pred,
            predecessor_envelope=self.bindings06["predecessor_envelope"],
            owner_source=self.bindings06["owner_source"], material=self.bindings06["material"])
        # Use Main's real R8 supply candidate in an isolated import context.
        spec = importlib.util.spec_from_file_location("research_development_supply",
            D / "successor-r8/interface/research_development_supply.py")
        self.supply = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.supply)
        guard = patch.dict(sys.modules, {"research_development_supply": self.supply})
        guard.start(); self.addCleanup(guard.stop)
        self.modules = {}
        for name in R.REQUIRED_SOURCES:
            mod = __import__(name[:-3])
            self.modules[name] = mod
            self.write("10_scripts/" + name, Path(mod.__file__).read_bytes())
        self.bindings["proposal_interface"] = self.put("04_reports/fixture07/interface.json",
            I.interface_descriptor(self.root))
        q = dict(schema_version=R.QUALIFICATION_SCHEMA, policy_id=R.POLICY_ID,
            decision=dec, receiving=rec, predecessor_policy=pred,
            proposal_interface=self.bindings["proposal_interface"], material=self.bindings["material"],
            source_pins={n: C.sha(Path(m.__file__).read_bytes()) for n, m in self.modules.items()},
            a1_qualification=self.put("04_reports/fixture07/a1.json", {"fixture_only": True, "kind": "A1"}),
            adapter_qualification=self.put("04_reports/fixture07/adapter.json", {"fixture_only": True, "kind": "adapter"}))
        self.bindings["qualification_reference"] = self.put("04_reports/fixture07/qualification.json", q)
        self.qualification_calls = []
        def fixture_qualification(root, reference, *, expected):
            self.qualification_calls.append(copy.deepcopy(expected))
            self.assertEqual(R.object_reference(root, reference), expected)
            return copy.deepcopy(expected)
        guard = patch.object(I, "verify_registration_qualification", fixture_qualification, create=True)
        guard.start(); self.addCleanup(guard.stop)
        self.before07 = self.snapshot()

    def register(self, now=NOW):
        return R.register_successor07(self.root, self.bindings, now=now)

    def crash_before_cas(self):
        with patch.object(self.supply, "replace_checked", side_effect=RuntimeError("fixture_crash")):
            with self.assertRaisesRegex(RuntimeError, "fixture_crash"):
                self.register()

    def test_success_before06_expiry_preserves_history_counters_registry(self):
        self.assertGreater(C.timestamp(self.prior06["expires_at"]), NOW)
        receipt = self.register()
        self.assertFalse(receipt["acceptance"])
        self.assertEqual(receipt["schema_version"], R.SCHEMA)
        self.assertEqual(receipt["reserved_worker_seconds"], 2400)
        self.assertEqual(C.timestamp(receipt["expires_at"]) - NOW, timedelta(hours=144))
        policy = S.load(self.root / R.POLICY_PATH)
        self.assertEqual(policy["canonical_floor"], 5005)
        self.assertEqual(policy["proposal_interface"], self.bindings["proposal_interface"])
        self.assertEqual(policy["operational_allocation"]["stop_rules"], self.native["stop_rules"])
        history = S.load(self.root / R.INTENT_PATH)["history"]["settled_predecessor"]
        self.assertEqual(history["actual_wire_consumption"]["economic_runs"], 0)
        self.assertEqual(history["reserved_counters_consumed_on_issue"]["remaining_usable_cap"], 0)
        self.assertTrue(self.qualification_calls)
        after = self.snapshot()
        for path, digest in self.before07.items():
            if path != str(A.REGISTRY):
                self.assertEqual(after[path], digest, path)
        self.assertFalse((self.root / R.DIRECTORY / "requests").exists())
        registry = S.load(self.root / A.REGISTRY)
        A.verify_operational_policy(self.root, self.prior06, registry, for_admission=False)
        R.verify_operational_policy(self.root, policy, registry, for_admission=False)
        self.assertEqual(registry["development_governance"], self.registry["development_governance"])
        class Clock:
            @staticmethod
            def now(tz):
                return NOW
        with patch.object(A, "datetime", Clock):
            selected, _ = self.supply.policy_from_registry(self.root, NOW)
        self.assertEqual(selected, policy)
        with self.assertRaisesRegex(ValueError, "reference_hash"):
            A.material_ready(self.root, self.bindings06, self.prior06)

    def test_two_terminal_required_and_no_actual_economic_requirement(self):
        self.assertEqual(R.exhausted_reference(self.root, self.native), self.bindings["predecessor_policy"])
        path = self.root / A.DIRECTORY / "requests/002/decision.json"
        path.unlink()
        with self.assertRaisesRegex(ValueError, "two_terminal"):
            self.register()
        self.assertFalse((self.root / R.INTENT_PATH).exists())

    def test_settled_bytes_tamper_even_if_still_terminal(self):
        path = str(A.DIRECTORY / "requests/001/decision.json")
        value = S.load(self.root / path)
        value["economic_runs"] = 1
        self.put(path, value)
        with self.assertRaisesRegex(ValueError, "reference_hash"):
            self.register()

    def test_no_qualification_or_missing_hook_cannot_write_dormant(self):
        with patch.object(I, "verify_registration_qualification", None):
            with self.assertRaisesRegex(ValueError, "hook_required"):
                self.register()
        del self.bindings["qualification_reference"]
        with self.assertRaises((KeyError, ValueError)):
            self.register()
        self.assertFalse((self.root / R.DIRECTORY).exists())

    def test_hash_custody_is_not_acceptance(self):
        with patch.object(I, "verify_registration_qualification", return_value=True):
            with self.assertRaisesRegex(ValueError, "main_qualification_binding"):
                self.register()
        self.assertFalse((self.root / R.INTENT_PATH).exists())

    def test_qualification_exact_ref_and_new_supply_pins(self):
        qref = self.bindings["qualification_reference"]
        q = R.object_reference(self.root, qref)
        q["source_pins"]["research_development_supply.py"] = A.MATERIAL_PINS["research_development_supply.py"]
        self.bindings["qualification_reference"] = self.put(qref["path"], q)
        with self.assertRaisesRegex(ValueError, "reference_hash"):
            self.register()
        self.assertFalse((self.root / R.INTENT_PATH).exists())

    def test_a1_spec_drift_cannot_be_rehashed_into_qualification(self):
        ref = self.bindings["proposal_interface"]
        value = R.object_reference(self.root, ref)
        value["rules"]["startup_candle_count"] = [1, 999]
        self.bindings["proposal_interface"] = self.put(ref["path"], value)
        with self.assertRaisesRegex(ValueError, "qualification_binding"):
            self.register()

    def test_a1_verifier_runs_and_loaded_source_drift_blocks(self):
        with patch.object(I, "verify_interface", side_effect=RuntimeError("a1_not_ready")):
            with self.assertRaisesRegex(RuntimeError, "a1_not_ready"):
                self.register()
        fake = type("OtherModule", (), {"__file__": A.__file__})()
        with patch.dict(sys.modules, {"research_development_supply": fake}):
            policy = dict(self.prior06, proposal_interface=self.bindings["proposal_interface"])
            with self.assertRaisesRegex(ValueError, "loaded_qualified_source_identity"):
                R.qualification(self.root, self.bindings, policy, live=True)

    def test_new_nonexpired_even_disabled_and_alias_blocks(self):
        value = copy.deepcopy(self.prior06)
        value.update(policy_id="economic-loop-c01-other", enabled=False)
        value.pop("operational_allocation")
        ref = self.put("11_packages/research_supply/other/policy.json", value)
        with self.assertRaisesRegex(ValueError, "other_nonexpired_allocation"):
            self.register()
        value["expires_at"] = L.NOW.isoformat()
        value["operational_allocation"] = {"decision": self.bindings["decision"]}
        self.put(ref["path"], value)
        with self.assertRaisesRegex(ValueError, "decision_already_consumed"):
            self.register()

    def test_parent_alias_and_other_live_parent_block(self):
        path = "04_reports/" + A.MISSION + "/fixture-alias/envelope.json"
        value = dict(self.old, governance_decision=self.bindings["decision"])
        self.put(path, value)
        with self.assertRaisesRegex(ValueError, "decision_already_consumed_by_parent"):
            self.register()
        value = dict(self.old, delegation_id="economic-loop-c01-future", expires_at=(NOW + timedelta(hours=1)).isoformat())
        self.put(path, value)
        with self.assertRaisesRegex(ValueError, "other_nonexpired_envelope"):
            self.register()

    def test_same_locks_and_generic_consumer_refusal(self):
        for name in (".research_development_supply.lock", ".research_program_admission.lock"):
            with self.supply.lock(self.root / "14_ledgers" / name):
                with self.assertRaises(BlockingIOError):
                    self.register()
        with self.assertRaisesRegex(ValueError, "unsupported_finite_consumer"):
            A.register_consumed_decision(self.root, self.bindings, consumer=object())
        self.assertFalse((self.root / R.INTENT_PATH).exists())

    def test_pre_cas_crash_keeps_intent_term_and_counters(self):
        self.crash_before_cas()
        intent = (self.root / R.INTENT_PATH).read_bytes()
        receipt = self.register(NOW + timedelta(minutes=5))
        self.assertEqual((self.root / R.INTENT_PATH).read_bytes(), intent)
        self.assertEqual(receipt["registered_at"], NOW.isoformat())

    def test_post_cas_crash_needs_receipt_and_does_not_re_cas(self):
        with patch.object(R, "finish_readback", side_effect=RuntimeError("crash_after_cas")):
            with self.assertRaises(RuntimeError):
                self.register()
        with self.assertRaises(ValueError):
            R.verify_operational_policy(self.root, S.load(self.root / R.POLICY_PATH), {}, for_admission=False)
        before = (self.root / A.REGISTRY).read_bytes()
        with patch.object(self.supply, "replace_checked", side_effect=AssertionError("must_not_CAS")):
            self.register(NOW + timedelta(hours=145))
        self.assertEqual((self.root / A.REGISTRY).read_bytes(), before)

    def test_expired_uncommitted_intent_does_not_re_date(self):
        self.crash_before_cas()
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "expired"):
            self.register(NOW + timedelta(hours=144))
        self.assertEqual(self.snapshot(), before)

    def test_replay_after_revocation_expiry_and_source_change_no_reenable(self):
        first = self.register()
        registry = S.load(self.root / A.REGISTRY)
        registry["development_supply"]["enabled"] = False
        self.put(str(A.REGISTRY), registry)
        self.write("10_scripts/research_development_supply.py", b"# later version\n")
        before = self.snapshot()
        result = self.register(NOW + timedelta(days=7))
        self.assertEqual(result, dict(first, replay=True, registry_mutated=False))
        self.assertEqual(self.snapshot(), before)
        policy = S.load(self.root / R.POLICY_PATH)
        A.verify_operational_policy(self.root, policy, registry, for_admission=False)
        with self.assertRaisesRegex(ValueError, "registration_revoked"):
            R.verify_operational_policy(self.root, policy, registry)

    def test_changed_inputs_and_foreign_registry_fail_closed(self):
        self.crash_before_cas()
        self.bindings["extra"] = "not authorization"
        with self.assertRaisesRegex(ValueError, "replay_changed_inputs"):
            self.register()
        self.bindings.pop("extra")
        registry = S.load(self.root / A.REGISTRY)
        registry["unrelated"] = {"foreign_change": True}
        self.put(str(A.REGISTRY), registry)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "cas_conflict"):
            self.register()
        self.assertEqual(self.snapshot(), before)

    def test_recovery_rechecks_history_floor_and_terminal_program(self):
        self.crash_before_cas()
        self.selection["status"] = "RUNNING"
        with self.assertRaisesRegex(ValueError, "program_not_terminal"):
            self.register()
        self.selection["status"] = "BUDGET_COMPLETE"
        db = L.sqlite3.connect(self.root / "14_ledgers/v8_canonical_core.sqlite3")
        db.execute("INSERT INTO outbox VALUES (5006)")
        db.commit(); db.close()
        with self.assertRaisesRegex(ValueError, "canonical_floor_changed"):
            self.register()

    def test_policy_stripping_caps_or_history_tamper_rejected(self):
        self.register()
        policy = S.load(self.root / R.POLICY_PATH)
        for key in ("proposal_interface", "operational_allocation"):
            changed = copy.deepcopy(policy)
            changed.pop(key)
            with self.assertRaisesRegex(ValueError, "registered_policy_identity"):
                A.verify_operational_policy(self.root, changed, {}, for_admission=False)
        plan = S.load(self.root / R.INTENT_PATH)
        for change in (lambda p: p["policy"]["budget"].update(max_proposals=3),
                       lambda p: p["history"]["policy_accounting"].clear(),
                       lambda p: p["predecessor_reserved"]["old_charges"].update(proposals=0)):
            value = copy.deepcopy(plan)
            change(value)
            with self.assertRaises(ValueError):
                R.validate_plan(self.root, value)

    def test_no_08_or_renamed_authority_and_no_boolean_caps(self):
        native = copy.deepcopy(self.native)
        native[R.ALLOCATION_KEY]["quantities"]["max_children"] = True
        with self.assertRaisesRegex(ValueError, "fixed_child_caps"):
            R.operational_limits(native, NOW.isoformat())
        changed = copy.deepcopy(self.bindings)
        changed["decision"] = self.put("04_reports/fixture07/alias.json", native)
        with self.assertRaisesRegex(ValueError, "successor07_decision_pin"):
            R.register_successor07(self.root, changed, now=NOW)


if __name__ == "__main__":
    log = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    (HERE / "successor07-results.log").write_text(log.getvalue())
    report = dict(tests=result.testsRun, passed=result.wasSuccessful(), failures=len(result.failures),
        errors=len(result.errors), production_operations=0, model_calls=0, acceptance=False,
        fixtures="synthetic native settlement of legacy fixture; separate real-original pin tests",
        stubs=["legacy unavailable intake", "terminal controller and worker", "Main independent qualification callback"],
        not_proven=["live registration", "independent qualification", "economic execution"],
        candidate_sha256={n: C.sha(Path(m.__file__).read_bytes()) for n, m in (("adapter", A), ("successor07", R))})
    (HERE / "successor07-results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(log.getvalue()); print(json.dumps(report, indent=2))
    raise SystemExit(not result.wasSuccessful())
