"""Bounded native configuration provenance; never export a config/command body."""
import base64
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys
import time

import qf_system_executable_custody as system_executable

import qf_d_readonly_bootstrap as b
from qf_d_storage.checkpoint import plain

KEYS = ('research_d_io_binding_ref', 'research_d_io_required')
MAX_CONFIG = 256 * 1024


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def safe_project_path(value):
    b.need(type(value) is str and len(value) <= 240 and not any(ord(x) < 32 for x in value),
           'origin_path_shape')
    p = PureWindowsPath(value)
    b.need(p.drive.upper() in ('C:', 'D:') and p.is_absolute()
           and len(p.parts) >= 3 and p.parts[1].lower() == 'quant-fabric'
           and not any(x in ('.', '..') or ':' in x for x in p.parts[1:]), 'origin_path_scope')
    return str(p)


def selected(config):
    """Malformed values are reported by type, not stringified into evidence."""
    out = {}
    for key in KEYS:
        value = config.get(key)
        out[key] = {'present': key in config, 'is_null': value is None}
        if key == 'research_d_io_required':
            out[key]['value'] = value if type(value) is bool else None
            out[key]['valid_type'] = value is None or type(value) is bool
        elif value is not None:
            valid = (type(value) is dict and set(value) == {'path', 'sha256'}
                     and type(value.get('sha256')) is str
                     and re.fullmatch('[0-9a-f]{64}', value['sha256']) is not None)
            try:
                path = safe_project_path(value['path']) if valid else None
            except (KeyError, TypeError, ValueError):
                valid = False
            out[key]['valid_type'] = valid
            if valid:
                out[key]['reference'] = {'path': path, 'sha256': value['sha256']}
    return out


def config_snapshot(worker):
    path = Path(worker.config_path)
    plain(path)
    raw = b.read(path, MAX_CONFIG)
    disk = b.strict_json(raw)
    b.need(type(disk) is dict and type(worker.config) is dict, 'origin_config_object')
    projection = {'actual_config_path': str(path), 'config_sha256': digest(raw),
                  'memory': selected(worker.config), 'disk': selected(disk),
                  'binding_keys_equal': all((k in worker.config) == (k in disk)
                      and worker.config.get(k) == disk.get(k) for k in KEYS)}
    return raw, disk, projection


def referenced_metadata(reference, *, reader=b.read, path_factory=Path):
    if reference is None:
        return {'status': 'NO_REFERENCE_NOT_DISK_WIDE_ABSENCE'}
    p = selected({KEYS[0]: reference})[KEYS[0]]
    if not p.get('valid_type'):
        return {'status': 'INVALID_REFERENCE_NO_READ'}
    path = PureWindowsPath(p['reference']['path'])
    # Do not reopen a refused Harness status or redirect this narrow probe to credentials.
    if (path.suffix.lower() != '.json' or path.name.lower() == 'status.json'
            or path.name.lower().startswith('worker_config')
            or any('dsh' in x.lower() or 'deepseek' in x.lower() for x in path.parts)):
        return {'status': 'OUTSIDE_BINDING_READ_CONTRACT_NO_READ'}
    try:
        raw = reader(path_factory(str(path)), MAX_CONFIG)
    except FileNotFoundError:
        return {'status': 'REFERENCED_FILE_MISSING', 'path': str(path)}
    except (OSError, ValueError):
        return {'status': 'REFERENCED_FILE_UNREADABLE', 'path': str(path)}
    if digest(raw) != reference['sha256']:
        return {'status': 'REFERENCED_HASH_MISMATCH', 'path': str(path), 'observed_sha256': digest(raw)}
    value = b.strict_json(raw)
    b.need(type(value) is dict, 'origin_binding_object')
    root = safe_project_path(value['checkpoint_root'])
    b.need(PureWindowsPath(root).drive.upper() == 'D:', 'origin_checkpoint_D_required')
    checkpoint = path_factory(root)
    plain(checkpoint)
    return {'status': 'REFERENCED_BYTES_VERIFIED_NOT_ADOPTED', 'path': str(path),
            'binding_sha256': digest(raw), 'checkpoint_root': root,
            'checkpoint_directory_exists': checkpoint.is_dir(),
            'head_exists': (checkpoint / 'checkpoint.json').is_file(),
            'pending_intent_exists': (checkpoint / 'pending.json').exists()}


