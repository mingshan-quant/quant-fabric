"""Original-claim finite Host handoff adapter. No arbitrary commands or task dispatch.

Imports are passive. Only a separately reviewed successor package can enter the
new selector. The immutable177 baseline, D engines, credentials and old custody
files are not modified by this module.
"""
import argparse
import ast
from contextlib import contextmanager
import ctypes
from ctypes import wintypes as wt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from datetime import datetime, timezone
import re
import stat
import subprocess
import sys
import time
import types
if __name__ != "__main__":
    import qf_system_executable_custody as system_executable

CONTRACT = "worker_host_handoff_local_v1"
WORK = Path(r"C:\quant-fabric\workers\local-01\work")
CONTROL = WORK / "host_handoff"
CONFIG = Path(r"C:\quant-fabric\workers\local-01\worker_config.local-01.json")
MARKER = WORK / "worker_host_stop_requested.json"
RUNTIME_IDENTITY_NAME = "worker_runtime_identity.json"
PACKAGE = Path(__file__).resolve().parent
MEMBERS = ("qf_host_handoff.py", "qf_host_handoff_state.py", "HostHandoffNative.ps1",
           "qf_system_executable_custody.py", "qf_host_handoff_readonly_7953.py",
           "HOST_7953_FRAME_PINS.json")
CUSTODY_SHA = "9118bdb7a24e7554455433cf16d506bd4dab4dc76fe00787bc9596c2f07f5d01"
SYSTEM_POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
_CORE = None


def require(ok, code):
    if not ok:
        raise ValueError(code)


def enc(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate_key")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs)


def _object_role(path):
    if path == CONFIG:
        return "ORIGINAL_CONFIG"
    if path == MARKER:
        return "HOST_STOP_MARKER"
    if path == WORK / "active_worker_release.json":
        return "ACTIVE_RELEASE_POINTER"
    if path == CONTROL / "active.json":
        return "HOST_ACTIVE_REFERENCE"
    if path == PACKAGE / "worker_release_manifest.json":
        return "INSTALLED_MANIFEST"
    if path in [PACKAGE / name for name in (*MEMBERS, "local_worker_client.py", "WorkerHost.ps1")]:
        return "INSTALLED_SOURCE_MEMBER"
    if CONTROL in path.parents:
        return "HOST_SESSION_OBJECT"
    return "OTHER_PROJECT_OR_INTERPRETER_OBJECT"


def plain(path):
    for part in [*reversed(path.parents), path]:
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        code = ("reparse_path" if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
                else "hardlink_path" if stat.S_ISREG(info.st_mode) and info.st_nlink != 1 else None)
        if code:
            error = ValueError(code)
            error.qf_host_object = {"role": _object_role(path) if part == path else "TARGET_ANCESTOR",
                "path_sha256": sha(str(part).encode()), "observed_link_count": int(info.st_nlink)}
            raise error


def read(path, maximum=65536):
    plain(path)
    before = path.stat()
    require(stat.S_ISREG(before.st_mode) and before.st_size <= maximum, "read_bound")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), "open_changed")
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
            (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
            and len(raw) == before.st_size and path.stat().st_ino == before.st_ino, "read_changed")
    return raw


def package():
    raw = read(PACKAGE / "worker_release_manifest.json", 524288)
    manifest = decode(raw)
    require(manifest.get("host_handoff_contract") == CONTRACT, "unqualified_package_contract")
    rows = {row["path"]: row for row in manifest["files"]}
    for name in (*MEMBERS, "local_worker_client.py", "WorkerHost.ps1"):
        require(sum(row.get("path") == name for row in manifest["files"]) == 1,
                "installed_source_nonunique")
        data = read(PACKAGE / name, 1048576)
        require(len(data) == rows[name]["size_bytes"] and sha(data) == rows[name]["sha256"],
                "installed_source_changed:" + name)
        if name == "qf_system_executable_custody.py":
            require(sha(data) == CUSTODY_SHA, "custody_fixed_source")
    return manifest, sha(raw)


def _custody_module_identity():
    # One fixed dependency, not a general import sandbox. Compare code objects
    # compiled by THIS interpreter, never a cross-interpreter AST identity.
    module = system_executable
    name = "qf_system_executable_custody"
    path = PACKAGE / (name + ".py")
    require(type(module) is types.ModuleType and sys.modules.get(name) is module
            and module.__name__ == name and type(module.__file__) is str
            and Path(module.__file__) == path and path.resolve() == path,
            "custody_loaded_module_path")
    raw = read(path, 1048576)
    require(sha(raw) == CUSTODY_SHA and module.PATH == SYSTEM_POWERSHELL,
            "custody_fixed_source_or_executable")
    tree = ast.parse(raw)
    compiled = compile(raw, module.__file__, "exec", dont_inherit=True, optimize=sys.flags.optimize)
    expected = {c.co_name: c for c in compiled.co_consts if type(c) is types.CodeType}
    count = 0
    def function(actual, source, code):
        nonlocal count
        defaults = tuple(ast.literal_eval(n) for n in source.args.defaults) or None
        kwdefaults = {arg.arg: ast.literal_eval(value) for arg, value in
            zip(source.args.kwonlyargs, source.args.kw_defaults) if value is not None} or None
        require(type(actual) is types.FunctionType and actual.__globals__ is module.__dict__
                and actual.__module__ == name and actual.__code__ == code
                and actual.__defaults__ == defaults and actual.__kwdefaults__ == kwdefaults,
                "custody_loaded_definition")
        count += 1
    for definition in tree.body:
        if isinstance(definition, ast.FunctionDef):
            function(module.__dict__.get(definition.name), definition, expected[definition.name])
        elif isinstance(definition, ast.ClassDef) and definition.name in ("Native", "PowerShellCustody"):
            cls = module.__dict__.get(definition.name)
            require(type(cls) is type and cls.__module__ == name, "custody_loaded_class")
            methods = {c.co_name: c for c in expected[definition.name].co_consts if type(c) is types.CodeType}
            for method in definition.body:
                if isinstance(method, ast.FunctionDef):
                    function(cls.__dict__.get(method.name), method, methods[method.name])
    return {"module": name, "source_sha256": CUSTODY_SHA, "loaded_definitions": count,
            "package_relative_path": name + ".py", "module_path_sha256": sha(str(path).encode()),
            "fixed_system_executable": True}


def _standalone_dependencies():
    # Only the original absolute-script isolated entry uses this fixed bootstrap.
    # Ordinary Worker imports retain their existing module/class identities.
    global system_executable
    require(__name__ == "__main__" and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode, "fixed_startup_isolation_required")
    manifest, _ = package()
    fixed = (
        ("qf_worker_lifecycle", "2175dad24c8d4f2995e9ce844618459f9d09e3baa861d186a56356b3fe34bdbe"),
        ("qf_system_executable_custody", CUSTODY_SHA),
    )
    checked = []
    # Validate the entire two-module closure before executing either module.
    for name, expected in fixed:
        require(name not in sys.modules, "fixed_startup_dependency_preloaded")
        path = PACKAGE / (name + ".py")
        rows = [row for row in manifest["files"] if row.get("path") == name + ".py"]
        require(len(rows) == 1, "fixed_startup_dependency_manifest")
        raw = read(path, 1048576)
        require(len(raw) == rows[0]["size_bytes"] and sha(raw) == rows[0]["sha256"]
                and sha(raw) == expected, "fixed_startup_dependency_hash")
        checked.append((name, path, raw))
    for name, path, raw in checked:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        # Match the existing fixed-file loader, executing the bytes already read
        # and verified rather than reopening an import/search path.
        sys.modules[name] = module
        try:
            exec(compile(raw, str(path), "exec", dont_inherit=True,
                         optimize=sys.flags.optimize), module.__dict__)
        except BaseException:
            if sys.modules.get(name) is module:
                del sys.modules[name]
            raise
    system_executable = sys.modules["qf_system_executable_custody"]
    require(system_executable.CustodyError is sys.modules["qf_worker_lifecycle"].CustodyError,
            "fixed_startup_error_class_identity")
    _custody_module_identity()


