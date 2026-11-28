"""Compare a frozen, unsigned coarse block with a bounded fast evaluator.

The caller prepares the native contexts in scratch storage using the ordinary
historical runner. This tool uses the SDK result as the reference and returns
comparisons to the caller without registering or selecting research candidates.
"""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
import gzip
import json
from pathlib import Path
from threading import Thread
from time import perf_counter, process_time

import ccxt
from freqtrade.exchange import amount_to_contract_precision
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from producer import generated_history_supply as supply, research_funding_clock
from tools.research_null_compare import HOUR_MS, funding_between, funding_prefix


class Unsupported(ValueError):
    """A prepared SDK run is outside this comparator's supported scope."""


def _milliseconds(timestamp):
    return int(datetime.fromisoformat(timestamp.replace('Z', '+00:00')).timestamp() * 1000)


def _signal(stamps, candles, settings, start, end):
    if not np.all(np.diff(stamps) == HOUR_MS):
        raise Unsupported('non_contiguous_hourly_candles')
    result = np.zeros(len(stamps), dtype=bool)
    eligible = np.flatnonzero((stamps >= start + HOUR_MS)
                              & (stamps + settings['hold_hours'] * HOUR_MS < end))
    if not len(eligible):
        return result
    # The strategy shifts to the prior closed bar and Freqtrade consumes the
    # resulting entry flag on the next bar after that signal.
    observed = eligible - 2
    lookback = settings['lookback_hours']
    if observed[0] < lookback:
        raise Unsupported('missing_signal_warmup')
    close = candles[:, 3]
    if settings.get('signal_kind') == 'near_high_ratio':
        peaks = sliding_window_view(candles[:, 1], lookback).max(axis=1)
        result[eligible] = close[observed] / peaks[observed - lookback + 1] >= settings['threshold']
    else:
        result[eligible] = close[observed] / close[observed - lookback] - 1 > settings['threshold']
    return result


def _entries(signal, hold):
    possible = np.flatnonzero(signal)
    cursor = 0
    entries = []
    while cursor < len(possible):
        entry = int(possible[cursor])
        entries.append(entry)
        # Native backtesting checks an entry before closing the existing trade
        # on this candle. It can next enter strictly after its exit candle.
        cursor = int(np.searchsorted(possible, entry + hold, side='right'))
    return np.asarray(entries, dtype=np.int64)


def _read_market(context, config, pair):
    data = Path(config['datadir'])
    binding = context['request']['binding']
    stem = pair.replace('/', '_').replace(':', '_')
    filename = f'{stem}-1h-futures.json.gz'
    pin = context['plan']['data_files'][filename]
    path = supply.history.pinned(dict(pin, path=str(data / 'futures' / filename)), limit=16_000_000)
    with gzip.open(path, 'rb') as source:
        rows = json.load(source)
    stamps = np.asarray([row[0] for row in rows], dtype=np.int64)
    candles = np.asarray([row[1:] for row in rows], dtype=float)
    if not len(stamps) or not np.isfinite(candles).all() or (candles[:, :4] <= 0).any():
        raise Unsupported('missing_or_invalid_price')
    settled = research_funding_clock.load_events(binding['research_funding_clock']['contract'])[pair]
    bounded = [(at, rate * mark) for at, rate, mark in settled if stamps[0] <= at <= stamps[-1]]
    if not bounded:
        raise Unsupported('missing_settlements_on_price_grid')
    prefix = funding_prefix(stamps, *zip(*bounded))
    symbol = pair.split('/')[0] + 'USDT'
    metadata, = [row for row in json.loads(context['cache'].raw)['symbols'] if row['symbol'] == symbol]
    market = ccxt.binance({'options': {'defaultType': 'future'}}).parse_market(metadata)
    if market['symbol'] != pair:
        raise Unsupported('different_market_metadata')
    return stamps, candles, prefix, market


def _stake(prices, market, desired, reserve):
    limits = market['limits']
    contract = market['contractSize']
    # This models the SDK's 1x isolated long branch, including the -5% minimum
    # stake calculation and wallet's 30% upward adjustment limit.
    min_cost = (limits['cost']['min'] or 0) * contract * min(1.5, reserve / .95)
    min_amount = (limits['amount']['min'] or 0) * contract * prices * reserve
    maximum = np.minimum((limits['cost']['max'] or np.inf) * contract,
                         (limits['amount']['max'] or np.inf) * contract * prices)
    minimum = np.maximum(min_cost, min_amount)
    allowed = (minimum <= 1.3 * desired) & (minimum <= maximum)
    return allowed, np.minimum(np.maximum(desired, minimum), maximum)