# Fixed query: the held, native-chain-bound Host and ONE original scheduled task. No disk scan,
# task update, script installation, commandline/config body, or secret field export.
HOST_SCRIPT = r'''
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
function Digest([string]$s) {
 $h=[Security.Cryptography.SHA256]::Create()
 try { return ([BitConverter]::ToString($h.ComputeHash([Text.Encoding]::UTF8.GetBytes($s)))).Replace('-','').ToLower() } finally {$h.Dispose()}
}
function Arguments([string]$s,[bool]$includesExe) {
 # These are native startup arguments, not a PowerShell script. Accept only
 # the literal quote subset emitted by the original WorkerHost installer.
 if ([string]::IsNullOrEmpty($s) -or $s.Length -gt 2048) {throw 'host_argv_bound'}
 if ($s -match '[\x00-\x08\x0a-\x1f\x7f]') {throw 'host_argv_contract'}
 if ($includesExe -and $s -match '^[ \t]') {throw 'host_argv_contract'}
 $inputText=$s.Trim([char[]]@([char]32,[char]9))
 $pattern='\G[ \t]*(?:"(?<quoted>[^"\x00-\x1f]+)"|(?<bare>[^" \t\x00-\x1f]+))(?=[ \t]|\z)'
 $matches=[regex]::Matches($inputText,$pattern,[Text.RegularExpressions.RegexOptions]::CultureInvariant,[TimeSpan]::FromMilliseconds(250))
 if ($matches.Count -gt 32) {throw 'host_argv_bound'}
 $t=[Collections.Generic.List[string]]::new();$end=0
 foreach($m in $matches) {
  if ($m.Index -ne $end) {throw 'host_argv_contract'}
  $end=$m.Index+$m.Length
  if ($m.Groups['quoted'].Success) {
   $v=$m.Groups['quoted'].Value
   # An ending backslash would escape the native closing quote. Escaped or
   # embedded quotes are outside the installer contract, never reinterpreted.
   if ($v.EndsWith('\')) {throw 'host_argv_contract'}
  } else {$v=$m.Groups['bare'].Value}
  $t.Add($v)
 }
 if ($end -ne $inputText.Length -or $t.Count -eq 0) {throw 'host_argv_contract'}
 $i=0
 if ($includesExe) {
  if ($t[0] -ine 'powershell.exe' -and $t[0] -ine 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe') {throw 'host_argv_contract'}
  $i=1
 }
 $o=@{};$seen=@{};$foundFile=$false
 while($i -lt $t.Count) {
  $key=$t[$i].ToLowerInvariant();$i++
  if ($seen.ContainsKey($key)) {throw 'host_argv_contract'}
  $seen[$key]=$true
  if ($key -eq '-noprofile') {continue}
  if ($key -eq '-executionpolicy') {
   if ($i -ge $t.Count -or $t[$i] -ine 'Bypass') {throw 'host_argv_contract'}
   $i++;continue
  }
  if ($key -eq '-file') {
   if ($i -ge $t.Count) {throw 'host_argv_contract'}
   $o['-File']=$t[$i];$i++;$foundFile=$true;break
  }
  throw 'host_argv_contract'
 }
 if (-not $foundFile -or $seen.Count -ne 3 -or -not $seen.ContainsKey('-noprofile') -or
     -not $seen.ContainsKey('-executionpolicy')) {throw 'host_argv_contract'}
 while($i -lt $t.Count) {
  $key=$t[$i].ToLowerInvariant();$i++
  if ($key -notin @('-nodeid','-configpath') -or $o.ContainsKey($key) -or $i -ge $t.Count) {throw 'host_argv_contract'}
  $o[$key]=$t[$i];$i++
 }
 if ($o.Count -ne 3 -or -not $o.ContainsKey('-nodeid') -or -not $o.ContainsKey('-configpath')) {throw 'host_argv_contract'}
 if ($o['-NodeId'] -cne 'local-01' -or $o['-ConfigPath'] -notmatch '^[CD]:\\quant-fabric\\[^\r\n]{1,210}$' -or
     $o['-File'] -notmatch '^C:\\quant-fabric\\[^\r\n]{1,210}\\WorkerHost.ps1$') {throw 'host_argv_scope'}
 return @{config_path=$o['-ConfigPath'];host_path=$o['-File'];node_id=$o['-NodeId'];argv_sha256=(Digest $s)}
}
$phase='PARENT_PROCESS'
try {
$parents=@(Get-CimInstance Win32_Process -Filter 'ProcessId=__HOST_PID__' -Property ProcessId,CommandLine,ExecutablePath -OperationTimeoutSec 3)
if ($parents.Count -ne 1) {throw 'host_parent_unproven'}
$parent=$parents[0]
if ($parent.ProcessId -ne __HOST_PID__ -or $parent.ExecutablePath -ine 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe') {throw 'host_parent_unproven'}
$phase='SCHEDULED_TASK'
$task=Get-ScheduledTask -TaskName 'QuantFabric WorkerHost local-01' -ErrorAction Stop
if (@($task).Count -ne 1) {throw 'host_task_action'}
$actions=@($task.Actions)
if($actions.Count -ne 1 -or [IO.Path]::GetFileName($actions[0].Execute) -ine 'powershell.exe') {throw 'host_task_action'}
$phase='PARENT_ARGUMENTS'
$parentArguments=Arguments $parent.CommandLine $true
$phase='SCHEDULED_ARGUMENTS'
$scheduledArguments=Arguments $actions[0].Arguments $false
# Fingerprint the same task object's launch binding, not runtime State or XML.
# Arguments stay inside this process; only their bounded projection hash leaves.
$binding=[ordered]@{task_name=[string]$task.TaskName;task_path=[string]$task.TaskPath;
 execute=[string]$actions[0].Execute;arguments=[string]$actions[0].Arguments;
 working_directory=[string]$actions[0].WorkingDirectory;
 principal=[string]$task.Principal.UserId;logon_type=[string]$task.Principal.LogonType;
 run_level=[string]$task.Principal.RunLevel}
$bindingJson=$binding | ConvertTo-Json -Depth 3 -Compress
if ([Text.Encoding]::UTF8.GetByteCount($bindingJson) -gt 8192 -or
    ([string]$task.TaskPath).Length -gt 240) {throw 'host_output_bound'}
$o=@{schema='original_current_Host_config_binding_v1';
 token_sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value;
 task_name=$task.TaskName;principal=$task.Principal.UserId;
 parent_pid=[int]$parent.ProcessId;parent=$parentArguments;
 scheduled=$scheduledArguments;task_path=[string]$task.TaskPath;
 task_binding_sha256=(Digest $bindingJson)}
$json=$o | ConvertTo-Json -Depth 5 -Compress
if([Text.Encoding]::UTF8.GetByteCount($json) -gt 8192) {throw 'host_output_bound'}
[Console]::Write($json)
} catch {
 $allowed=@('host_argv_bound','host_argv_contract','host_argv_scope','host_parent_unproven','host_task_action','host_output_bound')
 $code='QUERY_ERROR'
 if($allowed -ccontains $_.Exception.Message) {$code=$_.Exception.Message}
 [Console]::Write((@{schema='original_Host_query_failure_v1';phase=$phase;code=$code} | ConvertTo-Json -Compress))
}
'''



HOST_FAILURE_CODES = frozenset({
    'origin_chain_native_required', 'origin_chain_api_unproven',
    'origin_chain_process_unavailable', 'origin_chain_identity_changed',
    'origin_chain_shape', 'origin_chain_image', 'origin_chain_creation_order',
    'origin_chain_Host_pid_changed',
    'origin_native_local01_required', 'origin_system_directory',
    'origin_system_directory_not_fixed',
    'origin_Host_query_deadline', 'origin_Host_query_unproven',
    'origin_path_shape', 'origin_path_scope', 'origin_Host_SYSTEM_binding',
    'origin_Host_config_or_source_changed', 'origin_Host_path_changed',
    'native_source_reparse_rejected', 'native_source_hardlink_rejected',
    'native_source_byte_bound', 'native_source_open_changed',
    'native_source_truncated', 'native_source_read_changed',
    'duplicate_metadata_key', 'nonfinite_metadata',
})


def host_failure(error):
    # Never return stderr, command lines, arbitrary exception text or config.
    code = str(error) if isinstance(error, ValueError) else None
    if code not in HOST_FAILURE_CODES:
        code = None
    if isinstance(error, system_executable.CustodyError):
        value = str(error)
        if re.fullmatch(r'system_executable_[a-z_]{1,64}', value):
            code = value
    if isinstance(error, subprocess.TimeoutExpired):
        code = 'origin_Host_query_timeout'
    result = {'qualification': 'UNKNOWN_NOT_AN_ADOPTION_PRECONDITION_PASS',
            'exception_class': type(error).__name__, 'error_text_exported': False,
            'diagnostic_code': code or 'UNCLASSIFIED_NO_ERROR_TEXT',
            'diagnostic_only_not_qualification': True}
    query = getattr(error, 'qf_Host_query_diagnostic', None)
    if (type(query) is dict and set(query) == {'phase', 'code'}
            and query['phase'] in {'CURRENT_PROCESS', 'PARENT_PROCESS', 'SCHEDULED_TASK', 'PROJECT_ARGUMENTS',
                                   'PARENT_ARGUMENTS', 'SCHEDULED_ARGUMENTS'}
            and query['code'] in {'host_argv_bound', 'host_argv_contract', 'host_argv_scope',
                                 'host_parent_unproven', 'host_task_action', 'host_output_bound', 'QUERY_ERROR'}):
        result['query_diagnostic'] = query.copy()
    objects = getattr(error, 'qf_Host_object_evidence', None)
    if code == 'origin_Host_path_changed' and _valid_object_evidence(objects):
        result['object_evidence'] = b.strict_json(json.dumps(objects, allow_nan=False))
    return result


