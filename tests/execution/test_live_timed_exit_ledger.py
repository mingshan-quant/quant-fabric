"""Timed-exit stock ledger: which lots are due for a duration exit, how one rule fill becomes a lot, how a terminal
sale is debited only from the lots its offer froze, and how an ordinary sale is split across owned contributions.
Pure arithmetic on fixture dictionaries; nothing here reaches an account, venue or order."""
from datetime import datetime, timezone
from fractions import Fraction
import unittest

from executor.account_gate_v1 import GateError, digest
from executor.live_timed_exit import due_reduction, ordinary_sale_lots, subtract_sale, timed_stock
from producer.contract_v1 import ContractError

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def lot(pin, quantity, due_at='2026-12-01T12:00:00Z', package='p1', opened_at='2026-12-01T00:00:00Z'):
    return pin, {'source_sha256': pin, 'quantity': quantity, 'due_at': due_at, 'package': package,
                 'opened_at': opened_at}


class DueReduction(unittest.TestCase):
    def test_lot_due_exactly_now_is_offered_with_its_proof(self):
        stock = dict([lot('a', [1, 2])])
        offer, lots = due_reduction(stock, '2', NOW)
        self.assertEqual(lots, {'a': [1, 2]})
        self.assertEqual(offer, {'quantity': '0.5', 'target_quantity': '1.5',
                                 'entry_proofs_sha256': digest({'a': [1, 2]}), 'due_at': '2026-12-01T12:00:00Z'})

    def test_lot_due_one_second_later_is_not_offered(self):
        stock = dict([lot('a', [1, 2], due_at='2026-12-01T12:00:01Z')])
        self.assertIsNone(due_reduction(stock, '2', NOW))

    def test_lot_without_duration_is_never_offered(self):
        stock = dict([lot('a', [1, 2], due_at=None), lot('b', [1, 4])])
        offer, lots = due_reduction(stock, '2', NOW)
        self.assertEqual(lots, {'b': [1, 4]})
        self.assertEqual(offer['quantity'], '0.25')

    def test_due_lots_are_summed_and_latest_due_time_is_kept(self):
        stock = dict([lot('a', [1, 2], due_at='2026-12-01T10:00:00Z'), lot('b', [1, 4], due_at='2026-12-01T11:00:00Z'),
                      lot('c', [5, 1], due_at='2026-12-01T13:00:00Z')])
        offer, lots = due_reduction(stock, '1', NOW)
        self.assertEqual(lots, {'a': [1, 2], 'b': [1, 4]})
        self.assertEqual(offer['quantity'], '0.75')
        self.assertEqual(offer['target_quantity'], '0.25')
        self.assertEqual(offer['due_at'], '2026-12-01T11:00:00Z')
        self.assertEqual(offer['entry_proofs_sha256'], digest({'a': [1, 2], 'b': [1, 4]}))

    def test_whole_holding_may_be_offered_but_not_more(self):
        stock = dict([lot('a', [3, 2])])
        self.assertEqual(due_reduction(stock, '1.5', NOW)[0]['target_quantity'], '0.0')
        self.assertIsNone(due_reduction(stock, '1.4', NOW))

    def test_nothing_due_offers_nothing(self):
        self.assertIsNone(due_reduction({}, '1', NOW))
        self.assertIsNone(due_reduction(dict([lot('a', [0, 1])]), '1', NOW))

    def test_fractional_lot_is_truncated_never_rounded_up(self):
        stock = dict([lot('a', [2, 3])])
        offer, _ = due_reduction(stock, '1', NOW)
        self.assertEqual(offer['quantity'], '0.666666666666666666')
        self.assertEqual(offer['target_quantity'], '0.333333333333333334')

    def test_quantity_below_eighteen_decimals_offers_nothing(self):
        self.assertIsNone(due_reduction(dict([lot('a', [1, 10 ** 19])]), '1', NOW))
        offer, _ = due_reduction(dict([lot('a', [1, 10 ** 18])]), '1', NOW)
        self.assertEqual(offer['quantity'], '0.000000000000000001')

    def test_whole_quantities_are_written_without_exponent(self):
        offer, _ = due_reduction(dict([lot('a', [10, 1])]), '12.5', NOW)
        self.assertEqual(offer['quantity'], '10')
        self.assertEqual(offer['target_quantity'], '2.5')

    def test_holding_must_be_a_decimal_string(self):
        with self.assertRaises(GateError):
            due_reduction(dict([lot('a', [1, 2])]), 2, NOW)

    def test_due_time_must_be_utc_text(self):
        with self.assertRaises(ContractError):
            due_reduction(dict([lot('a', [1, 2], due_at='2026-12-01 12:00:00')]), '2', NOW)