def _calculate(config, settings, binding, market_data, minimum_trades):
    kind = settings.get('signal_kind', 'past_return')
    if kind not in {'near_high_ratio', 'past_return'} or config.get('timeframe_detail'):
        raise Unsupported('signal_or_detail_timeframe')
    if config.get('protections') or config.get('position_adjustment_enable'):
        raise Unsupported('protections_or_position_adjustment')
    stamps, candles, funding, market = market_data
    if not market['contractSize'] or not market['precision']['amount']:
        raise Unsupported('missing_amount_precision')
    start = _milliseconds(binding['backtest_valuation_grid']['start'])
    end = _milliseconds(settings['end'])
    prices = candles[:, 0]
    eligible, amounts = _stake(prices, market, config['stake_amount'],
                               1 + config.get('amount_reserve_percent', .05))
    signal = _signal(stamps, candles, settings, start, end)
    hold = settings['hold_hours']
    entries = _entries(signal & eligible, hold)
    exits = entries + hold
    low = candles[:, 2]
    if any(low[i:i + hold + 1].min() <= prices[i] * .01 for i in entries):
        raise Unsupported('intrabar_stop_scope')
    quantity = np.asarray([amount_to_contract_precision(float(amounts[i] / prices[i]),
                          market['precision']['amount'], ccxt.TICK_SIZE, market['contractSize']) for i in entries])
    if (quantity <= 0).any():
        raise Unsupported('amount_rounds_to_zero')
    opening, closing = prices[entries], prices[exits]
    settlement = -quantity * funding_between(funding, entries, exits)
    net = quantity * (closing - opening - config['fee'] * (opening + closing)) + settlement
    # With one slot, the sum of all losing fills bounds the free wallet from
    # below. If the largest modeled stake might hit it, retain SDK semantics.
    balance_floor = min(config['dry_run_wallet'], config['available_capital']) + np.minimum(net, 0).sum()
    if balance_floor * config.get('tradable_balance_ratio', .99) <= float(amounts[entries].max(initial=0)):
        raise Unsupported('possible_wallet_cap')
    pnl = sum((Decimal(str(round(float(n), 8))) for n in net), Decimal(0))
    verdict = 'INSUFFICIENT' if len(entries) < minimum_trades else 'ADVANCE' if pnl > 0 else 'REJECT'
    return pnl, verdict, list(zip(stamps[entries].tolist(), stamps[exits].tolist(), quantity.tolist()))


def compare_blocks(contexts, *, minimum_trades, capture_native=None):
    """Run native and shadow on the same prepared inputs in the no-egress worker.

    Contexts are obtained from ``freqai_historical_run._build`` in scratch
    storage. The native evaluator owns trade accounting and the trial verdict.
    A shadow failure is reported against that existing SDK result. Pass
    ``capture_native(trial, canonical_bytes)`` to retain the full SDK receipt.
    """
    groups = defaultdict(list)
    for context in contexts:
        request = context['request']
        _, _, shared = supply._configured_member(request)
        groups[supply.core.digest(shared)].append(context)
    comparisons = []
    timings = defaultdict(float)
    for group in groups.values():
        native = {}
        first = group[0]
        server = supply.public_market_proxy_v1.Server(('127.0.0.1', first['cache_port']), first['cache'])
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': .05}, daemon=True)
        thread.start()
        try:
            started, wall = process_time(), perf_counter()
            supply._evaluate_block([item['request'] for item in group], minimum_trades=minimum_trades,
                                   has_result=native.__contains__, emit=native.__setitem__)
            timings['sdk_cpu_seconds'] += process_time() - started
            timings['sdk_wall_seconds'] += perf_counter() - wall
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
        market_data = None
        for context in group:
            request = context['request']
            trial, settings, (config, _, binding, _) = supply._configured_member(request)
            result = native[trial]
            if capture_native is not None:
                capture_native(trial, supply.core.canonical(result))
            native_net = sum((Decimal(str(t['profit_abs'])) for t in result['trades']), Decimal(0))
            native_rows = [(t['open_timestamp'], t['close_timestamp'], t['amount']) for t in result['trades']]
            report = dict(trial=trial, sdk_state=result['state'], sdk_net=str(native_net), sdk_trades=len(native_rows))
            started, wall = process_time(), perf_counter()
            try:
                if market_data is None:
                    market_data = _read_market(context, config, config['exchange']['pair_whitelist'][0])
                net, verdict, rows = _calculate(config, settings, binding, market_data, minimum_trades)
            except (ValueError, KeyError, OSError) as error:
                report.update(comparison='UNSUPPORTED', reason=str(error))
            else:
                difference = abs(net - native_net)
                matched = verdict == result['state'] and rows == native_rows and difference <= Decimal('0.005')
                report.update(comparison='MATCH' if matched else 'MISMATCH', shadow_state=verdict,
                              shadow_trades=len(rows), absolute_net_difference=str(difference),
                              same_trade_clocks_and_sizes=rows == native_rows)
            finally:
                timings['shadow_cpu_seconds'] += process_time() - started
                timings['shadow_wall_seconds'] += perf_counter() - wall
            comparisons.append(report)
    return dict(candidates=comparisons, timings=dict(timings))
