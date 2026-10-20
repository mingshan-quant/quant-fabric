"""Independent proposal, not installed: native facts adjacent to strict cashflow.

Caller supplies bounded, losslessly decoded export/metadata and the strategy bytes
from that SAME pinned archive. runtime_version must come from the existing bound
runtime audit, never from task/config fallback. This function does not authenticate
its caller, archives, task claims, Worker sources, or runtime generations.
Supported task scope: one strategy, static pairs, fixed stake, positive finite max,
date-date UTC timerange, whole-minute timeframe, Freqtrade 2026.8.
check_execution_v2 is an explicit 2026.9 native-facts-only candidate. It does not
qualify the unchanged 2026.8 cashflow engine for a different runtime.
"""
import hashlib
import re
from datetime import datetime, timezone
from decimal import Context, localcontext

from qf_research_cashflow import (
    CashflowError, _number, build_cashflow_evidence, native_profit_fields_for_json,
)


class FactError(ValueError):
    def __init__(self, field, quality='MISMATCH'):
        self.field, self.quality = field, quality


def need(condition, field, quality='MISMATCH'):
    if not condition:
        raise FactError(field, quality)


def integer(value, field):
    need(type(value) is int and 0 <= value <= 10**15, field)
    return value


def number(obj, key):
    need(key in obj and obj[key] is not None, key, 'UNKNOWN')
    return _number(obj[key], key)


def cli_float(value, field):
    # Exact existing CLI/native float projection, NOT a monetary tolerance.
    return _number(float(_number(value, field)), field + '.float_projection')


def check_execution(export, metadata, params, strategy, embedded_strategy,
                    runtime_version, *, summary=None, expected_run_seconds=None):
    """Return separate fact qualities and unchanged strict cashflow evidence."""
    need(all(isinstance(value, dict) for value in (export, metadata, params)) and
         isinstance(export.get('strategy'), dict), 'object_envelope', 'INVALID')
    with localcontext(Context(prec=256)):
        return _check(export, metadata, params, strategy, embedded_strategy,
                      runtime_version, summary, expected_run_seconds)


NATIVE_FACTS_V2_SCHEMA = 'qf_native_execution_contract_v2'
FREQTRADE_2026_9_COMMIT = '1f394eaebc2f46a83d26971388628707802f8602'
FREQTRADE_2026_9_PROJECT_BOT_SHA256 = '74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'


def check_execution_v2(export, metadata, params, strategy, embedded_strategy,
                       runtime_version, *, execution_contract, runtime_identity,
                       summary=None, expected_run_seconds=None):
    """Check pinned 2026.9 native facts without asserting qualified cashflows.

    execution_contract is an explicit request, not an acceptance or resource.
    runtime_identity must come from the same externally bound runtime audit as
    runtime_version. This pure checker compares those facts; it cannot attest
    their acquisition, task custody or installation. No config fallback exists.
    The old public check_execution entry and every old cashflow contract stay
    unchanged. Monetary evidence for this new version remains UNKNOWN.
    """
    need(all(isinstance(value, dict) for value in (export, metadata, params)) and
         isinstance(export.get('strategy'), dict), 'object_envelope', 'INVALID')
    expected = {
        'schema': NATIVE_FACTS_V2_SCHEMA,
        'freqtrade_version': '2026.9',
        'source_commit': FREQTRADE_2026_9_COMMIT,
        'freqtradebot_sha256': FREQTRADE_2026_9_PROJECT_BOT_SHA256,
    }
    need(type(execution_contract) is dict and execution_contract == expected,
         'native_execution_contract_v2', 'INVALID')
    with localcontext(Context(prec=256)):
        result = _check(export, metadata, params, strategy, embedded_strategy,
                        runtime_version, summary, expected_run_seconds,
                        version_profile=expected, runtime_identity=runtime_identity)
    result['execution_contract'] = dict(expected)
    result['cashflow_qualification'] = 'NOT_QUALIFIED_FOR_2026.9'
    return result


NATIVE_FACTS_V3_SCHEMA = 'qf_native_execution_contract_v3'
CASHFLOW_V2_SHA256 = 'bbcbf592c293724ced013d6cbce243e949ec30c61d61959e24da6939eabe4603'


