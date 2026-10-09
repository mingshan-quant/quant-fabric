"""Stage-one claimed SYSTEM preflight only; no private-channel setup or install.

Main owns the future worker_system_observability typed branch and result upload.
No action on import, no own evidence files, no credential/log/session-state files.
Queries are fixed package-authenticated code, not task-supplied PowerShell/CMD.
The Job proves owned process cleanup, not an OS network/filesystem sandbox.
"""
import base64
import ctypes
from datetime import datetime, timezone
import hashlib
import importlib
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import stat
import struct
import subprocess
import threading
import time

import qf_worker_lifecycle as custody
import qf_harness_maintenance as guarded
from qf_process_scope import ProcessScope
import qf_system_executable_custody as system_executable

CONTRACT = "qf-windows-private-preflight-20261009-v10"
TASK_ID = "qf-ft-upgrade-capacity-20261007-windows-private-preflight-010"
WORK = Path(r"C:\quant-fabric\workers\local-01\work")
POWERSHELL = Path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
TS_EXE = r"C:\Program Files\Tailscale\tailscale.exe"
PROFILE = Path(r"C:\Users\v1784")
KEY_FILES = (
    ("user_authorized_keys", Path(r"C:\Users\v1784\.ssh\authorized_keys"), True),
    ("administrators_authorized_keys", Path(r"C:\ProgramData\ssh\administrators_authorized_keys"), True),
    ("host_ed25519_public", Path(r"C:\ProgramData\ssh\ssh_host_ed25519_key.pub"), True),
    ("host_ed25519_private_metadata_only", Path(r"C:\ProgramData\ssh\ssh_host_ed25519_key"), False),
)
SERVICE_PATHS = {
    "Tailscale": (r"C:\Program Files\Tailscale\tailscaled.exe",),
    "sshd": (r"C:\Windows\System32\OpenSSH\sshd.exe", r"C:\Program Files\OpenSSH\sshd.exe"),
}
SOURCES = ("local_worker_client.py", "qf_windows_private_maintenance.py", "qf_worker_lifecycle.py",
           "qf_harness_maintenance.py", "qf_process_scope.py", "deepseek_harness_canary.py",
           "qf_system_executable_custody.py")
MAX_SECONDS = 90
MAX_OUTPUT = 65536
_PARAMS = {"maintenance_contract", "read_only", "no_model_call", "research_only", "trading_forbidden"}
_ENVELOPE = {"live_forbidden", "deploy_forbidden"}
_STATES = {"OBSERVED", "MISSING", "QUERY_UNAVAILABLE"}
_CODES = frozenset({"native_worker_required", "system_token_required", "fixed_task_required",
    "fixed_params_required", "literal_true_guards_required", "current_claim_required", "claim_changed",
    "original_work_required", "package_binding_required", "manifest_scope_required", "source_unbound",
    "source_mismatch", "package_changed", "unsafe_output", "query_failed", "query_timeout",
    "output_limit", "output_capture_failed", "whole_job_exit_unknown", "pipe_cleanup_unknown",
    "total_deadline_exceeded", "windows_job_required", "private_material_redacted",
    "public_key_format_rejected", "duplicate_json_key", "reparse_path_rejected", "hardlink_rejected",
    "nonregular_or_oversized_file", "file_changed_during_open", "file_changed_during_read",
    "unsafe_windows_path", "credential_like_content_redacted", "text_utf8_required"})