class NativeProcesses:
    """Read-only handles for a nominated process chain, never a process census."""
    def __init__(self):
        b.need(os.name == 'nt', 'origin_chain_native_required')
        import ctypes as ct
        self.ct = ct
        # Fixed-width NT fields plus pointer-width IDs; no host C-long assumption.
        class Basic(ct.Structure):
            _fields_ = [('exit_status', ct.c_int32), ('peb', ct.c_void_p),
                        ('affinity', ct.c_size_t), ('priority', ct.c_int32),
                        ('pid', ct.c_size_t), ('parent_pid', ct.c_size_t)]
        self.Basic = Basic
        try:
            kernel = ct.WinDLL('kernel32', use_last_error=True)
            nt = ct.WinDLL('ntdll', use_last_error=True)
            def bind(dll, name, result, args):
                fn = getattr(dll, name); fn.restype = result; fn.argtypes = args
                return fn
            handle, dword = ct.c_void_p, ct.c_uint32
            self.open_process = bind(kernel, 'OpenProcess', handle, [dword, ct.c_int, dword])
            self.close_handle = bind(kernel, 'CloseHandle', ct.c_int, [handle])
            self.wait = bind(kernel, 'WaitForSingleObject', dword, [handle, dword])
            self.image = bind(kernel, 'QueryFullProcessImageNameW', ct.c_int,
                              [handle, dword, ct.c_wchar_p, ct.POINTER(dword)])
            self.times = bind(kernel, 'GetProcessTimes', ct.c_int,
                              [handle] + [ct.POINTER(ct.c_uint64)] * 4)
            self.basic = bind(nt, 'NtQueryInformationProcess', ct.c_int32,
                              [handle, dword, ct.c_void_p, dword, ct.POINTER(dword)])
        except (AttributeError, OSError):
            raise ValueError('origin_chain_api_unproven') from None

    def open(self, pid):
        # SYNCHRONIZE | PROCESS_QUERY_INFORMATION, no debug privilege or write rights.
        handle = self.open_process(0x00100400, False, pid)
        b.need(bool(handle), 'origin_chain_process_unavailable')
        return handle

    def snapshot(self, handle, pid):
        ct = self.ct
        b.need(self.wait(handle, 0) == 258, 'origin_chain_process_unavailable')
        info = self.Basic(); size = ct.c_uint32()
        b.need(self.basic(handle, 0, ct.byref(info), ct.sizeof(info), ct.byref(size)) == 0
               and size.value == ct.sizeof(info) and info.pid == pid, 'origin_chain_api_unproven')
        buf = ct.create_unicode_buffer(32768); length = ct.c_uint32(len(buf))
        created, exited, kernel, user = (ct.c_uint64() for _ in range(4))
        b.need(self.image(handle, 0, buf, ct.byref(length)) != 0 and 0 < length.value < len(buf)
               and self.times(handle, ct.byref(created), ct.byref(exited),
                              ct.byref(kernel), ct.byref(user)) != 0
               and created.value > 0
               and self.wait(handle, 0) == 258, 'origin_chain_process_unavailable')
        return {'pid': pid, 'parent_pid': int(info.parent_pid),
                'created_100ns': created.value, 'image': str(PureWindowsPath(buf.value))}

    def close(self, handle):
        b.need(bool(self.close_handle(handle)), 'origin_chain_process_unavailable')


def chain_shape(rows, worker_pid, executable, base_executable):
    """Only the old direct chain or the exact one-intermediary native shape."""
    b.need(len(rows) in (2, 3) and rows[0]['pid'] == worker_pid
           and len({x['pid'] for x in rows}) == len(rows), 'origin_chain_shape')
    expected = [PureWindowsPath(executable), PureWindowsPath(base_executable)]
    b.need(all(x.is_absolute() and '..' not in x.parts for x in expected), 'origin_chain_image')
    images = [PureWindowsPath(x['image']) for x in rows]
    b.need(images[-1] == PureWindowsPath(system_executable.PATH), 'origin_chain_image')
    for child, parent in zip(rows, rows[1:]):
        b.need(child['parent_pid'] == parent['pid'], 'origin_chain_shape')
        b.need(0 < parent['created_100ns'] <= child['created_100ns'], 'origin_chain_creation_order')
    if len(rows) == 2:
        b.need(images[0] in expected, 'origin_chain_image')
        return 'DIRECT_FIXED_HOST'
    b.need(expected[0] != expected[1] and images[0] == expected[1]
           and images[1] == expected[0], 'origin_chain_image')
    return 'EXACT_SYS_EXECUTABLE_INTERMEDIARY'


class HostProcessChain:
    """Hold at most three live identities through the entire maintenance call."""
    def __enter__(self):
        self.native = NativeProcesses(); self.held = []; self.rows = []; self.cleanup_complete = False
        self.pid = os.getpid()
        self.executable = sys.executable
        self.base_executable = getattr(sys, '_base_executable', sys.executable)
        try:
            pid = self.pid
            for _ in range(3):
                b.need(type(pid) is int and 0 < pid <= 0xffffffff
                       and pid not in {x['pid'] for x in self.rows}, 'origin_chain_shape')
                handle = self.native.open(pid); self.held.append((handle, pid))
                row = self.native.snapshot(handle, pid); self.rows.append(row)
                if PureWindowsPath(row['image']) == PureWindowsPath(system_executable.PATH):
                    break
                pid = row['parent_pid']
            self.shape = chain_shape(self.rows, self.pid, self.executable, self.base_executable)
            self.recheck()
            return self
        except BaseException:
            try:self.close()
            except BaseException:pass  # Preserve the first construction failure; custody stays held.
            raise

    def recheck(self):
        b.need(self.held and os.getpid() == self.pid and sys.executable == self.executable
               and getattr(sys, '_base_executable', sys.executable) == self.base_executable,
               'origin_chain_identity_changed')
        current = [self.native.snapshot(handle, pid) for handle, pid in self.held]
        b.need(current == self.rows, 'origin_chain_identity_changed')
        chain_shape(current, self.pid, self.executable, self.base_executable)

    @property
    def host_pid(self):
        return self.rows[-1]['pid']

    def evidence(self):
        return {'schema': 'original_Host_process_chain_v1', 'shape': self.shape,
                'worker_pid': self.pid, 'host_pid': self.host_pid, 'maximum_nodes': 3,
                'nodes': [{key: row[key] for key in ('pid', 'parent_pid', 'created_100ns')}
                          | {'image_path_sha256': digest(row['image'].upper().encode())}
                          for row in self.rows],
                'raw_paths_exported': False, 'command_lines_exported': False}

    def close(self):
        while self.held:
            handle, _ = self.held[-1]
            self.native.close(handle)
            self.held.pop()  # Retain an uncertain native handle for explicit reconciliation.
        self.cleanup_complete = True

    def __exit__(self, kind, value, traceback):
        if kind is not None:
            try:self.close()
            except BaseException:pass  # The existing body failure remains primary.
            return False
        try:self.recheck()
        except BaseException:
            try:self.close()
            except BaseException:pass  # Keep the first terminal recheck failure.
            raise
        self.close()  # A first close failure on normal exit remains a refusal.
        return False


