"""Independent decision parity tests; synthetic input is not economic evidence.

The oracle executes the unchanged export_fine_book AST from the source checkout.
Only archive/receipt I/O is adapted to a deterministic fixture. No copy of the
exporter's selection loop is used to manufacture expected decisions. These are
unit tests, not the Freqtrade lookahead/recursive command line analyses.
"""
from __future__ import annotations

import ast
from copy import deepcopy
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get('QF_TEST_SOURCE_ROOT', ROOT))
CANDIDATE = Path(os.environ.get('QF_TEST_CANDIDATE_ROOT', ROOT))
sys.path[:0] = [str(CANDIDATE / 'tools'), str(SOURCE / 'tools'), str(ROOT / 'tools'),
               str(CANDIDATE), str(SOURCE)]
import alpha_factory as A
import vec_panel_screen as V
from check_expression_panel_parity import check_bundle, compare_points, read_bundle

HOUR = V.HOUR
EXPRESSIONS = (
    'ret_1h', 'ret_24h', 'log_qvol', 'rvol_24h',
    'ts_mean(ret_1h,6)', 'neg(ts_std(ret_1h,24))', 'delta(ret_24h,6)',
    'ts_rank(log_qvol,24)', 'ts_mean(cs_rank(ret_1h),6)',
    'rank_mul(ret_24h,log_qvol)', 'rank_div(ret_24h,log_qvol)',
    'ts_corr(ret_1h,log_qvol,24)',
)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def iso(stamp):
    return pd.Timestamp(stamp, unit='ms', tz='UTC').strftime('%Y-%m-%dT%H:%M:%SZ')


class Corpus:
    def __init__(self, rows=337, columns=13):
        # Wednesday 07:00 deliberately disagrees with a Monday/00:00 anchor.
        start = int(pd.Timestamp('2024-01-03T07:00:00Z').timestamp() * 1000)
        self.ms = start + np.arange(rows, dtype=np.int64) * HOUR
        self.pool = [f'P{j:02d}USDT' for j in range(columns)]
        self.pairs = tuple(s[:-4] + '/USDT:USDT' for s in self.pool)
        rng = np.random.default_rng(20261203)
        t = np.arange(rows)[:, None]
        j = np.arange(columns)[None, :]
        returns = (j - 6) * .00013 + .002 * np.sin(t / (4 + j)) + rng.normal(0, .001, (rows, columns))
        self.close = (30 + 7 * j) * np.exp(np.cumsum(returns, axis=0))
        self.opn = np.vstack([self.close[:1], self.close[:-1]]) * (1 + .0001 * np.cos(t + j))
        self.high = np.maximum(self.opn, self.close) * 1.005
        self.low = np.minimum(self.opn, self.close) * .995
        self.volume = 20 + j + 7 * (1 + np.sin(t / (3 + j))) + rng.uniform(0, 3, (rows, columns))
        self.qvol = self.volume * self.close
        self.known = np.ones(self.close.shape, bool)
        self.funding = [(self.ms[::8].copy(), np.full(len(self.ms[::8]), .0001 + k * 1e-6),
                         self.close[::8, k].copy()) for k in range(columns)]
        self.frames = {
            pair: pd.DataFrame({'date': pd.to_datetime(self.ms, unit='ms', utc=True),
                                'open': self.opn[:, k], 'high': self.high[:, k], 'low': self.low[:, k],
                                'close': self.close[:, k], 'volume': self.volume[:, k]})
            for k, pair in enumerate(self.pairs)}

    def spec(self, engine, expression='ret_24h', warm=96, period=24, terminal=False):
        return engine.PanelSpec(expression=expression, pairs=self.pairs, rebalance_hours=period,
            quantile=.2, min_n=6, first_execution_ms=int(self.ms[warm]),
            last_execution_ms=int(self.ms[-1]) if terminal else None)

    def native_rows(self, symbol, kind, end, start=None):
        k = self.pool.index(symbol)
        for row in range(len(self.ms)):
            if (start is None or self.ms[row] >= start) and self.ms[row] < end:
                yield [int(self.ms[row]), float(self.opn[row, k]), float(self.high[row, k]),
                       float(self.low[row, k]), float(self.close[row, k]), float(self.volume[row, k])]


