"""Offline edge-after-cost of a registered hourly return rule (#1335 gap 1).

The live cost probe enters long when the delayed closed return over a lookback
exceeds a threshold, holds a fixed number of hours, and has no net-edge gate
(qf/risk/position_policy.py). This replays that rule on frozen hourly closes and
asks the one question the probe never asks: does the average holding return when
the rule fires clear the round-trip cost, and by how much versus simply holding
for the same hours at any time (the drift baseline)?

Times are candle open times. The decision is taken at the close of candle i, uses
closes through i - delay only, enters at close[i] and exits at close[i + hold];
one position per pair, so trades never overlap. A trade whose
window has a missing hour is skipped and counted, never filled with 0. It reads
frozen data only and changes no strategy, plan, order or verdict.

Every result carries the digest of its input and of this file, the number of
arms it reports (the trial denominator), and the same trades charged twice the
stated cost, so a recomputation elsewhere can be compared byte for byte.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

SCHEMA = 'qf.rule-edge-after-cost.v1'
HOUR_MS = 3_600_000


class RuleError(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise RuleError(reason)


def _series(rows):
    _need(type(rows) is list and rows, 'candles_empty')
    out = {}
    for row in rows:
        _need(type(row) is list and len(row) == 2 and type(row[0]) is int
              and type(row[1]) in (int, float) and type(row[1]) is not bool, 'candle_shape')
        t, close = row
        _need(t % HOUR_MS == 0 and math.isfinite(close) and close > 0, 'candle_value')
        _need(t not in out, 'candle_duplicate')
        out[t] = float(close)
    return out


def _stats(values, cost):
    n = len(values)
    if not n:
        return dict(n=0, mean_gross=None, mean_net=None, stderr=None, t_net=None, win_after_cost=None)
    mean = sum(values) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1)) if n > 1 else None
    se = sd / math.sqrt(n) if sd else None
    return dict(n=n, mean_gross=mean, mean_net=mean - cost, stderr=se,
                t_net=(mean - cost) / se if se else None,
                win_after_cost=sum(v > cost for v in values) / n)


def input_sha256(candles):
    return hashlib.sha256(json.dumps(candles, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def replay(candles, *, lookback, delay, threshold, hold, cost, multiples=(1, 1.5, 2, 3)):
    for name, value in (('lookback', lookback), ('hold', hold)):
        _need(type(value) is int and value >= 1, 'param_' + name)
    _need(type(delay) is int and delay >= 0, 'param_delay')
    _need(type(threshold) in (int, float) and type(threshold) is not bool and math.isfinite(threshold),
          'param_threshold')
    _need(type(cost) in (int, float) and type(cost) is not bool and math.isfinite(cost) and 0 <= cost < 1,
          'param_cost')
    _need(type(candles) is dict and candles, 'candles_empty')
    pooled, drift_pooled, pairs = [], [], {}
    for pair in sorted(candles):
        close = _series(candles[pair])
        hours = sorted(close)
        trades, drift, skipped, busy_until = [], [], 0, None
        for t in hours:
            exit_at = t + hold * HOUR_MS
            if exit_at in close:
                drift.append(close[exit_at] / close[t] - 1)
            if busy_until is not None and t < busy_until:
                continue
            seen_at, start_at = t - delay * HOUR_MS, t - (delay + lookback) * HOUR_MS
            window = [start_at + k * HOUR_MS for k in range((exit_at - start_at) // HOUR_MS + 1)]
            if any(h not in close for h in window):
                # Only count a gap where the rule could have been evaluated at all.
                if start_at >= hours[0] and exit_at <= hours[-1]:
                    skipped += 1
                continue
            if close[seen_at] / close[start_at] - 1 > threshold:
                trades.append(close[exit_at] / close[t] - 1)
                busy_until = exit_at
        pairs[pair] = dict(signals=_stats(trades, cost), drift=_stats(drift, cost),
                           skipped_for_missing_hours=skipped)
        pooled += trades
        drift_pooled += drift
    signal = _stats(pooled, cost)
    if not signal['n']:
        status = 'NO_TRIGGER'
    elif any(p['skipped_for_missing_hours'] for p in pairs.values()):
        status = 'MEASURED_WITH_MISSING_HOURS'
    else:
        status = 'MEASURED'
    clears = {str(m): (signal['mean_gross'] > m * cost) if signal['n'] else None for m in multiples}
    lift = (signal['mean_gross'] - _stats(drift_pooled, cost)['mean_gross']) if signal['n'] and drift_pooled else None
    return dict(schema=SCHEMA, params=dict(lookback=lookback, delay=delay, threshold=threshold, hold=hold,
                                           round_trip_cost=cost),
                input_sha256=input_sha256(candles),
                tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                evidence=dict(status=status, signals=signal['n'],
                              skipped_for_missing_hours=sum(p['skipped_for_missing_hours'] for p in pairs.values())),
                trials=dict(rules=1, cost_multiples_reported=len(multiples),
                            note='one registered rule; multiples are readings of the same trades, not new trials'),
                pooled=dict(signals=signal, drift=_stats(drift_pooled, cost), lift_over_drift=lift,
                            mean_gross_clears_cost_multiple=clears,
                            double_cost=_stats(pooled, 2 * cost)),
                pairs=pairs, kind='GROSS_CLOSE_TO_CLOSE_NO_SPREAD_NO_FUNDING')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('candles', help='JSON {pair: [[open_time_ms, close], ...]} of hourly closes')
    parser.add_argument('--lookback', type=int, required=True)
    parser.add_argument('--delay', type=int, default=0)
    parser.add_argument('--threshold', type=float, required=True)
    parser.add_argument('--hold', type=int, required=True)
    parser.add_argument('--cost', type=float, required=True, help='round-trip cost as a fraction, e.g. 0.00066')
    args = parser.parse_args(argv)
    with open(args.candles, encoding='utf-8') as handle:
        candles = json.load(handle)
    print(json.dumps(replay(candles, lookback=args.lookback, delay=args.delay, threshold=args.threshold,
                            hold=args.hold, cost=args.cost), sort_keys=True, indent=1))


if __name__ == '__main__':
    main()
