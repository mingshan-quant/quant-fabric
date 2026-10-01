"""Independent synthetic calculations. No builder fixture, engine, or live read."""
import copy
from decimal import Decimal, localcontext
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import traceback

OWN = Path(__file__).resolve().parent
SNAP = OWN / 'snapshot'
sys.path.insert(0, str(SNAP / 'worker-v107'))
import qf_research_cashflow as cf
from native_execution_contract import FactError, check_execution
from official_projection import native_projection

spec = importlib.util.spec_from_file_location('frozen_worker', SNAP / 'worker-v107/local_worker_client.py')
worker_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker_module)
worker = object.__new__(worker_module.LocalWorker)
STRATEGY = 'IndependentFixture'
BODY = b'# synthetic source bytes only; never imported or executed\n'
START, END, RUN = 1704067200000, 1704240000000, 1788955200
RESULTS = []


def fixture():
    params = dict(require_trade_cashflows=True, pair='BTC/USDT:USDT',
        pairs=['BTC/USDT:USDT'], timeframe='1h', timerange='20240101-20240103',
        market_type='futures', fee=0.001, stake_amount=100, max_open_trades=1,
        initial_balance=1000, strategy_artifact_sha256=hashlib.sha256(BODY).hexdigest())
    params['cashflow_evidence_contract'] = dict(schema=cf.SCHEMA, evidence_class='development',
        freqtrade_version='2026.8', amount_semantics='freqtrade_base_currency',
        position_model='single_entry_single_exit', market_type='futures', stake_currency='USDT',
        max_trades=100, fee_rate_per_leg='0.001',
        slippage=dict(open_rate='0.0002', close_rate='0.0003'),
        preregistered_stress=dict(registration_id='independent-fixture',
            open_slippage_rate='0.0004', close_slippage_rate='0.0005',
            additional_fee_rate='0.0001', adverse_funding_rate_once='0.0002'))
    trade = dict(pair=params['pair'], is_open=False, is_short=False,
        amount=2, open_rate=100, close_rate=110, leverage=2, stake_amount=100,
        fee_open='0.001', fee_close='0.001', funding_fees=0, profit_abs='19.58',
        open_timestamp=START + 3600000, close_timestamp=START + 7200000,
        exit_reason='roi', orders=[
            dict(ft_is_entry=True, ft_order_side='buy', amount=2, safe_price=100,
                 order_filled_timestamp=START + 3600000),
            dict(ft_is_entry=False, ft_order_side='sell', amount=2, safe_price=110,
                 order_filled_timestamp=START + 7200000)])
    native, metadata = native_projection(params, STRATEGY, START, END, RUN)
    native.update(total_trades=1, profit_total_abs=Decimal('19.58'),
                  profit_total=Decimal('0.01958'), trades=[trade])
    return {'strategy': {STRATEGY: native}}, metadata, params


def audit(export, metadata, params, **kwargs):
    return check_execution(export, metadata, params, STRATEGY,
        kwargs.pop('body', BODY), kwargs.pop('runtime', '2026.8'),
        expected_run_seconds=(RUN - 1, RUN + 10), **kwargs)


def invoke_worker(export, params):
    return worker._extract_backtest_metrics(export, STRATEGY, params['pair'],
        params['timeframe'], params['timerange'], None, {}, params)


def case(name, operation):
    try:
        evidence = operation() or {}
        RESULTS.append(dict(name=name, met=True, evidence=evidence))
    except Exception as exc:
        RESULTS.append(dict(name=name, met=False, error_class=type(exc).__name__,
                            error=str(exc), trace=traceback.format_exc(limit=3)))


def positive():
    e, m, p = fixture()
    report = audit(e, m, p, summary=invoke_worker(e, p))
    assert all(row['quality'] == 'MATCH' for row in report['checks'].values()), report['checks']
    assert report['cashflow']['status'] == 'VALID'
    assert report['fee_observation'] == 'RECONCILED_ACTUAL_LEGS'
    assert report['custody'] == 'EXTERNAL_SOURCE_TASK_ARCHIVE_BINDING_REQUIRED'
    assert report['formal_acceptance'] is False
    return {'checks': report['checks'], 'no_trade_strategy_timeframe_fields': True}
case('official_shape_positive_no_trade_strategy_timeframe_or_native_version', positive)


def mutate_native(key, value, group):
    e, m, p = fixture()
    e['strategy'][STRATEGY][key] = value
    report, legacy = audit(e, m, p), invoke_worker(e, p)
    assert report['checks'][group]['quality'] == 'MISMATCH', report['checks']
    assert legacy['trade_cashflow_evidence']['status'] == 'VALID'
    return {'new_check': report['checks'][group], 'worker_cash_status': 'VALID',
            'worker_summary': {k: legacy[k] for k in ('strategy', 'pairs', 'timeframe', 'timerange')}}


