"""Independent narrow recovery tests. Synthetic files only; no project service imports."""
import ast, hashlib, importlib.util, io, json, os
from pathlib import Path
import sys, tempfile, types, unittest
from unittest.mock import patch

SRC, ORIGINAL, OLDREVIEW, TRANSPORT = map(Path, sys.argv[1:5])
HERE = Path(__file__).resolve().parent
SHA = lambda b: hashlib.sha256(b).hexdigest()
manifest_raw = (SRC/"MANIFEST.json").read_bytes()
assert SHA(manifest_raw) == "f3f5e6a392df3ec03606c85aca067cd6cb40dd4ac0ea0a2866bcf1486fd2c450"
manifest = json.loads(manifest_raw)
for row in manifest["files"]:
    raw = (SRC/row["path"]).read_bytes()
    assert len(raw) == row["bytes"] and SHA(raw) == row["sha256"]
raw = (SRC/"recover_dryrun185_once.py").read_bytes()
assert SHA(raw) == "f2568fc1a83141b55efa7a8bcaa4981832f4e95233141b4cd0fa719b5ad2ed20"
m = types.ModuleType("independent_fixed_recovery")
m.__file__ = str(SRC/"recover_dryrun185_once.py")
exec(compile(raw, m.__file__, "exec"), m.__dict__)
def audit(event, args):
    if event.startswith("socket.") or event == "sqlite3.connect":
        raise RuntimeError("network_database_forbidden")
    if event == "open" and isinstance(args[0], (str, bytes)):
        name = os.fsdecode(args[0])
        if name.startswith("/opt/quant-fabric"):
            raise RuntimeError("production_read_forbidden")
    if event == "subprocess.Popen":
        argv = args[1]
        assert argv[0] == sys.executable and argv[1:5] == ["-I", "-S", "-B", "-c"]
