"""Each expiry projection row follows from its own inputs, one rule at a time.

project_rule_expiry turns one reconciled row plus the symbol's expiry inputs
into a target quantity, the expired stock it still carries, and the newest
Trade id.  Reconciliation, fill totals and the advance of earlier carried
stock are stand-ins here, so each case changes one input and checks the one
field it should move.
"""
import unittest
from decimal import Decimal
from unittest.mock import patch

import executor.live_net_targets as N

PAIR, OTHER = 'ETH/USDT:USDT', 'BTC/USDT:USDT'
A, B, X = 'a' * 64, 'b' * 64, 'c' * 64
TRADE = 7
ZERO = Decimal(0)


def inputs(**changes):
    body = dict(expired_packages=[], initial_active={}, active={}, initial_expired={}, expired={}, fresh={})
    body.update(changes)
    return body


class RuleExpiryProjection(unittest.TestCase):
    def project(self, holding, body, *, prior=None, advanced=None, trades=None):
        rows = {PAIR: dict(state='MATCHED', order_ids=[], position_quantity=str(holding), trade_id=TRADE)}
        targets = dict(targets_sha256='f' * 64, expiry_inputs={PAIR: body})
        snapshot = dict(trades=trades if trades is not None else [dict(id=TRADE, pair=PAIR)], orders=[])
        with patch.object(N, 'reconcile_rule_targets', return_value=rows), \
                patch.object(N, '_trade_fills', return_value=(ZERO, ZERO)), \
                patch.object(N, '_advance_expiry_stock', return_value=advanced) as advance:
            result = dict(N.project_rule_expiry(targets, snapshot, None, target_trade_ids={TRADE},
                                                unknown_pairs=set(), retained=set(),
                                                preceding={} if prior is None else {PAIR: prior}))
        self.assertEqual(advance.called, prior is not None)
        return result[PAIR]

    # -- the newest Trade id ---------------------------------------------------------------
    def test_latest_trade_id_is_the_newest_trade_on_this_pair(self):
        trades = [dict(id=3, pair=PAIR), dict(id=9, pair=PAIR), dict(id=5, pair=PAIR), dict(id=20, pair=OTHER)]
        self.assertEqual(self.project('1', inputs(), trades=trades)['latest_trade_id'], 9)

    # -- which expired packages take collateral stock ---------------------------------------
    def test_expired_package_with_no_held_side_quantity_takes_no_stock(self):
        for quantity in ('0', '-1'):
            with self.subTest(quantity=quantity):
                row = self.project('1', inputs(initial_expired={X: quantity}, expired={X: quantity}))
                self.assertEqual(row['carried'], {})

    def test_expired_package_takes_no_stock_once_active_backing_uses_it_all(self):
        body = inputs(initial_active={A: '1'}, active={A: '1'}, initial_expired={X: '1'}, expired={X: '1'})
        self.assertEqual(self.project('1', body)['carried'], {})

    def test_expired_package_takes_only_the_unbacked_stock(self):
        body = inputs(initial_active={A: '1'}, active={A: '1'}, initial_expired={X: '3'}, expired={X: '3'})
        self.assertEqual(self.project('2', body)['carried'], {X: '1'})

    def test_package_expired_in_an_earlier_projection_takes_no_new_stock(self):
        prior = dict(expired_packages=[X], active={})
        body = inputs(expired_packages=[X], initial_expired={X: '1'}, expired={X: '1'})
        row = self.project('1', body, prior=prior, advanced=(Decimal('1'), {}, ZERO))
        self.assertEqual(row['carried'], {})

    def test_package_already_carried_keeps_its_earlier_quantity(self):
        prior = dict(expired_packages=[], active={})
        body = inputs(expired={X: '2'})
        row = self.project('2', body, prior=prior, advanced=(Decimal('1'), {X: '1'}, ZERO))
        self.assertEqual(row['carried'], {X: '1'})

    # -- the target quantity ---------------------------------------------------------------
    def test_active_increase_raises_the_target(self):
        body = inputs(initial_active={A: '1'}, active={A: '2'})
        self.assertEqual(self.project('1', body)['target_quantity'], '2')

    def test_active_increase_on_the_short_side_lowers_the_target(self):
        body = inputs(initial_active={A: '-1'}, active={A: '-3'})
        self.assertEqual(self.project('-1', body)['target_quantity'], '-3')

    def test_unchanged_active_intent_on_a_holding_keeps_the_target(self):
        body = inputs(initial_active={A: '1'}, active={A: '1'}, fresh={A: '1'})
        self.assertEqual(self.project('1', body)['target_quantity'], '1')

    def test_flat_account_enters_on_fresh_active_intent(self):
        body = inputs(initial_active={A: '1'}, active={A: '1'}, fresh={A: '1'})
        self.assertEqual(self.project('0', body)['target_quantity'], '1')
        body = inputs(initial_active={A: '-2'}, active={A: '-2'}, fresh={A: '-2'})
        self.assertEqual(self.project('0', body)['target_quantity'], '-2')

    def test_flat_account_without_fresh_authority_stays_flat(self):
        body = inputs(initial_active={A: '1'}, active={A: '1'})
        self.assertEqual(self.project('0', body)['target_quantity'], '0')

    def test_withdrawn_opposite_intent_restores_carried_stock(self):
        # Earlier: 2 held, 1 of it carried for expired X, opposite intent B asked for 1 less.
        prior = dict(expired_packages=[], active={B: '-1'})
        body = inputs(active={}, expired={X: '1'})
        row = self.project('2', body, prior=prior, advanced=(Decimal('1'), {X: '1'}, ZERO))
        self.assertEqual(row['target_quantity'], '2')
        self.assertEqual(row['carried'], {X: '1'})

    def test_expired_offset_restores_no_more_than_was_withdrawn(self):
        # Package B expires while it held an opposite offset of 2; only 1 of stock is carried.
        prior = dict(expired_packages=[], active={B: '-2'})
        body = inputs(expired_packages=[B], active={}, expired={X: '1'})
        row = self.project('2', body, prior=prior, advanced=(Decimal('1'), {X: '1'}, ZERO))
        self.assertEqual(row['target_quantity'], '2')

    def test_changed_active_intent_moves_a_flat_target_before_fresh_authority_is_read(self):
        # Fresh authority is read only when nothing moved; a changed intent moves the target itself.
        self.assertEqual(self.project('0', inputs(active={A: '-1'}))['target_quantity'], '-1')
        self.assertEqual(self.project('0', inputs(active={B: '1'}))['target_quantity'], '1')

    def test_withdrawn_opposite_intent_alone_does_not_raise_the_target_above_the_holding(self):
        body = inputs(initial_active={X: '-1'}, active={X: '0'})
        self.assertEqual(self.project('3', body)['target_quantity'], '3')

    def test_expired_offset_restores_nothing_when_no_stock_is_unfilled(self):
        # B is withdrawn; A expires with an opposite offset, but no carried stock waits to come back.
        body = inputs(expired_packages=[A], initial_active={A: '-1', B: '1'}, active={})
        self.assertEqual(self.project('1', body)['target_quantity'], '0')

    def test_new_opposite_intent_cancels_what_an_expired_offset_would_restore(self):
        # X's opposite offset expires, but new opposite intent A asks for the same reduction.
        prior = dict(expired_packages=[], active={X: '-1'})
        body = inputs(expired_packages=[X], initial_active={B: '-1'}, active={A: '-1'}, expired={B: '1'})
        row = self.project('3', body, prior=prior, advanced=(Decimal('1'), {B: '1'}, ZERO))
        self.assertEqual(row['target_quantity'], '0')
        self.assertEqual(row['carried'], {B: '1'})


if __name__ == '__main__':
    unittest.main()
