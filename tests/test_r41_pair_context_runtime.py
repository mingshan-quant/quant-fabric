"""Actual per-job code, synthetic frozen inputs/engine/signer; no field adoption.

Reference dependencies are read-only. No Root/Windows/network/real credentials.
"""
from copy import deepcopy
from datetime import timedelta
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REF = Path(os.environ.get("QF_PAIR_RUNTIME_REFERENCE_REPO", ROOT))
for p in reversed([(ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer',(REF / ("core" if (REF / "core").is_dir() else "producer/windows_runtime")) / 'producer',
                   ROOT/"producer",REF/"producer",ROOT]):
    sys.path.insert(0,str(p))
import supply_core as S
import input_versions as I
import historical_research_v1 as H
import history_runtime as HR
# Actual D layout has the Windows contract in this same producer directory.
# Pin it before the repo-only L0 adapter prepends its own source directory.
import contract_v1
import continuing_plan as C
import continuing_l0 as CL
import pair_context_v1 as PC
import pack_new as P
import result_delivery as D


def module(name,path):
    spec = importlib.util.spec_from_file_location(name,path)
    value = importlib.util.module_from_spec(spec);sys.modules[name]=value;spec.loader.exec_module(value)
    return value


RUN = module("pair_actual_runner",(ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'runner/research_item.py')


class RuntimePairContext(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        for name in ("config","freeze/history","items","strategies","user_data/backtest_results","handoff"):
            (self.root/name).mkdir(parents=True)
        self.cfg = {"datadir":str(self.root/"data/original"),"timeframe":"1h","trading_mode":"futures",
            "margin_mode":"isolated","fee":0.0005,"exchange":{"name":"binance","pair_whitelist":[H.PAIRS[0]]}}
        self.rules = {"ranges":{"in_sample":H.IS_RANGE,"out_of_sample_reserved":H.OLD_OOS},
            "engine":{"version_expected":"2026.9"},"costs":{"fee_declared":0.0005,"funding_rate":"application UNKNOWN"},
            "keep_rules":{"min_trades":20,"min_profit_factor":1.05},"params":{}}
        S.atomic(self.root/"config/qfthin_bt.json",self.cfg)
        S.atomic(self.root/"freeze/rules.json",self.rules)
        S.atomic(self.root/"config/qfthin_bt_2x.json",{"original_BTC_cost2x":"must remain byte-identical"})
        S.atomic(self.root/"handoff/HANDOFF.json",{"producer_id":"synthetic-pair-producer"})
        start,end = H._interval(H.IS_RANGE)
        left,right = int((start-timedelta(hours=240)).timestamp()*1000),int(end.timestamp()*1000)
        self.data,self.bindings,self.contexts = {},{},{}
        for pair in H.PAIRS:
            names = PC._names(pair,H);raws={}
            original = self.root/"data/original/futures";original.mkdir(parents=True,exist_ok=True)
            for kind,name in names.items():
                step = 8*3600000 if kind=="funding_rate" else 3600000
                rows = [[stamp,0.0001] if kind=="funding_rate" else [stamp,100,101,99,100,10]
                        for stamp in range(left,right,step)]
                raw = S.canonical(rows)+b"\n";(original/name).write_bytes(raw);raws[name]=raw
            pins = {name:{"sha256":S.digest(raw),"bytes":len(raw)} for name,raw in raws.items()}
            selected,binding = HR.selected_data(self.root,pair,pins,self.cfg)
            self.data[pair],self.bindings[pair] = selected,binding
            relative = "data/original_frozen/"+pair.split("/")[0];base=self.root/relative
            source_cfg=deepcopy(self.cfg);source_cfg["datadir"]=str(base);source_cfg["exchange"]["pair_whitelist"]=[pair]
            S.exclusive(base/"config.json",S.canonical(source_cfg)+b"\n")
            S.exclusive(base/"rules.json",S.canonical(self.rules)+b"\n")
            for name,raw in selected.items(): S.exclusive(base/"futures"/name,raw)
            self.contexts[pair]={"relative":relative,"config_sha256":S.file_hash(base/"config.json"),
                "rules_sha256":S.file_hash(base/"rules.json"),"data_sha256":{n:S.digest(v) for n,v in selected.items()}}
        identity={"request":{"authority":{"kind":"R41_CONTINUING_OWNER","source_sha256":C.OWNER_SOURCE_SHA256},
            "budget":{"cpu_seconds":7200,"wall_seconds":10800}},"data":self.bindings,
            "source_module_sha256":S.file_hash(Path(HR.__file__)),"strategy_module_sha256":S.file_hash(Path(H.__file__))}
        version=S.digest(identity)
        manifest={"version":version,"identity":identity,"contexts":self.contexts,"candidates":[]}
        source=self.root/"freeze/history"/(version+".json");S.exclusive(source,S.canonical(manifest)+b"\n")
        old_raw=S.render(H.frozen_row("trend"),"OldBudget").encode()
        (self.root/"strategies/qfthin_oldbudget.py").write_bytes(old_raw)
        self.old={"item":"1","param_id":"OldBudget","candidate_hash":"e"*64,"stage":"HISTORICAL_IS",
            "timerange":H.IS_RANGE,"batch_id":"B9","status":"WAIT_HISTORY_BUDGET","strategy_sha256":S.digest(old_raw),
            "historical_version":version,"history_wait":{"reason":"HISTORY_BUDGET_EXHAUSTED"},
            "history_stage_charges":{"main":{"cpu_seconds":7200,"wall_seconds":10800}}}
        self.state={"supply":{"version":S.VERSION,"jobs":[deepcopy(self.old)],"last_batch":"B9"},
            "historical_research":{"version":version,"manifest_sha256":S.file_hash(source),"enabled":False,
                "old_cumulative_search_count":63,"old_record_count":84},
            "continuing_research":{"plan_id":"a"*64,"state":"EXHAUSTED"},
            "l0_refinement":{"run_id":"c"*64,"state":"COMPLETE"}}
        S.save_state(self.root,self.state)
        self.lineage={"parent_plan_id":"a"*64,"parent_scope_sha256":S.digest(C.RULE),"l0_run_id":"c"*64,
            "selector_version":"R41-three-pair-CANDIDATE-v1","selector_sha256":"d"*64}
        self.original_cfg=(self.root/"config/qfthin_bt.json").read_bytes()
        self.original_2x=(self.root/"config/qfthin_bt_2x.json").read_bytes()

    def freeze(self,pair=H.PAIRS[1]):
        with S.lock(self.root/"state/.core-write.lock"):
            state=S.state_locked(self.root)
            return I.freeze_pair_context_locked(self.root,state,pair,self.lineage)

    def spec(self,pair,context=None,param=None):
        context=context or self.freeze(pair);param=param or "Pair"+pair.split("/")[0]
        row=H.frozen_row("trend");raw=S.render(row,param).encode()
        return {"legacy_param_id":param,"reuse_param_id":param,"family":"trend","row":row,"stage":"IS",
            "timerange":H.IS_RANGE,"continuing_plan_id":"f"*64,"research_purpose":"DEVELOPMENT_ONLY",
            "mechanism_semantic_sha256":H.mechanism_semantic_hash(raw.decode()),"source_sha256":S.digest(raw),
            **{k:context[k] for k in ("pair","pair_context_id","pair_context_manifest_sha256")}}

    def replenish(self,specs):
        with patch.object(S,"catalogue",return_value=([],self.rules,{})),patch.object(I,"current",return_value=None), \
             patch.object(HR,"replenish_locked",return_value=[]),patch.object(C,"options",return_value=(specs,self.rules,{})):
            return S.replenish(self.root)

    def run_job(self,job):
        calls=[]
        def execute(args,tag,item_dir,**kwargs):
            calls.append((deepcopy(args),tag,item_dir))
            return {"tag":tag,"exit_code":0,"timed_out":False,"resource_stop":None,"wall_seconds":1,
                "metrics":{"trades":0,"Absolute profit":0,"Profit factor":0,"Absolute drawdown":0},"artifacts":[]}
        argv=["runner","--item",job["item"],"--param",job["param_id"],"--stage",job["stage"],"--timerange",job["timerange"],"--skip-extra"]
        with patch.object(RUN,"ROOT",str(self.root)),patch.object(sys,"argv",argv), \
             patch.object(RUN.subprocess,"run",return_value=SimpleNamespace(returncode=0,stdout="2026.9\n")), \
             patch.object(RUN,"run_freqtrade",side_effect=execute):
            result=RUN.main()
        return result,calls,S.load(self.root/"items"/job["item"]/"result.json")

    def test_frozen_eth_bnb_reuse_original_data_without_activate_or_old_budget(self):
        before=deepcopy(self.state["historical_research"])
        with patch.object(HR,"activate",side_effect=AssertionError("no activation")), \
             patch.object(HR,"reserve_stage",side_effect=AssertionError("no7200")), \
             patch.object(HR,"available",side_effect=AssertionError("no old allowance")):
            for pair in H.PAIRS[1:]:
                first=self.freeze(pair);files=set(self.root.rglob("*"));again=self.freeze(pair)
                self.assertEqual(first,again);self.assertEqual(files,set(self.root.rglob("*")))
                self.assertEqual(first["config"]["exchange"]["pair_whitelist"],[pair])
                self.assertEqual(first["data_sha256"],self.contexts[pair]["data_sha256"])
                provenance=first["manifest"]["identity"]["input_provenance"]
                self.assertEqual(provenance["manifest_sha256"],before["manifest_sha256"])
                self.assertEqual(provenance["history_manifest_version"],before["version"])
                self.assertEqual(provenance["context_relative"],self.contexts[pair]["relative"])
                self.assertIsNone(first["input_version"]);self.assertNotIn("historical_version",first)
        state=S.load(self.root/"state/continuation.json")
        self.assertEqual(state["historical_research"],before);self.assertEqual(state["supply"]["jobs"][0],self.old)
        self.assertEqual(set(state["pair_contexts"]),set(H.PAIRS[1:]))
        self.assertEqual((self.root/"config/qfthin_bt.json").read_bytes(),self.original_cfg)

    def test_no_global_btc_identity_change(self):
        before=I.resolve(self.root);self.freeze()
        self.assertEqual(I.resolve(self.root),before)
        self.assertEqual(before["config"]["exchange"]["pair_whitelist"],[H.PAIRS[0]])
        self.assertEqual(set(before),{"config_path","config","rules","data_sha256","input_version"})

    def test_explicit_bad_or_missing_ref_never_falls_back_btc(self):
        context=self.freeze();job={k:context[k] for k in ("pair","pair_context_id","pair_context_manifest_sha256")}
        job.update(stage="IS",timerange=H.IS_RANGE)
        for field,value in (("pair_context_id","0"*64),("pair_context_manifest_sha256","0"*64),
            ("pair",H.PAIRS[2]),("stage","OOS"),("timerange",H.OLD_OOS),("input_version","a"*64)):
            with self.subTest(field=field),self.assertRaises(ValueError): I.resolve(self.root,dict(job,**{field:value}))
        with self.assertRaisesRegex(ValueError,"explicit_pair_context_required"):I.resolve(self.root,{"pair":H.PAIRS[1]})
        with self.assertRaises(ValueError):I.resolve(self.root,{"pair_context_id":None})

    def test_original_source_tamper_or_missing_pair_blocks_context_only(self):
        source=self.root/self.contexts[H.PAIRS[1]]["relative"]/"futures"/next(iter(self.data[H.PAIRS[1]]))
        raw=source.read_bytes();source.write_bytes(raw+b" ")
        with self.assertRaisesRegex(ValueError,"original_data_changed"):self.freeze()
        self.assertFalse((self.root/"data/pair_contexts").exists())
        self.assertEqual(I.resolve(self.root)["config"]["exchange"]["pair_whitelist"],[H.PAIRS[0]])

    def test_context_ref_rejects_symlink_and_frozen_replacement(self):
        context=self.freeze();path=Path(context["config_path"]);raw=path.read_bytes()
        path.write_bytes(raw+b" ")
        with self.assertRaises(ValueError):self.freeze()
        path.unlink();other=self.root/"other.json";other.write_bytes(raw);path.symlink_to(other)
        with self.assertRaisesRegex(ValueError,"symlink"):self.freeze()

    def test_context_publication_crash_reuses_exact_files_before_small_pointer(self):
        original=S.exclusive;once=[True]
        def interrupted(path,raw):
            original(path,raw)
            if "pair_contexts" in str(path) and once[0]:
                once[0]=False;raise RuntimeError("SYNTHETIC_AFTER_FIRST_CONTEXT_FILE")
        before=(self.root/"state/continuation.json").read_bytes()
        with patch.object(S,"exclusive",side_effect=interrupted),self.assertRaisesRegex(RuntimeError,"FIRST_CONTEXT"):
            self.freeze()
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)
        first=set(self.root.glob("data/pair_contexts/*"));self.assertEqual(len(first),1)
        self.freeze();self.assertEqual(first,set(self.root.glob("data/pair_contexts/*")))
        self.assertEqual(S.load(self.root/"state/continuation.json")["supply"]["jobs"],[self.old])

    def test_original_authority_and_lineage_are_not_replaced_by_new_json(self):
        for field,value in (("parent_scope_sha256","0"*64),("parent_plan_id","0"*64),("l0_run_id","0"*64),
                            ("selector_version",PC.LEGACY_SELECTOR)):
            with self.subTest(field=field),patch.dict(self.lineage,{field:value}),self.assertRaises(ValueError):self.freeze()
        with patch.object(C,"_authorized",return_value=False),self.assertRaisesRegex(ValueError,"authority"):self.freeze()
        with self.assertRaises(ValueError):self.freeze(H.PAIRS[0])

    def test_real_supply_binds_pair_data_config_and_same_source(self):
        specs=[self.spec(pair) for pair in H.PAIRS[1:]];jobs=self.replenish(specs)
        self.assertEqual(len(jobs),2)
        for job in jobs:
            context=I.resolve(self.root,job);spec=next(s for s in specs if s["pair"]==job["pair"])
            self.assertEqual(job["data_sha256"],context["data_sha256"])
            self.assertEqual(job["config_sha256"],S.file_hash(context["config_path"]))
            self.assertEqual(job["strategy_sha256"],spec["source_sha256"])
            self.assertEqual(job["candidate_identity_key"],H.candidate_identity_key(job["pair"],spec["mechanism_semantic_sha256"]))
            self.assertNotIn("historical_version",job)
        state=S.load(self.root/"state/continuation.json");self.assertEqual(state["supply"]["jobs"][0],self.old)
        self.assertNotIn("pending_batch",state["supply"])
        batch=S.load(self.root/"freeze"/(jobs[0]["batch_id"].lower().replace("b","batch",1)+".json"))
        self.assertEqual({c["pair"] for c in batch["candidates"]},set(H.PAIRS[1:]))

    def test_same_pair_mechanism_cannot_reappear_under_new_alias(self):
        first=self.spec(H.PAIRS[1]);job=self.replenish([first])[0]
        S.update_job(self.root,job["candidate_hash"],status="PACKAGED")
        alias=self.spec(H.PAIRS[1],param="AnotherPairAlias")
        self.assertEqual(first["mechanism_semantic_sha256"],alias["mechanism_semantic_sha256"])
        self.assertEqual(self.replenish([alias]),[])

    def test_supply_crash_after_intent_recovers_without_duplicate_or_old_mutation(self):
        spec=self.spec(H.PAIRS[1])
        with patch.object(S,"_finish_intent",side_effect=[None,RuntimeError("SYNTHETIC_AFTER_INTENT")]):
            with self.assertRaisesRegex(RuntimeError,"AFTER_INTENT"):self.replenish([spec])
        pending=S.load(self.root/"state/continuation.json")["supply"]["pending_batch"]
        with S.lock(self.root/"state/.core-write.lock"):
            state=S.state_locked(self.root);S._finish_intent(self.root,state);S._finish_intent(self.root,state)
        state=S.load(self.root/"state/continuation.json")
        self.assertEqual(len(state["supply"]["jobs"]),2);self.assertEqual(state["supply"]["jobs"][0],self.old)
        self.assertEqual(state["supply"]["jobs"][1]["candidate_hash"],pending["jobs"][0]["candidate_hash"])

    def test_c_seen_distinguishes_eth_and_bnb_without_inventing_btc(self):
        specs=[self.spec(pair,param="SharedPairAlias") for pair in H.PAIRS[1:]]
        jobs=self.replenish(specs);state=S.load(self.root/"state/continuation.json")
        # Only these new jobs: the old7200 job separately preserves old BTC.
        seen=C._seen(self.root,jobs);semantic=specs[0]["mechanism_semantic_sha256"]
        self.assertEqual(seen,{H.candidate_identity_key(p,semantic) for p in H.PAIRS[1:]})
        self.assertNotIn(H.candidate_identity_key(H.PAIRS[0],semantic),seen)
        self.assertEqual(C._seen(self.root,state["supply"]["jobs"]),seen|{H.candidate_identity_key(H.PAIRS[0],semantic)})
        bad=deepcopy(jobs);bad[0]["candidate_identity_key"]="0"*64
        with self.assertRaisesRegex(ValueError,"pair_identity_conflict"):C._seen(self.root,bad)

    def test_legacy_btc_binding_has_original_hash_fields_and_no_context(self):
        row=H.frozen_row("trend")
        spec={"legacy_param_id":"LegacyNew","reuse_param_id":"LegacyNew","family":"trend","row":row,
            "stage":"IS","timerange":H.IS_RANGE,"continuing_plan_id":"f"*64,
            "research_purpose":"DEVELOPMENT_ONLY","mechanism_semantic_sha256":H.mechanism_semantic_hash(S.render(row,"LegacyNew"))}
        job=self.replenish([spec])[0]
        batch=S.load(self.root/"freeze"/(job["batch_id"].lower().replace("b","batch",1)+".json"))
        old_binding={"strategy_semantic_sha256":S.semantic_hash(S.render(row,"FrozenIdentity")),"stage":"IS","timerange":H.IS_RANGE,
            "data_sha256":S.data_identity(self.root,self.rules),"costs":self.rules["costs"],"evaluation":self.rules["keep_rules"],
            "engine":"2026.9","family":"trend"}
        self.assertEqual(batch["candidates"][0]["binding"],old_binding)
        self.assertEqual(job["candidate_hash"],S.digest(old_binding))
        self.assertEqual(job["config_sha256"],S.file_hash(self.root/"config/qfthin_bt.json"))
        self.assertFalse(set(job)&{"pair","pair_context_id","pair_context_manifest_sha256","candidate_identity_key"})

    def test_bad_eth_context_does_not_starve_legal_btc_candidate(self):
        bad=self.spec(H.PAIRS[1]);bad["pair_context_manifest_sha256"]="0"*64
        row=H.frozen_row("trend")
        btc={"legacy_param_id":"LegalBTC","reuse_param_id":"LegalBTC","family":"trend","row":row,
            "stage":"IS","timerange":H.IS_RANGE,"continuing_plan_id":"f"*64,
            "mechanism_semantic_sha256":H.mechanism_semantic_hash(S.render(row,"LegalBTC"))}
        jobs=self.replenish([bad,btc]);self.assertEqual(len(jobs),1);self.assertEqual(jobs[0]["param_id"],"LegalBTC")
        state=S.load(self.root/"state/continuation.json")
        self.assertEqual(state["pair_context_wait"][H.PAIRS[1]]["state"],"WAIT_PAIR_CONTEXT")
        self.assertEqual(state["supply"]["jobs"][0],self.old)

    def test_runner_uses_per_item_cost2x_and_context_in_every_result(self):
        for pair in H.PAIRS[1:]:
            spec=self.spec(pair);job=self.replenish([spec])[0]
            code,calls,result=self.run_job(job);self.assertEqual(code,0);self.assertEqual(len(calls),4)
            context=I.resolve(self.root,job)
            for argv,tag,directory in calls:
                self.assertEqual(argv[argv.index("--datadir")+1],context["config"]["datadir"])
            for key in ("pair","pair_context_id","pair_context_manifest_sha256"):
                self.assertEqual(result[key],job[key]);self.assertEqual(result["input_binding"][key],job[key])
            self.assertEqual(len(result["walk_forward"]),2);self.assertNotIn("history_protocol",result)
            self.assertTrue((self.root/"items"/job["item"]/"config_cost2x.json").is_file())
            self.assertEqual((self.root/"config/qfthin_bt_2x.json").read_bytes(),self.original_2x)
            S.update_job(self.root,job["candidate_hash"],status="PACKAGED")


    def test_pack_both_context_reads_and_original_manifest_schema(self):
        spec=self.spec(H.PAIRS[1]);job=self.replenish([spec])[0];_,_,result=self.run_job(job)
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        key=Ed25519PrivateKey.generate()  # Isolated test key; never a field identity.
        from analysis_gate_v1 import AnalysisEvidenceRequired
        with patch.object(D,'use_light',return_value=False),self.assertRaises(AnalysisEvidenceRequired):
            P.package(self.root,job['item'],job['param_id'],key)
        sys.path.insert(0,str(ROOT/'tests'))
        from test_windows_supply_core import synthetic_analysis_contract,put
        synthetic_analysis_contract(self.root,result,I.resolve(self.root,job)['config_path'])
        put(self.root/'items'/job['item']/'result.json',result)
        with patch.object(D,"use_light",return_value=False),patch.object(I,"resolve",wraps=I.resolve) as resolve:
            out=P.package(self.root,job["item"],job["param_id"],key)
        self.assertGreaterEqual(resolve.call_count,2)
        for call in resolve.call_args_list:
            bound=call.args[1];self.assertEqual(bound["pair"],H.PAIRS[1]);self.assertEqual(bound["stage"],"IS")
        with zipfile.ZipFile(out["zip"]) as z:
            manifest=json.loads(z.read("manifest.json"));config=json.loads(z.read("config_fragment.json"));evidence=json.loads(z.read("evidence.json"))
            self.assertEqual(config["pairs"],[H.PAIRS[1]])
            self.assertEqual(set(manifest)-{"signature"},{"schema_version","producer_id","package_version","test","strategy_class","generated_at","expires_at","files"})
            self.assertTrue(manifest["test"]);self.assertEqual(evidence["pair_context_id"],job["pair_context_id"])
            self.assertEqual(z.read("strategy.py"),(self.root/("strategies/qfthin_"+job["param_id"].lower()+".py")).read_bytes())
        sys.path.insert(0,str(REF))
        try:
            from executor.intake_v1 import Intake
            hub=Intake((self.root/"synthetic-intake").resolve())
            pub=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
            hub.register("synthetic-pair-producer",pub,manifest,trusted_receipt_sha256="0"*64,receiver="Main")
            raw=Path(out["zip"]).read_bytes();first,again=hub.package(raw),hub.package(raw)
            self.assertEqual(first["status"],"VERIFIED");self.assertTrue(again["duplicate"])
            self.assertEqual(first["receipt_id"],again["receipt_id"])
        finally:sys.path.remove(str(REF))
        bad=deepcopy(result);bad["pair"]=H.PAIRS[2]
        with self.assertRaisesRegex(ValueError,"result_pair_context"):P.build_files(self.root,bad,job["param_id"])


    def test_cl0_new_specs_terminal_keys_and_legacy_btc_unchanged_shape(self):
        spec=self.spec(H.PAIRS[1]);row=spec["row"];semantic=spec["mechanism_semantic_sha256"]
        item={"param_id":spec["legacy_param_id"],"family":"trend","frozen_row":row,
            "native_mechanism_semantic_sha256":semantic,"native_mechanism_pair_key":H.candidate_identity_key(H.PAIRS[1],semantic),
            **{k:spec[k] for k in ("pair","pair_context_id","pair_context_manifest_sha256","source_sha256")}}
        value={"proposal_sha256":"f"*64,"proposal":{"kind":"SEPARATE_SELECTOR_CANDIDATE","candidates":[item]}}
        result=CL._specs(value,set())[0]
        for key in ("pair","pair_context_id","pair_context_manifest_sha256","source_sha256"):self.assertEqual(result[key],spec[key])
        self.assertEqual(CL._terminal_pair_key(result),item["native_mechanism_pair_key"])
        broken=deepcopy(value);broken["proposal"]["candidates"][0].pop("pair_context_id")
        with self.assertRaises(ValueError):CL._specs(broken,set())
        old=deepcopy(item)
        for key in ("pair_context_id","pair_context_manifest_sha256"):old.pop(key)
        old["pair"]=H.PAIRS[0];old["native_mechanism_pair_key"]=H.candidate_identity_key(H.PAIRS[0],semantic)
        old_result=CL._specs({"proposal_sha256":"f"*64,"proposal":{"kind":"L0_INFORMED_BTC_DEVELOPMENT_PROPOSAL","candidates":[old]}},set())[0]
        self.assertNotIn("pair",old_result);self.assertNotIn("source_sha256",old_result)
        self.assertEqual(CL._terminal_pair_key(old_result),old["native_mechanism_pair_key"])

    def test_current_and_fixed_legacy_science_pins_are_distinct_and_unknown_rejected(self):
        import l0_run_files_v1 as F
        raw=((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer/supply_core.py').read_bytes()
        self.assertEqual(F._science_ast(raw,F._S_FUNCTIONS,F._S_CONSTANTS),F._CURRENT_SCIENCE_S)
        self.assertNotEqual(F._CURRENT_SCIENCE_S,F._SCIENCE_S)
        installed=self.root/"producer";installed.mkdir(exist_ok=True)
        (installed/"supply_core.py").write_bytes(raw)
        import throughput as T
        for name,mod in (("historical_research_v1.py",H),("throughput.py",T)):
            (installed/name).write_bytes(Path(mod.__file__).read_bytes())
        self.assertEqual(F.PINS["supply_core.py"],S.digest(raw))
        with self.assertRaisesRegex(ValueError,"legacy_native_mapping_changed"):
            F._legacy_science(self.root)
        sys.path.insert(0,str(ROOT/'tests'))
        import r53_fixed_science_fixture as fixed_science
        frozen=fixed_science.modules();oldF=frozen['l0_run_files_v1']
        frozen_raw=(fixed_science.root()/'core/producer/supply_core.py').read_bytes()
        self.assertEqual(oldF._science_ast(frozen_raw,oldF._S_FUNCTIONS,oldF._S_CONSTANTS),oldF._SCIENCE_S)
        for name in oldF.PINS:
            (installed/name).write_bytes((fixed_science.root()/'core/producer'/name).read_bytes())
        self.assertEqual(oldF.PINS['supply_core.py'],S.digest(frozen_raw))
        oldF._legacy_science(self.root)
        # Only this reviewed implementation is recognized, not arbitrary later
        # code with unchanged semantics or a broad accepted-hash exemption.
        (installed/"supply_core.py").write_bytes(frozen_raw+b"\n# UNKNOWN_FUTURE_SOURCE\n")
        with self.assertRaisesRegex(ValueError,"legacy_native_mapping_changed"):
            oldF._legacy_science(self.root)


class R51FrozenPairPackaging(unittest.TestCase):
    """Original package/crypto assertions belong to the explicit fixed R51.

    The AST37 current consumer has no Gate38 and is not authorized for field
    packaging. This is historical compatibility, never current source or L4
    acceptance. All original assertions run unchanged in the frozen module.
    """
    def test_original_pair_package_contract_on_exact_frozen_R51(self):
        sys.path.insert(0, str(ROOT/'tests'))
        try:
            import r53_fixed_science_fixture as fixed_science
        finally:
            sys.path.remove(str(ROOT/'tests'))
        frozen = fixed_science.root()
        names = ('pack_new', 'pair_actual_runner', 'ast37_explicit_r51_pair_contract')
        previous = {name: sys.modules.get(name) for name in names}
        # Exercise the warm-cache case as well as restoring all old modules.
        # No current receiver operation or package acceptance is performed.
        import executor.intake_v1 as current_receiver
        self.assertEqual(Path(current_receiver.__file__).resolve(), ROOT/'executor/intake_v1.py')
        previous_executor = {name: value for name, value in sys.modules.items()
                             if name == 'executor' or name.startswith('executor.')}
        with fixed_science.scientific_import_scope(), patch.dict(os.environ, {'QF_PAIR_RUNTIME_REFERENCE_REPO': str(frozen)}):
            try:
                for name in names:
                    sys.modules.pop(name, None)
                for name in previous_executor:
                    sys.modules.pop(name, None)
                # The L0 helper prepends producer/ during its own import.
                # Packaging's historical contract is the exact core module;
                # bind it explicitly before importing the old package writer.
                module('contract_v1', frozen/'core/producer/contract_v1.py')
                legacy = module('ast37_explicit_r51_pair_contract', frozen/'tests/test_r41_pair_context_runtime.py')
                self.assertEqual(Path(legacy.S.__file__).resolve(), frozen/'core/producer/supply_core.py')
                self.assertEqual(Path(legacy.P.__file__).resolve(), frozen/'core/producer/pack_new.py')
                import executor.intake_v1 as frozen_receiver
                self.assertEqual(Path(frozen_receiver.__file__).resolve(), frozen/'executor/intake_v1.py')
                case = legacy.RuntimePairContext('test_pack_both_context_reads_and_original_manifest_schema')
                try:
                    case.setUp()
                    case.test_pack_both_context_reads_and_original_manifest_schema()
                finally:
                    case.doCleanups()
            finally:
                for name in list(sys.modules):
                    if name == 'executor' or name.startswith('executor.'):
                        sys.modules.pop(name, None)
                sys.modules.update(previous_executor)
                for name, value in previous.items():
                    if value is None:
                        sys.modules.pop(name, None)
                    else:
                        sys.modules[name] = value
        restored_executor = {name: value for name, value in sys.modules.items()
                             if name == 'executor' or name.startswith('executor.')}
        self.assertEqual(set(restored_executor), set(previous_executor))
        for name, value in previous_executor.items():
            self.assertIs(restored_executor[name], value)


if __name__ == "__main__":unittest.main()