def check_execution_v3(export, metadata, params, strategy, embedded_strategy,
                       runtime_version, *, execution_contract, runtime_identity,
                       summary=None, expected_run_seconds=None):
    """Explicit native/cashflow2026.9 branch. Old entry and v2 stay strict.

    External task/archive/install binding, technical qualification and applicable
    independent governance remain required. This pure arithmetic consumer is
    not a resource, financial admission or signed acceptance.
    """
    from pathlib import Path
    import qf_native_cashflow_v2 as cash_v2
    need(hashlib.sha256(Path(cash_v2.__file__).read_bytes()).hexdigest() ==
         CASHFLOW_V2_SHA256, 'cashflow_v2_source', 'MISMATCH')
    need(all(isinstance(value, dict) for value in (export, metadata, params)) and
         isinstance(export.get('strategy'), dict), 'object_envelope', 'INVALID')
    expected = dict(cash_v2.PROFILE, schema=NATIVE_FACTS_V3_SCHEMA,
                    cashflow_schema=cash_v2.SCHEMA,
                    freqtradebot_sha256=FREQTRADE_2026_9_PROJECT_BOT_SHA256)
    need(type(execution_contract) is dict and execution_contract == expected,
         'native_execution_contract_v3', 'INVALID')
    def builder():
        return cash_v2.build_cashflow_evidence_v2(export, strategy, params,
            runtime_version=runtime_version, runtime_identity=runtime_identity)
    with localcontext(Context(prec=256)):
        result = _check(export, metadata, params, strategy, embedded_strategy,
                        runtime_version, summary, expected_run_seconds,
                        version_profile=expected, runtime_identity=runtime_identity,
                        cashflow_builder=builder)
    result['execution_contract'] = dict(expected)
    result['cashflow_qualification'] = 'CANDIDATE_MINIFIED_NATIVE_ARITHMETIC_NOT_ECONOMIC_ADMISSION'
    cash=result['cashflow']
    result['fee_observation'] = ('RECONCILED_MINIFIED_NATIVE_LEGS' if cash['valid'] and cash['complete'] and cash['count']['emitted']
        else 'NOT_OBSERVED_NO_TRADES' if cash['valid'] and cash['complete'] else 'UNRECONCILED')
    return result


def _unqualified_cashflow(version_profile):
    # Never invoke the 2026.8 calculator under a new runtime, even if a caller
    # supplies an old cashflow contract. Missing qualification is not fee=0.
    return {
        'schema': 'qf_native_cashflow_not_qualified_v1',
        'status': 'UNKNOWN', 'valid': False, 'complete': False,
        'count': {'observed': None, 'declared': None, 'emitted': 0},
        'totals': None, 'trades': [], 'transactions': [],
        'errors': [{'code': 'cashflow_version_not_qualified',
                    'field': 'freqtrade_version'}],
        'runtime_version': version_profile['freqtrade_version'],
        'source_commit': version_profile['source_commit'],
        'legacy_engine_version': '2026.8',
        'independent_acceptance': False, 'live_trading_authorized': False,
    }


