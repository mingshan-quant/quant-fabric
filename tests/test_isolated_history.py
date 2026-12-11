"""Synthetic private SQLite/proc fixtures; no Root, network, services, keys or W writes."""
import ast, contextlib, copy, hashlib, importlib.util, json, os, sqlite3, sys, tempfile, unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
HERE=Path(__file__).resolve().parents[1]
WORKTREE=HERE if (HERE/'executor').is_dir() else Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/takeover-20261016/mandate-r19-20261020-r1/local-producer-hub-executor-worktree")
sys.dont_write_bytecode=True
sys.path.insert(0,str(WORKTREE))
import executor
executor.__path__.insert(0,str(HERE/'source/executor'))
from executor import account_native_root as A
from executor import freqtrade_native_supervisor as N
from executor import keyless_test_incident_root_source_v1 as P
from executor import keyless_test_incident_v1 as I
from executor.account_gate_v1 import AccountGate,POLICY,encoded,digest
from producer.contract_v1 import ContractError
REAL_REFERENCE=A._isolated_reference
REAL_KERNEL=A._isolated_kernel
REAL_INACTIVE=P.inactive_fresh_guard
NOW=datetime(2026,10,28,0,0,0,tzinfo=timezone.utc)
PAIR='ETH/USDT:USDT'
def sha(b):return hashlib.sha256(b).hexdigest()
def pin(b):return {'bytes':len(b),'sha256':sha(b)}
def record(package,account='isolated-test'):
    rid='dry-'+sha((package+':freqtrade2026.9:v1').encode())[:32]
    cfg=dict(schema_version=1,environment='TEST',exchange='binance',account_id=account,
      source_commit='a'*40,signal_ttl_seconds=60,legacy_run_ids=[],run_id=rid,package_sha256=package,
      max_order_notional='50',leverage='1',adapter_status='TEST_NATIVE_SHARED_BRIDGE_V2',
      live_enabled=False,entry_mode='STRATEGY')
    return dict(run_id=rid,package_sha256=package,strategy_class='Synthetic',pairs=[PAIR],
      expires_at='2030-01-01T00:00:00Z',mode='DRYRUN',leverage_max=1,account_execution_role='ORIGINAL_STRATEGY',
      account_gate_scope=cfg,account_gate_config_sha256=digest(cfg))
def row(rec,status):
    return dict(digest=rec['package_sha256'],run_id=rec['run_id'],status=status,
      prepared_at='2026-10-27T00:00:00Z',record=encoded(rec).encode())
class Consumer:
    def __init__(self,path):self.directory=path;self.db=path/'consumer.sqlite3'
    def connect(self):return sqlite3.connect(self.db)
    def _authoritative(self,r):
        with self.connect() as c:q=c.execute('SELECT record FROM runs WHERE digest=?',(r['package_sha256'],)).fetchone()
        assert json.loads(q[0])==r
        return r
class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=HERE);self.root=Path(self.temp.name)
        self.c=Consumer(self.root);self.record=record('f'*64)
        with self.c.connect() as c:
            c.executescript('''
CREATE TABLE runs(digest TEXT PRIMARY KEY,run_id TEXT UNIQUE NOT NULL,status TEXT NOT NULL,prepared_at TEXT NOT NULL,record BLOB NOT NULL);
CREATE TABLE order_events(event_id TEXT PRIMARY KEY,run_id TEXT NOT NULL,body BLOB NOT NULL);
CREATE TABLE account_gate_scope(scope TEXT PRIMARY KEY,policy_hash TEXT NOT NULL,body TEXT NOT NULL);
CREATE TABLE account_gate_intents(scope TEXT,intent_id TEXT,body TEXT NOT NULL,state TEXT NOT NULL,reason TEXT NOT NULL,order_id TEXT,receipt TEXT,client_order_id TEXT NOT NULL,strategy_id TEXT NOT NULL,signal_id TEXT NOT NULL,PRIMARY KEY(scope,intent_id),UNIQUE(scope,client_order_id),UNIQUE(scope,strategy_id,signal_id));
CREATE UNIQUE INDEX account_gate_order_identity ON account_gate_intents(scope,order_id);
CREATE INDEX account_gate_held ON account_gate_intents(scope,state);
''')
            self.old=[]
            for i in range(1,10):
                r=record(format(i,'x')*64,'qfthin-binance-test')
                if i in (1,2):r.pop('account_gate_scope');r.pop('account_gate_config_sha256')
                state='UNVERIFIED' if i in (6,8,9) else 'PREPARED' if i==7 else 'STOPPED'
                self.old.append(row(r,state))
            for r in self.old:c.execute('INSERT INTO runs VALUES(:digest,:run_id,:status,:prepared_at,:record)',r)
            oldbody=dict(observation=None,risk_day='2026-10-26',day_start_equity='499.39481583',
              peak_equity='500.0279288080',day_halt=False,drawdown_halt=False)
            c.execute('INSERT INTO account_gate_scope VALUES(?,?,?)',(P.SCOPE,digest(POLICY),encoded(oldbody)))
            body={'run_id':self.old[5]['run_id'],'package_sha256':self.old[5]['digest'],'scope':P.SCOPE,
              'notional':'50','leverage':'1','pair':PAIR,'intent_id':'old-held'}
            c.execute('INSERT INTO account_gate_intents VALUES(?,?,?,?,?,?,?,?,?,?)',
              (P.SCOPE,'old-held',encoded(body),'ORDER_KNOWN','PRESERVE','old-order',None,'old-client','Old','old-signal'))
        self.c.db.chmod(0o600)
        with self.c.connect() as c:logical=P.dump_connection(c)
        self.ref={'rows':sorted(logical['tables']['runs'],key=lambda r:r['digest']),
          'root_summary':A._isolated_logical_summary(logical),
          'target_prepared_at':'2026-10-27T00:00:00Z',
          'ownership':{r['run_id']:P.SCOPE for r in self.old[:2]},'databases':{}}
        for r in self.old:
            base=self.root/r['digest']/'state';base.mkdir(parents=True)
            (self.root/r['digest']/'control').mkdir()
            if r['status']=='PREPARED':continue
            for n in P.STATE_NAMES:
                raw=b'SYNTHETIC-STOPPED-DB-'+r['digest'].encode()+n.encode()
                (base/n).write_bytes(raw);(base/n).chmod(0o600)
                self.ref['databases'][r['run_id']+'/'+n]={'logical':pin(b'logical'),'files':{n:pin(raw)}}
        self.inp=self.root/self.record['package_sha256']/'input';self.inp.mkdir(parents=True)
        state=self.inp.parent/'state';state.mkdir();(self.inp.parent/'control').mkdir()
        (state/'trades.dryrun.sqlite').write_bytes(b'new-live-target')
        with self.c.connect() as c:c.execute('INSERT INTO runs VALUES(:digest,:run_id,:status,:prepared_at,:record)',row(self.record,'PREPARED'))
        self.patches=[patch.object(P,'BASE',self.root),patch.object(A,'_isolated_reference',return_value=self.ref),
          patch.object(A,'_isolated_kernel',return_value={9001}),patch.object(A,'_ISOLATED_UID',os.getuid()),
          patch.object(P,'inactive_reference',return_value={'synthetic':True}),
          patch.object(P,'inactive_fresh_guard',return_value=None)]
        # Stop via addCleanup (LIFO), not tearDown: tests that patch the same
        # attributes later with their own addCleanup must be undone first, or
        # they restore these fixture mocks into the module for later suites.
        for p in self.patches:p.start();self.addCleanup(p.stop)
        A._ISOLATED_FILES.clear()
    def tearDown(self):
        self.temp.cleanup()
    def old_dump(self):
        with self.c.connect() as c:
            schema=P._rows(c,'SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name')
            def rows(n):return P._rows(c,'SELECT * FROM "'+n+'" ORDER BY '+','.join(A._ISOLATED_TABLES[n]))
            return A._isolated_summary(schema,rows,self.record)
    def guard(self):
        with self.c.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            return A._isolated_history_guard(self.c,self.record,c,self.ref,stage='native_slot',uid=os.getuid())
    def event(self,**changes):
        body=dict(package_sha256=self.record['package_sha256'],run_id=self.record['run_id'],
          strategy_class='Synthetic',pair=PAIR,order_id='new-order',trade_id=1,status='open',
          signal_at='2026-10-28T00:00:00Z',order_at='2026-10-28T00:00:00Z',snapshot_sha256='b'*64,mode='DRYRUN')
        body.update(changes);return dict(event_id=sha(P.canonical(body)),run_id=self.record['run_id'],body=P.canonical(body))
