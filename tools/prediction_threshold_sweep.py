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

The fit uses only rows whose label had matured by the cut (t + horizon <= cut);
rows whose label matures after the cut are held out and counted. Each result
carries its parameters, the digest of its input, of this file and of the
calibrator it fits with (net_edge and its minimum sample count), all bound
together in run_sha256; cost multiples are keyed canonically and a repeated
multiple is refused; the number of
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
            return module, path
    raise ImportError('net_edge.py not found')


N, _NET_EDGE_PATH = _net_edge()


def calibration_dependency():
    """What the fit depends on besides this file: the calibrator's code and its sample floor."""
    return dict(module=_NET_EDGE_PATH.relative_to(_ROOT).as_posix(),
                net_edge_sha256=hashlib.sha256(_NET_EDGE_PATH.read_bytes()).hexdigest(),
                min_calibration_samples=N.MIN_CALIBRATION_SAMPLES)


def multiple_keys(multiples):
    """One canonical key per cost multiple; the same value twice is refused, not counted as another arm."""
    _need(type(multiples) in (list, tuple) and multiples, 'param_multiples')
    keys = []
    for k in multiples:
        _need(type(k) in (int, float) and type(k) is not bool and math.isfinite(k) and k > 0, 'param_multiples')
        keys.append(format(Decimal(repr(float(k))).normalize(), 'f'))
    _need(len(set(keys)) == len(keys), 'param_multiples_duplicate')
    return keys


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


def _receipt(out, rows, multiples, params):
    arms = dict(raw_breakeven=out['raw_breakeven'], **{'calibrated_' + k: v for k, v in out['calibrated'].items()})
    untriggered = sorted(name for name, arm in arms.items() if not arm['n'])
    digests = dict(input_sha256=input_sha256(rows), tool_sha256=hashlib.sha256(_HERE.read_bytes()).hexdigest(),
                   calibration_dependency=calibration_dependency())
    out.update(params=params, **digests,
               run_sha256=hashlib.sha256(json.dumps(dict(params=params, **digests), sort_keys=True,
                                                    separators=(',', ':')).encode()).hexdigest(),
               cost_dependency=dict(round_trip_cost=params['cost'],
                                    note='every arm and threshold depends on the stated cost; run_sha256 binds it'),
               trials=dict(arms_judged_on_test=len(arms), calibrated_multiples_asked=len(multiples),
                           trials_total=params['trials_total'],
                           note='picking the best arm afterwards is one pick out of arms_judged_on_test; '
                                'trials_total is every configuration tried for this question, stated by the caller'),
               evidence=dict(status='NO_TRIGGER' if len(untriggered) == len(arms) else 'MEASURED',
                             untriggered_arms=untriggered, calibration=out['calibration']['status']))
    return out


def sweep(rows, *, cost, horizon_ms, split=0.5, multiples=(1, 1.5, 2, 3), trials_total=1):
    _need(type(cost) in (int, float) and type(cost) is not bool and math.isfinite(cost) and 0 <= cost < 1,
          'param_cost')
    _need(type(split) in (int, float) and 0 < split < 1, 'param_split')
    _need(type(horizon_ms) is int and horizon_ms > 0, 'param_horizon')
    _need(type(trials_total) is int and trials_total >= 1, 'param_trials_total')
    keys = multiple_keys(multiples)
    params = dict(cost=cost, split=split, horizon_ms=horizon_ms, multiples=keys,
                  trials_total=trials_total)
    data = _rows(rows)
    times = sorted({t for t, *_ in data})
    cut = times[min(len(times) - 1, max(1, int(len(times) * split)))]
    # A label is known only once its horizon has passed: a row before the cut whose
    # realized return matures after the cut was not visible at the cut and is held out.
    fit = [r for r in data if r[0] + horizon_ms <= cut]
    embargoed = [r for r in data if r[0] < cut < r[0] + horizon_ms]
    test = [r for r in data if r[0] >= cut]
    _need(fit and test, 'split_empty_side')
    out = dict(schema=SCHEMA, cost=cost, split_at_ms=cut, fit_rows=len(fit), test_rows=len(test),
               embargoed_rows=len(embargoed),
               sample=dict(first_ms=times[0], last_ms=times[-1], fit_first_ms=fit[0][0], fit_last_ms=fit[-1][0],
                           fit_last_label_matured_ms=fit[-1][0] + horizon_ms, test_first_ms=test[0][0]),
               kind='TEST_PART_ONLY_OVERLAPPING_LABELS_STDERR_IS_A_FLOOR')
    # The current rule: raw |pred| above the round-trip cost, sign of pred.
    out['raw_breakeven'] = _arm([math.copysign(1, p) * y for _t, _p, p, y in test if abs(p) > cost], cost)
    try:
        a, b, n = N.calibrate_linear([Decimal(repr(p)) for _t, _p, p, _y in fit],
                                     [Decimal(repr(y)) for _t, _p, _x, y in fit])
    except ValueError as exc:
        out.update(calibration=dict(status='UNAVAILABLE', reason=str(exc)), calibrated={})
        return _receipt(out, rows, multiples, params)
    a, b = float(a), float(b)
    out['calibration'] = dict(status='FITTED', a=a, b=b, n=n)
    if b <= 0:
        out['calibration']['status'] = 'SLOPE_NOT_POSITIVE_NO_CALIBRATED_TRADE'
        out['calibrated'] = {key: _arm([], cost) for key in keys}
        return _receipt(out, rows, multiples, params)
    out['calibrated'] = {}
    for key, k in zip(keys, multiples):
        trades = []
        for _t, _p, p, y in test:
            expected = a + b * p
            if abs(expected) > k * cost:
                trades.append(math.copysign(1, expected) * y)
        out['calibrated'][key] = _arm(trades, cost)
    return _receipt(out, rows, multiples, params)


def _no_duplicate_keys(items):
    keys = [k for k, _v in items]
    _need(len(keys) == len(set(keys)), 'json_duplicate_key')
    return dict(items)


def load_rows(path):
    with open(path, encoding='utf-8') as handle:
        return json.load(handle, object_pairs_hook=_no_duplicate_keys)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('rows', help='JSON list of {t_ms, pair, pred, realized} for one horizon')
    parser.add_argument('--cost', type=float, required=True, help='round-trip cost fraction')
    parser.add_argument('--horizon-ms', type=int, required=True, help='time until a row\'s realized return is known')
    parser.add_argument('--split', type=float, default=0.5)
    parser.add_argument('--trials-total', type=int, required=True,
                        help='every configuration tried for this question, this one included')
    args = parser.parse_args(argv)
    print(json.dumps(sweep(load_rows(args.rows), cost=args.cost, horizon_ms=args.horizon_ms, split=args.split,
                           trials_total=args.trials_total), sort_keys=True, indent=1))


if __name__ == '__main__':
    main()