def core():
    global _CORE
    if _CORE is None:
        package()
        path = PACKAGE / "qf_host_handoff_state.py"
        spec = importlib.util.spec_from_file_location("_fixed_host_handoff_state", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _CORE = module
    return _CORE


class WindowsFiles:
    """Handle-bound fileID128 checks for marker publication/deletion; no PID-only CAS."""
    def __init__(self):
        require(os.name == "nt", "native_Windows_required")
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        def api(name, restype, args):
            f = getattr(self.k, name)
            f.restype, f.argtypes = restype, args
            return f
        self.create = api("CreateFileW", wt.HANDLE,
            [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE])
        self.close = api("CloseHandle", wt.BOOL, [wt.HANDLE])
        self.info = api("GetFileInformationByHandleEx", wt.BOOL,
            [wt.HANDLE, ctypes.c_int, wt.LPVOID, wt.DWORD])
        self.setinfo = api("SetFileInformationByHandle", wt.BOOL,
            [wt.HANDLE, ctypes.c_int, wt.LPVOID, wt.DWORD])
        self.readfile = api("ReadFile", wt.BOOL,
            [wt.HANDLE, wt.LPVOID, wt.DWORD, ctypes.POINTER(wt.DWORD), wt.LPVOID])
        self.move = api("MoveFileExW", wt.BOOL, [wt.LPCWSTR, wt.LPCWSTR, wt.DWORD])
        self.flush = api("FlushFileBuffers", wt.BOOL, [wt.HANDLE])

    @contextmanager
    def handle(self, path, mutation=False):
        plain(path)
        access = 0x80000000 | (0x40000000 | 0x10000 if mutation else 0)
        h = self.create(str(path), access, 1, None, 3, 0x00200000 | 0x80000000, None)
        require(h != ctypes.c_void_p(-1).value, "native_file_open")
        try:
            yield h
        finally:
            require(self.close(h), "native_handle_close")

    def facts(self, handle):
        class Id(ctypes.Structure):
            _fields_ = [("volume", ctypes.c_uint64), ("id", ctypes.c_ubyte * 16)]
        class Standard(ctypes.Structure):
            _fields_ = [("allocation", ctypes.c_int64), ("size", ctypes.c_int64),
                        ("links", wt.DWORD), ("delete_pending", ctypes.c_ubyte), ("directory", ctypes.c_ubyte)]
        class Basic(ctypes.Structure):
            _fields_ = [("created", ctypes.c_int64), ("accessed", ctypes.c_int64),
                        ("written", ctypes.c_int64), ("changed", ctypes.c_int64), ("attributes", wt.DWORD)]
        fid, standard, basic = Id(), Standard(), Basic()
        for number, value in ((18, fid), (1, standard), (0, basic)):
            require(self.info(handle, number, ctypes.byref(value), ctypes.sizeof(value)), "file_info_unproven")
        require(standard.links == 1 and not standard.directory and not standard.delete_pending
                and not basic.attributes & 0x400, "file_object_not_plain")
        return {"volume": format(fid.volume, "016x"), "file_id": bytes(fid.id).hex(),
                "size": standard.size, "created": basic.created, "written": basic.written,
                "changed": basic.changed}

    def bytes_from(self, handle, maximum=65536):
        result = bytearray()
        while len(result) <= maximum:
            length = min(65536, maximum + 1 - len(result))
            buffer, count = ctypes.create_string_buffer(length), wt.DWORD()
            require(self.readfile(handle, buffer, length, ctypes.byref(count), None), "native_file_read")
            if not count.value:
                break
            result.extend(buffer.raw[:count.value])
        require(len(result) <= maximum, "native_read_bound")
        return bytes(result)

    def fingerprint(self, path, maximum=65536):
        with self.handle(path) as h:
            before = self.facts(h)
            require(0 <= before["size"] <= maximum, "native_read_bound")
            total, digest = 0, hashlib.sha256()
            buffer, count = ctypes.create_string_buffer(1048576), wt.DWORD()
            while True:
                require(self.readfile(h, buffer, len(buffer), ctypes.byref(count), None), "native_file_read")
                if not count.value:
                    break
                total += count.value
                require(total <= maximum, "native_read_bound")
                digest.update(buffer.raw[:count.value])
            require(before == self.facts(h) and total == before["size"], "native_read_drift")
            return {"object": before, "sha256": digest.hexdigest()}

    def immutable(self, path, raw):
        plain(path)
        if path.exists():
            require(read(path, len(raw)) == raw, "immutable_conflict")
        else:
            # Partial staging bytes are retained but never become authority or
            # prevent the next recovery phase from being written after a crash.
            tmp = path.with_name(path.name + ".uncommitted." + os.urandom(12).hex())
            plain(tmp)
            fd = os.open(str(tmp), os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_BINARY, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            require(read(tmp, len(raw)) == raw, "uncommitted_bytes_incomplete")
            with self.handle(tmp, mutation=True) as handle:
                require(self.flush(handle), "uncommitted_flush")
            require(self.move(str(tmp), str(path), 8), "immutable_publish_unknown")
        with self.handle(path, mutation=True) as handle:
            require(self.flush(handle), "immutable_readback_flush")
        require(read(path, len(raw)) == raw, "create_readback")

    def replace(self, path, raw):
        plain(path)
        tmp = path.with_name(path.name + ".tmp." + str(os.getpid()))
        self.immutable(tmp, raw)
        require(self.move(str(tmp), str(path), 1 | 8), "replace_unknown")
        require(read(path, len(raw)) == raw, "replace_readback")

    def check_object(self, handle, expected):
        actual = self.facts(handle)
        # Rename changes timestamps; volume + fileID + exact body are the ownership CAS.
        require(all(actual[k] == expected["object"][k] for k in ("volume", "file_id", "size", "created")),
                "owned_object_changed")
        require(sha(self.bytes_from(handle)) == expected["sha256"], "owned_bytes_changed")

    def publish(self, source, target, expected):
        plain(target)
        with self.handle(source, mutation=True) as h:
            self.check_object(h, expected)
            value = str(target)
            class Rename(ctypes.Structure):
                _fields_ = [("replace", wt.BOOL), ("root", wt.HANDLE), ("length", wt.DWORD),
                            ("name", wt.WCHAR * (len(value) + 1))]
            info = Rename(False, None, len(value.encode("utf-16-le")), value)
            require(Rename.name.offset == 20, "rename_ABI")
            require(self.setinfo(h, 3, ctypes.byref(info), ctypes.sizeof(info)), "marker_publish_unknown")
            require(self.flush(h), "marker_publish_flush")
        require(self.fingerprint(target)["object"]["file_id"] == expected["object"]["file_id"],
                "published_object_changed")

    def delete(self, path, expected):
        with self.handle(path, mutation=True) as h:
            self.check_object(h, expected)
            flag = wt.BOOL(True)
            require(self.setinfo(h, 4, ctypes.byref(flag), ctypes.sizeof(flag)), "owned_delete_unknown")
        require(not path.exists(), "owned_delete_readback")


@contextmanager
def locked():
    require(os.name == "nt", "native_Windows_required")
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = wt.HANDLE
    k.CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
    k.WaitForSingleObject.restype = wt.DWORD
    k.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    k.ReleaseMutex.argtypes = [wt.HANDLE]
    k.CloseHandle.argtypes = [wt.HANDLE]
    h = k.CreateMutexW(None, False, "Global\\QuantFabric.HostHandoff.local-01")
    require(h, "mutex_create")
    owned = False
    try:
        owned = k.WaitForSingleObject(h, 30000) in (0, 0x80)
        require(owned, "transaction_busy")
        yield
    finally:
        if owned:
            k.ReleaseMutex(h)
        k.CloseHandle(h)


class Store:
    def __init__(self, nonce, fs):
        core().task_ids(nonce)
        self.root, self.fs = CONTROL / nonce, fs

    def intent(self):
        return core().validate_intent(decode(read(self.root / "intent.json")))

    def state(self):
        previous, previous_raw = None, None
        gap = False
        for n in range(1, 49):
            path = self.root / ("phase-%02d.json" % n)
            if not path.exists():
                gap = True
                continue
            require(not gap, "journal_gap")
            raw = read(path)
            envelope = decode(raw)
            require(envelope["previous_sha256"] == (sha(previous_raw) if previous_raw else None), "journal_chain")
            previous = envelope["state"]
            require(previous["seq"] == n, "journal_sequence")
            previous_raw = raw
        return previous

    def save(self, previous_seq, state):
        previous = self.state()
        require((previous["seq"] if previous else 0) == previous_seq, "journal_CAS")
        prior = self.root / ("phase-%02d.json" % previous_seq)
        value = {"previous_sha256": sha(read(prior)) if previous_seq else None, "state": state}
        self.fs.immutable(self.root / ("phase-%02d.json" % state["seq"]), enc(value))

    def event(self, name):
        require(name in core().EVENTS, "fixed_event")
        path = self.root / (name + ".json")
        return decode(read(path)) if path.exists() else None

    def put_event(self, name, value):
        require(name in core().EVENTS, "fixed_event")
        previous = self.event(name)
        if previous is not None:
            require(previous == value, "event_replay_changed")
            return
        self.fs.immutable(self.root / (name + ".json"), enc(value))

    def heartbeat(self, value):
        self.fs.replace(self.root / "heartbeat.json", enc(value))



# Fixed source literals only. Values from process argv/config/native stderr are never returned.
_NATIVE_THROW_CODES = frozenset(('SYSTEM_control_access_required', 'SYSTEM_required', 'disable_phase', 'existing_activation_requires_reconciliation', 'fixed_interpreter_path', 'helper_process_binding', 'helper_source_drift', 'intent_bound', 'intent_required', 'intent_scope', 'interpreter_bound', 'interpreter_drift', 'journal_binding', 'journal_bound', 'journal_gap', 'launcher_bound', 'one_recovery_instance_required', 'original_enabled_required', 'original_task_contract', 'phase_required_before_effect', 'private_control_ACL_required', 'process_id', 'process_owner_unknown', 'recovery_activation_drift', 'register_not_fresh', 'registration_instance_bound', 'registration_mutex_timeout', 'reparse_path', 'restore_phase', 'retire_phase', 'retirement_unconfirmed', 'scheduler_lineage_unknown', 'start_phase', 'task_definition_drift', 'task_disabled', 'task_enabled_node', 'unexpected_control_ACL', 'unexpected_control_deny'))
_READONLY_VALUEERROR_CODES = frozenset(('Host_exact_argv_required', 'Host_parent_required', 'Host_release_path_required', 'active_pointer_not_this_package', 'custody_fixed_source', 'custody_fixed_source_or_executable', 'custody_loaded_class', 'custody_loaded_definition', 'custody_loaded_module_path', 'duplicate_key', 'file_info_unproven', 'file_object_not_plain', 'fixed_PowerShell_operation_deadline', 'fixed_native_operation', 'installed_source_nonunique', 'native_Windows_required', 'native_file_open', 'native_file_read', 'native_handle_close', 'native_operation_unknown:process', 'native_operation_unknown:snapshot', 'native_process_owner', 'native_read_bound', 'native_read_drift', 'old_Host_source_not_qualified_same_body', 'open_changed', 'origin_chain_image', 'original_Worker_exact_argv', 'original_claim_required', 'original_worker_owner', 'physical_interpreter_paths_required', 'process_argv_bound', 'process_argv_unknown', 'process_cycle', 'process_id', 'read_bound', 'read_changed', 'readonly_diagnostic_claim_changed', 'readonly_diagnostic_package_identity', 'readonly_native_operation', 'scheduled_action_binary', 'scheduled_action_exact', 'unqualified_package_contract'))
_READONLY_EXCEPTION_CLASSES = frozenset(("ValueError", "OSError", "FileNotFoundError", "PermissionError",
    "TimeoutExpired", "TimeoutError", "KeyError", "TypeError", "RuntimeError", "AttributeError", "JSONDecodeError"))


def _native_safe_observation(operation, result, child_started):
    require(operation in {"secure", "snapshot", "register", "registration_status", "selfproof", "task_state",
                          "disable", "restore", "start", "retire", "process"}, "fixed_native_operation")
    output, error = getattr(result, "stdout", None), getattr(result, "stderr", None)
    returncode = getattr(result, "returncode", None)
    code = "UNKNOWN_NOT_REPORTED"
    if type(error) is bytes and len(error) <= 65536:
        text = error.decode("utf-8-sig", errors="replace")
        candidates = set(re.findall(r"(?m)^\s*(?:\+\s*)?FullyQualifiedErrorId\s*:\s*([A-Za-z][A-Za-z0-9_]{0,95})\s*$", text))
        known = candidates & _NATIVE_THROW_CODES
        if len(candidates) == 1 and len(known) == 1:
            code = next(iter(known))
    return {"operation": operation, "object_role": "FIXED_SYSTEM_POWERSHELL",
            "child_launch_attempted": child_started,
            "returncode": returncode if type(returncode) is int and -(2**31) <= returncode < 2**31 else None,
            "stdout_bytes": len(output) if type(output) is bytes else None,
            "stderr_bytes": len(error) if type(error) is bytes else None,
            "fixed_native_throw_code": code,
            "raw_output_exported": False}


def _readonly_ps_projection(value):
    if type(value) is not dict:
        return None
    report = {"raw_output_exported": False}
    operation = value.get("operation")
    report["operation"] = operation if type(operation) is str and operation in {"snapshot", "process"} else "UNKNOWN"
    report["object_role"] = "FIXED_SYSTEM_POWERSHELL"
    for key in ("child_launch_attempted", "custody_handles_closed"):
        v = value.get(key)
        report[key] = v if type(v) is bool else None
    v = value.get("returncode")
    report["returncode"] = v if type(v) is int and -(2**31) <= v < 2**31 else None
    for key in ("stdout_bytes", "stderr_bytes"):
        v = value.get(key)
        report[key] = v if type(v) is int and 0 <= v < 2**63 else None
    v = value.get("fixed_native_throw_code")
    report["fixed_native_throw_code"] = v if type(v) is str and v in _NATIVE_THROW_CODES else "UNKNOWN_NOT_REPORTED"
    return report


def _binding_observe(native, phase):
    value = getattr(native, "_readonly_binding_observation", None)
    if type(value) is dict:
        value["phase"] = phase


class Native:
    def __init__(self, store=None):
        self.fs = WindowsFiles()
        self.store = store

    def ps(self, operation, nonce=None, pid=None):
        require(operation in {"secure","snapshot","register","registration_status","selfproof","task_state",
                              "disable","restore","start","retire","process"}, "fixed_native_operation")
        package()
        _custody_module_identity()
        powershell = system_executable.PATH
        command = [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                   "-File", str(PACKAGE / "HostHandoffNative.ps1"), "-Operation", operation]
        if nonce is not None:
            core().task_ids(nonce)
            command += ["-IntentId", nonce]
        if pid is not None:
            require(type(pid) is int and 0 < pid < 2**32, "process_id")
            command += ["-ProcessId", str(pid)]
        deadline = time.monotonic() + 25
        custody = system_executable.PowerShellCustody(powershell, deadline)
        child_started = False
        try:
            with custody:
                _custody_module_identity()
                remaining = deadline - time.monotonic()
                require(remaining > 0, "fixed_PowerShell_operation_deadline")
                child_started = True
                result = subprocess.run(command, capture_output=True, timeout=min(20, remaining), check=False,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                _custody_module_identity()
        except Exception as error:
            error.qf_host_ps = {"operation": operation, "object_role": "FIXED_SYSTEM_POWERSHELL",
                "child_launch_attempted": child_started,
                "custody_handles_closed": getattr(custody, "evidence", {}).get("handles_closed")}
            raise
        if not (result.returncode == 0 and len(result.stdout) <= 65536 and len(result.stderr) <= 65536):
            error = ValueError("native_operation_unknown:" + operation)
            error.qf_host_ps = _native_safe_observation(operation, result, child_started)
            raise error
        return decode(result.stdout.decode("utf-8-sig").encode()) if result.stdout.strip() else None

    def process(self, pid):
        return self.ps("process", pid=pid)

    def alive(self, identity):
        p = self.process(identity["pid"])
        return p is not None and p["created"] == identity["created"]

    def argv(self, process):
        shell = ctypes.WinDLL("shell32", use_last_error=True)
        shell.CommandLineToArgvW.restype = ctypes.POINTER(wt.LPWSTR)
        shell.CommandLineToArgvW.argtypes = [wt.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
        self.fs.k.LocalFree.restype = wt.HANDLE
        self.fs.k.LocalFree.argtypes = [wt.HANDLE]
        count = ctypes.c_int()
        pointer = shell.CommandLineToArgvW(process["command_line"], ctypes.byref(count))
        require(bool(pointer), "process_argv_unknown")
        try:
            require(0 < count.value <= 20, "process_argv_bound")
            return [pointer[n] for n in range(count.value)]
        finally:
            self.fs.k.LocalFree(ctypes.cast(pointer, wt.HANDLE))

    def host_source(self, process):
        # Script argv is not evidence of the actual executable image.
        require(Path(process["image"]) == Path(
                r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"),
                "origin_chain_image")
        args = self.argv(process)
        require(len(args) == 10 and [x.lower() for x in args[1:5]] ==
                ["-noprofile", "-executionpolicy", "bypass", "-file"]
                and args[6].lower() == "-nodeid" and args[7] == "local-01"
                and args[8].lower() == "-configpath" and Path(args[9]) == CONFIG,
                "Host_exact_argv_required")
        path = Path(args[5])
        require(path.is_absolute() and path.name == "WorkerHost.ps1"
                and path.parent.parent == PACKAGE.parent, "Host_release_path_required")
        plain(path)
        return path

    def chain(self, pid):
        result = []
        for _ in range(5):
            p = self.process(pid)
            require(p is not None and p["sid"] == "S-1-5-18", "native_process_owner")
            require(not any(x["pid"] == p["pid"] for x in result), "process_cycle")
            result.append(p)
            if any(Path(arg).name == "WorkerHost.ps1" for arg in self.argv(p)):
                self.host_source(p)
                return result
            pid = p["parent_pid"]
        raise ValueError("original_Host_chain_unproven")

    def interpreter_mapping(self, process):
        args = self.argv(process)
        require(len(args) == 4 and Path(args[1]) == PACKAGE / "local_worker_client.py"
                and args[2] == "-c" and Path(args[3]) == CONFIG, "original_Worker_exact_argv")
        paths = {"launcher": Path(sys.executable).resolve(),
                 "argv0": Path(args[0]), "process_image": Path(process["image"])}
        require(all(path.is_absolute() for path in paths.values()), "physical_interpreter_paths_required")
        return {name: {"path": str(path), "identity": self.fs.fingerprint(path, 134217728)}
                for name, path in paths.items()}

    def interpreter_unchanged(self, intent):
        mapping = intent["binding"]["interpreter_mapping"]
        require(type(mapping) is dict and set(mapping) == {"launcher", "argv0", "process_image"},
                "interpreter_mapping_schema")
        require(mapping["launcher"] == {"path": intent["binding"]["python"],
                "identity": intent["binding"]["python_identity"]}, "interpreter_launcher_binding")
        for value in mapping.values():
            require(set(value) == {"path", "identity"} and Path(value["path"]).is_absolute(),
                    "physical_interpreter_mapping")
            if self.fs.fingerprint(Path(value["path"]), 134217728) != value["identity"]:
                return False
        return True

    def child_interpreter_matches(self, intent, process, args):
        mapping = intent["binding"]["interpreter_mapping"]
        return (bool(args) and Path(process["image"]) == Path(mapping["process_image"]["path"])
                and Path(args[0]) == Path(mapping["argv0"]["path"])
                and self.interpreter_unchanged(intent))

    def binding(self, worker):
        _binding_observe(self, 'BINDING_PACKAGE')
        m, manifest_sha = package()
        _binding_observe(self, 'BINDING_SNAPSHOT')
        data = self.ps("snapshot", pid=os.getpid())
        _binding_observe(self, 'BINDING_PARENT_CHAIN')
        chain = self.chain(os.getpid())
        require(chain[-1]["pid"] != os.getpid(), "Host_parent_required")
        _binding_observe(self, 'BINDING_INTERPRETER')
        interpreter = self.interpreter_mapping(chain[0])
        task = data["task"]
        host = PACKAGE / "WorkerHost.ps1"
        _binding_observe(self, 'BINDING_OLD_HOST_SOURCE')
        old_host_source = self.host_source(chain[-1])
        _binding_observe(self, 'BINDING_OLD_HOST_OBJECT')
        old_host_identity = self.fs.fingerprint(old_host_source)
        _binding_observe(self, 'BINDING_HOST_BODY_MATCH')
        require(old_host_identity["sha256"] == self.fs.fingerprint(host)["sha256"],
                "old_Host_source_not_qualified_same_body")
        _binding_observe(self, 'BINDING_TASK_BINARY')
        require(task["execute"].lower() in {"powershell.exe",
                str(Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe").lower()},
                "scheduled_action_binary")
        expected = '-NoProfile -ExecutionPolicy Bypass -File "%s" -NodeId "local-01" -ConfigPath "%s"' % (host, CONFIG)
        _binding_observe(self, 'BINDING_TASK_ACTION')
        require(task["arguments"] == expected and task["enabled"] is True, "scheduled_action_exact")
        _binding_observe(self, 'BINDING_POINTER_READ')
        pointer = decode(read(WORK / "active_worker_release.json"))
        _binding_observe(self, 'BINDING_POINTER_IDENTITY')
        require(Path(pointer["release_dir"]) == PACKAGE and pointer["source_hash"] == worker._runtime_source_hash,
                "active_pointer_not_this_package")
        _binding_observe(self, 'BINDING_FINAL_FINGERPRINTS')
        return {"task": task, "host": {k: chain[-1][k] for k in ("pid", "created")},
            "worker": {k: chain[0][k] for k in ("pid", "created")},
            "old_chain": [{k:p[k] for k in ("pid","created")} for p in chain],
            "old_host_source": str(old_host_source), "old_host_identity": old_host_identity,
            "host_target": self.fs.fingerprint(host),
            "helper_sha256": sha(read(PACKAGE / "qf_host_handoff.py", 1048576)),
            "manifest_sha256": manifest_sha,
            "pointer_sha256": sha(read(WORK / "active_worker_release.json")),
            "config_sha256": sha(read(CONFIG, 1048576)),
            "interpreter_mapping": interpreter,
            "python": interpreter["launcher"]["path"],
            "python_identity": interpreter["launcher"]["identity"]}

    def binding_unchanged(self, intent):
        _, manifest_sha = package()
        return (manifest_sha == intent["binding"]["manifest_sha256"]
            and sha(read(CONFIG, 1048576)) == intent["binding"]["config_sha256"]
            and sha(read(WORK / "active_worker_release.json")) == intent["binding"]["pointer_sha256"]
            and self.fs.fingerprint(PACKAGE / "WorkerHost.ps1") == intent["binding"]["host_target"]
            and self.interpreter_unchanged(intent)
            and self.ps("task_state", intent["intent_id"])["definition_sha256"] ==
                intent["binding"]["task"]["definition_sha256"])

    def prove_independent(self, intent):
        proof = self.ps("selfproof", intent["intent_id"], os.getpid())
        own = proof["process"]
        require(own["pid"] == os.getpid(), "helper_pid")
        old_ids = {(p["pid"], p["created"]) for p in intent["binding"]["old_chain"]}
        lineage = proof["lineage"]
        require(lineage and lineage[0] == own and len(lineage) <= 6, "scheduler_lineage_schema")
        require(any(p["pid"] == proof["engine_pid"] for p in lineage), "scheduler_engine_not_ancestor")
        outside = not any((p["pid"], p["created"]) in old_ids for p in lineage)
        k = self.fs.k
        k.GetCurrentProcess.restype = wt.HANDLE
        k.IsProcessInJob.restype = wt.BOOL
        k.IsProcessInJob.argtypes = [wt.HANDLE, wt.HANDLE, ctypes.POINTER(wt.BOOL)]
        in_job = wt.BOOL()
        require(k.IsProcessInJob(k.GetCurrentProcess(), None, ctypes.byref(in_job)), "job_status_unproven")
        return {"intent_sha256": core().digest(intent), "helper_pid": own["pid"],
            "helper_created": own["created"], "helper_sha256": sha(read(Path(__file__), 1048576)),
            "owner_sid": own["sid"], "session_id": own["session_id"], "in_job": bool(in_job.value),
            "engine_pid": proof["engine_pid"], "task_instance": proof["task_instance"],
            "launcher_exited": proof["launcher_exited"], "outside_old_chain": outside,
            "recovery_registered": proof["recovery_registered"]}

    def canary_claim_is_current(self, intent, request):
        if not self.old_worker_alive(intent) or not self.old_host_alive(intent):
            return False
        state = decode(read(WORK / "active_task_state.json", 1048576))
        task = state.get("task") or {}
        return (state.get("phase") == "RUNNING" and state.get("task_id") == request["task_id"]
                and task.get("claim_id") == request["claim_id"]
                and task.get("worker_generation") == request["generation"])

    def disable_existing_task(self, intent):
        require(int(time.time()) < intent["admit_until"], "disable_admission_expired")
        require(self.ps("disable", intent["intent_id"])["enabled"] is False, "disable_readback")

    def restore_existing_task(self, intent, owned):
        if not owned:
            require(self.ps("task_state", intent["intent_id"])["enabled"] is True,
                    "unowned_disabled_task_preserved")
            return
        require(self.ps("restore", intent["intent_id"])["enabled"] is True, "restore_readback")

    def marker_absent(self):
        plain(MARKER)
        return not MARKER.exists()

    def stage_owned_marker(self, intent):
        require(int(time.time()) < intent["admit_until"], "marker_admission_expired")
        require(self.marker_absent(), "marker_preexists")
        path = self.store.root / "marker.staged"
        raw = enc({"contract": CONTRACT, "intent_id": intent["intent_id"],
                   "intent_sha256": core().digest(intent), "admit_until": intent["admit_until"]})
        if not path.exists():
            self.fs.immutable(path, raw)
        require(read(path) == raw, "staged_marker_conflict")
        return self.fs.fingerprint(path)

    def publish_owned_marker(self, intent, marker):
        require(int(time.time()) < intent["admit_until"], "publish_admission_expired")
        if MARKER.exists():
            with self.fs.handle(MARKER) as h:
                self.fs.check_object(h, marker)
            return
        self.fs.publish(self.store.root / "marker.staged", MARKER, marker)

    def remove_owned_marker(self, intent, marker):
        for path in (MARKER, self.store.root / "marker.staged"):
            if path.exists():
                self.fs.delete(path, marker)

    def controls_restored(self, intent):
        return self.marker_absent() and self.ps("task_state", intent["intent_id"])["enabled"] is True

    def old_host_alive(self, intent):
        return self.alive(intent["binding"]["host"])

    def old_worker_alive(self, intent):
        return self.alive(intent["binding"]["worker"])

    def existing_task_running(self, intent):
        return self.ps("task_state", intent["intent_id"])["state"] in {"Running", "Queued"}

    def start_existing_task_once(self, intent):
        self.ps("start", intent["intent_id"])

    def new_lineage_verified(self, intent):
        try:
            runtime = decode(read(WORK / RUNTIME_IDENTITY_NAME))
            require(runtime["schema_version"] == "worker_runtime_identity_v1"
                    and runtime["node_id"] == intent["node_id"]
                    and type(runtime["runtime_pid"]) is int and runtime["runtime_pid"] > 0
                    and runtime["worker_generation"] == runtime["runtime_instance_id"]
                    and runtime["runtime_instance_id"] != intent["generation"]
                    and runtime["runtime_source_hash"] == intent["source_hash"]
                    and runtime["package_hash"] == intent["package_hash"]
                    and runtime["startup_owner"] == "task_scheduler_worker_host", "new_runtime_identity")
            heartbeat = datetime.fromisoformat(runtime["heartbeat_at"].replace("Z", "+00:00"))
            require(0 <= (datetime.now(timezone.utc) - heartbeat).total_seconds() <= 60,
                    "new_runtime_stale")
            chain = self.chain(int(runtime["runtime_pid"]))
            require(chain[0]["pid"] == runtime["runtime_pid"]
                    and int(chain[-1]["created"]) > int(intent["binding"]["host"]["created"])
                    and int(chain[0]["created"]) > int(intent["binding"]["worker"]["created"]), "old_Host")
            target = PACKAGE / "WorkerHost.ps1"
            require(self.host_source(chain[-1]) == target, "new_Host_target")
            args = self.argv(chain[0])
            require(len(args) == 4 and Path(args[1]) == PACKAGE / "local_worker_client.py"
                    and args[2] == "-c" and Path(args[3]) == CONFIG, "new_Worker_exact_argv")
            require(self.child_interpreter_matches(intent, chain[0], args), "new_Worker_interpreter_mapping")
            require(self.fs.fingerprint(target) == intent["binding"]["host_target"], "new_Host_object")
            require(self.existing_task_running(intent) and self.binding_unchanged(intent), "new_task_binding")
            require(0 <= (datetime.now(timezone.utc) - heartbeat).total_seconds() <= 60,
                    "new_runtime_stale_after_checks")
            return True
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def registration_status(self, intent):
        status = self.ps("registration_status", intent["intent_id"])
        require(type(status) is dict and set(status) == {"schema", "intent_id", "intent_sha256",
                    "status", "instance_count", "definition_verified"}
                and status["schema"] == "host_handoff_registration_observation_v1"
                and status["intent_id"] == intent["intent_id"]
                and status["intent_sha256"] == core().digest(intent), "registration_observation_binding")
        require(type(status["definition_verified"]) is bool
                and type(status["instance_count"]) is int and 0 <= status["instance_count"] <= 8,
                "registration_instance_bound")
        expected = {"ABSENT": (0, False), "PRESENT_STOPPED": (0, True)}
        if status["status"] in expected:
            require((status["instance_count"], status["definition_verified"]) == expected[status["status"]],
                    "registration_observation_inconsistent")
        else:
            require(status["status"] == "PRESENT_RUNNING" and status["instance_count"] > 0
                    and status["definition_verified"] is True, "registration_outcome_unknown")
        return status

    def retire_recovery(self, intent):
        require(self.ps("retire", intent["intent_id"]) == {"retired": True}, "retirement_outcome_unknown")
        active = CONTROL / "active.json"
        if active.exists():
            value = decode(read(active))
            require(value == {"intent_id": intent["intent_id"], "intent_sha256": core().digest(intent)},
                    "active_owner_changed")
            self.fs.delete(active, self.fs.fingerprint(active))


def active():
    path = CONTROL / "active.json"
    if not path.exists():
        return None
    reference = decode(read(path))
    require(set(reference) == {"intent_id", "intent_sha256"}, "active_schema")
    s = Store(reference["intent_id"], WindowsFiles())
    intent = s.intent()
    require(core().digest(intent) == reference["intent_sha256"], "active_identity")
    return s, intent


def current_claim(worker, task_id):
    claim = worker._current_claim_context
    require(worker.node_id == "local-01" and worker._startup_owner == "task_scheduler_worker_host",
            "original_worker_owner")
    require(worker.config.get("current_task") == task_id and claim.get("task_id") == task_id
            and claim.get("worker_generation") == worker._runtime_instance_id
            and all(type(claim.get(k)) is str and claim[k] for k in
                    ("claim_id", "lease_token", "worker_generation")), "original_claim_required")
    return claim



class _ReadOnlyBindingNative(Native):
    """The startup-governance observer cannot select a mutating native operation."""
    def ps(self, operation, nonce=None, pid=None):
        require(operation in {"snapshot", "process"} and nonce is None, "readonly_native_operation")
        return super().ps(operation, pid=pid)


def readonly_binding_diagnostic(worker, task_id):
    """One original current claim. No secure/marker/registration or state/file writes."""
    observation = {"phase": "CURRENT_CLAIM"}
    try:
        require(os.name == "nt", "native_Windows_required")
        claim = dict(current_claim(worker, task_id))
        observation["phase"] = "PACKAGE_IDENTITY"
        manifest, _ = package()
        identity = dict(getattr(worker, "_package_identity_cache", {}) or {})
        require(identity.get("identity_proven") is True
                and manifest["source_hash"] == worker._runtime_source_hash == identity.get("disk_source_hash")
                and manifest["package_hash"] == identity.get("package_hash"), "readonly_diagnostic_package_identity")
        native = _ReadOnlyBindingNative()
        native._readonly_binding_observation = observation
        bound = Native.binding(native, worker)
        observation["phase"] = "CLAIM_RECHECK"
        again = current_claim(worker, task_id)
        require(all(again.get(k) == claim.get(k) for k in
                    ("task_id", "claim_id", "lease_token", "worker_generation")), "readonly_diagnostic_claim_changed")
        return {"status": "READONLY_BINDING_VERIFIED", "status_ok": True, "phase": "COMPLETE",
                "fixed_error_code": None, "exception_class": None,
                "binding_predicates_passed": True, "Host_parent_pid": bound["host"]["pid"],
                "Worker_pid": bound["worker"]["pid"], "parent_chain_length": len(bound["old_chain"]),
                "current_claim_bound": True, "read_only": True, "Host_adopted": False,
                "control_operation_attempted": False, "raw_argv_config_lease_token_or_output_exported": False,
                "diagnostic_scope": "binding_subsequence_only",
                "original_mutex_active_marker_not_reproduced": True,
                "original_ACTIVE_AND_BINDING_full_phase_proven": False}
    except Exception as error:
        code = str(error) if type(error) is ValueError else ""
        code = code if code in _READONLY_VALUEERROR_CODES else "UNKNOWN_FIXED_READ_OR_NATIVE_ERROR"
        kind = type(error).__name__
        kind = kind if kind in _READONLY_EXCEPTION_CLASSES else "OTHER"
        return {"status": "READONLY_BINDING_REJECTED", "status_ok": False,
                "phase": observation["phase"], "fixed_error_code": code, "exception_class": kind,
                "PowerShell_observation": _readonly_ps_projection(getattr(error, "qf_host_ps", None)),
                "binding_predicates_passed": False, "read_only": True, "Host_adopted": False,
                "control_operation_attempted": False, "raw_argv_config_lease_token_or_output_exported": False,
                "diagnostic_scope": "binding_subsequence_only",
                "original_mutex_active_marker_not_reproduced": True,
                "original_ACTIVE_AND_BINDING_full_phase_proven": False}


def prepare(worker, task_id, params):
    if params.get("operation") == "reconcile":
        return reconcile(worker, task_id, params)
    observation = {"phase": "PRECHECK", "object_role": "CLAIM_AND_SOURCE",
        "secure": "NOT_ATTEMPTED", "intent": "NOT_ATTEMPTED", "active": "NOT_ATTEMPTED",
        "registration": "NOT_ATTEMPTED", "cleanup": "NOT_ATTEMPTED_BY_PREPARE"}
    try:
        return _prepare(worker, task_id, params, observation)
    except Exception as error:
        ps = getattr(error, "qf_host_ps", None)
        if observation["phase"] == "SECURE" and type(ps) is dict and ps.get("child_launch_attempted") is False:
            observation["secure"] = "NOT_REACHED_CHILD"
        code = str(error)
        if code not in {"hardlink_path", "reparse_path", "fixed_PowerShell_operation_deadline",
                        "READY_timeout_no_canary_authority", "another_or_replayed_intent", "preexisting_marker"}:
            code = "SYSTEM_EXECUTABLE_CUSTODY_REJECTED" if re.fullmatch("system_executable_[a-z_]{1,96}", code) else "FIXED_STEP_FAILED"
        return {"status_ok": False, "result_status": "failed", "contract": CONTRACT,
            "phase": observation["phase"], "failure_code": code, "failure_observation": observation,
            "object_observation": getattr(error, "qf_host_object", {"role": observation["object_role"]}),
            "PowerShell_observation": ps, "automatic_retry": False, "same_session_retry_authorized": False,
            "Host_adopted": False, "effect_state_is_current_filesystem_proof": False,
            "raw_error_or_traceback_exported": False}


def _prepare(worker, task_id, params, observation):
    require(os.name == "nt", "native_Windows_required")
    if params.get("operation") == "reconcile":
        return reconcile(worker, task_id, params)
    require(set(params) == {"worker_lifecycle_maintenance", "operation", "intent_id",
                           "admit_until", "live_forbidden", "deploy_forbidden"}
            and params["worker_lifecycle_maintenance"] == CONTRACT
            and params["operation"] == "prepare"
            and params["live_forbidden"] is True and params["deploy_forbidden"] is True,
            "fixed_maintenance_contract")
    require(not worker.config.get("research_d_io_required"), "D_required_canary_route_not_qualified")
    claim = current_claim(worker, task_id)
    prep, canary = core().task_ids(params["intent_id"])
    require(task_id == prep, "preparation_task_identity")
    now = int(time.time())
    manifest, _ = package()
    identity = dict(getattr(worker, "_package_identity_cache", {}) or {})
    require(identity.get("identity_proven") is True
            and manifest["source_hash"] == worker._runtime_source_hash == identity.get("disk_source_hash")
            and identity.get("package_hash") == manifest["package_hash"]
            and str(identity.get("worker_version", "")).lstrip("Vv") != "1.1.23.177",
            "actual_successor_package_not_relabelled177")
    native = Native()
    observation.update(phase="SECURE", object_role="PRIVATE_CONTROL_ROOT", secure="UNKNOWN")
    native.ps("secure")
    observation.update(phase="ACTIVE_AND_BINDING", object_role="ACTIVE_REFERENCE_AND_BINDING", secure="RETURNED_SUCCESS")
    with locked():
        require(active() is None, "another_or_replayed_intent")
        require(native.marker_absent(), "preexisting_marker")
        intent = {"contract": CONTRACT, "intent_id": params["intent_id"], "prepare_task_id": prep,
            "canary_task_id": canary, "created_at": now, "admit_until": params["admit_until"],
            "recovery_seconds": 300, "node_id": "local-01", "generation": worker._runtime_instance_id,
            "prepare_claim_id": claim["claim_id"], "source_hash": worker._runtime_source_hash,
            "package_hash": identity["package_hash"], "binding": native.binding(worker)}
        core().validate_intent(intent)
        root = CONTROL / intent["intent_id"]
        observation.update(phase="INTENT_PUBLICATION", object_role="HOST_INTENT", intent="UNKNOWN")
        root.mkdir(exist_ok=False)
        native.fs.immutable(root / "intent.json", enc(intent))
        observation.update(phase="ACTIVE_PUBLICATION", object_role="HOST_ACTIVE_REFERENCE", intent="PUBLISHED", active="UNKNOWN")
        native.fs.immutable(CONTROL / "active.json", enc({
            "intent_id": intent["intent_id"], "intent_sha256": core().digest(intent)}))
        observation["active"] = "PUBLISHED"
    # Registration process must EXIT before the scheduled helper can publish READY.
    observation.update(phase="REGISTRATION", object_role="OWNED_RECOVERY_TASK", registration="UNKNOWN")
    native.ps("register", intent["intent_id"])
    observation.update(phase="READY_READBACK", object_role="PHASE_AND_HEARTBEAT", registration="RETURNED_SUCCESS")
    until = time.monotonic() + 90
    while time.monotonic() < until:
        with locked():
            store = Store(intent["intent_id"], native.fs)
            state = store.state()
            if state and state["phase"] == "READY":
                live = decode(read(store.root / "heartbeat.json"))
                require(0 <= int(time.time()) - live["at"] <= core().READY_LEASE_SECONDS and live["native"]["launcher_exited"],
                        "READY_not_live")
                return {"status_ok": True, "contract": CONTRACT, "phase": "READY_NOT_SETTLED",
                        "intent_id": intent["intent_id"], "intent_sha256": core().digest(intent),
                        "canary_task_id": canary, "native": live["native"],
                        "research_run": False, "paid_model": False, "Host_adopted": False}
        time.sleep(0.5)
    raise ValueError("READY_timeout_no_canary_authority")


def reconcile(worker, task_id, params):
    require(os.name == "nt", "native_Windows_required")
    require(set(params) == {"worker_lifecycle_maintenance", "operation", "intent_id",
                           "admit_until", "live_forbidden", "deploy_forbidden", "reconcile_attempt"}
            and params["worker_lifecycle_maintenance"] == CONTRACT
            and params["operation"] == "reconcile"
            and params["live_forbidden"] is True and params["deploy_forbidden"] is True,
            "fixed_reconciliation_contract")
    require(not worker.config.get("research_d_io_required"), "D_required_canary_route_not_qualified")
    claim = current_claim(worker, task_id)
    attempt = params["reconcile_attempt"]
    require(task_id == core().reconcile_task_id(params["intent_id"], attempt), "reconciliation_task_identity")
    with locked():
        bound = active()
        owns_active = bound is not None and bound[1]["intent_id"] == params["intent_id"]
        if owns_active:
            store, intent = bound
        else:
            # Only an already recorded exact claim may read back completed cleanup.
            # Never use another intent's active reference as cleanup authority.
            store = Store(params["intent_id"], WindowsFiles())
            intent = store.intent()
        require(intent["intent_id"] == params["intent_id"]
                and type(params["admit_until"]) is int
                and intent["admit_until"] == params["admit_until"], "reconciliation_no_new_deadline")
        manifest, _ = package()
        identity = dict(getattr(worker, "_package_identity_cache", {}) or {})
        require(identity.get("identity_proven") is True
                and worker._runtime_source_hash == identity.get("disk_source_hash") ==
                    manifest["source_hash"] == intent["source_hash"]
                and identity.get("package_hash") == manifest["package_hash"] == intent["package_hash"],
                "reconciliation_original_package")
        require(not worker._task_outbox_pending(intent["prepare_task_id"]), "preparation_outbox_pending")
        native = Native(store)
        tx = core().Transaction(intent, store, native)
        terminal = tx.state["phase"] in core().TERMINAL
        if not terminal:
            require(owns_active and tx.state["phase"] in {"PREPARED", "READY", "WAIT_CANARY"}
                    and tx.state["scheduler_owned"] is False and tx.state["marker"] is None
                    and tx.state["canary_claim"] is None and tx.state["start_attempted"] is False
                    and tx.state["recovery_started_at"] is None
                    and store.event("canary_request") is None, "reconciliation_pre_control_only")
        require(native.binding_unchanged(intent) and native.controls_restored(intent)
                and not (store.root / "marker.staged").exists(), "reconciliation_controls_untouched")
        # This is a separately claimed cleanup, never a retry of registration or canary.
        reference = {"intent_sha256": core().digest(intent), "task_id": task_id,
            "claim_id": claim["claim_id"], "generation": worker._runtime_instance_id,
            "node_id": worker.node_id, "source_hash": worker._runtime_source_hash}
        claim_path = store.root / ("reconcile-%02d-claim.json" % attempt)
        if not owns_active:
            require(terminal and claim_path.exists() and read(claim_path) == enc(reference),
                    "completed_cleanup_exact_claim_required")
        else:
            native.fs.immutable(claim_path, enc(reference))
        observation = native.registration_status(intent)
        if not owns_active:
            require(observation["status"] == "ABSENT", "completed_cleanup_registration_not_absent")
            outcome = "TERMINAL_CLEANUP_CONFIRMED"
        elif observation["status"] == "PRESENT_RUNNING":
            outcome = "RECOVERY_OWNER_RUNNING_NO_RETRY"
        else:
            # The native register launcher shares this mutex and rechecks Phase.
            # A late instance sees this terminal state before any control mutation.
            if not terminal:
                tx.save("ABORTED_BEFORE_ACTIVATION", reason="original_claim_registration_reconciled")
            native.retire_recovery(intent)
            outcome = ("ABORTED_BEFORE_ACTIVATION" if tx.state["phase"] == "ABORTED_BEFORE_ACTIVATION"
                       else "TERMINAL_CLEANUP_CONFIRMED")
        return {"status_ok": True, "contract": CONTRACT, "phase": outcome,
            "terminal_phase": tx.state["phase"] if tx.state["phase"] in core().TERMINAL else None,
            "intent_id": intent["intent_id"], "intent_sha256": core().digest(intent),
            "observation": observation, "research_run": False, "paid_model": False,
            "Host_adopted": False, "registration_retried": False}


def note_ack(worker, payload, reply):
    if worker.node_id != "local-01" or not (CONTROL / "active.json").exists():
        return
    with locked():
        bound = active()
        if bound is None:
            return
        store, intent = bound
        role = "prep" if payload.get("task_id") == intent["prepare_task_id"] else (
            "canary" if payload.get("task_id") == intent["canary_task_id"] else None)
        if role is None:
            return
        require(reply.get("status") == "received" and reply.get("task_id") == payload.get("task_id"),
                "original_ACK_required")
        event = {"intent_sha256": core().digest(intent), "task_id": payload["task_id"],
            "claim_id": payload["claim_id"], "generation": payload["worker_generation"],
            "node_id": payload["node_id"], "status": payload["status"],
            "payload_sha256": sha(enc(payload))}
        request = store.event("canary_request")
        core().valid_event(intent, event, role, request["claim_id"] if request else None)
        store.put_event(role + "_ack", event)


def note_settled(worker, task):
    if worker.node_id != "local-01" or not (CONTROL / "active.json").exists():
        return True
    with locked():
        bound = active()
        if bound is None:
            return True
        store, intent = bound
        role = "prep" if task.get("task_id") == intent["prepare_task_id"] else (
            "canary" if task.get("task_id") == intent["canary_task_id"] else None)
        if role is None:
            return True
        require(not worker._task_outbox_pending(task["task_id"]), "original_outbox_pending")
        ack = store.event(role + "_ack")
        if ack is None:
            return False
        require(task.get("claim_id") == ack["claim_id"]
                and task.get("worker_generation") == ack["generation"], "settled_claim_changed")
        store.put_event(role + "_settled", ack)
        return True


def claim_canary(worker, task_id, params):
    claim = current_claim(worker, task_id)
    nonce = params["host_handoff_intent"]
    core().task_ids(nonce)
    with locked():
        bound = active()
        require(bound is not None, "no_prepared_intent")
        store, intent = bound
        require(intent["intent_id"] == nonce and task_id == intent["canary_task_id"]
                and intent["generation"] == worker._runtime_instance_id, "canary_scope")
        require(int(time.time()) < intent["admit_until"], "canary_expired")
        state = store.state()
        require(state["phase"] == "WAIT_CANARY" and store.event("prep_settled") is not None,
                "preparation_not_READY_and_settled")
        require(store.event("canary_request") is None, "one_canary_no_replay")
        store.put_event("canary_request", {"intent_sha256": core().digest(intent),
            "task_id": task_id, "claim_id": claim["claim_id"], "generation": worker._runtime_instance_id,
            "node_id": worker.node_id})
    until = time.monotonic() + 90
    while time.monotonic() < until:
        with locked():
            state = store.state()
            if state["phase"] == "ARMED":
                live = decode(read(store.root / "heartbeat.json"))
                require(0 <= int(time.time()) - live["at"] <= core().READY_LEASE_SECONDS, "helper_not_live")
                require(int(time.time()) < intent["admit_until"], "canary_expired_before_arm_return")
                return
            require(state["phase"] not in core().TERMINAL and state["recovery_started_at"] is None,
                    "canary_arm_aborted")
        time.sleep(0.5)
    raise ValueError("canary_arm_timeout_no_exit")


def exit_decision(worker, task):
    if worker.node_id != "local-01" or not (CONTROL / "active.json").exists():
        return "ABORT" if "host_handoff_intent" in (task.get("params") or {}) else "GO"
    with locked():
        bound = active()
        if bound is None:
            # Unrelated legacy canary keeps its original child-only semantics.
            return "ABORT" if "host_handoff_intent" in (task.get("params") or {}) else "GO"
        store, intent = bound
        if task.get("task_id") != intent["canary_task_id"]:
            return "HOLD"
        state = store.state()
        heartbeat = decode(read(store.root / "heartbeat.json"))
        try:
            core().exit_permitted(intent, state, heartbeat, int(time.time()))
            native = Native(store)
            pid = heartbeat["native"]["helper_pid"]
            proof = native.process(pid)
            require(proof is not None and proof["created"] == heartbeat["native"]["helper_created"],
                    "READY_helper_dead_or_PID_reused")
            require(native.binding_unchanged(intent), "exit_binding_changed")
            marker = state["marker"]
            with native.fs.handle(MARKER) as handle:
                native.fs.check_object(handle, marker)
            require(native.ps("task_state", intent["intent_id"])["enabled"] is False, "task_not_fenced")
            require(native.alive({"pid": pid, "created": heartbeat["native"]["helper_created"]}),
                    "helper_dead_before_exit")
            require(int(time.time()) < intent["admit_until"], "exit_deadline_passed_during_checks")
            return "GO"
        except (ValueError, KeyError, OSError):
            return "HOLD"


def claim_allowed(worker):
    if worker.node_id != "local-01" or not (CONTROL / "active.json").exists():
        return True
    with locked():
        bound = active()
        if bound is None:
            return True
        store, intent = bound
        state = store.state()
        # Before exact canary admission other normal tasks are not rejected/abandoned.
        return state is None or state["phase"] not in core().CLAIM_BLOCKING


def run(nonce):
    require(os.name == "nt", "native_Windows_required")
    fs = WindowsFiles()
    store = Store(nonce, fs)
    intent = store.intent()
    native = Native(store)
    require(sha(read(Path(__file__), 1048576)) == intent["binding"]["helper_sha256"], "helper_changed")
    started = time.monotonic()
    while time.monotonic() - started < 900:
        with locked():
            tx = core().Transaction(intent, store, native)
            now = int(time.time())
            try:
                tx.tick(now)
            except Exception as exc:
                failure = store.root / "first_failure.json"
                if not failure.exists():
                    code = str(exc) if type(exc) in (ValueError, core().Held) else "NATIVE_OR_STORAGE_ERROR"
                    if not re.fullmatch("[A-Za-z0-9_:.]{1,128}", code):
                        code = "UNCLASSIFIED_FIXED_OPERATION_ERROR"
                    try:
                        fs.immutable(failure, enc({"at": now, "phase": tx.state["phase"],
                            "code": code, "exception_class": type(exc).__name__, "raw_error_exported": False}))
                    except Exception:
                        pass
                if tx.state["phase"] in core().TERMINAL:
                    # An uncertain retirement cannot reopen a completed/aborted intent.
                    return 2
                if tx.state["phase"] == "PREPARED" and now < min(intent["created_at"] + 45, intent["admit_until"]):
                    # The fixed registration launcher may still be exiting. No control
                    # effect or READY exists yet, so wait instead of fabricating readiness.
                    pass
                else:
                    # Only recover owned controls; never relax ownership on an error.
                    try:
                        tx.begin_recovery(now, "controlled_error:" + type(exc).__name__)
                    except Exception:
                        pass
            if tx.state["phase"] in core().TERMINAL:
                return 0
            recovery = tx.state["recovery_started_at"]
            if recovery is not None and now - recovery >= intent["recovery_seconds"]:
                # Do not erase activation/intent. AtStartup/retry retains this same
                # recovery owner; no new admission, duplicate canary or blind Start.
                return 2
        time.sleep(1)
    return 2


if __name__ == "__main__":
    _standalone_dependencies()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intent", required=True)
    args = parser.parse_args()
    core().task_ids(args.intent)
    raise SystemExit(run(args.intent))
