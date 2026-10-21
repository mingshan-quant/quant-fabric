"""Own a finite child process tree; no networking or filesystem policy."""
import os
import signal
import subprocess
import ctypes
import math
import time
import os as _file_os
import hashlib
import stat
import threading
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path


def _unknown_job_usage(registry_id, query_error=None):
    return {"schema": "owned_windows_job_usage_v2", "status": "UNKNOWN",
        "scope": "OWNED_JOB_ONLY", "job_registry_id": registry_id,
        "observed_utc": datetime.now(timezone.utc).isoformat(),
        "query_method": "QueryInformationJobObject:ExtendedLimitInformation+BasicAccountingInformation",
        "memory_accounting": "windows_job_committed_bytes",
        "peak_process_commit_bytes": None, "peak_job_commit_bytes": None,
        "total_user_cpu_100ns": None, "total_kernel_cpu_100ns": None,
        "total_cpu_100ns": None, "total_processes": None,
        "active_processes": None, "terminated_processes": None,
        "wall_time_substituted": False, "query_error": query_error}


class _JobAccountingInfo(ctypes.Structure):
    # Fixed Win32 widths also let non-Windows tests check the actual ABI layout.
    _fields_ = [(name, ctypes.c_int64) for name in
                ("TotalUserTime", "TotalKernelTime", "ThisPeriodTotalUserTime",
                 "ThisPeriodTotalKernelTime")] + [(name, ctypes.c_uint32) for name in
                ("TotalPageFaultCount", "TotalProcesses", "ActiveProcesses",
                 "TotalTerminatedProcesses")]


class _JobBasicLimitInfo(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
        ("flags", ctypes.c_uint32), ("minimum", ctypes.c_size_t), ("maximum", ctypes.c_size_t),
        ("active_limit", ctypes.c_uint32), ("affinity", ctypes.c_size_t),
        ("priority", ctypes.c_uint32), ("scheduling", ctypes.c_uint32)]


class _JobIOInfo(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in
        ("read_count", "write_count", "other_count", "read_bytes", "write_bytes", "other_bytes")]


class _JobExtendedLimitInfo(ctypes.Structure):
    _fields_ = [("basic", _JobBasicLimitInfo), ("io", _JobIOInfo),
        ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
        ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]


LIVE_JOB_SNAPSHOT = "process_scope_live_job_snapshot_v1"
_REGISTRY_LOCK = threading.RLock()
_LIVE_JOBS = {}
_RETIRED_JOBS = deque(maxlen=64)
_REGISTRY_SERIAL = 0
_REGISTRY_OVERFLOW = False
MAX_REGISTERED_JOBS = 64
MAX_NATIVE_JOB_PIDS = 64


class _FileTime(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]


class _JobProcessIdList(ctypes.Structure):
    _fields_ = [("assigned", ctypes.c_uint32), ("listed", ctypes.c_uint32),
               ("pids", ctypes.c_size_t * MAX_NATIVE_JOB_PIDS)]


def _source_sha256():
    path = Path(__file__)
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
        or getattr(before, "st_file_attributes", 0) & 0x400 or not 0 < before.st_size <= 128 * 1024):
        raise ValueError("live_job_source_shape")
    key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    with path.open("rb") as stream:
        if key(_file_os.fstat(stream.fileno())) != key(before):
            raise ValueError("live_job_source_open_changed")
        raw = stream.read(128 * 1024 + 1)
        if key(_file_os.fstat(stream.fileno())) != key(before):
            raise ValueError("live_job_source_read_changed")
    if len(raw) != before.st_size or key(path.lstat()) != key(before):
        raise ValueError("live_job_source_read_changed")
    return hashlib.sha256(raw).hexdigest()


_IMPORTED_SOURCE_SHA256 = _source_sha256()


def _identity_api(kernel):
    from ctypes import wintypes
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetCurrentProcessId.argtypes = []
    kernel.GetCurrentProcessId.restype = ctypes.c_uint32
    kernel.GetProcessId.argtypes = [wintypes.HANDLE]
    kernel.GetProcessId.restype = ctypes.c_uint32
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(_FileTime)] * 4
    kernel.GetProcessTimes.restype = ctypes.c_int32
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, ctypes.c_uint32,
                                                wintypes.LPWSTR, ctypes.POINTER(ctypes.c_uint32)]
    kernel.QueryFullProcessImageNameW.restype = ctypes.c_int32
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint32]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(ctypes.c_int32)]
    kernel.IsProcessInJob.restype = ctypes.c_int32
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = ctypes.c_int32


