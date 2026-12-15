"""Binding tests for AccountGate's drawdown trigger, crossing ledger and unbound peak.

Before the flow cursor exists a crossing latches at once. With the cursor, a
crossing only closes new entries, is kept with the peak it was measured
against, survives a rebound, and latches once the ledger is FLOW_LATE_MS past
it (inclusive). A worst-case unbound peak keeps entries closed until equity
clears its line, and never latches by itself. The legacy capital cap only
applies to the LIVE drawdown base.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sqlite3
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import FLOW_LATE_MS, AccountGate, stamp  # noqa: E402
from executor.position_policy import LEGACY_POLICY, dynamic_policy  # noqa: E402

T0 = datetime(2026, 12, 15, 3, 0, tzinfo=timezone.utc)


def ms(t):
    return int(t.timestamp() * 1000)


class Base(unittest.TestCase):
    mode = 'LIVE'
    dynamic = True

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        self.now = T0
        self.gate = AccountGate(self.path, environment=self.mode, exchange='binance', account_id='acct',
                                policy=dynamic_policy() if self.dynamic else dict(LEGACY_POLICY),
                                clock=lambda: self.now)

    def observe(self, equity, *, at=None, through=None, flows=True):
        self.now = at or self.now
        value = dict(environment=self.mode, exchange='binance', account_id='acct',
                     source_kind='OWNER_ACCOUNT_ALL_WRITERS' if self.mode == 'LIVE' else 'SIMULATOR_ALL_RUNS',
                     source_sha256='c' * 64, observed_at=stamp(self.now), equity=equity, position_margin='0',
                     pair_notionals={}, unknown_orders=0, reconciled=True, execution_version='v1')
        if self.dynamic:
            value.update(available_balance=equity, reflected_client_order_ids=[])
        cursor = None
        if flows and self.mode == 'LIVE':
            cursor = {'records': [], 'through_ms': ms(self.now) - 5000 if through is None else through}
        return self.gate.observe_account(value, flows=cursor)

    def rows(self, sql):
        with sqlite3.connect(self.path) as c:
            return c.execute(sql).fetchall()


class WithoutCursor(Base):
    def test_first_live_cycles_without_cursor_latch_at_once(self):
        self.observe('1000', flows=False)
        self.assertFalse(self.observe('801', at=T0 + timedelta(minutes=1), flows=False)['drawdown_halt'])
        result = self.observe('800', at=T0 + timedelta(minutes=2), flows=False)
        self.assertTrue(result['drawdown_halt'])
        self.assertFalse(result['drawdown_pending'])


class WithCursor(Base):
    def crossing(self):
        self.observe('1000')
        self.peak_ms = ms(T0)
        self.cross_at = T0 + timedelta(minutes=1)
        return self.observe('800', at=self.cross_at)

    def test_crossing_closes_entries_and_is_recorded_with_its_peak(self):
        result = self.crossing()
        self.assertFalse(result['drawdown_halt'])
        self.assertTrue(result['drawdown_pending'])
        (at, equity, peak, peak_ms, candidates, explained), = self.rows(
            'SELECT at_ms,equity,peak,peak_ms,candidates,explained FROM account_gate_crossings')
        self.assertEqual((at, equity, peak, peak_ms, explained), (ms(self.cross_at), '800', '1000', self.peak_ms, 0))
        self.assertEqual(json.loads(candidates), [[ms(T0), '1000', 0], [ms(self.cross_at), '800', 0]])

    def test_no_crossing_above_the_line(self):
        self.observe('1000')
        result = self.observe('801', at=T0 + timedelta(minutes=1))
        self.assertFalse(result['drawdown_pending'])
        self.assertEqual(self.rows('SELECT * FROM account_gate_crossings'), [])

    def test_rebound_does_not_clear_a_crossing(self):
        self.crossing()
        result = self.observe('1000', at=self.cross_at + timedelta(minutes=1))
        self.assertTrue(result['drawdown_pending'])
        self.assertFalse(result['drawdown_halt'])

    def test_latches_once_ledger_covers_crossing_by_late_window(self):
        self.crossing()
        first = ms(self.cross_at)
        before = self.observe('1000', at=self.cross_at + timedelta(minutes=5), through=first + FLOW_LATE_MS - 1)
        self.assertFalse(before['drawdown_halt'])
        self.assertTrue(before['drawdown_pending'])
        edge = self.observe('1000', at=self.cross_at + timedelta(minutes=6), through=first + FLOW_LATE_MS)
        self.assertTrue(edge['drawdown_halt'])
        self.assertFalse(edge['drawdown_pending'])
        self.assertEqual(self.rows('SELECT * FROM account_gate_crossings'), [])
        self.assertTrue(self.observe('1000', at=self.cross_at + timedelta(minutes=7),
                                     through=first + FLOW_LATE_MS)['drawdown_halt'])


class UnboundPeak(Base):
    def hold(self, peak):
        with sqlite3.connect(self.path) as c:
            c.execute('UPDATE account_gate_flow_cursor SET unbound_peak=?,unbound_ms=?', (peak, ms(T0)))

    def test_unbound_peak_blocks_until_equity_clears_its_line(self):
        self.observe('1000')
        self.hold('1100')
        # 1100 - 1100 * 0.2 = 880: at the line it is still a hit.
        held = self.observe('880', at=T0 + timedelta(minutes=1))
        self.assertTrue(held['drawdown_pending'])
        self.assertFalse(held['drawdown_halt'])
        self.assertEqual(self.rows('SELECT unbound_peak FROM account_gate_flow_cursor'), [('1100',)])
        cleared = self.observe('881', at=T0 + timedelta(minutes=2))
        self.assertFalse(cleared['drawdown_pending'])
        self.assertEqual(self.rows('SELECT unbound_peak,unbound_ms FROM account_gate_flow_cursor'), [(None, None)])

    def test_unbound_peak_never_latches_by_itself(self):
        self.observe('1000')
        self.hold('1100')
        late = self.observe('850', at=T0 + timedelta(minutes=30), through=ms(T0) + 10 * FLOW_LATE_MS)
        self.assertTrue(late['drawdown_pending'])
        self.assertFalse(late['drawdown_halt'])


class LegacyLive(Base):
    dynamic = False

    def test_drawdown_base_is_capped_by_capital(self):
        self.observe('1000', flows=False)
        # min(1000, 500) * 0.2 = 100 below the 1000 peak.
        self.assertFalse(self.observe('901', at=T0 + timedelta(minutes=1), flows=False)['drawdown_halt'])
        self.assertTrue(self.observe('900', at=T0 + timedelta(minutes=2), flows=False)['drawdown_halt'])


class LegacyTest(Base):
    mode = 'TEST'
    dynamic = False

    def test_test_mode_has_no_crossing_ledger_and_uses_plain_peak(self):
        self.observe('500')
        result = self.observe('401', at=T0 + timedelta(minutes=1))
        self.assertFalse(result['drawdown_halt'])
        self.assertFalse(result['drawdown_pending'])
        self.assertTrue(self.observe('400', at=T0 + timedelta(minutes=2))['drawdown_halt'])


class DynamicTest(Base):
    mode = 'TEST'

    def test_dynamic_test_mode_uses_uncapped_peak(self):
        self.observe('1000')
        self.assertFalse(self.observe('801', at=T0 + timedelta(minutes=1))['drawdown_halt'])
        self.assertTrue(self.observe('800', at=T0 + timedelta(minutes=2))['drawdown_halt'])


if __name__ == '__main__':
    unittest.main()