sys.addaudithook(audit)
DETAILS = {}
class Checks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.home = self.base/"preintent-recovery-r1"; self.home.mkdir()
        self.dest = self.base/"runlogs/dryrun-recovery-1"
        (self.base/"runlogs/dryrun-1").mkdir(parents=True)
        for name in (*m.PINS, "collect_preflight185.py"):
            p = self.base/name; p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes((ORIGINAL/name).read_bytes())
        (self.base/"preflight/REVIEW.json").write_bytes(OLDREVIEW.read_bytes())
        old = json.loads(json.loads((TRANSPORT/"MAIN_DRYRUN_RETURN_READONLY.json").read_bytes())["stdout"])["record"]
        (self.base/"runlogs/dryrun-1/RETURN.json").write_bytes(m.encode(old))
        (self.base/"runlogs/dryrun-1/stdout").write_bytes(b"")
        for name in ("recover_dryrun185_once.py", *m.MATERIALS):
            (self.home/name).write_bytes((SRC/name).read_bytes())
        for key, value in (("BASE",self.base),("HOME",self.home),("DEST",self.dest)):
            p=patch.object(m,key,value);p.start();self.addCleanup(p.stop)
        p=patch.object(m,"trusted_directory",return_value=None);p.start();self.addCleanup(p.stop)
        self.review=json.loads((SRC/"REVIEW_CONTRACT.json").read_bytes())["required_exact"]
        self.review["recovery_path"]=str(self.dest)
        self.review["fixture_only_not_issued"]=True
        self.write_review()
        self.runner=m.load_runner()
        self.real_run=self.runner.run
        self.calls=0;self.outcome="known";self.mutate_intent={};self.mutate_result={}
        self.runner.run=self.fake_run
        p=patch.object(m,"load_runner",return_value=self.runner);p.start();self.addCleanup(p.stop)
        self.old={str(p.relative_to(self.base)):SHA(p.read_bytes()) for p in
                  [self.base/"runlogs/dryrun-1/RETURN.json",self.base/"preflight/INPUT.json",
                   self.base/"preflight/REVIEW.json",self.base/"preflight185_once.py"]}
    def write_review(self):
        raw=m.encode(self.review);(self.home/"RECOVERY_REVIEW.json").write_bytes(raw);self.review_sha=SHA(raw)
    def fake_run(self,argv,dest,deadline):
        self.calls+=1
        self.assertEqual(argv,[str(m.PYTHON),"-B",str(self.base/"preflight185_once.py"),"--mode","dryrun","--review-sha256",m.OLD_REVIEW])
        self.assertEqual(deadline,180);self.assertTrue((self.home/"RECOVERY_INTENT.json").exists())
        dest.mkdir()
        record={"state":"UNKNOWN_RECONCILE_NO_RETRY","returncode":1,"owned_child_exit_proven":True,
                "error_type":None,"failure_code":None,"automatic_retry":False,
                "stdout":{"observed_bytes":0,"observed_sha256":SHA(b"")},
                "stderr":{"observed_bytes":1532,"observed_sha256":m.TRACE},"stored_stdout_sha256":SHA(b"")}
        stdout=b""
        if self.outcome=="success":
            intent={"mode":"dryrun","task_id":m.TASK,"review_sha256":m.OLD_REVIEW,
                    "worker":{"generation":m.GENERATION},"input_sha256":m.PINS["preflight/INPUT.json"]}
            intent.update(self.mutate_intent)
            m.exclusive(self.base/"preflight/dryrun.intent.json",intent)
            (self.base/"preflight/dryrun.stdout").write_bytes(b"synthetic-accepted-dryrun")
            (self.base/"preflight/dryrun.stderr").write_bytes(b"")
            result={"state":"RETURNED_CONFIRMED","returncode":0,"mode":"dryrun","task_id":m.TASK,
                    "review_sha256":m.OLD_REVIEW,"commit_seq":None,"intent_sha256":SHA(m.encode(intent)),
                    "stdout_sha256":SHA(b"synthetic-accepted-dryrun"),"stderr_sha256":SHA(b"")}
            result.update(self.mutate_result)
            m.exclusive(self.base/"preflight/dryrun.result.json",result)
            stdout=m.encode(result)
            record.update(state="CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION",returncode=0,
                          stored_stdout_sha256=SHA(stdout),stdout={"observed_bytes":len(stdout),"observed_sha256":SHA(stdout)})
        if self.outcome=="unknown_exit":
            record["owned_child_exit_proven"]=False
        if self.outcome=="timeout":
            record.update(error_type="TimeoutError",failure_code="LOCAL_RUNNER_BOUNDED_FAILURE")
        (dest/"stdout").write_bytes(stdout);self.runner.exclusive(dest/"RETURN.json",record)
        return record
    def test_01_valid_known_refusal_once_old_preserved(self):
        r=m.recover(self.review_sha)
        self.assertEqual(r["state"],"CONFIRMED_PREINTENT_REFUSAL_RECOVERY_CONSUMED")
        m.recover(self.review_sha);self.assertEqual(self.calls,1)
        for name,digest in self.old.items():self.assertEqual(SHA((self.base/name).read_bytes()),digest)
        self.assertFalse((self.base/"preflight/ingest.intent.json").exists())
    def test_02_bad_binding_and_scope_no_child(self):
        for field,value in [("task_id","other"),("generation","0"*32),("phase","ingest"),
                            ("original_review_sha256","0"*64),("old_return_sha256","0"*64),
                            ("automatic_ingest",True),("Provider_authorized",True)]:
            original=self.review[field];self.review[field]=value;self.write_review()
            r=m.recover(self.review_sha);self.assertEqual(self.calls,0);self.assertFalse(r["recovery_intent_created"])
            self.review[field]=original
    def test_03_parent_fsync_failure_consumes_without_child(self):
        fsync=m.os.fsync;calls=[]
        def injected(fd):
            calls.append(fd)
            if len(calls)==2:raise OSError("synthetic parent fsync failure")
            return fsync(fd)
        with patch.object(m.os,"fsync",injected):r=m.recover(self.review_sha)
        self.assertTrue((self.home/"RECOVERY_INTENT.json").exists());self.assertEqual(self.calls,0)
        m.recover(self.review_sha);self.assertEqual(self.calls,0)
    def test_04_unproven_exit_stays_unknown(self):
        self.outcome="unknown_exit";r=m.recover(self.review_sha)
        self.assertEqual(r["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        self.assertEqual(r["diagnostic"]["classification"],"UNKNOWN_HASH_RETAINED")
    def test_05_timeout_matching_hash_stays_unknown(self):
        self.outcome="timeout";r=m.recover(self.review_sha)
        self.assertEqual(r["diagnostic"]["classification"],"UNKNOWN_HASH_RETAINED")
    def test_06_confirmed_result_and_original_ingest_contract(self):
        self.outcome="success";r=m.recover(self.review_sha)
        self.assertEqual(r["state"],"DRYRUN_RETURNED_CONFIRMED_NO_INGEST_AUTHORIZATION")
        self.assertFalse(r["ingest_authorized"]);self.assertEqual(self.calls,1)
        tree=ast.parse((ORIGINAL/"reuse/d_once.py").read_bytes())
        invoke=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="invoke")
        class StopBeforeDB(Exception):pass
        def snapshot(common):raise StopBeforeDB()
        namespace={"require_generation":lambda:None,"no_prior":lambda *args:None,
                   "BASE":self.base/"preflight","json":json,"need":m.need,"GENERATION":m.GENERATION,
                   "snapshot":snapshot}
        exec(compile(ast.Module(body=[invoke],type_ignores=[]),"<fixed-original-invoke>","exec"),namespace)
        common=types.SimpleNamespace(read=m.read,pinned=m.pinned)
        accepted=[]
        response={"accepted":lambda raw,dry:accepted.append((raw,dry))}
        with self.assertRaises(StopBeforeDB):namespace["invoke"](common,response,"ingest",m.OLD_REVIEW)
        self.assertEqual(accepted,[(b"synthetic-accepted-dryrun",True)])
        with self.assertRaisesRegex(ValueError,"same_review_dryrun_required"):
            namespace["invoke"](common,response,"ingest","0"*64)
        DETAILS["ingest_contract"]="Original prior-result/intent/streams consumed; response validator stubbed; stopped before fresh snapshot/DB/business. No ingest executed."
    def test_07_wrong_commit_refuses_confirmation(self):
        self.outcome="success";self.mutate_result={"commit_seq":123}
        r=m.recover(self.review_sha);self.assertEqual(r["state"],"UNKNOWN_RECONCILE_NO_RETRY")
    def test_08_wrong_generation_refuses_confirmation(self):
        self.outcome="success";self.mutate_intent={"worker":{"generation":"0"*32}}
        r=m.recover(self.review_sha);self.assertEqual(r["state"],"UNKNOWN_RECONCILE_NO_RETRY")
    def test_09_final_receipt_failure_consumed_unknown(self):
        exclusive=m.exclusive
        def injected(path,value):
            if path.name=="RECOVERY_RESULT.json":raise OSError("synthetic secret error")
            return exclusive(path,value)
        with patch.object(m,"exclusive",injected):r=m.recover(self.review_sha)
        self.assertEqual(r["state"],"UNKNOWN_RECONCILE_NO_RETRY")
        self.assertNotIn("synthetic secret",json.dumps(r))
        m.recover(self.review_sha);self.assertEqual(self.calls,1)
    def test_10_business_artifact_and_hardlink_refused(self):
        file=self.base/"preflight/ingest.intent.json";file.write_bytes(b"{}")
        m.recover(self.review_sha);self.assertEqual(self.calls,0)
        file.unlink()
        os.link(self.home/"OLD_FAILURE_TRACE.txt",self.home/"alias")
        m.recover(self.review_sha);self.assertEqual(self.calls,0)
    def test_11_real_runner_finite_local_child(self):
        record=self.real_run([sys.executable,"-I","-S","-B","-c",
                             "import sys;sys.stderr.write('independent-fixed-error');sys.exit(1)"],
                             self.base/"runlogs/synthetic-child",deadline=30)
        self.assertTrue(record["owned_child_exit_proven"]);self.assertEqual(record["returncode"],1)
        self.assertEqual(record["stderr"]["observed_sha256"],SHA(b"independent-fixed-error"))
        self.assertFalse((self.base/"runlogs/synthetic-child/stderr").exists())
        DETAILS["synthetic_child"]=record
    def test_12_duplicate_intent_race_no_child(self):
        exclusive=m.exclusive
        def injected(path,value):
            if path.name=="RECOVERY_INTENT.json":path.write_bytes(b"other-controller")
            return exclusive(path,value)
        with patch.object(m,"exclusive",injected):m.recover(self.review_sha)
        self.assertEqual(self.calls,0)
    def test_13_trusted_directory_checks_all_ancestors(self):
        raw=(SRC/"recover_dryrun185_once.py").read_bytes();tree=ast.parse(raw)
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="trusted_directory")
        ns={"stat":m.stat,"need":m.need}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),"<trusted-directory-only>","exec"),ns)
        root=types.SimpleNamespace(lstat=lambda:types.SimpleNamespace(st_mode=0o40755,st_uid=0))
        leaf=types.SimpleNamespace(parents=[root],lstat=lambda:types.SimpleNamespace(st_mode=0o40755,st_uid=0))
        ns["trusted_directory"](leaf)
        root.lstat=lambda:types.SimpleNamespace(st_mode=0o40777,st_uid=0)
        with self.assertRaisesRegex(ValueError,"UNTRUSTED_DIRECTORY"):ns["trusted_directory"](leaf)
    def test_14_clock_cleanup_and_fixed_arguments(self):
        with patch.object(m.sys,"platform","linux"),patch.object(m,"PYTHON",Path(sys.executable).resolve()), \
             patch.object(m,"__file__",str(self.home/"recover_dryrun185_once.py")), \
             patch.object(m.sys,"argv",["fixed","--recovery-review-sha256",self.review_sha]), \
             patch.object(m,"recover",side_effect=TimeoutError("fixed timeout")), \
             patch.object(m.signal,"signal",return_value=m.signal.SIG_DFL) as sig, \
             patch.object(m.signal,"setitimer") as timer,patch("sys.stdout",new_callable=io.StringIO) as out:
            self.assertEqual(m.main(),2)
            self.assertEqual(timer.call_args_list[0].args,(m.signal.ITIMER_REAL,200))
            self.assertEqual(timer.call_args_list[-1].args,(m.signal.ITIMER_REAL,0))
            self.assertEqual(json.loads(out.getvalue())["state"],"UNKNOWN_RECONCILE_NO_RETRY")

stream=io.StringIO()
result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Checks))
report={"tests":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),
        "output":stream.getvalue(),"details":DETAILS,"source_sha256":SHA(raw),
        "manifest_sha256":SHA(manifest_raw),"native_Hub_Windows_calls":0,"business_child_calls":0,
        "synthetic_review_never_issued":True,"source_files_modified":False}
print(json.dumps(report,indent=2))
raise SystemExit(not result.wasSuccessful())
