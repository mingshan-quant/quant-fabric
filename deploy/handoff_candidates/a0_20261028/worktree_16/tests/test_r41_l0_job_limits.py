"""Win32 ABI/fake-owned-handle regressions; never Windows adoption evidence."""
import ctypes as C
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from producer import l0_job_limits as J


class Clock:
    def __init__(self):self.value=0.0
    def __call__(self):return self.value
    def sleep(self,value):self.value+=value


class Kernel:
    native=False
    def __init__(self):
        self.calls=[];self.values={};self.total=2*1024**3;self.available=1536*1024**2
        self.active=1;self.code=None;self.user=0;self.system=0;self.peak=75*1024**2
        self.fail=None;self.tamper=None;self.created=False
    def check(self,name):
        self.calls.append(name)
        if self.fail==name:raise J.L0LimitError(name,5)
    def source(self):self.check("source")
    def memory(self):self.check("memory");return self.total,self.available
    def create_job(self):self.check("create_job");return 100
    def set(self,job,kind,value):
        self.check("set"+str(kind));self.values[kind]=C.string_at(C.byref(value),C.sizeof(value))
    def query(self,job,kind,struct):
        self.check("query"+str(kind))
        if kind==J.BASIC_ACCOUNTING:
            result=struct();result.active=self.active;result.user=self.user;result.kernel=self.system
        else:result=struct.from_buffer_copy(self.values[kind])
        if kind==J.EXTENDED:
            result.peak_job=self.peak
            if self.tamper=="memory":result.job_memory+=1
        if kind==J.CPU_RATE and self.tamper=="cpu":result.rate-=1
        return result
    def create_suspended(self,argv):
        self.check("create_suspended");self.argv=argv;self.created=True
        return SimpleNamespace(process=200,thread=201,pid=555,tid=556)
    def assign(self,job,process):self.check("assign");self.assigned=(job,process)
    def born(self,process):self.check("born");return "133700000000000000"
    def resume(self,thread):self.check("resume")
    def close(self,handle):self.check("close"+str(handle))
    def stop(self,job):
        self.check("stop_job"+str(job));self.active=0
        if self.code is None:self.code=124
    def stop_root(self,process):self.check("stop_root"+str(process));self.code=124
    def exit_code(self,process):self.check("exit"+str(process));return self.code


class Policy(unittest.TestCase):
    def test_exact_peak_commit_times_one_and_half_no_rss_or_unknown_default(self):
        self.assertEqual(J.calibrated_memory_limit(101,total_physical_bytes=1000,available_physical_bytes=800),152)
        for value in (None,True,float("nan"),0,-1,"100"):
            with self.assertRaises(ValueError):J.calibrated_memory_limit(value,total_physical_bytes=1000,available_physical_bytes=800)
        with self.assertRaisesRegex(ValueError,"25pct"):
            J.calibrated_memory_limit(400,total_physical_bytes=1000,available_physical_bytes=800)
    def test_no_budget_raise_or_boolean_integer_coercion(self):
        for key,value in (("memory_bytes",True),("memory_bytes",0),("cpu_permyriad",7001),
            ("cpu_permyriad",True),("cpu_seconds",121),("wall_seconds",301),("active_process_limit",5)):
            args={"memory_bytes":256*1024**2,key:value}
            with self.assertRaises(ValueError):J.Limits(**args)
    def test_command_is_only_fixed_l0_no_shell_or_external_pid(self):
        args=J.command("freeze/l0/plan.json","freeze/l0/inputs.json","freeze/l0/selector.json")
        self.assertEqual(args[:4],[J.PYTHON,"-I","-B",J.ENTRY])
        self.assertEqual(args[-1],"--delegated")
        for value in ("/tmp/x","../x","a/./b","a//b","C:/x","a\\b","--shell","a;id",""):
            with self.assertRaises(ValueError):J.command(value,"a.json","b.json")
    def test_win32_abi_has_fixed_width_not_host_ulong(self):
        self.assertEqual((C.sizeof(J.CpuRate),C.sizeof(J.Accounting),C.sizeof(J.MemoryStatus)),(8,48,64))
        if C.sizeof(C.c_void_p)==8:
            self.assertEqual((C.sizeof(J.BasicLimits),C.sizeof(J.ExtendedLimits),C.sizeof(J.Startup),C.sizeof(J.ProcessInfo)),(64,144,104,24))
    def test_nonwindows_native_constructor_refuses_without_spawn(self):
        if J.os.name!="nt":
            with self.assertRaisesRegex(J.L0LimitError,"windows_job_unavailable"):J.L0Job(J.Limits(100))


