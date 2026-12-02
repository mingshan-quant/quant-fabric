"""Readonly flat waiting and one Owner dispatch; no live actuator or credentials."""
import ast
import shlex
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import fcntl
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
D=ROOT/'deploy/owner_r187'
KEYS=('status_open_trades','status_open_orders','local_open_trades',
      'local_open_orders','venue_positions','venue_open_orders','known_order_intents')
READY='BEFORE_POST_READONLY_PREFLIGHT_PASSED_NO_HOLD_NO_SIGN_NO_ADOPTION'
WAIT='BEFORE_POST_READONLY_WAIT_FLAT_NO_HOLD_NO_SIGN_NO_ADOPTION'


def load(name):
    spec=importlib.util.spec_from_file_location('flat_wait_'+name,D/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def response(count=0, **changes):
    return dict(state=WAIT if count else READY,financial_write=False,parent_stopped=False,
                wait_counts=dict.fromkeys(KEYS,count),**changes)


class LocalAndVenueExposure(unittest.TestCase):
    def setUp(self):
        from test_r187_component_cutover import ClosedHistoryBoundary
        c=self.c=ClosedHistoryBoundary('test_closed_history_is_accepted_and_retained_byte_for_byte')
        c.setUp();self.addCleanup(c.doCleanups);self.o=c.o;self.p=c.p
        self.p['oldbase']=self.c.base.resolve()

    def test_wait_reads_real_sqlite_known_exposure_but_strict_handoff_still_refuses(self):
        with sqlite3.connect(self.c.db)as db:
            db.execute('UPDATE trades SET is_open=1');db.execute('DELETE FROM orders WHERE id=2')
        before=[p.read_bytes()for p in(self.c.db,self.c.journal)]
        self.assertEqual(self.o.old_flat(self.p,allow_exposure=True)['open_trades'],1)
        with self.assertRaisesRegex(RuntimeError,'OLD_EXPOSURE_OR_UNKNOWN_ORDER_DEFER'):self.o.old_flat(self.p)
        self.assertEqual(before,[p.read_bytes()for p in(self.c.db,self.c.journal)])

    def test_unknown_order_or_pending_request_is_never_wait_flat(self):
        with sqlite3.connect(self.c.db)as db:db.execute("UPDATE orders SET status='unknown'")
        with self.assertRaisesRegex(RuntimeError,'UNKNOWN_ORDER'):self.o.old_flat(self.p,allow_exposure=True)
        with sqlite3.connect(self.c.db)as db:
            db.execute("UPDATE orders SET status='closed'");db.execute('UPDATE trades SET is_open=1')
            db.execute('DELETE FROM orders WHERE id=2')
        for table,col in(('account_native_requests','phase'),('live_wire_v1','state'),('daily_native_intents','state')):
            with self.subTest(table=table):
                with sqlite3.connect(self.c.journal)as db:db.execute('INSERT INTO '+table+' VALUES(?)',('UNKNOWN',))
                with self.assertRaisesRegex(RuntimeError,'PENDING_DEFER|UNSETTLED_DEFER'):
                    self.o.old_flat(self.p,allow_exposure=True)
                with sqlite3.connect(self.c.journal)as db:db.execute('DELETE FROM '+table+" WHERE "+col+"='UNKNOWN'")

    def test_known_open_order_must_have_consistent_nonterminal_status(self):
        snap=dict(trades=[dict(is_open=True)],orders=[dict(ft_is_open=True,status='open')])
        self.assertEqual(self.o.local_exposure(snap),dict(open_trades=1,open_orders=1))
        for flag,status in((False,'open'),(True,'unknown'),(True,'closed')):
            with self.subTest(flag=flag,status=status),self.assertRaisesRegex(RuntimeError,'UNKNOWN_ORDER'):
                self.o.local_exposure(dict(trades=[],orders=[dict(ft_is_open=flag,status=status)]))

    def test_venue_permissions_modes_and_freshness_remain_mandatory_with_exposure(self):
        with sqlite3.connect(self.c.db)as db:
            db.execute('UPDATE trades SET is_open=1');db.execute('DELETE FROM orders WHERE id=2')
        snapshot=self.p['D']['collect_native'](self.p['oldbase']/'state',self.p['oldrec'])
        now=datetime.now(timezone.utc);venue=dict(observed_at=now.isoformat(),modes_ok=True,
            positions=[{'SYNTHETIC':1}],quantities={'ETH/USDT:USDT':'0.01'},open_orders=[],sources={})
        reader=NS(snapshot=lambda:venue,permissions=lambda:{'read':True,'trade':True},
                  require_no_conditional_orders=Mock(return_value={'endpoint':'/fapi/v1/openAlgoOrders'}))
        self.p['oldrec']['account_gate_scope']=dict(credentials_file='/SYNTHETIC_NEVER_READ',credentials_identity={})
        p=dict(self.p,D=dict(self.p['D'],BinanceReads=lambda *a,**kw:reader),_readonly_snapshot=snapshot)
        self.assertEqual(self.o.venue_flat(p,allow_exposure=True)['position_count'],1)
        reader.require_no_conditional_orders.assert_not_called()
        with self.assertRaisesRegex(RuntimeError,'VENUE_EXPOSURE'):self.o.venue_flat(p)
        reader.require_no_conditional_orders.assert_called_once_with()
        reader.permissions=lambda:{'read':True,'trade':False}
        with self.assertRaisesRegex(RuntimeError,'PERMISSIONS'):self.o.venue_flat(p,allow_exposure=True)
        reader.permissions=lambda:{'read':True,'trade':True};venue['modes_ok']=False
        with self.assertRaisesRegex(RuntimeError,'PERMISSIONS'):self.o.venue_flat(p,allow_exposure=True)
        venue['modes_ok']=True;venue['observed_at']=(now-timedelta(seconds=30)).isoformat()
        with self.assertRaisesRegex(RuntimeError,'STALE'):self.o.venue_flat(p,allow_exposure=True)
        venue['observed_at']=now.isoformat();venue['quantities']['ETH/USDT:USDT']='0.02'
        with self.assertRaisesRegex(RuntimeError,'CURRENT_RECONCILIATION'):self.o.venue_flat(p,allow_exposure=True)
        venue['quantities']['ETH/USDT:USDT']='0.01'
        venue['open_orders']=[dict(symbol='ETHUSDT',orderId='999',executedQty='0')]
        with self.assertRaisesRegex(RuntimeError,'CURRENT_RECONCILIATION'):self.o.venue_flat(p,allow_exposure=True)

    def test_normal_exit_during_venue_get_is_resampled_once_and_not_a_strict_handoff(self):
        with sqlite3.connect(self.c.db)as db:
            closed=db.execute('SELECT * FROM orders WHERE id=2').fetchone()
            db.execute('UPDATE trades SET is_open=1');db.execute('DELETE FROM orders WHERE id=2')
        self.p['oldrec']['account_gate_scope']=dict(credentials_file='/SYNTHETIC_NEVER_READ',credentials_identity={})
        before=self.o.old_flat(self.p,allow_exposure=True)
        self.assertEqual(before['open_trades'],1)
        venue=dict(observed_at=datetime.now(timezone.utc).isoformat(),modes_ok=True,
                   positions=[],quantities={},open_orders=[],sources={})
        def completed_exit():
            with sqlite3.connect(self.c.db)as db:
                db.execute('UPDATE trades SET is_open=0')
                db.execute('INSERT INTO orders VALUES('+','.join('?'for _ in closed)+')',closed)
            return venue
        reader=NS(snapshot=completed_exit,permissions=lambda:{'read':True,'trade':True})
        self.p['D']['BinanceReads']=lambda *a,**kw:reader
        with patch.object(self.o,'old_flat',wraps=self.o.old_flat)as refresh:
            with self.assertRaisesRegex(RuntimeError,'READONLY_LOCAL_CHANGED_RECHECK'):
                self.o.venue_flat(self.p,allow_exposure=True)
            refresh.assert_called_once_with(self.p,allow_exposure=True)
        # This local proof never returns a successful precheck or financial readiness.
        self.assertEqual(before['open_trades'],1)
        self.assertEqual(self.o.local_exposure(self.p['_readonly_snapshot'])['open_trades'],0)
        reader.snapshot=lambda:venue
        with sqlite3.connect(self.c.journal)as db:db.execute("INSERT INTO account_native_requests VALUES('UNKNOWN')")
        venue['quantities']={'ETH/USDT:USDT':'1'}
        with self.assertRaisesRegex(RuntimeError,'WORKER_PENDING_DEFER'):
            self.o.venue_flat(self.p,allow_exposure=True)

    def test_venue_resample_does_not_hide_foreign_orders_or_stale_observation(self):
        self.p['oldrec']['account_gate_scope']=dict(credentials_file='/SYNTHETIC_NEVER_READ',credentials_identity={})
        self.o.old_flat(self.p,allow_exposure=True)
        venue=dict(observed_at=datetime.now(timezone.utc).isoformat(),modes_ok=True,
            positions=[],quantities={},open_orders=[dict(symbol='ETHUSDT',orderId='999',executedQty='0')],sources={})
        self.p['D']['BinanceReads']=lambda *a,**kw:NS(snapshot=lambda:venue,permissions=lambda:{'read':True})
        with self.assertRaisesRegex(RuntimeError,'CURRENT_RECONCILIATION'):
            self.o.venue_flat(self.p,allow_exposure=True)
        venue['open_orders']=[];venue['observed_at']=(datetime.now(timezone.utc)-timedelta(seconds=21)).isoformat()
        with patch.object(self.o,'old_flat',wraps=self.o.old_flat)as refresh:
            with self.assertRaisesRegex(RuntimeError,'STALE'):self.o.venue_flat(self.p,allow_exposure=True)
            refresh.assert_not_called()

    def held_fixture(self):
        record=self.p['oldrec'];record['account_gate_scope']=dict(entry_mode='STRATEGY',source_commit='b'*40)
        self.p['m']=dict(account_scope='["LIVE","binance","SYNTHETIC"]',old_run_id=record['run_id'],
                         old_package_sha256=record['package_sha256'],old_policy_hash='c'*64)
        body=dict(intent_id='qf-SYNTHETIC',client_order_id='qf-SYNTHETIC',scope=self.p['m']['account_scope'],
            run_id=record['run_id'],package_sha256=record['package_sha256'],policy_sha256='c'*64,
            execution_version='b'*40,strategy_id='Synthetic',pair='ETH/USDT:USDT',signal_at='2026-11-18T01:00:00Z',
            signal_id='sig-synthetic',notional='20',leverage='1',expires_at='2026-11-18T01:01:00Z')
        gate=sqlite3.connect(':memory:');self.addCleanup(gate.close)
        gate.execute('CREATE TABLE account_gate_intents(scope TEXT,intent_id TEXT,body TEXT,state TEXT,order_id TEXT,client_order_id TEXT,strategy_id TEXT,signal_id TEXT)')
        gate.execute('INSERT INTO account_gate_intents VALUES(?,?,?,?,?,?,?,?)',
                     (body['scope'],body['intent_id'],json.dumps(body),'ORDER_KNOWN','ETHUSDT:101',
                      body['client_order_id'],body['strategy_id'],body['signal_id']))
        with sqlite3.connect(self.c.db)as db:
            db.execute('UPDATE trades SET is_open=1');db.execute('DELETE FROM orders WHERE id=2')
        with sqlite3.connect(self.c.journal)as db:
            db.execute('ALTER TABLE account_native_requests ADD COLUMN client_id TEXT')
            db.execute('ALTER TABLE account_native_requests ADD COLUMN body TEXT')
            db.execute('ALTER TABLE account_native_requests ADD COLUMN order_id TEXT')
            db.execute('INSERT INTO account_native_requests VALUES(?,?,?,?)',
                       ('ORDER_RETURNED',body['client_order_id'],
                        json.dumps({k:v for k,v in body.items()if k not in('scope','expires_at','policy_sha256')}),'101'))
            db.execute('INSERT INTO order_bindings VALUES(?,?,?,?)',(body['pair'],'101',body['signal_at'],'ENTRY'))
            db.execute('DROP TABLE live_wire_v1')
            db.execute('CREATE TABLE live_wire_v1(client_id TEXT,body TEXT,seed TEXT,state TEXT,returned TEXT)')
            db.execute('INSERT INTO live_wire_v1 VALUES(?,?,?,?,?)',(body['client_order_id'],
                json.dumps(dict(run_id=body['run_id'],symbol=body['pair'])),
                json.dumps(dict(kind='ENTRY',pair=body['pair'],signal_at=body['signal_at'])),'ADOPTED',
                json.dumps(dict(id='101',clientOrderId=body['client_order_id'],symbol=body['pair']))))
        return gate,body

    def test_known_gate_entry_uses_scoped_order_and_preserves_original_strict_handoff(self):
        gate,body=self.held_fixture();before=self.c.journal.read_bytes()
        self.p['held_order_intents']=self.o.known_pending(gate,self.p['m'])
        self.assertEqual(self.o.old_flat(self.p,allow_exposure=True)['known_order_intents'],1)
        with self.assertRaisesRegex(RuntimeError,'HELD_INTENT_DEFER'):self.o.no_pending(gate,self.p['m'])
        self.assertEqual(self.c.journal.read_bytes(),before)

    def test_gate_becoming_unknown_during_exit_is_rejected_on_complete_recheck(self):
        # Real Gate SQL, worker/wire journal and collector; only the external
        # prepare wrapper and venue GET boundary are isolated here.
        gate,body=self.held_fixture()
        self.p['oldrec']['account_gate_scope'].update(credentials_file='/SYNTHETIC_NEVER_READ',credentials_identity={})
        venue=dict(observed_at=datetime.now(timezone.utc).isoformat(),modes_ok=True,
                   positions=[],quantities={},open_orders=[],sources={})
        def close_and_invalidate():
            with sqlite3.connect(self.c.db)as db:
                db.execute('UPDATE trades SET is_open=0')
                db.execute("INSERT INTO orders VALUES(2,1,'ETH/USDT:USDT','102','closed',.01,.01,2001,2001,'2026-11-18 02:00:00','sell',0)")
            gate.execute("UPDATE account_gate_intents SET state='UNKNOWN'")
            return venue
        self.p['D']['BinanceReads']=lambda *a,**kw:NS(snapshot=close_and_invalidate,permissions=lambda:{'read':True})
        def full_read(g,*,allow_exposure):
            self.assertTrue(allow_exposure)
            self.p['held_order_intents']=self.o.known_pending(gate,self.p['m'])
            self.o.old_flat(self.p,allow_exposure=True)
            self.o.venue_flat(self.p,allow_exposure=True)
            self.fail('unknown Gate cannot yield a successful precheck')
        h=load('R187_OWNER_HUB_COORDINATE')
        with patch.object(h,'prepare_checked',side_effect=full_read)as checked,patch.object(h,'adopt')as adopt:
            with self.assertRaisesRegex(RuntimeError,'HELD_INTENT_DEFER'):h.precheck({},allow_flat_wait=True)
            self.assertEqual(checked.call_count,2);adopt.assert_not_called()
        for state in('RESERVED','SUBMITTING','UNKNOWN'):
            gate.execute('UPDATE account_gate_intents SET state=?',(state,))
            with self.assertRaisesRegex(RuntimeError,'HELD_INTENT_DEFER'):self.o.known_pending(gate,self.p['m'])

    def test_gate_wrong_binding_or_unproven_worker_wire_cannot_become_wait(self):
        gate,body=self.held_fixture()
        for key in('run_id','package_sha256','scope','policy_sha256','execution_version'):
            with self.subTest(key=key):
                wrong=dict(body,**{key:'WRONG'});gate.execute('UPDATE account_gate_intents SET body=?',(json.dumps(wrong),))
                self.p['held_order_intents']=self.o.known_pending(gate,self.p['m'])
                with self.assertRaisesRegex(RuntimeError,'HELD_ORDER_BINDING'):self.o.old_flat(self.p,allow_exposure=True)
        gate.execute('UPDATE account_gate_intents SET body=?,order_id=?',(json.dumps(body),'SOLUSDT:101'))
        self.p['held_order_intents']=self.o.known_pending(gate,self.p['m'])
        with self.assertRaisesRegex(RuntimeError,'HELD_ORIGINAL_ORDER'):self.o.old_flat(self.p,allow_exposure=True)
        gate.execute('UPDATE account_gate_intents SET order_id=?',('ETHUSDT:101',))
        self.p['held_order_intents']=self.o.known_pending(gate,self.p['m'])
        with sqlite3.connect(self.c.journal)as db:db.execute("UPDATE live_wire_v1 SET state='ADOPTED_NO_ORDER'")
        with self.assertRaisesRegex(RuntimeError,'HELD_WIRE_ORDER'):self.o.old_flat(self.p,allow_exposure=True)

    def test_partial_or_changed_original_request_is_not_a_known_held_order(self):
        gate,body=self.held_fixture();self.p['held_order_intents']=self.o.known_pending(gate,self.p['m'])
        original={k:v for k,v in body.items()if k not in('scope','expires_at','policy_sha256')}
        for local in({'pair':body['pair'],'signal_at':body['signal_at']},
                      {k:v for k,v in original.items()if k!='run_id'},dict(original,notional='999'),
                      dict(original,unknown_field='unexpected')):
            with self.subTest(local_keys=list(local)):
                with sqlite3.connect(self.c.journal)as db:db.execute('UPDATE account_native_requests SET body=?',(json.dumps(local),))
                with self.assertRaisesRegex(RuntimeError,'HELD_WORKER_ORDER'):self.o.old_flat(self.p,allow_exposure=True)

    def test_wire_return_and_seed_each_remain_bound_to_the_original_entry(self):
        gate,body=self.held_fixture();self.p['held_order_intents']=self.o.known_pending(gate,self.p['m'])
        with sqlite3.connect(self.c.journal)as db:
            original=db.execute('SELECT seed,returned FROM live_wire_v1').fetchone()
        for column,key in(('returned','id'),('returned','clientOrderId'),('returned','symbol'),
                           ('seed','kind'),('seed','pair'),('seed','signal_at')):
            with self.subTest(column=column,key=key):
                seed,returned=map(json.loads,original);value=seed if column=='seed'else returned
                value[key]='WRONG'
                with sqlite3.connect(self.c.journal)as db:
                    db.execute('UPDATE live_wire_v1 SET seed=?,returned=?',(json.dumps(seed),json.dumps(returned)))
                with self.assertRaisesRegex(RuntimeError,'HELD_WIRE_BINDING'):self.o.old_flat(self.p,allow_exposure=True)


    def test_gate_columns_cannot_disagree_with_the_frozen_request(self):
        gate,body=self.held_fixture()
        for key in('client_order_id','strategy_id','signal_id'):
            with self.subTest(key=key):
                gate.execute('UPDATE account_gate_intents SET '+key+'=?',('WRONG',))
                with self.assertRaisesRegex(RuntimeError,'HELD_ORDER_COLUMNS'):self.o.known_pending(gate,self.p['m'])
                gate.execute('UPDATE account_gate_intents SET '+key+'=?',(body[key],))


class RootReadonlyReply(unittest.TestCase):
    def test_changed_local_read_repeats_full_gate_source_check_once_only(self):
        h=load('R187_OWNER_HUB_COORDINATE')
        p=dict(before_post_meta_sha256='a'*64,public={},target_policy={},wait_counts=dict.fromkeys(KEYS,1),
               venue={'observed_at':datetime.now(timezone.utc).isoformat()})
        with patch.object(h,'prepare_checked',side_effect=[RuntimeError('READONLY_LOCAL_CHANGED_RECHECK'),p])as checked,\
             patch.object(h,'target',return_value=dict(profile_sha256='b'*64,standby_profile_sha256='c'*64)):
            self.assertEqual(h.precheck({},allow_flat_wait=True)['state'],WAIT)
            self.assertEqual(checked.call_count,2)
            self.assertTrue(all(call.kwargs=={'allow_exposure':True}for call in checked.call_args_list))
        for second in ('HELD_INTENT_DEFER','POLICY_CHANGED_INSPECT','PREIMAGE_CHANGED_INSPECT',
                       'VENUE_EXPOSURE_OR_PERMISSIONS_DEFER','READONLY_LOCAL_CHANGED_RECHECK'):
            with self.subTest(second=second),patch.object(h,'prepare_checked',side_effect=[
                    RuntimeError('READONLY_LOCAL_CHANGED_RECHECK'),RuntimeError(second)])as checked:
                with self.assertRaisesRegex(RuntimeError,second):h.precheck({},allow_flat_wait=True)
                self.assertEqual(checked.call_count,2)
        for first in ('VENUE_CURRENT_RECONCILIATION_UNKNOWN','WORKER_PENDING_DEFER','PREIMAGE_CHANGED_INSPECT'):
            with self.subTest(first=first),patch.object(h,'prepare_checked',side_effect=RuntimeError(first))as checked:
                with self.assertRaisesRegex(RuntimeError,first):h.precheck({},allow_flat_wait=True)
                self.assertEqual(checked.call_count,1)
        with patch.object(h,'prepare_checked',side_effect=RuntimeError('READONLY_LOCAL_CHANGED_RECHECK'))as checked:
            with self.assertRaisesRegex(RuntimeError,'READONLY_LOCAL_CHANGED_RECHECK'):h.precheck({})
            self.assertEqual(checked.call_count,1)

    def test_wait_reply_only_after_full_checked_prepare_and_never_on_mutating_mode(self):
        h=load('R187_OWNER_HUB_COORDINATE')
        p=dict(before_post_meta_sha256='a'*64,public={},target_policy={},wait_counts=dict.fromkeys(KEYS,1),
               venue={'observed_at':datetime.now(timezone.utc).isoformat()})
        with patch.object(h,'prepare_checked',return_value=p)as checked,patch.object(h,'target',
                return_value=dict(profile_sha256='b'*64,standby_profile_sha256='c'*64)):
            result=h.precheck({},allow_flat_wait=True)
            checked.assert_called_once_with({},allow_exposure=True)
            self.assertEqual(result['state'],WAIT);self.assertFalse(result['financial_write'])
            self.assertEqual(result['wait_counts'],p['wait_counts'])
            self.assertEqual(result['observed_at'],p['venue']['observed_at'])
            p['wait_counts']=dict.fromkeys(KEYS,0);p['wait_counts']['known_order_intents']=1
            self.assertEqual(h.precheck({},allow_flat_wait=True)['state'],WAIT)
            checked.reset_mock();p['wait_counts']=dict.fromkeys(KEYS,0)
            self.assertEqual(h.precheck({},allow_flat_wait=True)['state'],READY)
            checked.reset_mock();self.assertEqual(h.precheck({})['state'],READY);checked.assert_called_once_with({})
        g={};h._OWNER_WAIT_FLAT_READONLY=True
        with patch.object(h,'load_operator',return_value=g),patch.object(h,'precheck')as ro,\
                patch.object(h,'adopt',return_value={'state':'INERT_TEST'})as adopt,\
                patch.object(h.sys,'argv',['fixed','--adopt']),redirect_stdout(io.StringIO()):
            self.assertEqual(h.main(),0);adopt.assert_called_once_with(g);ro.assert_not_called()


class OwnerForeground(unittest.TestCase):
    def setUp(self):
        self.m=load('OWNER_R187_COORDINATED_ADOPT')
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name).resolve()
        self.plan=self.root/'R187_MINI_HEALTHY_REFRESH_PLAN.json';self.plan.write_bytes(b'{}')
        self.caller=self.root/'caller.py';self.caller.write_bytes(b'FROZEN_TEST_NOT_AN_ENTRY')
        self.lock=self.root/'backup.lock';self.lock.touch(mode=0o600)
        self.m.SOURCES=self.root;self.m.__file__=str(self.caller)
        self.m.OUT=self.root
        self.m.HEALTHY_REFRESH_PLAN_SHA256=self.m.sha(self.plan.read_bytes())
        self.m.MINI_BACKUP_LOCK=self.lock;self.m.MINI_SOURCE_MAINTENANCE=None
        self.time=0.;self.sleep_calls=[]
        self.run=self.enterContext(patch.object(self.m.subprocess,'run'))
        self.enterContext(redirect_stdout(io.StringIO()))

    def root_reply(self,value=None,code=0):
        return NS(returncode=code,stdout=json.dumps(response()if value is None else value).encode(),stderr=b'')

    def sleep(self,seconds):
        # Actual kernel EX remains available throughout every foreground wait.
        with self.lock.open('rb')as f:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        self.sleep_calls.append(seconds);self.time+=seconds

    def wait(self,**kw):
        return self.m.wait_for_flat(budget_seconds=10,interval_seconds=2,
            clock=lambda:self.time,sleep=self.sleep,**kw)

    def invoke(self,callback):
        tree=ast.parse((D/'OWNER_R187_COORDINATED_ADOPT.py').read_bytes())
        ns=dict(vars(self.m),__name__='__main__',sys=NS(argv=['fixed']),
                wait_for_flat=self.wait,adopt=callback)
        exec(compile(ast.Module(body=[tree.body[-1]],type_ignores=[]),'actual_owner_cli','exec'),ns)

    def test_wait_then_ready_calls_original_once_under_lock_without_background(self):
        self.run.side_effect=[self.root_reply(response(1)),self.root_reply(response(1)),self.root_reply()]
        calls=[]
        def adopt():
            with self.lock.open('rb')as f:
                with self.assertRaises(BlockingIOError):fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            calls.append('original')
        self.invoke(adopt);self.assertEqual(calls,['original']);self.assertEqual(self.sleep_calls,[2,2])
        self.assertEqual({p.name for p in self.root.iterdir()},{self.plan.name,self.caller.name,self.lock.name})

    def test_timeout_unknown_permission_failure_and_interruption_never_adopt(self):
        for kind in('timeout','unknown','permission','interrupt'):
            with self.subTest(kind=kind):
                self.time=0;self.sleep_calls=[];adopt=Mock()
                self.run.side_effect=None
                if kind=='timeout':self.run.return_value=self.root_reply(response(1))
                elif kind=='unknown':self.run.return_value=self.root_reply(dict(response(),state='UNKNOWN'))
                elif kind=='permission':self.run.return_value=self.root_reply(code=1)
                else:self.run.side_effect=KeyboardInterrupt
                with self.assertRaises((RuntimeError,KeyboardInterrupt)):self.invoke(adopt)
                adopt.assert_not_called()
                if kind=='timeout':self.assertEqual(self.time,10)

    def test_caller_or_plan_change_and_late_ready_refuse_before_adopt(self):
        for kind in('caller','plan','deadline'):
            with self.subTest(kind=kind):
                self.time=0;self.plan.write_bytes(b'{}');self.caller.write_bytes(b'FROZEN_TEST_NOT_AN_ENTRY')
                def returned(*a,**kw):
                    if kind=='caller':self.caller.write_bytes(b'CHANGED')
                    elif kind=='plan':self.plan.write_bytes(b'CHANGED')
                    else:self.time=11
                    return self.root_reply()
                self.run.side_effect=returned;adopt=Mock()
                with self.assertRaises(RuntimeError):self.invoke(adopt)
                adopt.assert_not_called()

    def test_invalid_or_false_ready_and_unknown_state_are_not_waits(self):
        for value in(dict(response(1),state=READY),dict(response(),wait_counts={}),
                dict(response(),financial_write=True),dict(response(),wait_counts=dict.fromkeys(KEYS,True))):
            self.run.return_value=self.root_reply(value)
            with self.assertRaises(RuntimeError):self.wait()
            self.assertEqual(self.sleep_calls,[])

    def test_changed_final_boundary_or_unknown_original_action_is_not_retried(self):
        self.run.return_value=self.root_reply()
        for error in('ORIGINAL_FLAT_RECHECK_FAILED','ORIGINAL_HOLD_RESULT_UNKNOWN_INSPECT'):
            adopt=Mock(side_effect=RuntimeError(error))
            with self.assertRaisesRegex(RuntimeError,error):self.invoke(adopt)
            adopt.assert_called_once()
        self.assertEqual(self.sleep_calls,[])

    def test_failed_readonly_exit_retains_response_identity_without_remote_text(self):
        stdout=b'{"state":"UNKNOWN","private_value":"SYNTHETIC_PRIVATE"}'
        stderr=b'SYNTHETIC_PRIVATE\nRuntimeError: SYNTHETIC_PRIVATE_VALUE_0123456789\n'
        self.run.return_value=NS(returncode=1,stdout=stdout,stderr=stderr)
        adopt=Mock()
        with self.assertRaisesRegex(RuntimeError,'FLAT_WAIT_READONLY_FAILED_INSPECT'):
            self.invoke(adopt)
        adopt.assert_not_called()
        path,=self.root.glob('OWNER_R187_FOREGROUND_EXIT_*.json')
        raw=path.read_bytes();value=json.loads(raw)
        self.assertEqual(value['phase'],'WAIT_FLAT')
        self.assertEqual(value['financial_effect'],'NONE_BEFORE_ADOPT')
        self.assertEqual(value['readonly_failure'],dict(returncode=1,
            stdout_bytes=len(stdout),stdout_sha256=self.m.sha(stdout),
            stderr_bytes=len(stderr),stderr_sha256=self.m.sha(stderr)))
        self.assertNotIn(b'SYNTHETIC_PRIVATE',raw)
        self.assertEqual(path.stat().st_mode&0o777,0o600)

    def test_interrupt_and_deadline_leave_terminal_receipts_without_adoption(self):
        for interrupt in(False,True):
            with self.subTest(interrupt=interrupt):
                self.time=0;self.run.side_effect=KeyboardInterrupt if interrupt else None
                self.run.return_value=self.root_reply(response(1));adopt=Mock()
                with self.assertRaises((RuntimeError,KeyboardInterrupt)):self.invoke(adopt)
                adopt.assert_not_called()
        receipts=[json.loads(p.read_bytes())for p in self.root.glob('OWNER_R187_FOREGROUND_EXIT_*.json')]
        self.assertEqual({r['exception']for r in receipts},{'RuntimeError','KeyboardInterrupt'})
        self.assertEqual({r['financial_effect']for r in receipts},{'NONE_BEFORE_ADOPT'})

    def test_unknown_adopt_effect_is_not_claimed_readonly_or_retried(self):
        self.run.return_value=self.root_reply()
        adopt=Mock(side_effect=RuntimeError('SYNTHETIC_PRIVATE_VALUE_0123456789'))
        with self.assertRaisesRegex(RuntimeError,'SYNTHETIC_PRIVATE_VALUE_0123456789'):self.invoke(adopt)
        adopt.assert_called_once()
        path,=self.root.glob('OWNER_R187_FOREGROUND_EXIT_*.json')
        value=json.loads(path.read_bytes())
        self.assertEqual(value['phase'],'ADOPT_STARTED')
        self.assertEqual(value['financial_effect'],'UNKNOWN_INSPECT_ORIGINAL_PHASES')
        self.assertNotIn(b'SYNTHETIC_PRIVATE',path.read_bytes())

    def test_receipt_write_failure_keeps_original_failure_and_never_adopts(self):
        self.run.side_effect=KeyboardInterrupt;adopt=Mock();errors=io.StringIO()
        with patch.object(self.m,'record',side_effect=PermissionError),redirect_stdout(io.StringIO()),\
                patch.object(self.m.sys,'stderr',errors),self.assertRaises(KeyboardInterrupt):
            self.invoke(adopt)
        adopt.assert_not_called()
        self.assertIn('OWNER_FOREGROUND_EXIT_RECEIPT_NOT_WRITTEN',errors.getvalue())

    def test_closed_stderr_and_interrupted_receipt_cannot_replace_original_failure(self):
        self.run.side_effect=RuntimeError('ORIGINAL_FAILURE_INSPECT');adopt=Mock()
        errors=io.StringIO();errors.close()
        for receipt_failure in(PermissionError,KeyboardInterrupt):
            with self.subTest(receipt_failure=receipt_failure),\
                    patch.object(self.m,'record',side_effect=receipt_failure),\
                    patch.object(self.m.sys,'stderr',errors),\
                    self.assertRaisesRegex(RuntimeError,'ORIGINAL_FAILURE_INSPECT'):
                self.invoke(adopt)
        adopt.assert_not_called()

    def test_wait_flag_can_never_be_attached_to_root_adopt_or_resume(self):
        for mode in('--adopt','--resume','--resume-precheck'):
            with self.assertRaisesRegex(RuntimeError,'READONLY_ONLY'):self.m.remote_argv(mode,flat_wait=True)
        code=shlex.split(self.m.remote_argv('--precheck',flat_wait=True)[-1])[-1]
        self.assertIn("'_OWNER_WAIT_FLAT_READONLY': True",code)

    def test_actual_root_readonly_reply_can_be_consumed_by_original_foreground(self):
        h=load('R187_OWNER_HUB_COORDINATE')
        p=dict(before_post_meta_sha256='a'*64,public={},target_policy={},
               venue={'observed_at':datetime.now(timezone.utc).isoformat()},wait_counts=dict.fromkeys(KEYS,1))
        def read(*a,**kw):
            result=h.precheck({},allow_flat_wait=True)
            p['wait_counts']=dict.fromkeys(KEYS,0)
            return self.root_reply(result)
        with patch.object(h,'prepare_checked',return_value=p),patch.object(h,'target',
                return_value=dict(profile_sha256='b'*64,standby_profile_sha256='c'*64)):
            self.run.side_effect=read;adopt=Mock();self.invoke(adopt)
            adopt.assert_called_once_with();self.assertEqual(self.sleep_calls,[2])


if __name__=='__main__':unittest.main()