class TimedStock(unittest.TestCase):
    offer = {'signal_at': '2026-12-01T00:00:00Z', 'client_order_id': 'client-1'}
    proof = {'order_created_at': '2026-12-01T01:02:03.5Z', 'rules': {'p1': {'quantity': [1, 3]},
                                                                      'p2': {'quantity': [2, 3]}}}

    def test_lot_is_bound_to_original_fill_and_duration(self):
        self.assertEqual(timed_stock(self.offer, self.proof, 'p1', 4), {
            'opened_at': '2026-12-01T01:02:03.500000Z', 'due_at': '2026-12-01T05:02:03.500000Z',
            'package': 'p1', 'signal_at': '2026-12-01T00:00:00Z', 'quantity': [1, 3],
            'source_sha256': digest(['client-1', digest(self.proof), 'p1', 4])})

    def test_lot_without_duration_has_no_due_time(self):
        row = timed_stock(self.offer, self.proof, 'p2', None)
        self.assertIsNone(row['due_at'])
        self.assertEqual(row['quantity'], [2, 3])
        self.assertEqual(row['source_sha256'], digest(['client-1', digest(self.proof), 'p2', None]))

    def test_identity_changes_with_every_bound_input(self):
        base = timed_stock(self.offer, self.proof, 'p1', 4)['source_sha256']
        other_proof = dict(self.proof, order_created_at='2026-12-01T01:02:04Z')
        for row in (timed_stock(self.offer, self.proof, 'p1', 5), timed_stock(self.offer, self.proof, 'p1', None),
                    timed_stock(dict(self.offer, client_order_id='client-2'), self.proof, 'p1', 4),
                    timed_stock(self.offer, other_proof, 'p1', 4)):
            self.assertNotEqual(row['source_sha256'], base)
        self.assertNotEqual(timed_stock(self.offer, self.proof, 'p2', 4)['source_sha256'], base)

    def test_fill_time_must_be_utc_text(self):
        with self.assertRaises(ContractError):
            timed_stock(self.offer, dict(self.proof, order_created_at='2026-12-01T01:02:03+00:00'), 'p1', 4)


class SubtractSale(unittest.TestCase):
    def stock(self):
        return {'a': {'quantity': [2, 1], 'package': 'p1', 'due_at': 'x'},
                'b': {'quantity': [3, 1], 'package': 'p2', 'due_at': None},
                'c': {'quantity': [7, 1], 'package': 'p3', 'due_at': None}}

    def test_sale_is_debited_pro_rata_across_frozen_lots_only(self):
        stock = self.stock()
        subtract_sale(stock, {'a': [1, 1], 'b': [3, 1]}, Fraction(2))
        self.assertEqual(stock['a'], {'quantity': [3, 2], 'package': 'p1', 'due_at': 'x'})
        self.assertEqual(stock['b'], {'quantity': [3, 2], 'package': 'p2', 'due_at': None})
        self.assertEqual(stock['c'], {'quantity': [7, 1], 'package': 'p3', 'due_at': None})

    def test_lot_sold_in_full_is_removed(self):
        stock = self.stock()
        subtract_sale(stock, {'a': [2, 1], 'b': [1, 1]}, Fraction(3))
        self.assertNotIn('a', stock)
        self.assertEqual(stock['b']['quantity'], [2, 1])

    def test_fractional_remainder_is_kept_exact(self):
        stock = self.stock()
        subtract_sale(stock, {'c': [7, 1]}, Fraction(1, 3))
        self.assertEqual(stock['c']['quantity'], [20, 3])

    def test_fill_outside_the_frozen_total_is_refused(self):
        for filled in (Fraction(0), Fraction(-1), Fraction(4) + Fraction(1, 10 ** 9)):
            stock = self.stock()
            with self.assertRaises(ContractError) as caught:
                subtract_sale(stock, {'a': [1, 1], 'b': [3, 1]}, filled)
            self.assertEqual(str(caught.exception), 'live_timed_original_exit_quantity')
            self.assertEqual(stock, self.stock())

    def test_fill_equal_to_frozen_total_is_accepted(self):
        stock = self.stock()
        subtract_sale(stock, {'a': [1, 1], 'b': [3, 1]}, Fraction(4))
        self.assertEqual(stock['a']['quantity'], [1, 1])
        self.assertNotIn('b', stock)

    def test_frozen_lot_that_is_missing_or_too_small_is_refused(self):
        for basis in ({'z': [1, 1]}, {'a': [5, 2]}, {'a': [0, 1], 'b': [1, 1]}, {'a': [-1, 1], 'b': [2, 1]}):
            with self.assertRaises(ContractError) as caught:
                subtract_sale(self.stock(), basis, Fraction(1))
            self.assertEqual(str(caught.exception), 'live_timed_original_exit_lot')

    def test_frozen_lot_equal_to_stock_is_accepted(self):
        stock = self.stock()
        subtract_sale(stock, {'a': [2, 1]}, Fraction(1))
        self.assertEqual(stock['a']['quantity'], [1, 1])