class Lifecycle(unittest.TestCase):
    def setUp(self):self.kernel=Kernel();self.clock=Clock();self.job=self.make()
    def make(self,**limits):
        return J.L0Job(J.Limits(**{"memory_bytes":256*1024**2,**limits}),_backend=self.kernel,_clock=self.clock,_sleep=self.clock.sleep)
    def launch(self,job=None):
        return (job or self.job).launch(plan="freeze/l0/plan.json",inputs="freeze/l0/inputs.json",selector="freeze/l0/selector.json")
    def test_set_and_readback_before_creation_assign_before_resume(self):
        receipt=self.launch();calls=self.kernel.calls
        self.assertLess(calls.index("set9"),calls.index("create_suspended"))
        self.assertLess(calls.index("set15"),calls.index("create_suspended"))
        self.assertLess(calls.index("assign"),calls.index("resume"))
        self.assertGreater(calls.count("query9"),1);self.assertGreater(calls.count("query15"),1)
        self.assertEqual(self.kernel.assigned,(100,200))
        self.assertEqual(receipt["limits"]["job_memory_bytes"],256*1024**2)
        self.assertEqual(receipt["limits"]["cpu_rate_permyriad"],7000)
        self.assertFalse(receipt["native_hard_limits_verified"])
        self.assertEqual(receipt["backend"],"TEST_DOUBLE_NOT_NATIVE")
        receipt["limits"]["job_memory_bytes"]=0
        self.assertEqual(self.job.launch_receipt["limits"]["job_memory_bytes"],256*1024**2)
    def test_original_memory_reserve_refusal_does_not_create_any_process_or_job(self):
        self.kernel.available=100*1024**2
        with self.assertRaisesRegex(J.L0LimitError,"25pct"):self.launch()
        self.assertNotIn("create_job",self.kernel.calls)
        self.assertFalse(self.kernel.created)
    def test_readback_mismatch_stops_new_empty_job_never_creates_process(self):
        for tamper in ("memory","cpu"):
            self.kernel=Kernel();self.kernel.tamper=tamper;job=self.make()
            with self.assertRaisesRegex(J.L0LimitError,"readback_mismatch"):self.launch(job)
            self.assertFalse(self.kernel.created)
            self.assertIn("close100",self.kernel.calls)
    def test_set_cpu_failure_does_not_fallback_to_uncontained_spawn(self):
        self.kernel.fail="set15"
        with self.assertRaises(J.L0LimitError):self.launch()
        self.assertFalse(self.kernel.created)
        self.assertNotIn("resume",self.kernel.calls)
    def test_assignment_access_denied_only_kills_fresh_suspended_root(self):
        self.kernel.fail="assign"
        with self.assertRaises(J.L0LimitError) as got:self.launch()
        self.assertEqual(got.exception.winerror,5)
        self.assertIn("stop_root200",self.kernel.calls)
        self.assertNotIn("resume",self.kernel.calls)
        self.assertFalse(self.job.finish_receipt["tree_exit_confirmed"])
        self.assertTrue(self.job.closed)
        self.assertEqual({c for c in self.kernel.calls if c.startswith("stop_root")},{"stop_root200"})
    def test_resume_or_birth_failure_cleans_only_owned_job(self):
        for name in ("resume","born"):
            self.kernel=Kernel();self.kernel.fail=name;job=self.make()
            with self.assertRaises(J.L0LimitError):self.launch(job)
            self.assertIn("stop_job100",self.kernel.calls)
            self.assertNotIn("stop_root200",self.kernel.calls)
            self.assertTrue(job.closed)
    def test_pressure_after_spawn_before_resume_does_not_execute_child(self):
        original=self.kernel.assign
        def pressure(*args):original(*args);self.kernel.available=100*1024**2
        self.kernel.assign=pressure
        with self.assertRaisesRegex(J.L0LimitError,"25pct"):self.launch()
        self.assertNotIn("resume",self.kernel.calls)
        self.assertIn("stop_job100",self.kernel.calls)
    def test_total_user_plus_kernel_cpu_watchdog_stops_owned_tree(self):
        job=self.make(cpu_seconds=1);self.launch(job)
        self.kernel.user=6_000_000;self.kernel.system=4_000_000
        sample=job.sample();self.assertEqual(sample["total_cpu_100ns"],10_000_000)
        receipt=job.wait();self.assertEqual(receipt["reason"],"TOTAL_CPU_BUDGET")
        self.assertTrue(receipt["tree_exit_confirmed"])
    def test_wall_watchdog_is_bounded_and_no_relaunch_on_timeout(self):
        job=self.make(wall_seconds=1);self.launch(job);receipt=job.wait()
        self.assertEqual(receipt["reason"],"WALL_BUDGET")
        self.assertLessEqual(self.clock.value,1.2)
        self.assertEqual(self.kernel.calls.count("create_suspended"),1)
    def test_live_ram_pressure_stops_only_new_l0(self):
        self.launch();self.kernel.available=100*1024**2
        receipt=self.job.wait()
        self.assertEqual(receipt["reason"],"RAM_HEADROOM_BELOW_25PCT")
        self.assertTrue(receipt["tree_exit_confirmed"])
    def test_query_failure_is_unknown_not_zero_or_success(self):
        self.launch();self.kernel.fail="query1"
        with self.assertRaises(J.L0LimitError):self.job.wait()
        receipt=self.job.finish_receipt
        self.assertFalse(receipt["tree_exit_confirmed"])
        self.assertIsNone(receipt["active_processes"])
        self.assertIn("OWN_TREE_EXIT_UNKNOWN",receipt["errors"])
        self.assertIn("stop_job100",self.kernel.calls)
    def test_root_exit_does_not_mean_descendants_exited(self):
        self.launch();self.kernel.code=0;self.kernel.active=2
        receipt=self.job.wait()
        self.assertEqual(receipt["reason"],"ROOT_EXIT_WITH_DESCENDANTS")
        self.assertTrue(receipt["tree_exit_confirmed"])
        self.assertIn("stop_job100",self.kernel.calls)
    def test_peak_committed_bytes_are_explicit_not_rss(self):
        self.launch();sample=self.job.sample()
        self.assertEqual(sample["peak_job_commit_bytes"],75*1024**2)
        self.assertNotIn("peak_rss_bytes",sample)
    def test_finish_close_failure_recorded_and_receipt_not_mutable_or_double_closed(self):
        self.launch();self.kernel.fail="close100"
        receipt=self.job.finish();before=deepcopy(self.kernel.calls)
        self.assertFalse(receipt["close_succeeded"])
        receipt["errors"].append("fake_caller_mutation")
        again=self.job.finish()
        self.assertNotIn("fake_caller_mutation",again["errors"])
        self.assertEqual(self.kernel.calls,before)
    def test_object_cannot_reuse_job_or_launch_existing_pid(self):
        self.launch()
        with self.assertRaisesRegex(J.L0LimitError,"not_reusable"):self.launch()
        self.job.finish()
        with self.assertRaisesRegex(J.L0LimitError,"not_reusable"):self.launch()


