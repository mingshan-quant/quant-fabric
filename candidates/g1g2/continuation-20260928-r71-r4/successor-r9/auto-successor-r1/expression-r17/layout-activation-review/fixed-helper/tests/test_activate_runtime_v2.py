"""Implementer local verification only; not an independent Acceptor."""
import contextlib
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

EXPR = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).resolve().parents[1] / "activate_runtime_v2.py"


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def module():
    imports = types.ModuleType("deploy_accepted")
    imports.helpers = Mock(side_effect=AssertionError("unmocked helper call"))
    imports.accepted = Mock(side_effect=AssertionError("unmocked acceptance call"))
    imports.command = Mock(side_effect=AssertionError("unmocked command call"))
    spec = importlib.util.spec_from_file_location("independent_activation", SOURCE)
    value = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"deploy_accepted": imports}):
        spec.loader.exec_module(value)
    return value


class TransformTests(unittest.TestCase):
    def setUp(self):
        self.m = module()
        self.policy = {"path": "policy.json", "sha256": "p" * 64}
        self.plan = {"path": "plan.json", "sha256": "l" * 64}
        self.migration = {"path": "accepted/migration.json", "sha256": "m" * 64}
        self.scope = {"policy": self.policy, "proposal_layout_resume": self.plan}
        self.registry = {"development_supply": {"enabled": True, **self.policy,
                         "consumer_migration": self.migration, "other": {"retained": [1, 2]}},
                         "programs": [{"enabled": True}], "revision": 7}

    def test_only_exact_plan_added_and_inputs_untouched(self):
        saved = copy.deepcopy((self.registry, self.scope, self.migration))
        expected = copy.deepcopy(self.registry)
        expected["development_supply"]["proposal_layout_resume"] = copy.deepcopy(self.plan)
        out, changed = self.m.transform(self.registry, self.scope, self.migration)
        self.assertIs(changed, True)
        self.assertEqual(out, expected)
        self.assertEqual((self.registry, self.scope, self.migration), saved)

    def test_repeated_same_plan_idempotent_and_deterministic(self):
        one = self.m.transform(self.registry, self.scope, self.migration)
        self.assertEqual(one, self.m.transform(self.registry, self.scope, self.migration))
        out, changed = self.m.transform(one[0], self.scope, self.migration)
        self.assertEqual(out, one[0]); self.assertIs(changed, False)

    def test_conflicting_plan_rejected_without_mutation(self):
        for plan in ({"path": "other", "sha256": self.plan["sha256"]},
                     {"path": self.plan["path"], "sha256": "bad"}, None, {}):
            value = copy.deepcopy(self.registry)
            value["development_supply"]["proposal_layout_resume"] = plan
            saved = copy.deepcopy(value)
            with self.subTest(plan=plan), self.assertRaisesRegex(ValueError, "conflicting_resume"):
                self.m.transform(value, self.scope, self.migration)
            self.assertEqual(value, saved)

    def test_wrong_migration_rejected_even_for_existing_same_plan(self):
        for existing in (False, True):
            for key in ("path", "sha256"):
                value = copy.deepcopy(self.registry)
                value["development_supply"]["consumer_migration"][key] = "wrong"
                if existing:
                    value["development_supply"]["proposal_layout_resume"] = copy.deepcopy(self.plan)
                saved = copy.deepcopy(value)
                with self.subTest(existing=existing, key=key), self.assertRaisesRegex(ValueError, "exact_qualified_migration"):
                    self.m.transform(value, self.scope, self.migration)
                self.assertEqual(value, saved)

    def test_disabled_not_truthy_enabled_rejected(self):
        for enabled in (False, None, 0, 1, "true", {}, []):
            value = copy.deepcopy(self.registry)
            value["development_supply"]["enabled"] = enabled
            with self.subTest(enabled=enabled), self.assertRaisesRegex(ValueError, "same_enabled_policy"):
                self.m.transform(value, self.scope, self.migration)

    def test_policy_path_or_hash_mismatch_rejected(self):
        for key in ("path", "sha256"):
            value = copy.deepcopy(self.registry)
            value["development_supply"][key] = "wrong"
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "same_enabled_policy"):
                self.m.transform(value, self.scope, self.migration)

    def test_disabled_existing_same_plan_still_rejected(self):
        self.registry["development_supply"].update(enabled=False, proposal_layout_resume=self.plan)
        with self.assertRaisesRegex(ValueError, "same_enabled_policy"):
            self.m.transform(self.registry, self.scope, self.migration)

    def test_existing_plan_does_not_hide_wrong_policy(self):
        self.registry["development_supply"]["proposal_layout_resume"] = copy.deepcopy(self.plan)
        self.registry["development_supply"]["sha256"] = "wrong-policy"
        with self.assertRaisesRegex(ValueError, "same_enabled_policy"):
            self.m.transform(self.registry, self.scope, self.migration)

    def test_input_registry_nested_members_not_aliased(self):
        out, _ = self.m.transform(self.registry, self.scope, self.migration)
        out["development_supply"]["other"]["retained"].append(99)
        out["programs"][0]["enabled"] = False
        self.assertEqual(self.registry["development_supply"]["other"]["retained"], [1, 2])
        self.assertTrue(self.registry["programs"][0]["enabled"])


