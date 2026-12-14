"""What freqtrade's own protections would have done to a set of closed trades.

The live and paper configs (qf/execution/freqtrade_consumer.py config_for) run with
no `protections` block and max_open_trades -1, so nothing in the engine pauses a
pair after a run of stop-outs or the bot after a drawdown; the 20% stop is the
project's own and acts at account level. Upstream freqtrade ships four protections
for this (CooldownPeriod, StoplossGuard, LowProfitPairs, MaxDrawdown). This replays
them over frozen trades with upstream's rules, read from freqtrade 2026.11:

- each protection runs when a taken trade closes, over taken trades that closed
  strictly after (close - lookback_period);
- StoplossGuard counts exits stop_loss / trailing_stop_loss / stoploss_on_exchange /
  liquidation whose profit is non-zero and below required_profit, globally unless
  only_per_pair, and always for the closing pair;
- LowProfitPairs sums the pair's non-zero profits; MaxDrawdown uses the default
  "ratios" mode: the largest fall of the running sum of profits from its high,
  the high floored at 0;
- a lock lasts stop_duration after the newest counted close, rounded up to the
  next candle start (a close on a boundary still adds one candle); an entry is
  refused while a lock covering it has an end later than the entry time.

Each trade is {"pair", "entry_ms", "exit_ms", "ret"} and optionally "exit_reason";
ret is the profit ratio signed for the side taken. Durations are minutes, or
candles with *_candles and --timeframe-minutes, as upstream. The replay only drops
trades: a refused entry is not replaced by another signal, which is exact for
trades in a fixed list and with no open-trade cap. It changes no config, strategy,
order or verdict.
"""
import argparse
import json
import math

SCHEMA = 'qf.protection-replay.v1'
MINUTE_MS = 60_000
STOP_EXITS = {'stop_loss', 'trailing_stop_loss', 'stoploss_on_exchange', 'liquidation'}
METHODS = {'CooldownPeriod', 'StoplossGuard', 'LowProfitPairs', 'MaxDrawdown'}


