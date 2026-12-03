from datetime import datetime, timedelta, timezone
import unittest

from executor.account_gate_v1 import digest, stamp
from executor.live_net_targets import apply_rule_decision, reconcile_rule_targets
from producer.contract_v1 import ContractError


PAIR = 'ETH/USDT:USDT'
NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)
A, B = 'a' * 64, 'b' * 64
RUN_ID, WRITER = 'live-' + '0' * 32, 'c' * 64


def revision(number, packages):
    rules = [dict(package_sha256=package, strategy_sha256=package, params_sha256='d' * 64,
                  config_fragment_sha256='e' * 64, pairs=[PAIR],
                  source_at=stamp(NOW - timedelta(days=1)), expires_at=stamp(NOW + timedelta(days=1)))
             for package in packages]
    return dict(schema_version=1, writer_run_id=RUN_ID, writer_package_sha256=WRITER,
                revision=number, staged_at=stamp(NOW), rules=rules)


def receipt(published, boundary, signals):
    rules = [dict(package_sha256=member['package_sha256'], source_sha256=member['strategy_sha256'],
                  params_sha256=member['params_sha256'], config_sha256=member['config_fragment_sha256'],
                  signals={PAIR: signal})
             for member, signal in zip(published['rules'], signals)]
    decision = dict(schema_version=1, run_id=RUN_ID, writer_package_sha256=WRITER,
                    revision=published['revision'], revision_sha256=digest(published), boundary=stamp(boundary),
                    valid_until=stamp(boundary + timedelta(seconds=60)), rules=rules)
    return dict(decision, decision_sha256=digest(decision))


def signal(entry=None, *, exit_long=False, exit_short=False):
    return dict(entry=entry, exit_long=exit_long, exit_short=exit_short)