class GuardTests(Fixture):
    def test_complete_stopped_facts_other_scope_pass_no_old_change(self):
        before=self.old_dump();self.guard();self.assertEqual(self.old_dump(),before)
    def test_original_inactive_guard_checked_twice_in_same_transaction(self):
        seen=[]
        def check(ref,c):
            self.assertTrue(c.in_transaction);seen.append((ref,c))
        with patch.object(P,'inactive_fresh_guard',side_effect=check):self.guard()
        self.assertEqual(len(seen),2);self.assertIs(seen[0][1],seen[1][1])
    def test_inactive_tail_change_refuses_after_kernel(self):
        with patch.object(P,'inactive_fresh_guard',side_effect=[None,ContractError('inactive_tail_changed')]):
            with self.assertRaisesRegex(ContractError,'inactive_tail_changed'):self.guard()
    def test_real_inactive_guard_rejects_new_sdk_file_even_when_quiet(self):
        old=self.old[6];base=self.root/old['digest']
        ref={'row':P._inactive_typed_row(old),'paths':{str(p.relative_to(base)):{} for p in base.rglob('*')},
          'source_at':'2026-10-27T00:00:00Z'}
        (base/'state'/'entry_attempts.sqlite3').write_bytes(b'unexpected-new-sdk-db')
        with patch.object(P,'inactive_reference',return_value=ref),patch.object(P,'inactive_fresh_guard',side_effect=REAL_INACTIVE),\
          patch.object(P,'INACTIVE_REFERENCE_PIN',pin(P.post_bytes(ref))),patch.object(P.os,'geteuid',return_value=0),\
          patch.object(P,'INACTIVE_RUN',old['run_id']),patch.object(P,'INACTIVE_PACKAGE',old['digest']),\
          patch.object(P,'now',return_value=NOW),patch.object(P,'root_tree',return_value=None):
            with self.assertRaisesRegex(P.SourceError,'source_inactive_paths_changed'):self.guard()
    def test_unknown_run_refused(self):
        with self.c.connect() as c:c.execute('INSERT INTO runs VALUES(:digest,:run_id,:status,:prepared_at,:record)',row(record('e'*64),'UNVERIFIED'))
        with self.assertRaisesRegex(ContractError,'old_root_projection|unknown_run'):self.guard()
    def test_changed_old_record_status_and_held_refused(self):
        for sql in ["UPDATE runs SET status='STOPPED' WHERE digest='"+self.old[5]['digest']+"'",
                    "UPDATE account_gate_intents SET state='SETTLED'",
                    "UPDATE account_gate_scope SET body='{}'"]:
            with self.c.connect() as c:
                c.execute('BEGIN');c.execute(sql)
                with self.assertRaises(ContractError):A._isolated_stream_root(c,self.record,self.ref)
                c.rollback()
    def test_missing_or_changed_stopped_file_refused(self):
        path=self.root/self.old[0]['digest']/'state'/P.STATE_NAMES[0];path.write_bytes(b'changed')
        with self.assertRaisesRegex(ContractError,'stopped_file'):self.guard()
    def test_live_mutable_target_not_in_cache(self):
        self.guard();keys=list(A._ISOLATED_FILES)
        self.assertFalse(any(self.record['package_sha256'] in k[0] or k[0]==str(self.c.db) for k in keys))
    def test_cache_invalidates_after_same_size_edit(self):
        self.guard();path=self.root/self.old[0]['digest']/'state'/P.STATE_NAMES[0]
        raw=path.read_bytes();path.write_bytes(bytes([raw[0]^1])+raw[1:])
        with self.assertRaisesRegex(ContractError,'stopped_file_changed'):self.guard()
    def test_replacement_same_bytes_requires_rehash(self):
        self.guard();path=self.root/self.old[0]['digest']/'state'/P.STATE_NAMES[0];raw=path.read_bytes()
        path.unlink();path.write_bytes(raw);path.chmod(0o600);self.guard()
    def test_empty_sidecar_exact_pin_supported_and_new_sidecar_refused(self):
        key=next(iter(self.ref['databases']));rid,n=key.split('/')
        path=self.root/next(x['digest'] for x in self.old if x['run_id']==rid)/'state'/(n+'-wal')
        path.write_bytes(b'');path.chmod(0o600)
        with self.assertRaisesRegex(ContractError,'sidecar_changed'):self.guard()
        self.ref['databases'][key]['files'][n+'-wal']=pin(b'');self.guard()
    def test_unknown_new_event_not_filtered(self):
        e=self.event();e['run_id']=self.old[0]['run_id']
        with self.c.connect() as c:c.execute('INSERT INTO order_events VALUES(:event_id,:run_id,:body)',e)
        with self.assertRaisesRegex(ContractError,'event_identity'):self.guard()
    def test_false_event_digest_refused(self):
        e=self.event();e['event_id']='0'*64
        with self.c.connect() as c:c.execute('INSERT INTO order_events VALUES(:event_id,:run_id,:body)',e)
        with self.assertRaisesRegex(ContractError,'event_identity'):self.guard()
    def test_complete_new_event_permitted_old_projection_unchanged(self):
        e=self.event()
        with self.c.connect() as c:c.execute('INSERT INTO order_events VALUES(:event_id,:run_id,:body)',e)
        self.guard();self.assertEqual(self.old_dump(),self.ref['root_summary'])
    def test_new_event_wrong_strategy_pair_and_mode_refused(self):
        for fields in ({'strategy_class':'Old'},{'pair':'BNB/USDT:USDT'},{'mode':'LIVE'}):
            with self.assertRaises(ContractError):A._isolated_new_delta('order_events',self.event(**fields),self.record)
    def test_new_intent_cross_scope_cannot_be_hidden(self):
        body=dict(intent_id='new',client_order_id='qf-new',signal_id='sig-new',signal_at='2026-10-28T00:00:00Z',
          run_id=self.record['run_id'],package_sha256=self.record['package_sha256'],execution_version='a'*40,
          strategy_id='Synthetic',pair=PAIR,notional='50',leverage='1',expires_at='2026-10-28T00:01:00Z',
          policy_sha256=digest(POLICY),scope=A._isolated_scope(self.record))
        row=dict(body=encoded(body),scope=P.SCOPE,intent_id='new',client_order_id='qf-new',strategy_id='Synthetic',signal_id='sig-new')
        with self.assertRaisesRegex(ContractError,'intent_identity'):A._isolated_new_delta('account_gate_intents',row,self.record)
    def test_schema_new_table_not_ignored(self):
        with self.c.connect() as c:c.execute('CREATE TABLE extra(value TEXT)')
        with self.assertRaisesRegex(ContractError,'root_schema'):self.guard()
    def test_original_row_bound_preserved(self):
        with self.c.connect() as c:
            c.executemany('INSERT INTO order_events VALUES(?,?,?)',[(f'old-{i:05}',self.old[0]['run_id'],b'{}') for i in range(8193)])
        with self.assertRaisesRegex(ContractError,'table_bound'):self.guard()
    def test_complete_json_bound_includes_schema_framing_and_newline(self):
        with self.c.connect() as c:schema=P._rows(c,'SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name')
        empty={'schema':schema,'tables':{n:[] for n in A._ISOLATED_TABLES}}
        base=len(P.post_bytes(empty));r={'event_id':'old','run_id':'old','body':''}
        n=16000000-base-len(P.canonical(r))
        r['body']='x'*n
        self.assertLess(len(P.canonical(r)),16000000)
        tables=lambda name:iter([r] if name=='order_events' else [])
        A._isolated_summary(schema,tables)
        r['body']+='x'
        self.assertEqual(base+len(P.canonical(r)),16000001)
        with self.assertRaisesRegex(ContractError,'logical_bound'):A._isolated_summary(schema,tables)
    def test_current_root_always_reread_after_cache_hit(self):
        self.guard()
        with self.c.connect() as c:c.execute("UPDATE account_gate_intents SET reason='changed'")
        with self.assertRaisesRegex(ContractError,'old_root_projection'):self.guard()
    def test_reference_removal_during_use_refused(self):
        with patch.object(A,'_isolated_reference',return_value=None):
            with self.assertRaisesRegex(ContractError,'reference_changed'):self.guard()
    def test_kernel_failure_refuses_even_with_complete_ledger(self):
        with patch.object(A,'_isolated_kernel',side_effect=ContractError('isolated_old_unit_live_or_unknown')):
            with self.assertRaisesRegex(ContractError,'old_unit_live'):self.guard()
    def test_stopped_file_mutated_during_kernel_check_refused_at_tail(self):
        path=self.root/self.old[0]['digest']/'state'/P.STATE_NAMES[0]
        def kernel(*args,**kwargs):
            path.write_bytes(path.read_bytes()+b'changed');return {9001}
        with patch.object(A,'_isolated_kernel',side_effect=kernel):
            with self.assertRaisesRegex(ContractError,'changed_at_tail'):self.guard()
    def test_reference_removed_during_kernel_check_refused_at_tail(self):
        def kernel(*args,**kwargs):
            A._isolated_reference.return_value=None;return {9001}
        with patch.object(A,'_isolated_kernel',side_effect=kernel):
            with self.assertRaisesRegex(ContractError,'reference_changed_at_tail'):self.guard()
    def test_partial_transaction_not_accepted(self):
        with self.c.connect() as c:
            with self.assertRaisesRegex(ContractError,'consistent_transaction'):A._isolated_stream_root(c,self.record,self.ref)
    def test_target_unverified_not_health_recovered(self):
        with self.c.connect() as c:c.execute("UPDATE runs SET status='UNVERIFIED' WHERE digest=?",(self.record['package_sha256'],))
        with self.assertRaisesRegex(ContractError,'new_run_binding'):self.guard()
    def test_distinct_account_and_empty_legacy_required(self):
        A._isolated_target(self.record,P.SCOPE)
        for change in ({'account_id':'qfthin-binance-test'},{'legacy_run_ids':[self.old[0]['run_id']]},{'live_enabled':True}):
            r=copy.deepcopy(self.record);r['account_gate_scope'].update(change)
            r['account_gate_config_sha256']=digest(r['account_gate_scope'])
            with self.assertRaises(ContractError):A._isolated_target(r,P.SCOPE)