class MainFixture:
    def __init__(self, test):
        self.temp = tempfile.TemporaryDirectory(prefix="local-activation-review-")
        test.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.here = self.root / "r24"
        self.target = self.root / "09_configs/research_programs_v1.json"
        self.out = self.here / "activation"
        self.m = module(); self.m.ROOT = self.root; self.m.HERE = self.here
        self.write(self.root / "policy.json", {"expires_at": "2099-01-01T00:00:00+00:00"})
        self.write(self.here / "accepted/consumer_migration.json", {"isolated": True})
        self.scope = {"policy": self.ref(self.root / "policy.json"),
                      "proposal_layout_resume": {"path": "exact-plan.json", "sha256": "a" * 64},
                      "replacement_source_pins": {}}
        self.manifest = {"consumer_migration_scope": self.scope, "history_unchanged": {},
                         "launcher_plan": {"launchers": [], "receiver_config_unchanged": self.scope["policy"]}}
        self.write(self.here / "runtime-review/manifest.json", self.manifest)
        self.registry = {"development_supply": {"enabled": True, **self.scope["policy"],
                         "consumer_migration": self.ref(self.here / "accepted/consumer_migration.json")}, "programs": []}
        self.write(self.target, self.registry)
        self.acceptance = self.root / "stub-acceptance.json"; self.write(self.acceptance, {"stub": True})
        self.U = types.SimpleNamespace(require=require, raw=lambda p: p.read_bytes(), sha=sha,
            checked=lambda ref: (self.root / ref["path"]).read_bytes(), ref=self.ref, encoded=encoded,
            SERVICES=("stub-owner",), retained_helpers=lambda: self.R)
        self.R = types.SimpleNamespace(atomic=self.atomic)
        self.m.helpers = Mock(return_value=self.U)
        self.m.accepted = Mock(return_value={"local_stub_not_signature": True})
        self.m.command = Mock(return_value=["never-executed-local-stub"])
        self.proof = {"status": "R21_ACTUAL_HELD_CONSUMER_PREFLIGHT_PASS", "layout_resume_enabled": False}
        self.run_command = Mock(side_effect=lambda *args, **kwargs:
            types.SimpleNamespace(returncode=0, stdout=json.dumps(self.proof), check_returncode=lambda: None))
        self.locks = self.root / "locks"
        for directory in (self.locks, self.root / "14_ledgers", self.root / "09_configs/research_settlement_receiver_state"):
            directory.mkdir(parents=True, exist_ok=True)

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(encoded(value))

    def ref(self, path):
        return {"path": str(path.relative_to(self.root)), "sha256": sha(path.read_bytes())}

    def atomic(self, path, data, mode):
        path.write_bytes(data)

    def call(self):
        def local_path(value):
            path = Path(value)
            return self.locks / path.name if str(path).startswith("/run/lock/") else path
        with patch.object(self.m, "Path", local_path), patch.object(self.m.subprocess, "run", self.run_command), \
             patch.object(self.m.os, "statvfs", return_value=types.SimpleNamespace(f_bavail=1 << 34, f_frsize=1)), \
             patch.object(sys, "argv", ["isolated-activate", "--acceptance", str(self.acceptance), "--acceptance-sha256", "stub"]), \
             contextlib.redirect_stdout(io.StringIO()):
            self.m.main()


