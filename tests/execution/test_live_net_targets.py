from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from executor.account_gate_v1 import digest, stamp
from executor.live_net_targets import (NET_VALIDATION_ENVELOPE, apply_rule_decision, project_rule_expiry,
                                       reconcile_rule_targets, validation_resets_after_protection,
                                       validation_weights, unavailable_rule_stocks, UNAVAILABLE_CANDLES)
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


def receipt(published, boundary, signals, *, exit_only=()):
    if isinstance(signals, dict):
        selected = [(member, signals[member['package_sha256']]) for member in published['rules']
                    if member['package_sha256'] in signals]
    else:
        selected = zip(published['rules'], signals)
    rules = [dict(package_sha256=member['package_sha256'], source_sha256=member['strategy_sha256'],
                  params_sha256=member['params_sha256'], config_sha256=member['config_fragment_sha256'],
                  signals={member['pairs'][0]: signal},
                  **({'exit_only': True} if member['package_sha256'] in exit_only else {}))
             for member, signal in selected]
    decision = dict(schema_version=1, run_id=RUN_ID, writer_package_sha256=WRITER,
                    revision=published['revision'], revision_sha256=digest(published), boundary=stamp(boundary),
                    valid_until=stamp(boundary + timedelta(seconds=60)), rules=rules)
    return dict(decision, decision_sha256=digest(decision))


def signal(entry=None, *, exit_long=False, exit_short=False):
    return dict(entry=entry, exit_long=exit_long, exit_short=exit_short)


