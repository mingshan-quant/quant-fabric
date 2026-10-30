"""Synthetic frozen inputs and an inert engine; no research, network or adoption."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE),str(HERE/"core/producer"),str(HERE/"producer")]
import continuing_plan as C
import input_versions as I
import loop as L
from producer import runtime_context_v1 as R
import supply_core as S

ENGINE = r'''import json, pathlib, sys, zipfile
args=sys.argv[1:]
if args[:1] != ["backtesting"]:raise SystemExit("INERT_ENGINE_BACKTESTING_ONLY")
def arg(name):return args[args.index(name)+1]
cfg=json.loads(pathlib.Path(arg("--config")).read_bytes());name=arg("--strategy")
directory=pathlib.Path(arg("--backtest-directory"));directory.mkdir(parents=True,exist_ok=True)
result={"strategy_name":name,"timerange":arg("--timerange"),"timeframe":"1h",
"pairlist":cfg["exchange"]["pair_whitelist"],"total_trades":0,"trades":[],
"profit_total_abs":0,"profit_factor":0,"max_drawdown_abs":0,"profit_total":0,
"starting_balance":1000,"final_balance":1000}
source=pathlib.Path(arg("--strategy-path"))/("qfthin_"+name[6:].lower()+".py")
with zipfile.ZipFile(directory/"inert-result.zip","w") as z:
 z.writestr("result.json",json.dumps({"strategy":{name:result}}))
 z.writestr("result_config.json",json.dumps(cfg));z.writestr("result_"+name+".py",source.read_bytes())
print("INERT_ENGINE_NOT_RESEARCH")
'''


class LocalN1(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        evidence=os.environ.get("QF_N1_PROCESS_EVIDENCE")
        self.root = (Path(evidence).resolve()/self._testMethodName/"runtime" if evidence else Path(self.tmp.name).resolve()/"runtime")
        self.root.mkdir(parents=True,exist_ok=False)
        self.environment = patch.dict(os.environ,{"QF_LOCAL_RESEARCH_ONLY":"1","QF_RESEARCH_CONCURRENCY":"1"},clear=False)
        self.environment.start();self.addCleanup(self.environment.stop)
        for key in ("QF_PUBLIC_METADATA_SHA256","QF_THIN_DATA_DIR","QF_JOB_ATTEMPT"):
            os.environ.pop(key,None)
        for name in ("supply_core.py","historical_research_v1.py","semantic_ast_v1.py","input_versions.py",
                     "continuing_plan.py","loop.py","throughput.py"):
            target=self.root/"producer"/name;target.parent.mkdir(exist_ok=True);shutil.copyfile(HERE/"core/producer"/name,target)
        for name in ("closed_jobs_v1.py","__init__.py","runtime_context_v1.py"):
            shutil.copyfile(HERE/"producer"/name,self.root/"producer"/name)
        (self.root/"runner").mkdir();shutil.copyfile(HERE/"core/runner/research_item.py",self.root/"runner/research_item.py")
        S.atomic(self.root/"NODE_SOURCE_MANIFEST.json",{"source_commit":"1"*40,"fixture":"SYNTHETIC_NOT_ADOPTED",
            "files":{name:{"bytes":(self.root/name).stat().st_size,"sha256":S.file_hash(self.root/name)}
                     for name in ("producer/runtime_context_v1.py","producer/__init__.py")}})
        files = {}
        start=int(I.day("20261025").timestamp()*1000)
        self.raw = {}
        for name in S.DATA_NAMES:
            step=8*3600000 if "funding_rate" in name else 3600000
            rows=[[n,100.,101.,99.,100.,1.] for n in range(start,start+4*86400000,step)]
            raw=S.canonical(rows);self.raw[name]=raw
            files[name]={"bytes":len(raw),"sha256":S.digest(raw)}
        identity={"scope":"R53-native-closed-input-v1","timerange":"20261027-20261029","files":files}
        self.version=S.digest(identity);base=self.root/"data/input_versions"/self.version
        for name,raw in self.raw.items():S.exclusive(base/"futures"/name,raw)
        cfg={"datadir":str(base),"timeframe":"1h","dry_run":True,"trading_mode":"futures","margin_mode":"isolated",
             "max_open_trades":1,"dry_run_wallet":1000,"stake_amount":200,"fee":.0005,
             "exchange":{"pair_whitelist":["BTC/USDT:USDT"]}}
        rules={"ranges":{"in_sample":"20261027-20261029","out_of_sample_reserved":C.H.OLD_OOS},
               "engine":{"version_expected":"2026.9"},"costs":{"fee":.0005},"keep_rules":{"synthetic":True}}
        S.atomic(base/"config.json",cfg);S.atomic(base/"rules.json",rules)
        S.atomic(base/"MANIFEST.json",{"version":self.version,"identity":identity,
            "config_sha256":S.file_hash(base/"config.json"),"rules_file_sha256":S.file_hash(base/"rules.json")})
        S.atomic(self.root/"freeze/rules.json",rules)
        source=S.render(C.H.frozen_row("trend"),"HISTORY").encode();S.exclusive(self.root/"strategies/qfthin_history.py",source)
        prior=[{"item":str(i),"param_id":"HISTORY","candidate_hash":S.digest(["INERT_ORIGINAL95",i]),
                "strategy_sha256":S.digest(source),"status":"LOCAL_RESULT_READY","fixture":"INERT_ORIGINAL95"} for i in range(1,96)]
        S.atomic(self.root/"freeze/local_trial_base.json",{"schema_version":1,"kind":"PRESERVED_ORIGINAL95",
            "original_jobs":95,"jobs_sha256":S.digest(prior)})
        S.atomic(self.root/"state/continuation.json",{"supply":{"version":S.VERSION,"jobs":prior,"last_batch":None},
            "original_trial_base":"PRESERVE"})
        self.base=base

    def register(self):return R.preregister_local(self.root,self.version)
    def claim(self):self.register();return R.local_replenish(self.root)[0]

    def test_stable_predeclaration_and_single_claim_without_new_trial_on_reentry(self):
        first=self.register();before=(self.root/"state/continuation.json").read_bytes()
        with patch.object(R,"LOCAL_SOURCE",R.LOCAL_SOURCE+"\n# engineering comment only\n"):
            self.assertEqual(self.register(),first)
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)
        one=R.local_replenish(self.root)[0];two=R.local_replenish(self.root)[0]
        self.assertEqual(one,two);self.assertEqual(len(S.jobs(self.root)),96)
        self.assertEqual(one["candidate_hash"],first["plan_id"])
        self.assertEqual(len(list((self.root/"freeze/continuing").glob("*.json"))),1)
        self.assertFalse(one["first_discovery_countable"]);self.assertEqual(one["historical_dedup"],"UNKNOWN")
        S.update_job(self.root,one["candidate_hash"],status="LOCAL_RESULT_READY")
        self.assertEqual(R.local_replenish(self.root),[])
        self.assertEqual(self.register()["plan_id"],first["plan_id"])
        self.assertEqual(S.load(self.root/"state/continuation.json")["original_trial_base"],"PRESERVE")

    def test_source_and_batch_crash_finish_the_same_durable_intent(self):
        self.register();real=S.exclusive
        def fail(path,raw):
            if "strategies" in Path(path).parts:raise OSError("SYNTHETIC_EMIT_FAILURE")
            return real(path,raw)
        with patch.object(S,"exclusive",side_effect=fail):
            with self.assertRaises(OSError):R.local_replenish(self.root)
        intent=S.load(self.root/"state/continuation.json")["local_development"]["pending"]
        job=R.local_replenish(self.root)[0]
        self.assertEqual(job,intent["job"]);self.assertEqual(len(S.jobs(self.root)),96)
        self.assertEqual(R.local_replenish(self.root),[job])

    def test_changed_input_or_old_oos_is_rejected_before_predeclaration(self):
        file=self.base/"futures"/S.DATA_NAMES[0];file.write_bytes(file.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"input_data_changed"):self.register()
        self.assertNotIn("local_development",S.load(self.root/"state/continuation.json"))
        file.write_bytes(self.raw[S.DATA_NAMES[0]])
        with patch.object(C.H,"OLD_OOS","20260301-20261231"):
            with self.assertRaisesRegex(ValueError,"local_frozen_input_scope"):self.register()

    def test_missing_fixed_adapter_manifest_refuses_without_legacy_fallback(self):
        (self.root/"NODE_SOURCE_MANIFEST.json").unlink()
        with self.assertRaisesRegex(ValueError,"local_adapter_missing_from_fixed_manifest"):self.register()

    def test_prior_real_source_registry_blocks_retest_and_preserves_original(self):
        source=R.LOCAL_SOURCE.format(name="PreviouslyTestedClass").encode()
        path=self.root/"strategies/qfthin_old24.py";S.exclusive(path,source)
        state=json.loads((self.root/"state/continuation.json").read_bytes())
        old={"item":"95","param_id":"OLD24","candidate_hash":"a"*64,"strategy_sha256":S.digest(source),
             "status":"LOCAL_RESULT_READY","old_trial_base":95}
        state["supply"]["jobs"][-1]=old;S.atomic(self.root/"state/continuation.json",state)
        marker=S.load(self.root/"freeze/local_trial_base.json");marker["jobs_sha256"]=S.digest(state["supply"]["jobs"])
        S.atomic(self.root/"freeze/local_trial_base.json",marker)
        before=(self.root/"state/continuation.json").read_bytes()
        with self.assertRaisesRegex(ValueError,"local_mechanism_already_attempted"):self.register()
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)
        path.write_bytes(source+b"\n")
        with self.assertRaisesRegex(ValueError,"continuing_prior_source_changed"):self.register()
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)

    def test_changed_pending_identity_cannot_emit_or_claim(self):
        self.register()
        with patch.object(S,"exclusive",side_effect=OSError("SYNTHETIC_BEFORE_EMIT")):
            with self.assertRaises(OSError):R.local_replenish(self.root)
        state=json.loads((self.root/"state/continuation.json").read_bytes())
        state["local_development"]["pending"]["job"]["timerange"]="20260301-20260731"
        S.atomic(self.root/"state/continuation.json",state)
        with self.assertRaisesRegex(ValueError,"local_reservation_intent_changed"):R.local_replenish(self.root)
        self.assertEqual([p.name for p in (self.root/"strategies").glob("*.py")],["qfthin_history.py"])

    def test_engineering_input_alias_does_not_mint_a_new_trial(self):
        one=self.claim();manifest=S.load(self.base/"MANIFEST.json");identity=dict(manifest["identity"],engineering_comment="not a new experiment")
        version=S.digest(identity);base=self.base.parent/version;shutil.copytree(self.base,base)
        cfg=S.load(base/"config.json");cfg["datadir"]=str(base);cfg["bot_name"]="renamed_only";S.atomic(base/"config.json",cfg)
        manifest.update(version=version,identity=identity,config_sha256=S.file_hash(base/"config.json"));S.atomic(base/"MANIFEST.json",manifest)
        self.assertEqual(R.preregister_local(self.root,version)["plan_id"],one["local_plan_id"])
        self.assertEqual(R.local_replenish(self.root),[one]);self.assertEqual(len(S.jobs(self.root)),96)

    def test_real_main_local_mode_does_not_start_sidework_or_old_branches(self):
        with patch.object(sys,"argv",["loop.py","--root",str(self.root),"--range","20261027-20261029","--once"]), \
             patch.object(L.SideWork,"start",side_effect=AssertionError("NO_SIDEWORK")), \
             patch.object(L,"cost_source_present",side_effect=AssertionError("NO_COST")), \
             patch.object(S,"replenish",side_effect=AssertionError("NO_OLD_SUPPLY")), \
             patch.object(I,"advance",side_effect=AssertionError("NO_DOWNLOAD")):
            self.assertEqual(L.main(),0)
        state=S.load(self.root/"state/continuation.json")
        self.assertNotIn("local_development",state);self.assertNotIn("cost_application",state)

    def test_capacity_refuses_before_claim_and_preserves_control_bytes(self):
        self.register();state=json.loads((self.root/"state/continuation.json").read_bytes());state["padding"]="x"*(S.MAX_STATE-len(S.canonical(state))-20000)
        S.atomic(self.root/"state/continuation.json",state);before=(self.root/"state/continuation.json").read_bytes()
        with self.assertRaisesRegex(BlockingIOError,"local_control_capacity"):R.local_replenish(self.root)
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)

    def test_reset_or_change_of_original95_is_not_a_fresh_local_namespace(self):
        self.register();state=json.loads((self.root/"state/continuation.json").read_bytes())
        state["supply"]["jobs"]=[];S.atomic(self.root/"state/continuation.json",state)
        with self.assertRaisesRegex(ValueError,"local_original95_preimage_changed"):R.local_replenish(self.root)

    def test_unknown_exit_and_cached_result_do_not_trigger_run(self):
        job=self.claim();S.update_job(self.root,job["candidate_hash"],status="STARTING")
        calls=[]
        self.assertEqual(L.iteration(self.root,local=R,run=lambda *args:calls.append(args),guard=lambda _: {"ok":True}),"WAIT_RECOVERY")
        self.assertEqual(calls,[])
        directory=self.root/"items"/job["item"];directory.mkdir(parents=True)
        S.atomic(directory/"result.json",{"research_status":"COMPLETE","candidate_hash":job["candidate_hash"]})
        self.assertEqual(L.iteration(self.root,local=R,run=lambda *args:calls.append(args)),"WAIT_RECOVERY")
        self.assertEqual(calls,[])

    def test_foreign_intent_never_invokes_original_emitter(self):
        state=json.loads((self.root/"state/continuation.json").read_bytes());state["supply"]["pending_batch"]={"unreviewed":"original"}
        S.atomic(self.root/"state/continuation.json",state)
        with patch.object(S,"_finish_intent",side_effect=AssertionError("FOREIGN_EMITTER")):
            with self.assertRaisesRegex(BlockingIOError,"foreign_batch_intent"):R.jobs(self.root)

    def test_real_child_protocol_yields_one_unsigned_result_and_then_waits(self):
        self.register()
        inert=Path(self.tmp.name)/"inert"/"freqtrade";inert.mkdir(parents=True)
        (inert/"__init__.py").write_text('__version__="2026.9"\n')
        (inert/"__main__.py").write_text(ENGINE)
        with patch.dict(os.environ,{"PYTHONPATH":str(inert.parent)}), \
             patch.object(I,"advance",side_effect=AssertionError("NO_DOWNLOAD")), \
             patch.object(S,"replenish",side_effect=AssertionError("NO_OLD_SUPPLY")), \
             patch.object(L,"cost_source_present",side_effect=AssertionError("NO_COST")), \
             patch.object(L.SideWork,"start",side_effect=AssertionError("NO_HUB_IO")):
            guard=lambda _: {"ok":True,"batch_size":1}
            self.assertEqual(L.iteration(self.root,local=R,run=R.run,guard=guard),"PROGRESS")
            job=R.jobs(self.root)[0]
            self.assertEqual(job["status"],"RESULT_READY",(self.root/"items"/job["item"]/"runner.stdout.txt").read_text())
            self.assertEqual(L.iteration(self.root,local=R,run=R.run,guard=guard),"PROGRESS")
            outbox=list((self.root/"local_outbox").glob("*.json"));self.assertEqual(len(outbox),1)
            original=outbox[0].read_bytes();result=R.validate_result(self.root,R.jobs(self.root)[0])
            self.assertEqual(result["lookahead"]["status"],"UNKNOWN");self.assertEqual(result["recursive"]["status"],"UNKNOWN")
            self.assertEqual(result["main"]["metrics"]["trades"],0)
            self.assertEqual(L.iteration(self.root,local=R,run=lambda *_: self.fail("NO_REPEAT"),guard=guard),"WAIT_FROZEN_RANGE")
            self.assertEqual(outbox[0].read_bytes(),original)
            value=json.loads(original);self.assertFalse(value["signed"]);self.assertFalse(value["uploaded"])
            self.assertEqual(value["trial_counts"],{"global_total_trials":"UNKNOWN_NOT_RESET","historical95_trials":95,
                "local_dev_trials":1,"local_logical_jobs":96,"hub_results_additive":False})
            artifact=Path(result["main"]["artifacts"][0]["path"]);artifact.write_bytes(artifact.read_bytes()+b"tamper")
            with self.assertRaisesRegex(ValueError,"local_stage_artifact_changed"):R.validate_result(self.root,R.jobs(self.root)[0])


if __name__ == "__main__":unittest.main()
