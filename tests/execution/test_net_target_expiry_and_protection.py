"""live_net_targets: target sums, idle expiry projection and the protection-time helpers."""
import os
import time
import unittest
from datetime import datetime, timezone
from decimal import Decimal

import executor.account_gate_v1 as G
import executor.live_net_targets as N

UTC = timezone.utc
S = 'BTC/USDT:USDT'
T = 'ETH/USDT:USDT'


class SumTargets(unittest.TestCase):
    def test_sums_each_symbol_across_rules_in_sorted_order(self):
        got = N._sum_targets({'p1': {T: '1.5', S: '2'}, 'p2': {T: '-0.5'}, 'p3': {S: '0.25'}})
        self.assertEqual(got, {S: '2.25', T: '1.0'})
        self.assertEqual(list(got), [S, T])

    def test_zero_totals_are_written_as_plain_zero(self):
        self.assertEqual(N._sum_targets({'p1': {S: '1'}, 'p2': {S: '-1'}}), {S: '0'})
        self.assertEqual(N._sum_targets({'p1': {S: '0.00'}}), {S: '0'})

    def test_exponents_are_written_in_plain_notation(self):
        self.assertEqual(N._sum_targets({'p1': {S: '1E+2', T: '1E-7'}}), {S: '100', T: '0.0000001'})

    def test_empty_and_invalid(self):
        self.assertEqual(N._sum_targets({}), {})
        self.assertEqual(N._sum_targets({'p1': {}}), {})
        with self.assertRaises(G.GateError):
            N._sum_targets({'p1': {S: 1}})


def idle():
    prior = {'expiry_inputs': {S: {'expired_packages': ['p1'], 'active': {}, 'expired': {}, 'fresh': {}}},
             'targets_sha256': 'a' * 64, 'targets': {}, 'entry_boundaries': {}, 'contributions': {},
             'initial_order_quotes': {}}
    stock = {'pair': S, 'targets_sha256': 'a' * 64, 'expired_packages': ['p1'], 'trade_id': None,
             'latest_trade_id': None, 'holding': '0', 'target_quantity': '0', 'entry_filled': '0',
             'exit_filled': '0', 'released_stock_pending': '0', 'active': {}, 'carried': {}}
    return prior, stock


