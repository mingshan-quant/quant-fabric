"""LiveAccountRoot._target_order_check: the last recheck before a live target order.

Each refusal of the protected offer, the fee basis, the OPEN preconditions and
the ADD holding, risk basis, adopted legs and risk receipt is driven on its own
input. The receiver is a stand-in carrying only what the check reads; no
exchange, engine, network or order. Values are synthetic.
"""
import json, sqlite3, sys, tempfile, unittest
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from executor import live_account_v1 as L, account_native_client as C, account_native_root as A
from executor.account_gate_v1 import (LiveTargetAccountFeeUnavailable, LiveTargetOpenRiskUnavailable,
                                      digest, encoded, stamp)
from producer.contract_v1 import ContractError, sha256

NOW = datetime(2026, 12, 15, 4, 0, tzinfo=timezone.utc)
PAIR = 'ETH/USDT:USDT'
REV = 'r' * 64
SRC = 'v' * 64
RUN = 'live-' + 'a' * 32
CLIENT = 'qf-client-1'
IDENT = 'trade-identity-1'
SCOPE = 'scope-1'
CHANGED = 'live_net_protected_offer_changed'
HOLDING = 'live_net_add_original_holding_changed'


class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.order = {'action': 'ADD', 'pair': PAIR, 'side': 'buy', 'target_trade': IDENT, 'trade_id': 7,
                      'position_quantity': '2', 'signal_at': stamp(NOW - timedelta(seconds=10)),
                      'valid_until': stamp(NOW + timedelta(seconds=30)), 'revision_sha256': REV,
                      'run_id': RUN, 'leverage': '1'}
        self.body = {'position_plan': {'live_target_order': self.order, 'stop_price': '90', 'stoploss': -0.1},
                     'order_plan': {'notional': '20'}, 'commission_quote': {'rate': '0.0004'},
                     'client_order_id': CLIENT, 'fee_rate': '0.0004'}
        self.entry = {k: self.body[k] for k in ('position_plan', 'order_plan', 'commission_quote')}
        self.source = {'entry': self.entry}
        self.record = {'execution_commission_read': {'kind': 'native'}}
        self.protected = {'live_rule_execution': 'SIGNED_NET_TARGET_V1', 'live_target_order': self.order,
                          'new_entries_allowed': True, 'live_rule_revision_sha256': REV,
                          'live_target_entry': self.entry}
        self.checked = {'expected_quantities': {PAIR: '2'}}
        self.current = {'new_entries_allowed': True, 'reconciliation': 'PASS', 'live_rule_revision_sha256': REV,
                        'live_venue': {'reconciliation': self.checked}}
        self.trade = {'id': 7, 'stop_loss': 90.0, 'pair': PAIR, 'is_open': True}
        self.legs = [{'ft_trade_id': 7, 'ft_order_side': 'buy', 'filled': '1', 'order_id': 'o1', 'amount': '1', 'id': 101, 'ft_is_open': False},
                     {'ft_trade_id': 7, 'ft_order_side': 'buy', 'filled': '1', 'order_id': 'o2', 'amount': '1', 'id': 102, 'ft_is_open': False}]
        self.snapshot = {'trades': [self.trade], 'orders': self.legs, 'snapshot_sha256': 's' * 64}
        self.venue = {'open_orders': [], 'quantities': {}}
        self.held = (self.trade, {'id': 101}, IDENT, L.number('2'))
        self.seeds = {'o1': {'target_trade': 'birth-has-own-seed'}, 'o2': {'target_trade': IDENT}}
        self.leg_state = {}
        self.deadline = {'protected': NOW + timedelta(hours=1), 'current': NOW + timedelta(hours=1)}
        self.pin = (REV,)
        self.frozen = None
        self.receiver = None
        self.conn = sqlite3.connect(':memory:')
        self.addCleanup(self.conn.close)
        self.conn.execute('CREATE TABLE live_rule_publications (scope, run_id, revision, revision_sha256)')
        self.conn.execute('CREATE TABLE live_rule_net_order_offers (scope, client_id, order_sha256, body, source)')

    def make(self):
        self.leg_calls = []
        def leg(ctx, trade, order_id, amount, connection, worker):
            self.leg_calls.append((order_id, amount))
            return {'state': self.leg_state.get(order_id, 'ADOPTED'), 'seed': self.seeds[order_id],
                    'request': {'intent_id': 'i-' + order_id}}
        self.risk = Mock(return_value=({'combined': 'ok'}, {'sha256': 'p' * 64}, {'sha256': 'c' * 64}))
        self.receiver = SimpleNamespace(
            _current_entry_control=self.current, base=self.base, owner=0, uid=0, gate=SimpleNamespace(scope=SCOPE),
            venue_source_sha256=SRC, reconciled=True, _target_fee=None,
            _check_target_account_fee=Mock(), _retain_commission_original=Mock(),
            _target_snapshot=self.snapshot, venue=self.venue, _target_bracket=(CLIENT, {'b': 1}, {'sha256': 'k' * 64}),
            _held_target_add_trade=Mock(side_effect=lambda *a: self.held), _signed_add_risk=self.risk,
            _target_entry_leg=leg, _signed_entry_bracket=Mock(return_value={'bracket': 1}))
        return self.receiver

    def run_check(self, body=None, record=None, observation=None, receiver=None):
        receiver = receiver or self.receiver or self.make()
        conn = self.conn
        conn.execute('DELETE FROM live_rule_publications'); conn.execute('DELETE FROM live_rule_net_order_offers')
        if self.pin is not None:
            conn.execute('INSERT INTO live_rule_publications VALUES (?,?,?,?)', (SCOPE, RUN, 1, self.pin[0]))
        frozen = self.frozen if self.frozen is not None else (digest(self.order), encoded(self.order), json.dumps(self.source))
        if frozen != ():
            conn.execute('INSERT INTO live_rule_net_order_offers VALUES (?,?,?,?,?)', (SCOPE, CLIENT, *frozen))
        def deadline(record, control, path, owner):
            self.assertEqual(path, self.base / 'control/entry_gate.json')
            return self.deadline['protected' if control is self.protected else 'current']
        worker = sqlite3.connect(':memory:'); self.addCleanup(worker.close)
        with ExitStack() as st:
            st.enter_context(patch.object(L, 'read_fixed', return_value=self.protected))
            st.enter_context(patch.object(C, 'check_entry_control', return_value=None))
            st.enter_context(patch.object(C, 'net_entry_deadline', side_effect=deadline))
            st.enter_context(patch.object(A, 'connect_ro', return_value=worker))
            return L.LiveAccountRoot._target_order_check(receiver, conn, self.record if record is None else record,
                                                         self.body if body is None else body,
                                                         observation or {'source_sha256': SRC}, NOW)

    def refused(self, reason, exc=ContractError, **kw):
        with self.assertRaisesRegex(exc, reason):
            self.run_check(**kw)