class _ObservedHost(dict):
    """Private live context, never serialized as part of the dictionary."""
    def __init__(self, value, chain, deadline, argument_records):
        super().__init__(value)
        self.chain, self.deadline = chain, deadline
        self.argument_records = argument_records
        self.argument_paths = {side: row['host_path'] for side, row in argument_records.items()}


def _query_host(chain, deadline):
    # OS-serviced PowerShell can be a hardlink. Reuse the original fixed
    # held-handle, ACL and offline Microsoft-signature custody, never a
    # general hardlink exception for configuration or project files.
    chain.recheck()
    script = HOST_SCRIPT.replace('__HOST_PID__', str(chain.host_pid))
    command = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    executable = system_executable.PATH
    b.need(time.monotonic() < deadline, 'origin_Host_query_deadline')
    with system_executable.PowerShellCustody(executable, deadline):
        remaining = deadline - time.monotonic()
        b.need(remaining > 0, 'origin_Host_query_deadline')
        result = subprocess.run([str(executable), '-NoLogo', '-NoProfile', '-NonInteractive',
                                 '-EncodedCommand', command], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=min(15, remaining), check=False, creationflags=0x08000000)
    b.need(result.returncode == 0 and len(result.stdout) <= 8192, 'origin_Host_query_unproven')
    value = b.strict_json(result.stdout.decode('utf-8-sig'))
    chain.recheck()
    if value.get('schema') == 'original_Host_query_failure_v1':
        phases = {'CURRENT_PROCESS', 'PARENT_PROCESS', 'SCHEDULED_TASK', 'PROJECT_ARGUMENTS',
                  'PARENT_ARGUMENTS', 'SCHEDULED_ARGUMENTS'}
        codes = {'host_argv_bound', 'host_argv_contract', 'host_argv_scope',
                 'host_parent_unproven', 'host_task_action', 'host_output_bound', 'QUERY_ERROR'}
        b.need(value.get('phase') in phases and value.get('code') in codes, 'origin_Host_query_unproven')
        error = ValueError('origin_Host_query_unproven')
        error.qf_Host_query_diagnostic = {'phase': value['phase'], 'code': value['code']}
        raise error
    b.need(value.get('parent_pid') == chain.host_pid, 'origin_chain_Host_pid_changed')
    return value


def host_metadata(worker, chain):
    b.need(os.name == 'nt' and worker.node_id == 'local-01', 'origin_native_local01_required')
    import ctypes
    from ctypes import wintypes
    buf = ctypes.create_unicode_buffer(32768)
    get_system = ctypes.WinDLL('kernel32', use_last_error=True).GetSystemDirectoryW
    get_system.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    get_system.restype = wintypes.UINT
    size = get_system(buf, len(buf))
    executable = system_executable.PATH
    b.need(0 < size < len(buf), 'origin_system_directory')
    b.need(buf.value.casefold() == str(PureWindowsPath(executable).parents[2]).casefold(),
           'origin_system_directory_not_fixed')
    deadline = time.monotonic() + 20
    value = _query_host(chain, deadline)
    argument_records = {side: value[side].copy() for side in ('parent', 'scheduled')}
    for record in (value['parent'], value['scheduled']):
        record['config_path'] = safe_project_path(record['config_path'])
        record['host_path'] = safe_project_path(record['host_path'])
        record['host_sha256'] = digest(b.read(Path(record['host_path']), 64 * 1024))
    value['query_script_sha256'] = digest(HOST_SCRIPT.encode())
    value['process_chain'] = chain.evidence()
    return _ObservedHost(value, chain, deadline, argument_records)


OBJECT_REASONS = frozenset(('NONE', 'NOT_READ', 'OPEN_FAILED', 'CUSTODY_REJECTED',
    'HARDLINK_REJECTED', 'BYTE_BOUND', 'READ_FAILED', 'SOURCE_CHANGED',
    'IDENTITY_CHANGED', 'FILE_ID_128_UNAVAILABLE', 'DEADLINE', 'CHAIN_CHANGED',
    'TASK_OR_ARGUMENTS_CHANGED', 'QUERY_UNPROVEN', 'NATIVE_UNAVAILABLE',
    'ANCESTOR_BOUND', 'PROOF_INVALID', 'CLOSE_FAILED', 'UNCLASSIFIED'))


def _object_reason(error):
    if isinstance(error, PermissionError):
        return 'OPEN_FAILED'
    if isinstance(error, subprocess.TimeoutExpired):
        return 'DEADLINE'
    text = str(error) if isinstance(error, (ValueError, system_executable.CustodyError)) else ''
    if text in OBJECT_REASONS:
        return text
    if text.startswith('origin_chain_'):
        return 'CHAIN_CHANGED'
    if text.startswith('origin_Host_query_'):
        return 'QUERY_UNPROVEN'
    if text in ('system_executable_open_failed', 'system_executable_read_failed',
                'system_executable_seek_failed'):
        return 'OPEN_FAILED' if 'open' in text else 'READ_FAILED'
    if text in ('system_executable_resolved_path_mismatch', 'system_executable_reparse_or_type',
                'system_executable_size_or_links'):
        return 'CUSTODY_REJECTED'
    if text in ('native_x64_required', 'native_abi_mismatch',
                'system_executable_native_x64_required', 'system_executable_native_abi_mismatch'):
        return 'NATIVE_UNAVAILABLE'
    return 'UNCLASSIFIED'