class ScopeTests(Fixture):
    def adapter(self,history):
        x=A.NativeAccountRoot.__new__(A.NativeAccountRoot)
        x.consumer=self.c;x.record=self.record;x.cfg=self.record['account_gate_scope'];x.uid=os.getuid()
        x.owner=os.getuid();x.clock=lambda:NOW;x.incident=None;x.retired_history=history
        x.gate=AccountGate(self.c.db,environment='TEST',exchange='binance',account_id='isolated-test',
          policy=POLICY,clock=lambda:NOW)
        return x
    def test_default_still_refuses_unassigned_old_history(self):
        x=self.adapter(None)
        with self.assertRaisesRegex(ContractError,'unassigned_executed_run'):
            x.full_scope({},None,lambda _: {})
    def test_new_scope_uses_only_new_snapshot_and_preserves_old_HELD(self):
        x=self.adapter(self.ref);calls=[]
        snap=dict(source='native_freqtrade_sqlite_readonly',snapshot_sha256='c'*64,trades=[],orders=[])
        quote={PAIR:{'mark':'2400','observed_at':'2026-10-28T00:00:00Z','raw_sha256':'b'*64}}
        obs,account,bundle=x.full_scope(snap,None,lambda _:quote,collector=lambda *a:calls.append(a),quotes=quote)
        self.assertEqual(set(bundle),{self.record['run_id']});self.assertEqual(calls,[])
        self.assertEqual(account['risk_day'],'2026-10-28');self.assertEqual(account['day_start_equity'],'500')
        self.assertEqual(self.old_dump(),self.ref['root_summary'])
        with self.c.connect() as c:self.assertEqual(c.execute('SELECT state FROM account_gate_intents WHERE scope=?',(P.SCOPE,)).fetchall(),[('ORDER_KNOWN',)])
    def test_missing_ownership_does_not_disown_old_history(self):
        ref=copy.deepcopy(self.ref);ref['ownership']={}
        x=self.adapter(ref)
        with patch.object(A,'_isolated_reference',return_value=ref):
            with self.assertRaisesRegex(ContractError,'unassigned_executed_run'):
                x.full_scope({},None,lambda _: {})
