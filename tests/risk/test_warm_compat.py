"""Original SQLite/serve/contract paths with explicit synthetic kernel/source facts.
No Root path, network, cold proof, subprocess or actual service is used.
"""
from pathlib import Path
import sys,os,json,sqlite3,types,copy,unittest,hashlib,tarfile
from contextlib import contextmanager,ExitStack
from unittest.mock import patch,Mock
from datetime import timedelta
TESTS=Path(__file__).resolve().parent
ROOT=TESTS.parent
# Isolated (-I) invocation resolves only this checkout and its existing fixtures.
sys.path[:0]=[str(ROOT),str(TESTS)]
import test_r41_incident_starting_view as F
from executor import keyless_test_incident_v1 as I,keyless_test_incident_root_source_v1 as P,freqtrade_native_supervisor as N
from executor.account_gate_v1 import digest,encoded,stamp
from executor.freqtrade_supervisor import collect_native,risk_control
from executor.freqtrade_consumer import _ClosingConnection
from producer.contract_v1 import ContractError

@contextmanager
def synthetic_readonly(path,owner,**kw):
    c=sqlite3.connect(Path(path).as_uri()+'?mode=ro',uri=True)
    try:c.execute('PRAGMA query_only=ON');yield c
    finally:c.close()

class WarmFixture(F.StartingView):
    # These inherited contracts require STARTING, v1 capture counts and v1
    # error types. Keep the other inherited guards on the warm v2 fixture.
    starting_contracts = frozenset((
        F.StartingView.test_02_candidate_first_real_observe_promotes_only_through_original_serve,
        F.StartingView.test_03_view_alone_does_not_write_RUNNNING,
        F.StartingView.test_05_view_PREPARED_UNVERIFIED_STOPPED_UNKNOWN_remain_closed,
        F.StartingView.test_10_old54_and_basis_mutation_rejected,
    ))
    def setUp(self):
        super().setUp()
        if getattr(type(self), self._testMethodName) in self.starting_contracts:
            self.assertEqual(self.t.doc['schema_version'], 1)
            self.assertEqual(self.status(), 'STARTING')
            return
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        t=self.t;self.status('UNVERIFIED');(t.base/'single_bot.lock').write_bytes(b'');os.chmod(t.base/'single_bot.lock',0o600)
        with sqlite3.connect(t.state/'trades.dryrun.sqlite')as c:
            for table in ('pairlocks','trade_custom_data','wallet_history'):c.execute('CREATE TABLE '+table+'(id)')
        with sqlite3.connect(t.state/'entry_attempts.sqlite3')as c:
            c.execute('CREATE TABLE account_native_cancel_terminal(order_id TEXT PRIMARY KEY,client_id TEXT UNIQUE NOT NULL,body TEXT NOT NULL)')
        self.stack.enter_context(patch.object(I,'EXECUTION_SOURCE',t.record['account_gate_scope']['source_commit']))
        self.stack.enter_context(patch.object(I,'WARM_RUN',t.record['run_id']));self.stack.enter_context(patch.object(I,'WARM_PACKAGE',t.record['package_sha256']))
        self.stack.enter_context(patch.object(P,'WARM_RUN',t.record['run_id']));self.stack.enter_context(patch.object(P,'WARM_PACKAGE',t.record['package_sha256']))
        self.stack.enter_context(patch.object(P,'BASE',t.base));self.stack.enter_context(patch.object(P,'readonly_db',synthetic_readonly))
        target_pins={}
        for name in P.STATE_NAMES:
            with sqlite3.connect(t.state/name)as c:target_pins[name]=P.sha(P.post_bytes(P.dump_connection(c)))
        self.stack.enter_context(patch.object(P,'WARM_TARGET_LOGICAL_SHA',target_pins))
        protected=P.protected
        self.stack.enter_context(patch.object(P,'protected',side_effect=lambda path,cap=50000,**kw:protected(path,cap,**{**kw,'owner':os.getuid()})))
        self.runtime={'identity':{'pid':P.WARM_CHILD[0],'birth':P.WARM_CHILD[1],'bootstrap_birth':P.WARM_CHILD[2],
          'loaded_sha256':P.WARM_LOADED},'heartbeat_at':stamp(t.now)}
        t.make_adapter()  # Existing Root gate schema precedes the frozen health preimage.
        p=t.provider;p.warm=True;p.record=t.record;p.clock=t.clock
        for name in ('warm_row','warm_root','warm_health','warm_promotion_tail'):
            setattr(p,name,types.MethodType(getattr(P.RootProvider,name),p))
        with sqlite3.connect(t.db)as c:logical=P.dump_connection(c)
        p.warm_ref={'row':next(r for r in logical['tables']['runs']if r['run_id']==t.record['run_id']),
          'root_logical_sha256':P.sha(P.post_bytes(logical))}
        self.original_capture=p.capture;self.captures=0;self.bad_tail=False;self.interrupt_tail=False
        def rawfacts():
            with sqlite3.connect(t.db)as c:return self.original_capture(c,t.record,'view')
        def journal():return {k:v for k,v in rawfacts().items()if k in ('target_snapshot_sha256','local_phase','local_request_body','local_order_id','signal_consumed','native_dispatches')}
        p.target_journal=journal
        p.target_runtime=lambda c,stage:copy.deepcopy(self.runtime)
        original_tail=p.warm_promotion_tail
        def tail(c):
            if self.interrupt_tail:raise KeyboardInterrupt()
            if self.bad_tail:raise P.SourceError('synthetic_same_child_lost')
            return original_tail(c)
        p.warm_promotion_tail=tail
        def capture(c,record,stage):
            self.captures+=1;f=self.original_capture(c,record,stage)
            status=c.execute('SELECT status FROM runs WHERE run_id=?',(record['run_id'],)).fetchone()
            f['warm_recovery_pending']=status==('UNVERIFIED',)
            if f['warm_recovery_pending']:p.warm_health(c,self.runtime,f,allow_running=False)
            return f
        p.capture=capture
        t.doc={**t.doc,'schema_version':2,'kind':'SINGLE_KEYLESS_TEST_INCIDENT_R44_WARM_V2',
          'execution_source_commit':t.record['account_gate_scope']['source_commit'],'execution_manifest':I.EXECUTION_MANIFEST,
          'warm_health_reference':{'bytes':100,'sha256':'a'*64},'effective_source_commit':'e'*40}
        p.alter['effective_source_commit']=t.doc['effective_source_commit']
        with patch.object(I,'BASELINE_SHA',t.doc['baseline_sha256']):t.contract=I.IncidentContract(t.raw,t.doc,p,clock=t.clock)
        self.write_gate(False)
        t.quotes={pair:{'mark':'2320','observed_at':stamp(t.now),'collected_at':stamp(t.now),'raw_sha256':'d'*64}for pair in t.record['pairs']}
    def write_gate(self,allowed):
        self.t.control.joinpath('entry_gate.json').write_text(encoded({'run_id':self.t.record['run_id'],
          'package_sha256':self.t.record['package_sha256'],'new_entries_allowed':allowed}))
    def original_preimage(self):
        with sqlite3.connect(self.t.db)as c:return P.dump_connection(c)
    def check(self,stage='view'):
        with sqlite3.connect(self.t.db)as c:return self.t.contract.check(c,self.t.record,stage)
    def promotion(self,*,modify=None):
        self.check()
        with sqlite3.connect(self.t.db,factory=_ClosingConnection)as c:
            c.execute('BEGIN IMMEDIATE')
            with self.t.contract.health_promotion(c,self.t.record):
                c.execute("UPDATE runs SET status='RUNNING' WHERE run_id=?",(self.t.record['run_id'],))
                if modify:modify(c)