def _process_identity(kernel, handle):
    pid = int(kernel.GetProcessId(handle))
    times = [_FileTime() for _ in range(4)]
    if pid <= 0 or not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
        raise OSError("live_job_process_birth_unknown")
    birth = (int(times[0].high) << 32) | int(times[0].low)
    image = ctypes.create_unicode_buffer(32768)
    size = ctypes.c_uint32(len(image))
    if (birth <= 0 or not kernel.QueryFullProcessImageNameW(handle, 0, image, ctypes.byref(size))
        or not 0 < size.value < len(image)):
        raise OSError("live_job_process_image_unknown")
    return {"pid": pid, "birth_100ns": birth, "image_path": image.value,
            "identity_method": "GetProcessId+GetProcessTimes+QueryFullProcessImageNameW"}


def _current_process_identity(kernel):
    value = _process_identity(kernel, kernel.GetCurrentProcess())
    if value["pid"] != int(kernel.GetCurrentProcessId()):
        raise ValueError("live_job_owner_pid_changed")
    return value


def current_process_identity():
    """Read actual current Windows PID/birth/image; never infer from a census."""
    if os.name != "nt":
        raise ValueError("live_job_windows_native_required")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _identity_api(kernel)
    return _current_process_identity(kernel)


def _register_job(scope):
    global _REGISTRY_SERIAL, _REGISTRY_OVERFLOW
    with _REGISTRY_LOCK:
        if len(_LIVE_JOBS) >= MAX_REGISTERED_JOBS:
            _REGISTRY_OVERFLOW = True
            return None
        _REGISTRY_SERIAL += 1
        job_id = "owned-job-" + str(_REGISTRY_SERIAL)
        scope._registry_record = {"job_id": job_id, "lifecycle": "CREATED_UNQUALIFIED",
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "source_sha256": _IMPORTED_SOURCE_SHA256, "owner": None, "root": None,
            "typed_engine2": scope.engine2_limits is not None,
            "binding": None, "root_classification": "UNKNOWN",
            "limit_readback": None, "tree_exit_confirmed": False,
            "handle_closed": False, "registry_error": None}
        if scope.engine2_limits is not None:
            budget = scope.engine2_limits
            scope._registry_record["binding"] = deepcopy(budget)
        _LIVE_JOBS[job_id] = scope
        return job_id


def _registry_update(scope, **fields):
    if scope._registry_id is not None:
        with _REGISTRY_LOCK:
            if scope._registry_id in _LIVE_JOBS:
                scope._registry_record.update(fields)


def _registry_finish(scope, receipt):
    if scope._registry_id is None:
        return
    with _REGISTRY_LOCK:
        confirmed = receipt.get("tree_exit_confirmed") is True and receipt.get("close_succeeded") is True
        scope._registry_record.update(tree_exit_confirmed=receipt.get("tree_exit_confirmed") is True,
            handle_closed=receipt.get("close_succeeded") is True,
            lifecycle="RETIRED_CONFIRMED" if confirmed else "CLOSED_UNKNOWN")
        if confirmed:
            _RETIRED_JOBS.append(deepcopy(scope._registry_record))
            del _LIVE_JOBS[scope._registry_id]


