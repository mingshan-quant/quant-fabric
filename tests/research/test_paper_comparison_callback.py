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
from qf.research import paper_forward_comparison as C, freqai_research as F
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
            with patch('urllib.request.urlopen',side_effect=AssertionError('no HTTP before sufficient sample'))as http:
                C._observe_qualification(profile,fixture.registration,fixture.start,fixture.end,target,current['as_of'],drawer=SimpleNamespace()if count==9 else None,config={})
                http.assert_not_called()
            report=json.loads(target.read_bytes())
            self.assertEqual(report['metrics']['completed_paper_rounds'],count)
            self.assertEqual(report['state'],'WAIT_SAMPLE'if count==9 else'WAIT',report)
            self.assertIn('original_drawdown_policy_and_full_equity_observations',report['missing'])
            self.assertIsNone(report['validation']);self.assertTrue(report['not_frozen'])

    def test_dd_source_cache_native_tail_and_direct_eligibility_connection(self):
        import threading,urllib.parse,importlib.util
        from contextlib import nullcontext
        from tests.test_forward_paper_eligibility import ForwardEligibility,stamp
        from producer import paper_account_snapshot as S
        f=ForwardEligibility('runTest');f.setUp();self.addCleanup(f.doCleanups)
        native=f.bound_inputs()['profit_for'];f.active()
        current=json.loads(f.end.read_bytes());current.update(json.loads(f.public.read_bytes()));f.end.write_text(json.dumps(current))
        canonical=pd.DataFrame(dict(date=pd.date_range(stamp(0),periods=11,freq='min'),open=100.,close=100.,volume=1.,high=100.2,low=99.9))
        tail=pd.DataFrame(dict(date=pd.date_range(stamp(10),periods=3,freq='min'),open=100.,close=100.,volume=1.,high=100.2,low=99.9))
        data=f.root/'data/futures';data.mkdir(parents=True)
        arrow=importlib.util.find_spec('pyarrow')is not None
        for pair in f.pairs:
            path=data/(pair.replace('/','_').replace(':','_')+'-1m-futures.feather')
            if arrow:canonical.to_feather(path)
            else:path.write_bytes(b'TEST_PARSER_BOUNDARY_NO_LOCAL_PYARROW')
        drawer=SimpleNamespace(history_lock=threading.Lock(),historic_data={p:{'1m':tail.copy()}for p in f.pairs},
            historic_predictions={p:pd.DataFrame(dict(high=[0.],low=[0.]))for p in f.pairs})
        original={p:v.copy(deep=True)for p,v in drawer.historic_predictions.items()}
        settings=dict(ledger_path=str(f.ledger),record_digest_algorithms=f.algorithms,commission_path=str(f.commission),risk_path=str(f.risk))
        profile=f.write('QUALIFICATION_INPUTS.json',settings);target=f.root/'qf_forward_qualification_test.json'
        class Response:
            status=200
            body=b'[]'
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,size):return self.body
        parser=nullcontext()if arrow else patch.object(pd,'read_feather',side_effect=lambda *a,**k:canonical.copy())
        with parser,patch('urllib.request.urlopen',side_effect=lambda *a,**k:Response())as http,patch.object(S,'native_profit',side_effect=native):
            C._observe_qualification(profile,f.registration,f.start,f.end,target,current['as_of'],drawer=drawer,config=dict(datadir=f.root/'data'))
            report=json.loads(target.read_bytes());self.assertEqual(report['state'],'READONLY_ANALYSIS_READY',report)
            self.assertEqual(http.call_count,2);self.assertTrue(all(c.kwargs['timeout']==3 for c in http.call_args_list))
            source=Path(report['dd_source_path']);doc=json.loads(source.read_bytes());self.assertEqual(doc['status'],'COMPLETE')
            self.assertEqual(len(doc['pairs'][f.pairs[0]]),12);self.assertEqual(len(doc[f.pairs[0]]['pages']),1)
            self.assertIn('NOT_SINGLE_RESPONSE',doc[f.pairs[0]]['projection'])
            C._dd_analysis_sources(drawer,dict(datadir=f.root/'data'),settings,report,f.end,source);self.assertEqual(http.call_count,2)
            current['price_at']=stamp(13);f.end.write_text(json.dumps(current))
            C._dd_analysis_sources(drawer,dict(datadir=f.root/'data'),settings,report,f.end,source);self.assertEqual(http.call_count,4)
            query=urllib.parse.parse_qs(urllib.parse.urlsplit(http.call_args_list[-1].args[0]).query)
            self.assertEqual(int(query['startTime'][0]),int(pd.Timestamp(stamp(12)).timestamp()*1000)+1)
            good=source.read_bytes()
            current['price_at']=stamp(14);f.end.write_text(json.dumps(current))
            for pair in f.pairs:
                drawer.historic_data[pair]['1m']=pd.concat([tail,tail.tail(1).assign(date=pd.Timestamp(stamp(13)))])
            Response.status=403;Response.body=b'{"code":403}'
            with self.assertRaisesRegex(ValueError,'http_or_body'):C._dd_analysis_sources(drawer,dict(datadir=f.root/'data'),settings,report,f.end,source)
            failed=json.loads(source.read_bytes());self.assertEqual(failed[f.pairs[0]]['query']['endTime'],int(pd.Timestamp(stamp(13)).timestamp()*1000))
            self.assertEqual(failed['attempts'][f.pairs[0]]['status'],403)
            with self.assertRaisesRegex(ValueError,'same_failed_query'):C._dd_analysis_sources(drawer,dict(datadir=f.root/'data'),settings,report,f.end,source)
            self.assertEqual(http.call_count,5)
            source.write_bytes(good);Response.status=200
            import base64
            begin=int(pd.Timestamp(stamp(13)).timestamp()*1000)+1
            Response.body=json.dumps([dict(symbol='ETHUSDT',fundingTime=begin+i,fundingRate='0')for i in range(1000)]).encode()
            with self.assertRaisesRegex(ValueError,'full_or_invalid'):C._dd_analysis_sources(drawer,dict(datadir=f.root/'data'),settings,report,f.end,source)
            full=json.loads(source.read_bytes());self.assertEqual(base64.b64decode(full['attempts'][f.pairs[0]]['body_base64']),Response.body)
            self.assertEqual(full[f.pairs[0]]['query']['endTime'],begin-1)
            with self.assertRaisesRegex(ValueError,'requires_external_coverage'):C._dd_analysis_sources(drawer,dict(datadir=f.root/'data'),settings,report,f.end,source)
            self.assertEqual(http.call_count,6)
            source.write_bytes(good);current['price_at']=stamp(13);f.end.write_text(json.dumps(current));Response.status=200;Response.body=b'[]'
            cached=json.loads(source.read_bytes());cached[f.pairs[0]]['result']=[dict(symbol='ETHUSDT',fundingTime=1,fundingRate='0')];source.write_text(json.dumps(cached))
            with self.assertRaisesRegex(ValueError,'cached_projection_changed'):C._dd_analysis_sources(drawer,dict(datadir=f.root/'data'),settings,report,f.end,source)
            self.assertEqual(http.call_count,6)
        for pair in f.pairs:pd.testing.assert_frame_equal(drawer.historic_predictions[pair],original[pair])

    def test_keyless_paper_missing_feather_uses_only_complete_native_candles(self):
        from threading import Lock
        from tests.test_forward_paper_eligibility import ForwardEligibility, stamp
        from producer import paper_account_snapshot as S

        fixture = ForwardEligibility("runTest")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        native_profit = fixture.bound_inputs()["profit_for"]
        fixture.active()
        capture = json.loads(fixture.end.read_bytes())
        capture.update(json.loads(fixture.public.read_bytes()))
        fixture.end.write_text(json.dumps(capture))
        bars = pd.DataFrame({"date": pd.date_range(stamp(0), periods=13, freq="min"),
                             "low": 99.9, "high": 100.2, "volume": 1.})
        bars.loc[bars.index[-1], "high"] = 0.  # The incomplete current candle is outside the bound.
        drawer = SimpleNamespace(history_lock=Lock(),
            historic_data={pair: {"1m": bars.copy()} for pair in fixture.pairs})
        settings = dict(ledger_path=str(fixture.ledger), record_digest_algorithms=fixture.algorithms,
                        commission_path=str(fixture.commission), risk_path=str(fixture.risk))
        profile = fixture.write("QUALIFICATION_INPUTS.json", settings)
        target = fixture.root / "qf_forward_qualification_missing_feather.json"
        config = {"datadir": fixture.root / "currently_empty_paper_market"}
        with patch("urllib.request.urlopen") as public, patch.object(S, "native_profit", side_effect=native_profit):
            reply = public.return_value
            reply.status = 200
            reply.read.return_value = b"[]"
            C._observe_qualification(profile, fixture.registration, fixture.start, fixture.end, target,
                                     capture["as_of"], drawer=drawer, config=config)
            report = json.loads(target.read_bytes())
            self.assertEqual(report["state"], "READONLY_ANALYSIS_READY", report)
            self.assertIsNone(report["validation"])
            self.assertEqual(report["signing_authorization"], "NOT_GRANTED")
            self.assertEqual(public.call_count, 2)
            source = Path(report["dd_source_path"])
            observed = json.loads(source.read_bytes())
            for pair in fixture.pairs:
                self.assertEqual(len(observed["pairs"][pair]), 12)
                self.assertIsNone(observed["price_sources"][pair]["sha256"])
                self.assertEqual(observed["price_sources"][pair]["native_tail"], "drawer.historic_data[PAIR][1m]")
            drawer.historic_data[fixture.pairs[0]]["1m"] = bars.iloc[1:].copy()
            with self.assertRaisesRegex(ValueError, "dd_price_gap_duplicate_or_unclosed"):
                C._dd_analysis_sources(drawer, config, settings, report, fixture.end, source)
            self.assertEqual(public.call_count, 2)
            self.assertEqual(json.loads(source.read_bytes())["status"], "WAIT")
            filled = bars.copy()
            filled.loc[5, ["low", "high", "volume"]] = [100., 100., 0.]
            drawer.historic_data[fixture.pairs[0]]["1m"] = filled
            C._observe_qualification(profile, fixture.registration, fixture.start, fixture.end, target,
                                     capture["as_of"], drawer=drawer, config=config)
            report = json.loads(target.read_bytes())
            self.assertEqual(report["state"], "WAIT")
            self.assertIn("dd_sources:dd_price_unverified_zero_or_missing_volume", report["missing"])
            self.assertIsNone(report["validation"])
            self.assertEqual(public.call_count, 2)
            refused = json.loads(source.read_bytes())
            self.assertEqual(refused["status"], "WAIT")
            self.assertNotIn(fixture.pairs[0], refused["pairs"])

    def test_funding_full_or_denied_response_keeps_raw_without_advancing_coverage(self):
        import base64,hashlib
        query=dict(symbol='ETHUSDT',startTime=0,endTime=2000,limit=1000)
        from urllib.parse import urlencode
        def page(body,status=200):return dict(query=query,url='https://fapi.binance.com/fapi/v1/fundingRate?'+urlencode(sorted(query.items())),
            status=status,bytes=len(body),sha256=hashlib.sha256(body).hexdigest(),body_base64=base64.b64encode(body).decode())
        full=json.dumps([dict(symbol='ETHUSDT',fundingTime=i,fundingRate='0')for i in range(1000)]).encode()
        for response in (page(full),page(b'{"code":403}',403)):
            with self.assertRaises(ValueError):C._funding_projection([response],'ETHUSDT',0)
        malformed=page(b'[]');malformed['sha256']='0'*64
        with self.assertRaises(ValueError):C._funding_projection([malformed],'ETHUSDT',0)

    def test_atomic_failure_preserves_original_and_cleans_temporary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"original.json";raw=b'{"original":true}\n';path.write_bytes(raw)
            with patch("os.replace",side_effect=OSError("controlled_publish_failure")):
                with self.assertRaisesRegex(OSError,"controlled_publish_failure"):C._write_analysis_json(path,{"new":True})
            self.assertEqual(path.read_bytes(),raw);self.assertEqual(list(path.parent.glob("*.tmp")),[])
            with self.assertRaises(ValueError):C._write_analysis_json(path,{"invalid":float("nan")})
            self.assertEqual(path.read_bytes(),raw);self.assertEqual(list(path.parent.glob("*.tmp")),[])


if __name__=="__main__":unittest.main()
