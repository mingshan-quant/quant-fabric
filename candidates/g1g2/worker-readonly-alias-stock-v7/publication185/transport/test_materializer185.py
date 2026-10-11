"""Actual-package185 materializer guards; all authority/activation fixtures are temporary."""
import ast
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
def audit(event,args):
    if event.startswith(("socket.","subprocess.","sqlite3.connect")) or event in ("os.system","os.fork","os.posix_spawn"):
        raise RuntimeError("NO_EXTERNAL_EFFECT")
    if event=="import" and str(args[0]).split(".")[0] in ("requests","httpx","hermes","openai","fastapi"):
        raise RuntimeError("NO_APPLICATION_IMPORT")
    if event=="open" and isinstance(args[0],(str,bytes)):
        path=Path(os.fsdecode(args[0]))
        if str(path).startswith("/opt/quant-fabric/"):raise RuntimeError("NO_PRODUCTION_READ")
        writing=any(c in (args[1] or "") for c in "wax+") or bool(args[2] & (os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR))
        if writing and not path.resolve().is_relative_to(HERE):raise RuntimeError("WRITE_OUTSIDE_TRANSPORT")
sys.addaudithook(audit)
def load(path):
    m=types.ModuleType("offline_"+path.stem);m.__file__=str(path)
    exec(compile(path.read_bytes(),str(path),"exec"),m.__dict__)
    return m
b=load(HERE/"prepare_transport185.py")
assembly=json.loads((HERE/"ASSEMBLY_REQUEST.json").read_bytes())
source_original=b.p.source_closure()
# Exact source bytes were verified above; repeated tests focus only on this transport delta.
b.p.source_closure=lambda:source_original
build=json.loads(Path(assembly["build_identity"]["path"]).read_bytes())