def export_original(corpus, destination, expression='ret_24h', warm=96, period=24):
    """Run the original source function, adapting receipt/archive boundaries only."""
    source = SOURCE / 'tools' / 'run_research_block.py'
    module = ast.parse(source.read_text(), filename=str(source))
    nodes = [n for n in module.body if isinstance(n, ast.FunctionDef)
             and n.name in ('_sha', 'export_fine_book')]
    if {n.name for n in nodes} != {'_sha', 'export_fine_book'}:
        raise AssertionError('original_export_oracle_unavailable')
    report = {'kept': corpus.pool, 'uncovered': [], 'settlement_mark': {'exact': 1}}
    loaded = {k: v for k, v in report.items() if k != 'uncovered'}
    loaded['uncovered_count'] = 0
    spec = {'window': [iso(corpus.ms[warm]), iso(corpus.ms[-1] + HOUR)],
            'warmup_hours': warm, 'pool': corpus.pool, 'generator': 'alpha',
            'min_n': 6, 'capital': 600., 'fee_bps': 15.}
    question = 'a' * 64
    coordinate = {'id': question, 'expr': expression, 'rebalance': period, 'quantile': .2,
                  'periods': len(range(warm, len(corpus.ms) - period, period)), 'status': 'COMPLETE'}
    receipt = {'spec': spec, 'output': {'attempt': {'load_sha256': digest(canonical(loaded))},
                                       'rows': [coordinate]}}
    receipt_bytes = canonical(receipt) + b'\n'
    original = {'block_id': 'b' * 64, 'spec': spec, 'status': 'DONE',
                'input_fingerprint': 'synthetic-original-input', 'receipt_sha256': digest(receipt_bytes),
                'finished_utc': '2024-02-01T00:00:00Z', 'p': .005}
    P = SimpleNamespace(
        canonical=canonical, digest=digest, clock=lambda s: int(pd.Timestamp(s).timestamp() * 1000),
        load_manifest=lambda root: {},
        _native_archive_window=lambda manifest, symbol, kind, end, start:
            corpus.native_rows(symbol, kind, end, start),
        sync_directory=lambda path: None)
    L = SimpleNamespace(
        load=lambda *args, **kw: (corpus.ms, corpus.opn, corpus.close, corpus.qvol,
                                  corpus.funding, corpus.known, report),
        settlement_marks_verified=lambda value: True)
    namespace = {'__name__': 'frozen_original_export_oracle', 'A': A, 'V': V,
                 'P': P, 'L': L, 'B': SimpleNamespace(_iso=iso), 'HOUR': HOUR,
                 'Path': Path, 're': re, 'json': json, 'os': os, 'tempfile': tempfile,
                 'fine_book_source': lambda *args: (original, receipt_bytes, receipt, coordinate),
                 'manifest_index': lambda root: {},
                 'inputs_of': lambda *args: ('synthetic-original-input', None, None),
                 'kline_extra_options': lambda generator: {}}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), namespace)
    continuing = ModuleType('continuing_plan')
    continuing.research_reserved_windows = lambda runtime: []
    with patch.dict(sys.modules, {'continuing_plan': continuing}):
        result = namespace['export_fine_book'](destination.parent, destination.parent,
            destination.parent, question, destination, b'synthetic-exact-index')
    if result['state'] != 'FINE_BOOK_EXPORTED':
        raise AssertionError(result)
    return json.loads((destination / 'PACKET.json').read_bytes())


class ExpressionParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = importlib.import_module('expression_panel')

    def setUp(self):
        self.data = Corpus()

    def point(self, spec, frames=None, row=239):
        return self.engine.evaluate_panel(spec, self.data.frames if frames is None else frames,
            decision_open_ms=[int(self.data.ms[row])])[0]

    def assert_scores_equal(self, before, after, atol=0.):
        self.assertEqual(before['long'], after['long'])
        self.assertEqual(before['short'], after['short'])
        self.assertEqual(before['eligible'], after['eligible'])
        self.assertEqual(set(before['scores']), set(self.data.pairs))
        self.assertEqual(set(after['scores']), set(self.data.pairs))
        for pair in self.data.pairs:
            a, b = before['scores'][pair], after['scores'][pair]
            if a is None or b is None:
                self.assertIs(a, b, pair)
            else:
                self.assertLessEqual(abs(a - b), atol, (pair, a, b))

    def test_original_export_function_is_oracle_for_every_representative_expression(self):
        with tempfile.TemporaryDirectory() as directory:
            for index, expression in enumerate(EXPRESSIONS):
                with self.subTest(expression=expression):
                    bundle = Path(directory) / str(index)
                    packet = export_original(self.data, bundle, expression)
                    result = check_bundle(bundle, self.engine)
                    self.assertEqual(result['status'], 'PARITY_PASS', result)
                    self.assertEqual(result['checked_points'], len(packet['rebalance_points']))
                    self.assertEqual(result['qualification'], 'NOT_GRANTED')

    def test_prefix_append_and_extreme_future_cannot_change_old_decisions(self):
        row = 239
        prefix = {p: f.iloc[:row + 1].copy() for p, f in self.data.frames.items()}
        future = deepcopy(self.data.frames)
        for j, f in enumerate(future.values()):
            f.loc[row + 1:, ['open', 'high', 'low', 'close']] *= (j + 2) * 100
            f.loc[row + 1:, 'volume'] *= (j + 2) * 1000
        for expression in EXPRESSIONS:
            with self.subTest(expression=expression):
                spec = self.data.spec(self.engine, expression)
                original = self.point(spec, prefix, row)
                self.assert_scores_equal(original, self.point(spec, row=row))
                self.assert_scores_equal(original, self.point(spec, future, row))

    def test_sufficient_rolling_history_preserves_sides_and_phase(self):
        row = 239
        for expression in EXPRESSIONS:
            with self.subTest(expression=expression):
                spec = self.data.spec(self.engine, expression)
                need = max(24, A.lookback(A.parse(expression))) + 5
                tail = {p: f.iloc[row + 1 - need:row + 1].copy() for p, f in self.data.frames.items()}
                wide, small = self.point(spec, row=row), self.point(spec, tail, row)
                self.assert_scores_equal(wide, small, atol=1e-9)
                self.assertTrue(small['rebalance'])
                self.assertEqual(small['executable_open_ms'], int(self.data.ms[row] + HOUR))
        spec = self.data.spec(self.engine)
        self.assertFalse(self.point(spec, row=238)['rebalance'])
        self.assertTrue(self.point(spec, row=239)['rebalance'])

    def test_terminal_flat_requires_explicit_finite_replay_boundary(self):
        continuous = self.point(self.data.spec(self.engine), row=335)
        terminal = self.point(self.data.spec(self.engine, terminal=True), row=335)
        self.assertTrue(continuous['long'] and continuous['short'])
        self.assertEqual((terminal['long'], terminal['short'], terminal['status']), ([], [], 'TERMINAL'))

    def test_full_pool_cross_section_ties_nan_and_no_book(self):
        frames = deepcopy(self.data.frames)
        for j, frame in enumerate(frames.values()):
            frame['close'] = 100.
            frame['volume'] = 1 + j // 4
        spec = self.data.spec(self.engine, 'log_qvol')
        point = self.point(spec, frames)
        values = np.log1p(np.array([100 * (1 + j // 4) for j in range(13)]))
        long, short = V.book(values, np.ones(13, bool), .2, 6)
        self.assertEqual(point['long'], [self.data.pairs[j] for j in long])
        self.assertEqual(point['short'], [self.data.pairs[j] for j in short])
        self.assertEqual(set(point['scores']), set(self.data.pairs))
        self.assertFalse(set(point['long']) & set(point['short']))
        for frame in frames.values():
            frame['volume'] = 1.
        flat = self.point(spec, frames)
        self.assertEqual((flat['long'], flat['short']), ([], []))
        self.assertEqual(flat['status'], 'NO_BOOK')

    def test_missing_coin_or_hour_keeps_frozen_columns_and_records_unavailability(self):
        spec = self.data.spec(self.engine, 'rank_mul(ret_24h,log_qvol)')
        for absent in ('coin', 'hour', 'zero_volume'):
            with self.subTest(absent=absent):
                frames = deepcopy(self.data.frames)
                pair = self.data.pairs[0]
                if absent == 'coin':
                    del frames[pair]
                elif absent == 'hour':
                    frames[pair] = frames[pair].drop(index=233)
                else:
                    frames[pair].loc[233, 'volume'] = 0.
                point = self.point(spec, frames)
                self.assertEqual(set(point['scores']), set(self.data.pairs))
                self.assertNotIn(pair, point['eligible'])
                self.assertIn(pair, point['unavailable'])
                self.assertNotIn(pair, point['long'] + point['short'])

    def test_duplicate_offhour_naive_or_unsorted_peer_clock_is_explicitly_refused(self):
        for bad in ('duplicate', 'offhour', 'naive', 'unsorted'):
            with self.subTest(bad=bad):
                frames = deepcopy(self.data.frames)
                pair = self.data.pairs[0]
                f = frames[pair]
                if bad == 'duplicate':
                    frames[pair] = pd.concat([f, f.iloc[-1:]], ignore_index=True)
                elif bad == 'offhour':
                    f.loc[100, 'date'] += pd.Timedelta(minutes=30)
                elif bad == 'naive':
                    f['date'] = f['date'].dt.tz_localize(None)
                else:
                    frames[pair] = f.iloc[::-1]
                with self.assertRaises(ValueError):
                    self.point(self.data.spec(self.engine), frames)

    def test_same_timestamp_revised_close_cannot_reuse_previous_output(self):
        spec = self.data.spec(self.engine, 'ret_1h')
        before = self.point(spec)
        frames = deepcopy(self.data.frames)
        pair = before['short'][0]
        frames[pair].loc[239, 'close'] *= 4
        frames[pair].loc[239, 'high'] = frames[pair].loc[239, 'close'] * 1.01
        after = self.point(spec, frames)
        self.assertNotEqual(before['scores'][pair], after['scores'][pair])
        self.assertIn(pair, after['long'])

    def test_datetime_units_and_timezone_do_not_change_point(self):
        spec = self.data.spec(self.engine)
        original = self.point(spec)
        for unit in ('ms', 'us', 'ns'):
            with self.subTest(unit=unit):
                frames = deepcopy(self.data.frames)
                for frame in frames.values():
                    frame['date'] = frame['date'].dt.tz_convert('Asia/Tokyo').dt.as_unit(unit)
                self.assertEqual(self.point(spec, frames), original)

    def test_short_history_never_manufactures_scores_or_entries(self):
        spec = self.data.spec(self.engine, 'ts_mean(ret_24h,24)')
        frames = {p: f.iloc[230:240].copy() for p, f in self.data.frames.items()}
        point = self.point(spec, frames)
        self.assertEqual((point['long'], point['short']), ([], []))
        self.assertTrue(all(v is None for v in point['scores'].values()))

    def test_unsupported_field_does_not_fall_back_to_price_or_zero(self):
        for expression in ('funding_rate_last', 'taker_imb', 'trade_size', 'trades'):
            with self.subTest(expression=expression), self.assertRaises(ValueError):
                self.point(self.data.spec(self.engine, expression))

    def test_checker_refuses_modified_receipt_and_native_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / 'book'
            packet = export_original(self.data, bundle)
            receipt = bundle / 'RECEIPT.json'
            raw = receipt.read_bytes()
            receipt.write_bytes(raw + b' ')
            with self.assertRaisesRegex(ValueError, 'receipt_changed'):
                read_bundle(bundle)
            receipt.write_bytes(raw)
            name = next(iter(packet['path_members']))
            path = bundle / 'futures' / name
            path.write_bytes(path.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'member_changed'):
                read_bundle(bundle)

    def test_comparator_detects_wrong_clock_and_order(self):
        expected = [{'decision_candle_open_ms': 0, 'executable_open_ms': HOUR,
                     'long': ['A', 'B'], 'short': ['C'], 'rebalance': True}]
        self.assertEqual(compare_points(deepcopy(expected), expected)['status'], 'PARITY_PASS')
        wrong = deepcopy(expected)
        wrong[0]['long'].reverse()
        self.assertEqual(compare_points(wrong, expected)['status'], 'PARITY_FAIL')
        wrong[0]['long'].reverse()
        wrong[0]['executable_open_ms'] += HOUR
        self.assertEqual(compare_points(wrong, expected)['status'], 'PARITY_FAIL')
        with self.assertRaisesRegex(ValueError, 'duplicate_actual'):
            compare_points(expected + expected, expected)
        wrong = deepcopy(expected)
        wrong[0]['rebalance'] = False
        self.assertEqual(compare_points(wrong, expected)['status'], 'PARITY_FAIL')
        with self.assertRaisesRegex(ValueError, 'empty_reference'):
            compare_points([], [])

    def test_adapter_unit_contract_reads_all_peers_and_rejects_late_entry(self):
        # Minimal base-class stub: this tests our callbacks, not Freqtrade's
        # analyze scheduler, exchange data refresh, order engine or SDK runner.
        from dataclasses import asdict
        freqtrade = ModuleType('freqtrade')
        strategy = ModuleType('freqtrade.strategy')
        class IStrategy:
            def __init__(self, config):
                self.config = config
        strategy.IStrategy = IStrategy
        path = CANDIDATE / 'producer' / 'expression_panel_strategy.py'
        module_spec = importlib.util.spec_from_file_location('unit_expression_strategy', path)
        module = importlib.util.module_from_spec(module_spec)
        with patch.dict(sys.modules, {'freqtrade': freqtrade, 'freqtrade.strategy': strategy,
                                     'unit_expression_strategy': module}):
            module_spec.loader.exec_module(module)
        spec = self.data.spec(self.engine)
        settings = {'dry_run': True, 'timeframe': '1h',
                    'exchange': {'pair_whitelist': list(self.data.pairs)},
                    'qf_expression_panel': asdict(spec)}
        subject = module.QFExpressionPanel(settings)
        calls = []
        def get_pair_dataframe(pair, timeframe):
            calls.append((pair, timeframe))
            return self.data.frames[pair].copy()
        subject.dp = SimpleNamespace(get_pair_dataframe=get_pair_dataframe)
        expected = self.point(spec)
        pair = expected['long'][0]
        frame = subject.populate_indicators(self.data.frames[pair].iloc[:240].copy(), {'pair': pair})
        frame = subject.populate_entry_trend(frame, {'pair': pair})
        frame = subject.populate_exit_trend(frame, {'pair': pair})
        self.assertEqual(calls, [(p, '1h') for p in self.data.pairs])
        self.assertEqual(frame.iloc[-1].enter_long, 1)
        self.assertEqual(frame.iloc[-1].panel_execution_ms, int(self.data.ms[240]))
        subject.dp.get_analyzed_dataframe = lambda **kw: (frame, None)
        execution = pd.Timestamp(self.data.ms[240], unit='ms', tz='UTC')
        def confirm(at):
            return subject.confirm_trade_entry(pair, 'market', 1., 100., 'gtc', at,
                                               'expression_panel_closed_bar', 'long')
        self.assertTrue(confirm(execution + pd.Timedelta(minutes=5)))
        self.assertFalse(confirm(execution - pd.Timedelta(minutes=1)))
        self.assertFalse(confirm(execution + pd.Timedelta(hours=1)))
        settings['dry_run'] = False
        self.assertEqual(subject.custom_stake_amount(pair, execution, 100, 20, 5, 100,
                                                     1, None, 'long'), 0.)

    def test_generated_bundle_is_isolated_and_matches_all_requested_points(self):
        spec = self.data.spec(self.engine, 'rank_mul(ret_24h,log_qvol)')
        code = self.engine.render_strategy_bundle(SOURCE, spec)
        decisions = [int(self.data.ms[j]) for j in range(95, 336, 24)]
        expected = self.engine.evaluate_panel(spec, self.data.frames, decisions)
        payload = {'decisions': decisions, 'frames': {p: dict(f.assign(date=self.data.ms).to_dict('list'))
                                                     for p, f in self.data.frames.items()}}
        runner = '''import importlib.util,json,sys,types
import pandas as pd
f=types.ModuleType("freqtrade");s=types.ModuleType("freqtrade.strategy")
class IStrategy:
    def __init__(self,config):self.config=config
s.IStrategy=IStrategy
sys.modules.update({"freqtrade":f,"freqtrade.strategy":s})
sp=importlib.util.spec_from_file_location("isolated_strategy",sys.argv[1]);m=importlib.util.module_from_spec(sp)
sys.modules[sp.name]=m;sp.loader.exec_module(m)
d=json.load(open(sys.argv[2]));frames={}
for pair,values in d["frames"].items():
    f=pd.DataFrame(values);f["date"]=pd.to_datetime(f["date"],unit="ms",utc=True);frames[pair]=f
spec=m.PanelSpec.from_mapping(m.QFExpressionPanel.panel_specification)
points=m.evaluate_panel(spec,frames,d["decisions"])
imports=[n for n in sys.modules if n in ("tools","alpha_factory","vec_panel_screen","panel_from_pit") or n.startswith("tools.")]
print(json.dumps({"points":points,"repository_module_imports":imports},allow_nan=False))
'''
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle, data, script = root / 'strategy.py', root / 'input.json', root / 'run.py'
            bundle.write_text(code)
            data.write_bytes(canonical(payload))
            script.write_text(runner)
            completed = subprocess.run([sys.executable, '-I', str(script), str(bundle), str(data)],
                cwd=root, text=True, capture_output=True, timeout=30)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            observed = json.loads(completed.stdout)
        self.assertEqual(observed['repository_module_imports'], [])
        self.assertEqual(observed['points'], expected)

    def test_official_dispatcher_recomputes_after_same_clock_peer_revision(self):
        # The dispatcher AST is original Freqtrade code. Validator, transport
        # and base constructor are inert dependencies, so this is still NOT an
        # installed SDK/integration run. Both sides of its cache branch run.
        from dataclasses import asdict
        import logging
        explicit = os.environ.get('QF_TEST_FREQTRADE_INTERFACE')
        official = Path(explicit) if explicit else None
        if official is None:
            try:
                installed = importlib.util.find_spec('freqtrade.strategy.interface')
            except (ImportError, ModuleNotFoundError, ValueError):
                installed = None
            if installed is not None and installed.origin:
                official = Path(installed.origin)
        if official is None:
            candidates = (SOURCE / 'third_party/freqtrade/freqtrade/strategy/interface.py',
                          SOURCE.parent / 'official/interface.py')
            official = next((path for path in candidates if path.exists()), None)
        if official is None:
            self.skipTest('Original Freqtrade interface.py unavailable for dispatcher AST test')
        raw = official.read_bytes()
        blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        self.assertEqual(blob, '2df5679398681559754b74559aae5154630f1149',
                         'Freqtrade interface version changed; review exact source before re-pinning')
        source = ast.parse(raw.decode())
        owner = next(n for n in source.body if isinstance(n, ast.ClassDef) and n.name == 'IStrategy')
        method = next(n for n in owner.body if isinstance(n, ast.FunctionDef)
                      and n.name == '_analyze_ticker_internal')
        wrapped = ast.ClassDef(name='IStrategy', bases=[], keywords=[], body=[method], decorator_list=[])
        tree = ast.fix_missing_locations(ast.Module(body=[wrapped], type_ignores=[]))
        removed = []
        class Validator:
            def __init__(self, *args, **kw): pass
            def assert_df(self, frame): pass
        scope = {'DataFrame': pd.DataFrame, 'StrategyResultValidator': Validator,
                 'strategy_safe_wrapper': lambda fn, **kw: fn,
                 'CandleType': SimpleNamespace(SPOT='spot'), 'logger': logging.getLogger(__name__),
                 'remove_entry_exit_signals': lambda frame: removed.append(True) or frame}
        exec(compile(tree, str(official), 'exec'), scope)
        dispatch = scope['IStrategy']._analyze_ticker_internal
        noop_dp = SimpleNamespace(_set_cached_df=lambda *a, **kw: None, _emit_df=lambda *a: None)
        count = []
        old = SimpleNamespace(process_only_new_candles=True, disable_dataframe_checks=False,
            config={}, timeframe='1h', dp=noop_dp,
            analyze_ticker=lambda frame, metadata: count.append(True) or frame)
        old._IStrategy__last_candle_seen_per_pair = {}
        given = self.data.frames[self.data.pairs[0]].iloc[:240].copy()
        dispatch(old, given.copy(), {'pair': self.data.pairs[0]})
        dispatch(old, given.copy(), {'pair': self.data.pairs[0]})
        self.assertEqual((len(count), len(removed)), (1, 1))

        freqtrade, strategy = ModuleType('freqtrade'), ModuleType('freqtrade.strategy')
        class IStrategy:
            def __init__(self, config): self.config = config
        strategy.IStrategy = IStrategy
        module_spec = importlib.util.spec_from_file_location('dispatch_expression_strategy',
                         CANDIDATE / 'producer/expression_panel_strategy.py')
        module = importlib.util.module_from_spec(module_spec)
        with patch.dict(sys.modules, {'freqtrade': freqtrade, 'freqtrade.strategy': strategy,
                                     module_spec.name: module}):
            module_spec.loader.exec_module(module)
        spec = self.data.spec(self.engine, 'ret_1h')
        config = {'dry_run': True, 'timeframe': '1h', 'qf_expression_panel': asdict(spec),
                  'exchange': {'pair_whitelist': list(self.data.pairs)}}
        subject = module.QFExpressionPanel(config)
        self.assertFalse(subject.process_only_new_candles)
        subject.disable_dataframe_checks = False
        subject._IStrategy__last_candle_seen_per_pair = {}
        peers = deepcopy(self.data.frames)
        reads = []
        def read(pair, timeframe):
            reads.append(pair)
            return peers[pair].copy()
        subject.dp = SimpleNamespace(get_pair_dataframe=read,
            _set_cached_df=lambda *a, **kw: None, _emit_df=lambda *a: None)
        subject.analyze_ticker = lambda frame, metadata: subject.populate_entry_trend(
            subject.populate_indicators(frame, metadata), metadata)
        before = self.point(spec)
        target, revised_peer = before['long'][-1], before['short'][0]
        frame = peers[target].iloc[:240].copy()
        first = dispatch(subject, frame.copy(), {'pair': target})
        peers[revised_peer].loc[239, 'close'] *= 4
        peers[revised_peer].loc[239, 'high'] = peers[revised_peer].loc[239, 'close'] * 1.01
        second = dispatch(subject, frame.copy(), {'pair': target})
        self.assertEqual(len(reads), 2 * len(self.data.pairs))
        self.assertEqual(first.iloc[-1].date, second.iloc[-1].date)
        self.assertEqual((first.iloc[-1].enter_long, second.iloc[-1].enter_long), (1, 0))


if __name__ == '__main__':
    unittest.main(verbosity=2)
