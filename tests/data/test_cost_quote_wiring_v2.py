"""All sources synthetic temp files/fake HTTP; never reaches a real bot/host."""
from pathlib import Path
from datetime import datetime,timezone
import copy,hashlib,importlib,importlib.util,json,os,sqlite3,sys,tempfile,types,unittest
from unittest.mock import ANY, patch
HERE=Path(__file__).resolve().parent
C=M=HERE.parent
if __name__ == "__main__":
    sys.path.insert(0, str(M))
sys.path.insert(0,str((M / ("core" if (M / "core").is_dir() else "producer/windows_runtime")) / 'producer'))
Q=importlib.import_module("producer.cost_quote_window_v2")
sys.modules["cost_quote_window_v2"]=Q
R=importlib.import_module("executor.cost_quote_runtime_v2")
P=importlib.import_module("executor.cost_quote_status_v2")
V1=importlib.import_module("executor.cost_status_v1")
O=importlib.import_module("executor.freqtrade_supervisor")
N=importlib.import_module("executor.freqtrade_native_supervisor")
s=importlib.util.spec_from_file_location("consume_cost_quote_v2",(C / ("core" if (C / "core").is_dir() else "producer/windows_runtime")) / 'producer/consume_cost_quote_v2.py')
D=importlib.util.module_from_spec(s);s.loader.exec_module(D)

def utc(v):return datetime.fromisoformat(v.replace("Z","+00:00"))
def js(v):return Q.canonical(v)+b"\n"

class LiveMarketBatch(unittest.TestCase):
    now = utc("2026-12-02T15:00:10Z")
    pairs = ["ETH/USDT:USDT", "BTC/USDT:USDT", "SOL/USDT:USDT", "BNB/USDT:USDT"]

    def row(self, symbol, age=1):
        return {"symbol": symbol, "bidPrice": "10", "askPrice": "12",
                "time": int((self.now.timestamp() - age) * 1000)}

    def sample(self, payload, *, observation_sink=None, redirected=False):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        with patch.object(N.urllib.request, "build_opener") as build, patch.object(N, "datetime", wraps=datetime) as clock:
            clock.now.return_value = self.now
            body = build.return_value.open.return_value.__enter__.return_value
            body.read.return_value = raw
            body.status = 200
            body.geturl.return_value = ('https://invalid.example' if redirected else
                                        'https://fapi.binance.com/fapi/v1/ticker/bookTicker')
            result = N._live_market_batch(self.pairs, observation_sink=observation_sink)
            build.return_value.open.assert_called_once_with(
                "https://fapi.binance.com/fapi/v1/ticker/bookTicker", timeout=10)
            body.read.assert_called_once_with(512001)
        return result, raw

    def test_one_call_keeps_selected_timestamp_and_exact_body_identity(self):
        rows = [self.row("OTHERUSDT", age=60)] + [
            self.row(pair.split("/")[0] + "USDT", age=i) for i, pair in enumerate(self.pairs)]
        originals = []
        quotes, raw = self.sample(rows, observation_sink=originals.append)
        self.assertEqual(set(quotes), set(self.pairs))
        self.assertEqual({q["raw_sha256"] for q in quotes.values()}, {hashlib.sha256(raw).hexdigest()})
        self.assertEqual(quotes[self.pairs[-1]]["observed_at"], "2026-12-02T15:00:07Z")
        self.assertEqual(quotes[self.pairs[-1]]["mark"], 11)
        self.assertEqual(originals, [dict(source='https://fapi.binance.com/fapi/v1/ticker/bookTicker',
            raw=raw, raw_sha256=hashlib.sha256(raw).hexdigest(),
            requested_at='2026-12-02T15:00:10Z', received_at='2026-12-02T15:00:10Z')])
        redirected = []
        self.sample(rows, observation_sink=redirected.append, redirected=True)
        self.assertEqual(redirected, [])

    def test_bad_selected_rows_do_not_return_partial_snapshot(self):
        btc, eth, sol, bnb = (self.row(symbol) for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"))
        cases = (
            ([btc, eth, sol], "quote_market"),
            ([btc, eth, sol, bnb, btc], "quote_market"),
            ([btc, eth, sol, dict(bnb, askPrice="9")], "quote_market"),
            ([btc, eth, sol, dict(bnb, time=None)], "quote_exchange_time_required"),
            ([btc, eth, sol, self.row("BNBUSDT", age=21)], "quote_exchange_stale_or_future"),
            ([btc, eth, sol, self.row("BNBUSDT", age=-1)], "quote_exchange_stale_or_future"),
            (b"x" * 512001, "quote_size"),
        )
        for rows, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(N.ContractError, reason):
                self.sample(rows)

    def test_observer_routes_only_wide_live_away_from_individual_cost_capture(self):
        cases = (("LIVE", self.pairs, True), ("LIVE", self.pairs[:3], False), ("DRYRUN", self.pairs, False))
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder).resolve()
            digest = "a" * 64
            (directory / digest / "state").mkdir(parents=True)
            (directory / digest / "control").mkdir()
            consumer = types.SimpleNamespace(directory=directory, _authoritative=lambda record: record)
            supervisor = N.NativeSupervisor(consumer, types.SimpleNamespace(uid=os.getuid(), state_bytes=1))
            for mode, pairs, use_batch in cases:
                record = {"run_id": "synthetic", "package_sha256": digest, "pairs": pairs, "mode": mode}
                with self.subTest(mode=mode, pairs=len(pairs)), \
                     patch.object(supervisor, "_inspect"), patch.object(supervisor, "plan"), \
                     patch.object(supervisor, "_verify_unit"), patch.object(supervisor, "check_loaded_process"), \
                     patch.object(N, "_read", return_value=b"{}"), patch.object(N, "_atomic"), \
                     patch.object(N, "_host_memory", return_value=(8, 8)), \
                     patch.object(N, "_live_market_batch", return_value={}) as batch, \
                     patch.object(N, "public_quotes", return_value={}) as single, \
                     patch('executor.live_retirement_v1.retirement_control', side_effect=lambda _, __, control, **kwargs: control), \
                     patch.object(R, "open_observer", return_value=None) as cost:
                    observed = supervisor.observe_once(
                        record, quote_source=single, collector=lambda *_: {"events": []},
                        controller=lambda *_: {"reconciliation": "PASS", "new_entries_allowed": False})
                    self.assertEqual(observed["control"]["reconciliation"], "PASS")
                    if use_batch:
                        batch.assert_called_once_with(pairs, observation_sink=ANY)
                        single.assert_not_called()
                        cost.assert_not_called()
                    else:
                        batch.assert_not_called()
                        self.assertEqual(single.call_args.args, (pairs,))
                        self.assertTrue(callable(single.call_args.kwargs["observation_sink"]))
                        cost.assert_called_once()

