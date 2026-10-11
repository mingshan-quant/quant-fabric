"""Affected182 publisher review. Synthetic files/locks only; no Hub entry."""
import ast
import contextlib
import copy
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import importlib.util
import inspect
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[2]
TRANSPORT = WORK / "windows-adoption/host177-handoff/release181-preflight-preparation-r3/main-transport/caller-final-r1/collector-v4-candidate-r1/transport182-r1"
FROZEN = TRANSPORT / "publication-final"
BASE181 = WORK / "windows-adoption/host177-handoff/release181-preflight-preparation-r3"
OLDREVIEW = WORK / "windows-adoption-independent-review/claimed-preflight181-r3"
SUBSET_SHA = "02f52583f80262876f3dc347ffc80fd392d433686ad46a4eb1941c9bc0e70c7b"
H = lambda b: hashlib.sha256(b).hexdigest()
BLOCKED = []
DETAILS = {}
READS = {}


def audit(event, args):
    if event.startswith("socket.") or event in ("subprocess.Popen","os.system","os.exec",
        "os.posix_spawn","os.fork","sqlite3.connect","ctypes.dlopen"):
        BLOCKED.append(event)
        raise RuntimeError("review_effect_denied:" + event)
    if event == "open":
        name, mode, flags = args
        write = (isinstance(mode,str) and any(c in mode for c in "wax+")) or (
            isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
        if write and not isinstance(name,int) and not Path(name).absolute().is_relative_to(HERE):
            BLOCKED.append("write_outside_review")
            raise RuntimeError("review_write_denied")


sys.dont_write_bytecode = True
sys.addaudithook(audit)


def read(p, pin=None):
    b = p.read_bytes()
    assert pin is None or H(b) == pin, str(p)
    READS[str(p)] = {"bytes": len(b), "sha256": H(b)}
    return b


def load(p):
    spec = importlib.util.spec_from_file_location("synthetic_publisher182", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def normalized(c):
    return c.replace(co_filename="", co_firstlineno=0, co_linetable=b"",
        co_consts=tuple(normalized(v) if isinstance(v,types.CodeType) else v for v in c.co_consts))


SUBSET = json.loads(read(TRANSPORT/"PUBLICATION_SUBSET_MANIFEST.json",SUBSET_SHA))
assert SUBSET["file_count"] == len(SUBSET["files"]) == 15
assert SUBSET["total_bytes"] == sum(r["bytes"] for r in SUBSET["files"]) == 2295429
FIXED = {}
for row in SUBSET["files"]:
    raw = read(FROZEN/row["path"],row["sha256"])
    assert len(raw) == row["bytes"]
    assert hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest() == row["git_blob_sha1"]
    FIXED[row["path"]] = raw
OLDZIP = read(BASE181/"local-worker-client_windows_v1.1.23.181.zip",
    "b4a4af459252a17a7e77f0631370e9f4324ec431d4968e818b8d3d810b4d9b82")
REUSED = {}
for name, pin in (
    ("PUBLICATION_REVIEW.json","243399bbd278a5d9a9bedae32f18a96f40cd6b55813405357458b3ff400829af"),
    ("PUBLICATION_AST_CHECK.json","064d52291d540f642c354ee835b8e424a4a867812f46c2f4f9113334a9a3e708"),
    ("PUBLICATION_CHECKS.json","5e2754a24158d3f401e4400d37d7a51e0e651fea67029d23589abcef8f058af2"),
):
    REUSED[name] = {"sha256":H(read(OLDREVIEW/name,pin))}


class Review(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix=self._testMethodName+"-", dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = self.root/"release"
        self.base.mkdir()
        for name, raw in FIXED.items():
            p = self.base/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(raw)
        self.p = load(self.base/"publish_worker182.py")
        self.e = self.p.load_engine(self.base)
        self.original_lock_paths = (str(self.e.PUBLICATION_LOCK), str(self.e.CONTROL_LOCK))
        self.e.PACKAGES = self.root/"packages"
        self.e.PACKAGES.mkdir()
        self.e.STATE = self.root/"state.json"
        self.e.PUBLICATION_LOCK = self.root/"publication.lock"
        self.e.CONTROL_LOCK = self.root/"control.lock"
        self.z = self.e.PACKAGES/"local-worker-client_windows_v1.zip"
        self.m = self.e.PACKAGES/"local-worker-client_windows_v1_manifest.json"
        self.z.write_bytes(OLDZIP)
        self.m.write_bytes(FIXED["source/BASE181_MANIFEST.json"])
        self.state = {"timestamp":datetime.now(timezone.utc).isoformat(),"worker_version":"1.1.23.181",
            "runtime_source_hash":self.p.OLD["source_hash"],"package_hash":self.p.OLD["package_sha256"],
            "manifest_identity_hash":self.p.OLD["manifest_identity_hash"],
            "runtime_instance_id":"SYNTHETIC_181_NOT_ACTUAL","worker_generation":"SYNTHETIC_181_NOT_ACTUAL",
            "startup_owner":"task_scheduler_worker_host","canonical_authoritative":True,
            "identity_conflict":False,"current_task":None,"current_claim_id":None}
        self.write_state()
        contract = json.loads(FIXED["PUBLICATION_REVIEW_CONTRACT.json"])
        self.review = copy.deepcopy(contract["required_fields"])
        self.review.update(reviewer_thread_id=contract["reviewer_thread_id"],
                           SYNTHETIC_FIXTURE_NOT_APPROVAL=True)
        self.write_review()
        self.receipt = self.base/"publication.json"
        self.named = self.e.PACKAGES/"local-worker-client_windows_v1.1.23.182.zip"
    def write_state(self):
        self.e.STATE.write_text(json.dumps({"workers":{"local-01":self.state}}))
    def write_review(self):
        p = self.base/"review/results.json"
        p.write_text(json.dumps(self.review))
        self.rsha = H(p.read_bytes())
    def pair(self):
        return H(self.z.read_bytes()),H(self.m.read_bytes())
    def oldpair(self):
        return self.e.OLD_ZIP,self.e.OLD_MANIFEST
    def newpair(self):
        return self.e.NEW_ZIP,self.e.NEW_MANIFEST
    def call(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.e.main(["--review-sha256",self.rsha])
        return json.loads(self.receipt.read_bytes())
    def no_transaction(self):
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.named.exists())
        self.assertEqual(self.pair(),self.oldpair())

    def test01_actual_receipt_formats_and_literal_only_original_engine(self):
        bound = self.e.review_binding(self.rsha)
        self.assertEqual(bound["source_review_sha256"],
            "4d2c2278ae5e09092e09b4cd356826b48dfd1a53ffbdcdb6317db6b703e7acf6")
        package = json.loads(FIXED["review/package-results.json"])
        self.assertEqual(package["verdict"],"LIMITED_PACKAGE_GO")
        self.assertEqual(package["package_identity"]["worker_source"]["sha256"],self.e.NEW_SOURCE)
        tree = ast.parse(FIXED["reuse/publish_worker169.py"])
        replacements = {
          "main":{
            "local-worker-client_windows_v1.1.23.169.zip":"local-worker-client_windows_v1.1.23.182.zip",
            "local-worker-client_windows_v1.1.23.169_manifest.json":"local-worker-client_windows_v1.1.23.182_manifest.json",
            ".qf169-r1-next":".qf182-r1-next",
            "local-worker-client_windows_v1.zip.qf169-r1-next":"local-worker-client_windows_v1.zip.qf182-r1-next",
            "local-worker-client_windows_v1_manifest.json.qf169-r1-next":"local-worker-client_windows_v1_manifest.json.qf182-r1-next",
            "worker168-preimage.zip":"worker181-preimage.zip",
            "worker168-preimage-manifest.json":"worker181-preimage-manifest.json"},
          "fresh":{"1.1.23.168":"1.1.23.181","worker_not_fresh_idle168":"worker_not_fresh_idle181",
                   "worker168_identity_mismatch":"worker181_identity_mismatch"},
        }
        for fn in tree.body:
            if isinstance(fn,ast.FunctionDef) and fn.name in replacements:
                changes = replacements[fn.name]
                seen = dict.fromkeys(changes,0)
                for n in ast.walk(fn):
                    if isinstance(n,ast.Constant) and type(n.value) is str and n.value in changes:
                        original = n.value
                        n.value = changes[original]
                        seen[original] += 1
                self.assertTrue(all(n == 1 for n in seen.values()))
        expected = types.ModuleType("expected_original_full_module")
        expected.__file__ = str(self.base/"publish_worker182.py")
        exec(compile(tree,"original169_expected","exec"),expected.__dict__)
        for name in ("main","plain","occupied","sync_dir","save","copy_exact"):
            self.assertEqual(normalized(getattr(self.e,name).__code__),normalized(getattr(expected,name).__code__))
        old_fresh = inspect.getclosurevars(self.e.fresh).nonlocals["original_fresh"]
        self.assertEqual(normalized(old_fresh.__code__),normalized(expected.fresh.__code__))
        self.assertEqual(self.original_lock_paths,(
            "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/worker-publication.lock",
            "/run/lock/quant-fabric-canonical-control-cycle.lock"))
        with self.assertRaisesRegex(ValueError,"Main_fixed_Hub_staging_only"):
            self.p.main([])
        self.no_transaction()
        DETAILS["retained_engine"] = "Original169 transaction bytecode + exactly7 main literals; fresh exactly3 literals; plain/save/copy/fsync unchanged. Original170 unchanged bytes."
        DETAILS["source_and_package_formats"] = "Actual pinned Cloud v4 source schema and independent182 PACKAGE_REVIEW accepted without fabricated old181 structure."

    def test02_review_scope_nonauthor_and_wrong_receipts_refuse(self):
        base = copy.deepcopy(self.review)
        mutations = [
            ("reviewer_thread_id",self.p.AUTHOR),
            ("reviewer_thread_id","019e40ff-ce83-7791-9a83-5768cfa08586"),
            ("package_review_sha256","7a6a2ad7b6fdcc5b9ee194b157bc178b1d55070cc17a2e8a0b95d683bc590167"),
            ("source_review_sha256","d2f690390236386064736cc82bf731e802759dd066dbb3868f1aa9151ec8b523"),
            ("source_candidate_manifest_sha256","b626ccc1eafa7e10d09dd5ca3e259d06052b1cf651e186f80d3d0bf5d4ab85d7"),
            ("shared180_consumers_preserved_qualified",False),
            ("requires_full_D_or_first_adopt",True),
        ] + [(key,True) for key in self.p.FALSE_AUTHORITY]
        for key,value in mutations:
            self.review = {**base,key:value}
            self.write_review()
            with self.assertRaises(ValueError):
                self.call()
            self.no_transaction()
        self.review = base
        self.write_review()
        for name in ("review/source-results.json","review/package-results.json"):
            original = (self.base/name).read_bytes()
            (self.base/name).write_bytes(b"{}\n")
            with self.assertRaises(ValueError):
                self.call()
            self.no_transaction()
            (self.base/name).write_bytes(original)
        DETAILS["review_negative_variants"] = len(mutations)+2

    def test03_actual181_fresh_pair_cas_and182_occupancy(self):
        baseline = copy.deepcopy(self.state)
        changes = (
            {"worker_version":"1.1.23.180"},{"runtime_source_hash":"f"*64},
            {"package_hash":"f"*64},{"manifest_identity_hash":"f"*64},
            {"current_task":"SYNTHETIC_BUSY"},{"current_claim_id":"SYNTHETIC_CLAIM"},
            {"timestamp":(datetime.now(timezone.utc)-timedelta(seconds=121)).isoformat()},
            {"timestamp":(datetime.now(timezone.utc)+timedelta(seconds=10)).isoformat()},
            {"worker_generation":"CONFLICT"},{"canonical_authoritative":False},{"identity_conflict":True},
        )
        for change in changes:
            self.state = {**baseline,**change}
            self.write_state()
            with self.assertRaises(ValueError):
                self.call()
            self.no_transaction()
        self.state = baseline
        self.write_state()
        for name in ("local-worker-client_windows_v1.1.23.182.zip","foreign.qf182.stage"):
            p = self.e.PACKAGES/name
            p.write_bytes(FIXED["local-worker-client_windows_v1.1.23.182.zip"])
            with self.assertRaisesRegex(ValueError,"version182_occupied_no_takeover"):
                self.call()
            self.assertFalse(self.receipt.exists())
            self.assertEqual(self.pair(),self.oldpair())
            p.unlink()
        original = self.m.read_bytes()
        self.m.write_bytes(b"SYNTHETIC_FOREIGN_CANONICAL_MANIFEST")
        with self.assertRaisesRegex(ValueError,"canonical_preimage_drift"):
            self.call()
        self.assertFalse(self.receipt.exists())
        self.m.write_bytes(original)
        DETAILS["fresh_cas_negatives"] = {"state_variants":len(changes),"occupied_names":2,
                                        "canonical_pair_drift":1}

    def test04_both_real_scratch_locks_refuse_before_receipt(self):
        for p in (self.e.PUBLICATION_LOCK,self.e.CONTROL_LOCK):
            with p.open("a") as f:
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with self.assertRaises(BlockingIOError):
                    self.call()
                self.no_transaction()
        DETAILS["locks"] = "Both original nonblocking flock operations tested with actual contention in synthetic local files. No holder killed or bypassed."

    def test05_new182_interrupted_transaction_owned_recovery(self):
        real_sync = self.e.sync_dir
        fired = [False]
        def interrupted(path):
            if path == self.e.PACKAGES and self.pair() == (self.e.NEW_ZIP,self.e.OLD_MANIFEST) and not fired[0]:
                fired[0] = True
                raise OSError("SYNTHETIC_AFTER_ZIP_REPLACE_UNKNOWN")
            return real_sync(path)
        with patch.object(self.e,"sync_dir",side_effect=interrupted):
            with self.assertRaisesRegex(OSError,"SYNTHETIC_AFTER_ZIP_REPLACE_UNKNOWN"):
                self.call()
        self.assertEqual(json.loads(self.receipt.read_bytes())["phase"],"ZIP_SWAP_INTENT")
        original_receipt = self.receipt.read_bytes()
        partial = self.pair()
        original_review = copy.deepcopy(self.review)
        self.review["SYNTHETIC_FORWARD_REVIEW_CHANGE"] = True
        self.write_review()
        with self.assertRaisesRegex(ValueError,"original_transaction_identity_changed"):
            self.call()
        self.assertEqual(self.receipt.read_bytes(),original_receipt)
        self.assertEqual(self.pair(),partial)
        self.review = original_review
        self.write_review()
        self.state.update(runtime_instance_id="SYNTHETIC_OTHER",worker_generation="SYNTHETIC_OTHER")
        self.write_state()
        with self.assertRaisesRegex(ValueError,"generation_changed"):
            self.call()
        self.assertEqual(self.receipt.read_bytes(),original_receipt)
        self.assertEqual(self.pair(),partial)
        self.state.update(runtime_instance_id="SYNTHETIC_181_NOT_ACTUAL",worker_generation="SYNTHETIC_181_NOT_ACTUAL")
        self.write_state()
        unknown = json.loads(original_receipt)
        unknown["phase"] = "UNKNOWN"
        self.receipt.write_text(json.dumps(unknown))
        with self.assertRaisesRegex(ValueError,"unknown_transaction_phase"):
            self.call()
        self.assertEqual(self.pair(),partial)
        self.receipt.write_bytes(original_receipt)
        final = self.call()
        self.assertEqual(final["phase"],"PUBLISHED_PENDING_NATIVE_ACTIVATION")
        self.assertEqual(self.pair(),self.newpair())
        self.assertEqual(H((self.base/"worker181-preimage.zip").read_bytes()),self.e.OLD_ZIP)
        self.assertEqual(H((self.base/"worker181-preimage-manifest.json").read_bytes()),self.e.OLD_MANIFEST)
        final_raw = self.receipt.read_bytes()
        self.state.update(worker_version="1.1.23.182",current_task="SYNTHETIC_POSTPUBLICATION_TASK")
        self.write_state()
        self.call()
        self.assertEqual(self.receipt.read_bytes(),final_raw)
        self.assertEqual(self.named.stat().st_nlink,1)
        DETAILS["owned_recovery"] = {"initial_phase":"ZIP_SWAP_INTENT",
            "wrong_review":"REFUSED_NO_WRITE","changed_generation":"REFUSED_NO_WRITE",
            "unknown_phase":"REFUSED_NO_WRITE","same_original_transaction":"EXACT_FINAL_PAIR",
            "preimages":"EXACT181","final_reconcile":"RECEIPT_BYTE_IDENTICAL",
            "synthetic_receipt":final}
        DETAILS["not_retested"] = "Prior post-link and post-manifest fault cases reused by exact original169/170 and normalized transaction proof. No broader suite rerun."


class Results(unittest.TextTestResult):
    rows = []
    def addSuccess(self,test):
        super().addSuccess(test)
        self.rows.append({"test":test.id(),"status":"PASS"})
    def addFailure(self,test,err):
        super().addFailure(test,err)
        self.rows.append({"test":test.id(),"status":"FAIL"})
    def addError(self,test,err):
        super().addError(test,err)
        self.rows.append({"test":test.id(),"status":"ERROR"})


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2,resultclass=Results).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Review))
    changed = [str(p) for p,row in READS.items() if H(Path(p).read_bytes()) != row["sha256"]]
    body = {"schema":"independent182_publication_delta_tests_v1","success":result.wasSuccessful() and not changed,
        "tests":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),
        "rows":result.rows,"details":DETAILS,"reused_independent_proof":REUSED,
        "read_hashes":READS,"post_test_input_drift":changed,"blocked_effects":BLOCKED,
        "source_package_tests_rerun":False,"author_suite_rerun":False,
        "actual_Hub":False,"actual_Windows":False,"Provider":False,"production_write":False,
        "supervisor_runner_qualification":"NOT_PART_OF_FROZEN15_NOT_TESTED_HERE",
        "synthetic_fixtures_not_approval":True}
    raw = (json.dumps(body,sort_keys=True,indent=2)+"\n").encode()
    with (HERE/"RESULTS.json").open("xb") as f:
        f.write(raw)
    print(json.dumps({"success":body["success"],"tests":result.testsRun,
                      "failures":len(result.failures),"errors":len(result.errors),"sha256":H(raw)}))
    raise SystemExit(0 if body["success"] else 1)
