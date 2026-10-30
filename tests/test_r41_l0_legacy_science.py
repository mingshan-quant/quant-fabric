"""Fixed71 metadata with SYNTHETIC block values; never real D/L0 evidence.

No NumPy/FT/backtests run. The fixture deliberately tests custody predicates
using an approved-header-shaped private tree and synthetic execution receipts.
Actual Root header/summary/exit hashes remain a separate field acceptance.
"""
import ast
from copy import deepcopy
import hashlib
import itertools
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'),str(ROOT/"producer"),str(ROOT)]
import supply_core as S
import continuing_l0 as C
import continuing_plan as N
import historical_research_v1 as H
import throughput as T
from producer import l0_vectorized_v1 as L
from producer import l0_refinement_v1 as R
from producer import l0_run_files_v1 as F

# These positive old71 cases retain the exact R51 scientific contract. They
# must not silently re-sign old records with the R53 AST/source identity.
CURRENT_MODULES = dict(S=S, C=C, N=N, H=H, T=T, L=L, R=R, F=F)
sys.path.insert(0, str(ROOT/'tests'))
import r53_fixed_science_fixture as fixed_science
SCIENCE_ROOT = fixed_science.root()
_fixed = fixed_science.modules()
S, C, N, H, T, L, R, F = (_fixed[n] for n in ('supply_core','continuing_l0','continuing_plan',
    'historical_research_v1','throughput','l0_vectorized_v1','l0_refinement_v1','l0_run_files_v1'))

DATA=(
    ("BTC",725101,"fa4c7658a976515cc5bed023d5d5329942544e0f1a93e47ea3f54065d2e346c5"),
    ("ETH",717342,"892cb5401c5d6605ee71a53852d981bec8065472525001a5e34c0a129266bc95"),
    ("BNB",594028,"6a0b973b3ce320c560815db1af28fb2fcb25f03b09a91c3e4b17b3952e99eb10"))


def old_header():
    plan=L.freeze_plan(limit=10000,mode="PRODUCTION_HISTORY")
    inputs={"schema_version":1,"source_kind":"PRODUCTION_HISTORY","plan_sha256":plan["plan_sha256"],"as_of_ms":L.IS_END,"data":{}}
    for coin,size,sha in DATA:
        inputs["data"][coin+"/USDT:USDT"]={"storage":"FT_USERDATA","format":"JSON",
            "path":"futures/"+coin+"_USDT_USDT-1h-futures.json","bytes":size,"sha256":sha}
    selector=R.freeze_selector("7621d8976b5f6b781fd6d34649ee77a27d7d1e0741083f2e2f5dd25e2df57030")
    return {"run_id":F.LEGACY_71_RUN,"identity":deepcopy(F.LEGACY_71_IDENTITY),"plan":plan,"inputs":inputs,"selector":selector}


