"""Freqtrade protections replayed over frozen trades, checked against upstream's classes."""
from datetime import UTC, datetime
import importlib.util
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
spec = importlib.util.spec_from_file_location('protection_replay', ROOT / 'tools/protection_replay.py')
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
H = 3_600_000


def trade(pair, hour, hours=1, ret=0.01, reason='roi'):
    return dict(pair=pair, entry_ms=hour * H, exit_ms=(hour + hours) * H, ret=ret, exit_reason=reason)


class Replay(unittest.TestCase):
    def test_cooldown_refuses_the_next_entry_on_the_same_pair_only(self):
        rows = [trade('A', 0), trade('A', 1), trade('B', 1), trade('A', 3)]
        # A closes at 1h, lock to 1h+60m = 2h, rounded up to the next candle: 3h.
        out = P.replay(rows, [dict(method='CooldownPeriod', stop_duration=60)])
        self.assertEqual(out['refused'], 1)
        self.assertEqual(out['refused_by_method'], {'CooldownPeriod': dict(refused=1, refused_sum_ret=0.01)})
        self.assertEqual(out['after']['trades'], 3)

    def test_stoploss_guard_locks_everything_after_the_limit_of_stop_outs(self):
        rows = [trade('A', 0, ret=-0.03, reason='stop_loss'), trade('B', 1, ret=-0.02, reason='trailing_stop_loss'),
                trade('C', 3, ret=0.05), trade('D', 9, ret=0.04)]
        specs = [dict(method='StoplossGuard', lookback_period=600, trade_limit=2, stop_duration=180)]
        out = P.replay(rows, specs)
        # Second stop-out closes at 2h: all pairs locked until 2h+3h=5h, rounded to 6h.
        self.assertEqual(out['refused'], 1)
        self.assertAlmostEqual(out['refused_sum_ret'], 0.05)
        self.assertAlmostEqual(out['sum_ret_change'], -0.05)
        self.assertEqual(out['locks_raised'], {'StoplossGuard': 2})  # pair B and global
        only = P.replay(rows, [dict(specs[0], only_per_pair=True)])
        self.assertEqual(only['refused'], 0)

    def test_zero_profit_and_non_stop_exits_do_not_count(self):
        rows = [trade('A', 0, ret=0.0, reason='stop_loss'), trade('A', 1, ret=-0.02, reason='exit_signal'),
                trade('A', 3)]
        out = P.replay(rows, [dict(method='StoplossGuard', lookback_period=600, trade_limit=1)])
        self.assertEqual(out['refused'], 0)

    def test_max_drawdown_uses_the_running_sum_with_a_high_floored_at_zero(self):
        self.assertAlmostEqual(P._drawdown([-0.05, 0.02, -0.04]), 0.07)
        self.assertAlmostEqual(P._drawdown([0.10, -0.03, 0.01, -0.05]), 0.07)
        rows = [trade('A', 0, ret=-0.05), trade('B', 1, ret=-0.04), trade('C', 2, ret=0.2), trade('D', 30, ret=0.1)]
        out = P.replay(rows, [dict(method='MaxDrawdown', lookback_period=1440, trade_limit=2,
                                   max_allowed_drawdown=0.08, stop_duration=600)])
        self.assertEqual(out['refused'], 1)
        self.assertEqual(out['refused_by_method']['MaxDrawdown']['refused'], 1)

    def test_low_profit_pairs_and_candle_units(self):
        rows = [trade('A', 0, ret=-0.01), trade('A', 2), trade('A', 4)]
        spec = dict(method='LowProfitPairs', lookback_period_candles=6, trade_limit=1, stop_duration_candles=2)
        out = P.replay(rows, [spec], timeframe_minutes=60)
        # Close at 1h, lock to 3h rounded to 4h: entry at 2h refused, 4h allowed.
        self.assertEqual(out['refused'], 1)
        self.assertEqual(out['after']['trades'], 2)

    def test_refuses_what_it_cannot_replay(self):
        rows = [trade('A', 0)]
        for bad in (dict(method='Unknown'), dict(method='MaxDrawdown', calculation_mode='equity'),
                    dict(method='CooldownPeriod', unlock_at='08:00'),
                    dict(method='StoplossGuard', only_per_side=True)):
            with self.assertRaises(P.ReplayError):
                P.replay(rows, [bad])
        with self.assertRaises(P.ReplayError):
            P.replay([trade('A', 0), trade('A', 0)], [])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp, 't.json'), Path(tmp, 'p.json')
            a.write_text(json.dumps([trade('A', 0), trade('A', 1)]))
            b.write_text(json.dumps([dict(method='CooldownPeriod', stop_duration=60)]))
            out = subprocess.run([sys.executable, str(ROOT / 'tools/protection_replay.py'), str(a), str(b)],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)['refused'], 1)


