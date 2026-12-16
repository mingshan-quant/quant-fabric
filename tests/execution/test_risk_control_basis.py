"""The non-live entry control keeps its peak, halts and UTC day basis.

The same sweep found the engine-side EntryGuard's 20% drawdown check, the last
check before a new entry, untested: every existing case also hit the 5% day
limit first. EntryGuard is tested here against a control file written directly.
It also found the daily probe controller's drawdown halt, its latch and its
equity-basis check untested; the controller is driven here with a mock writer
that stops at order sizing.

freqtrade_supervisor.risk_control turns the native ledger into the entry
control that the bootstrap reads before every entry, on the DRYRUN/TEST paths
the account root, rotation and incident code call. A mutation sweep showed
that forgetting the prior peak, dropping a latched drawdown halt or skipping
the 5% day-loss halt failed no test. Synthetic ledgers; no engine or order.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from executor import daily_probe_ctl as D, freqtrade_bootstrap as B, freqtrade_supervisor as S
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


class EntryGuardLimits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.binding = binding()

    def allow(self, equity, day, peak):
        control = self.path / 'control.json'
        control.write_text(json.dumps(dict(package_sha256='1' * 64, run_id='one', observed_at='2026-12-01T11:59:55Z',
            valid_until='2026-12-01T12:00:10Z', reconciliation='PASS', new_entries_allowed=True,
            equity=equity, day_start_equity=day, peak_equity=peak)))
        return B.EntryGuard(self.binding, control, self.path).allow(now=NOW)

    def test_legacy_drawdown_from_peak_alone_stops_entries(self):
        # No day loss at all: only the 20% peak check can refuse.
        self.assertEqual(self.allow('400', '400', '500'), (False, 'loss_limit'))
        self.assertEqual(self.allow('400.01', '400.01', '500'), (True, 'PASS'))

    def test_legacy_day_loss_alone_stops_entries(self):
        self.assertEqual(self.allow('475', '500', '500'), (False, 'loss_limit'))
        self.assertEqual(self.allow('475.01', '500', '500'), (True, 'PASS'))

    def test_dynamic_policy_uses_only_its_own_drawdown(self):
        self.binding = binding(account_gate_scope=dict(account_policy=dict(dynamic_policy('0.10'), signal_ttl_seconds=30)))
        self.assertEqual(self.allow('460', '500', '500'), (True, 'PASS'))
        self.assertEqual(self.allow('450', '450', '500'), (False, 'loss_limit'))

    def test_nonpositive_or_nonfinite_basis_is_refused(self):
        for field in range(3):
            for bad in ('0', '-1', 'NaN', 'Infinity'):
                values = ['500', '500', '500']; values[field] = bad
                with self.subTest(field=field, value=bad):
                    self.assertEqual(self.allow(*values), (False, 'risk_basis_invalid'))


class DailyProbeLimits(unittest.TestCase):
    SLOT = '2026-11-10T00:00:00Z'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        path = Path(tmp.name).resolve()
        self.cfg = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/r40_native_daily.TEST.json').read_text())
        self.cfg['window'].update(first_date_jst='2026-11-10', last_date_jst='2026-11-16',
                                  valid_from='2026-11-10T00:00:00Z', valid_until='2026-11-17T00:00:00Z')
        self.controller = D.Controller(B.EntryGuard({}, path / 'entry_gate.json', path).db, self.cfg,
                                       execution_path='FREQTRADE_NATIVE')
        self.controller.enable(owner_confirm=True, now=D.utc('2026-11-09T23:59:00Z'), readiness=dict(
            mode='TEST', execution_path='freqtrade_native', config_sha256=self.controller.fingerprint,
            native_run_id=self.cfg['native_run_id'], receipt_id='synthetic-only',
            valid_until=self.cfg['window']['valid_until']))

    def tick(self, at, equity, day, peak):
        now = D.utc(at)
        snapshot = dict(execution_path='FREQTRADE_NATIVE', mode='TEST', pair=self.cfg['pair'],
                        run_id=self.cfg['native_run_id'], writer_id=self.cfg['writer_id'],
                        account_id=self.cfg['account_id'], observed_at=at, orders={}, position_amount='0',
                        pending_entry=False, reconciled=True, market_ready=True, kill_switch=False,
                        equity=equity, day_start_equity=day, peak_equity=peak, risk_day_utc=at[:10], quote_at=at)
        writer = Mock(requires_account_permit=False)
        writer.observe.return_value = snapshot
        # Passing every risk check reaches order sizing; stop there.
        writer.minimum_order.side_effect = D.Blocked('reached_order_sizing')
        return self.controller.tick(writer, now=now)['reason']

    def test_drawdown_from_peak_alone_halts(self):
        self.assertEqual(self.tick('2026-11-10T00:00:01Z', '400', '400', '500'), 'risk_new_entries_halted')

    def test_drawdown_halt_latches_after_equity_recovers(self):
        self.tick('2026-11-10T00:00:01Z', '400', '400', '500')
        self.assertEqual(self.tick('2026-11-11T00:00:01Z', '500', '500', '500'), 'risk_new_entries_halted')

    def test_below_the_limit_reaches_order_sizing(self):
        self.assertEqual(self.tick('2026-11-10T00:00:01Z', '400.01', '400.01', '500'), 'reached_order_sizing')

    def test_day_loss_halts_for_its_day_only(self):
        self.assertEqual(self.tick('2026-11-10T00:00:01Z', '475', '500', '500'), 'risk_new_entries_halted')
        self.assertEqual(self.tick('2026-11-11T00:00:01Z', '475', '475', '500'), 'reached_order_sizing')

    def test_nonpositive_basis_is_refused(self):
        for field in range(3):
            values = ['500', '500', '500']; values[field] = '0'
            with self.subTest(field=field):
                self.setUp()
                self.assertEqual(self.tick('2026-11-10T00:00:01Z', *values), 'invalid_equity_basis')


if __name__ == '__main__':
    unittest.main()
