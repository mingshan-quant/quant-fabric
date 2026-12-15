"""Identity of a rolling candidate. Identity comparison does not grant admission."""

import ast
import csv
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import io
import json
import math
import re
import struct

from producer.contract_v1 import ContractError, canonical, sha256, strict_json, utc
from producer.cost_quote_window_v2 import QuoteError, cost_probe_window, registered_probe_engine


_PAYLOADS = {'FROZEN_EXPORTS', 'COMMISSION_OBSERVATIONS', 'MODEL_VALID_UNTIL',
             'EXECUTION_COMMISSION_READ'}
_MODEL_RECIPE = ('schema', 'scope', 'source_binding_scope', 'identifier', 'algorithm',
                 'configuration_sha256', 'sources', 'features', 'targets', 'input_dtype',
                 'output_dtype', 'support', 'parity_tolerance', 'input_scope')
_FIT = ('coefficients', 'intercept', 'feature_scaler', 'label_scaler')
_MODEL_FIELDS = {*_MODEL_RECIPE, *_FIT, 'pair', 'model_version', 'trained_timestamp',
                 'native_files', 'export_sha256'}
_SCALER = {'scale', 'min', 'clip', 'inverse_clips', 'feature_range'}
_SCOPE = ('environment', 'exchange', 'account_id', 'account_policy', 'entry_sizing')
_HEX = re.compile(r'[0-9a-f]{64}\Z')
_TRAINER_SOURCE = 'freqai/QFMultiTargetRegressor.py'
# Payload-stripped AST of the R1314 strategy whose Root fee reader was
# exercised on the signed package. Other bodies retain their entire cost map.
_R1314_CURRENT_FEE_AST = '0d2b37388b3681c7b6df943a6b0761bca56f98ca52247c1701167596764ea291'
# R1314's original trainer -> the same fit with native observations. The
# compiled edge is directional and excludes any other recipe or source change.
R1314_TRAINER_OBSERVATION = {
    'origin': '4ff5ad5110fdbcf4db7b4d20be1497237a97ccee30aff2b8dba93e16ec8b0ab5',
    'before': 'e87ec90ef2c8199d49a69808e221c7fe82c4d57e9b9fed716f3f1a882e6a45a7',
    'after': 'ed0f5f2d259a71955a36bc2662a78eeb737f5ef40f69ffeec4bc717f8ee3c917',
    'observer': 'ed3603830730e4aa3151935f10e00650e783241abd1820d5dc77d46ffc01cefa',
}
HOLDOUT = 'FROZEN_HOLDOUT_MINIMUM_V1'
DEVELOPMENT = 'FROZEN_DEVELOPMENT_MINIMUM_V1'
EVALUATED_MINIMUM = (HOLDOUT, DEVELOPMENT)
DEVELOPMENT_FREEZE = 'qf.live.development-freeze.v1'
# Preserve complete stdout and stderr from a 30-pair development evaluation.
DEVELOPMENT_DIAGNOSTIC_MAX = 6_000_000
_DEVELOPMENT_POOL_PINS = {'pool_packet_sha256', 'pool_result_sha256', 'pool_input_version'}
_FORWARD_POOL_PINS = {'pool_forward_plan_sha256', 'pool_forward_terminal_sha256'}
_FORWARD_CLASS = re.compile(r'QFForward[0-9a-f]{16}\Z')
_REALIZED_DRAWDOWN_BASIS = 'SIMULTANEOUS_CLOSE_MS_V1'
_REALIZED_DRAWDOWN_FIELD = 'pool_realized_drawdown'
# Optional preregistered floor on rule exits (#1206). Window force exits are
# already outside the admitted net; this also stops one or two trades passing.
_RULE_EXIT_FLOOR_FIELD = 'pool_minimum_rule_exits'
_RULE_EXIT_FLOOR_MAX = 100_000
# Freqtrade's backtest reasons for the signal, ROI and stop rules a development
# strategy carries; anything else (liquidation, custom text) is unclassified.
_RULE_EXIT_REASONS = ('exit_signal', 'roi', 'stop_loss', 'trailing_stop_loss')
_WINDOW_EXIT_REASONS = ('force_exit', 'force_sell')
_SDK_PNL_UNIT = Decimal('0.00000001')
_HOUR_MS = 3_600_000
_SAMPLE_FIELDS = {'clock_ms', 'score', 'eligible', 'rebalance', 'long', 'short'}
_COVERAGE = 'ORIGINAL_DECISIONS_FULL_POOL_DECLARED_AND_STRATEGY'
_FORWARD_COVERAGE = 'FORWARD_DECISIONS_AND_TERMINAL_FULL_POOL'
PROBE = 'OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC'
RENEWAL = 'ROLLING_MINIMUM_RENEWAL_V1'
HISTORICAL_FREEZE = 'qf.live.historical-holdout-freeze.v1'
_FORWARD_FREEZE = 'qf.live.holdout-freeze.v1'
_LEGACY_HOLDOUT_ENGINE = '2026.10'
_COSTS = ['DOUBLE_TRADING_FEES', 'FUNDING', 'SLIPPAGE', 'UNFILLED_OPPORTUNITIES']
_COST_BASES = {'commission': 'QUOTE_COMMISSION_PER_FILL', 'funding': 'SIGNED_SETTLEMENT',
               'slippage': 'DEBIT_OUTSIDE_REFERENCE_GROSS', 'unfilled': 'COST_ON_ALL_ELIGIBLE_UNFILLED'}
_DEVELOPMENT_COST_BASES = dict(_COST_BASES, slippage='TO_MEASURE_LIVE', unfilled='TO_MEASURE_LIVE')
_LOOKAHEAD_COLUMNS = ['filename', 'strategy', 'has_bias', 'total_signals',
                      'biased_entry_signals', 'biased_exit_signals', 'biased_indicators']


class LiveEntryReceiptPending(ContractError):
    """Intake reached the consumer before an independent receipt was present."""

    def __init__(self):
        super().__init__('live_first_entry_admission_required')


def _need(condition, reason):
    if not condition:
        raise ContractError(reason)


def _digest(value):
    return type(value) is str and _HEX.fullmatch(value) is not None


def holdout_candidate_sha256(files):
    """The strategy and execution inputs frozen before the holdout opened."""
    return sha256(canonical({name: sha256(files[name])
        for name in ('strategy.py', 'params.json', 'config_fragment.json')}))


def _holdout_freeze(freeze_raw):
    from executor.account_native_client import hub_engine_for

    freeze = strict_json(freeze_raw)
    fields = {'schema', 'candidate_sha256', 'cost_model_sha256', 'preregistered_at', 'start', 'end',
              'training_cutoff'}
    _need(type(freeze) is dict and freeze.get('schema') in (_FORWARD_FREEZE, HISTORICAL_FREEZE, DEVELOPMENT_FREEZE),
          'live_holdout_freeze_binding')
    development = freeze['schema'] == DEVELOPMENT_FREEZE
    archived = development or freeze['schema'] == HISTORICAL_FREEZE
    if archived:
        fields.add('history_sha256')
    if development or 'engine' in freeze:
        fields.add('engine')
    if development and _DEVELOPMENT_POOL_PINS & freeze.keys():
        fields.update(_DEVELOPMENT_POOL_PINS)
        _need(all(_digest(freeze.get(key)) for key in _DEVELOPMENT_POOL_PINS), 'live_development_pool_freeze_binding')
    if development and _FORWARD_POOL_PINS & freeze.keys():
        fields.update(_FORWARD_POOL_PINS)
        _need(_DEVELOPMENT_POOL_PINS <= fields and all(_digest(freeze.get(key)) for key in _FORWARD_POOL_PINS),
              'live_development_forward_freeze_binding')
    if development and _REALIZED_DRAWDOWN_FIELD in freeze:
        comparison = freeze[_REALIZED_DRAWDOWN_FIELD]
        _need(_FORWARD_POOL_PINS <= fields and type(comparison) is dict
              and set(comparison) == {'basis', 'baseline_strategy', 'baseline_report_sha256', 'candidate_report_sha256'}
              and comparison['basis'] == _REALIZED_DRAWDOWN_BASIS
              and type(comparison['baseline_strategy']) is str
              and re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,95}', comparison['baseline_strategy']) is not None
              and _digest(comparison['baseline_report_sha256'])
              and _digest(comparison['candidate_report_sha256'])
              and comparison['baseline_report_sha256'] != comparison['candidate_report_sha256'],
              'live_development_realized_drawdown_freeze')
        fields.add(_REALIZED_DRAWDOWN_FIELD)
    if _RULE_EXIT_FLOOR_FIELD in freeze:
        floor = freeze[_RULE_EXIT_FLOOR_FIELD]
        _need(development and _REALIZED_DRAWDOWN_FIELD in fields
              and type(floor) is int and 1 <= floor <= _RULE_EXIT_FLOOR_MAX,
              'live_development_rule_exit_floor_freeze')
        fields.add(_RULE_EXIT_FLOOR_FIELD)
    _need(set(freeze) == fields and hub_engine_for(freeze.get('engine', _LEGACY_HOLDOUT_ENGINE)) is not None
          and _digest(freeze['candidate_sha256']) and _digest(freeze['cost_model_sha256'])
          and (not archived or _digest(freeze['history_sha256']))
          and (not development or freeze['engine'] == '2026.11'), 'live_holdout_freeze_binding')
    start, end, registered = (utc(freeze[key]) for key in ('start', 'end', 'preregistered_at'))
    _need(start < end and (end <= registered if archived else registered <= start),
          'live_holdout_window_binding')
    if freeze['training_cutoff'] != 'NOT_APPLICABLE':
        _need(utc(freeze['training_cutoff']) <= min(start, registered), 'live_holdout_model_freeze')
    return freeze