class _HostObjectsNative:
    """Original read-only handle policy plus FileIdInfo, never an authorization."""
    def __init__(self):
        self.native = system_executable.Native()
        ct = system_executable.C
        class FileIdInfo(ct.Structure):
            _fields_ = [('volume', ct.c_uint64), ('file_id', ct.c_ubyte * 16)]
        b.need(ct.sizeof(FileIdInfo) == 24 and FileIdInfo.file_id.offset == 8,
               'NATIVE_UNAVAILABLE')
        self.FileIdInfo = FileIdInfo
        try:
            self.file_id = system_executable._api(self.native.kernel,
                'GetFileInformationByHandleEx', ct.c_int,
                [ct.c_void_p, ct.c_int, ct.c_void_p, ct.c_uint32])
        except (AttributeError, OSError):
            self.file_id = None

    def acquire(self, path, directory):
        return self.native.acquire(path, directory)

    def snapshot(self, handle, path, directory):
        legacy = self.native.identity(handle, path, directory)
        if directory:
            # Directory timestamps can change from unrelated child writes.
            return {'directory_identity': [legacy[0], legacy[1], legacy[2], legacy[6]]}
        b.need(legacy[4] == 1, 'HARDLINK_REJECTED')
        b.need(0 < legacy[3] <= 65536, 'BYTE_BOUND')
        info = self.FileIdInfo()
        ct = system_executable.C
        supported = self.file_id is not None and bool(
            self.file_id(handle, 18, ct.byref(info), ct.sizeof(info)))
        return {'legacy': legacy,
                'identity64': {'volume_serial': format(legacy[0], '08x'),
                               'file_index': format((legacy[1] << 32) | legacy[2], '016x')},
                'identity128': ({'volume_serial': format(info.volume, '016x'),
                    'file_id': bytes(info.file_id).hex()} if supported else None)}

    def digest(self, handle, deadline):
        ct = system_executable.C
        b.need(self.native.seek(handle, 0, None, 0), 'READ_FAILED')
        result, total = hashlib.sha256(), 0
        buf, got = ct.create_string_buffer(4096), ct.c_uint32()
        while True:
            b.need(time.monotonic() < deadline, 'DEADLINE')
            count = min(4096, 65537 - total)
            b.need(count > 0 and self.native.read(handle, buf, count, ct.byref(got), None)
                   and got.value <= count, 'READ_FAILED')
            if got.value == 0:
                return result.hexdigest(), total
            total += got.value
            b.need(total <= 65536, 'BYTE_BOUND')
            result.update(buf.raw[:got.value])

    def close(self, handle):
        return self.native.close(handle)


def _empty_object():
    return {'reason': 'NOT_READ', 'identity64': None, 'identity128': None,
            'source_sha256': None, 'bytes': None, 'link_count': None,
            'pin_matches': False, 'stable': False}


def _host_object_evidence(proof, expected_sha):
    out = {'schema': 'original_Host_object_evidence_v1', 'diagnostic_only': True,
        'adoption_qualified': False, 'status': 'INCOMPLETE_NOT_QUALIFIED',
        'reason': 'PROOF_INVALID', 'paths': {}, 'expected_source_sha256': expected_sha,
        'query_source_sha256': digest(HOST_SCRIPT.encode()), 'task_path': proof.get('task_path'),
        'task_name': 'QuantFabric WorkerHost local-01', 'historical_task_launch_proven': False,
        'process': None, 'process_rechecked_before': False, 'process_rechecked_after': False,
        'task_binding_before': proof.get('task_binding_sha256'), 'task_binding_after': None,
        'task_binding_stable': False, 'arguments_stable': False,
        'files': {side: _empty_object() for side in ('parent', 'scheduled')},
        'physical_relation': 'UNKNOWN', 'lexically_equal': False, 'handles_closed': False}
    held, files, native = [], {}, None
    def tick():
        b.need(time.monotonic() < proof.deadline, 'DEADLINE')
    try:
        for side in ('parent', 'scheduled'):
            raw = proof.argument_paths[side]
            path = safe_project_path(raw)
            b.need(PureWindowsPath(path).drive.upper() == 'C:'
                   and PureWindowsPath(path).name.lower() == 'workerhost.ps1'
                   and path == proof[side]['host_path'], 'PROOF_INVALID')
            out['paths'][side] = raw
        out['lexically_equal'] = PureWindowsPath(out['paths']['parent']) == PureWindowsPath(out['paths']['scheduled'])
        tick()
        proof.chain.recheck()
        out['process_rechecked_before'] = True
        chain = proof.chain.evidence()
        out['process'] = {'shape': chain['shape'], 'worker_pid': chain['worker_pid'],
            'host_pid': chain['host_pid'], 'nodes': [
                {'pid': row['pid'], 'parent_pid': row['parent_pid'],
                 'created_100ns': str(row['created_100ns']), 'image_path_sha256': row['image_path_sha256']}
                for row in chain['nodes']]}
        try:
            native = _HostObjectsNative()
        except (AttributeError, OSError):
            raise ValueError('NATIVE_UNAVAILABLE') from None
        for side in ('parent', 'scheduled'):
            item = out['files'][side]
            try:
                path = proof[side]['host_path']
                parts = [str(p) for p in reversed(PureWindowsPath(path).parents)] + [path]
                b.need(len(parts) <= 24, 'ANCESTOR_BOUND')
                for i, name in enumerate(parts):
                    tick()
                    directory = i < len(parts) - 1
                    prior = next((r for r in held if r[1] == name and r[2] == directory), None)
                    # Do not collapse case variants before observing objects.
                    if prior is not None and directory:
                        b.need(prior[3] is not None, 'CUSTODY_REJECTED')
                        continue
                    handle = native.acquire(name, directory)
                    held.append([handle, name, directory, None])
                    snapshot = native.snapshot(handle, name, directory)
                    held[-1][3] = snapshot
                    if not directory:
                        files[side] = held[-1]
                        item.update(identity64=snapshot['identity64'],
                            identity128=snapshot['identity128'], bytes=snapshot['legacy'][3],
                            link_count=snapshot['legacy'][4])
                handle = files[side][0]
                sha, count = native.digest(handle, proof.deadline)
                item.update(source_sha256=sha, pin_matches=sha == expected_sha)
                b.need(count == item['bytes'] and sha == expected_sha
                       and sha == proof[side]['host_sha256'], 'SOURCE_CHANGED')
                item['reason'] = 'NONE' if item['identity128'] is not None else 'FILE_ID_128_UNAVAILABLE'
            except Exception as error:
                item['reason'] = _object_reason(error)
        tick()
        second = _query_host(proof.chain, proof.deadline)
        out['task_binding_after'] = second.get('task_binding_sha256')
        out['task_binding_stable'] = (out['task_binding_before'] == out['task_binding_after']
            and second.get('task_path') == proof.get('task_path')
            and second.get('task_name') == proof['task_name']
            and second.get('principal') == proof['principal']
            and second.get('token_sid') == proof['token_sid'])
        # Compare the original spellings, not a normalized substitute.
        out['arguments_stable'] = all(second.get(side) == proof.argument_records[side]
                                    for side in ('parent', 'scheduled'))
        b.need(out['task_binding_stable'] and out['arguments_stable'], 'TASK_OR_ARGUMENTS_CHANGED')
        for handle, name, directory, before in held:
            tick()
            if before is not None:
                b.need(native.snapshot(handle, name, directory) == before, 'IDENTITY_CHANGED')
        for side, record in files.items():
            out['files'][side]['stable'] = record[3] is not None
        proof.chain.recheck()
        out['process_rechecked_after'] = True
        tick()
        b.need(all(x['reason'] == 'NONE' for x in out['files'].values()),
               next((x['reason'] for x in out['files'].values() if x['reason'] != 'NONE'), 'UNCLASSIFIED'))
        ids = [out['files'][side]['identity128'] for side in ('parent', 'scheduled')]
        out.update(status='OBSERVED_NOT_QUALIFIED', reason='NONE',
            physical_relation='SAME_OBSERVED_FILE_ID_128' if ids[0] == ids[1]
                              else 'DIFFERENT_OBSERVED_FILE_ID_128')
    except Exception as error:
        out['reason'] = _object_reason(error)
    finally:
        closed = True
        for handle, _, _, _ in reversed(held):
            try:
                closed = bool(native.close(handle)) and closed
            except Exception:
                closed = False
        out['handles_closed'] = closed
        if not closed:
            out.update(status='INCOMPLETE_NOT_QUALIFIED', reason='CLOSE_FAILED', physical_relation='UNKNOWN')
    return out


