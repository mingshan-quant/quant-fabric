"""Frozen indicator/entry calls only; no Freqtrade engine, trades, or tuning."""
import ast
from bisect import bisect_right
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pandas as pd

START = 1775001600000
END = 1782864000000
SOURCE_START = 1773532800000
HOUR = 3600000
SOURCE_SHA = 'ae23070d44ac07677a6af9a1c8f7ee1407bf5e75cc578fbb961406b30eb13d23'


def frame(rows):
    data = pd.DataFrame(rows, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
    data['date'] = pd.to_datetime(data['date'], unit='ms', utc=True)
    return data


def frozen_instance(source, funding):
    assert hashlib.sha256(source.encode()).hexdigest() == SOURCE_SHA
    tree = ast.parse(source)
    # Only replace the interface import with an inert base; method AST is untouched.
    tree.body = [n for n in tree.body if not isinstance(n, (ast.Import, ast.ImportFrom))]
    namespace = {'pd': pd, 'IStrategy': object}
    exec(compile(tree, '<hash-bound-original-strategy>', 'exec'), namespace)
    strategy = namespace['QFCarryDevelopmentCarry']()

    def get_pair_dataframe(pair, timeframe, candle_type):
        assert (pair, timeframe, candle_type) == ('BNB/USDT:USDT', '1h', 'funding_rate')
        return funding.copy()

    strategy.dp = SimpleNamespace(get_pair_dataframe=get_pair_dataframe)
    return strategy


def indicators(source, prices, funding):
    strategy = frozen_instance(source, funding)
    data = strategy.populate_indicators(prices.copy(), {'pair': 'BNB/USDT:USDT'})
    return strategy.populate_entry_trend(data, {'pair': 'BNB/USDT:USDT'})


def decimal_trace(prices, funding):
    settlements = [int(r[0]) for r in funding]
    available = [t + HOUR for t in settlements]
    trace = []
    for row in prices:
        t = int(row[0])
        if not START <= t < END:
            continue
        j = bisect_right(available, t) - 1
        valid = j >= 3 and t - available[j] <= 7 * HOUR
        valid = valid and all(settlements[k] - settlements[k-1] == 8 * HOUR for k in range(j-2, j+1))
        rate = sum((Decimal(str(funding[k][1])) for k in range(j-2, j+1)), Decimal(0)) / 3 if valid else None
        budget = abs(rate) * Decimal(21) if rate is not None else None
        dt = datetime.fromtimestamp(t / 1000, timezone.utc)
        weekly = dt.weekday() == 0 and dt.hour == 9
        volume = Decimal(str(row[5])) > 0
        passes = budget is not None and budget >= Decimal('0.002')
        trace.append({'timestamp_ms': t, 'date': dt.isoformat(), 'weekly': weekly,
                      'funding_valid': bool(valid), 'positive_volume': volume,
                      'carry_rate': str(rate) if rate is not None else None,
                      'carry_budget': str(budget) if budget is not None else None,
                      'gate_pass': passes, 'entry': weekly and volume and passes,
                      'settlement_dates': [datetime.fromtimestamp(settlements[k] / 1000, timezone.utc).isoformat() for k in range(j-2, j+1)] if valid else [],
                      'settlement_rates': [str(funding[k][1]) for k in range(j-2, j+1)] if valid else [],
                      'latest_available_at': datetime.fromtimestamp(available[j] / 1000, timezone.utc).isoformat() if valid else None})
    return trace


def audit(snapshot):
    rows = snapshot['rows']
    source = snapshot['executed_strategy_source']
    expected = {'ohlcv': (2592, HOUR), 'mark': (2592, HOUR), 'funding': (324, 8 * HOUR)}
    components = {}
    for key, (count, step) in expected.items():
        times = [r[0] for r in rows[key]]
        assert times == list(range(SOURCE_START, END, step))
        assert len(times) == count
        components[key] = {'rows': count, 'expected_rows': count, 'gaps': 0, 'duplicates': 0,
                           'first_ms': times[0], 'last_ms': times[-1]}
    result = indicators(source, frame(rows['ohlcv']), frame(rows['funding']))
    selected = result[(result.date >= pd.Timestamp(START, unit='ms', tz='UTC')) &
                      (result.date < pd.Timestamp(END, unit='ms', tz='UTC'))]
    trace = decimal_trace(rows['ohlcv'], rows['funding'])
    assert len(selected) == len(trace) == 2184
    for (_, row), ref in zip(selected.iterrows(), trace):
        assert pd.notna(row.carry_rate) == ref['funding_valid']
        assert abs(row.carry_rate - float(ref['carry_rate'])) < 1e-16
        assert bool(row.carry_budget >= .002) == ref['gate_pass']
        assert bool(row.enter_short == 1 or row.enter_long == 1) == ref['entry']
    weekly = [r for r in trace if r['weekly']]
    # Model the native 240-hour startup trim, not an alternate research window.
    cutoff = START - 240 * HOUR
    trimmed = indicators(source, frame([r for r in rows['ohlcv'] if r[0] >= cutoff]),
                         frame([r for r in rows['funding'] if r[0] >= cutoff]))
    trimmed = trimmed[trimmed.date >= pd.Timestamp(START, unit='ms', tz='UTC')]
    for col in ('carry_rate', 'carry_budget', 'enter_short', 'enter_long'):
        pd.testing.assert_series_equal(selected[col].reset_index(drop=True), trimmed[col].reset_index(drop=True))
    assertions = 0
    for end in [r['timestamp_ms'] for r in weekly]:
        p = frame([r for r in rows['ohlcv'] if r[0] <= end])
        f = frame([r for r in rows['funding'] if r[0] <= end])
        prefix = indicators(source, p, f)
        for col in ('carry_rate', 'carry_budget', 'enter_short', 'enter_long'):
            pd.testing.assert_series_equal(result[col].iloc[:len(prefix)].reset_index(drop=True), prefix[col].reset_index(drop=True))
        assertions += 1
    return {
        'classification': 'ZERO_ELIGIBLE_WEEKLY_SIGNALS_ON_EXACT_FROZEN_INPUTS',
        'scope': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS', 'engine_rerun': False,
        'strategy_modified': False, 'new_economic_evidence': False, 'pandas_version': pd.__version__,
        'components': components,
        'funnel': {'source_price_hours': 2592, 'source_funding_settlements': 324,
                   'source_pre_research_hours': 408, 'native_startup_required_hours': 240,
                   'research_price_hours': len(trace), 'research_funding_settlements': 273,
                   'research_positive_volume_hours': sum(r['positive_volume'] for r in trace),
                   'research_valid_funding_hours': sum(r['funding_valid'] for r in trace),
                   'research_budget_pass_hours_not_entry_opportunities': sum(r['gate_pass'] for r in trace),
                   'weekly_decisions': len(weekly),
                   'weekly_valid_funding': sum(r['funding_valid'] for r in weekly),
                   'weekly_positive_volume': sum(r['positive_volume'] for r in weekly),
                   'weekly_budget_pass': sum(r['gate_pass'] for r in weekly),
                   'entry_signals': sum(r['entry'] for r in trace),
                   'native_trades': snapshot['native_summary']['total_trades'],
                   'native_rejected_signals': snapshot['native_summary']['rejected_signals']},
        'fixed_gate': {'holding_hours': 168, 'settlement_period_hours': 8,
                       'budget_rate': '0.002', 'budget_bps': '20',
                       'mean_settlement_rate_required': str(Decimal('.002') / 21),
                       'weekly_max_budget': max(Decimal(r['carry_budget']) for r in weekly).__str__()},
        'weekly_decisions': weekly,
        'verification': {'decimal_vs_original_pandas_all_hours': len(trace),
                         'startup_trim_equal': True, 'future_prefix_equal_cases': assertions},
        'limits': ['Zero under supplied frozen inputs, not independent exchange settlement truth.',
                   'No original Worker in-memory indicator frame was exported.',
                   'No alternate entry schedule, hold, threshold or strategy was evaluated.',
                   'Native 10000 vs requested 1000 is an execution-fidelity mismatch, not a dependency of the entry predicate.'],
    }


if __name__ == '__main__':
    snapshot = json.loads(Path(sys.argv[1]).read_text())
    print(json.dumps(audit(snapshot), indent=2, sort_keys=True, allow_nan=False))
