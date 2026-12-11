"""Actual Pandas/time/ledger contracts; no FreqAI training or venue claim."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import subprocess
import sys
import unittest
from unittest.mock import patch
import sqlite3
import ast
from types import SimpleNamespace
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer import freqai_research as F


def commission_fixture(test, config, now):
    """SYNTHETIC public fixture only; no real account/venue observation."""
    import base64
    temporary = tempfile.TemporaryDirectory(); test.addCleanup(temporary.cleanup)
    root = Path(temporary.name).resolve()
    scope = dict(producer="SYNTHETIC", account_scope=["LIVE", "binance", "SYNTHETIC"], reader_source_commit="a"*40)
    body = json.dumps(dict(symbol="ETHUSDT", makerCommissionRate=".0003", takerCommissionRate=".0008")).encode()
    doc = dict(schema_version=1, producer_id=scope["producer"], account_scope=scope["account_scope"],
        reader_source_commit=scope["reader_source_commit"], valid_until=(now+pd.Timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        original_sources=[dict(endpoint="/fapi/v1/commissionRate", received_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            body_base64=base64.b64encode(body).decode(), bytes=len(body), sha256=F.digest(body))])
    raw = json.dumps(doc).encode(); original = root/"CURRENT.json"
    original.write_bytes(raw)
    state = root/"UNMOUNTED_NATIVE_STATE.json"
    config["timeframe"]="1m"
    config["qf_freqai"]["execution_commission_read"]=dict(root=str(root), **scope)
    return root, doc, raw, original, state


class CommissionReader(unittest.TestCase):
    def setUp(self):
        self.now=pd.Timestamp("2026-11-11T19:00:01Z")
        self.config=dict(dry_run=True, qf_freqai=dict(signal_costs={"ETH/USDT:USDT":{"60":dict(
            complete=True, source_ref="EXPIRED_SYNTHETIC_STATIC", observed_at="2026-11-01T00:00:00Z", valid_until="2026-11-02T00:00:00Z",
            long=dict(entry_fee_rate=.01,exit_fee_rate=.01,funding_cost_rate=None),
            short=dict(entry_fee_rate=.01,exit_fee_rate=.01,funding_cost_rate=None))}}))
        self.root,self.doc,self.raw,self.original,self.state=commission_fixture(self,self.config,self.now)

    def read(self, at=None):
        return F.paper_commission_costs(self.config, at=(at or self.now).isoformat())

    def test_current_original_projects_both_sides_without_writes_or_static_expiry(self):
        before={p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()};config=copy.deepcopy(self.config)
        result=self.read();self.assertEqual(result["state"],"RECEIVED",result)
        row=result["costs"]["ETH/USDT:USDT"]["60"]
        self.assertEqual(row["source_ref"],"CURRENT_ACCOUNT_COMMISSION#"+F.digest(self.raw))
        for side in ("long","short"):
            self.assertEqual((row[side]["entry_fee_rate"],row[side]["exit_fee_rate"]),(.0008,.0008))
            self.assertIsNone(row[side]["funding_cost_rate"])
        self.assertEqual(self.config,config);self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_explicit_missing_bad_scope_body_hash_and_expiry_never_fall_back(self):
        original=copy.deepcopy(self.config)
        for key,value in (("producer","OTHER"),("account_scope",["LIVE","binance","OTHER"]),("reader_source_commit","b"*40)):
            self.config=copy.deepcopy(original);self.config["qf_freqai"]["execution_commission_read"][key]=value
            self.assertEqual(self.read()["state"],"WAIT")
        self.config=copy.deepcopy(original)
        self.assertEqual(self.read(self.now-pd.Timedelta(seconds=1))["state"],"WAIT")
        self.assertEqual(self.read(self.now+pd.Timedelta(minutes=10))["state"],"WAIT")
        changed=copy.deepcopy(self.doc);changed["original_sources"][0]["sha256"]="0"*64
        self.original.write_text(json.dumps(changed));self.assertEqual(self.read()["state"],"WAIT")
        self.original.unlink();self.assertEqual(self.read()["state"],"WAIT")
        self.config["qf_freqai"]["execution_commission_read"]=None;self.assertEqual(self.read()["state"],"WAIT")
        del self.config["qf_freqai"]["execution_commission_read"]
        self.assertEqual(self.read()["state"],"LEGACY_STATIC")

    def test_public_directory_only_CURRENT_and_symlink_or_nonpaper_cannot_be_used(self):
        self.assertEqual([p.name for p in self.root.iterdir()],["CURRENT.json"])
        self.assertEqual(self.read()["state"],"RECEIVED")
        saved=self.original.with_suffix(".saved");self.original.rename(saved);self.original.symlink_to(saved)
        self.assertEqual(self.read()["state"],"WAIT")
        self.original.unlink();saved.rename(self.original)
        self.config["dry_run"]=False;self.assertEqual(self.read()["state"],"WAIT")
        self.config["dry_run"]=True;self.config["timeframe"]="5m";self.assertEqual(self.read()["state"],"WAIT")

    def test_installed_producer_only_projection_has_no_Core_or_flat_dependency(self):
        import shutil
        package=self.root/"portable/producer";package.mkdir(parents=True)
        (package/"__init__.py").write_text("")
        shutil.copyfile(Path(F.__file__),package/"freqai_research.py")
        code="import sys;sys.path.insert(0,sys.argv[1]);from producer import freqai_research as F;import json; c=json.loads(sys.argv[2]);r=F.paper_commission_costs(c,at=sys.argv[3]);assert r['state']=='RECEIVED',r;assert not any(n.startswith('core') or n in ('supply_core','contract_v1','feedback_state') for n in sys.modules)"
        run=subprocess.run([sys.executable,"-I","-B","-c",code,str(package.parent),json.dumps(self.config),self.now.isoformat()],capture_output=True,text=True)
        self.assertEqual(run.returncode,0,run.stderr)


class Forecast(unittest.TestCase):
    def test_each_prediction_uses_loaded_native_pair_model_not_empty_fit_filename(self):
        calls=[]
        drawer=SimpleNamespace(get_pair_dict_info=lambda pair: calls.append(pair) or ("cb_eth_123",123))
        model=SimpleNamespace(dd=drawer)
        dk=SimpleNamespace(pair="ETH/USDT:USDT",model_filename="",data={"extra_returns_per_train":{}})
        F.record_prediction_metadata(model,dk,999.5)
        self.assertEqual(calls,["ETH/USDT:USDT"])
        self.assertEqual(dk.data["extra_returns_per_train"],
            dict(qf_model_version="cb_eth_123",qf_trained_timestamp=123,qf_recorded_at=999.5))
        drawer.get_pair_dict_info=lambda pair: ("",0)
        F.record_prediction_metadata(model,dk,1000.5)
        self.assertEqual(dk.data["extra_returns_per_train"]["qf_model_version"],"UNKNOWN")
        self.assertEqual(dk.data["extra_returns_per_train"]["qf_trained_timestamp"],0)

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
            core=F._core_supply(root)
            with patch.object(core,"journal_rows",wraps=core.journal_rows) as scans:
                changed=F.append_trial(root,"TEST_FREQAI",dict(net=1),correction_of=first["record_id"])
            self.assertEqual(scans.call_count,1)
            self.assertTrue(path.read_bytes().startswith(old))
            self.assertEqual(len(path.read_text().splitlines()),3)
            with patch.object(core,"now",return_value="2026-11-29T00:00:00Z"), \
                    patch.object(core,"journal_rows",wraps=core.journal_rows) as scans:
                decision=F.append_trial(root,"TEST_FREQAI",dict(net=1),
                                        correction_of=changed["record_id"],stamp_decided_at=True)
            self.assertEqual(scans.call_count,2)
            self.assertEqual(decision["result"]["decided_at"],"2026-11-29T00:00:00Z")

    def test_trial_does_not_append_an_identity_already_present_under_another_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            core=F._core_supply(root)
            body=dict(classification="FREQAI_EXPERIMENT",experiment_id="CURRENT",result={"net":"UNKNOWN"})
            record_id=F.digest(body)
            path=root/"records/qfthin_research.jsonl"
            path.parent.mkdir()
            original=core.canonical(dict(experiment_id="OLDER",record_id=record_id))+b"\n"
            path.write_bytes(original)
            self.assertEqual(F.append_trial(root,"CURRENT",body["result"])["record_id"],record_id)
            self.assertEqual(path.read_bytes(),original)
            path.unlink()
            append_once=core.append_once
            def write_before_reusing_scan(*args, **kwargs):
                path.write_bytes(original)
                return append_once(*args, **kwargs)
            with patch.object(core,"append_once",side_effect=write_before_reusing_scan):
                F.append_trial(root,"CURRENT",body["result"])
            self.assertEqual(path.read_bytes(),original)

    def test_trial_append_waits_for_real_backup_snapshot_then_remains_idempotent(self):
        from core.producer import supply_core as S
        from producer import macos_backup_v1 as B
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp).resolve();(root/"state").mkdir()
            with S.snapshot_writes(root):pass
            before={str(p.relative_to(root)):p.read_bytes() for p in root.rglob("*") if p.is_file()}
            started=threading.Event();finished=threading.Event();results=[];errors=[]
            def append():
                started.set()
                try:results.append(F.append_trial(root,"TEST_SNAPSHOT",dict(net="UNKNOWN")))
                except Exception as error:errors.append(error)
                finally:finished.set()
            writer=threading.Thread(target=append,daemon=True)
            try:
                with B.snapshot_boundary(root,timeout=1):
                    writer.start();self.assertTrue(started.wait(1))
                    self.assertFalse(finished.wait(.1))
                    self.assertEqual({str(p.relative_to(root)):p.read_bytes()
                        for p in root.rglob("*") if p.is_file()},before)
                    self.assertFalse((root/"records").exists())
            finally:writer.join(3)
            self.assertFalse(writer.is_alive());self.assertEqual(errors,[])
            self.assertTrue(finished.is_set());self.assertEqual(len(results),1)
            path=root/"records/qfthin_research.jsonl";written=path.read_bytes()
            self.assertEqual(F.append_trial(root,"TEST_SNAPSHOT",dict(net="UNKNOWN")),results[0])
            self.assertEqual(path.read_bytes(),written)
            self.assertEqual(len(written.splitlines()),1)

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

    def test_loaded_native_timestamp_controls_model_eligibility(self):
        pred=self.pred.copy();pred["qf_trained_timestamp"]=int((self.at+pd.Timedelta(minutes=1)).timestamp())
        report=self.evaluate(predictions=pred)
        self.assertEqual(report["targets"]["5"]["unrecorded_or_invalid"],1)
        self.assertEqual(report["targets"]["5"]["model"]["calls"],0)

    def native_history(self, bars=None):
        bars=self.bars if bars is None else bars
        frame=bars[["date","close"]].rename(columns={"date":"date_pred","close":"close_price"}).copy()
        for key in self.pred.columns:
            if key!="date_pred":frame[key]=self.pred.iloc[0][key] if key=="do_predict" else None
        for key,value in self.pred.iloc[0].items():frame.loc[100,key]=value
        return frame

    def test_new_candle_summary_matures_four_targets_without_editing_native_predictions(self):
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp);path=root/"historic_predictions.pkl";pair="ETH/USDT:USDT"
            history=self.native_history();pd.to_pickle({pair:history},path);before=path.read_bytes()
            drawer=SimpleNamespace(historic_predictions={pair:history},historic_predictions_path=path)
            config=dict(dry_run=True,db_url="sqlite:///"+str(root/"missing.sqlite"),freqai=dict(identifier="TEST_RIDGE"))
            def summary(now):
                files=F.write_scorecards(drawer,self.bars.tail(2),pair,config,now)
                return json.loads(next(f for f in files if f.name.endswith(self.at.date().isoformat()+".json")).read_text())
            pending=summary(self.at+pd.Timedelta(minutes=5)-pd.Timedelta(microseconds=1))
            self.assertEqual(pending["forecast"]["targets"]["5"]["pending"],1)
            self.assertEqual(pending["forecast"]["targets"]["5"]["score_status"],"UNKNOWN")
            self.assertIsNone(pending["forecast"]["targets"]["5"]["model"]["hit_rate"])
            mature=summary(self.at+pd.Timedelta(minutes=5))
            self.assertEqual(mature["forecast"]["targets"]["5"]["model"]["hits"],1)
            self.assertEqual(mature["forecast"]["targets"]["15"]["pending"],1)
            final=summary(self.at+pd.Timedelta(minutes=240))
            for h in F.HORIZONS:
                self.assertEqual(final["forecast"]["targets"][str(h)]["model"]["calls"],1)
                self.assertEqual(final["forecast"]["targets"][str(h)]["model"]["actual_round_net_mean"],"UNKNOWN")
            self.assertEqual(final["paper_account"]["status"],"UNKNOWN")
            self.assertFalse((root/"missing.sqlite").exists())
            self.assertEqual(path.read_bytes(),before)
            self.assertEqual(len(list(root.glob("qf_scorecard_*.json"))),2)
            self.assertEqual(list(root.glob("*.tmp")),[])

    def test_previous_day_four_hour_prediction_is_finalized_after_midnight(self):
        shift=pd.Timedelta(hours=22,minutes=16)
        bars=self.bars.copy();bars["date"]+=shift
        history=self.native_history(bars);history.loc[100,"date_pred"]=self.pred.iloc[0]["date_pred"]+shift
        history.loc[100,"qf_recorded_at"]=self.pred.iloc[0]["qf_recorded_at"]+shift.total_seconds()
        with tempfile.TemporaryDirectory()as tmp:
            drawer=SimpleNamespace(historic_predictions={"ETH/USDT:USDT":history},historic_predictions_path=Path(tmp)/"historic_predictions.pkl")
            now=self.at+shift+pd.Timedelta(minutes=240)
            files=F.write_scorecards(drawer,bars.tail(2),"ETH/USDT:USDT",dict(dry_run=True,freqai=dict(identifier="TEST")),now)
            previous=json.loads(next(f for f in files if f.name.endswith("2026-10-01.json")).read_text())
            self.assertEqual(previous["forecast"]["targets"]["240"]["model"]["calls"],1)

    def test_existing_sqlite_paper_net_is_read_only_and_never_called_actual_cost(self):
        with tempfile.TemporaryDirectory()as tmp:
            path=Path(tmp)/"paper.sqlite"
            with sqlite3.connect(path)as db:
                db.execute("CREATE TABLE trades(pair TEXT,is_open INTEGER,close_date TEXT,close_profit_abs REAL,fee_open_cost REAL,fee_close_cost REAL,funding_fees REAL)")
                db.executemany("INSERT INTO trades VALUES(?,?,?,?,?,?,?)",[
                    ("ETH/USDT:USDT",0,"2026-10-01 01:00:00",1.5,.2,.3,-.1),
                    ("ETH/USDT:USDT",1,None,None,None,None,None),
                    ("SOL/USDT:USDT",0,"2026-10-01 01:00:00",99.,0.,0.,0.),
                    ("ETH/USDT:USDT",0,"2026-09-30 01:00:00",99.,0.,0.,0.)])
            before=path.read_bytes()
            result=F.paper_account(dict(dry_run=True,db_url="sqlite:///"+str(path)),"ETH/USDT:USDT",
                self.at.normalize(),self.at.normalize()+pd.Timedelta(days=1),self.at)
            self.assertEqual(result["closed_trades"],1);self.assertEqual(result["open_trades_now"],1)
            self.assertEqual(result["simulated_net_usdt"],1.5)
            self.assertAlmostEqual(result["simulated_funding_cash_usdt"],-.1)
            self.assertEqual(result["actual_cash_net"],"UNKNOWN")
            self.assertEqual(path.read_bytes(),before)
            with sqlite3.connect(path)as db:db.execute("ALTER TABLE trades RENAME TO not_trades")
            broken=F.paper_account(dict(dry_run=True,db_url="sqlite:///"+str(path)),"ETH/USDT:USDT",
                self.at.normalize(),self.at.normalize()+pd.Timedelta(days=1),self.at)
            self.assertEqual(broken["status"],"UNKNOWN");self.assertIn("no such table",broken["error"])


class PaperSignalWiring(unittest.TestCase):
    """Actual strategy methods/Pandas with public-data stubs; no engine startup claim."""
    def setUp(self):
        self.now=pd.Timestamp("2026-11-11T19:00:01Z");self.pair="ETH/USDT:USDT";self.calls=[]
        cost=dict(complete=True,source_ref="TEST_ACCOUNT_COMMISSION_READ_ONLY",
            observed_at=(self.now-pd.Timedelta(minutes=1)).isoformat(),valid_until=(self.now+pd.Timedelta(days=1)).isoformat(),
            long=dict(entry_fee_rate=.0005,exit_fee_rate=.0005),short=dict(entry_fee_rate=.0005,exit_fee_rate=.0005))
        self.config=dict(dry_run=True,fee=.0005,qf_freqai=dict(signal_costs={self.pair:{"60":cost}}))
        tree=ast.parse((Path(__file__).resolve().parents[1]/"producer/freqai_multi_target_strategy.py").read_text())
        tree.body=[n for n in tree.body if not isinstance(n,ast.ImportFrom) or n.module!="freqtrade.strategy"]
        next(n for n in tree.body if isinstance(n,ast.ClassDef)).bases=[]
        self.ns={"__name__":"test_freqai_strategy_methods"}
        exec(compile(tree,"<freqai-strategy-methods-only>","exec"),self.ns)
        self.ns["datetime"]=SimpleNamespace(now=lambda tz:self.now.to_pydatetime())
        self.strategy=self.ns["QFMinuteMultiTarget"]();self.strategy.config=self.config
        self.funding=dict(fundingTimestamp=int((self.now+pd.Timedelta(hours=2)).timestamp()*1000),nextFundingTimestamp=None)
        def funding_rate(pair):self.calls.append(pair);return self.funding
        self.strategy.dp=SimpleNamespace(funding_rate=funding_rate)
        self.frame=pd.DataFrame(dict(date=[self.now.floor("min")-pd.Timedelta(minutes=2),self.now.floor("min")-pd.Timedelta(minutes=1)],
            qf_recorded_at=[self.now.timestamp()-60,self.now.timestamp()],qf_model_version=["cb_eth_1794400000"]*2,
            do_predict=1,**{f"&-return_{h}m":[.1,.002] for h in F.HORIZONS}))

    def enter(self):
        return self.strategy.populate_entry_trend(self.frame.copy(),dict(pair=self.pair))

    def test_partial_current_quote_isolates_missing_pair_without_weakening_full_projection(self):
        root,doc,raw,original,state=commission_fixture(self,self.config,self.now)
        missing="SOL/USDT:USDT"
        self.config["qf_freqai"]["signal_costs"][missing]=copy.deepcopy(self.config["qf_freqai"]["signal_costs"][self.pair])
        before=copy.deepcopy(self.config)
        # Core still requires every requested package pair; only paper scopes a current decision.
        self.assertEqual(F.paper_commission_costs(self.config,at=self.now.isoformat())["state"],"WAIT")
        self.assertEqual(F.paper_commission_costs(self.config,at=self.now.isoformat(),pairs=[self.pair])["state"],"RECEIVED")
        self.assertEqual(F.paper_commission_costs(self.config,at=self.now.isoformat(),pairs=[missing])["state"],"WAIT")
        self.assertEqual(self.enter().enter_long.tolist(),[0,1])
        missing_result=self.strategy.populate_entry_trend(self.frame.copy(),dict(pair=missing))
        self.assertEqual(missing_result.enter_long.tolist(),[0,0])
        from producer.paper_forward_comparison import signal_fee_source
        sources=signal_fee_source(self.config,at=self.now.isoformat(),pairs=[self.pair,missing])
        self.assertEqual(sources[self.pair]["state"],"RECEIVED")
        self.assertEqual(sources[self.pair]["source_ref"],"CURRENT_ACCOUNT_COMMISSION#"+F.digest(raw))
        self.assertEqual(sources[missing]["state"],"WAIT")
        self.assertNotIn("source_ref",sources[missing])
        history=pd.DataFrame(dict(date_pred=[self.now-pd.Timedelta(minutes=1)],close_price=[100.]))
        drawer=SimpleNamespace(historic_predictions={self.pair:history},historic_predictions_path=root/"historic.pkl")
        candles=pd.DataFrame(dict(date=history.date_pred,close=history.close_price))
        config=dict(self.config,freqai=dict(identifier="SYNTHETIC_EXISTING_MODEL"))
        with patch.object(F,"evaluate",return_value=dict(actual_net="UNKNOWN")) as evaluate,patch.object(F,"paper_account",return_value={}):
            paths=F.write_scorecards(drawer,candles,self.pair,config,self.now)
        for path in paths:
            report=json.loads(path.read_bytes())
            self.assertEqual(report["signal_fee_source"]["state"],"RECEIVED")
            self.assertEqual(report["signal_fee_source"]["scope"],"CURRENT_ENTRY_QUOTE_NOT_HISTORICAL_FEE_BASIS")
            self.assertEqual(report["signal_fee_source"]["as_of"],self.now.isoformat())
            self.assertEqual(report["forecast"]["actual_net"],"UNKNOWN")
        self.assertTrue(all(call.kwargs["costs"] is None for call in evaluate.call_args_list))
        self.assertEqual(self.config,before)

    def test_current_quote_after_prediction_uses_decision_time_latest_only_and_WAIT_preserves_exit(self):
        root,doc,raw,original,state=commission_fixture(self,self.config,self.now)
        self.frame["qf_recorded_at"]=self.now.timestamp()-2
        before=self.frame.copy();config=copy.deepcopy(self.config)
        self.assertEqual(self.enter().enter_long.tolist(),[0,1])
        self.frame["&-return_60m"]=-.002;self.assertEqual(self.enter().enter_short.tolist(),[0,1])
        original.unlink()
        with self.assertLogs(self.ns["logger"],level="WARNING") as logs:
            result=self.enter()
        self.assertIn("WAIT",str(logs.output));self.assertEqual(int(result.enter_long.sum()+result.enter_short.sum()),0)
        self.assertEqual(self.config,config)
        self.assertEqual(self.strategy.custom_exit(self.pair,SimpleNamespace(enter_tag="freqai_60m",open_date_utc=self.now-pd.Timedelta(hours=1)),self.now,1,0),"freqai_horizon_due")
        pd.testing.assert_frame_equal(result[before.columns.drop("&-return_60m")],before.drop(columns="&-return_60m"))

    def test_default_60m_latest_only_known_bilateral_fees_and_no_settlement(self):
        before=copy.deepcopy(self.config);original=self.frame.copy()
        result=self.enter()
        self.assertEqual(result.enter_long.tolist(),[0,1]);self.assertEqual(result.enter_short.tolist(),[0,0])
        self.assertEqual(result.iloc[-1].enter_tag,"freqai_60m");self.assertEqual(self.calls,[self.pair])
        pd.testing.assert_frame_equal(result[original.columns],original);self.assertEqual(self.config,before)
        self.frame["&-return_60m"]=-.002
        self.assertEqual(self.enter().enter_short.tolist(),[0,1])
        self.config["fee"]=0.;self.frame["&-return_60m"]=.0009
        self.assertEqual(int(self.enter().enter_long.sum()),0)  # actual frozen commission, not bare simulator fee.

    def test_missing_crossing_or_equal_funding_boundary_never_assumed_zero(self):
        for quote in ({},None,{"nextFundingTimestamp":self.funding["fundingTimestamp"]},
                {"fundingTimestamp":None},
                {"fundingTimestamp":int((self.now+pd.Timedelta(minutes=60)).timestamp()*1000)},
                {"fundingTimestamp":int((self.now+pd.Timedelta(minutes=30)).timestamp()*1000),
                 "nextFundingTimestamp":self.funding["fundingTimestamp"]}):
            with self.subTest(quote=quote):
                self.funding=quote;result=self.enter()
                self.assertEqual(int(result.enter_long.sum()+result.enter_short.sum()),0)

    def test_commission_receipt_missing_incomplete_or_expired_stays_no_signal(self):
        original=copy.deepcopy(self.config)
        for change in (dict(complete=False),dict(source_ref=""),
                dict(valid_until=(self.now-pd.Timedelta(seconds=1)).isoformat()),
                dict(observed_at=(self.now+pd.Timedelta(seconds=1)).isoformat())):
            self.config=copy.deepcopy(original);self.strategy.config=self.config
            self.config["qf_freqai"]["signal_costs"][self.pair]["60"].update(change)
            self.frame.loc[self.frame.index[-1],"qf_recorded_at"]=self.now.timestamp()-2
            self.assertEqual(int(self.enter().enter_long.sum()),0)
        self.config["qf_freqai"].pop("signal_costs")
        self.assertEqual(int(self.enter().enter_long.sum()),0)

    def test_only_paper_and_new_recorded_bound_predictions_can_emit(self):
        self.config["dry_run"]=False;self.assertEqual(int(self.enter().enter_long.sum()),0);self.assertEqual(self.calls,[])
        self.config["dry_run"]=True
        for version,recorded in (("",self.now.timestamp()),(None,self.now.timestamp()),("cb_eth_1794400000",0)):
            self.frame["qf_model_version"]=version;self.frame["qf_recorded_at"]=recorded
            self.assertEqual(int(self.enter().enter_long.sum()),0)
        self.assertEqual(self.calls,[])

    def test_funding_read_failure_keeps_prediction_persistence_and_scoring(self):
        events=[]
        self.strategy.freqai=SimpleNamespace(live=True,start=lambda frame,meta,strategy:frame,
            dd=SimpleNamespace(save_historic_predictions_to_disk=lambda:events.append("native_saved")))
        self.config["freqai"]={};self.ns["write_scorecards"]=lambda *args:events.append("scored")
        def failed(pair):raise RuntimeError("TEST_PUBLIC_FUNDING_UNAVAILABLE")
        self.strategy.dp.funding_rate=failed
        value=self.strategy.populate_indicators(self.frame.copy(),dict(pair=self.pair))
        with self.assertLogs(self.ns["logger"],level="WARNING")as logged:
            value=self.strategy.populate_entry_trend(value,dict(pair=self.pair))
        self.assertEqual(events,["native_saved","scored"]);self.assertIn("TEST_PUBLIC_FUNDING_UNAVAILABLE",logged.output[0])
        pd.testing.assert_frame_equal(value[self.frame.columns],self.frame)
        self.assertEqual(int(value.enter_long.sum()+value.enter_short.sum()),0)

    def test_paper_log_retains_actual_last_row_when_later_analysis_clears_flags(self):
        positive=self.enter()
        with self.assertLogs(self.ns["logger"],level="INFO") as logged:
            result=self.strategy.populate_exit_trend(positive,dict(pair=self.pair))
        self.assertEqual(len(logged.output),1)
        for expected in (f"pair={self.pair}",f"candle={self.frame.date.iloc[-1]}",
                "model=cb_eth_1794400000",f"recorded={self.now.timestamp()}",
                "do_predict=1", "enter_long=1 enter_short=0 exit_long=0 exit_short=0"):
            self.assertIn(expected,logged.output[0])
        pd.testing.assert_frame_equal(result[self.frame.columns],self.frame)
        saved=logged.output[0]
        self.frame["&-return_60m"]=.0001
        with self.assertLogs(self.ns["logger"],level="INFO") as no_signal:
            self.strategy.populate_exit_trend(self.enter(),dict(pair=self.pair))
        self.assertIn("enter_long=0 enter_short=0 exit_long=0 exit_short=0",no_signal.output[0])
        self.assertIn("enter_long=1",saved)

    def test_paper_row_log_does_not_claim_live_or_empty_analysis(self):
        for frame,dry_run in ((self.frame.copy(),False),(self.frame.iloc[:0].copy(),True)):
            self.config["dry_run"]=dry_run
            with self.assertNoLogs(self.ns["logger"],level="INFO"):
                self.strategy.populate_exit_trend(frame,dict(pair=self.pair))

    def test_rule_baseline_same_minute_features_costs_window_and_horizon(self):
        self.config["qf_freqai"].update(rule_baseline=True, trade_horizon=60,
            entry_start=self.now.isoformat(), entry_end=(self.now+pd.Timedelta(days=1)).isoformat())
        self.strategy.freqai=SimpleNamespace(start=lambda *args: self.fail("baseline must not train or infer"))
        bars=pd.DataFrame(dict(date=pd.date_range(end=self.now.floor("min")-pd.Timedelta(minutes=1),
            periods=70,freq="min"),close=[100.+i*.1 for i in range(70)],
            open=100.,high=110.,low=99.,volume=10.))
        before=bars.copy();value=self.strategy.populate_indicators(bars.copy(),dict(pair=self.pair))
        expected=before.close.iloc[-1]/before.close.iloc[-6]-1
        self.assertAlmostEqual(value.iloc[-1]["&-return_60m"],expected)
        pd.testing.assert_frame_equal(value[before.columns],before)
        self.assertNotIn("&-return_240m",value)
        result=self.strategy.populate_entry_trend(value.copy(),dict(pair=self.pair))
        self.assertEqual(result.enter_long.sum(),1)
        self.assertEqual(result.iloc[-1].enter_tag,"baseline_60m")
        trade=SimpleNamespace(enter_tag="baseline_60m",open_date_utc=self.now.to_pydatetime())
        self.assertIsNone(self.strategy.custom_exit(self.pair,trade,self.now.to_pydatetime(),1,0))
        self.assertEqual(self.strategy.custom_exit(self.pair,trade,
            (self.now+pd.Timedelta(minutes=60)).to_pydatetime(),1,0),"freqai_horizon_due")
        self.config["qf_freqai"]["entry_end"]=self.now.isoformat()
        self.assertEqual(self.strategy.populate_entry_trend(value.copy(),dict(pair=self.pair)).enter_long.sum(),0)
        self.config["qf_freqai"]["entry_end"]=(self.now+pd.Timedelta(days=1)).isoformat()
        self.config["qf_freqai"].pop("signal_costs")
        self.assertEqual(self.strategy.populate_entry_trend(value.copy(),dict(pair=self.pair)).enter_long.sum(),0)
        self.config["dry_run"]=False
        with self.assertRaisesRegex(ValueError,"dryrun_required"):
            self.strategy.populate_indicators(bars.copy(),dict(pair=self.pair))


def legacy_offline_ready(root, name, spec):
    """Create a historical READY fixture that predates the shared writer check."""
    path = root / "records/qfthin_research.jsonl"
    path.parent.mkdir(exist_ok=True)
    row = dict(classification="FREQAI_EXPERIMENT", experiment_id=name,
               result=dict(kind=F.OFFLINE_BATCH_KIND, state="READY", spec=spec))
    row["record_id"] = F.digest(row)
    with path.open("ab") as stream:
        stream.write(json.dumps(row, sort_keys=True).encode() + b"\n")
    return row


class OfflineBatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        dates = pd.date_range("2026-10-01", periods=30, freq="min", tz="UTC")
        bars = [[int(d.timestamp()*1000), 100+i, 101+i, 99+i, 100+i, 10] for i,d in enumerate(dates)]
        predictions = [dict(date_pred=dates[10].isoformat(), qf_model_version="original_fold",
            qf_trained_timestamp=int(dates[9].timestamp()), qf_recorded_at=0, do_predict=1,
            **{"&-return_5m": .01})]
        self.inputs = {}
        for name, value in (("predictions", predictions), ("candles", bars)):
            path = self.root / (name + ".json"); path.write_text(json.dumps(value))
            self.inputs[name] = dict(path=str(path), bytes=path.stat().st_size, sha256=F.digest(path.read_bytes()))

    def spec(self, pair="ETH/USDT:USDT"):
        return dict(hypothesis="TEST: same historical opportunity, model direction versus past 5m sign",
            data_use="SEEN_DEVELOPMENT", source_sha256=F.digest(Path(F.__file__).read_bytes()),
            pair=pair, selected=[5], as_of="2026-10-01T01:00:00Z", ready_at="2026-10-01T01:00:00Z",
            inputs=copy.deepcopy(self.inputs))

    def register(self, name, spec=None):
        return F.append_trial(self.root, name, dict(kind=F.OFFLINE_BATCH_KIND, state="READY", spec=spec or self.spec()))

    def rows(self):
        return [json.loads(line) for line in (self.root / "records/qfthin_research.jsonl").read_text().splitlines()]

    def test_real_two_evaluations_decide_durably_before_claiming_next_and_replay_is_idle(self):
        self.register("eth"); self.register("sol", self.spec("SOL/USDT:USDT"))
        real = F.evaluate; calls = []
        def observe(*args, **kwargs):
            calls.append(args[2])
            if len(calls) == 2:
                rows = self.rows(); decided = [r for r in rows if r["result"]["state"] == "DECIDED"]
                self.assertEqual(len(decided), 1)
                self.assertEqual(rows[-1]["result"]["parent_decision_record_id"], decided[0]["record_id"])
            return real(*args, **kwargs)
        with patch.object(F, "evaluate", side_effect=observe):
            report = F.run_registered_batch(self.root, ["eth", "sol"])
        self.assertEqual(calls, ["ETH/USDT:USDT", "SOL/USDT:USDT"])
        self.assertEqual([r["state"] for r in report["experiments"]], ["DECIDED", "DECIDED"])
        rows = self.rows()
        self.assertEqual([r["result"]["state"] for r in rows], ["READY", "READY", "RUNNING", "RESULT", "DECIDED", "RUNNING", "RESULT", "DECIDED"])
        for row in (rows[3], rows[6]):
            score = row["result"]["output"]["targets"]["5"]
            self.assertEqual((score["seen"], score["model"]["hits"], score["baseline"]["hits"]), (1,1,1))
            self.assertEqual(score["paired_net_advantage"], "UNKNOWN")
        self.assertEqual(report["economic_qualification"], "NOT_GRANTED")
        self.assertEqual((report["fits"], report["independent_successes"]), (0,0))
        with patch.object(F, "evaluate", side_effect=AssertionError("terminal must not rerun")):
            F.run_registered_batch(self.root, ["eth", "sol"])
        self.assertEqual(self.rows(), rows)

    def test_interrupted_running_is_unknown_and_never_reexecuted(self):
        self.register("eth")
        with patch.object(F, "evaluate", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            F.run_registered_batch(self.root, ["eth"])
        before = self.rows()
        with patch.object(F, "evaluate", side_effect=AssertionError("unknown cannot retry")):
            result = F.run_registered_batch(self.root, ["eth"])
        self.assertEqual(result["experiments"][0]["state"], "INSPECT_RUNNING_UNKNOWN")
        self.assertEqual(self.rows(), before)

    def test_durable_result_finishes_decision_without_reevaluation(self):
        self.register("eth")
        with patch.object(F, "_offline_decision", side_effect=RuntimeError("decision interrupted")), self.assertRaises(RuntimeError):
            F.run_registered_batch(self.root, ["eth"])
        self.assertEqual(self.rows()[-1]["result"]["state"], "RESULT")
        with patch.object(F, "evaluate", side_effect=AssertionError("result exists")):
            result = F.run_registered_batch(self.root, ["eth"])
        self.assertEqual(result["experiments"][0]["state"], "DECIDED")
        self.assertEqual(len(self.rows()), 4)

    def test_input_changed_fails_only_that_item_and_next_ready_runs(self):
        bad = self.spec(); bad["inputs"]["predictions"]["sha256"] = "0"*64
        self.register("eth", bad); self.register("sol", self.spec("SOL/USDT:USDT"))
        result = F.run_registered_batch(self.root, ["eth", "sol"])
        self.assertEqual([r["state"] for r in result["experiments"]], ["FAILED", "DECIDED"])
        failure = [r for r in self.rows() if r["result"]["state"] == "FAILED"][0]
        self.assertEqual(failure["result"]["error"], "offline_input_changed")

    def test_duplicate_content_cannot_be_renamed_but_source_correction_is_distinct(self):
        first = self.spec(); other = copy.deepcopy(first)
        for role, pin in other["inputs"].items():
            path = self.root / ("copy_" + role + ".json"); path.write_bytes(Path(pin["path"]).read_bytes()); pin["path"] = str(path)
        self.assertEqual(F._offline_spec_key(first), F._offline_spec_key(other))
        self.register("original", first)
        with self.assertRaisesRegex(ValueError, "offline_recipe_already_registered"):
            self.register("renamed", other)
        self.assertEqual([r["result"]["state"] for r in self.rows()], ["READY"])
        other["source_sha256"] = "0"*64
        self.assertNotEqual(F._offline_spec_key(first), F._offline_spec_key(other))
        self.register("source-correction", other)

    def test_legacy_unclaimed_alias_preserves_terminal_original(self):
        self.register("original")
        F.run_registered_batch(self.root, ["original"])
        legacy_offline_ready(self.root, "alias", self.spec())
        before = self.rows()
        records, isolated = F._offline_records(self.root, ["original"])
        self.assertEqual(records["original"]["latest"], before[-2])
        self.assertEqual(records["original"]["latest"]["result"]["state"], "DECIDED")
        self.assertEqual(isolated["examples"], [
            {"experiment_id": "alias", "error": "offline_unclaimed_recipe_alias"}])
        with self.assertRaisesRegex(ValueError, "offline_recipe_already_registered"):
            F.run_registered_batch(self.root, ["alias"])
        with patch.object(F, "evaluate", side_effect=AssertionError("terminal must not rerun")):
            F.run_registered_batch(self.root, ["original"])
        self.assertEqual(self.rows(), before)

    def test_legacy_alias_with_an_attempt_keeps_collision_unresolved(self):
        spec = self.spec()
        self.register("original", spec)
        F.run_registered_batch(self.root, ["original"])
        alias = legacy_offline_ready(self.root, "alias", spec)
        F.append_trial(self.root, "alias", dict(kind=F.OFFLINE_BATCH_KIND, state="RUNNING",
            registration_record_id=alias["record_id"], recipe_key=F._offline_spec_key(spec)),
            correction_of=alias["record_id"])
        before = self.rows()
        for name in ("original", "alias"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "offline_recipe_already_registered"):
                F._offline_records(self.root, [name])
        self.assertEqual(self.rows(), before)

    def test_selector_skips_terminal_page_duplicate_scan_but_still_checks_later_alias(self):
        names = [f"closed-{index}" for index in range(8)]
        for index, name in enumerate(names):
            self.register(name, self.spec(f"COIN{index}/USDT:USDT"))
        F.run_registered_batch(self.root, names)
        with patch.object(F, "_offline_registration_key", wraps=F._offline_registration_key) as verify:
            self.assertIsNone(F.next_registered_evaluation(self.root))
            verify.assert_not_called()

        legacy_offline_ready(self.root, "alias", self.spec("COIN0/USDT:USDT"))
        self.register("independent", self.spec("SOL/USDT:USDT"))
        before = self.rows()
        observations = []
        selected = F.next_registered_evaluation(self.root, observations=observations)
        self.assertEqual((selected["experiment_id"], selected["state"]), ("independent", "READY"))
        self.assertIn(dict(experiment_id="alias", state="INSPECT",
            reason="offline_recipe_already_registered"), observations)
        self.assertEqual(self.rows(), before)

    def test_terminal_chain_verifies_one_recipe_and_rejects_a_different_binding(self):
        self.register("original")
        F.run_registered_batch(self.root, ["original"])
        with patch.object(F, "_offline_spec_key", wraps=F._offline_spec_key) as verify:
            records, _ = F._offline_records(self.root, ["original"], selection_only=True)
        self.assertEqual(records["original"]["latest"]["result"]["state"], "DECIDED")
        verify.assert_called_once()

        rows = self.rows()
        previous = rows[0]["record_id"]
        for row in rows[1:]:
            row["correction_of"] = previous
            row["result"]["recipe_key"] = "0" * 64
            if row["result"]["state"] == "DECIDED":
                row["result"]["result_record_id"] = previous
            row["record_id"] = F.digest({key: value for key, value in row.items() if key != "record_id"})
            previous = row["record_id"]
        journal = self.root / "records/qfthin_research.jsonl"
        journal.write_text("".join(json.dumps(row) + "\n" for row in rows))
        with self.assertRaisesRegex(ValueError, "offline_journal_transition"):
            F._offline_records(self.root, ["original"], selection_only=True)

    def test_selector_retains_named_conflicts_in_large_mixed_journal(self):
        self.register("conflicted")
        blocked_spec = self.spec("BNB/USDT:USDT")
        self.register("blocked_recipe", blocked_spec)
        self.register("independent", self.spec("SOL/USDT:USDT"))
        journal = self.root / "records/qfthin_research.jsonl"
        with journal.open("a") as stream:
            stream.write(json.dumps(dict(classification="UNRELATED", result={})) + "\n")
            foreign = dict(classification="UNRELATED", experiment_id="conflicted", result={})
            stream.write(json.dumps(dict(foreign, record_id=F.digest(foreign))) + "\n")
            nameless = dict(classification="FREQAI_EXPERIMENT_CORRECTION",
                            result=dict(kind=F.OFFLINE_BATCH_KIND, state="RUNNING",
                                        recipe_key=F._offline_spec_key(blocked_spec)))
            stream.write(json.dumps(dict(nameless, record_id=F.digest(nameless))) + "\n")

        # Model a mixed journal whose total length exceeds the snapshot budget
        # without putting tens of MiB of unrelated historical rows in the test.
        real_stat = Path.stat
        def large_mixed_stat(path, *args, **kwargs):
            stat = real_stat(path, *args, **kwargs)
            if path != journal:
                return stat
            fields = ("st_dev", "st_ino", "st_mode", "st_mtime_ns", "st_ctime_ns")
            return SimpleNamespace(st_size=25 * 1024 * 1024, **{k: getattr(stat, k) for k in fields})

        core = F._core_supply(self.root)
        observations = []
        before = journal.read_bytes()
        with patch.object(Path, "stat", large_mixed_stat), patch.object(core, "journal_rows",
                wraps=core.journal_rows) as reader:
            choice = F.next_registered_evaluation(self.root, observations=observations)
        self.assertEqual(choice["experiment_id"], "independent")
        self.assertIn(dict(experiment_id="conflicted", state="INSPECT",
                           reason="offline_journal_chain"), observations)
        self.assertIn(dict(experiment_id="blocked_recipe", state="INSPECT",
                           reason="offline_recipe_already_registered"), observations)
        self.assertEqual(reader.call_count, 2)
        self.assertEqual(journal.read_bytes(), before)

    def test_selector_uses_resident_memory_for_a_large_mixed_snapshot(self):
        self.register("conflicted")
        self.register("independent", self.spec("SOL/USDT:USDT"))
        journal = self.root / "records/qfthin_research.jsonl"
        with journal.open("a") as stream:
            foreign = dict(classification="UNRELATED", experiment_id="conflicted", result={})
            stream.write(json.dumps(dict(foreign, record_id=F.digest(foreign))) + "\n")
            for index in range(65):
                row = dict(classification="UNRELATED", experiment_id=f"archive-{index}",
                           result={"padding": "x" * 400_000})
                stream.write(json.dumps(row) + "\n")

        core = F._core_supply(self.root)
        before = F.digest(journal.read_bytes())
        for resource_config, reuse in (('{"memory_bytes":2684354560}', True),
                                       ('{"memory_bytes":536870912}', False),
                                       ('invalid', False)):
            with self.subTest(resource_config=resource_config):
                notes = []
                with patch.dict("os.environ", {"QF_RESEARCH_RESOURCES": resource_config}), \
                        patch.object(core, "journal_rows", wraps=core.journal_rows) as reader:
                    choice = F.next_registered_evaluation(self.root, observations=notes)
                self.assertEqual(choice["experiment_id"], "independent")
                self.assertIn(dict(experiment_id="conflicted", state="INSPECT",
                                   reason="offline_journal_chain"), notes)
                if reuse:
                    self.assertEqual(reader.call_count, 2)
                else:
                    self.assertGreater(reader.call_count, 2)
        self.assertEqual(F.digest(journal.read_bytes()), before)

    def test_selector_rechecks_chain_after_append_during_snapshot(self):
        self.register("conflicted")
        self.register("independent", self.spec("SOL/USDT:USDT"))
        journal = self.root / "records/qfthin_research.jsonl"
        core = F._core_supply(self.root)
        real_reader = core.journal_rows
        reads = 0

        def append_after_capture(path, **kwargs):
            nonlocal reads
            reads += 1
            capture = reads == 2
            yield from real_reader(path, **kwargs)
            if capture:
                foreign = dict(classification="UNRELATED", experiment_id="conflicted", result={})
                with journal.open("a") as stream:
                    stream.write(json.dumps(dict(foreign, record_id=F.digest(foreign))) + "\n")

        with patch.object(core, "journal_rows", side_effect=append_after_capture):
            choice = F.next_registered_evaluation(self.root)
        self.assertEqual(choice["experiment_id"], "independent")

    def test_unready_or_old_source_does_not_block_independent_ready_work(self):
        for state in ("WAIT_MATURITY", "INSPECT_SOURCE_CHANGED"):
            with self.subTest(state=state):
                spec = self.spec()
                spec["ready_at" if state == "WAIT_MATURITY" else "source_sha256"] = "2099-01-01T00:00:00Z" if state == "WAIT_MATURITY" else "0"*64
                root = self.root / state; root.mkdir()
                for name, value in (("eth", spec), ("sol", self.spec("SOL/USDT:USDT"))):
                    F.append_trial(root, name, dict(kind=F.OFFLINE_BATCH_KIND, state="READY", spec=value))
                result = F.run_registered_batch(root, ["eth", "sol"])
                self.assertEqual([r["state"] for r in result["experiments"]], [state, "DECIDED"])

    def test_unrelated_bad_registration_is_reported_without_global_halt(self):
        with self.assertRaisesRegex(ValueError, "offline_evaluation_spec"):
            F.append_trial(self.root, "other", dict(kind=F.OFFLINE_BATCH_KIND, state="READY", spec={}))
        self.assertFalse((self.root / "records/qfthin_research.jsonl").exists())
        legacy_offline_ready(self.root, "other", {})
        self.register("eth")
        result = F.run_registered_batch(self.root, ["eth"])
        self.assertEqual(result["isolated_registrations"]["count"], 1)
        self.assertEqual(result["isolated_registrations"]["examples"][0]["error"], "offline_evaluation_spec")
        self.assertEqual(result["experiments"][0]["state"], "DECIDED")
        with self.assertRaisesRegex(ValueError, "offline_evaluation_spec"):
            F.run_registered_batch(self.root, ["other"])

    def test_second_caller_cannot_skip_running_parent_and_claim_next(self):
        self.register("eth"); self.register("sol", self.spec("SOL/USDT:USDT"))
        entered = threading.Event(); release = threading.Event(); errors = []
        real = F.evaluate
        def block(*args, **kwargs):
            if args[2] == "ETH/USDT:USDT":
                entered.set()
                if not release.wait(5): raise TimeoutError("test caller never released")
            return real(*args, **kwargs)
        def worker():
            try: F.run_registered_batch(self.root, ["eth", "sol"])
            except BaseException as error: errors.append(error)
        with patch.object(F, "evaluate", side_effect=block) as evaluator:
            thread = threading.Thread(target=worker); thread.start()
            try:
                self.assertTrue(entered.wait(5))
                result = F.run_registered_batch(self.root, ["eth", "sol"])
                self.assertEqual([r["state"] for r in result["experiments"]], ["INSPECT_RUNNING_UNKNOWN"])
                self.assertEqual(evaluator.call_count, 1)
                self.assertEqual([r["result"]["state"] for r in self.rows()], ["READY", "READY", "RUNNING"])
            finally:
                release.set(); thread.join(5)
            self.assertFalse(thread.is_alive()); self.assertEqual(errors, []); self.assertEqual(evaluator.call_count, 2)
        rows = self.rows()
        self.assertEqual(rows[4]["result"]["state"], "DECIDED")
        self.assertEqual(rows[5]["experiment_id"], "sol")
        self.assertEqual(rows[5]["result"]["parent_decision_record_id"], rows[4]["record_id"])

    def test_concurrent_claim_conflict_ends_batch_before_next_evaluation(self):
        self.register("eth"); self.register("sol", self.spec("SOL/USDT:USDT"))
        with patch.object(F, "append_trial", side_effect=ValueError("freqai_correction_parent")), \
                patch.object(F, "evaluate", side_effect=AssertionError("claim lost")):
            result = F.run_registered_batch(self.root, ["eth", "sol"])
        self.assertEqual([r["state"] for r in result["experiments"]], ["INSPECT_CONCURRENT_CLAIM"])
        self.assertEqual([r["result"]["state"] for r in self.rows()], ["READY", "READY"])

    def test_result_write_failure_keeps_unknown_and_does_not_claim_next(self):
        self.register("eth"); self.register("sol", self.spec("SOL/USDT:USDT")); real = F.append_trial
        def fail_result(root, name, value, **kwargs):
            if value["state"] == "RESULT": raise OSError("TEST disk failure")
            return real(root, name, value, **kwargs)
        with patch.object(F, "append_trial", side_effect=fail_result), self.assertRaisesRegex(OSError, "TEST disk failure"):
            F.run_registered_batch(self.root, ["eth", "sol"])
        self.assertEqual([r["result"]["state"] for r in self.rows()], ["READY", "READY", "RUNNING"])


if __name__ == "__main__":
    unittest.main()
