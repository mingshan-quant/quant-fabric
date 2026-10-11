"""Affected185 transport/consumer tests, synthetic wire only; no production actions."""
import argparse
import ast
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
COMPONENT = HERE/"candidate-r1"
BASE = HERE.parent/"transport184-r1"
CLOUD = next(p for p in HERE.parents if p.name == "r10-r2-business-continuation-20261010")/"deterministic-grant-intake-20261011/cloud-d-readonly-alias-stock-v7-r1"
SECRET = "SYNTHETIC_PRIVATE_NOT_REAL"
sha = lambda raw: hashlib.sha256(raw).hexdigest()

def audit(event,args):
    if event.startswith(("socket.","subprocess.","sqlite3.connect")) or event in ("os.system","os.fork","os.posix_spawn"):
        raise RuntimeError("NO_EXTERNAL_EFFECT")
    if event=="import" and str(args[0]).split(".")[0] in ("requests","httpx","hermes","openai","fastapi"):
        raise RuntimeError("NO_APPLICATION_IMPORT")
    if event=="open" and isinstance(args[0],(str,bytes)):
        path=Path(os.fsdecode(args[0]))
        if str(path).startswith("/opt/quant-fabric/"):
            raise RuntimeError("NO_PRODUCTION_READ")
        writing=any(c in (args[1] or "") for c in "wax+") or bool(args[2] & (os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR))
        if writing and not path.resolve().is_relative_to(HERE):
            raise RuntimeError("WRITE_OUTSIDE_CANDIDATE")
sys.addaudithook(audit)

def load(path):
    module=types.ModuleType("offline_"+path.stem)
    module.__file__=str(path)
    exec(compile(path.read_bytes(),str(path),"exec"),module.__dict__)
    return module

m=load(COMPONENT/"collect_preflight185.py")
old=load(BASE/"bound-r1/caller-static/collect_preflight184.py")
prep=load(HERE/"prepare_components185.py")
pub=load(COMPONENT/"publish_worker185.py")
sup=load(COMPONENT/"run_publication185.py")
runner=load(COMPONENT/"run_bounded185.py")
outer=load(HERE/"outer_launch185.py")
contract=m.fixed_diagnostic_contract()
old_contract=old.fixed_diagnostic_contract()
install=json.loads((COMPONENT/"source/INSTALL_DELTA.json").read_bytes())
NATIVE_SHA=next(r["sha256"] for r in contract["producer_source_pins"] if "native_pages" in r["install_path"])
base_test_path=HERE.parent/"transport183-preparation-r1/test_v5_consumer.py"
base_test_raw=base_test_path.read_bytes()
need_names={"child","process","parent","details"}
tree=ast.parse(base_test_raw)
helpers=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in need_names]
case=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="Affected")
selected={1,3,4,5,6,7,8,9,10}
case.body=[n for n in case.body if isinstance(n,ast.FunctionDef) and
           (n.name in ("accepted","refused") or n.name.startswith("test_") and int(n.name.split("_")[1]) in selected)]
changes={
    "runtime/qf_d_project_native_pages_diagnostic_v5.py":"runtime/qf_d_project_native_pages_diagnostic_v7.py",
    "^fixed_v5_diagnostic_contract_identity$":"^fixed_v7_diagnostic_contract_identity$",
    "readonly_native_directory_stream_OTHER_NATIVE_ERROR":"native_object_NON_DIRECTORY_links_MULTIPLE_FORBIDDEN"}
for node in ast.walk(case):
    if isinstance(node,ast.Constant) and type(node.value) is str and node.value in changes:
        node.value=changes[node.value]
    elif isinstance(node,ast.Constant) and type(node.value) is int and node.value==14:
        node.value=13
case.name="ReusedAffectedConsumer"
exec(compile(ast.Module(body=helpers+[case],type_ignores=[]),str(base_test_path)+"#selected-forward","exec"),globals())

def functions(path):
    return {n.name:ast.dump(n) for n in ast.parse(path.read_bytes()).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}