def _holdout_model(freeze, model_raw):
    model = strict_json(model_raw)
    development = freeze['schema'] == DEVELOPMENT_FREEZE
    schema = 'qf.live.development-cost-model.v1' if development else 'qf.live.holdout-cost-model.v1'
    coverage = _DEVELOPMENT_COST_BASES if development else _COST_BASES
    _need(sha256(model_raw) == freeze['cost_model_sha256'] and type(model) is dict
          and set(model) == {'schema', 'evaluator_sha256', 'commission_multiplier', 'coverage'}
          and model['schema'] == schema
          and _digest(model['evaluator_sha256'])
          and type(model['commission_multiplier']) is int and model['commission_multiplier'] == 2
          and model['coverage'] == coverage, 'live_holdout_cost_model_binding')
    return model


def holdout_registration(freeze_raw, source, now, *, model_raw, kind=HOLDOUT):
    """Bind exact freeze bytes to the existing trusted publisher's clock."""
    freeze = _holdout_freeze(freeze_raw)
    _need(kind in EVALUATED_MINIMUM and (kind == DEVELOPMENT) == (freeze['schema'] == DEVELOPMENT_FREEZE),
          'live_minimum_evidence_scope')
    _holdout_model(freeze, model_raw)
    _need(utc(freeze['preregistered_at']) <= now
          and (freeze['schema'] in (HISTORICAL_FREEZE, DEVELOPMENT_FREEZE) or now < utc(freeze['start'])),
          'live_holdout_registration_window')
    _need(type(source) is str and re.fullmatch('[0-9a-f]{40}', source),
          'live_holdout_registration_source')
    return canonical({'schema': 'qf.live.holdout-registration.v1', 'freeze_sha256': sha256(freeze_raw),
                      'observed_at': now.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z'),
                      'publisher_source_commit': source})


def verify_holdout_registration(freeze_raw, registration_raw, now, *, model_raw, kind=HOLDOUT):
    registration = strict_json(registration_raw)
    _need(type(registration) is dict and set(registration) == {
          'schema', 'freeze_sha256', 'observed_at', 'publisher_source_commit'},
          'live_holdout_registration_binding')
    observed = utc(registration['observed_at'])
    _need(observed <= now
          and holdout_registration(freeze_raw, registration['publisher_source_commit'], observed,
                                   model_raw=model_raw, kind=kind) == registration_raw,
          'live_holdout_registration_binding')
    return observed


def _historical_exposure(freeze_raw, freeze, registration_raw, registered, evaluated, exposure_raw):
    """Check the retained historical declaration and its claimed read time."""
    _need(exposure_raw is not None, 'live_holdout_exposure_missing')
    proof = strict_json(exposure_raw)
    fields = {'schema', 'freeze_sha256', 'registration_sha256', 'history_sha256', 'first_exposure_at'}
    _need(type(proof) is dict and set(proof) == fields
          and proof['schema'] == 'qf.live.holdout-first-exposure.v1'
          and proof['freeze_sha256'] == sha256(freeze_raw)
          and proof['registration_sha256'] == sha256(registration_raw)
          and proof['history_sha256'] == freeze['history_sha256'], 'live_holdout_exposure_binding')
    _need(registered < utc(proof['first_exposure_at']) <= evaluated, 'live_holdout_exposure_order')


def _holdout_diagnostics(freeze_raw, diagnostics_raw, strategy, engine, *, development_pairs=None,
                         strategy_source_sha256=None):
    """Check the retained tool artifacts after independent custody and binding."""
    development = development_pairs is not None
    limit = DEVELOPMENT_DIAGNOSTIC_MAX if development else 1_000_000
    diagnostics = strict_json(diagnostics_raw, limit=limit)
    schema = 'qf.live.development-diagnostics.v1' if development else 'qf.live.holdout-diagnostics.v1'
    freeze = strict_json(freeze_raw) if development else {}
    full_pool = development and type(freeze) is dict and bool(_DEVELOPMENT_POOL_PINS & freeze.keys())
    forward = full_pool and _FORWARD_POOL_PINS <= freeze.keys()
    _need(bool(type(strategy) is str and _FORWARD_CLASS.fullmatch(strategy)) == forward,
          'live_development_forward_scope')
    fields = {'schema', 'freeze_sha256', 'strategy', 'engine', 'lookahead', 'recursive'}
    if full_pool:
        schema = 'qf.live.development-pool-diagnostics.v1'
        fields.update(('packet_original', 'result_original'))
    if forward:
        schema = 'qf.live.development-forward-pool-diagnostics.v1'
        fields.update(('plan_original', 'terminal_original'))
        if _REALIZED_DRAWDOWN_FIELD in freeze:
            fields.add('realized_drawdown_originals')
    _need(type(diagnostics) is dict and set(diagnostics) == fields
        and diagnostics['schema'] == schema
        and diagnostics['freeze_sha256'] == sha256(freeze_raw)
        and diagnostics['strategy'] == strategy and diagnostics['engine'] == engine,
        'live_holdout_diagnostic_binding')
    lookahead, recursive = diagnostics['lookahead'], diagnostics['recursive']
    _need(type(lookahead) is dict and set(lookahead) == {'exit_code', 'csv'}
          and type(lookahead['exit_code']) is int and lookahead['exit_code'] == 0
          and type(lookahead['csv']) is str and 0 < len(lookahead['csv'].encode()) <= 50000,
          'live_holdout_lookahead_original')
    try:
        reader = csv.DictReader(io.StringIO(lookahead['csv'], newline=''), strict=True)
        row = next(reader, None)
        _need(reader.fieldnames == _LOOKAHEAD_COLUMNS and row is not None and next(reader, None) is None
              and None not in row and row['strategy'] == strategy and row['has_bias'] == 'False'
              and re.fullmatch(r'[0-9]{1,8}', row['total_signals'] or '')
              and int(row['total_signals']) >= (20 if forward else 11)
              and row['biased_entry_signals'] == row['biased_exit_signals'] == '0'
              and row['biased_indicators'] == '', 'live_holdout_lookahead_not_passed')
    except csv.Error as exc:
        raise ContractError('live_holdout_lookahead_not_passed') from exc
    if full_pool:
        return _verify_development_pool(freeze, diagnostics, development_pairs, strategy_source_sha256,
                                        forward=forward)
    elif development:
        _need(type(recursive) is dict and development_pairs
              and set(recursive) == set(development_pairs), 'live_development_recursive_pairs')
        for pair, result in recursive.items():
            output = _recursive_output(result)
            marker = f'Using pair {pair} only for recursive analysis. Replacing whitelist.'
            reports = [line.rsplit(' - ', 1)[-1] for line in output.splitlines()
                       if 'only for recursive analysis. Replacing whitelist.' in line]
            _need(reports == [marker], 'live_development_recursive_pair_binding')
    else:
        _recursive_output(recursive)


def _recursive_output(recursive):
    _need(type(recursive) is dict and set(recursive) == {'exit_code', 'stdout', 'stderr'}
          and type(recursive['exit_code']) is int and recursive['exit_code'] == 0
          and type(recursive['stdout']) is str and type(recursive['stderr']) is str,
          'live_holdout_recursive_original')
    output = recursive['stdout'] + '\n' + recursive['stderr']
    _need('No variance on indicator(s) found due to recursive formula.' in output
          and 'No lookahead bias on indicators found.' in output
          and 'Recursive Analysis' not in output and '=> found lookahead in indicator' not in output,
          'live_holdout_recursive_not_passed')
    return output


