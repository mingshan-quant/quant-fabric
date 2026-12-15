"""Offline edge-after-cost of a registered hourly return rule (#1335 gap 1).

The live cost probe enters long when the delayed closed return over a lookback
exceeds a threshold, holds a fixed number of hours, and has no net-edge gate
(qf/risk/position_policy.py). This replays that rule on frozen hourly closes and
asks the one question the probe never asks: does the average holding return when
the rule fires clear the round-trip cost, and by how much versus simply holding
for the same hours at any time (the drift baseline)?

Times are candle open times. The decision is taken at the close of candle i, uses
closes through i - delay only, enters at close[i] and exits at close[i + hold];
one position per pair, so trades never overlap. A missing hour is never filled
with 0: a signal window with a gap is counted as missing_signal_window, and a fired
signal whose holding window has a gap or runs past the data is counted apart from
signals that did not fire, so missing data is never reported as NO_TRIGGER; a pair
with too little history to evaluate the rule even once is NOT_EVALUABLE. Each pair
carries its own status, and NO_TRIGGER for the run means every pair was evaluated
on complete history and none fired. The drift baseline uses the same complete
holding-window rule as the trades. Cost multiples are keyed canonically, and the
same multiple twice is refused. It reads
frozen data only and changes no strategy, plan, order or verdict.

Every result carries the digest of its input and of this file, the number of
arms it reports (the trial denominator), and the same trades charged twice the
stated cost, so a recomputation elsewhere can be compared byte for byte.
"""
import argparse
from decimal import Decimal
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


def multiple_keys(multiples):
    """One canonical key per cost multiple; the same value twice is refused, not counted twice."""
    _need(type(multiples) in (list, tuple) and multiples, 'param_multiples')
    keys = []
    for m in multiples:
        _need(type(m) in (int, float) and type(m) is not bool and math.isfinite(m) and m > 0, 'param_multiples')
        keys.append(format(Decimal(repr(float(m))).normalize(), 'f'))
    _need(len(set(keys)) == len(keys), 'param_multiples_duplicate')
    return keys


