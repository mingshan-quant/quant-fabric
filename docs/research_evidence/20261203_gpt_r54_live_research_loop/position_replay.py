"""Keyless, offline contract replay against unchanged frozen source files.

No exchange implementation, credential reader, RPC, or order endpoint exists in
this fixture. It checks worker/root intent transitions, not Freqtrade fills.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import ast
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'position_src'
sys.path.insert(0, str(SOURCE))
from executor.account_native_client import WorkerPermit
from executor.account_gate_v1 import AccountGate, GateError, encoded, stamp
from executor.daily_probe_ctl import Blocked
from executor.position_policy import dynamic_policy

NOW = datetime(2026, 12, 3, 0, 0, tzinfo=timezone.utc)
PAIR = 'BCH/USDT:USDT'
OTHER = 'ARB/USDT:USDT'


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='position_fixture_', dir=HERE)
        self.path = Path(self.tmp.name)
        self.now = NOW
        self.policy = dynamic_policy()
        self.scope = dict(environment='LIVE', exchange='binance', account_id='SYNTHETIC_OFFLINE',
                          run_id='live-synthetic', package_sha256='a'*64, source_commit='b'*40,
                          signal_ttl_seconds=60, adapter_status='LIVE_NATIVE_SHARED_BRIDGE_V1',
                          entry_mode='STRATEGY', live_enabled=True, account_policy=self.policy)
        self.record = dict(run_id='live-synthetic', package_sha256='a'*64, mode='LIVE',
                           strategy_class='Synthetic', pairs=[PAIR, OTHER],
                           expires_at=stamp(NOW+timedelta(days=7)), account_gate_scope=self.scope)
        self.state = self.path/'state'; self.state.mkdir()
        self.control = self.path/'control'; self.control.mkdir()
        self.workerdb = self.state/'entry_attempts.sqlite3'
        with closing(sqlite3.connect(self.workerdb)) as db:
            db.executescript('CREATE TABLE signals(key TEXT PRIMARY KEY,at TEXT); CREATE TABLE order_bindings(id TEXT);')
        self.guard = SimpleNamespace(db=self.workerdb, state=self.state, control=self.control/'entry_gate.json')
        self.worker = WorkerPermit(self.record, self.guard, control_owner=os.getuid(), clock=lambda:self.now)
        self.rootdb = self.path/'consumer.sqlite3'
        with closing(sqlite3.connect(self.rootdb)) as db, db:
            db.executescript('CREATE TABLE runs(digest TEXT PRIMARY KEY,run_id TEXT,status TEXT,record TEXT); CREATE TABLE order_events(event_id TEXT);')
            db.execute('INSERT INTO runs VALUES(?,?,?,?)',('a'*64,'live-synthetic','RUNNING',encoded(self.record)))
        self.rootdb.chmod(0o600)
        self.gate = AccountGate(self.rootdb, environment='LIVE', exchange='binance',
                                account_id='SYNTHETIC_OFFLINE', policy=self.policy, clock=lambda:self.now)
        with self.gate.tx() as db:
            state=self.gate._state(db);state['live_enabled']=True;self.gate._save(db,state)
        self.observe({})

    def tearDown(self):
        self.tmp.cleanup()

    def observe(self, positions):
        self.gate.observe_account(dict(environment='LIVE', exchange='binance', account_id='SYNTHETIC_OFFLINE',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256='c'*64, observed_at=stamp(self.now),
            equity='100', position_margin='10' if positions else '0', pair_notionals=positions,
            unknown_orders=0,reconciled=True,execution_version='b'*40,available_balance='90' if positions else '100',
            reflected_client_order_ids=[]))

    def plan(self):
        return dict(leverage='1',notional='10',margin='10',policy=self.policy,
                    price='100',stop_price='90',liquidation_price='80',side='long')

    def intent(self, name, pair=PAIR, signal_at=None):
        return self.worker.expected('qf-'+name,stamp(signal_at or self.now),pair,
                                    notional='10',position_plan=self.plan())

    def worker_attempt(self, name, signal_at):
        with closing(sqlite3.connect(self.workerdb)) as db, db:
            try:
                ok=self.worker.predispatch(db,client_id='qf-'+name,slot=stamp(signal_at),pair=PAIR,
                                           notional='10',position_plan=self.plan())
                return ok,None,self.worker.row(db,'qf-'+name)
            except Blocked as exc:
                return False,str(exc),self.worker.row(db,'qf-'+name)

    def test_worker_expiry_boundary_and_restart_do_not_rearm(self):
        self.assertEqual(self.worker_attempt('old',NOW)[2]['phase'],'REQUESTED')
        self.now=NOW+timedelta(seconds=59,microseconds=999999)
        self.assertEqual(self.worker_attempt('old',NOW)[2]['phase'],'REQUESTED')
        self.now=NOW+timedelta(seconds=60)
        ok,reason,row=self.worker_attempt('old',NOW)
        self.assertEqual((ok,reason,row['phase']),(False,'account_signal_expired','ABORTED_BEFORE_CREATE'))
        self.worker=WorkerPermit(self.record,self.guard,control_owner=os.getuid(),clock=lambda:self.now)
        self.assertEqual(self.worker_attempt('old',NOW)[1],'account_dispatch_already_consumed_no_retry')

    def test_old_worker_identity_cannot_be_refreshed_but_new_signal_can_queue(self):
        self.worker_attempt('old',NOW);self.now=NOW+timedelta(seconds=60)
        self.worker_attempt('old',NOW)
        self.assertEqual(self.worker_attempt('old',self.now)[1],'account_frozen_intent_changed')
        fresh=self.worker_attempt('new',self.now)
        self.assertEqual(fresh[2]['phase'],'REQUESTED')
        self.assertEqual(fresh[2]['body']['signal_at'],stamp(self.now))

    def test_root_expired_intent_stays_expired_and_never_receives_submit_once(self):
        old=self.intent('old');self.assertEqual(self.gate.reserve_intent(old)['state'],'RESERVED')
        self.now=NOW+timedelta(seconds=60);self.observe({})
        self.assertEqual(self.gate.reserve_intent(old)['state'],'EXPIRED')
        self.assertFalse(self.gate.begin_submit(old['intent_id'])['submit_once'])
        self.assertEqual(self.gate.reserve_intent(old)['state'],'EXPIRED')
        self.assertEqual(self.gate.reserve_intent(self.intent('new'))['state'],'RESERVED')

    def test_same_signal_cannot_receive_another_client_identity(self):
        original=self.intent('old');self.gate.reserve_intent(original)
        self.now=NOW+timedelta(seconds=60);self.observe({});self.gate.reserve_intent(original)
        relabeled={**original,'intent_id':'qf-relabeled','client_order_id':'qf-relabeled'}
        with self.assertRaisesRegex(GateError,'signal_or_client_id_already_attempted'):
            self.gate.reserve_intent(relabeled)

    def test_owned_pair_refused_while_other_pair_can_reserve(self):
        self.now=NOW+timedelta(seconds=1);self.observe({PAIR:'10'})
        owned=self.gate.reserve_intent(self.intent('owned'))
        self.assertEqual((owned['state'],owned['reason']),('REJECTED','SAME_PAIR_ALREADY_OWNED'))
        self.assertEqual(self.gate.reserve_intent(self.intent('different',OTHER))['state'],'RESERVED')

    def test_new_signal_rejected_if_actual_selected_package_expired(self):
        self.now=NOW+timedelta(days=7);self.observe({})
        row=self.gate.reserve_intent(self.intent('fresh'))
        self.assertEqual((row['state'],row['reason']),('REJECTED','RUN_BINDING_OR_EXPIRY_CHANGED'))

    def test_unknown_submission_is_not_expired_or_released(self):
        old=self.intent('old');self.gate.reserve_intent(old)
        self.assertTrue(self.gate.begin_submit(old['intent_id'])['submit_once'])
        self.gate.unknown(old['intent_id']);self.now=NOW+timedelta(seconds=60);self.observe({})
        self.assertEqual(self.gate.reserve_intent(old)['state'],'UNKNOWN')
        row=self.gate.reserve_intent(self.intent('new',OTHER))
        self.assertEqual((row['state'],row['reason']),('WAIT','EXECUTION_SLOT_FULL'))


class RotationSlice(unittest.TestCase):
    def test_exact_frozen_due_function_requires_flat_state_even_after_expiry(self):
        # Pure original functions, extracted verbatim from unchanged source.
        tree=ast.parse((SOURCE/'executor/native_test_rotation.py').read_text())
        nodes=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in ('timestamp','due','need')]
        namespace=dict(datetime=datetime,timedelta=timedelta,timezone=timezone)
        from decimal import Decimal
        from producer.contract_v1 import ContractError
        namespace.update(Decimal=Decimal,ContractError=ContractError)
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'native_test_rotation.py:exact_function_slice','exec'),namespace)
        due=namespace['due']; expiry=stamp(NOW)
        self.assertIsNone(due(dict(trades=[{'is_open':True}],orders=[],completed_rounds=3),expiry,NOW+timedelta(days=1),expiry))
        self.assertIsNone(due(dict(trades=[],orders=[{'ft_is_open':True}],completed_rounds=3),expiry,NOW+timedelta(days=1),expiry))
        self.assertEqual(due(dict(trades=[],orders=[],completed_rounds=3),expiry,NOW+timedelta(days=1),expiry),'EXPIRED_PACKAGE_FLAT')


if __name__=='__main__':
    unittest.main(verbosity=2)
