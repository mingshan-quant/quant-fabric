"""Independent original-Main AST checks. Synthetic data; SDK dependencies stubbed.

Actual functions: closed_panel_rows, ClosedPanelWitness, RuleDataProvider,
closed_panel_snapshot, LiveRuleEvaluator._signals; actual candidate callbacks.
SDK lifecycle/loading/signal accessors and base constructor are explicit stubs.
No order client, official SDK integration, costs, or economic qualification.
"""
from __future__ import annotations

import argparse
import ast
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import importlib.util
import json
import logging
from math import isfinite
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source-root', type=Path, required=True,
                    help='Frozen Main d4701e2e439a9a8b24881d6cf568c3e8f637477b checkout')
parser.add_argument('--candidate-root', type=Path, required=True,
                    help='Current PR checkout containing tools and producer')
parser.add_argument('--baseline-root', type=Path, required=True,
                    help='Frozen 6ab934df39028bfb2ade63330502bc2eac70c5d4 checkout')
parser.add_argument('--official-root', type=Path, required=True,
                    help='Freqtrade 2026.11 checkout, or extracted interface.py directory')
args, unittest_args = parser.parse_known_args()
sys.argv = [sys.argv[0], *unittest_args]
SOURCE = args.source_root.resolve() / 'executor/account_native_ordinary.py'
CANDIDATE = args.candidate_root.resolve()
BASELINE = args.baseline_root.resolve()
OFFICIAL = args.official_root.resolve() / 'freqtrade/strategy/interface.py'
if not OFFICIAL.is_file():
    OFFICIAL = args.official_root.resolve() / 'interface.py'
sys.path[:0] = [str(CANDIDATE / 'tools'), str(BASELINE / 'tools'),
               str(CANDIDATE), str(BASELINE)]
from tools import expression_panel as E

H = E.HOUR_MS


def need(value, message):
    if not value:
        raise ValueError(message)


def h(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def main_functions():
    wanted = {'closed_panel_rows', 'ClosedPanelWitness', 'RuleDataProvider', 'closed_panel_snapshot'}
    tree = ast.parse(SOURCE.read_text())
    nodes = [node for node in tree.body if getattr(node, 'name', None) in wanted]
    owner = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'LiveRuleEvaluator')
    nodes += [next(node for node in owner.body if getattr(node, 'name', None) == '_signals')]
    scope = dict(Decimal=Decimal, isfinite=isfinite, need=need, json=json,
                 TemporaryDirectory=TemporaryDirectory, Path=Path, h=h)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), 'exec'), scope)
    return SimpleNamespace(**scope)


M = main_functions()


class SDKStub:
    def __init__(self, config):
        self.config = config

    def ft_bot_start(self):
        pass

    def bot_loop_start(self, current_time):
        pass

    def analyze(self, pairs):
        for pair in pairs:
            frame = self.dp.ohlcv(pair)
            metadata = {'pair': pair}
            frame = self.populate_indicators(frame, metadata)
            frame = self.populate_entry_trend(frame, metadata)
            frame = self.populate_exit_trend(frame, metadata)
            self.dp._set_cached_df(pair, '1h', frame, 'futures')

    def get_latest_candle(self, pair, timeframe, frame):
        return frame.iloc[-1], frame.iloc[-1]['date']

    def get_entry_signal(self, pair, timeframe, frame):
        row = frame.iloc[-1]
        direction = 'long' if row.enter_long else 'short' if row.enter_short else None
        return (SimpleNamespace(value=direction) if direction else None), None

    def get_exit_signal(self, pair, timeframe, frame, is_short):
        return False, bool(frame.iloc[-1]['exit_short' if is_short else 'exit_long']), None


F, FS, FE, FR = [ModuleType(name) for name in
                 ('freqtrade', 'freqtrade.strategy', 'freqtrade.enums', 'freqtrade.resolvers')]
FS.IStrategy = SDKStub
FE.RunMode = SimpleNamespace(LIVE='live')
module_spec = importlib.util.spec_from_file_location('review_expression_strategy', CANDIDATE / 'producer/expression_panel_strategy.py')
S = importlib.util.module_from_spec(module_spec)
with patch.dict(sys.modules, {'freqtrade': F, 'freqtrade.strategy': FS, module_spec.name: S}):
    module_spec.loader.exec_module(S)