class EmptyExpiry(unittest.TestCase):
    def check(self, expected, change=None):
        prior, stock = idle()
        if change:
            change(prior, stock)
        self.assertIs(N._empty_expiry(prior, S, stock), expected)

    def test_fully_released_never_filled_projection_is_idle(self):
        self.check(True)

    def test_missing_or_other_projection_is_not_idle(self):
        prior, _ = idle()
        self.assertIs(N._empty_expiry(prior, S, None), False)
        self.assertIs(N._empty_expiry(prior, S, {}), False)
        self.check(False, lambda p, s: s.update(pair=T))
        self.check(False, lambda p, s: s.update(targets_sha256='b' * 64))

    def test_expired_packages_must_be_the_same_list(self):
        self.check(False, lambda p, s: s.update(expired_packages=['p2']))
        def as_tuple(p, s):
            p['expiry_inputs'][S]['expired_packages'] = ('p1',)
            s['expired_packages'] = ('p1',)
        self.check(False, as_tuple)
        def both_missing(p, s):
            del p['expiry_inputs'][S]['expired_packages']
            del s['expired_packages']
        self.check(False, both_missing)

    def test_trade_ids_must_be_present_and_none(self):
        for key in ('trade_id', 'latest_trade_id'):
            self.check(False, lambda p, s, key=key: s.update({key: 5}))
            self.check(False, lambda p, s, key=key: s.pop(key))
            self.check(False, lambda p, s, key=key: s.update({key: 0}))

    def test_every_quantity_must_be_exact_zero_text(self):
        for key in ('holding', 'target_quantity', 'entry_filled', 'exit_filled', 'released_stock_pending'):
            self.check(False, lambda p, s, key=key: s.update({key: '0.0'}))
            self.check(False, lambda p, s, key=key: s.update({key: '1'}))
            self.check(False, lambda p, s, key=key: s.pop(key))

    def test_projection_must_have_no_active_or_carried_cells(self):
        self.check(False, lambda p, s: s.update(active={'p1': '1'}))
        self.check(False, lambda p, s: s.update(carried={'p1': '1'}))
        self.check(False, lambda p, s: s.pop('carried'))
        self.check(False, lambda p, s: (s.pop('active'), s.pop('carried')))

    def test_expiry_inputs_must_be_empty(self):
        for key in ('active', 'expired', 'fresh'):
            self.check(False, lambda p, s, key=key: p['expiry_inputs'][S].update({key: {'p1': '1'}}))
            self.check(False, lambda p, s, key=key: p['expiry_inputs'][S].pop(key))

    def test_prior_tables_must_be_dicts(self):
        for key in ('targets', 'entry_boundaries', 'contributions', 'initial_order_quotes'):
            self.check(False, lambda p, s, key=key: p.update({key: []}))
            self.check(False, lambda p, s, key=key: p.pop(key))

    def test_prior_target_must_be_zero_for_this_symbol_only(self):
        self.check(False, lambda p, s: p['targets'].update({S: '1'}))
        self.check(True, lambda p, s: p['targets'].update({S: '0'}))
        self.check(True, lambda p, s: p['targets'].update({T: '1'}))

    def test_entry_expired_target_must_be_zero_or_absent(self):
        self.check(False, lambda p, s: p.update(entry_expired_targets={S: '2'}))
        self.check(True, lambda p, s: p.update(entry_expired_targets={S: '0'}))
        self.check(True, lambda p, s: p.update(entry_expired_targets={T: '2'}))

    def test_quotes_and_boundaries_must_not_name_the_symbol(self):
        self.check(False, lambda p, s: p['initial_order_quotes'].update({S: {}}))
        self.check(True, lambda p, s: p['initial_order_quotes'].update({T: {}}))
        self.check(False, lambda p, s: p['entry_boundaries'].update({'p1': {S: '2026-12-15T00:00:00Z'}}))
        self.check(True, lambda p, s: p['entry_boundaries'].update({'p1': {T: '2026-12-15T00:00:00Z'}}))

    def test_symbol_without_expiry_inputs_is_a_key_error(self):
        prior, stock = idle()
        with self.assertRaises(KeyError):
            N._empty_expiry(prior, T, dict(stock, pair=T))


CLOSED = datetime(2026, 12, 15, 1, 0, tzinfo=UTC)


class PreProtectionEntries(unittest.TestCase):
    def previous(self, **boundaries):
        return {'contributions': {'p1': {S: '1'}, 'p2': {S: '-1', T: '1'}, 'p3': {T: '2'}},
                'entry_boundaries': boundaries}

    def test_all_entries_at_or_before_close(self):
        prev = self.previous(p1={S: '2026-12-15T00:00:00Z'}, p2={S: '2026-12-15T01:00:00Z'})
        self.assertIs(N._pre_protection_entries(prev, S, CLOSED), True)

    def test_one_later_entry_fails(self):
        prev = self.previous(p1={S: '2026-12-15T00:00:00Z'}, p2={S: '2026-12-15T01:00:00.000001Z'})
        self.assertIs(N._pre_protection_entries(prev, S, CLOSED), False)

    def test_a_later_first_holder_fails_even_when_the_last_is_on_time(self):
        prev = self.previous(p1={S: '2026-12-15T01:00:00.000001Z'}, p2={S: '2026-12-15T00:00:00Z'})
        self.assertIs(N._pre_protection_entries(prev, S, CLOSED), False)

    def test_a_missing_boundary_fails(self):
        self.assertIs(N._pre_protection_entries(self.previous(p1={S: '2026-12-15T00:00:00Z'}), S, CLOSED), False)
        self.assertIs(N._pre_protection_entries(self.previous(p1={S: '2026-12-15T00:00:00Z'}, p2={}), S, CLOSED), False)
        prev = self.previous()
        del prev['entry_boundaries']
        self.assertIs(N._pre_protection_entries(prev, S, CLOSED), False)

    def test_only_rules_holding_the_symbol_count(self):
        prev = self.previous(p2={T: '2026-12-15T00:00:00Z'}, p3={T: '2026-12-15T09:00:00Z'})
        self.assertIs(N._pre_protection_entries(prev, T, CLOSED), False)
        prev = self.previous(p2={T: '2026-12-15T00:00:00Z'}, p3={T: '2026-12-15T00:30:00Z'},
                             p1={T: '2026-12-15T09:00:00Z'})
        self.assertIs(N._pre_protection_entries(prev, T, CLOSED), True)

    def test_no_rule_holding_the_symbol_is_false(self):
        self.assertIs(N._pre_protection_entries(self.previous(), 'XRP/USDT:USDT', CLOSED), False)
        with self.assertRaises(KeyError):
            N._pre_protection_entries({'entry_boundaries': {}}, S, CLOSED)