# Selection happens BEFORE stdout. Native CLI stderr, AuthURL, User, peers and
# Tailscale state/credential files are never returned or persisted by this code.
QUERY_SCRIPT = r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
function ExeMeta([string]$path) {
  if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return @{state='MISSING';path=$path} }
  $item=Get-Item -LiteralPath $path -Force
  $walk=$item
  while ($null -ne $walk) {
    if (($walk.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { return @{state='QUERY_UNAVAILABLE';path=$path} }
    if ($walk -is [IO.FileInfo]) { $walk=$walk.Directory } else { $walk=$walk.Parent }
  }
  if ($item.Length -gt 134217728) { return @{state='QUERY_UNAVAILABLE';path=$path} }
  return @{state='OBSERVED';path=$path;bytes=[long]$item.Length;
    sha256=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant();
    file_version=[string]$item.VersionInfo.FileVersion}
}
$services=@()
foreach ($name in @('Tailscale','sshd')) {
  $row=@{name=$name;state='QUERY_UNAVAILABLE';status=$null;startup=$null;executable=$null}
  $serviceFound=$false
  try {
    $svc=Get-Service -Name $name -ErrorAction Stop
    $serviceFound=$true
    $cim=@(Get-CimInstance Win32_Service -Filter "Name='$name'" -Property Name,PathName -OperationTimeoutSec 5)
    if ($cim.Count -ne 1) { throw 'finite_service_bound' }
    $row.state='OBSERVED'; $row.status=[string]$svc.Status; $row.startup=[string]$svc.StartType
    $path=$null; $raw=[string]$cim[0].PathName
    if ($raw -match '^"([^"]+\.exe)"(?:\s|$)') { $path=$Matches[1] }
    elseif ($raw -match '^([A-Za-z]:\\.+?\.exe)(?:\s|$)') { $path=$Matches[1] }
    $allowed=if ($name -eq 'Tailscale') { @('C:\Program Files\Tailscale\tailscaled.exe') }
      else { @('C:\Windows\System32\OpenSSH\sshd.exe','C:\Program Files\OpenSSH\sshd.exe') }
    if ($null -ne $path -and $allowed -contains $path) { $row.executable=ExeMeta $path }
    else { $row.executable=@{state='QUERY_UNAVAILABLE';path=$null} }
  } catch {
    if (-not $serviceFound -and $_.FullyQualifiedErrorId -like 'NoServiceFoundForGivenName*') { $row.state='MISSING' }
  }
  $services+=,$row
}
$capability=@{state='QUERY_UNAVAILABLE';name='OpenSSH.Server~~~~0.0.1.0';installation_state=$null}
try {
  $cap=@(Get-WindowsCapability -Online -Name 'OpenSSH.Server~~~~0.0.1.0' -ErrorAction Stop)
  if ($cap.Count -ne 1) { throw 'finite_capability_bound' }
  $capability.state='OBSERVED'; $capability.installation_state=[string]$cap[0].State
} catch {}
$user=@{state='QUERY_UNAVAILABLE';name='v1784';sid=$null;enabled=$null;administrator_direct_member=$null;membership_state='QUERY_UNAVAILABLE'}
try {
  $local=Get-LocalUser -Name 'v1784' -ErrorAction Stop
  $user.state='OBSERVED';$user.sid=[string]$local.SID.Value;$user.enabled=[bool]$local.Enabled
  try {
    $group=Get-LocalGroup -SID ([Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')) -ErrorAction Stop
    $members=@(Get-LocalGroupMember -Group $group -ErrorAction Stop)
    if ($members.Count -gt 128) { throw 'finite_membership_bound' }
    $user.administrator_direct_member=[bool](@($members | Where-Object { [string]$_.SID.Value -eq $user.sid }).Count -gt 0)
    $user.membership_state='OBSERVED'
  } catch {}
} catch {
  if ($_.FullyQualifiedErrorId -like 'UserNotFound*') { $user.state='MISSING' }
}
$tailscale=@{state='QUERY_UNAVAILABLE';executable=$null;version_state='QUERY_UNAVAILABLE';status_state='QUERY_UNAVAILABLE';
  current=@{Version=$null;BackendState=$null;TailscaleIPs=@();Online=$null;HostName=$null}}
try {
  $tailscale.executable=ExeMeta 'C:\Program Files\Tailscale\tailscale.exe'
  if ($tailscale.executable.state -eq 'MISSING') { $tailscale.state='MISSING' }
  elseif ($tailscale.executable.state -eq 'OBSERVED') {
    $version=@(& 'C:\Program Files\Tailscale\tailscale.exe' version 2>$null)
    if ($LASTEXITCODE -eq 0 -and $version.Count -ge 1 -and ($version -join "`n").Length -le 4096) {
      $tailscale.current.Version=[string]$version[0];$tailscale.version_state='OBSERVED'
    }
    $text=(& 'C:\Program Files\Tailscale\tailscale.exe' status --json 2>$null | Out-String)
    if ($LASTEXITCODE -eq 0 -and $text.Length -le 65536) {
      $ts=$text | ConvertFrom-Json
      $tailscale.current.BackendState=[string]$ts.BackendState
      $tailscale.current.TailscaleIPs=@($ts.TailscaleIPs)
      if ($null -ne $ts.Self) {
        if ($ts.Self.Online -is [bool]) { $tailscale.current.Online=$ts.Self.Online }
        $tailscale.current.HostName=[string]$ts.Self.HostName
      }
      $tailscale.status_state='OBSERVED'
    }
    $tailscale.state='OBSERVED'
  }
} catch {}
$adapters=@{state='QUERY_UNAVAILABLE';rows=@()}
try {
  $rows=@(Get-NetAdapter -Name 'Tailscale*' -IncludeHidden -ErrorAction Stop |
    Where-Object { $_.InterfaceDescription -match '^Tailscale(?: Tunnel)?$' } |
    Select-Object -First 9)
  if ($rows.Count -gt 8) { throw 'finite_adapter_bound' }
  $adapters.rows=@($rows | ForEach-Object { @{name=[string]$_.Name;description=[string]$_.InterfaceDescription;
    interface_index=[int]$_.ifIndex;status=[string]$_.Status} });$adapters.state='OBSERVED'
} catch {}
$listeners=@{state='QUERY_UNAVAILABLE';rows=@()}
try {
  $rows=@(Get-NetTCPConnection -LocalPort 22 -State Listen -ErrorAction Stop | Select-Object -First 17)
  if ($rows.Count -gt 16) { throw 'finite_listener_bound' }
  $listeners.rows=@($rows | ForEach-Object { $p=$null;try { $p=Get-Process -Id $_.OwningProcess -ErrorAction Stop } catch {}
    @{local_address=[string]$_.LocalAddress;local_port=22;pid=[int]$_.OwningProcess;
      process_name=if ($null -ne $p) { [string]$p.ProcessName } else { $null }} });$listeners.state='OBSERVED'
} catch {}
$result=@{schema='qf_windows_private_preflight_snapshot_v1';services=$services;capability=$capability;
  user=$user;tailscale=$tailscale;adapters=$adapters;listeners=$listeners}
$json=$result | ConvertTo-Json -Depth 8 -Compress
if ([Text.Encoding]::UTF8.GetByteCount($json) -gt 65536) { throw 'finite_output_bound' }
[Console]::Write($json)
"""
SCRIPT_SHA256 = custody._sha(QUERY_SCRIPT.encode())
SCOPE = {"contract": CONTRACT, "stage": "READ_ONLY_PREFLIGHT", "task_id": TASK_ID, "node_id": "local-01",
    "worker_token_sid": "S-1-5-18", "powershell": str(POWERSHELL), "script_sha256": SCRIPT_SHA256,
    "system_executable_custody": "FIXED_PATH_HELD_HANDLE_ACL_OFFLINE_MICROSOFT_SIGNATURE_V1",
    "tailscale_executable": TS_EXE, "target_local_user": "v1784", "max_seconds": MAX_SECONDS,
    "queries": ["Tailscale_sshd_services_and_fixed_executable_metadata", "OpenSSH.Server_capability",
        "Tailscale_version_status_current_node_projection", "v1784_local_user_and_direct_administrator_membership",
        "v1784_local_interactive_WTS_sessions", "Tailscale_adapters", "local_port_22_listeners",
        "fixed_SSH_authorized_keys_and_ed25519_public_key", "private_host_key_metadata_only"],
    "read_only": True, "no_model_call": True, "research_only": True, "trading_forbidden": True,
    "state_changes": False, "authentication_or_private_key_content_read": False,
    "tailscale_login": False, "install": False, "external_connection_test": False}


def _need(ok, code):
    if not ok:
        raise custody.CustodyError(code)


def _left(deadline):
    left = deadline - time.monotonic()
    _need(left > 0, "total_deadline_exceeded")
    return left


def _reason(exc):
    if isinstance(exc, custody.CustodyError) and (str(exc) in _CODES or
        re.fullmatch(r"system_executable_[a-z_]{1,64}", str(exc))):
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return "REQUIRED_FILE_MISSING"
    if isinstance(exc, PermissionError):
        return "ACCESS_DENIED"
    return "PREFLIGHT_FAILED_REDACTED"


def _claim(worker):
    claim = worker._current_claim_context
    _need(isinstance(worker.config, dict) and worker.config.get("current_task") == TASK_ID and
        isinstance(claim, dict) and claim.get("task_id") == TASK_ID and all(isinstance(claim.get(k), str)
        and 0 < len(claim[k]) <= 256 and not any(ord(c) < 32 for c in claim[k])
        for k in ("claim_id", "lease_token", "worker_generation")) and
        claim["worker_generation"] == worker._runtime_instance_id, "current_claim_required")
    return {k: claim[k] for k in ("task_id", "claim_id", "lease_token", "worker_generation")}


def _authenticate(worker, deadline):
    _need(guarded._windows_path(str(worker.work_dir)) == guarded._windows_path(str(WORK)), "original_work_required")
    custody._plain(Path(__file__))
    package = Path(__file__).parent
    native = guarded._windows_path(str(package))
    _need(guarded._windows_path(str(WORK)) / "worker_releases" in native.parents, "package_binding_required")
    pointer_raw = custody._read(WORK / "active_worker_release.json", custody.MAX_CURRENT_BYTES)
    manifest_raw = custody._read(package / "worker_release_manifest.json", 2 * 1024 * 1024)
    pointer, manifest = custody._json(pointer_raw), custody._json(manifest_raw)
    _need(isinstance(pointer, dict) and isinstance(manifest, dict), "package_binding_required")
    identity = custody._sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    _need(pointer.get("node_id") == "local-01" and guarded._windows_path(pointer.get("release_dir")) == native and
        pointer.get("manifest_identity_hash") == identity == pointer.get("task_pinned_manifest_identity_hash") and
        all(isinstance(manifest.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", manifest[k]) and
            pointer.get(k) == manifest[k] for k in ("source_hash", "package_hash")) and
        manifest["source_hash"] == worker._runtime_source_hash, "package_binding_required")
    _need(custody._encoded(manifest.get("windows_private_maintenance")) == custody._encoded(SCOPE), "manifest_scope_required")
    files = manifest.get("files")
    _need(isinstance(files, list) and 0 < len(files) <= 10000, "source_unbound")
    pins, seen = {}, set()
    for item in files:
        _need(isinstance(item, dict) and isinstance(item.get("path"), str), "source_unbound")
        name = item["path"]
        _need(name and "\\" not in name and not name.startswith("/") and "//" not in name, "source_unbound")
        guarded._windows_path("C:\\" + name.replace("/", "\\"))
        _need(name.casefold() not in seen, "source_unbound")
        seen.add(name.casefold())
        if name in SOURCES:
            _left(deadline)
            raw = custody._read(package / name, 4 * 1024 * 1024)
            _need(type(item.get("size_bytes")) is int and item["size_bytes"] == len(raw) and
                  item.get("sha256") == custody._sha(raw), "source_mismatch")
            pins[name] = {"sha256": custody._sha(raw), "bytes": len(raw)}
    _need(set(pins) == set(SOURCES) and pins["local_worker_client.py"]["sha256"] == manifest["source_hash"], "source_unbound")
    harness = importlib.import_module("deepseek_harness_canary")
    scope_module = importlib.import_module("qf_process_scope")
    _need(all(Path(module.__file__).parent == package for module in (custody, guarded, harness, scope_module, system_executable)), "source_mismatch")
    _need(harness._is_system_process() is True, "system_token_required")
    return {"package": package, "pins": pins, "pointer_raw": pointer_raw, "manifest_raw": manifest_raw,
            "manifest_identity": identity}


def _gate(worker, claim, context, deadline):
    _left(deadline)
    _need(_claim(worker) == claim, "claim_changed")
    _need(custody._read(WORK / "active_worker_release.json", custody.MAX_CURRENT_BYTES) == context["pointer_raw"] and
        custody._read(context["package"] / "worker_release_manifest.json", 2 * 1024 * 1024) == context["manifest_raw"], "package_changed")
    for name, pin in context["pins"].items():
        _left(deadline)
        raw = custody._read(context["package"] / name, 4 * 1024 * 1024)
        _need(custody._sha(raw) == pin["sha256"] and len(raw) == pin["bytes"], "package_changed")


def _text(value, maximum=256):
    _need(isinstance(value, str) and 0 < len(value) <= maximum and all(ord(c) >= 32 for c in value), "unsafe_output")
    guarded._safe_text(value.encode())
    return value


def _exact(value, keys):
    _need(isinstance(value, dict) and set(value) == set(keys), "unsafe_output")


def _exe(value, allowed):
    _need(isinstance(value, dict) and value.get("state") in _STATES, "unsafe_output")
    expected = {"state", "path"} | ({"bytes", "sha256", "file_version"} if value["state"] == "OBSERVED" else set())
    _exact(value, expected)
    if value["path"] is not None:
        _need(guarded._windows_path(value["path"]) in [guarded._windows_path(p) for p in allowed], "unsafe_output")
    _need(value["state"] != "OBSERVED" or value["path"] is not None, "unsafe_output")
    if value["state"] == "OBSERVED":
        _need(type(value["bytes"]) is int and 0 < value["bytes"] <= 128 * 1024 * 1024 and
              isinstance(value["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", value["sha256"]), "unsafe_output")
        _text(value["file_version"], 128)
    return value


def _snapshot(raw):
    data = custody._json(raw)
    _exact(data, ("schema", "services", "capability", "user", "tailscale", "adapters", "listeners"))
    _need(data["schema"] == "qf_windows_private_preflight_snapshot_v1", "unsafe_output")
    _need(isinstance(data["services"], list) and len(data["services"]) == 2, "unsafe_output")
    _need({s.get("name") for s in data["services"] if isinstance(s, dict)} == {"Tailscale", "sshd"}, "unsafe_output")
    for service in data["services"]:
        _exact(service, ("name", "state", "status", "startup", "executable"))
        _need(service["state"] in _STATES, "unsafe_output")
        _need(service["status"] is None or service["status"] in {"Running", "Stopped", "StartPending", "StopPending",
              "ContinuePending", "PausePending", "Paused"}, "unsafe_output")
        _need(service["startup"] is None or service["startup"] in {"Automatic", "Manual", "Disabled"}, "unsafe_output")
        if service["executable"] is not None:
            _exe(service["executable"], SERVICE_PATHS[service["name"]])
    cap = data["capability"]
    _exact(cap, ("state", "name", "installation_state"))
    _need(cap["state"] in _STATES and cap["name"] == "OpenSSH.Server~~~~0.0.1.0" and
          (cap["installation_state"] is None or cap["installation_state"] in
           {"Installed", "NotPresent", "Staged", "InstallPending", "UninstallPending"}), "unsafe_output")
    user = data["user"]
    _exact(user, ("state", "name", "sid", "enabled", "administrator_direct_member", "membership_state"))
    _need(user["state"] in _STATES and user["name"] == "v1784" and user["membership_state"] in _STATES and
          (user["sid"] is None or isinstance(user["sid"], str) and re.fullmatch(r"S-1-5-21-(?:[0-9]{1,10}-){3}[0-9]{1,10}", user["sid"])), "unsafe_output")
    _need(all(user[k] is None or type(user[k]) is bool for k in ("enabled", "administrator_direct_member")), "unsafe_output")
    _need(user["state"] != "OBSERVED" or user["sid"] is not None and type(user["enabled"]) is bool, "unsafe_output")
    _need(user["membership_state"] != "OBSERVED" or type(user["administrator_direct_member"]) is bool, "unsafe_output")
    ts = data["tailscale"]
    _exact(ts, ("state", "executable", "version_state", "status_state", "current"))
    _need(all(ts[k] in _STATES for k in ("state", "version_state", "status_state")), "unsafe_output")
    if ts["executable"] is not None:
        _exe(ts["executable"], (TS_EXE,))
    current = ts["current"]
    _exact(current, ("Version", "BackendState", "TailscaleIPs", "Online", "HostName"))
    if current["Version"] is not None:
        _need(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]{1,80})?", _text(current["Version"], 128)), "unsafe_output")
    _need(current["BackendState"] is None or current["BackendState"] in
          {"NoState", "InUseOtherUser", "NeedsLogin", "NeedsMachineAuth", "Stopped", "Starting", "Running"}, "unsafe_output")
    _need(current["Online"] is None or type(current["Online"]) is bool, "unsafe_output")
    if current["HostName"] is not None:
        _need(re.fullmatch(r"[A-Za-z0-9_.-]{1,253}", _text(current["HostName"], 253)), "unsafe_output")
    _need(isinstance(current["TailscaleIPs"], list) and len(current["TailscaleIPs"]) <= 8, "unsafe_output")
    for address in current["TailscaleIPs"]:
        parsed = ipaddress.ip_address(_text(address, 64))
        _need(parsed in ipaddress.ip_network("100.64.0.0/10") or
              parsed in ipaddress.ip_network("fd7a:115c:a1e0::/48"), "unsafe_output")
    for section, maximum in (("adapters", 8), ("listeners", 16)):
        _exact(data[section], ("state", "rows"))
        _need(data[section]["state"] in _STATES and isinstance(data[section]["rows"], list) and
              len(data[section]["rows"]) <= maximum, "unsafe_output")
    for adapter in data["adapters"]["rows"]:
        _exact(adapter, ("name", "description", "interface_index", "status"))
        _need(re.fullmatch(r"(?i)Tailscale[A-Za-z0-9 _.-]*", _text(adapter["name"], 128)) and
              adapter["description"] in {"Tailscale", "Tailscale Tunnel"} and
              type(adapter["interface_index"]) is int and 0 < adapter["interface_index"] <= 2**31 - 1 and
              adapter["status"] in {"Up", "Down", "Disabled", "Disconnected", "Not Present", "Unknown", "Dormant", "LowerLayerDown"}, "unsafe_output")
    for listener in data["listeners"]["rows"]:
        _exact(listener, ("local_address", "local_port", "pid", "process_name"))
        ipaddress.ip_address(_text(listener["local_address"], 64))
        _need(type(listener["local_port"]) is int and listener["local_port"] == 22 and
              type(listener["pid"]) is int and 0 <= listener["pid"] <= 2**32 - 1, "unsafe_output")
        if listener["process_name"] is not None:
            _need(re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", _text(listener["process_name"], 64)), "unsafe_output")
    guarded._safe_text(custody._encoded(data))
    return data


def _execute_query(deadline, evidence):
    evidence["failure_stage"] = "FIXED_EXECUTABLE_NATIVE_CUSTODY"
    try:
        with system_executable.PowerShellCustody(POWERSHELL, deadline) as executable:
            evidence["system_executable_custody"] = executable.evidence
            return _execute_query_held(deadline, evidence, executable)
    except Exception as exc:
        diagnostic = getattr(exc, "system_executable_diagnostics", None)
        if isinstance(diagnostic, dict):
            evidence["system_executable_custody"] = diagnostic
        record = evidence.setdefault("query_run", {"executable": str(POWERSHELL),
            "pid": None, "started_at_utc": None, "validation": {
                "query_process_started": False, "content_validation_complete": False}})
        record["first_cause"] = record.get("first_cause") or _reason(exc)
        raise


def _execute_query_held(deadline, evidence, executable):
    record = {"executable": str(POWERSHELL), "script_sha256": SCRIPT_SHA256,
        "started_at_utc": None, "pid": None, "window": "CREATE_NO_WINDOW",
        "shell": False, "first_cause": None, "cleanup_errors": [], "whole_job": None,
        "validation": {"substep": "FIXED_EXECUTABLE_METADATA", "content_read": False,
            "content_read_attempted": False, "content_validation_complete": False,
            "query_process_started": False, "hardlink_exception": False}}
    evidence["query_run"] = record
    validation = record["validation"]
    evidence["failure_stage"] = "FIXED_EXECUTABLE_METADATA"
    try:
        _left(deadline)
        info = POWERSHELL.lstat()
        validation.update(observed_at_utc=datetime.now(timezone.utc).isoformat(),
            bytes=info.st_size, link_count=info.st_nlink, device=info.st_dev,
            file_id=info.st_ino, identity_basis="LSTAT_NOT_HELD_NATIVE_HANDLE",
            regular_file=stat.S_ISREG(info.st_mode), symbolic_link=stat.S_ISLNK(info.st_mode),
            reparse_point=bool(getattr(info, "st_file_attributes", 0) & 0x400))
        validation["substep"] = "FIXED_EXECUTABLE_PHYSICAL_CUSTODY"
        evidence["failure_stage"] = "FIXED_EXECUTABLE_PHYSICAL_CUSTODY"
        executable.check()
        validation.update(executable.evidence)
        validation["hardlink_exception"] = info.st_nlink > 1
        validation["substep"] = "FIXED_EXECUTABLE_IDENTITY_READ"
        evidence["failure_stage"] = "FIXED_EXECUTABLE_IDENTITY_READ"
        validation.update(content_read_attempted=True, content_read=None)
        validation.update(content_read=True, content_validation_complete=True)
        evidence["powershell_sha256"] = executable.sha256
    except Exception as exc:
        record["first_cause"] = _reason(exc)
        validation["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        raise
    encoded = base64.b64encode(QUERY_SCRIPT.encode("utf-16le")).decode("ascii")
    argv = [str(POWERSHELL), "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    env = {"SystemRoot": r"C:\Windows", "WINDIR": r"C:\Windows", "PATH": r"C:\Windows\System32",
           "PSModulePath": r"C:\Windows\System32\WindowsPowerShell\v1.0\Modules"}
    validation["substep"] = "OWNED_QUERY_JOB"
    evidence["failure_stage"] = "FIXED_LOCAL_QUERIES"
    scope, proc, readers = None, None, []
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    counts = {"stdout": 0, "stderr": 0}
    overflow, capture_error = threading.Event(), threading.Event()
    def drain(stream, name):
        try:
            while chunk := stream.read(4096):
                counts[name] += len(chunk)
                if len(buffers[name]) + len(chunk) > MAX_OUTPUT:
                    overflow.set()
                else:
                    buffers[name].extend(chunk)
        except Exception:
            capture_error.set()
    try:
        _left(deadline)
        scope = ProcessScope()
        _need(scope.platform == "windows_job", "windows_job_required")
        executable.check()
        record["started_at_utc"] = datetime.now(timezone.utc).isoformat()
        proc = scope.launch(argv, cwd=str(WORK), env=env, shell=False, close_fds=True,
            creationflags=0x08000000, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        record["pid"] = proc.pid
        validation["query_process_started"] = True
        _need(scope.containment_established, "windows_job_required")
        for name in buffers:
            reader = threading.Thread(target=drain, args=(getattr(proc, name), name), daemon=True)
            reader.start()
            readers.append(reader)
        end = min(deadline - 3, time.monotonic() + 75)
        while proc.poll() is None:
            _need(time.monotonic() < end, "query_timeout")
            _need(not overflow.is_set(), "output_limit")
            time.sleep(min(.05, max(0, end - time.monotonic())))
        record["returncode"] = proc.returncode
        _need(proc.returncode == 0, "query_failed")
    except Exception as exc:
        record["first_cause"] = _reason(exc)
    finally:
        if scope is not None:
            try:
                record["whole_job"] = scope.finish(timeout=min(2, max(0, deadline - time.monotonic())))
            except Exception:
                record["cleanup_errors"].append("job_finish_failed")
        for reader in readers:
            try:
                reader.join(timeout=min(.2, max(0, deadline - time.monotonic())))
            except Exception:
                record["cleanup_errors"].append("pipe_join_failed")
        alive = False
        for reader in readers:
            try:
                alive = reader.is_alive() or alive
            except Exception:
                alive = True
                record["cleanup_errors"].append("pipe_state_unknown")
        if alive:
            record["cleanup_errors"].append("pipe_readers_alive")
        if proc is not None and not alive:
            for name in buffers:
                try:
                    getattr(proc, name).close()
                except Exception:
                    record["cleanup_errors"].append("pipe_close_failed")
        proof = record["whole_job"]
        if not (isinstance(proof, dict) and proof.get("platform") == "windows_job" and
            proof.get("tree_exit_confirmed") is True and proof.get("active_processes") == 0 and
            proof.get("containment_established") is True and proof.get("close_succeeded") is True):
            record["first_cause"] = record["first_cause"] or "whole_job_exit_unknown"
        if record["cleanup_errors"]:
            record["first_cause"] = record["first_cause"] or "pipe_cleanup_unknown"
        if overflow.is_set() or capture_error.is_set():
            record["first_cause"] = record["first_cause"] or ("output_limit" if overflow.is_set() else "output_capture_failed")
        record.update(finished_at_utc=datetime.now(timezone.utc).isoformat(), stdout_bytes=counts["stdout"],
            stderr_bytes=counts["stderr"], raw_stdout_returned=False, raw_stderr_returned=False)
    _need(record["first_cause"] is None, record["first_cause"] or "query_failed")
    _left(deadline)
    executable.check()
    return _snapshot(bytes(buffers["stdout"]))


def _key_metadata(deadline):
    result = []
    for role, path, public_read in KEY_FILES:
        _left(deadline)
        guarded._windows_path(str(path))
        record = {"role": role, "path": str(path), "content_read": False, "state": "QUERY_UNAVAILABLE"}
        try:
            custody._plain(path)
            info = path.lstat()
            _need(stat.S_ISREG(info.st_mode) and info.st_size <= 65536, "nonregular_or_oversized_file")
            record.update(state="OBSERVED", bytes=info.st_size, mtime_ns=info.st_mtime_ns)
            if public_read:
                raw = custody._read(path, 65536)
                text = guarded._safe_text(raw)
                keys = []
                for line in text.splitlines():
                    if line.lstrip().startswith("#"):
                        continue
                    match = re.search(r"(?:^|\s)ssh-ed25519\s+([A-Za-z0-9+/=]+)(?:\s|$)", line)
                    if match:
                        blob = base64.b64decode(match[1], validate=True)
                        _need(len(blob) == 51 and struct.unpack(">I", blob[:4])[0] == 11 and
                            blob[4:15] == b"ssh-ed25519" and struct.unpack(">I", blob[15:19])[0] == 32,
                            "public_key_format_rejected")
                        _need(base64.b64encode(blob).decode() == match[1], "public_key_format_rejected")
                        keys.append("ssh-ed25519 " + match[1])
                _need(len(keys) <= 32, "output_limit")
                record.update(content_read=True, sha256=custody._sha(raw), public_ed25519=keys,
                    comments_options_other_algorithms_returned=False)
            else:
                record["hash"] = "NOT_READ_PRIVATE_FILE_METADATA_ONLY"
        except FileNotFoundError:
            record["state"] = "MISSING"
        except (custody.CustodyError, OSError, ValueError):
            record.update(state="QUERY_UNAVAILABLE", failure_reason="KEY_METADATA_HELD_REDACTED")
        result.append(record)
    return result


class _SessionInfo(ctypes.Structure):
    _fields_ = [("SessionId", ctypes.c_uint32), ("Name", ctypes.c_void_p), ("State", ctypes.c_int32)]


def _sessions(deadline):
    """Local WTS queries only; no quser/CMD/Add-Type/compiler or client identities."""
    result = {"state": "QUERY_UNAVAILABLE", "rows": [], "identity_basis": "WTS_USERNAME_AND_NATIVE_LOCAL_COMPUTER_DOMAIN",
              "directory_existence_is_login": False, "local_login_verified": False}
    try:
        _left(deadline)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        wts = ctypes.WinDLL("wtsapi32", use_last_error=True)
        kernel.GetComputerNameW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        kernel.GetComputerNameW.restype = ctypes.c_int32
        machine = ctypes.create_unicode_buffer(256)
        size = ctypes.c_uint32(256)
        if not kernel.GetComputerNameW(machine, ctypes.byref(size)):
            return result
        wts.WTSEnumerateSessionsW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.POINTER(ctypes.POINTER(_SessionInfo)), ctypes.POINTER(ctypes.c_uint32)]
        wts.WTSEnumerateSessionsW.restype = ctypes.c_int32
        wts.WTSQuerySessionInformationW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32,
            ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32)]
        wts.WTSQuerySessionInformationW.restype = ctypes.c_int32
        wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
        def field(session, kind):
            pointer, length = ctypes.c_void_p(), ctypes.c_uint32()
            try:
                if not wts.WTSQuerySessionInformationW(None, session, kind, ctypes.byref(pointer), ctypes.byref(length)):
                    raise ValueError("unavailable")
                if not pointer.value or not 0 < length.value <= 512 or length.value % 2:
                    raise ValueError("unavailable")
                return ctypes.string_at(pointer, length.value).decode("utf-16le").rstrip("\x00")
            finally:
                if pointer.value:
                    wts.WTSFreeMemory(pointer)
        rows, count = ctypes.POINTER(_SessionInfo)(), ctypes.c_uint32()
        try:
            if not wts.WTSEnumerateSessionsW(None, 0, 1, ctypes.byref(rows), ctypes.byref(count)):
                return result
            _need(count.value <= 128, "output_limit")
            states = ("Active", "Connected", "ConnectQuery", "Shadow", "Disconnected", "Idle", "Listen", "Reset", "Down", "Init")
            for index in range(count.value):
                _left(deadline)
                row = rows[index]
                name = field(row.SessionId, 5)
                if name.casefold() != "v1784":
                    continue
                domain = field(row.SessionId, 7)
                if domain.casefold() not in (machine.value.casefold(), "."):
                    continue
                _need(0 <= row.State < len(states), "unsafe_output")
                result["rows"].append({"session_id": row.SessionId, "state": states[row.State], "local_account_match": True})
            result.update(state="OBSERVED", local_login_verified=any(r["state"] in
                ("Active", "Disconnected") for r in result["rows"]))
        finally:
            if rows:
                wts.WTSFreeMemory(rows)
    except (OSError, ValueError, AttributeError):
        result.update(state="QUERY_UNAVAILABLE", rows=[], local_login_verified=False)
    return result


def run_preflight(task_id, params, *, worker):
    deadline = time.monotonic() + MAX_SECONDS
    evidence = {"contract": CONTRACT, "status_ok": False, "phase": "VALIDATING", "read_only": True,
        "no_model_call": True, "research_only": True, "trading_forbidden": True, "max_seconds": MAX_SECONDS,
        "legacy_fallthrough_allowed": False, "state_mutations_requested": False, "own_files_written": False,
        "private_key_content_read": False, "tailscale_state_or_authkey_files_read": False,
        "tailscale_login_invoked": False, "windows_tailscale_login_qualified": False,
        "private_channel_qualified": False, "channel_state": "NOT_TESTED_NO_LOGIN_OR_EXTERNAL_CONNECTION",
        "install_invoked": False, "service_firewall_or_driver_change": False, "result_accepted": False,
        "root_scope": "OWNER_ZERO_MODEL_MAINTENANCE_PREFLIGHT_NOT_MONEY",
        "network_sandbox": "NOT_CLAIMED_JOB_IS_PROCESS_CONTAINMENT_ONLY"}
    try:
        _need(platform.system() == "Windows" and worker.node_id == "local-01", "native_worker_required")
        _need(task_id == TASK_ID, "fixed_task_required")
        _need(isinstance(params, dict) and _PARAMS <= set(params) <= _PARAMS | _ENVELOPE and
              params.get("maintenance_contract") == CONTRACT, "fixed_params_required")
        _need(all(params[k] is True for k in set(params) - {"maintenance_contract"}), "literal_true_guards_required")
        claim = _claim(worker)
        evidence["failure_stage"] = "PACKAGE_AND_SYSTEM_TOKEN"
        context = _authenticate(worker, deadline)
        evidence.update(package_manifest_identity=context["manifest_identity"], worker_token_sid="S-1-5-18",
            claim_id_sha256=custody._sha(claim["claim_id"].encode()),
            generation_sha256=custody._sha(claim["worker_generation"].encode()))
        _gate(worker, claim, context, deadline)
        evidence["failure_stage"] = "FIXED_LOCAL_QUERIES"
        evidence["snapshot"] = _execute_query(deadline, evidence)
        _gate(worker, claim, context, deadline)
        evidence["failure_stage"] = "LOCAL_SESSION_AND_PUBLIC_KEY_METADATA"
        evidence["interactive_sessions"] = _sessions(deadline)
        custody._plain(PROFILE)
        evidence["profile_directory"] = {"path": str(PROFILE), "exists": PROFILE.is_dir(),
                                         "existence_is_local_account_or_login_proof": False}
        evidence["ssh_key_metadata"] = _key_metadata(deadline)
        _gate(worker, claim, context, deadline)
        snapshot = evidence["snapshot"]
        states = [row["state"] for row in snapshot["services"]]
        states += [(row.get("executable") or {}).get("state", "QUERY_UNAVAILABLE")
                   for row in snapshot["services"]]
        states += [(snapshot["tailscale"].get("executable") or {}).get("state", "QUERY_UNAVAILABLE")]
        states += [snapshot[k]["state"] for k in ("capability", "user", "tailscale", "adapters", "listeners")]
        states += [snapshot["user"]["membership_state"], snapshot["tailscale"]["version_state"],
                   snapshot["tailscale"]["status_state"], evidence["interactive_sessions"]["state"]]
        states += [row["state"] for row in evidence["ssh_key_metadata"]]
        evidence.update(status_ok=True, phase="PREFLIGHT_OBSERVED_NOT_CHANNEL_OR_CHANGE_QUALIFICATION",
            scope_complete="QUERY_UNAVAILABLE" not in states, failure_stage=None,
            administrator_membership_semantics="DIRECT_LOCAL_GROUP_MEMBER_ONLY_NOT_SYSTEM_WORKER_PRIVILEGE",
            listener_scope="LOCAL_LISTENERS_PORT_22_NO_REMOTE_CONNECTIONS")
    except Exception as exc:
        evidence.update(phase="PREFLIGHT_HELD", first_cause=_reason(exc))
    return evidence

