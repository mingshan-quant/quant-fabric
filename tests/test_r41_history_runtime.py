"""Real runner/control code with synthetic candles/engine/resource sampler.

This proves invocation, stage/recovery, old-path compatibility, and bindings.
It does not certify Freqtrade installation, real resource performance or profit.
"""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
PRODUCER=(ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'
sys.path.insert(0,str(PRODUCER))
# Explicit reviewed helper source for the CI -I per-file entry point.
sys.path.insert(1,str(ROOT/"producer"))
import supply_core as S
import input_versions as I
import historical_research_v1 as H
import history_runtime as R
spec=importlib.util.spec_from_file_location("actual_research_runner",(ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'runner/research_item.py')
RUN=importlib.util.module_from_spec(spec);spec.loader.exec_module(RUN)


class HistoryRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for name in ("freeze","config","data/original/futures","items","strategies","user_data/backtest_results"):
            (self.root/name).mkdir(parents=True,exist_ok=True)
        self.cfg={"datadir":str(self.root/"data/original"),"timeframe":"1h","trading_mode":"futures","fee":0.0005,
                  "exchange":{"pair_whitelist":[H.PAIRS[0]]}}
        self.rules={"ranges":{"in_sample":H.IS_RANGE,"out_of_sample_reserved":H.OLD_OOS},
                    "engine":{"version_expected":"2026.9"},"costs":{"fee_declared":0.0005,"funding_rate":"frozen existing data; application UNKNOWN"},
                    "keep_rules":{"note":"KEEP only advances validation stage; not live qualification"}}
        S.atomic(self.root/"config/qfthin_bt.json",self.cfg)
        S.atomic(self.root/"freeze/rules.json",self.rules)
        S.atomic(self.root/"freeze/review.json",{"reviewed":True,"fixture":True})
        S.atomic(self.root/"freeze/resource.json",{"authority":"synthetic_existing_authority"})
        S.atomic(self.root/"freeze/old_trials.json",{"complete":True,"cumulative_search_count":0,"trials":[]})
        start,end=H._interval(H.IS_RANGE)
        from datetime import timedelta
        left=int((start-timedelta(hours=240)).timestamp()*1000);right=int(end.timestamp()*1000)
        pins={}
        for kind in ("futures","mark","funding_rate"):
            step=8*3600000 if kind=="funding_rate" else 3600000
            rows=[[stamp,0.0001] if kind=="funding_rate" else [stamp,100,101,99,100,10] for stamp in range(left,right,step)]
            p=self.root/("data/original/futures/BTC_USDT_USDT-1h-"+kind+".json")
            p.write_bytes(S.canonical(rows)+b"\n")
            pins[p.name]={"bytes":p.stat().st_size,"sha256":S.file_hash(p)}
        self.request={"version":R.VERSION,"reviewed_by_existing_authority":True,"engine_version":"2026.9",
          "authority":{"kind":"R41_CONTINUING_OWNER","source_sha256":R.OWNER_R41_SHA256},
          "expires_at":(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
          "review_receipt":self.pin("freeze/review.json"),"resource_receipt":self.pin("freeze/resource.json"),
          "rules":self.pin("freeze/rules.json"),"config":self.pin("config/qfthin_bt.json"),"old_trials":self.pin("freeze/old_trials.json"),
          "pairs":{H.PAIRS[0]:pins},"budget":{"cpu_seconds":7200,"wall_seconds":10800,"max_candidates":36}}

    def pin(self,p):return {"path":p,"sha256":S.file_hash(self.root/p)}

    def activate(self):return R.activate(self.root,self.request)

    def replenish(self):
        # Synthetic legal wait, never a production assertion about current UTC.
        with patch.object(I,"make_plan",return_value={"ready":False,"reason":"WAIT_TWO_UNUSED_CLOSED_UTC_DAYS"}), \
             patch.object(S,"catalogue",return_value=([],self.rules,{})):
            # This suite isolates the original finite historical protocol.
            # R41 continuing plans are covered by test_r41_continuing_plan.
            return S.replenish(self.root, include_continuing=False)

    def test_default_inactive_and_real_data_pin_gap_reject(self):
        self.assertEqual(self.replenish(),[])
        name=next(iter(self.request["pairs"][H.PAIRS[0]]))
        self.request["pairs"][H.PAIRS[0]][name]["sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"actual_data_pin"):self.activate()
        self.assertNotIn("historical_research",S.load(self.root/"state/continuation.json",{}))
        p=self.root/"data/original/futures"/name
        rows=json.loads(p.read_bytes());rows.pop(30);p.write_bytes(S.canonical(rows)+b"\n")
        self.request["pairs"][H.PAIRS[0]][name]={"sha256":S.file_hash(p),"bytes":p.stat().st_size}
        with self.assertRaisesRegex(ValueError,"data_gap"):self.activate()

    def test_review_budget_and_old_trial_coverage_fail_closed(self):
        self.request["authority"]["source_sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"authority_source_unknown"):self.activate()
        self.request["authority"]["source_sha256"]=R.OWNER_R41_SHA256
        self.request["budget"]["cpu_seconds"]=7201
        with self.assertRaisesRegex(ValueError,"history_budget"):self.activate()
        self.request["budget"]["cpu_seconds"]=7200
        S.atomic(self.root/"items/1/result.json",{"param_id":"P1","stage":"IS","timerange":H.IS_RANGE})
        with self.assertRaisesRegex(ValueError,"old_trials_missing"):self.activate()

    def test_continuing_owner_does_not_require_new_expiry_receipt_files_or_bool(self):
        for name in ("expires_at","review_receipt","resource_receipt","reviewed_by_existing_authority"):
            self.request.pop(name)
        self.assertTrue(self.activate())
        self.assertIsNone(R.authority_error(self.root,self.request))

    def test_existing_resource_expiry_and_revocation_checked_even_without_request_expiry(self):
        self.request.pop("expires_at")
        S.atomic(self.root/"freeze/resource.json",{"status":"ACTIVE","expires_at":"2000-01-01T00:00:00Z"})
        self.request["resource_receipt"]=self.pin("freeze/resource.json")
        with self.assertRaisesRegex(ValueError,"resource_expired"):self.activate()
        S.atomic(self.root/"freeze/resource.json",{"status":"REVOKED"})
        self.request["resource_receipt"]=self.pin("freeze/resource.json")
        with self.assertRaisesRegex(ValueError,"resource_inactive"):self.activate()

    def test_84_records_63_unique_trials_preserve_search_count_63(self):
        rows=[]
        for i in range(63):
            param="Old"+str(i); coordinate=H.frozen_row("trend");coordinate.update(ema_fast=i+2,ema_slow=i+70)
            raw=S.render(coordinate,param).encode()
            (self.root/("strategies/qfthin_"+param.lower()+".py")).write_bytes(raw)
            rows.append({"classification":"RESEARCH_ITEM","trial_id":"original-item-"+str(i),"param_id":param,
                        "pair":H.PAIRS[0],"stage":"IS","timerange":H.IS_RANGE,"strategy_sha256":S.digest(raw)})
        rows+=rows[:21]
        (self.root/"records").mkdir(exist_ok=True)
        (self.root/"records/qfthin_research.jsonl").write_bytes(b"".join(S.canonical(r)+b"\n" for r in rows))
        S.atomic(self.root/"freeze/old_trials.json",{"complete":True,"record_count":84,"unique_trial_count":63,
                    "cumulative_search_count":63,"trials":rows})
        self.request["old_trials"]=self.pin("freeze/old_trials.json")
        inventory,_=R.trial_inventory(self.root,self.request["old_trials"])
        self.assertEqual(len(S.legacy_attempts(self.root)),63)
        self.assertEqual((inventory["record_count"],inventory["unique_trial_count"],inventory["cumulative_search_count"]),(84,63,63))

    def test_exact_240_hour_preheat_rows_and_8_hour_funding_grid(self):
        _,binding=R.selected_data(self.root,H.PAIRS[0],self.request["pairs"][H.PAIRS[0]],self.cfg)
        self.assertEqual(binding["futures"]["rows"],6768)
        self.assertEqual(binding["mark"]["rows"],6768)
        self.assertEqual(binding["funding_rate"]["rows"],846)
        start,end=H._interval(H.IS_RANGE)
        self.assertEqual(int((end-start).total_seconds()/3600),6528)

    def test_one_original_trial_cannot_bind_two_strategies(self):
        rows=[]
        for param in ("AliasA", "AliasB"):
            raw=S.render(H.frozen_row("trend"),param).encode()
            (self.root/("strategies/qfthin_"+param.lower()+".py")).write_bytes(raw)
            rows.append({"trial_id":"same-original-item", "param_id":param,
                "pair":H.PAIRS[0],"stage":"IS","timerange":H.IS_RANGE,"strategy_sha256":S.digest(raw)})
        S.atomic(self.root/"freeze/old_trials.json",{"complete":True,"cumulative_search_count":1,"trials":rows})
        with self.assertRaisesRegex(ValueError,"old_trial_identity_conflict"):
            R.trial_inventory(self.root,self.pin("freeze/old_trials.json"))

    def test_funding_raw_millisecond_offsets_preserved_not_rounded(self):
        name="BTC_USDT_USDT-1h-funding_rate.json"
        path=self.root/"data/original/futures"/name
        rows=json.loads(path.read_bytes())
        rows[0][0]+=16;rows[1][0]-=1;rows[-1][0]+=1
        raw=S.canonical(rows)+b"\n";path.write_bytes(raw)
        self.request["pairs"][H.PAIRS[0]][name]={"sha256":S.digest(raw),"bytes":len(raw)}
        output,binding=R.selected_data(self.root,H.PAIRS[0],self.request["pairs"][H.PAIRS[0]],self.cfg)
        self.assertEqual(json.loads(output[name]),rows)
        self.assertEqual(path.read_bytes(),raw)
        b=binding["funding_rate"]
        self.assertEqual((b["rows"],b["raw_offset_min_ms"],b["raw_offset_max_ms"],b["raw_offset_nonzero_rows"]),(846,-1,16,3))
        self.assertIs(b["raw_timestamps_modified"],False)

    def test_unconsumed_funding_26ms_does_not_block_frozen_slice(self):
        name="BTC_USDT_USDT-1h-funding_rate.json"
        path=self.root/"data/original/futures"/name
        original=json.loads(path.read_bytes())
        # Actual field source row at 2026-08-28, outside the frozen old IS.
        rows=original+[[1787875200026,0.0001]]
        raw=S.canonical(rows)+b"\n";path.write_bytes(raw)
        self.request["pairs"][H.PAIRS[0]][name]={"sha256":S.digest(raw),"bytes":len(raw)}
        output,binding=R.selected_data(self.root,H.PAIRS[0],self.request["pairs"][H.PAIRS[0]],self.cfg)
        self.assertEqual(json.loads(output[name]),original)
        self.assertEqual(path.read_bytes(),raw)
        self.assertEqual(binding["funding_rate"]["rows"],846)
        # Outside rows still must have valid numeric schema and source order.
        rows[-1][1]=float("nan");raw=json.dumps(rows,separators=(",", ":")).encode()+b"\n";path.write_bytes(raw)
        self.request["pairs"][H.PAIRS[0]][name]={"sha256":S.digest(raw),"bytes":len(raw)}
        with self.assertRaisesRegex(ValueError,"history_data_schema"):
            R.selected_data(self.root,H.PAIRS[0],self.request["pairs"][H.PAIRS[0]],self.cfg)

    def test_funding_tolerance_does_not_accept_gaps_duplicates_or_large_offsets(self):
        name="BTC_USDT_USDT-1h-funding_rate.json";path=self.root/"data/original/futures"/name
        original=json.loads(path.read_bytes())
        from copy import deepcopy
        for mode in ("17ms","minute","duplicate_slot","missing_slot","hourly_jitter"):
            rows=deepcopy(original)
            if mode=="17ms":rows[2][0]+=17
            elif mode=="minute":rows[2][0]+=60000
            elif mode=="duplicate_slot":rows[2][0]=rows[1][0]+1
            elif mode=="missing_slot":rows.pop(2)
            else:
                hourly=self.root/"data/original/futures/BTC_USDT_USDT-1h-futures.json"
                hr=json.loads(hourly.read_bytes());hr[2][0]+=1
                body=S.canonical(hr)+b"\n";hourly.write_bytes(body)
                self.request["pairs"][H.PAIRS[0]][hourly.name]={"sha256":S.digest(body),"bytes":len(body)}
            raw=S.canonical(rows)+b"\n";path.write_bytes(raw)
            self.request["pairs"][H.PAIRS[0]][name]={"sha256":S.digest(raw),"bytes":len(raw)}
            with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,"history_data_(timestamp_alignment|gap)"):
                R.selected_data(self.root,H.PAIRS[0],self.request["pairs"][H.PAIRS[0]],self.cfg)

    def test_two_exhaustions_then_ready_input_uses_original_advance(self):
        self.activate()
        for _ in range(2):
            for job in self.replenish():S.update_job(self.root,job["candidate_hash"],status="PACKAGED")
        import loop
        with patch.object(S,"catalogue",return_value=([],self.rules,{})), \
             patch.object(I,"make_plan",return_value={"ready":True}), \
             patch.object(I,"advance",return_value={"state":"DOWNLOAD_RUNNING"}) as advance:
            self.assertEqual(loop.iteration(self.root,guard=lambda _: {"ok":True}),"WAIT_FROZEN_RANGE")
            advance.assert_called_once()
        self.assertEqual(len(S.jobs(self.root)),6)

    def test_two_exhausted_batches_use_original_intent_and_never_duplicate(self):
        version=self.activate(); seen=set()
        for index in range(4):
            jobs=self.replenish();self.assertEqual(len(jobs),3)
            for job in jobs:
                self.assertNotIn(job["candidate_hash"],seen);seen.add(job["candidate_hash"])
                self.assertEqual(job["historical_version"],version)
                self.assertEqual(S.file_hash(self.root/("strategies/qfthin_"+job["param_id"].lower()+".py")),job["strategy_sha256"])
                S.update_job(self.root,job["candidate_hash"],status="PACKAGED")
        self.assertEqual(len(seen),12);self.assertEqual(self.replenish(),[])
        state=S.load(self.root/"state/continuation.json")
        self.assertNotIn("pending_batch",state["supply"])
        self.assertEqual(state["supply"]["version"],S.VERSION)
        self.assertEqual(len(list((self.root/"freeze").glob("batch*.json"))),4)
        self.assertEqual(sum(j["counts_as_new_candidate"] for j in state["supply"]["jobs"]),9)

    def test_new_input_ready_does_not_claim_historical_wait_and_data_tamper_blocks(self):
        self.activate()
        with patch.object(I,"make_plan",return_value={"ready":True}):
            self.assertEqual(R.available(self.root,S.load(self.root/"state/continuation.json"))[0],[])
        job=self.replenish()[0];ctx=I.resolve(self.root,job)
        self.assertEqual(ctx["config"]["exchange"]["pair_whitelist"],[H.PAIRS[0]])
        p=ctx["config_path"].parent/"futures"/next(iter(ctx["data_sha256"]))
        p.write_bytes(p.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"frozen_data_changed"):I.resolve(self.root,job)

    def test_budget_charge_idempotence_and_unknown_reservation_preserved(self):
        self.activate();job=self.replenish()[0]
        reservation=R.reserve_stage(self.root,job,"main","a"*64)
        self.assertEqual(reservation,R.reserve_stage(self.root,job,"main","a"*64))
        with self.assertRaisesRegex(ValueError,"reservation_conflict"):
            R.reserve_stage(self.root,job,"wf1","a"*64)
        result={"cpu_seconds":0.1,"cpu_seconds_budget_charge":2,"wall_seconds":1}
        R.settle_stage(self.root,job,"main","a"*64,result)
        R.settle_stage(self.root,job,"main","a"*64,result)
        recorded=S.jobs(self.root)[0]
        self.assertEqual(len(recorded["history_stage_charges"]),1)
        self.assertNotIn("history_stage_reservation",recorded)
        self.assertEqual(S.load(self.root/"state/continuation.json")["historical_research"]["cumulative_search_count"],1)

    def test_budget_and_expiry_block_new_start_but_leave_existing_context_readable(self):
        self.activate();job=self.replenish()[0]
        S.update_job(self.root,job["candidate_hash"],history_stage_charges={"prior":{"cpu_seconds":7200,"wall_seconds":1}})
        self.assertEqual(R.admission(self.root,job),{"ok":False,"reason":"HISTORY_BUDGET_EXHAUSTED"})
        self.assertEqual(I.resolve(self.root,job)["historical_version"],job["historical_version"])
        with patch.object(R,"unexpired",return_value=False):
            self.assertEqual(R.admission(self.root,job)["reason"],"HISTORY_AUTHORITY_EXPIRED")
        with self.assertRaisesRegex(BlockingIOError,"budget_exhausted"):
            R.reserve_stage(self.root,job,"main","a"*64)

    def test_same_mechanism_old_source_warmup_does_not_manufacture_new_candidate(self):
        param="PriorGate";raw=H.render_gated_strategy(S.render(H.frozen_row("trend"),param),"trend",H.gate_variants("trend")[1])
        raw=raw.replace("startup_candle_count = 240","startup_candle_count = 40")
        (self.root/"strategies/qfthin_priorgate.py").write_text(raw)
        rows=[{"param_id":param,"pair":H.PAIRS[0],"stage":"IS","timerange":H.IS_RANGE,"strategy_sha256":S.digest(raw.encode())}]
        S.atomic(self.root/"freeze/old_trials.json",{"complete":True,"cumulative_search_count":17,"trials":rows})
        self.request["old_trials"]=self.pin("freeze/old_trials.json")
        version=self.activate();m=R.manifest(self.root,version)
        self.assertEqual(sum(c["counts_as_new_candidate"] for c in m["candidates"]),8)
        self.assertEqual(S.load(self.root/"state/continuation.json")["historical_research"]["cumulative_search_count"],17)

    def test_historical_intent_crash_recovers_same_batch_and_source(self):
        self.activate()
        with patch.object(S,"exclusive",side_effect=RuntimeError("synthetic_intent_interruption")):
            with self.assertRaisesRegex(RuntimeError,"intent_interruption"):self.replenish()
        intent=S.load(self.root/"state/continuation.json")["supply"]["pending_batch"]
        recovered=S.jobs(self.root)
        self.assertEqual([j["candidate_hash"] for j in recovered],[j["candidate_hash"] for j in intent["jobs"]])
        self.assertNotIn("pending_batch",S.load(self.root/"state/continuation.json")["supply"])
        self.assertEqual(len(list((self.root/"freeze").glob("batch*.json"))),1)

    def runner_environment(self):
        # Child is a tiny synthetic engine, not installed Freqtrade.
        engine=self.root/"synthetic_engine.py"
        engine.write_text('''import json,pathlib,sys,zipfile
r=pathlib.Path.cwd(); p=r/"synthetic_child_calls.json"
calls=json.loads(p.read_text()) if p.exists() else []
calls.append(sys.argv[1:]);p.write_text(json.dumps(calls))
with zipfile.ZipFile(r/"user_data/backtest_results"/(str(len(calls))+".zip"),"w") as z:z.writestr("trades.json",json.dumps({"synthetic":True,"call":len(calls)}))
print("| Total/Daily Avg Trades | 4 / 1 |")
print("| Absolute profit | -1.2 USDT |")
''',encoding="utf-8")
        real_popen=subprocess.Popen
        def popen(argv,**kwargs):return real_popen([sys.executable,str(engine)]+argv[1:],**kwargs)
        class Process:
            def __init__(self,pid):self.pid=pid
            def create_time(self):return 1.0
            def children(self,recursive=True):return []
            def memory_info(self):return SimpleNamespace(rss=100,vms=200)
            def cpu_times(self):return SimpleNamespace(user=0.01,system=0.01)
        fake=SimpleNamespace(Process=Process,virtual_memory=lambda:SimpleNamespace(available=80,total=100),
              NoSuchProcess=ProcessLookupError,AccessDenied=PermissionError)
        return [patch.object(RUN,"ROOT",str(self.root)),patch.object(RUN,"PY",sys.executable),
            patch.object(RUN,"HAVE_PSUTIL",True),patch.object(RUN,"psutil",fake,create=True),
            patch.object(RUN.subprocess,"run",return_value=SimpleNamespace(returncode=0,stdout="2026.9\n")),
            patch.object(RUN.subprocess,"Popen",side_effect=popen)]

    def run_main(self,job):
        from contextlib import ExitStack
        with ExitStack() as stack:
            for context in self.runner_environment():stack.enter_context(context)
            stack.enter_context(patch.object(sys,"argv",["research_item","--item",job["item"],"--param",job["param_id"],"--stage",job["stage"],"--timerange",job["timerange"],"--skip-extra"]))
            return RUN.main()

    def test_real_runner_seven_invocations_and_crash_between_exit_and_charge(self):
        self.activate();job=self.replenish()[0]
        with patch.object(R,"settle_stage",side_effect=RuntimeError("synthetic_commit_interruption")):
            with self.assertRaisesRegex(RuntimeError,"commit_interruption"):self.run_main(job)
        receipt=S.load(self.root/"items"/job["item"]/"main.execution.json")
        self.assertEqual(receipt["status"],"EXITED")
        self.assertEqual(self.run_main(job),0)
        result=S.load(self.root/"items"/job["item"]/"result.json")
        self.assertEqual(len(result["runs"]),7);self.assertEqual(len(result["walk_forward"]),5)
        self.assertEqual([x["timerange"] for x in result["walk_forward"]],[x["validation_interval"] for x in H.folds()])
        self.assertEqual(result["formal_qualification"],"NOT_EVALUATED")
        self.assertEqual(len(json.loads((self.root/"synthetic_child_calls.json").read_bytes())),7)
        self.assertEqual(len(S.jobs(self.root)[0]["history_stage_charges"]),7)
        old_hash=S.file_hash(self.root/"items"/job["item"]/"result.json")
        self.assertEqual(self.run_main(job),0)
        self.assertEqual(old_hash,S.file_hash(self.root/"items"/job["item"]/"result.json"))
        self.assertEqual(len(json.loads((self.root/"synthetic_child_calls.json").read_bytes())),7)

    def test_charged_stage_missing_receipt_never_spawns_again(self):
        self.activate();job=self.replenish()[0]
        self.assertEqual(self.run_main(job),0)
        item=self.root/"items"/job["item"]
        (item/"result.json").unlink()
        (item/"main.execution.json").unlink()
        before=(self.root/"synthetic_child_calls.json").read_bytes()
        with self.assertRaisesRegex(ValueError,"already_charged_reconcile_required"):
            self.run_main(job)
        self.assertEqual(before,(self.root/"synthetic_child_calls.json").read_bytes())
        self.assertEqual(len(S.jobs(self.root)[0]["history_stage_charges"]),7)

    def test_loop_resumes_exact_exited_receipt_after_settlement_failure(self):
        import loop
        self.activate();job=self.replenish()[0]
        with patch.object(R,"settle_stage",side_effect=BlockingIOError("core_lock_held")):
            with self.assertRaisesRegex(BlockingIOError,"core_lock_held"):self.run_main(job)
        S.update_job(self.root,job["candidate_hash"],pid=123,born=1)
        ended=loop.finish_research(self.root,job,1)
        self.assertEqual(ended["status"],"RECONCILE_REQUIRED")
        with patch.object(S,"process_alive",return_value=False), \
             patch.object(R,"settle_stage",side_effect=BlockingIOError("core_lock_held")):
            self.assertEqual(loop.iteration(self.root,guard=lambda _: {"ok":True}),"WAIT_RECOVERY")
        self.assertEqual(len(json.loads((self.root/"synthetic_child_calls.json").read_bytes())),1)
        with patch.object(S,"process_alive",return_value=False):
            recovered=loop.recover(self.root,ended)
        self.assertEqual(recovered["status"],"RESERVED")
        self.assertEqual(len(json.loads((self.root/"synthetic_child_calls.json").read_bytes())),1)
        self.assertEqual(self.run_main(job),0)
        self.assertEqual(len(json.loads((self.root/"synthetic_child_calls.json").read_bytes())),7)
        self.assertEqual(len(S.jobs(self.root)[0]["history_stage_charges"]),7)

    def test_unsettled_failed_job_stops_before_other_candidates_are_burned(self):
        import loop
        self.activate();jobs=self.replenish();job=jobs[0]
        R.reserve_stage(self.root,job,"main","a"*64)
        S.update_job(self.root,job["candidate_hash"],status="FAILED")
        run=unittest.mock.Mock()
        self.assertEqual(loop.iteration(self.root,guard=lambda _: {"ok":True},run=run),"WAIT_RECONCILIATION")
        run.assert_not_called()
        self.assertEqual([j["status"] for j in S.jobs(self.root)],
                         ["RECONCILE_REQUIRED","RESERVED","RESERVED"])
        self.assertEqual(loop.iteration(self.root,guard=lambda _: {"ok":True},run=run),"WAIT_RECOVERY")
        self.assertIn("history_stage_reservation",S.jobs(self.root)[0])

    def test_transient_history_admission_is_retried_without_process_crash(self):
        import loop
        self.activate();self.replenish()
        for fault in (ValueError("history_loaded_source_changed"),OSError("temporary"),KeyError("temporary")):
            with patch.object(R,"admission",side_effect=fault), patch.object(S,"replenish",return_value=[]):
                self.assertEqual(loop.iteration(self.root,guard=lambda _: {"ok":True}),"WAIT_HISTORY_BINDING")
            self.assertEqual({j["status"] for j in S.jobs(self.root)},{"WAIT_HISTORY_BINDING"})
        run=unittest.mock.Mock(return_value=0)
        self.assertEqual(loop.iteration(self.root,guard=lambda _: {"ok":True},run=run),"PROGRESS")
        run.assert_called_once()

    def test_restored_resource_rechecks_but_exhausted_budget_stays_terminal(self):
        import loop
        self.activate();self.replenish()
        with patch.object(R,"admission",return_value={"ok":False,"reason":"HISTORY_RESOURCE_CHANGED"}), \
             patch.object(S,"replenish",return_value=[]):
            self.assertEqual(loop.iteration(self.root,guard=lambda _: {"ok":True}),"WAIT_HISTORY_BINDING")
        run=unittest.mock.Mock(return_value=0)
        self.assertEqual(loop.iteration(self.root,guard=lambda _: {"ok":True},run=run),"PROGRESS")
        run.assert_called_once()
        with patch.object(R,"admission",return_value={"ok":False,"reason":"HISTORY_BUDGET_EXHAUSTED"}), \
             patch.object(S,"replenish",return_value=[]):
            self.assertEqual(loop.iteration(self.root,guard=lambda _: {"ok":True}),"WAIT_HISTORY_BINDING")
        self.assertEqual({j["status"] for j in S.jobs(self.root)},{"WAIT_HISTORY_BUDGET"})

    def assert_history_wait_preserves_original_supply(self, fault):
        import loop
        self.activate();self.replenish()
        state=S.load(self.root/"state/continuation.json")
        if fault=="disabled":
            state["historical_research"]["enabled"]=False
            S.save_state(self.root,state)
        elif fault=="expired":
            # Existing pinned authority can expire naturally without rewriting its bytes.
            self.request["expires_at"]="2000-01-01T00:00:00Z"
            old_manifest=R.manifest
            def manifest(root, version):
                value=old_manifest(root,version)
                value["identity"]["request"]["expires_at"]=self.request["expires_at"]
                return value
        spec={"row":H.frozen_row("trend"),"timerange":H.IS_RANGE,"stage":"IS",
              "legacy_param_id":"P1","family":"trend"}
        incoming={"input_version":"new-frozen-input","rules":self.rules,"config_path":self.root/"config/qfthin_bt.json",
                  "data_sha256":S.data_identity(self.root,self.rules),"manifest":{"identity":{"timerange":"20261023-20261025"}}}
        S.atomic(self.root/"config/MANIFEST.json",incoming["manifest"])
        published=[]
        def advance(*args):published.append(True);return {"state":"PUBLISHED"}
        run=unittest.mock.Mock(return_value=0)
        from contextlib import ExitStack
        with ExitStack() as stack:
            stack.enter_context(patch.object(S,"catalogue",return_value=([spec],self.rules,{})))
            stack.enter_context(patch.object(S,"legacy_attempts",return_value={("P1","IS",H.IS_RANGE)}))
            stack.enter_context(patch.object(S,"keep_validation_options",return_value=[]))
            stack.enter_context(patch.object(S,"attempted_oos_semantics",return_value=set()))
            stack.enter_context(patch.object(I,"current",side_effect=lambda _:incoming if published else None))
            stack.enter_context(patch.object(I,"make_plan",return_value={"ready":True}))
            advance_mock=stack.enter_context(patch.object(I,"advance",side_effect=advance))
            if fault=="expired":stack.enter_context(patch.object(R,"manifest",side_effect=manifest))
            if fault=="module_changed":stack.enter_context(patch.object(R,"admission",side_effect=ValueError("history_loaded_source_changed")))
            self.assertEqual(loop.iteration(self.root,guard=lambda _: {"ok":True},run=run),"PROGRESS")
        advance_mock.assert_called_once();run.assert_called_once()
        selected=run.call_args.args[1]
        self.assertNotIn("historical_version",selected)
        self.assertEqual(selected["input_version"],"new-frozen-input")
        self.assertEqual([j["status"] for j in S.jobs(self.root)[:3]],["WAIT_HISTORY_BINDING"]*3)
        self.assertEqual(len(S.jobs(self.root)),4)

    def test_disabled_history_does_not_freeze_new_input_supply(self):
        self.assert_history_wait_preserves_original_supply("disabled")

    def test_expired_history_does_not_freeze_new_input_supply(self):
        self.assert_history_wait_preserves_original_supply("expired")

    def test_changed_history_module_does_not_freeze_new_input_supply(self):
        self.assert_history_wait_preserves_original_supply("module_changed")

    def test_historical_work_does_not_consume_actual_feedback_as_lineage(self):
        self.activate()
        with patch.object(I,"make_plan",return_value={"ready":False,"reason":"WAIT_TWO_UNUSED_CLOSED_UTC_DAYS"}), \
             patch.object(S,"catalogue",return_value=([],self.rules,{})):
            self.assertEqual(S.replenish(self.root,parent_feedback={"result_key":"actual-waiting-result"}),[])
        self.assertEqual(S.jobs(self.root),[])
        self.assertEqual(len(self.replenish()),3)

    def test_waiting_feedback_does_not_overwrite_active_historical_projection(self):
        self.activate()
        jobs = self.replenish()
        S.update_job(self.root, jobs[0]["candidate_hash"], status="RESEARCHING")
        state = S.load(self.root/"state/continuation.json")
        state.update(action="RUN", current_item=jobs[0]["item"])
        # Use the same state writer/lock as the actual producer. S.load may
        # return a validated logical view with a nonpersistent CAS context.
        with S.lock(self.root/"state/.core-write.lock"):
            S.save_state(self.root, state)
        before = S.jobs(self.root)
        with patch.object(I,"make_plan",return_value={"ready":False,"reason":"WAIT_TWO_UNUSED_CLOSED_UTC_DAYS"}), \
             patch.object(S,"catalogue",return_value=([],self.rules,{})):
            self.assertEqual(S.replenish(self.root,parent_feedback={"result_key":"actual-waiting-result"}),[])
        after = S.load(self.root/"state/continuation.json")
        self.assertEqual(after["action"], "RUN")
        self.assertEqual(after["current_item"], jobs[0]["item"])
        self.assertEqual(S.jobs(self.root), before)
        self.assertTrue(all(job.get("parent_feedback") is None for job in S.jobs(self.root)))

    def test_waiting_feedback_without_active_jobs_keeps_real_idle_projection(self):
        self.activate()
        with patch.object(I,"make_plan",return_value={"ready":False,"reason":"WAIT_TWO_UNUSED_CLOSED_UTC_DAYS"}), \
             patch.object(S,"catalogue",return_value=([],self.rules,{})):
            self.assertEqual(S.replenish(self.root,parent_feedback={"result_key":"actual-waiting-result"}),[])
        self.assertEqual(S.jobs(self.root), [])
        self.assertEqual(S.load(self.root/"state/continuation.json")["action"], "IDLE_FROZEN_RANGE_EXHAUSTED")

    def test_legacy_runner_still_four_stages_and_original_source(self):
        param="Legacy";raw=S.render(H.frozen_row("trend"),param).encode()
        (self.root/"strategies/qfthin_legacy.py").write_bytes(raw)
        job={"item":"1","param_id":param,"stage":"IS","timerange":H.IS_RANGE,"candidate_hash":"a"*64,
             "strategy_sha256":S.digest(raw),"data_sha256":S.data_identity(self.root,self.rules),
             "config_sha256":S.file_hash(self.root/"config/qfthin_bt.json"),"evaluation_sha256":S.digest(self.rules),"status":"RESERVED"}
        S.atomic(self.root/"state/continuation.json",{"supply":{"version":S.VERSION,"jobs":[job],"last_batch":None}})
        self.assertEqual(self.run_main(job),0)
        result=S.load(self.root/"items/1/result.json")
        self.assertEqual(len(result["runs"]),4);self.assertEqual(len(result["walk_forward"]),2)
        self.assertNotIn("historical_version",result["input_binding"])
        self.assertEqual((self.root/"strategies/qfthin_legacy.py").read_bytes(),raw)


if __name__=="__main__":unittest.main()
