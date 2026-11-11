"""Render/config and causal Pandas methods only; official engine loading is Main's test."""
import ast
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer import paper_rule_arms as P

START="2026-11-11T19:00:00+00:00"
END="2026-11-14T19:00:00+00:00"


def base():
    return dict(dry_run=True,dry_run_wallet=653.,stake_currency="USDT",stake_amount="unlimited",
        max_open_trades=2,tradable_balance_ratio=1.,trading_mode="futures",margin_mode="isolated",
        exchange=dict(name="binance",key="TEST_NOT_A_KEY",secret="TEST_NOT_A_SECRET"),
        entry_pricing=dict(price_side="other",use_order_book=True,order_book_top=1),
        exit_pricing=dict(price_side="other",use_order_book=True,order_book_top=1),
        order_types=dict(entry="market",exit="market",stoploss="market",stoploss_on_exchange=False),
        unfilledtimeout=dict(entry=1,exit=1,unit="minutes"),
        api_server=dict(enabled=True,listen_ip_address="0.0.0.0",username="TEST",password="TEST",
            jwt_secret_key="T"*32,ws_token="T"*32),
        freqai=dict(enabled=True),qf_freqai=dict(horizons=[5]))


def subject(arm):
    tree=ast.parse(arm["strategy_source"])
    native=importlib.util.find_spec("freqtrade") is not None
    if not native:
        tree.body=[n for n in tree.body if not isinstance(n,ast.ImportFrom) or n.module!="freqtrade.strategy"]
        next(n for n in tree.body if isinstance(n,ast.ClassDef)).bases=[]
    scope={};exec(compile(tree,"<existing-leader-and-window-methods>","exec"),scope)
    obj=scope[arm["strategy_name"]](arm["config"]) if native else scope[arm["strategy_name"]]()
    obj.config=arm["config"]
    return obj


