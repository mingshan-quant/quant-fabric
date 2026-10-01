"""Local technical review only. All lifecycle writes use disposable roots."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[2]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


builder_tests = module("terminal_builder_tests", BASE / "receiver-terminal-r12/test_retire_epoch_r12.py")
r = builder_tests.r
Q = module("review_driver", BASE / "closure-r12/scoped_review_r12.py")


class IndependentCases(unittest.TestCase):
    def lifecycle(self):
        fixture = builder_tests.Lifecycle("test_exact_success_and_idempotent_replay")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return fixture

    def relay(self):
        return module("original_relay_review", BASE / "future-receiver-r7/candidate/research_settlement_relay_r37.py")

    def test_conflicting_retirement_receipt_rejected_before_disable(self):
        fixture = self.lifecycle()
        with self.assertRaisesRegex(RuntimeError, "intent"):
            fixture.run_phase("intent")
        receipt = fixture.root / r.OWNED / "retirement-receipt.json"
        receipt.write_bytes(b"foreign retirement receipt\n")
        with self.assertRaisesRegex(ValueError, "retirement_receipt_conflict"):
            fixture.run_phase()
        self.assertEqual(fixture.active.read_bytes(), fixture.before)
        self.assertEqual(receipt.read_bytes(), b"foreign retirement receipt\n")
        self.assertFalse((fixture.root / r.CONTROL / "completion.json").exists())

    def test_conflicting_rollback_receipt_rejected_before_enable(self):
        fixture = self.lifecycle()
        fixture.run_phase()
        receipt = fixture.root / r.OWNED / "rollback-receipt.json"
        receipt.write_bytes(b"foreign rollback receipt\n")
        with patch.object(r, "AFTER_REGISTRY", r.digest(fixture.live.read_bytes())):
            with self.assertRaisesRegex(ValueError, "rollback_receipt_conflict"):
                r.restore_config_only(fixture.root, fixture.plan, fixture.before, fixture.after)
        self.assertEqual(fixture.active.read_bytes(), fixture.after)
        self.assertEqual(receipt.read_bytes(), b"foreign rollback receipt\n")

    def test_partial_completion_does_not_bypass_old_guard(self):
        fixture = self.lifecycle()
        with self.assertRaisesRegex(RuntimeError, "completion"):
            fixture.run_phase("completion")
        (fixture.root / r.STATE).chmod(0o700)
        relay = self.relay()
        with patch.object(relay, "epoch_authority", side_effect=ValueError("old_guard_reference_hash")) as guard:
            with self.assertRaisesRegex(ValueError, "old_guard_reference_hash"):
                relay.reconcile(fixture.root)
            guard.assert_called_once()
        self.assertEqual(fixture.active.read_bytes(), fixture.before)
        fixture.run_phase()
        with patch.object(relay, "epoch_authority", side_effect=AssertionError("guard must not run")):
            self.assertEqual(relay.reconcile(fixture.root), {"status": "DISABLED", "launched": False})
        with patch.object(r, "AFTER_REGISTRY", r.digest(fixture.live.read_bytes())):
            restored = r.restore_config_only(fixture.root, fixture.plan, fixture.before, fixture.after)
        self.assertFalse(restored["receiver_operational"])
        with patch.object(relay, "epoch_authority", side_effect=ValueError("old_guard_reference_hash")):
            with self.assertRaisesRegex(ValueError, "old_guard_reference_hash"):
                relay.reconcile(fixture.root)

    def test_real_assembler_terminal_scope_matches_path_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            here = root / r.REVIEW
            here.mkdir(parents=True)
            for name in ("source60-manifest.actual.json", "original-63-custody.fenced.actual.json",
                         "preconditions.actual.json", "scoped_review_r12.py", "consume_review_r12.py",
                         "assemble_terminal_review.py"):
                shutil.copyfile(BASE / "closure-r12" / name, here / name)
            terminal = root / r.OWNED
            terminal.mkdir(parents=True)
            for name in ("retire_epoch_r12.py", "test_retire_epoch_r12.py", "DELIVERY.md"):
                shutil.copyfile(BASE / "receiver-terminal-r12" / name, terminal / name)
            proof = r.decode((here / "original-63-custody.fenced.actual.json").read_bytes())["original_proof"]
            # Original crypto/Hub state is NOT reproduced; only assembly contracts are exercised.
            for ref in (proof["engineering_manifest"], proof["child_manifest"],
                        proof["completion_candidate"]["registration"]):
                path = root / ref["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture only: not actual Hub bytes\n")
            resource = root / r.REVIEW_RESOURCE
            upper = root / "review-fixtures/upper.json"
            prior = root / "review-fixtures/prior.json"
            for path in (resource, upper, prior, here / "qualification-request.txt", here / "runtime-request.txt"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"{}\n")
            helper = module("original_helper_structure", BASE / "registration-recovery-r10/candidate/recover_registered_custody_r10.py")
            helper.original_authority = lambda root: (
                SimpleNamespace(_accepted=lambda *args: (r.ref(root, Path("15_hub_acceptance/fixture.json")), b"fixture")),
                (None, None, None, None, None, None), None, None)
            signature = root / "15_hub_acceptance/fixture.json"
            signature.parent.mkdir()
            signature.write_bytes(r.encode({"decision": "ACCEPTED_WITH_NOTES"}))
            with patch.multiple(Q, ROOT=root, HERE=here, RESOURCE=resource, UPPER=upper, PRIOR_RESOURCE=prior,
                                CONTROL=resource.parent, __file__=str(here / "scoped_review_r12.py")):
                value = dict(schema_version="same_mission_delta_review_resource_v2", mission="CODEX-QUANT-ROOT-ASCENT-20260909",
                    limits=Q.LIMITS, purposes={p: Q.purpose(p) for p in Q.PHASES},
                    runtime=r.ref(root, r.REVIEW_DRIVER), economic_allocation=False,
                    native_sandbox_unchanged=True, historical_charges_retained=True,
                    automatic_retry=False, refund=False, refill=False,
                    historical_intents=proof["retained_native_intents"])
                now = datetime.now(timezone.utc)
                owner = {"path": "review-fixtures/owner.json", "sha256": "fixture"}
                value.update(owner_source=owner,
                    upper_config={"path": str(upper.relative_to(root)), "sha256": Q.UPPER_SHA},
                    prior_prepared_resource={"path": str(prior.relative_to(root)), "sha256": Q.PRIOR_SHA},
                    created_at=now.isoformat(), expires_at=(now + timedelta(hours=1)).isoformat())
                upper.write_bytes(r.encode(dict(authorization=dict(per_native_seconds=240, parallel=1,
                    automatic_paid_retries=0), expires_at=(now + timedelta(hours=2)).isoformat())))
                prior.write_bytes(r.encode(dict(limits=dict(global_total=63))))
                resource.write_bytes(r.encode(value))
                def checked(root, ref):
                    path = root / ref["path"]
                    return path.read_bytes() if path.is_file() else b"fixture upstream evidence only\n"
                g = SimpleNamespace(decode=r.decode, raw=lambda path: path.read_bytes(),
                    MISSION=value["mission"], OWNER_REF=owner, checked=checked,
                    reference=lambda root, path: r.ref(root, path.relative_to(root)))
                old = SimpleNamespace(inventory=lambda root: {x["path"]: {} for x in proof["retained_native_intents"]})
                with patch.dict(sys.modules, {"scoped_review_r12": Q}), patch.object(Q, "helpers", return_value=(g, None, None, old)), \
                        patch.object(Q, "original_63", return_value=proof["retained_native_intents"]):
                    assembler = module("actual_terminal_assembler", here / "assemble_terminal_review.py")
                    with redirect_stdout(io.StringIO()):
                        assembler.main("qualification")
                    manifest = r.REVIEW / "qualification/manifest.json"
                    with patch.object(r, "load_helper", return_value=helper):
                        _, scope, qualification_identity = r.exact_scope(root, manifest, Path("15_hub_acceptance/fixture.json"), "fixture-event", r.OWNED / "retire_epoch_r12.py")
                        _, cli_scope, cli_identity = r.exact_scope(root, str(manifest), "15_hub_acceptance/fixture.json", "fixture-event", str(r.OWNED / "retire_epoch_r12.py"))
                        self.assertEqual(cli_scope, scope)
                        self.assertEqual(cli_identity, qualification_identity)
                        with self.assertRaisesRegex(ValueError, "path_scope"):
                            r.exact_scope(root, "../escape.json", "15_hub_acceptance/fixture.json", "fixture-event", str(r.OWNED / "retire_epoch_r12.py"))
                    assembled = r.decode((root / manifest).read_bytes())
                    self.assertEqual(set(assembled["candidate_sources"]), {"receiver_terminal_r12"})
                    self.assertFalse(assembled["source24_changed"])
                    self.assertIn("ONLY_EXACT_SPENT_RECEIVER_CLOSEOUT", assembled["applicability"])
                    self.assertEqual(scope["fenced_original_proof"]["sha256"], r.BASELINE_SHA)
                    self.assertEqual(scope["expected_config_sha256"], hashlib.sha256(
                        (BASE / "closure-r12/preimage/09_configs/research_settlement_receiver.json").read_bytes()).hexdigest())
                    # Upstream Hub readers are fixture stand-ins, not signature validation.
                    lock = root / r.STATE / ".native-call-reservations.lock"
                    lock.parent.mkdir(parents=True, exist_ok=True)
                    lock.write_bytes(b"")
                    Q.validate("qualification", observe=True)
                    qualification = r.ref(root, manifest)
                    actor = here / "qualification/accepted/actor-receipt.json"
                    actor.parent.mkdir(parents=True)
                    actor.write_bytes(b"fixture actor only\n")
                    for name in ("retirement-intent.json", "retirement-receipt.json"):
                        (terminal / name).write_bytes(b"fixture retirement only\n")
                    with redirect_stdout(io.StringIO()):
                        assembler.main("runtime")
                    runtime = r.decode((here / "runtime/manifest.json").read_bytes())
                    self.assertEqual(runtime["receiver_terminal_r12"], scope)
                    self.assertEqual(runtime["qualification_manifest"], qualification)
                    self.assertNotEqual(r.ref(root, r.REVIEW / "runtime/manifest.json"), qualification)
                    self.assertEqual(runtime["applicability"], assembled["applicability"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