class Wiring(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.base=Path(self.tmp.name).resolve()/("a"*64)
        (self.base/"control").mkdir(parents=True,mode=0o700)
        self.run={"mode":"DRYRUN","run_id":"dry-synthetic","package_sha256":"a"*64,
            "strategy_class":"SyntheticStrategy","pairs":["ETH/USDT:USDT"],
            "strategy_sha256":"b"*64,"params_sha256":"c"*64,"leverage_max":"1"}
        self.window=Q.freeze_window(window_id="SYNTHETIC",run_id=self.run["run_id"],
            package_sha256=self.run["package_sha256"],strategy_class=self.run["strategy_class"],
            pair="ETH/USDT:USDT",frozen_at="2026-10-25T11:59:59Z",
            starts_at="2026-10-25T12:00:00Z",ends_at="2026-10-25T12:10:00Z")
        self.config={"schema_version":2,"enabled":True,"window":self.window,"units":None}
        self.raw=js({"symbol":"ETHUSDT","time":int(utc("2026-10-25T12:00:01Z").timestamp())*1000,
            "bidPrice":"100","askPrice":"101","bidQty":"2","askQty":"3"})
        self.trade={"id":1,"pair":"ETH/USDT:USDT","strategy":"SyntheticStrategy","is_open":True}
        self.order={"order_id":"dry_run_synthetic","ft_trade_id":1,"ft_pair":"ETH/USDT:USDT",
            "ft_order_side":"buy","order_type":"limit","filled":.1,"average":101.1,
            "order_filled_date":"2026-10-25 12:00:02","order_date":"2026-10-25 12:00:00.5",
            "status":"closed","ft_is_open":False,"amount":.1,"remaining":0}
    def tearDown(self):self.tmp.cleanup()
    def enable(self):
        (self.base/"control"/R.CONFIG).write_bytes(js(self.config))
        os.chmod(self.base/"control"/R.CONFIG,0o600)
        frozen=utc("2026-10-25T11:59:59.5Z").timestamp()
        os.utime(self.base/"control"/R.CONFIG,(frozen,frozen))
        return R.open_observer(self.base,self.run)
    def sample(self,o,**kw):
        args=dict(pair="ETH/USDT:USDT",raw=self.raw,request_started_at="2026-10-25T12:00:01Z",
            received_at="2026-10-25T12:00:01.1Z");args.update(kw);o.capture(**args)
    def snapshot(self,orders=None):
        t={"trades":[self.trade],"orders":orders if orders is not None else [self.order]}
        return {**t,"snapshot_sha256":Q.raw_hash(Q.canonical(t))}
    def project(self,o):
        bucket={}
        reader=types.SimpleNamespace(consumer_db=self.base.parent/"consumer.sqlite")
        reader.consumer_db.touch()
        # reader requires its original <consumer-parent>/<package>/ layout.
        projected={k:self.run[k] for k in ("mode","run_id","package_sha256","strategy_class")}
        P.collect(bucket,reader,projected,{"reconciliation":"PASS"},self.snapshot())
        doc={"schema_version":1,"projection_kind":"hub_receipts_v1","producer_id":"local-01-qfthin",
            "generated_at":"2026-10-25T12:00:04Z","simulation":{"result_events":[]}}
        P.attach(doc,bucket,True,V1._fits)
        return doc
    def new_event(self):
        o=self.enable();self.sample(o);o.observe(self.snapshot(),"2026-10-25T12:00:03Z")
        return o,self.project(o)
    def worker(self,doc):
        p=self.base/"worker";(p/"inbox").mkdir(parents=True,exist_ok=True);(p/"state").mkdir(exist_ok=True)
        (p/"inbox/hub_status.json").write_bytes(js(doc));return p
    def test_01_default_absent_no_store_or_file(self):
        self.assertIsNone(R.open_observer(self.base,self.run))
        self.assertEqual(sorted(x.name for x in (self.base/"control").iterdir()),[])
        bucket={};reader=types.SimpleNamespace(consumer_db=self.base.parent/"consumer.sqlite")
        with patch.object(R,"configuration",return_value=None):
            P.collect(bucket,reader,self.run,{},self.snapshot())
        self.assertEqual(bucket,{})
    def test_02_enabled_config_cannot_assert_unknown_native_units(self):
        self.config["units"]={"price_unit":"QUOTE_PER_BASE"}
        with self.assertRaises(R.CostError):self.enable()
    def test_03_same_raw_HTTP_and_three_times_exact(self):
        got=[]
        class Response:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(inner,n):self.assertEqual(n,50001);return self.raw
        opener=types.SimpleNamespace(open=lambda url,timeout:Response())
        times=[utc("2026-10-25T12:00:01Z"),utc("2026-10-25T12:00:01.1Z"),utc("2026-10-25T12:00:01.2Z")]
        with patch.object(O.urllib.request,"build_opener",return_value=opener) as make,\
             patch.object(O,"datetime",wraps=datetime) as dt:
            dt.now.side_effect=times
            value=O.public_quotes(["ETH/USDT:USDT"],observation_sink=lambda *a:got.append(a))
        self.assertEqual(make.call_count,1);self.assertEqual(len(got),1)
        self.assertIs(got[0][1],self.raw)
        self.assertEqual(got[0][2:],(times[0].isoformat().replace("+00:00","Z"),times[1].isoformat().replace("+00:00","Z")))
        self.assertEqual(value["ETH/USDT:USDT"]["raw_sha256"],Q.raw_hash(self.raw))
    def test_04_optional_sink_fault_does_not_break_old_market(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(inner,n):return self.raw
        opener=types.SimpleNamespace(open=lambda url,timeout:Response())
        with patch.object(O.urllib.request,"build_opener",return_value=opener),patch.object(O,"datetime",wraps=datetime) as dt:
            dt.now.return_value=utc("2026-10-25T12:00:01.2Z")
            a=O.public_quotes(["ETH/USDT:USDT"])
            b=O.public_quotes(["ETH/USDT:USDT"],observation_sink=lambda *a:(_ for _ in ()).throw(ValueError("private")))
        self.assertEqual(a,b)
    def test_05_raw_first_source_and_first_selection_immutable(self):
        o,doc=self.new_event()
        p=next((o.window_dir/"events").iterdir());first=p.read_bytes()
        self.sample(o,request_started_at="2026-10-25T12:00:01.3Z",received_at="2026-10-25T12:00:01.4Z")
        o.observe(self.snapshot(),"2026-10-25T12:00:04Z")
        self.assertEqual(p.read_bytes(),first)
        self.assertEqual(len(list((o.window_dir/"events").iterdir())),1)
        self.assertEqual(len(list((o.window_dir/"latest").iterdir())),1)
        self.assertEqual((o.window_dir/"raw"/(Q.raw_hash(self.raw)+".bin")).read_bytes(),self.raw)
    def test_06_postfill_received_sample_cannot_backfill(self):
        o=self.enable();self.sample(o,received_at="2026-10-25T12:00:02.1Z")
        r=o.observe(self.snapshot(),"2026-10-25T12:00:03Z")
        self.assertEqual(r["received"],0);self.assertEqual(len(list((o.window_dir/"events").iterdir())),0)
    def test_07_http_two_seconds_and_five_second_age_unchanged(self):
        o=self.enable()
        with self.assertRaises(Q.QuoteError):self.sample(o,received_at="2026-10-25T12:00:03.000001Z")
        self.sample(o)
        old={**self.order,"order_filled_date":"2026-10-25T12:00:06.000001Z"}
        self.assertEqual(o.observe(self.snapshot([old]),"2026-10-25T12:00:07Z")["received"],0)
    def test_08_restart_after_raw_before_metadata_no_loss(self):
        o=self.enable();original=o.write
        def fail(path,raw,limit,*,immutable):
            if path.parent.name=="samples":raise OSError("synthetic")
            return original(path,raw,limit,immutable=immutable)
        with patch.object(o,"write",side_effect=fail):
            with self.assertRaises(OSError):self.sample(o)
        resumed=R.open_observer(self.base,self.run);self.sample(resumed)
        self.assertEqual(len(list((o.window_dir/"raw").iterdir())),1)
        self.assertEqual(resumed.observe(self.snapshot(),"2026-10-25T12:00:03Z")["received"],1)
    def test_09_partial_then_complete_conflict_preserves_first(self):
        o=self.enable();self.sample(o)
        partial={**self.order,"status":"open","ft_is_open":True,"amount":1,"remaining":.9}
        o.observe(self.snapshot([partial]),"2026-10-25T12:00:03Z")
        p=next((o.window_dir/"events").iterdir());first=p.read_bytes()
        r=o.observe(self.snapshot(),"2026-10-25T12:00:04Z")
        self.assertEqual(r["conflicts"],1);self.assertEqual(p.read_bytes(),first)
        self.assertEqual(len(list((o.window_dir/"conflicts").iterdir())),1)
    def test_10_owner_symlink_or_writable_config_rejects(self):
        self.enable();cfg=self.base/"control"/R.CONFIG
        os.chmod(cfg,0o666)
        with self.assertRaises(R.CostError):R.open_observer(self.base,self.run)
    def test_11_root_total_cap_only_cost_branch(self):
        o=self.enable();self.sample(o)
        with patch.object(R,"MAX_TOTAL",64):
            with self.assertRaises(R.CostError):self.sample(o)
        self.assertTrue((self.base/"control").exists())
    def test_12_one_bad_order_does_not_starve_later_valid(self):
        o=self.enable();self.sample(o)
        bad={**self.order,"order_id":"not_native"}
        r=o.observe(self.snapshot([bad,self.order]),"2026-10-25T12:00:03Z")
        self.assertEqual(r["received"],1);self.assertEqual(r["failed"],1)
    def test_13_compact_is_not_raw_unknown_units(self):
        o,doc=self.new_event();rows=doc["cost_quote_observations_v2"];self.assertEqual(len(rows),1)
        event=rows[0];self.assertEqual(event["representation"],"TYPED_COMPACT_NOT_ROOT_RAW_OR_HTTP_BODY")
        self.assertEqual(D.validate(event),event["reference"]["cost_sample_key"].removeprefix("cost-order-"))
        self.assertEqual(event["reference"]["signed_adverse_deviation_bps"],"UNKNOWN")
        self.assertFalse(event["reference"]["readiness"]["closed_sample"])
    def test_14_projection_capacity_wait_preserves_old_round_and_v1(self):
        old={"simulation":{"result_events":[{"event_id":"old"}]},"cost_observations":[{"event_id":"oldcost"}]}
        original=copy.deepcopy(old)
        bucket={"quote_v2_state":"SOURCE_ONLY","quote_v2_items":{"x":{"x":"a"*10000}}}
        P.attach(old,bucket,False,lambda doc,compressed:len(js(doc))<300)
        self.assertEqual(old["simulation"],original["simulation"])
        self.assertEqual(old["cost_observations"],original["cost_observations"])
        self.assertEqual(old["cost_quote_observations_v2"],[])
    def test_15_worker_first_source_duplicate_get_does_not_copy(self):
        o,doc=self.new_event();p=self.worker(doc)
        a=D.consume(p);self.assertEqual(a["received"],1)
        source=next((p/D.SOURCES).iterdir());first=source.read_bytes()
        doc["generated_at"]="2026-10-25T12:00:05Z";self.worker(doc)
        b=D.consume(p);self.assertEqual(b["duplicates"],1);self.assertEqual(b["received"],0)
        self.assertEqual(source.read_bytes(),first)
        self.assertEqual(len(list((p/D.SOURCES).iterdir())),1)
    def test_16_worker_source_first_crash_recovery(self):
        o,doc=self.new_event();p=self.worker(doc)
        original=D.S.atomic_bytes
        def fail(path,raw,maximum=524288):
            if str(path).find(D.RECORDS)>=0:raise OSError("synthetic")
            return original(path,raw,maximum=maximum)
        with patch.object(D.S,"atomic_bytes",side_effect=fail):a=D.consume(p)
        self.assertEqual(a["applied"],0);self.assertEqual(len(list((p/D.SOURCES).iterdir())),1)
        b=D.consume(p);self.assertEqual(b["recovered"],1);self.assertEqual(b["received"],0)
        self.assertEqual(len(list((p/D.RECORDS).iterdir())),1)
    def test_17_worker_bad_event_does_not_starve_good_event(self):
        o,doc=self.new_event();bad=copy.deepcopy(doc["cost_quote_observations_v2"][0])
        bad["reference"]["pair"]="BTC/USDT:USDT"
        doc["cost_quote_observations_v2"].insert(0,bad)
        r=D.consume(self.worker(doc));self.assertEqual(r["received"],1);self.assertEqual(r["failed"],1)
    def test_18_worker_record_cap_preserves_old_and_all_research_files(self):
        o,doc=self.new_event();p=self.worker(doc);keep=p/"state/continuation.json";keep.write_bytes(b'{"old":true}')
        with patch.object(D,"MAX_RECORDS",0):r=D.consume(p)
        self.assertEqual(r["received"],0);self.assertEqual(r["applied"],0)
        self.assertEqual(keep.read_bytes(),b'{"old":true}')
    def test_19_old_v1_default_byte_shape_unmodified(self):
        a={"simulation":{"result_events":[]},"x":"same"};b=copy.deepcopy(a)
        V1.attach(a,{},False)
        self.assertEqual(a,b)
    def test_20a_full_temporary_before_rename_resumes_without_partial_ACK(self):
        o=self.enable();original=R.os.replace
        def fail_once(src,dst):
            if str(dst).endswith(".bin"):raise OSError("synthetic before publication")
            return original(src,dst)
        with patch.object(R.os,"replace",side_effect=fail_once):
            with self.assertRaises(OSError):self.sample(o)
        self.assertEqual(len([p for p in (o.window_dir/"raw").iterdir() if p.suffix==".bin"]),0)
        resumed=R.open_observer(self.base,self.run);self.sample(resumed)
        self.assertEqual(resumed.observe(self.snapshot(),"2026-10-25T12:00:03Z")["received"],1)
    def test_20b_late_policy_cannot_backdate_future_authority(self):
        o=self.enable();cfg=self.base/"control"/R.CONFIG
        late=utc("2026-10-25T12:00:01Z").timestamp();os.utime(cfg,(late,late))
        with self.assertRaises(R.CostError):R.open_observer(self.base,self.run)
    def test_20_pure_98daa_remains_exact(self):
        self.assertEqual(hashlib.sha256((C/"producer/cost_quote_window_v2.py").read_bytes()).hexdigest(),
            # 98daa26656287ad3… until 6efbab74 and 6b63804d added registered_probe_engine and
            # cost_probe_window and reworded the docstring; every other 98daa line is unchanged.
            "c0a543ba4472eb98c8d63cbb295b6b692b48ddeb3efb8c4c0480119fe9c7daef")

    def test_21_native_actual_hook_uses_one_HTTP_after_SQL_then_gate_before_cost(self):
        self.base=self.base/"consumer"/self.run["package_sha256"]
        (self.base/"control").mkdir(parents=True,mode=0o700)
        (self.base/"state").mkdir()
        o=self.enable();self.sample(o)
        loaded={k:self.run[k] for k in ("run_id","package_sha256","strategy_class","strategy_sha256","params_sha256")}
        loaded.update(freqtrade_version="2026.9",dry_run=True,exchange_credentials_present=False,pid=7)
        (self.base/"state/loaded_runtime.json").write_bytes(js(loaded))
        (self.base/"state/guardian_heartbeat.json").write_bytes(js({"run_id":self.run["run_id"],"pid":7,"at":"2026-10-25T12:00:03Z"}))
        root=self.base.parent
        class Consumer:
            directory=root
            def _authoritative(inner,record):return record
            def bind_order(inner,*a,**kw):raise AssertionError("no order event in this synthetic snapshot")
            def connect(inner):
                db=sqlite3.connect(":memory:")
                db.execute("CREATE TABLE runs(digest,status)")
                return db
        sup=N.NativeSupervisor(Consumer(),types.SimpleNamespace(uid=os.getuid(),pids=8,python_entry="/synthetic/python",state_bytes=16000000))
        snapshot=self.snapshot();snapshot["events"]=[]
        gate=self.base/"control/entry_gate.json";sequence=[]
        class Optional:
            def __init__(inner,store):inner.store=store
            def capture(inner,*row):
                self.assertTrue(gate.exists());sequence.append("cost_capture");inner.store.capture(*row)
            def observe(inner,snap,at):
                self.assertTrue(gate.exists());self.assertEqual(json.loads(gate.read_bytes())["reconciliation"],"PASS")
                sequence.append("cost_observe");inner.store.observe(snap,at)
        real_open,real_configuration=R.open_observer,R.configuration
        def trace_configuration(*args,**kwargs):
            sequence.append("cost_configuration" if gate.exists() else "cost_configuration_BEFORE_GATE")
            return real_configuration(*args,**kwargs)
        def trace_open(*args,**kwargs):
            sequence.append("cost_open" if gate.exists() else "cost_open_BEFORE_GATE")
            return Optional(real_open(*args,**kwargs))
        native_atomic=N._atomic
        def trace_gate(path,value):
            native_atomic(path,value)
            sequence.append("gate_saved")
        raw_now=json.loads(self.raw);raw_now["time"]+=2100;raw_now=js(raw_now)
        class Response:
            def __enter__(inner):return inner
            def __exit__(inner,*a):pass
            def read(inner,n):return raw_now
        requests=[]
        def http(url,timeout):requests.append((url,timeout));return Response()
        original_text=Path.read_text;original_bytes=Path.read_bytes
        def read_text(path,*a,**kw):
            value=str(path)
            if value.startswith("/sys/fs/cgroup/"):return "99"
            if value=="/proc/99/status":return "NSpid:\t99 7\nUid:\t"+(" ".join([str(os.getuid())]*4))+"\nCapEff:\t0\nNoNewPrivs:\t1\n"
            if value=="/proc/99/stat":return "synthetic"
            return original_text(path,*a,**kw)
        def read_bytes(path):
            if str(path)=="/proc/99/cmdline":return b"/synthetic/python\0-B\0/input/qf_runtime_bootstrap.py\0"
            return original_bytes(path)
        native_read=N._read
        def synthetic_native_read(path,maximum=50000,*,owner=0):
            # Production owner0 is represented by this unprivileged temp owner.
            return native_read(path,maximum,owner=os.getuid() if owner==0 else owner)
        def collector(*a):sequence.append("sqlite");return snapshot
        def control(snap,quotes,record,prior):
            sequence.append("risk");return {"reconciliation":"PASS","new_entries_allowed":False}
        with patch.object(sup,"_inspect",return_value={}),patch.object(sup,"plan",return_value={}),\
             patch.object(sup,"_verify_unit"),patch.object(N,"_same_birth",return_value=True),\
             patch.object(Path,"read_text",read_text),patch.object(Path,"read_bytes",read_bytes),\
             patch.object(N.os,"readlink",side_effect=lambda p:"inner" if "/99/" in str(p) else "host"),\
             patch.object(N,"_host_memory",return_value=(16*1024**3,8*1024**3)),patch.object(N,"_read",side_effect=synthetic_native_read),patch.object(N,"_atomic",side_effect=trace_gate),\
             patch.object(R,"open_observer",side_effect=trace_open),patch.object(R,"configuration",side_effect=trace_configuration),\
             patch.object(O.urllib.request,"build_opener",return_value=types.SimpleNamespace(open=http)),\
             patch.object(N,"datetime",wraps=datetime) as nd,patch.object(O,"datetime",wraps=datetime) as od:
            nd.now.return_value=utc("2026-10-25T12:00:03Z")
            od.now.side_effect=[utc("2026-10-25T12:00:03.1Z"),utc("2026-10-25T12:00:03.2Z"),utc("2026-10-25T12:00:03.3Z")]
            result=sup.observe_once(self.run,collector=collector,controller=control)
            self.assertNotIn("cost_open_BEFORE_GATE",sequence)
            self.assertNotIn("cost_configuration_BEFORE_GATE",sequence)
            self.assertLess(sequence.index("risk"),sequence.index("gate_saved"))
            self.assertLess(sequence.index("gate_saved"),sequence.index("cost_open"))
            # An invalid four-response optional batch must not publish a subset
            # or open/configure the cost observer, while old risk still runs.
            opened=sequence.count("cost_open")
            def overflow_quotes(pairs,*,observation_sink=None):
                for _ in range(4):
                    observation_sink("ETH/USDT:USDT",raw_now,"2026-10-25T12:00:03.1Z","2026-10-25T12:00:03.2Z")
                return {}
            with patch.object(N,"public_quotes",overflow_quotes):
                overflow=sup.observe_once(self.run,quote_source=overflow_quotes,collector=collector,controller=control)
            self.assertEqual(overflow["control"]["reconciliation"],"PASS")
            self.assertEqual(sequence.count("cost_open"),opened)
        self.assertEqual(result["control"]["reconciliation"],"PASS")
        self.assertEqual(len(requests),1)
        self.assertEqual(sequence[:2],["sqlite","risk"])
        self.assertIn("cost_open",sequence)
        self.assertEqual(sequence.count("cost_open"),1)
        self.assertGreaterEqual(sequence.count("cost_configuration"),2)
        self.assertLess(sequence.index("cost_open"),sequence.index("cost_configuration"))
        self.assertLess(sequence.index("cost_configuration"),sequence.index("cost_capture"))
        self.assertLess(sequence.index("cost_capture"),sequence.index("cost_observe"))
        event=json.loads(next((o.window_dir/"events").iterdir()).read_bytes())
        self.assertEqual(event["reference"]["exchange_at"],"2026-10-25T12:00:01Z")
        self.assertEqual(event["reference"]["evidence"]["snapshot_at"],"2026-10-25T12:00:03Z")
    def test_21b_root_source_evidence_corruption_is_cost_WAIT(self):
        o,doc=self.new_event();path=next((o.window_dir/"events").iterdir())
        event=json.loads(path.read_bytes());event["reference"]["evidence"]["native_snapshot_sha256"]="0"*64
        path.write_bytes(js(event))
        broken=self.project(o)
        self.assertEqual(broken["simulation"],doc["simulation"])
        self.assertEqual(broken["cost_quote_observations_v2"],[])
        self.assertEqual(broken["cost_quote_status_v2"]["state"],"WAIT_SOURCE_OR_CAPACITY")
    def test_22_gzip_original_verified_cache_and_torn_generation(self):
        import gzip
        o,doc=self.new_event();p=self.worker(doc);logical=js(doc);wire=gzip.compress(logical,mtime=0)
        (p/"inbox/hub_status.http_body.gz").write_bytes(wire)
        meta={"state":"RECEIVED","source_representation":"HTTP_CONTENT_DECODED_JSON","http_content_encoding":"gzip",
            "http_wire_bytes":len(wire),"http_wire_sha256":Q.raw_hash(wire),"logical_bytes":len(logical),
            "logical_sha256":Q.raw_hash(logical),"http_wire_ref":"inbox/hub_status.http_body.gz",
            "source_sha256":Q.raw_hash(logical),"source_generated_at":doc["generated_at"]}
        (p/"state/hub_feedback.json").write_bytes(js(meta))
        r=D.consume(p);self.assertEqual(r["received"],1)
        source=next((p/D.SOURCES).iterdir());first=source.read_bytes()
        (p/"inbox/hub_status.http_body.gz").write_bytes(wire[:-1])
        rejected=D.consume(p);self.assertEqual(rejected["applied"],0);self.assertIn("reason",rejected)
        self.assertEqual(source.read_bytes(),first)
    def test_23_overlapping_window_cannot_recount_same_native_order(self):
        o,doc=self.new_event();worker=self.worker(doc)
        self.assertEqual(D.consume(worker)["received"],1)
        w=Q._window(self.window)
        self.window=Q.freeze_window(window_id="SYNTHETIC_SECOND",run_id=w["run_id"],
            package_sha256=w["package_sha256"],strategy_class=w["strategy_class"],pair=w["pair"],
            frozen_at=w["frozen_at"],starts_at=w["starts_at"],ends_at=w["ends_at"])
        self.config["window"]=self.window
        second=self.enable();self.sample(second);second.observe(self.snapshot(),"2026-10-25T12:00:03Z")
        current=self.project(second);self.worker(current)
        r=D.consume(worker)
        self.assertEqual(r["received"],0);self.assertEqual(r["conflicts"],1)
        self.assertEqual(len(list((worker/D.SOURCES).iterdir())),1)
        self.assertEqual(len(list((worker/D.CONFLICTS).iterdir())),1)
        current["generated_at"]="2026-10-25T12:00:05Z";self.worker(current)
        again=D.consume(worker);self.assertEqual(again["conflicts"],1)
        self.assertEqual(len(list((worker/D.CONFLICTS).iterdir())),1)
    def test_24_real_32_root_and_receiver_cap_does_not_block_duplicate(self):
        o=self.enable();self.sample(o)
        orders=[{**self.order,"order_id":"dry_run_"+str(i)} for i in range(32)]
        snapshot=self.snapshot(orders)
        r=o.observe(snapshot,"2026-10-25T12:00:03Z");self.assertEqual(r["received"],32)
        # Use actual current source tables; projection never invents a row.
        with patch.object(self,"snapshot",return_value=snapshot):
            doc=self.project(o)
        self.assertEqual(len(doc["cost_quote_observations_v2"]),32)
        worker=self.worker(doc)
        import gzip
        logical=js(doc);wire=gzip.compress(logical,mtime=0)
        self.assertLessEqual(len(wire),50000);self.assertLessEqual(len(logical),262144)
        self.assertLessEqual(len(logical),len(wire)*64)
        (worker/"inbox/hub_status.http_body.gz").write_bytes(wire)
        meta={"state":"RECEIVED","source_representation":"HTTP_CONTENT_DECODED_JSON","http_content_encoding":"gzip",
            "http_wire_bytes":len(wire),"http_wire_sha256":Q.raw_hash(wire),"logical_bytes":len(logical),
            "logical_sha256":Q.raw_hash(logical),"http_wire_ref":"inbox/hub_status.http_body.gz",
            "source_sha256":Q.raw_hash(logical),"source_generated_at":doc["generated_at"]}
        (worker/"state/hub_feedback.json").write_bytes(js(meta))
        received=D.consume(worker);self.assertEqual(received["received"],32)
        repeat=D.consume(worker);self.assertEqual(repeat["duplicates"],32)
        self.assertEqual(len(list((worker/D.SOURCES).iterdir())),32)
        more=self.snapshot(orders+[{**self.order,"order_id":"dry_run_33"}])
        self.assertEqual(o.observe(more,"2026-10-25T12:00:03Z")["received"],0)
        self.assertEqual(len(list((o.window_dir/"events").iterdir())),32)
    def test_24b_ended_window_stops_cost_IO_but_retains_original(self):
        o,doc=self.new_event();path=next((o.window_dir/"events").iterdir());original=path.read_bytes()
        with patch.object(o,"samples",side_effect=AssertionError("expired cost window must not rescan")):
            r=o.observe(self.snapshot(),"2026-10-25T12:10:20.000001Z")
        self.assertEqual(r["state"],"WAIT_WINDOW_ENDED_IMMUTABLE_SOURCES_RETAINED")
        self.assertEqual(path.read_bytes(),original)
    def test_25_v1_refit_priority_does_not_sacrifice_old_costs_for_v2(self):
        doc={"simulation":{"result_events":[]},"cost_observations":[{"old":"keep"}],
             "cost_observation_status":{"state":"SOURCE_ONLY"},
             "cost_quote_observations_v2":[{"big":"a"*1000}],"cost_quote_status_v2":{"state":"SOURCE_ONLY"}}
        old=copy.deepcopy(doc["cost_observations"])
        with patch.object(V1,"_fits",side_effect=lambda value,compressed:len(js(value))<500):
            V1.attach(doc,None,False)
        self.assertEqual(doc["cost_observations"],old)
        self.assertEqual(doc["cost_quote_observations_v2"],[])
    def test_26_real_SQLite_reader_hook_without_a_closed_ROUND(self):
        self.trade.update(is_open=1,is_short=0)
        self.order["ft_is_open"]=0
        o=self.enable();self.sample(o)
        snapshot=self.snapshot()
        self.assertEqual(o.observe(snapshot,"2026-10-25T12:00:03Z")["received"],1)
        state=self.base/"state";state.mkdir()
        db=state/"trades.dryrun.sqlite"
        with sqlite3.connect(db) as conn:
            for name,rows in (("trades",snapshot["trades"]),("orders",snapshot["orders"])):
                keys=list(rows[0])
                definitions=",".join('"'+k+'" '+("INTEGER" if type(rows[0][k]) is int else "REAL" if type(rows[0][k]) is float else "TEXT") for k in keys)
                conn.execute("CREATE TABLE "+name+"("+definitions+")")
                conn.executemany("INSERT INTO "+name+" VALUES ("+",".join("?" for _ in keys)+")",
                    [tuple(row[k] for k in keys) for row in rows])
        consumer=self.base.parent/"consumer.sqlite";consumer.touch()
        Reader=importlib.import_module("executor.read_projection_v1").ReadProjection
        reader=Reader(self.base.parent/"intake.sqlite",consumer_db=consumer)
        run={k:self.run[k] for k in ("mode","run_id","package_sha256","strategy_class")}
        run["intake_status"]="VERIFIED"
        bucket={}
        result=reader._native_results(run,{"reconciliation":"PASS","snapshot_sha256":snapshot["snapshot_sha256"],
            "source_at":"2026-10-25T12:00:03Z"},bucket)
        self.assertEqual(result["state"],"OBSERVED")
        self.assertEqual(result["events"],[])  # Closed entry order != completed trade.
        doc={"simulation":{"result_events":[]},"generated_at":"2026-10-25T12:00:04Z"}
        V1.attach(doc,bucket,True)
        self.assertEqual(doc["simulation"]["result_events"],[])
        self.assertNotIn("cost_observations",doc)
        self.assertEqual(len(doc["cost_quote_observations_v2"]),1)

    def test_26b_optional_import_and_open_are_source_after_original_atomic_gate(self):
        import ast
        tree=ast.parse((C/"executor/freqtrade_native_supervisor.py").read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="NativeSupervisor")
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=="observe_once")
        gate=next(n.lineno for n in ast.walk(method) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="_atomic")
        optional_import=next(n.lineno for n in ast.walk(method) if isinstance(n,ast.ImportFrom) and n.module=="executor.cost_quote_runtime_v2")
        optional_open=next(n.lineno for n in ast.walk(method) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="open_observer")
        self.assertLess(gate,optional_import);self.assertLess(gate,optional_open)
    def test_27_exact_256th_complete_raw_tmp_resumes_same_slot(self):
        o=self.enable()
        def raw(i):
            value=json.loads(self.raw);value["synthetic_index"]=i;return js(value)
        for i in range(255):self.sample(o,raw=raw(i))
        last=raw(255);original=R.os.replace
        def stop(src,dst):
            if str(dst).endswith(".bin"):raise OSError("synthetic before final slot publication")
            return original(src,dst)
        with patch.object(R.os,"replace",side_effect=stop):
            with self.assertRaises(OSError):self.sample(o,raw=last)
        target=o.window_dir/"raw"/(Q.raw_hash(last)+".bin");temp=target.with_name(target.name+".tmp")
        self.assertEqual(temp.read_bytes(),last);self.assertFalse(target.exists())
        total,counts=o.inventory();self.assertEqual(counts["raw"],256)
        resumed=R.open_observer(self.base,self.run)
        self.sample(resumed,raw=last)
        self.assertEqual(target.read_bytes(),last);self.assertFalse(temp.exists())
        total2,counts2=resumed.inventory();self.assertEqual(counts2["raw"],256);self.assertEqual(counts2["samples"],256)
    def test_28_complete_pending_at_exact_physical_cap_needs_no_new_bytes(self):
        o=self.enable();original=R.os.replace
        def stop(src,dst):
            if str(dst).endswith(".bin"):raise OSError("synthetic exact byte cap")
            return original(src,dst)
        with patch.object(R.os,"replace",side_effect=stop):
            with self.assertRaises(OSError):self.sample(o)
        target=o.window_dir/"raw"/(Q.raw_hash(self.raw)+".bin")
        total,_=o.inventory()
        with patch.object(R,"MAX_TOTAL",total):
            with o.locked():o.write(target,self.raw,R.MAX_RAW,immutable=True)
        self.assertEqual(target.read_bytes(),self.raw)
        self.assertEqual(o.inventory()[0],total)
    def test_29_partial_or_mismatch_tmp_waits_without_deleting(self):
        o=self.enable();self.sample(o)
        value=json.loads(self.raw);value["synthetic_index"]=9;raw=js(value)
        target=o.window_dir/"raw"/(Q.raw_hash(raw)+".bin");temp=target.with_name(target.name+".tmp")
        temp.write_bytes(raw[:7]);os.chmod(temp,0o600);before=temp.read_bytes()
        with self.assertRaisesRegex(R.CostError,"interrupted_temporary_mismatch"):
            self.sample(o,raw=raw)
        self.assertEqual(temp.read_bytes(),before);self.assertFalse(target.exists())
        self.assertEqual(len([p for p in (o.window_dir/"samples").iterdir() if p.suffix==".json"]),1)

if __name__=="__main__":unittest.main(verbosity=2)

