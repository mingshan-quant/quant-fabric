"""Frozen numeric checkpoint fixtures, causal inputs and verified public SDK boundary.

Local fallback replaces only unavailable IStrategy base; no native loading claim.
Native sklearn case runs when installed; no venue/order/package/ledger actions.
"""
import ast
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
import numpy as np
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from producer import freqai_frozen_strategy as G
from producer import freqai_research as F

# Deterministic small numeric fixtures; actual models/data remain outside Git.
def exports():
    from tests.test_freqai_affine_export import numerical_fixture
    models={}
    for i,pair in enumerate(("ETH/USDT:USDT","SOL/USDT:USDT")):
        model=numerical_fixture();model.pop("export_sha256")
        model.update(algorithm="sklearn.Ridge",output_dtype="float64",pair=pair,
            trained_timestamp=1794436840+i,model_version="test_"+str(1794436840+i),
            configuration_sha256="0"*64,
            sources={n:"1"*64 for n in ("freqai_research.py","freqai_multi_target_strategy.py","freqai/QFMultiTargetRegressor.py")},
            native_files={n:dict(sha256="2"*64) for n in ("model","features","labels","metadata")})
        for name in ("feature_scaler","label_scaler"):model[name]["inverse_clips"]=False
        model["coefficients"][0][0]+=i*.01
        model["export_sha256"]=F.digest(model);models[pair]=model
    return models


FROZEN_EXPORTS=exports()

NOW = datetime(2026,11,12,11,40,2,tzinfo=timezone.utc)


class Clock(datetime):
    @classmethod
    def now(cls,tz=None):return NOW if tz else NOW.replace(tzinfo=None)


def commission():
    # Test cost observation only: actual future realized cost remains UNKNOWN.
    return {pair:{"60":dict(complete=True,source_ref="TEST_ACCOUNT_COMMISSION_OBSERVATION",
        observed_at="2026-11-11T18:28:26.726755+00:00",valid_until="2026-11-13T00:00:00+00:00",
        **{side:dict(entry_fee_rate=.0005,exit_fee_rate=.0005,funding_cost_rate=None)
        for side in ("long","short")})} for pair in FROZEN_EXPORTS}


def load_logic(source):
    tree=ast.parse(source);scope={"__name__":"frozen_strategy_test"}
    if importlib.util.find_spec("freqtrade") is None:
        # Logic-only local fallback. Main's installed official SDK uses the unchanged import.
        tree.body=[node for node in tree.body if not (isinstance(node,ast.ImportFrom) and node.module=="freqtrade.strategy")]
        scope["IStrategy"]=object
    exec(compile(tree,"<generated_strategy.py>","exec"),scope)
    scope["datetime"]=Clock
    return scope


