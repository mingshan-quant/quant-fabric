"""Compare a frozen, unsigned coarse block with a bounded fast evaluator.

The caller prepares the native contexts in scratch storage using the ordinary
historical runner. This tool uses the SDK result as the reference and returns
comparisons to the caller without registering or selecting research candidates.
"""
from collections import defaultdict
from decimal import Decimal
from threading import Thread
from time import perf_counter, process_time

from producer import generated_history_supply as supply
from producer.generated_history_supply import (
    _SCREEN_HOUR_MS as HOUR_MS, _ScreenUnsupported as Unsupported, _screen_calculate as _calculate,
    _screen_entries as _entries, _screen_funding_prefix as funding_prefix, _screen_read_market as _read_market,
)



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