class NativeTests(Fixture):
    def supervisor(self):
        n=N.NativeSupervisor.__new__(N.NativeSupervisor);n.consumer=self.c
        # __new__ skips __init__: keep its defaults (no maintenance generation, no net worker).
        n.maintenance=None;n.maintenance_schema=N.LIVE_MAINTENANCE_SCHEMA;n.net_worker=None
        n.limits=SimpleNamespace(uid=os.getuid(),memory_bytes=256*1024**2,state_bytes=32*1024**2,release_root=str(WORKTREE),
          collector_source_sha256=sha(b'bootstrap'))
        self.started=[];self.active=False
        n.plan=lambda _:dict(unit='qf-native-'+self.record['run_id']+'.service',argv=['SYNTHETIC_START'],plan_sha256='a'*64)
        n._preflight=lambda *a:None;n._firewall=lambda:None;n._quota=lambda *_:None
        n._inspect=lambda _: {'ActiveState':'active'} if self.active else None
        def command(argv):self.started.append(argv);self.active=True;return SimpleNamespace(returncode=0)
        n._command=command;n._verify_unit=lambda *_:{'same':'unit'}
        return n
    def run_native(self,n):
        with patch.object(I,'load_optional',return_value=None),patch.object(N,'_host_memory',return_value=(4*1024**3,3*1024**3)),\
             patch.object(N,'_read',side_effect=lambda p,*a,**k: p.read_bytes() if p.name=='native_isolated_start_attempt.json' else b'bootstrap'),patch.object(N.os,'fchown'):
            return n.start_or_resume(self.record,local_preflight={'synthetic':'test seam only'})
    def test_complete_guard_starts_once_then_restart_adopts_same_unit(self):
        n=self.supervisor();self.run_native(n);self.assertEqual(len(self.started),1)
        self.run_native(n);self.assertEqual(len(self.started),1)
        with self.c.connect() as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(self.record['package_sha256'],)).fetchone(),('STARTING',))
        self.assertEqual(self.old_dump(),self.ref['root_summary'])
    def test_default_no_reference_keeps_old_single_slot_refusal(self):
        n=self.supervisor()
        with patch.object(A,'_isolated_reference',return_value=None):
            with self.assertRaisesRegex(ContractError,'single_bot_slot_occupied'):self.run_native(n)
        self.assertEqual(self.started,[])
    def test_old_root_changed_refuses_before_any_launch(self):
        n=self.supervisor()
        with self.c.connect() as c:c.execute("UPDATE account_gate_intents SET state='UNKNOWN'")
        with self.assertRaises(ContractError):self.run_native(n)
        self.assertEqual(self.started,[])
    def test_interruption_after_start_rolls_back_status_no_second_launch(self):
        n=self.supervisor();n._verify_unit=lambda *_:(_ for _ in ()).throw(KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):self.run_native(n)
        with self.c.connect() as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(self.record['package_sha256'],)).fetchone(),('PREPARED',))
        self.assertEqual(len(self.started),1)
        n._verify_unit=lambda *_:{'same':'unit'};self.run_native(n);self.assertEqual(len(self.started),1)
    def test_unknown_start_result_does_not_mint_starting(self):
        n=self.supervisor()
        def unknown(argv):self.started.append(argv);self.active=True;raise TimeoutError('UNKNOWN')
        n._command=unknown
        with self.assertRaises(TimeoutError):self.run_native(n)
        with self.c.connect() as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(self.record['package_sha256'],)).fetchone(),('PREPARED',))
        self.run_native(n);self.assertEqual(len(self.started),1)
    def test_unknown_send_without_unit_is_never_reissued_after_restart(self):
        n=self.supervisor()
        def unknown(argv):self.started.append(argv);raise TimeoutError('UNKNOWN')
        n._command=unknown
        with self.assertRaises(TimeoutError):self.run_native(n)
        with self.assertRaisesRegex(ContractError,'start_attempt_status_only'):self.run_native(n)
        self.assertEqual(len(self.started),1)
    def test_disappeared_child_does_not_restart_from_existing_attempt(self):
        n=self.supervisor();self.run_native(n);self.active=False
        with self.assertRaisesRegex(ContractError,'start_attempt_status_only'):self.run_native(n)
        self.assertEqual(len(self.started),1)
    def test_same_unit_without_exact_attempt_not_adopted(self):
        n=self.supervisor();self.active=True
        with self.assertRaises(FileNotFoundError):self.run_native(n)
        self.assertEqual(self.started,[])
    def test_expired_cold_proof_precedes_reference_and_launch(self):
        n=self.supervisor();n._preflight=lambda *_:(_ for _ in ()).throw(ContractError('native_independent_effective_preflight_required'))
        with self.assertRaisesRegex(ContractError,'preflight_required'):self.run_native(n)
        self.assertEqual(self.started,[])
        self.assertFalse((self.inp.parent/'control/native_isolated_start_attempt.json').exists())
    def proof_expiry_case(self,expire_call):
        n=self.supervisor();plan=n.plan(self.record)
        plan['network_mode']='IPTABLES_OWNER_UID_FROZEN_HOSTS';n.plan=lambda _:plan
        proof=dict(schema='native_freqtrade_preflight_v1',run_id=self.record['run_id'],
          plan_sha256=plan['plan_sha256'],uid=n.limits.uid,network_mode=plan['network_mode'],
          observed_at='2026-10-28T00:00:00Z',valid_until='2026-10-28T00:30:00Z',
          proofs={k:'a'*64 for k in N.PROOFS},network_negatives={k:'DENIED' for k in N.NEGATIVES},
          binance_public_https='TLS_VERIFIED_PUBLIC_DATA')
        n.limits.local_preflight_sha256=sha(N._json(proof));n._preflight=N.NativeSupervisor._preflight.__get__(n)
        calls=[]
        class Clock:
            @staticmethod
            def now(tz):
                calls.append(True);return NOW+timedelta(seconds=1801 if len(calls)>=expire_call else 1)
        with patch.object(I,'load_optional',return_value=None),patch.object(N,'_host_memory',return_value=(4*1024**3,3*1024**3)),\
             patch.object(N,'_read',side_effect=lambda p,*a,**k:p.read_bytes() if p.name=='native_isolated_start_attempt.json' else b'bootstrap'),\
             patch.object(N.os,'fchown'),patch.object(N,'datetime',Clock):
            with self.assertRaisesRegex(ContractError,'preflight_required'):
                n.start_or_resume(self.record,local_preflight=proof)
        self.assertEqual(self.started,[])
        return (self.inp.parent/'control/native_isolated_start_attempt.json').exists()
    def test_real_cold_proof_expires_waiting_for_lock_no_attempt(self):
        self.assertFalse(self.proof_expiry_case(2))
    def test_real_cold_proof_expires_after_durable_attempt_no_send(self):
        self.assertTrue(self.proof_expiry_case(3))
    def test_tail_kernel_change_rolls_back_starting(self):
        n=self.supervisor();calls=[]
        def kernel(ref,rec,stage,uid):
            calls.append(stage)
            if calls==['native_slot','native_slot','after_start','after_start']:raise ContractError('tail_changed')
            return {9001}
        with patch.object(A,'_isolated_kernel',side_effect=kernel):
            with self.assertRaisesRegex(ContractError,'tail_changed'):self.run_native(n)
        with self.c.connect() as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(self.record['package_sha256'],)).fetchone(),('PREPARED',))
        self.assertEqual(self.old_dump(),self.ref['root_summary'])



