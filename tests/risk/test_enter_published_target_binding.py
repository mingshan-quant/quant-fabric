"""Binding tests for account_native_ordinary.enter_published_target.

The Worker enters one published net target only when the approved decision
was evaluated, the signed control still offers this exact OPEN or ADD plan,
the gate is reconciled and open for entries with no retirement, the plan's
revision, decision and boundary match, and now is inside its window. ADD
needs the one owned original trade; OPEN needs none and native protection
must allow it. The frozen position plan must be this plan, no wire row may
exist, and the permit must be armed for this client. The native dispatch
then runs once inside the entry context, which is always reset, and the
entry is always finished. Every refusal is a plain state; nothing raises.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.account_native_ordinary as O  # noqa: E402

NOW = datetime(2026, 12, 15, 6, 0, 30, tzinfo=timezone.utc)
BOUNDARY = '2026-12-15T06:00:00Z'
PAIR, CLIENT = 'ETH/USDT:USDT', 'qf-client-1'
REV, DECISION = '1' * 64, '2' * 64
IDENTITY = {'id': 7, 'pair': PAIR}


class FixedNow(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


class EnterPublishedTarget(unittest.TestCase):
    def setUp(self):
        self.plan = {'action': 'OPEN', 'pair': PAIR, 'side': 'buy', 'revision_sha256': REV,
                     'decision_sha256': DECISION, 'signal_at': BOUNDARY, 'valid_until': '2026-12-15T06:01:00Z',
                     'client_order_id': CLIENT, 'target_trade': IDENTITY}
        self.order_plan = {'notional': '40', 'fee_rate': '0.0005'}
        self.control = {'live_rule_execution': 'SIGNED_NET_TARGET_V1', 'live_target_order': self.plan,
                        'reconciliation': 'PASS', 'new_entries_allowed': True, 'live_rule_revision_sha256': REV,
                        'live_target_entry': {'position_plan': {'live_target_order': self.plan},
                                              'order_plan': self.order_plan, 'commission_quote': {'q': 1}}}
        self.inputs = {'revision_sha256': REV,
                       'decision': {'state': 'SIGNALS_EVALUATED', 'decision_sha256': DECISION, 'boundary': BOUNDARY}}
        self.local = []
        self.wire_row = None
        self.owned = True
        self.open_allowed = True
        self.armed = (True, None, CLIENT)
        self.seen_context = []
        self.dispatched = True

        self.wire = SimpleNamespace(tx=self.wire_tx, row=Mock(side_effect=lambda c, client: self.wire_row),
                                    owns_target_trade=Mock(side_effect=lambda trade: self.owned))
        self.bot = SimpleNamespace(_exit_lock=threading.Lock(), _qf_binding={'b': 1}, _qf_live_wire=self.wire)
        self.guard = SimpleNamespace(control=Path('/protected/control.json'), context=ContextVar('ctx', default=None))
        self.ordinary = SimpleNamespace(lease=SimpleNamespace(verify=Mock()), account=SimpleNamespace(owner=0),
                                        begin_entry=Mock(side_effect=lambda *a, **k: self.armed), finish_entry=Mock())
        for target, value in (
                ('executor.account_native_ordinary.datetime', FixedNow),
                ('executor.account_native_ordinary.read_fixed', Mock(side_effect=self.read_fixed)),
                ('executor.account_native_ordinary.check_entry_control', Mock()),
                ('executor.account_native_ordinary.execute_target_order', Mock(side_effect=self.execute)),
                ('executor.account_native_ordinary._native_target_open_allowed',
                 Mock(side_effect=lambda bot, plan: self.open_allowed)),
                ('executor.live_orders_v1.target_trade_identity', Mock(side_effect=lambda trade: trade.identity)),
                ('freqtrade.persistence.Trade.get_open_trades', Mock(side_effect=lambda: self.local))):
            started = patch(target, value)
            self.mocks = getattr(self, 'mocks', {})
            self.mocks[target.rsplit('.', 1)[-1]] = started.start()
            self.addCleanup(started.stop)

    @contextmanager
    def wire_tx(self):
        yield 'wire-connection'

    def read_fixed(self, path, owner, limit):
        self.assertEqual((path, owner, limit), (self.guard.control, 0, 50_000))
        return self.control

    def execute(self, bot, plan, trade):
        self.seen_context.append(self.guard.context.get())
        if isinstance(self.dispatched, Exception):
            raise self.dispatched
        return self.dispatched

    def trade(self, **over):
        value = dict(pair=PAIR, identity=IDENTITY, has_open_orders=False)
        value.update(over)
        return SimpleNamespace(**value)

    def enter(self, inputs=None):
        return O.enter_published_target(self.bot, self.guard, self.ordinary,
                                        self.inputs if inputs is None else inputs)

    def assertNotEntered(self):
        self.ordinary.begin_entry.assert_not_called()
        self.mocks['execute_target_order'].assert_not_called()

    # --- the accepted path -----------------------------------------------

    def test_open_dispatches_once_inside_the_entry_context(self):
        self.assertEqual(self.enter(), {'state': 'TARGET_ENTRY_NATIVE_RETURNED', 'accepted': True,
                                        'client_order_id': CLIENT})
        self.ordinary.lease.verify.assert_called_once_with()
        self.mocks['check_entry_control'].assert_called_once_with({'b': 1}, self.control, now=NOW)
        self.ordinary.begin_entry.assert_called_once_with(
            PAIR, BOUNDARY, 'long', notional='40', fee_rate='0.0005', order_plan=self.order_plan,
            position_plan=self.control['live_target_entry']['position_plan'], commission_quote={'q': 1})
        self.mocks['execute_target_order'].assert_called_once_with(self.bot, self.plan, None)
        self.assertEqual(self.seen_context, [{
            'kind': 'ENTRY', 'pair': PAIR, 'signal_at': BOUNDARY, 'trade': None, 'client_id': CLIENT,
            'order_plan': self.order_plan, 'position_plan': self.control['live_target_entry']['position_plan'],
            'live_target_order': self.plan}])
        self.assertIsNone(self.guard.context.get())
        self.ordinary.finish_entry.assert_called_once_with(CLIENT)

    def test_sell_is_short_and_a_native_refusal_is_reported(self):
        self.plan['side'] = 'sell'
        self.dispatched = None
        self.assertEqual(self.enter()['accepted'], False)
        self.assertEqual(self.ordinary.begin_entry.call_args.args[2], 'short')

    def test_add_uses_the_one_owned_original_trade(self):
        self.plan['action'] = 'ADD'
        trade = self.trade()
        self.local = [trade, self.trade(pair='BTC/USDT:USDT')]
        self.assertEqual(self.enter()['state'], 'TARGET_ENTRY_NATIVE_RETURNED')
        self.mocks['execute_target_order'].assert_called_once_with(self.bot, self.plan, trade)
        self.assertIs(self.seen_context[0]['trade'], trade)
        self.mocks['_native_target_open_allowed'].assert_not_called()

    # --- not offered -------------------------------------------------------

    def test_unevaluated_decision_or_other_execution_is_not_offered(self):
        for inputs in (None, {}, {'decision': dict(self.inputs['decision'], state='WAIT')}):
            with self.subTest(inputs=inputs):
                self.assertIsNone(O.enter_published_target(self.bot, self.guard, self.ordinary, inputs))
        self.mocks['read_fixed'].assert_not_called()
        for name, change in (('execution', {'live_rule_execution': 'OTHER'}),
                             ('no plan', {'live_target_order': None})):
            with self.subTest(name):
                saved = dict(self.control)
                self.control.update(change)
                self.assertIsNone(self.enter())
                self.control.clear()
                self.control.update(saved)
        for action in ('REDUCE', 'CLOSE', None):
            with self.subTest(action=action):
                self.plan['action'] = action
                self.assertIsNone(self.enter())
        self.assertNotEntered()

    def test_gate_and_plan_must_be_current(self):
        changes = {
            'reconciliation': lambda: self.control.update(reconciliation='FAIL'),
            'entries closed': lambda: self.control.update(new_entries_allowed=False),
            'retirement': lambda: self.control.update(live_retirement={'x': 1}),
            'retirement hold': lambda: self.control.update(live_retirement_hold=True),
            'retirement error': lambda: self.control.update(live_retirement_error='e'),
            'control revision': lambda: self.control.update(live_rule_revision_sha256='9' * 64),
            'input revision': lambda: self.inputs.update(revision_sha256='9' * 64),
            'decision': lambda: self.inputs['decision'].update(decision_sha256='9' * 64),
            'boundary': lambda: self.inputs['decision'].update(boundary='2026-12-15T05:59:00Z'),
            'not yet': lambda: (self.plan.update(signal_at='2026-12-15T06:00:31Z'),
                                self.inputs['decision'].update(boundary='2026-12-15T06:00:31Z')),
            'expired': lambda: self.plan.update(valid_until='2026-12-15T06:00:30Z'),
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.setUp()
                change()
                self.assertEqual(self.enter(), {'state': 'TARGET_ENTRY_NOT_CURRENT'})
                self.assertNotEntered()
        # The window includes its first instant and ends just before valid_until.
        for signal_at, valid_until in (('2026-12-15T06:00:30Z', '2026-12-15T06:01:00Z'),
                                       (BOUNDARY, '2026-12-15T06:00:30.000001Z')):
            with self.subTest(signal_at=signal_at, valid_until=valid_until):
                self.setUp()
                self.plan.update(signal_at=signal_at, valid_until=valid_until)
                self.inputs['decision']['boundary'] = signal_at
                self.assertEqual(self.enter()['state'], 'TARGET_ENTRY_NATIVE_RETURNED')

    # --- the trade --------------------------------------------------------

    def test_add_needs_exactly_one_owned_idle_original(self):
        cases = {'none': [], 'two': [self.trade(), self.trade()],
                 'other identity': [self.trade(identity={'id': 8, 'pair': PAIR})],
                 'open orders': [self.trade(has_open_orders=True)], 'not owned': 'not owned'}
        for name, local in cases.items():
            with self.subTest(name):
                self.setUp()
                self.plan['action'] = 'ADD'
                if local == 'not owned':
                    self.owned, local = False, [self.trade()]
                self.local = local
                self.assertEqual(self.enter(), {'state': 'TARGET_ENTRY_ORIGINAL_TRADE_UNAVAILABLE'})
                self.assertNotEntered()

    def test_open_needs_no_local_trade_and_native_permission(self):
        self.local = [self.trade()]
        self.assertEqual(self.enter(), {'state': 'TARGET_ENTRY_ORIGINAL_TRADE_UNAVAILABLE'})
        self.mocks['_native_target_open_allowed'].assert_not_called()
        self.setUp()
        self.local = [self.trade(pair='BTC/USDT:USDT')]
        self.open_allowed = False
        self.assertEqual(self.enter(), {'state': 'TARGET_ENTRY_NATIVE_PROTECTION'})
        self.mocks['_native_target_open_allowed'].assert_called_once_with(self.bot, self.plan)
        self.assertNotEntered()

    # --- frozen plan, wire and permit -------------------------------------

    def test_position_plan_must_be_this_plan(self):
        self.control['live_target_entry']['position_plan'] = {'live_target_order': dict(self.plan, side='sell')}
        self.assertEqual(self.enter(), {'state': 'TARGET_ENTRY_POSITION_PLAN_CHANGED'})
        self.assertNotEntered()

    def test_an_existing_wire_row_blocks_entry(self):
        self.wire_row = {'client': CLIENT}
        self.assertEqual(self.enter(), {'state': 'TARGET_ENTRY_ORIGINAL_WIRE_EXISTS'})
        self.wire.row.assert_called_once_with('wire-connection', CLIENT)
        self.assertNotEntered()

    def test_unarmed_permit_waits_and_another_client_is_not_dispatched(self):
        self.armed = (False, 'WAIT_RESERVE', None)
        self.assertEqual(self.enter(), {'state': 'TARGET_ENTRY_WAIT_ORIGINAL_PERMIT', 'reason': 'WAIT_RESERVE',
                                        'client_order_id': CLIENT})
        self.mocks['execute_target_order'].assert_not_called()
        self.ordinary.finish_entry.assert_not_called()
        self.setUp()
        self.armed = (True, None, 'qf-client-2')
        state = self.enter()
        self.assertEqual(state['state'], 'TARGET_ENTRY_AWAIT_ORIGINAL_RECONCILIATION')
        self.mocks['execute_target_order'].assert_not_called()

    # --- failures ---------------------------------------------------------

    def test_a_dispatch_failure_still_finishes_and_resets(self):
        self.dispatched = RuntimeError('boom')
        self.assertEqual(self.enter(), {'state': 'TARGET_ENTRY_AWAIT_ORIGINAL_RECONCILIATION',
                                        'reason': 'RuntimeError'})
        self.ordinary.finish_entry.assert_called_once_with(CLIENT)
        self.assertIsNone(self.guard.context.get())

    def test_lease_or_control_failure_is_reported_not_raised(self):
        self.ordinary.lease.verify.side_effect = PermissionError('lease')
        self.assertEqual(self.enter(), {'state': 'TARGET_ENTRY_AWAIT_ORIGINAL_RECONCILIATION',
                                        'reason': 'PermissionError'})
        self.mocks['read_fixed'].assert_not_called()
        self.setUp()
        self.mocks['check_entry_control'].side_effect = ValueError('control')
        self.assertEqual(self.enter()['reason'], 'ValueError')
        self.assertNotEntered()


if __name__ == '__main__':
    unittest.main()