class LiveNetTargets(unittest.TestCase):
    def test_entry_expiry_preserves_the_held_sleeve_until_revision_removes_it(self):
        published = revision(1, [A])
        published['rules'][0]['expires_at'] = stamp(NOW + timedelta(seconds=60))
        entry = receipt(published, NOW, [signal('long')])
        first = apply_rule_decision(published, entry, {A: {PAIR: '0.006'}}, None, now=NOW)
        later = NOW + timedelta(hours=1)
        expired = receipt(published, later, [])
        held = apply_rule_decision(published, expired, {}, first, now=later)
        self.assertEqual(held['targets'], {PAIR: '0.006'})
        self.assertEqual(held['retired_packages'], [])
        flat = {'trades': [], 'orders': []}
        venue = dict(modes_ok=True, quantities={}, open_orders=[])
        delta = reconcile_rule_targets(held, flat, venue, target_trade_ids=set(), unknown_pairs=set())
        self.assertEqual(delta[PAIR]['state'], 'WAIT_RULE_ENTRY_AUTHORITY')
        published = revision(2, [])
        removed = apply_rule_decision(published, receipt(published, later, []), {}, held, now=later)
        self.assertEqual(removed['targets'], {PAIR: '0'})
        self.assertEqual(removed['retired_packages'], [A])

    def test_signals_net_before_minimum_and_retirement_clears_only_its_sleeve(self):
        published = revision(1, [A, B])
        decision = receipt(published, NOW, [signal('long'), signal('short')])
        sizes = {A: {PAIR: '0.004'}, B: {PAIR: '0.004'}}
        first = apply_rule_decision(published, decision, sizes, None, now=NOW)
        self.assertEqual(first['targets'], {PAIR: '0'})
        self.assertEqual(first['contributions'], {A: {PAIR: '0.004'}, B: {PAIR: '-0.004'}})
        self.assertIs(apply_rule_decision(published, decision, sizes, first, now=NOW), first)
        with self.assertRaisesRegex(ContractError, 'same_decision_changed'):
            apply_rule_decision(published, decision, {A: {PAIR: '0.005'}, B: sizes[B]}, first, now=NOW)
        with self.assertRaisesRegex(ContractError, 'entry_sizing_missing'):
            apply_rule_decision(published, decision, {A: sizes[A]}, None, now=NOW)

        later = NOW + timedelta(hours=1)
        exits = receipt(published, later, [signal(exit_long=True), signal()])
        held = apply_rule_decision(published, exits, {}, first, now=later)
        self.assertEqual(held['contributions'], {A: {}, B: {PAIR: '-0.004'}})
        updated = revision(2, [A])
        amended = receipt(updated, later, [signal()])
        retired = apply_rule_decision(updated, amended, {}, held, now=later)
        self.assertEqual(retired['targets'], {PAIR: '0'})
        self.assertEqual(retired['retired_packages'], [B])
        with self.assertRaisesRegex(ContractError, 'previous_target_changed'):
            apply_rule_decision(published, exits, {}, retired, now=later)
        with self.assertRaisesRegex(ContractError, 'decision_unbound'):
            apply_rule_decision(updated, dict(amended, rules=[]), {}, held, now=later)

    def test_partially_filled_original_order_prevents_duplicate_or_counter_order(self):
        def inspect(position, target, *, size=None, filled='0', side='buy', managed=True, unknown=False):
            snapshot = {'trades': [{'id': 1, 'pair': PAIR, 'is_open': True, 'is_short': position.startswith('-')}],
                        'orders': [{'ft_trade_id': 1, 'ft_pair': PAIR, 'order_id': '11', 'ft_is_open': False,
                                    'ft_order_side': 'sell' if position.startswith('-') else 'buy',
                                    'filled': str(abs(int(position)) - (int(filled) if side ==
                                                  ('sell' if position.startswith('-') else 'buy') else -int(filled)))}]}
            venue = {'modes_ok': True, 'quantities': {PAIR: position}, 'open_orders': []}
            if size is not None:
                snapshot['orders'].append(dict(ft_trade_id=1, ft_pair=PAIR, order_id='12', ft_is_open=True,
                                               ft_order_side=side, filled=filled))
                venue['open_orders'].append(dict(symbol='ETHUSDT', orderId=12, side=side.upper(),
                                                 origQty=size, executedQty=filled))
            if position == '0' and size is None:
                snapshot = {'trades': [], 'orders': []}
            return reconcile_rule_targets({'targets': {PAIR: target}}, snapshot, venue,
                                          target_trade_ids={1} if managed else set(),
                                          unknown_pairs={PAIR} if unknown else set())[PAIR]

        for position, filled, pending in [('4', '0', '6'), ('7', '3', '3')]:
            row = inspect(position, '10', size='6', filled=filled)
            self.assertEqual((row['state'], row['order_ids'], row['in_flight_quantity'], row['residual_quantity']),
                             ('WAIT_ORDER', ['12'], pending, '0'))
        self.assertEqual(inspect('10', '10', size='2')['state'], 'CANCEL_THEN_RECONCILE')
        self.assertEqual(inspect('10', '7', size='8', side='sell')['state'], 'CANCEL_THEN_RECONCILE')
        self.assertEqual(inspect('-10', '6', size='4')['state'], 'WAIT_ORDER')
        self.assertEqual(inspect('-10', '6')['state'], 'CLOSE')
        self.assertEqual(inspect('4', '-6', managed=False)['state'], 'ORIGINAL_TRADE')
        self.assertEqual(inspect('4', '-6', unknown=True)['state'], 'UNKNOWN')
        for position, target, expected in [
            ('0', '-4', 'OPEN'), ('-4', '-10', 'ADD'), ('-10', '-4', 'REDUCE'), ('-4', '0', 'CLOSE'),
            ('0', '4', 'OPEN'), ('4', '10', 'ADD'), ('10', '4', 'REDUCE'), ('4', '0', 'CLOSE'),
        ]:
            with self.subTest(position=position, target=target):
                self.assertEqual(inspect(position, target)['state'], expected)
