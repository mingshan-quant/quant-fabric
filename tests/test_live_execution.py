"""Offline fault injection only. No real key, account, network or order."""
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime,timedelta,timezone
import copy
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core/producer'))

from executor.live_orders_v1 import WireJournal,WireError,WireRejected,WireNotFound,seed_for
from executor.live_venue_v1 import reconcile,BinanceReads,ReadError
from executor.account_gate_v1 import AccountGate,POLICY,encoded
from executor.live_ctl import Controller,frozen_window
from executor.live_selection_v1 import environment,paths
from executor.account_native_client import atomic

NOW=datetime(2026,11,6,9,tzinfo=timezone.utc)
PAIR='ETH/USDT:USDT'
BIND={'mode':'LIVE','run_id':'live-'+'a'*32,'account_gate_scope':{'environment':'LIVE','live_enabled':True}}


class FakeApi:
    def __init__(self):self.calls=0;self.lookups=0;self.orders={};self.timeout=False;self.missing=False;self.options={};self.now_ms=int(NOW.timestamp()*1000)
    def milliseconds(self):return self.now_ms
    def create_order(self,symbol,type,side,amount,price,params):
        self.calls+=1
        order={'id':str(self.calls),'clientOrderId':params['newClientOrderId'],'symbol':symbol,
               'type':type,'side':side,'amount':amount,'filled':amount,'remaining':0,'price':price,
               'average':price,'cost':amount*price,'status':'closed','timestamp':1793955600000,
               'datetime':'2026-11-06T09:00:00.000Z','info':{}}
        self.orders[order['clientOrderId']]=order
        if self.timeout:raise TimeoutError('SYNTHETIC_LOST_RESPONSE')
        return order
    def fetch_order(self,id,symbol,params):
        self.lookups+=1
        if self.missing:raise TimeoutError('SYNTHETIC_UNREACHABLE')
        return self.orders[params['origClientOrderId']]


