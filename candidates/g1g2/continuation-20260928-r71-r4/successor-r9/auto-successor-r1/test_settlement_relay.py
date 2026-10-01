"""Independent offline contracts. Failing tests are blockers, not expected failures.

Run: python3 -B -m unittest -v test_settlement_relay test_settlement_runner
Only TemporaryDirectory fixtures are written. No real subprocess may start.
"""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import settlement_relay as R


class SimulatedCrash(BaseException):
    """Bypass normal exception handling at a durable boundary."""


class OfflineCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="settlement-independent-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        for target in ("subprocess.Popen", "socket.create_connection", "socket.socket.connect",
                       "socket.socket.connect_ex", "os.system"):
            patch = mock.patch(target, side_effect=AssertionError("offline test forbids " + target))
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, rel, value):
        path = self.root / rel
        self.assertTrue(path.is_relative_to(self.root) and path.resolve() == path,
                        "fixture writes must stay inside the physical temporary root")
        path.parent.mkdir(parents=True, exist_ok=True)
        if not isinstance(value, bytes):
            value = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
        path.write_bytes(value)
        return {"path": str(path.relative_to(self.root)), "sha256": R.sha(value)}

    def read(self, rel):
        return json.loads((self.root / rel).read_bytes())

    def fixture(self):
        self.policy = {
            "policy_id": "economic-loop-c01-finite-fixture",
            "expires_at": "2100-01-01T00:00:00+00:00",
            "budget": {"max_proposals": 1, "max_economic_executions": 1},
            "finite_allocation": {"schema_version": "research_finite_allocation_v1",
                                  "decision_id": "fixture-decision", "resource_id": "fixture-resource"},
        }
        self.policy_rel = "11_packages/research_supply/" + self.policy["policy_id"] + "/policy.json"
        self.policy_ref = self.write(self.policy_rel, self.policy)
        self.write("09_configs/research_programs_v1.json", {
            "development_supply": dict(self.policy_ref, enabled=True)})
        self.write("14_ledgers/research_development_supply_state.json", {
            "policy_id": self.policy["policy_id"], "status": "WAIT_BOUNDED_ALLOCATION_REVIEW"})
        self.decision_rel = str(Path(self.policy_rel).parent / "requests/001/decision.json")
        self.program_ref = self.write("11_packages/research_programs/fixture-program/program.json",
                                      {"program_id": "fixture-program"})
        self.program_states = {"fixture-program": "BUDGET_COMPLETE"}
        runtime = mock.patch.object(R, 'program_status', side_effect=lambda root, ref:
            self.program_states[R.decode(R.checked(root, ref))['program_id']])
        runtime.start()
        self.addCleanup(runtime.stop)
        self.write(self.decision_rel, {"status": "PROGRAM_PUBLISHED", "program": {"program": self.program_ref}})
        self.write("14_ledgers/research_program_state.json", {
            "programs": [{"program_id": "fixture-program", "status": "BUDGET_COMPLETE"}]})
        pin = self.write("inputs/pinned.txt", b"fixed local evidence\n")
        runner = self.write("10_scripts/settlement_runner.py", b"# inert fixture, never executed\n")
        self.config = {
            "schema_version": "research_settlement_receiver_v1", "enabled": True,
            "expires_at": "2100-01-01T00:00:00+00:00", "max_events": 2,
            "pinned_inputs": [pin], "eligible_predecessors": [self.policy_ref],
            "runner": runner, "authorization": "fixture-only-not-production-authority",
        }
        self.save_config()
        self.wrapper_state = "active"
        self.wrapper_result = subprocess.CompletedProcess([], 0, "queued", "")
        self.launch = mock.Mock(side_effect=self.wrapper_command)

    def wrapper_command(self, args, **kwargs):
        if args[0] == "systemctl":
            return subprocess.CompletedProcess(args, 0, self.wrapper_state + "\n", "")
        self.assertEqual(args[0], "systemd-run")
        return self.wrapper_result

    def wrapper_launch_count(self):
        return sum(c.args[0][0] == "systemd-run" for c in self.launch.call_args_list)

    def save_config(self):
        self.write(R.CONFIG, self.config)

    def reconcile(self):
        return R.reconcile(self.root, runner=self.launch)

    def event_dir(self):
        return self.root / R.STATE / R.event(self.root)["event_id"]

    def assert_denied(self, operation, launch=None):
        launch = self.launch if launch is None else launch
        try:
            result = operation()
        except (ValueError, KeyError, TypeError):
            result = None
        self.assertEqual(launch.call_count, 0, "untrusted input reached launch")
        if isinstance(result, dict):
            self.assertFalse(result.get("launched", False))