def _pool_original_json(text, *, parse_float=float):
    """Native engine outputs include floating point measurements."""
    def unique(items):
        result = {}
        for key, value in items:
            _need(key not in result, 'live_development_pool_duplicate_key')
            result[key] = value
        return result

    def invalid(_):
        raise ContractError('live_development_pool_number')

    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid, parse_float=parse_float)


def _pool_pinned_json(text, expected, *, parse_float=float):
    _need(type(text) is str and sha256(text.encode()) == expected,
          'live_development_pool_original_sha256')
    return _pool_original_json(text, parse_float=parse_float)


def _pool_stage_original(row, original, *, tag, result, freeze, strategy_sha256, window,
                         forward_plan=None):
    _need(row['tag'] == tag and type(original) is dict and set(original) == {'receipt', 'stdout', 'stderr'},
          'live_development_pool_stage_identity')
    receipt = _pool_pinned_json(original['receipt'], row['core_receipt_sha256'])
    invocation = receipt['invocation']
    binding = invocation['input_binding']
    core = receipt['result']
    invocation_sha256 = sha256(json.dumps(invocation, sort_keys=True, separators=(',', ':'), allow_nan=False).encode())
    _need(receipt['status'] == 'EXITED' and receipt['binding'] == invocation_sha256
          and receipt['binding'] == core['invocation_binding'] and core == row['core_result']
          and core['tag'] == tag and type(core['exit_code']) is int and core['exit_code'] == 0
          and core['timed_out'] is False and core['resource_stop'] is None
          and core['attempt_id'] == binding['attempt_id'] == result['attempt_id']
          and binding['candidate_hash'] == result['candidate_hash']
          and binding['input_version'] == freeze['pool_input_version']
          and binding['strategy_sha256'] == strategy_sha256
          and binding['fine_analysis_execution'] is True and binding['stage_tag'] == tag
          and binding['generic_original_request_window'] == window,
          'live_development_pool_stage_identity')
    for stream in ('stdout', 'stderr'):
        raw = original[stream]
        _need(type(raw) is str and sha256(raw.encode()) == core[stream + '_sha256'] == row[stream + '_sha256'],
              'live_development_pool_stage_stdio')
    if forward_plan is not None:
        adapter = binding['generic_analysis_adapter']['contract']
        forward = adapter['forward']
        args = invocation['argv']
        mode = 'lookahead-analysis' if tag == 'lookahead' else 'recursive-analysis'
        clock = None if tag in ('lookahead', 'recursive') else int(tag.rsplit('_', 1)[1])
        interval = window if clock is None else f'{clock // 1000 - 86400}-{clock // 1000 + 3600}'
        _need(adapter['mode'] == mode and adapter['timerange'] == interval
              and adapter.get('clock_ms') == clock
              and adapter['packet_sha256'] == forward_plan['packet_sha256']
              and adapter['attempt_id'] == result['attempt_id']
              and adapter['candidate_hash'] == result['candidate_hash']
              and adapter['strategy_sha256'] == strategy_sha256
              and adapter['v4_startup'] == forward_plan['startup_proposal']
              and forward['analysis_plan_id'] == result['analysis_plan_id']
              and forward['strategy_class'] == forward_plan['strategy_class']
              and forward['finite_source_sha256'] == forward_plan['finite_source_sha256']
              and forward['terminal_target_sha256'] == forward_plan['terminal_target_sha256']
              and type(args) is list and args[:3] == ['-m', 'freqtrade', mode]
              and args.count('--strategy') == args.count('--timerange') == 1
              and args[args.index('--strategy') + 1] == forward_plan['strategy_class']
              and args[args.index('--timerange') + 1] == interval,
              'live_development_forward_stage_binding')
    return original['stdout']


def _pool_startup(stdout, *, startups, freeze, result, packet, strategy_sha256, forward_plan=None):
    startup_prefix = 'QF_V4_STARTUP_BINDING_V1 '
    expected = dict(schema='qf.expression-startup-binding-research.v1', scope='ISOLATED_UNAUTHENTICATED',
                    qualification='NOT_GRANTED', attempt_id=result['attempt_id'], candidate_hash=result['candidate_hash'],
                    source_sha256=strategy_sha256, packet_sha256=freeze['pool_packet_sha256'],
                    receipt_sha256=packet['coarse_original_receipt'], startup_hours=startups[0])
    if forward_plan is not None:
        _need(not any(line.startswith(startup_prefix) for line in stdout.splitlines()),
              'live_development_pool_startup_identity')
        startup_prefix = 'QF_FORWARD_STARTUP_BINDING_V1 '
        expected.update(schema='qf.expression-forward-startup-binding-research.v1',
                        analysis_plan_id=result['analysis_plan_id'],
                        **{key: forward_plan[key] for key in ('strategy_class', 'finite_source_sha256',
                            'finite_last_execution_ms', 'terminal_target_sha256')})
    identities = [_pool_original_json(line[len(startup_prefix):]) for line in stdout.splitlines()
                  if line.startswith(startup_prefix)]
    _need(identities and all(type(value.get('startup_hours')) is int and value == expected for value in identities),
          'live_development_pool_startup_identity')


def _pool_trace(stdout, point, *, pairs, startups, freeze, result, packet, strategy_sha256, forward_plan=None):
    clock = point['decision_candle_open_ms']
    _pool_startup(stdout, startups=startups, freeze=freeze, result=result, packet=packet,
                  strategy_sha256=strategy_sha256, forward_plan=forward_plan)
    prefix = 'QF_GENERIC_RECURSIVE_V1 '
    traces = [_pool_original_json(line[len(prefix):]) for line in stdout.splitlines() if line.startswith(prefix)]
    _need(len(traces) == 1, 'live_development_pool_trace')
    trace = traces[0]
    _need(trace['packet_sha256'] == freeze['pool_packet_sha256'] and trace['clock_ms'] == clock,
          'live_development_pool_trace')
    samples = trace['samples']
    remaining = {(pair, startup) for pair in pairs for startup in startups}
    _need(type(samples) is list and len(samples) == len(remaining), 'live_development_pool_samples')
    for row in samples:
        pair = row['pair']
        key = (pair, row['startup'])
        _need(type(row['startup']) is int and key in remaining and type(row['base_rows']) is int and row['base_rows'] > 0
              and type(row['part_rows']) is int and row['part_rows'] > 0, 'live_development_pool_samples')
        remaining.remove(key)
        base, part = row['base'], row['part']
        _need(base == part and set(base) == _SAMPLE_FIELDS and all(type(base[k]) is type(part[k]) for k in base)
              and type(base['clock_ms']) is int and base['clock_ms'] == clock
              and type(base['eligible']) is int and base['eligible'] > 0
              and type(base['score']) in (int, float) and math.isfinite(base['score'])
              and struct.pack('>d', base['score']) == struct.pack('>d', part['score'])
              and base['rebalance'] is True and type(base['long']) is bool and type(base['short']) is bool,
              'live_development_pool_samples')
        symbol = pair.split('/')[0] + 'USDT'
        _need(base['long'] == (symbol in point['long']) and base['short'] == (symbol in point['short']),
              'live_development_pool_targets')


