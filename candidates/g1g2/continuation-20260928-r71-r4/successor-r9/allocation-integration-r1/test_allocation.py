"""Offline candidate tests. All positive authority is explicitly mocked.

No signature, actual grant, service/API call or old07 qualification is produced.
Temporary files and SQLite fixtures live under this directory only.
"""
import ast
import copy
from contextlib import closing
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
R2 = HERE.parent / "versioned-integration-r2"
SNAPSHOT = HERE.parent / "hub-versioned-source/snapshot"
sys.path[:0] = [str(HERE / "10_scripts"), str(R2 / "10_scripts"), str(SNAPSHOT / "10_scripts")]


def guard(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system"}:
        raise RuntimeError("offline_test_no_network_or_process")
    if event == "open":
        path, mode, flags = args
        writing = (mode and any(c in mode for c in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024)
        if writing and not isinstance(path, int):
            if not Path(path).resolve().is_relative_to(HERE):
                raise RuntimeError("write_outside_candidate")
    if event == "sqlite3.connect":
        path = str(args[0])
        if path.startswith("file:"):
            path = unquote(urlsplit(path).path)
        if not Path(path).resolve().is_relative_to(HERE):
            raise RuntimeError("database_outside_candidate")


sys.addaudithook(guard)
import research_development_finite_allocation as F
import research_development_operational_allocation as A
import research_development_supply as S
import research_development_supply_contract as C
import research_development_material_reopen as M
import research_development_publication as P
import research_proposal_interface as I
import research_supply_versions as V
import research_program_controller as controller


class AllocationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-not-authority-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        now = datetime.now(timezone.utc)
        self.start = (now - timedelta(minutes=1)).isoformat()
        self.end = (now + timedelta(minutes=20)).isoformat()
        owner = self.put("evidence/owner.json", {"synthetic": "NOT_AUTHORITY"})
        material = self.put("evidence/material.json", {"synthetic": "NO_MARKET_DATA", "model_observations": []})
        profile = {"policy": {"max_requests": 1, "max_tokens": 123,
                    "retries": 0, "timeout_seconds": 60, "tools": []}}
        self.policy = dict(schema_version=C.SCHEMA, enabled=True,
            policy_id=F.PREFIX + "SYNTHETIC-ONLY", owner_contract=F.MISSION, batch_id=F.BATCH,
            sample_class=C.SAMPLE, research_only=True, no_real_funds=True,
            no_automatic_promotion=True, no_automatic_economic_retry=True,
            mission_source=owner, sop_source=owner, template=material, review_consumer="Hermes",
            not_before=self.start, expires_at=self.end, canonical_floor=11,
            budget=dict(max_proposals=1, max_economic_executions=0, max_model_seconds=60,
                        max_task_seconds=60, max_concurrent_executions=1),
            resource_bound={"maximum_reserved_worker_seconds": 60}, research_profile=profile,
            proposal_interface=material, material_contract=material, consumer_version=material,
            finite_allocation=dict(schema_version=F.SCHEMA,
                decision_id="SYNTHETIC-decision", resource_id="SYNTHETIC-resource"))
        self.resource = dict(schema_version=F.RESOURCE_SCHEMA, role=F.ROLE,
            mission=F.MISSION, batch=F.BATCH, resource_id="SYNTHETIC-resource",
            decision_id="SYNTHETIC-decision", policy_id=self.policy["policy_id"],
            owner_source=owner, not_before=self.start, expires_at=self.end,
            limits={**self.policy["budget"], "max_model_calls": 1,
                    "max_output_tokens_per_call": 123, "maximum_reserved_worker_seconds": 60},
            source_references=[owner], exclusive=True, no_refund=True, no_refill=True,
            no_carryover=True, basis="NEW_EXCLUSIVE_RESERVATION_NOT_PREDECESSOR_BALANCE")
        program_ref = self.put("evidence/program.json", {"synthetic": "QUIESCENT_STUB"})
        self.registry = dict(programs=[dict(enabled=True, **program_ref)],
            development_supply=dict(enabled=True, path=V.POLICY_PATH, sha256=V.POLICY_SHA),
            development_governance={"enabled": False, "preserved": "OLD_PARENT_NOT_A_LIVE_CAP"})
        self.put(str(F.REGISTRY), self.registry)
        self.before = (self.root / F.REGISTRY).read_bytes()
        self.native = dict(schema_version=F.DECISION_SCHEMA, role=F.ROLE,
            mission=F.MISSION, batch=F.BATCH, decision_id="SYNTHETIC-decision",
            at_utc=self.start, verdict="ALLOCATE_EXCLUSIVE_FINITE_RESEARCH",
            policy=self.policy, predecessor_policy={"path": V.POLICY_PATH, "sha256": V.POLICY_SHA},
            resource_evidence=None, registry_before_sha256=C.sha(self.before),
            material={"synthetic": "MATERIAL_STUB"}, no_refund=True, no_refill=True, no_carryover=True)
        self.refresh()
        self.root.joinpath("14_ledgers").mkdir()
        db = sqlite3.connect(self.root / "14_ledgers/v8_canonical_core.sqlite3")
        db.execute("CREATE TABLE outbox(commit_seq INTEGER, ordinal INTEGER, ledger_path TEXT, payload_json TEXT)")
        db.execute("INSERT INTO outbox VALUES(11,0,'unrelated','{}')")
        db.commit()
        db.close()
        self.old_file = self.root / "evidence/old-spent.txt"
        self.old_file.write_bytes(b"OLD07: two spent proposal tickets; no refund")
        self.original_old = self.old_file.read_bytes()
        self.stubs = []
        self.stub(F, "qualification", return_value={})
        self.stub(F, "old07", return_value=self.native["predecessor_policy"])
        self.stub(F, "material", side_effect=self.material)
        self.stub(controller, "program_runtime", return_value=({"status": "PROGRAM_COMPLETE"}, {}))
        self.stub(M, "initial_material", return_value={"projection": {},
            "context": {"descriptor_reference": {"sha256": "a" * 64}}})
        self.addCleanup(self.check_old)

    def check_old(self):
        self.assertEqual(self.old_file.read_bytes(), self.original_old)

    def stub(self, obj, name, **kwargs):
        p = patch.object(obj, name, **kwargs)
        mock = p.start()
        self.addCleanup(p.stop)
        self.stubs.append((name, p, mock))
        return mock

    def put(self, rel, obj):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(C.encoded(obj))
        return {"path": rel, "sha256": C.sha(path.read_bytes())}

    def refresh(self, prefix="evidence"):
        self.native["resource_evidence"] = self.put(prefix + "/resource.json", self.resource)
        decision = self.put(prefix + "/decision-UNSIGNED.json", self.native)
        receiving = self.put(prefix + "/receiving.json", dict(
            schema_version="hermes_versioned_finite_receiving_v1", mission=F.MISSION,
            batch=F.BATCH, decision=decision, status="RECEIVED_NOT_ACCEPTANCE"))
        self.bindings = dict(decision=decision, receiving=receiving,
            qualification=self.put(prefix + "/qualification-STUB.json", {"NOT_SIGNED": True}))

    def successor(self, tag="NEXT"):
        self.before = (self.root / F.REGISTRY).read_bytes()
        pointer = json.loads(self.before)["development_supply"]
        self.policy = copy.deepcopy(self.policy)
        self.policy["policy_id"] = F.PREFIX + "SYNTHETIC-" + tag
        self.policy["finite_allocation"].update(decision_id="SYNTHETIC-decision-" + tag,
                                                resource_id="SYNTHETIC-resource-" + tag)
        self.resource = copy.deepcopy(self.resource)
        self.resource.update(policy_id=self.policy["policy_id"],
            **{k: self.policy["finite_allocation"][k] for k in ("decision_id", "resource_id")})
        self.native = copy.deepcopy(self.native)
        self.native.update(policy=self.policy, decision_id=self.resource["decision_id"],
            predecessor_policy={k: pointer[k] for k in ("path", "sha256")},
            registry_before_sha256=C.sha(self.before))
        self.refresh("evidence-" + tag)

    def settled_request(self):
        """Real request validator; template builder and authenticated result are doubles."""
        base = F.directory(self.policy) / "requests/001"
        reference = {"synthetic": "AUTHENTICATED_RESULT_STUB"}
        def task(policy, seq):
            return dict(task_id=policy["policy_id"] + "-idea-" + str(seq).zfill(2),
                params=dict(supply_policy_sha256=C.digest(policy), supply_sequence=seq))
        self.put(str(base / "request.json"), dict(policy_sha256=C.digest(self.policy), sequence=1,
            task=task(self.policy, 1), context={}, context_sha256=C.digest({}), created_at=self.start))
        self.put(str(base / "decision.json"), dict(status="PROPOSAL_VALIDATED_NO_EXECUTION",
                                                  source_reference=reference))
        self.stub(S, "_proposal_interface", return_value=SimpleNamespace(
            build_request=lambda root, policy, seq, context, observations: task(policy, seq)))
        self.stub(S, "received_proposal", return_value={"status": "RECEIVED", "reference": reference})
        return self.root / base

    def material(self, root, native):
        policy = native["policy"]
        return dict(schema_version="research_supply_initial_material_v1",
            policy_reference=F.reference(F.directory(policy) / "policy.json", policy),
            policy_sha256=C.digest(policy), authority_reference=policy["mission_source"],
            expires_at=policy["expires_at"], material_role="REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION")

    def register(self):
        return F.register(self.root, self.bindings)

    def intent_path(self):
        return self.root / F.directory(self.policy) / "registration-intent.json"

    def receipt_path(self):
        return self.root / F.directory(self.policy) / "publication.json"

    def test_register_replay_preserves_spent_and_registry(self):
        first = self.register()
        after = (self.root / F.REGISTRY).read_bytes()
        self.assertFalse(first["acceptance"])
        self.assertEqual(first["budget"], self.policy["budget"])
        second = self.register()
        self.assertTrue(second["replay"])
        self.assertFalse(second["registry_mutated"])
        self.assertEqual((self.root / F.REGISTRY).read_bytes(), after)

    def test_finite_successors_chain_and_old_replay_do_not_reset_spent(self):
        self.register()
        old_bindings = copy.deepcopy(self.bindings)
        old_claims = {p: F.physical(self.root, p).read_bytes() for p in F.claims(self.native, self.resource)}
        old_folder = self.settled_request()
        old_rows = {p: p.read_bytes() for p in old_folder.iterdir()}
        for tag in ("SECOND", "THIRD"):
            self.successor(tag)
            self.register()
            self.settled_request()
        current = (self.root / F.REGISTRY).read_bytes()
        replay = F.register(self.root, old_bindings)
        self.assertTrue(replay["replay"])
        self.assertEqual((self.root / F.REGISTRY).read_bytes(), current)
        self.assertEqual({p: p.read_bytes() for p in old_rows}, old_rows)
        self.assertEqual({p: F.physical(self.root, p).read_bytes() for p in old_claims}, old_claims)

    def test_finite_predecessor_must_be_exhausted_or_expired(self):
        self.register()
        self.successor()
        with self.assertRaisesRegex(ValueError, "predecessor_not_exhausted_or_expired"):
            self.register()
        self.assertFalse(self.intent_path().exists())

    def test_expired_settled_finite_predecessor_is_not_a_live_funding_parent(self):
        self.register()
        self.successor()
        after_expiry = datetime.now(timezone.utc) + timedelta(minutes=30)
        self.policy.update(not_before=after_expiry.isoformat(),
            expires_at=(after_expiry + timedelta(minutes=10)).isoformat())
        self.resource.update(not_before=self.policy["not_before"], expires_at=self.policy["expires_at"])
        self.refresh("evidence-expired-successor")
        with patch.object(F, "datetime", SimpleNamespace(now=lambda tz: after_expiry)):
            self.register()
        self.assertEqual(json.loads(self.receipt_path().read_bytes())["budget"], self.policy["budget"])

    def test_real_resolved_request_validator_remains_closed_for_admission_and_default(self):
        self.register()
        folder = self.settled_request()
        task = json.loads((folder / "request.json").read_bytes())["task"]
        with self.assertRaisesRegex(ValueError, "supply_request_already_resolved"):
            S.validate_request(task, self.root, for_admission=False)
        S.validate_request(task, self.root, for_admission=False, allow_resolved=True)
        with self.assertRaisesRegex(ValueError, "supply_resolved_custody_only"):
            S.validate_request(task, self.root, allow_resolved=True)
        task["params"]["supply_sequence"] = 2
        with self.assertRaisesRegex(ValueError, "supply_admission_sequence"):
            S.validate_request(task, self.root, for_admission=False, allow_resolved=True)

    def test_finite_predecessor_pending_and_unverified_results_block_successor(self):
        self.register()
        folder = self.settled_request()
        decision = (folder / "decision.json").read_bytes()
        (folder / "decision.json").unlink()
        self.successor()
        with self.assertRaisesRegex(ValueError, "predecessor_unsettled_request"):
            self.register()
        (folder / "decision.json").write_bytes(decision)
        with patch.object(S, "received_proposal", return_value={"status": "IN_FLIGHT"}):
            with self.assertRaisesRegex(ValueError, "predecessor_unsettled_custody"):
                self.register()
        with patch.object(S, "validate_request", side_effect=ValueError("AUTHENTICATED_REQUEST_REJECTED")):
            with self.assertRaisesRegex(ValueError, "AUTHENTICATED_REQUEST_REJECTED"):
                self.register()

    def test_finite_predecessor_unfinished_publication_is_not_settled(self):
        self.register()
        folder = self.settled_request()
        self.put(str(folder.relative_to(self.root) / "publication-intent.json"), {"partial": True})
        self.successor()
        with self.assertRaisesRegex(ValueError, "predecessor_unsettled_publication"):
            self.register()

    def test_finite_predecessor_missing_receipt_or_spent_claim_is_not_authority(self):
        self.register()
        self.settled_request()
        receipt = self.receipt_path()
        value = receipt.read_bytes()
        receipt.unlink()
        claims = F.claims(self.native, self.resource)
        self.successor()
        with self.assertRaises(V.VersionDrift):
            self.register()
        receipt.write_bytes(value)
        F.physical(self.root, claims[0]).unlink()
        with self.assertRaisesRegex(ValueError, "spent_claim_identity"):
            self.register()

    def test_finite_successor_cannot_reuse_decision_or_resource_or_stale_predecessor(self):
        self.register()
        self.settled_request()
        old = copy.deepcopy(self.policy["finite_allocation"])
        self.successor()
        for key in ("decision_id", "resource_id"):
            fresh = self.policy["finite_allocation"][key]
            self.policy["finite_allocation"][key] = self.resource[key] = old[key]
            self.native["decision_id"] = self.resource["decision_id"]
            self.refresh("evidence-NEXT")
            with self.assertRaisesRegex(ValueError, "decision_or_resource_spent"):
                self.register()
            self.policy["finite_allocation"][key] = self.resource[key] = fresh
        self.native["decision_id"] = self.resource["decision_id"]
        self.native["predecessor_policy"] = dict(path=V.POLICY_PATH, sha256=V.POLICY_SHA)
        self.refresh("evidence-NEXT")
        with self.assertRaisesRegex(ValueError, "current_predecessor"):
            self.register()

    def test_finite_successor_precommit_restart_rechecks_settlement(self):
        self.register()
        folder = self.settled_request()
        self.successor()
        with patch.object(S, "replace_checked", side_effect=OSError("BEFORE_CAS")):
            with self.assertRaisesRegex(OSError, "BEFORE_CAS"):
                self.register()
        original = (folder / "decision.json").read_bytes()
        (folder / "decision.json").unlink()
        with self.assertRaisesRegex(ValueError, "predecessor_unsettled_request"):
            self.register()
        (folder / "decision.json").write_bytes(original)
        self.register()

    def test_signed_registry_preimage_mismatch(self):
        self.put(str(F.REGISTRY), {**self.registry, "foreign": True})
        with self.assertRaisesRegex(ValueError, "signed_registry_preimage"):
            self.register()
        self.assertFalse(self.intent_path().exists())

    def test_no_current_parent_is_required_or_revived(self):
        self.register()
        after = json.loads((self.root / F.REGISTRY).read_bytes())
        self.assertEqual(after["development_governance"], self.registry["development_governance"])

    def test_nonfixed_caps_are_exactly_consumed_not_inherited(self):
        self.policy["budget"].update(max_proposals=3, max_economic_executions=2,
                                     max_model_seconds=120, max_task_seconds=90)
        self.policy["resource_bound"]["maximum_reserved_worker_seconds"] = 540
        self.resource["limits"].update(**self.policy["budget"], max_model_calls=3,
                                       maximum_reserved_worker_seconds=540)
        self.refresh()
        receipt = self.register()
        self.assertEqual(receipt["budget"], self.policy["budget"])
        self.assertEqual(receipt["resource_bound"]["maximum_reserved_worker_seconds"], 540)
        self.assertEqual(receipt["expires_at"], self.end)

    def test_wrong_predecessor_rejected(self):
        self.native["predecessor_policy"]["sha256"] = "0" * 64
        self.refresh()
        with self.assertRaisesRegex(ValueError, "reference_file"):
            self.register()

    def test_wrong_mission_or_role_rejected(self):
        for key in ("mission", "role", "batch"):
            with self.subTest(key=key):
                old = self.native[key]
                self.native[key] = "IMPERSONATION"
                self.refresh()
                with self.assertRaisesRegex(ValueError, "decision_authority_scope"):
                    self.register()
                self.native[key] = old

    def test_limits_bool_float_negative_missing_arithmetic(self):
        for key, value in (("max_model_calls", True), ("max_proposals", 1.0),
                           ("max_economic_executions", -1),
                           ("maximum_reserved_worker_seconds", 61)):
            with self.subTest(key=key, value=value):
                old = self.resource["limits"][key]
                self.resource["limits"][key] = value
                self.refresh()
                with self.assertRaises(ValueError):
                    self.register()
                self.resource["limits"][key] = old
        del self.resource["limits"]["max_output_tokens_per_call"]
        self.refresh()
        with self.assertRaisesRegex(ValueError, "numeric_resource_limits"):
            self.register()

    def test_resource_not_exclusive_or_expired(self):
        self.resource["exclusive"] = False
        self.refresh()
        with self.assertRaisesRegex(ValueError, "resource_authority"):
            self.register()
        self.resource["exclusive"] = True
        self.resource["expires_at"] = self.start
        self.refresh()
        with self.assertRaisesRegex(ValueError, "resource_window"):
            self.register()

    def test_missing_resource_source_fails(self):
        self.resource["source_references"][0]["sha256"] = "0" * 64
        self.refresh()
        with self.assertRaisesRegex(ValueError, "reference_hash"):
            self.register()

    def test_no_implicit_version_fallback(self):
        for key in ("proposal_interface", "material_contract", "consumer_version"):
            with self.subTest(key=key):
                value = self.policy.pop(key)
                self.refresh()
                with self.assertRaisesRegex(ValueError, "version_bindings"):
                    self.register()
                self.policy[key] = value

    def test_no_implicit_time_extension(self):
        self.policy["expires_at"] = self.start
        self.refresh()
        with self.assertRaises(ValueError):
            self.register()

    def test_transport_no_hidden_retry(self):
        self.policy["research_profile"]["policy"]["retries"] = 1
        self.refresh()
        with self.assertRaisesRegex(ValueError, "bounded_transport"):
            self.register()

    def test_canonical_floor_drift(self):
        self.policy["canonical_floor"] += 1
        self.refresh()
        with self.assertRaisesRegex(ValueError, "canonical_floor_rollback"):
            self.register()

    def test_unrelated_advance_keeps_signed_floor_and_exact_own_history(self):
        task_id = self.policy["policy_id"] + "-idea-01"
        path = self.root / "14_ledgers/v8_canonical_core.sqlite3"
        with closing(sqlite3.connect(path)) as db, db:
            for seq, payload in ((9, {"task_id": task_id, "status": "claimed"}),
                                 (12, {"task_id": task_id, "status": "completed"}),
                                 (13, {"task_id": "foreign", "note": task_id}),
                                 (14, {"task_id": task_id + "-alias"}),
                                 (99, {"task_id": "independent-signature-consumption"})):
                db.execute("INSERT INTO outbox VALUES(?,0,?,?)",
                    (seq, str(self.root / "14_ledgers/tasks.jsonl"), json.dumps(payload)))
            db.execute("INSERT INTO outbox VALUES(100,0,?,?)",
                (str(self.root / "14_ledgers/evidence_index.jsonl"),
                 json.dumps({"task_id": task_id, "evidence_type": "TEST_CUSTODY_ONLY"})))
        receipt = self.register()
        self.assertEqual(self.policy["canonical_floor"], 11)
        plan = json.loads(self.intent_path().read_bytes())
        self.assertEqual(plan["policy"]["canonical_floor"], 11)
        history = S.canonical_request(self.root, task_id, 11)
        self.assertEqual([r["_v8_commit_seq"] for r in history["tasks"]], [9, 12])
        self.assertEqual(history["evidence_index"][0]["_v8_commit_seq"], 100)
        self.assertEqual(history, S.canonical_request(self.root, task_id, 1000))
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("INSERT INTO outbox VALUES(101,0,'foreign','{}')")
        self.assertTrue(self.register()["replay"])
        F.verify_policy(self.root, self.policy, json.loads((self.root / F.REGISTRY).read_bytes()))
        self.assertEqual(self.register()["policy"], receipt["policy"])

    def test_admission_rejects_waterline_rollback_without_rewriting_policy(self):
        self.register()
        with closing(sqlite3.connect(self.root / "14_ledgers/v8_canonical_core.sqlite3")) as db, db:
            db.execute("UPDATE outbox SET commit_seq=10")
        with self.assertRaisesRegex(ValueError, "canonical_floor_rollback"):
            F.verify_policy(self.root, self.policy, json.loads((self.root / F.REGISTRY).read_bytes()))
        self.assertEqual(json.loads(self.intent_path().read_bytes())["policy"]["canonical_floor"], 11)

    def test_nonquiescent_rejected(self):
        with patch.object(controller, "program_runtime", return_value=({"status": "RUNNING"}, {})):
            with self.assertRaisesRegex(ValueError, "program_not_quiescent"):
                self.register()

    def test_restart_before_cas_and_after_cas(self):
        with patch.object(S, "replace_checked", side_effect=RuntimeError("CRASH_BEFORE_CAS")):
            with self.assertRaisesRegex(RuntimeError, "CRASH_BEFORE_CAS"):
                self.register()
        self.assertTrue(self.intent_path().exists())
        self.assertEqual((self.root / F.REGISTRY).read_bytes(), self.before)
        real = S.frozen
        def fail_receipt(path, raw):
            if path == self.receipt_path():
                raise OSError("CRASH_AFTER_CAS")
            return real(path, raw)
        with patch.object(S, "frozen", side_effect=fail_receipt):
            with self.assertRaisesRegex(OSError, "CRASH_AFTER_CAS"):
                self.register()
        committed = (self.root / F.REGISTRY).read_bytes()
        self.assertNotEqual(committed, self.before)
        self.assertFalse(self.receipt_path().exists())
        self.register()
        self.assertEqual((self.root / F.REGISTRY).read_bytes(), committed)

    def future_clock(self):
        class Clock:
            @staticmethod
            def now(tz):
                return datetime.now(tz) + timedelta(days=2)
        return patch.object(F, "datetime", Clock)

    def test_expired_precommit_cannot_activate(self):
        with patch.object(S, "replace_checked", side_effect=OSError("CRASH")):
            with self.assertRaises(OSError):
                self.register()
        with self.future_clock():
            with self.assertRaisesRegex(ValueError, "outside_window"):
                self.register()
        self.assertEqual((self.root / F.REGISTRY).read_bytes(), self.before)

    def test_expired_postcommit_only_finishes_receipt(self):
        real = S.frozen
        def crash(path, raw):
            if path == self.receipt_path():
                raise OSError("CRASH")
            return real(path, raw)
        with patch.object(S, "frozen", side_effect=crash):
            with self.assertRaises(OSError):
                self.register()
        after = (self.root / F.REGISTRY).read_bytes()
        with self.future_clock():
            result = self.register()
        self.assertEqual(result["expires_at"], self.end)
        self.assertEqual((self.root / F.REGISTRY).read_bytes(), after)

    def test_replay_does_not_reenable_revoked_pointer(self):
        self.register()
        self.put(str(F.REGISTRY), {**self.registry, "development_supply": {"enabled": False}})
        after = (self.root / F.REGISTRY).read_bytes()
        with self.future_clock():
            self.assertTrue(self.register()["replay"])
        self.assertEqual((self.root / F.REGISTRY).read_bytes(), after)
        with self.assertRaisesRegex(ValueError, "registration_revoked"):
            F.verify_policy(self.root, self.policy, json.loads(after))

    def test_restart_foreign_registry_not_overwritten(self):
        with patch.object(S, "replace_checked", side_effect=OSError("CRASH")):
            with self.assertRaises(OSError):
                self.register()
        self.put(str(F.REGISTRY), {**self.registry, "foreign": 1})
        with self.assertRaisesRegex(ValueError, "cas_conflict"):
            self.register()

    def test_replay_receipt_and_intent_tamper(self):
        self.register()
        self.receipt_path().write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "receipt_changed"):
            self.register()

    def test_spent_claim_missing(self):
        self.register()
        F.physical(self.root, F.claims(self.native, self.resource)[0]).unlink()
        with self.assertRaisesRegex(ValueError, "spent_claim_identity"):
            self.register()

    def test_decision_and_resource_alias_replay(self):
        self.register()
        # Even with a restored pointer, a changed policy ID cannot reuse either
        # consumed identity. The fixture signer remains an explicit mock.
        self.put(str(F.REGISTRY), self.registry)
        self.policy["policy_id"] = F.PREFIX + "SYNTHETIC-ALIAS"
        self.resource["policy_id"] = self.policy["policy_id"]
        self.refresh()
        with self.assertRaisesRegex(ValueError, "decision_or_resource_spent"):
            self.register()
        self.native["decision_id"] = self.resource["decision_id"] = "SYNTHETIC-new-decision"
        self.policy["finite_allocation"]["decision_id"] = "SYNTHETIC-new-decision"
        self.refresh()
        with self.assertRaisesRegex(ValueError, "decision_or_resource_spent"):
            self.register()

    def test_real_operational_entry_and_spent_rounds(self):
        self.register()
        registry = json.loads((self.root / F.REGISTRY).read_bytes())
        self.assertEqual(A.verify_operational_policy(self.root, self.policy, registry), self.policy)
        base = F.directory(self.policy) / "requests"
        request = dict(policy_sha256=C.digest(self.policy), sequence=1)
        self.put(str(base / "001/request.json"), request)
        self.put(str(base / "001/decision.json"), {"status": "PROPOSAL_REJECTED"})
        A.verify_operational_policy(self.root, self.policy, registry)
        choose = C.decision(self.policy, S.rounds_at(self.root, self.policy),
                            "PROGRAM_COMPLETE", datetime.now(timezone.utc))
        self.assertEqual(choose["status"], "WAIT_BOUNDED_ALLOCATION_REVIEW")
        self.put(str(base / "002/request.json"), {**request, "sequence": 2})
        with self.assertRaisesRegex(ValueError, "spent_proposal_identity"):
            A.verify_operational_policy(self.root, self.policy, registry)

    def test_expired_admission_but_historical_verification(self):
        self.register()
        registry = json.loads((self.root / F.REGISTRY).read_bytes())
        with self.future_clock():
            with self.assertRaisesRegex(ValueError, "outside_window"):
                A.verify_operational_policy(self.root, self.policy, registry)
            A.verify_operational_policy(self.root, self.policy, registry, for_admission=False)

    def test_key_stripping_cannot_bypass_real_entry(self):
        stripped = copy.deepcopy(self.policy)
        for key in ("finite_allocation", "material_contract", "consumer_version"):
            stripped.pop(key)
        with self.assertRaises(Exception):
            A.verify_operational_policy(self.root, stripped, self.registry)
        stripped["policy_id"] = "unrecognized"
        stripped["consumer_version"] = None
        with self.assertRaisesRegex(ValueError, "new_policy_identity"):
            A.verify_operational_policy(self.root, stripped, self.registry)

    def test_symlink_target_rejected(self):
        folder = self.root / F.directory(self.policy)
        folder.parent.mkdir(parents=True)
        folder.symlink_to(self.root / "evidence", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "physical_path"):
            self.register()

    def test_unsigned_qualification_is_not_authority(self):
        # Exercise the original signature/Registry consumer with no replacement.
        for name, stub, _ in self.stubs:
            if name == "qualification":
                stub.stop()
        with self.assertRaisesRegex(ValueError, "qualification_sources"):
            self.register()
        q = dict(schema_version=F.QUALIFICATION_SCHEMA, policy_id=self.policy["policy_id"],
            decision=self.bindings["decision"], receiving=self.bindings["receiving"],
            predecessor_policy=self.native["predecessor_policy"], material=self.native["material"],
            proposal_interface=self.policy["proposal_interface"],
            source_pins={name: "a" * 64 for name in F.REQUIRED_SOURCES},
            a1_qualification=self.put("evidence/a1.json", {"status": "QUALIFIED",
                "economic_execution": False, "source_pins": {name: "a" * 64 for name in F.REQUIRED_SOURCES}}),
            adapter_qualification=self.put("evidence/unsigned-acceptance.json", {"NOT_SIGNED": True}))
        self.bindings["qualification"] = self.put("evidence/q.json", q)
        with self.assertRaisesRegex(ValueError, "acceptance_receipt_schema"):
            self.register()
        self.assertFalse(self.intent_path().exists())

    def test_duplicate_json_key_rejected(self):
        ref = self.bindings["decision"]
        raw = b'{"schema_version":"x","schema_version":"y"}'
        (self.root / ref["path"]).write_bytes(raw)
        ref["sha256"] = C.sha(raw)
        with self.assertRaisesRegex(ValueError, "duplicate_json_key"):
            self.register()

    def test_intent_mutation_and_changed_bindings_rejected(self):
        self.register()
        original = self.bindings["receiving"]
        self.bindings["receiving"] = self.put("evidence/alias-receiving.json",
            json.loads((self.root / original["path"]).read_bytes()))
        with self.assertRaisesRegex(ValueError, "replay_changed_inputs"):
            self.register()
        self.bindings["receiving"] = original
        plan = json.loads(self.intent_path().read_bytes())
        plan["registry_after"] = plan["registry_before"]
        self.intent_path().write_bytes(C.encoded(plan))
        with self.assertRaisesRegex(ValueError, "intent_identity"):
            self.register()

    def test_economic_publication_artifact_with_zero_cap_rejected(self):
        self.register()
        base = F.directory(self.policy) / "requests/001"
        self.put(str(base / "request.json"), dict(policy_sha256=C.digest(self.policy), sequence=1))
        self.put(str(base / "publication-intent.json"), {"unauthorized": True})
        with self.assertRaisesRegex(ValueError, "zero_economic_publication_conflict"):
            F.verify_policy(self.root, self.policy, json.loads((self.root / F.REGISTRY).read_bytes()))

    def test_partial_claim_crash_recovers_without_new_identity(self):
        real = S.frozen
        target = F.physical(self.root, F.claims(self.native, self.resource)[1])
        def crash(path, raw):
            if path == target:
                raise OSError("PARTIAL_CLAIM")
            return real(path, raw)
        with patch.object(S, "frozen", side_effect=crash):
            with self.assertRaisesRegex(OSError, "PARTIAL_CLAIM"):
                self.register()
        original_intent = self.intent_path().read_bytes()
        self.register()
        self.assertEqual(self.intent_path().read_bytes(), original_intent)

    def test_foreign_spent_claim_is_never_overwritten(self):
        target = F.claims(self.native, self.resource)[0]
        self.put(str(target), {"previous": "CONSUMED"})
        with self.assertRaisesRegex(ValueError, "decision_or_resource_spent"):
            self.register()
        self.assertEqual(json.loads((self.root / target).read_bytes()), {"previous": "CONSUMED"})

    def test_real_observer_proposal_only_consumes_two_tickets_without_publish(self):
        self.policy["budget"]["max_proposals"] = 2
        self.policy["resource_bound"]["maximum_reserved_worker_seconds"] = 120
        self.resource["limits"].update(max_proposals=2, max_model_calls=2,
                                       maximum_reserved_worker_seconds=120)
        self.refresh()
        self.register()
        self.stub(V, "require_live_policy")
        self.stub(S, "completion_requirement")
        self.stub(S, "compact_context", return_value={"parent_lineage": "SYNTHETIC-PARENT"})
        self.stub(S, "observed_execution_keys", return_value=set())
        self.stub(S, "canonical_request", return_value={})
        self.stub(S, "received_proposal", return_value={
            "status": "RECEIVED", "reference": {"synthetic": "AUTHENTICATED_RESULT_STUB"},
            "model": {"freqtrade_followup": {}}})
        interface = SimpleNamespace(
            build_request=lambda root, policy, sequence, context, observations:
                {"task_id": policy["policy_id"] + "-idea-" + str(sequence)},
            validate_received=lambda *args: None)
        self.stub(S, "_proposal_interface", return_value=interface)
        self.stub(S, "normalize_proposal", return_value={"abstain": False,
            "execution_contract": {}, "execution_key": "SYNTHETIC", "hypothesis": "SYNTHETIC"})
        import fresh_behavior_identity
        self.stub(fresh_behavior_identity, "behavior_dsl", return_value={})
        self.stub(S, "publish_state")
        publisher = self.stub(P, "publish_program", side_effect=AssertionError("NO_ECONOMIC_AUTHORITY"))
        for _ in range(3):
            self.assertIsNone(S.observer_candidate(self.root))
        rows = S.rounds_at(self.root, self.policy)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["decision"]["status"] == "PROPOSAL_VALIDATED_NO_EXECUTION" for r in rows))
        self.assertEqual(rows[1]["request"]["context"]["material_reuse_basis"]["previous_status"],
                         "PROPOSAL_VALIDATED_NO_EXECUTION")
        publisher.assert_not_called()


