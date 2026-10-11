"""Offline bounded-supervisor deltas; fake owned child, no subprocess/network."""
import ast
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE=Path(__file__).resolve().parent
PUB=HERE.parent/"publication-final"
OLD=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/windows-adoption/host177-handoff/release181-preflight-preparation-r3/main-transport/caller-final-r1")/"bundle/run_bounded181.py"
ENC=lambda x:(json.dumps(x,sort_keys=True,indent=2)+"\n").encode()
def audit(event,args):
    if event.startswith(("socket.","subprocess.")) or event in {"os.system","os.fork","os.posix_spawn","sqlite3.connect"}:
        raise RuntimeError("NO_EXTERNAL_EFFECT:"+event)
    if event=="open" and isinstance(args[0],(str,bytes)):
        path=Path(os.fsdecode(args[0]))
        if str(path).startswith("/opt/quant-fabric/"):raise RuntimeError("NO_PRODUCTION_READ")
        mode,flags=args[1],args[2]
        writing=any(c in (mode or "") for c in "wax+") or bool(flags&(os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR))
        if writing and not path.resolve().is_relative_to(HERE):raise RuntimeError("NO_FOREIGN_WRITE")
sys.addaudithook(audit)
def load(path):
    m=types.ModuleType("test_"+path.stem);m.__file__=str(path)
    exec(compile(path.read_bytes(),str(path),"exec"),m.__dict__)
    return m
r=load(HERE/"run_publication182.py")

class Pipe:
    def __init__(self,fd):self.fd=fd;self.closed=False
    def fileno(self):return self.fd
    def close(self):self.closed=True
class Process:
    def __init__(self,rc=0,unknown=False):
        self.pid=918273;self.stdout=Pipe(101);self.stderr=Pipe(102)
        self.returncode=rc;self.unknown=unknown;self.waits=[]
    def wait(self,timeout):
        self.waits.append(timeout)
        if self.unknown:raise r.subprocess.TimeoutExpired("synthetic-only",timeout)
        return self.returncode
