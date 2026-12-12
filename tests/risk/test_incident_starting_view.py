"""Portable first Native observation regression. All historical rows, provider and
kernel facts are synthetic; actual serve/observe/Root update/check/risk code runs.
No private Root snapshot, Git-history availability, process or exchange is needed.
"""
import copy,hashlib,json,os,sqlite3,sys,tempfile,types,unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from contextlib import ExitStack
from unittest.mock import Mock,patch
HERE=Path(__file__).resolve().parent;REPO=HERE.parent
sys.path.insert(0,str(REPO));sys.path.insert(0,str(HERE))
import test_r40_ordinary_account_bridge as ordinary_fixture
from test_native_supervisor import limits as native_limits
from executor.account_gate_v1 import AccountGate,POLICY,encoded,digest,stamp
from executor.account_native_root import NativeAccountRoot
from executor.freqtrade_consumer import _ClosingConnection
from executor.freqtrade_supervisor import collect_native,risk_control
from executor import keyless_test_incident_v1 as I,freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError

def synthetic_old():
    seed=ordinary_fixture.OrdinaryBridge();seed.setUp()
    try:r=copy.deepcopy(seed.record)
    finally:seed.tearDown()
    r.update(strategy_sha256='3'*64,params_sha256='4'*64,params_mode='DEFAULTS',
      daily_support_sha256={},expires_at='2026-10-26T04:00:00Z')
    r['account_gate_scope'].update(account_id='qfthin-binance-test',source_commit=I.BASE_POLICY_SOURCE)
    history={}
    for k in range(6):
        pkg=I.OLD_PACKAGE if k==0 else str(k)*64
        rid=I.OLD_RUN if k==0 else 'dry-'+hashlib.sha256((pkg+':freqtrade2026.9:v1').encode()).hexdigest()[:32]
        rec=copy.deepcopy(r);rec.update(package_sha256=pkg,run_id=rid)
        rec['account_gate_scope'].update(package_sha256=pkg,run_id=rid)
        rec['account_gate_config_sha256']=digest(rec['account_gate_scope'])
        tables={'trades':[{'id':1,'close_profit_abs':'-.89406564'}]if k==0 else [],'orders':[]}
        history[rid]={'run':{'record':rec,'status':'UNVERIFIED'if k==0 else'STOPPED',
          'prepared_at':'2026-10-26T02:00:00Z'},'tables':tables,'tables_sha256':digest(tables)}
    basis={'observation':None,'risk_day':'2026-10-26','day_start_equity':'500',
      'peak_equity':'500','day_halt':False,'drawdown_halt':False}
    rows=[]
    for k in range(54):
        client=I.OLD_HELD if k==0 else 'qf-'+format(k,'028x')
        rows.append({'scope':I.SCOPE,'intent_id':client,'body':encoded({'intent_id':client,'notional':'50'}),
          'state':'ORDER_KNOWN'if k==0 else'SETTLED','reason':'SYNTHETIC',
          'order_id':'dry_run_synthetic_'+str(k),'receipt':None,'client_order_id':client,
          'strategy_id':'synthetic','signal_id':'signal_'+str(k)})
    return {'runs':history,'account_scope_rows':[{'scope':I.SCOPE,
      'policy_hash':digest(POLICY),'body':encoded(basis)}],'account_intent_rows':rows}

class Provider:
    def __init__(self,t):self.t=t;self.alter={};self.by_stage={};self.calls=[]
    def capture(self,c,record,stage):
        t=self.t;self.calls.append(stage);history={}
        for rid,item in t.old['runs'].items():
            con=sqlite3.connect(t.base/item['run']['record']['package_sha256']/'state/trades.dryrun.sqlite');con.row_factory=sqlite3.Row
            table={n:[dict(r)for r in con.execute('SELECT * FROM '+n)]for n in ('orders','trades')};con.close();history[rid]=digest(table)
        con=sqlite3.connect(t.state/'entry_attempts.sqlite3');r=con.execute('SELECT body,phase,order_id FROM account_native_requests').fetchone();signals=con.execute('SELECT COUNT(*)FROM signals').fetchone()[0];dispatch=list(con.execute('SELECT *FROM order_bindings'));con.close()
        snap=collect_native(t.state,record)
        f={'sampled_at':stamp(t.now),'stop_result_sha256':I.STOP_SHA,'old_kernel_reappeared':[],'old_run_cgroup_members':[],
           'old_restart_sources':[],'history_tables':history,'actual_config_dry_run':True,'actual_runmode':'DRY_RUN',
           'credential_keys_present':[],'external_order_sources':[],'sdk_pins_verified':True,
           'target_prepared_source_verified':True,'target_record_config_loaded':True,'target_stoploss_on_exchange':False,
           'target_snapshot_sha256':snap['snapshot_sha256'],'local_request_body':json.loads(r[0])if r else None,
           'local_phase':r[1]if r else None,'local_order_id':r[2]if r else None,'signal_consumed':bool(signals),'native_dispatches':dispatch}
        f.update(effective_source_commit=t.doc['effective_source_commit'],effective_code_hashes=t.doc['effective_code_hashes']);f.update(self.alter);f.update(self.by_stage.get(stage,{}));return f