class ProtectiveCloseTime(unittest.TestCase):
    def test_naive_database_time_is_utc(self):
        got = N._protective_close_time({'close_date': '2026-12-15 01:02:03.500000'})
        self.assertEqual(got, datetime(2026, 12, 15, 1, 2, 3, 500000, tzinfo=UTC))
        self.assertIs(got.tzinfo, UTC)

    def test_naive_time_ignores_the_host_time_zone(self):
        old = os.environ.get('TZ')
        os.environ['TZ'] = 'Asia/Tokyo'
        time.tzset()
        try:
            got = N._protective_close_time({'close_date': '2026-12-15 01:00:00'})
        finally:
            if old is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = old
            time.tzset()
        self.assertEqual(got, datetime(2026, 12, 15, 1, 0, tzinfo=UTC))

    def test_zoned_time_is_converted(self):
        got = N._protective_close_time({'close_date': '2026-12-15T10:00:00+09:00'})
        self.assertEqual(got, datetime(2026, 12, 15, 1, 0, tzinfo=UTC))
        self.assertIs(got.tzinfo, UTC)
        self.assertEqual(got.hour, 1)

    def test_unknown_close_is_never(self):
        never = datetime.max.replace(tzinfo=UTC)
        for trade in ({}, {'close_date': None}, {'close_date': 'yesterday'},
                      {'close_date': datetime(2026, 12, 15)}, {'close_date': ''}):
            got = N._protective_close_time(trade)
            self.assertEqual(got, never)
            self.assertIs(got.tzinfo, UTC)


class FreshNetAfterProtection(unittest.TestCase):
    def test_sums_only_entries_strictly_after_protection(self):
        targets = {'contributions': {'p1': {S: '1.5'}, 'p2': {S: '-0.5'}, 'p3': {S: '4'}, 'p4': {T: '9'},
                                     'p5': {S: '7'}},
                   'entry_boundaries': {'p1': {S: '2026-12-15T01:00:01Z'}, 'p2': {S: '2026-12-15T02:00:00Z'},
                                        'p3': {S: '2026-12-15T01:00:00Z'}, 'p4': {T: '2026-12-15T05:00:00Z'},
                                        'p5': {T: '2026-12-15T05:00:00Z'}}}
        got = N._fresh_net_after_protection(targets, S, CLOSED)
        self.assertEqual(got, Decimal('1.0'))
        self.assertIsInstance(got, Decimal)

    def test_an_entry_one_second_before_protection_is_not_fresh(self):
        targets = {'contributions': {'p1': {S: '2'}, 'p2': {S: '3'}},
                   'entry_boundaries': {'p1': {S: '2026-12-15T00:59:59Z'}, 'p2': {S: '2026-12-15T01:00:01Z'}}}
        self.assertEqual(N._fresh_net_after_protection(targets, S, CLOSED), Decimal('3'))

    def test_symbol_missing_from_a_later_rule_counts_zero(self):
        targets = {'contributions': {'p1': {T: '3'}},
                   'entry_boundaries': {'p1': {S: '2026-12-15T05:00:00Z'}}}
        self.assertEqual(N._fresh_net_after_protection(targets, S, CLOSED), Decimal(0))

    def test_empty_targets_are_zero(self):
        self.assertEqual(N._fresh_net_after_protection({}, S, CLOSED), Decimal(0))
        self.assertEqual(N._fresh_net_after_protection({'contributions': {'p1': {S: '2'}}}, S, CLOSED),
                         Decimal(0))


if __name__ == '__main__':
    unittest.main()