class Legacy(unittest.TestCase):
    """Explicit fixed-R51 old71 scientific success/refusal fixtures only."""
    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory();cls.reference=Path(cls.shared.name)
        cls.header=old_header();cls.run_id=F.LEGACY_71_RUN
        assert L._hash(L._raw(cls.header)+b"\n")==F.LEGACY_71_HEADER_SHA256
        folder=cls.reference/"run";folder.mkdir()
        (folder/"RUN.json").write_bytes(L._raw(cls.header)+b"\n")
        receipts={}
        for pair in L.PAIRS:
            entry=cls.header["inputs"]["data"][pair]
            receipts[pair]={"original_file_sha256":entry["sha256"],"original_file_bytes":entry["bytes"],
                "selected_json_sha256":L._hash(["SYNTHETIC_SELECTED_NOT_D",pair]),"selected_rows":6768,
                "selection_start_ms":L.IS_START-240*L.HOUR_MS,"selection_end_ms":L.IS_END}
        chain=L._hash(cls.header);index=0;processed=0
        for pair in L.PAIRS:
            stream=(row for row in L.candidates(cls.header["plan"]) if row["pair"]==pair)
            while True:
                chunk=list(itertools.islice(stream,32))
                if not chunk:break
                intent={"run_id":cls.run_id,"block_index":index,"previous_sha256":chain,"candidate_ids":[row["candidate_id"] for row in chunk]}
                rows=[{**row,"entry_signal_bars":3,"exit_signal_bars":2,"qualification":"NOT_GRANTED",
                    "native_research_runs":0,"fixture":"SYNTHETIC_COUNTS_NOT_REAL_HISTORY"} for row in chunk]
                result={"state":"L0_BLOCK_CALCULATED","plan_sha256":cls.header["plan"]["plan_sha256"],
                    "source_kind":"PRODUCTION_HISTORY","raw_source_sha256":receipts[pair]["selected_json_sha256"],
                    "source_ref":"ROOT_SPECIFIC_REPLACED_IN_SETUP","evaluation_bars":6528,
                    "processed_before_block":processed,"results":rows}
                # Setup rewrites this fixture-only path and rebuilds the chain.
                (folder/("block-%05d.intent.json"%index)).write_bytes(L._raw(intent)+b"\n")
                (folder/("block-%05d.result.json"%index)).write_bytes(L._raw(result)+b"\n")
                chain=L._hash(result);index+=1;processed+=len(chunk)
        cls.receipts=receipts;cls.block_count=index
    @classmethod
    def tearDownClass(cls):cls.shared.cleanup()

    def setUp(self):
        if getattr(self,'use_fixed_scope',True):
            scope=fixed_science.scientific_import_scope();scope.__enter__()
            self.addCleanup(scope.__exit__,None,None,None)
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.folder=self.root/"items/l0"/self.run_id;shutil.copytree(self.reference/"run",self.folder)
        producer=self.root/"producer";producer.mkdir()
        for name,module in (("supply_core.py",S),("historical_research_v1.py",H),("throughput.py",T)):
            shutil.copyfile(Path(module.__file__),producer/name)
        # Materialize synthetic results; no native signal/evaluation is called.
        chain=L._hash(self.header);processed=0
        for index in range(self.block_count):
            path=self.folder/("block-%05d.result.json"%index);result=json.loads(path.read_bytes())
            pair=result["results"][0]["pair"];entry=self.header["inputs"]["data"][pair]
            result["source_ref"]=str(F._path(self.root.parent/"quant-fabric/userdata/data",entry["path"]))
            intent=json.loads((self.folder/("block-%05d.intent.json"%index)).read_bytes());intent["previous_sha256"]=chain
            wrapper={"intent_sha256":L._hash(intent),"result":result,"result_sha256":L._hash(result)}
            (self.folder/("block-%05d.intent.json"%index)).write_bytes(L._raw(intent)+b"\n")
            path.write_bytes(L._raw(wrapper)+b"\n");chain=wrapper["result_sha256"];processed+=len(result["results"])
        summary={"schema_version":1,"run_id":self.run_id,"state":"COMPLETE_L0_NOT_NATIVE_RESEARCH",
            "plan_sha256":self.header["plan"]["plan_sha256"],"selector_sha256":self.header["selector"]["policy_sha256"],
            "inputs_sha256":L._hash(self.header["inputs"]),"source_kind":"PRODUCTION_HISTORY","candidate_count":processed,
            "block_count":self.block_count,"last_result_sha256":chain,"native_research_runs":0,"qualification":"NOT_GRANTED",
            "data_receipts":self.receipts}
        (self.folder/"SUMMARY.json").write_bytes(L._raw(summary)+b"\n")
        self.receipt={"status":"EXITED","binding":F.legacy_binding(self.root,self.run_id),"pid":555555,"born":100.0,
            "result":{"exit_code":0,"timed_out":False,"resource_stop":None}}
        (self.folder/"l0.execution.json").write_bytes(L._raw(self.receipt)+b"\n")
        self.proof={"run_id":self.run_id,"state":"NATIVE_PLAN_ACTIVE",
            "summary_sha256":L._hash((self.folder/"SUMMARY.json").read_bytes()),
            "execution_sha256":L._hash((self.folder/"l0.execution.json").read_bytes())}
        self.supply=types.SimpleNamespace(process_alive=lambda *args:False)

    def complete(self,**changes):
        args={"plan":self.header["plan"],"inputs":self.header["inputs"],"selector":self.header["selector"],
            "proof":self.proof,"supply":self.supply}
        return F.completed_legacy(self.root,self.run_id,**{**args,**changes})

    def test_storage_source_changed_old_completed_10000_is_read_only_reused(self):
        current=F.experiment(self.header["plan"],self.header["inputs"],self.header["selector"])
        self.assertNotEqual(current["run_id"],self.run_id)
        original={path.name:L._hash(path.read_bytes()) for path in self.folder.iterdir()}
        with patch.object(L,"scan_blocks",side_effect=AssertionError("old_science_recomputed")), \
            patch.object(L,"_block",side_effect=AssertionError("old_science_recomputed")):
            self.assertEqual(self.complete(),self.run_id)
            self.assertEqual(len(list(F.result_rows(self.root,self.run_id,legacy_proof=self.proof,supply=self.supply))),10000)
        self.assertEqual({path.name:L._hash(path.read_bytes()) for path in self.folder.iterdir()},original)
        self.assertEqual(len(list((self.root/"items/l0").iterdir())),1)

    def test_legacy_cannot_be_executed_or_resumed_after_io_release(self):
        with patch.object(L,"_features",side_effect=AssertionError("computed")):
            with self.assertRaisesRegex(ValueError,"read_only_no_recompute"):
                F.run_files(self.root,self.header["plan"],self.header["inputs"],self.header["selector"],
                    supply=self.supply,history=None,admit=lambda:True)

    def test_exact_plan_data_selector_change_is_not_storage_compatibility(self):
        for name in ("plan","inputs","selector"):
            value=deepcopy(self.header[name]);value["SYNTHETIC_CHANGED_REQUEST"]=True
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"scientific_request_changed"):
                self.complete(**{name:value})

    def test_other_legacy_profile_extra_source_or_changed_full_header_refused(self):
        path=self.folder/"RUN.json";original=path.read_bytes()
        for target in ("runtime_sources","l0_sources"):
            value=deepcopy(self.header);value["identity"][target]["extra.py"]="a"*64;path.write_bytes(L._raw(value)+b"\n")
            with self.assertRaisesRegex(ValueError,"header_not_allowed"):self.complete()
        path.write_bytes(original+b" ")
        with self.assertRaisesRegex(ValueError,"header_not_allowed"):self.complete()
        path.write_bytes(original)
        with self.assertRaisesRegex(ValueError,"run_not_allowed"):F.legacy_header(self.root,"f"*64)

    def test_unknown_or_running_or_timeout_exit_or_missing_proof_refused(self):
        path=self.folder/"l0.execution.json";original=path.read_bytes()
        variants=[]
        for status in ("RUNNING","STARTING","UNKNOWN"):
            row=deepcopy(self.receipt);row["status"]=status;variants.append(row)
        for key,value in (("exit_code",1),("exit_code",False),("timed_out",True),("resource_stop","memory_pressure")):
            row=deepcopy(self.receipt);row["result"][key]=value;variants.append(row)
        row=deepcopy(self.receipt);row["binding"]="f"*64;variants.append(row)
        for row in variants:
            path.write_bytes(L._raw(row)+b"\n");proof=deepcopy(self.proof);proof["execution_sha256"]=L._hash(path.read_bytes())
            with self.assertRaisesRegex(ValueError,"exit_not_confirmed"):self.complete(proof=proof)
        path.write_bytes(original)
        for state in ("RECONCILE_REQUIRED","CHILD_STARTING","WAIT_RESOURCE"):
            proof=deepcopy(self.proof);proof["state"]=state
            with self.assertRaisesRegex(ValueError,"completed_proof_required"):self.complete(proof=proof)
        for alive in (True,None):
            with self.assertRaisesRegex(ValueError,"exit_not_confirmed"):
                self.complete(supply=types.SimpleNamespace(process_alive=lambda *args:alive))
        path.unlink()
        with self.assertRaises(FileNotFoundError):self.complete()

    def test_missing_block_summary_or_pointer_hash_cannot_return_partial_rows(self):
        proof=deepcopy(self.proof);proof["summary_sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"proof_hash"):self.complete(proof=proof)
        path=self.folder/"block-00001.result.json";raw=path.read_bytes();path.unlink()
        with self.assertRaisesRegex(ValueError,"complete_block_set_identity"):self.complete()
        path.write_bytes(raw)
        (self.folder/"SUMMARY.json").unlink()
        with self.assertRaises(FileNotFoundError):self.complete()

    def test_numeric_source_or_native_mapping_change_cannot_use_old_science(self):
        path=self.root/"producer/supply_core.py";source=path.read_bytes()
        changed=source.replace(b'fast, slow = int(row["ema_fast"]), int(row["ema_slow"])',
            b'fast, slow = int(row["ema_fast"])+1, int(row["ema_slow"])')
        self.assertNotEqual(changed,source);path.write_bytes(changed)
        with patch.dict(F.PINS,{"supply_core.py":L._hash(changed)}):
            with self.assertRaisesRegex(ValueError,"native_mapping_changed"):self.complete()
        path.write_bytes(source)
        fake=self.root/"different-l0.py";fake.write_bytes(Path(L.__file__).read_bytes()+b"\n# changed numeric source\n")
        with patch.object(L,"__file__",str(fake)):
            with self.assertRaisesRegex(ValueError,"numeric_source_changed"):self.complete()

    def test_io_only_source_changes_keep_mathematical_ast_but_selector_change_does_not(self):
        self.assertEqual(F._science_ast((SCIENCE_ROOT/'core/producer/supply_core.py').read_bytes(),F._S_FUNCTIONS,F._S_CONSTANTS),F._SCIENCE_S)
        raw=Path(R.__file__).read_bytes();self.assertEqual(F._science_ast(raw,F._R_FUNCTIONS,F._R_CONSTANTS),F._SCIENCE_R)
        fake=self.root/"changed-r.py";fake.write_bytes(raw.replace(b'"candidate_count": 15',b'"candidate_count": 16'))
        with patch.object(R,"__file__",str(fake)):
            with self.assertRaisesRegex(ValueError,"selector_or_mapping_changed"):self.complete()

    def test_parent_calibrate_uses_persisted_run_before_new_runner_or_directory(self):
        state={"l0_refinement":deepcopy(self.proof)}
        before=set((self.root/"items/l0").iterdir())
        with patch.object(C,"F",F),patch.object(C,"S",self.supply), \
            patch.object(C,"_runner",side_effect=AssertionError("must_not_spawn_or_rebind")):
            actual=C._calibrate(self.root,state,self.header["plan"],self.header["inputs"],self.header["selector"])
        self.assertEqual(actual,self.run_id);self.assertEqual(state["l0_refinement"],self.proof)
        self.assertEqual(set((self.root/"items/l0").iterdir()),before)

    def test_orphan_legacy_directory_does_not_self_authorize_new_scan(self):
        with patch.object(C,"F",F),patch.object(C,"_runner",side_effect=AssertionError("must_not_spawn")):
            with self.assertRaisesRegex(ValueError,"orphan_legacy_science_no_recompute"):
                C._calibrate(self.root,{},self.header["plan"],self.header["inputs"],self.header["selector"])

    def test_old_fifteen_seen_comes_from_expanded_jobs_and_next_fifteen_does_not_repeat(self):
        basis={"pair":L.PAIRS[0],"timeframe":"1h","timerange":H.IS_RANGE,"engine_version":"2026.9",
            "data_sha256":{"SYNTHETIC_BINDING_NOT_D":"a"*64},"config_sha256":"b"*64,
            "evaluation_sha256":"c"*64,"costs_sha256":"d"*64}
        def choose(seen,parent):
            return R.select_next(F.result_rows(self.root,self.run_id,legacy_proof=self.proof,supply=self.supply),
                self.header["selector"],seen_native_pair_keys=seen,supply=S,history=H,
                actual_parent_plan_id=parent,basis=basis,l0_run_id=self.run_id,source_kind="PRODUCTION_HISTORY")
        first=choose(set(),"6"*64);self.assertEqual(first["proposal"]["candidate_count"],15)
        old={"item":"1","candidate_hash":"1"*64,"param_id":"OldBudget","status":"FAILED",
            "historical_version":"a"*64,"history_stage_charges":{"main":{"cpu_seconds":7200,"wall_seconds":3600}}}
        text=S.render(H.frozen_row("trend"),old["param_id"]).encode();old["strategy_sha256"]=S.digest(text)
        S.exclusive(self.root/"strategies/qfthin_oldbudget.py",text)
        jobs=[old]
        for index,candidate in enumerate(first["proposal"]["candidates"],2):
            text=S.render(candidate["frozen_row"],candidate["param_id"]).encode()
            S.exclusive(self.root/("strategies/qfthin_"+candidate["param_id"].lower()+".py"),text)
            jobs.append({"item":str(index),"candidate_hash":L._hash(["SYNTHETIC_NATIVE_JOB",index]),
                "param_id":candidate["param_id"],"strategy_sha256":S.digest(text),"status":"PACKAGED",
                "delivery_kind":"RESEARCH_RESULT","research_purpose":"DEVELOPMENT_ONLY","research_exit":0,
                "continuing_plan_id":first["proposal_sha256"],"mechanism_semantic_sha256":candidate["native_mechanism_semantic_sha256"],
                "result_sha256":L._hash(["SYNTHETIC_RESULT",index]),"pid":1000+index,"born":1000.0+index,
                "opaque_original_fields":"x"*25000})
        state={"supply":{"version":S.VERSION,"jobs":jobs,"last_batch":"B100"},
            "historical_research":{"version":"a"*64},"l0_refinement":deepcopy(self.proof)}
        S.atomic(self.root/"state/continuation.json",state)
        store=S._job_store();view=S.load(self.root/"state/continuation.json")
        # Synthetic closure acknowledgements exercise storage only; strict real
        # D receipts are separately tested in the integration suite.
        store.save(self.root,view,atomic=S.atomic,exclusive=S.exclusive,compact_at=1,
            eligible=lambda job:{"policy":"ACCEPTED_DEVELOPMENT_LIGHT_RESULT_V1","fixture":"SYNTHETIC_ONLY"})
        physical=store.decoded((self.root/"state/continuation.json").read_bytes())
        self.assertEqual(len(physical["supply"]["jobs"]),1)
        restored=S.jobs(self.root);self.assertEqual(len(restored),16)
        self.assertEqual(sum(x["cpu_seconds"] for j in restored for x in j.get("history_stage_charges",{}).values()),7200)
        seen=N._seen(self.root,restored)
        expected={row["native_mechanism_pair_key"] for row in first["proposal"]["candidates"]}
        self.assertTrue(expected<=seen)
        with patch.object(L,"_block",side_effect=AssertionError("old_science_recomputed")):
            second=choose(seen,first["proposal_sha256"])
        self.assertEqual(second["proposal"]["candidate_count"],15)
        self.assertFalse(expected&{row["native_mechanism_pair_key"] for row in second["proposal"]["candidates"]})


class CurrentLegacyRefusal(unittest.TestCase):
    """Current source remains observed alongside the fixed historical cases."""
    def test_current_source_does_not_rebind_frozen_old71_science(self):
        current = CURRENT_MODULES['F']
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);producer=root/'producer';producer.mkdir()
            for name in current.PINS:
                shutil.copyfile(ROOT/'core/producer'/name,producer/name)
            before={p.name:p.read_bytes() for p in producer.iterdir()}
            with self.assertRaisesRegex(ValueError,'l0_legacy_native_mapping_changed'):
                current._legacy_science(root)
            self.assertEqual(before,{p.name:p.read_bytes() for p in producer.iterdir()})
    def test_current_native_loader_cannot_execute_frozen_old_science(self):
        current = CURRENT_MODULES['F']
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);producer=root/'producer';producer.mkdir()
            for name in current.PINS:
                shutil.copyfile(SCIENCE_ROOT/'core/producer'/name,producer/name)
            with self.assertRaisesRegex(ValueError,'l0_runtime_source_pin'):
                current.load_native(root)

if __name__=="__main__":unittest.main()