class LoaderTests(Fixture):
    def loader(self):
        """Physical files are local-owned; Root ownership and anchored baselines are test seams."""
        stack=contextlib.ExitStack()
        control=self.root/'control';control.mkdir(exist_ok=True);control.chmod(0o700)
        rows=copy.deepcopy(self.ref['rows']);parsed=[P._json_sql(r['record']) for r in rows]
        hids=[r['run_id'] for r in rows[:6]];old=parsed[5]
        old['account_gate_scope']['legacy_run_ids']=hids[:5]
        old['daily_support_sha256']={'synthetic':'c'*64}
        profile={k:old['account_gate_scope'][k] for k in ('environment','exchange','account_id','source_commit','signal_ttl_seconds','legacy_run_ids')}
        profile.update(daily_diagnostic=False,support_sha256=old['daily_support_sha256'])
        profile_raw=P.canonical(profile);old['native_profile_sha256']=sha(profile_raw)
        rows[5]['record']={'sqlite_blob_hex':P.canonical(old).hex()}
        baseline={'runs':{r['run_id']:{'run':{'record':P._json_sql(r['record']),
          'status':r['status'],'prepared_at':r['prepared_at']}} for r in rows[:6]}}
        original={'all_original_runs':[dict(run_id=r['run_id'],package_sha256=r['digest'],status=r['status'],
          prepared_at=r['prepared_at'],record_sha256=sha(bytes.fromhex(r['record']['sqlite_blob_hex']))) for r in rows[:6]],
          'history_databases':[dict(run_id=r['run_id'],source=str(self.root/r['digest']/'state'/name),
            logical_sha256=pin(b'logical')['sha256']) for r in rows[:6] for name in P.STATE_NAMES]}
        stopped={'row':rows[7],'pid_births':{'3062013':167102000},
          'databases':{n:pin(b'logical') for n in P.STATE_NAMES}}
        ref={**copy.deepcopy(self.ref), 'schema_version':1,'kind':A._ISOLATED_KIND,
          'baseline':{'bytes':214559,'sha256':P.BASELINE_SHA},'reference386':P.REFERENCE_PIN,
          'root573':{'bytes':8714890,'sha256':P.WARM_ROOT_LOGICAL_SHA},
          'ownership_profile':pin(profile_raw),'rows':rows,
          'ownership':{rid:P.SCOPE for rid in hids[:2]},'scope':P.SCOPE,'target_record':self.record,
          'financial_reconciliation':'UNVERIFIED','admission_authorized':False,'restore_authorized':False,'LIVE':False,
          'certificate':{'old380':{'reference':P.REFERENCE_PIN,'result_sha256':P.RESULT_SHA},
            'stopped098':P.STOPPED098_CERTIFICATE,'stopped7ef':{n:pin(b'original') for n in
              ('PRE.json','POST.json','RESULT.json','STOP_INTENT.json','SUBMITTED.json')}},
          'pid_births':{**{str(pid):birth for pid,birth in P.OLD_KERNEL},**stopped['pid_births'],
            '3063039':167162753,'3091492':169006111,'3090099':168926207}}
        replacements={'CONTROL':control,'OLD_RUN':hids[5],'OLD_PACKAGE':rows[5]['digest'],
          'STOPPED098_RUN':rows[7]['run_id'],'STOPPED098_PACKAGE':rows[7]['digest'],
          'STOPPED098_PREPARED':rows[7]['prepared_at'],
          'STOPPED098_RECORD_PIN':pin(bytes.fromhex(rows[7]['record']['sqlite_blob_hex'])),
          'WARM_RUN':rows[8]['run_id'],'WARM_PACKAGE':rows[8]['digest'],
          'WARM_TYPED_ROW_SHA':sha(P.canonical(rows[8])),
          'WARM_TARGET_LOGICAL_SHA':{n:pin(b'logical')['sha256'] for n in P.STATE_NAMES},
          'INACTIVE_RUN':rows[6]['run_id']}
        for k,v in replacements.items():stack.enter_context(patch.object(P,k,v))
        actual_protected=P.protected
        def protected(path,*args,**kwargs):
            kwargs['owner']=os.getuid();return actual_protected(path,*args,**kwargs)
        stack.enter_context(patch.object(P,'protected',side_effect=protected))
        stack.enter_context(patch.object(P,'root_tree',side_effect=lambda p:self.assertEqual(p,control)))
        stack.enter_context(patch.object(P,'read_original_baseline',return_value=P.canonical(baseline)))
        stack.enter_context(patch.object(P,'fixed_copy',return_value=P.canonical(original)))
        stack.enter_context(patch.object(P,'inactive_reference',return_value={'row':rows[6]}))
        stack.enter_context(patch.object(P,'stopped098_reference',return_value=stopped))
        stack.enter_context(patch.object(A.os,'geteuid',return_value=0))
        (control/A._ISOLATED_PROFILE_NAME).write_bytes(profile_raw);(control/A._ISOLATED_PROFILE_NAME).chmod(0o600)
        def save():
            raw=P.canonical(ref)+b'\n'
            (control/A._ISOLATED_NAME).write_bytes(raw);(control/A._ISOLATED_NAME).chmod(0o600)
            (control/A._ISOLATED_PIN_NAME).write_text(sha(raw)+'\n');(control/A._ISOLATED_PIN_NAME).chmod(0o600)
        save()
        self.addCleanup(stack.close)
        return ref,control,save
    def test_actual_reference_loader_and_missing_both_old_default(self):
        ref,control,_=self.loader()
        self.assertEqual(REAL_REFERENCE(self.c,self.record),ref)
        (control/A._ISOLATED_NAME).unlink();(control/A._ISOLATED_PIN_NAME).unlink()
        self.assertIsNone(REAL_REFERENCE(self.c,self.record))
    def test_boolean_schema_version_refused(self):
        ref,control,save=self.loader();ref['schema_version']=True;save()
        with self.assertRaisesRegex(ContractError,'fact_reference_schema'):REAL_REFERENCE(self.c,self.record)
    def test_partial_and_wrong_pin_refused(self):
        ref,control,save=self.loader()
        (control/A._ISOLATED_PIN_NAME).unlink()
        with self.assertRaisesRegex(ContractError,'partial_reference'):REAL_REFERENCE(self.c,self.record)
        save();(control/A._ISOLATED_PIN_NAME).write_text('0'*64+'\n')
        with self.assertRaisesRegex(ContractError,'reference_bytes'):REAL_REFERENCE(self.c,self.record)
    def test_complete_ownership_must_come_from_original_profile(self):
        ref,control,save=self.loader()
        ref['ownership']={};save()
        with self.assertRaisesRegex(ContractError,'ownership_reference'):REAL_REFERENCE(self.c,self.record)
    def test_original_profile_byte_change_refused(self):
        ref,control,save=self.loader()
        path=control/A._ISOLATED_PROFILE_NAME;path.write_bytes(path.read_bytes()+b'\n')
        with self.assertRaises(Exception):REAL_REFERENCE(self.c,self.record)
    def test_missing_stop_certificate_is_not_a_boolean_exception(self):
        ref,control,save=self.loader();ref['certificate']['stopped7ef'].pop('PRE.json');save()
        with self.assertRaisesRegex(ContractError,'complete_stop_provenance'):REAL_REFERENCE(self.c,self.record)
    def test_missing_old_parent_birth_refused(self):
        ref,control,save=self.loader();ref['pid_births'].pop('3091492');save()
        with self.assertRaisesRegex(ContractError,'complete_known_births'):REAL_REFERENCE(self.c,self.record)
    def test_missing_or_relabelled_old_database_refused(self):
        ref,control,save=self.loader();key=next(iter(ref['databases']));ref['databases'].pop(key);save()
        with self.assertRaisesRegex(ContractError,'complete16'):REAL_REFERENCE(self.c,self.record)
    def test_changed_old7ef_row_not_accepted_as_history(self):
        ref,control,save=self.loader();ref['rows'][8]['status']='STOPPED';save()
        with self.assertRaisesRegex(ContractError,'original_7ef'):REAL_REFERENCE(self.c,self.record)
    def test_unsealed_admission_or_future_field_refused(self):
        ref,control,save=self.loader();ref['admission_authorized']=True;save()
        with self.assertRaisesRegex(ContractError,'fact_reference_schema'):REAL_REFERENCE(self.c,self.record)
        ref['admission_authorized']=False;ref['signal_at']='2030-01-01T00:00:00Z';save()
        with self.assertRaisesRegex(ContractError,'fact_reference_schema'):REAL_REFERENCE(self.c,self.record)

    def test_precise_new_reference_pin_is_only_forward_metadata(self):
      ref,_,save=self.loader();key=P.WARM_RUN+'/trades.dryrun.sqlite';ref['databases'][key]['logical']=A._ISOLATED_7EF_WALLET_PIN.copy();save()
      self.assertEqual(REAL_REFERENCE(self.c,self.record),ref);self.assertEqual(ref['financial_reconciliation'],'UNVERIFIED');self.assertFalse(ref['admission_authorized'])
    def test_wrong_new_reference_size_rejected(self):
      ref,_,save=self.loader();key=P.WARM_RUN+'/trades.dryrun.sqlite';ref['databases'][key]['logical']=dict(A._ISOLATED_7EF_WALLET_PIN,bytes=6908);save()
      with self.assertRaises(Exception):REAL_REFERENCE(self.c,self.record)
    def test_new_pin_cannot_cover098(self):
      ref,_,save=self.loader();key=P.STOPPED098_RUN+'/trades.dryrun.sqlite';ref['databases'][key]['logical']=A._ISOLATED_7EF_WALLET_PIN.copy();save()
      with self.assertRaises(Exception):REAL_REFERENCE(self.c,self.record)

