"""Allowlisted read-only Windows capacity/path observations, not readiness gates."""

import base64
import json
import os
import platform
import re
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath


SCHEMA = "worker_host_observability_v1"
MAX_OUTPUT_BYTES = 65536
PATH_KEYS = ("install_base", "repo_dir", "venv_path", "user_data_path",
             "data_path", "strategies_path", "backtest_results_path")
CIM_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$osRows = @(Get-CimInstance Win32_OperatingSystem -Property Caption,Version,BuildNumber -OperationTimeoutSec 5)
$cpuRows = @(Get-CimInstance Win32_Processor -Property Name,NumberOfLogicalProcessors -OperationTimeoutSec 5)
$diskRows = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' -Property DeviceID,DriveType,Size,FreeSpace -OperationTimeoutSec 5)
if ($osRows.Count -ne 1 -or $cpuRows.Count -lt 1 -or $cpuRows.Count -gt 8 -or $diskRows.Count -gt 64) { throw 'cim_bounds' }
$cpus = @($cpuRows | ForEach-Object {
  [ordered]@{model=$_.Name; logical_cores=$_.NumberOfLogicalProcessors}
})
$disks = @($diskRows | Sort-Object DeviceID | ForEach-Object {
  [ordered]@{device_id=$_.DeviceID; drive_type=$_.DriveType; total_bytes=$_.Size; free_bytes=$_.FreeSpace}
})
$data = [ordered]@{
  os=[ordered]@{caption=$osRows[0].Caption; version=$osRows[0].Version; build=$osRows[0].BuildNumber}
  cpus=$cpus
  fixed_logical_disks=$disks
}
$json = $data | ConvertTo-Json -Depth 5 -Compress
if ([System.Text.Encoding]::UTF8.GetByteCount($json) -gt 65536) { throw 'cim_output_bound' }
[Console]::Write($json)
"""


def _require(ok):
    if not ok:
        raise ValueError("invalid_observation")


def _text(value, limit=256):
    _require(isinstance(value, str) and 0 < len(value) <= limit
             and all(ord(c) >= 32 for c in value))
    return value


def _integer(value, maximum=2**63 - 1):
    _require(type(value) is int and 0 <= value <= maximum)
    return value


def _cim_snapshot():
    encoded = base64.b64encode(CIM_SCRIPT.encode("utf-16le")).decode("ascii")
    result = subprocess.run(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=20, check=False,
    )
    _require(result.returncode == 0 and len(result.stdout) <= MAX_OUTPUT_BYTES)
    data = json.loads(result.stdout.decode("utf-8-sig"))
    _require(isinstance(data, dict))
    os_info = {key: _text(data["os"][key]) for key in ("caption", "version", "build")}
    cpus, disks = data["cpus"], data["fixed_logical_disks"]
    _require(isinstance(cpus, list) and 1 <= len(cpus) <= 8)
    _require(isinstance(disks, list) and 1 <= len(disks) <= 64)
    clean_cpus, clean_disks, seen = [], [], set()
    for cpu in cpus:
        cores = _integer(cpu["logical_cores"], 4096)
        _require(cores > 0)
        clean_cpus.append({"model": _text(cpu["model"]), "logical_cores": cores})
    for disk in disks:
        device = _text(disk["device_id"]).upper()
        _require(re.fullmatch(r"[A-Z]:", device) and device not in seen
                 and type(disk["drive_type"]) is int and disk["drive_type"] == 3)
        seen.add(device)
        total = _integer(disk["total_bytes"])
        free = _integer(disk["free_bytes"])
        _require(total > 0 and free <= total)
        clean_disks.append({"device_id": device, "drive_type": 3,
                            "total_bytes": total, "free_bytes": free})
    return {"os": os_info, "cpus": clean_cpus,
            "cpu_logical_cores": sum(cpu["logical_cores"] for cpu in clean_cpus),
            "fixed_logical_disks": sorted(clean_disks, key=lambda disk: disk["device_id"])}


def _local_path(value):
    value = _text(value, 1024)
    if value.startswith("\\\\?\\"):
        value = value[4:]
    _require(re.match(r"^[A-Za-z]:\\", value) is not None)
    return value


def _path_snapshot(configured):
    """Resolve junction ancestors too; inspect metadata only, never enumerate."""
    configured = _local_path(configured)
    path = PureWindowsPath(configured)
    ancestors = [path, *path.parents]
    _require(len(ancestors) <= 24)
    links = []
    for ancestor in ancestors:
        observed = os.lstat(str(ancestor))
        if getattr(observed, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            links.append({"path": str(ancestor), "target": _local_path(os.readlink(str(ancestor)))})
    resolved = _local_path(str(Path(configured).resolve(strict=True)))
    return {"configured_path": configured, "resolved_path": resolved,
            "configured_disk": path.drive.upper(),
            "resolved_disk": PureWindowsPath(resolved).drive.upper(),
            "reparse_points": links, "status": "OBSERVED"}


def collect_host_observability(layout):
    report = {
        "schema": SCHEMA, "status": "UNKNOWN", "read_only": True,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "source": "local_read_only_CIM_and_path_metadata",
        "os": None, "cpus": [], "cpu_logical_cores": None, "fixed_logical_disks": [],
        "freqtrade_paths": [], "all_fixed_disks_observed": False,
        "all_known_paths_resolved": False, "capacity_authorizes_heavy_run": False,
        "errors": [],
    }
    if platform.system() != "Windows":
        report["status"] = "NOT_WINDOWS"
        return report
    try:
        report.update(_cim_snapshot())
        report["all_fixed_disks_observed"] = True
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        report["errors"].append("cim_unavailable_or_invalid")
    disks = {disk["device_id"]: disk for disk in report["fixed_logical_disks"]}
    for key in PATH_KEYS:
        row = {"role": key, "status": "UNKNOWN"}
        try:
            path = _local_path(str(layout[key]))
            row["configured_path"] = path
            row.update(_path_snapshot(path))
            resolved_disk = disks.get(row["resolved_disk"])
            if resolved_disk is None:
                row["status"] = "UNKNOWN"
                row["error"] = "resolved_disk_not_observed"
            else:
                row["resolved_disk_total_bytes"] = resolved_disk["total_bytes"]
                row["resolved_disk_free_bytes"] = resolved_disk["free_bytes"]
        except (OSError, ValueError, TypeError, KeyError, RuntimeError):
            row["error"] = "path_unresolved_or_unsupported"
        report["freqtrade_paths"].append(row)
    report["all_known_paths_resolved"] = all(row["status"] == "OBSERVED" for row in report["freqtrade_paths"])
    if report["all_fixed_disks_observed"] and report["all_known_paths_resolved"]:
        report["status"] = "COMPLETE"
    return report