class Fixture:
    def __init__(self, n=30, rows=337):
        rng = np.random.default_rng(20261203)
        self.ms = int(pd.Timestamp('2024-01-03T07:00:00Z').timestamp()*1000) + np.arange(rows)*H
        self.boundary = int(self.ms[-1] + H)
        self.pairs = tuple(f'P{j:02}/USDT:USDT' for j in range(n))
        self.raw, self.native, self.complete = {}, {}, {}
        for j, pair in enumerate(self.pairs):
            close = (30+j)*np.exp(np.cumsum(rng.normal(.0001*(j-15), .001, rows)))
            volume = 30+rng.random(rows)*10
            count = rng.integers(100+j, 200+10*j, rows)
            quote = close*volume*(1+rng.random(rows)*.01)
            taker = quote*(.2+.6*rng.random(rows))
            native = [[int(at), float(c), float(c*1.01), float(c*.99), float(c), float(v)]
                      for at, c, v in zip(self.ms, close, volume)]
            raw = [[row[0], *map(str, row[1:]), row[0]+H-1, str(q), int(k), '0', str(t)]
                   for row, q, k, t in zip(native, quote, count, taker)]
            frame = pd.DataFrame(native, columns=('date', 'open', 'high', 'low', 'close', 'volume'))
            frame['date'] = pd.to_datetime(frame.date, unit='ms', utc=True)
            frame['quote_volume'], frame['count'], frame['taker_quote'] = quote, count, taker
            self.raw[pair], self.native[pair], self.complete[pair] = raw, native, frame
        self.frames = {p: f.iloc[:, :6].copy() for p, f in self.complete.items()}
        self.market = SimpleNamespace(frames=self.frames, timeframe='1h', candle_type='futures', rows=rows)
        self.panel = {p: M.closed_panel_rows(self.raw[p], self.native[p], self.boundary) for p in self.pairs}
        assert all(self.panel.values())

    def spec(self, expression):
        return E.PanelSpec(expression, self.pairs, 24, .2, 6, int(self.ms[96]))

    def strategy(self, expression):
        spec = self.spec(expression)
        S.QFExpressionPanel.panel_specification = None
        strategy = S.QFExpressionPanel({'dry_run': True, 'timeframe': '1h', 'candle_type_def': 'futures',
            'exchange': {'pair_whitelist': list(self.pairs)}, 'qf_expression_panel': asdict(spec)})
        strategy.dp = M.RuleDataProvider(self.market, self.pairs, 'live')
        return strategy


class AdapterReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Fixture()

    def test_original_witness_rejects_missing_duplicate_conflict_and_keeps_formed_out(self):
        d, pair = self.d, self.d.pairs[0]
        for name, mutate in [('missing', lambda raw: raw.pop(-2)),
                             ('duplicate', lambda raw: raw.insert(-1, raw[-2])),
                             ('ohlcv_conflict', lambda raw: raw[-1].__setitem__(4, '1'))]:
            with self.subTest(name=name):
                raw = deepcopy(d.raw[pair]); mutate(raw)
                self.assertIsNone(M.closed_panel_rows(raw, d.native[pair], d.boundary))
        raw, native = deepcopy(d.raw[pair]), deepcopy(d.native[pair])
        raw.append([d.boundary, 'corrupt forming bar'])
        native.append([d.boundary, 1, 1, 1, 1, 1])
        self.assertEqual(M.closed_panel_rows(raw, native, d.boundary), d.panel[pair])
        witness = M.ClosedPanelWitness()
        witness.capture(pair, d.boundary, d.raw[pair], d.native[pair])
        raw = deepcopy(d.raw[pair]); raw[-1][8] += 1
        witness.capture(pair, d.boundary, raw, d.native[pair])
        witness.capture(pair, d.boundary, d.raw[pair], d.native[pair])
        self.assertNotIn(pair, witness.rows)
        self.assertIn(pair, witness.conflicts)
        witness.capture(pair, d.boundary+H, [], [])
        self.assertFalse(witness.conflicts)

    def test_original_provider_and_alpha_input_exact(self):
        d = self.d
        dp = M.RuleDataProvider(d.market, d.pairs, 'live'); dp.panel_rows = d.panel
        merged = {pair: dp.get_pair_dataframe(pair, '1h') for pair in d.pairs}
        clocks = [int(d.ms[j]) for j in range(95, 337, 24)]
        for expression in ('trade_size', 'trades', 'taker_imb', 'rank_mul(ret_24h,trade_size)', 'delta(trades,6)'):
            with self.subTest(expression=expression):
                spec = d.spec(expression)
                actual, _, _ = E.build_panel(spec, merged, clocks)
                expect, _, _ = E.build_panel(spec, d.complete, clocks)
                for field in ('ms', 'opn', 'close', 'qvol', 'quote_volume', 'count', 'taker_quote'):
                    a, b = getattr(actual, field, None), getattr(expect, field, None)
                    if a is None or b is None: self.assertIs(a, b)
                    else: np.testing.assert_array_equal(a, b)
                self.assertEqual(E.evaluate_panel(spec, merged, clocks), E.evaluate_panel(spec, d.complete, clocks))

    def test_exact_decimal_string_roundtrip(self):
        # Captured independently before repair: pandas.to_numeric rounded this
        # source one ulp above Python float used by the original archive loader.
        raw = '962.6666844884367'
        actual = E._numbers(pd.DataFrame({'quote_volume': [raw]}), 'quote_volume', 'P00/USDT:USDT')
        self.assertEqual(actual[0].hex(), float(raw).hex())

    def test_callable_gate_only_real_extended_fields(self):
        for expression in ('ret_24h', 'hl_range', 'rank_mul(ret_24h,hl_range)', 'funding_rate_last'):
            self.assertFalse(callable(getattr(self.d.strategy(expression), 'bind_closed_panel', None)), expression)
        for expression in ('trade_size', 'trades', 'taker_imb', 'rank_mul(ret_24h,trade_size)', 'delta(trades,6)'):
            self.assertTrue(callable(self.d.strategy(expression).bind_closed_panel), expression)

    def test_adapter_boundary_pool_and_parameter_freeze(self):
        d, pair = self.d, self.d.pairs[0]
        subject = d.strategy('trades'); subject.dp.panel_rows = d.panel
        seen = []
        def capture(at):
            seen.append(at); need(at == d.boundary, 'wrong_boundary'); return d.panel
        subject.bind_closed_panel(capture)
        actual = subject.populate_indicators(d.frames[pair].copy(), {'pair': pair})
        self.assertEqual(seen, [d.boundary])
        expected = E.evaluate_panel(subject.panel_spec, d.complete, [int(at) for at in d.ms])
        self.assertEqual(actual.panel_score.tolist(), [p['scores'][pair] for p in expected])
        with self.assertRaisesRegex(ValueError, 'wrong_boundary'):
            subject.populate_indicators(d.frames[pair].iloc[:-1].copy(), {'pair': pair})
        subject.bind_closed_panel(lambda at: {p: rows for p, rows in d.panel.items() if p != pair})
        with self.assertRaisesRegex(ValueError, 'closed_panel_pool'):
            subject.populate_indicators(d.frames[pair].copy(), {'pair': pair})
        subject = d.strategy('trades'); subject.config['qf_expression_panel']['min_n'] += 1
        with self.assertRaisesRegex(ValueError, 'spec_changed'):
            subject.populate_indicators(d.frames[pair].copy(), {'pair': pair})
        subject = d.strategy('trades'); subject.config['exchange']['pair_whitelist'].reverse()
        with self.assertRaisesRegex(ValueError, 'spec_changed'):
            subject.populate_indicators(d.frames[pair].copy(), {'pair': pair})

    def test_main_signals_ast_injects_only_extended_data(self):
        # 336 closed bars end exactly on a mature scheduled decision.
        d = Fixture(rows=336)
        for expression in ('ret_24h', 'trade_size'):
            with self.subTest(expression=expression), TemporaryDirectory() as directory:
                spec = d.spec(expression); S.QFExpressionPanel.panel_specification = asdict(spec)
                made = []
                def load(config):
                    obj = S.QFExpressionPanel(config); made.append(obj); return obj
                FR.StrategyResolver = SimpleNamespace(load_strategy=load)
                source = dict(pairs=list(d.pairs), timeframe='1h', strategy_class='QFExpressionPanel',
                    params_mode='SOURCE_FROZEN_METADATA', package_sha256='p', strategy_sha256='s',
                    params_sha256='j', config_fragment_sha256='c')
                files = {'config_fragment.json': json.dumps(dict(pairs=list(d.pairs), timeframe='1h',
                    trading_mode='futures', margin_mode='isolated')).encode(),
                    'strategy.py': (CANDIDATE/'producer/expression_panel_strategy.py').read_bytes(),
                    'params.json': b'{}'}
                owner = SimpleNamespace(account=SimpleNamespace(guard=SimpleNamespace(state=directory)), source_check=lambda *a, **k: None)
                boundary = pd.Timestamp(d.boundary, unit='ms', tz='UTC')
                calls = []
                def capture(at): calls.append(at); return d.panel
                modules = {'freqtrade': F, 'freqtrade.enums': FE, 'freqtrade.resolvers': FR}
                with patch.dict(sys.modules, modules):
                    out = M._signals(owner, source, files, d.market, boundary, boundary, timedelta(hours=1),
                                     None, exit_only=False, panel=capture)
                    if expression == 'trade_size':
                        with self.assertRaisesRegex(ValueError, 'closed_panel_unavailable'):
                            M._signals(owner, source, files, d.market, boundary, boundary, timedelta(hours=1),
                                       None, exit_only=False, panel=lambda at: {})
                self.assertEqual(calls, [] if expression == 'ret_24h' else [d.boundary])
                self.assertEqual('closed_panel_sha256' in out, expression != 'ret_24h')
                self.assertEqual(set(made[0].dp.analyzed), set(d.pairs))
                expect = E.evaluate_panel(spec, d.complete, [int(d.ms[-1])])[0]
                for pair in d.pairs:
                    row = made[0].dp.analyzed[pair].iloc[-1]
                    self.assertEqual(row.panel_score, expect['scores'][pair])
                    self.assertEqual(row.panel_long, pair in expect['long'])
                    self.assertEqual(row.panel_short, pair in expect['short'])
        S.QFExpressionPanel.panel_specification = None

    def test_original_sdk_dispatcher_recomputes_same_clock_extra_fields(self):
        official = OFFICIAL
        raw = official.read_bytes()
        blob = hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
        self.assertEqual(blob, '2df5679398681559754b74559aae5154630f1149')
        tree = ast.parse(raw.decode())
        owner = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'IStrategy')
        method = next(n for n in owner.body if getattr(n, 'name', None) == '_analyze_ticker_internal')
        wrapper = ast.ClassDef(name='IStrategy', bases=[], keywords=[], body=[method], decorator_list=[])
        class ValidatorStub:
            def __init__(self, *args, **kw): pass
            def assert_df(self, frame): pass
        scope = dict(DataFrame=pd.DataFrame, StrategyResultValidator=ValidatorStub,
            strategy_safe_wrapper=lambda fn, **kw: fn, CandleType=SimpleNamespace(SPOT='spot'),
            logger=logging.getLogger(__name__), remove_entry_exit_signals=lambda frame: frame)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[])), str(official), 'exec'), scope)
        dispatch = scope['IStrategy']._analyze_ticker_internal
        d = Fixture(rows=336); subject = d.strategy('trades')
        subject.dp.panel_rows = deepcopy(d.panel)
        subject.bind_closed_panel(lambda at: dict(subject.dp.panel_rows))
        subject.disable_dataframe_checks = False
        subject._IStrategy__last_candle_seen_per_pair = {}
        subject.analyze_ticker = lambda frame, metadata: subject.populate_entry_trend(
            subject.populate_indicators(frame, metadata), metadata)
        expect = E.evaluate_panel(subject.panel_spec, d.complete, [int(d.ms[-1])])[0]
        pair = expect['short'][0]
        first = dispatch(subject, d.frames[pair].copy(), {'pair': pair})
        rows = list(subject.dp.panel_rows[pair]); changed = list(rows[-1]); changed[2] = 10**12
        rows[-1] = tuple(changed); subject.dp.panel_rows[pair] = tuple(rows)
        second = dispatch(subject, d.frames[pair].copy(), {'pair': pair})
        self.assertEqual(first.iloc[-1].date, second.iloc[-1].date)
        self.assertNotEqual(first.iloc[-1].panel_score, second.iloc[-1].panel_score)
        self.assertEqual((first.iloc[-1].enter_short, first.iloc[-1].enter_long), (1, 0))
        self.assertEqual((second.iloc[-1].enter_short, second.iloc[-1].enter_long), (0, 1))


if __name__ == '__main__':
    unittest.main(verbosity=2)
