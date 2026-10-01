"""Adversarial boundary tests; adapter doubles do NOT qualify accepted R9/F.

Actual historical invocation JSON is read as inert data for argv comparisons.
All writes/capture outputs are disposable fixtures. Native execution is mocked.
"""
import contextlib
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest import mock

import settlement_relay as R
import settlement_runner as S
from test_settlement_relay import OfflineCase, SimulatedCrash


class NativeContracts(OfflineCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(R, 'STATE', S.PROTECTED_STATE))
        (self.root / R.STATE).mkdir(parents=True, mode=0o700)
        self.folder = self.root / "04_reports/native"
        self.run_id = "fixture-event-gov"
        self.authorization = "intake-sha256:" + "a" * 64
        self.request = "fixture request only"
        old = str(self.root / "04_reports/old")
        self.args = [
            "systemd-run", "--unit=fixture-old", "--property=ProtectSystem=strict",
            "--property=ProtectHome=yes", "--property=RuntimeMaxSec=320",
            "--property=ReadWritePaths=" + old, "/usr/bin/env", "-u", "HERMES_YOLO",
            "-u", "HERMES_ACCEPT_HOOKS", "fixture-capture-never-executed", "run",
            "--state-dir", old + "/capture", "--task-id", "fixture-task",
            "--source-id", "fixture-source", "--run-id", "fixture-old",
            "--attempt-id", "fixture-old-attempt", "--authorization-ref", "fixture-old-auth",
            "--timeout", "280", "--", "fixture-hermes-never-executed", "chat",
            "--max-turns", "10", "--run-budget", "240", "--query-file", old + "/request.txt",
        ]
        self.template = self.write("inputs/invocation.json", {"args": self.args})
        self.subprocess = self.enterContext(mock.patch.object(S.subprocess, "run"))
        self.subprocess.side_effect = self.submit
        self.enterContext(mock.patch.object(S.time, "sleep", side_effect=AssertionError("unexpected wait")))

    def capture(self, binding=None, text='{"allocate":false}', folder=None):
        folder = folder or self.folder
        attempt = folder / "capture" / self.run_id / "event-bound-first-attempt"
        template = self.read(self.template["path"])["args"]
        expected = {"task_id": template[template.index("--task-id") + 1],
                    "source_id": template[template.index("--source-id") + 1],
                    "run_id": self.run_id, "attempt_id": "event-bound-first-attempt",
                    "authorization_ref": self.authorization}
        binding = expected if binding is None else binding
        result = {"type": "result", "exit_code": 0, "session_id": "fixture-session", "text": text}
        ref = self.write(attempt / "result.json", result)
        result_raw = (attempt / "result.json").read_bytes()
        stdout = self.write(attempt / "stdout.raw", result_raw)
        stderr = self.write(attempt / "stderr.raw", b"")
        manifest = self.write(attempt / "manifest.json", {"schema": "native-run/v1", "mode": "run",
                              "binding": binding, "expected_session_id": None})
        execution = {"native_exit_code": 0, "raw_complete": True, "origin": "observed_process",
                     "reason": "exited", "error": None, "wrapper_signal": None}
        self.write(attempt / "execution.json", execution)
        receipt = {
            "schema": "native-run/v1", "authority": "capture_only_not_acceptance",
            "session_id": "fixture-session", "result_available": True,
            "execution": execution, "binding": binding, "manifest_sha256": manifest["sha256"],
            "raw": {"stdout": {"file": "stdout.raw", "sha256": stdout["sha256"],
                               "bytes": len(result_raw), "issues": []},
                    "stderr": {"file": "stderr.raw", "sha256": stderr["sha256"], "bytes": 0, "issues": []}},
            "result_slice": {"file": "result.json", "sha256": ref["sha256"],
                             "bytes": len(result_raw), "stdout_byte_range": [0, len(result_raw)]},
        }
        self.write(attempt / "receipt.json", receipt)
        return attempt / "receipt.json"

    def submit(self, args, **kwargs):
        self.assertEqual(args[0], "systemd-run")
        self.capture()
        return subprocess.CompletedProcess(args, 0, "", "")

    def invoke(self):
        return S.native(self.root, self.folder, self.template, self.request,
                        self.authorization, self.run_id, control_dir=self.control_dir())

    def control_dir(self):
        directory = self.root / R.STATE / R.sha(str(self.folder).encode())
        if not (directory / 'config.json').exists():
            ref = self.write(directory / 'config.json', {'expires_at': '2100-01-01T00:00:00+00:00'})
            self.write(directory / 'received.json', {'config_sha256': ref['sha256']})
        return directory

    def test_expired_frozen_window_blocks_first_governance_and_acceptor_submission(self):
        for suffix in ('-gov', '-qual'):
            with self.subTest(role=suffix):
                self.folder = self.root / '04_reports' / suffix[1:]
                self.run_id = 'fixture-event' + suffix
                directory = self.control_dir()
                ref = self.write(directory / 'config.json', {'expires_at': '2000-01-01T00:00:00+00:00'})
                self.write(directory / 'received.json', {'config_sha256': ref['sha256']})
                with self.assertRaises(S.RecoveryPending) as raised:
                    self.invoke()
                self.assertEqual(raised.exception.status, 'RECEIVER_WINDOW_EXPIRED_NO_NEW_NATIVE')
                self.assertEqual(list(directory.glob('native-attempts/*/launch-intent.json')), [])
        self.subprocess.assert_not_called()

    def test_deadline_crossed_while_fsyncing_intent_still_prevents_submission(self):
        directory = self.control_dir()
        deadline = datetime(2030, 1, 1, 0, 1, tzinfo=timezone.utc)
        ref = self.write(directory / 'config.json', {'expires_at': deadline.isoformat()})
        self.write(directory / 'received.json', {'config_sha256': ref['sha256']})
        clock = [deadline - timedelta(seconds=1)]

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock[0]

        freeze = R.freeze

        def crossed(path, value):
            freeze(path, value)
            if path.name == 'launch-intent.json':
                clock[0] = deadline

        with mock.patch.object(S, 'datetime', Clock), mock.patch.object(R, 'freeze', side_effect=crossed):
            with self.assertRaises(S.RecoveryPending):
                self.invoke()
        self.subprocess.assert_not_called()
        self.assertEqual(self.read(directory / 'config.json')['expires_at'], deadline.isoformat())

    def test_reentry_consumes_capture_without_second_paid_launch(self):
        first = self.invoke()
        second = self.invoke()
        self.assertEqual(first, second)
        self.assertEqual(self.subprocess.call_count, 1)

    def test_request_mutation_after_intent_cannot_relaunch(self):
        self.invoke()
        self.request = "changed request"
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertEqual(self.subprocess.call_count, 1)

    def test_changed_authorization_cannot_reuse_previous_capture(self):
        self.invoke()
        self.authorization = "intake-sha256:" + "b" * 64
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertEqual(self.subprocess.call_count, 1)

    def test_capture_binding_rejects_wrong_task_source_run_attempt_and_authorization(self):
        for field in ("task_id", "source_id", "run_id", "attempt_id", "authorization_ref"):
            with self.subTest(field=field):
                self.folder = self.root / "04_reports" / field

                def wrong(args, **kwargs):
                    path = self.capture()
                    value = self.read(path)
                    value["binding"][field] = "other-identity"
                    self.write(path, value)
                    return subprocess.CompletedProcess(args, 0, "", "")

                self.subprocess.side_effect = wrong
                with self.assertRaises(ValueError, msg="foreign " + field + " was trusted"):
                    self.invoke()

    def test_result_content_mutation_is_detected_by_pinned_hash(self):
        def changed(args, **kwargs):
            path = self.capture()
            result = self.read(path.parent / "result.json")
            result["text"] = '{"allocate":true}'
            self.write(path.parent / "result.json", result)
            return subprocess.CompletedProcess(args, 0, "", "")

        self.subprocess.side_effect = changed
        with self.assertRaises(ValueError):
            self.invoke()

    def test_result_slice_cannot_escape_capture_directory(self):
        def escaped(args, **kwargs):
            path = self.capture()
            outside = self.write("04_reports/unrelated-result.json", {
                "exit_code": 0, "session_id": "fixture-session", "text": "foreign"})
            value = self.read(path)
            value["result_slice"] = {"file": str(self.root / outside["path"]),
                                     "sha256": outside["sha256"]}
            self.write(path, value)
            return subprocess.CompletedProcess(args, 0, "", "")

        self.subprocess.side_effect = escaped
        with self.assertRaises(ValueError):
            self.invoke()

    def test_session_mismatch_is_rejected(self):
        def mismatch(args, **kwargs):
            path = self.capture()
            value = self.read(path)
            value["session_id"] = "different-session"
            self.write(path, value)
            return subprocess.CompletedProcess(args, 0, "", "")

        self.subprocess.side_effect = mismatch
        with self.assertRaisesRegex(ValueError, "native_result_identity"):
            self.invoke()

    def test_ambiguous_capture_is_rejected(self):
        def ambiguous(args, **kwargs):
            path = self.capture()
            self.write(path.parent.parent / "other/receipt.json", self.read(path))
            return subprocess.CompletedProcess(args, 0, "", "")

        self.subprocess.side_effect = ambiguous
        with self.assertRaisesRegex(ValueError, "ambiguous_native_receipt"):
            self.invoke()

    def test_malformed_result_does_not_trigger_paid_retry(self):
        def malformed(args, **kwargs):
            path = self.capture()
            self.write(path.parent / "result.json", b"{")
            self.write(path.parent / "stdout.raw", b"{")
            value = self.read(path)
            value["raw"]["stdout"].update(sha256=R.sha(b"{"), bytes=1)
            value["result_slice"].update(sha256=R.sha(b"{"), bytes=1, stdout_byte_range=[0, 1])
            self.write(path, value)
            return subprocess.CompletedProcess(args, 0, "", "")

        self.subprocess.side_effect = malformed
        for _ in range(2):
            with self.assertRaises(ValueError):
                self.invoke()
        self.assertEqual(self.subprocess.call_count, 1)

    def test_crash_after_native_launch_reuses_finished_capture(self):
        def crash(args, **kwargs):
            self.capture()
            raise SimulatedCrash()

        self.subprocess.side_effect = crash
        with self.assertRaises(SimulatedCrash):
            self.invoke()
        self.invoke()
        self.assertEqual(self.subprocess.call_count, 1)

    def test_submission_timeout_with_late_capture_reuses_protected_attempt(self):
        def timeout(args, **kwargs):
            self.capture()
            raise subprocess.TimeoutExpired(args, 20)

        self.subprocess.side_effect = timeout
        with self.assertRaises(S.RecoveryPending) as raised:
            self.invoke()
        self.assertEqual(raised.exception.status, 'NATIVE_SUBMISSION_UNKNOWN')
        self.assertTrue((self.control_dir() / 'native-attempts/governance/launch-intent.json').exists())
        self.assertFalse((self.folder / 'launch-intent.json').exists())
        _, final = self.invoke()
        self.assertEqual(json.loads(final), {'allocate': False})
        self.assertEqual(self.subprocess.call_count, 1)

    def test_unknown_submission_without_capture_queries_only_existing_unit(self):
        self.subprocess.side_effect = subprocess.TimeoutExpired('fixture-systemd-run', 20)
        with self.assertRaises(S.RecoveryPending):
            self.invoke()
        self.subprocess.side_effect = None
        self.subprocess.return_value = subprocess.CompletedProcess([], 1, '', 'query unavailable')
        with self.assertRaises(S.RecoveryPending) as raised:
            self.invoke()
        self.assertEqual(raised.exception.status, 'NATIVE_OUTCOME_UNKNOWN')
        commands = [c.args[0][0] for c in self.subprocess.call_args_list]
        self.assertEqual(commands, ['systemd-run', 'systemctl'])

    def test_deleting_writable_report_cannot_reset_paid_attempt(self):
        self.invoke()
        shutil.rmtree(self.folder)
        self.subprocess.side_effect = None
        self.subprocess.return_value = subprocess.CompletedProcess([], 0, 'inactive\n', '')
        with self.assertRaises(S.RecoveryPending):
            self.invoke()
        self.assertEqual([c.args[0][0] for c in self.subprocess.call_args_list], ['systemd-run', 'systemctl'])

    def test_self_consistent_replacement_capture_cannot_change_protected_result(self):
        self.invoke()
        self.capture(text='{"allocate":true}')
        with self.assertRaisesRegex(ValueError, 'immutable_conflict'):
            self.invoke()
        self.assertEqual(self.subprocess.call_count, 1)

    def test_missing_or_writable_control_directory_never_launches(self):
        for control in (None, self.folder / 'control'):
            with self.subTest(control=control):
                with self.assertRaises(ValueError):
                    S.native(self.root, self.folder, self.template, self.request,
                             self.authorization, self.run_id, control_dir=control)
        self.subprocess.assert_not_called()

    def test_protected_state_with_permissive_mode_never_launches(self):
        (self.root / R.STATE).chmod(0o755)
        with self.assertRaisesRegex(ValueError, 'protected_receiver_state_mode'):
            self.invoke()
        self.subprocess.assert_not_called()

    def test_crash_before_native_submission_does_not_blindly_retry_paid_call(self):
        freeze = R.freeze

        def crash(path, value):
            freeze(path, value)
            if path.name == "launch-intent.json":
                raise SimulatedCrash()

        with mock.patch.object(R, "freeze", side_effect=crash):
            with self.assertRaises(SimulatedCrash):
                self.invoke()
        self.subprocess.assert_not_called()
        self.subprocess.side_effect = None
        self.subprocess.return_value = subprocess.CompletedProcess([], 0, "inactive\n", "")
        with self.assertRaisesRegex(S.RecoveryPending, "native_missing_receipt"):
            self.invoke()
        self.assertEqual(self.subprocess.call_args.args[0][0], "systemctl")

    def test_permission_names_without_env_unset_semantics_are_rejected(self):
        self.args = [x for x in self.args if x != "-u"]
        self.template = self.write("inputs/invocation.json", {"args": self.args})
        with self.assertRaises(ValueError):
            self.invoke()
        self.subprocess.assert_not_called()

    def test_permission_unsets_cannot_be_reenabled_by_later_assignment(self):
        for name in ("HERMES_YOLO", "HERMES_ACCEPT_HOOKS"):
            with self.subTest(name=name):
                self.template = self.write("inputs/invocation.json", {"args": self.args + [name + "=1"]})
                with self.assertRaisesRegex(ValueError, "original_native_permissions"):
                    self.invoke()
        self.subprocess.assert_not_called()

    def test_duplicate_binding_flag_is_rejected_before_launch(self):
        self.args.insert(self.args.index("--"), "--task-id")
        self.args.insert(self.args.index("--"), "second-task")
        self.template = self.write("inputs/invocation.json", {"args": self.args})
        with self.assertRaisesRegex(ValueError, "native_binding_argument"):
            self.invoke()
        self.subprocess.assert_not_called()

    def test_manifest_binding_must_agree_with_receipt(self):
        def wrong_manifest(args, **kwargs):
            path = self.capture()
            manifest = self.read(path.parent / "manifest.json")
            manifest["binding"]["run_id"] = "foreign-run"
            ref = self.write(path.parent / "manifest.json", manifest)
            value = self.read(path)
            value["manifest_sha256"] = ref["sha256"]
            self.write(path, value)
            return subprocess.CompletedProcess(args, 0, "", "")

        self.subprocess.side_effect = wrong_manifest
        with self.assertRaisesRegex(ValueError, "native_manifest_binding"):
            self.invoke()

    def test_rehashed_result_still_must_match_original_stdout_slice(self):
        def rewritten(args, **kwargs):
            path = self.capture()
            result = self.read(path.parent / "result.json")
            result["text"] = '{"allocate":true}'
            ref = self.write(path.parent / "result.json", result)
            value = self.read(path)
            value["result_slice"].update(sha256=ref["sha256"], bytes=(path.parent / "result.json").stat().st_size)
            self.write(path, value)
            return subprocess.CompletedProcess(args, 0, "", "")

        self.subprocess.side_effect = rewritten
        with self.assertRaisesRegex(ValueError, "native_result_slice"):
            self.invoke()

    def test_result_parent_traversal_and_symlink_are_rejected(self):
        for filename in ("../result.json", "linked.json"):
            with self.subTest(filename=filename):
                self.folder = self.root / "04_reports" / ("traversal" if "/" in filename else "symlink")

                def escaped(args, **kwargs):
                    path = self.capture()
                    value = self.read(path)
                    if filename == "linked.json":
                        (path.parent / filename).symlink_to(path.parent / "result.json")
                    value["result_slice"]["file"] = filename
                    self.write(path, value)
                    return subprocess.CompletedProcess(args, 0, "", "")

                self.subprocess.side_effect = escaped
                with self.assertRaises(ValueError):
                    self.invoke()

    def test_boolean_exit_status_is_not_native_success(self):
        def boolean_exit(args, **kwargs):
            path = self.capture()
            value = self.read(path)
            value["execution"]["native_exit_code"] = False
            self.write(path.parent / "execution.json", value["execution"])
            self.write(path, value)
            return subprocess.CompletedProcess(args, 0, "", "")

        self.subprocess.side_effect = boolean_exit
        with self.assertRaisesRegex(ValueError, "native_failure_preserved"):
            self.invoke()

    def test_result_byte_count_and_raw_stream_mutations_fail_closed(self):
        for mutation in ("bytes", "stdout", "stderr", "manifest", "execution"):
            with self.subTest(mutation=mutation):
                self.folder = self.root / "04_reports" / mutation

                def corrupted(args, **kwargs):
                    path = self.capture()
                    value = self.read(path)
                    if mutation == "bytes":
                        value["result_slice"]["bytes"] += 1
                        self.write(path, value)
                    elif mutation in ("stdout", "stderr"):
                        self.write(path.parent / (mutation + ".raw"), b"mutated")
                    elif mutation == "manifest":
                        self.write(path.parent / "manifest.json", {})
                    else:
                        self.write(path.parent / "execution.json", {})
                    return subprocess.CompletedProcess(args, 0, "", "")

                self.subprocess.side_effect = corrupted
                with self.assertRaises(ValueError):
                    self.invoke()

    def test_real_old_governance_and_acceptor_permissions_reach_submitted_argv(self):
        base = Path(__file__).resolve().parent.parent
        paths = [base / "actual-hub-run03/installed-finite-intake-r1/invocation.json",
                 base / "deploy-versioned-r1/qualification-integration-r1/r6-invocation.json",
                 base / "actual-accepted-registration-r1/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909"
                 / "g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/qualification-integration-r1"
                 / "runs/main-r9-accept-20260929-01/acceptor/invocation.json"]
        for i, path in enumerate(paths):
            with self.subTest(template=path.name, role=i):
                old_args = json.loads(path.read_bytes())["args"]
                self.folder = self.root / "04_reports" / ("historical-" + str(i))
                self.template = self.write("inputs/historical.json", {"args": old_args})
                self.invoke()
                actual = self.subprocess.call_args.args[0]
                old_folder = str(Path(old_args[old_args.index("--query-file") + 1]).parent)
                old_unit = next(a.split("=", 1)[1] for a in old_args if a.startswith("--unit="))
                expected = [a.replace(old_folder, str(self.folder)).replace(old_unit, "qf-native-" + self.run_id)
                            for a in old_args]
                expected.insert(expected.index('/usr/bin/env'),
                                '--property=ReadOnlyPaths=' + str(self.root / S.PROTECTED_STATE))
                replacements = {"--query-file": str(self.folder / "request.txt"),
                    "--state-dir": str(self.folder / "capture"), "--run-id": self.run_id,
                    "--attempt-id": "event-bound-first-attempt", "--authorization-ref": self.authorization}
                for key, value in replacements.items():
                    expected[expected.index(key) + 1] = value
                self.assertEqual(actual, expected)
                for name in ("HERMES_YOLO", "HERMES_ACCEPT_HOOKS"):
                    self.assertEqual(actual[actual.index(name) - 1], "-u")
                self.assertIn("--property=ProtectSystem=strict", actual)
                self.assertIn("--property=ProtectHome=yes", actual)
                for flag in ("--provider", "--model", "--toolsets", "--max-turns", "--run-budget", "--timeout"):
                    self.assertEqual(actual[actual.index(flag) + 1], old_args[old_args.index(flag) + 1])


