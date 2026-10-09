"""Own a finite child process tree; no networking or filesystem policy."""
import os
import signal
import subprocess
import ctypes
import math
import time


class _JobAccountingInfo(ctypes.Structure):
    # Fixed Win32 widths also let non-Windows tests check the actual ABI layout.
    _fields_ = [(name, ctypes.c_int64) for name in
                ("TotalUserTime", "TotalKernelTime", "ThisPeriodTotalUserTime",
                 "ThisPeriodTotalKernelTime")] + [(name, ctypes.c_uint32) for name in
                ("TotalPageFaultCount", "TotalProcesses", "ActiveProcesses",
                 "TotalTerminatedProcesses")]


class ProcessScope:
    def __init__(self):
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
            size = ctypes.c_size_t
            class Basic(ctypes.Structure):
                _fields_ = [("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong),
                    ("flags", wintypes.DWORD), ("minimum", size), ("maximum", size),
                    ("active_limit", wintypes.DWORD), ("affinity", size),
                    ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]
            class IO(ctypes.Structure):
                _fields_ = [(name, ctypes.c_ulonglong) for name in
                            ("read_count", "write_count", "other_count", "read_bytes", "write_bytes", "other_bytes")]
            class Extended(ctypes.Structure):
                _fields_ = [("basic", Basic), ("io", IO), ("process_memory", size),
                    ("job_memory", size), ("peak_process", size), ("peak_job", size)]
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
            limits = Extended()
            limits.basic.flags = 0x2000 | 0x100 | 0x8
            limits.basic.active_limit = 8
            limits.process_memory = 1024 ** 3
            if not self.kernel.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                self.close()
                raise OSError("job_limits_failed")

    def launch(self, argv, **kwargs):
        if self._closed or self.proc is not None or self.exit_receipt is not None:
            raise RuntimeError("process_scope_not_reusable")
        if self.platform == "windows_job" and not self.job:
            raise RuntimeError("job_handle_unavailable")
        if os.name == "nt":
            # Bind the Job before any application thread can run or spawn.
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | 0x4
        else:
            kwargs["start_new_session"] = True
        self.proc = subprocess.Popen(argv, **kwargs)
        if self.job:
            try:
                if not self.kernel.AssignProcessToJobObject(self.job, int(self.proc._handle)):
                    raise OSError("job_assignment_failed")
                self.containment_established = True
                self._resume_primary_thread()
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

    def _resume_primary_thread(self):
        import ctypes
        from ctypes import wintypes
        class ThreadEntry(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD),
                ("thread_id", wintypes.DWORD), ("process_id", wintypes.DWORD),
                ("base_priority", wintypes.LONG), ("delta_priority", wintypes.LONG),
                ("flags", wintypes.DWORD)]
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
            if not handle or self.kernel.ResumeThread(handle) != 1:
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

    def finish(self, timeout=2.0):
        """Terminate and observe the owned Job/group before closing its handle.

        A zero count is scoped to this Job/group, not an OS sandbox or proof that
        POSIX descendants could not create a different session. Never infer zero
        from root exit, successful termination, handle close, or failed queries.
        """
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not (
                math.isfinite(timeout) and 0 <= timeout <= 3):
            raise ValueError("cleanup_timeout_out_of_range")
        if self.exit_receipt is not None:
            return dict(self.exit_receipt)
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
            # close() is resource release only; it cannot upgrade the proof.
            try:
                self.close()
            finally:
                receipt.update(close_succeeded=self.close_succeeded, close_error=self.close_error,
                               cleanup_elapsed_seconds=round(time.monotonic() - started, 6))
                self.exit_receipt = dict(receipt)
        return dict(receipt)

    def close(self):
        self._closed = True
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
        elif self.close_succeeded is None:
            self.close_succeeded = True