def read_live_job_snapshot(*, worker_generation, worker_source_sha256):
    """Read only actual registered Job handles. This is not a global census.

    D joins this source-qualified owner inventory to a separate native PID,
    image and birth census. Empty owned inventory never proves foreign absence.
    UNKNOWN closed/unbound Jobs remain occupied until actual confirmed exit.
    """
    started = datetime.now(timezone.utc)
    monotonic_started = time.monotonic()
    result = {"schema_version": LIVE_JOB_SNAPSHOT, "status": "UNKNOWN",
        "registry_scope": "current_worker_owned_registered_jobs",
        "coverage": "current_process_owned_jobs_only",
        "previous_generation_coverage": "UNKNOWN", "foreign_process_coverage": "UNKNOWN",
        "global_compute_inventory_complete": False, "global_compute_slot_upper_bound": None,
        "active_compute_slot_upper_bound": None, "active_helper_processes": None,
        "worker_generation": worker_generation, "worker_source_sha256": worker_source_sha256,
        "source_sha256": _IMPORTED_SOURCE_SHA256, "current_worker": None,
        "started_utc": started.isoformat(), "observed_utc": None,
        "jobs": [], "retired_jobs": [], "blockers": []}
    if not _REGISTRY_LOCK.acquire(blocking=False):
        result["blockers"] = ["LIVE_JOB_REGISTRY_BUSY"]
        result["observed_utc"] = datetime.now(timezone.utc).isoformat()
        return result
    try:
        if (os.name != "nt" or type(worker_generation) is not str or not worker_generation
            or type(worker_source_sha256) is not str or len(worker_source_sha256) != 64
            or any(c not in "0123456789abcdef" for c in worker_source_sha256)):
            raise ValueError("live_job_owner_arguments_or_platform")
        if _source_sha256() != _IMPORTED_SOURCE_SHA256:
            raise ValueError("live_job_source_changed")
        result["current_worker"] = current_process_identity()
        owner = result["current_worker"]
        if _REGISTRY_OVERFLOW:
            result["blockers"].append("LIVE_JOB_REGISTRY_OVERFLOW_UNKNOWN")
        roots, live_roots, helpers, prepared = set(), set(), 0, 0
        owned_v4_slots, owned_v4_jobs = 0, 0
        for scope in _LIVE_JOBS.values():
            row = deepcopy(scope._registry_record)
            row.update(status="UNKNOWN", active_processes=None, active_pids=None, member_identities=None)
            result["jobs"].append(row)
            try:
                if row["owner"] != owner or row["source_sha256"] != _IMPORTED_SOURCE_SHA256:
                    raise ValueError("live_job_owner_or_source_changed")
                if row["lifecycle"] not in {"CREATED_NO_ROOT", "BOUND_SUSPENDED", "RUNNING"} or not scope.job:
                    raise ValueError("live_job_unbound_or_unconfirmed_exit")
                limits, members = scope._read_registered_job()
                row.update(limit_readback=limits, active_processes=len(members),
                           active_pids=[m["pid"] for m in members], member_identities=members)
                binding = row["binding"] or {}
                from qf_deterministic_preengine import engine2_budget
                if (not row["typed_engine2"] or engine2_budget(scope.engine2_guard) != binding
                    or binding != scope.engine2_limits):
                    raise ValueError("live_job_budget_provenance_changed")
                if (not row["typed_engine2"] or binding.get("worker_generation") != worker_generation
                    or binding.get("runtime_source_hash") != worker_source_sha256):
                    raise ValueError("live_job_untyped_or_foreign_binding")
                owned_v4 = _owned_v4_budget(binding)
                if owned_v4:
                    owned_v4_slots += binding['job_compute_slots']
                    owned_v4_jobs += 1
                if row["root"] is None:
                    if members or row["lifecycle"] != "CREATED_NO_ROOT":
                        raise ValueError("live_job_root_missing")
                    # An actual prepared typed Job reserves its single compute
                    # slot even before the root PID exists; empty is not idle.
                    prepared += binding["job_compute_slots"]
                    row["compute_slot_occupied_upper_bound"] = binding["job_compute_slots"]
                else:
                    root = _process_identity(scope.kernel, int(scope.proc._handle))
                    if root != row["root"] or root["pid"] != scope.proc.pid:
                        raise ValueError("live_job_root_birth_or_image_changed")
                    if any(member != root for member in members if member["pid"] == root["pid"]):
                        raise ValueError("live_job_root_member_identity_changed")
                    if scope.proc.poll() is None and root["pid"] not in row["active_pids"]:
                        raise ValueError("live_job_live_root_not_member")
                    if members:
                        identity = (root["pid"], root["birth_100ns"])
                        if identity in roots:
                            raise ValueError("live_job_root_identity_duplicate")
                        roots.add(identity)
                        if root["pid"] in row["active_pids"]:
                            live_roots.add(identity)
                        if not owned_v4:
                            helpers += len(members) - int(root["pid"] in row["active_pids"])
                    # Root exit alone leaves the budget's slot occupied until
                    # finish validates actual owned tree exit and closes Job.
                    else:
                        roots.add((root["pid"], root["birth_100ns"]))
                    row["compute_slot_occupied_upper_bound"] = binding["job_compute_slots"]
                row["status"] = "MATCH"
            except (ValueError, OSError, AttributeError, KeyError, TypeError):
                row["blockers"] = ["LIVE_JOB_NATIVE_BINDING_OR_LIFECYCLE_UNKNOWN"]
                result["blockers"].append("LIVE_JOB_NATIVE_BINDING_OR_LIFECYCLE_UNKNOWN")
        result["retired_jobs"] = deepcopy(list(_RETIRED_JOBS))
        result["bound_compute_job_root_count"] = len(roots)
        result["active_compute_root_count"] = len(live_roots)
        result["prepared_compute_slot_reservations"] = prepared
        source_slot_limit = 2 if owned_v4_jobs else 1
        if owned_v4_jobs and (owned_v4_jobs != 1 or len(_LIVE_JOBS) != 1 or owned_v4_slots > 2):
            result["blockers"].append("LIVE_JOB_V4_EXCLUSIVE_TYPED_SCOPE_REQUIRED")
        if len(roots) + prepared > source_slot_limit:
            result["blockers"].append("LIVE_JOB_SINGLE_COMPUTE_SLOT_EXCEEDED")
        if not result["blockers"]:
            result.update(status="MATCH", active_compute_slot_upper_bound=(owned_v4_slots
                          if owned_v4_jobs else len(roots) + prepared),
                          active_helper_processes=helpers)
        # Native owner I/O precedes the terminal source stat/read/hash. Only
        # in-memory comparisons and clock reads follow that source boundary.
        terminal_owner = current_process_identity()
        if _source_sha256() != _IMPORTED_SOURCE_SHA256 or terminal_owner != owner:
            result.update(status="UNKNOWN", active_compute_slot_upper_bound=None,
                          active_helper_processes=None)
            result["blockers"].append("LIVE_JOB_FINAL_OWNER_OR_SOURCE_CHANGED")
        # A read may report two observed roots; it never grants two compute slots.
        result["single_compute_slot_limit"] = source_slot_limit
        finished = datetime.now(timezone.utc)
        if finished < started or not 0 <= time.monotonic() - monotonic_started <= 2:
            result.update(status="UNKNOWN", active_compute_slot_upper_bound=None,
                          active_helper_processes=None)
            result["blockers"].append("LIVE_JOB_SNAPSHOT_AGE_UNKNOWN")
    except (ValueError, OSError, AttributeError, KeyError, TypeError):
        result.update(status="UNKNOWN", active_compute_slot_upper_bound=None,
                      active_helper_processes=None)
        result["blockers"].append("LIVE_JOB_OWNER_SOURCE_OR_NATIVE_QUERY_UNKNOWN")
    finally:
        result["blockers"] = sorted(set(result["blockers"]))
        result["observed_utc"] = datetime.now(timezone.utc).isoformat()
        _REGISTRY_LOCK.release()
    return result


