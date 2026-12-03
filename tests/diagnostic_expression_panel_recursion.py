"""Reproduce a discrete book change caused by history-dependent floating error.

Run with --source-root and --candidate-root. A failure means actual long/short
selections differ, regardless of how small the score difference is. It is a
custom diagnostic, not an SDK recursive-analysis verdict.
"""
import argparse
import hashlib
import importlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd


def reproduce(engine):
    rows, columns, seed, suffix, retained = 2401, 13, 44, 240, 120
    rng = np.random.default_rng(seed)
    dates = pd.date_range('2024-01-01', periods=rows, freq='h', tz='UTC')
    close = (100 + np.arange(columns)) * np.exp(np.cumsum(rng.normal(0, .005, (rows, columns)), axis=0))
    volume = rng.uniform(100, 200, (rows, columns))
    close[-suffix:] = (100 * np.exp(np.cumsum(rng.normal(0, .005, suffix))))[:, None]
    volume[-suffix:] = rng.uniform(100, 200, suffix)[:, None]
    pairs = tuple(f'P{j:02d}/USDT:USDT' for j in range(columns))
    frames = {p: pd.DataFrame({'date': dates, 'close': close[:, j], 'volume': volume[:, j]})
              for j, p in enumerate(pairs)}
    tail = {p: f.iloc[-retained:].copy() for p, f in frames.items()}
    at = int(dates[-1].timestamp() * 1000)
    findings = []
    controls = ('ret_1h', 'ret_24h', 'log_qvol', 'delta(ret_24h,6)', 'ts_rank(log_qvol,24)')
    challenged = ('ts_mean(ret_1h,24)', 'ts_std(ret_1h,24)', 'rvol_24h',
                  'ts_corr(ret_1h,log_qvol,24)', 'ts_mean(log_qvol,72)', 'ts_std(log_qvol,72)',
                  'ts_mean(cs_rank(ret_1h),6)')
    for expression in controls + challenged:
        spec = engine.PanelSpec(expression, pairs, 24, .2, 6, at + 3_600_000)
        full = engine.evaluate_panel(spec, frames, [at])[0]
        short = engine.evaluate_panel(spec, tail, [at])[0]
        av = np.array([full['scores'][p] for p in pairs], dtype=float)
        bv = np.array([short['scores'][p] for p in pairs], dtype=float)
        same = all(full[key] == short[key] for key in ('long', 'short'))
        findings.append({'expression': expression, 'kind': 'control' if expression in controls else 'challenge',
                         'decision_equal': same, 'score_exact_equal': bool(np.array_equal(av, bv, equal_nan=True)),
                         'full_score_spread': float(np.ptp(av)), 'max_score_delta': float(np.max(abs(av - bv))),
                         'full': {k: full[k] for k in ('long', 'short', 'status')},
                         'truncated': {k: short[k] for k in ('long', 'short', 'status')}})
    return {'status': 'RECURSION_COUNTEREXAMPLE' if any(not x['decision_equal'] for x in findings) else 'NO_COUNTEREXAMPLE',
            'scope': 'SYNTHETIC_CUSTOM_DIAGNOSTIC_ONLY', 'sdk_recursive_analysis': 'NOT_RUN',
            'economic_qualification': 'NOT_GRANTED',
            'fixture': {'seed': seed, 'rows': rows, 'columns': columns, 'identical_suffix_rows': suffix,
                        'retained_rows': retained, 'decision_candle_open_ms': at}, 'findings': findings}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-root', type=Path, required=True)
    p.add_argument('--candidate-root', type=Path, required=True)
    p.add_argument('--output', type=Path)
    a = p.parse_args()
    sys.path[:0] = [str(a.candidate_root / 'tools'), str(a.source_root / 'tools'),
                   str(a.candidate_root), str(a.source_root)]
    result = reproduce(importlib.import_module('expression_panel'))
    result['source_sha256'] = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in (
        a.source_root / 'tools' / 'alpha_factory.py', a.source_root / 'tools' / 'vec_panel_screen.py',
        a.candidate_root / 'tools' / 'expression_panel.py')}
    raw = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + '\n'
    if a.output:
        a.output.write_text(raw)
    print(raw, end='')
    return 1 if result['status'] == 'RECURSION_COUNTEREXAMPLE' else 0


if __name__ == '__main__':
    raise SystemExit(main())