class Selector:
    def __init__(self):self.keys={}
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def register(self,pipe,events,label):self.keys[pipe.fd]=types.SimpleNamespace(fileobj=pipe,data=label)
    def get_map(self):return self.keys
    def select(self,timeout):return [(k,None) for k in list(self.keys.values())]
    def unregister(self,pipe):self.keys.pop(pipe.fd,None)

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=HERE,prefix="SYNTHETIC-")
        self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def run_fake(self,chunks=None,rc=0,launch_error=None,clock=None,unknown=False):
        chunks=chunks or {101:[b'{"phase":"PUBLISHED_PENDING_NATIVE_ACTIVATION"}'],102:[]}
        chunks={k:list(v) for k,v in chunks.items()}
        proc=Process(rc,unknown)
        def read(fd,n):return chunks[fd].pop(0) if chunks[fd] else b""
        with contextlib.ExitStack() as stack:
            popen=stack.enter_context(mock.patch.object(r.subprocess,"Popen",side_effect=launch_error,return_value=proc))
            kill=stack.enter_context(mock.patch.object(r.os,"killpg"))
            stack.enter_context(mock.patch.object(r.selectors,"DefaultSelector",Selector))
            stack.enter_context(mock.patch.object(r.os,"set_blocking"))
            stack.enter_context(mock.patch.object(r.os,"read",side_effect=read))
            if clock:stack.enter_context(mock.patch.object(r.time,"monotonic",side_effect=clock))
            result=r.run(r.command("a"*64),self.root/"once",r.DEADLINE)
        return result,proc,popen,kill

    def test_01_original_bounding_functions_exact_AST(self):
        old=ast.parse(OLD.read_bytes());new=ast.parse((HERE/"run_publication182.py").read_bytes())
        for name in ("DigestStream","exclusive","run","stable"):
            a=next(n for n in old.body if getattr(n,"name",None)==name)
            b=next(n for n in new.body if getattr(n,"name",None)==name)
            self.assertEqual(ast.dump(a,include_attributes=False),ast.dump(b,include_attributes=False))

    def test_02_fixed_publication_command_only_API_interpreter(self):
        argv=r.command("a"*64)
        self.assertEqual(argv,[str(r.PYTHON),"-I","-S","-B",str(r.PUBLICATION_BASE/"publish_worker182.py"),"--review-sha256","a"*64])
        self.assertEqual(r.DEADLINE,180);self.assertEqual(r.LIMIT,2*1024*1024)
        for bad in ("","x"*64,True,None,"a"*63):
            with self.subTest(bad=type(bad).__name__),self.assertRaises(ValueError):r.command(bad)

    def test_03_success_exact_stdout_stderr_hash_only(self):
        private=b"SYNTHETIC_PRIVATE_NOT_EXPORTED"
        result,proc,popen,kill=self.run_fake({101:[b'{"phase":"test"}'],102:[private]})
        self.assertEqual(result["state"],"CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION")
        self.assertEqual((self.root/"once/stdout").read_bytes(),b'{"phase":"test"}')
        self.assertEqual(result["stderr"]["observed_sha256"],r.sha(private))
        self.assertNotIn(private.decode(),json.dumps(result))
        self.assertEqual(proc.waits,[2]);kill.assert_not_called()
        self.assertEqual(popen.call_count,1)
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        for file in ("LAUNCH_INTENT.json","stdout","RETURN.json"):
            self.assertEqual((self.root/"once"/file).stat().st_mode&0o777,0o600)

    def test_04_nonzero_never_promoted(self):
        result,proc,popen,kill=self.run_fake(rc=1)
        self.assertEqual(result["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        self.assertEqual(result["returncode"],1);kill.assert_not_called()
        self.assertFalse(result["automatic_retry"])

    def test_05_createonly_refuses_second_launch(self):
        self.run_fake()
        before=(self.root/"once/LAUNCH_INTENT.json").read_bytes()
        with mock.patch.object(r.subprocess,"Popen") as p,self.assertRaises(FileExistsError):
            r.run(r.command("a"*64),self.root/"once")
        p.assert_not_called()
        self.assertEqual((self.root/"once/LAUNCH_INTENT.json").read_bytes(),before)

    def test_06_launch_failure_private_message_not_exported(self):
        result,proc,popen,kill=self.run_fake(launch_error=RuntimeError("SYNTHETIC_SECRET"))
        self.assertEqual(result["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        self.assertFalse(result["owned_child_exit_proven"])
        self.assertNotIn("SYNTHETIC_SECRET",json.dumps(result))
        self.assertTrue((self.root/"once/LAUNCH_INTENT.json").is_file());kill.assert_not_called()

    def test_07_stdout_overflow_detected_not_false_complete(self):
        result,proc,popen,kill=self.run_fake({101:[b"x"*65536]*33,102:[]})
        self.assertEqual(result["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        self.assertGreater(result["stdout"]["observed_bytes"],r.LIMIT)
        self.assertEqual(result["stored_stdout_bytes"],r.LIMIT)
        self.assertEqual(proc.waits,[5]);kill.assert_called_once_with(proc.pid,signal.SIGKILL)

    def test_08_stderr_overflow_no_raw_file(self):
        result,proc,popen,kill=self.run_fake({101:[],102:[b"s"*65536]*33})
        self.assertEqual(result["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        self.assertGreater(result["stderr"]["observed_bytes"],r.LIMIT)
        self.assertFalse((self.root/"once/stderr").exists())
        self.assertFalse(result["stderr_raw_exported"]);self.assertEqual(proc.waits,[5])

    def test_09_deadline_has_single_owned_reap_no_retry(self):
        calls=[0]
        def clock():
            calls[0]+=1
            return 0 if calls[0]<=3 else 181
        result,proc,popen,kill=self.run_fake({101:[b"x"]*8,102:[b"y"]*8},clock=clock)
        self.assertEqual(result["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        self.assertEqual(proc.waits,[5]);self.assertEqual(popen.call_count,1)
        kill.assert_called_once_with(proc.pid,signal.SIGKILL)

    def test_10_unknown_exit_retained(self):
        result,proc,popen,kill=self.run_fake(unknown=True)
        self.assertFalse(result["owned_child_exit_proven"])
        self.assertEqual(result["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        self.assertEqual(proc.waits,[2,5]);self.assertEqual(popen.call_count,1)

    def review_fixture(self):
        publication=self.root/"publication";shutil.copytree(PUB,publication)
        base=publication/"orchestration";base.mkdir()
        shutil.copyfile(HERE/"run_publication182.py",base/"run_publication182.py")
        value=json.loads((publication/"PUBLICATION_REVIEW_CONTRACT.json").read_bytes())["required_fields"]
        value.update(reviewer_thread_id="01a12469-ab95-7950-b017-861ed7189976",synthetic_test_only=True,
                     orchestration_support=r.support_contract(r.sha((base/"run_publication182.py").read_bytes())))
        return base,publication,value

    def test_11_actual_original_publisher_gate_plus_support_binding(self):
        base,pub,value=self.review_fixture()
        raw=ENC(value);(pub/"review/results.json").write_bytes(raw)
        r.reviewed_launch(r.sha(raw),base,pub)
        self.assertFalse((base/"runlogs").exists())
        self.assertFalse((pub/"publication.json").exists())

    def test_12_missing_support_wrong_limits_or_self_author_refused(self):
        base,pub,value=self.review_fixture()
        variants=[]
        missing=copy.deepcopy(value);del missing["orchestration_support"];variants.append(missing)
        for key,val in (("main_deadline_seconds",120),("stream_limit_bytes",65536),("automatic_retry",True),
                        ("script_sha256","0"*64),("owned_reap_grace_seconds",False)):
            v=copy.deepcopy(value);v["orchestration_support"][key]=val;variants.append(v)
        v=copy.deepcopy(value);v["reviewer_thread_id"]="01a1249e-d757-70c0-be6b-397eb15fa0ac";variants.append(v)
        v=copy.deepcopy(value);v["source_review_sha256"]="0"*64;variants.append(v)
        for v in variants:
            raw=ENC(v);(pub/"review/results.json").write_bytes(raw)
            with self.assertRaises(ValueError):r.reviewed_launch(r.sha(raw),base,pub)
        self.assertFalse((base/"runlogs").exists());self.assertFalse((pub/"publication.json").exists())

    def test_13_original_subset15_unchanged(self):
        path=HERE.parent/"PUBLICATION_SUBSET_MANIFEST.json"
        self.assertEqual(r.sha(path.read_bytes()),r.SUBSET_SHA)
        rows=json.loads(path.read_bytes())["files"];self.assertEqual(len(rows),15)
        for row in rows:
            raw=(PUB/row["path"]).read_bytes()
            self.assertEqual(len(raw),row["bytes"]);self.assertEqual(r.sha(raw),row["sha256"])

if __name__=="__main__":
    print(json.dumps({"scope":"AUTHOR_SUPERVISOR_OFFLINE","runtime":sys.version,"machine":os.uname().machine,
      "actual_children":0,"Hub":0,"Windows":0,"Provider":0,"production_writes":0,"fixtures":"synthetic only"}))
    unittest.main(verbosity=2)