class KernelTests(Fixture):
    def kernel(self,*,extra=None,unit_active=False,revived=False,child_missing=False):
        procs=self.root/'proc';procs.mkdir(exist_ok=True)
        def proc(pid,uid,cmd=b'freqtrade',group=b'/system.slice/current'):
            d=procs/str(pid);d.mkdir(exist_ok=True)
            (d/'cmdline').write_bytes(cmd);(d/'status').write_text('Uid:\t'+'\t'.join([str(uid)]*4)+'\n')
            (d/'cgroup').write_bytes(group)
        proc(9001,65532)
        if extra:proc(*extra)
        ref={**self.ref,'pid_births':{'3000':4000}}
        old_unit=dict(LoadState='not-found',ActiveState='active' if unit_active else 'inactive',MainPID='0',ControlPID='0')
        original_path=Path
        def paths(value):return procs if str(value)=='/proc' else original_path(value)
        def members(unit):return set() if child_missing or unit!='qf-native-'+self.record['run_id']+'.service' else {9001}
        def birth(pid):
            if revived:return 4000
            raise FileNotFoundError()
        with patch.object(A,'Path',side_effect=paths),patch.object(A,'_ISOLATED_UID',65532),\
             patch.object(P,'_unit',return_value=old_unit),patch.object(P,'_cgroup_members',side_effect=members),patch.object(P,'_birth',side_effect=birth):
            return REAL_KERNEL(ref,self.record,'view',65532)
    def test_real_inventory_function_accepts_only_new_child(self):
        self.assertEqual(self.kernel(),{9001})
    def test_old_unit_active_refuses_even_with_no_PID(self):
        with self.assertRaisesRegex(ContractError,'old_unit_live'):self.kernel(unit_active=True)
    def test_old_birth_reappearance_refused(self):
        with self.assertRaisesRegex(ContractError,'old_birth_live'):self.kernel(revived=True)
    def test_extra_UID_process_refused(self):
        with self.assertRaisesRegex(ContractError,'extra_UID_writer'):self.kernel(extra=(9002,65532))
    def test_extra_root_supervisor_refused(self):
        with self.assertRaisesRegex(ContractError,'extra_supervisor'):self.kernel(extra=(9002,0,b'python\0-m\0executor.freqtrade_native_supervisor'))
    def test_old_run_process_under_different_uid_refused(self):
        with self.assertRaisesRegex(ContractError,'old_process_reappeared'):self.kernel(extra=(9002,0,self.old[0]['digest'].encode()))
    def test_child_disappearance_refused(self):
        with self.assertRaisesRegex(ContractError,'current_child_missing'):self.kernel(child_missing=True)