class ActivationRecoveryTests(unittest.TestCase):
    def test_normal_local_activation_and_replay(self):
        f = MainFixture(self); f.call()
        self.assertEqual(json.loads(f.target.read_bytes())["development_supply"]["proposal_layout_resume"], f.scope["proposal_layout_resume"])
        before = (f.target.read_bytes(), (f.out / "receipt.json").read_bytes())
        f.call()
        self.assertEqual((f.target.read_bytes(), (f.out / "receipt.json").read_bytes()), before)

    def test_registry_swapped_receipt_missing_can_recover(self):
        f = MainFixture(self)
        original_freeze = f.m.durable_frozen
        def fail_receipt(U, path, data):
            if path == f.out / "receipt.json":
                raise OSError("injected receipt persistence failure")
            return original_freeze(U, path, data)
        with patch.object(f.m, "durable_frozen", fail_receipt), self.assertRaisesRegex(OSError, "injected"):
            f.call()
        self.assertIn("proposal_layout_resume", json.loads(f.target.read_bytes())["development_supply"])
        self.assertFalse((f.out / "receipt.json").exists())
        # A complete intent repairs the receipt without acquiring another CAS.
        f.call()

    def test_existing_receipt_must_match_current_plan(self):
        f = MainFixture(self)
        f.registry["development_supply"]["proposal_layout_resume"] = f.scope["proposal_layout_resume"]
        f.write(f.target, f.registry)
        f.write(f.out / "receipt.json", {"schema_version": "foreign", "plan": {"path": "other"}})
        with self.assertRaises(ValueError):
            f.call()

    def test_probe_crossing_deadline_must_not_activate(self):
        f = MainFixture(self)
        f.write(f.root / "policy.json", {"expires_at": "2026-09-30T14:45:00+00:00"})
        f.scope["policy"] = f.ref(f.root / "policy.json")
        f.registry["development_supply"].update(f.scope["policy"])
        f.manifest["launcher_plan"]["receiver_config_unchanged"] = f.scope["policy"]
        f.write(f.target, f.registry)
        f.write(f.here / "runtime-review/manifest.json", f.manifest)
        class Clock(datetime):
            current = datetime(2026, 9, 30, 14, 44, 50, tzinfo=timezone.utc)
            @classmethod
            def now(cls, tz=None):
                return cls.current
        def delayed_probe(*args, **kwargs):
            if kwargs.get("capture_output"):
                Clock.current = datetime(2026, 9, 30, 14, 45, 10, tzinfo=timezone.utc)
            return types.SimpleNamespace(returncode=0, stdout=json.dumps(f.proof), check_returncode=lambda: None)
        f.run_command.side_effect = delayed_probe
        before = f.target.read_bytes()
        with patch.object(f.m, "datetime", Clock), self.assertRaisesRegex(ValueError, "original_policy_window"):
            f.call()
        self.assertEqual(f.target.read_bytes(), before)


