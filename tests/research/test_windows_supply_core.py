"""Synthetic control-flow tests only. No research, signatures or Windows adoption claimed."""
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "core"
sys.path.insert(0, str(HERE / "producer"))
# -I omits the repository/cwd; the shared storage helper lives in repo producer/.
sys.path.insert(1, str(Path(__file__).resolve().parents[1] / "producer"))
import supply_core as S
import consume_feedback as F
import pack_new as P
import loop as L
import input_versions as I


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def synthetic_analysis_contract(root, result, config_path=None):
    """Shape-complete unit evidence only; never asserts an actual FT analysis."""
    result['attempt_id']='5a'*16  # Fixed synthetic attempt, not an actual FT execution.
    result['analysis_fixture_label']='SYNTHETIC_CONTRACT_NO_FT'
    directory=root/'items'/result['item'];directory.mkdir(parents=True,exist_ok=True)
    config=Path(config_path) if config_path is not None else root/'config/qfthin_bt.json'
    datadir=S.load(config)['datadir']
    for tag in ('lookahead','recursive'):
        argv=['-m','freqtrade',tag+'-analysis','--config',str(config),'--datadir',datadir,
              '--userdir',str(directory/'user_data'),'--strategy-path',str(root/'strategies'),
              '--strategy',result['strategy_class'],'--timeframe','1h','--timerange',result['timerange']]
        artifacts=[]
        if tag=='lookahead':
            p=directory/'lookahead.csv'
            p.write_text('filename,strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\n'
                         'SYNTHETIC.py,'+result['strategy_class']+',False,1,0,0,\n')
            argv+=['--lookahead-analysis-exportfilename',str(p)]
            artifacts=[{'path':str(p),'bytes':p.stat().st_size,'sha256':S.file_hash(p)}]
        invocation={'argv':argv,'python':sys.executable,'input_binding':result['input_binding'],'attempt_id':result['attempt_id']}
        run={'exit_code':0,'timed_out':False,'resource_stop':None,'artifacts':artifacts,
             'invocation_binding':S.digest(invocation),'attempt_id':result['attempt_id']}
        for stream in ('stdout','stderr'):
            p=directory/(tag+'.'+stream+'.txt')
            p.write_text('No variance on indicator(s) found due to recursive formula.\nNo lookahead bias on indicators found.\n'
                         if tag=='recursive' and stream=='stdout' else 'SYNTHETIC_CONTRACT_NO_FT\n')
            run[stream+'_path']=str(p);run[stream+'_sha256']=S.file_hash(p)
        result[tag]=run
        S.atomic(directory/(tag+'.execution.json'),{'status':'EXITED','binding':S.digest(invocation),
                 'invocation':invocation,'result':run})


def fixture(root):
    rules = {"ranges": {"in_sample": "20250601-20260228", "out_of_sample_reserved": "20260301-20260731"},
             "costs": {"fee_declared": 0.0005, "funding_rate": "UNKNOWN"},
             "keep_rules": {"min_trades": 20}, "engine": {"version_expected": "2026.9"}}
    put(root/"freeze/rules.json", rules)
    trend = {"param_id": "P1", "ema_fast": 8, "ema_slow": 24, "minimal_roi": "0.015", "stoploss": "-0.03"}
    mr = dict(trend, param_id="MR1", ema_fast=30, ema_slow=55)
    bo = dict(trend, param_id="BO1", ema_fast=20, ema_slow=10)
    put(root/"freeze/freeze_manifest.json", {"variants": [trend]})
    put(root/"freeze/batch3.json", {"candidates": [mr, bo]})
    put(root/"freeze/batch8.json", {"batch_id": "B8", "candidates": [dict(trend, timerange="20251001-20260131")]})
    put(root/"freeze/batch9.json", {"batch_id": "B9", "candidates": [dict(trend, timerange="20260301-20260630")]})
    put(root/"config/qfthin_bt.json", {"datadir": str(root/"data"), "exchange": {"pair_whitelist": ["BTC/USDT:USDT"]}})
    for name in S.DATA_NAMES:
        p = root/"data/futures"/name; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b"[]")
    put(root/"handoff/HANDOFF.json", {"producer_id": "test-producer"})
    put(root/"state/continuation.json", {"historical_field": "preserved"})
    return root


