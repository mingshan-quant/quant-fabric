"""Actual Pandas/time/ledger contracts; no FreqAI training or venue claim."""
import copy
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer import freqai_research as F


class Forecast(unittest.TestCase):
    def setUp(self):
        self.bars = pd.DataFrame(dict(date=pd.date_range("2026-10-01", periods=700, freq="min", tz="UTC"),
            open=[100+i*.01 for i in range(700)], high=[101+i*.01 for i in range(700)],
            low=[99+i*.01 for i in range(700)], close=[100+i*.01 for i in range(700)], volume=[10.]*700))
        origin = self.bars["date"][100]
        self.at = origin + pd.Timedelta(minutes=1)
        self.pred = pd.DataFrame([dict(date_pred=origin, qf_model_version="cb_eth_"+str(int(origin.timestamp())),
            qf_recorded_at=self.at.timestamp()+1, do_predict=1, **{f"&-return_{h}m":.01 for h in F.HORIZONS})])

    def evaluate(self, **kwargs):
        now=kwargs.pop("now",self.at+pd.Timedelta(minutes=300))
        return F.evaluate(kwargs.pop("predictions",self.pred),kwargs.pop("candles",self.bars),
            "ETH/USDT:USDT",now,**kwargs)

    def test_future_changes_cannot_change_any_past_feature(self):
        a=F.features(self.bars.copy());changed=self.bars.copy()
        changed.loc[301:,["open","high","low","close","volume"]]=999999
        b=F.features(changed)
        pd.testing.assert_frame_equal(a.filter(like="%").iloc[:301],b.filter(like="%").iloc[:301])

    def test_four_future_targets_are_not_input_timeframes_or_row_shifts(self):
        labels=F.targets(self.bars.copy())
        for h in F.HORIZONS:
            self.assertAlmostEqual(labels[f"&-return_{h}m"][100],self.bars["close"][100+h]/self.bars["close"][100]-1)
        missing=self.bars.drop(index=105).reset_index(drop=True)
        self.assertTrue(pd.isna(F.targets(missing)["&-return_5m"][100]))
        train=F.targets(self.bars.iloc[:300].copy())
        self.assertTrue(train["&-return_240m"].tail(240).isna().all())
        self.assertTrue(train["&-return_240m"].iloc[:60].notna().all())

    def test_maturity_uses_real_time_and_no_later_bar_substitution(self):
        before=self.evaluate(now=self.at+pd.Timedelta(minutes=5)-pd.Timedelta(microseconds=1))
        self.assertEqual(before["targets"]["5"]["pending"],1)
        due=self.evaluate(now=self.at+pd.Timedelta(minutes=5))
        self.assertEqual(due["targets"]["5"]["model"]["calls"],1)
        missing=self.evaluate(candles=self.bars.drop(index=105))
        self.assertEqual(missing["targets"]["5"]["missing_price"],1)
        self.assertEqual(missing["targets"]["5"]["model"]["calls"],0)

    def test_late_backfill_future_model_and_untrusted_prediction_do_not_score_live(self):
        for change in (dict(qf_recorded_at=(self.at+pd.Timedelta(minutes=6)).timestamp()),
                dict(qf_model_version="cb_eth_"+str(int((self.at+pd.Timedelta(minutes=1)).timestamp()))),
                dict(do_predict=0),dict(qf_recorded_at=0)):
            pred=self.pred.copy()
            for k,v in change.items():pred[k]=v
            result=self.evaluate(predictions=pred)["targets"]["5"]
            self.assertEqual(result["model"]["calls"],0);self.assertEqual(result["unrecorded_or_invalid"],1)

    def test_unknown_costs_are_not_zero_and_baseline_uses_same_causal_input(self):
        result=self.evaluate()["targets"]["5"]
        self.assertEqual(result["model"]["hits"],1);self.assertEqual(result["baseline"]["hits"],1)
        self.assertEqual(result["paired_net_advantage"],"UNKNOWN")
        self.assertEqual(result["model"]["actual_round_net_mean"],"UNKNOWN")

    def test_actual_round_costs_include_both_fees_and_signed_funding(self):
        receipt=dict(side=1,entry_price=100,exit_price=110,entry_notional=100,
            entry_fee_usdt=.4,exit_fee_usdt=.4,funding_cash_usdt=-.2,
            closed_at=(self.at+pd.Timedelta(minutes=5)).isoformat(),
            source=dict(kind="EXCHANGE_FILLS_AND_FUNDING",complete=True,sha256="a"*64,ref="TEST_ONLY"))
        key=F.digest(["ETH/USDT:USDT",self.at.isoformat(),self.pred.iloc[0]["qf_model_version"],5])
        result=self.evaluate(costs={key:dict(model=receipt,baseline=receipt)})["targets"]["5"]
        self.assertAlmostEqual(result["model"]["actual_round_net_mean"],.09)
        self.assertEqual(result["net_gain_decision"],"NO_GAIN_RETIRE_CANDIDATE")
        broken=copy.deepcopy(receipt);broken["funding_cash_usdt"]=None
        self.assertIsNone(F.actual_net(broken,1,self.at+pd.Timedelta(minutes=6)))

    def test_signals_need_current_known_bilateral_costs_and_prediction_coverage(self):
        cost=dict(complete=True,source_ref="TEST_VENUE_OBSERVATION",
            observed_at=self.at.isoformat(),valid_until=(self.at+pd.Timedelta(minutes=2)).isoformat(),
            long=dict(entry_fee_rate=.001,exit_fee_rate=.001,funding_cost_rate=.001))
        self.assertEqual(F.signal_direction(.004,1,cost,self.at),1)
        self.assertEqual(F.signal_direction(.002,1,cost,self.at),0)
        self.assertEqual(F.signal_direction(.1,1,None,self.at),0)
        cost["long"]["funding_cost_rate"]=None
        self.assertEqual(F.signal_direction(.1,1,cost,self.at),0)

    def test_renderer_is_single_1m_four_labels_and_source_bound_identifier(self):
        config=F.render()
        self.assertEqual(config["freqai"]["feature_parameters"]["include_timeframes"],["1m"])
        self.assertEqual(config["qf_freqai"]["horizons"],[5,15,60,240])
        self.assertEqual(config["freqai"]["data_split_parameters"],dict(test_size=0,shuffle=False))
        self.assertNotEqual(config["freqai"]["identifier"],F.render([5,15])["freqai"]["identifier"])
        self.assertEqual(config["freqai"]["model_training_parameters"],
            dict(alpha=1.0,fit_intercept=True,solver="lsqr",tol=.0001))
        self.assertEqual(config["qf_freqai"]["algorithm"],"sklearn.Ridge")

    def test_existing_trial_journal_is_idempotent_and_corrections_append(self):
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp).resolve();path=root/"records/qfthin_research.jsonl";path.parent.mkdir()
            old=b'{"classification":"RESEARCH_ITEM","item":"OLD"}\n';path.write_bytes(old)
            first=F.append_trial(root,"TEST_FREQAI",dict(net="UNKNOWN"))
            again=F.append_trial(root,"TEST_FREQAI",dict(net="UNKNOWN"));self.assertEqual(first,again)
            with self.assertRaisesRegex(ValueError,"requires_correction"):
                F.append_trial(root,"TEST_FREQAI",dict(net=1))
            F.append_trial(root,"TEST_FREQAI",dict(net=1),correction_of=first["record_id"])
            self.assertTrue(path.read_bytes().startswith(old))
            self.assertEqual(len(path.read_text().splitlines()),3)

    def test_cli_renders_into_existing_keyless_dryrun_config_without_amount_overrides(self):
        with tempfile.TemporaryDirectory()as tmp:
            base=Path(tmp)/"base.json";base.write_text(json.dumps(dict(dry_run=True,stake_amount=123,exchange={"name":"binance"})))
            root=Path(__file__).resolve().parents[1]
            code="import sys;sys.path.insert(0,"+repr(str(root))+");from producer.freqai_research import main;main()"
            result=subprocess.run([sys.executable,"-B","-c",code,"render","--base",str(base),"--trade-horizon","15"],
                capture_output=True,text=True,check=True)
            value=json.loads(result.stdout)
            self.assertEqual(value["stake_amount"],123);self.assertTrue(value["dry_run"])
            self.assertEqual(value["qf_freqai"]["trade_horizon"],15)

    def test_cli_reads_native_prediction_pickle_and_exact_candle_answers(self):
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp);pred=root/"historic_predictions.pkl"
            pd.to_pickle({"ETH/USDT:USDT":self.pred},pred)
            bars=self.bars.copy();bars["date"]=bars["date"].dt.as_unit("ns").astype("int64")//1_000_000
            data=root/"candles.json";data.write_text(json.dumps(bars.values.tolist()))
            source=Path(__file__).resolve().parents[1]
            code="import sys;sys.path.insert(0,"+repr(str(source))+");from producer.freqai_research import main;main()"
            r=subprocess.run([sys.executable,"-B","-c",code,"evaluate","--predictions",str(pred),
                "--candles",str(data),"--pair","ETH/USDT:USDT","--as-of",(self.at+pd.Timedelta(minutes=300)).isoformat()],
                capture_output=True,text=True,check=True)
            result=json.loads(r.stdout);self.assertEqual(result["targets"]["240"]["model"]["calls"],1)
            self.assertEqual(result["targets"]["240"]["model"]["actual_round_net_mean"],"UNKNOWN")


if __name__ == "__main__":
    unittest.main()
