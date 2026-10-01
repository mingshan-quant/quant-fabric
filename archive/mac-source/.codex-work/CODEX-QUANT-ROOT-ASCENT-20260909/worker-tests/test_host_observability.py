"""Synthetic CIM/junction tests; these do not claim live Windows verification."""

import copy
import json
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "worker-candidate"))
import qf_worker_host_observability as host


def cim():
    return {
        "os": {"caption": "Microsoft Windows 11 Pro", "version": "10.0.26100", "build": "26100"},
        "cpus": [{"model": "Synthetic CPU", "logical_cores": 16}],
        "fixed_logical_disks": [
            {"device_id": "C:", "drive_type": 3, "total_bytes": 1000000, "free_bytes": 100000},
            {"device_id": "D:", "drive_type": 3, "total_bytes": 9000000, "free_bytes": 8000000},
        ],
    }


class HostObservabilityTests(unittest.TestCase):
    def test_read_only_cim_allowlist_and_capacity(self):
        output = json.dumps(cim()).encode()
        with patch.object(host.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=output)) as run:
            result = host._cim_snapshot()
        self.assertEqual(result["cpu_logical_cores"], 16)
        self.assertEqual(result["os"]["build"], "26100")
        self.assertEqual(result["fixed_logical_disks"][1]["free_bytes"], 8000000)
        self.assertEqual(run.call_args.kwargs["timeout"], 20)
        self.assertEqual(run.call_args.kwargs["stderr"], subprocess.DEVNULL)
        for forbidden in ("SerialNumber", "ProductId", "CommandLine", "Get-Content", "Set-CimInstance",
                          "Invoke-CimMethod", "Remove-Item", "Get-ChildItem", "ComputerName"):
            self.assertNotIn(forbidden, host.CIM_SCRIPT)

    def test_cim_null_numeric_bounds_and_all_disks(self):
        for key, value in (("free_bytes", None), ("free_bytes", -1), ("total_bytes", True),
                           ("free_bytes", 1000001), ("device_id", "UNC"), ("drive_type", 4)):
            data = cim()
            data["fixed_logical_disks"][0][key] = value
            with patch.object(host.subprocess, "run", return_value=SimpleNamespace(
                    returncode=0, stdout=json.dumps(data).encode())):
                with self.assertRaises(ValueError):
                    host._cim_snapshot()
        data = cim()
        data["fixed_logical_disks"] *= 33
        with patch.object(host.subprocess, "run", return_value=SimpleNamespace(
                returncode=0, stdout=json.dumps(data).encode())):
            with self.assertRaises(ValueError):
                host._cim_snapshot()

    def test_cim_output_bound_and_nonzero_status(self):
        for result in (SimpleNamespace(returncode=0, stdout=b" " * 65537),
                       SimpleNamespace(returncode=1, stdout=b"private error")):
            with patch.object(host.subprocess, "run", return_value=result):
                with self.assertRaises(ValueError):
                    host._cim_snapshot()

    def test_ancestor_junction_resolves_c_to_d_without_listing(self):
        configured = r"C:\Freqtrade\user_data\data"
        def fake_stat(path):
            flag = stat.FILE_ATTRIBUTE_REPARSE_POINT if path == r"C:\Freqtrade" else 0
            return SimpleNamespace(st_file_attributes=flag)
        with patch.object(host.os, "lstat", side_effect=fake_stat), \
                patch.object(host.os, "readlink", return_value=r"\\?\D:\Research\Freqtrade"), \
                patch.object(host.Path, "resolve", return_value=Path(r"D:\Research\Freqtrade\user_data\data")):
            row = host._path_snapshot(configured)
        self.assertEqual(row["configured_disk"], "C:")
        self.assertEqual(row["resolved_disk"], "D:")
        self.assertEqual(row["reparse_points"], [
            {"path": r"C:\Freqtrade", "target": r"D:\Research\Freqtrade"}])

    def test_unc_or_unbounded_paths_rejected(self):
        for path in (r"\\remote\share", r"\\?\UNC\remote\share", "relative",
                     "C:\\" + "a" * 1024, "C:\\foo\nbar"):
            with self.assertRaises(ValueError):
                host._local_path(path)

    def test_complete_report_all_paths_link_real_disk_capacity(self):
        layout = {key: r"C:\Freqtrade" for key in host.PATH_KEYS}
        layout["private_config"] = "MUST-NOT-BE-READ"
        observation = {
            "configured_path": r"C:\Freqtrade", "resolved_path": r"D:\Freqtrade",
            "configured_disk": "C:", "resolved_disk": "D:", "reparse_points": [], "status": "OBSERVED",
        }
        source = cim()
        source["cpu_logical_cores"] = 16
        with patch.object(host.platform, "system", return_value="Windows"), \
                patch.object(host, "_cim_snapshot", return_value=source), \
                patch.object(host, "_path_snapshot", return_value=observation):
            report = host.collect_host_observability(layout)
        self.assertEqual(report["status"], "COMPLETE")
        self.assertEqual(len(report["freqtrade_paths"]), len(host.PATH_KEYS))
        self.assertEqual(report["freqtrade_paths"][0]["resolved_disk_free_bytes"], 8000000)
        self.assertNotIn("MUST-NOT-BE-READ", json.dumps(report))
        self.assertFalse(report["capacity_authorizes_heavy_run"])

    def test_timeout_missing_paths_and_non_windows_remain_unknown(self):
        with patch.object(host.platform, "system", return_value="Windows"), \
                patch.object(host, "_cim_snapshot", side_effect=subprocess.TimeoutExpired("powershell", 20)):
            report = host.collect_host_observability({})
        self.assertEqual(report["status"], "UNKNOWN")
        self.assertIsNone(report["os"])
        self.assertEqual(report["fixed_logical_disks"], [])
        self.assertFalse(report["all_fixed_disks_observed"])
        self.assertNotIn("powershell", json.dumps(report))
        with patch.object(host.platform, "system", return_value="Darwin"), \
                patch.object(host, "_cim_snapshot", side_effect=AssertionError("no CIM on Mac")):
            report = host.collect_host_observability({})
        self.assertEqual(report["status"], "NOT_WINDOWS")

    def test_doctor_attaches_observability_without_overwriting_checks(self):
        from test_cashflow import worker_module
        worker = object.__new__(worker_module.LocalWorker)
        layout = {key: Path("synthetic") for key in host.PATH_KEYS}
        checks = {"dirs_ok": True, "python": {"returncode": 0}, "freqtrade": {"returncode": 0},
                  "freqtrade_client": {"returncode": 0}, "no_exchange_key_confirmed": True}
        worker._freqtrade_layout = lambda params: layout
        worker._ensure_freqtrade_dirs = lambda layout: None
        worker._base_freqtrade_checks = lambda layout: copy.deepcopy(checks)
        worker._light_task_process_gate = lambda checks, params: {"process_gate_ok": True, "coexisting_dry_run": False}
        worker._finalize_light_evidence = lambda task, kind, evidence: evidence
        with patch.object(host, "collect_host_observability", return_value={"status": "SYNTHETIC"}):
            evidence = worker._execute_freqtrade_basic_doctor("SYNTHETIC", {})
        self.assertEqual(evidence["host_observability"]["status"], "SYNTHETIC")
        self.assertTrue(evidence["status_ok"])
        self.assertEqual(evidence["python"], checks["python"])


if __name__ == "__main__":
    unittest.main()
