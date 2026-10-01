"""Allowlisted read-only Windows capacity/path observations, not readiness gates."""

import base64
import gzip
import hashlib
import json
import os
import platform
import re
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath


CLAIM_CUSTODY_TARGET = "root-ascent-20260909-v10-calendar-control-001"
CLAIM_CUSTODY_CLAIM = "cf6d18308d4146a4916edd3d60c1a63e"
CLAIM_CUSTODY_SCHEMA = "worker_claim_custody_readonly_v1"


def collect_claim_custody(contract, node_id, work, logs, outbox, evidence, exports):
    """Incident-scoped forensic read; no caller-selected paths or engine calls.

    Raw files stay in place. Hashes cover bytes actually read; log excerpts are
    redacted and explicitly not byte-for-byte exports. Bounds/denials are gaps,
    never proof that an execution or result did not exist.
    """
    if contract != {"schema": CLAIM_CUSTODY_SCHEMA, "task_id": CLAIM_CUSTODY_TARGET,
                    "claim_id": CLAIM_CUSTODY_CLAIM} or node_id != "local-01":
        raise ValueError("claim_custody_scope_mismatch")
    rows, gaps = [], []
    budget = [64 * 1024 * 1024]
    target = CLAIM_CUSTODY_TARGET

    def fault(role, code):
        gaps.append({"role": role, "code": code})

    def read(path, role, limit=4 * 1024 * 1024):
        try:
            st = path.lstat()
            if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                fault(role, "NON_REGULAR_OR_REPARSE"); return None
            if st.st_size > limit or st.st_size > budget[0]:
                fault(role, "BYTE_BOUND"); return None
            with path.open("rb") as handle:
                raw = handle.read(min(limit, budget[0]) + 1)
            if len(raw) > min(limit, budget[0]):
                fault(role, "GROWTH_BOUND"); return None
            budget[0] -= len(raw)
            after = path.stat()
            row = {"role": role, "name": path.name, "bytes_read": len(raw),
                   "sha256": hashlib.sha256(raw).hexdigest(),
                   "hash_scope": "BYTES_READ_NOT_ATOMIC_FILESYSTEM_SNAPSHOT",
                   "changed_during_read": (st.st_size, st.st_mtime_ns) != (after.st_size, after.st_mtime_ns)}
            rows.append(row)
            return raw, row
        except OSError as exc:
            fault(role, type(exc).__name__); return None

    def children(directory, role, maximum=2000):
        try:
            # Configured root may be a legitimate managed junction; nested
            # reparse objects are not followed. Never recursively scan a disk.
            if not directory.is_dir():
                fault(role, "DIRECTORY_UNAVAILABLE"); return []
            found = []
            for p in directory.iterdir():
                if len(found) >= maximum:
                    fault(role, "ENTRY_BOUND"); break
                found.append(p)
            return sorted(found, key=lambda p: p.name)
        except OSError as exc:
            fault(role, type(exc).__name__); return []

    # Diagnostic fields only. No config, token, lease material or command body.
    for name in ("active_task_state.json", "runtime_identity.json"):
        observed = read(Path(work) / name, "work/" + name)
        if observed:
            raw, row = observed
            try:
                obj = json.loads(raw)
                row["fields"] = {key: obj[key] for key in (
                    "task_id", "phase", "timestamp", "updated_at", "claim_id",
                    "runtime_instance_id", "worker_generation", "result_status")
                    if isinstance(obj.get(key), str) and len(obj[key]) < 256}
            except (ValueError, AttributeError):
                fault(row["role"], "INVALID_STATE_JSON")
    for role, directory in (("outbox/results", Path(outbox) / "results"),
                            ("outbox/evidence", Path(outbox) / "evidence"),
                            ("evidence", Path(evidence))):
        for p in children(directory, role):
            if target in p.name:
                observed = read(p, role)
                if observed:
                    # Identity/inventory only; recover original bytes separately
                    # after they are known to exist and their scope is validated.
                    observed[1]["body_returned"] = False
    run = Path(exports) / "quant_fabric_structured" / target
    for p in children(run, "original_run"):
        if p.suffix.lower() in (".zip", ".json", ".log", ".txt"):
            observed = read(p, "original_run", 32 * 1024 * 1024)
            if observed:
                observed[1]["body_returned"] = False
    matched_lines = 0
    for p in children(Path(logs), "logs", 100):
        if not re.fullmatch(r"worker_local-01\.log(?:\.\d+(?:\.gz)?)?", p.name):
            continue
        observed = read(p, "worker_log", 20 * 1024 * 1024)
        if not observed:
            continue
        raw, row = observed
        if p.suffix == ".gz":
            import io
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                    raw = stream.read(32 * 1024 * 1024 + 1)
                if len(raw) > 32 * 1024 * 1024:
                    fault("worker_log", "DECOMPRESSION_BOUND"); continue
            except (OSError, EOFError):
                fault("worker_log", "INVALID_GZIP"); continue
        excerpts = []
        timestamps = []
        for number, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
            timestamp = re.match(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d", line)
            if timestamp:
                if not timestamps: timestamps.append(timestamp.group())
                elif len(timestamps) == 1: timestamps.append(timestamp.group())
                else: timestamps[1] = timestamp.group()
            if target not in line and not re.match(r"2026-09-(?:10[T ]16:|11[T ]00:)", line):
                continue
            if matched_lines >= 1200:
                fault("worker_log", "EXCERPT_BOUND"); break
            matched_lines += 1
            if re.search(r"(?i)token|secret|password|authorization|api[_-]?key|bearer|https?://", line):
                line = "[REDACTED_DIAGNOSTIC_LINE]"
            excerpts.append({"line": number, "text": line[:1600]})
        row["redacted_excerpts"] = excerpts
        row["first_last_observed_log_time"] = timestamps
        row["log_time_zone"] = "LOCAL_FORMATTER_ZONE_NOT_PROVEN_BY_TEXT"
    return {"schema": CLAIM_CUSTODY_SCHEMA, "task_id_under_review": target,
            "claim_id_under_review": CLAIM_CUSTODY_CLAIM,
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True, "original_files_mutated": False,
            "rows": rows, "gaps": gaps, "result_status": "success",
            "status_ok": True, "scope_complete": not gaps,
            "absence_semantics": "BOUNDED_OBSERVATION_NOT_GLOBAL_NONEXECUTION_PROOF"}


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