class AccountStateTests(Fixture):
    adapter=ScopeTests.adapter
    def test_same_new_scope_unknown_still_blocks_next_intent_old_HELD_kept(self):
        x=self.adapter(self.ref)
        with self.c.connect() as c:c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.record['package_sha256'],))
        snap=dict(source='native_freqtrade_sqlite_readonly',snapshot_sha256='c'*64,trades=[],orders=[])
        quote={PAIR:{'mark':'2400','observed_at':'2026-10-28T00:00:00Z','raw_sha256':'b'*64}}
        x.full_scope(snap,None,lambda _:quote,quotes=quote)
        body=dict(intent_id='new',client_order_id='qf-new',signal_id='sig-new',signal_at='2026-10-28T00:00:00Z',
          run_id=self.record['run_id'],package_sha256=self.record['package_sha256'],execution_version='a'*40,
          strategy_id='Synthetic',pair=PAIR,notional='50',leverage='1')
        self.assertEqual(x.gate.reserve_intent(body)['state'],'RESERVED')
        x.gate.begin_submit('new');x.gate.unknown('new')
        body.update(intent_id='next',client_order_id='qf-next',signal_id='sig-next')
        result=x.gate.reserve_intent(body)
        self.assertEqual(result['state'],'WAIT');self.assertEqual(result['reason'],'EXECUTION_SLOT_FULL')
        with self.c.connect() as c:
            self.assertEqual(c.execute("SELECT state FROM account_gate_intents WHERE intent_id='new'").fetchone()[0],'UNKNOWN')
            self.assertIsNone(c.execute("SELECT state FROM account_gate_intents WHERE intent_id='next'").fetchone())
        self.assertEqual(self.old_dump(),self.ref['root_summary'])