class Wire(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.db=self.root/'entry_attempts.sqlite3'
        with sqlite3.connect(self.db)as c:c.execute('CREATE TABLE order_bindings(pair TEXT,order_id TEXT,signal_at TEXT,kind TEXT,at TEXT,PRIMARY KEY(pair,order_id))')
        self.api=FakeApi();self.j=WireJournal(self.db,BIND,self.api);self.j.install()
        self.j.entry_allowed=lambda:True
        self.seed={'kind':'ENTRY','pair':PAIR,'signal_at':'2026-11-06T09:00:00Z','rate':'2000'}
    def tearDown(self):self.tmp.cleanup()
    def submit(self,client='qf-fixture',seed=None):
        with self.j.operation(client,seed or self.seed):return self.api.create_order(PAIR,'limit','buy',.01,2000,{})
    def test_lost_response_retrieves_original_and_replay_never_posts(self):
        self.api.timeout=True
        a=self.submit();b=self.submit()
        self.assertEqual(a['id'],b['id']);self.assertEqual(self.api.calls,1);self.assertEqual(self.api.lookups,1)
    def test_unresolved_restart_only_queries_original(self):
        self.api.timeout=True;self.api.missing=True
        with self.assertRaisesRegex(WireError,'no_resubmit'):self.submit()
        # Re-open the durable journal with the original vendor method.
        other=FakeApi();other.orders=self.api.orders;other.missing=True
        journal=WireJournal(self.db,BIND,other);journal.install()
        journal.entry_allowed=lambda:True
        with journal.operation('qf-fixture',self.seed),self.assertRaisesRegex(WireError,'no_resubmit'):
            other.create_order(PAIR,'limit','buy',.01,2000,{})
        self.assertEqual(other.calls,0)
        other.missing=False
        with journal.operation('qf-fixture',self.seed):result=other.create_order(PAIR,'limit','buy',.01,2000,{})
        self.assertEqual(result['id'],'1');self.assertEqual(other.calls,0)
    def test_unbound_or_changed_request_never_submits(self):
        with self.assertRaises(WireError):self.api.create_order(PAIR,'limit','buy',.01,2000,{})
        self.submit()
        with self.j.operation('qf-fixture',self.seed),self.assertRaisesRegex(WireError,'frozen_request'):
            self.api.create_order(PAIR,'limit','buy',.02,2000,{})
        self.assertEqual(self.api.calls,1)
    def test_malformed_return_amount_stays_pending_and_replay_only_queries(self):
        vendor=self.j.create
        self.j.create=lambda *args,**kwargs:dict(vendor(*args,**kwargs),amount=None)
        with self.assertRaisesRegex(WireError,'positive_amount'):self.submit()
        with self.j.tx()as connection:row=self.j.row(connection,'qf-fixture')
        self.assertEqual(row['state'],'SUBMITTING');self.assertIsNone(row['returned'])
        result=self.submit()
        self.assertEqual(result['id'],'1')
        self.assertEqual(self.api.calls,1);self.assertEqual(self.api.lookups,1)
    def test_foreign_return_cannot_rebind(self):
        original=self.api.create_order
        self.api.create_order=lambda *a,**k:original(*a,**k)
        self.submit()
        body=self.j.row(sqlite3.connect(self.db),'qf-fixture')['body']
        wrong=dict(self.api.orders['qf-fixture'],clientOrderId='qf-other')
        with self.assertRaisesRegex(WireError,'return_identity'):self.j.returned('qf-fixture',body,wrong)

    def test_owner_off_at_wire_boundary_makes_no_vendor_call(self):
        self.j.entry_allowed=lambda:False
        with self.assertRaises(WireRejected):self.submit()
        self.assertEqual(self.api.calls,0)
        with sqlite3.connect(self.db)as c:
            self.assertEqual(c.execute('SELECT state FROM live_wire_v1').fetchone()[0],'REJECTED_NO_ORDER')

    def test_target_revision_is_rechecked_before_create_but_not_used_to_repost(self):
        pin = 'c' * 64
        binding = dict(BIND, package_sha256='d' * 64,
                       expires_at=(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat(),
                       account_gate_scope=dict(BIND['account_gate_scope'], source_commit='a' * 40))
        self.j.binding = binding
        self.j.control_path = self.root / 'entry_gate.json'
        instant = datetime.now(timezone.utc)
        then = (instant - timedelta(seconds=1)).isoformat().replace('+00:00', 'Z')
        end = (instant + timedelta(seconds=15)).isoformat().replace('+00:00', 'Z')
        plan = dict(revision_sha256=pin, decision_sha256='e' * 64, client_order_id='qf-current', pair=PAIR,
                    side='buy', amount='0.01', order_type='limit', limit_price='2000', reduce_only=False,
                    position_quantity='0', target_quantity='0.01', in_flight_quantity='0', action='OPEN', trade_id=None,
                    signal_at=then, valid_until=end)
        control = dict(run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                       observed_at=then, valid_until=end, reconciliation='PASS', new_entries_allowed=True,
                       live_rule_execution='SIGNED_NET_TARGET_V1', live_rule_revision_sha256=pin, live_target_order=plan)
        atomic(self.j.control_path, control)
        atomic(self.root / 'owner_live_switch.json', dict(enabled=True, run_id=binding['run_id'],
               source_commit=binding['account_gate_scope']['source_commit']))
        with self.j.tx() as connection:
            connection.execute('CREATE TABLE live_rule_cursor (run_id TEXT PRIMARY KEY, revision INTEGER, revision_sha256 TEXT)')
            connection.execute('INSERT INTO live_rule_cursor VALUES (?,?,?)', (binding['run_id'], 1, pin))
        current = dict(self.seed, signal_at=then, live_target_order=plan)
        racing = dict(plan, client_order_id='qf-control-changes-during-lock')
        atomic(self.j.control_path, dict(control, live_target_order=racing))
        transaction = self.j.tx
        authorize = self.j.target_order_allowed

        @contextmanager
        def acquired_after_publication_changed():
            with transaction() as connection:
                atomic(self.j.control_path, dict(control, live_rule_revision_sha256='f' * 64))
                yield connection

        def authorize_after_wait(*args):
            with patch.object(self.j, 'tx', acquired_after_publication_changed):
                return authorize(*args)

        with patch.object(self.j, 'target_order_allowed', authorize_after_wait), \
             self.assertRaisesRegex(WireRejected, 'target_authority_changed'):
            self.submit(racing['client_order_id'], dict(current, live_target_order=racing))
        self.assertEqual(self.api.calls, 0)
        atomic(self.j.control_path, control)
        self.api.timeout = True
        self.api.missing = True
        with self.assertRaisesRegex(WireError, 'no_resubmit'):
            self.submit('qf-current', current)
        self.assertEqual(self.api.calls, 1)
        second = dict(plan, client_order_id='qf-second')
        atomic(self.j.control_path, dict(control, live_target_order=second))
        with self.assertRaisesRegex(WireRejected, 'target_authority_changed'):
            self.submit('qf-second', dict(current, live_target_order=second))
        self.assertEqual(self.api.calls, 1)
        atomic(self.j.control_path, dict(control, live_rule_revision_sha256='f' * 64))
        self.api.missing = False
        self.assertEqual(self.submit('qf-current', current)['id'], '1')
        with self.j.tx() as connection:
            connection.execute("UPDATE live_wire_v1 SET state='ADOPTED' WHERE client_id='qf-current'")
        different_cursor = dict(plan, client_order_id='qf-worker-stale', revision_sha256='f' * 64)
        atomic(self.j.control_path, dict(control, live_rule_revision_sha256='f' * 64,
                                        live_target_order=different_cursor))
        with self.assertRaisesRegex(WireRejected, 'target_authority_changed'):
            self.submit('qf-worker-stale', dict(current, live_target_order=different_cursor))
        stale = dict(current, live_target_order=dict(plan, client_order_id='qf-stale'))
        atomic(self.j.control_path, dict(control, live_rule_revision_sha256='f' * 64,
                                        live_target_order=stale['live_target_order']))
        with self.assertRaisesRegex(WireRejected, 'target_authority_changed'):
            self.submit('qf-stale', stale)
        too_much = dict(plan, client_order_id='qf-overshoot', target_quantity='0.015', in_flight_quantity='0.01')
        atomic(self.j.control_path, dict(control, live_target_order=too_much))
        with self.assertRaisesRegex(WireRejected, 'target_authority_changed'):
            self.submit('qf-overshoot', dict(current, live_target_order=too_much))
        self.assertEqual(self.api.calls, 1)

    def test_target_entry_checks_the_latest_gate_after_reading_the_owner_switch(self):
        from executor.account_native_client import read_fixed

        pin = 'c' * 64
        binding = dict(BIND, package_sha256='d' * 64,
                       account_gate_scope=dict(BIND['account_gate_scope'], source_commit='a' * 40))
        self.j.binding = binding
        self.j.control_path = self.root / 'entry_gate.json'
        switch = self.root / 'owner_live_switch.json'
        del self.j.entry_allowed
        instant = datetime.now(timezone.utc)
        then = (instant - timedelta(seconds=1)).isoformat().replace('+00:00', 'Z')
        end = (instant + timedelta(seconds=15)).isoformat().replace('+00:00', 'Z')
        plan = dict(revision_sha256=pin, decision_sha256='e' * 64, client_order_id='qf-revoked', pair=PAIR,
                    side='buy', amount='0.01', order_type='limit', limit_price='2000', reduce_only=False,
                    position_quantity='0', target_quantity='0.01', in_flight_quantity='0', action='OPEN', trade_id=None,
                    signal_at=then, valid_until=end)
        control = dict(run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                       observed_at=then, valid_until=end, reconciliation='PASS', new_entries_allowed=True,
                       live_rule_execution='SIGNED_NET_TARGET_V1', live_rule_revision_sha256=pin, live_target_order=plan)
        atomic(self.j.control_path, control)
        atomic(switch, dict(enabled=True, run_id=binding['run_id'],
                            source_commit=binding['account_gate_scope']['source_commit']))
        self.assertFalse(self.j.entry_allowed())
        with self.j.tx() as connection:
            connection.execute('CREATE TABLE live_rule_cursor (run_id TEXT PRIMARY KEY, revision INTEGER, revision_sha256 TEXT)')
            connection.execute('INSERT INTO live_rule_cursor VALUES (?,?,?)', (binding['run_id'], 1, pin))

        def revoke_at_owner_read(path, *args):
            if path == switch:
                atomic(self.j.control_path, dict(control, new_entries_allowed=False, live_target_order=None,
                                                live_rule_revision_sha256='f' * 64))
            return read_fixed(path, *args)

        seed = dict(self.seed, signal_at=then, live_target_order=plan)
        with patch('executor.account_native_client.read_fixed', side_effect=revoke_at_owner_read), \
             self.assertRaisesRegex(WireRejected, 'target_authority_changed'):
            self.submit(plan['client_order_id'], seed)
        self.assertEqual(self.api.calls, 0)

    def test_mixed_exit_authority_cannot_create_and_an_original_order_still_recovers(self):
        now = datetime.now(timezone.utc)
        then = (now - timedelta(seconds=1)).isoformat().replace('+00:00', 'Z')
        end = (now + timedelta(seconds=15)).isoformat().replace('+00:00', 'Z')
        binding = dict(BIND, package_sha256='a' * 64,
                       account_gate_scope=dict(BIND['account_gate_scope'], source_commit='b' * 40))
        self.j.binding = binding
        self.j.control_path = self.root / 'entry_gate.json'
        target = dict(revision_sha256='c' * 64, decision_sha256='e' * 64, client_order_id='qf-mixed',
                      pair=PAIR, side='sell', amount='0.01', order_type='market', limit_price='2000',
                      reduce_only=True, position_quantity='0.01', target_quantity='0', action='CLOSE', trade_id=7,
                      target_trade=dict(id=7, pair=PAIR, is_short=False),
                      in_flight_quantity='0', signal_at=then, valid_until=end)
        retirement = dict(retirement_sha256='d' * 64, writer_run_id=binding['run_id'],
                          writer_package_sha256=binding['package_sha256'], execute_at=then,
                          expires_at=end, order_type='market')
        control = dict(run_id=binding['run_id'], package_sha256=binding['package_sha256'],
               observed_at=then, valid_until=end, reconciliation='PASS', new_entries_allowed=False,
               live_rule_execution='SIGNED_NET_TARGET_V1', live_rule_revision_sha256=target['revision_sha256'], live_target_order=target)
        atomic(self.j.control_path, control)
        atomic(self.root / 'owner_live_switch.json', dict(enabled=True, run_id=binding['run_id'],
               package_sha256=binding['package_sha256'], source_commit=binding['account_gate_scope']['source_commit']))
        with self.j.tx() as connection:
            connection.execute('CREATE TABLE live_rule_cursor (run_id TEXT PRIMARY KEY, revision INTEGER, revision_sha256 TEXT)')
            connection.execute('INSERT INTO live_rule_cursor VALUES (?,?,?)',
                               (binding['run_id'], 1, target['revision_sha256']))
        mixed = dict(kind='EXIT', pair=PAIR, trade_id=7, rate='2000',
                     signal_at=then, live_target_order=target, retirement_sha256=retirement['retirement_sha256'],
                     target_trade=dict(id=7, pair=PAIR, is_short=False))
        params = {'reduceOnly': True}
        order = dict(symbol=PAIR, type='market', side='sell', amount='0.01', price='2000', params=params)
        self.assertTrue(self.j.target_order_allowed('qf-mixed', mixed, order))
        for index, (key, value) in enumerate((('live_retirement', retirement), ('live_retirement_hold', True),
                                              ('live_retirement_error', 'FIXTURE')), start=1):
            client = f'qf-reduction-revoked-{index}'
            plan = dict(target, client_order_id=client)
            seed = dict(mixed, live_target_order=plan)
            del seed['retirement_sha256']
            atomic(self.j.control_path, dict(control, live_target_order=plan, **{key: value}))
            with self.subTest(key=key), self.j.operation(client, seed), \
                    self.assertRaisesRegex(WireRejected, 'target_authority_changed'):
                self.api.create_order(PAIR, 'market', 'sell', .01, 2000, params)
        atomic(self.j.control_path, dict(control, live_retirement=retirement))
        self.assertFalse(self.j.target_order_allowed('qf-mixed', mixed, order))
        self.assertTrue(self.j.retirement_allowed(mixed, order))
        with self.j.operation('qf-mixed', mixed), self.assertRaisesRegex(WireRejected, 'mixed_order_authority'):
            self.api.create_order(PAIR, 'market', 'sell', .01, 2000, params)
        self.assertEqual(self.api.calls, 0)
        self.assertEqual(self.api.lookups, 0)
        with self.j.tx() as connection:
            rejected = self.j.row(connection, 'qf-mixed')
            self.assertEqual(rejected['state'], 'REJECTED_NO_ORDER')
            body = rejected['body']
            body['params']['newClientOrderId'] = 'qf-already-submitted'
            connection.execute("INSERT INTO live_wire_v1 VALUES (?,?,?,'UNKNOWN',NULL,?)",
                               ('qf-already-submitted', encoded(body), encoded(mixed), mixed['signal_at']))
        self.j.create(PAIR, 'market', 'sell', .01, 2000, body['params'])

        reopened = FakeApi()
        reopened.orders = self.api.orders
        journal = WireJournal(self.db, binding, reopened)
        journal.install()
        with journal.operation('qf-already-submitted', mixed):
            result = reopened.create_order(PAIR, 'market', 'sell', .01, 2000, params)
        self.assertEqual(result['id'], '1')
        self.assertEqual(reopened.calls, 0)
        self.assertEqual(reopened.lookups, 1)

    def test_signed_retirement_wire_uses_original_reduce_and_recovers_without_repost(self):
        binding = dict(BIND, package_sha256='d' * 64,
                       account_gate_scope=dict(BIND['account_gate_scope'], source_commit='1' * 40))
        self.j.binding = binding
        self.j.control_path = self.root / 'entry_gate.json'
        instant = datetime.now(timezone.utc)
        then = (instant - timedelta(seconds=1)).isoformat().replace('+00:00', 'Z')
        end = (instant + timedelta(seconds=15)).isoformat().replace('+00:00', 'Z')
        switch = dict(enabled=True, run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                      source_commit=binding['account_gate_scope']['source_commit'])
        atomic(self.root / 'owner_live_switch.json', switch)
        plan = dict(retirement_sha256='c' * 64, writer_run_id=binding['run_id'],
                    writer_package_sha256=binding['package_sha256'], execute_at=then, expires_at=end,
                    order_type='market')
        control = dict(run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                       observed_at=then, valid_until=end, reconciliation='PASS', new_entries_allowed=False,
                       live_retirement=plan)
        atomic(self.j.control_path, control)
        seed = dict(kind='EXIT', pair=PAIR, signal_at=then, trade_id=1, rate='2000',
                    retirement_sha256=plan['retirement_sha256'])
        for name, kind, reduce_only, expected_pin in (
            ('limit', 'limit', True, plan['retirement_sha256']),
            ('non-reducing', 'market', False, plan['retirement_sha256']),
            ('different-pin', 'market', True, 'd' * 64),
        ):
            with self.subTest(name=name), self.j.operation('qf-' + name, dict(seed, retirement_sha256=expected_pin)):
                with self.assertRaisesRegex(WireRejected, 'retirement_authority_closed'):
                    self.api.create_order(PAIR, kind, 'sell', .01, 2000, {'reduceOnly': reduce_only})
        self.assertEqual(self.api.calls, 0)
        self.api.timeout = True
        self.api.missing = True
        with self.j.operation('qf-signed-close', seed), self.assertRaisesRegex(WireError, 'no_resubmit'):
            self.api.create_order(PAIR, 'market', 'sell', .01, 2000, {'reduceOnly': True})
        atomic(self.root / 'owner_live_switch.json', dict(switch, enabled=False))
        self.api.missing = False
        with self.j.operation('qf-signed-close', seed):
            self.assertEqual(self.api.create_order(PAIR, 'market', 'sell', .01, 2000, {'reduceOnly': True})['id'], '1')
        with self.j.operation('qf-disabled-close', seed), self.assertRaisesRegex(WireRejected, 'retirement_authority_closed'):
            self.api.create_order(PAIR, 'market', 'sell', .01, 2000, {'reduceOnly': True})
        self.assertEqual(self.api.calls, 1)

    def test_signed_retirement_uses_sdk_exit_reason_after_natural_exits(self):
        from executor.freqtrade_bootstrap import SIGNED_RETIREMENT_EXIT_REASON, install_signed_retirement
        from freqtrade.enums import ExitCheckTuple, ExitType

        natural = ExitCheckTuple(ExitType.STOP_LOSS)
        strategy = NS(should_exit=Mock(return_value=[natural]))
        guard = NS(active_retirement=Mock(return_value=None))
        bot = NS(strategy=strategy, _qf_live_wire=self.j)
        trade = NS(has_open_orders=False, has_open_sl_orders=False)
        original = strategy.should_exit
        install_signed_retirement(bot, guard)
        self.assertEqual(strategy.should_exit(trade, 2000), [natural])
        original.assert_called_once_with(trade, 2000)

        guard.active_retirement.return_value = {'retirement_sha256': 'c' * 64}
        for attribute in ('has_open_orders', 'has_open_sl_orders'):
            with self.subTest(attribute=attribute):
                setattr(trade, attribute, True)
                self.assertEqual(strategy.should_exit(trade), [natural])
                setattr(trade, attribute, False)
        self.api.timeout = True
        self.api.missing = True
        with self.assertRaisesRegex(WireError, 'no_resubmit'):
            self.submit()
        self.assertEqual(strategy.should_exit(trade), [natural])
        with self.j.tx() as connection:
            connection.execute("UPDATE live_wire_v1 SET state='ADOPTED'")
        exits = strategy.should_exit(trade)
        self.assertEqual(exits[0], natural)
        self.assertEqual(exits[1].exit_type, ExitType.FORCE_EXIT)
        self.assertEqual(exits[1].exit_reason, SIGNED_RETIREMENT_EXIT_REASON)
        with patch('executor.freqtrade_bootstrap.sqlite3.connect', side_effect=sqlite3.OperationalError('fixture lock')):
            self.assertEqual(strategy.should_exit(trade), [natural])

    def test_guard_uses_only_fresh_signed_retirement_from_original_control(self):
        from executor.freqtrade_bootstrap import EntryGuard

        path = self.root / 'entry_gate.json'
        binding = dict(BIND, package_sha256='d' * 64)
        guard = EntryGuard(binding, path, self.root)
        guard.control_owner = self.root.stat().st_uid
        now = datetime.now(timezone.utc)
        then = (now - timedelta(seconds=2)).isoformat()
        later = (now + timedelta(seconds=12)).isoformat()
        plan = dict(writer_run_id=binding['run_id'], writer_package_sha256=binding['package_sha256'],
                    execute_at=then, expires_at=later, order_type='market')
        control = dict(run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                       observed_at=then, valid_until=later, reconciliation='PASS', new_entries_allowed=False,
                       live_retirement=plan, account_gate={'live_enabled': True})
        atomic(path, control)
        self.assertEqual(guard.active_retirement(), plan)
        for changed in (dict(valid_until=then), dict(account_gate={'live_enabled': False}),
                        dict(live_retirement=dict(plan, writer_run_id='foreign'))):
            atomic(path, dict(control, **changed))
            self.assertIsNone(guard.active_retirement())

    def test_real_sdk_retirement_exit_reaches_the_same_wire_as_a_market_reduction(self):
        from executor.freqtrade_bootstrap import (EntryGuard, LIVE_RETIREMENT_RUNTIME_SCHEMA,
                                                   execute_native_exit, install_signed_retirement)
        from freqtrade.enums import TradingMode
        from freqtrade.freqtradebot import FreqtradeBot
        import pandas as pd

        binding = dict(BIND, package_sha256='d' * 64, strategy_class='RetirementFixture', pairs=[PAIR],
                       account_gate_scope=dict(BIND['account_gate_scope'], source_commit='1' * 40))
        self.j.binding = binding
        self.j.control_path = self.root / 'entry_gate.json'
        guard = EntryGuard(binding, self.j.control_path, self.root,
                           maintenance={'schema': LIVE_RETIREMENT_RUNTIME_SCHEMA})
        guard.control_owner = self.root.stat().st_uid
        del self.j.entry_allowed
        self.j.entries_disabled = True
        now = datetime.now(timezone.utc)
        then = (now - timedelta(seconds=2)).isoformat().replace('+00:00', 'Z')
        later = (now + timedelta(seconds=12)).isoformat().replace('+00:00', 'Z')
        plan = dict(writer_run_id=binding['run_id'], writer_package_sha256=binding['package_sha256'],
                    execute_at=then, expires_at=later, order_type='market', retirement_sha256='c' * 64)
        atomic(self.j.control_path, dict(run_id=binding['run_id'], package_sha256=binding['package_sha256'],
               observed_at=then, valid_until=later, reconciliation='PASS', new_entries_allowed=False,
               live_retirement=plan, account_gate={'live_enabled': True}))
        atomic(self.root / 'owner_live_switch.json', dict(enabled=True, run_id=binding['run_id'],
               package_sha256=binding['package_sha256'], source_commit=binding['account_gate_scope']['source_commit']))
        self.assertFalse(self.j.entry_allowed())
        self.assertEqual(guard.allow(), (False, 'native_live_maintenance_entries_closed'))
        original_fill = NS(ft_trade_id=7, ft_pair=PAIR, ft_is_open=False, status='closed',
                           ft_order_side='buy', filled=.01)
        trade = NS(id=7, pair=PAIR, strategy=binding['strategy_class'], amount=.01, leverage=1,
                   is_open=True, is_short=False, entry_side='buy', exit_side='sell', orders=[original_fill],
                   has_open_orders=False, has_open_sl_orders=False,
                   date_last_filled_utc=now, set_funding_fees=Mock())
        strategy = NS(should_exit=Mock(return_value=[]), order_types={'exit': 'limit'},
                      order_time_in_force={'exit': 'GTC'}, confirm_trade_exit=Mock(return_value=True), timeframe='1h')
        previous_candle = pd.Timestamp(now).floor('h') - pd.Timedelta(hours=1)
        bot = NS(strategy=strategy, trading_mode=TradingMode.FUTURES, _qf_live_wire=self.j, _qf_binding=binding,
                 _exit_reason_cache={}, _notify_exit=Mock(), update_trade_state=Mock(),
                 get_valid_price=Mock(return_value=2000), cancel_stoploss_on_exchange=Mock(return_value=trade),
                 _safe_exit_amount=Mock(return_value=.01),
                 dataprovider=NS(get_analyzed_dataframe=Mock(return_value=(pd.DataFrame({'date': [previous_candle]}), None))))

        def create_order(**order):
            self.assertEqual(guard.validate_order(order, exchange=bot.exchange), (True, 'REDUCING_ORDER'))
            client, seed = seed_for(bot, order, guard.context.get())
            with self.j.operation(client, seed):
                return self.api.create_order(order['pair'], order['ordertype'], order['side'],
                                             order['amount'], order['rate'], {'reduceOnly': order['reduceOnly']})

        bot.exchange = NS(create_order=create_order, get_funding_fees=Mock(return_value=0))
        install_signed_retirement(bot, guard)
        check, = bot.strategy.should_exit(trade)
        with (patch('freqtrade.persistence.Trade.get_open_trades', return_value=[trade]),
              patch('freqtrade.persistence.Trade.commit')):
            self.assertTrue(execute_native_exit(bot, trade, 2000, check, guard, None, FreqtradeBot.execute_trade_exit))
        self.assertEqual(self.api.calls, 1)
        self.assertEqual(strategy.confirm_trade_exit.call_args.kwargs['order_type'], 'market')
        with self.j.tx() as connection:
            client, body, seed = connection.execute('SELECT client_id,body,seed FROM live_wire_v1').fetchone()
        self.assertTrue(client.startswith('qf-x-'))
        self.assertEqual(json.loads(seed)['retirement_sha256'], plan['retirement_sha256'])
        self.assertIs(json.loads(body)['params']['reduceOnly'], True)

    def test_admission_expired_before_wire_call_makes_no_vendor_call(self):
        guard = copy.deepcopy(BIND)
        guard['expires_at'] = '2026-11-07T00:00:00Z'
        guard['live_entry_admission'] = {'valid_until': '2026-11-06T09:00:00Z'}
        self.j.binding = guard
        del self.j.entry_allowed
        native_check = self.j.entry_allowed

        def check_after_reserve():
            with closing(sqlite3.connect(self.db)) as c:
                self.assertEqual(c.execute('SELECT state FROM live_wire_v1').fetchone()[0], 'SUBMITTING')
            return native_check()

        with patch('executor.live_orders_v1.datetime') as clock, patch.object(self.j, 'entry_allowed', side_effect=check_after_reserve):
            clock.now.return_value = datetime(2026, 11, 6, 9, tzinfo=timezone.utc)
            with self.assertRaisesRegex(WireRejected, 'entry_authority_closed'):
                self.submit()
        self.assertEqual(self.api.calls, 0)

    def test_unknown_needs_expired_frozen_signature_and_distinct_negative_queries(self):
        from ccxt import OrderNotFound
        self.api.timeout=True;self.api.missing=True
        with self.assertRaises(WireError):self.submit()
        self.j.api.fetch_order=lambda *a:(_ for _ in()).throw(OrderNotFound('binance {"code":-2011,"msg":"synthetic not found"}'))
        with sqlite3.connect(self.db)as c:body=self.j.row(c,'qf-fixture')['body']
        sent=body['params']['timestamp']
        self.api.now_ms=sent+9999;self.assertFalse(self.j.absent_after_window('qf-fixture',body))
        self.api.now_ms=sent+10000;self.assertFalse(self.j.absent_after_window('qf-fixture',body))
        self.assertFalse(self.j.absent_after_window('qf-fixture',body))
        self.api.now_ms=sent+15000
        with self.assertRaises(WireNotFound):self.j.lookup('qf-fixture',body)
        self.assertTrue(self.j.absent_after_window('qf-fixture',body))
        with sqlite3.connect(self.db)as c:
            proof=json.loads(c.execute('SELECT proof FROM live_wire_no_orders_v1 WHERE client_id=?',('qf-fixture',)).fetchone()[0])
        self.assertEqual(proof['kind'],'EXPIRED_WINDOW_NOT_FOUND')
        self.assertIsNone(proof['venue_error_code'])
        with self.assertRaises(WireRejected):self.submit()
        self.assertEqual(self.api.calls,1)

    def test_query_after_retention_boundary_never_proves_absence(self):
        self.api.timeout=True;self.api.missing=True
        with self.assertRaises(WireError):self.submit()
        with sqlite3.connect(self.db)as c:body=self.j.row(c,'qf-fixture')['body']
        self.api.now_ms=body['params']['timestamp']+3*86400000
        self.assertFalse(self.j.absent_after_window('qf-fixture',body));self.assertEqual(self.api.calls,1)

    def test_definite_exit_rejection_advances_only_that_exit_attempt(self):
        from ccxt import InvalidOrder,OrderNotFound
        trade=NS(id=7,pair=PAIR,entry_side='buy',orders=[])
        bot=NS(_qf_live_wire=self.j,_qf_binding=BIND)
        kw={'pair':PAIR,'rate':2000,'side':'sell','reduceOnly':True}
        with patch('freqtrade.persistence.Trade.get_open_trades',return_value=[trade]):
            first,seed=seed_for(bot,kw,None)
            with self.j.operation(first,seed):
                self.j.create=lambda *a:(_ for _ in()).throw(InvalidOrder('binance {"code":-2022,"msg":"synthetic rejection"}'))
                self.api.fetch_order=lambda *a:(_ for _ in()).throw(OrderNotFound('synthetic -2013'))
                with self.assertRaises(WireRejected):self.api.create_order(PAIR,'limit','sell',.01,2000,{'reduceOnly':True})
            with sqlite3.connect(self.db)as c:
                proof=json.loads(c.execute('SELECT proof FROM live_wire_no_orders_v1 WHERE client_id=?',(first,)).fetchone()[0])
            self.assertEqual(proof['venue_error_code'],-2022)
            second,new_seed=seed_for(bot,kw,None);self.assertNotEqual(first,second)
            self.j.create=FakeApi.create_order.__get__(self.api,FakeApi)
            with self.j.operation(second,new_seed):
                self.assertEqual(self.api.create_order(PAIR,'limit','sell',.01,2000,{'reduceOnly':True})['id'],'1')
            self.assertEqual(self.api.calls,1)

    def test_unknown_recovery_does_not_block_a_later_known_response(self):
        self.api.timeout=True;self.api.missing=True
        with self.assertRaises(WireError):self.submit('qf-first')
        self.api.missing=False;self.api.timeout=False;self.submit('qf-second')
        processed=[]
        def recover(client,*args):
            processed.append(client)
            if client=='qf-first':raise WireNotFound('synthetic')
        self.j.recover_one=recover
        self.assertEqual(self.j.recover(NS(),NS(),NS()),['qf-first'])
        self.assertEqual(processed,['qf-second','qf-first']);self.assertEqual(self.api.calls,2)


class ActualVendorContract(unittest.TestCase):
    def test_live_market_loading_uses_only_usdm_in_actual_sync_and_async_ccxt(self):
        import asyncio
        from ccxt import binance
        from ccxt.async_support import binance as AsyncBinance
        from executor.freqtrade_consumer import config_for
        options=config_for({'timeframe':'1h','pairs':[PAIR],'leverage_max':1},'LIVE')['exchange']['ccxt_config']
        def response(url,method='GET',headers=None,body=None):
            seen.append((method,url))
            return {'symbols':[],'serverTime':1234567890000}
        async def asynchronous(config):
            api=AsyncBinance(config)
            async def fetch(*a,**k):return response(*a,**k)
            api.fetch=fetch
            try:await api.fetch_markets()
            finally:await api.close()
        for asynchronous_mode in (False,True):
            for old_defaults in (True,False):
                config=json.loads(json.dumps(options));seen=[]
                if old_defaults:config['options'].pop('fetchMarkets')
                if asynchronous_mode:asyncio.run(asynchronous(config))
                else:
                    api=binance(config);api.fetch=response;api.fetch_markets()
                markets=[url for method,url in seen if url.endswith('/exchangeInfo')]
                if old_defaults:
                    self.assertEqual(len(markets),3)
                    self.assertIn('https://dapi.binance.com/dapi/v1/exchangeInfo',markets)
                else:
                    self.assertEqual(markets,['https://fapi.binance.com/fapi/v1/exchangeInfo'])
                    self.assertTrue(all(method=='GET' and url.startswith('https://fapi.binance.com/')
                                        for method,url in seen))

    def test_official_stdin_configuration_keeps_frozen_exchange_and_account_limits(self):
        import io
        from freqtrade.configuration.load_config import load_from_files
        from executor import freqtrade_bootstrap as B
        from executor.freqtrade_consumer import config_for
        fragment = {'timeframe': '1h', 'pairs': [PAIR], 'trading_mode': 'futures',
                    'margin_mode': 'isolated', 'leverage_max': 1}
        public = config_for(fragment, 'LIVE')
        credentials={'key':'SYNTHETIC_KEY','secret':'SYNTHETIC_SECRET'}
        with tempfile.TemporaryDirectory()as directory:
            source=Path(directory)/'config.json';source.write_text(json.dumps(public));before=source.read_bytes()
            # Reproduce the actual vendor behavior, without any account/API call.
            with patch.object(sys,'stdin',io.StringIO(json.dumps({'exchange':credentials}))):
                broken=load_from_files([str(source),'-'])
            self.assertNotIn('name',broken['exchange']);self.assertNotIn('max_open_trades',broken)
            with patch.object(B,'read_json',side_effect=lambda _:json.loads(source.read_bytes())):
                stream=B.live_config_stream(credentials)
            with patch.object(sys,'stdin',stream):loaded=load_from_files([str(source),'-'])
            self.assertEqual(loaded['exchange'],dict(public['exchange'],**credentials))
            for key in ('dry_run','trading_mode','margin_mode','available_capital','stake_amount','max_open_trades','pairlists'):
                self.assertEqual(loaded[key],public[key])
            self.assertEqual(source.read_bytes(),before)

    def test_real_nanosecond_identity_is_exact_and_contract_serializable(self):
        from executor.live_credentials_v1 import identity
        from producer.contract_v1 import canonical
        value=identity(NS(st_dev=64771,st_ino=100000,st_size=463,
            st_mtime_ns=1793955600123456789,st_ctime_ns=1793955600987654321))
        self.assertEqual(value['mtime_ns'],'1793955600123456789')
        self.assertEqual(json.loads(canonical(value)),value)
    def test_installed_ccxt_honors_frozen_timestamp_and_queries_client_id(self):
        from ccxt import binance
        from urllib.parse import parse_qs,urlsplit
        api=binance({'apiKey':'SYNTHETIC_KEY','secret':'SYNTHETIC_SECRET',
                     'options':{'defaultType':'future','timeDifference':1234}})
        signed=api.sign('order',['fapiPrivate'],'POST',{'symbol':'ETHUSDT','side':'BUY','type':'LIMIT',
            'quantity':'.01','price':'2000','timestamp':1234567890000,'recvWindow':5000,'newClientOrderId':'synthetic'})
        args=parse_qs(signed['body']or urlsplit(signed['url']).query)
        self.assertEqual(args['timestamp'],['1234567890000']);self.assertEqual(args['recvWindow'],['5000'])
        market={'id':'ETHUSDT','symbol':PAIR,'type':'swap','spot':False,'margin':False,'swap':True,
                'future':False,'option':False,'linear':True,'inverse':False,'contract':True,'settle':'USDT'}
        api.load_markets=lambda *a:None;api.market=lambda *a:market
        seen=[]
        api.fapiPrivateGetOrder=lambda request:seen.append(request)or{'orderId':1}
        api.parse_order=lambda result,market:result
        result=api.fetch_order(None,PAIR,{'origClientOrderId':'synthetic'})
        self.assertEqual(result['orderId'],1);self.assertEqual(seen[0]['origClientOrderId'],'synthetic')


class Venue(unittest.TestCase):
    def test_original_capacity_blocker_survives_live_venue_refresh(self):
        from executor.live_account_v1 import LiveAccountRoot
        from executor.position_policy import dynamic_policy

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve()
            base = path / ('a' * 64)
            (base / 'state').mkdir(parents=True)
            (base / 'control').mkdir()
            body = dict(run_id='live-' + 'b' * 32, package_sha256=base.name,
                        execution_version='c' * 40, client_order_id='fixture',
                        intent_id='d' * 64, signal_at='2026-11-06T09:00:00Z')
            atomic(base / 'state/account_request.json', {'schema_version': 1, 'intent': body}, mode=0o444)
            with closing(sqlite3.connect(base / 'state/entry_attempts.sqlite3')) as worker, worker:
                worker.execute('CREATE TABLE account_native_requests (client_id TEXT, phase TEXT)')
                worker.execute("INSERT INTO account_native_requests VALUES ('fixture','REQUESTED')")
            adapter = LiveAccountRoot.__new__(LiveAccountRoot)
            adapter.base, adapter.uid, adapter.clock = base, path.stat().st_uid, lambda: NOW
            adapter.owner = adapter.uid
            adapter.consumer, adapter.incident, adapter.venue_orders = NS(directory=path), None, {}
            adapter.record = {**BIND, 'run_id': body['run_id'], 'package_sha256': base.name}
            adapter.cfg = dict(credentials_file='fixture', credentials_identity='fixture', exchange='binance',
                               account_id='fixture', source_commit=body['execution_version'],
                               signal_ttl_seconds=60, account_policy=dynamic_policy())
            venue = dict(quantities={}, pair_notionals={}, open_orders=[], modes_ok=True,
                         equity='100', position_margin='0', available_balance='100',
                         observed_at=body['signal_at'], sources=[])
            def snapshot(*, combined_account_modes):
                self.assertIs(combined_account_modes, True)
                return dict(venue)

            adapter.reader_factory = lambda *args, **kwargs: NS(
                snapshot=snapshot, permissions=lambda: {'read': True}, sources=[],
                read=lambda endpoint, params: [])  # no transfers
            account = dict(day_start_equity='100', peak_equity='100', risk_day='2026-11-06',
                           day_halt=False, drawdown_halt=False)
            reserve = Mock(return_value={'state':'REJECTED', 'reason':'FIXTURE_NO_ORDER'})
            adapter.gate = NS(scope='fixture', tx=lambda: nullcontext(NS(execute=lambda *_: [])),
                              snapshot=lambda: {'account': dict(account, observation=None)},
                              observe_account=lambda _, **__: account, set_live_enabled=Mock(),
                              flow_cursor=lambda: None, flow_seed_ms=lambda: None, apply_external_flows=lambda *_, **__: 0,
                              unreflected_reservations=lambda: 0, reserve_intent=reserve)
            adapter.enabled = lambda: True
            adapter.reconcile = Mock()
            adapter.worker_row = lambda *_: ({'body': body, 'phase': 'REQUESTED'}, None)
            native = {'trades': [], 'orders': []}
            for capacity_blocked in (True, False):
                with self.subTest(capacity_blocked=capacity_blocked):
                    reserve.reset_mock()
                    adapter.reconcile.reset_mock()
                    control = {'new_entries_allowed': False, 'live_candidate_entry_eligible': True}
                    if capacity_blocked:
                        control['capacity_blocker'] = 'native_state_or_host_memory_reserve'
                    result = adapter.update(native, control, None)
                    self.assertEqual(control['reconciliation'], 'PASS')
                    self.assertEqual(reserve.call_count, 0 if capacity_blocked else 1)
                    self.assertEqual(control['new_entries_allowed'], not capacity_blocked)
                    self.assertEqual(result['permit_state'], 'WAIT' if capacity_blocked else 'REJECTED')
                    adapter.reconcile.assert_called_once()

            adapter.record['expires_at'] = '2026-11-07T00:00:00Z'
            deadline = '2026-11-06T09:00:02Z'
            adapter.record['live_entry_admission'] = {'valid_until': deadline}
            adapter.consumer.live_entry_authorized = Mock(return_value=False)
            reserve.reset_mock()
            result = adapter.update(native, {'live_candidate_entry_eligible': True}, None)
            self.assertEqual(result['permit_state'], 'WAIT')
            reserve.assert_not_called()

            adapter.consumer.live_entry_authorized.return_value = True
            reserve.return_value = {'state': 'SUBMITTING'}
            adapter.gate.revalidate_unconsumed_permit = Mock(return_value={'allowed': True})
            result = adapter.update(native, {'live_candidate_entry_eligible': True}, None)
            self.assertEqual(result['permit_state'], 'AUTHORIZED')
            permit = json.loads((base / 'control/account_permit.json').read_bytes())
            self.assertEqual(permit['valid_until'], deadline)

    def test_local_closed_but_venue_still_open_keeps_reconciliation_closed(self):
        native={'trades':[], 'orders':[{'order_id':'7','ft_pair':PAIR,
            'ft_is_open':False,'filled':'0'}]}
        venue={'quantities':{},'open_orders':[{'orderId':7,'symbol':'ETHUSDT',
            'executedQty':'0','status':'NEW'}],'modes_ok':True}
        checked=reconcile(native,venue)
        self.assertFalse(checked['reconciled'])
        self.assertEqual(checked['unknown_orders'],1)
        from executor.live_account_v1 import LiveAccountRoot
        from executor.account_native_root import NativeAccountRoot
        root=LiveAccountRoot.__new__(LiveAccountRoot)
        root.reconciled=checked['reconciled']
        with patch.object(NativeAccountRoot,'reconcile',side_effect=AssertionError('must retain reservations')):
            self.assertIsNone(root.reconcile({}))

    def test_unknown_exposure_and_wrong_modes_close_new_entries(self):
        native={'trades':[],'orders':[]};venue={'quantities':{},'open_orders':[],'modes_ok':True}
        self.assertTrue(reconcile(native,venue)['reconciled'])
        self.assertFalse(reconcile(native,dict(venue,quantities={PAIR:'1'}))['reconciled'])
        self.assertFalse(reconcile(native,dict(venue,modes_ok=False))['reconciled'])
    def test_same_numeric_order_id_on_distinct_symbols_is_not_global_identity(self):
        pairs=[PAIR,'SOL/USDT:USDT']
        native={'trades':[],'orders':[{'order_id':'7','ft_pair':p,'ft_is_open':True,'filled':'0'}for p in pairs]}
        venue={'quantities':{},'open_orders':[{'orderId':7,'symbol':p.split('/')[0]+'USDT','executedQty':'0'}for p in pairs],'modes_ok':True}
        self.assertTrue(reconcile(native,venue)['reconciled'])
        venue['open_orders'][1]['symbol']='BTCUSDT'
        self.assertFalse(reconcile(native,venue)['reconciled'])
    def test_conditional_index_is_explicit_and_requires_a_successful_empty_array(self):
        from urllib.parse import urlsplit

        response=Mock(status=200)
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        transport=Mock();transport.open.return_value=response
        with patch('executor.live_venue_v1.load_protected',return_value={'key':'TEST','secret':'TEST'}):
            reader=BinanceReads('/not-read',opener=transport,clock=lambda:1)
        for raw,reason in ((b'{"orders":[]}', 'schema'),(b'[{"algoId":42}]', 'present')):
            with self.subTest(reason=reason),self.assertRaisesRegex(ReadError,reason):
                response.read.return_value=raw
                reader.require_no_conditional_orders()
        response.read.return_value=b'[]'
        proof=reader.require_no_conditional_orders()
        req=transport.open.call_args.args[0]
        self.assertEqual(req.get_method(),'GET')
        self.assertEqual(urlsplit(req.full_url).path,'/fapi/v1/openAlgoOrders')
        self.assertNotIn('symbol=',req.full_url)
        self.assertEqual(proof,reader.sources[-1])
        self.assertEqual(proof['body_base64'],'W10=')

    def test_private_reader_has_only_get_allowlist_and_no_redirect_or_secret_output(self):
        class Response:
            status=200
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return b'{"dualSidePosition":false}'
        class Transport:
            def open(self,request,timeout):
                self.request=request;return Response()
        transport=Transport()
        with patch('executor.live_venue_v1.load_protected',return_value={'key':'SYNTHETIC_KEY','secret':'SYNTHETIC_SECRET'}):
            r=BinanceReads('/never-real',opener=transport,clock=lambda:1)
        r.read('/fapi/v1/positionSide/dual')
        self.assertEqual(transport.request.method,'GET')
        self.assertNotIn('SYNTHETIC_KEY',json.dumps(r.sources));self.assertNotIn('signature=',json.dumps(r.sources))
        with self.assertRaisesRegex(ReadError,'endpoint'):r.read('/fapi/v1/order/POST')
        r.read('/sapi/v1/asset/wallet/balance', {'quoteAsset': 'USDT'})
        self.assertEqual(transport.request.method, 'GET')
        self.assertTrue(transport.request.full_url.startswith('https://api.binance.com/sapi/v1/asset/wallet/balance?'))
        with self.assertRaisesRegex(ReadError, 'parameters'):
            r.read('/sapi/v1/asset/wallet/balance', {'needBalanceDetail': 'true'})
        with self.assertRaisesRegex(ReadError, 'endpoint'):
            r.read('/sapi/v1/asset/transfer')

    def test_live_snapshot_combines_modes_and_retains_original_receipts(self):
        from io import BytesIO
        from urllib.parse import urlsplit

        class Response(BytesIO):
            status = 200

        snapshots = {
            '/fapi/v3/positionRisk': [{'symbol': 'ETHUSDT', 'positionAmt': '1',
                                      'notional': '20', 'positionSide': 'BOTH'}],
            '/fapi/v1/openOrders': [],
            '/fapi/v1/symbolConfig': [{'symbol': 'ETHUSDT', 'leverage': 2,
                                       'marginType': 'ISOLATED'}],
            '/fapi/v3/account': {'totalMarginBalance': '100',
                                 'totalPositionInitialMargin': '10', 'availableBalance': '90'},
            '/fapi/v1/accountConfig': {'dualSidePosition': False, 'multiAssetsMargin': False},
            '/fapi/v1/positionSide/dual': {'dualSidePosition': False},
            '/fapi/v1/multiAssetsMargin': {'multiAssetsMargin': False},
        }
        calls = []

        def respond(request, timeout):
            path = urlsplit(request.full_url).path
            calls.append(path)
            self.assertEqual(request.get_method(), 'GET')
            return Response(json.dumps(snapshots[path]).encode())

        with patch('executor.live_venue_v1.load_protected',
                   return_value={'key': 'TEST', 'secret': 'TEST'}):
            reader = BinanceReads('/fixture', opener=NS(open=respond))
        legacy = reader.snapshot()
        self.assertEqual(calls[2:4], ['/fapi/v1/positionSide/dual', '/fapi/v1/multiAssetsMargin'])
        self.assertEqual(len(calls), 6)
        calls.clear()
        combined = reader.snapshot(combined_account_modes=True)
        self.assertEqual(calls, [
            '/fapi/v3/positionRisk', '/fapi/v1/openOrders', '/fapi/v1/accountConfig',
            '/fapi/v1/symbolConfig', '/fapi/v3/account',
        ])
        self.assertEqual([record['endpoint'] for record in combined['sources']], calls)
        for field in ('modes_ok', 'positions', 'quantities', 'pair_notionals',
                      'open_orders', 'equity', 'position_margin', 'available_balance'):
            self.assertEqual(combined[field], legacy[field], field)
        self.assertTrue(combined['modes_ok'])
        for invalid in (
            {'dualSidePosition': True, 'multiAssetsMargin': False},
            {'dualSidePosition': False, 'multiAssetsMargin': True},
            {'dualSidePosition': False},
            {'dualSidePosition': 0, 'multiAssetsMargin': False},
        ):
            with self.subTest(account_config=invalid):
                snapshots['/fapi/v1/accountConfig'] = invalid
                calls.clear()
                self.assertFalse(reader.snapshot(combined_account_modes=True)['modes_ok'])
                self.assertNotIn('/fapi/v1/positionSide/dual', calls)
                self.assertNotIn('/fapi/v1/multiAssetsMargin', calls)
        snapshots['/fapi/v1/accountConfig'] = []
        with self.assertRaisesRegex(ReadError, 'live_read_account_schema'):
            reader.snapshot(combined_account_modes=True)


class CommissionRead(unittest.TestCase):
    def reader(self,values):
        calls=[];rows=iter(values)
        class Transport:
            def open(self,request,timeout):
                calls.append(request);body=json.dumps(next(rows)).encode()
                class Response:
                    status=200
                    def __enter__(self):return self
                    def __exit__(self,*args):pass
                    def read(self,n):return body
                return Response()
        with patch('executor.live_venue_v1.load_protected',return_value={
                'key':'SYNTHETIC_FEE_KEY','secret':'SYNTHETIC_FEE_SECRET'}):
            client=BinanceReads('/never-real-fee-key',opener=Transport(),clock=lambda:1)
        return client,calls

    def test_current_commission_keeps_exact_per_symbol_original_without_renewing_history(self):
        values=[{'symbol':s,'makerCommissionRate':'-0.000100','takerCommissionRate':'0.000500',
                 'rpiCommissionRate':'0.000050'}for s in('ETHUSDT','SOLUSDT')]
        client,calls=self.reader(values);first=client.commission('ETHUSDT');second=client.commission('SOLUSDT')
        self.assertEqual((first['maker_rate'],second['taker_rate']),('-0.000100','0.000500'))
        self.assertEqual(len(first['sources']),1);self.assertEqual(len(second['sources']),1)
        import base64
        self.assertEqual(json.loads(base64.b64decode(second['sources'][0]['body_base64'])),values[1])
        self.assertTrue(all(request.method=='GET'for request in calls))
        self.assertTrue(all('/fapi/v1/commissionRate?'in request.full_url for request in calls))
        self.assertNotIn('valid_until',first);self.assertNotIn('actual_fee',first)
        self.assertNotIn('SYNTHETIC_FEE',json.dumps([first,second]))
        self.assertNotIn('signature=',json.dumps(client.sources))

    def test_missing_mismatched_or_nonfinite_fees_do_not_become_a_default_projection(self):
        valid={'symbol':'ETHUSDT','makerCommissionRate':'0.0002','takerCommissionRate':'0.0005'}
        for value in ({},dict(valid,symbol='SOLUSDT'),dict(valid,makerCommissionRate='NaN'),
                      dict(valid,takerCommissionRate='bad'),dict(valid,takerCommissionRate=True)):
            with self.subTest(value=value):
                reader,calls=self.reader([value])
                with self.assertRaises(ReadError):reader.commission('ETHUSDT')
                self.assertEqual(len(calls),1);self.assertEqual(len(reader.sources),1)
        reader,calls=self.reader([])
        with self.assertRaises(ReadError):reader.commission('ETH/USDT')
        self.assertEqual(calls,[])

    def test_truncated_fee_response_is_a_classified_read_failure(self):
        from http.client import HTTPResponse
        from io import BytesIO
        from urllib.error import HTTPError

        reader,_=self.reader([])
        for status, code in (('200 OK','live_read_network'),('429 Too Many Requests','live_read_http_429')):
            with self.subTest(status=status):
                body = BytesIO(f'HTTP/1.1 {status}\r\nTransfer-Encoding: chunked\r\n\r\n'.encode()
                               + b'20\r\n{"symbol":"ETH')
                response = HTTPResponse(NS(makefile=lambda *a,**k: body))
                response.begin()
                reply = Mock(return_value=response)
                if response.status == 429:
                    reply.side_effect = HTTPError('https://fixture.invalid', 429, 'quota', response.headers, response)
                reader.opener = NS(open=reply)
                with self.assertRaisesRegex(ReadError,code) as error:
                    reader.commission('ETHUSDT',timeout=3)
                self.assertEqual(error.exception.diagnostic(),(code,'/fapi/v1/commissionRate','-'))
                self.assertEqual(reply.call_args.kwargs['timeout'],3)
        self.assertEqual(reader.sources,[])


class OfficialOrmRecovery(unittest.TestCase):
    setUp=Wire.setUp
    tearDown=Wire.tearDown
    submit=Wire.submit

    def original_trade_values(self):
        return {'pair':PAIR,'base_currency':'ETH','stake_currency':'USDT','stake_amount':20.0,
            'amount':0.0,'amount_requested':.01,'is_open':True,'fee_open':.0005,'fee_close':.0005,
            'open_rate':2000.0,'open_rate_requested':2000.0,'open_date':'2026-11-06T09:00:00Z',
            'exchange':'binance','strategy':'SyntheticOnly','enter_tag':'fixture','timeframe':60,
            'leverage':1.0,'is_short':False,'trading_mode':'futures','funding_fees':0.0,
            'amount_precision':3,'price_precision':2,'precision_mode':4,'precision_mode_price':4,'contract_size':1.0}

    def test_recovery_uses_real_2026_10_orm_and_never_an_order_post(self):
        from freqtrade.persistence import init_db,Trade,Order
        from sqlalchemy import select
        init_db('sqlite:///'+str(self.root/'trades.live.sqlite'))
        self.seed['trade'] = self.original_trade_values()
        self.api.timeout=True;order=self.submit()
        received=[];account=NS(returned=lambda *args,**kw:received.append((args,kw)))
        try:
            self.j.recover(NS(),NS(db=self.db),account)
            trades=list(Trade.session.scalars(select(Trade)));orders=list(Trade.session.scalars(select(Order)))
            self.assertEqual(len(trades),1);self.assertEqual(len(orders),1)
            self.assertEqual(orders[0].order_id,order['id']);self.assertEqual(trades[0].amount,.01)
            self.assertFalse(self.j.owns_target_trade(trades[0]))
            self.assertEqual(self.api.calls,1);self.assertEqual(len(received),1)
            self.j.recover(NS(),NS(db=self.db),account)
            self.assertEqual(self.api.calls,1);self.assertEqual(len(list(Trade.session.scalars(select(Order)))),1)
        finally:Trade.session.remove()

    def test_net_add_unknown_recovers_the_same_ft11_trade_and_preserves_original_order(self):
        from contextvars import ContextVar
        from threading import Lock
        from executor.account_gate_v1 import stamp
        from executor.account_native_ordinary import reduce_published_target
        from executor.freqtrade_bootstrap import EntryGuard, execute_native_exit
        from executor.live_orders_v1 import seed_for, target_trade_identity
        from freqtrade.enums import TradingMode
        from freqtrade.freqtradebot import FreqtradeBot
        from freqtrade.persistence import Order, Trade, init_db
        from sqlalchemy import select

        init_db('sqlite:///'+str(self.root/'trades.live.sqlite'))
        self.addCleanup(Trade.session.remove)
        self.seed['trade'] = dict(self.original_trade_values(), amount_precision=.001, price_precision=.01)
        now = datetime.now(timezone.utc)
        run = self.j.binding['run_id']
        pin = '8' * 64
        note = dict(revision_sha256=pin, decision_sha256='9' * 64, client_order_id='qf-target-open',
                    action='OPEN', trade_id=None, pair=PAIR, side='buy', amount='0.01',
                    order_type='limit', limit_price='2000', reduce_only=False, position_quantity='0',
                    target_quantity='0.01', in_flight_quantity='0', signal_at=stamp(now),
                    valid_until=stamp(now + timedelta(seconds=15)))
        self.j.binding = dict(self.j.binding, package_sha256='c' * 64,
                              expires_at=stamp(now-timedelta(seconds=1)),
                              account_gate_scope=dict(self.j.binding['account_gate_scope'], source_commit='b' * 40))
        self.j.control_path = self.root / 'entry_gate.json'
        control = dict(run_id=run, package_sha256=self.j.binding['package_sha256'],
                       observed_at=note['signal_at'], valid_until=note['valid_until'],
                       reconciliation='PASS', new_entries_allowed=True, live_rule_revision_sha256=pin,
                       live_rule_execution='SIGNED_NET_TARGET_V1', live_rule_entry_until=note['valid_until'])
        atomic(self.root / 'live_rule_net_activation.json', dict(schema_version=1,run_id=run,
               package_sha256=self.j.binding['package_sha256'],source_commit='b' * 40))
        atomic(self.root / 'owner_live_switch.json', dict(enabled=True, run_id=run, source_commit='b' * 40))
        atomic(self.j.control_path, dict(control, live_target_order=note))
        with self.j.tx() as db:
            db.execute('CREATE TABLE live_rule_cursor (run_id TEXT PRIMARY KEY,revision INTEGER,revision_sha256 TEXT)')
            db.execute('INSERT INTO live_rule_cursor VALUES (?,?,?)', (run, 1, pin))
        self.submit(note['client_order_id'], dict(self.seed, signal_at=note['signal_at'], live_target_order=note))
        received = []
        account = NS(returned=lambda client, order, **kw: received.append((client, order['id'])))
        self.assertEqual(self.j.recover(NS(), NS(db=self.db), account), [])
        trade = Trade.session.scalars(select(Trade)).one()
        self.assertTrue(self.j.owns_target_trade(trade))
        add = dict(note, client_order_id='qf-target-add', action='ADD', trade_id=trade.id,
                   target_trade=target_trade_identity(trade), position_quantity='0.01', target_quantity='0.02')
        atomic(self.j.control_path, dict(control, live_target_order=add))
        kw = dict(pair=PAIR, rate=2000, side='buy', amount=.01, reduceOnly=False)
        client, seed = seed_for(NS(_qf_live_wire=self.j), kw,
                               dict(live_target_order=add, signal_at=add['signal_at'],
                                    client_id=add['client_order_id'], trade=trade))
        self.api.timeout = self.api.missing = True
        with self.assertRaisesRegex(WireError, 'unknown_no_resubmit'):
            self.submit(client, seed)
        self.assertEqual(self.api.calls, 2)
        self.assertEqual([row.order_id for row in trade.orders], ['1'])
        self.api.missing = False
        restarted = WireJournal(self.db, self.j.binding, NS(
            options={}, create_order=Mock(side_effect=AssertionError('NO SECOND CREATE')),
            fetch_order=self.api.fetch_order), control_path=self.j.control_path)
        self.assertEqual(restarted.recover(NS(), NS(db=self.db), account), [])
        self.assertEqual(restarted.recover(NS(), NS(db=self.db), account), [])
        orders = list(Trade.session.scalars(select(Order).order_by(Order.id)))
        self.assertEqual([(order.order_id, order.ft_trade_id) for order in orders],
                         [('1', trade.id), ('2', trade.id)])
        self.assertEqual(Trade.session.scalars(select(Trade)).one().amount, .02)
        self.assertEqual(received, [('qf-target-open', '1'), ('qf-target-add', '2')])
        restarted.api.create_order.assert_not_called()

        reduction = dict(add, client_order_id='qf-target-reduce', action='REDUCE',
                         position_quantity='0.02', target_quantity='0.01', side='sell',
                         rate='2000', leverage='1', reduce_only=True)
        atomic(self.j.control_path, dict(control, live_target_order=reduction, new_entries_allowed=False))
        guard = NS(control=self.j.control_path, context=ContextVar('fixture_exit', default=None),
                   binding=dict(self.j.binding, strategy_class='SyntheticOnly', pairs=[PAIR]))
        exchange = NS(get_funding_fees=lambda **kw: 0)
        bot = NS(exchange=exchange, _qf_live_wire=self.j, _qf_binding=self.j.binding, _exit_lock=Lock(),
                 trading_mode=TradingMode.FUTURES, _exit_reason_cache={},
                 strategy=NS(order_types={'exit': 'limit'}, order_time_in_force={'exit': 'GTC'}))
        bot.get_valid_price = lambda price, rate: price
        bot.cancel_stoploss_on_exchange = lambda original, **kw: original
        bot._safe_exit_amount = lambda original, pair, quantity: quantity
        bot._notify_exit = lambda *args, **kw: None
        bot.update_trade_state = lambda original, oid, order: original.update_trade(
            original.select_order_by_order_id(oid))
        original_exit = FreqtradeBot.execute_trade_exit
        bot.execute_trade_exit = lambda original, price, reason, **kw: execute_native_exit(
            bot, original, price, reason, guard, None, original_exit, **kw)

        def create_order(**kw):
            self.assertEqual(EntryGuard.validate_exit_order(guard, kw, exchange), (True, 'REDUCING_ORDER'))
            with self.j.operation(*seed_for(bot, kw, guard.context.get())):
                return self.api.create_order(kw['pair'], kw['ordertype'], kw['side'],
                                             kw['amount'], kw['rate'], {'reduceOnly': True})

        self.api.timeout = False
        exchange.create_order = create_order
        ordinary = NS(lease=NS(verify=lambda: None), account=NS(owner=os.geteuid()))
        inputs = dict(revision_sha256=pin, decision=dict(state='SIGNALS_EVALUATED',
                       decision_sha256=reduction['decision_sha256'], boundary=reduction['signal_at']))
        wrong_birth = dict(reduction, target_trade=dict(reduction['target_trade'], entry_order_id='99'))
        atomic(self.j.control_path, dict(control, live_target_order=wrong_birth, new_entries_allowed=False))
        self.assertEqual(reduce_published_target(bot, guard, ordinary, inputs)['state'], 'TARGET_REDUCTION_TRADE_UNAVAILABLE')
        self.assertEqual(self.api.calls, 2)
        atomic(self.j.control_path, dict(control, live_target_order=reduction, new_entries_allowed=False))
        self.assertEqual(reduce_published_target(bot, guard, ordinary, inputs),
                         dict(state='TARGET_REDUCTION_NATIVE_RETURNED', accepted=True,
                              client_order_id='qf-target-reduce'))
        self.assertEqual(trade.amount, .01)
        self.assertEqual(self.api.calls, 3)
        self.assertEqual(reduce_published_target(bot, guard, ordinary, inputs)['state'],
                         'TARGET_REDUCTION_ORIGINAL_WIRE_EXISTS')
        self.assertEqual(self.api.calls, 3)

        close = dict(reduction, client_order_id='qf-target-close', action='CLOSE',
                     position_quantity='0.01', target_quantity='0')
        atomic(self.j.control_path, dict(control, live_target_order=close, new_entries_allowed=False))
        protection = Order(order_id='100', ft_pair=PAIR, ft_order_side='stoploss', ft_is_open=True)
        trade.orders.append(protection)
        bot.cancel_stoploss_on_exchange = Mock(side_effect=AssertionError('MUST LEAVE PROTECTION ALONE'))
        self.assertEqual(reduce_published_target(bot, guard, ordinary, inputs)['state'],
                         'TARGET_REDUCTION_WAIT_ORIGINAL_ORDER')
        self.assertEqual(self.api.calls, 3)
        bot.cancel_stoploss_on_exchange.assert_not_called()

        # A due-only permit must use the same original exit hooks even when
        # the signed candle evaluator is outside its decision window.
        trade.orders.remove(protection)
        bot.cancel_stoploss_on_exchange = lambda original, **kw: original
        from executor.account_gate_v1 import digest
        timed = dict(pair=PAIR, trade_id=trade.id, holding='0.010', target_quantity='0.0080', quantity='0.002',
                     boundary=reduction['signal_at'], due_at=stamp(now-timedelta(seconds=1)))
        timed_pin = digest(timed)
        timed_order = dict(reduction, client_order_id='qf-timed-reduce', amount='0.002',
                           position_quantity='0.01', target_quantity='0.008', timed_exit=timed,
                           decision_sha256=timed_pin, targets_sha256=timed_pin)
        timed_inputs = dict(state='VERIFIED_INPUTS', revision_sha256=pin,
                            decision={'state':'SIGNALS_UNAVAILABLE'})
        inconsistent = dict(timed_order, timed_exit=dict(timed, quantity='0.009'))
        atomic(self.j.control_path, dict(control, live_target_order=inconsistent, new_entries_allowed=False))
        self.assertEqual(reduce_published_target(bot, guard, ordinary, timed_inputs)['state'],
                         'TARGET_REDUCTION_NOT_CURRENT')
        self.assertEqual(self.api.calls, 3)
        self.assertEqual(self.j.recover(bot, guard, account), [])
        with self.j.tx() as connection:
            self.assertEqual(self.j.row(connection, 'qf-target-reduce')['state'], 'ADOPTED')
        atomic(self.j.control_path, dict(control, live_target_order=timed_order, new_entries_allowed=False))
        self.assertEqual(reduce_published_target(bot, guard, ordinary, timed_inputs),
                         dict(state='TARGET_REDUCTION_NATIVE_RETURNED', accepted=True,
                              client_order_id='qf-timed-reduce'))
        self.assertEqual(trade.amount, .008)
        self.assertEqual(self.api.calls, 4)
        self.assertEqual(reduce_published_target(bot, guard, ordinary, timed_inputs)['state'],
                         'TARGET_REDUCTION_ORIGINAL_WIRE_EXISTS')
        self.assertEqual(self.api.calls, 4)


def prepare_legacy_live(consumer, digest, *, now, profile):
    """Reconstruct historical LIVE inputs written before first-entry admission."""
    with patch.object(consumer, '_admit_live_preparation', return_value=None):
        return consumer.prepare(digest, now=now, native_profile=profile, execution_mode='LIVE')


class LivePreparation(unittest.TestCase):
    from test_r55_ft10_execution import Preparation as _Preparation
    setUp=_Preparation.setUp
    tearDown=_Preparation.tearDown
    add=_Preparation.add
    def make_profile(self):
        from test_r55_ft10_execution import ROOT,profile
        from tools.build_input_support import build
        from producer.contract_v1 import canonical
        support=self.root/'live-support';hashes=build(ROOT,support,live=True)
        cfg={'schema_version':1,'environment':'LIVE','exchange':'binance','account_id':'fixture',
            'source_commit':'a'*40,'signal_ttl_seconds':60,'daily_diagnostic':False,'legacy_run_ids':[],
            'support_directory':str(support),'support_sha256':hashes,'execution_profile':profile(),
            'credentials_file':'/opt/quant-fabric/09_configs/freqtrade/.env.freqtrade',
            'credentials_identity':{'dev':1,'ino':1,'size':1,'mtime_ns':'1793955600123456789','ctime_ns':'1793955600987654321'},
            'live_switch_file':'/opt/quant-fabric/09_configs/research_executor_v1/live_switch.json'}
        path=self.root/'live-profile.json';path.write_bytes(canonical(cfg));path.chmod(0o600);return path
    def test_ordinary_support_size_bound_and_physical_file_checks(self):
        import os
        from executor.native_prepare_profile import protected, support_file_limit
        from producer.contract_v1 import ContractError
        ordinary='executor/account_native_ordinary.py'
        prepared='qf_daily_support/'+ordinary
        self.assertEqual(support_file_limit(ordinary),200000)
        self.assertEqual(support_file_limit(prepared),200000)
        for other in ('executor/account_native_client.py','evil/'+ordinary,ordinary+'.bak'):
            self.assertEqual(support_file_limit(other),100000)
        root=self.root.resolve()
        file=root/'source.py'
        file.write_bytes(b'x'*200000);file.chmod(0o600)
        self.assertEqual(len(protected(file,owner=os.geteuid(),maximum=support_file_limit(ordinary))),200000)
        with self.assertRaises(ContractError):
            protected(file,owner=os.geteuid(),maximum=support_file_limit('executor/account_native_client.py'))
        file.write_bytes(b'x'*200001)
        with self.assertRaises(ContractError):
            protected(file,owner=os.geteuid(),maximum=support_file_limit(ordinary))
        from executor.freqtrade_native_supervisor import _read
        from executor.freqtrade_bootstrap import NATIVE_BOOTSTRAP_BYTES
        file.write_bytes(b'x'*200000)
        self.assertEqual(len(_read(file,maximum=NATIVE_BOOTSTRAP_BYTES,owner=os.geteuid())),200000)
        file.write_bytes(b'x'*200001)
        with self.assertRaises(Exception):
            _read(file,maximum=NATIVE_BOOTSTRAP_BYTES,owner=os.geteuid())
        file.write_bytes(b'x')
        alias=root/'alias.py';alias.symlink_to(file)
        with self.assertRaises(ContractError):
            protected(alias,owner=os.geteuid(),maximum=support_file_limit(ordinary))
        alias.unlink();os.link(file,alias)
        with self.assertRaises(ContractError):
            protected(file,owner=os.geteuid(),maximum=support_file_limit(ordinary))

    def test_live_prepares_separate_namespace_without_signed_package_or_history_change(self):
        from test_freqtrade_consumer import NOW
        from executor.freqtrade_consumer import Consumer
        from executor.intake_v1 import unpack
        from executor.native_prepare_profile import require_runtime_adapter
        from executor.position_policy import MINIMUM_ENTRY_SIZING, dynamic_policy
        from producer.contract_v1 import canonical
        from test_live_first_entry_v1 import install_holdout_receipt
        d=self.add('2026.10',dynamic=True,evidence={'lookahead':'PASS','recursive':'PASS'})
        profile=self.make_profile()
        profile.write_bytes(canonical(dict(json.loads(profile.read_bytes()),account_policy=dynamic_policy(),
                                           entry_sizing=MINIMUM_ENTRY_SIZING)))
        with self.store.connect()as c:before=c.execute('SELECT manifest,archive FROM packages WHERE digest=?',(d,)).fetchone()
        manifest, files = unpack(before[1])
        install_holdout_receipt(self.c, d, profile, files, NOW, manifest['expires_at'])
        r=self.c.prepare(d,now=NOW,native_profile=profile,execution_mode='LIVE');require_runtime_adapter(r)
        self.assertTrue(r['run_id'].startswith('live-'));self.assertEqual(r['leverage_max'],'EXCHANGE')
        config=json.loads((self.c.directory/d/'input/config.json').read_bytes())
        self.assertIs(config['dry_run'],False);self.assertNotIn('dry_run_wallet',config)
        self.assertNotIn('available_capital',config)
        self.assertEqual((config['stake_amount'],config['max_open_trades']),(0.0001,-1))
        self.assertEqual(config['exchange']['key'],'');self.assertEqual(config['exchange']['secret'],'')
        with self.store.connect()as c:self.assertEqual(c.execute('SELECT manifest,archive FROM packages WHERE digest=?',(d,)).fetchone(),before)
        again=self.c.prepare(d,now=NOW,execution_mode='LIVE');self.assertTrue(again['resumed'])
        with self.assertRaisesRegex(Exception,'namespace_conflict'):self.c.prepare(d,now=NOW)


class RealFillFeedback(unittest.TestCase):
    def test_duplicate_fill_ids_leave_original_order_incomplete_until_reconciled(self):
        from executor.freqtrade_consumer import _ClosingConnection
        from executor.live_account_v1 import LiveAccountRoot

        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / 'consumer.sqlite3'
            def connect():
                return sqlite3.connect(database, factory=_ClosingConnection)

            with connect() as connection:
                connection.execute(
                    'CREATE TABLE live_venue_orders_v1 '
                    '(pair TEXT, order_id TEXT, body TEXT NOT NULL, PRIMARY KEY(pair, order_id))'
                )
            account = LiveAccountRoot.__new__(LiveAccountRoot)
            account.consumer = NS(connect=connect)
            original = {'ft_pair': PAIR, 'order_id': '71'}
            venue_order = {'orderId': 71, 'symbol': 'ETHUSDT', 'status': 'FILLED', 'executedQty': '2'}
            first = {'id': 101, 'orderId': 71, 'symbol': 'ETHUSDT', 'qty': '1'}
            second = dict(first, id=102)
            reader = NS(sources=[], read=Mock(side_effect=[
                venue_order, [first, first],
                venue_order, [first, dict(first, id=None)],
                venue_order, [first, second],
            ]))

            duplicate = account._order(reader, original)
            self.assertFalse(duplicate['complete'])
            self.assertEqual(duplicate['fills'], [first, first])
            with connect() as connection:
                # Simulate recovery from a receipt marked complete by an older reader.
                connection.execute(
                    'UPDATE live_venue_orders_v1 SET body=? WHERE pair=? AND order_id=?',
                    (encoded(dict(duplicate, complete=True)), PAIR, '71'),
                )
            self.assertFalse(account._order(reader, original)['complete'])
            repaired = account._order(reader, original)
            self.assertTrue(repaired['complete'])
            self.assertEqual(repaired['fills'], [first, second])
            self.assertEqual(account._order(reader, original), repaired)
            self.assertEqual(reader.read.call_count, 6)
            for call in reader.read.call_args_list:
                self.assertEqual(call.args[1]['orderId'], '71')

    def test_round_costs_use_original_exchange_fills_not_config_estimates(self):
        from test_r55_feedback_delivery import native_execution
        from executor.feedback_v1 import rounds,round_execution,native_bytes
        from producer.contract_v1 import sha256,canonical
        record,snapshot,control=native_execution(owner='research-01',rid='live-'+'3'*32)
        record.update(mode='LIVE',freqtrade_version_required='2026.10',
                      account_gate_scope={'environment':'LIVE','live_enabled':True})
        for index,o in enumerate(snapshot['orders']):o['order_id']=str(index+1)
        start=int(datetime(2026,10,31,22,tzinfo=timezone.utc).timestamp()*1000);end=start+3600000
        def fill(price,timestamp,fee,profit):return {'qty':'1','price':str(price),'time':timestamp,'commission':fee,'commissionAsset':'USDT','realizedPnl':profit}
        control['live_venue']={'rounds':{'1':{'complete':True,'orders':{
            '1':{'fills':[fill(100,start,'.01','0')]},'2':{'fills':[fill(102,end,'.02','2')]}},'funding':{'amount':'-.005','complete':True}}}}
        tables={k:snapshot[k]for k in('trades','orders')};snapshot['snapshot_sha256']=control['snapshot_sha256']=sha256(native_bytes(tables))
        _,events=rounds(record,snapshot,control);raw=native_bytes({'record':record,'snapshot':snapshot,'control':control})
        payload={'event':events[0],'source_ref':{'bytes':len(raw),'sha256':sha256(raw)},
                 'original_record_sha256':sha256(canonical(record)),'control_sha256':sha256(native_bytes(control))}
        result=round_execution(payload,raw)
        self.assertEqual(result['net_profit'],'1.965');self.assertEqual(result['funding_fees'],'-0.005')
        self.assertEqual(result['holding_seconds'],'3600');self.assertEqual(result['fills'][1]['price'],'102')
        self.assertEqual(result['fees']['open'],{'amount':'0.01','currency':'USDT'})
        self.assertEqual(result['kind'],'NATIVE_LIVE_ROUND_EXECUTION_V1')
        import consume_feedback as F
        payload['round_execution']=result
        self.assertIsNone(F.current_result_error(events[0]))
        self.assertEqual(F._round_execution(payload)['net_profit'],'1.965')
        self.assertEqual(result['engine'],'2026.10')
        control['live_maintenance_sha256']='f'*64
        for cutoff, expected in (('2026-11-01T00:00:00Z','2026.10'),
                                 ('2026-10-31T22:30:00Z','UNKNOWN')):
            with self.subTest(cutoff=cutoff):
                control['live_maintenance_reserved_at']=cutoff
                raw=native_bytes({'record':record,'snapshot':snapshot,'control':control})
                payload.update(source_ref={'bytes':len(raw),'sha256':sha256(raw)},
                               control_sha256=sha256(native_bytes(control)))
                execution=round_execution(payload,raw)
                self.assertEqual(execution['engine'],expected)
                self.assertEqual(execution['net_profit'],'1.965')

    def test_live_round_preserves_four_original_legs_and_non_quote_commissions(self):
        from executor.feedback_v1 import native_bytes, round_execution, rounds
        from producer.contract_v1 import canonical, sha256
        from test_r55_feedback_delivery import native_execution

        record,snapshot,control = native_execution(owner='research-01',rid='live-'+'3'*32)
        record.update(mode='LIVE',freqtrade_version_required='2026.11',
                      account_gate_scope={'environment':'LIVE','live_enabled':True})
        foreign = 'SOL/USDT:USDT'
        record['pairs'] = [*record['pairs'],foreign]
        original_trade, = snapshot['trades']
        same_number = dict(snapshot['orders'][0],ft_pair=foreign,ft_trade_id=2,order_id='41',filled=0)
        snapshot['trades'].append(dict(original_trade,id=2,pair=foreign,is_open=True))
        native_entry,native_exit = snapshot['orders']
        snapshot['orders'] = [same_number,*[dict(order,order_id=str(oid),filled=1)
                             for oid,order in ((41,native_entry),(42,native_entry),(43,native_exit),(44,native_exit))]]
        start=int(datetime(2026,10,31,22,tzinfo=timezone.utc).timestamp()*1000)
        booked={}
        for oid,price,elapsed,fee,pnl in ((41,100,0,'.01','0'),(42,101,10,'.02','0'),
                                           (43,102,1800,'.03','1'),(44,103,3600,'.04','2')):
            booked[str(oid)]={'fills':[dict(qty='1',price=str(price),time=start+elapsed*1000,
                                            commission=fee,commissionAsset='USDT',realizedPnl=pnl)]}
        control['live_venue']={'rounds':{'1':dict(complete=True,orders=booked,funding={'amount':'-.005','complete':True})}}

        def execution():
            tables = {name:snapshot[name] for name in ('trades','orders')}
            snapshot['snapshot_sha256'] = control['snapshot_sha256'] = sha256(native_bytes(tables))
            _,events = rounds(record,snapshot,control)
            raw = native_bytes(dict(record=record,snapshot=snapshot,control=control))
            payload = dict(event=events[0],source_ref={'bytes':len(raw),'sha256':sha256(raw)},
                           original_record_sha256=sha256(canonical(record)),control_sha256=sha256(native_bytes(control)))
            return round_execution(payload,raw)

        result = execution()
        self.assertEqual([f['order_id'] for f in result['fills']],['41','42','43','44'])
        self.assertEqual((result['fees']['open']['amount'],result['fees']['close']['amount'],result['net_profit']),
                         ('0.03','0.07','2.895'))
        original_trade['fee_open_currency'] = 'BNB'
        for oid in ('41','42'):
            booked[oid]['fills'][0]['commissionAsset'] = 'BNB'
        result = execution()
        self.assertEqual(result['fees']['open'],dict(amount='0.03',currency='BNB'))
        self.assertEqual((result['net_profit'],result['funding_fees']),('UNKNOWN','-0.005'))


class StatusCounts(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.value=dict(schema_version=1,enabled=True,manage_existing=True,phase='ON',
            run_id='live-'+'a'*32,package_sha256='b'*64,source_commit='c'*40)
        self.base=self.root/'14_ledgers/research_live_consumer_v1'/self.value['package_sha256']
        (self.base/'state').mkdir(parents=True);self.db=self.base/'state/trades.live.sqlite'
        self.gate={k:self.value[k]for k in ('run_id','package_sha256')}
        self.gate.update(valid_until=(NOW+timedelta(seconds=30)).isoformat(),
            observed_at=NOW.isoformat(),new_entries_allowed=True,reconciliation='RECONCILED')
        self.loaded=dict(self.gate,dry_run=False,exchange_credentials_present=True,freqtrade_version='2026.10')
        self.controller=Controller(self.root,clock=lambda:NOW,
            run=lambda *_:self.fail('status must not call systemd'),
            reader_factory=lambda *_:self.fail('status must not contact a venue'))

    def status(self):
        def read(path,*_):return self.gate if path.name=='entry_gate.json'else self.loaded
        with patch.object(self.controller,'state',return_value=self.value),patch('executor.live_ctl.read_fixed',side_effect=read):
            return self.controller.status()

    def test_prefetch_diagnostic_requires_fresh_bound_worker_heartbeat(self):
        from executor.live_ctl import history_prefetch_view
        pin = 'd'*64
        self.gate['live_rule_revision_sha256'] = pin
        self.loaded['process_start_ticks'] = 123
        heartbeat = {'at':NOW.isoformat(),'run_id':self.value['run_id'],'process_start_ticks':123,
                     'live_rule_inputs':{'revision_sha256':pin}}
        diagnostic = {'state':'UNKNOWN_PENDING','pair':'BTC/USDT:USDT',
                      'boundary':216*3600000,'request_id':'a'*32}
        def inspect():
            def read(path,*_):
                return {'entry_gate.json':self.gate,'loaded_runtime.json':self.loaded,
                        'guardian_heartbeat.json':heartbeat}[path.name]
            with patch.object(self.controller,'state',return_value=self.value), \
                 patch('executor.live_ctl.read_fixed',side_effect=read), \
                 patch('executor.live_ctl.trade_counts',return_value={}):
                return self.controller.status()
        self.assertNotIn('history_prefetch',inspect())  # Older workers keep their output shape.
        heartbeat['history_prefetch'] = diagnostic
        self.assertEqual(inspect()['history_prefetch'],diagnostic)
        heartbeat['live_rule_inputs'] = {'state':'INPUTS_UNAVAILABLE'}
        self.assertEqual(inspect()['history_prefetch'],diagnostic)
        self.gate.pop('live_rule_revision_sha256')
        no_revision = inspect()
        self.assertEqual(no_revision['history_prefetch'], diagnostic)
        self.assertNotIn('live_rule_inputs', no_revision)
        self.gate['live_rule_revision_sha256'] = pin
        for change in ('run','process','stale'):
            with self.subTest(change=change):
                original = dict(heartbeat)
                if change == 'run': heartbeat['run_id'] = 'live-'+'f'*32
                elif change == 'process': heartbeat['process_start_ticks'] = 456
                else: heartbeat['at'] = (NOW-timedelta(seconds=21)).isoformat()
                self.assertNotIn('history_prefetch',inspect())
                heartbeat.clear(); heartbeat.update(original)
        for invalid_tick in (None, 0, True):
            with self.subTest(invalid_tick=invalid_tick):
                self.loaded['process_start_ticks'] = heartbeat['process_start_ticks'] = invalid_tick
                self.assertNotIn('history_prefetch',inspect())
        self.loaded['process_start_ticks'] = heartbeat['process_start_ticks'] = 123
        heartbeat['process_start_ticks'] = 123.0
        self.assertNotIn('history_prefetch',inspect())
        self.loaded['process_start_ticks'] = 1
        heartbeat['process_start_ticks'] = True
        self.assertNotIn('history_prefetch',inspect())
        self.loaded['process_start_ticks'] = heartbeat['process_start_ticks'] = 123
        for invalid_run in (None, '', 'live-fixture'):
            with self.subTest(invalid_run=invalid_run):
                self.value['run_id'] = self.gate['run_id'] = self.loaded['run_id'] = heartbeat['run_id'] = invalid_run
                self.assertNotIn('history_prefetch',inspect())
        self.value['run_id'] = self.gate['run_id'] = self.loaded['run_id'] = heartbeat['run_id'] = 'live-'+'a'*32
        heartbeat['at'] = (NOW+timedelta(seconds=1)).isoformat()
        self.assertNotIn('history_prefetch',inspect())
        heartbeat['at'] = NOW.isoformat()
        heartbeat['history_prefetch'] = dict(diagnostic, extra='must-not-leak')
        self.assertEqual(inspect()['history_prefetch'],{'state':'STATUS_UNAVAILABLE'})
        for state in ({'state':'CLEAR'}, {'state':'UNCONFIGURED'},
                      {'state':'RATE_LIMITED','until_ms':9999999999999,'status':429},
                      {'state':'RATE_LIMITED','until_ms':9999999999999,'status':503}):
            self.assertEqual(history_prefetch_view(state),state)
        for bad in ({'state':'UNKNOWN_PENDING','pair':'BTC','boundary':True,'request_id':'a'*32},
                    {'state':'RATE_LIMITED','until_ms':1,'status':True},None):
            self.assertEqual(history_prefetch_view(bad),{'state':'STATUS_UNAVAILABLE'})

    def test_real_prefetch_status_roundtrips_through_status_view(self):
        from executor.account_native_ordinary import ClosedHistoryPrefetch
        from executor.live_ctl import history_prefetch_view
        from urllib.error import HTTPError
        root = self.root/'state'
        root.mkdir()
        boundary = 216*3600000
        bank = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'},60,lambda:boundary-2000,
            lambda:('a'*64,{'BTC/USDT':96}),state_dir=str(root))
        clear = bank.status()
        self.assertEqual(clear, {'state':'CLEAR'})
        self.assertEqual(history_prefetch_view(clear),clear)
        intent = bank._begin_uncertain('BTC/USDT',boundary,'a'*64,96,boundary-97*3600000)
        pending = bank.status()
        self.assertEqual(pending, {'state':'UNKNOWN_PENDING','pair':'BTC/USDT',
            'boundary':boundary,'request_id':intent['request_id']})
        self.assertEqual(history_prefetch_view(pending),pending)
        self.assertTrue(bank._finish_uncertain(intent))
        self.assertTrue(bank._persist_rate_guard(boundary,
            HTTPError('https://example.invalid',429,'limited',{'Retry-After':'3600'},None)))
        limited = bank.status()
        self.assertEqual(limited['state'],'RATE_LIMITED')
        self.assertEqual(limited['status'],429)
        self.assertEqual(history_prefetch_view(limited),limited)
        (root/'closed_history_rate_guard.json').write_text('broken')
        self.assertEqual(history_prefetch_view(bank.status()),{'state':'STATUS_UNAVAILABLE'})
        no_directory = ClosedHistoryPrefetch({},60,lambda:boundary-2000,lambda:('a'*64,{}))
        self.assertEqual(history_prefetch_view(no_directory.status()),{'state':'UNCONFIGURED'})

    def assert_counts(self,result,expected):
        self.assertEqual([result[k]for k in ('trade_count','order_count','open_trade_count','open_order_count')],expected)

    def populate(self,c):
        c.executescript('CREATE TABLE trades(id INTEGER PRIMARY KEY,is_open BOOLEAN NOT NULL);'
            'CREATE TABLE orders(id INTEGER PRIMARY KEY,ft_is_open BOOLEAN NOT NULL);')
        c.executemany('INSERT INTO trades(is_open)VALUES(?)',[(1,),(1,),(0,)])
        c.executemany('INSERT INTO orders(ft_is_open)VALUES(?)',[(0,),(0,),(1,),(0,)])
        c.commit()

    def test_live_counts_read_committed_wal_without_changing_database_or_status(self):
        c=sqlite3.connect(self.db);self.addCleanup(c.close)
        c.execute('PRAGMA journal_mode=WAL');c.execute('PRAGMA wal_autocheckpoint=0');self.populate(c)
        c.execute('BEGIN IMMEDIATE');c.execute('INSERT INTO orders(ft_is_open)VALUES(1)')
        wal=Path(str(self.db)+'-wal');before=[p.read_bytes()for p in (self.db,wal)]
        result=self.status();self.assert_counts(result,[3,4,2,1])
        self.assertTrue(result['actual_loaded_live']);self.assertTrue(result['new_entries_allowed'])
        self.assertEqual(result['reconciliation'],'RECONCILED')
        self.assertEqual([p.read_bytes()for p in (self.db,wal)],before);c.rollback()
        c.execute('DELETE FROM orders');c.execute('DELETE FROM trades');c.commit()
        self.assert_counts(self.status(),[0,0,0,0])

    def test_missing_corrupt_or_bad_schema_is_unknown_and_preserves_status(self):
        for ddl in (None,'corrupt','CREATE TABLE trades(id INTEGER);CREATE TABLE orders(ft_is_open BOOLEAN);',
                'CREATE VIEW trades AS SELECT 1 AS is_open;CREATE TABLE orders(ft_is_open BOOLEAN);'):
            with self.subTest(schema=ddl):
                self.db.unlink(missing_ok=True)
                if ddl=='corrupt':self.db.write_bytes(b'not a sqlite database')
                elif ddl is not None:
                    with sqlite3.connect(self.db)as c:c.executescript(ddl)
                result=self.status();self.assert_counts(result,['UNKNOWN']*4)
                self.assertTrue(result['actual_loaded_live']);self.assertTrue(result['new_entries_allowed'])
                self.assertEqual(result['reconciliation'],'RECONCILED')
                if ddl is None:self.assertFalse(self.db.exists())

    def test_mismatched_run_never_queries_database(self):
        self.loaded['run_id']='live-'+'d'*32
        with patch('executor.live_ctl.sqlite3.connect',side_effect=AssertionError('unbound database read')):
            result=self.status()
        self.assert_counts(result,['UNKNOWN']*4);self.assertFalse(result['actual_loaded_live'])

    def test_maintenance_status_requires_the_new_birth_and_verified_root_observation(self):
        pin = 'd'*64
        self.loaded.update(live_maintenance_sha256=pin, process_start_ticks=42,
                           started_at=(NOW-timedelta(seconds=2)).isoformat())
        with patch.object(self.controller,'maintenance_generation',return_value=pin):
            self.assertFalse(self.status()['actual_loaded_live'])
            self.loaded['freqtrade_version'] = '2026.11'
            self.gate.update(live_maintenance_sha256=pin, live_maintenance_process_start_ticks=41)
            self.assertFalse(self.status()['actual_loaded_live'])
            self.gate['live_maintenance_process_start_ticks'] = 42
            self.assertTrue(self.status()['actual_loaded_live'])
            self.assertFalse(self.status()['new_entries_allowed'])
            self.gate.pop('live_maintenance_sha256')
            self.assertFalse(self.status()['actual_loaded_live'])


class OwnerTransition(unittest.TestCase):
    def test_on_cannot_start_from_off_with_a_maintenance_configuration(self):
        from executor import live_ctl
        from executor.freqtrade_bootstrap import LIVE_MAINTENANCE_SCHEMA
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            command, reader, intake=Mock(),Mock(),Mock()
            controller=Controller(root,clock=lambda:NOW,run=command,reader_factory=reader)
            controller.cfg.mkdir(parents=True)
            prior={'schema_version':1,'enabled':False,'manage_existing':False,'phase':'OFF',
                   'run_id':'live-'+'a'*32,'package_sha256':'b'*64,'source_commit':'c'*40}
            path=controller.cfg/'native_live_runtime.json'
            configuration={'selected_package_sha256':prior['package_sha256'],
                           'preflight':{'schema':LIVE_MAINTENANCE_SCHEMA,
                                        'generation_sha256':'d'*64,'run_id':prior['run_id'],
                                        'package_sha256':prior['package_sha256']}}
            original=json.dumps(configuration).encode()
            path.write_bytes(original)
            def read_config(actual,*_args):
                self.assertEqual(actual,path)
                return json.loads(actual.read_bytes())
            with patch.object(controller,'lock',return_value=nullcontext()), \
                 patch.object(controller,'deployment',return_value={'source_commit':prior['source_commit']}), \
                 patch.object(controller,'state',return_value=prior), \
                 patch.object(controller,'intake_ready',intake), \
                 patch.object(live_ctl,'read_fixed',side_effect=read_config), \
                 patch.object(live_ctl,'atomic') as publish:
                with self.assertRaisesRegex(ValueError,'qf_live_maintenance_exit_only'):
                    controller.on()
                publish.assert_not_called()
            intake.assert_not_called()
            reader.assert_not_called()
            command.assert_not_called()
            self.assertEqual(path.read_bytes(),original)

    def test_transition_dependencies_are_loaded_before_status_dispatch(self):
        required={'cryptography.hazmat.primitives.asymmetric.ed25519',
            'executor.daily_probe_ctl','executor.execution_environment',
            'executor.account_native_root','executor.keyless_test_incident_root_source_v1'}
        self.assertTrue(required<=sys.modules.keys())

    def test_missing_signature_dependency_fails_before_status_or_any_transition(self):
        import subprocess
        root=Path(__file__).resolve().parents[1]
        code="""import sys
class MissingVerifier:
 def find_spec(self,name,path=None,target=None):
  if name=='cryptography':raise ModuleNotFoundError('No module named cryptography',name=name)
sys.meta_path.insert(0,MissingVerifier())
from executor.live_ctl import main
raise AssertionError('status must not reach dispatch without signature dependency')
"""
        result=subprocess.run([sys.executable,'-IB','-c','import sys;sys.path.insert(0,'+repr(str(root))+');'+code],capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('ModuleNotFoundError: No module named cryptography',result.stderr)
        self.assertNotIn('status must not reach dispatch',result.stderr)

    def test_systemd_stop_client_waits_beyond_default_without_changing_other_calls(self):
        from executor import live_ctl
        with patch.object(live_ctl.subprocess,'run',return_value=NS(returncode=0))as run:
            live_ctl.command(['/usr/bin/systemctl','stop','qf-native-supervisor.service'])
            self.assertEqual(run.call_args.kwargs['timeout'],120)
            live_ctl.command(['/usr/bin/systemctl','show','qf-native-supervisor.service'])
            self.assertEqual(run.call_args.kwargs['timeout'],45)
    def test_live_selection_uses_original_sqlite_lock(self):
        from executor.live_selection_v1 import selection_lock
        with tempfile.TemporaryDirectory()as temp:
            root=Path(temp);path=root/'14_ledgers/research_consumer_v1/consumer.sqlite3';path.parent.mkdir(parents=True)
            with sqlite3.connect(path)as c:c.execute('CREATE TABLE runs(id INTEGER)')
            path.chmod(0o600)
            with selection_lock(root),sqlite3.connect(path,timeout=.01,isolation_level=None)as contender:
                with self.assertRaises(sqlite3.OperationalError):contender.execute('BEGIN IMMEDIATE')
            with sqlite3.connect(path,timeout=.01,isolation_level=None)as contender:
                contender.execute('BEGIN IMMEDIATE');contender.rollback()

    def test_owner_off_cannot_be_overridden_by_a_stale_entry_gate(self):
        from executor.freqtrade_bootstrap import EntryGuard
        with tempfile.TemporaryDirectory()as temp:
            root=Path(temp);state=root/'state';control=root/'control';state.mkdir();control.mkdir()
            binding=copy.deepcopy(BIND);binding['account_gate_scope']['source_commit']='a'*40;binding['package_sha256']='b'*64
            guard=EntryGuard(binding,control/'entry_gate.json',state)
            atomic(control/'owner_live_switch.json',{'schema_version':1,'enabled':False,'run_id':binding['run_id'],
                'package_sha256':binding['package_sha256'],'source_commit':'a'*40})
            with patch.object(guard,'allow',return_value=(True,'STALE_PARENT_GATE'))as allow:
                self.assertEqual(guard.validate_order({'reduceOnly':False}),(False,'owner_live_switch_OFF'));allow.assert_not_called()
            with patch.object(guard,'validate_exit_order',return_value=(True,'REDUCING_ORDER')):
                self.assertEqual(guard.validate_order({'reduceOnly':True}),(True,'REDUCING_ORDER'))

    def test_rank_uses_doubled_cost_then_folds_without_economic_qualification(self):
        from executor.native_test_rotation import rank_evidence
        def evidence(doubled,profits):return{'double_cost':{'Absolute profit':doubled},
            'walk_forward':[{'metrics':{'Absolute profit':p}}for p in profits]}
        self.assertGreater(rank_evidence(evidence('1 USDT',[-1]*5)),rank_evidence(evidence('-1 USDT',[1]*5)))
        self.assertGreater(rank_evidence(evidence(-1,[1,1,-1])),rank_evidence(evidence(-1,[1,-1,-1])))
        self.assertEqual(rank_evidence(evidence('NaN',[]))[:2],(False,0))

    def test_offline_owner_on_handoff_and_off_never_call_an_order_api(self):
        from dataclasses import asdict
        import shutil
        from test_native_supervisor import limits
        from test_r55_ft10_execution import profile
        from producer.contract_v1 import sha256
        source=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory()as temp:
            root=Path(temp);cfg=root/'09_configs/research_executor_v1';cfg.mkdir(parents=True)
            release=root/'06_services/research-executor-v1/releases/fixture';release.mkdir(parents=True)
            for name in ('executor','producer'):
                shutil.copytree(source/name,release/name)
            # producer/contract_v1.py is a regular module in this fixed release.
            if not(release/'producer/contract_v1.py').is_file():
                shutil.copyfile(source/'core/producer/contract_v1.py',release/'producer/contract_v1.py')
            commit='a'*40
            manifest={'source_commit':commit,'files':{'executor/live_ctl.py':sha256((release/'executor/live_ctl.py').read_bytes())}}
            atomic(release/'SOURCE_MANIFEST.json',manifest)
            d={'schema_version':1,'source_commit':commit,'release_root':str(release),'credentials_file':'/NEVER_REAL',
               'credentials_identity':{k:1 for k in('dev','ino','size','mtime_ns','ctime_ns')},'limits':asdict(limits())}
            atomic(cfg/'live_deployment.json',d)
            old={'mode':'DRYRUN','run_id':'dry-'+'1'*32,'package_sha256':'1'*64,'execution_profile':profile()}
            record={'mode':'LIVE','run_id':'live-'+'2'*32,'package_sha256':'2'*64,
                    'account_gate_scope':{'source_commit':commit}}
            atomic(cfg/'native_runtime.json',{'selected_package_sha256':old['package_sha256']})
            oldbase=root/'14_ledgers/research_consumer_v1'/old['package_sha256']
            (oldbase/'control').mkdir(parents=True);atomic(oldbase/'control/entry_gate.json',{'new_entries_allowed':True})
            livebase=root/'14_ledgers/research_live_consumer_v1'/record['package_sha256']
            (livebase/'control').mkdir(parents=True)
            class C:
                def __init__(self,intake,directory):self.intake=intake;self.directory=Path(directory)
                def prepare(self,*a,**k):return old
                def _authoritative(self,r):return r
                def check_live_selection(self,*a,**k):return None
            class N:
                def __init__(self,*args):pass
                def plan(self,*args):return{'plan_sha256':'b'*64}
            class Reads:
                def __init__(self,*a,**k):pass
                def require_no_conditional_orders(self):return {'endpoint':'/fapi/v1/openAlgoOrders'}
                def snapshot(self):return{'modes_ok':True,'positions':[],'open_orders':[],'observed_at':NOW.isoformat()}
                def permissions(self):return{'withdrawals_disabled':True,'ip_restricted':True,'futures_enabled':True,'reading_enabled':True}
            calls=[];reload_states=[];fail_reload=[False]
            def run(argv):
                calls.append(argv)
                if argv==['/usr/bin/systemctl','daemon-reload']:
                    reload_states.append(c.state())
                    if fail_reload[0]:raise RuntimeError('injected_daemon_reload_failure')
            c=Controller(root,clock=lambda:NOW,run=run,reader_factory=Reads,systemd_directory=root/'units')
            c.intake_ready=lambda commit:None
            c.units.mkdir()
            with patch('executor.live_ctl.read_fixed',side_effect=lambda p,owner,*a:json.loads(Path(p).read_bytes())),\
                 patch('executor.live_ctl.Consumer',C),patch('executor.live_ctl.Intake',lambda p:NS()),\
                 patch('executor.live_ctl.collect_native',return_value={'trades':[],'orders':[]}),\
                 patch('executor.live_ctl.NativeSupervisor',N),\
                 patch('executor.live_ctl._prepare_state'),\
                 patch('executor.live_ctl._candidate',return_value={**record,'new_entries_allowed':True}),\
                 patch('executor.live_ctl.selection_lock',return_value=__import__('contextlib').nullcontext()),\
                 patch('executor.live_ctl._quiet'):
                result=c.on()
                self.assertTrue(result['requested_enabled']);self.assertFalse(result['actual_loaded_live'])
                self.assertEqual(len(reload_states),1)
                self.assertFalse(reload_states[0]['enabled'])
                self.assertEqual(reload_states[0]['phase'],'STOP_TEST_INTENT')
                self.assertEqual(calls[-1],['/usr/bin/systemctl','start','qf-native-supervisor.service'])
                worker=livebase/'control/owner_live_switch.json'
                self.assertTrue(json.loads(worker.read_bytes())['enabled'])
                unit=(root/'units/qf-native-supervisor.service.d/live.conf').read_text()
                self.assertIn(str(root/'06_services/cloud-hub-api/venv/bin/python')+' -s -B -m',unit)
                count=len(calls);self.assertFalse(c.off()['requested_enabled'])
                self.assertFalse(json.loads(worker.read_bytes())['enabled']);self.assertEqual(len(calls),count)
                self.assertTrue(c.on()['requested_enabled'])
                self.assertEqual(len(reload_states),2)
                self.assertFalse(reload_states[-1]['enabled'])
                self.assertEqual(reload_states[-1]['phase'],'OFF_MANAGING')
                c.off();fail_reload[0]=True
                with self.assertRaisesRegex(RuntimeError,'injected_daemon_reload_failure'):c.on()
                self.assertFalse(c.state()['enabled'])
                self.assertFalse(json.loads(worker.read_bytes())['enabled'])
                self.assertEqual(calls[-1],['/usr/bin/systemctl','daemon-reload'])


class SwitchAndCashRisk(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        (self.root/'09_configs/research_executor_v1').mkdir(parents=True)
        self.db=self.root/'consumer.sqlite3'
        with sqlite3.connect(self.db)as c:c.executescript('CREATE TABLE runs(digest TEXT,record TEXT);CREATE TABLE order_events(body TEXT);')
        self.db.chmod(0o600);self.now=NOW
    def tearDown(self):self.tmp.cleanup()
    def gate(self):return AccountGate(self.db,environment='LIVE',exchange='binance',account_id='fixture',policy=POLICY,clock=lambda:self.now)
    def observation(self,equity):return{'environment':'LIVE','exchange':'binance','account_id':'fixture',
        'source_kind':'OWNER_ACCOUNT_ALL_WRITERS','source_sha256':'a'*64,'observed_at':self.now.isoformat().replace('+00:00','Z'),
        'equity':str(equity),'position_margin':'0','pair_notionals':{},'unknown_orders':0,'reconciled':True,'execution_version':'b'*40}
    def test_cash_basis_and_halts_persist_in_original_scope(self):
        gate=self.gate();state=gate.observe_account(self.observation(100))
        self.assertEqual(state['peak_equity'],'100')  # Never paper capital 500.
        gate.set_live_enabled(True);self.now+=timedelta(seconds=1)
        self.assertTrue(gate.observe_account(self.observation(94))['day_halt'])
        self.now+=timedelta(seconds=1)
        state=self.gate().observe_account(self.observation(99));self.assertTrue(state['day_halt'])
        self.now+=timedelta(days=1)
        state=self.gate().observe_account(self.observation(79));self.assertTrue(state['drawdown_halt'])
        self.now+=timedelta(days=1)
        self.assertTrue(self.gate().observe_account(self.observation(100))['drawdown_halt'])

    def test_funded_budget_denominator_is_capped_without_clamping_real_equity(self):
        gate=self.gate();gate.observe_account(self.observation(5000));self.now+=timedelta(seconds=1)
        state=gate.observe_account(self.observation(4970))
        self.assertEqual(state['observation']['equity'],'4970');self.assertEqual(state['day_start_equity'],'5000')
        self.assertTrue(state['day_halt'])
        self.now+=timedelta(days=1)
        self.assertTrue(gate.observe_account(self.observation(4890))['drawdown_halt'])

    def test_root_negative_query_requires_fresh_flat_same_intent_and_expired_signature(self):
        from executor.account_gate_v1 import GateError
        gate=self.gate();body={'client_order_id':'qf-original','run_id':BIND['run_id'],'package_sha256':'b'*64,'pair':PAIR}
        with gate.tx()as c:
            c.execute('INSERT INTO account_gate_intents VALUES(?,?,?,?,?,NULL,NULL,?,?,?)',
                (gate.scope,'original',encoded(body),'UNKNOWN','LOST_RESPONSE','qf-original','strategy','signal'))
        proof={'scope':gate.scope,'intent_id':'original',**body,'observed_at':NOW.isoformat().replace('+00:00','Z'),
            'source_sha256':'a'*64,'request_timestamp':int(NOW.timestamp()*1000)-15000,'recvWindow':5000,
            'venue_code':-2013,'pair_flat':True,'native_order_absent':True}
        for change in({'pair_flat':False},{'client_order_id':'qf-other'},{'pair':'BNB/USDT:USDT'},
                       {'request_timestamp':int(NOW.timestamp()*1000)-9999},
                       {'request_timestamp':int(NOW.timestamp()*1000)-3*86400000},
                       {'observed_at':(NOW-timedelta(seconds=21)).isoformat().replace('+00:00','Z')}):
            with self.subTest(change=change),self.assertRaises(GateError):gate.settle_venue_no_order('original',{**proof,**change})
        self.assertEqual(gate.settle_venue_no_order('original',proof)['state'],'NO_CREATE')
        self.assertEqual(gate.settle_venue_no_order('original',proof)['state'],'NO_CREATE')
    def test_default_off_and_off_preserves_managed_positions_and_ledger(self):
        c=Controller(self.root,clock=lambda:NOW,run=lambda argv:self.fail('off must not stop service'))
        with patch('executor.live_ctl.read_fixed',side_effect=lambda p,owner,*args:json.loads(Path(p).read_bytes())),patch('executor.live_selection_v1.read_fixed',side_effect=lambda p,owner:json.loads(Path(p).read_bytes())):
            self.assertEqual(environment(self.root),'TEST');self.assertFalse(c.status()['requested_enabled'])
            atomic(c.switch,{'schema_version':1,'enabled':True,'manage_existing':True,'phase':'ON','source_commit':'b'*40})
            self.assertEqual(environment(self.root),'LIVE')
            before=self.db.read_bytes();value=c.off()
            self.assertFalse(value['requested_enabled']);self.assertTrue(value['manage_existing'])
            self.assertEqual(environment(self.root),'LIVE');self.assertEqual(self.db.read_bytes(),before)
    def test_publication_window_boundaries(self):
        for hour,minute,blocked in((6,29,False),(6,30,True),(7,29,True),(7,30,False)):
            self.assertEqual(frozen_window(datetime(2026,11,6,hour,minute,tzinfo=timezone(timedelta(hours=9)))),blocked)


if __name__=='__main__':unittest.main()
