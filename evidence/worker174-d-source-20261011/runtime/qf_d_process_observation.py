"""Bounded PID/parent census only. Never infer all writers from process names."""
import ctypes
from ctypes import wintypes as w
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PureWindowsPath
import subprocess
import sys
import time

MAX_PIDS = 1024
MAX_OUTPUT = 65536


def utc():
    return datetime.now(timezone.utc).isoformat()


def collect_worker_processes(worker_pid):
    if os.name != "nt":
        raise ValueError("native_windows_process_observation_required")
    if type(worker_pid) is not int or not 0 < worker_pid < 2**32:
        raise ValueError("original_worker_pid_required")
    class Entry(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD),
                    ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                    ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
                    ("exe", w.WCHAR * 260)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
    for name in ("Process32FirstW", "Process32NextW"):
        fn = getattr(kernel, name)
        fn.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
        fn.restype = w.BOOL
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.CloseHandle.restype = w.BOOL
    start, observed = time.monotonic(), utc()
    rows, gaps, seen = [], [], set()
    handle = kernel.CreateToolhelp32Snapshot(2, 0)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise OSError("process_snapshot_unavailable")
    try:
        entry = Entry()
        entry.size = ctypes.sizeof(entry)
        present = kernel.Process32FirstW(handle, ctypes.byref(entry))
        while present:
            if len(rows) >= MAX_PIDS or time.monotonic() - start > 1:
                gaps.append("process_census_bound")
                break
            pid = int(entry.pid)
            if pid in seen:
                gaps.append("process_census_duplicate")
                break
            seen.add(pid)
            rows.append({"pid": pid, "parent_pid": int(entry.parent)})
            entry.size = ctypes.sizeof(entry)
            present = kernel.Process32NextW(handle, ctypes.byref(entry))
        if not present and ctypes.get_last_error() != 18:
            gaps.append("process_enumeration_end_unproven")
    finally:
        if not kernel.CloseHandle(handle):
            gaps.append("process_snapshot_close_unknown")
    if worker_pid not in seen:
        gaps.append("original_worker_pid_not_observed")
    # Toolhelp identifies ancestry, not open files/rights/PID creation identity.
    return {"schema": "worker_local_PID_census_readonly_r2", "started_at": observed,
            "observed_at": utc(), "status": "COMPLETE_PID_ENUMERATION" if not gaps else "PARTIAL",
            "source": "Windows_Toolhelp32_process_snapshot", "worker_pid": worker_pid,
            "records": rows, "gaps": gaps, "external_writer_coverage": "UNKNOWN",
            "PID_reuse_and_process_write_paths": "NOT_PROVEN",
            "command_lines_environments_names_returned": False}


def bounded_process_observation(worker_pid, temp_directory):
    if os.name != "nt":
        raise ValueError("native_windows_process_observation_required")
    from qf_d_storage.checkpoint import plain
    virtual = PureWindowsPath(temp_directory)
    if not virtual.is_absolute() or virtual.drive.upper() != "D:" or ".." in virtual.parts:
        raise ValueError("D_process_probe_temp_required")
    path = Path(temp_directory)
    plain(path)
    if not path.is_dir():
        raise ValueError("existing_D_process_probe_temp_required")
    env = {"SystemRoot": os.environ["SystemRoot"], "TEMP": str(path),
           "TMP": str(path), "TMPDIR": str(path)}
    child = subprocess.Popen([sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                              "--process-child", str(worker_pid)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             creationflags=0x08000000, env=env)
    try:
        raw, _ = child.communicate(timeout=2)
        if child.returncode != 0 or len(raw) > MAX_OUTPUT:
            raise ValueError("native_process_observation_failed_or_oversized")
        data = json.loads(raw)
        if data.get("worker_pid") != worker_pid or len(data.get("records", [])) > MAX_PIDS:
            raise ValueError("native_process_observation_identity_changed")
        return data
    except subprocess.TimeoutExpired:
        child.kill()
        try:
            child.communicate(timeout=0.5)
        except subprocess.TimeoutExpired:
            pass
        return {"schema": "worker_local_PID_census_readonly_r2",
                "status": "PARTIAL", "observed_at": utc(), "records": [],
                "source": "native_process_probe_deadline", "worker_pid": worker_pid,
                "child_reaped": child.poll() is not None, "external_writer_coverage": "UNKNOWN",
                "gaps": ["process_probe_timeout"]}


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--process-child":
        raise ValueError("explicit_process_child_only")
    raw = json.dumps(collect_worker_processes(int(sys.argv[2])), separators=(",", ":")).encode("ascii")
    if len(raw) > MAX_OUTPUT:
        raise ValueError("process_observation_output_bound")
    sys.stdout.buffer.write(raw)