class OrdinarySaleLots(unittest.TestCase):
    def stock(self):
        return dict([lot('old1', [2, 1], package='p1', opened_at='2026-12-01T00:00:00Z'),
                     lot('new1', [3, 1], package='p1', opened_at='2026-12-01T02:00:00Z'),
                     lot('mid2', [4, 1], package='p2', opened_at='2026-12-01T01:00:00Z')])

    @staticmethod
    def offer(target, held, amount, side='sell'):
        return {'side': side, 'target_quantity': target, 'position_quantity': held, 'amount': amount}

    def test_cut_takes_oldest_lots_of_each_shrinking_member_first(self):
        lots = ordinary_sale_lots(self.stock(), {'p1': '1', 'p2': '3'}, self.offer('4', '9', '5'))
        self.assertEqual(lots, {'old1': [2, 1], 'new1': [2, 1], 'mid2': [1, 1]})

    def test_member_that_grows_or_keeps_is_not_cut(self):
        lots = ordinary_sale_lots(self.stock(), {'p1': '5', 'p2': '2'}, self.offer('7', '9', '2'))
        self.assertEqual(lots, {'mid2': [2, 1]})

    def test_tie_on_open_time_is_broken_by_pin(self):
        stock = dict([lot('b', [1, 1], opened_at='2026-12-01T00:00:00Z'),
                      lot('a', [1, 1], opened_at='2026-12-01T00:00:00Z')])
        self.assertEqual(ordinary_sale_lots(stock, {'p1': '1'}, self.offer('1', '2', '1')), {'a': [1, 1]})

    def test_fractional_cut_is_exact(self):
        lots = ordinary_sale_lots(dict([lot('a', [1, 2])]), {'p1': '0.2'}, self.offer('0.2', '0.5', '0.3'))
        self.assertEqual(lots, {'a': [3, 10]})

    def test_buy_is_never_an_ordinary_sale(self):
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '1', 'p2': '3'},
                                             self.offer('4', '9', '5', side='buy')))

    def test_target_must_lie_below_holding_and_not_below_zero(self):
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '5', 'p2': '4'}, self.offer('9', '9', '1')))
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '-1'}, self.offer('-1', '9', '1')))
        lots = ordinary_sale_lots(self.stock(), {}, self.offer('0', '9', '9'))
        self.assertEqual(lots, {'old1': [2, 1], 'mid2': [4, 1], 'new1': [3, 1]})

    def test_contributions_must_sum_to_target_and_be_non_negative(self):
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '1', 'p2': '2'}, self.offer('4', '9', '1')))
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '5', 'p2': '-1'}, self.offer('4', '9', '1')))

    def test_owned_lots_above_holding_are_refused(self):
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '1', 'p2': '1'}, self.offer('2', '8', '1')))

    def test_unowned_remainder_must_match_unowned_contributions(self):
        lots = ordinary_sale_lots(self.stock(), {'p1': '1', 'p2': '3', 'p9': '2'}, self.offer('6', '11', '5'))
        self.assertEqual(lots, {'old1': [2, 1], 'new1': [2, 1], 'mid2': [1, 1]})
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '1', 'p2': '3', 'p9': '1'},
                                             self.offer('5', '11', '5')))
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '2', 'p2': '3'}, self.offer('5', '11', '5')))

    def test_request_must_be_positive_and_covered_by_cut(self):
        offer = self.offer('4', '9', '5')
        self.assertIsNotNone(ordinary_sale_lots(self.stock(), {'p1': '1', 'p2': '3'}, offer))
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '1', 'p2': '3'}, self.offer('4', '9', '5.1')))
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '1', 'p2': '3'}, self.offer('4', '9', '0')))

    def test_target_equal_to_holding_is_refused_even_when_members_swap(self):
        self.assertIsNone(ordinary_sale_lots(self.stock(), {'p1': '3', 'p2': '6'}, self.offer('9', '9', '2')))
        self.assertEqual(ordinary_sale_lots(self.stock(), {'p1': '3', 'p2': '5'}, self.offer('8', '9', '2')),
                         {'old1': [2, 1]})

    def test_member_may_be_cut_to_zero(self):
        self.assertEqual(ordinary_sale_lots(self.stock(), {'p1': '0', 'p2': '4'}, self.offer('4', '9', '5')),
                         {'old1': [2, 1], 'new1': [3, 1]})


if __name__ == '__main__':
    unittest.main()
