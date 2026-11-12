"""Callback wiring only: real SQLite/atomic files, fake Trade math and drawer interface."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from producer import paper_forward_comparison as C, freqai_research as F
from producer import forward_paper_eligibility as E


class TradeStub:
    __mapper__=SimpleNamespace(columns=[])
    calls=[]
    def __init__(self,**row):self.row=row
    def calculate_profit(self,rate):
        self.calls.append(rate)
        return SimpleNamespace(total_profit=self.row["test_total"],profit_abs=self.row["test_total"]-5.)


class Callback(unittest.TestCase):
    def test_install_idempotent_original_first_return_preserved_and_failures_separate(self):
        events=[];original_result=["original_scorecard"]
        def original(*args,**kwargs):events.append("original");return original_result
        def observer(*args):events.append("observer");return ["comparison"]
        with patch.object(F,"write_scorecards",original),patch.object(C,"observe",side_effect=observer) as hook:
            C.install_observer();installed=F.write_scorecards;C.install_observer()
            self.assertIs(F.write_scorecards,installed)
            self.assertIs(installed(None,None,"ETH",{},"clock"),original_result)
            self.assertEqual(events,["original","observer"]);self.assertEqual(original_result,["original_scorecard","comparison"])
            hook.side_effect=RuntimeError("observation_failed")
            with self.assertLogs(C.__name__,level="WARNING"):
                self.assertIs(installed(None,None,"ETH",{},"clock"),original_result)
        def fail_original(*args,**kwargs):raise RuntimeError("original_failed")
        with patch.object(F,"write_scorecards",fail_original),patch.object(C,"observe") as hook:
            C.install_observer()
            with self.assertRaisesRegex(RuntimeError,"original_failed"):F.write_scorecards(None,None,"ETH",{},"clock")
            hook.assert_not_called()

    def test_observe_real_sqlite_boundaries_once_normalized_and_unknown_costs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();user=root/"user_data";user.mkdir();folder=user/"models";folder.mkdir()
            pairs=["ETH/USDT:USDT","SOL/USDT:USDT"];configs={};dbs={};TradeStub.calls=[]
            for index,name in enumerate(C.ARMS):
                db=root/f"{index}.sqlite";dbs[name]=db
                with sqlite3.connect(db) as cx:
                    cx.execute("CREATE TABLE trades(id INTEGER,is_open INTEGER,open_date TEXT,close_date TEXT,pair TEXT,fee_open REAL,fee_close REAL,fee_open_cost REAL,fee_close_cost REAL,funding_fees REAL,close_profit_abs REAL,realized_profit REAL,test_total REAL)")
                    cx.execute("INSERT INTO trades VALUES(1,0,'2026-11-11 19:00:00','2026-11-11 20:00:00',?,.0005,.0005,.1,.1,0,?,0,0)",(pairs[0],100. if index==0 else 0.))
                    if index==0:cx.execute("INSERT INTO trades VALUES(2,1,'2026-11-11 23:00:00',NULL,?,.0005,.0005,.1,NULL,0,NULL,5,20)",(pairs[0],))
                conf=dict(dry_run=True,dry_run_wallet=1000.,exchange={},db_url="sqlite:///"+str(db),
                    qf_freqai=dict(signal_costs={pair:{"60":dict(source_ref="TEST_COMMISSION")} for pair in pairs}))
                path=root/f"config{index}.json";path.write_text(json.dumps(conf));configs[name]=str(path)
            registration=dict(record_id="a"*64,pairs=pairs,account_configs=configs,
                method=dict(start="2026-11-12T00:15:00Z",end="2026-11-12T02:15:00Z"))
            (root/"COMPARISON_PREREGISTER.json").write_text(json.dumps(registration))
            drawer=SimpleNamespace(historic_predictions_path=folder/"historic_predictions.pkl",historic_predictions={})
            def candles(at):
                for i,pair in enumerate(pairs):
                    drawer.historic_predictions[pair]=pd.DataFrame(dict(date_pred=[pd.Timestamp(at)-pd.Timedelta(minutes=1)],close_price=[2400. if i==0 else 100.]))
            native=ModuleType("freqtrade");native.__version__="2026.10_TEST_STUB"
            persistence=ModuleType("freqtrade.persistence");persistence.Trade=TradeStub
            with patch.dict(sys.modules,{"freqtrade":native,"freqtrade.persistence":persistence}):
                candles("2026-11-12T00:15:00Z")
                paths=C.observe(drawer,{"user_data_dir":user},"2026-11-12T00:15:03Z");self.assertEqual(len(paths),3)
                first=paths[0].read_bytes();initial=json.loads(first)
                self.assertEqual(initial["price_at"],"2026-11-12T00:15:00+00:00")
                self.assertEqual(initial["arms"][C.ARMS[0]]["open_positions"][0]["native_total_profit_abs"],20.)
                for i,name in enumerate(C.ARMS):
                    with sqlite3.connect(dbs[name]) as cx:cx.execute("UPDATE trades SET close_profit_abs=? WHERE id=1",(111.2 if i==0 else 10.,))
                candles("2026-11-12T01:15:00Z")
                C.observe(drawer,{"user_data_dir":user},"2026-11-12T01:15:03Z")
                result=json.loads(paths[2].read_bytes());self.assertEqual(result["status"],"KNOWN")
                self.assertAlmostEqual(result["arms"][C.ARMS[0]]["relative_return"],.01)
                self.assertAlmostEqual(result["relative_return_difference"],0.)
                self.assertEqual(paths[0].read_bytes(),first);self.assertEqual(TradeStub.calls,[2400.,2400.])
                profile=dict(ledger_path="TEST_LEDGER",record_digest_algorithms={},commission_path="TEST_COMMISSION",risk_path="TEST_RISK")
                (root/"QUALIFICATION_INPUTS.json").write_text(json.dumps(profile))
                with patch.object(E,"read_plan",return_value=dict(state="WAIT_SAMPLE",validation=None,metrics={"completed_paper_rounds":9},missing=["DD_HISTORY"]))as reader:
                    written=C.observe(drawer,{"user_data_dir":user},"2026-11-12T01:15:04Z")
                self.assertEqual(len(written),4);published=json.loads(written[-1].read_bytes())
                self.assertEqual(published["state"],"WAIT_SAMPLE");self.assertEqual(published["missing"],["DD_HISTORY"])
                capture=json.loads(paths[1].read_bytes());self.assertEqual(capture["at"],capture["as_of"])
                self.assertEqual(reader.call_args.kwargs["end_path"],reader.call_args.kwargs["public_sources_path"])
                for account in capture["accounts"].values():
                    self.assertEqual(account["source_kind"],"ACTIVE_NATIVE_SQLITE")
                    self.assertIn(account["active_db_path"],list(map(str,dbs.values())))
                    self.assertNotIn("exchange",account["public_config"])
                    self.assertLessEqual(set(account["public_config"]["qf_freqai"]),{"trade_horizon","rule_baseline","horizons"})
                self.assertEqual(capture["arms"][C.ARMS[0]]["source_ref"],initial["arms"][C.ARMS[0]]["source_ref"])
                with sqlite3.connect(dbs[C.ARMS[0]]) as cx:cx.execute("UPDATE trades SET funding_fees=NULL WHERE id=2")
                candles("2026-11-12T01:16:00Z")
                C.observe(drawer,{"user_data_dir":user},"2026-11-12T01:16:03Z")
                current=json.loads(paths[1].read_bytes());result=json.loads(paths[2].read_bytes())
                self.assertFalse(current["arms"][C.ARMS[0]]["cost_source"]["complete"])
                self.assertEqual(current["arms"][C.ARMS[0]]["closed_profit_abs"],"UNKNOWN")
                self.assertEqual(result["relative_return_difference"],"UNKNOWN")
                self.assertEqual(paths[0].read_bytes(),first);self.assertEqual(list(folder.glob("*.tmp")),[])

    def test_qualification_helper_is_read_only_and_never_publishes_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);profile=root/"QUALIFICATION_INPUTS.json";target=root/"qf_forward_qualification_test.json"
            settings=dict(ledger_path="TEST_LEDGER",record_digest_algorithms={"test":"CORE_CANONICAL_V1"},commission_path="TEST_COMMISSION",risk_path="TEST_RISK")
            profile.write_text(json.dumps(settings));start,current=root/"start.json",root/"current.json"
            for path in (start,current):path.write_text('{"unchanged":true}')
            before=[path.read_bytes()for path in (profile,start,current)]
            with patch.object(E,"read_plan",return_value=dict(state="READONLY_ANALYSIS_READY",validation={"decision":"TEST"}))as reader:
                C._observe_qualification(profile,root/"COMPARISON_PREREGISTER.json",start,current,target,"2026-11-12T01:15:03Z")
                args=reader.call_args.kwargs
                self.assertEqual(args["public_sources_path"],current);self.assertEqual(args["end_path"],current)
                self.assertEqual(args["start_path"],start);self.assertNotIn("price_path",args)
            report=json.loads(target.read_bytes());self.assertIsNone(report["validation"])
            self.assertTrue(report["not_frozen"]);self.assertTrue(report["requires_fresh_freeze_before_signing"])
            self.assertEqual(report["signing_authorization"],"NOT_GRANTED")
            with patch.object(E,"read_plan",side_effect=RuntimeError("controlled reader failure")):
                C._observe_qualification(profile,root/"registration.json",start,current,target,"2026-11-12T01:15:03Z")
            self.assertEqual(json.loads(target.read_bytes())["state"],"WAIT")
            self.assertEqual([path.read_bytes()for path in (profile,start,current)],before)

    def test_real_active_WAL_nine_waits_sample_ten_waits_missing_history(self):
        from tests.test_forward_paper_eligibility import ForwardEligibility
        for count in (9,10):
            fixture=ForwardEligibility('runTest');fixture.setUp();self.addCleanup(fixture.doCleanups)
            if count==9:fixture.change_db('DELETE FROM trades WHERE id=10')
            fixture.active()
            current=json.loads(fixture.end.read_bytes())
            current.update(json.loads(fixture.public.read_bytes()));fixture.end.write_text(json.dumps(current))
            profile=fixture.root/'QUALIFICATION_INPUTS.json';target=fixture.root/'qf_forward_qualification_test.json'
            settings=dict(ledger_path=str(fixture.ledger),record_digest_algorithms=fixture.algorithms,
                commission_path=str(fixture.commission),risk_path=str(fixture.risk))
            profile.write_text(json.dumps(settings))
            C._observe_qualification(profile,fixture.registration,fixture.start,fixture.end,target,current['as_of'])
            report=json.loads(target.read_bytes())
            self.assertEqual(report['metrics']['completed_paper_rounds'],count)
            self.assertEqual(report['state'],'WAIT_SAMPLE'if count==9 else'WAIT',report)
            self.assertIn('original_drawdown_policy_and_full_equity_observations',report['missing'])
            self.assertIsNone(report['validation']);self.assertTrue(report['not_frozen'])

    def test_atomic_failure_preserves_original_and_cleans_temporary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"original.json";raw=b'{"original":true}\n';path.write_bytes(raw)
            with patch("os.replace",side_effect=OSError("controlled_publish_failure")):
                with self.assertRaisesRegex(OSError,"controlled_publish_failure"):C._write_analysis_json(path,{"new":True})
            self.assertEqual(path.read_bytes(),raw);self.assertEqual(list(path.parent.glob("*.tmp")),[])
            with self.assertRaises(ValueError):C._write_analysis_json(path,{"invalid":float("nan")})
            self.assertEqual(path.read_bytes(),raw);self.assertEqual(list(path.parent.glob("*.tmp")),[])


if __name__=="__main__":unittest.main()