class RelayContracts(OfflineCase):
    def setUp(self):
        super().setUp()
        self.fixture()

    def test_repeated_event_launches_wrapper_once_without_claiming_completion(self):
        first = self.reconcile()
        second = self.reconcile()
        self.assertEqual(first["status"], "SUBMITTED_NOT_COMPLETED")
        self.assertTrue(first["launched"])
        self.assertFalse(second["launched"])
        self.assertTrue(second["duplicate_suppressed"])
        self.assertEqual(self.wrapper_launch_count(), 1)

    def test_completed_event_is_not_relaunched(self):
        self.reconcile()
        self.write(self.event_dir() / "completion.json", {"status": "GOVERNANCE_WITHHELD"})
        self.assertEqual(self.reconcile()["status"], "GOVERNANCE_WITHHELD")
        self.assertEqual(self.launch.call_count, 1)

    def test_changed_decision_cannot_buy_second_attempt_for_same_allocation(self):
        self.reconcile()
        self.write(self.event_dir() / "completion.json", {"status": "GOVERNANCE_WITHHELD"})
        decision = self.read(self.decision_rel)
        decision["annotation"] = "mutated after receipt"
        self.write(self.decision_rel, decision)
        try:
            second = self.reconcile()
        except ValueError:
            second = {}
        self.assertEqual(self.wrapper_launch_count(), 1,
                         "same allocation was launched again under a changed event hash")
        self.assertFalse(second.get("launched", False))

    def test_reformatted_decision_cannot_reset_duplicate_identity(self):
        self.reconcile()
        self.write(self.event_dir() / "completion.json", {"status": "GOVERNANCE_WITHHELD"})
        self.write(self.decision_rel, json.dumps(self.read(self.decision_rel)).encode())
        try:
            self.reconcile()
        except ValueError:
            pass
        self.assertEqual(self.wrapper_launch_count(), 1, "JSON whitespace reset launch deduplication")

    def test_crash_before_intent_is_recoverable(self):
        freeze = R.freeze

        def crash(path, value):
            if path.name == "launch-intent.json":
                raise SimulatedCrash()
            return freeze(path, value)

        with mock.patch.object(R, "freeze", side_effect=crash):
            with self.assertRaises(SimulatedCrash):
                self.reconcile()
        self.launch.assert_not_called()
        self.assertTrue(self.reconcile()["launched"])
        self.assertEqual(self.launch.call_count, 1)

    def test_crash_after_intent_before_launch_has_actionable_recovery(self):
        freeze = R.freeze

        def crash(path, value):
            freeze(path, value)
            if path.name == "launch-intent.json":
                raise SimulatedCrash()

        with mock.patch.object(R, "freeze", side_effect=crash):
            with self.assertRaises(SimulatedCrash):
                self.reconcile()
        self.launch.assert_not_called()
        self.wrapper_state = "inactive"
        result = self.reconcile()
        self.assertTrue(result.get("launched") or result.get("recovery_action")
                        or (self.event_dir() / "recovery.json").exists(),
                        "durable intent has neither reconciliation nor a durable actionable recovery record")

    def test_crash_after_launch_never_repeats_submission(self):
        self.launch.side_effect = SimulatedCrash()
        with self.assertRaises(SimulatedCrash):
            self.reconcile()
        self.launch.side_effect = self.wrapper_command
        self.reconcile()
        self.assertEqual(self.wrapper_launch_count(), 1)

    def test_rejected_submission_uses_bounded_wrapper_recovery(self):
        self.wrapper_result = subprocess.CompletedProcess([], 1, "", "rejected")
        self.wrapper_state = "inactive"
        self.assertEqual(self.reconcile()["status"], "SUBMISSION_FAILED")
        replay = self.reconcile()
        self.assertEqual(replay["status"], "RECOVERY_SUBMISSION_FAILED")
        self.assertFalse(replay["native_retry"])
        self.assertEqual(self.wrapper_launch_count(), 2)

    def test_submission_timeout_is_not_automatically_retried(self):
        self.launch.side_effect = subprocess.TimeoutExpired("fixture-wrapper", 20)
        self.assertEqual(self.reconcile()["status"], "SUBMISSION_UNKNOWN")
        self.launch.side_effect = self.wrapper_command
        self.reconcile()
        self.assertEqual(self.wrapper_launch_count(), 1)

    def test_wrapper_recovery_is_bounded_to_two_and_checks_latest_unit(self):
        self.reconcile()
        directory = self.event_dir()
        self.wrapper_state = "inactive"
        for attempt in (1, 2):
            result = self.reconcile()
            self.assertEqual(result["status"], "DETERMINISTIC_RECOVERY_SUBMITTED")
            self.assertFalse(result["native_retry"])
            recovery = self.read(directory / ("recovery-" + str(attempt) + ".json"))
            self.assertFalse(recovery["native_retry"])
            unit_arg = next(a for a in recovery["argv"] if a.startswith("--unit="))
            self.assertTrue(unit_arg.endswith("-recovery-" + str(attempt)))
            self.assertEqual(recovery["argv"][-1], str(directory / "config.json"))
        result = self.reconcile()
        self.assertEqual(result["status"], "RECOVERY_LIMIT_REQUIRES_SAME_SCOPE_REPAIR")
        self.assertEqual(self.wrapper_launch_count(), 3)
        queries = [c.args[0] for c in self.launch.call_args_list if c.args[0][0] == "systemctl"]
        self.assertTrue(queries[-2][2].endswith("-recovery-1.service"))
        self.assertTrue(queries[-1][2].endswith("-recovery-2.service"))

    def test_active_recovery_unit_prevents_another_wrapper(self):
        self.reconcile()
        self.wrapper_state = "inactive"
        self.reconcile()
        self.wrapper_state = "active"
        result = self.reconcile()
        self.assertEqual(result["status"], "RECEIVED_RUNNING")
        self.assertEqual(self.wrapper_launch_count(), 2)
        self.assertTrue(self.launch.call_args.args[0][2].endswith("-recovery-1.service"))

    def test_old_wrapper_can_recover_after_registry_pointer_advanced(self):
        first = self.reconcile()
        self.wrapper_state = "inactive"
        self.write("09_configs/research_programs_v1.json", {"development_supply": {"enabled": False}})
        resumed = self.reconcile()
        self.assertEqual(resumed["event_id"], first["event_id"])
        self.assertEqual(resumed["status"], "DETERMINISTIC_RECOVERY_SUBMITTED")

    def test_unknown_wrapper_state_cannot_trigger_recovery_submission(self):
        self.reconcile()
        self.launch.side_effect = None
        self.launch.return_value = subprocess.CompletedProcess([], 1, "", "state query failed")
        with self.assertRaisesRegex(ValueError, "wrapper_state_unknown"):
            self.reconcile()
        self.assertEqual(self.wrapper_launch_count(), 1)

    def test_changed_recovery_executable_is_rejected_not_run(self):
        self.reconcile()
        self.wrapper_state = 'inactive'
        p = self.event_dir() / 'launch-intent.json'
        intent = self.read(p)
        intent['argv'] = ['/bin/echo', '--unit=' + intent['unit'], 'NO_EXECUTION']
        self.write(p, intent)
        self.launch.reset_mock()
        with self.assertRaisesRegex(ValueError, 'recovery_intent_identity'):
            self.reconcile()
        self.launch.assert_not_called()

    def test_changed_recovery_history_is_rejected_not_run(self):
        self.reconcile()
        self.wrapper_state = 'inactive'
        self.reconcile()
        p = self.event_dir() / 'recovery-1.json'
        history = self.read(p)
        history['argv'][0] = '/bin/echo'
        self.write(p, history)
        self.launch.reset_mock()
        with self.assertRaisesRegex(ValueError, 'recovery_history_identity'):
            self.reconcile()
        self.launch.assert_not_called()

    def test_recovery_rechecks_runner_pin(self):
        self.reconcile()
        self.write(self.config['runner']['path'], b'mutated')
        self.launch.reset_mock()
        with self.assertRaisesRegex(ValueError, 'hash:'):
            self.reconcile()
        self.launch.assert_not_called()

    def test_control_custody_is_outside_native_writable_ledger_and_reports(self):
        self.reconcile()
        self.assertTrue(R.STATE.startswith('09_configs/'))
        self.assertFalse(R.STATE.startswith('09_configs/hermes/'))
        self.assertEqual((self.root / R.STATE).stat().st_mode & 0o077, 0)

    def test_expired_receiver_window_cannot_launch(self):
        self.config["expires_at"] = "2000-01-01T00:00:00+00:00"
        self.save_config()
        self.assertEqual(self.reconcile()["status"], "WAIT_RECEIVER_RESOURCE_WINDOW")
        self.launch.assert_not_called()

    def test_disabled_receiver_cannot_launch(self):
        self.config["enabled"] = False
        self.save_config()
        self.assertEqual(self.reconcile()["status"], "DISABLED")
        self.launch.assert_not_called()

    def test_new_undelegated_policy_cannot_launch(self):
        self.config["eligible_predecessors"] = []
        self.save_config()
        self.assert_denied(self.reconcile)

    def test_event_cap_does_not_refill(self):
        self.config["max_events"] = 1
        self.save_config()
        self.reconcile()
        self.write(self.event_dir() / "completion.json", {"status": "GOVERNANCE_WITHHELD"})
        new_policy = dict(self.policy, policy_id="economic-loop-c01-finite-second",
                          finite_allocation=dict(self.policy["finite_allocation"], resource_id="second-resource",
                                                 decision_id="second-decision"))
        new_rel = "11_packages/research_supply/" + new_policy["policy_id"] + "/policy.json"
        new_ref = self.write(new_rel, new_policy)
        self.write("09_configs/research_programs_v1.json", {"development_supply": dict(new_ref, enabled=True)})
        self.write("14_ledgers/research_development_supply_state.json", {
            "policy_id": new_policy["policy_id"], "status": "WAIT_BOUNDED_ALLOCATION_REVIEW"})
        self.write(Path(new_rel).parent / "requests/001/decision.json", {"status": "HONEST_ABSTAIN"})
        self.config["eligible_predecessors"].append(new_ref)
        self.save_config()
        self.assertEqual(self.reconcile()["status"], "WAIT_RECEIVER_RESOURCE_CAP")
        self.assertEqual(self.launch.call_count, 1)

    def test_noninteger_event_caps_fail_closed(self):
        for cap in (True, 1.0, "1", 0, 7):
            with self.subTest(cap=cap):
                self.config["max_events"] = cap
                self.save_config()
                self.assert_denied(self.reconcile)

    def test_pin_mutation_fails_before_launch(self):
        self.write(self.config["pinned_inputs"][0]["path"], b"changed")
        self.assert_denied(self.reconcile)

    def test_runner_mutation_fails_before_launch(self):
        self.write(self.config["runner"]["path"], b"changed")
        self.assert_denied(self.reconcile)

    def test_malformed_config_and_duplicate_keys_cannot_launch(self):
        for data in (b"{", b'{"enabled":true,"enabled":false}', b'{"x":NaN}'):
            with self.subTest(data=data):
                self.write(R.CONFIG, data)
                self.assert_denied(self.reconcile)

    def test_policy_hash_mutation_fails_before_launch(self):
        self.policy["expires_at"] = "2099-01-01T00:00:00+00:00"
        self.write(self.policy_rel, self.policy)
        self.assert_denied(self.reconcile)

    def test_running_program_blocks_settlement(self):
        self.write("14_ledgers/research_program_state.json", {
            "programs": [{"program_id": "fixture-program", "status": "RUNNING"}]})
        self.assertEqual(self.reconcile()["status"], "NO_SETTLEMENT_EVENT")
        self.launch.assert_not_called()

    def test_published_decision_requires_matching_terminal_program_evidence(self):
        self.write("14_ledgers/research_program_state.json", {"programs": []})
        self.program_states['fixture-program'] = 'RUNNING'
        self.assert_denied(self.reconcile)

    def test_original_quiescent_states_are_recognized(self):
        for state in ('PROGRAM_COMPLETE', 'PROGRAM_EXPIRED', 'BUDGET_COMPLETE'):
            self.program_states['fixture-program'] = state
            self.write('14_ledgers/research_program_state.json', {'programs': [
                {'program_id': 'fixture-program', 'status': state}]})
            self.assertIsNotNone(R.event(self.root))

    def test_old_publication_uses_runtime_not_active_only_projection(self):
        self.policy['budget'] = {'max_proposals': 2, 'max_economic_executions': 2}
        self.policy_ref = self.write(self.policy_rel, self.policy)
        self.write('09_configs/research_programs_v1.json', {
            'development_supply': dict(self.policy_ref, enabled=True)})
        p2 = self.write('11_packages/research_programs/second/program.json', {'program_id': 'second'})
        self.program_states['second'] = 'BUDGET_COMPLETE'
        self.write(Path(self.policy_rel).parent / 'requests/002/decision.json', {
            'status': 'PROGRAM_PUBLISHED', 'program': {'program': p2}})
        self.write('14_ledgers/research_program_state.json', {'programs': [
            {'program_id': 'second', 'status': 'BUDGET_COMPLETE'}]})
        self.assertEqual(len(R.event(self.root)['decisions']), 2)

    def test_expired_zero_proposal_allocation_produces_terminal_event(self):
        (self.root / self.decision_rel).unlink()
        (self.root / self.decision_rel).parent.rmdir()
        self.policy["expires_at"] = "2000-01-01T00:00:00+00:00"
        ref = self.write(self.policy_rel, self.policy)
        self.write("09_configs/research_programs_v1.json", {
            "development_supply": dict(ref, enabled=True)})
        self.assertIsNotNone(R.event(self.root), "expiry with no request must not disappear")

    def test_reference_traversal_and_symlink_are_rejected(self):
        with self.assertRaises(ValueError):
            R.physical(self.root, "../outside")
        (self.root / "linked").symlink_to(self.root / "inputs", target_is_directory=True)
        with self.assertRaises(ValueError):
            R.physical(self.root, "linked/pinned.txt")

    def test_freeze_rejects_mutation(self):
        target = self.root / "frozen.json"
        R.freeze(target, {"a": 1})
        R.freeze(target, {"a": 1})
        with self.assertRaises(ValueError):
            R.freeze(target, {"a": 2})


