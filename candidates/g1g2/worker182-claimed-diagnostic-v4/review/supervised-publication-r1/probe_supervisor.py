"""Independent182 supervision delta; no real subprocess, network or production."""
import ast
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
WORK=HERE.parents[2]
CALL=WORK/"windows-adoption/host177-handoff/release181-preflight-preparation-r3/main-transport/caller-final-r1"
T=CALL/"collector-v4-candidate-r1/transport182-r1"
S=T/"supervisor-r1"
F=T/"publication-final"
H=lambda b:hashlib.sha256(b).hexdigest()
BLOCKED=[];DETAILS={};PINS={}
def read(p,pin=None):
    b=p.read_bytes();assert pin is None or H(b)==pin,str(p)
    PINS[str(p)]={"bytes":len(b),"sha256":H(b)}
    return b
def audit(event,args):
    if event.startswith(("socket.","subprocess.")) or event in ("os.system","os.fork","os.posix_spawn","sqlite3.connect","ctypes.dlopen"):
        BLOCKED.append(event);raise RuntimeError("NO_EXTERNAL_EFFECT")
    if event=="open":
        p,mode,flags=args
        write=(isinstance(mode,str) and any(x in mode for x in "wax+")) or (isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
        if write and not isinstance(p,int) and not Path(p).absolute().is_relative_to(HERE):
            raise RuntimeError("WRITE_OUTSIDE_REVIEW")
sys.dont_write_bytecode=True;sys.addaudithook(audit)
raw=read(S/"run_publication182.py","9d4f660f5bc32b1468adc85c35f0b34dd9ab6c0e5bf7b5fb8b59169845aa7f93")
r=types.ModuleType("independent_supervisor");r.__file__=str(S/"run_publication182.py")
exec(compile(raw,r.__file__,"exec"),r.__dict__)
manifest=json.loads(read(S/"MANIFEST.json","1af369240862f2261055a89b487792dbeaae56d2a0bf419fdee1ef143aa6ced0"))
for row in manifest["files"]:
    b=read(S/row["path"],row["sha256"]);assert len(b)==row["bytes"]
    assert hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()==row["git_blob_sha1"]
subset=json.loads(read(T/"PUBLICATION_SUBSET_MANIFEST.json","02f52583f80262876f3dc347ffc80fd392d433686ad46a4eb1941c9bc0e70c7b"))
fixed={row["path"]:read(F/row["path"],row["sha256"]) for row in subset["files"]}
prior=read(HERE.parent/"publication-review-r1/PUBLICATION_REVIEW.json",
           "4a171641dc3ef62d5cb806c46a989962a2d4b906cfdca3af0ddb96acef55510a")

class Pipe:
    def __init__(self,n):self.n=n
    def fileno(self):return self.n
    def close(self):pass
class Proc:
    def __init__(self,rc=0,unknown=False):
        self.pid=998811;self.returncode=rc;self.stdout=Pipe(401);self.stderr=Pipe(402)
        self.unknown=unknown;self.waits=[]
    def wait(self,timeout):
        self.waits.append(timeout)
        if self.unknown:raise r.subprocess.TimeoutExpired("SYNTHETIC",timeout)
        return self.returncode
class Selector:
    def __init__(self):self.keys={}
    def __enter__(self):return self
    def __exit__(self,*a):return False
    def register(self,p,event,name):self.keys[p.n]=types.SimpleNamespace(fileobj=p,data=name)
    def get_map(self):return self.keys
    def select(self,timeout):return [(v,None) for v in list(self.keys.values())]
    def unregister(self,p):self.keys.pop(p.n)

class Review(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="synthetic-",dir=HERE)
        self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def fixture(self):
        pub=self.root/"pub";pub.mkdir()
        for name,b in fixed.items():
            p=pub/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
        base=pub/"orchestration";base.mkdir();(base/"run_publication182.py").write_bytes(raw)
        value=json.loads(prior)
        value["SYNTHETIC_NOT_APPROVAL"]=True
        value["orchestration_support"]=r.support_contract(H(raw))
        return pub,base,value
    def gate(self,pub,base,value):
        b=(json.dumps(value,sort_keys=True)+"\n").encode()
        (pub/"review/results.json").write_bytes(b)
        r.reviewed_launch(H(b),base,pub)
    def fake(self,name,chunks,rc=0,unknown=False,expired=False,launch_error=None):
        dest=self.root/name;proc=Proc(rc,unknown);chunks=copy.deepcopy(chunks)
        def read_pipe(fd,n):
            return chunks[fd].pop(0) if chunks[fd] else b""
        with contextlib.ExitStack() as stack:
            popen=stack.enter_context(patch.object(r.subprocess,"Popen",return_value=proc,side_effect=launch_error))
            kill=stack.enter_context(patch.object(r.os,"killpg"))
            stack.enter_context(patch.object(r.os,"set_blocking"))
            stack.enter_context(patch.object(r.os,"read",side_effect=read_pipe))
            stack.enter_context(patch.object(r.selectors,"DefaultSelector",Selector))
            if expired:stack.enter_context(patch.object(r.time,"monotonic",side_effect=[0,181,181]))
            result=r.run(r.command("a"*64),dest)
        self.assertEqual(popen.call_count,1)
        self.assertFalse(result["automatic_retry"])
        return result,proc,kill,dest,popen

    def test01_exact_old_functions_and_fixed_entry(self):
        old=ast.parse(read(CALL/"bundle/run_bounded181.py",
            "7a554de1397f90f0ef1c0abb068547c0d6f9bc67118d6df8d3ae28461175e4d9"))
        new=ast.parse(raw)
        for name in ("DigestStream","exclusive","run","stable"):
            a=next(n for n in old.body if getattr(n,"name",None)==name)
            b=next(n for n in new.body if getattr(n,"name",None)==name)
            self.assertEqual(ast.dump(a),ast.dump(b))
        self.assertEqual((r.LIMIT,r.DEADLINE),(2097152,180))
        argv=r.command("a"*64)
        self.assertEqual(argv,[str(r.PYTHON),"-I","-S","-B",str(r.PUBLICATION_BASE/"publish_worker182.py"),"--review-sha256","a"*64])
        for bad in (True,None,"","a"*63,"z"*64):
            with self.assertRaises(ValueError):r.command(bad)
        with patch.object(sys,"argv",["run_publication182.py","--review-sha256","a"*64]):
            with self.assertRaisesRegex(ValueError,"Main_fixed_Hub_runtime"):r.main()
        cmd=json.loads(read(S/"MAIN_PUBLICATION_COMMAND_V2.json"))
        self.assertEqual(H(read(T/"MAIN_PUBLICATION_COMMAND.json")),cmd["supersedes"]["sha256"])
        self.assertEqual(cmd["supervision"],r.support_contract(H(raw)))
        DETAILS["reused_functions"]="Four exact AST bodies from fixed accepted181 runner; no claimed real child/Linux test."
        DETAILS["implemented_bounds"]={"drain_seconds":180,"normal_wait_seconds":2,"owned_reap_seconds":5,
                                      "per_stream_bytes":2097152,"outer_Main_recommended_seconds":210}

    def test02_real_receipt_interface_forward_extension(self):
        pub,base,value=self.fixture()
        old=json.loads(prior)
        with self.assertRaisesRegex(ValueError,"exact_independent_supervisor_extension_required"):
            self.gate(pub,base,old)
        self.gate(pub,base,value)
        for key,bad in (("stream_limit_bytes",65536),("main_deadline_seconds",120),
                        ("automatic_retry",True),("owned_reap_grace_seconds",False),
                        ("script_sha256","0"*64)):
            v=copy.deepcopy(value);v["orchestration_support"][key]=bad
            with self.assertRaisesRegex(ValueError,"exact_independent_supervisor_extension_required"):
                self.gate(pub,base,v)
        for key,bad in (("reviewer_thread_id","01a1249e-d757-70c0-be6b-397eb15fa0ac"),
                        ("source_review_sha256","0"*64)):
            v=copy.deepcopy(value);v[key]=bad
            with self.assertRaises(ValueError):self.gate(pub,base,v)
        (base/"run_publication182.py").write_bytes(raw+b"\n# DRIFT\n")
        with self.assertRaisesRegex(ValueError,"exact_independent_supervisor_extension_required"):
            self.gate(pub,base,value)
        self.assertFalse((pub/"publication.json").exists())
        self.assertFalse((base/"runlogs").exists())
        DETAILS["interface"]="Oldr1 refused only for missing support; inherited typed combined fixture accepted all original publisher/source/package gates before intent. Wrong fields/ref/source refuse."

    def test03_digest_retained_bytes_and_unknown(self):
        d=r.DigestStream(4);d.add(b"1234",True)
        with self.assertRaisesRegex(ValueError,"bounded_log_overflow"):d.add(b"5",True)
        self.assertEqual(bytes(d.data),b"1234")
        self.assertEqual(d.info(),{"observed_bytes":5,"observed_sha256":H(b"12345")})
        result,proc,kill,dest,popen=self.fake("normal",{401:[b"synthetic-result"],402:[b"PRIVATE_SYNTHETIC"]})
        self.assertEqual(result["state"],"CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION")
        self.assertEqual(proc.waits,[2]);kill.assert_not_called()
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertEqual((dest/"stdout").read_bytes(),b"synthetic-result")
        self.assertNotIn("PRIVATE_SYNTHETIC",json.dumps(result))
        self.assertFalse((dest/"stderr").exists())
        for name in ("stdout","RETURN.json","LAUNCH_INTENT.json"):
            self.assertEqual((dest/name).stat().st_mode&0o777,0o600)
        before=(dest/"LAUNCH_INTENT.json").read_bytes()
        with patch.object(r.subprocess,"Popen") as spawn:
            with self.assertRaises(FileExistsError):r.run(r.command("a"*64),dest)
            spawn.assert_not_called()
        self.assertEqual((dest/"LAUNCH_INTENT.json").read_bytes(),before)
        result,proc,kill,dest,_=self.fake("nonzero",{401:[],402:[]},rc=2)
        self.assertEqual(result["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        DETAILS["result_semantics"]="Zero exit is child-returned only; nonzero is UNKNOWN. Create-only destination prevents repeat spawn. stderr never retained raw."

    def test04_overflow_deadline_and_owned_exit_unproven(self):
        for label,fd in (("out",401),("err",402)):
            chunks={401:[],402:[]};chunks[fd]=[b"x"*65536]*33
            result,proc,kill,dest,_=self.fake(label,chunks)
            self.assertEqual(result["state"],"UNKNOWN_RECONCILE_NO_RETRY")
            key="stdout" if fd==401 else "stderr"
            self.assertEqual(result[key]["observed_bytes"],33*65536)
            self.assertLessEqual(result["stored_stdout_bytes"],r.LIMIT)
            kill.assert_called_once_with(proc.pid,signal.SIGKILL)
            self.assertEqual(proc.waits,[5])
        result,proc,kill,dest,_=self.fake("deadline",{401:[b"x"],402:[]},expired=True)
        self.assertEqual(result["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        kill.assert_called_once_with(proc.pid,signal.SIGKILL)
        self.assertEqual(proc.waits,[5])
        result,proc,kill,dest,_=self.fake("exit-unproven",{401:[],402:[]},unknown=True)
        self.assertFalse(result["owned_child_exit_proven"])
        self.assertEqual(proc.waits,[2,5])
        self.assertEqual(result["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        result,proc,kill,dest,_=self.fake("spawn-error",{401:[],402:[]},
             launch_error=OSError("PRIVATE_LAUNCH_TEXT"))
        self.assertIsNone(result["returncode"])
        self.assertFalse(result["owned_child_exit_proven"])
        self.assertNotIn("PRIVATE_LAUNCH_TEXT",json.dumps(result))
        kill.assert_not_called()
        DETAILS["error_cases"]="stdout/stderr overflow,180s deadline, unproven exit, launch exception: UNKNOWN/no retry; only synthetic owned pid targeted."

    def test05_non_alias_stable_and_existing15_unchanged(self):
        p=self.root/"material";p.write_bytes(b"fixed")
        self.assertEqual(r.stable(p,5),b"fixed")
        link=self.root/"symlink";link.symlink_to(p)
        with self.assertRaises(ValueError):r.stable(link,10)
        hard=self.root/"hard";os.link(p,hard)
        with self.assertRaises(ValueError):r.stable(p,10)
        for name,b in fixed.items():self.assertEqual((F/name).read_bytes(),b)
        self.assertEqual(read(HERE.parent/"publication-review-r1/PUBLICATION_REVIEW.json"),prior)
        DETAILS["originals"]="Fixed15 and frozenr1 untouched; no task/nonce required or generated."

class Result(unittest.TextTestResult):
    rows=[]
    def addSuccess(self,t):
        super().addSuccess(t);self.rows.append({"test":t.id(),"status":"PASS"})
    def addFailure(self,t,e):
        super().addFailure(t,e);self.rows.append({"test":t.id(),"status":"FAIL"})
    def addError(self,t,e):
        super().addError(t,e);self.rows.append({"test":t.id(),"status":"ERROR"})

if __name__=="__main__":
    result=unittest.TextTestRunner(verbosity=2,resultclass=Result).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Review))
    changed=[p for p,row in PINS.items() if H(Path(p).read_bytes())!=row["sha256"]]
    body={"schema":"independent182_supervisor_affected_tests_v1","success":result.wasSuccessful() and not changed,
          "tests":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),
          "rows":result.rows,"details":DETAILS,"pins":PINS,"post_test_drift":changed,
          "external_effect_attempts":BLOCKED,"actual_children":0,"Hub":0,"Windows":0,"Provider":0,
          "production_writes":0,"author13_rerun":False,"original_source_package_publisher_tests_rerun":False}
    data=(json.dumps(body,sort_keys=True,indent=2)+"\n").encode()
    with (HERE/"RESULTS.json").open("xb") as f:f.write(data)
    print(json.dumps({"success":body["success"],"tests":result.testsRun,"errors":len(result.errors),
                      "failures":len(result.failures),"sha256":H(data)}))
    raise SystemExit(0 if body["success"] else 1)