def _valid_object_evidence(value):
    # Fail closed on malformed attached data; never serialize arbitrary proof/error fields.
    keys = {'schema', 'diagnostic_only', 'adoption_qualified', 'status', 'reason', 'paths',
        'expected_source_sha256', 'query_source_sha256', 'task_path', 'task_name',
        'historical_task_launch_proven', 'process', 'process_rechecked_before',
        'process_rechecked_after', 'task_binding_before', 'task_binding_after',
        'task_binding_stable', 'arguments_stable', 'files', 'physical_relation',
        'lexically_equal', 'handles_closed'}
    def hexstr(v, length):
        return type(v) is str and re.fullmatch('[0-9a-f]{' + str(length) + '}', v) is not None
    try:
        if type(value) is not dict or set(value) != keys:
            return False
        if (value['schema'] != 'original_Host_object_evidence_v1' or value['diagnostic_only'] is not True
                or value['adoption_qualified'] is not False or value['historical_task_launch_proven'] is not False
                or value['task_name'] != 'QuantFabric WorkerHost local-01'
                or value['reason'] not in OBJECT_REASONS
                or value['status'] not in ('OBSERVED_NOT_QUALIFIED', 'INCOMPLETE_NOT_QUALIFIED')
                or value['physical_relation'] not in ('UNKNOWN', 'SAME_OBSERVED_FILE_ID_128',
                                                      'DIFFERENT_OBSERVED_FILE_ID_128')):
            return False
        for key in ('process_rechecked_before', 'process_rechecked_after', 'task_binding_stable',
                    'arguments_stable', 'lexically_equal', 'handles_closed'):
            if type(value[key]) is not bool:
                return False
        for key in ('expected_source_sha256', 'query_source_sha256', 'task_binding_before'):
            if not hexstr(value[key], 64):
                return False
        if value['task_binding_after'] is not None and not hexstr(value['task_binding_after'], 64):
            return False
        path = value['task_path']
        if type(path) is not str or not path.startswith(chr(92)) or len(path) > 240 or any(ord(x) < 32 for x in path):
            return False
        if type(value['paths']) is not dict or set(value['paths']) != {'parent', 'scheduled'}:
            return False
        for raw in value['paths'].values():
            p = PureWindowsPath(safe_project_path(raw))
            if p.drive.upper() != 'C:' or p.name.lower() != 'workerhost.ps1':
                return False
        process = value['process']
        if process is not None:
            if set(process) != {'shape', 'worker_pid', 'host_pid', 'nodes'} or process['shape'] not in (
                    'DIRECT_FIXED_HOST', 'EXACT_SYS_EXECUTABLE_INTERMEDIARY') or not 2 <= len(process['nodes']) <= 3:
                return False
            if any(type(process[k]) is not int or not 0 < process[k] <= 0xffffffff for k in ('host_pid', 'worker_pid')):
                return False
            for node in process['nodes']:
                if (set(node) != {'pid', 'parent_pid', 'created_100ns', 'image_path_sha256'}
                        or any(type(node[k]) is not int or not 0 <= node[k] <= 0xffffffff for k in ('pid', 'parent_pid'))
                        or type(node['created_100ns']) is not str
                        or not re.fullmatch('[0-9]{1,20}', node['created_100ns'])
                        or not 0 < int(node['created_100ns']) <= 0xffffffffffffffff
                        or not hexstr(node['image_path_sha256'], 64)):
                    return False
        if type(value['files']) is not dict or set(value['files']) != {'parent', 'scheduled'}:
            return False
        for item in value['files'].values():
            if set(item) != set(_empty_object()) or item['reason'] not in OBJECT_REASONS:
                return False
            if type(item['pin_matches']) is not bool or type(item['stable']) is not bool:
                return False
            if item['source_sha256'] is not None and not hexstr(item['source_sha256'], 64):
                return False
            if item['bytes'] is not None and (type(item['bytes']) is not int or not 0 < item['bytes'] <= 65536):
                return False
            if item['link_count'] is not None and (type(item['link_count']) is not int or item['link_count'] != 1):
                return False
            for key, fields in (('identity64', {'volume_serial': 8, 'file_index': 16}),
                                ('identity128', {'volume_serial': 16, 'file_id': 32})):
                row = item[key]
                if row is not None and (type(row) is not dict or set(row) != set(fields)
                        or not all(hexstr(row[k], size) for k, size in fields.items())):
                    return False
        return len(json.dumps(value, ensure_ascii=True, allow_nan=False).encode()) <= 8192
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def verify_host(proof, config_path, expected_host_sha):
    expected = PureWindowsPath(config_path)
    chain = proof.get('process_chain', {})
    b.need(chain.get('schema') == 'original_Host_process_chain_v1'
           and chain.get('shape') in ('DIRECT_FIXED_HOST', 'EXACT_SYS_EXECUTABLE_INTERMEDIARY')
           and chain.get('host_pid') == proof.get('parent_pid')
           and chain.get('worker_pid') == os.getpid(), 'origin_chain_shape')
    b.need(proof['schema'] == 'original_current_Host_config_binding_v1'
           and proof['token_sid'] == 'S-1-5-18'
           and proof['task_name'] == 'QuantFabric WorkerHost local-01'
           and proof['principal'].upper() in ('SYSTEM', 'S-1-5-18', 'NT AUTHORITY\\SYSTEM'),
           'origin_Host_SYSTEM_binding')
    for key in ('parent', 'scheduled'):
        row = proof[key]
        b.need(row['node_id'] == 'local-01'
               and PureWindowsPath(row['config_path']) == expected
               and row['host_sha256'] == expected_host_sha, 'origin_Host_config_or_source_changed')
    if proof['parent']['host_path'] != proof['scheduled']['host_path']:
        error = ValueError('origin_Host_path_changed')
        if isinstance(proof, _ObservedHost):
            error.qf_Host_object_evidence = _host_object_evidence(proof, expected_host_sha)
        raise error
    return True


