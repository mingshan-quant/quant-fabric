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
                with sqlite3.connect(dbs[C.ARMS[0]]) as cx:cx.execute("UPDATE trades SET funding_fees=NULL WHERE id=2")
                candles("2026-11-12T01:16:00Z")
                C.observe(drawer,{"user_data_dir":user},"2026-11-12T01:16:03Z")
                current=json.loads(paths[1].read_bytes());result=json.loads(paths[2].read_bytes())
                self.assertFalse(current["arms"][C.ARMS[0]]["cost_source"]["complete"])
                self.assertEqual(current["arms"][C.ARMS[0]]["closed_profit_abs"],"UNKNOWN")
                self.assertEqual(result["relative_return_difference"],"UNKNOWN")
                self.assertEqual(paths[0].read_bytes(),first);self.assertEqual(list(folder.glob("*.tmp")),[])

    def test_atomic_failure_preserves_original_and_cleans_temporary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"original.json";raw=b'{"original":true}\n';path.write_bytes(raw)
            with patch("os.replace",side_effect=OSError("controlled_publish_failure")):
                with self.assertRaisesRegex(OSError,"controlled_publish_failure"):C._write_analysis_json(path,{"new":True})
            self.assertEqual(path.read_bytes(),raw);self.assertEqual(list(path.parent.glob("*.tmp")),[])
            with self.assertRaises(ValueError):C._write_analysis_json(path,{"invalid":float("nan")})
            self.assertEqual(path.read_bytes(),raw);self.assertEqual(list(path.parent.glob("*.tmp")),[])


if __name__=="__main__":unittest.main()
