"""Narrow Windows Job for one newly created, suspended L0 child only.

Adapted from qf_process_scope / resource191 aggregate Job memory / owned-cli
CPU readback patterns. No existing PID, registry, token, Host or privilege API.
Native adoption is NOT established by fake-kernel tests on another platform.
"""
import ctypes as C
from dataclasses import dataclass
from copy import deepcopy
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import time

ROOT = r"D:\qf_thin"
PYTHON = r"C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe"
ENTRY = ROOT + r"\producer\l0_run_files_v1.py"
ENTRY_SHA256 = "916e589f4fd6350c54e4f6287dd1a61de6a9faff5cdace328e2e3212895f855e"
EXTENDED, BASIC_ACCOUNTING, CPU_RATE = 9, 1, 15
FLAGS = 0x2000 | 0x200 | 0x100 | 0x8 | 0x4
CPU_FLAGS = 0x1 | 0x4
U32, U64, I64, SIZE, HANDLE = C.c_uint32, C.c_uint64, C.c_int64, C.c_size_t, C.c_void_p


class BasicLimits(C.Structure):
    _fields_ = [("process_time", I64), ("job_time", I64), ("flags", U32),
        ("minimum", SIZE), ("maximum", SIZE), ("active_limit", U32),
        ("affinity", SIZE), ("priority", U32), ("scheduling", U32)]


class IO(C.Structure):
    _fields_ = [(name, U64) for name in ("read_count", "write_count", "other_count",
        "read_bytes", "write_bytes", "other_bytes")]


class ExtendedLimits(C.Structure):
    _fields_ = [("basic", BasicLimits), ("io", IO), ("process_memory", SIZE),
        ("job_memory", SIZE), ("peak_process", SIZE), ("peak_job", SIZE)]


class CpuRate(C.Structure):
    _fields_ = [("flags", U32), ("rate", U32)]


class Accounting(C.Structure):
    _fields_ = [(name, I64) for name in ("user", "kernel", "period_user", "period_kernel")] + [
        (name, U32) for name in ("faults", "total", "active", "terminated")]


class MemoryStatus(C.Structure):
    _fields_ = [("length", U32), ("load", U32)] + [(name, U64) for name in
        ("total", "available", "total_page", "available_page", "total_virtual", "available_virtual", "extended")]


class Startup(C.Structure):
    _fields_ = [("cb", U32), ("reserved", C.c_wchar_p), ("desktop", C.c_wchar_p),
        ("title", C.c_wchar_p)] + [(name, U32) for name in
        ("x", "y", "xsize", "ysize", "xchars", "ychars", "fill", "flags")] + [
        ("show", C.c_uint16), ("reserved2_size", C.c_uint16), ("reserved2", C.c_void_p),
        ("stdin", HANDLE), ("stdout", HANDLE), ("stderr", HANDLE)]


class ProcessInfo(C.Structure):
    _fields_ = [("process", HANDLE), ("thread", HANDLE), ("pid", U32), ("tid", U32)]


class L0LimitError(RuntimeError):
    def __init__(self, stage, winerror=0):
        self.stage, self.winerror = stage, int(winerror)
        super().__init__(stage)


def calibrated_memory_limit(peak_job_commit_bytes, *, total_physical_bytes, available_physical_bytes):
    """Exactly ceil(observed aggregate peak COMMIT *1.5), never RSS substitution."""
    values = (peak_job_commit_bytes,total_physical_bytes,available_physical_bytes)
    if any(type(x) is not int or x <= 0 for x in values) or available_physical_bytes > total_physical_bytes:
        raise ValueError("l0_commit_calibration_unknown")
    result = (peak_job_commit_bytes*3+1)//2
    if result > available_physical_bytes-(total_physical_bytes+3)//4:
        raise ValueError("l0_calibrated_limit_would_consume_25pct_reserve")
    return result


@dataclass(frozen=True)
class Limits:
    memory_bytes: int
    cpu_permyriad: int = 7000
    cpu_seconds: int = 120
    wall_seconds: int = 300
    active_process_limit: int = 4

    def __post_init__(self):
        for field,low,high in (("memory_bytes",1,C.c_size_t(-1).value),
            ("cpu_permyriad",1,7000),("cpu_seconds",1,120),("wall_seconds",1,300),
            ("active_process_limit",1,4)):
            value=getattr(self,field)
            if type(value) is not int or not low <= value <= high:
                raise ValueError("l0_job_budget_"+field)


def _relative(value):
    if (type(value) is not str or len(value)>240 or not re.fullmatch(r"[A-Za-z0-9_./-]+",value)
        or any(p in ("", ".", "..") or p.startswith("-") for p in value.split("/"))
        or PurePosixPath(value).is_absolute()):
        raise ValueError("l0_job_fixed_input_path")
    return value


