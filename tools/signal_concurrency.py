"""How much of a set of trades is really one bet on the same move (#1335 gap 7).

Sizing in qf/risk treats each signal on its own (weight = net edge / 2 sigma) and
has no covariance, correlation or beta cap. When several pairs fire in the same
hour, mostly as same-direction momentum longs, their returns move together and
the basket carries more risk than the per-trade sizing assumed. This reads closed
trades and measures that: trades are grouped by entry hour, the intraclass
correlation of returns inside a group is estimated against the pooled mean, and
each group of n counts as n / (1 + (n - 1) rho) effective bets. The basket's
volatility is sqrt(1 + (n - 1) rho) times what independent sizing assumed.

Each trade is {"pair", "entry_ms", "exit_ms", "ret"} with ret signed for the side
taken, so a short that made money is positive. It reads frozen trades only and
changes no sizing, strategy, order or verdict.
"""
import argparse
import json
import math

SCHEMA = 'qf.signal-concurrency.v1'
HOUR_MS = 3_600_000


class ConcurrencyError(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise ConcurrencyError(reason)


def _number(value):
    return type(value) in (int, float) and type(value) is not bool and math.isfinite(value)


def _trades(rows):
    _need(type(rows) is list and rows, 'trades_empty')
    seen, out = set(), []
    for row in rows:
        _need(type(row) is dict and set(row) >= {'pair', 'entry_ms', 'exit_ms', 'ret'}, 'trade_shape')
        pair, entry, exit_, ret = row['pair'], row['entry_ms'], row['exit_ms'], row['ret']
        _need(type(pair) is str and pair, 'trade_pair')
        _need(type(entry) is int and type(exit_) is int and exit_ > entry, 'trade_times')
        _need(_number(ret) and ret > -1, 'trade_ret')
        _need((pair, entry) not in seen, 'trade_duplicate')
        seen.add((pair, entry))
        out.append((pair, entry, exit_, float(ret)))
    return out


def _max_open(trades):
    edges = sorted([(e, 1) for _, e, _, _ in trades] + [(x, -1) for _, _, x, _ in trades])
    best = now = 0
    for _, step in edges:  # an exit at t is sorted before an entry at t
        now += step
        best = max(best, now)
    return best


def measure(rows):
    trades = _trades(rows)
    groups = {}
    for pair, entry, _, ret in trades:
        groups.setdefault(entry // HOUR_MS, []).append(ret)
    rets = [t[3] for t in trades]
    n = len(rets)
    mean = sum(rets) / n
    var = sum((r - mean) ** 2 for r in rets) / (n - 1) if n > 1 else 0.0
    sizes = [len(g) for g in groups.values()]
    multi = [g for g in groups.values() if len(g) > 1]
    rho, status = None, 'OK'
    pairs_count = sum(len(g) * (len(g) - 1) for g in multi)
    if not multi:
        status = 'NO_SIMULTANEOUS_TRADES'
    elif var == 0:
        status = 'ZERO_VARIANCE'
    else:
        # Intraclass correlation: cross-products of deviations inside each group.
        cross = sum((sum(r - mean for r in g)) ** 2 - sum((r - mean) ** 2 for r in g) for g in multi)
        rho = max(-1.0, min(1.0, cross / (pairs_count * var)))
    def effective(size):
        if rho is None or size == 1:
            return float(size)
        denom = 1 + (size - 1) * rho
        return size / denom if denom > 0 else float('inf')
    worst = max(sizes)
    return dict(
        schema=SCHEMA, status=status, trades=n, entry_hours=len(groups),
        share_in_simultaneous=sum(len(g) for g in multi) / n,
        largest_entry_hour=worst, max_open_at_once=_max_open(trades),
        mean_ret=mean, stdev_ret=math.sqrt(var), within_hour_correlation=rho,
        effective_bets=sum(effective(s) for s in sizes) if rho is not None else None,
        largest_hour_vol_multiple=math.sqrt(max(0.0, 1 + (worst - 1) * rho)) if rho is not None else None,
        kind='ENTRY_HOUR_GROUPS_POOLED_MEAN_NOT_A_COVARIANCE_MATRIX')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('trades', help='JSON list of {"pair", "entry_ms", "exit_ms", "ret"}')
    args = parser.parse_args(argv)
    with open(args.trades, encoding='utf-8') as handle:
        rows = json.load(handle)
    print(json.dumps(measure(rows), sort_keys=True, indent=1))


if __name__ == '__main__':
    main()