class Win32Calls(unittest.TestCase):
    """Exercise the real ctypes adapter with synthetic kernel32 handles."""
    class Function:
        def __init__(self,name,library):self.name,self.library=name,library
        def __call__(self,*args):return self.library.invoke(self.name,args)
    class Library:
        def __init__(self,deny=False):
            self.calls=[];self.info={};self.deny=deny;self.done=False
        def __getattr__(self,name):
            value=Win32Calls.Function(name,self);setattr(self,name,value);return value
        def invoke(self,name,args):
            self.calls.append((name,args))
            if name=="CreateJobObjectW":return 100
            if name=="GlobalMemoryStatusEx":
                value=C.cast(args[0],C.POINTER(J.MemoryStatus)).contents
                value.total=2*1024**3;value.available=1536*1024**2;return 1
            if name=="SetInformationJobObject":
                self.info[args[1]]=C.string_at(args[2],args[3]);return 1
            if name=="QueryInformationJobObject":
                if args[1]==J.BASIC_ACCOUNTING:
                    value=J.Accounting();value.active=0 if self.done else 1
                    raw=C.string_at(C.byref(value),C.sizeof(value))
                else:raw=self.info[args[1]]
                C.memmove(args[2],raw,len(raw));C.cast(args[4],C.POINTER(J.U32)).contents.value=len(raw);return 1
            if name=="CreateProcessW":
                value=C.cast(args[-1],C.POINTER(J.ProcessInfo)).contents
                value.process=200;value.thread=201;value.pid=555;value.tid=556;return 1
            if name=="AssignProcessToJobObject":return 0 if self.deny else 1
            if name=="GetProcessTimes":C.cast(args[1],C.POINTER(J.U64)).contents.value=133700000000000000;return 1
            if name=="ResumeThread":return 1
            if name in ("TerminateJobObject","TerminateProcess"):self.done=True;return 1
            if name=="WaitForSingleObject":return 0 if self.done else 258
            if name=="GetExitCodeProcess":C.cast(args[1],C.POINTER(J.U32)).contents.value=124;return 1
            if name=="CloseHandle":return 1
            raise AssertionError("unexpected_native_api:"+name)
    def make(self,deny=False):
        library=self.Library(deny)
        with patch.object(J.os,"name","nt"),patch.object(J.C,"WinDLL",return_value=library,create=True):
            native=J._Native()
        native.native=False;native.source=lambda:None
        return library,native
    def test_real_ctypes_flow_suspended_noninheriting_no_breakaway(self):
        library,native=self.make();clock=Clock()
        job=J.L0Job(J.Limits(256*1024**2),_backend=native,_clock=clock,_sleep=clock.sleep)
        receipt=job.launch(plan="freeze/l0/p.json",inputs="freeze/l0/i.json",selector="freeze/l0/s.json")
        self.assertFalse(receipt["native_hard_limits_verified"])
        args=[args for name,args in library.calls if name=="CreateProcessW"][0]
        self.assertEqual(args[0],J.PYTHON);self.assertFalse(args[4]);self.assertEqual(args[5],0x4|0x400|0x08000000)
        self.assertFalse(args[5]&0x01000000)
        names=[name for name,_ in library.calls]
        self.assertLess(names.index("SetInformationJobObject"),names.index("CreateProcessW"))
        self.assertLess(names.index("AssignProcessToJobObject"),names.index("ResumeThread"))
        self.assertEqual(library.info[J.CPU_RATE],bytes(J.CpuRate(5,7000)))
        self.assertTrue(job.finish()["tree_exit_confirmed"])
        self.assertNotIn("OpenProcess",names)
    def test_real_ctypes_assign_denied_never_resumes_and_only_fresh_handle_terminated(self):
        library,native=self.make(deny=True);clock=Clock()
        job=J.L0Job(J.Limits(256*1024**2),_backend=native,_clock=clock,_sleep=clock.sleep)
        with patch.object(J.C,"get_last_error",return_value=5,create=True):
            with self.assertRaises(J.L0LimitError) as got:
                job.launch(plan="p.json",inputs="i.json",selector="s.json")
        self.assertEqual(got.exception.stage,"l0_job_assignment_refused");self.assertEqual(got.exception.winerror,5)
        self.assertFalse(any(name=="ResumeThread" for name,_ in library.calls))
        roots={args[0] for name,args in library.calls if name=="TerminateProcess"}
        self.assertEqual(roots,{200})
        self.assertFalse(job.finish_receipt["tree_exit_confirmed"])


if __name__=="__main__":unittest.main()