def input_sha256(candles):
    return hashlib.sha256(json.dumps(candles, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def replay(candles, *, lookback, delay, threshold, hold, cost, multiples=(1, 1.5, 2, 3), trials_total=1):
    for name, value in (('lookback', lookback), ('hold', hold)):
        _need(type(value) is int and value >= 1, 'param_' + name)
    _need(type(delay) is int and delay >= 0, 'param_delay')
    _need(type(threshold) in (int, float) and type(threshold) is not bool and math.isfinite(threshold),
          'param_threshold')
    _need(type(cost) in (int, float) and type(cost) is not bool and math.isfinite(cost) and 0 <= cost < 1,
          'param_cost')
    _need(type(candles) is dict and candles, 'candles_empty')
    _need(type(trials_total) is int and trials_total >= 1, 'param_trials_total')
    keys = multiple_keys(multiples)
    pooled, drift_pooled, pairs = [], [], {}
    for pair in sorted(candles):
        close = _series(candles[pair])
        hours = sorted(close)
        first, last = hours[0], hours[-1]

        def complete(start, end):
            return all(start + k * HOUR_MS in close for k in range((end - start) // HOUR_MS + 1))

        trades, drift, busy_until = [], [], None
        count = dict(evaluated=0, untriggered=0, insufficient_history=0, missing_signal_window=0,
                     missing_hold_after_trigger=0, censored_at_end_after_trigger=0)
        for t in hours:
            exit_at = t + hold * HOUR_MS
            # Drift and trades use the same rule: every hour from entry to exit is present.
            if exit_at <= last and complete(t, exit_at):
                drift.append(close[exit_at] / close[t] - 1)
            if busy_until is not None and t < busy_until:
                continue
            seen_at, start_at = t - delay * HOUR_MS, t - (delay + lookback) * HOUR_MS
            if start_at < first:
                count['insufficient_history'] += 1  # Not enough history yet to evaluate the rule.
                continue
            if not complete(start_at, t):
                count['missing_signal_window'] += 1
                continue
            count['evaluated'] += 1
            if not close[seen_at] / close[start_at] - 1 > threshold:
                count['untriggered'] += 1
                continue
            # The rule fired; the position is held whether or not its exit is observed.
            busy_until = exit_at
            if exit_at > last:
                count['censored_at_end_after_trigger'] += 1
            elif not complete(t, exit_at):
                count['missing_hold_after_trigger'] += 1
            else:
                trades.append(close[exit_at] / close[t] - 1)
        skipped = count['missing_signal_window'] + count['missing_hold_after_trigger']
        unmeasured = count['missing_hold_after_trigger'] + count['censored_at_end_after_trigger']
        if trades:
            state = 'MEASURED_WITH_MISSING_HOURS' if skipped else 'MEASURED'
        elif skipped or unmeasured:
            state = 'MISSING_EVIDENCE'
        elif not count['evaluated']:
            state = 'NOT_EVALUABLE'   # Too little history to evaluate the rule even once.
        else:
            state = 'NO_TRIGGER'   # Evaluated on complete history and never fired.
        pairs[pair] = dict(status=state, signals=_stats(trades, cost), drift=_stats(drift, cost),
                           first_open_ms=first, last_open_ms=last, candles=len(hours),
                           skipped_for_missing_hours=skipped, **count)
        pooled += trades
        drift_pooled += drift
    signal = _stats(pooled, cost)
    total = {k: sum(p[k] for p in pairs.values()) for k in (
        'evaluated', 'untriggered', 'insufficient_history', 'missing_signal_window', 'missing_hold_after_trigger',
        'censored_at_end_after_trigger', 'skipped_for_missing_hours')}
    fired_unmeasured = total['missing_hold_after_trigger'] + total['censored_at_end_after_trigger']
    by_status = {}
    for pair, body in pairs.items():
        by_status.setdefault(body['status'], []).append(pair)
    states = set(by_status)
    if signal['n']:
        # A signal still open when the data ends is not missing data; a gap is.
        if total['skipped_for_missing_hours']:
            status = 'MEASURED_WITH_MISSING_HOURS'
        elif states <= {'MEASURED', 'NO_TRIGGER'}:
            status = 'MEASURED'
        else:
            status = 'MEASURED_PARTIAL'   # Some pair could not be evaluated or measured.
    elif states == {'NO_TRIGGER'}:
        status = 'NO_TRIGGER'   # Only when every pair was evaluated and none fired.
    elif states == {'NOT_EVALUABLE'}:
        status = 'NOT_EVALUABLE'
    else:
        status = 'MISSING_EVIDENCE'   # Mixed: never reported as "did not fire"; see pairs_by_status.
    clears = {k: (signal['mean_gross'] > m * cost) if signal['n'] else None for k, m in zip(keys, multiples)}
    lift = (signal['mean_gross'] - _stats(drift_pooled, cost)['mean_gross']) if signal['n'] and drift_pooled else None
    params = dict(lookback=lookback, delay=delay, threshold=threshold, hold=hold, round_trip_cost=cost,
                  cost_multiples=keys, trials_total=trials_total)
    digests = dict(input_sha256=input_sha256(candles),
                   tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    run = hashlib.sha256(json.dumps(dict(params=params, **digests), sort_keys=True,
                                    separators=(',', ':')).encode()).hexdigest()
    return dict(schema=SCHEMA, params=params, run_sha256=run, **digests,
                sample=dict(first_open_ms=min(p['first_open_ms'] for p in pairs.values()),
                            last_open_ms=max(p['last_open_ms'] for p in pairs.values()),
                            pairs=len(pairs), candles=sum(p['candles'] for p in pairs.values())),
                evidence=dict(status=status, signals=signal['n'], fired_but_unmeasured=fired_unmeasured,
                              pairs_by_status=by_status, **total),
                trials=dict(rules=1, trials_total=trials_total, cost_multiples_reported=len(multiples),
                            note='trials_total is every parameter set tried for this question, stated by the '
                                 'caller; multiples are readings of the same trades, not new trials'),
                cost_dependency=dict(round_trip_cost=cost,
                                     breakeven_round_trip_cost=signal['mean_gross'] if signal['n'] else None,
                                     note='the verdict holds only at the stated cost; run_sha256 binds it'),
                pooled=dict(signals=signal, drift=_stats(drift_pooled, cost), lift_over_drift=lift,
                            mean_gross_clears_cost_multiple=clears,
                            double_cost=_stats(pooled, 2 * cost)),
                pairs=pairs, kind='GROSS_CLOSE_TO_CLOSE_NO_SPREAD_NO_FUNDING')


def _no_duplicate_keys(items):
    keys = [k for k, _v in items]
    _need(len(keys) == len(set(keys)), 'json_duplicate_key')
    return dict(items)


def load_candles(path):
    with open(path, encoding='utf-8') as handle:
        return json.load(handle, object_pairs_hook=_no_duplicate_keys)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('candles', help='JSON {pair: [[open_time_ms, close], ...]} of hourly closes')
    parser.add_argument('--lookback', type=int, required=True)
    parser.add_argument('--delay', type=int, default=0)
    parser.add_argument('--threshold', type=float, required=True)
    parser.add_argument('--hold', type=int, required=True)
    parser.add_argument('--cost', type=float, required=True, help='round-trip cost as a fraction, e.g. 0.00066')
    parser.add_argument('--trials-total', type=int, required=True,
                        help='every parameter set tried for this question, this one included')
    args = parser.parse_args(argv)
    print(json.dumps(replay(load_candles(args.candles), lookback=args.lookback, delay=args.delay,
                            threshold=args.threshold, hold=args.hold, cost=args.cost,
                            trials_total=args.trials_total), sort_keys=True, indent=1))


if __name__ == '__main__':
    main()