def _check(export, metadata, params, strategy, embedded_strategy,
           runtime_version, summary, expected_run_seconds, *,
           version_profile=None, runtime_identity=None, cashflow_builder=None):
    checks, observed = {}, {}

    def record(group, operation):
        try:
            operation()
            checks[group] = {'quality': 'MATCH'}
        except FactError as exc:
            checks[group] = {'quality': exc.quality, 'field': exc.field}
        except CashflowError as exc:
            checks[group] = {'quality': exc.status, 'field': exc.field, 'code': exc.code}
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
            checks[group] = {'quality': 'UNKNOWN', 'field': group + '.missing_or_unsupported'}

    native = (export.get('strategy') or {}).get(strategy) or {}
    meta = metadata.get(strategy) or {}
    contract = params.get('cashflow_evidence_contract') or {}
    pairs = params.get('pairs') or [params.get('pair')]

    def identity():
        need(set(export['strategy']) == set(metadata) == {strategy}, 'strategy_set')
        need(native['strategy_name'] == strategy, 'strategy_name')
        need(type(embedded_strategy) is bytes and
             hashlib.sha256(embedded_strategy).hexdigest() == params['strategy_artifact_sha256'],
             'embedded_strategy_sha256')
        need(isinstance(meta.get('run_id'), str) and
             re.fullmatch('[0-9a-f]{40,64}', meta['run_id']), 'run_id')
        observed['run_id'] = meta['run_id']
    record('strategy_bytes_and_metadata', identity)

    def version():
        need(runtime_version is not None, 'bound_runtime_audit.version', 'UNKNOWN')
        if version_profile is None:
            need(runtime_version == contract['freqtrade_version'] == '2026.8', 'runtime_version')
        else:
            need(runtime_version == contract['freqtrade_version'] ==
                 version_profile['freqtrade_version'], 'runtime_version')
            need(type(runtime_identity) is dict,
                 'bound_runtime_audit.identity', 'UNKNOWN')
            for key in ('freqtrade_version', 'source_commit', 'freqtradebot_sha256'):
                need(key in runtime_identity and runtime_identity[key] is not None,
                     'bound_runtime_audit.' + key, 'UNKNOWN')
                need(runtime_identity[key] == version_profile[key],
                     'bound_runtime_audit.' + key)
        if cashflow_builder is not None:
            for key in ('trade_model_sha256', 'exchange_sha256', 'backtesting_sha256'):
                need(key in runtime_identity and runtime_identity[key] is not None,
                     'bound_runtime_audit.' + key, 'UNKNOWN')
                need(runtime_identity[key] == version_profile[key], 'bound_runtime_audit.' + key)
        if 'freqtrade_version' in native:
            need(native['freqtrade_version'] == runtime_version, 'native.freqtrade_version')
        observed['runtime_version'] = runtime_version
    record('runtime_version_consistency_only', version)

    def dimensions():
        need(isinstance(pairs, list) and pairs and
             all(isinstance(p, str) and p for p in pairs), 'requested_static_pairs', 'UNKNOWN')
        actual = native['pairlist']
        need(isinstance(actual, list) and len(actual) == len(set(actual)) and
             set(actual) == set(pairs), 'native.pairlist')
        need(native['trading_mode'] == params['market_type'] == contract['market_type'], 'market')
        need(native['stake_currency'] == contract['stake_currency'], 'stake_currency')
        for key in ('timeframe', 'timerange'):
            need(native[key] == params[key], 'native.' + key)
        need(meta['timeframe'] == native['timeframe'], 'metadata.timeframe')
        # Official absent-config defaults differ: metadata None, strategy stats "".
        need(meta.get('timeframe_detail') == native.get('timeframe_detail') or
             (meta.get('timeframe_detail') is None and native.get('timeframe_detail') == ''),
             'timeframe_detail')
        if params.get('timeframe_detail') is not None:
            need(native.get('timeframe_detail') == params['timeframe_detail'], 'requested.timeframe_detail')
        observed['pairs'] = sorted(actual)
    record('requested_dimensions', dimensions)

    def windows():
        timerange = params['timerange']
        need(isinstance(timerange, str) and re.fullmatch('[0-9]{8}-[0-9]{8}', timerange),
             'date_date_timerange_scope', 'UNKNOWN')
        bounds = [int(datetime.strptime(v, '%Y%m%d').replace(tzinfo=timezone.utc).timestamp()) * 1000
                  for v in timerange.split('-')]
        start, end = [integer(native[k], 'stats.' + k)
                      for k in ('backtest_start_ts', 'backtest_end_ts')]
        need(bounds[0] <= start < end <= bounds[1], 'native.market_window_ms')
        for key in ('backtest_start_ts', 'backtest_end_ts'):
            need(integer(meta[key], 'metadata.' + key) * 1000 == native[key],
                 'metadata.seconds_to_stats_milliseconds.' + key)
        run_start, run_end = [integer(native[k], k)
                              for k in ('backtest_run_start_ts', 'backtest_run_end_ts')]
        need(0 < run_start <= run_end, 'native.run_seconds')
        need(integer(meta['backtest_start_time'], 'metadata.run_seconds') == run_start,
             'metadata.run_start_seconds')
        if expected_run_seconds is not None:
            low, high = expected_run_seconds
            need(integer(low, 'run_lower') <= run_start <= run_end <= integer(high, 'run_upper'),
                 'external_execution_envelope_seconds')
        observed['market_window_ms'] = [start, end]
        observed['requested_window_ms'] = bounds
        observed['window_relation'] = 'BOUNDARIES_EQUAL' if [start, end] == bounds else 'CONTAINED'
        observed['run_window_seconds'] = [run_start, run_end]
    record('time_units_and_windows', windows)

    def settings():
        stake = number(native, 'stake_amount')
        need(stake > 0 and stake == cli_float(params['stake_amount'], 'params.stake_amount'), 'stake_setting')
        configured = integer(native['max_open_trades_setting'], 'max_open_trades_setting')
        requested = integer(params['max_open_trades'], 'params.max_open_trades')
        need(requested > 0 and configured == requested, 'max_open_trades_setting')
        need(integer(native['max_open_trades'], 'max_open_trades') == min(configured, len(set(pairs))),
             'native_pair_cap')
        need(number(params, 'fee') == number(contract, 'fee_rate_per_leg'), 'requested_fee_contract')
        observed['configured_stake'] = str(stake)
        observed['configured_max'] = configured
        observed['pair_capped_max'] = native['max_open_trades']
    record('resolved_settings', settings)

    def balance():
        actual = number(native, 'starting_balance')
        need(actual > 0, 'starting_balance_positive')
        need(number(native, 'dry_run_wallet') == actual, 'native_wallet_alias')
        observed['starting_balance'] = str(actual)
        if 'initial_balance' not in params:
            need(False, 'legacy_balance_not_requested', 'NOT_REQUESTED')
        value = params['initial_balance']
        need(type(value) in (int, float) and number(params, 'initial_balance') > 0,
             'worker107_initial_balance_schema')
        expected = cli_float(value, 'params.initial_balance')
        observed['requested_balance_cli_float'] = str(expected)
        need(actual == expected, 'starting_balance_vs_requested_cli_float')
    record('balance_agreement', balance)

    def v2_trade_count():
        # Cashflow v1 checked this independently. The new facts-only branch
        # must retain the non-monetary invariant without running that engine.
        rows = native.get('trades')
        need(isinstance(rows, list) and len(rows) <= 10000, 'bounded_trades')
        count = native.get('total_trades')
        need(count is not None, 'native.total_trades', 'UNKNOWN')
        need(type(count) is int and 0 <= count <= 10000, 'native.total_trades')
        limit = contract.get('max_trades')
        need(limit is not None, 'contract.max_trades', 'UNKNOWN')
        need(type(limit) is int and 1 <= limit <= 10000, 'contract.max_trades')
        need(count <= limit, 'native.total_trades_bound')
        need(count == len(rows), 'native.total_trades_vs_records')

    def trades():
        frame = re.fullmatch('([1-9][0-9]{0,3})([mhdw])', params['timeframe'])
        need(frame is not None, 'whole_minute_timeframe_scope', 'UNKNOWN')
        minutes = int(frame[1]) * {'m': 1, 'h': 60, 'd': 1440, 'w': 10080}[frame[2]]
        rows = native['trades']
        need(isinstance(rows, list) and len(rows) <= 10000, 'bounded_trades')
        if version_profile is not None:
            v2_trade_count()
        for i, trade in enumerate(rows):
            prefix = 'trades.' + str(i) + '.'
            need(trade['pair'] in pairs, prefix + 'pair')
            # BT_DATA_COLUMNS does not emit these; a supplied contradiction is not ignored.
            if 'strategy' in trade:
                need(trade['strategy'] in (None, strategy), prefix + 'strategy')
            if 'timeframe' in trade:
                need(type(trade['timeframe']) is int and trade['timeframe'] == minutes,
                     prefix + 'timeframe_minutes')
            opened = integer(trade['open_timestamp'], prefix + 'open_ms')
            closed = integer(trade['close_timestamp'], prefix + 'close_ms')
            need(native['backtest_start_ts'] <= opened <= closed <= native['backtest_end_ts'],
                 prefix + 'market_window_ms')
        observed['trade_observation'] = 'NO_TRADES' if not rows else 'TRADES_PRESENT'
    record('trade_dimensions', trades)

    cash = (build_cashflow_evidence(export, strategy, params) if version_profile is None
            else cashflow_builder() if cashflow_builder is not None
            else _unqualified_cashflow(version_profile))

    def summary_binding():
        need(summary is not None, 'summary_not_supplied', 'NOT_SUPPLIED')
        if version_profile is not None:
            v2_trade_count()
        need(summary.get('native_profit_fields') == native_profit_fields_for_json(native),
             'lossless_native_profit_fields')
        need(type(summary.get('total_trades')) is int and
             summary['total_trades'] == native['total_trades'], 'summary.total_trades')
        need(number(summary, 'profit_total_abs') == cli_float(native['profit_total_abs'], 'native.profit'),
             'summary.profit_total_abs_float_projection')
        pct = (float(number(native, 'profit_total_pct')) if native.get('profit_total_pct') is not None
               else float(number(native, 'profit_total')) * 100)
        need(number(summary, 'profit_total_pct') == _number(pct, 'native.pct_projection'),
             'summary.profit_total_pct_ratio_times_100')
        for key, expected in [('strategy', strategy), ('pairs', native['pairlist']),
                              ('timeframe', native['timeframe']), ('timerange', native['timerange'])]:
            actual = summary.get(key)
            need((sorted(actual) == sorted(expected) if key == 'pairs' and isinstance(actual, list)
                  else actual == expected), 'summary.' + key)
        need(summary.get('trade_cashflow_evidence') == cash, 'summary.cashflow_recompute')
    record('result_binding', summary_binding)
    return {'checks': checks, 'observed': observed, 'cashflow': cash,
            'fee_observation': ('RECONCILED_ACTUAL_LEGS' if cash['complete'] and cash['count']['emitted']
                                else 'NOT_OBSERVED_NO_TRADES' if cash['complete'] else 'UNRECONCILED'),
            'data_coverage': 'NOT_PROVEN_BY_EXPORT_BOUNDARIES',
            'custody': 'EXTERNAL_SOURCE_TASK_ARCHIVE_BINDING_REQUIRED',
            'runtime_execution': 'NOT_AUTHENTICATED_BY_THIS_PURE_CHECK',
            'formal_acceptance': False}
