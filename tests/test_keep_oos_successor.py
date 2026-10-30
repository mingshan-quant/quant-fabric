"""Synthetic original KEEP→OOS control tests; never claim field research."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNTIME = Path(os.environ.get("QF_WINDOWS_RUNTIME", (Path(__file__).resolve().parents[1] / ("core" if (Path(__file__).resolve().parents[1] / "core").is_dir() else "producer/windows_runtime"))))
sys.path.insert(0, str(RUNTIME / "producer"))
import supply_core as S
import consume_feedback as F
import loop as L

def put(path, obj): S.atomic(path, obj)

def fixture(root):
    rules = {"ranges":{"in_sample":"20250601-20260228","out_of_sample_reserved":"20260301-20260731"},
        "params":{"consumption":"REJECT -> next declared param on in-sample; KEEP -> same param promoted to reserved out-of-sample; KEEP on out-of-sample -> next declared param on in-sample"},
        "costs":{"fee_declared":0.0005,"fee_doubled":0.001,"funding_rate":"UNKNOWN"},
        "keep_rules":{"min_trades":20,"min_profit_total_abs_usdt":0,"min_profit_factor":1.05,"max_drawdown_abs_usdt":50},
        "engine":{"version_expected":"2026.9"}}
    put(root/"freeze/rules.json",rules)
    row={"param_id":"BO1","ema_fast":20,"ema_slow":10,"minimal_roi":"0.02","stoploss":"-0.035"}
    put(root/"freeze/freeze_manifest.json",{"variants":[row]})
    put(root/"freeze/batch8.json",{"candidates":[dict(row,timerange="20250601-20250831")]})
    put(root/"freeze/batch9.json",{"candidates":[dict(row,timerange="20251001-20260131")]})
    put(root/"config/qfthin_bt.json",{"datadir":str(root/"data"),"exchange":{"pair_whitelist":["BTC/USDT:USDT"]}})
    for name in S.DATA_NAMES:
        path=root/"data/futures"/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b"[]")
    jobs=S.replenish(root)
    for job in jobs: S.update_job(root,job["candidate_hash"],status="PACKAGED")
    return jobs

def result_for(root,job):
    m={"exit_code":0,"resource_stop":None,"metrics":{"trades":22,"Absolute profit":1.731,"Profit factor":1.08,"Absolute drawdown":7.433}}
    value={"item":job["item"],"param_id":job["param_id"],"stage":"IS","timerange":job["timerange"],
        "research_status":"COMPLETE","replay":False,"strategy_class":"QFThin"+job["param_id"],
        "engine_version":"2026.9","candidate_hash":job["candidate_hash"],
        "main":copy.deepcopy(m),"cost2x":copy.deepcopy(m),"walk_forward":[copy.deepcopy(m),copy.deepcopy(m)],
        "input_binding":{k:job[k] for k in ("strategy_sha256","data_sha256","config_sha256","evaluation_sha256")}}
    put(root/"items"/job["item"]/"result.json",value)
    return value

def event():
    return {"event_id":"round-"+S.digest({"run_id":"synthetic-run","event_type":"ROUND_CLOSED","sequence":1}),
        "run_id":"synthetic-run","sequence":1,"trade_id":1,
        "result_type":"ROUND_CLOSED","event_type":"ROUND_CLOSED","reconcile":"PASS","package_sha256":"a"*64,
        "strategy_class":"DiagSynthetic","entry_order_id":"dry_run_synthetic-entry","exit_order_id":"dry_run_synthetic-exit",
        "entry_order_ids":["dry_run_synthetic-entry"],"exit_order_ids":["dry_run_synthetic-exit"],
        "pair":"ETH/USDT:USDT","mode":"DRYRUN","qualification":"NOT_EVALUATED",
        "snapshot_sha256":"b"*64,"observed_at":"2026-10-23T19:03:00Z",
        "closed_at":"2026-10-23T19:02:56.100000Z"}

class KeepOOSTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.jobs=fixture(self.root);self.job=self.jobs[0]
        self.result=result_for(self.root,self.job)
        self.result_path=self.root/"items"/self.job["item"]/"result.json"
    def tearDown(self): self.tmp.cleanup()
    def write_result(self): put(self.result_path,self.result)
    def test_same_parameter_strategy_costs_and_reserved_oos_with_unknown_timeout(self):
        old=[(self.root/f"freeze/batch{n}.json").read_bytes() for n in (8,9)]
        created=S.replenish(self.root)
        self.assertEqual(len(created),1);job=created[0]
        for field in ("param_id","strategy_sha256","config_sha256","evaluation_sha256","data_sha256"):
            self.assertEqual(job[field],self.job[field])
        self.assertEqual((job["stage"],job["timerange"]),("OOS","20260301-20260731"))
        self.assertEqual(job["source_is_item"],self.job["item"])
        self.assertEqual(job["source_is_result_sha256"],S.file_hash(self.result_path))
        self.assertEqual(job["timed_out_coverage"],["UNKNOWN"]*4)
        self.assertEqual(old,[(self.root/f"freeze/batch{n}.json").read_bytes() for n in (8,9)])
        batch=S.load(self.root/"freeze"/(job["batch_id"].lower().replace("b","batch",1)+".json"))
        self.assertEqual(batch["selection_rule"],"ORIGINAL_KEEP_TO_UNCHANGED_OOS")
    def test_two_is_keeps_same_coordinate_validate_once(self):
        result_for(self.root,self.jobs[1])
        created=S.replenish(self.root)
        self.assertEqual(len(created),1)
        S.update_job(self.root,created[0]["candidate_hash"],status="PACKAGED")
        self.assertEqual(S.replenish(self.root),[])
    def test_explicit_timeout_resource_stop_and_nonzero_exit_block(self):
        original=copy.deepcopy(self.result)
        for update in ({"timed_out":True},{"resource_stop":"memory_guard"},{"exit_code":9}):
            self.result=copy.deepcopy(original);self.result["cost2x"].update(update);self.write_result()
            self.assertEqual(S.replenish(self.root),[])
    def test_keep_thresholds_are_frozen_and_nonfinite_rejected(self):
        original=copy.deepcopy(self.result)
        for k,v in (("trades",19),("trades",True),("trades",22.5),("Absolute profit",0),
                    ("Profit factor",1.04),("Absolute drawdown",50.01)):
            self.result=copy.deepcopy(original);self.result["main"]["metrics"][k]=v;self.write_result()
            self.assertEqual(S.replenish(self.root),[])
    def test_failed_replay_wrong_candidate_or_strategy_class_block(self):
        original=copy.deepcopy(self.result)
        for update in ({"research_status":"FAILED"},{"replay":True},{"candidate_hash":"b"*64},{"strategy_class":"Other"}):
            self.result=dict(copy.deepcopy(original),**update);self.write_result()
            self.assertEqual(S.replenish(self.root),[])
    def test_binding_changes_cannot_wrap_old_result_as_new_validation(self):
        for rel in ("config/qfthin_bt.json","freeze/rules.json"):
            path=self.root/rel;before=path.read_bytes();value=S.load(path)
            value["synthetic_changed"]=True;put(path,value)
            self.assertEqual(S.replenish(self.root),[])
            path.write_bytes(before)
        path=self.root/"data/futures"/S.DATA_NAMES[0];before=path.read_bytes();path.write_bytes(b"[1]")
        # Whole-file changes can currently affect ordinary IS supply; this test isolates the OOS gate.
        state=S.state_locked(self.root);rules=S.load(self.root/"freeze/rules.json")
        self.assertEqual(S.keep_validation_options(self.root,state,rules,S.data_identity(self.root,rules)),[])
        path.write_bytes(before)
        strategy=self.root/("strategies/qfthin_%s.py"%self.job["param_id"].lower())
        strategy.write_text("# changed")
        with self.assertRaisesRegex(ValueError,"keep_strategy_changed"): S.replenish(self.root)
    def test_prior_oos_failed_or_reserved_never_recomputed(self):
        created=S.replenish(self.root);S.update_job(self.root,created[0]["candidate_hash"],status="FAILED")
        self.assertEqual(S.replenish(self.root),[])
    def test_prior_alias_oos_result_prevents_same_coordinate_replay(self):
        path=self.root/"strategies/qfthin_alias.py"
        source=(self.root/("strategies/qfthin_%s.py"%self.job["param_id"].lower())).read_text()
        path.write_text(source.replace("QFThin"+self.job["param_id"],"QFThinAlias"))
        put(self.root/"items/91/result.json",{"param_id":"Alias","stage":"OOS","timerange":"20260301-20260731","research_status":"FAILED"})
        self.assertEqual(S.replenish(self.root),[])
    def test_unknown_prior_oos_strategy_is_not_treated_as_no_attempt(self):
        put(self.root/"items/91/result.json",{"param_id":"Unknown","stage":"OOS","timerange":"20260301-20260731"})
        jobs=copy.deepcopy(S.jobs(self.root))
        results={p:p.read_bytes() for p in (self.root/"items").glob("*/result.json")}
        self.assertEqual(S.replenish(self.root),[])
        state=S.load(self.root/"state/continuation.json")
        self.assertEqual(state["action"],"IDLE_FROZEN_RANGE_EXHAUSTED")
        self.assertEqual(state["oos_semantic_wait"]["state"],"WAIT_OOS_SEMANTIC_EVIDENCE")
        self.assertEqual(state["oos_semantic_wait"]["source"],"UNKNOWN")
        self.assertEqual(state["oos_semantic_wait"]["reason"],"prior_oos_strategy_unknown")
        self.assertEqual(S.jobs(self.root),jobs)
        self.assertEqual({p:p.read_bytes() for p in (self.root/"items").glob("*/result.json")},results)
    def test_original_rule_absent_or_overlap_does_not_enable(self):
        path=self.root/"freeze/rules.json";rules=S.load(path);rules.pop("params");put(path,rules)
        self.assertEqual(S.replenish(self.root),[])
    def test_historical_feedback_gets_first_oos_and_old_record_preserved(self):
        row=event();key=S.digest([row["run_id"],"ROUND_CLOSED",1])
        old={"event_id":row["event_id"],"run_id":row["run_id"],"sequence":1,"result":"NO_UNTRIED_FROZEN_IS_CANDIDATE",
            "consumed_at":"2026-10-23T19:03:15.922812Z","successor_batches":[],"successor_candidates":[]}
        put(self.root/"state/feedback_consumed.json",{"result_events":{key:old},"cursor_by_run":{row["run_id"]:1},"consumed":[]})
        self.assertEqual(S.replenish(self.root),[])
        report=F.consume(self.root,{"simulation":{"result_events":[row]}})
        self.assertEqual(report["resumed_results"],1)
        self.assertEqual((report["durably_received"],report["applied_results"]),(1,0))
        saved=S.load(self.root/"state/feedback_consumed.json")
        self.assertEqual(saved["result_events"][key],old)
        self.assertEqual(saved["cursor_by_run"][row["run_id"]],1)
        self.assertEqual(saved["successor_followups"][key]["application"],"RESERVED_NOT_YET_APPLIED")
        self.assertEqual(saved["successor_followups"][key]["successor_completion"],"INCOMPLETE")
        self.assertEqual(saved["successor_followups"][key]["successor_observation"]["candidates"][0]["state"],"NOT_YET_COMPLETED")
        self.assertFalse(saved["successor_followups"][key]["G2_improvement"])
        oos=[j for j in S.jobs(self.root) if j["stage"]=="OOS"]
        self.assertEqual(len(oos),1);self.assertEqual(oos[0]["parent_feedback"]["event_id"],row["event_id"])
        self.assertEqual(F.consume(self.root,{"simulation":{"result_events":[row]}})["resumed_results"],0)
    def test_crash_after_oos_intent_recovers_same_job_batch_and_strategy(self):
        original=S._finish_intent;calls=[0]
        def crash(root,state):
            calls[0]+=1
            if calls[0]==2: raise RuntimeError("synthetic_after_intent")
            return original(root,state)
        with patch.object(S,"_finish_intent",crash):
            with self.assertRaises(RuntimeError): S.replenish(self.root)
        self.assertEqual(len([j for j in S.jobs(self.root) if j["stage"]=="OOS"]),1)
        self.assertEqual(S.replenish(self.root),[])
    def test_original_loop_receives_oos_without_second_runner(self):
        created=S.replenish(self.root);captured=[]
        def run(root,job):
            captured.append(job);S.update_job(root,job["candidate_hash"],status="FAILED",research_exit=7);return 7
        L.iteration(self.root,run=run,guard=lambda r:{"ok":True},
                    package_fn=lambda *a:self.fail("failed test child cannot package"))
        self.assertEqual(len(captured),1);self.assertEqual(captured[0]["stage"],"OOS")
        self.assertEqual(captured[0]["param_id"],self.job["param_id"])

if __name__=="__main__": unittest.main()