class ProtectedOffer(Check):
    def test_add_accepted_and_receipt_kept(self):
        out = self.run_check()
        self.assertEqual(out, {'target_order': self.order, 'source_sha256': SRC, 'held_quantity': '2',
                               'held_leverage': '1', 'position_intent_ids': ['i-o1', 'i-o2'], 'combined_risk_pass': True})
        self.assertEqual(self.leg_calls, [('o1', L.number('1')), ('o2', L.number('1'))])
        self.risk.assert_called_once_with(self.order, self.trade, {'sha256': 'k' * 64}, '0.0004', NOW)
        (body,), = self.conn.execute('SELECT body FROM live_target_add_risk_checks WHERE scope=? AND client_id=? AND source_sha256=?',
                                     (SCOPE, CLIENT, SRC)).fetchall()
        detail = json.loads(body)
        self.assertEqual(detail['position_intent_ids'], ['i-o1', 'i-o2'])
        self.assertEqual(detail['order_sha256'], digest(self.order))
        self.assertNotIn('account_commission_sha256', detail)
        self.assertEqual(self.run_check(), out)  # same receipt is accepted again

    def test_each_protected_offer_condition(self):
        cases = [('protected', 'live_rule_execution', 'OTHER'), ('protected', 'live_target_order', dict(self.order, leverage='2')),
                 ('protected', 'new_entries_allowed', False), ('current', 'new_entries_allowed', False),
                 ('current', 'reconciliation', 'FAIL'), ('protected', 'live_retirement', True),
                 ('protected', 'live_retirement_hold', True), ('protected', 'live_retirement_error', 'x'),
                 ('current', 'live_rule_revision_sha256', 'x' * 64), ('protected', 'live_rule_revision_sha256', 'x' * 64)]
        for where, key, value in cases:
            with self.subTest(where=where, key=key):
                target = getattr(self, where); saved = target.get(key, None); had = key in target
                target[key] = value
                self.receiver = None
                self.refused(CHANGED)
                if had: target[key] = saved
                else: del target[key]
        self.receiver = None
        self.run_check()

    def test_signal_window_edges(self):
        for signal, until, ok in ((NOW, NOW + timedelta(seconds=1), True),
                                  (NOW + timedelta(seconds=1), NOW + timedelta(seconds=2), False),
                                  (NOW - timedelta(seconds=5), NOW, False)):
            with self.subTest(signal=signal, until=until):
                self.setUp()
                self.order.update(signal_at=stamp(signal), valid_until=stamp(until))
                if ok: self.run_check()
                else: self.refused(CHANGED)

    def test_both_entry_deadlines_must_be_after_now(self):
        for which in ('protected', 'current'):
            for at, ok in ((NOW, False), (NOW + timedelta(microseconds=1), True)):
                with self.subTest(which=which, at=at):
                    self.deadline = {'protected': NOW + timedelta(hours=1), 'current': NOW + timedelta(hours=1), which: at}
                    if ok: self.run_check()
                    else: self.refused(CHANGED)

    def test_order_revision_venue_source_and_reconciled(self):
        self.order['revision_sha256'] = 'x' * 64
        self.refused(CHANGED)
        self.setUp(); self.make(); self.receiver.venue_source_sha256 = 'w' * 64
        self.refused(CHANGED)
        self.setUp(); self.make(); self.receiver.reconciled = False
        self.refused(CHANGED)
        self.setUp(); self.make()
        self.refused(CHANGED, observation={'source_sha256': 'w' * 64})

    def test_publication_pin_and_frozen_offer(self):
        for pin in (None, ('x' * 64,)):
            with self.subTest(pin=pin):
                self.setUp(); self.pin = pin; self.refused(CHANGED)
        self.setUp(); self.frozen = (); self.refused(CHANGED)
        self.setUp(); self.frozen = ('x' * 64, encoded(self.order), json.dumps(self.source)); self.refused(CHANGED)
        self.setUp(); self.frozen = (digest(self.order), encoded(dict(self.order, extra=1)), json.dumps(self.source)); self.refused(CHANGED)

    def test_frozen_entry_must_equal_protected_and_request(self):
        self.source = {'entry': {}}
        self.refused(CHANGED)
        self.setUp(); self.protected['live_target_entry'] = dict(self.entry, order_plan={'notional': '21'})
        self.refused(CHANGED)
        for field in ('position_plan', 'order_plan', 'commission_quote'):
            with self.subTest(field=field):
                self.setUp()
                body = dict(self.body, **{field: dict(self.body[field], changed=True)})
                self.refused(CHANGED, body=body)


