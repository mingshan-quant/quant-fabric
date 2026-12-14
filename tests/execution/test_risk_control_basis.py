"""The non-live entry control keeps its peak, halts and UTC day basis.

freqtrade_supervisor.risk_control turns the native ledger into the entry
control that the bootstrap reads before every entry, on the DRYRUN/TEST paths
the account root, rotation and incident code call. A mutation sweep showed
that forgetting the prior peak, dropping a latched drawdown halt or skipping
the 5% day-loss halt failed no test. Synthetic ledgers; no engine or order.
"""
from datetime import datetime, timezone
import unittest

from executor import freqtrade_supervisor as S
from executor.position_policy import dynamic_policy

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
TODAY, YESTERDAY = '2026-12-01', '2026-11-30'
PAIR = 'BNB/USDT:USDT'


def binding(**changes):
    body = dict(package_sha256='1' * 64, run_id='one', mode='DRYRUN', expires_at='2026-12-02T00:00:00Z',
                leverage_max=3, pairs=[PAIR])
    body.update(changes)
    return body


def ledger(realized):
    """Seed 500 plus one closed trade: equity is 500 + realized."""
    return dict(trades=[dict(id=1, pair=PAIR, is_open=False, leverage=1, close_profit_abs=realized)],
                orders=[], snapshot_sha256='2' * 64)


def prior(day=TODAY, start='500', peak='500', day_halt=False, drawdown_halt=False):
    return dict(risk_date=day, day_start_equity=start, peak_equity=peak, day_halt=day_halt,
                drawdown_halt=drawdown_halt)


def control(realized, previous=None, **changes):
    # A fresh independent mark for the bound pair; the closed trade does not use it.
    quotes = {PAIR: dict(mark='600', observed_at='2026-12-01T12:00:00Z')}
    return S.risk_control(ledger(realized), quotes, binding(**changes), previous, now=NOW)


class Peak(unittest.TestCase):
    def test_drawdown_is_measured_from_the_remembered_peak(self):
        # 20% below a 540 peak is 432; the day basis (440) is not touched by 5%.
        value = control('-68', prior(start='440', peak='540'))
        self.assertEqual(value['peak_equity'], '540')
        self.assertTrue(value['drawdown_halt'])
        self.assertFalse(value['day_halt'])
        self.assertFalse(value['new_entries_allowed'])
        above = control('-67.99', prior(start='440', peak='540'))
        self.assertFalse(above['drawdown_halt'])
        self.assertTrue(above['new_entries_allowed'])

    def test_peak_carries_across_the_utc_day_and_only_rises(self):
        value = control('-68', prior(YESTERDAY, start='540', peak='540'))
        self.assertEqual((value['peak_equity'], value['day_start_equity']), ('540', '432'))
        self.assertTrue(value['drawdown_halt'])
        self.assertEqual(control('60', prior(peak='540'))['peak_equity'], '560')

    def test_without_history_the_seed_is_the_peak(self):
        value = control('-100')
        self.assertEqual((value['peak_equity'], value['equity']), ('500', '400'))
        self.assertTrue(value['drawdown_halt'])


class Latch(unittest.TestCase):
    def test_drawdown_halt_stays_after_equity_recovers(self):
        for day in (TODAY, YESTERDAY):
            with self.subTest(day=day):
                value = control('0', prior(day, drawdown_halt=True))
                self.assertTrue(value['drawdown_halt'])
                self.assertFalse(value['new_entries_allowed'])

    def test_day_halt_stays_for_its_utc_day_only(self):
        self.assertTrue(control('0', prior(day_halt=True))['day_halt'])
        self.assertFalse(control('0', prior(YESTERDAY, day_halt=True))['day_halt'])


class DayLoss(unittest.TestCase):
    def test_legacy_halts_at_five_percent_below_the_day_start(self):
        # 5% below 520 is 494; the 520 peak is not at 20%.
        hit = control('-6', prior(start='520', peak='520'))
        self.assertTrue(hit['day_halt'])
        self.assertFalse(hit['drawdown_halt'])
        self.assertFalse(hit['new_entries_allowed'])
        self.assertFalse(control('-5.99', prior(start='520', peak='520'))['day_halt'])

    def test_a_new_utc_day_starts_from_current_equity(self):
        value = control('-6', prior(YESTERDAY, start='520', peak='520'))
        self.assertEqual(value['day_start_equity'], '494')
        self.assertFalse(value['day_halt'])
        self.assertTrue(value['new_entries_allowed'])

    def test_dynamic_policy_has_no_day_halt_but_keeps_its_own_drawdown(self):
        scope = dict(account_policy=dict(dynamic_policy('0.10'), signal_ttl_seconds=30), simulation_wallet='1000')
        loss = control('-60', prior(start='1000', peak='1000'), account_gate_scope=scope)
        self.assertFalse(loss['day_halt'])
        self.assertFalse(loss['drawdown_halt'])
        self.assertTrue(loss['new_entries_allowed'])
        self.assertTrue(control('-100', prior(start='1000', peak='1000'), account_gate_scope=scope)['drawdown_halt'])


class Expiry(unittest.TestCase):
    def test_an_expired_binding_allows_no_entry(self):
        self.assertFalse(control('0', expires_at='2026-12-01T12:00:00Z')['new_entries_allowed'])
        self.assertTrue(control('0', expires_at='2026-12-01T12:00:01Z')['new_entries_allowed'])


if __name__ == '__main__':
    unittest.main()