class WarmHealth(WarmFixture):
    def test_new_execution_and_controller_are_distinct_and_worker_offer_stays_execution(self):
        self.status('RUNNING');self.t.provider.warm_ref['row']['status']='UNVERIFIED'
        a=self.t.make_adapter();snap=collect_native(self.t.state,self.t.record);ctl=risk_control(snap,self.t.quotes,self.t.record,now=self.t.now)
        result=a.update(snap,ctl,lambda pairs:self.t.quotes,quotes=self.t.quotes)
        self.assertEqual(result['incident_request_offer']['effective_source_commit'],self.t.record['account_gate_scope']['source_commit'])
        self.assertEqual(result['effective_source_commit'],'e'*40)
        self.assertNotEqual(result['effective_source_commit'],result['incident_request_offer']['effective_source_commit'])
    def test_unverified_view_validates_but_never_opens_gate_or_changes_row(self):
        before=self.original_preimage();a=self.t.make_adapter();snap=collect_native(self.t.state,self.t.record)
        ctl=risk_control(snap,self.t.quotes,self.t.record,now=self.t.now)
        result=a.update(snap,ctl,lambda pairs:self.t.quotes,quotes=self.t.quotes)
        self.assertFalse(result['incident_new_entries_allowed']);self.assertIsNone(result['incident_request_offer'])
        self.assertFalse(a.final_incident_control()['new_entries_allowed']);self.assertEqual(self.original_preimage(),before)
        self.assertEqual(self.t.doc['schema_version'], 2)
        self.assertEqual(self.status(), 'UNVERIFIED')
        for status in ('PREPARED', 'STOPPED', 'UNKNOWN'):
            self.status(status)
            with self.assertRaisesRegex(ContractError, 'incident_target_authoritative'):
                self.check()
        self.status('UNVERIFIED')
        self.assertEqual(self.original_preimage(), before)
    def test_original_serve_promotes_after_three_full_checks_only_status_changes(self):
        before=self.original_preimage();result=self.native_tick();after=self.original_preimage()
        self.assertEqual(self.status(),'RUNNING');self.assertFalse(result['control']['new_entries_allowed'])
        self.assertEqual(self.captures,3)
        self.assertEqual(self.t.provider.calls, ['view'] * 4)
        self.assertEqual(result['control']['reconciliation'], 'PASS')
        self.assertIsNotNone(result['native_snapshot'])
        gate = result['control']['account_gate']
        self.assertEqual(gate['historical_reconciliation'], 'UNVERIFIED')
        self.assertEqual(gate['incident_held_notional'], '50')
        self.assertIs(gate['live_enabled'], False)
        self.assertFalse((self.t.state / 'account_request.json').exists())
        next(r for r in after['tables']['runs']if r['run_id']==self.t.record['run_id'])['status']='UNVERIFIED'
        after['tables']['runs']=sorted(after['tables']['runs'],key=P.post_bytes)
        self.assertEqual(after,before)
    def test_all_transaction_checkpoints_and_native_slot_still_refuse_unverified(self):
        for stage in ('reserve','begin_submit','revalidate','native_slot'):
            with self.subTest(stage=stage),self.assertRaises(ContractError):self.check(stage)
        self.assertEqual(self.captures,0)
    def test_raw_record_storage_type_change_refused(self):
        with sqlite3.connect(self.t.db)as c:c.execute('UPDATE runs SET record=CAST(record AS BLOB) WHERE run_id=?',(self.t.record['run_id'],))
        with self.assertRaisesRegex(P.SourceError,'source_warm_exact_original_row'):self.check()
    def test_full_root_unrelated_row_change_refused(self):
        self.check()
        before = self.original_preimage()
        for sql, key in (
            ("UPDATE account_gate_intents SET reason='CHANGED' WHERE intent_id=?", I.OLD_HELD),
            ("UPDATE account_gate_scope SET body='{}' WHERE scope=?", I.SCOPE),
        ):
            with sqlite3.connect(self.t.db) as c:
                self.assertEqual(c.execute(sql, (key,)).rowcount, 1)
                with self.assertRaisesRegex(P.SourceError, 'source_warm_full_root_preimage'):
                    self.t.contract.check(c, self.t.record, 'view')
                c.rollback()
            self.assertEqual(self.original_preimage(), before)
            self.check()
        with sqlite3.connect(self.t.db)as c:c.execute("INSERT INTO order_events VALUES('unrelated','{}')")
        with self.assertRaisesRegex(P.SourceError,'source_warm_full_root_preimage'):self.check()
    def test_target_root_event_refused_even_when_reference_lie_rehashed(self):
        with sqlite3.connect(self.t.db)as c:
            c.execute('INSERT INTO order_events VALUES(?,?)',(self.t.record['run_id'],encoded({'run_id':self.t.record['run_id']})))
            self.t.provider.warm_ref['root_logical_sha256']=P.sha(P.post_bytes(P.dump_connection(c)))
        with self.assertRaisesRegex(P.SourceError,'source_warm_no_target_root_execution'):self.check()
    def test_cancel_terminal_only_is_not_zero_execution(self):
        with sqlite3.connect(self.t.state/'entry_attempts.sqlite3')as c:c.execute("INSERT INTO account_native_cancel_terminal VALUES('dry_run_x','x','{}')")
        with self.assertRaisesRegex(P.SourceError,'source_warm_complete_empty_journals'):self.check()
    def test_unknown_target_table_or_KV_change_refused(self):
        with sqlite3.connect(self.t.state/'trades.dryrun.sqlite')as c:c.execute('CREATE TABLE KeyValueStore(id,value)');c.execute("INSERT INTO KeyValueStore VALUES(1,'changed')")
        with self.assertRaisesRegex(P.SourceError,'source_warm_exact_target_preimage'):self.check()
    def test_new_parent_fault_after_original_reference_refused(self):
        (self.t.control/'native_supervisor_fault.json').write_text('{}')
        with self.assertRaisesRegex(P.SourceError,'source_warm_no_new_parent_fault'):self.check()
    def test_request_file_without_sql_rejected(self):
        (self.t.state/'account_request.json').write_text('{}')
        with self.assertRaisesRegex(P.SourceError,'source_warm_no_pending_file_or_permit'):self.check()
    def test_existing_permit_file_rejected(self):
        (self.t.control/'account_permit.json').write_text('{}')
        with self.assertRaisesRegex(P.SourceError,'source_warm_no_pending_file_or_permit'):self.check()
    def test_open_gate_refused(self):
        self.write_gate(True)
        with self.assertRaisesRegex(P.SourceError,'source_warm_gate_closed'):self.check()
    def test_child_birth_change_refused(self):
        self.runtime['identity']['birth']+=1
        with self.assertRaisesRegex(P.SourceError,'source_warm_same_loaded_child'):self.check()
    def test_loaded_bytes_change_refused(self):
        self.runtime['identity']['loaded_sha256']='0'*64
        with self.assertRaisesRegex(P.SourceError,'source_warm_same_loaded_child'):self.check()
    def test_original_day26_guard_not_reset(self):
        self.t.now+=timedelta(days=1)
        with self.assertRaisesRegex(ContractError,'incident_no_day_reset'):self.check()
    def test_promotion_tail_failure_rolls_back_original_row(self):
        before=self.original_preimage();self.bad_tail=True
        with self.assertRaisesRegex(P.SourceError,'synthetic_same_child_lost'):self.promotion()
        self.assertEqual(self.original_preimage(),before)
    def test_promotion_interrupt_rolls_back(self):
        before=self.original_preimage();self.interrupt_tail=True
        with self.assertRaises(KeyboardInterrupt):self.promotion()
        self.assertEqual(self.original_preimage(),before)
    def test_promotion_extra_change_rolls_back(self):
        before=self.original_preimage()
        def modify(c):c.execute("UPDATE account_gate_scope SET policy_hash='bad'")
        with self.assertRaisesRegex(P.SourceError,'source_warm_full_root_preimage'):self.promotion(modify=modify)
        self.assertEqual(self.original_preimage(),before)
    def test_promotion_caught_commit_attempt_is_poisoned(self):
        before=self.original_preimage()
        def modify(c):
            try:c.commit()
            except sqlite3.DatabaseError:pass
        with self.assertRaisesRegex(ContractError,'incident_warm_transaction_changed'):self.promotion(modify=modify)
        self.assertEqual(self.original_preimage(),before)
    def test_duplicate_promotion_not_accepted(self):
        self.promotion();self.assertEqual(self.status(),'RUNNING')
        with self.assertRaises(ContractError):self.promotion()
        self.assertEqual(self.status(),'RUNNING')
    def test_one_parent_never_repeats_health_promotion_after_second_failure(self):
        t=self.t;n=N.NativeSupervisor.__new__(N.NativeSupervisor);n.limits=F.native_limits()
        n.consumer=types.SimpleNamespace(directory=t.base,db=t.db,_authoritative=lambda r:t.record,
          connect=lambda:sqlite3.connect(t.db,factory=_ClosingConnection))
        n._inspect=Mock(return_value={'ActiveState':'active'});n._verify_unit=Mock();n.plan=Mock(return_value={})
        n.start_or_resume=Mock(side_effect=AssertionError('NO_START'));calls=[]
        def observe(record):
            if calls:self.status('UNVERIFIED')  # separate synthetic later failure
            self.check();n._warm_health_pending=t.contract;calls.append(1)
            return {'native_snapshot':{},'control':{'reconciliation':'PASS'}}
        n.observe_once=observe
        class TwoTicks:
            count=0
            def is_set(self):return self.count>=2
            def wait(self,seconds):self.count+=1
        with patch.object(I,'load_optional',return_value=t.contract):n.serve(t.record,TwoTicks(),local_preflight={'synthetic':'EXPIRED'})
        n.start_or_resume.assert_not_called();self.assertEqual(len(calls),2);self.assertEqual(self.status(),'UNVERIFIED')
        self.assertEqual(json.loads((t.control/'native_supervisor_fault.json').read_bytes())['reason'],'native_warm_health_attempt_already_used')

    def test_missing_child_never_calls_start_or_cold_preflight(self):
        t=self.t;n=N.NativeSupervisor.__new__(N.NativeSupervisor);n.limits=F.native_limits()
        n.consumer=types.SimpleNamespace(directory=t.base,db=t.db,_authoritative=lambda r:t.record,
          connect=lambda:sqlite3.connect(t.db,factory=_ClosingConnection))
        n._inspect=Mock(return_value=None);n.start_or_resume=Mock(side_effect=AssertionError('NO_START'))
        n._preflight=Mock(side_effect=AssertionError('NO_COLD'))
        n.observe_once=Mock(side_effect=AssertionError('NO_MISSING_CHILD_OBSERVE'))
        with patch.object(I,'load_optional',return_value=t.contract):n.serve(t.record,F.OneTick(),local_preflight={'synthetic':'EXPIRED_NO_AUTHORITY'})
        n.start_or_resume.assert_not_called();n._preflight.assert_not_called();n.observe_once.assert_not_called()
        self.assertEqual(self.status(),'UNVERIFIED')
    def test_v2_missing_reference_or_alias_execution_identity_rejected(self):
        for change in ({'execution_source_commit':'f'*40},{'effective_source_commit':I.EXECUTION_SOURCE},{'warm_health_reference':None}):
            with self.subTest(change=change),patch.object(I,'BASELINE_SHA',self.t.doc['baseline_sha256']),self.assertRaises((ContractError,TypeError)):
                I.IncidentContract(self.t.raw,{**self.t.doc,**change},self.t.provider,clock=self.t.clock)