CURRENT=json.loads((HERE/'tests/fixtures/r44_7ef_wallet_snapshot.json').read_bytes())
OLD={'schema':CURRENT['schema'],'tables':dict(CURRENT['tables'],wallet_history=[])}
class ForwardWalletSnapshotTests(unittest.TestCase):
 def test_actual643_reconstructs_exact_full_current(self):self.assertEqual(pin(P.post_bytes(CURRENT)),A._ISOLATED_7EF_WALLET_PIN)
 def test_actual643_projection_is_exact573_preimage(self):
  before={'schema':CURRENT['schema'],'tables':dict(CURRENT['tables'],wallet_history=[])}
  self.assertEqual(before,OLD);self.assertEqual(pin(P.post_bytes(before)),A._ISOLATED_7EF_OLD_TRADE_PIN)
 def test_original_empty_still_accepted(self):self.assertEqual(A._isolated_7ef_ledger_pin('trades.dryrun.sqlite',OLD),A._ISOLATED_7EF_OLD_TRADE_PIN)
 def test_exact_current_accepted_without_mutating(self):
  before=P.post_bytes(CURRENT);self.assertEqual(A._isolated_7ef_ledger_pin('trades.dryrun.sqlite',CURRENT),A._ISOLATED_7EF_WALLET_PIN);self.assertEqual(P.post_bytes(CURRENT),before)
 def test_wallet_each_field_change_rejected(self):
  for key,value in CURRENT['tables']['wallet_history'][0].items():
   v=copy.deepcopy(CURRENT);v['tables']['wallet_history'][0][key]='changed'
   with self.subTest(key=key),self.assertRaises(Exception):A._isolated_7ef_ledger_pin('trades.dryrun.sqlite',v)
 def test_float_to_integer_rejected_despite_python_equality(self):
  v=copy.deepcopy(CURRENT);v['tables']['wallet_history'][0]['balance']=500
  with self.assertRaises(Exception):A._isolated_7ef_ledger_pin('trades.dryrun.sqlite',v)
 def test_second_wallet_or_next_day_rejected(self):
  for typ in ('append','next_day'):
   v=copy.deepcopy(CURRENT)
   if typ=='append':v['tables']['wallet_history'].append(dict(v['tables']['wallet_history'][0],id=2))
   else:v['tables']['wallet_history'][0]['timestamp']='2026-10-28 00:00:00.000000'
   with self.assertRaises(Exception):A._isolated_7ef_ledger_pin('trades.dryrun.sqlite',v)
 def test_new_order_trade_lock_custom_rejected(self):
  for n in ('orders','trades','pairlocks','trade_custom_data'):
   v=copy.deepcopy(CURRENT);v['tables'][n]=[{'id':1}]
   with self.assertRaises(Exception):A._isolated_7ef_ledger_pin('trades.dryrun.sqlite',v)
 def test_schema_or_kv_change_rejected(self):
  for typ in ('schema','KV'):
   v=copy.deepcopy(CURRENT)
   if typ=='schema':v['schema'][0]['sql']+=' '
   else:v['tables']['KeyValueStore'][0]['datetime_value']='changed'
   with self.assertRaises(Exception):A._isolated_7ef_ledger_pin('trades.dryrun.sqlite',v)
 def test_unknown_table_or_db_rejected(self):
  v=copy.deepcopy(CURRENT);v['tables']['unknown']=[]
  with self.assertRaises(Exception):A._isolated_7ef_ledger_pin('trades.dryrun.sqlite',v)
  with self.assertRaises(Exception):A._isolated_7ef_ledger_pin('other.sqlite',CURRENT)
 def test_original_stop_comparison_correctly_refused(self):
  self.assertNotEqual(pin(P.post_bytes(CURRENT))['sha256'],P.WARM_TARGET_LOGICAL_SHA['trades.dryrun.sqlite'])
 def test_no_source_constant_rewrite(self):
  self.assertEqual(P.WARM_TARGET_LOGICAL_SHA['trades.dryrun.sqlite'],A._ISOLATED_7EF_OLD_TRADE_PIN['sha256'])

if __name__=='__main__':unittest.main()