class PaperArms(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.arms,self.prereg=P.render(base(),self.tmp.name,START,END)

    def test_configs_are_independent_keyless_same_budget_and_have_no_freqai(self):
        before=base();P.render(before,self.tmp.name,START,END);self.assertEqual(before,base())
        self.assertEqual(self.arms["fade"]["config"]["api_server"]["listen_port"],16002)
        self.assertEqual(self.arms["follow"]["config"]["api_server"]["listen_port"],16003)
        self.assertNotEqual(self.arms["fade"]["config"]["db_url"],self.arms["follow"]["config"]["db_url"])
        for arm in self.arms.values():
            cfg=arm["config"];self.assertTrue(cfg["dry_run"]);self.assertNotIn("freqai",cfg)
            self.assertEqual((cfg["exchange"]["key"],cfg["exchange"]["secret"]),("",""))
            self.assertEqual(cfg["exchange"]["pair_whitelist"],P.PAIRS)
            self.assertEqual(cfg["dry_run_wallet"],653.);self.assertEqual(cfg["stake_amount"],"unlimited")
            self.assertEqual(cfg["fee"],.0005);self.assertNotIn("futures_funding_rate",cfg)
            self.assertEqual(subject(arm).informative_pairs(),[("BTC/USDT:USDT","1h")])

    def test_follow_fade_are_opposite_and_future_changes_do_not_change_past(self):
        dates=pd.date_range(pd.Timestamp(START)-pd.Timedelta(hours=40),periods=80,freq="h")
        target=pd.DataFrame(dict(date=dates,close=100.,volume=1.));leader=target.copy()
        leader.loc[40:59,"close"]=101.;leader.loc[60:,"close"]=99.
        results={}
        for name,arm in self.arms.items():
            obj=subject(arm);obj.dp=SimpleNamespace(get_pair_dataframe=lambda **kw:leader.copy())
            run=lambda:obj.populate_entry_trend(obj.populate_indicators(target.copy(),dict(pair=P.PAIRS[0])),{})
            results[name]=run();before=results[name].iloc[:50].copy()
            saved=leader.copy();leader.loc[50:,"close"]=1e9
            pd.testing.assert_frame_equal(before,run().iloc[:50]);leader=saved
            own=obj.populate_indicators(target.copy(),dict(pair="BTC/USDT:USDT"))
            self.assertEqual(int(own.leader_long.sum()+own.leader_short.sum()),0)
        self.assertEqual(results["follow"].index[results["follow"].enter_long.eq(1)].tolist(),[40])
        pd.testing.assert_series_equal(results["follow"].enter_long,results["fade"].enter_short,check_names=False)
        pd.testing.assert_series_equal(results["follow"].enter_short,results["fade"].enter_long,check_names=False)

    def test_window_rejects_late_entries_but_keeps_existing_position_exit(self):
        start,end=pd.Timestamp(START),pd.Timestamp(END)
        for arm in self.arms.values():
            obj=subject(arm)
            accepted=lambda at:obj.confirm_trade_entry(P.PAIRS[0],"market",1.,100.,"GTC",at,None,"long")
            self.assertFalse(accepted(start-pd.Timedelta(microseconds=1)))
            self.assertTrue(accepted(start));self.assertTrue(accepted(end-pd.Timedelta(microseconds=1)))
            self.assertFalse(accepted(end));obj.config["dry_run"]=False;self.assertFalse(accepted(start))
            trade=SimpleNamespace(open_date_utc=(end-pd.Timedelta(minutes=30)).to_pydatetime())
            self.assertIsNone(obj.custom_exit(P.PAIRS[0],trade,(end+pd.Timedelta(minutes=29)).to_pydatetime(),100.,0.))
            self.assertEqual(obj.custom_exit(P.PAIRS[0],trade,(end+pd.Timedelta(minutes=30)).to_pydatetime(),100.,0.),"leader_fixed_horizon")
            frame=pd.DataFrame(dict(date=[start-pd.Timedelta(hours=2),start-pd.Timedelta(hours=1),end-pd.Timedelta(hours=1)],leader_long=1,leader_short=0,leader_market_up=True))
            result=obj.populate_entry_trend(frame,{})
            self.assertEqual((result.enter_long+result.enter_short).tolist(),[0,1,0])

    def test_preregistration_is_fixed_source_bound_and_costs_not_called_actual(self):
        again=P.render(base(),self.tmp.name,START,END)[1];self.assertEqual(again,self.prereg)
        self.assertEqual(self.prereg["cost"]["actual_bilateral_fees_and_funding"],"UNKNOWN")
        self.assertEqual(self.prereg["cost"]["promotion"],"NOT_GRANTED")
        self.assertNotEqual(self.prereg["arms"]["fade"]["strategy_sha256"],self.prereg["arms"]["follow"]["strategy_sha256"])
        with self.assertRaisesRegex(ValueError,"identity"):P.render(dict(base(),dry_run=False),self.tmp.name,START,END)

    def test_directory_or_api_auth_changes_do_not_create_a_new_trial(self):
        changed=base();changed["api_server"]["password"]="ANOTHER_TEST_PASSWORD"
        other=P.render(changed,Path(self.tmp.name)/"another",START,END)[1]
        self.assertEqual(other["experiment_id"],self.prereg["experiment_id"])
        self.assertNotEqual(other["arms"]["follow"]["config_sha256"],self.prereg["arms"]["follow"]["config_sha256"])
        changed["order_types"]["entry"]="limit"
        self.assertNotEqual(P.render(changed,self.tmp.name,START,END)[1]["experiment_id"],self.prereg["experiment_id"])

    def test_cli_writes_existing_ft_inputs_without_starting_anything(self):
        root=Path(self.tmp.name);path=root/"base.json";path.write_text(json.dumps(base()))
        repo=Path(__file__).resolve().parents[1]
        code="import sys;sys.path.insert(0,"+repr(str(repo))+");from producer.paper_rule_arms import main;main()"
        result=subprocess.run([sys.executable,"-I","-B","-c",code,"--base",str(path),"--output",str(root/"arms"),"--start",START,"--end",END],capture_output=True,text=True,check=True)
        self.assertEqual(json.loads(result.stdout)["status"],"RENDERED_NOT_STARTED")
        self.assertTrue((root/"arms/PREREGISTER.json").is_file())
        for direction,name,port in P.ARMS:
            folder=root/"arms"/direction
            self.assertTrue((folder/(name+".py")).is_file());self.assertFalse((folder/"trades.dryrun.sqlite").exists())
            self.assertEqual(json.loads((folder/"config.json").read_text())["api_server"]["listen_port"],port)
        self.assertNotIn("TEST_NOT_A_KEY",(root/"arms/follow/config.json").read_text())


if __name__=="__main__":unittest.main()