class JournalTests(unittest.TestCase):
    def snapshot(self, f):
        return {str(p.relative_to(f.root)): p.read_bytes() for p in f.root.rglob("*")
                if p.is_file() and not (p.name.endswith('.lock') or p.name == '.lock')}

    def pending(self, f, committed):
        if committed:
            original = f.m.durable_frozen
            def fail(U, path, data):
                if path == f.out / "receipt.json":
                    raise OSError("receipt failure")
                original(U, path, data)
            with patch.object(f.m, "durable_frozen", fail), self.assertRaises(OSError):
                f.call()
        else:
            with patch.object(f.R, "atomic", side_effect=OSError("before CAS")), self.assertRaises(OSError):
                f.call()
        self.assertTrue((f.out / "intent.json").is_file())

    def test_partial_journal_rejected_for_held_and_enabled_registry(self):
        for enabled in (False, True):
            f = MainFixture(self)
            f.write(f.out / "registry-before.json", f.registry)
            if enabled:
                f.registry["development_supply"]["proposal_layout_resume"] = f.scope["proposal_layout_resume"]
                f.write(f.target, f.registry)
            before = self.snapshot(f)
            with self.subTest(enabled=enabled), self.assertRaisesRegex(ValueError, "partial_activation_journal"):
                f.call()
            self.assertEqual(self.snapshot(f), before)

    def test_foreign_complete_receipt_bindings_rejected_without_writes(self):
        f = MainFixture(self); f.call()
        original = json.loads((f.out / "receipt.json").read_bytes())
        for key, value in (("schema_version", "foreign"), ("plan", {"path": "other"}),
                           ("policy", {"path": "other"}), ("independent_runtime_acceptance", {"path": "other"}),
                           ("registry_after_sha256", "0" * 64), ("new_model_calls", True)):
            changed = copy.deepcopy(original); changed[key] = value
            f.write(f.out / "receipt.json", changed)
            before = self.snapshot(f)
            with self.subTest(key=key), self.assertRaises(ValueError):
                f.call()
            self.assertEqual(self.snapshot(f), before)

    def test_tampered_intent_binding_or_payload_rejected(self):
        f = MainFixture(self); self.pending(f, True)
        original = json.loads((f.out / "intent.json").read_bytes())
        for key in ("plan", "policy", "migration", "acceptance", "after"):
            changed = copy.deepcopy(original); changed[key] = {"path": "foreign", "sha256": "bad"}
            f.write(f.out / "intent.json", changed)
            before = self.snapshot(f)
            with self.subTest(key=key), self.assertRaises(ValueError):
                f.call()
            self.assertEqual(self.snapshot(f), before)

    def test_preimage_tampering_blocks_receipt_repair(self):
        f = MainFixture(self); self.pending(f, True)
        (f.out / "registry-before.json").write_bytes(b"{}")
        before = self.snapshot(f)
        with self.assertRaisesRegex(ValueError, "activation_intent_custody"):
            f.call()
        self.assertEqual(self.snapshot(f), before)

    def test_missing_journal_component_blocks_repair(self):
        f = MainFixture(self); self.pending(f, True)
        (f.out / "held-probe.json").unlink()
        before = self.snapshot(f)
        with self.assertRaisesRegex(ValueError, "partial_activation_journal"):
            f.call()
        self.assertEqual(self.snapshot(f), before)

    def test_committed_exact_payload_can_repair_after_expiry_without_probe_or_CAS(self):
        f = MainFixture(self)
        f.write(f.root / "policy.json", {"expires_at": "2026-09-30T14:45:00+00:00"})
        f.scope["policy"] = f.ref(f.root / "policy.json")
        f.registry["development_supply"].update(f.scope["policy"])
        f.manifest["launcher_plan"]["receiver_config_unchanged"] = f.scope["policy"]
        f.write(f.target, f.registry); f.write(f.here / "runtime-review/manifest.json", f.manifest)
        class Clock(datetime):
            current = datetime(2026, 9, 30, 14, 44, tzinfo=timezone.utc)
            @classmethod
            def now(cls, tz=None):
                return cls.current
        with patch.object(f.m, "datetime", Clock):
            self.pending(f, True)
            before = f.target.read_bytes()
            Clock.current = datetime(2026, 9, 30, 14, 46, tzinfo=timezone.utc)
            f.run_command.reset_mock()
            with patch.object(f.R, "atomic", side_effect=AssertionError("unexpected CAS")):
                f.call()
            self.assertEqual(f.target.read_bytes(), before)
            f.run_command.assert_not_called()
            self.assertTrue((f.out / "receipt.json").is_file())
            f.call()

    def test_uncommitted_journal_rechecks_fresh_probe(self):
        f = MainFixture(self); self.pending(f, False)
        f.run_command.reset_mock()
        f.call()
        self.assertEqual(f.run_command.call_count, 2)
        self.assertTrue((f.out / "receipt.json").is_file())

    def test_uncommitted_journal_after_expiry_cannot_CAS(self):
        f = MainFixture(self); self.pending(f, False)
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2100, 1, 1, tzinfo=timezone.utc)
        before = self.snapshot(f)
        with patch.object(f.m, "datetime", Clock), self.assertRaisesRegex(ValueError, "original_policy_window"):
            f.call()
        self.assertEqual(self.snapshot(f), before)

    def test_registry_foreign_change_blocks_journal_repair(self):
        f = MainFixture(self); self.pending(f, True)
        value = json.loads(f.target.read_bytes()); value["foreign_change"] = True
        f.write(f.target, value)
        before = self.snapshot(f)
        with self.assertRaisesRegex(ValueError, "activation_journal_registry_CAS"):
            f.call()
        self.assertEqual(self.snapshot(f), before)

    def test_durable_freeze_replays_identically_and_rejects_conflict(self):
        f = MainFixture(self); path = f.out / "isolated-data.json"
        f.m.durable_frozen(f.U, path, b"original")
        f.m.durable_frozen(f.U, path, b"original")
        with self.assertRaisesRegex(ValueError, "immutable_activation_journal"):
            f.m.durable_frozen(f.U, path, b"changed")
        self.assertEqual(path.read_bytes(), b"original")


if __name__ == "__main__":
    unittest.main()
