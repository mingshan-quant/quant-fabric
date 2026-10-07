"""Bounded maintenance positive/negative fixtures; no Worker startup or network."""
import json
from pathlib import Path, PureWindowsPath
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runtime/worker"))
import qf_worker_lifecycle as custody
import qf_worker_lifecycle_maintenance as maintenance
import qf_freqtrade_candidate_observation as observation

CONFIGURED_WORKER_PATH = maintenance._configured_worker_path


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.work = self.base / "work"
        self.work.mkdir()
        self.release = self.base / "release"
        self.release.mkdir()
        self.source = b"fixed approved worker source\n"
        (self.release / "local_worker_client.py").write_bytes(self.source)
        self.worker = SimpleNamespace(node_id="local-01", work_dir=self.work,
            outbox_dir=self.base / "outbox",
            result_outbox_dir=self.base / "outbox/results", _runtime_source_hash=custody._sha(self.source),
            _runtime_instance_id="current-generation", config={"current_task": "qf-ft-upgrade-capacity-20261007-lifecycle-001"},
            _current_claim_context={"task_id": "qf-ft-upgrade-capacity-20261007-lifecycle-001",
                "claim_id": "current-claim", "lease_token": "SYNTHETIC_CURRENT_LEASE", "worker_generation": "current-generation"})
        self.worker.result_outbox_dir.mkdir(parents=True)
        self.pointer = {"release_dir": str(self.release), "source_hash": self.worker._runtime_source_hash,
            "worker_version": "1.1.23.140", "activation_nonce": "original-nonce",
            "previous_release": {"release_dir": "old", "source_hash": "old", "padding": "X" * 70000}}
        self.path = self.work / "active_worker_release.json"
        self.path.write_bytes(custody._encoded(self.pointer))
        self.params = {"worker_lifecycle_maintenance": maintenance.CONTRACT, "operation": "inspect"}
        patches = [mock.patch.object(maintenance, "ROOT", self.work),
                   mock.patch.object(maintenance.platform, "system", return_value="Windows"),
                   mock.patch.object(maintenance, "__file__", str(self.release / "qf_worker_lifecycle_maintenance.py")),
                   mock.patch.object(maintenance, "_configured_worker_path", side_effect=self.native_path),
                   mock.patch.object(maintenance.staged, "_local_path", side_effect=self.local_path)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def native_path(self, value):
        path = Path(value)
        if path.is_relative_to(self.base):
            return observation.WORKER_ROOT.joinpath(*path.relative_to(self.base).parts)
        return PureWindowsPath(r"C:\outside") / path.name

    def local_path(self, value):
        path = PureWindowsPath(value)
        return self.base.joinpath(*path.relative_to(observation.WORKER_ROOT).parts)

    def run_maintenance(self):
        return maintenance.run_maintenance("qf-ft-upgrade-capacity-20261007-lifecycle-001",
                                          self.params, worker=self.worker)

    def test_inspect_does_not_write_pointer(self):
        before = self.path.read_bytes()
        result = self.run_maintenance()
        self.assertTrue(result["status_ok"], result)
        self.assertFalse(result["pointer_modified"])
        self.assertEqual(self.path.read_bytes(), before)

    def test_exact_compaction_preserves_original_bytes(self):
        before = self.path.read_bytes()
        digest = custody._sha(before)
        self.params.update(operation="compact", expected_pointer_sha256=digest)
        result = self.run_maintenance()
        self.assertTrue(result["status_ok"], result)
        self.assertLess(result["after_bytes"], 65536)
        self.assertTrue(result["pointer_modified"])
        self.assertEqual((self.work / "worker_release_history" / (digest + ".json")).read_bytes(), before)
        self.assertEqual(custody._select(self.work, result["historical_reference"]), self.pointer["previous_release"])
        self.assertFalse(result["result_accepted"])

    def test_wrong_preimage_keeps_original(self):
        before = self.path.read_bytes()
        self.params.update(operation="compact", expected_pointer_sha256="a" * 64)
        self.assertFalse(self.run_maintenance()["status_ok"])
        self.assertEqual(before, self.path.read_bytes())

    def test_wrong_release_or_source_blocks(self):
        for key, value in (("release_dir", str(self.base)), ("source_hash", "a" * 64)):
            with self.subTest(key=key):
                self.path.write_bytes(custody._encoded(dict(self.pointer, **{key: value})))
                self.assertFalse(self.run_maintenance()["status_ok"])

    def test_raw_held_result_preserved_and_secret_not_exported(self):
        task = observation.TASK_ID
        path = self.worker.result_outbox_dir / ("pending_result_" + task + "_12345.json")
        raw = custody._encoded({"kind": "result", "payload": {"task_id": task, "node_id": "local-01",
            "claim_id": observation.CLAIM_ID, "worker_generation": observation.GENERATION,
            "lease_token": "SYNTHETIC_SECRET", "summary": "SYNTHETIC_SECRET"}})
        path.write_bytes(raw)
        custody.hold_result(path, raw, "task_not_active:stale_current_task", "2026-10-08T00:00:00Z")
        result = self.run_maintenance()
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(len(result["holds"]), 1)
        self.assertNotIn("SYNTHETIC_SECRET", json.dumps(result))
        self.assertEqual(path.read_bytes(), raw)

    def test_untrusted_options_rejected(self):
        for extra in ({"path": str(self.base)}, {"live_forbidden": False}, {"operation": "settle"}):
            with self.subTest(extra=extra):
                self.params = {"worker_lifecycle_maintenance": maintenance.CONTRACT, "operation": "inspect", **extra}
                self.assertFalse(self.run_maintenance()["status_ok"])

    def test_work_local_outbox_inside_original_namespace_is_supported(self):
        self.worker.outbox_dir = self.work / "outbox"
        self.worker.result_outbox_dir = self.work / "outbox/results"
        self.assertTrue(self.run_maintenance()["status_ok"])

    def test_outbox_pair_and_namespace_still_required(self):
        before = self.path.read_bytes()
        for outbox, result_outbox in (
            (self.base / "outbox", self.work / "outbox/results"),
            (self.base.parent / "SYNTHETIC_SECRET", self.base.parent / "SYNTHETIC_SECRET/results"),
        ):
            with self.subTest(outbox=outbox):
                self.worker.outbox_dir = outbox
                self.worker.result_outbox_dir = result_outbox
                result = self.run_maintenance()
                self.assertFalse(result["status_ok"])
                self.assertEqual(result["failure_reason"], "original_outbox_directory_required")
                self.assertNotIn("SYNTHETIC_SECRET", json.dumps(result))
                self.assertNotIn("before_sha256", result)
                self.assertEqual(self.path.read_bytes(), before)

    def test_original_windows_config_parser_supports_relative_and_rejects_traversal(self):
        with mock.patch.object(maintenance.os.path, "abspath",
                               return_value=r"C:\quant-fabric\workers\local-01\outbox"):
            self.assertEqual(CONFIGURED_WORKER_PATH("outbox"), observation.WORKER_ROOT / "outbox")
        with self.assertRaises(ValueError):
            CONFIGURED_WORKER_PATH(r"C:\quant-fabric\workers\local-01\..\outside")


if __name__ == "__main__":
    unittest.main()