class MatchesUpstream(unittest.TestCase):
    """Each lock the replay raises equals what freqtrade's own protection returns."""

    def setUp(self):
        try:
            from freqtrade.enums import ExitType
            from freqtrade.plugins.protections import cooldown_period, low_profit_pairs, \
                max_drawdown_protection, stoploss_guard
        except ImportError:
            self.skipTest('freqtrade not installed')
        self.ExitType = ExitType
        self.modules = dict(CooldownPeriod=(cooldown_period, 'CooldownPeriod'),
                            StoplossGuard=(stoploss_guard, 'StoplossGuard'),
                            LowProfitPairs=(low_profit_pairs, 'LowProfitPairs'),
                            MaxDrawdown=(max_drawdown_protection, 'MaxDrawdown'))

    def test_stop_exit_names_match_upstream(self):
        E = self.ExitType
        self.assertEqual(P.STOP_EXITS, {E.STOP_LOSS.value, E.TRAILING_STOP_LOSS.value,
                                        E.STOPLOSS_ON_EXCHANGE.value, E.LIQUIDATION.value})

    def test_random_histories(self):
        rng = random.Random(11)
        specs = [dict(method='CooldownPeriod', stop_duration=90),
                 dict(method='StoplossGuard', lookback_period=720, trade_limit=2, stop_duration=240),
                 dict(method='StoplossGuard', lookback_period=720, trade_limit=2, only_per_pair=True,
                      required_profit=-0.01),
                 dict(method='LowProfitPairs', lookback_period=1440, trade_limit=2, required_profit=0.0),
                 dict(method='MaxDrawdown', lookback_period=1440, trade_limit=3, max_allowed_drawdown=0.04,
                      stop_duration=300)]
        checked = 0
        for _ in range(40):
            closed = []
            for k in range(rng.randint(1, 12)):
                exit_ms = rng.randint(0, 48) * 30 * 60_000 + rng.choice((0, 1))
                closed.append(dict(pair=rng.choice('ABC'), exit=exit_ms, entry=exit_ms - H,
                                   ret=rng.choice((0.0, rng.uniform(-0.05, 0.04))),
                                   reason=rng.choice(('stop_loss', 'roi', 'trailing_stop_loss', 'exit_signal'))))
            now_trade = max(closed, key=lambda t: t['exit'])
            now, pair = now_trade['exit'], now_trade['pair']
            for spec in specs:
                ours = sorted(P._evaluate(P._protections([spec], 60)[0], closed, pair, now))
                self.assertEqual(ours, self.upstream(spec, closed, pair, now), spec)
                checked += 1
        self.assertEqual(checked, 200)

    def upstream(self, spec, closed, pair, now_ms):
        module, name = self.modules[spec['method']]
        def stamp(ms):
            return datetime.fromtimestamp(ms / 1000, UTC)
        fakes = [SimpleNamespace(pair=t['pair'], close_date=stamp(t['exit']), close_date_utc=stamp(t['exit']),
                                 close_profit=t['ret'], close_profit_abs=t['ret'], exit_reason=t['reason'],
                                 trade_direction='long') for t in closed]
        def proxy(pair=None, is_open=None, close_date=None, **_):
            return [f for f in fakes if (pair is None or f.pair == pair)
                    and (close_date is None or f.close_date > close_date)]
        protection = getattr(module, name)({'timeframe': '1h'}, {k: v for k, v in spec.items() if k != 'method'})
        locks = []
        with patch.object(module.Trade, 'get_trades_proxy', staticmethod(proxy)):
            now = stamp(now_ms)
            if protection.has_local_stop:
                hit = protection.stop_per_pair(pair, now, 'long', 1000.0)
                if hit and hit.lock:
                    locks.append((pair, int(hit.until.timestamp() * 1000)))
            if protection.has_global_stop:
                hit = protection.global_stop(now, 'long', 1000.0)
                if hit and hit.lock:
                    locks.append(('*', int(hit.until.timestamp() * 1000)))
        return sorted(locks)


if __name__ == '__main__':
    unittest.main()
