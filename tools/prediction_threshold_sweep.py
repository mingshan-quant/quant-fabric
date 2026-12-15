"""Out-of-sample calibration and entry-threshold sweep for model predictions (#1335 gap 2).

The FreqAI entry trades when |pred| > entry fee + exit fee + funding, i.e. at
break-even on the raw prediction (qf/research/freqai_research.py). A raw |pred|
is not an expected return, and trading the largest predictions at break-even is
a winner's-curse setup. This splits recorded (pred, realized) rows by time, fits
realized = a + b * pred on the earlier part with the existing
net_edge.calibrate_linear, and on the later part compares the current raw rule
with calibrated rules that trade only when the calibrated expected return
clears k times the round-trip cost.

Per trade net = sign * realized - cost. Rows of one horizon overlap when the
horizon is longer than the row spacing, so stderr is a floor, not a test. It
reads frozen rows only and changes no strategy, threshold or verdict.

Each result carries the digest of its input and of this file, the number of
arms judged on the test part (the trial denominator for any pick among them),
every arm's mean at twice the stated cost, and which arms never traded.
"""
import argparse
import hashlib
import importlib.util
import json
import math
from decimal import Decimal
from pathlib import Path

SCHEMA = 'qf.prediction-threshold-sweep.v1'
_HERE = Path(__file__).resolve()
_ROOT = next(p for p in _HERE.parents if (p / 'AGENTS.md').is_file())


def _net_edge():
    for rel in ('qf/risk/net_edge.py', 'executor/net_edge.py'):   # physical, then old-name view
        path = _ROOT / rel
        if path.is_file():
            spec = importlib.util.spec_from_file_location('qf_net_edge_for_sweep', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise ImportError('net_edge.py not found')


N = _net_edge()


class SweepError(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise SweepError(reason)


def _num(value, reason):
    _need(type(value) in (int, float, str) and type(value) is not bool, reason)
    try:
        out = float(value)
    except ValueError:
        raise SweepError(reason) from None
    _need(math.isfinite(out), reason)
    return out


def _rows(rows):
    _need(type(rows) is list and rows, 'rows_empty')
    out, seen = [], set()
    for row in rows:
        _need(type(row) is dict and {'t_ms', 'pair', 'pred', 'realized'} <= set(row), 'row_fields')
        _need(type(row['t_ms']) is int and type(row['pair']) is str and row['pair'], 'row_ids')
        key = (row['pair'], row['t_ms'])
        _need(key not in seen, 'row_duplicate')
        seen.add(key)
        out.append((row['t_ms'], row['pair'], _num(row['pred'], 'row_pred'),
                    _num(row['realized'], 'row_realized')))
    return sorted(out)


def _arm(gross, cost):
    n = len(gross)
    if not n:
        return dict(n=0, mean_net=None, total_net=None, stderr_floor=None, mean_net_at_double_cost=None)
    trades = [g - cost for g in gross]
    mean = sum(trades) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in trades) / (n - 1)) if n > 1 else None
    return dict(n=n, mean_net=mean, total_net=sum(trades), stderr_floor=sd / math.sqrt(n) if sd else None,
                mean_net_at_double_cost=mean - cost)


def input_sha256(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _receipt(out, rows, multiples):
    arms = dict(raw_breakeven=out['raw_breakeven'], **{'calibrated_' + k: v for k, v in out['calibrated'].items()})
    untriggered = sorted(name for name, arm in arms.items() if not arm['n'])
    out.update(input_sha256=input_sha256(rows), tool_sha256=hashlib.sha256(_HERE.read_bytes()).hexdigest(),
               trials=dict(arms_judged_on_test=len(arms), calibrated_multiples_asked=len(multiples),
                           note='picking the best arm afterwards is one pick out of arms_judged_on_test'),
               evidence=dict(status='NO_TRIGGER' if len(untriggered) == len(arms) else 'MEASURED',
                             untriggered_arms=untriggered, calibration=out['calibration']['status']))
    return out


def sweep(rows, *, cost, split=0.5, multiples=(1, 1.5, 2, 3)):
    _need(type(cost) in (int, float) and type(cost) is not bool and math.isfinite(cost) and 0 <= cost < 1,
          'param_cost')
    _need(type(split) in (int, float) and 0 < split < 1, 'param_split')
    data = _rows(rows)
    times = sorted({t for t, *_ in data})
    cut = times[min(len(times) - 1, max(1, int(len(times) * split)))]
    fit = [r for r in data if r[0] < cut]
    test = [r for r in data if r[0] >= cut]
    _need(fit and test, 'split_empty_side')
    out = dict(schema=SCHEMA, cost=cost, split_at_ms=cut, fit_rows=len(fit), test_rows=len(test),
               kind='TEST_PART_ONLY_OVERLAPPING_LABELS_STDERR_IS_A_FLOOR')
    # The current rule: raw |pred| above the round-trip cost, sign of pred.
    out['raw_breakeven'] = _arm([math.copysign(1, p) * y for _t, _p, p, y in test if abs(p) > cost], cost)
    try:
        a, b, n = N.calibrate_linear([Decimal(repr(p)) for _t, _p, p, _y in fit],
                                     [Decimal(repr(y)) for _t, _p, _x, y in fit])
    except ValueError as exc:
        out.update(calibration=dict(status='UNAVAILABLE', reason=str(exc)), calibrated={})
        return _receipt(out, rows, multiples)
    a, b = float(a), float(b)
    out['calibration'] = dict(status='FITTED', a=a, b=b, n=n)
    if b <= 0:
        out['calibration']['status'] = 'SLOPE_NOT_POSITIVE_NO_CALIBRATED_TRADE'
        out['calibrated'] = {str(k): _arm([], cost) for k in multiples}
        return _receipt(out, rows, multiples)
    out['calibrated'] = {}
    for k in multiples:
        trades = []
        for _t, _p, p, y in test:
            expected = a + b * p
            if abs(expected) > k * cost:
                trades.append(math.copysign(1, expected) * y)
        out['calibrated'][str(k)] = _arm(trades, cost)
    return _receipt(out, rows, multiples)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('rows', help='JSON list of {t_ms, pair, pred, realized} for one horizon')
    parser.add_argument('--cost', type=float, required=True, help='round-trip cost fraction')
    parser.add_argument('--split', type=float, default=0.5)
    args = parser.parse_args(argv)
    with open(args.rows, encoding='utf-8') as handle:
        rows = json.load(handle)
    print(json.dumps(sweep(rows, cost=args.cost, split=args.split), sort_keys=True, indent=1))


if __name__ == '__main__':
    main()
