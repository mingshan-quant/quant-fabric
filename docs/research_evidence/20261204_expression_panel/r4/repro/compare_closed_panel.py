"""Frozen three-arm interface replay. Synthetic data grants no economic qualification."""
from __future__ import annotations

import argparse
import ast
import base64
from dataclasses import asdict
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import resource
import subprocess
import sys
import time
from types import ModuleType, SimpleNamespace

import numpy as np
import pandas as pd

INPUT_SHA = 'eca88d3856d7390e5d53ad461b0c19e0c65ecd90aabca1c06c907407ce6ce250'
MAIN_BLOB = '32fb92ba5bc3d08e64dd9e890032b267e15fe1bd'
EXPRESSIONS = ('ret_24h', 'trade_size', 'trades', 'taker_imb',
               'rank_mul(ret_24h,trade_size)', 'delta(trades,6)')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixture(path):
    raw = gzip.decompress(base64.b64decode(path.read_bytes()))
    if hashlib.sha256(raw).hexdigest() != INPUT_SHA:
        raise ValueError('frozen_input_sha_changed')
    full = {}
    for pair, columns in json.loads(raw).items():
        frame = pd.DataFrame(columns)
        frame['date'] = pd.to_datetime(frame['date'], utc=True)
        full[pair] = frame
    pairs = tuple(full)
    if len(pairs) != 30 or any(len(f) != 337 for f in full.values()):
        raise ValueError('frozen_input_shape_changed')
    ms = pd.DatetimeIndex(full[pairs[0]]['date']).as_unit('ns').asi8 // 1_000_000
    base = {p: f[['date', 'open', 'high', 'low', 'close', 'volume']].copy()
            for p, f in full.items()}
    extra = {p: tuple((int(ms[k]), str(float(f.iloc[k].quote_volume)),
                       int(f.iloc[k]['count']), str(float(f.iloc[k].taker_quote)))
                      for k in range(len(f))) for p, f in full.items()}
    return full, base, extra, pairs, ms


def original_main(path):
    raw = path.read_bytes()
    blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    if blob != MAIN_BLOB:
        raise ValueError('main_source_blob_changed:' + blob)
    tree = ast.parse(raw)
    nodes = [n for n in tree.body if getattr(n, 'name', None)
             in ('RuleDataProvider', 'closed_panel_snapshot')]
    owner = next(n for n in tree.body if getattr(n, 'name', None) == 'LiveRuleEvaluator')
    method = next(n for n in owner.body if getattr(n, 'name', None) == '_signals')
    block = next(n for n in method.body if isinstance(n, ast.With))
    start = next(i for i, n in enumerate(block.body) if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == 'attach_panel' for t in n.targets))
    fn = ast.parse('def attach_original(strategy,provider,panel,pairs,boundary):\n    pass\n').body[0]
    fn.body = block.body[start:start + 2]
    def need(ok, reason):
        if not ok:
            raise ValueError(reason)
    ns = {'need': need}
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes + [fn], type_ignores=[])),
                 str(path), 'exec'), ns)
    return ns