def command(plan,inputs,selector):
    return [PYTHON,"-I","-B",ENTRY,"--root",ROOT,"--plan",_relative(plan),
        "--inputs",_relative(inputs),"--selector",_relative(selector),"--delegated"]


class _Native:
    native = True

    def __init__(self):
        if os.name != "nt": raise L0LimitError("l0_windows_job_unavailable")
        self.k=C.WinDLL("kernel32",use_last_error=True)
        signatures={
            "CreateJobObjectW":([C.c_void_p,C.c_wchar_p],HANDLE),
            "SetInformationJobObject":([HANDLE,C.c_int,C.c_void_p,U32],C.c_int),
            "QueryInformationJobObject":([HANDLE,C.c_int,C.c_void_p,U32,C.POINTER(U32)],C.c_int),
            "AssignProcessToJobObject":([HANDLE,HANDLE],C.c_int),
            "TerminateJobObject":([HANDLE,U32],C.c_int),
            "TerminateProcess":([HANDLE,U32],C.c_int),
            "CloseHandle":([HANDLE],C.c_int),
            "ResumeThread":([HANDLE],U32),
            "WaitForSingleObject":([HANDLE,U32],U32),
            "GetExitCodeProcess":([HANDLE,C.POINTER(U32)],C.c_int),
            "GetProcessTimes":([HANDLE,C.POINTER(U64),C.POINTER(U64),C.POINTER(U64),C.POINTER(U64)],C.c_int),
            "GlobalMemoryStatusEx":([C.POINTER(MemoryStatus)],C.c_int),
            "CreateProcessW":([C.c_wchar_p,C.c_wchar_p,C.c_void_p,C.c_void_p,C.c_int,U32,
                C.c_void_p,C.c_wchar_p,C.POINTER(Startup),C.POINTER(ProcessInfo)],C.c_int)}
        for name,(args,result) in signatures.items():
            function=getattr(self.k,name);function.argtypes=args;function.restype=result

    def need(self,result,stage):
        if not result: raise L0LimitError(stage,C.get_last_error())

    def memory(self):
        value=MemoryStatus();value.length=C.sizeof(value)
        self.need(self.k.GlobalMemoryStatusEx(C.byref(value)),"l0_memory_query_failed")
        if not 0 < value.available <= value.total: raise L0LimitError("l0_memory_query_invalid")
        return int(value.total),int(value.available)

    def source(self):
        path=Path(ENTRY)
        if not path.is_file() or path.is_symlink() or not 0 < path.stat().st_size <= 50000:
            raise L0LimitError("l0_job_entry_source_unknown")
        if hashlib.sha256(path.read_bytes()).hexdigest()!=ENTRY_SHA256:
            raise L0LimitError("l0_job_entry_source_pin")

    def create_job(self):
        value=self.k.CreateJobObjectW(None,None);self.need(value,"l0_create_job_failed");return value

    def set(self,job,kind,value):
        self.need(self.k.SetInformationJobObject(job,kind,C.byref(value),C.sizeof(value)),"l0_job_limits_set_failed")

    def query(self,job,kind,struct):
        value=struct();returned=U32()
        self.need(self.k.QueryInformationJobObject(job,kind,C.byref(value),C.sizeof(value),C.byref(returned)),"l0_job_query_failed")
        if returned.value!=C.sizeof(value): raise L0LimitError("l0_job_query_incomplete")
        return value

    def create_suspended(self,argv):
        # No inherited handles/credentials and no BREAKAWAY_FROM_JOB fallback.
        env={key:os.environ[key] for key in ("SystemRoot","WINDIR","TEMP","TMP","PATH","PATHEXT") if key in os.environ}
        env.update(PYTHONNOUSERSITE="1",PYTHONDONTWRITEBYTECODE="1",PYTHONUTF8="1")
        env.update({key:"1" for key in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS")})
        block=C.create_unicode_buffer("\0".join(key+"="+value for key,value in sorted(env.items(),key=lambda kv:kv[0].upper()))+"\0\0")
        text=C.create_unicode_buffer(subprocess.list2cmdline(argv));startup=Startup();startup.cb=C.sizeof(startup);process=ProcessInfo()
        self.need(self.k.CreateProcessW(PYTHON,text,None,None,False,0x4|0x400|0x08000000,
            C.cast(block,C.c_void_p),ROOT,C.byref(startup),C.byref(process)),"l0_create_suspended_failed")
        return process

    def assign(self,job,process):
        self.need(self.k.AssignProcessToJobObject(job,process),"l0_job_assignment_refused")

    def born(self,process):
        created,exited,kernel,user=U64(),U64(),U64(),U64()
        self.need(self.k.GetProcessTimes(process,C.byref(created),C.byref(exited),C.byref(kernel),C.byref(user)),"l0_child_identity_unknown")
        if not created.value: raise L0LimitError("l0_child_identity_unknown")
        return str(created.value)

    def resume(self,thread):
        value=self.k.ResumeThread(thread)
        if value!=1: raise L0LimitError("l0_child_resume_unconfirmed",C.get_last_error())

    def stop(self,job): self.need(self.k.TerminateJobObject(job,124),"l0_job_stop_failed")
    def stop_root(self,process): self.need(self.k.TerminateProcess(process,124),"l0_new_suspended_root_stop_failed")

    def exit_code(self,process):
        wait=self.k.WaitForSingleObject(process,0)
        if wait==258: return None
        if wait!=0: raise L0LimitError("l0_child_exit_query_failed",C.get_last_error())
        value=U32();self.need(self.k.GetExitCodeProcess(process,C.byref(value)),"l0_child_exit_query_failed")
        return int(value.value)

    def close(self,handle): self.need(self.k.CloseHandle(handle),"l0_owned_handle_close_failed")


class L0Job:
    """One-shot owned Job; parent MUST use wait/finish or enforce its own watchdog.

    Job memory/CPU-rate/user-CPU are native. Total CPU(user+kernel), wall and
    global 25% RAM headroom are monitored by wait at <=100ms intervals. They
    are not advertised as an independent always-running Windows service.
    """
    def __init__(self,limits,*,_backend=None,_clock=time.monotonic,_sleep=time.sleep):
        if type(limits) is not Limits: raise ValueError("l0_job_typed_limits_required")
        self.limits=limits;self.api=_Native() if _backend is None else _backend
        self.clock,self.sleep=_clock,_sleep;self.job=None;self.process=None;self.started=None
        self.bound=False;self.closed=False;self.finish_receipt=None;self.launch_receipt=None

    def _memory(self,*,reserve_new):
        total,available=self.api.memory()
        if (type(total) is not int or type(available) is not int or not 0 < available <= total
            or available*4<total or reserve_new and self.limits.memory_bytes>available-(total+3)//4):
            raise L0LimitError("l0_25pct_memory_reserve_unavailable")
        return total,available

    def _readback(self):
        observed=self.api.query(self.job,EXTENDED,ExtendedLimits)
        rate=self.api.query(self.job,CPU_RATE,CpuRate)
        policy=self.limits
        if (observed.basic.flags!=FLAGS or observed.basic.active_limit!=policy.active_process_limit
            or observed.basic.job_time!=policy.cpu_seconds*10_000_000
            or observed.process_memory!=policy.memory_bytes or observed.job_memory!=policy.memory_bytes
            or rate.flags!=CPU_FLAGS or rate.rate!=policy.cpu_permyriad):
            raise L0LimitError("l0_job_limits_readback_mismatch")
        return {"flags":int(observed.basic.flags),"memory_accounting":"AGGREGATE_WINDOWS_JOB_COMMIT_BYTES",
            "job_memory_bytes":int(observed.job_memory),"process_memory_bytes":int(observed.process_memory),
            "active_process_limit":int(observed.basic.active_limit),"cpu_rate_permyriad":int(rate.rate),
            "native_user_cpu_limit_100ns":int(observed.basic.job_time),
            "total_cpu_seconds_watchdog":policy.cpu_seconds,"wall_seconds_watchdog":policy.wall_seconds}

    def launch(self,*,plan,inputs,selector):
        if self.job is not None or self.process is not None or self.closed:
            raise L0LimitError("l0_job_not_reusable")
        argv=command(plan,inputs,selector);self.api.source();self._memory(reserve_new=True)
        try:
            self.job=self.api.create_job();value=ExtendedLimits()
            value.basic.flags=FLAGS;value.basic.active_limit=self.limits.active_process_limit
            value.basic.job_time=self.limits.cpu_seconds*10_000_000
            value.process_memory=value.job_memory=self.limits.memory_bytes
            self.api.set(self.job,EXTENDED,value)
            self.api.set(self.job,CPU_RATE,CpuRate(CPU_FLAGS,self.limits.cpu_permyriad))
            self._readback()
            self.process=self.api.create_suspended(argv);self.started=self.clock()
            self.api.assign(self.job,self.process.process);self.bound=True
            born=self.api.born(self.process.process)
            actual=self._readback();self._memory(reserve_new=True)
            self.api.resume(self.process.thread)
            self.api.close(self.process.thread);self.process.thread=None
            self.launch_receipt={"schema_version":1,"scope":"NEW_L0_CHILD_ONLY","pid":int(self.process.pid),
                "created_filetime_100ns":born,"contained_before_resume":True,"entry_sha256":ENTRY_SHA256,
                "native_hard_limits_verified":self.api.native is True,"backend":"WINDOWS_NATIVE" if self.api.native else "TEST_DOUBLE_NOT_NATIVE",
                "limits":actual,"environment":"FIXED_NONSECRET_ALLOWLIST_SINGLE_BLAS_THREAD"}
            return deepcopy(self.launch_receipt)
        except BaseException:
            # Only our returned handle, never an external/current Worker PID.
            if self.process is not None and not self.bound:
                try:self.api.stop_root(self.process.process)
                except Exception:pass
            self.finish()
            raise

    def sample(self):
        if self.closed or not self.bound: raise L0LimitError("l0_job_not_running")
        accounting=self.api.query(self.job,BASIC_ACCOUNTING,Accounting)
        memory=self.api.query(self.job,EXTENDED,ExtendedLimits)
        if accounting.user<0 or accounting.kernel<0: raise L0LimitError("l0_job_cpu_accounting_invalid")
        total,available=self.api.memory()
        if type(total) is not int or type(available) is not int or not 0 < available <= total:
            raise L0LimitError("l0_memory_query_invalid")
        wall=self.clock()-self.started
        if wall<0: raise L0LimitError("l0_watchdog_clock_invalid")
        return {"active_processes":int(accounting.active),"total_cpu_100ns":int(accounting.user+accounting.kernel),
            "peak_job_commit_bytes":int(memory.peak_job),"wall_seconds":wall,"root_returncode":self.api.exit_code(self.process.process),
            "memory_total_bytes":total,"memory_available_bytes":available,
            "ram_headroom_at_least_25pct":available*4>=total}

    def wait(self):
        reason="NATIVE_TREE_EXIT"
        try:
            while True:
                value=self.sample()
                if value["active_processes"]==0 and value["root_returncode"] is not None:break
                if value["root_returncode"] is not None:reason="ROOT_EXIT_WITH_DESCENDANTS";break
                if not value["ram_headroom_at_least_25pct"]:reason="RAM_HEADROOM_BELOW_25PCT";break
                if value["total_cpu_100ns"]>=self.limits.cpu_seconds*10_000_000:reason="TOTAL_CPU_BUDGET";break
                if value["wall_seconds"]>=self.limits.wall_seconds:reason="WALL_BUDGET";break
                self.sleep(.1)
        except Exception:
            self.finish(reason="QUERY_OR_WATCHDOG_UNKNOWN");raise
        return self.finish(reason=reason)

    def finish(self,*,reason="OWNER_SCOPE_CLEANUP"):
        if self.finish_receipt is not None:return deepcopy(self.finish_receipt)
        receipt={"scope":"NEW_L0_CHILD_ONLY","reason":reason,"tree_exit_confirmed":False,
            "active_processes":None,"root_returncode":None,"termination_succeeded":False,
            "close_succeeded":True,"errors":[],"backend":"WINDOWS_NATIVE" if self.api.native else "TEST_DOUBLE_NOT_NATIVE"}
        if self.job is not None:
            try:self.api.stop(self.job);receipt["termination_succeeded"]=True
            except Exception:receipt["errors"].append("OWN_JOB_TERMINATION_UNKNOWN")
        if self.process is not None:
            # Also handles AssignJob refusal: this root is still ours/suspended.
            if not self.bound:
                try:self.api.stop_root(self.process.process)
                except Exception:receipt["errors"].append("NEW_ROOT_TERMINATION_UNKNOWN")
            for _ in range(21):
                try:
                    receipt["root_returncode"]=self.api.exit_code(self.process.process)
                    if self.bound:
                        info=self.api.query(self.job,BASIC_ACCOUNTING,Accounting)
                        receipt["active_processes"]=int(info.active)
                        if info.active==0 and receipt["root_returncode"] is not None:
                            receipt["tree_exit_confirmed"]=True;break
                    elif receipt["root_returncode"] is not None:break
                except Exception:receipt["errors"].append("OWN_TREE_EXIT_UNKNOWN");break
                self.sleep(.1)
        for handle in ([self.process.thread,self.process.process] if self.process is not None else [])+[self.job]:
            if handle:
                try:self.api.close(handle)
                except Exception:receipt["close_succeeded"]=False;receipt["errors"].append("OWN_HANDLE_CLOSE_UNKNOWN")
        self.closed=True;self.finish_receipt=receipt
        return deepcopy(receipt)

    def __enter__(self):return self
    def __exit__(self,*exc):self.finish()
