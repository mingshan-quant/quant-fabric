"""Fixed inert Windows qualification, invoked only by an original Worker claim.

No dispatch, provider, arbitrary command, production marker or Host task control.
The CLI is an internal child entry; the Worker selector is the authority boundary.
"""
import argparse
import ast
import contextvars
from contextlib import contextmanager
import ctypes
from ctypes import wintypes as wt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import types

CONTRACT = "host177_native_qualification_v1"
CAPABILITY = "host177_native_qualification_v1"
PACKAGE = Path(__file__).resolve().parent
ROOT = Path(r"C:\quant-fabric-native-qualification")
MANIFEST = "host_native_qualification_manifest.json"
PS_NAME = "HostNativeQualification.ps1"
SUBJECT = "qf_host_nq_subject.py"
SUBJECT_SHA = "7809f1cd16d81bde38b87ded6e13d457d17930f0d55bd6a72abeb98c72d082fa"
R3_MANIFEST = "95e10970c84feb7acd8f9ded878e2ae980145f0391713cd3b936ba6d017865d7"
MEMBERS = ("qf_host_native_qualification.py", PS_NAME, SUBJECT,
           "qf_host_nq_core_subject.py", "HostHandoffSubject.ps1", "qf_host_nq_terminal.py",
           "qf_host_nq_custody.py", "HostCustodyProbe.ps1", "qf_host_nq_parent.py")
FLAGS = ("live_forbidden", "deploy_forbidden", "no_model_call", "external_network_forbidden")
DEADLINE = None
SYSTEM_POWERSHELL = Path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
SUPPORT = {"qf_system_executable_custody.py": "9118bdb7a24e7554455433cf16d506bd4dab4dc76fe00787bc9596c2f07f5d01",
           "qf_worker_lifecycle.py": "2175dad24c8d4f2995e9ce844618459f9d09e3baa861d186a56356b3fe34bdbe"}
_DIAGNOSTIC = contextvars.ContextVar("native_qualification_first_cause", default=None)
_RETAINED_CUSTODY = []


def stage(name, path=None):
    record = _DIAGNOSTIC.get()
    if record is None: return
    record["stage"] = name
    record.update(path_category=None, fixed_leaf=None)
    record.pop("file_metadata", None)
    if path is not None: observe_path(path)


def observe_path(path, info=None):
    record = _DIAGNOSTIC.get()
    if record is None: return
    fixed = {*MEMBERS, MANIFEST, "worker_release_manifest.json", "local_worker_client.py", *SUPPORT}
    if path == SYSTEM_POWERSHELL:
        category, leaf = "FIXED_SYSTEM_POWERSHELL", "powershell.exe"
    elif path.parent == PACKAGE and path.name in fixed:
        category, leaf = "FIXED_PACKAGE_MEMBER", path.name
    elif path == ROOT or ROOT in path.parents:
        category, leaf = "OWNED_QUALIFICATION_SCRATCH", None
    else:
        category, leaf = "UNRECOGNIZED_PATH_REFUSED_OR_UNQUALIFIED", None
    record.update(path_category=category, fixed_leaf=leaf)
    record.pop("file_metadata", None)
    if info is not None:
        record["file_metadata"] = {"bytes": info.st_size, "link_count": info.st_nlink,
            "device": info.st_dev, "file_id": info.st_ino}


def failed(exc, nonce, manifest, record):
    code = str(exc)
    known = {"hardlink_refused", "reparse_refused", "file_bound", "file_identity_changed",
        "qualification_manifest_changed", "qualification_member_changed", "qualification_closure",
        "support_source_changed", "support_dependency_contract", "system_directory_unknown",
        "fixed_system_powershell_required", "original_Worker_parent_required", "driver_interpreter_changed"}
    if code not in known and not re.fullmatch(r"(?:system_executable_|qualification_parent_|custody_probe_)[A-Za-z_]{1,64}", code):
        code = "NATIVE_OR_STORAGE_UNKNOWN"
    return {"status_ok": False, "phase": "FIRST_FAILURE_PRESERVED_NOT_NATIVE_PASS", "nonce": nonce,
        "qualification_manifest_sha256": manifest, "native_Windows_pass": False,
        "failure_code": code, "exception_class": type(exc).__name__,
        "first_failure": dict(record), "automatic_retry": False,
        "production_Host_or_Worker_stopped": False, "Provider": 0,
        "cleanup_required": "UNKNOWN_READ_ORIGINAL_STATE" if record.get("native_effect_possible") else False}


def need(ok, code):
    if not ok:
        raise ValueError(code)


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode()


def sha(raw): return hashlib.sha256(raw).hexdigest()


def decode(raw):
    def pairs(items):
        out = {}
        for k, v in items:
            need(k not in out, "duplicate_key")
            out[k] = v
        return out
    return json.loads(raw, object_pairs_hook=pairs)


def plain(path):
    import stat
    observe_path(path)
    for part in [*reversed(path.parents), path]:
        try: info = part.lstat()
        except FileNotFoundError: continue
        need(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
             "reparse_refused")
        if stat.S_ISREG(info.st_mode): observe_path(path, info)
        need(not stat.S_ISREG(info.st_mode) or info.st_nlink == 1, "hardlink_refused")