class ReplayError(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise ReplayError(reason)


def _number(value):
    return type(value) in (int, float) and type(value) is not bool and math.isfinite(value)


def _trades(rows):
    _need(type(rows) is list and rows, 'trades_empty')
    seen, out = set(), []
    for row in rows:
        _need(type(row) is dict and set(row) >= {'pair', 'entry_ms', 'exit_ms', 'ret'}, 'trade_shape')
        pair, entry, exit_, ret = row['pair'], row['entry_ms'], row['exit_ms'], row['ret']
        reason = row.get('exit_reason')
        _need(type(pair) is str and pair, 'trade_pair')
        _need(type(entry) is int and type(exit_) is int and exit_ > entry, 'trade_times')
        _need(_number(ret) and ret > -1, 'trade_ret')
        _need(reason is None or type(reason) is str, 'trade_exit_reason')
        _need((pair, entry) not in seen, 'trade_duplicate')
        seen.add((pair, entry))
        out.append(dict(pair=pair, entry=entry, exit=exit_, ret=float(ret), reason=reason))
    return sorted(out, key=lambda t: (t['entry'], t['pair']))


def _minutes(spec, name, default, timeframe):
    if name + '_candles' in spec:
        value = spec[name + '_candles']
        _need(type(value) is int and value > 0, 'protection_' + name)
        return value * timeframe
    value = spec.get(name, default)
    _need(type(value) is int and value >= 0, 'protection_' + name)
    return value


def _protections(specs, timeframe):
    _need(type(specs) is list, 'protections_shape')
    out = []
    for spec in specs:
        _need(type(spec) is dict and spec.get('method') in METHODS, 'protection_method')
        _need('unlock_at' not in spec, 'protection_unlock_at_unsupported')
        _need(spec.get('only_per_side') in (None, False), 'protection_only_per_side_unsupported')
        _need(spec.get('calculation_mode', 'ratios') == 'ratios', 'protection_equity_mode_unsupported')
        method = spec['method']
        defaults = {'StoplossGuard': (10, 0.0), 'LowProfitPairs': (1, 0.0), 'MaxDrawdown': (1, 0.0)}
        limit, profit = defaults.get(method, (1, 0.0))
        p = dict(method=method,
                 lookback=_minutes(spec, 'lookback_period', 60, timeframe) * MINUTE_MS,
                 stop=_minutes(spec, 'stop_duration', 60, timeframe) * MINUTE_MS,
                 limit=spec.get('trade_limit', limit),
                 required=spec.get('required_profit', profit),
                 allowed=spec.get('max_allowed_drawdown', 0.0),
                 per_pair_only=spec.get('only_per_pair', False))
        _need(type(p['limit']) is int and p['limit'] >= 0, 'protection_trade_limit')
        _need(_number(p['required']) and _number(p['allowed']), 'protection_threshold')
        _need(type(p['per_pair_only']) is bool, 'protection_only_per_pair')
        out.append(p)
    return out


def _drawdown(profits):
    total = high = worst = 0.0
    for value in profits:
        total += value
        high = max(high, total)
        worst = max(worst, high - total)
    return worst


def _evaluate(p, closed, pair, now):
    """Locks a protection raises when a trade on `pair` closes at `now`: (scope, end)."""
    window = [t for t in closed if t['exit'] > now - p['lookback']]
    mine = [t for t in window if t['pair'] == pair]
    locks = []
    if p['method'] == 'CooldownPeriod':
        if mine:
            locks.append((pair, max(t['exit'] for t in mine) + p['stop']))
    elif p['method'] == 'StoplossGuard':
        def stops(rows):
            return [t for t in rows if t['reason'] in STOP_EXITS and t['ret'] and t['ret'] < p['required']]
        scopes = [(pair, stops(mine))]
        if not p['per_pair_only']:
            scopes.append(('*', stops(window)))
        for scope, rows in scopes:
            if rows and len(rows) >= p['limit']:
                locks.append((scope, max(t['exit'] for t in rows) + p['stop']))
    elif p['method'] == 'LowProfitPairs':
        if mine and len(mine) >= p['limit'] and sum(t['ret'] for t in mine if t['ret']) < p['required']:
            locks.append((pair, max(t['exit'] for t in mine) + p['stop']))
    elif p['method'] == 'MaxDrawdown':
        if window and len(window) >= p['limit']:
            ordered = sorted(window, key=lambda t: t['exit'])
            if _drawdown(t['ret'] for t in ordered) > p['allowed']:
                locks.append(('*', ordered[-1]['exit'] + p['stop']))
    return locks


def _candle_end(ms, timeframe_ms):
    return ms - ms % timeframe_ms + timeframe_ms


def _summary(trades):
    rets = [t['ret'] for t in trades]
    ordered = [t['ret'] for t in sorted(trades, key=lambda t: t['exit'])]
    return dict(trades=len(rets), sum_ret=sum(rets),
                mean_ret=sum(rets) / len(rets) if rets else None,
                max_drawdown_ratio_sum=_drawdown(ordered))


def replay(rows, specs, timeframe_minutes=60):
    _need(type(timeframe_minutes) is int and timeframe_minutes > 0, 'timeframe_minutes')
    trades = _trades(rows)
    protections = _protections(specs, timeframe_minutes)
    tf = timeframe_minutes * MINUTE_MS
    events = sorted([(t['exit'], 0, i) for i, t in enumerate(trades)] +
                    [(t['entry'], 1, i) for i, t in enumerate(trades)])  # closes before entries
    taken, refused, closed, locks = set(), {}, [], []
    raised = {p['method']: 0 for p in protections}
    for now, kind, i in events:
        t = trades[i]
        if kind == 1:
            blocking = [(m, s) for s, end, m in locks if end > now and s in ('*', t['pair'])]
            if blocking:
                refused[i] = blocking[0][0]
            else:
                taken.add(i)
        elif i in taken:
            closed.append(t)
            for p in protections:
                for scope, until in _evaluate(p, closed, t['pair'], now):
                    locks.append((scope, _candle_end(until, tf), p['method']))
                    raised[p['method']] += 1
    kept = [trades[i] for i in sorted(taken)]
    dropped = [trades[i] for i in sorted(refused)]
    by = {}
    for i, method in refused.items():
        row = by.setdefault(method, dict(refused=0, refused_sum_ret=0.0))
        row['refused'] += 1
        row['refused_sum_ret'] += trades[i]['ret']
    before, after = _summary(trades), _summary(kept)
    return dict(schema=SCHEMA, timeframe_minutes=timeframe_minutes, before=before, after=after,
                refused=len(dropped), refused_sum_ret=sum(t['ret'] for t in dropped),
                sum_ret_change=after['sum_ret'] - before['sum_ret'],
                locks_raised=raised, refused_by_method=by,
                missing_exit_reason=sum(t['reason'] is None for t in trades),
                kind='DROP_ONLY_REPLAY_NO_SUBSTITUTE_SIGNALS')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('trades', help='JSON list of {"pair", "entry_ms", "exit_ms", "ret", "exit_reason"?}')
    parser.add_argument('protections', help='JSON list in freqtrade "protections" format')
    parser.add_argument('--timeframe-minutes', type=int, default=60)
    args = parser.parse_args(argv)
    with open(args.trades, encoding='utf-8') as handle:
        rows = json.load(handle)
    with open(args.protections, encoding='utf-8') as handle:
        specs = json.load(handle)
    print(json.dumps(replay(rows, specs, args.timeframe_minutes), sort_keys=True, indent=1))


if __name__ == '__main__':
    main()