class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.base=Path(self.tmp.name).resolve();self.db=self.base/'consumer.sqlite3'
        self.old=synthetic_old();packed=json.dumps(self.old,sort_keys=True).encode();self.raw=packed+b' '*(214559-len(packed))
        self.now=datetime(2026,10,26,3,10,10,tzinfo=timezone.utc);self.clock=lambda:self.now
        c=sqlite3.connect(self.db);c.executescript('CREATE TABLE runs(digest TEXT PRIMARY KEY,run_id TEXT,status TEXT,prepared_at TEXT,record TEXT);CREATE TABLE order_events(run_id TEXT,body TEXT);CREATE TABLE account_gate_scope(scope TEXT PRIMARY KEY,policy_hash TEXT,body TEXT);CREATE TABLE account_gate_intents(scope TEXT,intent_id TEXT,body TEXT,state TEXT,reason TEXT,order_id TEXT,receipt TEXT,client_order_id TEXT,strategy_id TEXT,signal_id TEXT,PRIMARY KEY(scope,intent_id),UNIQUE(scope,client_order_id),UNIQUE(scope,strategy_id,signal_id));')
        for rid,item in self.old['runs'].items():
            r=item['run'];rec=r['record'];c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(rec['package_sha256'],rid,r['status'],r['prepared_at'],encoded(rec)))
            state=self.base/rec['package_sha256']/'state';state.mkdir(parents=True);cc=sqlite3.connect(state/'trades.dryrun.sqlite')
            for table,data in item['tables'].items():
                columns=list(data[0])if data else (['id','strategy','pair','is_open']if table=='trades'else['id','ft_trade_id','ft_pair','ft_is_open'])
                cc.execute('CREATE TABLE '+table+'('+','.join('"'+k+'"'for k in columns)+')')
                cc.executemany('INSERT INTO '+table+' VALUES('+','.join('?'for _ in columns)+')',[[x[k]for k in columns]for x in data])
            cc.commit();cc.close()
        for row in self.old['account_scope_rows']:c.execute('INSERT INTO account_gate_scope VALUES(:scope,:policy_hash,:body)',row)
        for row in self.old['account_intent_rows']:c.execute('INSERT INTO account_gate_intents VALUES(:scope,:intent_id,:body,:state,:reason,:order_id,:receipt,:client_order_id,:strategy_id,:signal_id)',row)
        self.record=copy.deepcopy(self.old['runs'][I.OLD_RUN]['run']['record']);self.record.update(run_id='dry-'+hashlib.sha256(('c'*64+':freqtrade2026.9:v1').encode()).hexdigest()[:32],package_sha256='c'*64,expires_at='2026-10-26T04:00:00Z')
        cfg=self.record['account_gate_scope'];cfg.update(source_commit='a'*40,run_id=self.record['run_id'],package_sha256=self.record['package_sha256'],legacy_run_ids=sorted(self.old['runs']))
        self.record['account_gate_config_sha256']=digest(cfg)
        self.prepared='2026-10-26T03:09:00Z';self.intent=I.expected_intent(self.record,'2026-10-26T03:10:00Z')
        c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(self.record['package_sha256'],self.record['run_id'],'RUNNING',self.prepared,encoded(self.record)));c.commit();c.close();os.chmod(self.db,0o600)
        self.state=self.base/self.record['package_sha256']/'state';self.state.mkdir(parents=True);self.control=self.state.parent/'control';self.control.mkdir()
        c=sqlite3.connect(self.state/'trades.dryrun.sqlite');c.executescript('CREATE TABLE trades(id,strategy,pair,is_open);CREATE TABLE orders(id,ft_trade_id,ft_pair,ft_is_open);');c.close()
        c=sqlite3.connect(self.state/'entry_attempts.sqlite3');c.executescript('CREATE TABLE signals(key TEXT,at TEXT);CREATE TABLE order_bindings(pair,order_id,signal_at,kind);CREATE TABLE account_native_requests(client_id TEXT PRIMARY KEY,body TEXT,phase TEXT,order_id TEXT,reason TEXT);');c.execute('INSERT INTO account_native_requests VALUES(?,?,?,NULL,?)',(self.intent['client_order_id'],encoded(self.intent),'REQUESTED','WAIT_ROOT'));c.commit();c.close()
        (self.state/'account_request.json').write_text(encoded({'schema_version':1,'intent':self.intent}))
        self.doc={'schema_version':1,'kind':'SINGLE_KEYLESS_TEST_INCIDENT_R3','scope':I.SCOPE,'baseline_sha256':I.BASELINE_SHA,
            'stop_result_sha256':I.STOP_SHA,'stop_completed_at':'2026-10-26T02:58:53.981313Z',
            'target_record':self.record,'target_prepared_at':self.prepared,'target_intent':self.intent,
            'base_policy_source_commit':I.BASE_POLICY_SOURCE,'effective_source_commit':'a'*40,
            'effective_code_hashes':{n:hashlib.sha256((REPO/n).read_bytes()).hexdigest()for n in I.EFFECTIVE_FILES}}
        self.provider=Provider(self)
        # Synthetic identity seam only: no private Root baseline or deployment claim.
        self.doc['baseline_sha256']=hashlib.sha256(self.raw).hexdigest()
        with patch.object(I,'BASELINE_SHA',self.doc['baseline_sha256']):
            self.contract=I.IncidentContract(self.raw,self.doc,self.provider,clock=self.clock)
        self.consumer=types.SimpleNamespace(db=self.db,directory=self.base)
        self.quotes={'ETH/USDT:USDT':{'mark':'2320','observed_at':stamp(self.now),
            'collected_at':stamp(self.now),'raw_sha256':hashlib.sha256(b'SYNTHETIC_ETH_QUOTE_NO_HTTP').hexdigest()}}

    def tearDown(self):self.tmp.cleanup()

    def make_adapter(self,contract=True):
        with patch.object(I,'load_optional',return_value=self.contract if contract else None):
            return NativeAccountRoot(self.consumer,self.record,worker_uid=os.getuid(),clock=self.clock)

    def tick(self,adapter):
        snap=collect_native(self.state,self.record);ctl=risk_control(snap,self.quotes,self.record,now=self.now)
        return adapter.update(snap,ctl,lambda pairs:self.quotes,quotes=self.quotes)

    def old_ledger(self):
        c=sqlite3.connect(self.db);x=I.rows(c,'SELECT '+I.INTENT_COLUMNS+' FROM account_gate_intents WHERE intent_id<>? ORDER BY intent_id',(self.intent['intent_id'],));s=I.rows(c,'SELECT body,policy_hash,scope FROM account_gate_scope');c.close();return x,s