def read(path, limit=65536):
    plain(path)
    before = path.stat()
    need(path.is_file() and before.st_size <= limit, "file_bound")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    fields = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    need(fields(before) == fields(opened) == fields(after) == fields(path.stat()) and len(raw) == before.st_size,
         "file_identity_changed")
    return raw


def closure(expected):
    need(isinstance(expected, str) and re.fullmatch("[0-9a-f]{64}", expected), "manifest_identity")
    raw = read(PACKAGE / MANIFEST)
    need(sha(raw) == expected, "qualification_manifest_changed")
    value = decode(raw)
    need(value["contract"] == CONTRACT and value["R3_manifest_sha256"] == R3_MANIFEST
         and set(value["files"]) == set(MEMBERS), "qualification_closure")
    for name, pin in value["files"].items():
        body = read(PACKAGE / name, 1048576)
        need(len(body) == pin["bytes"] and sha(body) == pin["sha256"], "qualification_member_changed")
    need(value["files"][SUBJECT]["sha256"] == SUBJECT_SHA, "fixed_subject_required")
    need(value.get("support_files") == SUPPORT, "support_source_changed")
    for name, digest in SUPPORT.items():
        need(sha(read(PACKAGE / name, 1048576)) == digest, "support_source_changed")
    return value


def system_custody(deadline):
    # Reuse exact installed custody code and its one exception-class dependency.
    # No sys.path/sys.modules mutation or ambient application import in -I child.
    bodies = {name: read(PACKAGE / name, 1048576) for name in SUPPORT}
    need(all(sha(bodies[n]) == h for n, h in SUPPORT.items()), "support_source_changed")
    life = ast.parse(bodies["qf_worker_lifecycle.py"])
    errors = [n for n in life.body if isinstance(n, ast.ClassDef) and n.name == "CustodyError"]
    need(len(errors) == 1, "support_dependency_contract")
    namespace = {}
    exec(compile(ast.Module(body=errors, type_ignores=[]), str(PACKAGE / "qf_worker_lifecycle.py"), "exec"), namespace)
    tree = ast.parse(bodies["qf_system_executable_custody.py"])
    imports = [n for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == "qf_worker_lifecycle"]
    need(len(imports) == 1 and [(n.name, n.asname) for n in imports[0].names] == [("CustodyError", None)],
         "support_dependency_contract")
    tree.body.remove(imports[0])
    module = types.ModuleType("_nq_fixed_system_custody")
    module.__file__ = str(PACKAGE / "qf_system_executable_custody.py")
    module.CustodyError = namespace["CustodyError"]
    exec(compile(tree, module.__file__, "exec"), module.__dict__)
    observe_path(SYSTEM_POWERSHELL)
    return module.PowerShellCustody(SYSTEM_POWERSHELL, deadline)


@contextmanager
def held_system_custody(deadline):
    custody = system_custody(deadline)
    try:
        held = custody.__enter__()
        try:
            yield held
        except BaseException:
            if getattr(custody, "_nq_execution_pending", False):
                # Keep the original handles until this driver exits. Any child
                # created also owns duplicates, so driver exit cannot unlock it.
                _RETAINED_CUSTODY.append(custody)
            else:
                custody.__exit__(*sys.exc_info())
            raise
        else:
            if getattr(custody, "_nq_execution_pending", False):
                _RETAINED_CUSTODY.append(custody)
                raise ValueError("owned_process_exit_UNKNOWN")
            custody.__exit__(None, None, None)
    finally:
        record = _DIAGNOSTIC.get()
        value = getattr(custody, "evidence", {})
        if record is not None and isinstance(value, dict):
            summary = {}
            for key in ("bytes", "link_count", "content_read", "content_read_attempted", "handles_closed"):
                item = value.get(key)
                if type(item) in (int, bool) or item is None: summary[key] = item
            for key in ("sha256", "acl_sha256", "signature", "validation_basis", "revocation_freshness"):
                item = value.get(key)
                if type(item) is str and re.fullmatch(r"[A-Za-z0-9_]{1,120}", item): summary[key] = item
            identity = value.get("held_file_identity")
            if valid_native_identity(identity):
                summary["held_file_identity"] = [*identity[:5], list(identity[5]), identity[6]]
            summary["execution_exit_unproven"] = bool(getattr(custody, "_nq_execution_pending", False))
            summary["parent_custody_retained"] = any(item is custody for item in _RETAINED_CUSTODY)
            summary["child_inheritance_armed"] = bool(getattr(custody, "_nq_inheritance_armed", False))
            record["system_custody"] = summary


def valid_native_identity(value):
    # Native.identity: DWORD volume/indexHi/indexLo, uint64 size, DWORD links,
    # FILETIME (two DWORDs), DWORD attributes. No arbitrary recursive projection.
    if not isinstance(value, (tuple, list)) or len(value) != 7: return False
    unsigned = lambda x, bits: type(x) is int and 0 <= x < 2 ** bits
    if not all(unsigned(value[i], 32) for i in (0, 1, 2, 4, 6)) or not unsigned(value[3], 64): return False
    written = value[5]
    return isinstance(written, (tuple, list)) and len(written) == 2 and all(unsigned(x, 32) for x in written)