def _forward_pool_plan(freeze, diagnostics, packet, result, strategy_sha256, window):
    plan_pin = freeze['pool_forward_plan_sha256']
    plan = _pool_pinned_json(diagnostics['plan_original'], plan_pin)
    # The plan ID uses the original research digest, including JSON separators.
    encode = lambda value: json.dumps(value, sort_keys=True, allow_nan=False).encode()
    terminal = _pool_pinned_json(diagnostics['terminal_original'], freeze['pool_forward_terminal_sha256'])
    decision = {key: value for key, value in terminal.items() if key != 'identity_sha256'}
    last = packet['rebalance_points'][-1]
    request_fields = ('finite_plan_id', 'finite_request_id', 'finite_source_sha256', 'finite_last_execution_ms',
                      'packet_sha256', 'strategy_sha256', 'strategy_class', 'terminal_target_sha256')
    request = dict(schema='qf.fine-analysis-forward-request-research.v1',
                   **{key: plan[key] for key in request_fields})
    _need(plan['schema'] == 'qf.fine-analysis-plan.v5-forward-research' and sha256(encode(plan)) == plan_pin
          and plan['request_id'] == result['analysis_request_id'] == sha256(encode(request))
          and plan['strategy_sha256'] == strategy_sha256 and plan['strategy_class'] == diagnostics['strategy']
          and plan['input_version'] == freeze['pool_input_version'] and plan['timerange'] == window
          and plan['packet_sha256'] == freeze['pool_packet_sha256']
          and _digest(plan['finite_source_sha256']) and plan['finite_source_sha256'] != strategy_sha256
          and _digest(plan['source_manifest_sha256'])
          and plan['source_manifest_sha256'] == result['source_code']['manifest_sha256']
          and type(plan['fee_multiplier']) is int and plan['fee_multiplier'] == 2
          and result['analysis_plan_id'] == plan_pin
          and result['candidate_hash'] == sha256(canonical({'schema': 'qf.fine-analysis-candidate.v1',
                                                          'plan_id': plan_pin})),
          'live_development_forward_plan_binding')
    _need(set(decision) == {'schema', 'packet_sha256', 'receipt_sha256', 'input_identity_sha256',
                           'decision_candle_open_ms', 'executable_open_ms', 'long', 'short'}
          and terminal['schema'] == 'qf.expression-forward-terminal-target-research.v1'
          and terminal['identity_sha256'] == plan['terminal_target_sha256'] == sha256(canonical(decision))
          and _digest(terminal['input_identity_sha256'])
          and terminal['packet_sha256'] == plan['packet_sha256']
          and terminal['receipt_sha256'] == packet['coarse_original_receipt']
          and terminal['decision_candle_open_ms'] == last['decision_candle_open_ms']
          and terminal['executable_open_ms'] == last['executable_open_ms'] == plan['finite_last_execution_ms']
          and type(terminal['long']) is list and type(terminal['short']) is list
          and bool(terminal['long']) and len(terminal['long']) == len(terminal['short'])
          and len(terminal['long'] + terminal['short']) == len(set(terminal['long'] + terminal['short']))
          and set(terminal['long'] + terminal['short']) <= set(packet['pool']),
          'live_development_forward_terminal_binding')
    return plan, dict(last, long=terminal['long'], short=terminal['short'])


def _sdk_profit(value):
    _need(type(value) in (int, Decimal), 'live_development_realized_drawdown_profit')
    amount = Decimal(value)
    _need(amount.is_finite() and amount.copy_abs() < 10**18
          and amount.as_tuple().exponent >= -18, 'live_development_realized_drawdown_profit')
    return amount


def _realized_drawdown_report(original, pin, strategy, pairs, start, end, fee, capital, *, strict_exits=False):
    document = _pool_pinned_json(original, pin, parse_float=Decimal)
    reports = document.get('strategy') if type(document) is dict else None
    _need(type(reports) is dict and set(reports) == {strategy}, 'live_development_realized_drawdown_strategy')
    report = reports[strategy]
    start_ms, end_ms = start * 1000, end * 1000
    _need(type(report) is dict and report.get('strategy_name') == strategy
          and report.get('timeframe') == '1h' and report.get('timerange') == f'{start - 3600}-{end}'
          and report.get('backtest_start_ts') == start_ms - _HOUR_MS
          and report.get('backtest_end_ts') == end_ms - _HOUR_MS
          and type(report.get('pairlist')) is list and len(report['pairlist']) == len(pairs)
          and set(report['pairlist']) == set(pairs) and report.get('starting_balance') == capital,
          'live_development_realized_drawdown_window')
    trades = report.get('trades')
    _need(type(trades) is list and bool(trades) and type(report.get('total_trades')) is int
          and report['total_trades'] == len(trades), 'live_development_realized_drawdown_trades')
    settled = {}
    natural_net, natural_count = Decimal(0), 0
    seen = set()
    for trade in trades:
        _need(type(trade) is dict and type(trade.get('open_timestamp')) is int
              and type(trade.get('close_timestamp')) is int
              and start_ms <= trade['open_timestamp'] <= trade['close_timestamp'] < end_ms
              and trade.get('is_open') is False and trade.get('pair') in pairs
              and type(trade.get('exit_reason')) is str and bool(trade['exit_reason'])
              and trade.get('fee_open') == trade.get('fee_close') == fee,
              'live_development_realized_drawdown_trade')
        if strict_exits:
            # With a frozen rule-exit floor every trade must be a known rule or
            # window exit, and one position may not be counted twice (#1206).
            _need(trade['exit_reason'] in _RULE_EXIT_REASONS + _WINDOW_EXIT_REASONS,
                  'live_development_rule_exit_unclassified')
            position = (trade['pair'], trade['open_timestamp'])
            _need(position not in seen, 'live_development_rule_exit_duplicate')
            seen.add(position)
        profit = _sdk_profit(trade.get('profit_abs'))
        closed = trade['close_timestamp']
        settled[closed] = settled.get(closed, Decimal(0)) + profit
        if trade['exit_reason'] not in _WINDOW_EXIT_REASONS:
            natural_net += profit
            natural_count += 1
    # The report supplies a close timestamp, but no ordering inside that instant.
    level = peak = maximum = Decimal(0)
    for closed in sorted(settled):
        level += settled[closed]
        peak = max(peak, level)
        maximum = max(maximum, peak - level)
    _need(abs(level - _sdk_profit(report.get('profit_total_abs'))) <= _SDK_PNL_UNIT * len(trades),
          'live_development_realized_drawdown_report_total')
    return maximum, natural_net, natural_count


def _forward_realized_drawdown(freeze, diagnostics, packet, pairs, start, end):
    frozen = freeze[_REALIZED_DRAWDOWN_FIELD]
    originals = diagnostics['realized_drawdown_originals']
    strategy = diagnostics['strategy']
    _need(type(originals) is dict and set(originals) == {'baseline_report', 'candidate_report'}
          and frozen['baseline_strategy'] != strategy, 'live_development_realized_drawdown_originals')
    source_fee, starting_balance = packet.get('source_fee_per_side'), packet.get('capital')
    _need(type(source_fee) in (int, float) and 0 <= source_fee < math.inf
          and type(starting_balance) in (int, float) and 0 < starting_balance < math.inf,
          'live_development_realized_drawdown_terms')
    with localcontext() as ctx:
        ctx.prec = 60
        fee = Decimal(str(source_fee)) * 2
        capital = Decimal(str(starting_balance))
        baseline, _, _ = _realized_drawdown_report(
            originals['baseline_report'], frozen['baseline_report_sha256'], frozen['baseline_strategy'],
            pairs, start, end, fee, capital)
        candidate, natural_net, natural_count = _realized_drawdown_report(
            originals['candidate_report'], frozen['candidate_report_sha256'], strategy,
            pairs, start, end, fee, capital, strict_exits=_RULE_EXIT_FLOOR_FIELD in freeze)
    _need(candidate <= baseline, 'live_development_realized_drawdown_regression')
    _need(natural_count > 0, 'live_development_realized_drawdown_natural_exits')
    if _RULE_EXIT_FLOOR_FIELD in freeze:
        _need(natural_count >= freeze[_RULE_EXIT_FLOOR_FIELD], 'live_development_rule_exits_below_floor')
    return {'basis': frozen['basis'], 'baseline_usdt': format(baseline, 'f'),
            'candidate_usdt': format(candidate, 'f')}, natural_net, natural_count


