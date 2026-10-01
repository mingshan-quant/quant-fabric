"""Builder fixtures only. No native Freqtrade run and no economic acceptance."""
import ast
import copy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import io
import json
import ntpath
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import sys
import types
import unittest
import uuid
import zipfile
from unittest.mock import patch

import numpy as np
import pandas as pd

from artifact_rebind import canonical, digest, rebind, sha
from build_candidates import HERE, SNAP, OUT, REL, PROGRAM_ID, TRIALS, BASE_BUNDLE_SHA, BASE_MANIFEST, CREATED, build

sys.path.insert(0, str(SNAP / "10_scripts"))
import research_program_controller as controller


def read(path):
    return json.loads(path.read_text())


def cashflow(price="-1", count=1):
    """Fabricated reconciliation-complete fixture, never a market result."""
    contract = read(OUT / REL / "throttle12.task.json")["params"]["cashflow_evidence_contract"]
    p = Decimal(price) if count else Decimal(0)
    fee, slip, stress = (Decimal("0.1") * count, Decimal("0.1") * count, Decimal("0.2") * count)
    native = p - fee
    totals = {"price_pnl": str(p), "funding_pnl": "0", "fees": str(fee),
        "slippage_cost": str(slip), "native_profit_abs": str(native),
        "net_after_slippage": str(native-slip), "stress_net": str(native-stress),
        "open_notional": str(100*count), "close_notional": str(100*count),
        "stress_slippage_open": str(Decimal("0.1")*count),
        "stress_slippage_close": str(Decimal("0.1")*count),
        "stress_additional_fee": "0", "stress_adverse_funding": "0"}
    c = {"schema": "cashflow_evidence_v1", "status": "VALID", "valid": True, "complete": True,
        "evidence_class": "development", "independent_acceptance": False,
        "oos_promotion_eligible": False, "live_trading_authorized": False,
        "contract": contract, "contract_sha256": digest(contract),
        "count": {"declared": count, "emitted": count, "observed": count, "transactions": count*5},
        "trades": [{}]*count, "transactions": [{}]*(count*5), "errors": [],
        "reconciliation": {"all_trades_agree": True, "aggregate_agrees": True},
        "native_profit_abs_tolerance": "0.0000001", "native_profit_total_abs": str(native),
        "totals": totals}
    c["canonical_sha256"] = digest(c)
    return c


class Inputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build()
        cls.program = read(HERE / "program.fragment.json")
        cls.program["expires_at"] = "2026-09-20T00:00:00Z"
        cls.now = datetime(2026, 9, 19, 17, tzinfo=timezone.utc)

    def task(self, trial_id="throttle12"):
        trial = next(t for t in self.program["trials"] if t["trial_id"] == trial_id)
        return controller.build_task(self.program, {"trial": trial,
            "research_semantic_sha256": digest(trial["research_identity"])}, OUT)

    def done(self, trial_id="throttle12", suffix=""):
        t = self.task(trial_id)
        t.update(status="completed", timestamp=(self.now-timedelta(minutes=5)).isoformat())
        t["task_id"] += suffix
        return t

    def test_program_existing_schema_and_first(self):
        controller.validate_program(self.program, self.now)
        selected = controller.select_trial(self.program, [], {}, self.now)
        self.assertEqual(selected["trial"]["trial_id"], "throttle12")

    def test_all_task_hashes_and_cost_contracts(self):
        for trial in self.program["trials"]:
            task = self.task(trial["trial_id"])
            p = task["params"]
            self.assertEqual(sha(p["strategy_file_content"].encode()), p["strategy_file_sha256"])
            self.assertEqual(sha((OUT/trial["strategy_contract_path"]).read_bytes()), p["strategy_contract_sha256"])
            self.assertTrue(p["require_native_execution_contract_v1"])
            self.assertEqual(p["fee"], 0.0005)
            self.assertEqual(p["slippage_assumption"], 0.0005)
            self.assertEqual(p["initial_balance"], 10000)
            self.assertNotIn("oos_timerange", p)
            self.assertNotIn("forward_timerange", p)
            e = p["deterministic_validator_metadata"]
            self.assertEqual(digest({k:v for k,v in e.items() if k != "execution_contract_sha256"}), e["execution_contract_sha256"])

    def test_cost_branch(self):
        selected = controller.select_trial(self.program, [self.done()], {"throttle12":cashflow("-0.1")}, self.now)
        self.assertEqual(selected["trial"]["trial_id"], "hold6")

    def test_price_branch(self):
        selected = controller.select_trial(self.program, [self.done()], {"throttle12":cashflow("-1")}, self.now)
        self.assertEqual(selected["trial"]["trial_id"], "trend24")

    def test_equality_is_cost_branch(self):
        self.assertEqual(controller.branch_class(cashflow("-0.2")), "COST_OR_CARRY_DOMINATES")

    def test_zero_signal_does_not_dispatch_successor(self):
        s = controller.select_trial(self.program,[self.done()],{"throttle12":cashflow(count=0)},self.now)
        self.assertEqual(s["status"], "WAIT_ZERO_SIGNAL_REVIEW")

    def test_missing_result_waits(self):
        self.assertEqual(controller.select_trial(self.program,[self.done()],{},self.now)["status"], "WAIT_RESULT_CUSTODY_OR_REPAIR")

    def test_invalid_cashflow_rejected(self):
        c=cashflow();c["totals"]["net_after_slippage"]="1"
        with self.assertRaises(ValueError):
            controller.select_trial(self.program,[self.done()],{"throttle12":c},self.now)

    def test_in_flight_blocks_parallel_claim(self):
        t=self.done();t["status"]="running"
        self.assertEqual(controller.select_trial(self.program,[t],{},self.now)["status"],"WAIT_IN_FLIGHT")

    def test_conditional_alternatives_stop_after_selected_successor(self):
        for tid,price in (("hold6","-0.1"),("trend24","-1")):
            s=controller.select_trial(self.program,[self.done(),self.done(tid)],
                {"throttle12":cashflow(price),tid:cashflow(price)},self.now)
            self.assertEqual(s["status"],"PROGRAM_COMPLETE")

    def test_global_three_attempt_budget(self):
        rows=[self.done(suffix="-attempt1"),self.done(suffix="-attempt2"),self.done("hold6")]
        s=controller.select_trial(self.program,rows,{"throttle12":cashflow("-0.1"),"hold6":cashflow("-0.1")},self.now)
        self.assertEqual(s["status"],"BUDGET_COMPLETE")

    def test_classified_transport_retry_only(self):
        t=self.done();t["status"]="failed"
        s=controller.select_trial(self.program,[t],{},self.now,{t["task_id"]:{"sha256":"a"*64}})
        self.assertEqual(s["transport_retry_attempt"],1)
        retried=controller.build_task(self.program,s,OUT)
        self.assertNotEqual(retried["task_id"],t["task_id"])
        self.assertEqual(retried["params"]["research_semantic_sha256"],t["params"]["research_semantic_sha256"])

    def test_second_same_trial_retry_denied(self):
        t=self.done();t["status"]="failed"
        r=copy.deepcopy(t);r["task_id"]+="-retry1"
        s=controller.select_trial(self.program,[t,r],{},self.now,{r["task_id"]:{"sha256":"a"*64}})
        self.assertEqual(s["status"],"WAIT_RESULT_CUSTODY_OR_REPAIR")

    def test_program_mutation_after_attempt_rejected(self):
        t=self.done();t["params"]["research_program_sha256"]="a"*64
        with self.assertRaisesRegex(ValueError,"program_mutation"):
            controller.select_trial(self.program,[t],{},self.now)

    def test_old_core_archives_unchanged(self):
        original=(SNAP/"11_packages/research_artifacts"/BASE_MANIFEST.replace(".json",".zip")).read_bytes()
        self.assertEqual(sha(original),BASE_BUNDLE_SHA)
        with zipfile.ZipFile(io.BytesIO(original)) as src:
            for trial in self.program["trials"]:
                p=self.task(trial["trial_id"])["params"]
                a=p["research_input_artifact"]
                z=OUT/"11_packages/research_artifacts"/a["bundle_url"].rsplit("/",1)[1]
                with zipfile.ZipFile(z) as dst:
                    for name in src.namelist():
                        if name!="manifest.json": self.assertEqual(src.read(name),dst.read(name))
                    m=dst.read("manifest.json")
                    self.assertEqual(sha(m),a["manifest_sha256"])
                    self.assertEqual(json.loads(m)["research_identity"],a["research_identity"])
                    self.assertEqual(sha(z.read_bytes()),a["bundle_sha256"])

    def test_rebind_rejects_changed_source(self):
        p=self.task()["params"]
        with self.assertRaisesRegex(ValueError,"source_bundle_hash"):
            rebind(b"wrong",b"{}",BASE_BUNDLE_SHA,p["research_input_artifact"]["research_identity"],"test-id",CREATED)

    def test_protected_window_rejected(self):
        p=self.task()["params"];identity=copy.deepcopy(p["research_input_artifact"]["research_identity"])
        identity["timerange"]="20260712-20260812"
        old=SNAP/"11_packages/research_artifacts"/BASE_MANIFEST
        with self.assertRaisesRegex(ValueError,"window_or_asset"):
            rebind(old.with_suffix(".zip").read_bytes(),old.read_bytes(),BASE_BUNDLE_SHA,identity,"test-id",CREATED)