def result_event(n=1, run="r1"):
    entry, exit_ = "dry_run_entry-"+str(n), "dry_run_exit-"+str(n)
    return {"event_id": "round-"+S.digest({"run_id":run,"event_type":"ROUND_CLOSED","sequence":n}),
            "run_id": run, "package_sha256": "a"*64, "strategy_class": "QFThinP1",
            "result_type": "ROUND_CLOSED", "event_type": "ROUND_CLOSED", "reconcile": "PASS",
            "trade_id": n, "sequence": n, "entry_order_id": entry, "exit_order_id": exit_,
            "entry_order_ids": [entry], "exit_order_ids": [exit_], "mode": "DRYRUN",
            "pair": "BTC/USDT:USDT", "closed_at": "2026-10-23T00:00:00Z",
            "observed_at": "2026-10-24T00:00:00Z", "snapshot_sha256":"b"*64,
            "qualification":"NOT_EVALUATED"}


class FakeSigner:
    def sign(self, data):
        return bytes.fromhex(S.digest(data))*2


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = fixture(Path(self.temp.name))
        # Independent of the runner's cgroup layout (see test_throughput for cgroup cases).
        import throughput
        cgroup = patch.object(throughput, "_cgroup", return_value=None)
        cgroup.start()
        self.addCleanup(cgroup.stop)
    def tearDown(self): self.temp.cleanup()
    def drain(self, rows):
        for row in rows:
            S.update_job(self.root, row["candidate_hash"], status="PACKAGED")

    def test_two_exhaustions_three_families_dedupe_reserved_batches(self):
        preserved = [(self.root/f"freeze/batch{n}.json").read_bytes() for n in (8,9)]
        first = S.replenish(self.root)
        self.assertEqual(len(first), 3)
        self.assertEqual({x["param_id"][3] for x in first}, {"T", "M", "B"})
        self.assertEqual(S.replenish(self.root), [])
        self.drain(first)
        second = S.replenish(self.root)
        self.assertEqual(len(second), 3)
        self.drain(second)
        self.assertEqual(S.replenish(self.root), [])
        self.assertEqual(len({j["candidate_hash"] for j in S.jobs(self.root)}), 6)
        self.assertEqual({j["batch_id"] for j in S.jobs(self.root)}, {"B10", "B11"})
        self.assertTrue(all(j["timerange"].split("-")[1] <= "20260228" for j in S.jobs(self.root)))
        self.assertEqual(preserved, [(self.root/f"freeze/batch{n}.json").read_bytes() for n in (8,9)])
        self.assertEqual(S.load(self.root/"state/continuation.json")["historical_field"], "preserved")

    def test_atomic_batch_intent_recovery(self):
        original = S._finish_intent
        calls = [0]
        def crash(root, state):
            calls[0] += 1
            if calls[0] == 2:
                raise RuntimeError("synthetic_crash_after_intent")
            original(root, state)
        with patch.object(S, "_finish_intent", crash):
            with self.assertRaises(RuntimeError): S.replenish(self.root)
        state = S.load(self.root/"state/continuation.json")
        self.assertIn("pending_batch", state["supply"])
        self.assertEqual(len(S.jobs(self.root)), 3)
        self.assertEqual(S.replenish(self.root), [])
        self.assertTrue((self.root/"freeze/batch10.json").exists())

    def test_existing_batch_conflict_is_not_overwritten(self):
        path = self.root/"freeze/batch8.json"; old = path.read_bytes()
        with self.assertRaises(ValueError): S.exclusive(path, b"different")
        self.assertEqual(path.read_bytes(), old)

    def test_running_never_consumed_or_drives_batch(self):
        report = F.consume(self.root, {"simulation": {"prepared_runs": [{"run_id":"r1", "status":"RUNNING"}]}})
        self.assertEqual(report["new_results"], 0)
        self.assertEqual(S.jobs(self.root), [])

    def test_feedback_out_of_order_duplicate_and_legacy_running(self):
        put(self.root/"state/feedback_consumed.json", {"consumed": [{"run_id":"r1", "status":"RUNNING"}]})
        report = F.consume(self.root, {"simulation":{"result_events":[result_event(2), result_event(1)]}})
        self.assertEqual(report["new_results"], 2)
        state = S.load(self.root/"state/feedback_consumed.json")
        self.assertEqual(state["cursor_by_run"]["r1"], 0)  # R41 preserves legacy cursor; no trade-ID transport inference
        changed_observation = dict(result_event(1), event_id="new-snapshot-hash")
        self.assertEqual(F.consume(self.root, {"simulation":{"result_events":[changed_observation]}})["new_results"], 0)
        self.assertEqual(len(S.jobs(self.root)), 2)
        self.assertEqual(state["consumed"][0]["status"], "RUNNING")

    def test_feedback_crash_after_successor_before_cursor(self):
        def create_then_crash(*a, **kw):
            S.replenish(*a, **kw)
            raise RuntimeError("synthetic_consumption_crash")
        hub = {"simulation":{"result_events":[result_event()]}}
        with self.assertRaises(RuntimeError): F.consume(self.root, hub, create_then_crash)
        self.assertEqual(len(S.jobs(self.root)), 1)
        self.assertEqual(F.consume(self.root, hub)["new_results"], 1)
        self.assertEqual(len(S.jobs(self.root)), 1)
        self.assertNotIn("pending_result", S.load(self.root/"state/feedback_consumed.json"))

    def test_unconfirmed_order_never_result(self):
        bad = dict(result_event(), reconcile="UNKNOWN")
        self.assertEqual(F.consume(self.root, {"simulation":{"result_events":[bad]}})["new_results"], 0)

    def test_control_is_finite_and_pause_upload_does_not_pause_new(self):
        self.assertFalse(S.control(self.root)["pause_new"])
        put(self.root/"state/research_control.json", {"schema_version":1,"pause_new":False,"pause_upload":True})
        self.assertFalse(S.control(self.root)["pause_new"])
        self.assertEqual(P.upload_once(self.root)["state"], "UPLOAD_PAUSED")
        put(self.root/"state/research_control.json", {"schema_version":1,"command":"bad"})
        self.assertTrue(S.control(self.root)["pause_new"])

    def test_research_nonzero_not_packaged(self):
        def fail(root, job):
            S.update_job(root, job["candidate_hash"], status="FAILED", research_exit=7)
            return 7
        def forbidden(*a): raise AssertionError("must_not_pack_failed_research")
        L.iteration(self.root, run=fail, guard=lambda r:{"ok":True}, package_fn=forbidden)
        self.assertEqual(S.jobs(self.root)[0]["status"], "FAILED")

    def make_result(self):
        job = S.replenish(self.root)[0]
        m = {"exit_code":0,"timed_out":False,"metrics":{"trades":0,"Absolute profit":0.0,"Absolute drawdown":0.0}}
        result = {"item":job["item"],"param_id":job["param_id"],"stage":"IS","timerange":job["timerange"],
                  "research_status":"COMPLETE",
                  "strategy_class":"QFThin"+job["param_id"],"generated_at_utc":"2026-10-23T00:00:00Z",
                  "engine_version":"2026.9","candidate_hash":job["candidate_hash"],
                  "fees":{"declared":0.0005,"doubled":0.001},"main":m,"cost2x":m,
                  "walk_forward":[dict(m,timerange="a"),dict(m,timerange="b")],
                  "input_binding":{"data_sha256":S.data_identity(self.root,{}),"strategy_sha256":job["strategy_sha256"],
                                   "config_sha256":job["config_sha256"],"evaluation_sha256":job["evaluation_sha256"]}}
        put(self.root/"items"/job["item"]/"result.json", result)
        return job,result

    def test_pack_current_schema_immutable_outbox_and_once_ledger(self):
        job,res = self.make_result()
        synthetic_analysis_contract(self.root,res)
        put(self.root/"items"/job["item"]/"result.json",res)
        a = P.package(self.root, job["item"], job["param_id"], FakeSigner())
        raw = Path(a["zip"]).read_bytes()
        b = P.package(self.root, job["item"], job["param_id"], FakeSigner())
        self.assertEqual(a,b); self.assertEqual(raw,Path(b["zip"]).read_bytes())
        self.assertEqual(len((self.root/"records/qfthin_research.jsonl").read_text().splitlines()),1)
        import zipfile
        with zipfile.ZipFile(a["zip"]) as z:
            manifest=json.loads(z.read("manifest.json"))
            self.assertEqual(set(manifest),{"schema_version","producer_id","package_version","test","strategy_class","generated_at","expires_at","files","signature"})
            self.assertTrue(manifest["test"])
            self.assertEqual(json.loads(z.read("params.json")),{})
            self.assertEqual(set(json.loads(z.read("config_fragment.json"))),{"pairs","timeframe","trading_mode","margin_mode","leverage_max"})
            self.assertEqual(json.loads(z.read("evidence.json"))["funding_basis"]["verified_application"],"UNKNOWN")

    def test_pack_missing_failure_and_changed_strategy_refused(self):
        with self.assertRaises((ValueError,FileNotFoundError,AttributeError)): P.package(self.root,"99","P1",FakeSigner())
        job,res=self.make_result(); res["cost2x"]["exit_code"]=3
        with self.assertRaises(ValueError): P.validate_result(res,job["item"],job["param_id"])
        path=self.root/("strategies/qfthin_%s.py"%job["param_id"].lower());path.write_text("# changed")
        with self.assertRaises(ValueError): P.package(self.root,job["item"],job["param_id"],FakeSigner())

    def test_recovery_keeps_live_or_unknown_child_no_recompute(self):
        job=S.replenish(self.root)[0]
        job=S.update_job(self.root,job["candidate_hash"],status="RESEARCHING",pid=123,born=1.0)
        with patch.object(S,"process_alive",return_value=None):
            self.assertEqual(L.recover(self.root,job)["status"],"RESEARCHING")
        with patch.object(S,"process_alive",return_value=False):
            self.assertEqual(L.recover(self.root,job)["status"],"RECONCILE_REQUIRED")

    def test_long_child_keeps_control_polling_and_propagates_exit(self):
        job = S.replenish(self.root)[0]
        runner = self.root/"runner/research_item.py"
        runner.parent.mkdir()
        runner.write_text("import time\ntime.sleep(1.1)\nraise SystemExit(7)\n")
        polls = []
        fake_psutil = SimpleNamespace(Process=lambda pid:SimpleNamespace(create_time=lambda:1.0), NoSuchProcess=ProcessLookupError)
        with patch.dict(sys.modules, {"psutil":fake_psutil}):
            rc = L.run_research(self.root,job,python=sys.executable,control_poll=lambda c:polls.append(c))
        self.assertEqual(rc,7)
        self.assertGreaterEqual(len(polls),1)
        self.assertEqual(S.jobs(self.root)[0]["status"],"FAILED")

    def test_actual_runner_main_propagates_stage_failure(self):
        spec=importlib.util.spec_from_file_location("private_runner",HERE/"runner/research_item.py")
        runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
        job=S.replenish(self.root)[0]
        runner.ROOT=str(self.root);runner.BASE_CFG=str(self.root/"config/qfthin_bt.json")
        runner.CFG_2X=str(self.root/"config/qfthin_bt_2x.json")
        argv=["runner","--item",job["item"],"--param",job["param_id"],"--stage","IS","--timerange",job["timerange"],"--skip-extra"]
        fail={"exit_code":9,"timed_out":False,"metrics":{},"resource_stop":None}
        with patch.object(sys,"argv",argv),patch.object(runner,"make_2x_config",return_value=(.001,.0005)),patch.object(runner.subprocess,"run",return_value=SimpleNamespace(stdout="2026.9",returncode=0)),patch.object(runner,"run_freqtrade",return_value=fail):
            self.assertEqual(runner.main(),1)
        result=S.load(self.root/"items"/job["item"]/"result.json")
        self.assertEqual(result["research_status"],"FAILED")
        self.assertEqual(result["failed_stage"],"main")

    def test_stage_checkpoint_is_reused_without_recompute(self):
        spec=importlib.util.spec_from_file_location("resume_runner",HERE/"runner/research_item.py")
        runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
        runner.INPUT_BINDING={"synthetic":True}
        args=["-m","freqtrade","backtesting"]
        binding=S.digest({"argv":args,"python":runner.PY,"input_binding":runner.INPUT_BINDING})
        result={"exit_code":0,"artifacts":[]}
        put(self.root/"main.execution.json",{"status":"EXITED","binding":binding,"result":result})
        with patch.object(runner.subprocess,"Popen",side_effect=AssertionError("must_not_rerun")):
            self.assertEqual(runner.run_freqtrade(args,"main",str(self.root)),result)

    def test_failed_status_or_resource_stop_cannot_pack_even_exit_zero(self):
        job,result=self.make_result()
        result["research_status"]="FAILED"
        with self.assertRaises(ValueError): P.validate_result(result,job["item"],job["param_id"])
        result["research_status"]="COMPLETE"
        result["walk_forward"][1]["resource_stop"]="memory_headroom_below_25pct"
        with self.assertRaises(ValueError): P.validate_result(result,job["item"],job["param_id"])

    def test_truncated_result_and_cursor_gap_are_not_hidden(self):
        report=F.consume(self.root,{"simulation":{"result_events":[result_event(3)],"result_truncated":True}})
        self.assertTrue(report["truncated_source"])
        self.assertEqual(S.load(self.root/"state/feedback_consumed.json")["cursor_by_run"]["r1"],0)
        F.consume(self.root,{"simulation":{"result_events":[result_event(1)]}})
        self.assertEqual(S.load(self.root/"state/feedback_consumed.json")["cursor_by_run"]["r1"],0)  # full projection rescan, not a sequence watermark

    def test_research_then_configuration_or_rules_change_rejects_pack(self):
        job,result=self.make_result()
        config=self.root/"config/qfthin_bt.json";original=config.read_bytes()
        obj=S.load(config);obj["exchange"]["pair_whitelist"]=["ETH/USDT:USDT"];put(config,obj)
        with self.assertRaisesRegex(ValueError,"configuration_or_rules_changed"):
            P.package(self.root,job["item"],job["param_id"],FakeSigner())
        config.write_bytes(original)
        rules=S.load(self.root/"freeze/rules.json");rules["costs"]["fee_declared"]=0.123
        put(self.root/"freeze/rules.json",rules)
        with self.assertRaisesRegex(ValueError,"configuration_or_rules_changed"):
            P.package(self.root,job["item"],job["param_id"],FakeSigner())