class FeeBasis(Check):
    def fee(self, age=5, rate='0.0004'):
        return {'source': {'received_at': stamp(NOW - timedelta(seconds=age)), 'sha256': 'f' * 64}, 'fee_rate': rate}

    def test_engine_fee_read_needs_a_quote(self):
        self.body['commission_quote'] = {}; self.entry['commission_quote'] = {}
        self.refused('live_net_account_fee_changed')
        self.refused('live_net_account_fee_changed', record={'execution_commission_read': {}})

    def test_account_fee_freshness_match_and_rate(self):
        rec = {'execution_commission_read': None}
        r = self.make(); r._target_fee = self.fee(20); r._check_target_account_fee.return_value = self.fee(20)
        out = self.run_check(record=rec)
        r._check_target_account_fee.assert_called_once_with(self.order, self.fee(20)['source'], now=NOW)
        self.assertEqual(out['target_order'], self.order)
        raw = encoded({'scope': SCOPE, 'account_source_sha256': SRC, 'commission': self.fee(20)}).encode()
        r._retain_commission_original.assert_called_once_with(self.conn, sha256(raw), raw)
        (body,), = self.conn.execute('SELECT body FROM live_target_add_risk_checks').fetchall()
        self.assertEqual(json.loads(body)['account_commission_sha256'], 'f' * 64)
        self.assertEqual(json.loads(body)['account_commission_original_sha256'], sha256(raw))
        for fee in (None, self.fee(21)):
            with self.subTest(fee=fee):
                self.setUp(); r = self.make(); r._target_fee = fee; r._check_target_account_fee.return_value = fee
                self.refused('live_net_account_fee_unavailable', exc=LiveTargetAccountFeeUnavailable, record=rec)
        self.setUp(); r = self.make(); r._target_fee = self.fee(); r._check_target_account_fee.return_value = self.fee(6)
        self.refused('live_net_account_fee_changed', record=rec)
        self.setUp(); r = self.make(); r._target_fee = self.fee(rate='0.0005'); r._check_target_account_fee.return_value = self.fee(rate='0.0005')
        self.refused('live_net_account_fee_changed', record=rec)
        self.setUp(); r = self.make(); r._target_fee = self.fee(rate='0.0003'); r._check_target_account_fee.return_value = self.fee(rate='0.0003')
        self.run_check(record=rec)


