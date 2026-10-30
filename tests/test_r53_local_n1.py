"""Synthetic frozen inputs/95-like prior ledger and real CLI; no engine execution."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE),str(HERE/"core/producer"),str(HERE/"producer")]
import continuing_plan as C
import input_versions as I
from producer import runtime_context_v1 as R
import supply_core as S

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

    def test_actual_contract_cli_freezes_without_running_an_engine(self):
        argv=[sys.executable,"-B",str(self.root/"producer/runtime_context_v1.py"),"--root",str(self.root),"--preregister-local",self.version]
        completed=subprocess.run(argv,capture_output=True,timeout=20)
        for stream in ("stdout","stderr"):(self.root/("registration."+stream)).write_bytes(getattr(completed,stream))
        self.assertEqual(completed.returncode,0,completed.stderr.decode())
        self.assertEqual(json.loads(completed.stdout)["trial_counts"],{"global_total_trials":"UNKNOWN_NOT_RESET",
            "historical95_trials":95,"local_dev_trials":0,"local_logical_jobs":95,"hub_results_additive":False})
        self.assertFalse(hasattr(R,"run"));self.assertFalse((self.root/"items").exists())

    def test_stable_predeclaration_and_single_claim_without_new_trial_on_reentry(self):
        first=self.register();before=(self.root/"state/continuation.json").read_bytes()
        with patch.object(R,"LOCAL_SOURCE",R.LOCAL_SOURCE+"\n# engineering comment only\n"):
            self.assertEqual(self.register(),first)
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)
        one=R.local_replenish(self.root)[0];two=R.local_replenish(self.root)[0]
        self.assertEqual(one,two);self.assertEqual(len(S.jobs(self.root)),96)
        frozen=(self.root/"strategies"/("qfthin_"+one["param_id"].lower()+".py")).read_bytes()
        with patch.object(R,"LOCAL_SOURCE",R.LOCAL_SOURCE+"\n# new engineering comment\n"):
            self.assertEqual(self.register()["plan_id"],first["plan_id"])
            self.assertEqual(R.local_replenish(self.root),[one])
        self.assertEqual((self.root/"strategies"/("qfthin_"+one["param_id"].lower()+".py")).read_bytes(),frozen)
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

    def test_capacity_refuses_before_claim_and_preserves_control_bytes(self):
        self.register();state=json.loads((self.root/"state/continuation.json").read_bytes());state["padding"]="x"*(S.MAX_STATE-len(S.canonical(state))-20000)
        S.atomic(self.root/"state/continuation.json",state);before=(self.root/"state/continuation.json").read_bytes()
        with self.assertRaisesRegex(BlockingIOError,"local_control_capacity"):R.local_replenish(self.root)
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)

    def test_reset_or_change_of_original95_is_not_a_fresh_local_namespace(self):
        self.register();state=json.loads((self.root/"state/continuation.json").read_bytes())
        state["supply"]["jobs"]=[];S.atomic(self.root/"state/continuation.json",state)
        with self.assertRaisesRegex(ValueError,"local_original95_preimage_changed"):R.local_replenish(self.root)

    def test_foreign_intent_never_invokes_original_emitter(self):
        state=json.loads((self.root/"state/continuation.json").read_bytes());state["supply"]["pending_batch"]={"unreviewed":"original"}
        S.atomic(self.root/"state/continuation.json",state)
        with patch.object(S,"_finish_intent",side_effect=AssertionError("FOREIGN_EMITTER")):
            with self.assertRaisesRegex(BlockingIOError,"foreign_batch_intent"):R.local_replenish(self.root)

if __name__ == "__main__":unittest.main()