# Diagnostic only. Never consumed by verify_host or any adoption decision.
PARENT_SCRIPT = r'''
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
function PathDigest([string]$s) {
 $h=[Security.Cryptography.SHA256]::Create()
 try {return ([BitConverter]::ToString($h.ComputeHash([Text.Encoding]::UTF8.GetBytes($s.Replace('/','\').ToUpperInvariant())))).Replace('-','').ToLowerInvariant()} finally {$h.Dispose()}
}
function ReadNode([uint32]$id) {
 try {
  $rows=@(Get-CimInstance Win32_Process -Filter ('ProcessId='+$id) -Property ProcessId,ParentProcessId,CreationDate,ExecutablePath -OperationTimeoutSec 3)
  if($rows.Count -eq 0) {return @{requested_pid=$id;status='MISSING'}}
  if($rows.Count -ne 1) {return @{requested_pid=$id;status='NON_UNIQUE'}}
  $r=$rows[0];$category='UNAVAILABLE';$pathHash=$null;$created=$null
  if($null -ne $r.CreationDate) {$created=([datetime]$r.CreationDate).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.fffffffZ')}
  $image=[string]$r.ExecutablePath
  if($image.Length -gt 32768) {return @{requested_pid=$id;status='IMAGE_BOUND'}}
  if(-not [string]::IsNullOrWhiteSpace($image)) {
   $pathHash=PathDigest $image
   $category='OTHER'
   if($image -ieq 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe') {$category='FIXED_SYSTEM_POWERSHELL'}
   elseif([IO.Path]::GetFileName($image) -ieq 'python.exe') {$category='PYTHON_NAME_ONLY'}
   elseif([IO.Path]::GetFileName($image) -ieq 'py.exe') {$category='PY_LAUNCHER_NAME_ONLY'}
  }
  return @{requested_pid=$id;status='PRESENT';pid=[uint32]$r.ProcessId;
    parent_pid=[uint32]$r.ParentProcessId;created_utc=$created;
    image_category=$category;image_path_sha256=$pathHash;
    matches_sys_executable=($null -ne $pathHash -and $pathHash -ceq '__SYS_EXE_SHA__');
    matches_base_executable=($null -ne $pathHash -and $pathHash -ceq '__BASE_EXE_SHA__')}
 } catch {return @{requested_pid=$id;status='QUERY_ERROR'}}
}
$first=[Collections.Generic.List[object]]::new()
$second=[Collections.Generic.List[object]]::new()
$ids=[Collections.Generic.List[uint32]]::new()
$next=[uint32]__WORKER_PID__
for($i=0;$i -lt 3;$i++) {
 if($next -eq 0 -or $ids.Contains($next)) {break}
 $ids.Add($next);$row=ReadNode $next;$first.Add($row)
 if($row.status -cne 'PRESENT') {break}
 $next=[uint32]$row.parent_pid
}
# Re-read the exact original PID set, never follow a changed parent edge.
foreach($id in $ids) {$second.Add((ReadNode $id))}
$o=@{schema='original_Worker_parent_samples_v1';worker_pid=[uint32]__WORKER_PID__;
 first=@($first.ToArray());second=@($second.ToArray())}
$json=$o | ConvertTo-Json -Depth 5 -Compress
if([Text.Encoding]::UTF8.GetByteCount($json) -gt 8192) {throw 'parent_output_bound'}
[Console]::Write($json)
'''


