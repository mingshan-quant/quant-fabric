"""Binding tests for AccountGate._apply_flows, the transfer netting body.

Each case pins one edge of the netting: the cursor argument check, the walk
start for a late record dated exactly at the last balance, the one-minute
bound between a transfer and its anchor balance (and a gap transfer at the
anchor's own read time), the worst-case unbound peak and how it carries,
the positivity filter on the trading placements, and a crossing re-judged
by a transfer dated exactly at it.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import FLOW_SETTLE_MS, AccountGate, GateError, stamp  # noqa: E402
from executor.position_policy import LEGACY_POLICY, dynamic_policy  # noqa: E402

T0 = datetime(2026, 12, 7, 8, tzinfo=timezone.utc)
CENT = Decimal('0.01')


def ms(t):
    return int(t.timestamp() * 1000)


def at(seconds):
    return T0 + timedelta(seconds=seconds)


def flow(tran, t_ms, amount):
    return {'tranId': tran, 'time': t_ms, 'incomeType': 'TRANSFER', 'income': amount, 'asset': 'USDT'}


class ApplyFlows(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        self.now = T0
        self.gate = self.make_gate('LIVE')

    def make_gate(self, mode):
        policy = dynamic_policy() if mode == 'LIVE' else dict(LEGACY_POLICY)
        return AccountGate(self.path, environment=mode, exchange='binance', account_id='fixture',
                           policy=policy, clock=lambda: self.now)

    def observe(self, equity, flows=(), *, when, wallet=None):
        self.now = when
        cursor = {'records': list(flows), 'through_ms': ms(when) - FLOW_SETTLE_MS}
        if wallet is not None:
            cursor['asset_ms'] = ms(wallet)
        return self.gate.observe_account(dict(environment='LIVE', exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256='c' * 64, observed_at=stamp(when),
            equity=equity, position_margin='0', pair_notionals={}, unknown_orders=0, reconciled=True,
            execution_version='d' * 40, available_balance=equity, reflected_client_order_ids=[]), flows=cursor)

    def one(self, sql, *args):
        with sqlite3.connect(self.path) as c:
            return c.execute(sql, args).fetchone()

    def unbound_peak(self):
        value = self.one('SELECT unbound_peak FROM account_gate_flow_cursor')[0]
        return None if value is None else Decimal(value).quantize(CENT)

    def before(self, tran):
        return Decimal(self.one('SELECT equity_before FROM account_gate_flows WHERE tran_id=?', str(tran))[0])

    # --- the cursor argument ---------------------------------------------

    def test_cursor_must_be_a_positive_int_on_a_live_gate(self):
        for bad in (0, -1, True, 5.0):
            with self.subTest(through_ms=bad), self.assertRaises(GateError) as caught:
                self.gate.apply_external_flows([], through_ms=bad, equity='1000')
            self.assertEqual(str(caught.exception), 'external_flow_cursor')
        self.assertIsNone(self.one('SELECT through_ms FROM account_gate_flow_cursor'))
        self.assertEqual(self.gate.apply_external_flows([], through_ms=1, equity='1000'), Decimal(0))
        self.assertEqual(self.one('SELECT through_ms FROM account_gate_flow_cursor')[0], 1)

    def test_cursor_is_refused_on_a_test_gate(self):
        gate = self.make_gate('TEST')
        with self.assertRaises(GateError) as caught:
            gate.apply_external_flows([], through_ms=1, equity='1000')
        self.assertEqual(str(caught.exception), 'external_flow_cursor')

    # --- the walk start ----------------------------------------------------

    def test_record_dated_at_the_last_balance_is_already_in_it(self):
        self.observe('1000', when=at(0))
        self.observe('1100', [flow(1, ms(at(0)), '100')], when=at(60))
        self.assertEqual(self.before(1), Decimal(900))

    # --- binding a transfer to its anchor ---------------------------------

    def test_a_transfer_exactly_one_minute_after_its_anchor_is_bound(self):
        self.observe('1000', when=at(0))
        self.observe('1000', when=at(60))
        self.gate.apply_external_flows([flow(2, ms(at(60)) + 60_000, '100')], through_ms=ms(at(175)), equity='1050')
        self.assertIsNone(self.unbound_peak())

    def test_a_transfer_just_over_one_minute_after_its_anchor_is_unbound(self):
        self.observe('1000', when=at(0))
        self.observe('1000', when=at(60))
        self.gate.apply_external_flows([flow(3, ms(at(60)) + 60_001, '100')], through_ms=ms(at(175)), equity='1050')
        self.assertEqual(self.unbound_peak(), Decimal('1105.26'))

    def test_a_transfer_exactly_one_minute_before_its_anchor_read_is_bound(self):
        # The anchor's wallet clock (30 s) does not hold the transfer, but it was
        # read at 120 s: the distance counts in both directions.
        self.observe('1000', when=at(0))
        self.observe('1000', when=at(120), wallet=at(30))
        self.gate.apply_external_flows([flow(15, ms(at(120)) - 60_000, '100')], through_ms=ms(at(175)), equity='1050')
        self.assertIsNone(self.unbound_peak())

    def test_a_transfer_just_over_one_minute_before_its_anchor_read_is_unbound(self):
        self.observe('1000', when=at(0))
        self.observe('1000', when=at(120), wallet=at(30))
        self.gate.apply_external_flows([flow(16, ms(at(120)) - 60_001, '100')], through_ms=ms(at(175)), equity='1050')
        self.assertEqual(self.unbound_peak(), Decimal('1105.26'))

    def test_a_gap_transfer_at_the_anchor_read_time_keeps_the_batch_bound(self):
        # The anchor's wallet clock (30 s) shows it does not hold the 60 s
        # transfer yet, so that transfer is exact, not trading in between.
        self.observe('1000', when=at(0))
        self.observe('1000', when=at(60), wallet=at(30))
        self.gate.apply_external_flows([flow(4, ms(at(60)), '100'), flow(5, ms(at(90)), '50')],
                                       through_ms=ms(at(115)), equity='1140')
        self.assertEqual(self.before(4), Decimal(1000))
        self.assertEqual(self.before(5), Decimal(1100))
        self.assertIsNone(self.unbound_peak())

    # --- the worst-case unbound peak --------------------------------------

    def test_unbound_peak_starts_at_the_largest_candidate(self):
        # Candidates 1000 (before the deposit, scaled to 1500) and 1100
        # (after it). Every trading placement goes negative, so the held
        # peak is the largest scaled candidate, not the smallest.
        self.observe('1000', when=at(0))
        self.observe('1100', when=at(120))
        state = self.observe('400', [flow(6, ms(at(90)), '500')], when=at(180))
        self.assertEqual(Decimal(state['peak_equity']).quantize(CENT), Decimal('1500.00'))
        self.assertEqual(self.unbound_peak(), Decimal('1500.00'))

    def test_held_unbound_peak_carries_above_a_lower_estimate(self):
        self.observe('1000', when=at(0))
        self.observe('1500', [flow(7, ms(at(120)), '1000')], when=at(300))
        self.assertEqual(self.unbound_peak(), Decimal('3000.00'))
        self.observe('1510', [flow(7, ms(at(120)), '1000'), flow(8, ms(at(420)), '10')], when=at(540))
        # The 1500 read may not hold the 120 s deposit yet, so the anchor is
        # the 1000 read: 3000 x 2010 / 2000.
        self.assertEqual(self.unbound_peak(), Decimal('3015.00'))

    def test_a_placement_with_zero_equity_before_a_transfer_is_skipped(self):
        self.observe('1000', when=at(0))
        state = self.observe('1000', [flow(9, ms(at(120)), '1000')], when=at(300))
        self.assertEqual(Decimal(state['peak_equity']).quantize(CENT), Decimal('2000.00'))
        self.assertEqual(self.unbound_peak(), Decimal('2000.00'))

    def test_a_placement_with_zero_equity_after_a_transfer_is_skipped(self):
        self.observe('1000', when=at(0))
        self.gate.apply_external_flows([flow(10, ms(at(120)), '-500')], through_ms=ms(at(300)), equity='0')
        self.assertEqual(self.unbound_peak(), Decimal('500.00'))

    def test_a_later_placement_with_zero_equity_before_is_skipped(self):
        self.observe('1000', when=at(0))
        self.observe('100', [flow(11, ms(at(120)), '-500'), flow(12, ms(at(180)), '100')], when=at(300))
        self.assertEqual(self.before(12), Decimal(500))
        self.assertIsNotNone(self.unbound_peak())

    def test_peak_read_just_after_a_late_transfer_is_dropped_when_rejudging(self):
        # The 2400 peak was read 2 s after a deposit recorded late, so it may
        # or may not hold it: only a wallet clock at that read would make it
        # exact, and the clocked 1000 read sits elsewhere. Without it the
        # crossing is judged on the scaled 1000 read (2000): 1700 is 15% off.
        self.observe('1000', when=at(0), wallet=at(-10))
        self.observe('2400', when=at(60))
        self.assertTrue(self.observe('1700', when=at(120))['drawdown_pending'])
        deposit = flow(14, ms(at(60)) - 2000, '1000')
        state = self.observe('1700', [deposit], when=at(180))
        self.assertEqual(self.one('SELECT explained FROM account_gate_crossings WHERE at_ms=?', ms(at(120)))[0], 1)
        self.assertEqual(Decimal(state['peak_equity']).quantize(CENT), Decimal('2000.00'))
        self.assertFalse(state['drawdown_pending'])

    def test_empty_candidate_table_falls_back_to_the_stored_peak_and_its_mark(self):
        # A ledger whose candidate table is empty: the stored 1200 peak is
        # used from its own mark, so a deposit dated before it is already in it.
        self.observe('1000', when=at(0))
        self.observe('1200', when=at(60))
        with sqlite3.connect(self.path) as c:
            c.execute('DELETE FROM account_gate_peaks')
        self.gate.apply_external_flows([flow(15, ms(at(30)), '100')], through_ms=ms(at(115)), equity='1200')
        with self.gate.tx() as c:
            self.assertEqual(Decimal(self.gate._state(c)['peak_equity']), Decimal(1200))

    # --- crossings ---------------------------------------------------------

    def test_a_transfer_dated_exactly_at_a_crossing_explains_it(self):
        self.observe('1000', when=at(0))
        self.assertTrue(self.observe('700', when=at(60))['drawdown_pending'])
        self.assertEqual(self.one('SELECT explained FROM account_gate_crossings WHERE at_ms=?', ms(at(60)))[0], 0)
        state = self.observe('700', [flow(13, ms(at(60)), '-300')], when=at(120))
        self.assertEqual(self.one('SELECT explained FROM account_gate_crossings WHERE at_ms=?', ms(at(60)))[0], 1)
        self.assertFalse(state['drawdown_pending'])
        self.assertFalse(self.observe('700', when=at(60 * 13))['drawdown_halt'])


if __name__ == '__main__':
    unittest.main()
