"""Offline tests only; old07 custody/market archives are explicit test doubles."""
import copy
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import json
import io
import shutil
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
import test_identity as T
import prepare_native_intake as N
import research_development_material_reopen as M
import research_development_governance as G
import research_development_supply as S

F, ROOT = T.F, T.ROOT
HERE = Path(__file__).resolve().parent
OLD_SOURCE = HERE.parent / "handoff-r9-settlement-20260929/sources" / F.versions.POLICY_PATH


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.old = json.loads(OLD_SOURCE.read_bytes())
        self.prefix = self.id().split(".")[-1]
        self.scope = T.put("evidence/" + self.prefix + "-owner.json", {"fixture": "NOT_AUTHORITY"})
        template = T.put("evidence/" + self.prefix + "-template.json",
            {"materializer": {"dsl_source": {"path": "10_scripts/deterministic_hypothesis_dsl.py",
                "sha256": N.sha((ROOT / "10_scripts/deterministic_hypothesis_dsl.py").read_bytes())}}})
        self.old.update(mission_source=self.scope, sop_source=self.scope, template=template)
        self.old_ref = T.put(F.versions.POLICY_PATH, self.old)
        p = patch.object(F.versions, "POLICY_SHA", self.old_ref["sha256"])
        p.start()
        self.addCleanup(p.stop)
        self.parent = T.put("evidence/" + self.prefix + "-r10.json", {"expires_at": "2000-01-01T00:00:00+00:00"})
        self.old["operational_allocation"]["predecessor_envelope"] = self.parent
        self.old_ref = T.put(F.versions.POLICY_PATH, self.old)
        F.versions.POLICY_SHA = self.old_ref["sha256"]
        self.jev = T.put("evidence/" + self.prefix + "-jev.json", {"scope": "JEV_ONLY_NOT_GENERAL_FUNDS"})
        self.material = dict(source_inputs={"bundle": self.scope, "manifest": self.scope, "task": self.scope},
            specification_reference=self.scope, projection_reference=self.scope,
            qualification_references=[self.scope])
        self.initial_ref = T.put("evidence/" + self.prefix + "-initial.json", self.material)
        T.put(str(Path(F.versions.POLICY_PATH).parent / "registration-intent.json"),
              {"bindings": {"material": self.material}})
        self.registry = dict(development_supply=dict(enabled=True, **self.old_ref,
            initial_material=self.initial_ref), programs=[], development_governance={"enabled": False})
        T.put(str(F.REGISTRY), self.registry)
        active = T.put("00_root_seed/intake-SYNTHETIC.json", {"NOT_AUTHORITY": True})
        T.put("00_root_seed/current_root_package.json",
              {"path": str(ROOT / active["path"]), "sha256": active["sha256"]})
        self.release = HERE / "intake-release.json"
        self.release_sha = N.sha(self.release.read_bytes())
        self.index = dict(governance_candidates=[self.scope], jev_scope_only=[self.jev], context_only=[])
        self.index_path = ROOT / "evidence" / (self.prefix + "-index.json")
        self.index_path.write_bytes(N.encoded(self.index))
        self.out = ROOT / "04_reports" / self.prefix
        for obj, name, kwargs in [
            (F, "old07", {"return_value": self.old_ref}),
            (F, "quiescent", {"return_value": None}),
            (F.legacy, "canonical_floor", {"return_value": 101}),
            (M, "initial_material", {"return_value": {"descriptor": self.material}}),
            (G, "desired_worker_identity", {"return_value": self.old["worker_identity"]}),
            (T.M, "verify_binding", {"return_value": None}),
            (F, "material", {"return_value": {"MARKET_VERIFIER": "TEST_DOUBLE"}}),
        ]:
            p = patch.object(obj, name, **kwargs)
            p.start()
            self.addCleanup(p.stop)
        self.before = (ROOT / F.REGISTRY).read_bytes()
        self.old_bytes = (ROOT / F.versions.POLICY_PATH).read_bytes()
        self.addCleanup(self.unchanged)

    def unchanged(self):
        self.assertEqual((ROOT / F.versions.POLICY_PATH).read_bytes(), self.old_bytes)

    def prepare(self):
        return N.prepare(ROOT, self.out, self.release, self.release_sha, self.index_path)

    def intake(self):
        return json.loads((self.out / "intake.json").read_bytes())

    def choices(self):
        now = datetime.now(timezone.utc)
        # Synthetic numbers exercise arithmetic; no real decision is emitted.
        return dict(allocate=True, exclusive_new_reservation=True,
            policy_id=F.PREFIX + "SYNTHETIC-" + self.prefix[-12:],
            decision_id="SYNTHETIC-decision", resource_id="SYNTHETIC-resource",
            at_utc=(now - timedelta(seconds=5)).isoformat(),
            not_before=(now - timedelta(seconds=4)).isoformat(),
            expires_at=(now + timedelta(minutes=2)).isoformat(),
            resource_source_ids=["governance_candidates:1"],
            caps=dict(max_proposals=1, max_economic_executions=0, max_model_seconds=300,
                max_task_seconds=60, max_concurrent_executions=1, max_output_tokens_per_call=8192))

    def capture(self, choices_raw, intake_sha, out=None, execution_update=None,
                result_update=None, binding_update=None):
        """Synthetic native-run/v1 custody only; never a real Hermes capture."""
        cap = (out or self.out) / "capture"
        cap.mkdir(exist_ok=True)
        binding = dict(task_id=F.MISSION, source_id="existing-hermes-governance-acceptor",
            authorization_ref="intake-sha256:" + intake_sha,
            run_id="SYNTHETIC", attempt_id="SYNTHETIC", run_key="SYNTHETIC")
        binding.update(binding_update or {})
        manifest = dict(schema="native-run/v1", mode="run", binding=binding, expected_session_id=None)
        execution = dict(raw_complete=True, native_exit_code=0, origin="observed_process",
                         reason="exited", error=None, wrapper_signal=None)
        execution.update(execution_update or {})
        result = dict(type="result", session_id="SYNTHETIC-session", exit_code=0,
                      text=choices_raw.decode("utf-8"))
        result.update(result_update or {})
        result_raw = json.dumps(result, separators=(",", ":")).encode() + b"\n"
        prefix = b'{"type":"test_fixture","not_authority":true}\n'
        stdout = prefix + result_raw
        def part(name, value):
            (cap / name).write_bytes(value)
            return dict(file=name, sha256=N.sha(value), bytes=len(value))
        receipt = dict(schema="native-run/v1", authority="capture_only_not_acceptance",
            binding=binding, execution=execution,
            manifest_sha256=part("manifest.json", N.encoded(manifest))["sha256"],
            raw=dict(stdout={**part("stdout.raw", stdout), "issues": []},
                     stderr={**part("stderr.raw", b"SYNTHETIC capture only\n"), "issues": []}),
            result_available=True, session_id="SYNTHETIC-session",
            result_slice={**part("result.jsonl", result_raw), "stdout_byte_range": [len(prefix), len(stdout)]})
        part("execution.json", N.encoded(execution))
        entry = part("receipt.json", N.encoded(receipt))
        return cap / "receipt.json", entry["sha256"]

    def test_prepare_null_choices_real_descriptors_and_scope_whitelist(self):
        receipt = self.prepare()
        intake = self.intake()
        values = intake["skeletons"]
        self.assertFalse(receipt["native_called"])
        for name in ("budget", "resource_bound"):
            self.assertTrue(all(x is None for x in values["policy"][name].values()))
        for name in ("not_before", "expires_at", "policy_id", "enabled"):
            self.assertIsNone(values["policy"][name])
        self.assertIsNone(values["resource"]["basis"])
        self.assertIsNone(values["decision"]["verdict"])
        self.assertNotIn("operational_allocation", values["policy"])
        self.assertNotIn("allocation_basis", values["policy"])
        self.assertEqual(values["policy"]["risk_limits"], self.old["risk_limits"])
        self.assertEqual(values["policy"]["research_profile"], self.old["research_profile"])
        self.assertEqual(intake["source_pins"], F._LOADED_SOURCE_SHA)
        for name, expected in (("proposal_interface", T.I.interface_descriptor(ROOT)),
                ("material_contract", T.M.descriptor(ROOT)), ("consumer_version", T.V.consumer_descriptor(ROOT))):
            actual_ref = values["policy"][name]
            self.assertEqual(N.sha((ROOT / actual_ref["path"]).read_bytes()), actual_ref["sha256"])
            self.assertEqual(json.loads((ROOT / actual_ref["path"]).read_bytes()), expected)
        self.assertEqual((ROOT / F.REGISTRY).read_bytes(), self.before)

    def test_no_default_fill_or_false_allocation(self):
        self.prepare()
        for value in (self.intake()["unresolved"], {**self.choices(), "allocate": False}):
            with self.assertRaises(ValueError):
                N.fill(F, self.intake(), value)

    def test_intake_binds_current_finite_predecessor_not_old07_or_its_budget(self):
        prior = copy.deepcopy(self.old)
        prior.pop("operational_allocation")
        prior.update(policy_id=F.PREFIX + "SYNTHETIC-PREVIOUS",
            finite_allocation=dict(schema_version=F.SCHEMA, decision_id="PREVIOUS", resource_id="PREVIOUS"))
        predecessor = T.put(str(F.directory(prior) / "policy.json"), prior)
        T.put(str(F.directory(prior) / "registration-intent.json"), {"bindings": {"decision": self.scope}})
        registry = {**self.registry, "development_supply": dict(enabled=True, **predecessor,
                                                                initial_material=self.initial_ref)}
        T.put(str(F.REGISTRY), registry)
        with patch.object(F, "settled_predecessor") as settled, \
                patch.object(F, "read_decision", return_value={"material": self.material}):
            self.prepare()
            self.assertTrue(settled.called)
            self.assertTrue(all(c.args[1] == predecessor for c in settled.call_args_list))
        intake = self.intake()
        self.assertEqual(intake["predecessor_policy"], predecessor)
        self.assertEqual(intake["skeletons"]["decision"]["predecessor_policy"], predecessor)
        self.assertEqual(intake["old07"], self.old_ref)
        self.assertTrue(all(v is None for v in intake["skeletons"]["policy"]["budget"].values()))

    def test_jev_or_historical_r10_cannot_be_resource_candidate(self):
        for forbidden in (self.jev, self.parent):
            with self.subTest(forbidden=forbidden):
                self.index["governance_candidates"] = [forbidden]
                with self.assertRaisesRegex(ValueError, "expired_parent_or_jev"):
                    N.evidence(ROOT, F, self.index, self.parent)

    def test_jev_cannot_be_selected_during_fill(self):
        self.prepare()
        choices = self.choices()
        choices["resource_source_ids"] = ["jev_scope_only:1"]
        with self.assertRaisesRegex(ValueError, "resource_basis_choice"):
            N.fill(F, self.intake(), choices)

    def test_code_drift_rejected_before_prepare(self):
        path = ROOT / "10_scripts/research_development_finite_allocation.py"
        original = path.read_bytes()
        try:
            path.write_bytes(original + b"\n# drift\n")
            with self.assertRaisesRegex(ValueError, "installed_source"):
                self.prepare()
        finally:
            path.write_bytes(original)
        self.assertFalse(self.out.exists())

    def test_release_hash_required(self):
        with self.assertRaisesRegex(ValueError, "release_hash"):
            N.installed(ROOT, self.release, "0" * 64)

    def test_registry_changed_after_prepare(self):
        self.prepare()
        T.put(str(F.REGISTRY), {**self.registry, "drift": True})
        with self.assertRaisesRegex(ValueError, "registry_changed"):
            N.current(ROOT, F, self.intake())

    def test_intake_waterline_may_advance_but_not_roll_back(self):
        self.prepare()
        with patch.object(F.legacy, "canonical_floor", return_value=150):
            N.current(ROOT, F, self.intake())
        with patch.object(F.legacy, "canonical_floor", return_value=100):
            with self.assertRaisesRegex(ValueError, "floor_rollback"):
                N.current(ROOT, F, self.intake())
        self.assertEqual(self.intake()["canonical_floor"], 101)

    def test_staged_code_separate_readonly_facts_no_locks_or_installed_claim(self):
        facts = ROOT / (self.prefix + "-facts")
        facts.mkdir()
        for name in ("09_configs", "11_packages", "evidence", "00_root_seed"):
            shutil.copytree(ROOT / name, facts / name)
        (facts / "10_scripts").mkdir()
        shutil.copyfile(ROOT / "10_scripts/deterministic_hypothesis_dsl.py",
                        facts / "10_scripts/deterministic_hypothesis_dsl.py")
        pointer = facts / "00_root_seed/current_root_package.json"
        value = json.loads(pointer.read_bytes())
        value["path"] = str(facts / Path(value["path"]).relative_to(ROOT))
        pointer.write_bytes(N.encoded(value))
        out = facts / "04_reports/native-input"
        out.parent.mkdir()
        guard_on = [True]
        def readonly_inputs(event, args):
            if guard_on[0] and event == "open":
                path, mode, flags = args
                if ((mode and any(c in mode for c in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024)):
                    if not isinstance(path, int) and not Path(path).resolve().is_relative_to(out):
                        raise AssertionError("INPUT_WRITE")
        sys.addaudithook(readonly_inputs)
        try:
            with patch.object(T.R, "ROOT", facts), patch.object(S, "lock", side_effect=AssertionError("NO_LOCK_WRITES")):
                argv = ["prepare_native_intake.py", "prepare", "--root", str(facts),
                    "--code-root", str(ROOT), "--out", str(out), "--release", str(self.release),
                    "--release-sha256", self.release_sha, "--evidence-index",
                    str(facts / self.index_path.relative_to(ROOT))]
                stdout = io.StringIO()
                with patch.object(sys, "argv", argv), \
                        patch.object(N.socket, "gethostname", return_value="cloud-hub-01"), redirect_stdout(stdout):
                    N.main()
                result = json.loads(stdout.getvalue())
                intake = json.loads((out / "intake.json").read_bytes())
                self.assertEqual(intake["source_identity_status"], "STAGED_NOT_INSTALLED")
                self.assertEqual(intake["code_root"], str(ROOT))
                choices_path = out / "choices.native.json"
                choices_path.write_bytes(N.encoded(self.choices()))
                capture_path, capture_sha = self.capture(choices_path.read_bytes(), result["intake"]["sha256"], out)
                with patch.object(F, "register", side_effect=AssertionError("NO_REGISTER")), \
                        patch.object(F, "material", side_effect=AssertionError("NO_INSTALLED_QUALIFICATION")), \
                        patch.object(T.V, "verify_current", side_effect=AssertionError("NO_INSTALLED_CLAIM")):
                    argv = ["prepare_native_intake.py", "pack", "--intake", str(out / "intake.json"),
                        "--intake-sha256", result["intake"]["sha256"], "--choices", str(choices_path),
                        "--capture-receipt", str(capture_path), "--capture-sha256", capture_sha]
                    stdout = io.StringIO()
                    with patch.object(sys, "argv", argv), \
                            patch.object(N.socket, "gethostname", return_value="cloud-hub-01"), redirect_stdout(stdout):
                        N.main()
                    receipt = json.loads(stdout.getvalue())
                self.assertEqual(receipt["source_identity_status"], "STAGED_NOT_INSTALLED")
                self.assertFalse(receipt["registered"])
                self.assertFalse(receipt["signed"])
                self.assertEqual((facts / F.REGISTRY).read_bytes(), self.before)
        finally:
            guard_on[0] = False

    def test_pack_computes_hashes_preserves_native_choices_and_never_registers(self):
        result = self.prepare()
        choices_path = self.out / "choices.native.json"
        choices_path.write_bytes(N.encoded(self.choices()))
        capture = self.capture(choices_path.read_bytes(), result["intake"]["sha256"])
        with patch.object(F, "register", side_effect=AssertionError("NO_REGISTRATION")) as register:
            receipt = N.pack(self.out / "intake.json", result["intake"]["sha256"], choices_path, *capture)
            register.assert_not_called()
        decision = F.object_ref(ROOT, receipt["decision"])
        resource = F.object_ref(ROOT, receipt["resource"])
        self.assertEqual(decision["resource_evidence"], receipt["resource"])
        self.assertEqual(resource["limits"]["maximum_reserved_worker_seconds"], 300)
        self.assertEqual(F.object_ref(ROOT, receipt["policy"]), decision["policy"])
        self.assertEqual(resource["limits"]["max_economic_executions"], 0)
        self.assertFalse(receipt["signed"])
        self.assertFalse(receipt["registered"])
        custody = receipt["native_capture"]
        self.assertEqual(custody["authority"], "capture_only_not_acceptance")
        self.assertEqual(custody["session_id"], "SYNTHETIC-session")
        self.assertEqual(set(custody["files"]), {"receipt", "manifest", "execution", "stdout", "stderr", "result"})
        self.assertEqual(custody["files"]["receipt"]["sha256"], capture[1])
        self.assertEqual((ROOT / F.REGISTRY).read_bytes(), self.before)
        with self.assertRaisesRegex(ValueError, "native_artifacts_already_exist"):
            N.pack(self.out / "intake.json", result["intake"]["sha256"], choices_path, *capture)

    def test_intake_hash_and_extra_choices_rejected(self):
        result = self.prepare()
        choices_path = self.out / "choices.native.json"
        choices_path.write_bytes(N.encoded(self.choices()))
        capture = self.capture(choices_path.read_bytes(), result["intake"]["sha256"])
        with self.assertRaisesRegex(ValueError, "intake_hash"):
            N.pack(self.out / "intake.json", "0" * 64, choices_path, *capture)
        choices_path.write_bytes(N.encoded({**self.choices(), "unlimited": True}))
        capture = self.capture(choices_path.read_bytes(), result["intake"]["sha256"])
        with self.assertRaisesRegex(ValueError, "choice_fields"):
            N.pack(self.out / "intake.json", result["intake"]["sha256"], choices_path, *capture)

    def test_request_final_json_only_no_model_writes_or_pack(self):
        self.prepare()
        request = (self.out / "request.draft.txt").read_text()
        self.assertIn("Output FINAL JSON ONLY", request)
        self.assertIn("do not write any artifact", request)
        self.assertIn("do not run pack", request)
        self.assertIn("do not bypass a gate", request)
        self.assertNotIn("--choices", request)
        self.assertNotIn("choices.native.json", request)
        self.assertNotIn(str(Path(N.__file__)), request)
        for name in (*N.CHOICES, *N.CAPS):
            self.assertIn('"' + name + '"', request)

    def test_capture_requires_observed_complete_native_and_result_exit0(self):
        intake_sha = self.prepare()["intake"]["sha256"]
        choices_raw = N.encoded(self.choices())
        for change in ({"raw_complete": False}, {"native_exit_code": 1}, {"native_exit_code": False},
                       {"origin": "submission"}, {"reason": "timeout"}, {"error": "rejected"}, {"wrapper_signal": 15}):
            with self.subTest(change=change):
                cap = self.capture(choices_raw, intake_sha, execution_update=change)
                with self.assertRaisesRegex(ValueError, "native_not_finished_exit0"):
                    N.native_capture(ROOT, *cap, intake_sha, choices_raw, F.MISSION)
        for change in ({"exit_code": 1}, {"exit_code": False}, {"type": "progress"}):
            cap = self.capture(choices_raw, intake_sha, result_update=change)
            with self.assertRaisesRegex(ValueError, "native_result_failed"):
                N.native_capture(ROOT, *cap, intake_sha, choices_raw, F.MISSION)

    def test_capture_binds_session_mission_source_and_intake(self):
        intake_sha = self.prepare()["intake"]["sha256"]
        choices_raw = N.encoded(self.choices())
        cap = self.capture(choices_raw, intake_sha, result_update={"session_id": "FOREIGN"})
        with self.assertRaisesRegex(ValueError, "capture_session"):
            N.native_capture(ROOT, *cap, intake_sha, choices_raw, F.MISSION)
        for key in ("task_id", "source_id", "authorization_ref"):
            cap = self.capture(choices_raw, intake_sha, binding_update={key: "FOREIGN"})
            with self.assertRaisesRegex(ValueError, "capture_intake_binding"):
                N.native_capture(ROOT, *cap, intake_sha, choices_raw, F.MISSION)

    def test_full_raw_capture_hashes_and_result_slice_are_mandatory(self):
        intake_sha = self.prepare()["intake"]["sha256"]
        choices_raw = N.encoded(self.choices())
        for name in ("manifest.json", "stdout.raw", "stderr.raw", "result.jsonl"):
            cap = self.capture(choices_raw, intake_sha)
            path = cap[0].parent / name
            path.write_bytes(path.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "capture_file_hash"):
                N.native_capture(ROOT, *cap, intake_sha, choices_raw, F.MISSION)
        cap = self.capture(choices_raw, intake_sha)
        with self.assertRaisesRegex(ValueError, "capture_hash"):
            N.native_capture(ROOT, cap[0], "0" * 64, intake_sha, choices_raw, F.MISSION)
        receipt = N.decode(cap[0].read_bytes())
        receipt["result_slice"]["stdout_byte_range"][0] += 1
        cap[0].write_bytes(N.encoded(receipt))
        with self.assertRaisesRegex(ValueError, "capture_result_slice"):
            N.native_capture(ROOT, cap[0], N.sha(cap[0].read_bytes()), intake_sha, choices_raw, F.MISSION)

    def test_choices_must_be_exact_final_bytes_no_reformat_or_fence_stripping(self):
        intake_sha = self.prepare()["intake"]["sha256"]
        choices_raw = N.encoded(self.choices())
        cap = self.capture(choices_raw, intake_sha)
        with self.assertRaisesRegex(ValueError, "choices_not_exact_native_final"):
            N.native_capture(ROOT, *cap, intake_sha, choices_raw.rstrip(), F.MISSION)
        fenced = b"```json\n" + choices_raw + b"```\n"
        cap = self.capture(fenced, intake_sha)
        with self.assertRaises(json.JSONDecodeError):
            N.native_capture(ROOT, *cap, intake_sha, fenced, F.MISSION)
        with self.assertRaisesRegex(ValueError, "choices_not_exact_native_final"):
            N.native_capture(ROOT, *cap, intake_sha, choices_raw, F.MISSION)

    def test_capture_failure_before_outputs_and_midpack_drift_no_receipt(self):
        intake_sha = self.prepare()["intake"]["sha256"]
        path = self.out / "choices.native.json"
        path.write_bytes(N.encoded(self.choices()))
        cap = self.capture(path.read_bytes(), intake_sha, execution_update={"native_exit_code": 1})
        with self.assertRaisesRegex(ValueError, "native_not_finished_exit0"):
            N.pack(self.out / "intake.json", intake_sha, path, *cap)
        self.assertFalse((self.out / "native").exists())
        cap = self.capture(path.read_bytes(), intake_sha)
        original = N.current
        calls = []
        def drift(*args):
            original(*args)
            calls.append(True)
            if len(calls) == 2:
                (cap[0].parent / "stderr.raw").write_bytes(b"CHANGED")
        with patch.object(N, "current", side_effect=drift):
            with self.assertRaisesRegex(ValueError, "capture_changed"):
                N.pack(self.out / "intake.json", intake_sha, path, *cap)
        self.assertFalse((self.out / "native/packing-receipt.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