def _owned_v4_budget(budget):
    if type(budget) is not dict or budget.get('schema_version') != 'deterministic_engine_limits_v4_owned_leaf':
        return False
    resource=budget.get('resource_policy')
    if (type(resource) is not dict or resource.get('schema') not in
            ('owned_interpreter_probe_resources_v2','owned_worker_job_fixed_leaf_namespace_resources_v3') or
            type(budget.get('job_active_process_limit')) is not int or
            budget['job_active_process_limit'] not in (1,2) or
            type(budget.get('ram_peak_bytes')) is not int or not 0 < budget['ram_peak_bytes'] <= 2*1024**3 or
            any(type(budget.get(k)) is not int for k in ('compute_slot_limit','job_compute_slots','helper_process_limit')) or
            budget['compute_slot_limit'] != 2 or budget['job_compute_slots'] != budget['job_active_process_limit'] or
            budget['helper_process_limit'] != 0 or
            type(resource.get('job_active_process_limit')) is not int or
            resource['job_active_process_limit'] != budget['job_active_process_limit'] or
            type(resource.get('ram_peak_bytes')) is not int or resource['ram_peak_bytes'] != budget['ram_peak_bytes']):
        raise ValueError('owned_v4_explicit_typed_budget_required')
    return True


def _process_memory_limit(budget):
    if _owned_v4_budget(budget):
        return budget['ram_peak_bytes']
    if budget is not None and budget.get('schema_version') == 'deterministic_engine_limits_v3_owned_leaf':
        if (type(budget.get('ram_peak_bytes')) is not int or
                not 0 < budget['ram_peak_bytes'] <= 2*1024**3 or
                budget.get('job_active_process_limit') != 1):
            raise ValueError('owned_leaf_process_memory_budget')
        return budget['ram_peak_bytes']
    return 1024**3 if budget is None else min(1024**3,budget['ram_peak_bytes'])