class Strategy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        strategy_module=types.ModuleType("freqtrade.strategy")
        strategy_module.IStrategy=type("IStrategy",(),{})
        strategy_module.informative=lambda *a,**kw: lambda f:f
        talib=types.ModuleType("talib");talib.abstract=types.ModuleType("talib.abstract")
        # Only inherited entry/exit rules and extension are tested; no TA-Lib indicator claim.
        with patch.dict(sys.modules,{"freqtrade":types.ModuleType("freqtrade"),"freqtrade.strategy":strategy_module,
                                     "talib":talib,"talib.abstract":talib.abstract}):
            source=(OUT/REL/"QFBTCBasisThrottle12.py").read_text()
            extension=(HERE/"strategy_extension.py.txt").read_text()
            cls.ns={};exec(compile(source+"\n"+extension,"strategy_fixture","exec"),cls.ns)

    def frame(self,n=80):
        return pd.DataFrame({"date":pd.date_range("2025-06-01",periods=n,freq="h",tz="UTC"),
            "volume":[2.0]*n,"volume_mean":[1.0]*n,"atr_pct":[.01]*n,
            "basis_value":[-.001 if i%2 else .001 for i in range(n)],
            "alpha_value":[-2.0 if i%2 else 2.0 for i in range(n)],"close":np.arange(n)+100.0})

    def test_exact_twelve_hour_causal_spacing(self):
        fn=self.ns['qf_entry_throttle_ms']
        self.assertEqual(fn([0,3600000,43200000,46800000,86400000],[True]*5),[True,False,True,False,True])

    def test_prefix_invariance(self):
        s=self.ns['QFBTCBasisThrottle12']();f=self.frame()
        full=s.populate_entry_trend(f.copy(),{})
        short=s.populate_entry_trend(f.iloc[:45].copy(),{})
        pd.testing.assert_frame_equal(full.iloc[:45],short)

    def test_unordered_input_fails(self):
        with self.assertRaises(ValueError):self.ns['qf_entry_throttle_ms']([1,1],[True,True])

    def test_parent_exit_risk_unchanged(self):
        parent=self.ns['BTCBasisDislocationRelativeValueReversionV1'];child=self.ns['QFBTCBasisThrottle12']
        for k in ['stoploss','minimal_roi','THRESHOLDS','startup_candle_count','can_short']:
            self.assertEqual(getattr(parent,k),getattr(child,k))
        self.assertIs(parent.populate_exit_trend,child.populate_exit_trend)

    def test_signal_count_reduction_fixture(self):
        s=self.ns['QFBTCBasisThrottle12']();result=s.populate_entry_trend(self.frame(),{})
        active=result.enter_long.fillna(0).eq(1)|result.enter_short.fillna(0).eq(1)
        self.assertGreater(active.sum(),0)
        self.assertTrue((result.loc[active,'date'].diff().dropna()>=pd.Timedelta(hours=12)).all())

    def test_hold6_normalization_and_boundaries(self):
        s=self.ns['QFBTCBasisThrottle12Hold6']()
        s.dp=types.SimpleNamespace(get_analyzed_dataframe=lambda *a:(pd.DataFrame({'alpha_value':[0.0]}),None))
        opened=datetime(2025,6,1,tzinfo=timezone.utc)
        for side in [False,True]:
            trade=types.SimpleNamespace(open_date_utc=opened,is_short=side)
            self.assertIsNone(s.custom_exit('BTC',trade,opened+timedelta(hours=5,minutes=59),1,0))
            self.assertEqual(s.custom_exit('BTC',trade,opened+timedelta(hours=6),1,0),'basis_normalized_after_6h')

    def test_hold6_does_not_exit_unnormalized(self):
        s=self.ns['QFBTCBasisThrottle12Hold6']()
        s.dp=types.SimpleNamespace(get_analyzed_dataframe=lambda *a:(pd.DataFrame({'alpha_value':[-2.0]}),None))
        opened=datetime(2025,6,1,tzinfo=timezone.utc)
        t=types.SimpleNamespace(open_date_utc=opened,is_short=False)
        self.assertIsNone(s.custom_exit('BTC',t,opened+timedelta(hours=6),1,0))

    def test_hold6_masks_signal_exit_not_risk(self):
        s=self.ns['QFBTCBasisThrottle12Hold6']()
        f=s.populate_exit_trend(self.frame(),{})
        self.assertEqual(int(f.exit_long.sum()+f.exit_short.sum()),0)
        self.assertEqual(s.stoploss,-.045)
        self.assertEqual(s.minimal_roi,{'0':.05,'1440':.02,'4320':0.0})

    def test_trend_gate_causal_and_subset(self):
        base=self.ns['QFBTCBasisThrottle12']();trend=self.ns['QFBTCBasisThrottle12Trend']();f=self.frame()
        a=base.populate_entry_trend(f.copy(),{});b=trend.populate_entry_trend(f.copy(),{})
        self.assertTrue((b.enter_long.fillna(0)<=a.enter_long.fillna(0)).all())
        self.assertEqual(b.enter_short.fillna(0).sum(),0)
        pd.testing.assert_frame_equal(b.iloc[:50],trend.populate_entry_trend(f.iloc[:50].copy(),{}))


if __name__=='__main__':
    import time
    start=time.monotonic();suite=unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    (HERE/'builder-test-results.json').write_text(json.dumps({
        'scope':'BUILDER_FIXTURES_NOT_NATIVE_FREQTRADE_OR_INDEPENDENT_ACCEPTANCE',
        'tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
        'wall_seconds':time.monotonic()-start,'model_api_calls':0,'market_source_requests':0,
        'economic_executions':0,'worker_executions':0,
        'controller_sha256':sha((SNAP/'10_scripts/research_program_controller.py').read_bytes()),
        'native_engine_tested':False,'talib_indicator_tested':False},indent=2)+'\n')
    raise SystemExit(not result.wasSuccessful())