def parent_projection(value, expected_pid):
    """Validate the finite projection before any query output reaches a result."""
    from datetime import datetime
    need = lambda condition: b.need(condition, 'origin_parent_projection_invalid')
    need(type(value) is dict and set(value) == {'schema', 'worker_pid', 'first', 'second'}
         and value['schema'] == 'original_Worker_parent_samples_v1'
         and type(value['worker_pid']) is int and value['worker_pid'] == expected_pid)
    first, second = value['first'], value['second']
    need(type(first) is list and type(second) is list and 1 <= len(first) <= 3
         and len(second) == len(first))
    statuses = {'PRESENT', 'MISSING', 'NON_UNIQUE', 'QUERY_ERROR', 'IMAGE_BOUND'}
    categories = {'UNAVAILABLE', 'FIXED_SYSTEM_POWERSHELL', 'PYTHON_NAME_ONLY',
                  'PY_LAUNCHER_NAME_ONLY', 'OTHER'}
    ids = []
    for sample in (first, second):
        for row in sample:
            need(type(row) is dict and row.get('status') in statuses)
            keys = {'requested_pid', 'status'}
            if row['status'] == 'PRESENT':
                keys |= {'pid', 'parent_pid', 'created_utc', 'image_category', 'image_path_sha256',
                         'matches_sys_executable', 'matches_base_executable'}
            need(set(row) == keys and type(row['requested_pid']) is int
                 and 0 < row['requested_pid'] <= 0xffffffff)
            if row['status'] != 'PRESENT':
                continue
            need(type(row['pid']) is int and row['pid'] == row['requested_pid']
                 and type(row['parent_pid']) is int and 0 <= row['parent_pid'] <= 0xffffffff)
            stamp = row['created_utc']
            need(stamp is None or (type(stamp) is str and re.fullmatch(
                r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{7}Z', stamp) is not None))
            if stamp is not None:
                datetime.fromisoformat(stamp.replace('Z', '+00:00'))
            need(row['image_category'] in categories)
            hashed = row['image_path_sha256']
            need((hashed is None and row['image_category'] == 'UNAVAILABLE') or
                 (type(hashed) is str and re.fullmatch('[0-9a-f]{64}', hashed) is not None
                  and row['image_category'] != 'UNAVAILABLE'))
            for key in ('matches_sys_executable', 'matches_base_executable'):
                need(type(row[key]) is bool and (hashed is not None or row[key] is False))
    for index, (a, z) in enumerate(zip(first, second)):
        need(a['requested_pid'] == z['requested_pid'] and a['requested_pid'] not in ids)
        ids.append(a['requested_pid'])
        if index == 0:
            need(a['requested_pid'] == expected_pid)
        else:
            need(first[index - 1]['status'] == 'PRESENT'
                 and first[index - 1]['parent_pid'] == a['requested_pid'])
    last = first[-1]
    need(len(first) == 3 or last['status'] != 'PRESENT'
         or last['parent_pid'] == 0 or last['parent_pid'] in ids)
    code = 'NON_POWERSHELL_PARENT_OBSERVED'
    if first != second:
        code = 'PROCESS_IDENTITY_CHANGED'
    elif any(r['status'] in {'QUERY_ERROR', 'NON_UNIQUE', 'IMAGE_BOUND'} for r in first):
        code = 'PROCESS_QUERY_UNPROVEN'
    elif first[0]['status'] != 'PRESENT':
        code = 'CURRENT_PROCESS_MISSING'
    elif any(r['status'] == 'PRESENT' and r['parent_pid'] in ids[:i + 1]
             for i, r in enumerate(first)):
        code = 'PROCESS_CHAIN_CYCLE'
    elif any(r['status'] == 'PRESENT' and r['created_utc'] is None for r in first):
        code = 'PROCESS_CREATION_UNAVAILABLE'
    elif any(a['status'] == z['status'] == 'PRESENT' and z['created_utc'] > a['created_utc']
             for a, z in zip(first, first[1:])):
        code = 'PARENT_CREATION_AFTER_CHILD'
    elif len(first) < 2 or first[1]['status'] != 'PRESENT':
        code = 'PARENT_PROCESS_MISSING'
    elif first[1]['image_category'] == 'UNAVAILABLE':
        code = 'PARENT_IMAGE_UNAVAILABLE'
    elif first[1]['image_category'] == 'FIXED_SYSTEM_POWERSHELL':
        code = 'DIRECT_FIXED_POWERSHELL_OBSERVED'
    elif (first[1]['image_category'] in {'PYTHON_NAME_ONLY', 'PY_LAUNCHER_NAME_ONLY'}
          and len(first) == 3 and first[2]['status'] == 'PRESENT'
          and first[2]['image_category'] == 'FIXED_SYSTEM_POWERSHELL'):
        code = 'PYTHON_INTERMEDIARY_OBSERVED_NOT_VERIFIED'
    return {'schema': 'original_Worker_parent_diagnostic_v1', 'diagnostic_code': code,
            'qualification': 'DIAGNOSTIC_ONLY_NOT_HOST_BINDING', 'adoption_qualified': False,
            'worker_pid': expected_pid, 'node_count': len(first), 'query_count': 2 * len(first),
            'first': first, 'second': second, 'raw_paths_exported': False,
            'command_lines_collected': False, 'maximum_depth': 3}


def parent_diagnostic(worker):
    """Fixed native read with no configurable PID, executable, path or script."""
    b.need(os.name == 'nt' and worker.node_id == 'local-01', 'origin_native_local01_required')
    import ctypes
    from ctypes import wintypes
    import sys
    buf = ctypes.create_unicode_buffer(32768)
    get_system = ctypes.WinDLL('kernel32', use_last_error=True).GetSystemDirectoryW
    get_system.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    get_system.restype = wintypes.UINT
    size = get_system(buf, len(buf))
    b.need(0 < size < len(buf), 'origin_system_directory')
    executable = system_executable.PATH
    b.need(buf.value.casefold() == str(PureWindowsPath(executable).parents[2]).casefold(),
           'origin_system_directory_not_fixed')
    current_pid = os.getpid()
    b.need(type(current_pid) is int and 0 < current_pid <= 0xffffffff, 'original_worker_pid_required')
    def path_hash(path):
        b.need(type(path) is str and 0 < len(path) <= 32768, 'origin_parent_projection_invalid')
        return digest(str(PureWindowsPath(path)).upper().encode('utf-8'))
    script = PARENT_SCRIPT.replace('__WORKER_PID__', str(current_pid))
    script = script.replace('__SYS_EXE_SHA__', path_hash(sys.executable))
    script = script.replace('__BASE_EXE_SHA__', path_hash(sys._base_executable))
    command = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    deadline = time.monotonic() + 20
    with system_executable.PowerShellCustody(executable, deadline):
        remaining = deadline - time.monotonic()
        b.need(remaining > 0, 'origin_Host_query_deadline')
        result = subprocess.run([executable, '-NoLogo', '-NoProfile', '-NonInteractive',
                                 '-EncodedCommand', command], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=min(15, remaining), check=False, creationflags=0x08000000)
    b.need(result.returncode == 0 and len(result.stdout) <= 8192, 'origin_Host_query_unproven')
    report = parent_projection(b.strict_json(result.stdout.decode('utf-8-sig')), current_pid)
    report['query_script_sha256'] = digest(PARENT_SCRIPT.encode())
    report['executed_script_sha256'] = digest(script.encode())
    return report


def native_config_replace(path, raw, before_sha, *, transaction_id):
    """Original config only, under the caller's sourced config-writer exclusion.

    ReplaceFile preserves original Windows security/metadata. The temporary is
    created with the original security descriptor BEFORE secret bytes are written.
    Neither a claim alone nor this local hash comparison excludes other writers.
    """
    b.need(os.name == 'nt' and re.fullmatch('[0-9a-f]{64}', transaction_id),
           'origin_native_config_CAS_required')
    import ctypes
    from ctypes import wintypes
    import msvcrt
    path = Path(path)
    temporary = path.with_name('.' + path.name + '.D-first-' + transaction_id + '.tmp')
    backup = path.with_name('.' + path.name + '.D-first-' + transaction_id + '.before')
    b.need(digest(b.read(path, MAX_CONFIG)) == before_sha, 'origin_config_CAS_conflict')
    for p in (temporary, backup):
        plain(p)
    if backup.exists():
        b.need(digest(b.read(backup, MAX_CONFIG)) == before_sha, 'origin_config_backup_conflict')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    security = ctypes.WinDLL('advapi32', use_last_error=True)
    get_security = security.GetFileSecurityW
    get_security.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPVOID,
                            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    get_security.restype = wintypes.BOOL
    needed = wintypes.DWORD()
    get_security(str(path), 7, None, 0, ctypes.byref(needed))
    b.need(0 < needed.value <= 65536, 'origin_config_security_bound')
    descriptor = ctypes.create_string_buffer(needed.value)
    b.need(get_security(str(path), 7, descriptor, len(descriptor), ctypes.byref(needed)),
           'origin_config_security_unproven')
    class Attributes(ctypes.Structure):
        _fields_ = [('length', wintypes.DWORD), ('descriptor', wintypes.LPVOID),
                    ('inherit', wintypes.BOOL)]
    attrs = Attributes(ctypes.sizeof(Attributes), ctypes.cast(descriptor, wintypes.LPVOID), False)
    if temporary.exists():
        b.need(b.read(temporary, MAX_CONFIG) == raw, 'origin_config_partial_temp_retained')
    else:
        create = kernel.CreateFileW
        create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                           ctypes.POINTER(Attributes), wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        create.restype = wintypes.HANDLE
        handle = create(str(temporary), 0x40000000, 0, ctypes.byref(attrs), 1, 0x80000000, None)
        b.need(handle != ctypes.c_void_p(-1).value, 'origin_config_private_temp_failed')
        fd = msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    b.need(digest(b.read(path, MAX_CONFIG)) == before_sha, 'origin_config_CAS_conflict')
    replace = kernel.ReplaceFileW
    replace.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                        wintypes.DWORD, wintypes.LPVOID, wintypes.LPVOID]
    replace.restype = wintypes.BOOL
    b.need(replace(str(path), str(temporary), None if backup.exists() else str(backup),
                   0, None, None), 'origin_config_replace_unknown')
    b.need(b.read(path, MAX_CONFIG) == raw
           and digest(b.read(backup, MAX_CONFIG)) == before_sha, 'origin_config_readback_failed')
    return digest(raw)