class FrozenStrategy(unittest.TestCase):
    def setUp(self):
        i=np.arange(700,dtype="float64");close=100+np.sin(i/13)*2+i*.001
        self.bars=pd.DataFrame(dict(date=pd.date_range("2026-11-12",periods=700,freq="min",tz="UTC"),
            open=close-.03,high=close+.2,low=close-.3,close=close,volume=10+np.cos(i/11)))
        self.pair="ETH/USDT:USDT";self.calls=[]

    def strategy(self,costs=None,funding=None):
        source=G.render(FROZEN_EXPORTS,costs)
        scope=load_logic(source);cls=scope["QFThinNRFrozenRidge"]
        obj=cls.__new__(cls);obj.config={"dry_run":True,"fee":.99}
        def read(pair):
            self.calls.append(pair)
            return funding if funding is not None else dict(fundingTimestamp=int((NOW+timedelta(hours=2)).timestamp()*1000))
        obj.dp=SimpleNamespace(funding_rate=read)
        return obj,source

    def test_two_pair_exports_dispatch_same_four_values_and_ordinary_contract(self):
        strategy,source=self.strategy(commission());tree=ast.parse(source)
        self.assertEqual(len([n for n in ast.walk(tree) if isinstance(n,ast.ClassDef)]),1)
        imports=[n.module for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)]
        self.assertFalse(any(n and n.startswith(("producer","sklearn","pickle","cloudpickle")) for n in imports))
        self.assertLessEqual(len(source.encode()),50000)
        for pair,model in FROZEN_EXPORTS.items():
            with self.subTest(pair=pair):
                actual=strategy.populate_indicators(self.bars.copy(),{"pair":pair})
                features=F.features(self.bars.copy()).loc[:,model["features"]]
                valid=np.isfinite(features).all(axis=1)
                expected=F.affine_predict(model,features.loc[valid])
                np.testing.assert_allclose(actual.loc[valid,model["targets"]],expected,rtol=1e-12,atol=1e-12)
                self.assertTrue(actual.loc[valid,"do_predict"].eq(1).all())
                self.assertTrue(actual["qf_frozen_model_version"].eq(model["model_version"]).all())
                forecast=float(actual.iloc[-1]["&-return_60m"])
                sign=F.signal_direction(forecast,1,strategy._signal_costs(pair,NOW-timedelta(seconds=2)),NOW)
                entered=strategy.populate_entry_trend(actual,{"pair":pair})
                self.assertEqual(int(entered["enter_long"].sum()),int(sign==1))
                self.assertEqual(int(entered["enter_short"].sum()),int(sign==-1))
        self.assertEqual((strategy.timeframe,strategy.trade_horizon,strategy.stoploss,strategy.can_short),("1m",60,-.99,True))
        self.assertEqual(strategy.minimal_roi,{})
        from executor.freqtrade_consumer import parameter_mode
        self.assertEqual(parameter_mode(b"{}","QFThinNRFrozenRidge",source.encode()),"DEFAULTS")

    def test_future_data_cannot_change_past_features_or_frozen_predictions(self):
        strategy,_=self.strategy();changed=self.bars.copy()
        changed.loc[401:,["open","high","low","close","volume"]]=9999.
        a=strategy.populate_indicators(self.bars.copy(),{"pair":self.pair})
        b=strategy.populate_indicators(changed,{"pair":self.pair})
        columns=list(F.AFFINE_FEATURES)+list(F.AFFINE_LABELS)+["do_predict"]
        pd.testing.assert_frame_equal(a.loc[:400,columns],b.loc[:400,columns])

    def test_absolute_model_expiry_suppresses_new_signals_but_keeps_original_exit(self):
        end='2026-11-12T11:35:00Z'
        source=G.render(FROZEN_EXPORTS,commission(),valid_until={p:end for p in FROZEN_EXPORTS})
        scope=load_logic(source);cls=scope['QFThinNRFrozenRidge'];strategy=cls.__new__(cls)
        strategy.dp=SimpleNamespace(funding_rate=lambda pair:None)
        result=strategy.populate_indicators(self.bars.copy(),{'pair':self.pair})
        expired=pd.to_datetime(result.date,utc=True)+pd.Timedelta(minutes=1)>=pd.Timestamp(end)
        self.assertTrue(result.loc[expired,'do_predict'].eq(0).all())
        self.assertTrue(result.loc[expired,list(F.AFFINE_LABELS)].isna().all().all())
        def must_not_read_costs(*args):raise AssertionError('expired entry reached costs')
        strategy._signal_costs=must_not_read_costs
        for candle,wall in (('11:39','11:34'),('11:33','11:36')):
            class FrozenClock(datetime):
                @classmethod
                def now(cls,tz=None):return datetime.fromisoformat('2026-11-12T'+wall+':00+00:00')
            scope['datetime']=FrozenClock
            frame=self.frame(.1);frame['date']=pd.Timestamp('2026-11-12T'+candle+':00Z')
            entered=strategy.populate_entry_trend(frame,{'pair':self.pair})
            self.assertEqual(int(entered[['enter_long','enter_short']].to_numpy().sum()),0)
        trade=SimpleNamespace(enter_tag='freqai_frozen_60m',open_date_utc=NOW-timedelta(minutes=60))
        self.assertEqual(strategy.custom_exit(self.pair,trade,NOW,100,0),'freqai_horizon_due')

    def test_missing_elapsed_bar_unmapped_pair_and_future_trained_model_never_signal(self):
        strategy,_=self.strategy(commission())
        missing=strategy.populate_indicators(self.bars.drop(index=694),{"pair":self.pair})
        self.assertTrue(pd.isna(missing.iloc[-1]["%-return_5m"]))
        self.assertEqual(int(missing.iloc[-1]["do_predict"]),0)
        unmapped=strategy.populate_indicators(self.bars.copy(),{"pair":"BNB/USDT:USDT"})
        self.assertEqual(int(unmapped["do_predict"].sum()),0)
        before=self.bars.copy();before["date"]-=pd.Timedelta(days=2)
        future=strategy.populate_indicators(before,{"pair":self.pair})
        self.assertEqual(int(future["do_predict"].sum()),0)
        for frame,pair in ((missing,self.pair),(unmapped,"BNB/USDT:USDT"),(future,self.pair)):
            entered=strategy.populate_entry_trend(frame,{"pair":pair})
            self.assertEqual(int(entered[["enter_long","enter_short"]].to_numpy().sum()),0)
            self.assertEqual(entered.iloc[-1]["qf_frozen_signal_context"],"")

    def frame(self,value=.01):
        frame=self.bars.tail(1).copy();frame["&-return_60m"]=value;frame["do_predict"]=1
        return frame

    def test_known_bilateral_costs_allow_both_directions_but_not_cost_equality(self):
        strategy,_=self.strategy(commission())
        for forecast,long_,short in ((.01,1,0),(-.01,0,1),(.001,0,0),(-.001,0,0)):
            with self.subTest(forecast=forecast):
                entered=strategy.populate_entry_trend(self.frame(forecast),{"pair":self.pair})
                self.assertEqual(int(entered.iloc[-1]["enter_long"]),long_)
                self.assertEqual(int(entered.iloc[-1]["enter_short"]),short)
        self.assertIsNone(commission()[self.pair]["60"]["long"]["funding_cost_rate"])

    def test_missing_expired_incomplete_or_unknown_fee_is_not_config_fee_or_zero(self):
        variants=[None,commission(),commission(),commission(),commission()]
        variants[1][self.pair]["60"]["valid_until"]="2026-11-12T00:00Z"
        variants[2][self.pair]["60"]["complete"]=False
        variants[3][self.pair]["60"]["long"]["exit_fee_rate"]=None
        variants[4][self.pair]["60"]["observed_at"]="2026-11-12T12:00Z"
        for costs in variants:
            strategy,_=self.strategy(costs)
            frame = strategy.populate_indicators(self.bars.copy(), {"pair":self.pair})
            frame.loc[frame.index[-1], "&-return_60m"] = .01
            entered=strategy.populate_entry_trend(frame,{"pair":self.pair})
            self.assertEqual(int(entered[["enter_long","enter_short"]].to_numpy().sum()),0)
            self.assertEqual(entered.iloc[-1]["qf_frozen_signal_context"],"")

    def test_placeholder_source_and_invalid_fee_do_not_cover_a_peer_without_signal(self):
        for field, value in (("source_ref", "UNKNOWN"), ("entry_fee_rate", True), ("entry_fee_rate", 2)):
            with self.subTest(field=field, value=value):
                costs = commission()
                observed = costs[self.pair]["60"]
                (observed if field == "source_ref" else observed["short"])[field] = value
                strategy, _ = self.strategy(costs)
                frame = strategy.populate_indicators(self.bars.copy(), {"pair": self.pair})
                frame.loc[frame.index[-1], "&-return_60m"] = .0001
                row = strategy.populate_entry_trend(frame, {"pair": self.pair}).iloc[-1]
                self.assertEqual((row["enter_long"], row["enter_short"]), (0, 0))
                self.assertEqual(row["qf_frozen_signal_context"], "")

    def test_current_funding_timestamp_missing_equal_or_crossing_cannot_be_rescued_by_later_field(self):
        for funding in ({},{"nextFundingTimestamp":int((NOW+timedelta(hours=8)).timestamp()*1000)},
            {"fundingTimestamp":int((NOW+timedelta(minutes=60)).timestamp()*1000),
             "nextFundingTimestamp":int((NOW+timedelta(hours=8)).timestamp()*1000)},
            {"fundingTimestamp":int((NOW+timedelta(minutes=59)).timestamp()*1000)}):
            strategy,_=self.strategy(commission(),funding)
            entered=strategy.populate_entry_trend(self.frame(),{"pair":self.pair})
            self.assertEqual(int(entered[["enter_long","enter_short"]].to_numpy().sum()),0)
            self.assertEqual(entered.iloc[-1]["qf_frozen_signal_context"],"")

    def test_expired_or_unknown_entry_costs_do_not_change_due_exit(self):
        strategy,_=self.strategy();trade=SimpleNamespace(enter_tag="freqai_frozen_60m",open_date_utc=NOW)
        self.assertIsNone(strategy.custom_exit(self.pair,trade,NOW+timedelta(minutes=60)-timedelta(microseconds=1),1.,0.))
        self.assertEqual(strategy.custom_exit(self.pair,trade,NOW+timedelta(minutes=60),1.,0.),"freqai_horizon_due")
        self.assertEqual(int(strategy.populate_exit_trend(self.bars.copy(),{}).exit_long.sum()),0)

    def test_corrupt_missing_provenance_or_dropped_feature_export_is_rejected(self):
        for changed in ("digest","provenance","support","dtype"):
            models=copy.deepcopy(FROZEN_EXPORTS);model=models[self.pair]
            if changed=="digest":model["coefficients"][0][0]+=1
            elif changed=="provenance":del model["native_files"]["features"]
            elif changed=="support":model["support"][0]=False
            else:model["input_dtype"]="float32"
            with self.assertRaises(ValueError):G.render(models)
        with self.assertRaisesRegex(ValueError,"strategy_class"):G.render(FROZEN_EXPORTS,strategy_class="Bad:class")

    @unittest.skipUnless(importlib.util.find_spec("sklearn"),"native sklearn absent: native model-method comparison NOT run")
    def test_checkpoint_values_through_native_minmax_and_ridge_methods(self):
        from sklearn.linear_model import Ridge
        from sklearn.preprocessing import MinMaxScaler
        strategy,_=self.strategy()
        for pair,model in FROZEN_EXPORTS.items():
            # Restore only documented fitted numeric state from the numeric fixture, not a new fit.
            fs=MinMaxScaler(feature_range=tuple(model["feature_scaler"]["feature_range"]),clip=model["feature_scaler"]["clip"])
            ls=MinMaxScaler(feature_range=tuple(model["label_scaler"]["feature_range"]),clip=model["label_scaler"]["clip"])
            for scaler,part,count in ((fs,model["feature_scaler"],7),(ls,model["label_scaler"],4)):
                scaler.scale_=np.array(part["scale"],dtype="float64");scaler.min_=np.array(part["min"],dtype="float64")
                scaler.n_features_in_=count
            ridge=Ridge();ridge.coef_=np.array(model["coefficients"],dtype="float64")
            ridge.intercept_=np.array(model["intercept"],dtype="float64");ridge.n_features_in_=7
            frame=strategy.populate_indicators(self.bars.copy(),{"pair":pair})
            valid=frame.do_predict.eq(1);matrix=frame.loc[valid,model["features"]].to_numpy()
            native=ls.inverse_transform(ridge.predict(fs.transform(matrix)))
            np.testing.assert_allclose(frame.loc[valid,model["targets"]],native,rtol=1e-12,atol=1e-12)


if __name__=="__main__":unittest.main()