class DualSourceBytes(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name).resolve()
        self.execution=self.base/P.EXECUTION_SOURCE;self.execution.mkdir();self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(P,'RELEASES',self.base))
        self.stack.enter_context(patch.object(P,'root_tree',side_effect=lambda p:self.assertEqual(Path(p).resolve(strict=True),Path(p))))
        protected=P.protected
        self.stack.enter_context(patch.object(P,'protected',side_effect=lambda p,cap=50000,**kw:protected(p,cap,**{**kw,'owner':os.getuid()})))
        # SYNTHETIC27: tiny nonexecutable byte fixtures, never Root originals.
        # Full real execution27 custody remains a separate local/Root audit.
        self.assertEqual(len(P.SOURCE_MEMBERS),27)
        allowed=frozenset((
          'executor/account_gate_v1.py','executor/account_native_root.py',
          'executor/keyless_test_incident_v1.py',
          'executor/keyless_test_incident_root_source_v1.py',
          'executor/freqtrade_native_supervisor.py'))
        self.assertEqual(len(allowed),5);self.assertTrue(allowed<=P.SOURCE_MEMBERS)
        execution_bytes={name:('SYNTHETIC27_NONEXECUTABLE_EXECUTION|'+name+'\n').encode('ascii')
                         for name in sorted(P.SOURCE_MEMBERS)}
        self.files={name:{'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
                    for name,raw in execution_bytes.items()}
        manifest=(json.dumps({'fixture':'SYNTHETIC27_NOT_ROOT_SOURCE',
          'target_source_commit_label':P.EXECUTION_SOURCE,'files':self.files},
          sort_keys=True,separators=(',',':'))+'\n').encode('ascii')
        self.stack.enter_context(patch.object(P,'EXECUTION_MANIFEST',
          {'bytes':len(manifest),'sha256':hashlib.sha256(manifest).hexdigest()}))
        self.execution.joinpath('SOURCE_MANIFEST.json').write_bytes(manifest)
        self.controller={}
        for name,raw in execution_bytes.items():
            dest=self.execution/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
            controller_raw=(('SYNTHETIC27_NONEXECUTABLE_CONTROLLER|'+name+'\n').encode('ascii')
                            if name in allowed else raw)
            self.controller[name]={'bytes':len(controller_raw),
                                   'sha256':hashlib.sha256(controller_raw).hexdigest()}
        self.assertEqual({name for name in self.files if self.controller[name]!=self.files[name]},allowed)
        self.provider=P.RootProvider.__new__(P.RootProvider);self.provider.warm=True;self.provider.doc={'effective_source_commit':'e'*40}
    def test_both_execution89_and_controller_pins_allow_only_five_guard_deltas(self):
        self.provider._verify_execution_release(self.controller)
        self.assertEqual(set(self.controller),P.SOURCE_MEMBERS)
    def test_execution_file_byte_change_refused(self):
        p=self.execution/'executor/freqtrade_bootstrap.py';p.write_bytes(p.read_bytes()+b'\n')
        with self.assertRaisesRegex(P.SourceError,'source_pin'):self.provider._verify_execution_release(self.controller)
    def test_execution_manifest_whole_byte_change_refused(self):
        p=self.execution/'SOURCE_MANIFEST.json';p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(P.SourceError,'source_pin'):self.provider._verify_execution_release(self.controller)
    def test_controller_changed_worker_client_refused(self):
        self.controller['executor/account_native_client.py']['sha256']='0'*64
        with self.assertRaisesRegex(P.SourceError,'source_warm_unchanged_execution_dependencies'):self.provider._verify_execution_release(self.controller)
    def test_controller_cannot_claim_execution89_identity(self):
        self.provider.doc['effective_source_commit']=P.EXECUTION_SOURCE
        with self.assertRaisesRegex(P.SourceError,'source_warm_distinct_controller'):self.provider._verify_execution_release(self.controller)
    def test_symlink_execution_source_refused(self):
        p=self.execution/'executor/freqtrade_bootstrap.py';p.unlink();p.symlink_to(self.execution/'executor/account_native_client.py')
        with self.assertRaisesRegex(P.SourceError,'source_physical'):self.provider._verify_execution_release(self.controller)

class ParentLiveResource(unittest.TestCase):
    def setUp(self):
        from dataclasses import make_dataclass
        L=make_dataclass('SyntheticLimits',['memory_bytes','cpu_millis','pids','state_bytes'])
        self.supervisor=N.NativeSupervisor(None,L(768*1024**2,500,64,128*1024**2))
        self.p=P.RootProvider.__new__(P.RootProvider);self.p.N=N;self.p.consumer=None
        self.cap=128*1024**2;self.quota=25000;self.period=100000;self.fail=0;self.swap=self.cap;self.pids=32;self.available=12*1024**3
        self.row={'ActiveState':'active','MainPID':str(os.getpid()),'ControlPID':'0','Restart':'no','NoNewPrivileges':'yes'}
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(P,'_unit',side_effect=lambda name:self.row))
        self.stack.enter_context(patch.object(N,'_host_memory',side_effect=lambda:(16*1024**3,self.available)))
        self.stack.enter_context(patch.object(P.os,'statvfs',return_value=types.SimpleNamespace(f_bavail=128*1024**2,f_frsize=1)))
        original=Path.read_text
        def read(path,*a,**kw):
            p=str(path);unit='/system.slice/qf-native-supervisor.service'
            if p==f'/proc/{os.getpid()}/cgroup':return '\n'.join(f'{i}:{k}:{unit}'for i,k in enumerate(['memory','cpu','pids'],1))
            if p=='/proc/meminfo':return 'SwapTotal: 0 kB\n'
            numbers={'memory.limit_in_bytes':self.cap,'memory.memsw.limit_in_bytes':self.swap,'memory.failcnt':self.fail,
              'pids.max':self.pids,'cpu.cfs_quota_us':self.quota,'cpu.cfs_period_us':self.period}
            if p.startswith('/sys/fs/cgroup/') and path.name in numbers:return str(numbers[path.name])
            return original(path,*a,**kw)
        self.stack.enter_context(patch.object(Path,'read_text',read))
    def test_original_cgroup_plus_finite_parent_limits_and_reserve_pass(self):self.p.warm_parent(self.supervisor)
    def test_host_memory_under_quarter_refused(self):
        self.available=4*1024**3-1
        with self.assertRaisesRegex(P.SourceError,'source_warm_capacity_reserve'):self.p.warm_parent(self.supervisor)
    def test_unlimited_cpu_refused(self):
        self.quota=-1
        with self.assertRaises((P.SourceError,ContractError)):self.p.warm_parent(self.supervisor)
    def test_swap_or_previous_failure_refused(self):
        for attr,value in [('swap',self.cap+1),('fail',1)]:
            before=getattr(self,attr);setattr(self,attr,value)
            with self.subTest(attr=attr),self.assertRaises((P.SourceError,ContractError)):self.p.warm_parent(self.supervisor)
            setattr(self,attr,before)
    def test_another_parent_pid_refused(self):
        self.row['MainPID']='123'
        with self.assertRaisesRegex(P.SourceError,'source_warm_original_parent'):self.p.warm_parent(self.supervisor)

# Suppress inherited StartingView tests explicitly without deleting their source.
def load_tests(loader,tests,pattern):
    warm=unittest.TestSuite(WarmHealth(name)for name in sorted(WarmHealth.__dict__)if name.startswith('test_'))
    warm.addTests(loader.loadTestsFromTestCase(DualSourceBytes));warm.addTests(loader.loadTestsFromTestCase(ParentLiveResource))
    return warm

if __name__=='__main__':unittest.main(verbosity=2)
