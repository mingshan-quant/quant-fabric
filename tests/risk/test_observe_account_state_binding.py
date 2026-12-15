"""Binding tests for how AccountGate.observe_account records a valid observation.

The flow cursor and wallet clock are checked first; a balance is dated at the
wallet's clock only while the account is flat; observations never go back
in time or change at the same instant; the day basis resets only on a new
UTC day; the peak only rises; and the day-loss halt is a legacy-only rule.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import AccountGate, GateError, stamp  # noqa: E402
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

    def observation(self, equity, *, margin='0', notionals=None):
        value = dict(environment=self.mode, exchange='binance', account_id='acct',
                     source_kind='OWNER_ACCOUNT_ALL_WRITERS' if self.mode == 'LIVE' else 'SIMULATOR_ALL_RUNS',
                     source_sha256='c' * 64, observed_at=stamp(self.now), equity=equity, position_margin=margin,
                     pair_notionals={} if notionals is None else notionals, unknown_orders=0, reconciled=True,
                     execution_version='v1')
        if self.dynamic:
            value.update(available_balance=equity, reflected_client_order_ids=[])
        return value

    def observe(self, equity, *, at=None, flows=True, asset_ms=None, cursor=None, **kw):
        self.now = at or self.now
        if cursor is None and flows and self.mode == 'LIVE':
            cursor = {'records': [], 'through_ms': ms(self.now) - 5000}
            if asset_ms is not None:
                cursor['asset_ms'] = asset_ms
        return self.gate.observe_account(self.observation(equity, **kw), flows=cursor)

    def rows(self, sql):
        with sqlite3.connect(self.path) as c:
            return c.execute(sql).fetchall()

    def state(self):
        with self.gate.tx() as c:
            return self.gate._state(c)


class FlowCursorInput(Base):
    def test_cursor_must_be_a_dict_with_records_and_through(self):
        good = {'records': [], 'through_ms': ms(T0) - 5000}
        cases = {'list': [good], 'no_records': {'through_ms': good['through_ms']}, 'no_through': {'records': []}}
        for name, cursor in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(GateError) as caught:
                    self.observe('800', cursor=cursor)
                self.assertEqual(str(caught.exception), 'external_flow_cursor')
        self.observe('800', cursor=dict(good, extra=1))

    def test_wallet_clock_must_be_a_positive_int(self):
        for value in (0, -1, True, '5', 1.0):
            with self.subTest(value=value):
                with self.assertRaises(GateError) as caught:
                    self.observe('800', asset_ms=value)
                self.assertEqual(str(caught.exception), 'asset_clock')
        self.assertIsNone(self.state()['observation'])
        self.observe('800', asset_ms=1)


class BalanceDating(Base):
    def test_flat_balance_uses_earlier_wallet_clock(self):
        wallet = ms(T0) - 60_000
        self.observe('800', asset_ms=wallet)
        self.assertEqual(self.rows('SELECT at_ms,pos_ms FROM account_gate_equity'), [(ms(T0), wallet)])
        self.assertEqual(self.rows('SELECT pos_ms FROM account_gate_peaks'), [(wallet,)])
        self.assertEqual(self.rows('SELECT peak_ms,day_ms FROM account_gate_flow_cursor'), [(wallet, wallet)])

    def test_wallet_clock_after_read_time_uses_read_time(self):
        self.observe('800', asset_ms=ms(T0) + 60_000)
        self.assertEqual(self.rows('SELECT pos_ms FROM account_gate_equity'), [(ms(T0),)])

    def test_open_exposure_or_no_wallet_clock_keeps_read_time(self):
        cases = {'margin': dict(margin='1'), 'notional': dict(notionals={'ETH/USDT:USDT': '5'}),
                 'no_clock': dict(asset_ms=None)}
        for name, kw in cases.items():
            with self.subTest(name=name):
                self.setUp()
                kw = dict({'asset_ms': ms(T0) - 60_000}, **kw)
                self.observe('800', **kw)
                self.assertEqual(self.rows('SELECT pos_ms FROM account_gate_equity'), [(None,)])
                self.assertEqual(self.rows('SELECT peak_ms,day_ms FROM account_gate_flow_cursor'),
                                 [(ms(T0), ms(T0))])

    def test_flat_with_zero_notional_entry_uses_wallet_clock(self):
        wallet = ms(T0) - 60_000
        self.observe('800', asset_ms=wallet, notionals={'ETH/USDT:USDT': '0'})
        self.assertEqual(self.rows('SELECT pos_ms FROM account_gate_equity'), [(wallet,)])


class Ordering(Base):
    def test_older_observation_rejected(self):
        self.observe('800')
        before = self.state()
        with self.assertRaises(GateError) as caught:
            self.observe('700', at=T0 - timedelta(seconds=1), flows=False)
        self.assertEqual(str(caught.exception), 'out_of_order_account_observation')
        self.assertEqual(self.state(), before)

    def test_same_instant_must_be_identical(self):
        self.observe('800')
        again = self.observe('800', flows=False)
        self.assertEqual(again['observation']['equity'], '800')
        self.assertEqual(len(self.rows('SELECT * FROM account_gate_equity')), 1)
        with self.assertRaises(GateError) as caught:
            self.observe('801', flows=False)
        self.assertEqual(str(caught.exception), 'conflicting_account_observation')


class DayAndPeak(Base):
    def test_day_basis_resets_only_on_new_utc_day(self):
        self.observe('800')
        self.observe('790', at=T0 + timedelta(hours=1))
        self.assertEqual(self.state()['day_start_equity'], '800')
        day2 = T0.replace(hour=0) + timedelta(days=1)
        self.observe('780', at=day2)
        state = self.state()
        self.assertEqual((state['risk_day'], state['day_start_equity']), ('2026-12-16', '780'))
        self.assertEqual(self.rows('SELECT day_ms FROM account_gate_flow_cursor'), [(ms(day2),)])

    def test_peak_only_rises_and_records_each_candidate(self):
        self.observe('800')
        self.observe('900', at=T0 + timedelta(minutes=1))
        self.observe('850', at=T0 + timedelta(minutes=2))
        self.assertEqual(self.state()['peak_equity'], '900')
        self.assertEqual(self.rows('SELECT peak_ms FROM account_gate_flow_cursor'), [(ms(T0 + timedelta(minutes=1)),)])
        self.assertEqual([v for (v,) in self.rows('SELECT value FROM account_gate_peaks ORDER BY at_ms')],
                         ['800', '900', '850'])

    def test_dynamic_day_loss_is_not_an_entry_rule(self):
        self.observe('800')
        result = self.observe('700', at=T0 + timedelta(minutes=1))
        self.assertFalse(result['day_halt'])
        self.assertFalse(result['drawdown_halt'])
        self.assertFalse(result['drawdown_pending'])


class DynamicTest(Base):
    mode = 'TEST'
    dynamic = True

    def test_drawdown_latch_survives_a_rebound(self):
        self.observe('800')
        self.assertTrue(self.observe('600', at=T0 + timedelta(minutes=1))['drawdown_halt'])
        self.assertTrue(self.observe('800', at=T0 + timedelta(minutes=2))['drawdown_halt'])


class LegacyTest(Base):
    mode = 'TEST'
    dynamic = False

    def test_first_peak_is_the_capital_cap(self):
        result = self.observe('450')
        self.assertEqual(result['peak_equity'], '500')
        self.assertEqual(result['day_start_equity'], '450')
        self.assertFalse(result['drawdown_halt'])

    def test_day_loss_halts_at_the_daily_fraction(self):
        self.observe('450')
        self.assertFalse(self.observe('428', at=T0 + timedelta(minutes=1))['day_halt'])
        # 450 - 450 * 0.05 = 427.5: the edge itself halts.
        self.assertTrue(self.observe('427.5', at=T0 + timedelta(minutes=2))['day_halt'])
        self.assertTrue(self.observe('440', at=T0 + timedelta(minutes=3))['day_halt'])

    def test_drawdown_from_capital_peak_latches(self):
        self.observe('450')
        self.assertTrue(self.observe('400', at=T0 + timedelta(minutes=1))['drawdown_halt'])
        self.assertTrue(self.observe('480', at=T0 + timedelta(minutes=2))['drawdown_halt'])


class LegacyLive(Base):
    mode = 'LIVE'
    dynamic = False

    def test_day_loss_base_is_capped_by_capital(self):
        self.observe('1000')
        # Base min(1000, 500) * 0.05 = 25 below the 1000 day start.
        self.assertFalse(self.observe('976', at=T0 + timedelta(minutes=1))['day_halt'])
        self.assertTrue(self.observe('975', at=T0 + timedelta(minutes=2))['day_halt'])


if __name__ == '__main__':
    unittest.main()