class OpenTarget(Check):
    def setUp(self):
        super().setUp()
        self.order.update(action='OPEN', target_trade=None, trade_id=None, position_quantity='0')
        self.snapshot['trades'] = []

    def test_open_without_pricing_returns_proof(self):
        self.assertEqual(self.run_check(), {'target_order': self.order, 'source_sha256': SRC})

    def test_open_requires_no_holding_anywhere(self):
        cases = [lambda: self.order.update(target_trade=IDENT), lambda: self.order.update(trade_id=7),
                 lambda: self.order.update(position_quantity='1'), lambda: self.venue['quantities'].update({PAIR: '1'}),
                 lambda: self.snapshot['trades'].append(dict(self.trade, is_open=True)),
                 lambda: self.venue['open_orders'].append({'symbol': 'ETHUSDT'})]
        for i, change in enumerate(cases):
            with self.subTest(case=i):
                self.setUp(); change(); self.refused(CHANGED)
        self.setUp(); self.venue['quantities'][PAIR] = '0'; self.snapshot['trades'].append(dict(self.trade, is_open=False))
        self.venue['open_orders'].append({'symbol': 'BTCUSDT'}); self.snapshot['trades'].append(dict(self.trade, pair='BTC/USDT:USDT'))
        self.run_check()

    def test_priced_open_needs_this_orders_bracket(self):
        self.source['pricing_sha256'] = 'q' * 64
        for bracket in (None, ('other-client', {}, {'sha256': 'k' * 64})):
            with self.subTest(bracket=bracket):
                r = self.make(); r._target_bracket = bracket
                self.refused('live_net_open_bracket_unavailable', exc=LiveTargetOpenRiskUnavailable)


class AddHolding(Check):
    def test_held_trade_and_bracket_required(self):
        self.held = None
        self.refused('live_net_add_combined_risk_unavailable')
        self.setUp(); r = self.make(); r._target_bracket = None
        self.refused('live_net_add_combined_risk_unavailable')

    def test_holding_identity_quantity_and_quiet_orders(self):
        def other_identity():
            self.held = (self.trade, {'id': 101}, 'other', L.number('2')); self.seeds['o2'] = {'target_trade': 'other'}
        def larger_holding():
            self.held = (self.trade, {'id': 101}, IDENT, L.number('3')); self.checked['expected_quantities'][PAIR] = '3'
        cases = [other_identity, larger_holding,
                 lambda: self.checked['expected_quantities'].update({PAIR: '3'}),
                 lambda: self.venue['open_orders'].append({'symbol': 'ETHUSDT'}),
                 lambda: self.snapshot['orders'].append(dict(self.legs[0], id=103, filled='0', ft_is_open=True))]
        for i, change in enumerate(cases):
            with self.subTest(case=i):
                self.setUp(); change(); self.refused(HOLDING)
        self.setUp(); self.venue['open_orders'].append({'symbol': 'BTCUSDT'})
        self.snapshot['orders'].append(dict(self.legs[0], id=104, ft_trade_id=8, filled='0', ft_is_open=True))
        self.run_check()

    def test_risk_basis_must_be_this_client_and_trade_stop(self):
        r = self.make(); r._target_bracket = ('other-client', {}, {'sha256': 'k' * 64})
        self.refused('live_net_add_signed_risk_basis_changed')
        self.setUp(); self.body['position_plan']['stop_price'] = '91'
        self.refused('live_net_add_signed_risk_basis_changed')
        self.setUp(); self.body['position_plan']['stop_price'] = '90.00'
        self.run_check()

    def test_only_filled_same_side_legs_of_this_trade_are_adopted(self):
        self.snapshot['orders'] = self.legs + [
            dict(self.legs[0], order_id='x1', ft_trade_id=8), dict(self.legs[0], order_id='x2', ft_order_side='sell'),
            dict(self.legs[0], order_id='x3', filled='0'), dict(self.legs[0], order_id='x4', filled=None)]
        self.assertEqual(self.run_check()['position_intent_ids'], ['i-o1', 'i-o2'])
        self.assertEqual([c[0] for c in self.leg_calls], ['o1', 'o2'])

    def test_every_leg_adopted_and_later_legs_seeded_for_this_trade(self):
        self.leg_state = {'o2': 'PENDING'}
        self.refused(HOLDING)
        self.setUp(); self.leg_state = {'o1': 'PENDING'}
        self.refused(HOLDING)
        self.setUp(); self.seeds['o2'] = {'target_trade': 'other'}
        self.refused(HOLDING)

    def test_changed_risk_receipt_for_same_source_refused(self):
        self.run_check()
        r = self.make(); r._signed_add_risk = Mock(return_value=({'combined': 'other'}, {'sha256': 'p' * 64}, {'sha256': 'c' * 64}))
        self.refused('live_net_add_risk_receipt_changed', receiver=r)
        self.run_check(observation={'source_sha256': SRC}, receiver=self.make())


if __name__ == '__main__':
    unittest.main()
