"""Would a post-only entry have filled, and was it worth it (#1335 gap 3)?

Live entries are one-minute limit orders at our own best price with no post-only
flag (qf/execution/freqtrade_consumer.py), so a share of them pay the taker fee.
This replays 1-minute candles to compare, at each decision minute, a taker entry
at that close with a resting post-only order at the close less an offset that
waits a set number of minutes. The order counts as filled only when a later
candle trades strictly through its price (touch-only fills are reported apart as
the optimistic bound); a filled order is then held to the same exit as the taker
arm, so the comparison carries the adverse selection that makes resting orders
fill when price is about to move against them. Missed orders trade nothing.

Candles are [open_ms, open, high, low, close]. It reads frozen candles only and
changes no order type, strategy or verdict.
"""
import argparse
import json
import math

SCHEMA = 'qf.maker-fill-replay.v1'
MINUTE_MS = 60_000


class ReplayError(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise ReplayError(reason)


def _number(value):
    return type(value) in (int, float) and type(value) is not bool and math.isfinite(value)


def _series(rows):
    _need(type(rows) is list and rows, 'candles_empty')
    out = {}
    for row in rows:
        _need(type(row) is list and len(row) == 5 and type(row[0]) is int and all(map(_number, row[1:])),
              'candle_shape')
        t, o, h, l, c = row
        _need(t % MINUTE_MS == 0 and 0 < l <= min(o, c) and max(o, c) <= h, 'candle_value')
        _need(t not in out, 'candle_duplicate')
        out[t] = (float(h), float(l), float(c))
    return out


def _mean(values):
    return sum(values) / len(values) if values else None


def replay(candles, *, side='long', offset_bp=0.0, wait=1, hold=60, every=1, maker_fee=0.0002, taker_fee=0.0005):
    _need(side in ('long', 'short'), 'param_side')
    for name, value in (('wait', wait), ('hold', hold), ('every', every)):
        _need(type(value) is int and value >= 1, 'param_' + name)
    _need(hold > wait, 'param_hold_not_after_wait')
    for name, value in (('offset_bp', offset_bp), ('maker_fee', maker_fee), ('taker_fee', taker_fee)):
        _need(_number(value) and 0 <= value < 10_000, 'param_' + name)
    _need(type(candles) is dict and candles, 'candles_empty')
    sign = 1 if side == 'long' else -1
    taker, maker, maker_touch, base_filled, skipped, decisions = [], [], [], [], 0, 0
    filled = touched = 0
    for pair in sorted(candles):
        bars = _series(candles[pair])
        for t in sorted(bars)[::every]:
            needed = [t + k * MINUTE_MS for k in range(hold + 1)]
            if any(m not in bars for m in needed):
                skipped += 1
                continue
            decisions += 1
            ref, out = bars[t][2], bars[t + hold * MINUTE_MS][2]
            move = sign * (out / ref - 1)
            taker.append(move - 2 * taker_fee)  # exit assumed taker on both arms
            price = ref * (1 - sign * offset_bp / 10_000)
            window = [bars[t + k * MINUTE_MS] for k in range(1, wait + 1)]
            through = any((l < price) if sign > 0 else (h > price) for h, l, _ in window)
            touch = through or any((l <= price) if sign > 0 else (h >= price) for h, l, _ in window)
            leg = sign * (out / price - 1) - maker_fee - taker_fee
            if through:
                filled += 1
                maker.append(leg)
                base_filled.append(move)
            if touch:
                touched += 1
                maker_touch.append(leg)
    _need(decisions, 'no_complete_window')
    base_all = _mean([v + 2 * taker_fee for v in taker])
    per_decision = lambda legs: sum(legs) / decisions
    return dict(
        schema=SCHEMA,
        params=dict(side=side, offset_bp=offset_bp, wait=wait, hold=hold, every=every,
                    maker_fee=maker_fee, taker_fee=taker_fee),
        decisions=decisions, skipped_for_missing_minutes=skipped,
        fill_rate_strict=filled / decisions, fill_rate_touch=touched / decisions,
        taker_net_per_decision=_mean(taker),
        maker_net_per_decision_strict=per_decision(maker),
        maker_net_per_decision_touch=per_decision(maker_touch),
        maker_net_per_fill_strict=_mean(maker),
        adverse_selection_strict=(_mean(base_filled) - base_all) if base_filled else None,
        kind='CANDLE_THROUGH_FILL_NO_QUEUE_EXIT_AS_TAKER')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('candles', help='JSON {pair: [[open_ms, open, high, low, close], ...]} of 1-minute candles')
    parser.add_argument('--side', choices=('long', 'short'), default='long')
    parser.add_argument('--offset-bp', type=float, default=0.0)
    parser.add_argument('--wait', type=int, default=1, help='minutes the post-only order rests')
    parser.add_argument('--hold', type=int, default=60, help='minutes from decision to exit, both arms')
    parser.add_argument('--every', type=int, default=1, help='take every Nth minute as a decision')
    parser.add_argument('--maker-fee', type=float, default=0.0002)
    parser.add_argument('--taker-fee', type=float, default=0.0005)
    args = parser.parse_args(argv)
    with open(args.candles, encoding='utf-8') as handle:
        candles = json.load(handle)
    print(json.dumps(replay(candles, side=args.side, offset_bp=args.offset_bp, wait=args.wait, hold=args.hold,
                            every=args.every, maker_fee=args.maker_fee, taker_fee=args.taker_fee),
                     sort_keys=True, indent=1))


if __name__ == '__main__':
    main()