class LiveNetTargets(unittest.TestCase):
    def test_unavailable_marker_is_bound_and_cannot_contain_an_order_signal(self):
        published = revision(1, [A, B])
        prior = apply_rule_decision(published, receipt(published, NOW, [signal('long'), signal('long')]),
                                    {A:{PAIR:'2'}, B:{PAIR:'1'}}, None, now=NOW)
        later = NOW + timedelta(hours=1)
        decision = receipt(published, later, [signal(exit_long=True), signal()])
        decision['rules'][1]['data_unavailable'] = UNAVAILABLE_CANDLES
        decision['rules'][1]['unavailable_evidence'] = {'rows':3,'startup_candle_count':4,'market_sha256':'f'*64}
        decision['decision_sha256'] = digest({k:v for k,v in decision.items() if k != 'decision_sha256'})
        target = apply_rule_decision(published, decision, {}, prior, now=later)
        self.assertEqual(target['unavailable_rules'], {B:[PAIR]})
        self.assertEqual(unavailable_rule_stocks(target), ({PAIR:{B}}, set(), {PAIR}))
        self.assertEqual(apply_rule_decision(published, decision, {}, target, now=later), target)
        decision['rules'][1]['signals'][PAIR] = signal('long')
        decision['decision_sha256'] = digest({k:v for k,v in decision.items() if k != 'decision_sha256'})
        with self.assertRaisesRegex(ContractError, 'live_net_unavailable_signal_changed'):
            apply_rule_decision(published, decision, {B:{PAIR:'1'}}, prior, now=later)

    def test_unavailable_vote_cannot_increase_another_rules_validation_share(self):
        from executor.live_net_targets import _validation_sizes
        published = revision(1, [A, B])
        for member in published['rules']:
            member['minimum_validation_authority'] = 'FIXTURE'
        published['validation_weights'] = {'method': NET_VALIDATION_ENVELOPE,
                                           'shares': validation_weights(published['rules'])}
        decision = receipt(published, NOW, [signal('long'), signal()])
        ordinary = _validation_sizes(published, decision, {PAIR:'2'}, {PAIR})
        self.assertEqual(ordinary[A][PAIR], '2')
        decision['rules'][1]['data_unavailable'] = UNAVAILABLE_CANDLES
        missing = _validation_sizes(published, decision, {PAIR:'2'}, {PAIR})
        self.assertIsNone(missing[A][PAIR])
        self.assertNotIn(B, missing)

    def test_missing_vote_leaves_no_stale_minimum_intent_after_recovery(self):
        for direction in ('long','short'):
            with self.subTest(direction=direction):
                published = revision(1, [A, B])
                for member in published['rules']:
                    member['minimum_validation_authority'] = 'FIXTURE'
                published['validation_weights'] = {'method': NET_VALIDATION_ENVELOPE,
                                                   'shares': validation_weights(published['rules'])}
                missing = receipt(published, NOW, [signal(direction), signal()])
                missing['rules'][1].update(data_unavailable=UNAVAILABLE_CANDLES,
                    unavailable_evidence={'rows':3,'startup_candle_count':4,'market_sha256':'f'*64})
                missing['decision_sha256'] = digest({k:v for k,v in missing.items() if k != 'decision_sha256'})
                basis = dict(validation_envelopes={PAIR:'2'},validation_basis_sha256='1'*64)
                first = apply_rule_decision(published, missing, None, None, now=NOW,
                                            idle_validation_pairs=[PAIR], **basis)
                self.assertEqual(first['contributions'], {A:{}, B:{}})
                self.assertIsNone(first['sizes'][A][PAIR])
                later = NOW+timedelta(hours=1)
                restored = receipt(published, later, [signal(direction), signal()])
                fresh = apply_rule_decision(published, restored, None, first, now=later,
                                            idle_validation_pairs=[PAIR], **basis)
                self.assertEqual(fresh['contributions'][A][PAIR], '2' if direction == 'long' else '-2')

    def test_unqualified_missing_rule_does_not_reduce_validation_envelope(self):
        from executor.live_net_targets import _validation_sizes
        other = 'f'*64
        published = revision(1, [A, B, other])
        for member in published['rules'][:2]:
            member['minimum_validation_authority'] = 'FIXTURE'
        published['validation_weights'] = {'method': NET_VALIDATION_ENVELOPE,
                                           'shares': validation_weights(published['rules'])}
        decision = receipt(published, NOW, [signal('long'), signal(), signal()])
        decision['rules'][2]['data_unavailable'] = UNAVAILABLE_CANDLES
        self.assertEqual(_validation_sizes(published,decision,{PAIR:'2'},{PAIR})[A][PAIR], '2')

    def test_unavailable_opposed_sleeves_do_not_flatten_owned_stock(self):
        from types import SimpleNamespace
        from executor.live_account_v1 import LiveAccountRoot

        target = {'contributions':{A:{PAIR:'-1'}, B:{PAIR:'2'}}, 'targets':{PAIR:'1'},
                  'unavailable_rules':{B:[PAIR]}}
        snapshot, venue = self.stock('1')
        stock = {'b':{'package':B, 'quantity':[1,1]}}
        root = SimpleNamespace(venue=venue, _rule_entry_records=lambda *args: {},
            _expired_entry_packages=lambda *args: {}, _owned_rule_lots=lambda *args: stock)
        limits, unsupported, affected = unavailable_rule_stocks(target)
        self.assertEqual((limits,unsupported,affected), ({}, {PAIR}, {PAIR}))
        effective, capped, unproved = LiveAccountRoot._timed_target_inputs(
            root, None, target, snapshot, NOW, unavailable={PAIR:{B}})
        row = reconcile_rule_targets(effective, snapshot, venue, target_trade_ids={1},
                    unknown_pairs=unproved, timed_limits=capped, unproved_timed_stock=unproved)[PAIR]
        self.assertEqual((row['state'],row['effective_target_quantity']), ('UNKNOWN','1'))

    def test_unavailable_proof_gap_keeps_existing_timed_limit(self):
        from types import SimpleNamespace
        from executor.live_account_v1 import LiveAccountRoot

        target = {'contributions':{A:{PAIR:'2'}, B:{PAIR:'1'}}, 'targets':{PAIR:'3'}}
        snapshot, venue = self.stock('2.4')
        stock = {'a':{'package':A, 'quantity':[1,1]}}
        root = SimpleNamespace(venue=venue, _rule_entry_records=lambda *args: {},
            _expired_entry_packages=lambda *args: {PAIR:{A}}, _owned_rule_lots=lambda *args: stock)
        _, capped, unproved = LiveAccountRoot._timed_target_inputs(
            root, None, target, snapshot, NOW, unavailable={PAIR:{B}})
        self.assertEqual((capped, unproved), ({PAIR:{A:'1'}}, {PAIR}))

    def test_unavailable_empty_rule_only_spares_a_proven_short_reduction(self):
        from unittest.mock import Mock
        from executor.live_account_v1 import LiveAccountRoot

        missing = 'f' * 64
        published = revision(1, [A, B, missing])
        later = NOW + timedelta(hours=1)
        loaded = {'live_rule_timed_exit_v1': True}
        cases = [
            ('reduce', signal(), None, None, {1}, set(), loaded, 'REDUCE'),
            ('missing_stock', signal('short'), None, None, {1}, set(), loaded, 'UNKNOWN'),
            ('increase', signal(), signal('short'), None, {1}, set(), loaded, 'UNKNOWN'),
            ('reverse', signal(), signal('long', exit_short=True), None, {1}, set(), loaded, 'UNKNOWN'),
            ('pending', signal(), None, '0.1', {1}, set(), loaded, 'UNKNOWN'),
            ('unproved', signal(), None, None, set(), set(), loaded, 'UNKNOWN'),
            ('unresolved', signal(), None, None, {1}, {PAIR}, loaded, 'UNKNOWN'),
            ('legacy', signal(), None, None, {1}, set(), {}, 'UNKNOWN'),
        ]
        for name, missing_entry, new_signal, working, owned, unknown, capability, expected in cases:
            with self.subTest(name=name):
                initial = receipt(published, NOW, [signal('short'), signal('short'), missing_entry])
                sizes = {A: {PAIR: '1'}, B: {PAIR: '1'}}
                if missing_entry['entry']:
                    sizes[missing] = {PAIR: '1'}
                previous = apply_rule_decision(published, initial, sizes, None, now=NOW)
                signals = [signal(exit_short=True), new_signal or signal(), signal()]
                if name == 'reverse':
                    signals[:2] = [new_signal, signal()]
                decision = receipt(published, later, signals)
                decision['rules'][-1].update(data_unavailable=UNAVAILABLE_CANDLES,
                    unavailable_evidence={'rows': 499, 'startup_candle_count': 674, 'market_sha256': '9' * 64})
                decision['decision_sha256'] = digest({key: value for key, value in decision.items()
                                                      if key != 'decision_sha256'})
                sizes = {package: {PAIR: '3'} for package, selected in zip((A, B), signals)
                         if selected['entry']}
                targets = apply_rule_decision(published, decision, sizes, previous, now=later)
                snapshot, venue = self.stock('-3' if missing_entry['entry'] else '-2', working=working)
                root = object.__new__(LiveAccountRoot)
                root.venue = venue
                root._rule_entry_records = Mock(return_value={})
                root._expired_entry_packages = Mock(return_value={})
                root._expiry_projections = Mock(return_value={})
                for retain in (True, False):
                    rows, _, _ = root._reconcile_rule_decision(
                        None, targets, snapshot, owned, unknown, later, capability, retain=retain)
                    row = rows[PAIR]
                    self.assertEqual(row['state'], expected)
                    self.assertEqual(row['residual_quantity'], '1' if expected == 'REDUCE' else None)
                    root._expiry_projections.assert_called_with(
                        None, targets, snapshot, owned, {PAIR}, retain=retain)

    def test_unavailable_rule_is_capped_to_proven_stock_without_reopening(self):
        from types import SimpleNamespace
        from executor.live_account_v1 import LiveAccountRoot

        published = revision(1, [A, B])
        prior = apply_rule_decision(published, receipt(published, NOW, [signal('long'), signal('long')]),
                                    {A:{PAIR:'2'}, B:{PAIR:'1'}}, None, now=NOW)
        later = NOW + timedelta(hours=1)
        target = apply_rule_decision(published, receipt(published, later, [signal(exit_long=True), signal()]),
                                     {}, prior, now=later)

        def limited(holding, stock, *, working=None):
            snapshot, venue = self.stock(holding, working=working)
            root = SimpleNamespace(venue=venue, _rule_entry_records=lambda *args: {},
                _expired_entry_packages=lambda *args: {}, _owned_rule_lots=lambda *args: stock)
            effective, limits, unproved = LiveAccountRoot._timed_target_inputs(
                root, None, target, snapshot, later, unavailable={PAIR:{B}})
            row = reconcile_rule_targets(effective, snapshot, venue, target_trade_ids={1},
                unknown_pairs=unproved, timed_limits=limits, unproved_timed_stock=unproved)[PAIR]
            return row, limits, unproved

        row, _, _ = limited('0', {})
        self.assertEqual((row['state'], row['effective_target_quantity']), ('AT_TARGET', '0'))
        stock = {'a':{'package':A,'quantity':[2,1]}, 'b':{'package':B,'quantity':[2,5]}}
        row, limits, _ = limited('2.4', stock)
        self.assertEqual((row['state'], row['effective_target_quantity'], row['residual_quantity']),
                         ('REDUCE', '0.4', '-2.0'))
        self.assertEqual(limits, {PAIR:{B:'0.4'}})
        row, _, _ = limited('2.4', stock, working='0.6')
        self.assertEqual(row['state'], 'CANCEL_THEN_RECONCILE')
        row, limits, unproved = limited('2.4', {'b':stock['b']})
        self.assertEqual((row['state'], limits, unproved), ('UNKNOWN', {}, {PAIR}))
        short = dict(target, contributions={A:{}, B:{PAIR:'-1'}}, targets={PAIR:'-1'})
        snapshot, venue = self.stock('-1')
        root = SimpleNamespace(venue=venue)
        with self.assertRaisesRegex(ContractError, 'live_rule_unavailable_stock_unsupported'):
            LiveAccountRoot._timed_target_inputs(root, None, short, snapshot, later, unavailable={PAIR:{B}})

    def test_opposite_entry_without_held_exit_does_not_block_other_pair_close(self):
        other_pair = 'BTC/USDT:USDT'
        published = revision(1, [A, B])
        published['rules'][1]['pairs'] = [other_pair]
        opened = receipt(published, NOW, [signal('long'), signal('long')])
        prior = apply_rule_decision(published, opened, {A: {PAIR: '2'}, B: {other_pair: '1'}}, None, now=NOW)
        later = NOW + timedelta(hours=1)
        decision = receipt(published, later, [signal('short'), signal(exit_long=True)])
        target = apply_rule_decision(published, decision, {A: {PAIR: '3'}}, prior, now=later)
        self.assertEqual(target['contributions'], {A: {PAIR: '2'}, B: {}})
        native, venue = self.stock('1')
        native['trades'][0]['pair'] = other_pair
        native['orders'][0]['ft_pair'] = other_pair
        venue['quantities'] = {other_pair: '1'}
        rows = reconcile_rule_targets(target, native, venue, target_trade_ids={1}, unknown_pairs=set())
        self.assertEqual(rows[other_pair]['state'], 'CLOSE')

    def test_native_stop_requires_a_fresh_signed_entry_before_reopening(self):
        published = revision(1, [A])
        opened = receipt(published, NOW, [signal('long')])
        prior = apply_rule_decision(published, opened, {A: {PAIR: '2'}}, None, now=NOW)
        native, venue = self.stock('0', closed=(1,), closed_entered='2')
        native['trades'][0].update(exit_reason='stop_loss', close_date='2026-12-04 00:20:00')
        later = NOW + timedelta(hours=2)
        desired = apply_rule_decision(published, receipt(published, later, [signal()]), {}, prior, now=later)
        self.assertEqual(reconcile_rule_targets(desired, native, venue, target_trade_ids=set(),
                                                unknown_pairs=set())[PAIR]['state'],
                         'WAIT_FRESH_RULE_AFTER_PROTECTION')
        fresh = apply_rule_decision(published, receipt(published, later, [signal('long')]),
                                    {A: {PAIR: '1'}}, prior, now=later)
        self.assertEqual(reconcile_rule_targets(fresh, native, venue, target_trade_ids=set(),
                                                unknown_pairs=set())[PAIR]['state'], 'OPEN')

    def test_fresh_weight_does_not_restore_other_stopped_rule_weights(self):
        published = revision(1, [A, B])
        opened = receipt(published, NOW, [signal('long'), signal('long')])
        prior = apply_rule_decision(published, opened, {A: {PAIR: '2'}, B: {PAIR: '1'}}, None, now=NOW)
        later = NOW + timedelta(hours=2)
        rebalance = receipt(published, later, [signal(), signal('long')])
        fresh = apply_rule_decision(published, rebalance, {B: {PAIR: '1'}}, prior, now=later)
        self.assertEqual(fresh['targets'][PAIR], '3')
        for reason in ('stop_loss', 'force_exit', 'sold_on_exchange', None):
            with self.subTest(reason=reason):
                native, venue = self.stock('0', closed=(1,), closed_entered='3')
                native['trades'][0].update(exit_reason=reason, close_date='2026-12-04 00:20:00')
                row = reconcile_rule_targets(fresh, native, venue, target_trade_ids=set(), unknown_pairs=set())[PAIR]
                self.assertEqual((row['state'], row['effective_target_quantity'], row['residual_quantity']),
                                 ('OPEN', '1', '1'))

    def test_offsetting_fresh_weights_cannot_borrow_direction_from_stopped_rule(self):
        other = 'f' * 64
        published = revision(1, [A, B, other])
        opened = receipt(published, NOW, [signal('long'), signal(), signal()])
        prior = apply_rule_decision(published, opened, {A: {PAIR: '5'}}, None, now=NOW)
        later = NOW + timedelta(hours=2)
        rebalance = receipt(published, later, [signal(), signal('long'), signal('short')])
        fresh = apply_rule_decision(published, rebalance, {B: {PAIR: '3'}, other: {PAIR: '3'}}, prior, now=later)
        self.assertEqual(fresh['targets'][PAIR], '5')
        native, venue = self.stock('0', closed=(1,), closed_entered='5')
        native['trades'][0].update(exit_reason='stop_loss', close_date='2026-12-04 00:20:00')
        row = reconcile_rule_targets(fresh, native, venue, target_trade_ids=set(), unknown_pairs=set())[PAIR]
        self.assertEqual((row['state'], row['effective_target_quantity'], row['residual_quantity']),
                         ('WAIT_FRESH_RULE_AFTER_PROTECTION', '0', '0'))

    def test_stopped_rule_cannot_keep_a_new_position_after_its_fresh_rule_exits(self):
        published = revision(1, [A, B])
        original = receipt(published, NOW, [signal('long'), signal()])
        prior = apply_rule_decision(published, original, {A: {PAIR: '2'}}, None, now=NOW)
        later = NOW + timedelta(hours=2)
        rebalance = receipt(published, later, [signal(), signal('long')])
        fresh = apply_rule_decision(published, rebalance, {B: {PAIR: '1'}}, prior, now=later)
        native, venue = self.stock('1', closed=(9,), closed_entered='2')
        native['trades'][0].update(exit_reason='stop_loss', close_date='2026-12-04 00:20:00')
        row = reconcile_rule_targets(fresh, native, venue, target_trade_ids={1}, unknown_pairs=set())[PAIR]
        self.assertEqual((row['state'], row['effective_target_quantity']), ('AT_TARGET', '1'))
        final = later + timedelta(hours=1)
        exited = receipt(published, final, [signal(), signal(exit_long=True)])
        target = apply_rule_decision(published, exited, {}, fresh, now=final)
        row = reconcile_rule_targets(target, native, venue, target_trade_ids={1}, unknown_pairs=set())[PAIR]
        self.assertEqual((row['state'], row['effective_target_quantity'], row['residual_quantity']),
                         ('CLOSE', '0', '-1'))

    def stock(self, holding, *, entered=None, closed=(), closed_entered=None, working=None):
        from decimal import Decimal
        held = Decimal(holding)
        trades = [dict(id=trade_id, pair=PAIR, is_open=False, exit_reason='exit_signal') for trade_id in closed]
        orders, pending = [], []
        if closed_entered is not None:
            trades[0]['is_short'] = False
            for order_id, side in [('21','buy'),('22','sell')]:
                orders.append(dict(ft_trade_id=trades[0]['id'], ft_pair=PAIR, order_id=order_id,
                                   ft_order_side=side, ft_is_open=False, filled=closed_entered))
        if held:
            trades.append(dict(id=1, pair=PAIR, is_open=True, is_short=held < 0))
            entry_side = 'sell' if held < 0 else 'buy'
            gross = Decimal(entered) if entered is not None else abs(held)
            orders.append(dict(ft_trade_id=1, ft_pair=PAIR, order_id='11', ft_order_side=entry_side,
                               ft_is_open=False, filled=str(gross)))
            if gross > abs(held):
                orders.append(dict(ft_trade_id=1, ft_pair=PAIR, order_id='12',
                    ft_is_open=False, ft_order_side='buy' if held < 0 else 'sell', filled=str(gross-abs(held))))
            if working:
                orders.append(dict(ft_trade_id=1, ft_pair=PAIR, order_id='13', ft_order_side=entry_side,
                                   ft_is_open=True, filled='0'))
                pending.append(dict(symbol='ETHUSDT', orderId=13, side=entry_side.upper(), origQty=working, executedQty='0'))
        return dict(trades=trades, orders=orders), dict(modes_ok=True, quantities={PAIR: holding}, open_orders=pending)

    def expiry_row(self, target, holding, *, preceding=None, current=None, entered=None, closed=(),
                   closed_entered=None, working=None):
        snapshot, venue = self.stock(holding, entered=entered, closed=closed, closed_entered=closed_entered,
                                    working=working)
        if current is None:
            current = dict(project_rule_expiry(target, snapshot, venue, target_trade_ids={1}, unknown_pairs=set(),
                                               retained={}, preceding=preceding or {}))
        rows = reconcile_rule_targets(target, snapshot, venue, target_trade_ids={1}, unknown_pairs=set(),
                                      expiry_projections=current)
        return rows[PAIR], current

    def test_expired_old_desire_cannot_block_fresh_active_rule_or_flat_reopen(self):
        published = revision(1, [A,B])
        published['rules'][0]['expires_at'] = stamp(NOW+timedelta(minutes=1))
        prior = apply_rule_decision(published, receipt(published, NOW, [signal('long'),signal()]),
                                    {A:{PAIR:'10'}}, None, now=NOW)
        later = NOW+timedelta(hours=1)
        desired = apply_rule_decision(published, receipt(published, later, {B:signal('long')}),
                                      {B:{PAIR:'5'}}, prior, now=later)
        row, frozen = self.expiry_row(desired, '6')
        self.assertEqual((row['state'],row['target_quantity'],row['residual_quantity']), ('ADD','11','5'))
        self.assertEqual(self.expiry_row(desired, '0')[0]['target_quantity'], '5')
        self.assertEqual(self.expiry_row(desired, '9', current=frozen)[0]['residual_quantity'], '2')
        self.assertEqual(self.expiry_row(desired, '0', closed=(1,), current=frozen)[0]['state'], 'AT_TARGET')
        for filled, expected_state, target in [('6','OPEN','5'),('9','OPEN','2'),('11','AT_TARGET','0')]:
            next_row, _ = self.expiry_row(desired, '0', closed=(1,), closed_entered=filled, current=frozen)
            self.assertEqual((next_row['state'],next_row['target_quantity']), (expected_state,target))
        self.assertEqual(self.expiry_row(desired, '6', working='4')[0]['state'], 'WAIT_ORIGINAL_EXPIRY_STOCK')
        reduced = apply_rule_decision(published, receipt(published, later, {B:signal('short')}),
                                      {B:{PAIR:'2'}}, prior, now=later)
        self.assertEqual(self.expiry_row(reduced, '6')[0]['target_quantity'], '4')

    def test_existing_offset_is_preserved_and_its_exit_cannot_restore_expired_stock(self):
        published = revision(1, [A,B])
        published['rules'][0]['expires_at'] = stamp(NOW+timedelta(minutes=1))
        prior = apply_rule_decision(published, receipt(published, NOW, [signal('long'),signal('short')]),
                                    {A:{PAIR:'10'},B:{PAIR:'6'}}, None, now=NOW)
        later = NOW+timedelta(hours=1)
        unchanged = apply_rule_decision(published, receipt(published, later, {B:signal()}), {}, prior, now=later)
        row, frozen = self.expiry_row(unchanged, '4')
        self.assertEqual((row['state'],row['target_quantity']), ('AT_TARGET','4'))
        later += timedelta(hours=1)
        smaller = apply_rule_decision(published, receipt(published, later, {B:signal('short')}),
                                      {B:{PAIR:'8'}}, unchanged, now=later)
        row, frozen = self.expiry_row(smaller, '4', preceding=frozen)
        self.assertEqual((row['state'],row['target_quantity']), ('REDUCE','2'))
        later += timedelta(hours=1)
        offset_exit = apply_rule_decision(published, receipt(published, later, {B:signal(exit_short=True)}),
                                          {}, smaller, now=later)
        row, _ = self.expiry_row(offset_exit, '2', entered='4', preceding=frozen)
        self.assertEqual((row['state'],row['target_quantity']), ('AT_TARGET','2'))

    def test_withdrawing_an_offset_keeps_only_the_still_held_expired_stock(self):
        for held_side, offset_side, direction in (('long','short',1),('short','long',-1)):
            published = revision(1, [A,B])
            published['rules'][0]['expires_at'] = stamp(NOW+timedelta(minutes=1))
            published['rules'][1]['expires_at'] = stamp(NOW+timedelta(hours=2, seconds=60))
            held = apply_rule_decision(published, receipt(published, NOW, [signal(held_side),signal()]),
                                       {A:{PAIR:'10'}}, None, now=NOW)
            later = NOW+timedelta(hours=1)
            offset = apply_rule_decision(published, receipt(published, later, {B:signal(offset_side)}),
                                         {B:{PAIR:'2'}}, held, now=later)
            reduced, frozen = self.expiry_row(offset, str(direction*6))
            self.assertEqual(reduced['target_quantity'], str(direction*4))
            later += timedelta(hours=1)
            exit_offset = signal(**{'exit_'+offset_side:True})
            withdrawn = apply_rule_decision(published, receipt(published, later, {B:exit_offset}),
                                            {}, offset, now=later)
            for still_held in (6,5,4):
                with self.subTest(side=held_side, held=still_held):
                    actual = str(direction*still_held)
                    row, _ = self.expiry_row(withdrawn, actual, entered='6', preceding=frozen)
                    self.assertEqual((row['state'],row['target_quantity']), ('AT_TARGET',actual))
                    expiry_at = later+timedelta(minutes=1)
                    expiry = apply_rule_decision(published, receipt(published, expiry_at, []),
                                                 {}, offset, now=expiry_at)
                    row, _ = self.expiry_row(expiry, actual, entered='6', preceding=frozen)
                    self.assertEqual((row['state'],row['target_quantity']), ('AT_TARGET',actual))
            exit_both = receipt(published, later, {A:signal(**{'exit_'+held_side:True}),B:exit_offset},
                                exit_only={A})
            retired = apply_rule_decision(published, exit_both, {}, offset, now=later, exit_only_packages={A})
            row, _ = self.expiry_row(retired, str(direction*5), entered='6', preceding=frozen)
            self.assertEqual((row['state'],row['target_quantity']), ('CLOSE','0'))

    def test_whole_signed_exit_does_not_consume_an_independent_opposite_grant(self):
        third, fourth = 'f'*64, '3'*64
        for held_side, next_side, direction in (('long','short',1),('short','long',-1)):
            published = revision(1, [A,B,third,fourth])
            published['rules'][0]['expires_at'] = stamp(NOW+timedelta(minutes=1))
            held = apply_rule_decision(published, receipt(published, NOW, [signal(held_side),signal(),signal(),signal()]),
                                       {A:{PAIR:'10'}}, None, now=NOW)
            later = NOW+timedelta(hours=1)
            offset = apply_rule_decision(published, receipt(published, later, {B:signal(next_side),third:signal(),fourth:signal()}),
                                         {B:{PAIR:'2'}}, held, now=later)
            _, frozen = self.expiry_row(offset, str(direction*6))
            later += timedelta(hours=1)
            released = receipt(published, later, {A:signal(**{'exit_'+held_side:True}),
                B:signal(**{'exit_'+next_side:True}),third:signal(next_side),fourth:signal()}, exit_only={A})
            next_target = apply_rule_decision(published, released, {third:{PAIR:'1'}},
                                              offset, now=later, exit_only_packages={A})
            for remaining in (6,5,4):
                with self.subTest(side=held_side, held=remaining):
                    row, next_frozen = self.expiry_row(next_target,str(direction*remaining),entered='6',preceding=frozen)
                    self.assertEqual((row['state'],row['effective_target_quantity']),('CLOSE','0'))
                    row, _ = self.expiry_row(next_target, '0', current=next_frozen, closed=(1,))
                    self.assertEqual((row['state'],row['target_quantity']), ('OPEN',str(-direction)))
            opposite_and_same = receipt(published, later, {A:signal(**{'exit_'+held_side:True}),
                B:signal(**{'exit_'+next_side:True}),third:signal(next_side),fourth:signal(held_side)}, exit_only={A})
            for same, state, target in (('1','CLOSE','0'),('1.4','REDUCE','0.4')):
                net = apply_rule_decision(published, opposite_and_same, {third:{PAIR:'1'},fourth:{PAIR:same}},
                                          offset, now=later, exit_only_packages={A})
                row, _ = self.expiry_row(net,str(direction*6),preceding=frozen)
                self.assertEqual((row['state'],row['target_quantity']),
                                 (state, '-'+target if target!='0' and direction<0 else target))

    def test_expiry_only_signal_closes_backed_old_stock_and_preserves_new_live_stock(self):
        published = revision(1, [A,B])
        published['rules'][0]['expires_at'] = stamp(NOW+timedelta(minutes=1))
        prior = apply_rule_decision(published, receipt(published, NOW, [signal('long'),signal()]),
                                    {A:{PAIR:'10'}}, None, now=NOW)
        later = NOW+timedelta(hours=1)
        joined = apply_rule_decision(published, receipt(published, later, {B:signal('long')}),
                                     {B:{PAIR:'5'}}, prior, now=later)
        _, frozen = self.expiry_row(joined, '6')
        later += timedelta(hours=1)
        decision = receipt(published, later, {A:signal(exit_long=True),B:signal()}, exit_only={A})
        reduced = apply_rule_decision(published, decision, {}, joined, now=later, exit_only_packages=[A])
        self.assertEqual(reduced['contributions'][A], {})
        self.assertIs(apply_rule_decision(published, decision, {}, reduced, now=later, exit_only_packages=[A]), reduced)
        row, _ = self.expiry_row(reduced, '11', preceding=frozen)
        self.assertEqual((row['state'],row['target_quantity']), ('REDUCE','5'))
        bad = receipt(published, later, {A:signal('long'),B:signal()}, exit_only={A})
        with self.assertRaisesRegex(ContractError, 'exit_only_signal_changed'):
            apply_rule_decision(published, bad, {}, joined, now=later, exit_only_packages=[A])

    def test_expired_unfilled_intention_does_not_take_existing_active_stock(self):
        published = revision(1, [A,B])
        published['rules'][0]['expires_at'] = stamp(NOW+timedelta(minutes=2))
        live = apply_rule_decision(published, receipt(published, NOW, [signal(),signal('long')]),
                                   {B:{PAIR:'0.006'}}, None, now=NOW)
        later = NOW+timedelta(minutes=1)
        unfilled = apply_rule_decision(published, receipt(published, later, [signal('long'),signal()]),
                                       {A:{PAIR:'0.010'}}, live, now=later)
        later += timedelta(minutes=1)
        exit_old = receipt(published, later, {A:signal(exit_long=True),B:signal()}, exit_only={A})
        target = apply_rule_decision(published, exit_old, {}, unfilled, now=later, exit_only_packages=[A])
        row, stored = self.expiry_row(target, '0.006')
        self.assertEqual((row['state'],row['target_quantity']), ('AT_TARGET','0.006'))
        self.assertEqual(stored[PAIR]['carried'], {})

    def test_completed_release_does_not_deplete_another_expired_sleeve(self):
        other = 'f' * 64
        published = revision(1, [A,B,other])
        for i in (0,2):
            published['rules'][i]['expires_at'] = stamp(NOW+timedelta(minutes=1))
        prior = apply_rule_decision(published, receipt(published, NOW, [signal('long'),signal(),signal('long')]),
                                    {A:{PAIR:'2'},other:{PAIR:'3'}}, None, now=NOW)
        later = NOW+timedelta(hours=1)
        first_exit = receipt(published, later, {A:signal(exit_long=True),B:signal(),other:signal()}, exit_only={A,other})
        target = apply_rule_decision(published, first_exit, {}, prior, now=later, exit_only_packages=[A,other])
        row, stored = self.expiry_row(target, '5')
        self.assertEqual((row['state'],row['target_quantity']), ('REDUCE','3'))
        self.assertEqual(stored[PAIR]['released_stock_pending'], '2')
        self.assertEqual(stored[PAIR]['carried'][other], '3')
        later += timedelta(hours=1)
        second_exit = receipt(published, later, {B:signal(),other:signal(exit_long=True)}, exit_only={other})
        target = apply_rule_decision(published, second_exit, {}, target, now=later, exit_only_packages=[other])
        for held in ('3','4'):
            with self.subTest(held=held):
                row, _ = self.expiry_row(target, held, entered='5', preceding=stored)
                self.assertEqual((row['state'],row['target_quantity'],row['residual_quantity']), ('CLOSE','0','-'+held))

    def test_active_offset_pair_does_not_reserve_gross_stock_against_expired_exit(self):
        other = 'f' * 64
        published = revision(1, [A,B,other])
        published['rules'][0]['expires_at'] = stamp(NOW+timedelta(minutes=2))
        active = apply_rule_decision(published, receipt(published, NOW, [signal(),signal('long'),signal('short')]),
                                     {B:{PAIR:'0.004'},other:{PAIR:'0.004'}}, None, now=NOW)
        later = NOW+timedelta(minutes=1)
        with_a = apply_rule_decision(published, receipt(published, later, [signal('long'),signal(),signal()]),
                                     {A:{PAIR:'0.006'}}, active, now=later)
        later += timedelta(minutes=1)
        exit_a = receipt(published, later, {A:signal(exit_long=True),B:signal(),other:signal()}, exit_only={A})
        target = apply_rule_decision(published, exit_a, {}, with_a, now=later, exit_only_packages=[A])
        row, _ = self.expiry_row(target, '0.006')
        self.assertEqual((row['state'],row['target_quantity'],row['residual_quantity']), ('CLOSE','0','-0.006'))

    def test_partial_new_trade_does_not_restore_stock_reduced_by_original_protection(self):
        published = revision(1, [A,B])
        published['rules'][0]['expires_at'] = stamp(NOW+timedelta(minutes=1))
        previous = apply_rule_decision(published, receipt(published, NOW, [signal('long'),signal()]),
                                       {A:{PAIR:'0.010'}}, None, now=NOW)
        later = NOW+timedelta(hours=1)
        target = apply_rule_decision(published, receipt(published, later, {B:signal('short')}),
                                     {B:{PAIR:'0.006'}}, previous, now=later)
        row, frozen = self.expiry_row(target, '0')
        self.assertEqual((row['state'],row['residual_quantity']), ('OPEN','-0.006'))
        row, _ = self.expiry_row(target, '-0.001', entered='0.002', current=frozen)
        self.assertEqual((row['state'],row['target_quantity'],row['residual_quantity']),
                         ('ADD','-0.005','-0.004'))

    def test_flip_closes_original_before_independently_authorized_opposite_residual(self):
        published = revision(1, [A,B])
        published['rules'][0]['expires_at'] = stamp(NOW+timedelta(minutes=1))
        prior = apply_rule_decision(published, receipt(published, NOW, [signal('long'),signal()]),
                                    {A:{PAIR:'10'}}, None, now=NOW)
        later = NOW+timedelta(hours=1)
        wanted = apply_rule_decision(published, receipt(published, later, {B:signal('short')}),
                                     {B:{PAIR:'8'}}, prior, now=later)
        row, frozen = self.expiry_row(wanted, '6')
        self.assertEqual((row['state'],row['effective_target_quantity']), ('CLOSE','0'))
        row, _ = self.expiry_row(wanted, '0', current=frozen, closed=(1,))
        self.assertEqual((row['state'],row['target_quantity']), ('OPEN','-2'))
        row, _ = self.expiry_row(wanted, '0', current=frozen, closed=(1,2))
        self.assertEqual(row['state'], 'AT_TARGET')

    def test_root_persists_one_projection_across_restart_and_a_late_partial_fill(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from executor.live_account_v1 import LiveAccountRoot

        published = revision(1, [A,B])
        published['rules'][0]['expires_at'] = stamp(NOW+timedelta(minutes=1))
        previous = apply_rule_decision(published, receipt(published, NOW, [signal('long'),signal()]),
                                       {A:{PAIR:'10'}}, None, now=NOW)
        later = NOW+timedelta(hours=1)
        target = apply_rule_decision(published, receipt(published, later, {B:signal('long')}),
                                     {B:{PAIR:'5'}}, previous, now=later)
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'consumer.sqlite3'
            snap, venue = self.stock('6', working='2')
            root = LiveAccountRoot.__new__(LiveAccountRoot)
            root.gate, root.venue = SimpleNamespace(scope='fixture'), venue
            with closing(sqlite3.connect(path)) as sql, sql:
                self.assertEqual(root._expiry_projections(sql, target, snap, {1}, set(), retain=True), {})
            snap, root.venue = self.stock('8')
            with closing(sqlite3.connect(path)) as sql, sql:
                frozen = root._expiry_projections(sql, target, snap, {1}, set(), retain=True)
                self.assertEqual(frozen[PAIR]['target_quantity'], '13')
            snap, venue = self.stock('11')
            restarted = LiveAccountRoot.__new__(LiveAccountRoot)
            restarted.gate, restarted.venue = root.gate, venue
            with closing(sqlite3.connect(path)) as sql, sql:
                retained = restarted._expiry_projections(sql, target, snap, {1}, set(), retain=True)
                self.assertEqual(retained, frozen)
                self.assertEqual(sql.execute('SELECT count(*) FROM live_rule_expiry_projections').fetchone(), (1,))
            self.assertEqual(self.expiry_row(target, '11', current=retained)[0]['residual_quantity'], '2')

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
        for member in published['rules']:
            member['minimum_validation_authority'] = 'FROZEN_DEVELOPMENT_MINIMUM_V1'
        nonmember = dict(published['rules'][0], minimum_validation_authority=None, package_sha256='f'*64)
        self.assertEqual(validation_weights([nonmember, *published['rules']]), {PAIR: {A: [1, 2], B: [1, 2]}})
        decision = receipt(published, NOW, [signal('long'), signal('short')])
        sizes = {A: {PAIR: '0.004'}, B: {PAIR: '0.004'}}
        first = apply_rule_decision(published, decision, sizes, None, now=NOW)
        self.assertEqual(first['targets'], {PAIR: '0'})
        self.assertEqual(first['sizes'], sizes)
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

    def test_frozen_shares_preserve_a_full_lot_and_deny_unqualified_entries(self):
        third, other = '3'*64, 'f'*64
        rules = revision(1, [A, B, third, other])
        for member in rules['rules'][:3]:
            member['minimum_validation_authority'] = 'FROZEN_DEVELOPMENT_MINIMUM_V1'
        rules['validation_weights'] = {'method': 'EQUAL_PER_PAIR_VALIDATION_ENVELOPE_V1',
                                       'shares': validation_weights(rules['rules'])}
        decision = receipt(rules, NOW, [signal('long')]*4)
        envelope = {PAIR: '0.010'}
        first = apply_rule_decision(rules, decision, None, None, now=NOW, validation_envelopes=envelope)
        self.assertEqual(Decimal(first['targets'][PAIR]), Decimal('0.010'))
        self.assertEqual(first['sizes'][other], {PAIR: None})
        self.assertEqual(first['contributions'][other], {})
        self.assertIs(apply_rule_decision(rules, decision, None, first, now=NOW, validation_envelopes=envelope), first)
        with self.assertRaisesRegex(ContractError, 'validation_sizes_changed'):
            apply_rule_decision(rules, decision, {other:{PAIR:'1'}}, None, now=NOW, validation_envelopes=envelope)
        with self.assertRaisesRegex(ContractError, 'same_decision_changed'):
            apply_rule_decision(rules, decision, None, first, now=NOW, validation_envelopes={PAIR:'0.011'})
        only_a = receipt(rules, NOW, [signal('long'), signal(), signal(), signal()])
        partial = apply_rule_decision(rules, only_a, None, None, now=NOW, validation_envelopes=envelope)
        self.assertEqual(partial['contributions'][A], first['contributions'][A])

    def test_reopen_requires_flat_projection_and_new_quote_without_losing_expiry_history(self):
        from executor.live_net_targets import _idle_validation_symbols

        rules = revision(2, [A, B])
        for member in rules['rules']:
            member['minimum_validation_authority'] = 'FROZEN_DEVELOPMENT_MINIMUM_V1'
        rules['validation_weights'] = dict(method=NET_VALIDATION_ENVELOPE,
                                           shares=validation_weights(rules['rules']))
        voted = receipt(rules, NOW, [signal('long'), signal()])
        expiry = dict(initial_active={}, initial_expired={WRITER: '0.01'}, active={}, expired={},
                      fresh={}, expired_packages=[WRITER])
        prev = dict(run_id=RUN_ID, writer_package_sha256=WRITER, revision=1, revision_sha256='5'*64,
                    boundary=stamp(NOW-timedelta(hours=1)), decision_sha256='6'*64,
                    expiry_inputs={PAIR: expiry}, contributions={}, targets={}, entry_boundaries={},
                    initial_order_quotes={})
        prev['targets_sha256'] = digest(prev)
        stock = dict(pair=PAIR, targets_sha256=prev['targets_sha256'], expired_packages=[WRITER],
                     trade_id=None, latest_trade_id=None, holding='0', target_quantity='0', active={},
                     carried={}, released_stock_pending='0', entry_filled='0', exit_filled='0')
        quote = dict(pair=PAIR, side='buy', observed_at=stamp(NOW), valid_until=stamp(NOW+timedelta(seconds=9)))
        opts = dict(now=NOW, validation_envelopes={PAIR: '0.01'}, validation_basis_sha256='1'*64,
                    witnessed_projections={PAIR: stock}, idle_validation_pairs=[PAIR],
                    initial_order_quotes={PAIR: quote})
        def idle(prior, proof):
            return _idle_validation_symbols(prior, {PAIR}, witnessed_projections={PAIR: proof})

        self.assertEqual(_idle_validation_symbols(prev, {PAIR}), set())
        self.assertEqual(idle(prev, stock), {PAIR})
        for key, value in [('pair', 'another'), ('targets_sha256', '9'*64), ('trade_id', 1),
                           ('latest_trade_id', 1), ('active', {A: '1'}), ('carried', {A: '1'}),
                           ('released_stock_pending', '1'), ('target_quantity', '1'), ('holding', '1'),
                           ('entry_filled', '1'), ('exit_filled', '1'), ('expired_packages', [])]:
            with self.subTest(field=key):
                bad = dict(stock, **{key: value})
                self.assertEqual(idle(prev, bad), set())
                self.assertEqual(idle(prev, {k:v for k,v in stock.items() if k != key}), set())
        for field in ('contributions', 'entry_boundaries', 'initial_order_quotes', 'targets'):
            self.assertFalse(idle({k: v for k, v in prev.items() if k != field}, stock))
        for field in ('active', 'expired', 'fresh'):
            self.assertFalse(idle(dict(prev, expiry_inputs={PAIR: dict(expiry, **{field: {A:'1'}})}), stock))
        for other in (dict(prev, entry_expired_targets={PAIR:'-1'}), dict(prev, targets={PAIR:'1'}), dict(prev, entry_boundaries={A:{PAIR:stamp(NOW)}}),
                      dict(prev, contributions={A:{PAIR:'1'}, B:{PAIR:'-1'}}),
                      dict(prev, initial_order_quotes={PAIR: quote})):
            self.assertFalse(idle(other, stock))
        for q in ({}, dict(quote, side='sell'), dict(quote, valid_until=stamp(NOW))):
            with self.assertRaisesRegex(ContractError, 'validation_expiry_quote'):
                apply_rule_decision(rules, voted, None, prev, **dict(opts, initial_order_quotes={PAIR:q}))
        with self.assertRaisesRegex(ContractError, 'validation_idle_basis'):
            apply_rule_decision(rules, voted, None, prev, **dict(opts, witnessed_projections={}))
        result = apply_rule_decision(rules, voted, None, prev, **opts)
        self.assertEqual(Decimal(result['targets'][PAIR]), Decimal('0.01'))
        self.assertEqual(result['expiry_inputs'][PAIR]['initial_expired'], {WRITER:'0.01'})
        self.assertIs(apply_rule_decision(rules, voted, None, result, **dict(opts, witnessed_projections={})), result)

    def test_netted_envelope_is_frozen_and_keeps_existing_rule_exits(self):
        third = 'f' * 64
        published = revision(1, [A, B, third])
        for member in published['rules']:
            member['minimum_validation_authority'] = 'FROZEN_DEVELOPMENT_MINIMUM_V1'
        published['validation_weights'] = dict(method=NET_VALIDATION_ENVELOPE,
                                               shares=validation_weights(published['rules']))
        basis = dict(validation_envelopes={PAIR: '0.010'}, validation_basis_sha256='1' * 64)
        voted = receipt(published, NOW, [signal('short'), signal('short'), signal('long')])
        first = apply_rule_decision(published, voted, None, None, now=NOW, idle_validation_pairs=[PAIR], **basis)
        self.assertGreater(Decimal(first['contributions'][third][PAIR]), 0)
        self.assertLess(Decimal(first['contributions'][A][PAIR]), 0)
        self.assertLess(Decimal(first['contributions'][B][PAIR]), 0)
        self.assertEqual(Decimal(first['targets'][PAIR]), Decimal('-0.010'))
        self.assertIs(apply_rule_decision(published, voted, None, first, now=NOW,
                                          idle_validation_pairs=[PAIR], **basis), first)
        with self.assertRaisesRegex(ContractError, 'same_decision_changed'):
            apply_rule_decision(published, voted, None, first, now=NOW, idle_validation_pairs=[], **basis)
        offset = receipt(published, NOW, [signal('short'), signal(), signal('long')])
        quiet = apply_rule_decision(published, offset, None, None, now=NOW, idle_validation_pairs=[PAIR], **basis)
        self.assertEqual(quiet['targets'], {PAIR: '0'})
        self.assertEqual(set(quiet['contributions'][A]), {PAIR})
        self.assertEqual(set(quiet['contributions'][third]), {PAIR})
        later = NOW + timedelta(hours=1)
        offset_leaves = receipt(published, later, [signal(exit_short=True), signal(), signal()])
        unmasked = apply_rule_decision(published, offset_leaves, None, quiet, now=later,
                                       idle_validation_pairs=[], validation_envelopes={},
                                       validation_basis_sha256='3' * 64)
        self.assertEqual(unmasked['targets'][PAIR], quiet['contributions'][third][PAIR])
        pending = apply_rule_decision(published, voted, None, None, now=NOW, idle_validation_pairs=[], **basis)
        self.assertTrue(all(PAIR in pending['contributions'][package] for package in (A, B, third)))
        first_long = receipt(published, NOW, [signal('long'), signal(), signal()])
        position = apply_rule_decision(published, first_long, None, None, now=NOW,
                                       idle_validation_pairs=[PAIR], **basis)
        new_rule = receipt(published, later, [signal(), signal('long'), signal()])
        added = apply_rule_decision(published, new_rule, None, position, now=later, idle_validation_pairs=[], **basis)
        self.assertEqual(added['contributions'][A], position['contributions'][A])
        self.assertGreater(Decimal(added['targets'][PAIR]), Decimal(position['targets'][PAIR]))
        exits = receipt(published, later, [signal(exit_short=True), signal(), signal('long')])
        managed = apply_rule_decision(published, exits, None, first, now=later, idle_validation_pairs=[], **basis)
        self.assertEqual(managed['contributions'][A], {})
        self.assertEqual(managed['contributions'][B], first['contributions'][B])
        self.assertGreater(Decimal(managed['contributions'][third][PAIR]), 0)
        with self.assertRaisesRegex(ContractError, 'validation_idle_basis'):
            apply_rule_decision(published, exits, None, first, now=later, idle_validation_pairs=[PAIR], **basis)

    def test_netted_protection_recovery_requires_a_new_boundary_and_original_flatness(self):
        published = revision(1, [A, B])
        for member in published['rules']:
            member['minimum_validation_authority'] = 'FROZEN_DEVELOPMENT_MINIMUM_V1'
        published['validation_weights'] = dict(method=NET_VALIDATION_ENVELOPE,
                                               shares=validation_weights(published['rules']))
        basis = dict(validation_envelopes={PAIR: '0.006'}, validation_basis_sha256='1' * 64)
        prior = apply_rule_decision(published, receipt(published, NOW, [signal('long'), signal()]),
                                    None, None, now=NOW, idle_validation_pairs=[PAIR], **basis)
        saved_pin = prior['targets_sha256']
        stopped_at = NOW + timedelta(minutes=20)
        native, venue = self.stock('0', closed=(1,), closed_entered='0.006')
        native['trades'][0].update(exit_reason='stop_loss', close_date=stamp(stopped_at))
        row = reconcile_rule_targets(prior, native, venue, target_trade_ids=set(), unknown_pairs=set())[PAIR]
        self.assertEqual(row['state'], 'WAIT_FRESH_RULE_AFTER_PROTECTION')
        later = NOW + timedelta(hours=1)
        fresh = receipt(published, later, [signal(), signal('short')])
        self.assertEqual(validation_resets_after_protection(prior, native, {PAIR}, stopped_at), {})
        self.assertEqual(validation_resets_after_protection(prior, native, set(), later), {})
        newest_open = dict(native, trades=native['trades'] + [dict(pair=PAIR, id=2, is_open=True)])
        self.assertEqual(validation_resets_after_protection(prior, newest_open, {PAIR}, later), {})

        resets = validation_resets_after_protection(prior, native, {PAIR}, later)
        self.assertEqual(resets, {PAIR: {'trade_id': 1, 'closed_at': stamp(stopped_at)}})
        reopened = apply_rule_decision(published, fresh, None, prior, now=later, idle_validation_pairs=[PAIR],
                                       protection_resets=resets, **basis)
        self.assertEqual(prior['targets_sha256'], saved_pin)
        self.assertEqual(reopened['contributions'], {A: {}, B: {PAIR: '-0.006'}})
        self.assertEqual(reopened['protection_resets'], resets)
        self.assertIs(apply_rule_decision(published, fresh, None, reopened, now=later, idle_validation_pairs=[PAIR],
                                          protection_resets=resets, **basis), reopened)
        with self.assertRaisesRegex(ContractError, 'same_decision_changed'):
            apply_rule_decision(published, fresh, None, reopened, now=later, idle_validation_pairs=[PAIR], **basis)
        row = reconcile_rule_targets(reopened, native, venue, target_trade_ids=set(), unknown_pairs=set())[PAIR]
        self.assertEqual((row['state'], row['residual_quantity']), ('OPEN', '-0.006'))
        row = reconcile_rule_targets(reopened, native, venue, target_trade_ids=set(), unknown_pairs={PAIR})[PAIR]
        self.assertEqual(row['state'], 'UNKNOWN')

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