F=types.SimpleNamespace(Wiring=Fixture,stamp=stamp)
def legacy_db(self,c,record,stage):
    if stage!='native_slot':
        row=c.execute('SELECT status FROM runs WHERE run_id=?',(record['run_id'],)).fetchone()
        I.need(row is not None and row[0]=='RUNNING','incident_target_authoritative')
    return I.IncidentContract._db(self,c,record,stage)
OLD=types.SimpleNamespace(IncidentContract=types.SimpleNamespace(_db=legacy_db))

class OneTick:
    done=False
    def is_set(self):return self.done
    def wait(self,seconds):self.done=True

class StartingView(unittest.TestCase):
    def setUp(self):
        self.t=F.Wiring();self.t.setUp()
        self.addCleanup(self.t.tearDown)
        with sqlite3.connect(self.t.state/'entry_attempts.sqlite3')as c:
            c.execute('DELETE FROM account_native_requests')
        (self.t.state/'account_request.json').unlink()
        self.status('STARTING')
        self.before=self.historical()
    def status(self,value=None):
        with sqlite3.connect(self.t.db)as c:
            if value is not None:c.execute('UPDATE runs SET status=? WHERE run_id=?',(value,self.t.record['run_id']))
            return c.execute('SELECT status FROM runs WHERE run_id=?',(self.t.record['run_id'],)).fetchone()[0]
    def historical(self):
        with sqlite3.connect(self.t.db)as c:
            rr=c.execute('SELECT * FROM runs WHERE run_id<>? ORDER BY run_id',(self.t.record['run_id'],)).fetchall()
        return rr,self.t.old_ledger()
    def native_tick(self,*,original=False,bad_heartbeat=False,bad_birth=False,bad_unit=False):
        t=self.t
        if original:t.contract._db=types.MethodType(OLD.IncidentContract._db,t.contract)
        n=N.NativeSupervisor.__new__(N.NativeSupervisor)
        # __new__ skips __init__: keep its defaults (no maintenance generation, no net worker).
        n.maintenance=None;n.maintenance_schema=N.LIVE_MAINTENANCE_SCHEMA;n.net_worker=None
        n.consumer=types.SimpleNamespace(directory=t.base,db=t.db,
            _authoritative=Mock(return_value=t.record),
            connect=lambda:sqlite3.connect(t.db,factory=_ClosingConnection),bind_order=Mock())
        n.limits=native_limits(uid=os.getuid(),pids=32,state_bytes=128*1024**2,
            python_entry="SYNTHETIC_PYTHON")
        unit="qf-native-"+t.record["run_id"]+".service"
        n.plan=Mock(return_value={"unit":unit})
        n._inspect=Mock(return_value={"ActiveState":"active","MainPID":"424242"})
        n._verify_unit=Mock(side_effect=ContractError("synthetic_bad_unit") if bad_unit else None)
        n.start_or_resume=Mock(side_effect=AssertionError("NO_START_IN_OBSERVER_FIXTURE"))
        loaded={k:t.record[k]for k in("run_id","package_sha256","strategy_class","strategy_sha256","params_sha256")}
        loaded.update(freqtrade_version="2026.9",dry_run=True,exchange_credentials_present=False,
            account_gate_config_sha256=t.record["account_gate_config_sha256"],
            account_gate_source_commit=t.record["account_gate_scope"]["source_commit"],
            daily_support_sha256=t.record["daily_support_sha256"],
            account_execution_role=t.record["account_execution_role"],pid=1,process_start_ticks=123456)
        hb={"run_id":t.record["run_id"],"pid":1,"process_start_ticks":123456,
            "at":F.stamp(t.now-timedelta(seconds=31) if bad_heartbeat else t.now)}
        for name,value in (("loaded_runtime.json",loaded),("guardian_heartbeat.json",hb)):
            (t.state/name).write_text(json.dumps(value))
        # Real original checks consume these explicitly synthetic kernel bytes.
        text_read=Path.read_text;byte_read=Path.read_bytes;readlink=os.readlink
        def txt(p,*a,**kw):
            key=str(p)
            if key=="/sys/fs/cgroup/pids/system.slice/"+unit+"/cgroup.procs":return "424242\n"
            if key=="/proc/424242/status":
                return "NSpid:\t424242 1\nUid:\t"+" ".join([str(os.getuid())]*4)+"\nCapEff:\t0\nNoNewPrivs:\t1\n"
            if key=="/proc/424242/stat":
                return "424242 (synthetic) "+" ".join(["S"]+["0"]*18+[str(654321 if bad_birth else 123456)])
            return text_read(p,*a,**kw)
        def byt(p,*a,**kw):
            if str(p)=="/proc/424242/cmdline":return b"SYNTHETIC_PYTHON\0-B\0/input/qf_runtime_bootstrap.py\0"
            return byte_read(p,*a,**kw)
        def link(p,*a,**kw):
            if str(p)=="/proc/424242/ns/pid":return "pid:[synthetic-child]"
            if str(p)=="/proc/1/ns/pid":return "pid:[synthetic-host]"
            return readlink(p,*a,**kw)
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return t.now
        original_observe=n.observe_once
        seen=[]
        def observe(record):
            result=original_observe(record,quote_source=lambda pairs:t.quotes,
                controller=lambda s,q,r,prior:risk_control(s,q,r,prior,now=t.now))
            seen.append(result);return result
        n.observe_once=observe
        with ExitStack()as stack:
            stack.enter_context(patch.object(I,"load_optional",return_value=t.contract))
            stack.enter_context(patch.object(N,"datetime",Clock))
            stack.enter_context(patch.object(N,"_host_memory",return_value=(16*1024**3,12*1024**3)))
            stack.enter_context(patch.object(N,"_read",side_effect=lambda p,*a,**kw:Path(p).read_bytes()))
            stack.enter_context(patch.object(Path,"read_text",txt))
            stack.enter_context(patch.object(Path,"read_bytes",byt))
            stack.enter_context(patch.object(os,"readlink",link))
            n.serve(t.record,OneTick(),local_preflight={"synthetic":"NOT_ROOT_PROOF"})
        n.start_or_resume.assert_not_called()
        self.assertTrue(n._verify_unit.called)
        self.assertEqual(self.historical(),self.before)
        if seen:return seen[0]
        return {"control":json.loads((t.control/"entry_gate.json").read_bytes()),
            "pre_observe_fault":json.loads((t.control/"native_supervisor_fault.json").read_bytes())}
    def test_01_legacy_predicate_closes_first_real_observe(self):
        r=self.native_tick(original=True)
        self.assertEqual(r["control"]["reconciliation"],"UNKNOWN_OR_FAILED")
        self.assertEqual(r["control"]["reason"],"incident_target_authoritative")
        self.assertIs(r["control"]["new_entries_allowed"],False)
        self.assertIsNone(r["native_snapshot"]);self.assertEqual(self.status(),"UNVERIFIED")
        self.assertEqual(self.t.provider.calls,[])
    def test_02_candidate_first_real_observe_promotes_only_through_original_serve(self):
        r=self.native_tick()
        self.assertEqual(r["control"]["reconciliation"],"PASS")
        self.assertIsNotNone(r["native_snapshot"])
        self.assertEqual(self.status(),"RUNNING")
        self.assertEqual(self.t.provider.calls,["view"])
        self.assertEqual(r["control"]["account_gate"]["historical_reconciliation"],"UNVERIFIED")
        self.assertEqual(r["control"]["account_gate"]["incident_held_notional"],"50")
        self.assertIs(r["control"]["account_gate"]["live_enabled"],False)
        self.assertFalse((self.t.state/"account_request.json").exists())
    def test_03_view_alone_does_not_write_RUNNNING(self):
        a=self.t.make_adapter();self.t.tick(a)
        self.assertEqual(self.status(),"STARTING")
        self.assertEqual(self.historical(),self.before)
    def test_04_STARTING_still_rejected_in_all_transaction_phases(self):
        for phase in ("reserve","begin_submit","revalidate"):
            with self.subTest(phase=phase),sqlite3.connect(self.t.db)as c:
                with self.assertRaisesRegex(ContractError,"incident_target_authoritative"):
                    self.t.contract.check(c,self.t.record,phase)
        self.assertEqual(self.t.provider.calls,[])
    def test_05_view_PREPARED_UNVERIFIED_STOPPED_UNKNOWN_remain_closed(self):
        for status in ("PREPARED","UNVERIFIED","STOPPED","UNKNOWN"):
            self.status(status)
            with self.subTest(status=status),sqlite3.connect(self.t.db)as c:
                with self.assertRaisesRegex(ContractError,"incident_target_authoritative"):
                    self.t.contract.check(c,self.t.record,"view")
    def test_06_missing_loaded_fact_is_closed(self):
        self.t.provider.alter={"target_record_config_loaded":False}
        r=self.native_tick()
        self.assertEqual(r["control"]["reason"],"incident_loaded_target_guard")
        self.assertEqual(self.status(),"UNVERIFIED")
    def test_07_stale_heartbeat_is_closed_before_provider(self):
        r=self.native_tick(bad_heartbeat=True)
        self.assertEqual(r["control"]["reason"],"native_loaded_or_heartbeat_not_fresh_bound")
        self.assertEqual(self.status(),"UNVERIFIED");self.assertEqual(self.t.provider.calls,[])
    def test_08_wrong_kernel_birth_is_closed_before_provider(self):
        r=self.native_tick(bad_birth=True)
        self.assertEqual(r["control"]["reason"],"native_actual_bootstrap_process_not_alive")
        self.assertEqual(self.status(),"UNVERIFIED");self.assertEqual(self.t.provider.calls,[])
    def test_09_bad_unit_is_closed_before_provider(self):
        r=self.native_tick(bad_unit=True)
        self.assertEqual(r["pre_observe_fault"]["reason"],"synthetic_bad_unit")
        self.assertIs(r["control"]["new_entries_allowed"],False)
        self.assertEqual(self.status(),"UNVERIFIED");self.assertEqual(self.t.provider.calls,[])
    def test_10_old54_and_basis_mutation_rejected(self):
        for table,column,where,value in (
            ("account_gate_intents","reason","intent_id","CHANGED"),
            ("account_gate_scope","body","scope","{}"),
        ):
            with sqlite3.connect(self.t.db)as c:
                key=I.OLD_HELD if table=="account_gate_intents"else I.SCOPE
                prior=c.execute("SELECT "+column+" FROM "+table+" WHERE "+where+"=?",(key,)).fetchone()[0]
                c.execute("UPDATE "+table+" SET "+column+"=? WHERE "+where+"=?",(value,key))
            with self.subTest(table=table),sqlite3.connect(self.t.db)as c:
                with self.assertRaisesRegex(ContractError,"incident_original54_unchanged|incident_original_basis_unchanged"):
                    self.t.contract.check(c,self.t.record,"view")
            with sqlite3.connect(self.t.db)as c:c.execute("UPDATE "+table+" SET "+column+"=? WHERE "+where+"=?",(prior,key))
        self.assertEqual(self.historical(),self.before)

if __name__=="__main__":unittest.main(verbosity=2)
