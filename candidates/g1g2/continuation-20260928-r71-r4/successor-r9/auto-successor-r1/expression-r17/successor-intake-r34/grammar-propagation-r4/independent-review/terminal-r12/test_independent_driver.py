"""Driver tests with isolated IO; no real helpers(), systemctl, SSH or native call."""
from contextlib import nullcontext, redirect_stdout
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
from pathlib import Path
import subprocess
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


Q = module("driver_under_review", BASE / "closure-r12/scoped_review_r12.py")
G = module("pinned_original_io", BASE.parent / "bounded_receiver_resource34_r2.py")


class DriverCases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.here = self.root / "04_reports/closure-r12"
        self.here.mkdir(parents=True)
        self.control = self.root / "09_configs/research_settlement_receiver_state/scoped-reviews-closure-r12"
        self.control.mkdir(parents=True, mode=0o700)
        self.patch = patch.multiple(Q, ROOT=self.root, HERE=self.here, CONTROL=self.control,
            RESOURCE=self.control / "resource-v1.json", __file__=str(self.here / "scoped_review_r12.py"))
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def historical_fixture(self):
        # Use real pinned history/custody reference sets. Intent bodies/Hub readers
        # are stand-ins because this review has no production access.
        history_body = (BASE / "closure-r12/r7-history-60.actual.json").read_bytes()
        custody_body = (BASE / "closure-r12/original-63-custody.fenced.actual.json").read_bytes()
        self.assertEqual(hashlib.sha256(history_body).hexdigest(), Q.HISTORY60_SHA)
        self.assertEqual(hashlib.sha256(custody_body).hexdigest(), Q.CUSTODY63_SHA)
        history = G.decode(history_body)
        originals = G.decode(custody_body)["original_proof"]["retained_native_intents"]
        refs = {x["path"]: x for x in originals}
        new_r7 = [x for x in originals if x["path"] not in {r["path"] for r in history}]
        self.assertEqual(len(new_r7), 3)
        purposes = {}
        units = {}
        for ref in new_r7:
            path = Path(ref["path"])
            role = path.parent.name
            name = "governance" if role == "governance" else ("qualification" if "repairs" in path.parts else "acceptor")
            run_id = "successor11-terminal-r7-20261001-engineering-qual" if name == "qualification" else (
                "a284815558cd9332687d" + ("-gov" if name == "governance" else "-qual"))
            purposes[name] = dict(control=str(path.parent.parent.parent), role=role, run_id=run_id)
            units[ref["path"]] = "qf-native-" + run_id
        historical_ref = dict(path="fixture-history60.json", sha256=Q.HISTORY60_SHA)
        prior = dict(historical_intents=historical_ref, purposes=purposes)
        def checked(root, ref):
            if ref == historical_ref:
                return history_body
            return G.encoded({"unit": units.get(ref["path"], "historical-fixture")})
        def reference(root, path):
            if path == Q.CUSTODY63:
                return {"path": "fixture-custody63.json", "sha256": Q.CUSTODY63_SHA}
            relative = str(path.relative_to(root))
            return refs.get(relative, {"path": relative, "sha256": "f" * 64})
        g = SimpleNamespace(decode=G.decode, checked=checked, physical=G.physical, reference=reference,
            raw=lambda path: history_body if path == Q.HISTORY60 else custody_body)
        return g, prior, {x["path"]: {} for x in originals}, originals

    def test_original_63_rejects_full64_validate_must_use_subset(self):
        g, prior, inventory, originals = self.historical_fixture()
        self.assertEqual(Q.original_63(g, prior, inventory), originals)
        inventory[str(Q.intent("qualification").relative_to(self.root))] = {}
        with self.assertRaisesRegex(ValueError, "current_63_exact_original_bytes"):
            Q.original_63(g, prior, inventory)
        # This is deliberately exact63. The latest validate_inventory must
        # pass only the historical subset, not the full inventory.

    def test_replaced_or_missing_historical_path_rejected(self):
        g, prior, inventory, _ = self.historical_fixture()
        inventory.pop(next(iter(inventory)))
        inventory["09_configs/research_settlement_receiver_state/foreign/native-attempts/acceptor/launch-intent.json"] = {}
        with self.assertRaisesRegex(ValueError, "current_63_exact_original_bytes"):
            Q.original_63(g, prior, inventory)

    def test_preintent_resume_every_durable_file(self):
        for stage in (1, 2, 3):
            phase = "qualification"
            folder = self.here / "native" / phase
            request = b"terminal only request\n"
            invocation = {"args": ["fixture"], "authorization": "manifest-sha256:fixture"}
            count = 0
            real_freeze = G.freeze
            def freeze(path, value):
                nonlocal count
                real_freeze(path, value)
                count += 1
                if count == stage:
                    raise OSError("injected durable preintent failure")
            with patch.object(G, "freeze", side_effect=freeze):
                with self.assertRaisesRegex(OSError, "preintent failure"):
                    Q.resume_preintent(G, phase, folder, request, invocation)
            self.assertFalse(Q.intent(phase).exists())
            Q.resume_preintent(G, phase, folder, request, invocation)
            self.assertEqual(G.raw(folder / "request.txt"), request)
            self.assertEqual(G.raw(folder / "invocation.json"), G.encoded(invocation))
            self.assertEqual(G.raw(Q.intent(phase).parent / "invocation.json"), G.encoded(invocation))

    def test_preintent_conflicting_bytes_and_debit_never_retried(self):
        folder = self.here / "native/qualification"
        Q.resume_preintent(G, "qualification", folder, b"request", {"args": ["fixture"]})
        with self.assertRaisesRegex(ValueError, "preintent_existing_bytes"):
            Q.resume_preintent(G, "qualification", folder, b"different request", {"args": ["fixture"]})
        G.freeze(Q.intent("qualification"), {"status": "debit already exists"})
        with self.assertRaisesRegex(ValueError, "preintent_no_existing_debit"):
            Q.resume_preintent(G, "qualification", folder, b"request", {"args": ["fixture"]})

    def test_run_persists_intent_before_submission_and_never_submits_twice(self):
        resource = Q.RESOURCE
        resource.write_bytes(G.encoded({"limits": Q.LIMITS}))
        request_path = self.here / "qualification-request.txt"
        request_path.write_bytes(b"terminal only request\n")
        template = self.here / "template.json"
        template.write_bytes(G.encoded({"args": ["--max-turns", "old", "--run-budget", "old", "--timeout", "old"]}))
        g = SimpleNamespace(NATIVE_TEMPLATE=G.reference(self.root, template), checked=G.checked,
            decode=G.decode, encoded=G.encoded, raw=G.raw, freeze=G.freeze, reference=G.reference, quiet=lambda *args: None)
        relay = SimpleNamespace(sha=lambda b: hashlib.sha256(b).hexdigest(),
            now=lambda: datetime.now(timezone.utc).isoformat(), locked=lambda path: nullcontext())
        target = {"path": str((self.here / "qualification/manifest.json").relative_to(self.root)), "sha256": "a" * 64}
        request_ref = G.reference(self.root, request_path)
        def inline(root, folder, args, request, auth, run_id, turns):
            self.assertEqual(args, ["--max-turns", "24", "--run-budget", "240", "--timeout", "270"])
            self.assertEqual(turns, 24)
            return ["fixture-native"], "qf-native-" + run_id
        runner = SimpleNamespace(inline_arguments=inline)
        def submit(*args, **kwargs):
            value = G.decode(G.raw(Q.intent("qualification")))
            self.assertEqual(value["authorization_ref"], "manifest-sha256:" + target["sha256"])
            self.assertEqual(value["resource_revision"], G.reference(self.root, resource))
            self.assertEqual(value["unit"], "qf-native-closure-r12-qualification-qual")
            raise subprocess.TimeoutExpired("fixture-native", 20)
        validated = (g, relay, runner, {"limits": Q.LIMITS}, target, request_ref)
        with patch.object(Q, "validate", return_value=validated), patch.object(Q.subprocess, "run", side_effect=submit) as submission:
            with self.assertRaises(subprocess.TimeoutExpired):
                Q.run("qualification")
            with self.assertRaisesRegex(ValueError, "never_paid_retry"):
                Q.run("qualification")
            self.assertEqual(submission.call_count, 1)

    def test_semantic_63_prepare_h64_run_observe_consume_h65_runtime(self):
        self.semantic_chain("EXACT_POST_REGISTRATION_TERMINAL_ONLY")

    def test_legacy_wide_scope_rejected(self):
        with self.assertRaisesRegex(ValueError, "actual_frozen_scope"):
            self.semantic_chain("EXACT_POST_REGISTRATION_TERMINAL_AND_PROSPECTIVE_TRANSPORT")

    def semantic_chain(self, scope):
        g, prior, inventory, originals = self.historical_fixture()
        old_checked, old_reference = g.checked, g.reference
        upper_path = self.here / "upper.json"
        prior_path = self.here / "prior.json"
        upper = dict(authorization=dict(source=G.OWNER_REF, mission=G.MISSION,
            per_native_seconds=240, parallel=1, automatic_paid_retries=0),
            expires_at="2026-10-02T07:27:28.466267+00:00")
        prior["limits"] = dict(global_total=63)
        def checked(root, ref):
            if ref["path"] == str(upper_path.relative_to(root)):
                return G.encoded(upper)
            if ref["path"] == str(prior_path.relative_to(root)):
                return G.encoded(prior)
            if ref == G.OWNER_REF:
                return b"fixture original Owner reader\n"
            if ref["path"] in inventory or ref == prior["historical_intents"]:
                return old_checked(root, ref)
            return G.checked(root, ref)
        def reference(root, path):
            if path == upper_path:
                return dict(path=str(path.relative_to(root)), sha256=Q.UPPER_SHA)
            if path == prior_path:
                return dict(path=str(path.relative_to(root)), sha256=Q.PRIOR_SHA)
            if path == Q.CUSTODY63 or str(path.relative_to(root)) in inventory:
                return old_reference(root, path)
            return G.reference(root, path)
        old_raw = g.raw
        g.raw = lambda path, *args: old_raw(path) if path in (Q.HISTORY60, Q.CUSTODY63) else G.raw(path, *args)
        g.checked, g.reference = checked, reference
        g.MISSION, g.OWNER_REF = G.MISSION, G.OWNER_REF
        g.freeze, g.encoded, g.quiet = G.freeze, G.encoded, lambda *a: None
        template = self.here / "template.json"
        template.write_bytes(G.encoded(dict(args=["--max-turns", "24", "--run-budget", "240", "--timeout", "270"])))
        g.NATIVE_TEMPLATE = G.reference(self.root, template)
        (self.here / "scoped_review_r12.py").write_bytes((BASE / "closure-r12/scoped_review_r12.py").read_bytes())
        (self.here / "consume_review_r12.py").write_bytes((BASE / "closure-r12/consume_review_r12.py").read_bytes())
        lock = self.control.parent / ".native-call-reservations.lock"
        lock.write_bytes(b"")
        def current_inventory(root):
            out = dict(inventory)
            for phase in Q.PHASES:
                if Q.intent(phase).exists():
                    out[str(Q.intent(phase).relative_to(root))] = G.decode(G.raw(Q.intent(phase)))
            return out
        old = SimpleNamespace(inventory=current_inventory)
        relay = SimpleNamespace(sha=lambda b: hashlib.sha256(b).hexdigest(),
            now=lambda: datetime.now(timezone.utc).isoformat(), locked=lambda path: nullcontext())
        def inline(root, folder, args, request, authorization, run_id, max_turns):
            self.assertEqual(args, ["--max-turns", "24", "--run-budget", "240", "--timeout", "270"])
            self.assertEqual(max_turns, 24)
            return ["fixture-native", folder.name], "qf-native-" + run_id
        def capture(root, folder, invocation):
            phase = folder.name
            receipt = folder / "capture/a/b/receipt.json"
            proof = dict(native_success=True, execution=dict(reason="exited", raw_complete=True,
                native_exit_code=0, error=None, wrapper_signal=None),
                binding=dict(task_id=G.MISSION, run_id=Q.purpose(phase)["run_id"],
                    authorization_ref=G.decode(G.raw(Q.intent(phase)))["authorization_ref"]),
                files=dict(receipt=G.reference(root, receipt)))
            return receipt, {"text": "fixture native result, not acceptance"}, proof
        runner = SimpleNamespace(inline_arguments=inline, inline_capture=capture)
        def submit(args, **kwargs):
            self.assertTrue(Q.intent(args[1]).is_file())
            receipt = self.here / "native" / args[1] / "capture/a/b/receipt.json"
            receipt.parent.mkdir(parents=True)
            receipt.write_bytes(b"fixture native capture only\n")
            return SimpleNamespace(returncode=0, stdout="fixture", stderr="")
        signatures = {}
        events = {}
        reader = SimpleNamespace(_accepted=lambda h, reg, root, path: (signatures[path.parent.name], events[path.parent.name]))
        identity = SimpleNamespace(original=lambda root: (SimpleNamespace(decode=G.decode), reader),
            authority_registry=lambda *args: None)
        factory = SimpleNamespace(ORIGINAL_IDENTITY="04_reports/fixture-identity.py", ORIGINAL_IDENTITY_SHA="fixture", ORIGINAL_AUTHORITY={})
        def authority_module(path, pin):
            return factory if path.name == "installed_sources34.py" else identity
        with patch.multiple(Q, UPPER=upper_path, PRIOR_RESOURCE=prior_path), \
                patch.object(Q, "helpers", return_value=(g, relay, runner, old)), \
                patch.object(Q, "module", side_effect=authority_module), \
                patch.object(Q.subprocess, "run", side_effect=submit) as submitted, \
                patch.dict(sys.modules, {"scoped_review_r12": Q}), redirect_stdout(io.StringIO()):
            consume = module("actual_consumption_semantics", self.here / "consume_review_r12.py")
            # The actual prepare/validate/run/consume functions run here. Only
            # upstream Hub evidence and native/authority effects are stand-ins.
            Q.prepare()
            resource = G.decode(G.raw(Q.RESOURCE))
            self.assertEqual(resource["historical_intents"], originals)
            self.assertEqual(resource["limits"], Q.LIMITS)
            for phase, total in (("qualification", 64), ("runtime", 65)):
                request = self.here / (phase + "-request.txt")
                request.write_bytes(b"terminal only fixture review\n")
                manifest = dict(registry_role="CURRENT_FROZEN_DELIVERY",
                    scope=scope,
                    applicability="THIS_TARGET_AUTHORIZES_ONLY_EXACT_SPENT_RECEIVER_CLOSEOUT; TRANSPORT_IS_NOT_RELEASED",
                    scoped_review_resource=resource, scoped_review_resource_reference=G.reference(self.root, Q.RESOURCE),
                    source24_changed=False,
                    receiver_terminal_r12={"fixture": "same terminal only scope", "candidate": "fixture"},
                    consumer_migration_scope={}, consumer_owner_scope={}, candidate_sources={"receiver_terminal_r12": "fixture"},
                    files=[dict(**G.reference(self.root, p), bytes=len(G.raw(p))) for p in (request, self.here / "scoped_review_r12.py")])
                if phase == "runtime":
                    manifest.update(qualification_manifest=G.reference(self.root, self.here / "qualification/manifest.json"),
                        qualification_acceptance=G.reference(self.root, self.here / "qualification/accepted/actor-receipt.json"))
                target = self.here / phase / "manifest.json"
                target.parent.mkdir(parents=True, exist_ok=True)
                G.freeze(target, manifest)
                Q.run(phase)
                self.assertEqual(len(current_inventory(self.root)), total)
                Q.run(phase, observe=True)
                signature = self.root / "15_hub_acceptance" / (phase + ".json")
                signature.parent.mkdir(exist_ok=True)
                signed = dict(reviewed_by="cloud-hub-01 / Hermes", manifest_sha256=G.reference(self.root, target)["sha256"],
                    decision="ACCEPTED_WITH_NOTES", reviewed_at=datetime.now(timezone.utc).isoformat())
                for level in ("p0", "p1", "p2"):
                    snapshot = signature.parent / "review_snapshots" / (phase + "-" + level + ".json")
                    snapshot.parent.mkdir(exist_ok=True)
                    snapshot.write_bytes(b"fixture signed snapshot, not a real signature\n")
                    signed[level + "_snapshot_path"] = str(snapshot)
                    signed[level + "_snapshot_sha256"] = G.reference(self.root, snapshot)["sha256"]
                G.freeze(signature, signed)
                signatures[phase] = G.reference(self.root, signature)
                events[phase] = G.encoded({"event_id": "fixture-" + phase})
                consume.main(phase)
                self.assertTrue((self.here / "native" / phase / "consumption.json").exists())
            self.assertEqual(submitted.call_count, 2)
            full = current_inventory(self.root)
            with self.assertRaisesRegex(ValueError, "bounded_inventory"):
                Q.validate_inventory(g, prior, resource, dict(full, foreign={}))
            missing = dict(full)
            missing.pop(originals[0]["path"])
            with self.assertRaisesRegex(ValueError, "historical_debit_missing"):
                Q.validate_inventory(g, prior, resource, missing)
            runtime_only = dict(full)
            runtime_only.pop(str(Q.intent("qualification").relative_to(self.root)))
            with self.assertRaisesRegex(ValueError, "ordered_qualification_runtime"):
                Q.validate_inventory(g, prior, resource, runtime_only)
            debit = Q.intent("qualification")
            before = G.raw(debit)
            changed = G.decode(before)
            changed["authorization_ref"] = "manifest-sha256:" + G.reference(self.root, self.here / "runtime/manifest.json")["sha256"]
            debit.write_bytes(G.encoded(changed))
            with self.assertRaisesRegex(ValueError, "new_intent_exact_phase_and_resource"):
                Q.validate("runtime", observe=True)
            debit.write_bytes(before)
            self.assertEqual(resource["upper_config"]["sha256"], "a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e")
            self.assertEqual(resource["owner_source"], G.OWNER_REF)
            self.assertLessEqual(datetime.fromisoformat(resource["expires_at"]), datetime.fromisoformat(upper["expires_at"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