@contextmanager
def execution_inheritance(custody):
    # This fixed single-threaded driver duplicates only the verified custody
    # handles. Explicit handle_list excludes Worker credentials and other handles.
    need(os.name == "nt", "native_Windows_required")
    import _winapi
    records = custody.records
    need(1 <= len(records) <= 32 and all(type(item[0]) is int and item[0] > 0 for item in records),
         "execution_custody_handle_bound")
    source = [item[0] for item in records]
    need(len(source) == len(set(source)), "execution_custody_handle_bound")
    process = _winapi.GetCurrentProcess()
    copies = []
    try:
        for handle in source:
            copies.append(_winapi.DuplicateHandle(process, handle, process, 0, True, _winapi.DUPLICATE_SAME_ACCESS))
        startup = subprocess.STARTUPINFO()
        startup.lpAttributeList = {"handle_list": copies[:]}
        yield {"startupinfo": startup, "close_fds": True}
    finally:
        close_failed = False
        for handle in reversed(copies):
            try: _winapi.CloseHandle(handle)
            except OSError: close_failed = True
        need(not close_failed, "execution_custody_duplicate_close_UNKNOWN")


def subject(expected):
    closure(expected)
    spec = importlib.util.spec_from_file_location("_host_native_fixed_subject", PACKAGE / SUBJECT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    spec = importlib.util.spec_from_file_location("_host_native_fixed_core", PACKAGE / "qf_host_nq_core_subject.py")
    core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(core)
    mod._CORE = core
    return mod


def task_identity(nonce, operation, attempt=None):
    need(type(nonce) is str and re.fullmatch("[0-9a-f]{32}", nonce), "nonce_required")
    if operation == "execute":
        need(attempt is None, "execute_has_no_retry")
        return "qf-host-nq-" + nonce + "-execute"
    need(operation == "reconcile" and type(attempt) is int and 1 <= attempt <= 3, "cleanup_bound")
    return "qf-host-nq-" + nonce + "-reconcile-%02d" % attempt


def validate_claim(worker, task_id, params, now):
    keys = {"native_host_qualification", "operation", "nonce", "admit_until", "qualification_manifest_sha256", *FLAGS}
    if params.get("operation") == "reconcile": keys.add("cleanup_attempt")
    need(type(params) is dict and set(params) == keys and params["native_host_qualification"] == CONTRACT,
         "fixed_typed_contract")
    need(all(params[k] is True for k in FLAGS), "immutable_safety_flags")
    need(task_id == task_identity(params["nonce"], params["operation"], params.get("cleanup_attempt")), "exact_task_id")
    need(type(params["admit_until"]) is int, "integer_deadline")
    if params["operation"] == "execute":
        need(0 < params["admit_until"] - now <= 600, "admission_expired_or_extended")
    need(worker.node_id == "local-01" and worker._startup_owner == "task_scheduler_worker_host", "original_worker_owner")
    claim = worker._current_claim_context
    need(worker.config.get("current_task") == task_id and claim.get("task_id") == task_id
         and claim.get("worker_generation") == worker._runtime_instance_id
         and all(type(claim.get(k)) is str and 0 < len(claim[k]) <= 256
                 for k in ("claim_id", "lease_token", "worker_generation")), "actual_original_claim_required")
    io = getattr(worker, "_research_d_io", None)
    need(io is None or not io.active, "active_research_storage_refused")
    identity = dict(getattr(worker, "_package_identity_cache", {}) or {})
    need(identity.get("identity_proven") is True and identity.get("disk_source_hash") == worker._runtime_source_hash,
         "loaded_worker_identity_unproven")
    # No live config editing, grant creation, or lifecycle/canary invocation.
    return {"contract": CONTRACT, "task_id": task_id, "nonce": params["nonce"], "operation": params["operation"],
        "cleanup_attempt": params.get("cleanup_attempt"), "admit_until": params["admit_until"],
        "claim_id": claim["claim_id"], "generation": worker._runtime_instance_id,
        "source_hash": worker._runtime_source_hash, "package_hash": identity["package_hash"],
        "worker_pid": os.getpid(), "python": str(Path(sys.executable).resolve()),
        "qualification_manifest_sha256": params["qualification_manifest_sha256"]}


def system_ps():
    need(os.name == "nt", "native_Windows_required")
    buffer = ctypes.create_unicode_buffer(32768)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetSystemDirectoryW.argtypes = [wt.LPWSTR, wt.UINT]
    size = k.GetSystemDirectoryW(buffer, len(buffer))
    need(0 < size < len(buffer), "system_directory_unknown")
    result = Path(buffer.value) / "WindowsPowerShell/v1.0/powershell.exe"
    need(result == SYSTEM_POWERSHELL, "fixed_system_powershell_required")
    # This is only path discovery. Every process launch holds original native
    # ACL/signature/identity custody below; no generic hardlink exemption exists.
    return result


def parent_boundary(manifest):
    closure(manifest)
    spec = importlib.util.spec_from_file_location("_host_nq_fixed_parent", PACKAGE / "qf_host_nq_parent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def environment(root):
    # Do not inherit API credentials, user profiles, proxy configuration or PYTHONPATH.
    system = system_ps().parents[2]
    return {"SystemRoot": str(system.parent), "WINDIR": str(system.parent),
            "PATH": str(system), "HOME": str(root / "empty-home"), "USERPROFILE": str(root / "empty-home"),
            "APPDATA": str(root / "empty-home"), "LOCALAPPDATA": str(root / "empty-home"),
            "TEMP": str(root), "TMP": str(root), "COMSPEC": str(system / "cmd.exe")}


def _run_qualification(worker, task_id, params):
    need(os.name == "nt", "native_Windows_required")
    stage("VALIDATE_ORIGINAL_CLAIM")
    seed = validate_claim(worker, task_id, params, int(time.time()))
    stage("QUALIFICATION_CLOSURE")
    closure(seed["qualification_manifest_sha256"])
    stage("ACTUAL_RELEASE_BINDING")
    release = decode(read(PACKAGE / "worker_release_manifest.json", 524288))
    pins = {p["path"]: p for p in release["files"]}
    for name in (*MEMBERS, MANIFEST, "local_worker_client.py", *SUPPORT):
        raw = read(PACKAGE / name, 1048576)
        need(pins[name]["size_bytes"] == len(raw) and pins[name]["sha256"] == sha(raw), "actual_release_member_mismatch")
    need(sha(read(PACKAGE / "local_worker_client.py", 1048576)) == seed["source_hash"]
         and release["package_hash"] == seed["package_hash"], "actual_loaded_release_mismatch")
    boundary = parent_boundary(seed["qualification_manifest_sha256"])
    stage("PHYSICAL_INTERPRETER_ORIGIN")
    seed["runtime_origin"] = boundary.origin()
    seed["python"] = seed["runtime_origin"]["python"]
    need(seed["runtime_origin"]["parent"]["pid"] == seed["worker_pid"], "original_Worker_parent_required")
    mod = subject(seed["qualification_manifest_sha256"])
    fs = mod.WindowsFiles()
    command = [seed["python"], "-I", "-S", "-B", str(PACKAGE / "qf_host_native_qualification.py"),
               "--role", "driver", "--nonce", seed["nonce"], "--manifest", seed["qualification_manifest_sha256"]]
    stage("SYSTEM_POWERSHELL_PREFLIGHT", SYSTEM_POWERSHELL)
    with held_system_custody(time.monotonic() + 30) as held:
        held.check()
    stage("DRIVER_ENVIRONMENT", SYSTEM_POWERSHELL)
    env = environment(ROOT)
    stage("DRIVER_START_ATTEMPT")
    record = _DIAGNOSTIC.get()
    if record is not None: record["native_effect_possible"] = True
    # Existing regular/non-reparse/single-link custody, with no new hardlink exception.
    with fs.handle(Path(seed["python"])):
        seed["python_identity"] = fs.fingerprint(Path(seed["python"]), 134217728)
        need(boundary.origin() == seed["runtime_origin"], "driver_interpreter_changed")
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, cwd=str(PACKAGE), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if record is not None: record["driver_pid"] = process.pid
    stage("DRIVER_RESPONSE")
    try:
        out, err = process.communicate(encoded(seed), timeout=175)
    except subprocess.TimeoutExpired:
        # Only this fresh Popen handle is owned; no PID lookup or ancestor kill.
        stop_owned_child(process)
        return {"status_ok": False, "phase": "DRIVER_UNKNOWN_RECONCILE_ONLY", "nonce": seed["nonce"],
                "driver_pid": process.pid, "automatic_retry": False, "native_Windows_pass": False}
    need(len(out) <= 65536 and len(err) <= 65536, "driver_output_bound")
    value = decode(out)
    need(value["nonce"] == seed["nonce"] and value["qualification_manifest_sha256"] == seed["qualification_manifest_sha256"],
         "driver_receipt_binding")
    need(not value.get("status_ok") or process.returncode == 0, "driver_exit_conflict")
    return value


def run_qualification(worker, task_id, params):
    record = {"stage": "ENTRY", "path_category": None, "native_effect_possible": False}
    token = _DIAGNOSTIC.set(record)
    try:
        return _run_qualification(worker, task_id, params)
    except Exception as exc:
        nonce = params.get("nonce") if isinstance(params, dict) else None
        manifest = params.get("qualification_manifest_sha256") if isinstance(params, dict) else None
        if type(nonce) is not str or not re.fullmatch('[0-9a-f]{32}', nonce): nonce = None
        if type(manifest) is not str or not re.fullmatch('[0-9a-f]{64}', manifest): manifest = None
        # Existing Worker _finalize_light_evidence persists this bounded result
        # before its normal outbox flow, including pre-driver refusals.
        return failed(exc, nonce, manifest, record)
    finally:
        _DIAGNOSTIC.reset(token)


def no_network():
    def audit(event, args):
        if event.startswith("socket.") or event in {"os.system", "os.posix_spawn", "os.fork"}:
            raise RuntimeError("QUALIFICATION_NETWORK_OR_SHELL_FORBIDDEN")
        if event == "import" and str(args[0]).split(".")[0] in {"openai", "anthropic", "hermes", "requests", "httpx"}:
            raise RuntimeError("QUALIFICATION_PROVIDER_FORBIDDEN")
    sys.addaudithook(audit)


def terminal_boundary(mod, fs, root, nonce, manifest):
    spec = importlib.util.spec_from_file_location("_host_native_terminal_boundary", PACKAGE / "qf_host_nq_terminal.py")
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    return probe.run(mod, mod.core(), fs, root / "terminal-boundary",
        lambda: ps("retire", nonce, manifest, root)["value"],
        lambda: ps("inspect", nonce, manifest, root)["value"])


def custody_probe(manifest):
    closure(manifest)
    path = PACKAGE / "qf_host_nq_custody.py"
    spec = importlib.util.spec_from_file_location("_host_native_custody_lifetime", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def current_helper():
    return types.SimpleNamespace(**globals())


def put(fs, root, name, value):
    need(re.fullmatch(r"[A-Za-z0-9_.-]{1,64}\.json", name), "fixed_receipt_name")
    raw = encoded(value)
    need(len(raw) <= 65536, "receipt_bound")
    fs.immutable(root / name, raw)


def stop_owned_child(process):
    # Used only for the inert driver or fixed short PS child, never the Scheduler
    # child, Worker, Host or a process discovered by PID/command-line matching.
    try:
        process.kill()
    except OSError:
        pass
    # A failed kill can race a natural exit. Wait on the original Popen handle,
    # never a PID lookup; a failed/non-convergent wait is not termination proof.
    wait = getattr(process, "wait", None)
    if not callable(wait): return False
    try:
        wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return type(process.returncode) is int


def ps(operation, nonce, manifest, root, pid=0):
    need(operation in {"secure", "parse", "snapshot", "pre_register_fault", "register", "parent_start",
                       "inspect", "inspect_child", "retire"}, "fixed_native_operation")
    need(not _RETAINED_CUSTODY, "unresolved_owned_process_custody")
    stage("SYSTEM_CUSTODY_" + operation.upper(), SYSTEM_POWERSHELL)
    deadline = time.monotonic() + 18 if DEADLINE is None else min(time.monotonic() + 18, DEADLINE)
    with held_system_custody(deadline) as held:
        held.check()
        stage("PS_" + operation.upper(), SYSTEM_POWERSHELL)
        record = _DIAGNOSTIC.get()
        if record is not None and operation in {"secure", "pre_register_fault", "register", "parent_start", "retire"}:
            record["native_effect_possible"] = True
        result = _ps_held(operation, nonce, manifest, root, pid, held)
        held.check()
        return result


def _ps_held(operation, nonce, manifest, root, pid=0, custody=None):
    need(operation in {"secure", "parse", "snapshot", "pre_register_fault", "register", "parent_start",
                       "inspect", "inspect_child", "retire"}, "fixed_native_operation")
    stage("PS_" + operation.upper() + "_CLOSURE")
    closure(manifest)
    remaining = 18 if DEADLINE is None else min(18, DEADLINE - time.monotonic())
    need(remaining > 0, "driver_deadline_UNKNOWN")
    stage("PS_" + operation.upper() + "_ENVIRONMENT", SYSTEM_POWERSHELL)
    command = [str(system_ps()), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
               str(PACKAGE / PS_NAME), "-Operation", operation, "-Nonce", nonce,
               "-ManifestSHA", manifest, "-ProcessId", str(pid)]
    env = environment(root)
    need(custody is not None, "execution_custody_required")
    stage("PS_" + operation.upper() + "_HANDLE_INHERIT", SYSTEM_POWERSHELL)
    p = None
    try:
        with execution_inheritance(custody) as startup:
            stage("PS_" + operation.upper(), SYSTEM_POWERSHELL)
            record = _DIAGNOSTIC.get()
            if record is not None: record["native_effect_possible"] = True
            custody._nq_execution_pending = True
            custody._nq_inheritance_armed = True
            # If CreateProcess succeeds but Popen's constructor later fails,
            # an existing child owns the locks. That is not proven NO_SEND.
            p = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env=env, cwd=str(PACKAGE), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **startup)
        stage("PS_" + operation.upper() + "_RESPONSE", SYSTEM_POWERSHELL)
        out, err = p.communicate(timeout=remaining)
        need(type(p.returncode) is int, "owned_process_exit_UNKNOWN")
    except BaseException:
        if p is not None:
            # Preserve the original failure stage; stopping is a secondary act.
            confirmed = stop_owned_child(p)
            custody._nq_execution_pending = not confirmed
            record = _DIAGNOSTIC.get()
            if record is not None:
                record.update(owned_child_exit_proven=confirmed, owned_child_stop_attempted=True)
        raise
    custody._nq_execution_pending = False
    record = _DIAGNOSTIC.get()
    if record is not None: record["owned_child_exit_proven"] = True
    need(len(out) <= 65536 and len(err) <= 65536, "native_output_bound")
    value = decode(out.decode("utf-8-sig").encode()) if out.strip() else None
    if p.returncode != 0:
        need(operation in {"pre_register_fault", "parent_start"} and p.returncode == 23,
             "native_operation_UNKNOWN_" + operation)
    return {"exit": p.returncode, "value": value, "stdout_sha256": sha(out), "stderr_sha256": sha(err),
            "intentional_response_loss": operation in {"pre_register_fault", "parent_start"} and p.returncode == 23}


def abi(fs, root):
    raw = b"synthetic-native-qualification\n"
    one, two, target = (root / name for name in ("abi-source", "abi-other", "abi-target"))
    fs.immutable(one, raw); fs.immutable(one, raw); fs.immutable(two, raw)
    original, foreign = fs.fingerprint(one), fs.fingerprint(two)
    need(original["object"]["file_id"] != foreign["object"]["file_id"], "ABI_fixture_not_distinct")
    refused = False
    try: fs.delete(two, original)
    except ValueError as exc: refused = str(exc) == "owned_object_changed"
    need(refused and two.exists() and one.exists(), "ABI_foreign_delete_not_refused")
    fs.publish(one, target, original)
    need(not one.exists(), "ABI_rename_source_remains")
    renamed = fs.fingerprint(target)
    sharing_refused = False
    with fs.handle(target):
        try: fs.delete(target, original)
        except ValueError as exc: sharing_refused = str(exc) == "native_file_open"
    need(sharing_refused and target.exists(), "ABI_sharing_violation_not_refused")
    fs.delete(target, original); fs.delete(two, foreign)
    need(not target.exists() and not two.exists(), "ABI_owned_cleanup")
    return {"native": True, "foreign_same_body_delete_refused": refused, "source": original,
            "foreign": foreign, "renamed": renamed, "owned_delete_verified": True,
            "real_sharing_violation_refused": sharing_refused}


def process_alive(pid, created):
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]; k.OpenProcess.restype = wt.HANDLE
    k.CloseHandle.argtypes = [wt.HANDLE]
    k.GetProcessTimes.argtypes = [wt.HANDLE, ctypes.POINTER(wt.FILETIME), ctypes.POINTER(wt.FILETIME),
                                 ctypes.POINTER(wt.FILETIME), ctypes.POINTER(wt.FILETIME)]
    h = k.OpenProcess(0x1000 | 0x100000, False, pid)
    if not h:
        need(ctypes.get_last_error() == 87, "process_state_unknown")
        return False
    try:
        start, end, kernel, user = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        need(k.GetProcessTimes(h, ctypes.byref(start), ctypes.byref(end), ctypes.byref(kernel), ctypes.byref(user)),
             "process_time_unknown")
        return str((start.dwHighDateTime << 32) | start.dwLowDateTime) == str(created) and not (end.dwHighDateTime or end.dwLowDateTime)
    finally: k.CloseHandle(h)


def self_identity():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = wt.HANDLE
    handle = k.GetCurrentProcess()
    k.GetProcessTimes.argtypes = [wt.HANDLE, ctypes.POINTER(wt.FILETIME), ctypes.POINTER(wt.FILETIME),
                                 ctypes.POINTER(wt.FILETIME), ctypes.POINTER(wt.FILETIME)]
    start, end, kernel, user = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
    need(k.GetProcessTimes(handle, ctypes.byref(start), ctypes.byref(end), ctypes.byref(kernel), ctypes.byref(user)), "self_time")
    k.IsProcessInJob.argtypes = [wt.HANDLE, wt.HANDLE, ctypes.POINTER(wt.BOOL)]
    in_job = wt.BOOL()
    need(k.IsProcessInJob(handle, None, ctypes.byref(in_job)), "self_job_unknown")
    return {"pid": os.getpid(), "created": str((start.dwHighDateTime << 32) | start.dwLowDateTime), "in_job": bool(in_job.value)}


def child(nonce, manifest):
    start = time.monotonic()
    mod = subject(manifest); fs = mod.WindowsFiles(); root = ROOT / nonce
    plan = decode(read(root / "plan.json"))
    need(plan["nonce"] == nonce and plan["qualification_manifest_sha256"] == manifest, "child_plan_identity")
    need(int(time.time()) < plan["expires_at"] and not (root / "terminal.json").exists(), "child_expired_or_terminal")
    own = self_identity()
    need(own["in_job"] is False, "independent_child_job_unqualified")
    put(fs, root, "child-started.json", dict(own, at=int(time.time())))
    launcher = decode(read(root / "launcher.json"))
    while process_alive(launcher["pid"], launcher["created"]):
        need(time.monotonic() - start < 25 and int(time.time()) < plan["expires_at"], "parent_exit_unproven")
        time.sleep(0.25)
    for index in range(4):
        need(time.monotonic() - start < 60 and int(time.time()) < plan["expires_at"]
             and not (root / "terminal.json").exists(), "child_deadline_or_cancellation")
        put(fs, root, "beat-%02d.json" % index, dict(own, index=index, at=int(time.time()), parent_exited=True))
        if index < 3: time.sleep(5)
    put(fs, root, "child-complete.json", dict(own, at=int(time.time()), parent_exited=True, samples=4))
    return 0


def cleanup(fs, root, nonce, manifest):
    custody_probe(manifest).assert_quiescent(current_helper(), nonce, manifest)
    # The native retirement operation checks instances and publishes cancellation
    # under the same mutex as Register/Start. It never stops a running instance.
    retired = ps("retire", nonce, manifest, root)
    need(retired["value"] == {"retired": True}, "retirement_UNKNOWN")
    active_path = ROOT / "active.json"
    if active_path.exists():
        active = decode(read(active_path))
        if active.get("nonce") == nonce:
            need(active == {"nonce": nonce, "manifest": manifest}, "active_owner_changed")
            fs.delete(active_path, fs.fingerprint(active_path))
    return {"retirement": retired, "active_retired": True, "unrelated_active_preserved": True}


def _driver_impl(seed, nonce, manifest):
    global DEADLINE
    DEADLINE = time.monotonic() + 150
    mod = subject(manifest); fs = mod.WindowsFiles(); root = ROOT / nonce
    need(seed["nonce"] == nonce and seed["qualification_manifest_sha256"] == manifest and seed["contract"] == CONTRACT,
         "driver_seed_binding")
    need(seed["task_id"] == task_identity(nonce, seed["operation"], seed.get("cleanup_attempt")), "driver_task_binding")
    # Bind the actual immediate OS parent, birth, image and fixed child argv.
    boundary = parent_boundary(manifest)
    proof = boundary.verify(current_helper(), seed["runtime_origin"], seed["worker_pid"], "driver", nonce, manifest)
    stage("PHYSICAL_INTERPRETER_BYTES")
    need(fs.fingerprint(Path(seed["python"]), 134217728) == seed["python_identity"], "driver_interpreter_changed")
    ps("secure", nonce, manifest, ROOT)
    start = time.monotonic()
    if seed["operation"] == "reconcile":
        plan = decode(read(root / "plan.json"))
        need(plan["source_hash"] == seed["source_hash"] and plan["package_hash"] == seed["package_hash"]
             and plan["qualification_manifest_sha256"] == manifest and plan["admit_until"] == seed["admit_until"],
             "cleanup_original_identity")
        put(fs, root, "cleanup-claim-%02d.json" % seed["cleanup_attempt"], seed)
        result = cleanup(fs, root, nonce, manifest)
        return {"status_ok": True, "phase": "RECONCILED_ONLY_NOT_NATIVE_PASS", "nonce": nonce,
                "qualification_manifest_sha256": manifest, "native_Windows_pass": False, "cleanup": result}
    need(0 < seed["admit_until"] - int(time.time()) <= 600, "driver_admission_expired")
    need(not (ROOT / "active.json").exists(), "unfinished_qualification_requires_reconciliation")
    root.mkdir(exist_ok=False)
    plan = dict(seed, created_at=int(time.time()), expires_at=min(seed["admit_until"], int(time.time()) + 150),
                python_identity=fs.fingerprint(Path(seed["python"]), 134217728))
    put(fs, root, "plan.json", plan)
    fs.immutable(ROOT / "active.json", encoded({"nonce": nonce, "manifest": manifest}))
    evidence = {"status_ok": False, "phase": "QUALIFYING", "nonce": nonce,
                "qualification_manifest_sha256": manifest, "native_Windows_pass": False,
                "production_Host_or_Worker_stopped": False, "Provider": 0, "extra_network_calls": 0,
                "original_parent_proof": proof}
    try:
        parse = ps("parse", nonce, manifest, root)
        need(parse["value"]["parse_ok"] is True, "native_parser_failed")
        put(fs, root, "syntax.json", parse); evidence["A"] = parse
        for name in (SUBJECT, "qf_host_nq_core_subject.py", "qf_host_native_qualification.py", "qf_host_nq_terminal.py",
                     "qf_host_nq_custody.py", "qf_host_nq_parent.py"):
            compile(read(PACKAGE / name, 1048576), name, "exec")
        native_abi = abi(fs, root)
        put(fs, root, "abi.json", native_abi); evidence["B"] = native_abi
        stage("CUSTODY_LIFETIME_PROBE", root)
        evidence["E"] = custody_probe(manifest).run(current_helper(), fs, root, nonce, manifest, seed)
        before = ps("snapshot", nonce, manifest, root, seed["worker_pid"])
        need(before["value"]["worker"]["pid"] == seed["worker_pid"], "original_process_snapshot")
        parser = mod.Native.__new__(mod.Native); parser.fs = fs
        worker_args = parser.argv(before["value"]["worker"])
        need(len(worker_args) == 4 and Path(worker_args[1]) == PACKAGE / "local_worker_client.py"
             and worker_args[2] == "-c" and Path(worker_args[0]).is_absolute(), "original_worker_argv")
        runtime_pin = {"image": before["value"]["worker"]["image"],
            "image_identity": fs.fingerprint(Path(before["value"]["worker"]["image"]), 134217728)}
        before["value"]["worker"].pop("command_line")
        put(fs, root, "runtime-pin.json", runtime_pin)
        put(fs, root, "parent-chain.json", before["value"])
        fault = ps("pre_register_fault", nonce, manifest, root)
        absence = ps("inspect", nonce, manifest, root)
        need(fault["exit"] == 23 and absence["value"]["status"] == "ABSENT", "before_register_fault_not_absent")
        put(fs, root, "registration-intent.json", {"nonce": nonce, "at": int(time.time()), "max_attempts": 1})
        register = ps("register", nonce, manifest, root)
        stopped = ps("inspect", nonce, manifest, root)
        need(register["value"]["registered"] is True and stopped["value"]["status"] == "PRESENT_STOPPED",
             "registration_not_confirmed_stopped")
        # Native parent deliberately drops the response AFTER the one Start API call.
        launch = ps("parent_start", nonce, manifest, root)
        put(fs, root, "start-response-loss.json", launch)
        child_proof = None
        while time.monotonic() - start < 130:
            need(int(time.time()) < plan["expires_at"], "qualification_deadline")
            if child_proof is None and (root / "beat-00.json").exists():
                child_proof = ps("inspect_child", nonce, manifest, root)
                proc = child_proof["value"]["child"]
                args = parser.argv(proc)
                need(len(args) == 11 and Path(args[0]) == Path(seed["python"])
                     and args[1:] == ["-I", "-S", "-B", str(PACKAGE / "qf_host_native_qualification.py"),
                                      "--role", "inert", "--nonce", nonce, "--manifest", manifest]
                     and proc["image"] == runtime_pin["image"]
                     and fs.fingerprint(Path(proc["image"]), 134217728) == runtime_pin["image_identity"],
                     "actual_child_interpreter_or_argv_changed")
                proc.pop("command_line")
                put(fs, root, "child-proof.json", child_proof)
            if (root / "child-complete.json").exists():
                done = decode(read(root / "child-complete.json"))
                if not process_alive(done["pid"], done["created"]): break
            time.sleep(0.5)
        else: raise ValueError("qualification_wait_UNKNOWN")
        need(child_proof is not None and child_proof["value"]["proof_ok"] is True, "child_survival_proof_missing")
        beats = [decode(read(root / ("beat-%02d.json" % i))) for i in range(4)]
        need(beats[-1]["at"] - beats[0]["at"] >= 10 and all(b["parent_exited"] is True
             and (b["pid"], b["created"]) == (done["pid"], done["created"]) for b in beats), "post_parent_survival_unproven")
        evidence["C"] = {"proof": child_proof, "beats": beats, "natural_child_exit": True,
                         "representative_parent_exit_only": True, "production_parent_exit_tested": False}
        evidence["D"] = {"pre_register_fault": fault, "authoritative_absence": absence,
                         "registered_once": register, "stopped_before_start": stopped, "start_response_lost": launch}
        evidence["D"]["terminal_cleanup"] = terminal_boundary(mod, fs, root, nonce, manifest)
        evidence["cleanup"] = cleanup(fs, root, nonce, manifest)
        evidence.update(status_ok=True, phase="NATIVE_QUALIFICATION_COMPLETED_NOT_HANDOFF", native_Windows_pass=True)
    except Exception as exc:
        code = str(exc)
        if not re.fullmatch(r"[A-Za-z0-9_:.-]{1,120}", code): code = "NATIVE_OR_STORAGE_UNKNOWN"
        evidence.update(phase="HELD_RECONCILE_ONLY", failure_code=code, exception_class=type(exc).__name__, automatic_retry=False)
        evidence["first_failure"] = dict(_DIAGNOSTIC.get() or {})
        # Never infer no effect from the error or start another task to diagnose it.
        put(fs, root, "first-failure.json", {"code": code, "type": type(exc).__name__})
    put(fs, root, "RESULT.json", evidence)
    return evidence


def driver(seed, nonce, manifest):
    record = {"stage": "DRIVER_ENTRY", "path_category": None, "native_effect_possible": False}
    token = _DIAGNOSTIC.set(record)
    try:
        return _driver_impl(seed, nonce, manifest)
    except Exception as exc:
        return failed(exc, nonce, manifest, record)
    finally:
        _DIAGNOSTIC.reset(token)


def custody_driver(seed, nonce, manifest):
    record = {"stage": "CUSTODY_DRIVER_ENTRY", "path_category": None, "native_effect_possible": True}
    token = _DIAGNOSTIC.set(record)
    try:
        return custody_probe(manifest).driver(current_helper(), nonce, manifest, seed)
    except Exception as exc:
        return failed(exc, nonce, manifest, record)
    finally:
        _DIAGNOSTIC.reset(token)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=("driver", "inert", "custody-driver"), required=True)
    parser.add_argument("--nonce", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()
    task_identity(args.nonce, "execute")
    need(os.name == "nt", "native_Windows_required")
    # A Scheduler child starts independently; discard its inherited environment too.
    clean = environment(ROOT / args.nonce)
    os.environ.clear()
    os.environ.update(clean)
    no_network()
    if args.role == "inert": return child(args.nonce, args.manifest)
    raw = sys.stdin.buffer.read(16385)
    need(len(raw) <= 16384, "seed_bound")
    if args.role == "custody-driver":
        result = custody_driver(decode(raw), args.nonce, args.manifest)
        print(encoded(result).decode(), end="")
        return 2 if result.get("status_ok") is False else 0
    result = driver(decode(raw), args.nonce, args.manifest)
    print(encoded(result).decode(), end="")
    return 0 if result["status_ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