for key, value, group in [
    ('strategy_name', 'OtherFixture', 'strategy_bytes_and_metadata'),
    ('pairlist', ['ETH/USDT:USDT'], 'requested_dimensions'),
    ('timeframe', '5m', 'requested_dimensions'),
    ('timerange', '20220101-20220103', 'requested_dimensions'),
    ('stake_amount', 200, 'resolved_settings'),
    ('max_open_trades_setting', 7, 'resolved_settings'),
    ('max_open_trades', 2, 'resolved_settings'),
    ('starting_balance', -1000, 'balance_agreement'),
    ('backtest_run_start_ts', RUN * 1000, 'time_units_and_windows'),
]:
    case('existing_cash_valid_but_native_' + key + '_contradiction',
         lambda k=key, v=value, g=group: mutate_native(k, v, g))


def time_unit(group, transform):
    e, m, p = fixture()
    transform(e['strategy'][STRATEGY], m[STRATEGY])
    report = audit(e, m, p)
    assert report['checks'][group]['quality'] == 'MISMATCH', report['checks']
    return report['checks'][group]
case('metadata_market_seconds_not_milliseconds', lambda: time_unit('time_units_and_windows',
    lambda n, m: m.update(backtest_start_ts=START)))
case('native_market_milliseconds_not_seconds', lambda: time_unit('time_units_and_windows',
    lambda n, m: n.update(backtest_start_ts=START // 1000, backtest_end_ts=END // 1000)))
case('trade_milliseconds_not_seconds', lambda: time_unit('trade_dimensions',
    lambda n, m: n['trades'][0].update(open_timestamp=(START + 3600000)//1000,
                                      close_timestamp=(START + 7200000)//1000)))
case('optional_trade_timeframe_string_is_not_minutes', lambda: time_unit('trade_dimensions',
    lambda n, m: n['trades'][0].update(timeframe='1h')))
case('optional_trade_strategy_contradiction', lambda: time_unit('trade_dimensions',
    lambda n, m: n['trades'][0].update(strategy='OtherFixture')))
case('unrequested_trade_pair_same_currency', lambda: time_unit('trade_dimensions',
    lambda n, m: n['trades'][0].update(pair='ETH/USDT:USDT')))


def controls(kind):
    e, m, p = fixture()
    n = e['strategy'][STRATEGY]
    if kind == 'contained':
        n['backtest_end_ts'] -= 3600000
        m[STRATEGY]['backtest_end_ts'] -= 3600
    if kind == 'minutes':
        n['trades'][0].update(timeframe=60, strategy=None)
    if kind == 'paircap':
        p['max_open_trades'] = n['max_open_trades_setting'] = 7
    if kind == 'legacy':
        del p['initial_balance']
    if kind == 'balance_float':
        p['initial_balance'] = 9007199254740993
        n['starting_balance'] = n['dry_run_wallet'] = float(p['initial_balance'])
    if kind == 'historical_balance':
        n['starting_balance'] = n['dry_run_wallet'] = 10000
    if kind == 'zero':
        n.update(trades=[], total_trades=0, profit_total_abs=0)
    report = audit(e, m, p)
    expected = 'NOT_REQUESTED' if kind == 'legacy' else 'MISMATCH' if kind == 'historical_balance' else 'MATCH'
    assert report['checks']['balance_agreement']['quality'] == expected
    assert all(row['quality'] == 'MATCH' for key, row in report['checks'].items()
               if key not in ('balance_agreement', 'result_binding')), report['checks']
    assert report['cashflow']['status'] == 'VALID'
    assert report['data_coverage'] == 'NOT_PROVEN_BY_EXPORT_BOUNDARIES'
    if kind == 'zero':
        assert report['fee_observation'] == 'NOT_OBSERVED_NO_TRADES'
    return {k: report[k] for k in ('checks', 'observed', 'fee_observation')}
for kind in ('contained', 'minutes', 'paircap', 'legacy', 'balance_float', 'historical_balance', 'zero'):
    case('positive_or_explicit_quality_' + kind, lambda k=kind: controls(k))


def runtime_case(value, expected):
    report = audit(*fixture(), runtime=value)
    assert report['checks']['runtime_version_consistency_only']['quality'] == expected
    return report['checks']['runtime_version_consistency_only']
case('missing_runtime_no_config_backfill', lambda: runtime_case(None, 'UNKNOWN'))
case('wrong_runtime_version', lambda: runtime_case('2026.7', 'MISMATCH'))
case('wrong_embedded_strategy_bytes', lambda: (
    None if audit(*fixture(), body=BODY+b'changed')['checks']['strategy_bytes_and_metadata']['quality']
    == 'MISMATCH' else (_ for _ in ()).throw(AssertionError())))


def money(kind):
    e, m, p = fixture()
    n, t = e['strategy'][STRATEGY], e['strategy'][STRATEGY]['trades'][0]
    expected = 'VALID'
    if kind == 'short':
        t.update(is_short=True, close_rate=90, funding_fees=3, profit_abs='22.62')
        t['orders'][0]['ft_order_side'] = 'sell'
        t['orders'][1].update(ft_order_side='buy', safe_price=90)
    elif kind.startswith('stake_round'):
        t.update(amount=1, leverage=3, stake_amount='33.33333333', profit_abs='9.79')
        for order in t['orders']:
            order['amount'] = 1
        if kind == 'stake_round_outside':
            t['stake_amount'], expected = '33.33333332', 'MISMATCH'
    elif kind == 'fee_leg':
        t['fee_close'], expected = '0.0009', 'MISMATCH'
    elif kind == 'native_round_valid':
        t['profit_abs'] = '19.58000001'
    elif kind == 'native_round_outside':
        t['profit_abs'], expected = '19.58000011', 'MISMATCH'
    elif kind == 'lossless_summary':
        t['profit_abs'] = Decimal('19.580000000000001')
    n['profit_total_abs'] = t['profit_abs']
    report = audit(e, m, p)
    assert report['cashflow']['status'] == expected, report['cashflow']['errors']
    assert cf.NATIVE_TOLERANCE == Decimal('0.0000001')
    if kind == 'short':
        totals = report['cashflow']['totals']
        assert totals['fee_open'] == '0.2' and totals['fee_close'] == '0.18'
        assert totals['funding_pnl'] == '3' and totals['reconstructed_net_profit'] == '22.62'
    if kind == 'lossless_summary':
        summary = invoke_worker(e, p)
        assert audit(e, m, p, summary=summary)['checks']['result_binding']['quality'] == 'MATCH'
        summary['profit_total_abs'] = '19.5801'
        assert audit(e, m, p, summary=summary)['checks']['result_binding']['quality'] == 'MISMATCH'
        summary = invoke_worker(e, p)
        summary['profit_total_pct'] = float(n['profit_total'])
        assert audit(e, m, p, summary=summary)['checks']['result_binding']['quality'] == 'MISMATCH'
    return {'status': report['cashflow']['status'], 'errors': report['cashflow']['errors']}
for kind in ('short', 'stake_round_valid', 'stake_round_outside', 'fee_leg',
             'native_round_valid', 'native_round_outside', 'lossless_summary'):
    case('strict_existing_arithmetic_' + kind, lambda k=kind: money(k))


def strict_json():
    for raw in (b'{"strategy":{},"strategy":{}}', b'{"x":NaN}', b'{"x":Infinity}'):
        try:
            cf.load_export_bytes(raw)
        except cf.CashflowError:
            continue
        raise AssertionError('accepted duplicate/nonfinite JSON')
    value = cf.load_export_bytes(b'{"x":0.1234567890123456789}')
    assert value['x'] == Decimal('0.1234567890123456789')
case('strict_lossless_decoder_negative_controls', strict_json)


def context_control():
    baseline = audit(*fixture())
    with localcontext() as context:
        context.prec = 6
        changed = audit(*fixture())
    assert baseline == changed
case('ambient_decimal_context_does_not_change_evidence', context_control)


def malformed_boundaries():
    outcomes = []
    for value in (True, 0, -1, float('nan'), float('inf')):
        e, m, p = fixture()
        n = e['strategy'][STRATEGY]
        n['starting_balance'] = n['dry_run_wallet'] = value
        report = audit(e, m, p)
        quality = report['checks']['balance_agreement']['quality']
        assert quality in ('INVALID', 'MISMATCH'), report['checks']
        outcomes.append(quality)
    e, m, p = fixture()
    del e['strategy'][STRATEGY]['starting_balance']
    assert audit(e, m, p)['checks']['balance_agreement']['quality'] == 'UNKNOWN'
    for invalid in ([], {'strategy': []}):
        try:
            audit(invalid, m, p)
        except FactError as exc:
            assert exc.quality == 'INVALID' and exc.field == 'object_envelope'
        else:
            raise AssertionError('malformed object envelope accepted')
    return {'invalid_balance_qualities': outcomes, 'missing_balance': 'UNKNOWN',
            'malformed_envelopes': 2}
case('finite_balance_and_object_schema_failure_boundaries', malformed_boundaries)

raw = json.dumps({'cases': RESULTS, 'passed': sum(r['met'] for r in RESULTS),
    'total': len(RESULTS), 'scope': 'synthetic native contract only; no engine or live evidence'},
    ensure_ascii=True, indent=2).encode()
path = OWN / ('RESULTS-final.json' if '--final' in sys.argv else
              'RESULTS-official-projection.json' if '--official-projection' in sys.argv else 'RESULTS.json')
with path.open('xb') as handle:
    handle.write(raw)
print(json.dumps({'passed': sum(r['met'] for r in RESULTS), 'total': len(RESULTS),
                  'failures': [r for r in RESULTS if not r['met']]}, indent=2))
sys.exit(0 if all(r['met'] for r in RESULTS) else 1)
