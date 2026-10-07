"""Own a finite child process tree; no networking or filesystem policy."""
import os
import signal
import subprocess


class ProcessScope:
    def __init__(self):
        self.job = None
        self.proc = None
        self.kernel = None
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
                self._resume_primary_thread()
            except BaseException:
                self.proc.kill()
                self.proc.wait(timeout=3)
                self.close()
                raise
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
        if self.job:
            if not self.kernel.TerminateJobObject(self.job, 124):
                raise OSError("job_termination_failed")
        elif self.proc is not None:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def close(self):
        if self.job:
            self.kernel.CloseHandle(self.job)
            self.job = None