class ConsumerTests(unittest.TestCase):
    def test_zero_economic_legacy_still_rejected(self):
        # The old contract does not acquire a new zero-cap default.
        old = {"schema_version": C.SCHEMA, "enabled": True, "policy_id": "legacy",
               "not_before": "2020-01-01T00:00:00+00:00", "expires_at": "2099-01-01T00:00:00+00:00",
               "sample_class": C.SAMPLE, **{k: True for k in (
                   "research_only", "no_real_funds", "no_automatic_promotion", "no_automatic_economic_retry")},
               "budget": {"max_proposals": 1, "max_economic_executions": 0}}
        with self.assertRaisesRegex(ValueError, "max_economic_executions"):
            C.validate_policy(old, datetime.now(timezone.utc))

    def test_publisher_zero_cap_fails_before_any_import_or_write(self):
        with self.assertRaisesRegex(ValueError, "zero_economic_publication_forbidden"):
            P.publish_program(None, {"budget": {"max_economic_executions": 0}},
                              None, None, None, None)

    def test_old07_and_canonical_replay_functions_unchanged(self):
        groups = [
            ("research_supply_versions.py", ["settled07_records", "verify_terminal_custody",
                                            "terminal_if_current", "reject_retired_task"]),
            ("research_development_supply.py", ["received_proposal", "canonical_request",
                                               "verify_profile_proof", "verify_completion_proof"]),
            ("research_development_operational_allocation.py",
             ["register_consumed_decision", "original_decision", "operational_limits"])]
        for filename, names in groups:
            old = ast.parse((R2 / "10_scripts" / filename).read_text())
            new = ast.parse((HERE / "10_scripts" / filename).read_text())
            for name in names:
                with self.subTest(file=filename, function=name):
                    pick = lambda tree: ast.dump(next(n for n in tree.body
                        if isinstance(n, ast.FunctionDef) and n.name == name), include_attributes=False)
                    self.assertEqual(pick(old), pick(new))


if __name__ == "__main__":
    unittest.main(verbosity=2)