def load_modules(implementation, oracle):
    # One process per arm prevents Python module caches crossing versions.
    package = ModuleType('tools')
    package.__path__ = [str(oracle / 'tools')]
    sys.modules['tools'] = package
    sys.path.insert(0, str(oracle / 'tools'))
    core_spec = importlib.util.spec_from_file_location('tools.expression_panel',
                                                     implementation / 'tools/expression_panel.py')
    engine = importlib.util.module_from_spec(core_spec)
    sys.modules[core_spec.name] = engine
    core_spec.loader.exec_module(engine)
    ft, strategy = ModuleType('freqtrade'), ModuleType('freqtrade.strategy')
    class IStrategy:
        def __init__(self, config):
            self.config = config
    strategy.IStrategy = IStrategy
    sys.modules.update({'freqtrade': ft, 'freqtrade.strategy': strategy})
    spec = importlib.util.spec_from_file_location('arm_strategy',
                                                implementation / 'producer/expression_panel_strategy.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return engine, module


def run(args):
    active = args.baseline_root if args.arm == 'A' else args.candidate_root
    engine, adapter = load_modules(active, args.oracle_root)
    main = original_main(args.source_root / 'executor/account_native_ordinary.py')
    full, base, extra, pairs, ms = fixture(args.input)
    boundary_ms = int(ms[-1]) + 3_600_000
    boundary = pd.Timestamp(boundary_ms, unit='ms', tz='UTC').to_pydatetime()
    points = [int(ms[k]) for k in range(95, 336, 24)]
    results = []
    cpu0, wall0 = time.process_time(), time.perf_counter()
    for expression in EXPRESSIONS:
        spec = engine.PanelSpec(expression, pairs, 24, .2, 6, int(ms[96]))
        config = {'dry_run': True, 'timeframe': '1h', 'qf_expression_panel': asdict(spec),
                  'exchange': {'pair_whitelist': list(pairs)}}
        strategy = adapter.QFExpressionPanel(config)
        provider = main['RuleDataProvider'](
            SimpleNamespace(frames=base, timeframe='1h', candle_type='futures'), pairs, 'live')
        if args.arm == 'B':
            main['attach_original'](strategy, provider,
                lambda at: extra if at == boundary_ms else None, pairs, boundary)
        elif args.arm == 'C':
            def get(pair, timeframe):
                fields = pd.DataFrame(extra[pair],
                                      columns=['date', 'quote_volume', 'count', 'taker_quote'])
                fields['date'] = pd.to_datetime(fields['date'], unit='ms', utc=True)
                return base[pair].merge(fields, on='date', how='left', validate='one_to_one')
            provider.get_pair_dataframe = get
        strategy.dp = provider
        start = time.perf_counter()
        try:
            actual = strategy.populate_indicators(base[pairs[0]].copy(), {'pair': pairs[0]})
            recomputed = engine.evaluate_panel(spec,
                {p: provider.get_pair_dataframe(p, '1h') for p in pairs}, points)
            oracle = engine.evaluate_panel(spec, full, points)
            score_values = sum(a['scores'][p] != b['scores'][p]
                               for a, b in zip(recomputed, oracle) for p in pairs)
            score_points = sum(a['scores'] != b['scores'] for a, b in zip(recomputed, oracle))
            book_points = sum(any(set(a[s]) != set(b[s]) for s in ('long', 'short'))
                              for a, b in zip(recomputed, oracle))
            different = sum(a != b for a, b in zip(recomputed, oracle))
            # The invoked adapter must also expose the same first-pair decisions.
            for k, p in zip(range(95, 336, 24), recomputed):
                row = actual.iloc[k]
                expected_score = p['scores'][pairs[0]]
                if expected_score is not None and row.panel_score != expected_score:
                    raise ValueError('adapter_score_diverged')
                if bool(row.panel_long) != (pairs[0] in p['long']) or bool(row.panel_short) != (pairs[0] in p['short']):
                    raise ValueError('adapter_book_diverged')
            results.append({'expression': expression, 'status': 'MATCH' if different == 0 else 'DIFFERENT',
                'points': len(points), 'score_values_compared': len(points) * len(pairs),
                'different_score_values': score_values, 'different_score_points': score_points,
                'different_book_points': book_points, 'different_points': different,
                'seconds': time.perf_counter() - start})
        except (ValueError, KeyError, TypeError) as error:
            results.append({'expression': expression, 'status': 'UNAVAILABLE',
                            'reason': str(error), 'seconds': time.perf_counter() - start})
    seconds = time.perf_counter() - wall0
    pins = {name: sha(active / name) for name in
            ('tools/expression_panel.py', 'producer/expression_panel_strategy.py')}
    pins.update({'oracle/' + name: sha(args.oracle_root / name) for name in
                 ('tools/alpha_factory.py', 'tools/vec_panel_screen.py', 'tools/panel_from_pit.py')})
    pins['executor/account_native_ordinary.py'] = sha(args.source_root / 'executor/account_native_ordinary.py')
    pins['repro/compare_closed_panel.py'] = sha(Path(__file__))
    matched = sum(x.get('points', 0) for x in results if x['status'] == 'MATCH')
    return {'arm': args.arm, 'input_sha256': INPUT_SHA, 'source_sha256': pins,
        'seed': 20261203, 'coins': 30, 'rows': 337, 'window_start_ms': int(ms[0]),
        'window_end_ms': boundary_ms, 'scope': 'SYNTHETIC_INTERFACE_EXPERIMENT_NOT_S24',
        'results': results, 'matching_points': matched, 'wall_seconds': seconds,
        'cpu_seconds': time.process_time() - cpu0,
        'peak_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'matching_points_per_hour': matched / seconds * 3600,
        'net_after_double_real_commission_and_funding': 'UNKNOWN_NO_REAL_COST_PATH',
        'maximum_drawdown': 'UNKNOWN_NO_REAL_COST_PATH',
        'fine_positive_to_live_seconds': 'UNKNOWN_NO_FIELD_EVENTS'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source-root', 'baseline-root', 'candidate-root', 'oracle-root'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--input', type=Path,
                        default=Path(__file__).with_name('canonical_input.json.gz.b64'))
    parser.add_argument('--arm', choices=('A', 'B', 'C', 'ALL'), default='ALL')
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.arm == 'ALL':
        for arm in ('A', 'B', 'C'):
            command = [sys.executable, str(Path(__file__).resolve()), '--arm', arm,
                       '--input', str(args.input.resolve()), '--output-dir', str(args.output_dir.resolve())]
            for name in ('source_root', 'baseline_root', 'candidate_root', 'oracle_root'):
                command += ['--' + name.replace('_', '-'), str(getattr(args, name).resolve())]
            subprocess.run(command, check=True)
        return
    result = run(args)
    destination = args.output_dir / ('arm_' + args.arm + '_v2.json')
    with destination.open('x') as stream:
        json.dump(result, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write('\n')
    print(json.dumps({'arm': args.arm, 'matching_points': result['matching_points'],
                      'wall_seconds': result['wall_seconds'], 'output': str(destination)}))


if __name__ == '__main__':
    main()