def _verify_development_pool(freeze, diagnostics, pairs, strategy_sha256, *, forward=False):
    """Require the original frozen portfolio, one attempt, and every active decision."""
    try:
        packet = _pool_pinned_json(diagnostics['packet_original'], freeze['pool_packet_sha256'])
        result = _pool_pinned_json(diagnostics['result_original'], freeze['pool_result_sha256'])
        _need(type(pairs) is list and len(pairs) == 30 and len(set(pairs)) == 30
              and set(pairs) == {symbol[:-4] + '/USDT:USDT' for symbol in packet['pool']
                                 if type(symbol) is str and re.fullmatch('[A-Z0-9]+USDT', symbol)}
              and len(packet['pool']) == len(pairs), 'live_development_pool_pairs')
        scope = 'FORWARD_ADAPTED_FULL_POOL' if forward else 'GENERIC_ADAPTED_FULL_POOL'
        _need(result['schema'] == 'qf.fine-analysis-result.v1'
              and result['execution_status'] == 'COMPLETE' and result['qualification'] == 'NOT_GRANTED'
              and result['diagnostic_scope'] == scope
              and all(re.fullmatch('[0-9a-f]{64}', result[key])
                      for key in ('attempt_id', 'candidate_hash', 'analysis_request_id')),
              'live_development_pool_result')
        start = int(utc(freeze['start']).timestamp())
        end = int(utc(freeze['end']).timestamp())
        window = f'{start - 3600}-{end}'
        points = packet['rebalance_points']
        clocks = [point['decision_candle_open_ms'] for point in points]
        period = packet.get('period_hours')
        _need(type(period) is int and period > 0 and packet.get('data_end_ms') == end * 1000,
              'live_development_pool_clock')
        # The source panel ends before `end` and includes a final flat decision.
        grid = range(start * 1000 - _HOUR_MS, end * 1000 - _HOUR_MS, period * _HOUR_MS)
        _need(clocks and len(clocks) == len(grid)
              and all(type(clock) is int and clock % _HOUR_MS == 0 and clock == expected
                      and point.get('executable_open_ms') == clock + _HOUR_MS
                      for point, clock, expected in zip(points, clocks, grid))
              and points[-1].get('long') == points[-1].get('short') == [],
              'live_development_pool_clock')
        for point in points:
            long, short = point['long'], point['short']
            _need(type(long) is list and type(short) is list and len(set(long + short)) == len(long) + len(short)
                  and set(long + short) <= set(packet['pool'])
                  and point['executable_open_ms'] == point['decision_candle_open_ms'] + _HOUR_MS,
                  'live_development_pool_targets')
        active = [point for point in points if point['long'] or point['short']]
        plan = None
        if forward:
            _need(len(active) + 1 == len(points), 'live_development_forward_clock_coverage')
            plan, terminal = _forward_pool_plan(freeze, diagnostics, packet, result, strategy_sha256, window)
            active.append(terminal)
        records = result['decision_coverage']
        coverage = records['coverage']
        startups = coverage['startup_candles']
        _need(type(startups) is list and len(startups) >= 4 and all(type(n) is int and n > 0 for n in startups)
              and startups == sorted(set(startups)) and active, 'live_development_pool_coverage')
        expected_coverage = dict(status='PASS', scope=_COVERAGE, qualification='NOT_GRANTED',
                                 decision_count=len(active), pair_count=len(pairs),
                                 samples=len(active) * len(pairs) * len(startups), startup_candles=startups)
        if forward:
            _need(len(startups) == 4 and plan['startup_proposal']['effective'] == startups
                  and plan['startup_proposal']['strategy_startup'] == startups[0],
                  'live_development_forward_startup_coverage')
            expected_coverage.update(scope=_FORWARD_COVERAGE, terminal_target_sha256=plan['terminal_target_sha256'])
        _need(coverage == expected_coverage
              and result['bounded_recursive'] == coverage, 'live_development_pool_coverage')
        expected = ['generic_recursive_' + str(point['decision_candle_open_ms']) for point in active]
        _need([row['tag'] for row in records['stages']] == expected
              and set(diagnostics['recursive']) == {'lookahead', 'recursive', *expected}
              and set(result['reports']) == {'lookahead', 'recursive'},
              'live_development_pool_stage_set')
        lookahead = result['reports']['lookahead']
        csv_raw = diagnostics['lookahead']['csv'].encode()
        original_csv, = lookahead['analysis_artifacts']
        _need(lookahead['analysis_status'] == 'PASS' and original_csv['bytes'] == len(csv_raw)
              and original_csv['sha256'] == sha256(csv_raw), 'live_development_pool_lookahead_original')
        for tag, row in result['reports'].items():
            stdout = _pool_stage_original(row, diagnostics['recursive'][tag], tag=tag, result=result, freeze=freeze,
                   strategy_sha256=strategy_sha256, window=window, forward_plan=plan)
            if forward:
                _pool_startup(stdout, startups=startups, freeze=freeze, result=result, packet=packet,
                              strategy_sha256=strategy_sha256, forward_plan=plan)
        recursive = diagnostics['recursive']['recursive']
        # The adapter can report UNKNOWN even when the original SDK output
        # explicitly passes. Require that evidence as well as the pool trace.
        _need(result['reports']['recursive'].get('analysis_status') in ('PASS', 'UNKNOWN'),
              'live_development_pool_recursive_status')
        _recursive_output(dict(exit_code=0, stdout=recursive['stdout'], stderr=recursive['stderr']))
        for point, row in zip(active, records['stages']):
            tag = row['tag']
            stdout = _pool_stage_original(row, diagnostics['recursive'][tag], tag=tag, result=result, freeze=freeze,
                            strategy_sha256=strategy_sha256, window=window, forward_plan=plan)
            _pool_trace(stdout, point, pairs=pairs, startups=startups, freeze=freeze, result=result, packet=packet,
                   strategy_sha256=strategy_sha256, forward_plan=plan)
        if forward and _REALIZED_DRAWDOWN_FIELD in freeze:
            return _forward_realized_drawdown(freeze, diagnostics, packet, pairs, start, end)
    except ContractError:
        raise
    except (AttributeError, IndexError, KeyError, OverflowError, RecursionError, TypeError, ValueError) as error:
        raise ContractError('live_development_pool_original') from error


def verified_holdout_decision(freeze_raw, evaluation_raw, native_evaluation_raw, registration_raw, model_raw,
                              diagnostics_raw, files, now, *, strategy, exposure_raw=None, kind=HOLDOUT):
    freeze = _holdout_freeze(freeze_raw)
    development = kind == DEVELOPMENT
    _need(freeze['candidate_sha256'] == holdout_candidate_sha256(files), 'live_holdout_freeze_binding')
    engine = freeze.get('engine', _LEGACY_HOLDOUT_ENGINE)
    evidence = json.loads(files['evidence.json'])
    _need(evidence.get('freqtrade_version') == engine, 'live_holdout_engine_binding')
    registered = verify_holdout_registration(freeze_raw, registration_raw, now, model_raw=model_raw, kind=kind)
    model = _holdout_model(freeze, model_raw)
    evaluation = strict_json(evaluation_raw)
    native = strict_json(native_evaluation_raw, limit=1_000_000)
    historical = freeze['schema'] == HISTORICAL_FREEZE
    evaluation_fields = {'schema', 'freeze_sha256', 'evaluated_at', 'raw_evaluation_sha256',
                         'diagnostics_sha256', 'lookahead', 'recursive'}
    schema = 'qf.live.development-evaluation.v1' if development else 'qf.live.holdout-evaluation.v2'
    _need(type(evaluation) is dict and set(evaluation) == (
          evaluation_fields | {'exposure_sha256'} if historical else evaluation_fields)
          and evaluation['schema'] == schema
          and evaluation['freeze_sha256'] == sha256(freeze_raw)
          and evaluation['raw_evaluation_sha256'] == sha256(native_evaluation_raw)
          and evaluation['diagnostics_sha256'] == sha256(diagnostics_raw)
          and evaluation['lookahead'] == evaluation['recursive'] == 'PASS', 'live_holdout_evaluation_binding')
    native_fields = {'schema', 'freeze_sha256', 'cost_model_sha256', 'evaluator_sha256',
                     'gross_usdt', 'commission_usdt', 'funding_usdt'}
    if not development:
        native_fields.update(('slippage_usdt', 'unfilled_usdt'))
    if 'engine' in freeze:
        native_fields.add('engine')
    if historical or development:
        native_fields.add('history_sha256')
    schema = ('qf.live.development-cost-result.v1' if development else
              'qf.live.holdout-cost-result.v2' if historical else 'qf.live.holdout-cost-result.v1')
    _need(type(native) is dict and set(native) == native_fields
          and native['schema'] == schema
          and native['freeze_sha256'] == evaluation['freeze_sha256']
          and native['cost_model_sha256'] == freeze['cost_model_sha256']
          and native['evaluator_sha256'] == model['evaluator_sha256']
          and native.get('engine', _LEGACY_HOLDOUT_ENGINE) == engine, 'live_holdout_cost_source_binding')
    evaluated = utc(evaluation['evaluated_at'])
    _need(utc(freeze['end']) <= evaluated <= now, 'live_holdout_window_binding')
    if historical:
        _historical_exposure(freeze_raw, freeze, registration_raw, registered, evaluated, exposure_raw)
        _need(evaluation['exposure_sha256'] == sha256(exposure_raw)
              and native['history_sha256'] == freeze['history_sha256'], 'live_holdout_exposure_binding')
        # The v1 declaration binds these bytes, but cannot attest their first read.
        raise ContractError('live_holdout_first_exposure_needs_independent_evidence')
    _need(exposure_raw is None, 'live_holdout_exposure_binding')
    if development:
        _need(registered <= evaluated and native['history_sha256'] == freeze['history_sha256'],
              'live_development_evaluation_scope')
    # Known native frozen fits carry their training cutoff in the candidate.
    # Other strategies still require an independently frozen input assertion.
    try:
        exports = [ast.literal_eval(node.value) for node in ast.parse(files['strategy.py']).body
                   if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == 'FROZEN_EXPORTS'
                       for target in node.targets)]
        if exports:
            _need(len(exports) == 1 and type(exports[0]) is dict and exports[0]
                  and all(type(row['trained_timestamp']) is int for row in exports[0].values()), 'live_holdout_model_freeze')
            training_cutoff = datetime.fromtimestamp(max(row['trained_timestamp'] for row in exports[0].values()), timezone.utc)
            _need(training_cutoff == utc(freeze['training_cutoff']), 'live_holdout_model_freeze')
    except (SyntaxError, ValueError, TypeError, KeyError, OverflowError, RecursionError, OSError) as exc:
        raise ContractError('live_holdout_model_freeze') from exc
    development_pairs = None
    if development:
        fragment = strict_json(files['config_fragment.json'])
        if _DEVELOPMENT_POOL_PINS <= freeze.keys():
            # Full-pool proofs execute the baked strategy without parameter
            # overrides and with the hourly USD-M execution contract.
            _need(strict_json(files['params.json']) == {}, 'live_development_pool_params_binding')
            _need(type(fragment) is dict and fragment.get('timeframe') == '1h'
                  and fragment.get('trading_mode') == 'futures' and fragment.get('margin_mode') == 'isolated'
                  and fragment.get('leverage_max') == 'EXCHANGE', 'live_development_pool_config_binding')
        development_pairs = fragment['pairs']
    risk_comparison = _holdout_diagnostics(
        freeze_raw, diagnostics_raw, strategy, engine,
        development_pairs=development_pairs, strategy_source_sha256=sha256(files['strategy.py']))

    def cost(name, *, signed=False):
        value = native[name]
        _need(type(value) is str and re.fullmatch(('-?' if signed else '') + r'[0-9]{1,18}(?:\.[0-9]{1,18})?', value),
              'live_holdout_cost_number')
        return Decimal(value)

    with localcontext() as decimal:
        decimal.prec = 60
        net = (cost('gross_usdt', signed=True) - model['commission_multiplier'] * cost('commission_usdt')
               + cost('funding_usdt', signed=True))
        if not development:
            net -= cost('slippage_usdt') + cost('unfilled_usdt')
        if risk_comparison is not None:
            realized_drawdown, natural_net, natural_count = risk_comparison
            _need(abs(net - natural_net) <= _SDK_PNL_UNIT * natural_count,
                  'live_development_realized_drawdown_cost_net')
    _need(net > 0, 'live_holdout_net_not_positive')
    decision = {**{name: freeze[name] for name in ('preregistered_at', 'start', 'end')},
                'registration_sha256': sha256(registration_raw), 'net_usdt': format(net, 'f'),
                'costs': _COSTS[:2] if development else _COSTS}
    if development:
        decision.update(economic_qualification='NOT_GRANTED', costs_to_measure=_COSTS[2:])
    if risk_comparison is not None:
        decision['realized_drawdown'] = realized_drawdown
        if _RULE_EXIT_FLOOR_FIELD in freeze:
            decision['rule_exits'] = {'count': natural_count, 'floor': freeze[_RULE_EXIT_FLOOR_FIELD]}
    return decision


