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
             "max_open_trades":1,"dry_run_wallet":1000,"available_capital":1000,"stake_amount":200,"fee":.0005,
             "stake_currency":"USDT","tradable_balance_ratio":1.0,
             "entry_pricing":{"order_book_top":1,"price_side":"same","use_order_book":True},
             "exit_pricing":{"order_book_top":1,"price_side":"same","use_order_book":True},
             "pairlists":[{"method":"StaticPairList"}],"unfilledtimeout":{"entry":10,"exit":10},
             "exchange":{"name":"binance","skip_pair_validation":True,"pair_whitelist":["BTC/USDT:USDT"]}}
        rules={"ranges":{"in_sample":"20261027-20261029","out_of_sample_reserved":C.H.OLD_OOS},
               "engine":{"version_expected":"2026.9"},"costs":{"fee":.0005},"keep_rules":{"synthetic":True}}
        S.atomic(base/"config.json",cfg);S.atomic(base/"rules.json",rules)
        S.atomic(base/"MANIFEST.json",{"version":self.version,"identity":identity,
            "config_sha256":S.file_hash(base/"config.json"),"rules_file_sha256":S.file_hash(base/"rules.json")})
        S.atomic(self.root/"freeze/rules.json",rules)
        source=S.render(C.H.frozen_row("trend"),"HISTORY").encode();S.exclusive(self.root/"strategies/qfthin_history.py",source)
        prior=[{"item":str(i),"param_id":"HISTORY","candidate_hash":S.digest(["INERT_ORIGINAL95",i]),
                "strategy_sha256":S.digest(source),"status":"LOCAL_RESULT_READY","fixture":"INERT_ORIGINAL95"} for i in range(1,96)]
        S.atomic(self.root/"freeze/local_trial_base.json",{"schema_version":2,"kind":"PRESERVED_ORIGINAL95",
            "original_jobs":95,"jobs_sha256":S.digest(prior),"identity_sha256":S.digest(R.historical_identity(prior)),"initial_statuses":[j["status"] for j in prior]})
        S.atomic(self.root/"state/continuation.json",{"supply":{"version":S.VERSION,"jobs":prior,"last_batch":None},
            "original_trial_base":"PRESERVE"})
        self.base=base

    def register(self):return R.preregister_local(self.root,self.version)
    def snapshot(self):return {str(p.relative_to(self.root)):S.file_hash(p) for p in self.root.rglob("*") if p.is_file()}
    def config(self,cfg):
        S.atomic(self.base/"config.json",cfg)
        manifest=S.load(self.base/"MANIFEST.json");manifest["config_sha256"]=S.file_hash(self.base/"config.json")
        S.atomic(self.base/"MANIFEST.json",manifest)
    def marker(self,state):
        jobs=state["supply"]["jobs"][:95]
        S.atomic(self.root/"freeze/local_trial_base.json",{"schema_version":2,"kind":"PRESERVED_ORIGINAL95",
            "original_jobs":95,"jobs_sha256":S.digest(jobs),"identity_sha256":S.digest(R.historical_identity(jobs)),
            "initial_statuses":[j["status"] for j in jobs]})

    def test_actual_cli_predeclares_and_execution_interface_cannot_emit(self):
        argv=[sys.executable,"-B",str(self.root/"producer/runtime_context_v1.py"),"--root",str(self.root),"--preregister-local",self.version]
        completed=subprocess.run(argv,capture_output=True,timeout=20)
        for stream in ("stdout","stderr"):(self.root/("registration."+stream)).write_bytes(getattr(completed,stream))
        self.assertEqual(completed.returncode,0,completed.stderr.decode())
        self.assertEqual(json.loads(completed.stdout)["trial_counts"],{"global_total_trials":"UNKNOWN_NOT_RESET",
            "historical95_trials":95,"local_dev_trials":0,"local_logical_jobs":95,"hub_results_additive":False})
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"local_execution_interface_not_reviewed_no_emission"):R.local_replenish(self.root)
        self.assertEqual(self.snapshot(),before);self.assertEqual(len(S.jobs(self.root)),95)
        self.assertFalse(hasattr(R,"run"));self.assertFalse((self.root/"items").exists())

    def test_stable_predeclaration_never_becomes_an_executable_job(self):
        first=self.register();before=self.snapshot()
        with patch.object(R,"LOCAL_SOURCE",R.LOCAL_SOURCE+"\n# engineering comment only\n"):
            self.assertEqual(self.register(),first)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(len(list((self.root/"freeze/continuing").glob("*.json"))),1)
        self.assertEqual([p.name for p in (self.root/"strategies").glob("*.py")],["qfthin_history.py"])
        plan=R.local_plan(self.root,S.state_locked(self.root));job=R.local_job_fields(plan)
        self.assertEqual(job["continuing_plan_id"],first["plan_id"])
        self.assertEqual(job["research_purpose"],"DEVELOPMENT_ONLY")
        self.assertFalse(job["first_discovery_countable"]);self.assertEqual(job["historical_dedup"],"UNKNOWN")

    def test_credentials_rejected_before_any_persistent_write(self):
        original=S.load(self.base/"config.json")
        for section,key in (("api_server","jwt_secret_key"),("api_server","ws_token"),("exchange","privateKey")):
            with self.subTest(key=key):
                cfg=json.loads(json.dumps(original));cfg.setdefault(section,{})[key]="INERT_SECRET_MUST_NOT_BE_FROZEN"
                self.config(cfg);before=self.snapshot()
                with self.assertRaisesRegex(ValueError,"local_config_unknown_nonempty"):self.register()
                self.assertEqual(self.snapshot(),before)
                self.assertFalse((self.root/"state/.core-write.lock").exists())
                self.assertFalse((self.root/"freeze/continuing").exists())

    def test_recursive_allowlist_types_and_empty_unknowns_never_enter_projection(self):
        original=S.load(self.base/"config.json")
        bad=[("exchange",{"name":"binance","pair_whitelist":["BTC/USDT:USDT"],"skip_pair_validation":True,"uid":"INERT"}),
             ("webhook",{"url":"INERT"}),("max_open_trades",True),("fee",float("inf")),
             ("unfilledtimeout",{"entry":True,"exit":10}),("unexpected",False)]
        for key,value in bad:
            cfg=json.loads(json.dumps(original));cfg[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):R.execution_config(cfg)
        cfg=dict(original,api_server={},jwt_secret_key="",unknown=None)
        projected=R.execution_config(cfg)
        self.assertNotIn("api_server",projected);self.assertNotIn("jwt_secret_key",projected)
        self.assertNotIn("datadir",projected);self.assertEqual(projected["unfilledtimeout"],{"entry":10,"exit":10})
        cfg["exchange"]["ccxt_config"]={"enableRateLimit":True,"options":{"fetchMarkets":{"types":["linear"]}},
            "urls":{"api":{"fapiPublic":"http://qf-public-egress:8080/https://fapi.binance.com/fapi/v1"}}}
        self.assertEqual(R.execution_config(cfg),projected)
        cfg["exchange"]["ccxt_config"]["options"]["proxy"]="INERT"
        with self.assertRaisesRegex(ValueError,"local_config_unknown_nonempty"):R.execution_config(cfg)

    def test_engineering_alias_reports_original_bound_input_without_new_trial(self):
        one=self.register();manifest=S.load(self.base/"MANIFEST.json");identity=dict(manifest["identity"],engineering_comment="not a new experiment")
        version=S.digest(identity);base=self.base.parent/version;shutil.copytree(self.base,base)
        cfg=S.load(base/"config.json");cfg["datadir"]=str(base);cfg["bot_name"]="renamed_only";S.atomic(base/"config.json",cfg)
        manifest.update(version=version,identity=identity,config_sha256=S.file_hash(base/"config.json"));S.atomic(base/"MANIFEST.json",manifest)
        alias=R.preregister_local(self.root,version)
        self.assertEqual(alias["plan_id"],one["plan_id"]);self.assertEqual(alias["bound_input_version"],self.version)
        self.assertEqual(alias["requested_input_version"],version);self.assertTrue(alias["alias_of_existing"])
        self.assertEqual(len(S.jobs(self.root)),95)

    def test_changed_economics_cannot_reregister_a_second_trial(self):
        self.register();cfg=S.load(self.base/"config.json");cfg["fee"]=.001;self.config(cfg);before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"local_previous_trial_must_remain_frozen"):self.register()
        self.assertEqual(self.snapshot(),before)

    def test_freeze_only_crash_recovers_same_plan_and_pointer(self):
        original=(self.root/"state/continuation.json").read_bytes()
        with patch.object(S,"save_state",side_effect=OSError("INERT_AFTER_EXCLUSIVE_BEFORE_POINTER")):
            with self.assertRaises(OSError):self.register()
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),original)
        plans=list((self.root/"freeze/continuing").glob("*.json"));self.assertEqual(len(plans),1)
        frozen=plans[0].read_bytes();one=self.register()
        self.assertEqual(one["plan_id"],plans[0].stem);self.assertEqual(plans[0].read_bytes(),frozen)
        self.assertEqual(len(S.jobs(self.root)),95)

    def test_rollback_lost_pointer_cannot_mint_other_frozen_plan(self):
        original=(self.root/"state/continuation.json").read_bytes();self.register()
        (self.root/"state/continuation.json").write_bytes(original)
        cfg=S.load(self.base/"config.json");cfg["fee"]=.001;self.config(cfg);before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"local_unbound_plan_requires_reconciliation"):self.register()
        self.assertEqual(self.snapshot(),before)

    def test_orphan_source_even_without_any_result_blocks_new_registration(self):
        S.exclusive(self.root/"strategies/qfthin_d24orphan.py",R.LOCAL_SOURCE.format(name="Orphan").encode())
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"local_orphan_source_requires_reconciliation"):self.register()
        # Preflight succeeds, so only original lock creation is allowed.
        before["state/.core-write.lock"]=S.digest(b"0")
        self.assertEqual(self.snapshot(),before)

    def test_lost_pointer_and_lost_status_floor_cannot_reset_observed_history(self):
        original=(self.root/"state/continuation.json").read_bytes();self.register()
        (self.root/"state/continuation.json").write_bytes(original)
        (self.root/"state/local_original95_status.json").unlink()
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"local_original95_status_missing_no_reset"):self.register()
        self.assertEqual(self.snapshot(),before)

    def test_all_original_identifier_sources_are_read_without_allocation(self):
        state=S.load(self.root/"state/continuation.json");state["supply"]["jobs"][0]["batch_id"]="B123"
        state["supply"]["last_batch"]="B124"
        S.exclusive(self.root/"freeze/batch125.json",b"{}\n");(self.root/"items/900").mkdir(parents=True)
        S.exclusive(self.root/"records/qfthin_research.jsonl",S.canonical({"classification":"RESEARCH_ITEM","item":1200})+b"\n")
        before=self.snapshot()
        self.assertEqual(R.local_identifiers(self.root,state),{"batch_high_water":125,"item_high_water":1200,"reservation":False})
        self.assertEqual(self.snapshot(),before)
        S.atomic(self.root/"records/qfthin_research.jsonl",{"classification":"RESEARCH_ITEM","item":True})
        with self.assertRaisesRegex(ValueError,"local_prior_number_identity"):R.local_identifiers(self.root,state)

    def test_legal_original95_packaging_preserves_identity_and_rejects_rollback(self):
        self.register();marker=(self.root/"freeze/local_trial_base.json").read_bytes()
        job=S.jobs(self.root)[0]
        S.update_job(self.root,job["candidate_hash"],status="PACKAGED",packaged_at="INERT",delivery_kind="RESEARCH_RESULT")
        self.assertEqual(self.register()["trial_counts"]["historical95_trials"],95)
        self.assertEqual((self.root/"freeze/local_trial_base.json").read_bytes(),marker)
        S.update_job(self.root,job["candidate_hash"],status="LOCAL_RESULT_READY");before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"local_original95_status_regression"):self.register()
        self.assertEqual(self.snapshot(),before)

    def test_missing_status_floor_and_original_economic_mutation_cannot_reset_history(self):
        self.register();floor=self.root/"state/local_original95_status.json";raw=floor.read_bytes();floor.unlink()
        with self.assertRaisesRegex(ValueError,"local_original95_status_missing_no_reset"):self.register()
        floor.write_bytes(raw)
        state=json.loads((self.root/"state/continuation.json").read_bytes());state["supply"]["jobs"][0]["strategy_sha256"]="f"*64
        S.atomic(self.root/"state/continuation.json",state)
        with self.assertRaisesRegex(ValueError,"local_original95_preimage_changed"):self.register()

    def test_original95_removal_is_not_a_fresh_namespace(self):
        self.register();state=json.loads((self.root/"state/continuation.json").read_bytes());state["supply"]["jobs"]=[]
        S.atomic(self.root/"state/continuation.json",state)
        with self.assertRaisesRegex(ValueError,"local_original95_preimage_changed"):self.register()

    def test_changed_input_old_holdout_and_missing_fixed_adapter_fail_closed(self):
        file=self.base/"futures"/S.DATA_NAMES[0];file.write_bytes(file.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"input_data_changed"):self.register()
        file.write_bytes(self.raw[S.DATA_NAMES[0]])
        with patch.object(C.H,"OLD_OOS","20260301-20261231"):
            with self.assertRaisesRegex(ValueError,"local_frozen_input_scope"):self.register()
        (self.root/"NODE_SOURCE_MANIFEST.json").unlink()
        with self.assertRaisesRegex(ValueError,"local_adapter_missing_from_fixed_manifest"):self.register()
        self.assertNotIn("local_development",S.load(self.root/"state/continuation.json"))

    def test_public_metadata_present_absent_and_changed_pin_are_not_silent_aliases(self):
        raw=b'{"symbols":[]}';metadata=self.root/"data/public_metadata/exchangeInfo.json";metadata.parent.mkdir(parents=True);metadata.write_bytes(raw)
        sha=S.digest(raw);S.atomic(self.root/"freeze/public_egress.json",{"metadata_sha256":sha})
        with patch.dict(os.environ,{"QF_PUBLIC_METADATA_SHA256":sha,"QF_THIN_DATA_DIR":str(self.root/"data")}):
            self.register();self.assertEqual(self.register()["bound_input_version"],self.version)
            metadata.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError,"public_metadata_original_changed"):self.register()
            metadata.write_bytes(raw)
        with self.assertRaisesRegex(ValueError,"local_previous_trial_must_remain_frozen"):self.register()

    def test_actual_original_keep_replenish_never_selects_old_oos_for_local_fields(self):
        self.register();plan=R.local_plan(self.root,S.state_locked(self.root))
        job=dict(R.local_job_fields(plan),item="96",batch_id="B59",status="PACKAGED")
        stages={"exit_code":0,"timed_out":False,"resource_stop":False,"metrics":{"trades":40,"Absolute profit":10,"Profit factor":2,"Absolute drawdown":1}}
        result={"item":"96","param_id":job["param_id"],"candidate_hash":job["candidate_hash"],"stage":"IS",
            "research_status":"COMPLETE","strategy_class":"QFThin"+job["param_id"],"timerange":job["timerange"],
            "engine_version":"2026.9","main":stages,"cost2x":stages,"walk_forward":[stages,stages],
            "input_binding":{k:job[k] for k in ("input_version","data_sha256","config_sha256","evaluation_sha256","strategy_sha256")}}
        S.atomic(self.root/"items/96/result.json",result)
        state=S.state_locked(self.root);state["supply"]["jobs"].append(job);S.save_state(self.root,state)
        rules={"ranges":{"in_sample":"20250601-20260228","out_of_sample_reserved":C.H.OLD_OOS},"engine":{"version_expected":"2026.9"},
            "params":{"consumption":"KEEP -> same param promoted to reserved out-of-sample"},"keep_rules":{},"costs":{}}
        S.atomic(self.root/"freeze/rules.json",rules);S.atomic(self.root/"freeze/freeze_manifest.json",{"variants":[]})
        S.atomic(self.root/"config/qfthin_bt.json",S.load(self.base/"config.json"))
        self.assertEqual(S.keep_validation_options(self.root,S.state_locked(self.root),rules,plan["identity"]["data_sha256"]),[])
        # Actual original body, including its no-options/recovery path; no patched guard.
        self.assertEqual(S.replenish(self.root,limit=1,include_continuing=False,identity=plan["identity"]["data_sha256"]),[])
        self.assertEqual(len(S.jobs(self.root)),96)
        self.assertFalse(any(j.get("timerange")==C.H.OLD_OOS for j in S.jobs(self.root)))
        # R1's original input_version was already a separate exclusion; retain
        # this counter-evidence instead of calling the unproved OOS effect true.
        old=dict(job);old.pop("continuing_plan_id");old["research_purpose"]="DEV_ONLY"
        state=S.state_locked(self.root);state["supply"]["jobs"][-1]=old
        self.assertEqual(S.keep_validation_options(self.root,state,rules,plan["identity"]["data_sha256"]),[])

if __name__ == "__main__":unittest.main()