class Materializer(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="SYNTHETIC_NEVER_STAGE-",dir=HERE)
        self.root=Path(self.temp.name)
        self.ticket={"schema":"worker185_independent_package_review_v1",
            "verdict":"LIMITED_PACKAGE_GO","must_fix":[],
            "SYNTHETIC_FIXTURE_NEVER_AUTHORITY":True,
            "reviewer":{"thread_id":"01a12469-ab95-7950-b017-861ed7189976"},
            "package_identity":{"worker_version":build["worker_version"],
                "package":{"sha256":build["package_sha256"]},"raw_manifest":{"sha256":build["manifest_sha256"]},
                "worker_source":{"sha256":build["source_hash"]},"manifest_identity_hash":build["manifest_identity_hash"],
                "build_identity":{"sha256":b.BUILD_SHA},"frozen_inventory":{"sha256":b.ASSEMBLY_FREEZE_SHA}}}
        self.request={"assembly":assembly,"package_review":self.ref("SYNTHETIC_PACKAGE_REVIEW.json",self.ticket)}
        self.out=self.root/"bound"

    def tearDown(self):
        self.temp.cleanup()

    def ref(self,name,value):
        path=self.root/name
        raw=b.enc(value);path.write_bytes(raw)
        return {"path":str(path),"sha256":sha(raw)}

    def bind(self):
        b.publication(self.request,self.out)
        self.pub=b.load(self.out/"publication/publish_worker185.py")
        return self.out

    def exact_fixture(self):
        self.bind()
        ident=json.loads((self.out/"publication/RELEASE_IDENTITY.json").read_bytes())
        contract=json.loads((self.out/"publication/PUBLICATION_REVIEW_CONTRACT.json").read_bytes())
        review=dict(contract["required_fields"],reviewer_thread_id=self.pub.REVIEWER,SYNTHETIC_FIXTURE_NEVER_AUTHORITY=True)
        review.update(json.loads((self.out/"REVIEW_EXTENSION_CONTRACT.json").read_bytes()))
        review_ref=self.ref("SYNTHETIC_PUBLICATION_REVIEW.json",review)
        receipt=dict(ident,phase="PUBLISHED_PENDING_NATIVE_ACTIVATION",review_sha256=review_ref["sha256"],
            publisher_sha256=sha((self.out/"publication/publish_worker185.py").read_bytes()),
            preimage_package_sha256=self.pub.OLD["package_sha256"],preimage_manifest_sha256=self.pub.OLD["manifest_sha256"],
            SYNTHETIC_FIXTURE_NEVER_AUTHORITY=True)
        activation={"manifest_sha256":ident["manifest_sha256"],"SYNTHETIC_FIXTURE_NEVER_AUTHORITY":True,
            "worker":{"worker_version":ident["worker_version"],"package_hash":ident["package_sha256"],
                "runtime_source_hash":ident["source_hash"],"manifest_identity_hash":ident["manifest_identity_hash"],
                "runtime_instance_id":"0"*32,"worker_generation":"0"*32,
                "startup_owner":"task_scheduler_worker_host","canonical_authoritative":True,"identity_conflict":False}}
        request={"static_directory":str(self.out/"caller-static"),"task_id":"synthetic-never-stage",
                 "source":"synthetic-only-not-main",
                 "activation":self.ref("SYNTHETIC_ACTIVATION.json",activation),
                 "publication_review":review_ref,"publication_receipt":self.ref("SYNTHETIC_PUBLICATION.json",receipt)}
        return request

    def test01_actual136_package_inspection(self):
        r=b.assembly(assembly)
        self.assertEqual(r["member_count"],136)
        self.assertEqual(r["package_sha256"],"0c0ffdef3c148130f96c43ebeb41e438fb1384c931017e5e1cef8c7080c584cc")

    def test02_missing_package_review_no_output(self):
        with self.assertRaisesRegex(ValueError,"WAIT_ACTUAL_POPPER185_PACKAGE_REVIEW"):
            b.publication({"assembly":assembly,"package_review":None},self.out)
        self.assertFalse(self.out.exists())

    def test03_foreign_package_ticket_refused(self):
        self.ticket["package_identity"]["package"]["sha256"]="0"*64
        self.request["package_review"]=self.ref("SYNTHETIC_WRONG.json",self.ticket)
        with self.assertRaisesRegex(ValueError,"real_package_review_binding"):
            b.publication(self.request,self.out)
        self.assertFalse(self.out.exists())

    def test04_self_review_or_unqualified_ticket_refused(self):
        self.ticket["reviewer"]["thread_id"]="01a1249e-d757-70c0-be6b-397eb15fa0ac"
        with self.assertRaisesRegex(ValueError,"real_package_review_binding"):
            b.package_assertions(self.ticket,build)
        self.ticket["verdict"]="PENDING"
        with self.assertRaisesRegex(ValueError,"actual_package_GO_required"):
            b.package_assertions(self.ticket,build)

    def test05_whole_publication_and_static_closure(self):
        self.bind()
        self.pub.source_binding(self.out/"publication")
        self.pub.package_binding(self.out/"publication")
        manifest=json.loads((self.out/"MANIFEST.json").read_bytes())
        for row in manifest["files"]:
            raw=(self.out/row["path"]).read_bytes()
            self.assertEqual(len(raw),row["bytes"]);self.assertEqual(sha(raw),row["sha256"])
        self.assertFalse(any(p.name in ("INPUT.json","ACTIVATION.json","REVIEW.json","publication.json")
                             for p in self.out.rglob("*")))

    def test06_supervisor_requires_same_actual_review_extension(self):
        request=self.exact_fixture()
        pubdir=self.out/"publication"
        (pubdir/"review/results.json").write_bytes(Path(request["publication_review"]["path"]).read_bytes())
        sup=b.load(pubdir/"orchestration/run_publication185.py")
        sup.reviewed_launch(request["publication_review"]["sha256"],pubdir/"orchestration",pubdir)
        data=json.loads((pubdir/"review/results.json").read_bytes());del data["orchestration_support"]
        raw=b.enc(data);(pubdir/"review/results.json").write_bytes(raw)
        with self.assertRaisesRegex(ValueError,"exact_independent_supervisor_extension_required"):
            sup.reviewed_launch(sha(raw),pubdir/"orchestration",pubdir)

    def test07_exact_payload_static_full_FIXED_CONFIG(self):
        self.bind()
        caller=b.load(self.out/"caller-static/preflight185_once.py")
        ident=caller.pub.identity(self.out/"caller-static")
        payload=caller.payload(self.out/"caller-static",ident,"synthetic-never-stage")
        cfg=json.loads((self.out/"caller-static/source/FIXED_CONFIG.json").read_bytes())
        self.assertEqual(payload["params"],cfg["params_template"])
        self.assertNotIn("claim_id",payload);self.assertNotIn("lease_token",payload)

    def test08_late_complete_manifest_and_collector_generation(self):
        request=self.exact_fixture()
        output=self.out/"caller-static/actual-bound-r1"
        result=b.exact_caller(request,output)
        self.assertFalse(result["claim_created"])
        manifest=json.loads((output/"EXACT_CALLER_MANIFEST.json").read_bytes())
        indexed={r["path"]:r["sha256"] for r in manifest["files"]}
        for name in ("preflight/INPUT.json","preflight/ACTIVATION.json","preflight/REVIEW_CONTRACT.json",
                     "collect_preflight185.py","run_bounded185.py","publication.json"):
            self.assertEqual(indexed[name],sha((output/name).read_bytes()))
        caller=b.load(output/"preflight185_once.py")
        review=json.loads((output/"preflight/REVIEW_CONTRACT.json").read_bytes())["required_fields"]
        review.update(reviewer_thread_id=self.pub.REVIEWER,SYNTHETIC_FIXTURE_NEVER_AUTHORITY=True)
        raw=b.enc(review);(output/"preflight/REVIEW.json").write_bytes(raw)
        collector=b.load(output/"collect_preflight185.py")
        reader,cfg=collector.load_reader(output,caller,sha(raw))
        self.assertEqual(reader.GENERATION,"0"*32)
        self.assertEqual(reader.TASK,cfg["task_id"])
        self.assertEqual(reader.INPUT_SHA,sha((output/"preflight/INPUT.json").read_bytes()))
        self.assertEqual(reader.IDENTITY["worker_version"],"1.1.23.185")

    def test09_consumed184_activation_refuses_before_output(self):
        request=self.exact_fixture()
        actual=b.BASE/"ACTUAL_ACTIVATION.json"
        request["activation"]={"path":str(actual),"sha256":sha(actual.read_bytes())}
        output=self.out/"caller-static/actual-bound-r1"
        with self.assertRaisesRegex(ValueError,"actual185_activation:worker_version"):
            b.exact_caller(request,output)
        self.assertFalse(output.exists())

    def test10_claim_injection_refuses(self):
        request=self.exact_fixture();request["claim_id"]="NOT_A_CLAIM"
        output=self.out/"caller-static/actual-bound-r1"
        with self.assertRaisesRegex(ValueError,"actual_caller_request_fields"):
            b.exact_caller(request,output)
        self.assertFalse(output.exists())

    def test11_createonly_output_and_bad_pins(self):
        self.bind()
        with self.assertRaisesRegex(ValueError,"create_only_output"):
            b.publication(self.request,self.out)
        wrong=copy.deepcopy(assembly);wrong["manifest"]["sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"pin:"):
            b.assembly(wrong)

    def test12_source_wrongbytes_not_accepted(self):
        self.bind()
        path=self.out/"publication/source/DIAGNOSTIC_CONTRACT_FINAL.json"
        path.write_bytes(path.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"identity_mismatch:"):
            self.pub.source_binding(self.out/"publication")

    def test13_collector_matches_fixed_template_and_original_once(self):
        self.bind()
        self.assertEqual((self.out/"caller-static/collect_preflight185.py").read_bytes(),(HERE/"templates/collect_preflight185.py").read_bytes())
        self.assertEqual((self.out/"caller-static/reuse/d_once.py").read_bytes(),(b.BASE_STATIC/"reuse/d_once.py").read_bytes())

    def transaction_fixture(self):
        request=self.exact_fixture()
        root=self.out/"publication"
        (root/"review/results.json").write_bytes(Path(request["publication_review"]["path"]).read_bytes())
        engine=self.pub.load_engine(root)
        engine.PACKAGES=self.root/"SYNTHETIC_PACKAGES";engine.PACKAGES.mkdir()
        engine.STATE=self.root/"SYNTHETIC_STATE.json"
        engine.PUBLICATION_LOCK=self.root/"SYNTHETIC_PACKAGE.lock"
        engine.CONTROL_LOCK=self.root/"SYNTHETIC_CYCLE.lock"
        from datetime import datetime,timezone
        state={"timestamp":datetime.now(timezone.utc).isoformat(),"worker_version":"1.1.23.184",
            "current_task":None,"current_claim_id":None,"runtime_source_hash":self.pub.OLD["source_hash"],
            "package_hash":self.pub.OLD["package_sha256"],"manifest_identity_hash":self.pub.OLD["manifest_identity_hash"],
            "startup_owner":"task_scheduler_worker_host","runtime_instance_id":"SYNTHETIC_NOT_ISSUED",
            "worker_generation":"SYNTHETIC_NOT_ISSUED","canonical_authoritative":True,"identity_conflict":False}
        engine.STATE.write_bytes(b.enc({"workers":{"local-01":state}}))
        oldbuild=Path(assembly["package"]["path"]).parent.parent/"release184-preflight-diagnostic-v6-r1"
        for suffix in (".zip","_manifest.json"):
            (engine.PACKAGES/("local-worker-client_windows_v1"+suffix)).write_bytes(
                (oldbuild/("local-worker-client_windows_v1.1.23.184"+suffix)).read_bytes())
        return engine,request,root,state

    def test14_same_name_rejects_before_intent_even_same_bytes(self):
        engine,request,root,state=self.transaction_fixture()
        (engine.PACKAGES/"local-worker-client_windows_v1.1.23.185.zip").write_bytes(
            (root/"local-worker-client_windows_v1.1.23.185.zip").read_bytes())
        with self.assertRaisesRegex(ValueError,"version185_occupied_no_takeover"):
            engine.main(["--review-sha256",request["publication_review"]["sha256"]])
        self.assertFalse((root/"publication.json").exists())

    def test15_fresh_wrong_state_rejects_before_intent(self):
        engine,request,root,state=self.transaction_fixture()
        for key,value,code in (("current_task","SYNTHETIC_BUSY","worker_not_fresh_idle184"),
                               ("runtime_source_hash","0"*64,"worker184_identity_mismatch"),
                               ("manifest_identity_hash","0"*64,"canonical184_preimage_required")):
            engine.STATE.write_bytes(b.enc({"workers":{"local-01":dict(state,**{key:value})}}))
            with self.assertRaisesRegex(ValueError,code):
                engine.main(["--review-sha256",request["publication_review"]["sha256"]])
            self.assertFalse((root/"publication.json").exists())

    def test16_both_original_locks_contend_before_intent(self):
        import fcntl
        engine,request,root,state=self.transaction_fixture()
        for lock in (engine.PUBLICATION_LOCK,engine.CONTROL_LOCK):
            with lock.open("a") as held:
                fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with self.assertRaises(BlockingIOError):
                    engine.main(["--review-sha256",request["publication_review"]["sha256"]])
                fcntl.flock(held,fcntl.LOCK_UN)
            self.assertFalse((root/"publication.json").exists())

    def test17_mixed_pair_same_receipt_recovery_and_foreign_postimage_refusal(self):
        engine,request,root,state=self.transaction_fixture()
        target=engine.PACKAGES/"local-worker-client_windows_v1_manifest.json"
        actual_replace=os.replace
        def interrupt(source,destination):
            if Path(destination)==target:raise OSError("SYNTHETIC_MANIFEST_SWAP_INTERRUPTION")
            return actual_replace(source,destination)
        argv=["--review-sha256",request["publication_review"]["sha256"]]
        with mock.patch.object(engine.os,"replace",interrupt):
            with self.assertRaisesRegex(OSError,"SYNTHETIC_MANIFEST_SWAP_INTERRUPTION"):
                engine.main(argv)
        self.assertEqual(json.loads((root/"publication.json").read_bytes())["phase"],"MANIFEST_SWAP_INTENT")
        self.assertEqual(sha((engine.PACKAGES/"local-worker-client_windows_v1.zip").read_bytes()),build["package_sha256"])
        self.assertEqual(sha(target.read_bytes()),self.pub.OLD["manifest_sha256"])
        from contextlib import redirect_stdout
        with redirect_stdout(io.StringIO()):
            engine.main(argv)
            engine.main(argv)
        self.assertEqual(json.loads((root/"publication.json").read_bytes())["phase"],"PUBLISHED_PENDING_NATIVE_ACTIVATION")
        self.assertEqual(sha(target.read_bytes()),build["manifest_sha256"])
        target.write_bytes(b"SYNTHETIC_FOREIGN")
        with self.assertRaisesRegex(ValueError,"published_canonical_drift"):
            engine.main(argv)

if __name__=="__main__":
    parser=__import__("argparse").ArgumentParser();parser.add_argument("--attempt",type=int,required=True)
    args=parser.parse_args();out=HERE/("materializer-test-attempt-"+str(args.attempt));out.mkdir(exist_ok=False)
    stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Materializer))
    log=stream.getvalue();(out/"unittest.txt").write_text(log)
    report={"schema":"author185_actual_package_transport_tests_v1","tests_run":result.testsRun,
            "passed":result.testsRun-len(result.failures)-len(result.errors),"failures":len(result.failures),"errors":len(result.errors),
            "package":"ACTUAL_FIXED185_BYTES","review_and_activation_fixtures":"SYNTHETIC_TEMPORARY_DELETED_NEVER_AUTHORITY",
            "source_suite_rerun":False,"real_children":0,"Hub":0,"Windows":0,"Provider":0,"dispatch":0,
            "actual_INPUT_created":False,"old7523_rerun":False,"unittest_sha256":sha(log.encode()),
            "python":sys.version,"executable":sys.executable}
    (out/"RESULTS.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n");print(json.dumps(report))
    raise SystemExit(0 if result.wasSuccessful() else 1)