# Original data branch priority and continuing fallback; synthetic only.
class Priority(unittest.TestCase):
 def exercise(self,incoming,answers):
  with tempfile.TemporaryDirectory()as directory:
   root=Path(directory);calls=[];runs=[]
   job={"candidate_hash":"a"*64,"param_id":"SYNTHETIC","stage":"IS","timerange":"20250601-20260228","item":"1"}
   def replenish(*a,**kw):
    calls.append(kw["include_continuing"])
    return [job]if answers[len(calls)-1]else[]
   with patch.object(S,"jobs",return_value=[]),patch.object(S,"control",return_value={"pause_new":False}),patch.object(S,"observe"),patch.object(S,"load",return_value={"action":"IDLE_FROZEN_RANGE_EXHAUSTED"}),patch.object(S,"replenish",side_effect=replenish),patch.object(I,"advance",return_value=incoming)as advance:
    out=L.iteration(root,run=lambda r,j:runs.append(j)or 0,guard=lambda _:{"ok":True,"batch_size":2})
   return out,calls,runs,advance.call_count
 def test_new_closed_input_is_checked_before_historical_fallback(self):
  out,calls,runs,count=self.exercise({"state":"PUBLISHED"},[False,True])
  self.assertEqual((out,calls,count),("PROGRESS",[False,False],1));self.assertEqual(len(runs),1)
 def test_two_day_wait_does_not_stop_qualified_history(self):
  out,calls,runs,count=self.exercise({"ready":False,"reason":"WAIT_TWO_UNUSED_CLOSED_UTC_DAYS"},[False,True])
  self.assertEqual((out,calls,count),("PROGRESS",[False,True],1));self.assertEqual(len(runs),1)
 def test_unknown_active_download_never_starts_other_compute(self):
  for state in ("DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"):
   with self.subTest(state=state):
    out,calls,runs,count=self.exercise({"state":state},[False])
    self.assertEqual((out,calls,runs,count),("WAIT_FROZEN_RANGE",[False],[],1))

 def test_already_reserved_does_not_bypass_pending_input(self):
  job={"candidate_hash":"b"*64,"param_id":"SYNTHETIC","stage":"IS","timerange":"20250601-20260228","item":"1","status":"RESERVED"}
  for state in ("DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"):
   with self.subTest(state=state),tempfile.TemporaryDirectory()as directory:
    with patch.object(S,"jobs",return_value=[job]),patch.object(S,"control",return_value={"pause_new":False}),patch.object(S,"observe"),patch.object(S,"load",return_value={"input_update":{"state":state}}),patch.object(S,"replenish")as replenish,patch.object(I,"advance",return_value={"state":state}):
     out=L.iteration(Path(directory),run=lambda *a:self.fail("must not start ready work"),guard=lambda _: {"ok":True})
    self.assertEqual(out,"WAIT_INPUT_RECOVERY");replenish.assert_not_called()

 def test_fresh_ready_admission_rechecks_pending_input(self):
  job={"candidate_hash":"c"*64,"param_id":"SYNTHETIC","stage":"IS","timerange":"20250601-20260228","item":"1","status":"RESERVED"}
  for pending in ("DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"):
   state={}
   def replenish(*a,**kw):state["input_update"]={"state":pending};return[job]
   with self.subTest(state=pending),tempfile.TemporaryDirectory()as directory:
    with patch.object(S,"jobs",return_value=[]),patch.object(S,"control",return_value={"pause_new":False}),patch.object(S,"observe"),patch.object(S,"load",side_effect=lambda *a,**k:state),patch.object(S,"replenish",side_effect=replenish):
     out=L.iteration(Path(directory),run=lambda *a:self.fail("must recheck ready admission"),guard=lambda _: {"ok":True})
    self.assertEqual(out,"WAIT_INPUT_RECOVERY")


if __name__ == "__main__": unittest.main(verbosity=2)