class Forward185(unittest.TestCase):
    def test_01_all13_alias_clauses_do_not_claim_which_happened184(self):
        added=set(contract["native"]["NATIVE_FAILURE_CODES"])-set(old_contract["native"]["NATIVE_FAILURE_CODES"])
        self.assertEqual(len(added),13)
        for code in added:
            value=parent(process(child(predicate=code),root_ordinal=10))
            out=m.facts(details(value))
            self.assertEqual(out["D_preflight_failure"],value)
            self.assertFalse(out["collector_projection"]["D_preflight_failure"]["native_execution_proven"])
            self.assertNotIn("all_roots_complete",json.dumps(out))

    def test_02_actual184_safe_original_retained(self):
        result=prep.baseline()
        self.assertEqual(result["commits"],[7520,7522,7523])
        self.assertEqual(result["clause"],"native_object_NON_DIRECTORY_links_MULTIPLE_FORBIDDEN")
        self.assertFalse(result["old_task_retry_authorized"])
        self.assertFalse(result["private_result_read"])

    def test_03_actual184_old_wire_is_not_new_v7_result(self):
        path=BASE/"actual-diagnostic-r1/SAFE_RESULT.json"
        safe=json.loads(path.read_bytes())
        record=next(r for r in safe["records"] if r["commit_seq"]==7523 and "D_preflight_failure" in r["projection"].get("details",{}))
        value=record["projection"]["details"]
        out=m.facts(value)
        self.assertNotIn("D_preflight_failure",out)
        self.assertEqual(out["collector_projection"]["D_preflight_failure"]["failure_code"],"PROCESS_FIXED_SOURCE")
        self.assertEqual(sha(path.read_bytes()),prep.SAFE184_SHA)

    def test_04_exact_collector_diff(self):
        self.assertEqual((HERE/"templates/collect_preflight185.py").read_bytes(),(COMPONENT/"collect_preflight185.py").read_bytes())

    def test_05_source_review_and_dispatch_contract_actual(self):
        review=json.loads((COMPONENT/"review/source-results.json").read_bytes())
        self.assertIn(sha((COMPONENT/"source/DIAGNOSTIC_CONTRACT_FINAL.json").read_bytes()),{r["sha256"] for r in review["evidence"]})
        self.assertIn(sha((COMPONENT/"source/INSTALL_DELTA.json").read_bytes()),{r["sha256"] for r in review["evidence"]})
        self.assertEqual(len(contract["producer_source_pins"]),4)
        self.assertEqual(contract["worker_insertion_sha256"],install["insertion"]["sha256"])
        self.assertEqual(contract["caller_contract"]["D_project_observer_mode_source_sha256"],install["new_members"][0]["sha256"])
        self.assertEqual(contract["caller_contract"]["params"]["D_source_preflight"],"original_ft2026_8_claimed_source_preflight_v7_shared180")

    def test_06_actual184_preimage_only_not185_identity(self):
        old_identity=json.loads((BASE/"bound-r1/publication/RELEASE_IDENTITY.json").read_bytes())
        self.assertEqual(pub.OLD,{k:old_identity[k] for k in pub.OLD})
        for key in ("BUILD_SHA","FIXED_CONFIG_SHA","PACKAGE_GO_SHA","PACKAGE_REVIEW_SCHEMA","PACKAGE_REVIEW_ASSERTIONS"):
            self.assertIsNone(getattr(pub,key))
        with self.assertRaisesRegex(ValueError,"WAIT_ACTUAL185_PACKAGE_AND_REVIEW"):
            pub.identity(COMPONENT)

    def test_07_unbound_caller_and_binder_refuse(self):
        for name in ("preflight185_once.py","bind_actual_input185.py"):
            with self.assertRaisesRegex(ValueError,"WAIT_ACTUAL185_PUBLISHER_BINDING"):
                load(COMPONENT/name)
        with self.assertRaisesRegex(ValueError,"WAIT_ACTUAL185_PACKAGE_REVIEW_SCHEMA"):
            pub.package_binding(COMPONENT)

    def test_08_consumed184_generation_refused_before_INPUT(self):
        tree=ast.parse((COMPONENT/"preflight185_once.py").read_bytes())
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="activation_generation")
        ns={"need":pub.need,"re":__import__("re")}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),"selected_activation","exec"),ns)
        ident={"worker_version":"SYNTHETIC185","package_sha256":"SYNTHETIC","source_hash":"SYNTHETIC",
               "manifest_identity_hash":"SYNTHETIC","manifest_sha256":"SYNTHETIC"}
        worker={"worker_version":ident["worker_version"],"package_hash":"SYNTHETIC","runtime_source_hash":"SYNTHETIC",
                "manifest_identity_hash":"SYNTHETIC","runtime_instance_id":"a05a6480e8d64275a63e9d6dcb55203f"}
        with self.assertRaisesRegex(ValueError,"actual_new185_generation_required"):
            ns["activation_generation"]({"worker":worker},ident)

    def test_09_original_once_and_reader_dependencies_byte_identical(self):
        for name in prep.REUSE:
            self.assertEqual((COMPONENT/name).read_bytes(),(prep.BASE_STATIC/name).read_bytes(),name)
        self.assertEqual(pub.ENGINE_SHA,sha((COMPONENT/"reuse/publish_worker169.py").read_bytes()))
        self.assertEqual(pub.ADAPTER_SHA,sha((COMPONENT/"reuse/publish_worker170.py").read_bytes()))

    def test_10_bounded_supervision_and_raw_custody_unchanged(self):
        for before,after in ((BASE/"bound-r1/publication/orchestration/run_publication184.py",COMPONENT/"run_publication185.py"),
                             (BASE/"bound-r1/caller-static/run_bounded184.py",COMPONENT/"run_bounded185.py")):
            a,b=functions(before),functions(after)
            for name in ("DigestStream","exclusive","run","stable"):
                self.assertEqual(a[name],b[name],name)
        a,b=functions(Path(old.__file__)),functions(Path(m.__file__))
        self.assertEqual(a["ResultArchive"],b["ResultArchive"])
        self.assertEqual(sup.DEADLINE,180);self.assertEqual(sup.LIMIT,2097152)

    def test_11_systemd_no_block_exact_inner_argv(self):
        review="a"*64
        for phase in ("publication","dryrun","ingest"):
            argv=outer.command("qf185-fixture-never-launch",phase,review)
            self.assertEqual(argv.count("--no-block"),1)
            self.assertIn("--property=Restart=no",argv)
            self.assertIn("--property=TimeoutStartSec=210",argv)
            self.assertIn("--property=UMask=0077",argv)
            self.assertNotIn("--wait",argv);self.assertNotIn("--pipe",argv)
            self.assertFalse(any("LimitFSIZE" in part for part in argv))
            expected = ([outer.PYTHON,"-I","-S","-B",str(outer.HUB/"orchestration/run_publication185.py"),
                         "--review-sha256",review] if phase=="publication" else
                        [outer.PYTHON,"-B",str(outer.HUB/"run_bounded185.py"),phase,"--attempt","1",
                         "--review-sha256",review])
            self.assertEqual(argv[8:],expected)
            inner = sup.command(review) if phase == "publication" else runner.command(phase,review)
            self.assertTrue(inner[4].endswith("publish_worker185.py") if phase == "publication"
                            else inner[2].endswith("preflight185_once.py"))

    def test_12_outer_ambiguous_launch_is_reconcile_not_retry(self):
        plan=outer.plan("qf185-fixture-never-launch","ingest","a"*64)
        self.assertEqual(plan["launch_exit0"],"ASYNCHRONOUS_SUBMISSION_ONLY_NOT_BUSINESS_SUCCESS")
        self.assertIn("O_EXCL",plan["precondition"])
        self.assertFalse(plan["automatic_retry"]);self.assertFalse(plan["unit_change_to_evade_intent"])
        for unit in ("qf184-old","qf185-;cmd","qf185-../x"):
            with self.assertRaisesRegex(ValueError,"actual_planned_unit_required"):
                outer.command(unit,"ingest","a"*64)
        with self.assertRaisesRegex(ValueError,"actual_review_sha_required"):
            outer.command("qf185-fixture","ingest",None)

    def test_13_source_hash_mismatch_refused_without_text_export(self):
        with mock.patch.object(m,"read_small",return_value=(COMPONENT/"source/DIAGNOSTIC_CONTRACT_FINAL.json").read_bytes()+b" "):
            with self.assertRaisesRegex(ValueError,"fixed_v7_diagnostic_contract_identity"):
                m.facts({})

    def test_14_materialization_createonly_and_escape(self):
        with self.assertRaisesRegex(ValueError,"create_only_output"):
            prep.prepare(COMPONENT)
        with self.assertRaisesRegex(ValueError,"own_new_output"):
            prep.prepare(HERE.parent/"NOT_ALLOWED")

    def test_15_no_actual_authority_or_future_input_materialized(self):
        names={p.name for p in COMPONENT.rglob("*") if p.is_file()}
        for name in ("INPUT.json","ACTIVATION.json","REVIEW.json","publication.json","RELEASE_IDENTITY.json","FIXED_CONFIG.json"):
            self.assertNotIn(name,names)
        state=json.loads((COMPONENT/"PREPARATION_STATE.json").read_bytes())
        self.assertFalse(state["production_allowed"])
        self.assertEqual(state["old184_outcome"],"FAILED_7523_CONSUMED")

    def test_16_candidate_inventory_exact(self):
        manifest=json.loads((COMPONENT/"MANIFEST.json").read_bytes())
        self.assertEqual(manifest["file_count"],len(manifest["files"]))
        for row in manifest["files"]:
            raw=(COMPONENT/row["path"]).read_bytes()
            self.assertEqual(len(raw),row["bytes"]);self.assertEqual(sha(raw),row["sha256"])


    def test_17_stock_missing_null_empty_and_complete(self):
        self.assertNotIn("readonly_alias_stock_inventory",m.facts({"all11_page_observation":{}})["all11_page_observation"])
        for value in (None,{}):
            out=m.facts({"all11_page_observation":{"readonly_alias_stock_inventory":value}})
            self.assertEqual(out["all11_page_observation"]["readonly_alias_stock_inventory"],value)
        stock={"schema":"readonly_native_alias_stock_inventory_v1","allocated_lower_bound_bytes":112,
               "allocated_namespace_upper_bound_bytes":336,"unique_object_count":13,
               "namespace_occurrence_count":15,"multiple_link_object_count":1,
               "external_alias_namespace_coverage":"UNOBSERVED","physical_write_ownership_proven":False,
               "all_writer_fence_proven":False,"admission_issued":False,"execution_eligible":False}
        out=m.facts({"all11_page_observation":{"readonly_alias_stock_inventory":stock}})
        self.assertEqual(out["all11_page_observation"]["readonly_alias_stock_inventory"],stock)

    def test_18_stock_unknown_or_private_data_hash_only(self):
        base={"schema":"readonly_native_alias_stock_inventory_v1","allocated_lower_bound_bytes":112,
               "allocated_namespace_upper_bound_bytes":336,"unique_object_count":13,
               "namespace_occurrence_count":15,"multiple_link_object_count":1,
               "external_alias_namespace_coverage":"UNOBSERVED","physical_write_ownership_proven":False,
               "all_writer_fence_proven":False,"admission_issued":False,"execution_eligible":False}
        for key,bad in (("allocated_lower_bound_bytes",None),("unique_object_count",True),
                        ("execution_eligible",True),("external_alias_namespace_coverage",SECRET),
                        ("allocated_lower_bound_bytes",-1),("allocated_namespace_upper_bound_bytes",2**63),
                        ("schema",SECRET),("unexpected_path",SECRET)):
            value=dict(base,**{key:bad})
            out=m.facts({"all11_page_observation":{"readonly_alias_stock_inventory":value}})
            sample=out["all11_page_observation"]
            self.assertNotIn("readonly_alias_stock_inventory",sample)
            self.assertEqual(sample["collector_projection"]["readonly_alias_stock_inventory"]["status"],
                             "FIXED_V7_STOCK_SCHEMA_REJECTED")
            self.assertNotIn(SECRET,json.dumps(out))


    def test_19_actual_union_enum_matches_fourth_producer(self):
        tree=ast.parse((CLOUD/"runtime/qf_d_project_native_pages_diagnostic_v7.py").read_bytes())
        node=next(n for n in tree.body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
                  and n.targets[0].id=="NATIVE_FAILURE_CODES")
        self.assertIsInstance(node.value,ast.BinOp)
        self.assertEqual(ast.unparse(node.value.left),"alias_stock.CODES")
        helper=ast.parse((CLOUD/"runtime/qf_d_readonly_alias_inventory_v1.py").read_bytes())
        codes=next(n.value for n in helper.body if isinstance(n,ast.Assign) and
                   isinstance(n.targets[0],ast.Name) and n.targets[0].id=="CODES")
        actual=set(ast.literal_eval(node.value.right.args[0])) | set(ast.literal_eval(codes.args[0]))
        self.assertEqual(actual,set(contract["native"]["NATIVE_FAILURE_CODES"]))
        for code in actual:
            value=parent(process(child(predicate=code)))
            self.assertEqual(m.facts(details(value))["D_preflight_failure"],value)

    def test_20_original_projection_reversal_and_bounds(self):
        before=functions(Path(old.__file__))
        after=functions(Path(m.__file__))
        for name in ("ResultArchive","read_small","scalar","diagnostic","present_object",
                     "diagnostic_size","fixed_enum","wire_need"):
            self.assertEqual(before[name],after[name],name)
        tree=ast.parse(Path(m.__file__).read_bytes())
        facts=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="facts")
        removed=0
        for node in ast.walk(facts):
            if isinstance(node,ast.If):
                for stmt in list(node.body):
                    if isinstance(stmt,ast.Expr) and isinstance(stmt.value,ast.Call) and isinstance(stmt.value.func,ast.Name) and stmt.value.func.id=="present_alias_stock":
                        self.assertEqual(ast.unparse(stmt),"present_alias_stock(sample, out['all11_page_observation'])")
                        node.body.remove(stmt);removed+=1
        self.assertEqual(removed,1)
        self.assertEqual(ast.dump(facts),before["facts"])
        self.assertEqual(m.PARENT_DIAGNOSTIC_BYTES,8192)
        self.assertEqual(m.CHILD_DIAGNOSTIC_BYTES,4096)
        self.assertEqual(m.READER_SHA,old.READER_SHA)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--attempt",type=int,required=True)
    args=parser.parse_args()
    out=HERE/("test-attempt-"+str(args.attempt));out.mkdir(exist_ok=False)
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(ReusedAffectedConsumer),
                             unittest.defaultTestLoader.loadTestsFromTestCase(Forward185)])
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    log=stream.getvalue()
    (out/"unittest.txt").write_text(log)
    report={"schema":"author185_affected_transport_consumer_results_v1",
            "tests_run":result.testsRun,"passed":result.testsRun-len(result.failures)-len(result.errors),
            "failures":len(result.failures),"errors":len(result.errors),
            "reused_wire_cases":9,"new_affected_cases":20,"new_finite_codes":13,
            "source_suite_rerun":False,"native_child":0,"Hub":0,"Windows":0,"Provider":0,"dispatch":0,
            "original184_7523_retried":False,"actual_INPUT_created":False,
            "qualification":"AUTHOR_PREPACKAGE_COMPONENTS_ONLY_NOT_REVIEW",
            "python":sys.version,"executable":sys.executable,"machine":list(os.uname()),
            "unittest_sha256":sha(log.encode()),"reused_test_source_sha256":sha(base_test_raw)}
    (out/"RESULTS.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(report))
    raise SystemExit(0 if result.wasSuccessful() else 1)
