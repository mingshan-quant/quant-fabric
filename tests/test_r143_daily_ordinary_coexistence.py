"""Real Root/ordinary/bootstrap/daily code; synthetic SDK, bot and markets.

Temporary SQLite only. This does not assert official SDK or field adoption.
"""
from datetime import datetime
import os
import sqlite3
import sys
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import patch
from uuid import uuid4

import r39_bridge_fixture as daily_fixture
import test_r40_account_native_bridge as account_fixture
from executor import freqtrade_bootstrap as boot
from executor.account_gate_v1 import digest, encoded
from executor.account_native_ordinary import OrdinaryAccount
from executor.account_native_root import NativeAccountRoot
from executor.daily_probe_ctl import Blocked


class Coexistence(unittest.TestCase):
    def fixture(self, shared=False):
        f = account_fixture.AccountBridge() if shared else daily_fixture.BridgeTests()
        f.setUp(); self.addCleanup(f.tearDown)
        if shared:
            f.binding['account_execution_role'] = 'ORIGINAL_STRATEGY'
            f.binding['account_gate_scope']['entry_mode'] = 'STRATEGY'
            f.binding['account_gate_config_sha256'] = digest(f.binding['account_gate_scope'])
            with sqlite3.connect(f.consumer.db) as c:
                c.execute('UPDATE runs SET record=?', (encoded(f.binding),))
            f.guard = boot.EntryGuard(f.binding, f.control/'entry_gate.json', f.state)
            f.runtime = f.new_runtime(); f.attach()
            f.peer = NativeAccountRoot(f.consumer, f.binding, worker_uid=os.getuid(), clock=lambda: f.now)
            class Clock(datetime):
                @classmethod
                def now(cls, tz=None): return f.now if tz else f.now.replace(tzinfo=None)
            self.enterContext(patch.object(boot, 'datetime', Clock))
        return f

    def test_TEST_ordinary_other_pair_crosses_boot_and_daily_once_during_HOLD(self):
        f = self.fixture(shared=True)
        f.entry_ready()
        held = f.step(3)  # The existing Controller retains ENTRY_INTENT while holding.
        self.assertEqual(f.runtime.journal.lookup(held['entry_id'])['state'], 'BOUND')
        with sqlite3.connect(f.tradedb) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM trades WHERE is_open=1 AND amount>0').fetchone()[0], 1)
        before = f.runtime.controller.status()
        ordinary = OrdinaryAccount(f.binding, f.guard, f.lock, control_owner=os.getuid(), clock=lambda: f.now)
        pair, signal = daily_fixture.BNB, f.now.isoformat().replace('+00:00', 'Z')
        same = ordinary.account.expected('qf-same-pair-check', signal, daily_fixture.PAIR, notional='21.6')
        self.assertEqual(f.peer.gate.reserve_intent(same)['reason'], 'SAME_PAIR_ALREADY_OWNED')
        self.assertFalse(ordinary.begin_entry(pair, signal, 'long', notional='21.6')[0])
        f.root_poll()
        ready, _, client = ordinary.begin_entry(pair, signal, 'long', notional='21.6')
        self.assertTrue(ready)
        self.assertTrue(f.runtime.ordinary_entry_allowed())
        self.assertIsNone(f.runtime.journal.context.get())
        class Bot:
            def __init__(self, config): pass
            def execute_entry(self, *a, **kw): pass
            def process(self): pass
            def execute_trade_exit(self, *a, **kw): pass
            def get_valid_enter_price_and_stake(self, *a, **kw): return 600, 21.6, 1
        modules = {n: ModuleType(n) for n in ('freqtrade', 'freqtrade.freqtradebot',
            'freqtrade.exchange', 'freqtrade.enums', 'freqtrade.exceptions', 'freqtrade.persistence')}
        modules['freqtrade.freqtradebot'].FreqtradeBot = Bot
        modules['freqtrade.exchange'].Exchange = type(f.exchange)
        modules['freqtrade.exchange'].timeframe_to_seconds = lambda _: 60
        modules['freqtrade.enums'].State = NS(RUNNING='RUNNING', PAUSED='PAUSED')
        modules['freqtrade.exceptions'].DependencyException = Blocked
        modules['freqtrade.persistence'].Trade = NS(get_open_trades=lambda: [
            NS(pair=daily_fixture.PAIR, stake_amount=21.6, amount=.009, open_rate=2400)])
        exchange_type = type(f.exchange)
        wrapped = f.runtime.journal.wrap_create_order(exchange_type.create_order)
        phases = []
        original_before = f.runtime.journal.before_create
        def observe_daily(kwargs):
            with sqlite3.connect(f.db) as c:
                phases.append(c.execute('SELECT phase FROM account_native_requests WHERE client_id=?', (client,)).fetchone()[0])
            return original_before(kwargs)
        token = f.guard.context.set(dict(kind='ENTRY', client_id=client, signal_at=signal))
        self.addCleanup(f.guard.context.reset, token)
        with patch.dict(sys.modules, modules), patch.object(boot, 'verify_engine_runtime', return_value={}), \
                patch('executor.account_native_client.install_cancel_terminal_hooks', return_value={}), \
                patch.object(f.runtime.journal, 'before_create', observe_daily), \
                patch.object(exchange_type, 'create_order', wrapped):
            boot.install_hooks(f.binding, f.guard, daily=f.runtime, ordinary=ordinary)
            with self.assertRaisesRegex(Blocked, 'aggregate_position_limit'):
                f.exchange.create_order(pair=daily_fixture.PAIR, ordertype='market', side='buy',
                    amount=.009, rate=2400, leverage=1, reduceOnly=False)
            result = f.exchange.create_order(pair=pair, ordertype='market', side='buy',
                amount=.036, rate=600, leverage=1, reduceOnly=False)
        with sqlite3.connect(f.db) as c:
            self.assertEqual(c.execute('SELECT phase,order_id FROM account_native_requests WHERE client_id=?',
                (client,)).fetchone(), ('ORDER_RETURNED', result['id']))
            self.assertEqual(c.execute("SELECT COUNT(*) FROM account_native_requests WHERE phase='UNKNOWN'").fetchone()[0], 0)
        self.assertEqual(phases, ['CREATE_ATTEMPTED'])
        self.assertFalse(ordinary.begin_entry(pair, signal, 'long', notional='21.6')[0])
        self.assertEqual(f.runtime.controller.status()['reservations'], before['reservations'])
        self.assertEqual(f.runtime.controller.status()['cycles'], before['cycles'])
        self.assertEqual(len(f.exchange.calls), 2)  # daily ETH then ordinary BNB

    def test_all_signed_daily_pairs_occupied_keeps_slot_then_retries(self):
        f = self.fixture()
        with sqlite3.connect(f.tradedb) as c:
            for index, pair in enumerate(f.binding['pairs'], 1):
                amount = '.009' if pair == daily_fixture.PAIR else '.036'
                c.execute('INSERT INTO trades VALUES(?,?,?,?,?,?,?,?,?)',
                    (index, 'SyntheticDiag', pair, 'ordinary', 1, 0, amount, str(f.exchange.get_rate(pair)), '21.6'))
                c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)',
                    ('dry_run_'+str(uuid4()), index, pair, 'buy', amount, amount, 'closed', 0, f.now.isoformat()))
        f.enable(); blocked = f.step()
        first = f.runtime.controller.status()
        self.assertEqual(blocked['status'], 'PLANNED')
        self.assertTrue(first['state']['enabled'])
        self.assertEqual(f.exchange.calls, [])
        with sqlite3.connect(f.tradedb) as c:
            c.execute('DELETE FROM orders'); c.execute('DELETE FROM trades')
        entered = f.step(1)
        self.assertEqual(entered['status'], 'ENTRY_INTENT')
        self.assertEqual(entered['cycle'], blocked['cycle'])
        self.assertEqual(len(f.runtime.controller.status()['cycles']), 1)
        self.assertEqual(len(f.exchange.calls), 1)

    def test_underlying_context_None_only_blocks_unresolved_intent(self):
        f = self.fixture()
        with sqlite3.connect(f.db) as c:
            c.execute("INSERT INTO daily_native_intents VALUES('daily','cycle','ENTRY','{}','BOUND','dry_run_daily')")
        create = f.runtime.journal.wrap_create_order(lambda ex, **kw: {'id': 'dry_run_ordinary'})
        kwargs = dict(pair=daily_fixture.BNB, ordertype='market', side='buy',
            amount=.036, rate=600, leverage=1, reduceOnly=False)
        self.assertEqual(create(f.exchange, **kwargs)['id'], 'dry_run_ordinary')
        self.assertEqual(f.runtime.journal.lookup('daily')['state'], 'BOUND')
        with sqlite3.connect(f.db) as c:
            c.execute("UPDATE daily_native_intents SET state='CREATE_ATTEMPTED'")
        with self.assertRaisesRegex(Blocked, 'native_unresolved_daily_intent'):
            create(f.exchange, **kwargs)
        self.assertEqual(create(f.exchange, **dict(kwargs, reduceOnly=True))['id'], 'dry_run_ordinary')


if __name__ == '__main__': unittest.main(verbosity=2)