class ProcessScope:
    def __init__(self, *, engine2_guard=None):
        self._registry_id = None
        self._registry_record = None
        self.engine2_guard = engine2_guard
        self.engine2_limits = None
        self.engine2_limit_readback = None
        if engine2_guard is not None:
            from qf_deterministic_preengine import engine2_budget
            self.engine2_limits = engine2_budget(engine2_guard)
            if os.name != "nt":
                raise ValueError("engine2_aggregate_ram_windows_job_required")
            engine2_guard()
        self.job = None
        self.proc = None
        self.kernel = None
        self.platform = "windows_job" if os.name == "nt" else "posix_process_group"
        self.containment_established = False
        self.exit_receipt = None
        self.close_succeeded = None
        self.close_error = None
        self._closed = False
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            self.kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            self.kernel.CreateJobObjectW.restype = wintypes.HANDLE
            self.kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            self.kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            self.kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
            self.kernel.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int,
                ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
            self.kernel.QueryInformationJobObject.restype = wintypes.BOOL
            self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            self.kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
            self.kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
            self.kernel.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            self.kernel.OpenThread.restype = wintypes.HANDLE
            self.kernel.ResumeThread.argtypes = [wintypes.HANDLE]
            self.kernel.ResumeThread.restype = wintypes.DWORD
            self.job = self.kernel.CreateJobObjectW(None, None)
            if not self.job:
                raise OSError("job_creation_failed")
            self._registry_id = _register_job(self)
            try:
                _identity_api(self.kernel)
                _registry_update(self, owner=_current_process_identity(self.kernel))
            except (ValueError, OSError, AttributeError, TypeError):
                _registry_update(self, registry_error="OWNER_NATIVE_IDENTITY_UNKNOWN")
                if self.engine2_limits is not None:
                    self.close()
                    raise
            limits = _JobExtendedLimitInfo()
            limits.basic.flags = 0x2000 | 0x100 | 0x8
            limits.basic.active_limit = 8
            limits.process_memory = 1024 ** 3
            if self.engine2_limits is not None:
                ram = self.engine2_limits["ram_peak_bytes"]
                if ram > ctypes.c_size_t(-1).value:
                    self.close()
                    raise ValueError("engine2_memory_native_width")
                # JOB_OBJECT_LIMIT_JOB_MEMORY bounds aggregate committed memory
                # across the root and all processes admitted to this Job.
                limits.basic.flags |= 0x200
                limits.basic.active_limit = self.engine2_limits["job_active_process_limit"]
                limits.job_memory = ram
                limits.process_memory = _process_memory_limit(self.engine2_limits)
            if not self.kernel.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                self.close()
                raise OSError("job_limits_failed")
            if self.engine2_limits is not None:
                try:
                    self._recheck_engine2_limits()
                except BaseException:
                    self.close()
                    raise
            _registry_update(self, lifecycle="CREATED_NO_ROOT",
                limit_readback=deepcopy(self.engine2_limit_readback))

    def _recheck_engine2_limits(self):
        if self.engine2_limits is None:
            return
        info = _JobExtendedLimitInfo()
        returned = ctypes.c_uint32()
        if not self.kernel.QueryInformationJobObject(self.job, 9, ctypes.byref(info),
                ctypes.sizeof(info), ctypes.byref(returned)):
            raise OSError("engine2_job_limits_query_failed")
        expected = self.engine2_limits
        if (returned.value != ctypes.sizeof(info) or info.basic.flags != 0x2308
            or info.basic.active_limit != expected["job_active_process_limit"]
            or info.job_memory != expected["ram_peak_bytes"]
            or info.process_memory != _process_memory_limit(expected)):
            raise ValueError("engine2_job_limits_readback_mismatch")
        self.engine2_limit_readback = {
            "schema_version": "engine2_windows_job_limits_readback_v2",
            "query_method": "QueryInformationJobObject:JobObjectExtendedLimitInformation",
            "flags": int(info.basic.flags), "job_memory_bytes": int(info.job_memory),
            "process_memory_bytes": int(info.process_memory),
            "active_process_limit": int(info.basic.active_limit),
            "memory_accounting": "windows_job_committed_bytes"}

    def _registered_limits(self):
        info = _JobExtendedLimitInfo()
        returned = ctypes.c_uint32()
        if not self.kernel.QueryInformationJobObject(self.job, 9, ctypes.byref(info),
                ctypes.sizeof(info), ctypes.byref(returned)) or returned.value != ctypes.sizeof(info):
            raise OSError("live_job_limits_query_unknown")
        budget = self.engine2_limits
        flags = 0x2108 if budget is None else 0x2308
        active = 8 if budget is None else budget["job_active_process_limit"]
        memory = 0 if budget is None else budget["ram_peak_bytes"]
        process_memory = _process_memory_limit(budget)
        if (info.basic.flags != flags or info.basic.active_limit != active
            or info.job_memory != memory or info.process_memory != process_memory):
            raise ValueError("live_job_limits_changed_or_untyped")
        return {"flags": int(info.basic.flags), "job_memory_bytes": int(info.job_memory),
            "process_memory_bytes": int(info.process_memory),
            "active_process_limit": int(info.basic.active_limit),
            "memory_accounting": "windows_job_committed_bytes",
            "query_method": "QueryInformationJobObject:JobObjectExtendedLimitInformation"}

    def _registered_pids(self):
        info = _JobProcessIdList()
        returned = ctypes.c_uint32()
        if not self.kernel.QueryInformationJobObject(self.job, 3, ctypes.byref(info),
                ctypes.sizeof(info), ctypes.byref(returned)):
            raise OSError("live_job_pid_list_query_unknown")
        if (not 0 <= info.listed == info.assigned <= MAX_NATIVE_JOB_PIDS
            or returned.value < 8 + info.listed * ctypes.sizeof(ctypes.c_size_t)
            or returned.value > ctypes.sizeof(info)):
            raise ValueError("live_job_pid_list_incomplete")
        pids = sorted(int(info.pids[i]) for i in range(info.listed))
        if any(pid <= 0 or pid > 2**32-1 for pid in pids) or len(set(pids)) != len(pids):
            raise ValueError("live_job_pid_list_invalid")
        if self._active_processes() != len(pids):
            raise ValueError("live_job_accounting_pid_list_changed")
        return pids

    def _read_registered_job(self):
        limits = self._registered_limits()
        pids = self._registered_pids()
        if len(pids) > limits["active_process_limit"]:
            raise ValueError("live_job_active_limit_exceeded")
        def identities():
            members = []
            for pid in pids:
                handle = self.kernel.OpenProcess(0x1000, False, pid)
                if not handle:
                    raise OSError("live_job_member_open_unknown")
                try:
                    member = _process_identity(self.kernel, handle)
                    bound = ctypes.c_int32()
                    if (member["pid"] != pid or not self.kernel.IsProcessInJob(handle, self.job,
                            ctypes.byref(bound)) or bound.value != 1):
                        raise ValueError("live_job_member_binding_unknown")
                    members.append(member)
                finally:
                    if not self.kernel.CloseHandle(handle):
                        raise OSError("live_job_member_handle_close_unknown")
            return members
        members = identities()
        if (self._registered_pids() != pids or identities() != members
            or self._registered_limits() != limits):
            raise ValueError("live_job_members_or_limits_changed")
        return limits, members

    def _engine2_before_resume(self):
        # Query after OpenThread, then the original clock/custody check is the
        # last fallible operation before ResumeThread on the suspended root.
        self._recheck_engine2_limits()
        self.engine2_guard()

    def launch(self, argv, *, before_launch=None, **kwargs):
        if before_launch is not None and not callable(before_launch):
            raise ValueError("before_launch_must_be_callable")
        if self._closed or self.proc is not None or self.exit_receipt is not None:
            raise RuntimeError("process_scope_not_reusable")
        if self.platform == "windows_job" and not self.job:
            raise RuntimeError("job_handle_unavailable")
        if os.name == "nt":
            # Bind the Job before any application thread can run or spawn.
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | 0x4
        else:
            kwargs["start_new_session"] = True
        if self.engine2_limits is not None:
            if before_launch is not self.engine2_guard:
                raise ValueError("engine2_launch_guard_changed")
            self._recheck_engine2_limits()
        if before_launch is not None:
            before_launch()
        _registry_update(self, lifecycle="ROOT_CREATING_UNKNOWN")
        self.proc = subprocess.Popen(argv, **kwargs)
        _registry_update(self, lifecycle="ROOT_UNBOUND_UNKNOWN")
        if self.job:
            try:
                if not self.kernel.AssignProcessToJobObject(self.job, int(self.proc._handle)):
                    raise OSError("job_assignment_failed")
                self.containment_established = True
                try:
                    root = _process_identity(self.kernel, int(self.proc._handle))
                    if root["pid"] != self.proc.pid:
                        raise ValueError("live_job_root_pid_changed")
                    _registry_update(self, root=root, lifecycle="BOUND_SUSPENDED",
                        root_classification=("typed_engine2_budget_bound_original_launch"
                            if self.engine2_limits is not None else "UNKNOWN"))
                except (ValueError, OSError, AttributeError, TypeError):
                    _registry_update(self, registry_error="ROOT_NATIVE_IDENTITY_UNKNOWN")
                    if self.engine2_limits is not None:
                        raise
                if before_launch is None:
                    self._resume_primary_thread()
                else:
                    self._resume_primary_thread(before_resume=(self._engine2_before_resume
                        if self.engine2_limits is not None else before_launch))
                _registry_update(self, lifecycle="RUNNING")
            except BaseException:
                # An assignment failure leaves a suspended root outside the Job.
                try:
                    self.proc.kill()
                except Exception:
                    pass
                try:
                    self.finish()
                except BaseException:
                    # Keep the launch/resume error; finish preserves its receipt.
                    pass
                raise
        else:
            self.containment_established = True
        return self.proc

    def _resume_primary_thread(self, *, before_resume=None):
        import ctypes
        from ctypes import wintypes
        class ThreadEntry(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint32), ("usage", ctypes.c_uint32),
                ("thread_id", ctypes.c_uint32), ("process_id", ctypes.c_uint32),
                ("base_priority", ctypes.c_int32), ("delta_priority", ctypes.c_int32),
                ("flags", ctypes.c_uint32)]
        self.kernel.Thread32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(ThreadEntry)]
        self.kernel.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(ThreadEntry)]
        snapshot = self.kernel.CreateToolhelp32Snapshot(0x4, 0)
        if snapshot in (None, ctypes.c_void_p(-1).value):
            raise OSError("thread_snapshot_failed")
        handle = None
        try:
            entry = ThreadEntry()
            entry.size = ctypes.sizeof(entry)
            present = self.kernel.Thread32First(snapshot, ctypes.byref(entry))
            scanned = 0
            while present and scanned < 65536:
                scanned += 1
                if entry.process_id == self.proc.pid:
                    handle = self.kernel.OpenThread(0x2, False, entry.thread_id)
                    break
                entry.size = ctypes.sizeof(entry)
                present = self.kernel.Thread32Next(snapshot, ctypes.byref(entry))
            if not handle:
                raise OSError("primary_thread_resume_unconfirmed")
            # The root is still suspended and already owned by the Job. Thread
            # enumeration/OpenThread precede the final temporal/custody check.
            if before_resume is not None:
                before_resume()
            if self.kernel.ResumeThread(handle) != 1:
                raise OSError("primary_thread_resume_unconfirmed")
        finally:
            if handle:
                self.kernel.CloseHandle(handle)
            self.kernel.CloseHandle(snapshot)

    def stop(self):
        if self.platform == "windows_job":
            if not self.job:
                raise OSError("job_handle_unavailable")
            if not self.kernel.TerminateJobObject(self.job, 124):
                raise OSError("job_termination_failed")
        elif self.proc is not None:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def _active_processes(self):
        if self.platform == "windows_job":
            if not self.job:
                raise OSError("job_handle_unavailable")
            info = _JobAccountingInfo()
            if not self.kernel.QueryInformationJobObject(
                    self.job, 1, ctypes.byref(info), ctypes.sizeof(info), None):
                raise OSError("job_accounting_query_failed")
            return int(info.ActiveProcesses)
        if self.proc is None:
            raise OSError("process_group_unavailable")
        try:
            os.killpg(self.proc.pid, 0)
        except ProcessLookupError:
            return 0
        # Existence proves nonempty, not an exact POSIX member count.
        return None

    def sample_usage(self):
        """Actual owned-Job high-water commit and accumulated CPU; no wall proxy.

        Query before closing the Job. Kernel totals include exited descendants;
        no per-PID polling, root-process RSS or configured cap is called a peak.
        An unavailable native query remains UNKNOWN rather than a zero sample.
        """
        value = _unknown_job_usage(self._registry_id)
        if self.platform != "windows_job" or self.job is None or self._closed:
            value["query_error"] = "WINDOWS_JOB_HANDLE_NOT_LIVE"
            return value
        try:
            extended = _JobExtendedLimitInfo()
            accounting = _JobAccountingInfo()
            for info_class, native in ((9, extended), (1, accounting)):
                returned = ctypes.c_uint32()
                if not self.kernel.QueryInformationJobObject(self.job, info_class,
                        ctypes.byref(native), ctypes.sizeof(native), ctypes.byref(returned)):
                    raise OSError("native_query_failed")
                if returned.value != ctypes.sizeof(native):
                    raise ValueError("native_query_size")
            user, kernel = int(accounting.TotalUserTime), int(accounting.TotalKernelTime)
            peak_process, peak_job = int(extended.peak_process), int(extended.peak_job)
            total, active, terminated = (int(accounting.TotalProcesses),
                int(accounting.ActiveProcesses), int(accounting.TotalTerminatedProcesses))
            if (min(user, kernel, peak_process, peak_job, total, active, terminated) < 0
                    or peak_job < peak_process or active > total or terminated > total):
                raise ValueError("native_query_values")
            value.update(status="MEASURED", peak_process_commit_bytes=peak_process,
                peak_job_commit_bytes=peak_job, total_user_cpu_100ns=user,
                total_kernel_cpu_100ns=kernel, total_cpu_100ns=user+kernel,
                total_processes=total, active_processes=active,
                terminated_processes=terminated)
        except (OSError, ValueError, TypeError, AttributeError, OverflowError, ctypes.ArgumentError):
            value["query_error"] = "OWNED_JOB_USAGE_QUERY_UNPROVEN"
        return value

    def finish(self, timeout=2.0, *, include_usage=False):
        """Terminate and observe the owned Job/group before closing its handle.

        A zero count is scoped to this Job/group, not an OS sandbox or proof that
        POSIX descendants could not create a different session. Never infer zero
        from root exit, successful termination, handle close, or failed queries.
        """
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not (
                math.isfinite(timeout) and 0 <= timeout <= 3):
            raise ValueError("cleanup_timeout_out_of_range")
        if type(include_usage) is not bool:
            raise ValueError("include_usage_boolean_required")
        if self.exit_receipt is not None:
            if include_usage and "resource_usage" not in self.exit_receipt:
                raise ValueError("resource_usage_not_captured_before_close")
            return dict(self.exit_receipt)
        _registry_update(self, lifecycle="TERMINATING_UNKNOWN")
        started = time.monotonic()
        deadline = started + timeout
        receipt = dict(schema="qf_process_scope_exit_v1", platform=self.platform,
            status="UNKNOWN", tree_exit_confirmed=False, containment_established=self.containment_established,
            root_returncode=None, root_exit_confirmed=False, active_processes=None,
            query_method=("QueryInformationJobObject:JobObjectBasicAccountingInformation.ActiveProcesses"
                          if self.platform == "windows_job" else "killpg(pgid,0)"),
            query_count=0, query_error=None, termination_requested=False,
            termination_succeeded=False, termination_error=None, close_succeeded=None,
            close_error=None, cleanup_timeout_seconds=timeout, cleanup_elapsed_seconds=0.0,
            cleanup_timed_out=False)
        try:
            receipt["termination_requested"] = self.proc is not None
            try:
                self.stop()
                receipt["termination_succeeded"] = True
            except Exception:
                receipt["termination_error"] = "scope_termination_failed"
            # Iteration cap is an additional bound if a test clock does not advance.
            for _ in range(math.ceil(timeout / .02) + 1):
                try:
                    code = self.proc.poll() if self.proc is not None else None
                    receipt["root_returncode"] = code
                    receipt["root_exit_confirmed"] = type(code) is int
                    receipt["query_count"] += 1
                    receipt["active_processes"] = self._active_processes()
                except Exception:
                    receipt["query_error"] = "scope_exit_query_failed"
                    break
                if (receipt["active_processes"] == 0 and receipt["root_exit_confirmed"]
                        and self.containment_established and receipt["termination_succeeded"]):
                    receipt.update(status="CONFIRMED", tree_exit_confirmed=True)
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0 or receipt["termination_error"]:
                    break
                time.sleep(min(.02, remaining))
            receipt["cleanup_timed_out"] = (not receipt["tree_exit_confirmed"]
                and receipt["query_error"] is None and receipt["termination_error"] is None
                and time.monotonic() >= deadline)
        finally:
            try:
                if include_usage:
                    try:
                        receipt["resource_usage"] = self.sample_usage()
                    except Exception:
                        receipt["resource_usage"] = _unknown_job_usage(
                            self._registry_id, "MEASUREMENT_PRODUCER_UNPROVEN")
            finally:
                # Measurement is subordinate to original native cleanup even
                # on interruption. It cannot skip close or upgrade exit proof.
                try:
                    self.close()
                finally:
                    receipt.update(close_succeeded=self.close_succeeded, close_error=self.close_error,
                                   cleanup_elapsed_seconds=round(time.monotonic() - started, 6))
                    self.exit_receipt = dict(receipt)
                    _registry_finish(self, receipt)
        return dict(receipt)

    def close(self):
        self._closed = True
        _registry_update(self, lifecycle="CLOSED_UNKNOWN")
        if self.job:
            try:
                if not self.kernel.CloseHandle(self.job):
                    raise OSError("job_close_failed")
            except Exception:
                self.close_succeeded = False
                self.close_error = "scope_close_failed"
            else:
                self.job = None
                self.close_succeeded = True
                self.close_error = None
                _registry_update(self, handle_closed=True)
        elif self.close_succeeded is None:
            self.close_succeeded = True