def probe_plan(raw):
    plan = strict_json(raw)
    fields = {'schema', 'experiment_id', 'origin_trial_record_id', 'prereg_sha256', 'authorization_source',
              'candidate_sha256', 'pairs', 'entry_sizing', 'purpose', 'start', 'end'}
    _need(isinstance(plan, dict), 'live_probe_plan_binding')
    if plan.get('schema') == 'qf.live.cost-probe-plan.v2':
        fields.add('engine')
        _need(plan.get('engine') == '2026.11', 'live_probe_engine_binding')
    else:
        _need(plan.get('schema') == 'qf.live.cost-probe-plan.v1', 'live_probe_plan_binding')
    _need(set(plan) == fields
          and plan['purpose'] == PROBE and plan['entry_sizing'] == 'VENUE_MINIMUM'
          and all(_digest(plan[k]) for k in ('candidate_sha256', 'prereg_sha256', 'origin_trial_record_id'))
          and isinstance(plan['experiment_id'], str) and bool(plan['experiment_id'])
          and isinstance(plan['authorization_source'], str) and bool(plan['authorization_source'].strip())
          and isinstance(plan['pairs'], list) and bool(plan['pairs'])
          and all(isinstance(pair, str) and pair for pair in plan['pairs'])
          and len(set(plan['pairs'])) == len(plan['pairs']) and utc(plan['start']) < utc(plan['end']),
          'live_probe_plan_binding')
    return plan


def verify_probe_paper_engine(plan, row, freeze, config):
    """Check the Root-held paper originals before sealing a versioned probe plan."""
    from executor.account_native_client import MINI_PAPER_ENGINES

    trial = row['result']
    body = {k: v for k, v in row.items() if k != 'record_id'}
    origin = sha256(json.dumps(body, sort_keys=True, allow_nan=False).encode())
    _need(row.get('classification') == 'FREQAI_EXPERIMENT'
          and trial.get('classification') == 'FORWARD_PREREGISTRATION'
          and row.get('record_id') == origin == plan['origin_trial_record_id']
          and row.get('experiment_id') == trial.get('experiment_id') == plan['experiment_id']
          and trial.get('purpose') == PROBE and trial.get('economic_qualification') == 'NOT_GRANTED',
          'live_probe_candidate_binding')
    parent = trial['parent_paper']
    transition = freeze.get('engine_transition', {})
    engine = plan['engine']
    try:
        start, end = cost_probe_window(trial, plan['authorization_source'])
        registered_engine = registered_probe_engine(trial)
    except QuoteError as exc:
        raise ContractError(str(exc)) from exc
    _need(registered_engine == engine
          and trial.get('family') == 'GENERATED_PAST_RETURN_1H'
          and parent.get('schema') == freeze.get('schema') == 'generated_return_forward/v2'
          and transition.get('engine') == engine and transition.get('image') == MINI_PAPER_ENGINES[engine]['image']
          and transition.get('scope') == 'NEW_INDEPENDENT_NATIVE_BOOK' and _digest(transition.get('predecessor_freeze'))
          and config.get('dry_run') is True and freeze['execution'].get('dry_run') is True
          and config['qf_return_paper']['freeze_sha256'] == parent['freeze_sha256']
          and freeze['strategy_sha256'] == parent['strategy_sha256']
          and config['exchange']['pair_whitelist'] == trial['pairs'] == plan['pairs']
          and utc(freeze['frozen_at']) <= utc(trial['at']) < start
          and utc(freeze['forward_start']) <= start <= utc(plan['start']) < utc(plan['end']) <= end
          and end <= utc(freeze['observation_end']), 'live_probe_paper_engine_original')