class DeploymentReplaceContracts(OfflineCase):
    """Exercise only the file CAS primitive; never apply(), rollback(), or configuration()."""
    def setUp(self):
        super().setUp()
        import deploy
        self.deploy = deploy
        self.path = self.root / "10_scripts/fixture-observer.py"

    def test_existing_file_cas_roundtrip_preserves_bytes_and_mode(self):
        self.write(self.path, b"old observer\n")
        self.path.chmod(0o640)
        self.deploy.replace(self.path, b"old observer\n", b"new observer\n")
        self.assertEqual(self.path.read_bytes(), b"new observer\n")
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        self.deploy.replace(self.path, b"new observer\n", b"old observer\n")
        self.assertEqual(self.path.read_bytes(), b"old observer\n")
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        self.assertEqual(list(self.path.parent.glob(self.path.name + ".settlement-new*")), [])

    def test_new_file_cas_roundtrip_restores_absence(self):
        self.deploy.replace(self.path, None, b"created\n")
        self.assertEqual(self.path.read_bytes(), b"created\n")
        self.deploy.replace(self.path, b"created\n", None)
        self.assertFalse(self.path.exists())

    def test_wrong_preimage_rejected_without_overwrite(self):
        self.write(self.path, b"someone elses version\n")
        with self.assertRaisesRegex(ValueError, "deployment_cas"):
            self.deploy.replace(self.path, b"expected old\n", b"new\n")
        self.assertEqual(self.path.read_bytes(), b"someone elses version\n")

    def test_rollback_cas_does_not_overwrite_newer_changes(self):
        self.write(self.path, b"old\n")
        self.deploy.replace(self.path, b"old\n", b"new\n")
        self.write(self.path, b"concurrent change\n")
        with self.assertRaisesRegex(ValueError, "deployment_cas"):
            self.deploy.replace(self.path, b"new\n", b"old\n")
        self.assertEqual(self.path.read_bytes(), b"concurrent change\n")

    def test_interrupted_rename_preserves_preimage_and_allows_retry(self):
        self.write(self.path, b"old\n")
        with mock.patch.object(self.deploy.os, "replace", side_effect=OSError("fixture rename failed")):
            with self.assertRaises(OSError):
                self.deploy.replace(self.path, b"old\n", b"new\n")
        self.assertEqual(self.path.read_bytes(), b"old\n")
        self.assertEqual(list(self.path.parent.glob(self.path.name + ".settlement-new*")), [])
        self.deploy.replace(self.path, b"old\n", b"new\n")
        self.assertEqual(self.path.read_bytes(), b"new\n")

    def test_replace_rejects_symlink_target(self):
        self.write("other.py", b"protected\n")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.symlink_to(self.root / "other.py")
        with self.assertRaises(ValueError):
            self.deploy.replace(self.path, b"protected\n", b"replacement\n")
        self.assertEqual((self.root / "other.py").read_bytes(), b"protected\n")


if __name__ == "__main__":
    unittest.main()