class ProcessContracts(OfflineCase):
    """Orchestration boundary only: no mocked result constitutes acceptance."""
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(R, 'STATE', S.PROTECTED_STATE))
        (self.root / R.STATE).mkdir(parents=True, mode=0o700)
        self.fixture()
        self.event = R.event(self.root)
        self.event_path = self.event_dir() / "event.json"
        self.write(self.event_path, self.event)
        self.config.update({"reports": "04_reports/settlement",
            "intake_helper": self.write("inputs/intake.py", b"# inert\n"),
            "qualification_adapter": self.write("inputs/adapter.py", b"# inert\n"),
            "evidence_index": self.write("inputs/evidence.json", {"sources": []}),
            "release": self.write("inputs/release.json", {}),
            "engineering_manifest": self.write("inputs/engineering.json", {"scope": "fixture"}),
            "research_feedback": self.write("inputs/feedback.txt", b"fixture evidence only\n"),
            "governance_invocation": self.write("inputs/governance.json", {"args": []}),
            "acceptor_invocation": self.write("inputs/acceptor.json", {"args": []})})
        self.save_config()
        self.report = self.root / self.config["reports"] / self.event["event_id"]
        self.prep = mock.Mock()
        self.prep.prepare.side_effect = self.prepare
        self.prep.installed.return_value = (object(), {})
        self.prep.pack.side_effect = self.pack
        self.adapter = mock.Mock()
        self.adapter.prepare.side_effect = self.qualify
        self.adapter.register.return_value = {"status": "REGISTERED_READ_BACK_NOT_ACCEPTANCE", "registry_mutated": True}
        self.modules = self.enterContext(mock.patch.object(S, "module", side_effect=self.module))
        self.real_native = S.native
        self.native = self.enterContext(mock.patch.object(S, "native", side_effect=self.native_result))
        self.governance_text = '{"allocate":false}'
        self.review_text = json.dumps({"signature_path": str(self.root / "15_hub_acceptance/fixture.json"),
                                       "registry_event_id": "fixture-original-registry-event"})
        self.write("15_hub_acceptance/fixture.json", {"fixture_only": True})
        self.reconcile()

    def module(self, root, ref, name):
        return self.prep if name == "accepted_intake" else self.adapter

    def prepare(self, root, out, *args):
        self.write(out / "intake.json", {"predecessor_policy": self.event["policy"]})
        self.write(out / "request.draft.txt", b"Decide caps from cited evidence, or abstain.\n")

    def pack(self, intake, *args):
        self.write(intake.parent / "native/packing-receipt.json", {"status": "PACKED_NOT_ACCEPTANCE"})

    def qualify(self, root, folder, *args):
        self.write(folder / "manifest.json", {"scope": "fixture-only"})
        self.write(folder / "request.txt", b"Original signer must independently qualify.\n")

    def native_result(self, root, folder, *args, **kwargs):
        path = folder / "capture/run/attempt/receipt.json"
        self.write(path, {"fixture_only": True})
        return path, self.governance_text if folder.name == "governance" else self.review_text

    def process(self):
        return S.process(self.root, self.event_path, self.config)

    def main(self):
        output = io.StringIO()
        with mock.patch.object(R, "ROOT", self.root), mock.patch.object(sys, "argv", [
                "settlement_runner.py", "--event", str(self.event_path),
                "--config", str(self.event_path.parent / "config.json")]), contextlib.redirect_stdout(output):
            S.main()
        return json.loads(output.getvalue())

    def assert_no_native(self):
        try:
            self.process()
        except (ValueError, KeyError, TypeError):
            pass
        self.native.assert_not_called()
        self.adapter.register.assert_not_called()

    def test_expired_receiver_revalidated_at_runner_boundary(self):
        self.config["expires_at"] = "2000-01-01T00:00:00+00:00"
        self.assert_no_native()

    def test_disabled_receiver_revalidated_at_runner_boundary(self):
        self.config["enabled"] = False
        self.assert_no_native()

    def test_removed_predecessor_delegation_revalidated_at_runner_boundary(self):
        self.config["eligible_predecessors"] = []
        self.assert_no_native()

    def test_main_cannot_launch_native_without_receiver_intent(self):
        (self.event_path.parent / "launch-intent.json").unlink()
        self.main()
        self.native.assert_not_called()

    def test_main_rejects_config_mutation_after_relay_receipt(self):
        self.config["authorization"] = "changed-after-relay-receipt"
        self.write(self.event_path.parent / "config.json", self.config)
        self.main()
        self.native.assert_not_called()

    def test_changed_pinned_input_revalidated_at_runner_boundary(self):
        self.write(self.config["pinned_inputs"][0]["path"], b"mutated")
        self.assert_no_native()

    def test_new_registered_policy_blocks_old_event_before_native(self):
        self.write("09_configs/research_programs_v1.json", {"development_supply": {"enabled": False}})
        with self.assertRaisesRegex(ValueError, "settlement_changed"):
            self.process()
        self.native.assert_not_called()

    def test_changed_intake_predecessor_blocks_native(self):
        self.prepare(self.root, self.report / "intake")
        self.write(self.report / "intake/intake.json", {"predecessor_policy": {"path": "foreign", "sha256": "0" * 64}})
        with self.assertRaisesRegex(ValueError, "event_intake_binding"):
            self.process()
        self.native.assert_not_called()

    def test_current_state_failure_blocks_native(self):
        self.prep.current.side_effect = ValueError("fixture registry CAS changed")
        with self.assertRaises(ValueError):
            self.process()
        self.native.assert_not_called()

    def test_explicit_abstention_does_not_pack_or_register(self):
        result = self.process()
        self.assertEqual(result["status"], "GOVERNANCE_WITHHELD")
        self.assertFalse(result["allocation"])
        self.assertEqual(self.native.call_count, 1)
        self.prep.pack.assert_not_called()
        self.adapter.register.assert_not_called()

    def test_malformed_final_is_preserved_without_paid_retry(self):
        self.governance_text = '{"allocate":true,"allocate":false}'
        result = self.main()
        self.assertEqual(result["status"], "FAILURE_PRESERVED_NO_MODEL_RETRY")
        self.assertEqual(self.main(), result)
        self.assertEqual(self.native.call_count, 1)
        self.adapter.register.assert_not_called()

    def test_single_pass_final_cannot_register(self):
        self.governance_text = '{"allocate":true}'
        self.review_text = '{"verdict":"PASS"}'
        with self.assertRaisesRegex(ValueError, "independent_final_fields"):
            self.process()
        self.adapter.register.assert_not_called()

    def test_original_adapter_failure_is_not_self_accepted(self):
        self.governance_text = '{"allocate":true}'
        self.adapter.register.side_effect = ValueError("original signer refused")
        with self.assertRaisesRegex(S.RecoveryPending, "original signer refused"):
            self.process()

    def test_registration_replay_after_pointer_advance_uses_no_native_call(self):
        self.governance_text = '{"allocate":true}'
        first = self.process()
        self.native.reset_mock()
        self.write("09_configs/research_programs_v1.json", {"development_supply": {"enabled": False}})
        self.config["expires_at"] = "2000-01-01T00:00:00+00:00"
        self.adapter.register.return_value = {"status": "REGISTERED_READ_BACK_NOT_ACCEPTANCE",
                                              "registry_mutated": False, "replay": True}
        second = self.process()
        self.assertEqual(first, second)
        self.native.assert_not_called()

    def test_registration_result_must_not_promote_rejected_adapter_response(self):
        self.governance_text = '{"allocate":true}'
        self.adapter.register.return_value = {"status": "REJECTED", "registry_mutated": False}
        try:
            result = self.process()
        except (ValueError, S.RecoveryPending):
            return
        self.assertNotEqual(result["status"], "REGISTERED_AWAITING_ORIGINAL_OBSERVER")

    def test_success_calls_original_adapter_but_does_not_claim_economic_execution(self):
        self.governance_text = '{"allocate":true}'
        result = self.process()
        self.prep.current.assert_called_once()
        self.prep.pack.assert_called_once()
        self.assertEqual(self.native.call_count, 2)
        self.adapter.register.assert_called_once_with(self.root, self.report / "qualification/manifest.json",
            self.root / "15_hub_acceptance/fixture.json", "fixture-original-registry-event")
        self.assertFalse(result["economic_result"])
        self.assertFalse(result["autonomous_research_execution_proven"])

    def test_runner_does_not_insert_research_budget_quantities_into_choices(self):
        self.governance_text = '{"allocate":true,"caps":{"max_proposals":3}}'
        self.process()
        self.assertEqual((self.report / "intake/choices.json").read_bytes(), self.governance_text.encode())

    def test_original_packer_accepts_runner_artifact_locations(self):
        self.governance_text = '{"allocate":true}'
        self.process()
        intake, _, choices, receipt, receipt_sha = self.prep.pack.call_args.args
        source = Path(__file__).resolve().parent.parent / "allocation-integration-r1/prepare_native_intake.py"
        spec = importlib.util.spec_from_file_location("independent_original_intake", source)
        original = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(original)
        # Exercise the real pre-import path guard, not the installed runtime/F.
        self.write(intake, {"not_authority": True, "schema_version": "finite_native_intake_v1",
            "helper_sha256": R.sha(source.read_bytes()), "root": str(self.root),
            "source_identity_status": "INSTALLED_BYTES_VERIFIED",
            "release": {"path": str(self.root / "inputs/release.json"), "sha256": "0" * 64}})

        class ReachedInstalledBoundary(Exception):
            pass

        with mock.patch.object(original, "installed", side_effect=ReachedInstalledBoundary):
            with self.assertRaises(ReachedInstalledBoundary,
                                   msg="runner paths fail original packer before installed-code validation"):
                original.pack(intake, R.sha(intake.read_bytes()), choices, receipt, receipt_sha)

    def test_late_capture_can_be_resumed_without_another_model_attempt(self):
        self.native.side_effect = S.RecoveryPending("AWAITING_EXISTING_NATIVE_RECEIPT",
                                                   "native_still_running_observe_existing_unit")
        first = self.main()
        self.assertEqual(first["status"], "AWAITING_EXISTING_NATIVE_RECEIPT")
        self.assertFalse((self.event_path.parent / "completion.json").exists())
        self.assertEqual(len(list(self.event_path.parent.glob("observation-*.json"))), 1)
        self.native.side_effect = self.native_result
        second = self.main()
        self.assertEqual(second["status"], "GOVERNANCE_WITHHELD")

    def test_postcommit_exception_is_pending_then_replays_same_registration_without_native(self):
        self.governance_text = '{"allocate":true}'
        committed = []

        def committed_then_error(*args):
            committed.append(args)
            self.write('fixture-committed.json', {'registered': True})
            raise OSError('fsync after original register committed')

        self.adapter.register.side_effect = committed_then_error
        first = self.main()
        self.assertEqual(first['status'], 'REGISTRATION_OUTCOME_UNKNOWN')
        self.assertNotIn('allocation', first)
        self.assertFalse((self.event_path.parent / 'completion.json').exists())
        self.assertTrue((self.event_path.parent / 'registration-intent.json').exists())
        self.native.reset_mock()
        self.adapter.register.side_effect = None
        self.adapter.register.return_value = {'status': 'REGISTERED_READ_BACK_NOT_ACCEPTANCE',
                                              'replay': True, 'registry_mutated': False}
        self.write('09_configs/research_programs_v1.json', {'development_supply': {'enabled': False}})
        second = self.main()
        self.assertEqual(second['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        self.assertEqual(self.adapter.register.call_args.args, committed[0])
        self.assertEqual(self.adapter.register.call_count, 2)
        self.native.assert_not_called()

    def test_postregister_readback_valueerror_is_not_a_definitive_rejection(self):
        self.governance_text = '{"allocate":true}'
        self.adapter.register.side_effect = ValueError('acceptance_changed_after_commit')
        result = self.main()
        self.assertEqual(result['status'], 'REGISTRATION_OUTCOME_UNKNOWN')
        self.assertNotIn('allocation', result)
        self.assertFalse((self.event_path.parent / 'completion.json').exists())

    def test_postregister_report_fsync_failure_reuses_original_registration(self):
        self.governance_text = '{"allocate":true}'
        freeze = R.freeze

        def fail_after_write(path, value):
            freeze(path, value)
            if path == self.report / 'registration-result.json':
                raise OSError('report directory fsync failed after write')

        with mock.patch.object(R, 'freeze', side_effect=fail_after_write):
            first = self.main()
        self.assertEqual(first['status'], 'REGISTRATION_OUTCOME_UNKNOWN')
        self.assertNotIn('allocation', first)
        self.assertFalse((self.event_path.parent / 'completion.json').exists())
        self.native.reset_mock()
        self.assertEqual(self.main()['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        self.native.assert_not_called()
        self.assertEqual(self.adapter.register.call_count, 2)

    def test_registration_recovery_rejects_mutated_same_path_inputs(self):
        self.governance_text = '{"allocate":true}'
        self.adapter.register.side_effect = OSError('outcome unknown')
        self.assertEqual(self.main()['status'], 'REGISTRATION_OUTCOME_UNKNOWN')
        self.native.reset_mock()
        self.adapter.register.side_effect = None
        for path in (self.report / 'qualification/manifest.json', self.root / '15_hub_acceptance/fixture.json',
                     self.report / 'independent-final.txt'):
            with self.subTest(path=path.name):
                before = path.read_bytes()
                self.write(path, b'{"mutated":true}\n')
                result = self.main()
                self.assertEqual(result['status'], 'REGISTRATION_OUTCOME_UNKNOWN')
                self.assertNotIn('allocation', result)
                self.assertFalse((self.event_path.parent / 'completion.json').exists())
                self.write(path, before)
        self.native.assert_not_called()
        self.assertEqual(self.adapter.register.call_count, 1)

    def test_native_submission_unknown_main_never_writes_terminal_completion(self):
        self.native.side_effect = S.RecoveryPending('NATIVE_SUBMISSION_UNKNOWN', 'fixture timeout')
        result = self.main()
        self.assertEqual(result['status'], 'NATIVE_SUBMISSION_UNKNOWN')
        self.assertNotIn('allocation', result)
        self.assertFalse((self.event_path.parent / 'completion.json').exists())
        self.adapter.register.assert_not_called()

    def test_process_passes_same_protected_event_control_to_both_native_roles(self):
        self.governance_text = '{"allocate":true}'
        self.process()
        self.assertEqual(self.native.call_count, 2)
        for call in self.native.call_args_list:
            self.assertEqual(call.kwargs['control_dir'], self.event_path.parent)

    def expiry_fixture(self):
        """Real native custody reader with inert argv; only the subprocess boundary is doubled."""
        self.deadline = datetime(2030, 1, 1, 0, 1, tzinfo=timezone.utc)
        self.clock = self.deadline - timedelta(seconds=1)
        case = self

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return case.clock

        self.enterContext(mock.patch.object(S, 'datetime', Clock))
        self.enterContext(mock.patch.object(R, 'datetime', Clock))
        old = str(self.root / '04_reports/original')
        template = ['systemd-run', '--unit=fixture-old', '--property=ProtectSystem=strict',
                    '--property=ProtectHome=yes', '/usr/bin/env', '-u', 'HERMES_YOLO',
                    '-u', 'HERMES_ACCEPT_HOOKS', 'fixture-capture', 'run', '--task-id', 'fixture-task',
                    '--source-id', 'fixture-source', '--run-id', 'fixture-run', '--attempt-id', 'fixture-attempt',
                    '--authorization-ref', 'fixture-auth', '--state-dir', old + '/capture', '--',
                    'fixture-hermes', '--query-file', old + '/request.txt', '--max-turns', '8']
        self.config['expires_at'] = self.deadline.isoformat()
        for role, key in (('governance', 'governance_invocation'), ('acceptor', 'acceptor_invocation')):
            self.config[key] = self.write('inputs/' + role + '-expiry.json', {'args': template})
        self.save_config()
        ref = self.write(self.event_path.parent / 'config.json', R.encoded(self.config))
        received = self.read(self.event_path.parent / 'received.json')
        received['config_sha256'] = ref['sha256']
        self.write(self.event_path.parent / 'received.json', received)
        self.frozen_config = (self.event_path.parent / 'config.json').read_bytes()
        self.native.side_effect = self.real_native
        self.native_subprocess = self.enterContext(mock.patch.object(S.subprocess, 'run'))

    def emit_expiry_capture(self, args, final):
        self.run_id = args[args.index('--run-id') + 1]
        self.authorization = args[args.index('--authorization-ref') + 1]
        self.folder = Path(args[args.index('--state-dir') + 1]).parent
        key = 'governance_invocation' if self.folder.name == 'governance' else 'acceptor_invocation'
        self.template = self.config[key]
        return NativeContracts.capture(self, text=final, folder=self.folder)

    def test_expired_existing_governance_capture_is_authenticated_before_current_gates(self):
        self.expiry_fixture()
        saved = []

        def started(args, **kwargs):
            saved.append(self.emit_expiry_capture(args, '{"allocate":false}'))
            raise subprocess.TimeoutExpired(args, 20)

        self.native_subprocess.side_effect = started
        self.assertEqual(self.main()['status'], 'NATIVE_SUBMISSION_UNKNOWN')
        self.clock = self.deadline
        self.prep.current.reset_mock()
        self.prep.current.side_effect = ValueError('changed current registry must not block capture collection')
        self.prep.installed.side_effect = AssertionError('no installed/current preflight for existing capture')
        pin_path = self.root / self.config['pinned_inputs'][0]['path']
        pinned = pin_path.read_bytes()
        self.write(pin_path, b'mutated evidence')
        self.assertEqual(self.main()['status'], 'EXISTING_NATIVE_CUSTODY_PENDING')
        self.assertFalse((self.event_path.parent / 'completion.json').exists())
        self.write(pin_path, pinned)
        result_path = saved[0].parent / 'result.json'
        original = result_path.read_bytes()
        self.write(result_path, b'{"tampered":true}')
        self.assertEqual(self.main()['status'], 'EXISTING_NATIVE_CUSTODY_PENDING')
        self.assertFalse((self.event_path.parent / 'completion.json').exists())
        self.write(result_path, original)
        self.assertEqual(self.main()['status'], 'GOVERNANCE_WITHHELD')
        self.prep.current.assert_not_called()
        self.adapter.register.assert_not_called()
        self.assertEqual(self.native_subprocess.call_count, 1)
        self.assertEqual((self.event_path.parent / 'config.json').read_bytes(), self.frozen_config)

    def test_expired_existing_acceptor_capture_reaches_original_register_without_new_paid_stage(self):
        self.expiry_fixture()

        def started(args, **kwargs):
            role = Path(args[args.index('--state-dir') + 1]).parent.name
            self.emit_expiry_capture(args, '{"allocate":true}' if role == 'governance' else self.review_text)
            if role == 'acceptor':
                raise subprocess.TimeoutExpired(args, 20)
            return subprocess.CompletedProcess(args, 0, '', '')

        self.native_subprocess.side_effect = started
        self.assertEqual(self.main()['status'], 'NATIVE_SUBMISSION_UNKNOWN')
        self.assertFalse((self.report / 'independent-final.txt').exists())
        self.clock = self.deadline
        self.prep.current.reset_mock()
        self.adapter.prepare.reset_mock()
        self.prep.current.side_effect = AssertionError('current preflight must not block existing acceptor')
        self.adapter.prepare.side_effect = AssertionError('do not reprepare signed manifest')
        self.write('09_configs/research_programs_v1.json', {'development_supply': {'enabled': False}})
        self.adapter.register.side_effect = ValueError('original research expiry gate still refuses')
        denied = self.main()
        self.assertEqual(denied['status'], 'REGISTRATION_OUTCOME_UNKNOWN')
        self.assertNotIn('allocation', denied)
        self.assertFalse((self.event_path.parent / 'completion.json').exists())
        self.adapter.register.side_effect = None
        self.assertEqual(self.main()['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        self.prep.current.assert_not_called()
        self.adapter.prepare.assert_not_called()
        self.assertEqual(self.native_subprocess.call_count, 2)
        self.assertEqual(self.adapter.register.call_args_list[0], self.adapter.register.call_args_list[1])
        self.assertEqual((self.event_path.parent / 'config.json').read_bytes(), self.frozen_config)

    def test_governance_crossing_expiry_never_starts_missing_acceptor(self):
        self.expiry_fixture()

        def crossed(args, **kwargs):
            self.assertTrue(args[args.index('--run-id') + 1].endswith('-gov'))
            self.emit_expiry_capture(args, '{"allocate":true}')
            self.clock = self.deadline
            return subprocess.CompletedProcess(args, 0, '', '')

        self.native_subprocess.side_effect = crossed
        for _ in range(2):
            result = self.main()
            self.assertEqual(result['status'], 'RECEIVER_WINDOW_EXPIRED_NO_NEW_NATIVE')
            self.assertNotIn('allocation', result)
            self.assertFalse((self.event_path.parent / 'completion.json').exists())
        self.assertEqual(self.native_subprocess.call_count, 1)
        self.assertFalse((self.event_path.parent / 'native-attempts/acceptor/launch-intent.json').exists())
        self.assertEqual(self.read(self.report / 'intake/choices.json'), {'allocate': True})
        self.adapter.prepare.assert_not_called()
        self.adapter.register.assert_not_called()
        self.assertEqual((self.event_path.parent / 'config.json').read_bytes(), self.frozen_config)


if __name__ == "__main__":
    unittest.main()
