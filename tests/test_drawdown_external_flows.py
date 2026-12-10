"""The 20% drawdown stop measures trading loss, not the owner's own transfers.

12-09: the futures wallet went 771.1 -> 500 -> 1000 USDT with zero fills and the
stop latched. These tests pin that a withdrawal or deposit moves the peak, a
real trading loss still latches at the same line, and the one-off repair
refuses to clear a latch that is still a real 20% drawdown after netting.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sqlite3
import unittest

from executor.account_gate_v1 import FLOW_LATE_MS, AccountGate, GateError, stamp
from executor.live_account_v1 import FLOW_SETTLE_MS, LiveAccountRoot
from executor.live_venue_v1 import ReadError
from executor.position_policy import dynamic_policy

SOURCE = 'c' * 64
VERSION = 'd' * 40
T0 = datetime(2026, 12, 7, 8, tzinfo=timezone.utc)


def ms(t):
    return int(t.timestamp() * 1000)


def flow(tran, t, amount, kind='TRANSFER', asset='USDT'):
    return {'tranId': tran, 'time': ms(t), 'incomeType': kind, 'income': amount, 'asset': asset}


class Fixture(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        self.now = T0
        self.gate = AccountGate(self.path, environment='LIVE', exchange='binance', account_id='fixture',
                                policy=dynamic_policy(), clock=lambda: self.now)

    def observe(self, equity, flows=(), *, at=None):
        self.now = at or self.now
        return self.gate.observe_account(dict(environment='LIVE', exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256=SOURCE, observed_at=stamp(self.now),
            equity=equity, position_margin='0', pair_notionals={}, unknown_orders=0, reconciled=True,
            execution_version=VERSION, available_balance=equity, reflected_client_order_ids=[]),
            flows={'records': list(flows), 'through_ms': ms(self.now) - FLOW_SETTLE_MS})

    def settled(self, equity, flows=(), *, at):
        """A trigger only closes new entries; it latches once the ledger is 10 minutes past it."""
        first = self.observe(equity, flows, at=at)
        if first['drawdown_pending']:
            self.assertFalse(first['drawdown_halt'])
        return self.observe(equity, flows, at=at + timedelta(minutes=11))

    def passed(self, at, run_id='live-r', n=[0]):
        """A persisted PASS of run_id at `at`: the gate was open then."""
        import json
        n[0] += 1
        body = {'run_id': run_id, 'signal_at': stamp(at), 'scope': '["LIVE","binance","fixture"]'}
        with sqlite3.connect(self.path) as c:
            c.execute('INSERT INTO account_gate_intents VALUES(?,?,?,?,?,NULL,NULL,?,?,?)',
                      ('["LIVE","binance","fixture"]', f'i{n[0]}', json.dumps(body), 'RESERVED', 'PASS',
                       f'qf-p{n[0]}', 's', f'sig{n[0]}'))

    def latched_by_old_code(self, back='500', before=None):
        # Before this change the withdrawal was not netted: 500 <= 771.1*0.8 latched.
        if before is not None:
            self.observe(before, at=T0 - timedelta(hours=1))
        self.observe('771.1', at=T0)
        self.passed(T0 + timedelta(hours=1))
        with self.gate.tx() as c:
            c.execute('DELETE FROM account_gate_flow_cursor')
        self.now = T0 + timedelta(days=1)
        self.gate.observe_account(dict(environment='LIVE', exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256=SOURCE, observed_at=stamp(self.now),
            equity='500', position_margin='0', pair_notionals={}, unknown_orders=0, reconciled=True,
            execution_version=VERSION, available_balance='500', reflected_client_order_ids=[]))
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])
        flows = [flow(9, T0 + timedelta(hours=20), '-271.1')]
        if back is not None:
            flows.append(flow(10, T0 + timedelta(days=2), back))
        final = str(Decimal('500') + Decimal(back or '0'))
        state = self.observe(final, at=T0 + timedelta(days=3))  # deployed: first cycle starts the cursor
        self.assertTrue(state['drawdown_halt'])
        return flows


class DrawdownExternalFlows(Fixture):
    def test_withdrawal_moves_peak_and_does_not_latch(self):
        self.observe('771.1')
        out = flow(1, T0 + timedelta(hours=20), '-271.1')
        state = self.observe('500', [out], at=T0 + timedelta(days=1))
        self.assertFalse(state['drawdown_halt'])
        self.assertEqual(Decimal(state['peak_equity']).quantize(Decimal('0.01')), 500)
        state = self.observe('1000', [out, flow(2, T0 + timedelta(days=2), '500')], at=T0 + timedelta(days=2, hours=1))
        self.assertFalse(state['drawdown_halt'])
        self.assertEqual(Decimal(state['peak_equity']).quantize(Decimal('0.01')), 1000)

    def test_real_trading_loss_still_latches_at_twenty_percent(self):
        self.observe('771.1')
        self.assertFalse(self.settled('617', at=T0 + timedelta(hours=1))['drawdown_halt'])
        self.assertTrue(self.settled('616.88', at=T0 + timedelta(hours=2))['drawdown_halt'])
        deposit = flow(3, T0 + timedelta(hours=3), '5000')
        self.assertTrue(self.observe('5616.88', [deposit], at=T0 + timedelta(hours=4))['drawdown_halt'])

    def test_main_acceptance_cases_from_1155(self):
        # Peak 1000, at 900, 800 out -> 100: unit NAV still 10% down, no latch.
        self.observe('1000')
        self.observe('900', at=T0 + timedelta(minutes=1))
        state = self.settled('100', [flow(30, T0 + timedelta(minutes=1, seconds=20), '-800')],
                             at=T0 + timedelta(minutes=2))
        self.assertFalse(state['drawdown_halt'])

    def test_main_acceptance_deposit_then_loss_latches(self):
        # Peak 1000, at 810, 990 in, then a real 30 loss: unit NAV 20.35% down, latches.
        self.observe('1000')
        self.observe('810', at=T0 + timedelta(hours=1))
        self.observe('1800', [flow(31, T0 + timedelta(hours=1, seconds=20), '990')], at=T0 + timedelta(hours=1, minutes=1))
        self.assertTrue(self.settled('1770', at=T0 + timedelta(hours=2))['drawdown_halt'])

    def test_real_loss_that_bounces_within_10_min_still_latches(self):
        # Audit re-review: a rebound must not clear a real crossing.
        self.observe('1000')
        t1 = T0 + timedelta(hours=1)
        self.observe('790', at=t1)
        self.observe('830', at=t1 + timedelta(minutes=2))
        self.assertTrue(self.observe('830', at=t1 + timedelta(minutes=12))['drawdown_halt'])

    def test_fast_rebound_keeps_entries_closed_until_latch(self):
        # Mac mini Codex: 1000 -> 750 -> 850 within 40 s, no transfer.
        self.observe('1000')
        self.assertTrue(self.observe('750', at=T0 + timedelta(seconds=20))['drawdown_pending'])
        self.assertTrue(self.observe('850', at=T0 + timedelta(seconds=60))['drawdown_pending'])
        self.assertTrue(self.observe('850', at=T0 + timedelta(minutes=12))['drawdown_halt'])

    def _counterexample_1165(self, first_drop):
        # Mac mini Codex on 835d1ae7: crossing at +20 s, transfer at +50 s
        # explains only the +60 s low and arrives at +80 s.
        s = lambda n: T0 + timedelta(seconds=n)
        out = flow(50, s(50), '-800')
        self.observe('1000')
        self.observe(first_drop, at=s(20))
        self.observe('900', at=s(40))
        self.observe('100', at=s(60))
        self.observe('100', [out], at=s(80))
        return self.observe('100', [out], at=s(20) + timedelta(minutes=12))

    def test_transfer_never_excuses_an_earlier_crossing(self):
        self.assertTrue(self._counterexample_1165('750')['drawdown_halt'])

    def test_transfer_still_explains_its_own_crossing(self):
        state = self._counterexample_1165('900')
        self.assertFalse(state['drawdown_halt'])
        self.assertFalse(state['drawdown_pending'])

    def test_late_deposit_during_a_drawdown_scales_the_earlier_peak(self):
        # Cloud Codex on 835d1ae7: 1000 -> 900, deposit 1000 seen as 1900
        # before its record; the old peak scales to 2111, so 1650 is 21.8% down.
        t1 = T0 + timedelta(hours=1)
        dep = flow(60, t1 + timedelta(seconds=30), '1000')
        self.observe('1000')
        self.observe('900', at=t1)
        self.observe('1900', at=t1 + timedelta(seconds=60))
        state = self.observe('1900', [dep], at=t1 + timedelta(seconds=90))
        self.assertEqual(round(Decimal(state['peak_equity']), 2), Decimal('2111.11'))
        self.assertTrue(self.settled('1650', [dep], at=t1 + timedelta(minutes=2))['drawdown_halt'])

    def test_late_withdrawal_judged_against_the_peak_at_the_crossing(self):
        # Cloud Codex on 835d1ae7: 250 out, 750 pending, profit to a new 1200
        # high, then the withdrawal record arrives; the crossing must clear.
        s = lambda n: T0 + timedelta(seconds=n)
        out = flow(61, s(10), '-250')
        self.observe('1000')
        self.assertTrue(self.observe('750', at=s(20))['drawdown_pending'])
        self.observe('1200', at=s(60))
        self.observe('1200', [out], at=s(80))
        state = self.observe('1200', [out], at=s(20) + timedelta(minutes=12))
        self.assertFalse(state['drawdown_halt'])
        self.assertFalse(state['drawdown_pending'])
        self.assertEqual(Decimal(state['peak_equity']), 1200)

    def test_late_withdrawal_and_real_loss_in_the_same_minutes_latch(self):
        # Audit on 4ae7b485: peak 1000, 200 out (record 4 min late), trading
        # 800 -> 620 meanwhile. Peak scales by the equity at the withdrawal
        # (1000 -> 800), so 620 is 22.5% down and latches.
        t1 = T0 + timedelta(hours=1)
        out = flow(62, t1 + timedelta(seconds=10), '-200')
        self.observe('1000')
        self.observe('1000', at=t1)
        self.observe('800', at=t1 + timedelta(seconds=20))
        self.observe('700', at=t1 + timedelta(minutes=2))
        self.observe('620', at=t1 + timedelta(minutes=4))
        state = self.observe('620', [out], at=t1 + timedelta(minutes=4, seconds=30))
        self.assertEqual(Decimal(state['peak_equity']), 800)
        self.assertTrue(self.observe('620', [out], at=t1 + timedelta(minutes=16))['drawdown_halt'])

    def _main_4ae7(self, after, *, anchored=True):
        # Main on 4ae7b485: 1000, 800 out at +10 s, 200 seen at +15 s, real
        # loss to 150 at +20 s, record seen at +40 s.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        out = flow(70, s(10), '-800')
        self.observe('1000')
        if anchored:
            self.observe('1000', at=s(0))
        self.observe('200', at=s(15))
        self.observe(after, at=s(20))
        self.observe(after, [out], at=s(40))
        return self.observe(after, [out], at=s(20) + timedelta(minutes=12))

    def test_late_withdrawal_with_a_real_loss_after_it_latches(self):
        self.assertTrue(self._main_4ae7('150')['drawdown_halt'])

    def test_late_withdrawal_alone_does_not_latch(self):
        state = self._main_4ae7('200')
        self.assertFalse(state['drawdown_halt'])
        self.assertFalse(state['drawdown_pending'])
        self.assertEqual(Decimal(state['peak_equity']), 200)

    def test_unanchored_withdrawal_is_judged_on_the_last_balance_before_it(self):
        # No observation within a cycle before the transfer: the best
        # estimate is the last balance before it (1000), so 150 after 800 out
        # is a 25% loss and latches; the unlock tool is the review path.
        self.assertTrue(self._main_4ae7('150', anchored=False)['drawdown_halt'])

    def test_a_balance_read_just_after_a_withdrawal_that_does_not_show_it_yet(self):
        # Audit on a7ee20ae: 771.1 is still read at the transfer time and
        # 2 s later; 500 after; the record arrives late. No trading: no latch.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        out = flow(94, s(10), '-271.1')
        self.observe('771.1')
        self.observe('771.1', at=s(0))
        self.observe('771.1', at=s(10))
        self.observe('771.1', at=s(12))
        self.observe('500', at=s(30))
        state = self.observe('500', [out], at=s(50))
        self.assertEqual(Decimal(state['peak_equity']).quantize(Decimal('0.01')), 500)
        self.assertFalse(self.observe('500', [out], at=s(50) + timedelta(minutes=12))['drawdown_halt'])

    def test_a_balance_read_just_after_a_deposit_that_already_shows_it(self):
        # Main on 8a05f94a: 1000, +1000 at +10 s, 2000 read at +12 s and
        # +30 s, the record at +50 s. No trading: peak 2000, no latch.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        dep = flow(95, s(10), '1000')
        self.observe('1000')
        self.observe('1000', at=s(0))
        self.observe('2000', at=s(12))
        self.observe('2000', at=s(30))
        state = self.observe('2000', [dep], at=s(50))
        self.assertEqual(Decimal(state['peak_equity']), 2000)
        self.assertFalse(self.observe('2000', [dep], at=s(720))['drawdown_halt'])

    def test_a_real_loss_next_to_an_ambiguous_reading_still_latches(self):
        # Same window, but equity then falls to 1500 by trading: 25% of 2000.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        dep = flow(96, s(10), '1000')
        self.observe('1000')
        self.observe('1000', at=s(0))
        self.observe('2000', at=s(12))
        self.observe('2000', at=s(30))
        self.observe('1500', [dep], at=s(50))
        self.assertTrue(self.observe('1500', [dep], at=s(720))['drawdown_halt'])

    def test_withdrawal_while_offline_without_trading_reopens(self):
        # Audit on 46160146: Hub offline 5 minutes, 300 out, no trading.
        # Peak 700; entries must not stay closed.
        self.observe('1000')
        t0 = T0 + timedelta(hours=1)
        for n in range(0, 61, 15):
            self.observe('1000', at=t0 - timedelta(seconds=60 - n))
        out = flow(91, t0 + timedelta(minutes=2), '-300')
        self.observe('700', [out], at=t0 + timedelta(minutes=5))
        state = self.observe('700', [out], at=t0 + timedelta(minutes=5, seconds=15))
        self.assertEqual(Decimal(state['peak_equity']), 700)
        self.assertFalse(state['drawdown_pending'])
        self.assertFalse(self.observe('700', [out], at=t0 + timedelta(hours=10))['drawdown_pending'])

    def test_round_trip_transfers_do_not_excuse_a_later_rebound(self):
        # Audit on 46160146: 100 out and back 1 s later (both recorded late),
        # then a real loss to 750 (25%) and a rebound to 850: latches.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        flows = [flow(92, s(10), '-100'), flow(93, s(11), '100')]
        self.observe('1000')
        self.observe('1000', at=s(0))
        self.observe('1000', at=s(15))
        self.observe('750', at=s(30))
        self.observe('850', flows, at=s(45))
        self.assertTrue(self.observe('850', flows, at=s(45) + timedelta(minutes=12))['drawdown_halt'])

    def test_two_transfers_without_an_observation_between_stay_unverified(self):
        # GPT on 4ae7b485: same ends (1000 -> 950) and flows (-800 at +10 s,
        # +800 at +30 s); a 50 loss at +5 s is 5%, at +20 s it is 25%. The
        # data cannot tell them apart: entries closed, no latch, and they
        # reopen once equity clears the worst-case line (peak 1266.67).
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        flows = [flow(71, s(10), '-800'), flow(72, s(30), '800')]
        self.observe('1000')
        self.observe('1000', at=s(0))
        self.observe('950', at=s(40))
        state = self.observe('950', flows, at=s(50))
        self.assertEqual(Decimal(state['peak_equity']), 1000)
        self.assertTrue(state['drawdown_pending'])
        later = self.observe('950', flows, at=s(50) + timedelta(minutes=12))
        self.assertFalse(later['drawdown_halt'])
        self.assertTrue(later['drawdown_pending'])
        self.assertFalse(self.observe('1020', flows, at=s(50) + timedelta(minutes=13))['drawdown_pending'])

    def test_transfers_at_the_same_millisecond_are_netted_in_turn(self):
        # Codex on e39c68c9: 1000, -500 and -200 both at +10 s, 300 at +20 s.
        # No trading loss: peak 300, no latch.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        flows = [flow(80, s(10), '-500'), flow(81, s(10), '-200')]
        self.observe('1000')
        self.observe('1000', at=s(0))
        state = self.observe('300', flows, at=s(20))
        self.assertEqual(Decimal(state['peak_equity']), 300)
        self.assertFalse(state['drawdown_pending'])
        later = self.observe('300', flows, at=s(20) + timedelta(minutes=12))
        self.assertFalse(later['drawdown_halt'])

    def test_same_millisecond_record_arriving_later_is_netted_after_the_first(self):
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        a, b = flow(82, s(10), '-500'), flow(83, s(10), '-200')
        self.observe('1000')
        self.observe('1000', at=s(0))
        self.observe('300', [a], at=s(20))
        state = self.observe('300', [a, b], at=s(40))
        self.assertEqual(Decimal(state['peak_equity']), 300)
        self.assertFalse(state['drawdown_pending'])
        self.assertFalse(self.observe('300', [a, b], at=s(40) + timedelta(minutes=12))['drawdown_halt'])

    def test_same_millisecond_mixed_transfers_scale_like_their_net(self):
        # Main on bad79ae8: peak 1000, at 900, +900 and -450 at one
        # millisecond. Same as a single +450: peak 1500, 1170 is 22% down.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        flows = [flow(84, s(10), '900'), flow(85, s(10), '-450')]
        self.observe('1000')
        self.observe('900', at=s(0))
        state = self.observe('1350', flows, at=s(20))
        self.assertEqual(Decimal(state['peak_equity']), 1500)
        self.assertTrue(self.settled('1170', flows, at=s(40))['drawdown_halt'])

    def _old_database(self, peak, balance, s):
        old = dict(environment='LIVE', exchange='binance', account_id='fixture',
                   source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256=SOURCE, position_margin='0',
                   pair_notionals={}, unknown_orders=0, reconciled=True, execution_version=VERSION,
                   reflected_client_order_ids=[])
        for n, eq in ((-60, peak), (0, balance)):
            self.now = s(n)
            self.gate.observe_account(dict(old, observed_at=stamp(self.now), equity=eq, available_balance=eq))
        with sqlite3.connect(self.path) as c:
            for table in ('account_gate_peaks', 'account_gate_equity', 'account_gate_flow_cursor'):
                c.execute(f'DELETE FROM {table}')

    def test_upgrade_nets_a_withdrawal_in_the_first_read(self):
        # Codex on bad79ae8: old peak and balance 1000, -250 at +10 s, first
        # read 750 at +20 s with the record. No trading loss: no latch.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        self._old_database('1000', '1000', s)
        out = flow(86, s(10), '-250')
        state = self.observe('750', [out], at=s(20))
        self.assertEqual(Decimal(state['peak_equity']), 750)
        self.assertFalse(self.settled('750', [out], at=s(40))['drawdown_halt'])

    def test_upgrade_scales_the_old_peak_by_a_deposit_during_the_restart(self):
        # Main on bad79ae8: old peak 1000, balance 900, +1000 while stopped,
        # first read 1900 with the record, then 1650: 21.8% below 2111.11.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        self._old_database('1000', '900', s)
        dep = flow(87, s(300), '1000')
        self.observe('1900', [dep], at=s(600))
        state = self.settled('1650', [dep], at=s(620))
        self.assertTrue(state['drawdown_halt'])

    def test_a_balance_read_after_a_late_withdrawal_can_be_the_peak(self):
        # Codex on bad79ae8: 1000, -500 at +10 s, 500 at +20 s, 600 at +40 s,
        # record with 550 at +60 s: the peak is 600, and 470 is 21.7% down.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        out = flow(88, s(10), '-500')
        self.observe('1000')
        self.observe('1000', at=s(0))
        self.observe('500', at=s(20))
        self.observe('600', at=s(40))
        state = self.observe('550', [out], at=s(60))
        self.assertEqual(Decimal(state['peak_equity']), 600)
        self.assertTrue(self.settled('470', [out], at=s(80))['drawdown_halt'])

    def _two_arms_20s(self, between=None):
        # Main on a4c2f375: 20 s balance cadence, 1000 -> 950, -800 at +5 s
        # and +800 at +15 s, both recorded at +20 s. A balance read between
        # the two transfers tells where the 50 loss fell.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        flows = [flow(73, s(5), '-800'), flow(74, s(15), '800')]
        self.observe('1000')
        self.observe('1000', at=s(0))
        if between is not None:
            self.observe(between, at=s(10))
        self.observe('950', flows, at=s(20))
        return self.observe('950', flows, at=s(20) + timedelta(minutes=12))

    def test_two_arms_at_twenty_seconds_without_a_read_between_stay_closed(self):
        state = self._two_arms_20s()
        self.assertFalse(state['drawdown_halt'])
        self.assertTrue(state['drawdown_pending'])

    def test_two_arms_with_the_loss_between_the_transfers_latch(self):
        self.assertTrue(self._two_arms_20s('150')['drawdown_halt'])  # 50 of 200 is 25%

    def test_two_arms_with_the_loss_outside_the_transfers_reopen(self):
        state = self._two_arms_20s('200')  # 50 of 1000 is 5%
        self.assertFalse(state['drawdown_halt'])
        self.assertFalse(state['drawdown_pending'])
        self.assertEqual(Decimal(state['peak_equity']), 1000)

    def test_upgrade_carries_the_persisted_peak_into_the_transfer_ledger(self):
        # Main on a4c2f375: a database from before the transfer ledger has
        # peak 1000 and balance 900. +1000 at +30 s, 1900 read before the
        # record, then 1650. Unit NAV peak is 1000*1900/900 = 2111.11, and
        # 1650 is 21.8% below it.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        self._old_database('1000', '900', s)
        deposit = flow(75, s(30), '1000')
        self.observe('1900', at=s(40))
        self.observe('1650', at=s(60))
        state = self.observe('1650', [deposit], at=s(80))
        self.assertEqual(Decimal(state['peak_equity']).quantize(Decimal('0.01')), Decimal('2111.11'))
        self.assertTrue(state['drawdown_pending'])
        self.assertTrue(self.observe('1650', [deposit], at=s(80) + timedelta(minutes=11))['drawdown_halt'])

    def test_pruning_keeps_the_largest_old_peak(self):
        # Codex on a4c2f375: peak 2111.11 from a late deposit must survive
        # once both old candidates leave the window; +100 then makes it
        # 2222.22, and 1730 is 22.1% below it.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        deposit = flow(76, s(30), '1000')
        self.observe('1000')
        self.observe('1000', at=s(0))
        self.observe('900', at=s(20))
        self.observe('1900', at=s(40))
        self.assertEqual(Decimal(self.observe('1900', [deposit], at=s(60))['peak_equity']).quantize(Decimal('0.01')),
                         Decimal('2111.11'))
        for minute in range(2, 14):
            self.observe('1900', [deposit], at=s(60 * minute))
        top = flow(77, s(60 * 14 - 20), '100')
        self.observe('2000', [deposit, top], at=s(60 * 14))
        state = self.observe('1730', [deposit, top], at=s(60 * 15))
        self.assertEqual(Decimal(state['peak_equity']).quantize(Decimal('0.01')), Decimal('2222.22'))
        self.assertTrue(self.observe('1730', [deposit, top], at=s(60 * 27))['drawdown_halt'])

    def test_a_later_deposit_does_not_judge_an_earlier_crossing(self):
        # Codex on a4c2f375: 1000, -250 at +10 s, 750 read at +20 s (pending),
        # +1000 at +30 s, 1750 at +40 s with only the deposit recorded, the
        # withdrawal recorded at +60 s. No trading loss: no latch.
        s = lambda n: T0 + timedelta(hours=1, seconds=n)
        out, dep = flow(78, s(10), '-250'), flow(79, s(30), '1000')
        self.observe('1000')
        self.observe('1000', at=s(0))
        self.assertTrue(self.observe('750', at=s(20))['drawdown_pending'])
        self.observe('1750', [dep], at=s(40))
        state = self.observe('1750', [dep, out], at=s(60))
        self.assertFalse(state['drawdown_pending'])
        self.assertEqual(Decimal(state['peak_equity']), 1750)
        self.assertFalse(self.observe('1750', [dep, out], at=s(60) + timedelta(minutes=12))['drawdown_halt'])

    def test_repeated_observation_reports_pending(self):
        self.observe('1000')
        first = self.observe('750', at=T0 + timedelta(seconds=20))
        again = self.observe('750', at=T0 + timedelta(seconds=20))
        self.assertTrue(first['drawdown_pending'])
        self.assertTrue(again['drawdown_pending'])

    def test_late_deposit_is_not_counted_twice(self):
        # Cloud Codex: deposit seen in the balance (new peak 1500) before its record.
        self.observe('1000')
        self.observe('1500', at=T0 + timedelta(minutes=1))
        late = [flow(40, T0 + timedelta(seconds=40), '500')]
        state = self.settled('1500', late, at=T0 + timedelta(minutes=2))
        self.assertEqual(Decimal(state['peak_equity']), 1500)
        self.assertFalse(state['drawdown_halt'])

    def test_loss_bigger_than_equity_before_a_deposit_after_a_gap(self):
        # Cloud Codex: 1000, then 10000 in and 1100 lost before the next read (after a gap).
        self.observe('1000')
        state = self.observe('9900', [flow(41, T0 + timedelta(hours=1), '10000')], at=T0 + timedelta(hours=2))
        self.assertEqual(Decimal(state['peak_equity']), 11000)
        self.assertFalse(state['drawdown_halt'])

    def test_late_transfer_record_clears_the_trigger_instead_of_latching(self):
        self.observe('1000')
        trigger = self.observe('500', at=T0 + timedelta(minutes=1))  # record not visible yet
        self.assertEqual((trigger['drawdown_pending'], trigger['drawdown_halt']), (True, False))
        late = [flow(18, T0 + timedelta(seconds=30), '-500')]  # time is before the cursor
        state = self.observe('500', late, at=T0 + timedelta(minutes=3))
        self.assertEqual((state['drawdown_pending'], state['drawdown_halt']), (False, False))
        self.assertEqual(Decimal(state['peak_equity']), 500)

    def test_deposit_raises_peak_so_later_loss_is_measured_on_it(self):
        self.observe('500')
        self.observe('1000', [flow(4, T0 + timedelta(minutes=30), '500')], at=T0 + timedelta(hours=1))
        self.assertFalse(self.settled('801', at=T0 + timedelta(hours=2))['drawdown_halt'])
        self.assertTrue(self.settled('800', at=T0 + timedelta(hours=3))['drawdown_halt'])

    def test_same_transfer_is_netted_once_and_trading_income_is_ignored(self):
        self.observe('800')
        out = flow(5, T0 + timedelta(minutes=10), '-100')
        pnl = flow(6, T0 + timedelta(minutes=10), '-50', kind='REALIZED_PNL')
        self.observe('650', [out, pnl], at=T0 + timedelta(hours=1))  # 750 or 800 before; after a gap take the larger
        state = self.observe('650', [out, pnl], at=T0 + timedelta(hours=2))
        self.assertEqual(Decimal(state['peak_equity']), 700)
        self.assertFalse(state['drawdown_halt'])

    def test_withdrawal_mid_drawdown_keeps_the_percentage(self):
        self.observe('1000')
        self.observe('900', at=T0 + timedelta(hours=2) - timedelta(seconds=30))  # observed just before the transfer
        state = self.observe('450', [flow(12, T0 + timedelta(hours=2), '-450')], at=T0 + timedelta(hours=3))
        self.assertEqual(Decimal(state['peak_equity']), 500)  # still 10% down, not 18%
        self.assertFalse(state['drawdown_halt'])
        self.assertTrue(self.settled('400', at=T0 + timedelta(hours=4))['drawdown_halt'])

    def test_deposit_then_withdrawal_does_not_latch(self):
        self.observe('500')
        self.observe('1500', [flow(13, T0 + timedelta(minutes=5), '1000')], at=T0 + timedelta(hours=1))
        state = self.observe('300', [flow(14, T0 + timedelta(hours=2), '-1200')], at=T0 + timedelta(hours=3))
        self.assertFalse(state['drawdown_halt'])
        self.assertEqual(Decimal(state['peak_equity']), 300)

    def test_withdrawal_then_loss_in_one_cycle_still_latches(self):
        self.observe('1000')
        state = self.settled('390', [flow(15, T0 + timedelta(seconds=10), '-500')], at=T0 + timedelta(seconds=30))
        self.assertEqual(Decimal(state['peak_equity']), 500)
        self.assertTrue(state['drawdown_halt'])  # 22% trading loss

    def test_deposit_then_loss_in_one_cycle_is_not_doubled(self):
        self.observe('1000')
        state = self.observe('1700', [flow(16, T0 + timedelta(seconds=10), '1000')], at=T0 + timedelta(seconds=30))
        self.assertEqual(Decimal(state['peak_equity']), 2000)
        self.assertFalse(state['drawdown_halt'])  # 15%, not 30%

    def test_latch_survives_a_restart(self):
        self.observe('1000')
        self.assertTrue(self.settled('790', at=T0 + timedelta(hours=1))['drawdown_halt'])
        again = AccountGate(self.path, environment='LIVE', exchange='binance', account_id='fixture',
                            policy=dynamic_policy(), clock=lambda: self.now)
        self.assertTrue(again.snapshot()['account']['drawdown_halt'])

    def test_first_cycle_only_starts_the_cursor(self):
        old = flow(7, T0 - timedelta(days=1), '-271.1')
        self.observe('771.1', [old])
        self.assertEqual(self.gate.flow_cursor(), ms(T0) - FLOW_SETTLE_MS)
        self.assertEqual(self.gate.snapshot()['account']['peak_equity'], '771.1')

    def test_non_usdt_transfer_is_outside_usdt_equity(self):
        self.observe('771.1')
        state = self.observe('771.1', [flow(8, T0 + timedelta(minutes=5), '-1', asset='BNB')], at=T0 + timedelta(hours=1))
        self.assertEqual(Decimal(state['peak_equity']), Decimal('771.1'))

    def test_repair_clears_a_latch_caused_only_by_transfers(self):
        flows = self.latched_by_old_code(back='200')  # 771.1 -> 500 -> 700, below the old peak
        dry = self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0), since_equity='771.1', records=flows)
        self.assertEqual((dry['cleared'], Decimal(dry['net_external_flow'])), (True, Decimal('-71.1')))
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])
        self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0), since_equity='771.1', records=flows, apply=True)
        account = self.gate.snapshot()['account']
        self.assertFalse(account['drawdown_halt'])
        self.assertEqual(Decimal(account['peak_equity']), 700)
        with self.gate.tx() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM account_gate_crossings').fetchone()[0], 0)
            self.assertEqual([Decimal(v) for (v,) in c.execute('SELECT value FROM account_gate_peaks')], [700])
        with self.assertRaisesRegex(GateError, 'transfer_repair_no_latch'):
            self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0), since_equity='771.1', records=flows, apply=True)

    def test_repair_keeps_a_latch_when_a_deposit_raised_the_ledger_peak(self):
        # 12-09 shape: 771.1 -> 500 -> 1000. The old rule's peak is now 1000, which the
        # window itself produced, so the peak before the withdrawal is not in the ledger.
        flows = self.latched_by_old_code()
        with self.assertRaisesRegex(GateError, 'transfer_repair_peak_unproven'):
            self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0), since_equity='771.1', records=flows, apply=True)
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])

    def test_repair_after_withdrawal_only_stays_open(self):
        out = self.latched_by_old_code(back=None)
        self.assertTrue(self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0), since_equity='771.1', records=out,
                                                          apply=True)['cleared'])
        self.assertFalse(self.observe('500', at=T0 + timedelta(days=3, minutes=1))['drawdown_halt'])

    def test_repair_keeps_a_latch_from_trading(self):
        flows = self.latched_by_old_code(back='200')
        loss = flow(11, T0 + timedelta(hours=10), '-1', kind='REALIZED_PNL')
        with self.assertRaisesRegex(GateError, 'transfer_repair_trading_seen'):
            self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0), since_equity='771.1', records=flows + [loss], apply=True)
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])

    def test_repair_keeps_a_latch_when_equity_does_not_add_up(self):
        flows = self.latched_by_old_code(back='200')
        flows[1]['income'] = '250'  # the list shows 50 more than reached the wallet
        result = self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0), since_equity='771.1', records=flows, apply=True)
        self.assertFalse(result['cleared'])
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])


class LiveIncomeRead(unittest.TestCase):
    def read(self, records, *, cursor=ms(T0) - 3600_000, pages=None, seed=None):
        calls = []

        def read(endpoint, params):
            calls.append((endpoint, params))
            return (pages or {}).get(params['page'], records if params['page'] == 1 else [])
        reader = SimpleNamespace(sources=[], read=read)
        root = SimpleNamespace(gate=SimpleNamespace(flow_cursor=lambda: cursor, flow_seed_ms=lambda: seed))
        return LiveAccountRoot._external_flows(root, reader, {'observed_at': stamp(T0)}), calls

    def test_reads_all_income_after_cursor_and_keeps_only_transfers(self):
        out, calls = self.read([flow(1, T0 - timedelta(minutes=5), '-10'),
                                flow(2, T0 - timedelta(minutes=5), '3', kind='FUNDING_FEE')])
        self.assertEqual([r['tranId'] for r in out['records']], [1])
        self.assertEqual(out['through_ms'], ms(T0) - FLOW_SETTLE_MS)
        self.assertEqual(calls[0], ('/fapi/v1/income', {'startTime': ms(T0) - 3600_000 - FLOW_LATE_MS + 1,
            'endTime': ms(T0) + FLOW_SETTLE_MS, 'limit': 1000, 'page': 1}))

    def test_transfer_at_the_balance_time_makes_the_cycle_unknown(self):
        with self.assertRaisesRegex(ReadError, 'live_flow_settling'):
            self.read([flow(1, T0 - timedelta(seconds=2), '-10')])

    def test_non_usdt_or_out_of_window_transfer_is_refused(self):
        self.assertEqual(self.read([flow(1, T0 - timedelta(minutes=5), '-1', asset='BNB')])[0]['records'], [])
        with self.assertRaisesRegex(ReadError, 'live_flow_binding'):
            self.read([flow(1, T0 - timedelta(hours=2), '-1')])

    def test_first_cycle_only_checks_the_settle_window(self):
        out, calls = self.read([flow(1, T0 - timedelta(seconds=8), '500')], cursor=None)
        self.assertEqual(len(out['records']), 1)  # the gate seeds it as already in the balance
        self.assertEqual(calls[0][1]['startTime'], ms(T0) - FLOW_SETTLE_MS - FLOW_LATE_MS + 1)
        with self.assertRaisesRegex(ReadError, 'live_flow_settling'):
            self.read([flow(1, T0 - timedelta(seconds=2), '500')], cursor=None)

    def test_first_read_after_a_stop_reaches_back_to_the_last_balance(self):
        # Main on 46160146: the first cycle after an upgrade or a stop must
        # cover transfers made since the last persisted balance.
        stop = ms(T0 - timedelta(hours=2))
        out, calls = self.read([flow(1, T0 - timedelta(hours=1), '1000')], cursor=None, seed=stop)
        self.assertEqual(calls[0][1]['startTime'], stop - FLOW_LATE_MS + 1)
        self.assertEqual([r['tranId'] for r in out['records']], [1])

    def test_endless_pages_are_refused(self):
        full = [flow(i, T0 - timedelta(minutes=5), '0', kind='COMMISSION') for i in range(1000)]
        with self.assertRaisesRegex(ReadError, 'live_flow_binding'):
            self.read(full, pages={page: full for page in range(1, 30)})


if __name__ == '__main__':
    unittest.main()


class RepairTool(Fixture):
    VENUE = {'equity': '771.1', 'position_margin': '0', 'pair_notionals': {}, 'observed_at': stamp(T0)}

    def run_tool(self, since_venue, records, *extra, receipt=None, source=True):
        import json
        from tools.clear_transfer_drawdown import main
        from executor.account_gate_v1 import digest
        self.add_run()
        args = ['--db', str(self.path), '--run-id', 'live-r']
        if source:
            body = {'venue': since_venue}
            path = self.path.parent / (digest(body) + '.json')
            path.write_text(json.dumps(body))
            args += ['--since-source', str(path)]
        reader = SimpleNamespace(read=lambda endpoint, params: records if params['page'] == 1 else [])
        receipt = receipt or self.path.parent / 'receipt.json'
        code = main([*args, '--receipt', str(receipt), *extra], reader_factory=lambda *a, **k: reader)
        return code, receipt

    def add_run(self):
        from executor.account_gate_v1 import encoded
        with sqlite3.connect(self.path) as c:
            if c.execute("SELECT 1 FROM runs WHERE run_id='live-r'").fetchone() is None:
                c.execute('INSERT INTO runs VALUES (?,?,?,?)', ('x', 'live-r', 'RUNNING', encoded({'account_gate_scope': dict(
                    account_policy=dynamic_policy(), signal_ttl_seconds=dynamic_policy()['signal_ttl_seconds'],
                    exchange='binance', account_id='fixture', credentials_file='k', credentials_identity='i')})))

    def dump(self):
        with sqlite3.connect(self.path) as c:
            return list(c.iterdump())

    def receipts(self):
        with sqlite3.connect(self.path.absolute().as_uri() + '?mode=ro', uri=True) as c:
            return [r[0] for r in c.execute('SELECT body FROM account_gate_repairs')]

    def test_tool_clears_on_apply_only(self):
        flows = self.latched_by_old_code(back='200')
        self.add_run()
        before = self.dump()
        self.assertEqual(self.run_tool(self.VENUE, flows)[0], 0)
        self.assertEqual(self.dump(), before)  # the dry run never writes the ledger
        code, receipt = self.run_tool(self.VENUE, flows, '--apply')
        self.assertEqual(code, 0)
        self.assertFalse(self.gate.snapshot()['account']['drawdown_halt'])
        import json
        stored, = self.receipts()
        self.assertEqual(receipt.read_text(), stored + '\n')
        body = json.loads(stored)
        self.assertEqual((body['run_id'], body['cleared'], body['applied']), ('live-r', True, True))
        self.assertLessEqual({'scope', 'since_source_sha256', 'end_source_sha256', 'income_sha256', 'operator',
                              'ledger_peak'}, set(body))

    def test_dry_run_on_an_unmigrated_ledger_creates_nothing(self):
        flows = self.latched_by_old_code(back='200')
        with sqlite3.connect(self.path) as c:
            for t in ('crossings', 'equity', 'flow_cursor', 'flows', 'peaks'):
                c.execute(f'DROP TABLE account_gate_{t}')
        self.add_run()
        before = self.dump()
        with self.assertRaisesRegex(SystemExit, 'ledger_unmigrated'):
            self.run_tool(self.VENUE, flows)
        with self.assertRaisesRegex(SystemExit, 'ledger_unmigrated'):
            self.run_tool(self.VENUE, flows, '--apply')
        self.assertEqual(self.dump(), before)

    def test_receipt_file_failure_keeps_the_receipt_in_the_ledger(self):
        flows = self.latched_by_old_code(back='200')
        missing = self.path.parent / 'missing' / 'receipt.json'
        with self.assertRaises(SystemExit):  # refused before any write
            self.run_tool(self.VENUE, flows, '--apply', receipt=missing)
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])
        blocked = self.path.parent / 'blocked'
        blocked.mkdir()  # a directory where the file should go: the write fails after the commit
        self.assertEqual(self.run_tool(self.VENUE, flows, '--apply', receipt=blocked)[0], 3)
        self.assertFalse(self.gate.snapshot()['account']['drawdown_halt'])
        stored, = self.receipts()
        before = self.dump()
        out = self.path.parent / 'export.json'
        self.assertEqual(self.run_tool(None, [], '--export-receipt', str(out), source=False)[0], 0)
        self.assertEqual(out.read_text(), stored + '\n')
        self.assertEqual(self.dump(), before)  # export changes nothing
        from tools.clear_transfer_drawdown import main
        with sqlite3.connect(self.path) as c:
            c.execute('INSERT INTO runs VALUES (?,?,?,?)', ('y', 'live-other', 'RUNNING', c.execute(
                "SELECT record FROM runs WHERE run_id='live-r'").fetchone()[0]))
        with self.assertRaisesRegex(SystemExit, 'receipt_not_found'):  # same scope, other run
            main(['--db', str(self.path), '--run-id', 'live-other', '--export-receipt', str(out)])

    def test_netting_and_observation_commit_together(self):
        from unittest.mock import patch
        self.observe('1000')
        cursor = self.gate.flow_cursor()
        with patch.object(self.gate, '_drawdown_trigger', side_effect=RuntimeError('crash')):
            with self.assertRaisesRegex(RuntimeError, 'crash'):
                self.observe('400', [flow(19, T0 + timedelta(minutes=30), '-500')], at=T0 + timedelta(hours=1))
        self.assertEqual(Decimal(self.gate.snapshot()['account']['peak_equity']), 1000)  # nothing half-applied
        self.assertEqual(self.gate.flow_cursor(), cursor)
        state = self.observe('400', [flow(19, T0 + timedelta(minutes=30), '-500')], at=T0 + timedelta(hours=2))
        self.assertEqual(Decimal(state['peak_equity']), 500)  # applied once, on retry

    def test_repair_refuses_a_latch_from_an_earlier_real_loss(self):
        # Codex counterexample: 30% trading loss latched first (peak 1000, 700), then
        # one -100 transfer to 600. No PASS can follow a latch, so whatever source or
        # number the operator brings, the latch stays.
        self.passed(T0 - timedelta(hours=1))  # open before the loss: not proof for the window
        self.observe('1000')
        self.assertTrue(self.settled('700', at=T0 + timedelta(hours=1))['drawdown_halt'])
        self.observe('700', at=T0 + timedelta(hours=3))
        args = dict(run_id='live-r', since_ms=ms(T0 + timedelta(hours=2)), since_equity='700', apply=True)
        with self.assertRaisesRegex(GateError, 'transfer_repair_no_flows'):
            self.gate.clear_transfer_drawdown(records=[], **args)
        out = [flow(20, T0 + timedelta(hours=2, minutes=30), '-100')]
        self.observe('600', at=T0 + timedelta(hours=4))
        for equity in ('700', '760'):
            with self.assertRaisesRegex(GateError, 'transfer_repair_open_unproven'):
                self.gate.clear_transfer_drawdown(records=out, **dict(args, since_equity=equity))
        venue = dict(self.VENUE, equity='760', observed_at=stamp(T0 + timedelta(hours=2)))
        with self.assertRaisesRegex(GateError, 'transfer_repair_open_unproven'):
            self.run_tool(venue, out, '--apply')
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])

    def test_repair_refuses_a_recovered_read_after_a_real_loss(self):
        # Main 7590637319: 1000 -> 700 latched by a real loss, back to 900 (still
        # latched), then 200 out to 700. The 900 read is above the line, but the old
        # latch was sticky: without a PASS after it the latch stays.
        self.observe('1000')
        self.assertTrue(self.settled('700', at=T0 + timedelta(hours=1))['drawdown_halt'])
        self.observe('900', at=T0 + timedelta(hours=2))
        self.passed(T0 + timedelta(hours=2, minutes=5), run_id='live-other')  # another run's PASS is no proof
        self.observe('700', at=T0 + timedelta(hours=4))
        out = [flow(22, T0 + timedelta(hours=3), '-200')]
        venue = dict(self.VENUE, equity='900', observed_at=stamp(T0 + timedelta(hours=2)))
        with self.assertRaisesRegex(GateError, 'transfer_repair_open_unproven'):
            self.run_tool(venue, out, '--apply')
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])

    def test_same_millisecond_transfers_are_netted(self):
        # Main 7590637319: +250 and -250 in one millisecond, net 0. Ordering them by
        # amount (-250 first) would invent a dip to 650 that explains the latch.
        self.observe('1000')
        self.observe('900', at=T0 + timedelta(hours=1))
        with self.gate.tx() as c:
            state = self.gate._state(c)
            state['drawdown_halt'] = True
            self.gate._save(c, state)
        self.passed(T0 + timedelta(hours=2))
        self.observe('900', at=T0 + timedelta(hours=4))
        same = T0 + timedelta(hours=3)
        both = [flow(23, same, '250'), flow(24, same, '-250')]
        with self.assertRaisesRegex(GateError, 'transfer_repair_not_from_transfers'):
            self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0 + timedelta(hours=1)),
                                              since_equity='900', records=both, apply=True)
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])

    def test_repair_refuses_transfers_that_do_not_explain_the_latch(self):
        flows = self.latched_by_old_code(back='200')
        small = [flow(21, T0 + timedelta(hours=20), '-10')]
        with self.assertRaisesRegex(GateError, 'transfer_repair_not_from_transfers'):
            self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0), since_equity='771.1', records=small)
        with self.assertRaisesRegex(GateError, 'transfer_repair_observation_moved'):
            self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0), since_equity='771.1', records=flows,
                                              end_source_sha256='0' * 64)

    def test_withdrawal_rescales_the_ledger_peak(self):
        # Ledger peak 900 before the window, 771.1 at the source; 271.1 out, nothing back.
        # Old code: 500 <= 720. The cleared peak is 900 x 500 / 771.1, not max(900, 500).
        out = self.latched_by_old_code(back=None, before='900')
        code, _ = self.run_tool(self.VENUE, out, '--apply')
        self.assertEqual(code, 0)
        account = self.gate.snapshot()['account']
        self.assertFalse(account['drawdown_halt'])
        peak = Decimal(900) * 500 / Decimal('771.1')
        self.assertEqual(Decimal(account['peak_equity']), peak)
        self.assertFalse(self.observe('500', at=T0 + timedelta(days=4))['drawdown_halt'])
        self.assertTrue(self.settled('466', at=T0 + timedelta(days=5))['drawdown_halt'])  # 20% of ~583.6

    def test_ledger_with_netted_flows_in_the_window_is_refused(self):
        flows = self.latched_by_old_code(back='200')
        with sqlite3.connect(self.path) as c:
            c.execute("INSERT INTO account_gate_flows VALUES(?,?,?,?,?)",
                      ('["LIVE","binance","fixture"]', '99', 'TRANSFER', ms(T0 + timedelta(hours=21)), '-1'))
        with self.assertRaisesRegex(GateError, 'transfer_repair_after_netting'):
            self.gate.clear_transfer_drawdown(run_id='live-r', since_ms=ms(T0), since_equity='771.1', records=flows)

    def test_tool_refuses_a_source_with_an_open_position(self):
        self.latched_by_old_code()
        venue = dict(self.VENUE, position_margin='5', pair_notionals={'ETH/USDT:USDT': '10'})
        with self.assertRaisesRegex(SystemExit, 'since_source_not_flat'):
            self.run_tool(venue, [])
