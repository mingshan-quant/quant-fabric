import hashlib
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "work" / "worker_admin_recovery_v112346.ps1"
REQUEST = ROOT / "work" / "worker_admin_recovery_request_v112346_20260730.json"


class WorkerAdminRecoveryWrapperTest(unittest.TestCase):
    def setUp(self) -> None:
        self.source = WRAPPER.read_text(encoding="utf-8")
        self.request = json.loads(REQUEST.read_text(encoding="utf-8"))

    def test_preflight_precedes_process_handoff(self) -> None:
        file_proof = self.source.index('throw "manifest file proof failed:')
        active_guard = self.source.index("Assert-SafeWorkerHandoff\n")
        stale_handoff = self.source.index("$StaleSelfUpdateQuarantined = Quarantine-StaleSelfUpdateHandoff")
        process_stop = self.source.index("$StoppedProcessCount = Stop-StandaloneWorkerProcesses")
        recovery = self.source.index("$RecoveryOutput = @(& powershell.exe")
        runtime_proof = self.source.index("$RuntimeIdentity = Wait-ForCanonicalRuntime")
        self.assertLess(file_proof, active_guard)
        self.assertLess(active_guard, stale_handoff)
        self.assertLess(stale_handoff, process_stop)
        self.assertLess(process_stop, recovery)
        self.assertLess(recovery, runtime_proof)

    def test_runtime_proof_is_bound_to_release_and_owner(self) -> None:
        for contract in (
            "$WorkerVersion = \"1.1.23.46\"",
            "$PackageSha256 = \"a4b28c213f64df092380ccafa5ed1b4a0c976a728c370053457cfb1d49b77552\"",
            "$SourceSha256 = \"c2de67a64f188866dd15032486e2d2efa16e54e9f204ef77f6cbcad5642884e4\"",
            '[string]$Identity.activation_nonce -eq $ActivationNonce',
            '[string]$Identity.startup_owner -eq "task_scheduler_worker_host"',
            'status = "CANONICAL_RUNTIME_PROVED"',
            'reason = "superseded stale self-update handoff must not re-enter canonical runtime"',
            'active_control_plane = false',
        ):
            self.assertIn(contract, self.source)

    def test_request_pins_current_wrapper_and_fail_closed_contract(self) -> None:
        actual = hashlib.sha256(WRAPPER.read_bytes()).hexdigest()
        self.assertEqual(actual, self.request["bootstrap"]["sha256"])
        self.assertTrue(all(actual in command for command in self.request["commands"].values()))
        abort = set(self.request["automatic_abort_conditions"])
        self.assertIn("fresh active task or unreadable fresh active-task state", abort)
        self.assertIn("canonical V46 runtime identity cannot be proved within 120 seconds", abort)


if __name__ == "__main__":
    unittest.main()