def verified_probe_candidate(files, plan, prereg, signed_at, registered_at):
    from executor.intake_v1 import _json_data

    evidence = _json_data(files['evidence.json'])
    refs = evidence.get('forward_refs')
    _need(isinstance(refs, dict) and isinstance(refs.get('prereg_ref'), dict), 'live_probe_prereg_reference')
    reference = refs['prereg_ref']
    row = _json_data(prereg)
    _need(isinstance(row, dict) and isinstance(row.get('result'), dict)
          and row['result'].get('classification') == 'FORWARD_PREREGISTRATION', 'live_probe_candidate_binding')
    try:
        start, end = cost_probe_window(row['result'], plan['authorization_source'])
        _need(registered_probe_engine(row['result']) == plan.get('engine', _LEGACY_HOLDOUT_ENGINE),
              'live_probe_engine_binding')
    except QuoteError as error:
        raise ContractError(str(error)) from error
    body = {k:v for k,v in row.items() if k != 'record_id'}
    algorithm = reference.get('record_digest_algorithm')
    _need(algorithm in ('CORE_CANONICAL_V1', 'FREQAI_DEFAULT_JSON_V1'), 'live_probe_prereg_algorithm')
    wire = (json.dumps(body, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
            if algorithm == 'CORE_CANONICAL_V1' else json.dumps(body, sort_keys=True, allow_nan=False))
    pairs = strict_json(files['config_fragment.json'])['pairs']
    registered_pairs = row['result'].get('pairs')
    expected = {'source': plan['authorization_source'], 'purpose': PROBE, 'experiment_id': plan['experiment_id'],
                'origin_trial_record_id': plan['origin_trial_record_id']}
    _need(sha256(prereg) == reference.get('sha256') == plan['prereg_sha256']
          and row.get('classification') == 'FREQAI_EXPERIMENT'
          and sha256(wire.encode()) == row.get('record_id') == plan['origin_trial_record_id']
          and row.get('experiment_id') == row['result'].get('experiment_id') == plan['experiment_id']
          and evidence.get('execution_probe') == expected
          and evidence.get('origin_trial_record_id') == expected['origin_trial_record_id']
          and plan['candidate_sha256'] == holdout_candidate_sha256(files)
          and isinstance(registered_pairs, list) and all(isinstance(pair, str) for pair in registered_pairs)
          and set(pairs) <= set(plan['pairs']) <= set(registered_pairs)
          and start <= utc(plan['start']) < utc(plan['end']) <= end
          and registered_at <= signed_at, 'live_probe_candidate_binding')


def signed_return_contract(source, strategy_class):
    """Read the pinned renderer output without importing or executing its code."""
    names = {'signal_kind', 'timeframe', 'lookback_hours', 'hold_hours', 'threshold',
             'stoploss', 'can_short', 'startup_candle_count'}
    try:
        body = ast.parse(source).body
        cls, = [node for node in body if isinstance(node, ast.ClassDef) and node.name == strategy_class]
        def constants(nodes, wanted):
            values = {}
            for node in nodes:
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    name = node.targets[0].id
                    if name in wanted:
                        if name in values:
                            raise ValueError('duplicate declaration')
                        values[name] = ast.literal_eval(node.value)
            if set(values) != wanted:
                raise ValueError('missing declaration')
            return values
        return constants(body, {'FROZEN_RULE_BINDING'})['FROZEN_RULE_BINDING'], constants(cls.body, names)
    except (KeyError, TypeError, ValueError, SyntaxError) as exc:
        raise ContractError('native_rule_probe_strategy_mismatch') from exc


def _registered_return_rule(files, strategy_class, plan, prereg):
    frozen, settings = signed_return_contract(files['strategy.py'], strategy_class)
    try:
        trial = strict_json(prereg)['result']
        rule, paper, scope = trial['rule'], trial['parent_paper'], trial['execution_cost_sampling']
        _need(isinstance(paper, dict) and paper.get('schema') == 'generated_return_forward/v2',
              'live_registered_return_rule_paper_schema')
        signed = strict_json(files['config_fragment.json'])
        fees = json.loads(files['evidence.json'])['execution_commission_read']
        _need(fees['plan_valid_until'] == plan['end'], 'live_registered_rule_commission_deadline')
        parents = {p: dict(trial=v['parent_trial_id'], candidate=v['candidate_id'],
                           plan_sha256=v['parent_plan']['sha256'], candidate_sha256=v['parent_candidate']['sha256'])
                   for p, v in paper['parent_plans'].items()}
        _need(trial['family'] == 'GENERATED_PAST_RETURN_1H' and settings['signal_kind'] == 'past_return'
              and signed['timeframe'] == settings['timeframe'] == rule['timeframe'] == '1h'
              and signed['pairs'] == plan['pairs'] == trial['pairs'] == sorted(parents)
              and frozen['parents'] == parents and frozen['paper_freeze_sha256'] == paper['freeze_sha256']
              and frozen['paper_strategy_sha256'] == paper['strategy_sha256']
              and frozen['prereg_sha256'] == plan['prereg_sha256']
              and frozen['experiment_id'] == plan['experiment_id']
              and frozen['origin_trial_record_id'] == plan['origin_trial_record_id']
              and frozen['start'] == scope['start'] and frozen['sample_end'] == scope['end']
              and utc(frozen['sample_end']) <= utc(frozen['paper_end'])
              and settings['can_short'] is False and rule['direction'] == 'long'
              and type(rule['decision_delay_hours']) is int and rule['decision_delay_hours'] > 0
              and all(type(item[key]) is int for item in (settings, rule) for key in ('hold_hours', 'lookback_hours'))
              and type(settings['startup_candle_count']) is int
              and 0 < rule['hold_hours'] == settings['hold_hours'] < rule['lookback_hours'] == settings['lookback_hours']
              and settings['startup_candle_count'] == rule['lookback_hours'] + rule['decision_delay_hours'] + 1
              and Decimal(str(settings['threshold'])) == Decimal(rule['threshold_strict_gt'])
              and -1 < Decimal(str(settings['stoploss'])) < 0, 'live_registered_return_rule_binding')
    except ContractError:
        raise
    except (KeyError, TypeError, ValueError, ArithmeticError, AttributeError) as exc:
        raise ContractError('live_registered_return_rule_binding') from exc
    # Native binding documents use the contract's decimal-string representation.
    settings.update(threshold=str(settings['threshold']), stoploss=str(settings['stoploss']))
    return dict(settings=settings, delay_hours=rule['decision_delay_hours'], pairs=plan['pairs'],
                start=plan['start'], end=plan['end'], source_start=frozen['start'],
                sample_end=frozen['sample_end'], paper_end=frozen['paper_end'])


def _same_typed(left, right):
    """Equality that also keeps JSON types apart, so True never stands for 1 (#1206)."""
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return left.keys() == right.keys() and all(_same_typed(left[key], right[key]) for key in left)
    if type(left) is list:
        return len(left) == len(right) and all(map(_same_typed, left, right))
    return left == right


def protected_first_entry(raw, record, files, now, *, renewal=None, renewal_original_sha256=None, holdout=None,
                          probe=None, signed_at=None):
    """Read one externally verified, exact Hub-owned first-entry receipt.

    Its protected publisher must already have checked the original holdout and
    execution assumptions, or verified the independent cost-probe permission.
    Bytes from the signed strategy package cannot issue this receipt.
    """
    receipt = strict_json(raw)
    common = {'schema_version', 'kind', 'package_sha256', 'profile_sha256',
              'evidence_sha256', 'original_sha256', 'valid_until', 'decision'}
    _need(type(receipt) is dict and (set(receipt) == common)
          and type(receipt['schema_version']) is int and receipt['schema_version'] == 1,
          'live_first_entry_receipt_fields')
    _need(record['account_gate_scope'].get('entry_sizing') == 'VENUE_MINIMUM'
          and receipt['package_sha256'] == record['package_sha256']
          and receipt['profile_sha256'] == record['native_profile_sha256']
          and receipt['evidence_sha256'] == sha256(files['evidence.json'])
          and _digest(receipt['original_sha256'])
          and now < utc(receipt['valid_until']) <= utc(record['expires_at']),
          'live_first_entry_receipt_binding')
    evidence = json.loads(files['evidence.json'])
    kind = receipt['kind']
    policy = record['account_gate_scope'].get('account_policy', {})
    from executor.position_policy import RULE_PROBE
    if policy.get('algorithm') == RULE_PROBE:
        pins = policy['rule_probe']
        _need(kind == PROBE and receipt['original_sha256'] == pins['plan_sha256']
              and sha256(files['strategy.py']) == pins['strategy_sha256'], 'live_rule_probe_plan_binding')
    decision = receipt['decision']
    if kind in EVALUATED_MINIMUM:
        label = evidence.get('qualification')
        scope_matches = (label == DEVELOPMENT and evidence.get('formal_qualification') == 'NOT_GRANTED'
                         and record.get('freqtrade_version_required') == '2026.11'
                         and record['account_gate_scope'].get('freqtrade_version_required') == '2026.11'
                         if kind == DEVELOPMENT else label not in (PROBE, DEVELOPMENT))
        _need(scope_matches and evidence.get('lookahead') == evidence.get('recursive') == 'PASS',
              'live_first_entry_holdout_unqualified')
        _need(holdout is not None, 'live_holdout_original_missing')
        originals, exposure_raw = holdout
        _need(sha256(originals[1]) == receipt['original_sha256'], 'live_holdout_original_missing')
        _need(_same_typed(decision, verified_holdout_decision(*originals, files, now, strategy=record['strategy_class'],
                                                              exposure_raw=exposure_raw, kind=kind)),
              'live_holdout_decision_changed')
    elif kind == PROBE:
        _need(type(decision) is dict and set(decision) == {'experiment_id'}
              and type(decision['experiment_id']) is str and bool(decision['experiment_id'])
              and evidence.get('qualification') == PROBE
              and evidence.get('formal_qualification') == 'NOT_GRANTED'
              and evidence.get('experiment_id') == decision['experiment_id'],
              'live_first_entry_probe_scope')
        _need(probe is not None and signed_at is not None, 'live_probe_original_missing')
        plan, prereg, binding = probe
        engine = plan.get('engine', _LEGACY_HOLDOUT_ENGINE)
        _need(evidence.get('freqtrade_version') == engine, 'live_probe_engine_binding')
        if 'engine' in plan:
            _need(policy.get('algorithm') == RULE_PROBE
                  and engine == record.get('freqtrade_version_required')
                  and engine == record['account_gate_scope'].get('freqtrade_version_required'),
                  'live_probe_execution_engine_binding')
        _need(receipt['original_sha256'] == binding['plan_sha256'] and decision['experiment_id'] == plan['experiment_id']
              and utc(receipt['valid_until']) <= utc(plan['end']), 'live_probe_receipt_scope')
        verified_probe_candidate(files, plan, prereg, signed_at, utc(binding['registered_at']))
        proof = {'kind': kind, 'receipt_sha256': sha256(raw), 'valid_until': receipt['valid_until'],
                 'original_sha256': receipt['original_sha256'], 'probe_binding': binding}
        if policy.get('algorithm') == RULE_PROBE:
            proof['registered_rule'] = _registered_return_rule(files, record['strategy_class'], plan, prereg)
        return proof
    elif kind == RENEWAL:
        _need(renewal is not None and decision == renewal
              and receipt['original_sha256'] == renewal_original_sha256, 'live_renewal_training_binding')
        return {'kind': kind, 'receipt_sha256': sha256(raw), 'valid_until': receipt['valid_until'],
                'original_sha256': receipt['original_sha256'], **renewal}
    else:
        raise ContractError('live_first_entry_receipt_kind')
    return {'kind': kind, 'receipt_sha256': sha256(raw), 'valid_until': receipt['valid_until'],
            'original_sha256': receipt['original_sha256']}


def _hash(value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _float_values(value):
    if type(value) is list:
        return [_float_values(item) for item in value]
    if type(value) not in (int, float):
        raise ValueError('rolling_model_non_numeric')
    number = float(value)
    return 0.0 if number == 0 else number


def _utc_seconds(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', value):
        raise ValueError('rolling_deadline_format')
    return int(datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp())


def rolling_checkpoint_identity(manifest, files, record, *, with_exports=False,
                                normalize_legacy_trainer=False):
    """Read verified package bytes without evaluating its Python.

    Compare this identity only to a separately trusted incumbent. An outbox
    statement, a PREPARED row, or an equal digest is never that authority.
    """
    evidence = json.loads(files['evidence.json'])
    if evidence.get('qualification') != 'TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION':
        return None
    trial = evidence.get('origin_trial_record_id')
    experiment = evidence.get('experiment_id')
    if type(trial) is not str or not _HEX.fullmatch(trial) or type(experiment) is not str or not experiment:
        return None
    transition = R1314_TRAINER_OBSERVATION if normalize_legacy_trainer else None
    if transition is not None and trial != transition['origin']:
        return None

    fragment = json.loads(files['config_fragment.json'])
    scope = record['account_gate_scope']
    pairs = fragment['pairs']
    if (record.get('mode') != 'LIVE' or scope.get('environment') != 'LIVE'
            or scope.get('entry_sizing') != 'VENUE_MINIMUM' or record.get('pairs') != pairs
            or record.get('producer_id') != manifest['producer_id']
            or record.get('strategy_class') != manifest['strategy_class']):
        return None

    try:
        tree = ast.parse(files['strategy.py'])
        payloads = {}
        for node in tree.body:
            if (not isinstance(node, ast.Assign) or len(node.targets) != 1
                    or not isinstance(node.targets[0], ast.Name) or node.targets[0].id not in _PAYLOADS):
                if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                        isinstance(child, ast.Name) and child.id in _PAYLOADS for child in ast.walk(node)):
                    return None
                continue
            name = node.targets[0].id
            if name in payloads:
                return None
            payloads[name] = ast.literal_eval(node.value)
            node.value = ast.Constant(value=None)
        if set(payloads) not in (_PAYLOADS, _PAYLOADS - {'EXECUTION_COMMISSION_READ'}):
            return None
        if any(type(value) is not dict for value in payloads.values()):
            return None
        if any(set(payloads[key]) != set(pairs) for key in ('FROZEN_EXPORTS', 'MODEL_VALID_UNTIL',
                                                          'COMMISSION_OBSERVATIONS')):
            return None
        recipes, checkpoints = {}, {}
        for pair, model in payloads['FROZEN_EXPORTS'].items():
            if type(model) is not dict or set(model) != _MODEL_FIELDS:
                return None
            recipe = {key: model[key] for key in _MODEL_RECIPE}
            if (model['pair'] != pair or recipe['schema'] != 'QF_RIDGE_AFFINE_V1'
                    or recipe['algorithm'] != 'sklearn.Ridge'
                    or type(model['trained_timestamp']) is not int or model['trained_timestamp'] <= 0
                    or type(recipe['configuration_sha256']) is not str or not _HEX.fullmatch(recipe['configuration_sha256'])
                    or type(model['model_version']) is not str
                    or not model['model_version'].endswith('_' + str(model['trained_timestamp']))):
                return None
            for kind in ('feature_scaler', 'label_scaler'):
                if set(model[kind]) != _SCALER:
                    return None
                recipe[kind] = {key: model[kind][key] for key in ('clip', 'inverse_clips', 'feature_range')}
            if transition is not None:
                sources = recipe['sources']
                if type(sources) is not dict or sources.get(_TRAINER_SOURCE) != transition['before']:
                    return None
                recipe['sources'] = {**sources, _TRAINER_SOURCE: transition['after']}
            recipes[pair] = recipe
            trained = model['trained_timestamp']
            expiry = _utc_seconds(payloads['MODEL_VALID_UNTIL'][pair])
            if expiry <= trained:
                return None
            numeric = {key: _float_values(model[key]) for key in ('coefficients', 'intercept')}
            for kind in ('feature_scaler', 'label_scaler'):
                numeric[kind] = {key: _float_values(model[kind][key]) for key in ('scale', 'min')}
            checkpoints[pair] = {'trained_at': trained, 'sha256': _hash(model), 'valid_until': expiry,
                                 'fit_sha256': _hash(numeric)}
        commission = payloads.get('EXECUTION_COMMISSION_READ')
        if (commission != record.get('execution_commission_read')
                or commission is not None and commission['model_valid_until'] != payloads['MODEL_VALID_UNTIL']):
            return None
        fee_scope = {k: v for k, v in commission.items() if k != 'model_valid_until'} if commission else None
        strategy_body = ast.dump(tree, include_attributes=False)
        costs = payloads['COMMISSION_OBSERVATIONS']
        if commission is not None:
            verified_reader = hashlib.sha256(strategy_body.encode()).hexdigest() == _R1314_CURRENT_FEE_AST
            for pair in pairs:
                row = costs[pair]['60']
                if (not isinstance(row, dict) or row.get('complete') is not True
                        or any(not isinstance(row.get(side), dict) for side in ('long', 'short'))):
                    return None
                if verified_reader:
                    # These exact values are replaced before the frozen strategy
                    # can see them; all remaining values still bind the recipe.
                    for field in ('observed_at', 'valid_until', 'source_ref'):
                        row.pop(field, None)
                    for side in ('long', 'short'):
                        for field in ('entry_fee_rate', 'exit_fee_rate'):
                            row[side].pop(field, None)
        identity = dict(origin=trial, experiment=experiment, engine=evidence['freqtrade_version'],
                        producer=manifest['producer_id'], strategy=manifest['strategy_class'],
                        ast=strategy_body, fragment=fragment, commission_observations=costs,
                        parameters=hashlib.sha256(files['params.json']).hexdigest(), recipes=recipes,
                        fee_scope=fee_scope, account_scope={k: scope[k] for k in _SCOPE},
                        execution_profile=record['execution_profile_sha256'])
        digest = _hash(identity)
    except (KeyError, TypeError, ValueError, OverflowError, SyntaxError, RecursionError):
        return None
    result = {'sha256': digest, 'checkpoints': checkpoints}
    if with_exports:
        result['exports'] = payloads['FROZEN_EXPORTS']
    return result


def is_forward_checkpoint(candidate, incumbent, *, observed_at):
    if candidate is None or incumbent is None or candidate['sha256'] != incumbent['sha256']:
        return False
    previous, current = incumbent['checkpoints'], candidate['checkpoints']
    if current.keys() != previous.keys():
        return False
    advanced = False
    for pair, model in current.items():
        old = previous[pair]
        if not old['trained_at'] <= model['trained_at'] <= observed_at < model['valid_until']:
            return False
        if model['trained_at'] == old['trained_at']:
            if model != old:
                return False
        else:
            # The incumbent's independently bound deadline determines the recipe's
            # lifetime. A renamed, numerically identical fit cannot renew it.
            if (model['valid_until'] - model['trained_at'] != old['valid_until'] - old['trained_at']
                    or model['fit_sha256'] == old['fit_sha256']):
                return False
            advanced = True
    return advanced
