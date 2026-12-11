"""One historical FreqAI backend for the existing registered research lifecycle.

No venue access, strategy export or production adoption. Full execution costs
and independent confirmation remain separate evidence, not inferred from ZIP.
"""
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import threading
import time
from contextlib import contextmanager, nullcontext
from decimal import Decimal
from datetime import datetime, timedelta, timezone

from producer import freqai_research as F

SOURCES = ('producer/freqai_research.py', 'producer/freqai_historical_run.py',
    'producer/freqai_historical_strategy.py', 'producer/freqai_multi_target_strategy.py',
    'producer/freqai/QFMultiTargetRegressor.py', 'producer/backtest_observation.py',
    'core/runner/research_item.py', 'producer/node_runtime_v1.py',
    'producer/public_market_proxy_v1.py', 'producer/runtime_context_v1.py',
    'core/producer/supply_core.py', 'core/producer/throughput.py')
HOST_SCHEMA = 'QF_NATIVE_HISTORY_HOST_V1'
HOST_POINTER = 'native_history_request'
FREQAI_DEPS = Path('/deps')
RETURN_STRATEGY = 'QFHistoricalReturn'
PANEL_WARMUP_BARS = 721


class InspectRunning(RuntimeError):
    """Do not treat an uncertain child result as permission to run it again."""


class HostDispatched(RuntimeError):
    """Published to the existing Host. The loop can now service the next READY."""


class KnownExitedFailure(ValueError):
    """The same Host-confirmed child has a durable failed runner original."""

    def journal_evidence(self):
        return {'host_execution': self.host_execution}


class InterruptedExecution(KnownExitedFailure):
    """The container exited; its signal does not establish recipe economics."""

    def journal_evidence(self):
        return dict(super().journal_evidence(), failure_scope='EXECUTION_INTERRUPTED',
                    economic_outcome='NOT_OBSERVED')


def _read_pinned(pin, *, limit, keep_bytes):
    if (type(pin) is not dict or set(pin) != {'path', 'bytes', 'sha256'}
            or type(pin['path']) is not str or not Path(pin['path']).is_absolute()
            or type(pin['bytes']) is not int or not 0 < pin['bytes'] <= limit
            or not re.fullmatch('[a-f0-9]{64}', str(pin['sha256']))):
        raise ValueError('historical_input_pin')
    path = Path(pin['path'])
    if path.resolve() != path:
        raise ValueError('historical_input_changed')
    from producer import node_runtime_v1 as Node
    try:
        size, digest, raw = Node._metrics_regular_file(path, keep_bytes=keep_bytes, max_bytes=pin['bytes'])
    except (OSError, ValueError) as exc:
        raise ValueError('historical_input_changed') from exc
    if size != pin['bytes'] or digest != pin['sha256']:
        raise ValueError('historical_input_changed')
    return path, raw


def pinned(pin, *, limit):
    return _read_pinned(pin, limit=limit, keep_bytes=False)[0]


def pinned_bytes(pin, *, limit):
    """Read and return the exact bounded bytes checked against the pin."""
    return _read_pinned(pin, limit=limit, keep_bytes=True)[1]


def pinned_sources(source, pins):
    """Keep frozen Git identities while resolving the installed flat layout."""
    source = Path(source)
    manifest = source/'NODE_SOURCE_MANIFEST.json'
    installed = None
    if os.path.lexists(manifest) or os.environ.get('QF_NODE_SOURCE_MANIFEST_SHA256'):
        from producer import node_runtime_v1 as Node
        installed = Node._local_source_contract(source)['files']
    paths = {}
    for name, pin in pins.items():
        if (type(name) is not str or not name or Path(name).is_absolute()
                or '..' in Path(name).parts or '\\' in name or Path(name).as_posix() != name):
            raise ValueError('historical_source_path')
        target = name.removeprefix('core/') if installed is not None else name
        if installed is not None and (target not in installed
                or installed[target].get('git_path') != name):
            raise ValueError('historical_source_origin')
        paths[name] = pinned(dict(pin, path=str(source/target)), limit=2_000_000)
    return paths



def coarse_panel_inputs(origin):
    """Derive the native replay contract from the frozen coarse originals."""
    from producer.historical_panel_strategy import HOUR_MS, frozen_book_points

    if (type(origin) is not dict or set(origin) != {'receipt', 'packet', 'fee_multiplier'}
            or type(origin['fee_multiplier']) is not int or origin['fee_multiplier'] not in (1, 2)):
        raise ValueError('historical_coarse_origin')
    packet = json.loads(pinned_bytes(origin['packet'], limit=500_000))
    receipt = json.loads(pinned_bytes(origin['receipt'], limit=8_000_000))
    attempt=receipt.get('attempt_start') or {}
    fee_pin=attempt.get('fee_binding_sha256');host_pin=attempt.get('fee_host_state_sha256')
    if fee_pin is not None or host_pin is not None:
        try:
            directory=Path(origin['receipt']['path']).parent
            def evidence(name,pin):
                path=directory/name
                if (type(pin)is not str or re.fullmatch('[a-f0-9]{64}',pin) is None or path.is_symlink()
                    or path.resolve()!=path or not path.is_file() or not 0<path.stat().st_size<=1000000):
                    raise ValueError('file')
                raw=path.read_bytes()
                if hashlib.sha256(raw).hexdigest()!=pin:raise ValueError('digest')
                return json.loads(raw)
            binding=evidence('FEE_BINDING.json',fee_pin);host=evidence('FEE_HOST_STATE.json',host_pin)
            quote=binding['quote'];source=base64.b64decode(quote['source_base64'],validate=True)
            if (binding['schema']!='QF_RESEARCH_FEE_BINDING_V1' or quote['state']!='QUOTE_BRIDGE'
                or len(source)!=quote['source_bytes'] or hashlib.sha256(source).hexdigest()!=quote['source_sha256']):
                raise ValueError('quote')
            identity=dict(attempt,spec=receipt['spec']);attempt_id=identity.pop('attempt_id')
            if hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()!=attempt_id:
                raise ValueError('attempt')
            document=F._commission_document(source);start=attempt.get('fee_validated_at',attempt['started_utc'])
            _,rates,observed,end,at=F.commission_packet(source,producer=document['producer_id'],
                account_scope=document['account_scope'],reader_source_commit=document['reader_source_commit'],at=start)
            pool=receipt['spec']['pool'];pairs=[symbol[:-4]+'/USDT:USDT' for symbol in pool]
            if (any(not symbol.endswith('USDT') for symbol in pool) or set(pairs)!=set(quote['pairs'])
                or not set(pairs)<=set(quote['authorized_pairs']) or any(observed[pair]>at or at>=end for pair in pairs)
                or Decimal(str(receipt['spec']['fee_bps']))!=max(F._commission_tariff_roles(source,pair)['taker'] for pair in pairs)*Decimal(10000)
                or Decimal(quote['base_fee_bps'])!=Decimal(str(receipt['spec']['fee_bps']))):
                raise ValueError('fee')
            lanes=host['pit_archive'];records=[lanes.get(key,{}) for key in ('coarse_blocks','coarse_closed_blocks')]
            if sum(row.get('status')=='RUNNING' and row.get('pid')==attempt['pid']
                   and row.get('research_fee_binding_sha256')==fee_pin
                   and type(row.get('child_identity'))is str
                   and re.fullmatch('qf-coarse-[a-f0-9]{32}',row['child_identity']) is not None for row in records)!=1:
                raise ValueError('host')
        except (ValueError,KeyError,TypeError,AttributeError,OSError,ArithmeticError) as error:
            raise ValueError('historical_coarse_fee_evidence_invalid:'+str(error)) from error
    if 'selection_scope' in packet and packet['selection_scope'] != 'DEVELOPMENT_FINE_ONLY':
        raise ValueError('historical_coarse_selection_scope')
    development = packet.get('selection_scope') == 'DEVELOPMENT_FINE_ONLY'
    output = receipt.get('output', {})
    statistical_wait = (development and receipt.get('status') == 'WAIT'
                        and receipt.get('wait_reason') == 'VERDICT_UNKNOWN'
                        and output.get('schema') == 'QF_ALPHA_FACTORY_V1'
                        and any(family.get('status') == 'SCREENED' for family in output.get('families', [])))
    if (packet.get('scope') != 'NEW_CANDIDATE_DEVELOPMENT_SDK_REPLAY'
            or packet.get('coarse_original_receipt') != origin['receipt']['sha256']
            or (receipt.get('status') != 'DONE' and not statistical_wait)
            or receipt.get('qualification') != 'NOT_GRANTED'
            or packet.get('coarse_original_block') != receipt.get('block_id')):
        raise ValueError('historical_coarse_receipt')
    source = receipt['spec']
    question = packet['question_id']
    if development:
        families = {row['family'] for row in output['families']}
        selected = [row for row in output['rows'] if row.get('id') == question and row.get('status') == 'COMPLETE'
                    and row.get('redundancy') == 'NEW' and row.get('family') in families]
        if (source.get('funding_mark_source') != 'EXACT_SETTLEMENT_INDEX'
                or packet.get('input_source') != receipt.get('input_fingerprint')):
            raise ValueError('historical_coarse_development_source')
    else:
        selected = [row['best'] for row in output['families']
                    if isinstance(row.get('best'), dict) and row['best'].get('id') == question
                    and question in receipt['effective_ids']]
    if (len(selected) != 1
            or (selected[0]['expr'], selected[0]['rebalance']) != (packet['expression'], packet['period_hours'])
            or source['pool'] != packet['pool'] or source['capital'] != packet['capital']):
        raise ValueError('historical_coarse_question')
    pool = source['pool']
    if (type(pool) is not list or not pool or pool != sorted(set(pool))
            or any(not re.fullmatch('[A-Z0-9]{1,24}USDT', symbol) for symbol in pool)):
        raise ValueError('historical_coarse_pool')
    pairs = [symbol[:-4] + '/USDT:USDT' for symbol in pool]
    by_symbol = dict(zip(pool, pairs))
    points = packet['rebalance_points']
    start, end = (datetime.fromisoformat(stamp.replace('Z', '+00:00')) for stamp in source['window'])
    start_ms, end_ms = int(start.timestamp()*1000), int(end.timestamp()*1000)
    if (not points or packet['data_end_ms'] != end_ms
            or packet['data_start_ms'] != start_ms - source['warmup_hours']*HOUR_MS
            or points[0]['executable_open_ms'] != start_ms):
        raise ValueError('historical_coarse_window')
    period = packet['period_hours']
    if type(period) is not int or period < 1:
        raise ValueError('historical_coarse_replay_clock')
    selected = [row for row in receipt['output'].get('rows', []) if row.get('id') == question]
    if (len(selected) != 1 or selected[0].get('status') != 'COMPLETE'
            or (selected[0].get('expr'), selected[0].get('rebalance')) != (packet['expression'], period)):
        raise ValueError('historical_coarse_question')
    expected_periods = selected[0].get('periods')
    if type(expected_periods) is not int or expected_periods < 1 or len(points) != expected_periods + 1:
        raise ValueError('historical_coarse_incomplete_tape')
    settings = []
    for i, point in enumerate(points):
        at = point['decision_candle_open_ms']
        if (type(at) is not int or point['executable_open_ms'] != at + HOUR_MS
                or at + HOUR_MS != start_ms + i*period*HOUR_MS or at + HOUR_MS > end_ms):
            raise ValueError('historical_coarse_replay_clock')
        if any(symbol not in by_symbol for side in ('long','short') for symbol in point[side]):
            raise ValueError('historical_coarse_pool')
        settings.append(dict(decision_candle_open_ms=at, **{
            side: [by_symbol[symbol] for symbol in point[side]] for side in ('long','short')
        }))
    book = dict(question_id=question, block_id=receipt['block_id'],
                receipt_sha256=origin['receipt']['sha256'], points=settings)
    frozen_book_points(book, pairs)
    maximum = max(len(point['long']) + len(point['short']) for point in settings)
    capital = packet['capital']
    fee = Decimal(str(source['fee_bps'])) / Decimal(10_000)
    if (maximum != packet['maximum_open_symbols'] or type(capital) not in (int, float)
            or not math.isfinite(capital) or capital <= 0 or not fee.is_finite()
            or fee < 0 or fee != Decimal(str(packet['source_fee_per_side']))):
        raise ValueError('historical_coarse_costs')
    # This is the already tested minimum-aware SDK recipe. Preserve its
    # 80% deployment fraction and recompute from the original portfolio size.
    identity = dict(strategy='QFHistoricalPanel', timeframe='1h', pairs=pairs,
                    timerange=f'{settings[0]["decision_candle_open_ms"]//1000}-{end_ms//1000}',
                    capital=capital, stake_amount=capital*.8/maximum,
                    fee_per_side=float(fee*origin['fee_multiplier']), engine_version='2026.11',
                    coarse_replay_sha256=_generated_digest(settings))
    if development:
        identity['selection_scope'] = 'DEVELOPMENT_FINE_ONLY'
    data = packet['path_members']
    expected = {pair.replace('/','_').replace(':','_')+'-1h-'+kind+'.json'
                for pair in pairs for kind in ('futures','mark','funding_rate')}
    if set(data) != expected:
        raise ValueError('historical_coarse_original_data')
    aliases = {name.replace('-1h-','-8h-'):pin for name,pin in data.items() if name.endswith('-funding_rate.json')}
    # Extend the protected interval to prehistory and the terminal execution bar.
    span = (datetime.fromtimestamp(packet['data_start_ms']/1000,timezone.utc)-timedelta(days=2),
            end+timedelta(hours=1))
    return dict(settings=dict(pairs=pairs,frozen_book=book), maximum=maximum, span=span,
                packet_sha256=origin['packet']['sha256'], fee_multiplier=origin['fee_multiplier'],
                recipe=identity, data_files={**data, **aliases},
                original_completed_at=packet.get('original_completed_at'))


def coarse_panel_replay(plan):
    """Check that the executable plan preserves the original position tape."""
    coarse = coarse_panel_inputs(plan['coarse_replay'])
    identity = plan['recipe_identity']
    if (any(identity.get(k) != value for k, value in coarse['recipe'].items())
            or identity.get('selection_scope') != coarse['recipe'].get('selection_scope')
            or 'backtest_valuation_grid' in plan or plan.get('raw_funding_manifest') is not None
            or plan.get('counts_as_new_hypothesis') is not False):
        raise ValueError('historical_coarse_recipe')
    if plan['data_files'] != coarse['data_files']:
        raise ValueError('historical_coarse_original_data')
    return coarse


def recipe_key(spec):
    fields = {'backend', 'hypothesis', 'data_use', 'source_sha256', 'as_of', 'ready_at', 'inputs'}
    if 'parent_feedback' in spec:
        parent = spec['parent_feedback']
        if (spec.get('backend') != 'NATIVE_FREQAI_BACKTEST' or type(parent) is not dict
                or parent.get('kind') != 'NR_MATCH_RESEARCH_NEIGHBOR_V1'
                or not re.fullmatch(r'round-[0-9a-f]{64}',str(parent.get('event_id')))
                or not re.fullmatch(r'[0-9a-f]{64}',str(parent.get('decision_sha256')))):
            raise ValueError('historical_nr_match_parent')
        fields.add('parent_feedback')  # Transport identity never creates a new scientific recipe.
    if (set(spec) != fields or spec['backend'] not in ('NATIVE_FREQAI_BACKTEST','NATIVE_RULE_BACKTEST')
            or spec['data_use'] != 'SEEN_DEVELOPMENT'
            or type(spec['hypothesis']) is not str or not 0 < len(spec['hypothesis']) <= 4096
            or not re.fullmatch('[a-f0-9]{64}', str(spec['source_sha256']))
            or type(spec['inputs']) is not dict or set(spec['inputs']) != {'plan'}):
        raise ValueError('historical_spec')
    clocks = [F.datetime.fromisoformat(spec[k].replace('Z', '+00:00')) for k in ('as_of', 'ready_at')]
    if any(t.tzinfo is None for t in clocks) or clocks[0] > clocks[1]:
        raise ValueError('historical_clock')
    # The plan is small and immutable; file location and experiment rename do not
    # permit duplicate runs. The original journal still owns claims and results.
    plan = json.loads(pinned_bytes(spec['inputs']['plan'], limit=500_000))
    expected_schema = ('QF_NATIVE_FREQAI_HISTORY_V1' if spec['backend']=='NATIVE_FREQAI_BACKTEST'
        else 'QF_NATIVE_RULE_HISTORY_V1')
    if plan.get('schema') != expected_schema:
        raise ValueError('historical_plan_schema')
    identity = dict(plan['recipe_identity'])
    if 'coarse_replay' in plan:
        if spec['backend'] != 'NATIVE_RULE_BACKTEST':
            raise ValueError('historical_coarse_backend')
        coarse_panel_replay(plan)
    elif 'coarse_replay_sha256' in identity:
        raise ValueError('historical_coarse_origin')
    if 'volatility_stake_cap' in identity and (spec['backend'] != 'NATIVE_RULE_BACKTEST'
            or identity['strategy'] != 'QFHistoricalPanel' or identity['volatility_stake_cap'] is not True):
        raise ValueError('historical_panel_volatility_stake_cap')
    raw_funding = plan.get('raw_funding_manifest')
    if 'historical_delisted_entry_cutoffs_ms' in identity and (
            spec['backend'] != 'NATIVE_RULE_BACKTEST' or identity['strategy'] != 'QFHistoricalPanel'
            or raw_funding is None):
        raise ValueError('historical_panel_delisted_scope')
    if raw_funding is not None:
        if (type(raw_funding) is not dict or not re.fullmatch('[a-f0-9]{64}', str(raw_funding.get('sha256')))
                or identity.get('raw_funding_manifest_sha256') != raw_funding['sha256']):
            raise ValueError('historical_raw_funding_identity')
    elif 'raw_funding_manifest_sha256' in identity:
        raise ValueError('historical_raw_funding_identity')
    if spec['backend']=='NATIVE_FREQAI_BACKTEST':
        identity['model_recipe'] = {k:v for k,v in identity['model_recipe'].items() if k != 'identifier'}
    scientific = F.digest(dict(backend=spec['backend'], recipe=identity))
    if 'verification' not in plan:return scientific
    v=plan['verification'];cache=plan.get('prediction_cache',{})
    if (spec['backend']!='NATIVE_FREQAI_BACKTEST' or plan.get('counts_as_new_hypothesis')is not False
            or type(v)is not dict or type(cache)is not dict
            or set(v)!={'kind','parent_plan','parent_experiment_id','parent_result_record_id'}
            or v['kind']!='FROZEN_CACHE_BASELINE_REPRODUCTION'
            or v['parent_experiment_id']!=cache.get('experiment_id')
            or v['parent_result_record_id']!=cache.get('result_record_id')):
        raise ValueError('historical_verification_binding')
    parent=json.loads(pinned_bytes(v['parent_plan'], limit=500_000))
    # Code regression is allowed; a changed scientific recipe is a new trial,
    # not an engineering reproduction. The original cache must still be used.
    before=dict(parent['recipe_identity']);after=dict(plan['recipe_identity'])
    before.pop('mechanism_sha256',None);after.pop('mechanism_sha256',None)
    if before!=after:raise ValueError('historical_verification_recipe_changed')
    identity.pop('mechanism_sha256',None)
    scientific=F.digest(dict(backend=spec['backend'],recipe=identity))
    # Bind the actual consumed execution inputs, not names, timestamps or
    # ignored metadata. Identical reproduction requests remain idempotent.
    execution={k:plan[k]for k in ('source_files','data_files','datadir',
        'public_cache_dir','public_freeze','public_ledger_sha256','public_freeze_sha256',
        'backtest_valuation_grid','prediction_cache')}
    from producer import runtime_context_v1 as R
    config=R.execution_config(plan['base_config'])
    # _build overrides these economic fields from the already-bound recipe.
    # R's original projection also removes bot names and inactive file paths.
    for key in ('dry_run','timeframe','max_open_trades','dry_run_wallet',
                'available_capital','stake_amount','fee'):
        config.pop(key)
    config['exchange'].pop('pair_whitelist')
    execution['base_config']=config
    return F.digest(dict(kind=v['kind'],scientific=scientific,
        parent_result_record_id=v['parent_result_record_id'],execution=execution))


def _generated_digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':'),
                     ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _generated_warmup_valid(warmup, settings, context):
    required = settings['lookback_hours'] + 2
    if type(warmup) is not int or warmup < required:
        return False
    if warmup == required:
        return True
    start = F.datetime.fromisoformat(context['split']['windows'][0]['start'].replace('Z', '+00:00'))
    available = F.datetime.fromisoformat(context['data_snapshot']['available_start'].replace('Z', '+00:00'))
    return warmup * 3600 <= (start - available).total_seconds()


def generated_input_span(plan):
    start, end = (datetime.strptime(value, "%Y%m%d").replace(tzinfo=timezone.utc)
                  for value in plan["recipe_identity"]["timerange"].split("-"))
    warmup = plan["warmup_bars"]
    if type(warmup) is not int or warmup < 0:
        raise ValueError("historical_generated_warmup")
    # Include mark/funding prehistory and the consumed terminal price at the cutoff.
    try:
        return start - timedelta(hours=max(24, warmup)), end + timedelta(microseconds=1)
    except OverflowError as error:
        raise ValueError("historical_generated_span") from error


def _generated_return(plan, experiment_id):
    """Bind the proposed mechanism, actual data and costs before preparing it."""
    from producer.historical_return_strategy import from_candidate
    candidate = json.loads(pinned_bytes(plan['generated_candidate'], limit=500_000))
    settings = from_candidate(candidate)
    identity = plan['recipe_identity']
    mech = {k:candidate[k] for k in (
        'grammar_version','expression','observation_clock_seconds','holding_rule','baseline',
        'universe_rule','symbol','decision_delay_seconds','data_visibility_policy')}
    mechanism = 'cg1_' + _generated_digest(mech)
    context = candidate['frozen_context']
    identity_payload = dict(candidate_id=mechanism, frozen_context=context)
    original_trial = 'rg1_' + _generated_digest(identity_payload)
    evaluation_context = {k:v for k,v in context.items() if k != 'selection'}
    allocation_free_trial = 'rg1_' + _generated_digest(
        dict(identity_payload, frozen_context=evaluation_context))
    if (candidate['trial_id'] != experiment_id or experiment_id not in (original_trial, allocation_free_trial)
            or candidate['candidate_id'] != mechanism or identity.get('generator_mechanism') != mechanism
            or candidate['status'] != 'PROPOSED' or candidate['data_pending_reasons']
            or type(plan.get('counts_as_new_hypothesis')) is not bool
            or identity['pair'].replace('/', '').replace(':USDT','') != candidate['symbol']
            or identity['timeframe'] != '1h' or identity['return_settings'] != settings):
        raise ValueError('historical_return_trial_binding')
    windows = context['split']['windows']
    if len(windows) != 1 or windows[0]['role'] != 'development':
        raise ValueError('historical_return_development_window')
    window = windows[0]
    time_range = '-'.join(datetime.strptime(window[k], '%Y-%m-%dT00:00:00Z').strftime('%Y%m%d')
                          for k in ('start','end'))
    if (time_range != identity['timerange']
            or not _generated_warmup_valid(plan.get('warmup_bars'), settings, context)):
        raise ValueError('historical_return_clock_binding')
    costs = context['costs']
    commission = Decimal(str(costs['commission_bps'])) * costs['commission_multiplier']
    slippage = Decimal(str(costs['slippage_bps']))
    # Both charges use simulated filled quote notional; the price path is unchanged.
    expected_fee = (commission + slippage) / 10000
    evaluation = dict(sources=plan['source_files'], capital=identity['capital'],
        stake_amount=identity['stake_amount'], public_metadata_sha256=identity['public_metadata_sha256'],
        raw_funding_manifest=plan['raw_funding_manifest']['sha256'],
        fill_assumption='FREQTRADE_NATIVE_BAR_OPEN_WITH_PER_NOTIONAL_COST')
    if (context['data_snapshot']['sha256'] != _generated_digest(identity['data_sha256'])
            or context['evaluator']['sha256'] != _generated_digest(evaluation)
            or costs['funding'] != 'actual_signed' or costs['commission_multiplier'] != 2
            or not commission.is_finite() or not slippage.is_finite()
            or commission < 0 or slippage < 0
            or Decimal(str(identity['fee_per_side'])) != expected_fee):
        raise ValueError('historical_return_cost_and_source_binding')
    return dict(settings,end=window['end']), dict(
        commission_bps=str(commission), slippage_bps=str(slippage),
        fill_assumption=evaluation['fill_assumption'], funding=costs['funding'])


def _frozen_history_window(plan, backend):
    identity = plan['recipe_identity']
    if identity['timerange'] == '20250101-20260101':
        return True  # Established baseline and its other registered families.
    grid = plan.get('backtest_valuation_grid')
    if (backend not in ('NATIVE_RULE_BACKTEST', 'NATIVE_FREQAI_BACKTEST')
            or not re.fullmatch(r'[0-9]{8}-[0-9]{8}', str(identity['timerange']))
            or not isinstance(grid, dict) or set(grid) != {'start', 'end', 'step_seconds'}
            or type(grid['step_seconds']) is not int or grid['step_seconds'] != 86400
            or type(plan.get('warmup_bars')) is not int):
        return False
    try:
        start, end = (datetime.strptime(day, '%Y%m%d').replace(tzinfo=timezone.utc)
                      for day in identity['timerange'].split('-'))
    except ValueError:
        return False
    if (start >= end or grid['start'] not in (start.isoformat(), start.isoformat().replace('+00:00', 'Z'))
            or grid['end'] not in (end.isoformat(), end.isoformat().replace('+00:00', 'Z'))):
        return False
    if backend == 'NATIVE_FREQAI_BACKTEST':
        return (identity['strategy'] == 'QFMinuteHistorical' and identity['timeframe'] == '1m'
                and isinstance(plan.get('raw_funding_manifest'), dict))
    if identity['strategy'] == 'QFHistoricalPanel':
        # Window shape admits the recipe to the exact peer coverage checks.
        # Those checks still own maturity, funding, and the cutoff-open proof.
        return (identity['timeframe'] == '1h' and plan['warmup_bars'] == PANEL_WARMUP_BARS
                and isinstance(plan.get('raw_funding_manifest'), dict))
    if (identity['strategy'] == 'QFHistoricalTrend' and identity['timeframe'] in ('4h', '1d')
            and plan['warmup_bars'] == 1500 and isinstance(plan.get('raw_funding_manifest'), dict)):
        return True  # The exact input and reservation checks own the admissible window.
    return (start.year < 2025 and end.year == start.year + 1
            and (start.month, start.day) == (end.month, end.day) == (1, 1)
            and identity['strategy'] == 'QFHistoricalTrend' and identity['pair'] == 'BTC/USDT:USDT'
            and identity['timeframe'] == '4h' and plan['warmup_bars'] == 1500
            and plan.get('counts_as_new_hypothesis') is False)


def _trend_history_coverage(datadir, plan, as_of, *, required_warmup=1500, pair=None,
                            funding_events=None, scope='panel'):
    """Check the selected market's frozen UTC rows before SDK resampling."""
    import gzip
    identity = plan['recipe_identity']
    start, end = (datetime.strptime(value, '%Y%m%d').replace(tzinfo=timezone.utc)
                  for value in identity['timerange'].split('-'))
    grid = plan.get('backtest_valuation_grid')
    warmup = plan.get('warmup_bars')
    if (type(grid) is not dict or set(grid) != {'start', 'end', 'step_seconds'}
            or type(grid['step_seconds']) is not int or grid['step_seconds'] != 86400
            or grid['start'] not in (start.isoformat(), start.strftime('%Y-%m-%dT%H:%M:%SZ'))
            or grid['end'] not in (end.isoformat(), end.strftime('%Y-%m-%dT%H:%M:%SZ'))
            or type(warmup) is not int or warmup != required_warmup):
        raise ValueError('historical_trend_window')
    if datetime.fromisoformat(as_of.replace('Z', '+00:00')) < end:
        raise ValueError('historical_window_not_mature')
    start_ms, end_ms = int(start.timestamp()) * 1000, int(end.timestamp()) * 1000
    hour = 3_600_000
    pair = (identity['pair'] if pair is None else pair).replace('/', '_').replace(':', '_')
    timeframe = identity['timeframe']
    bar = {'1m': 60_000, '1h': hour, '4h': 4 * hour, '1d': 24 * hour}[timeframe]

    def series(suffix, max_rows):
        # Bound decompression by the frozen row budget, including warm-up and cutoff.
        budget = max_rows * 1024
        with gzip.open(datadir/'futures'/f'{pair}-{suffix}.json.gz', 'rb') as stream:
            raw = stream.read(budget + 1)
        if len(raw) > budget:
            raise ValueError('historical_trend_series_bound')
        return json.loads(raw)

    for suffix, step, bars in ((f'{timeframe}-futures', bar, warmup), ('1h-mark', hour, 24)):
        ticks = range(start_ms - bars * step, end_ms + 1, step)
        rows = series(suffix, len(ticks))
        if (type(rows) is not list or len(rows) != len(ticks)
                or any(type(row) is not list or len(row) != 6 or type(row[0]) is not int or row[0] != tick
                       or any(type(v) not in (int,float) or not math.isfinite(v) for v in row[1:])
                       or not (0 < row[3] <= min(row[1],row[4]) <= max(row[1],row[4]) <= row[2] and row[5] >= 0)
                       for row, tick in zip(rows, ticks))):
            raise ValueError('historical_trend_candle_coverage')
        _, opened, high, low, close, volume = rows[-1]
        if not (opened == high == low == close and volume == 0):
            raise ValueError('historical_trend_cutoff_not_open_only')

    # The input is an event stream. Source collection verifies completeness against
    # the archived fundingRate events before the existing data pin is frozen.
    earliest = start_ms - 24 * hour
    rates = series('1h-funding_rate', (end_ms - earliest) // hour + 1)
    if (type(rates) is not list or not rates
            or any(type(r) is not list or len(r) != 2 or type(r[0]) is not int
                   or not earliest <= r[0] <= end_ms or type(r[1]) not in (int,float)
                   or not math.isfinite(r[1]) for r in rates)
            or any(a[0] >= b[0] for a, b in zip(rates,rates[1:]))
            or rates[0][0] >= start_ms or not any(start_ms <= t < end_ms for t,_ in rates)):
        raise ValueError('historical_trend_funding_events')
    if funding_events is not None and rates != [[t // hour * hour, rate] for t, rate, _ in funding_events]:
        raise ValueError(f'historical_{scope}_funding_projection')


def _exact_history_coverage(data, plan, as_of, original, reserved, *, pairs, warmup, scope, manifest_bytes):
    """Bind exact settlements and prove completeness through the cutoff slot."""
    from producer import research_funding_clock as Funding

    identity = plan['recipe_identity']
    intervals = identity.get('funding_interval_hours')
    if type(intervals) is not dict or set(intervals) != set(pairs):
        raise ValueError(f'historical_{scope}_funding_interval')
    start, end = (datetime.strptime(value, '%Y%m%d').replace(tzinfo=timezone.utc)
                  for value in identity['timerange'].split('-'))
    first_ms = int((start - timedelta(hours=24)).timestamp()) * 1000
    last_ms = int(end.timestamp()) * 1000
    hour = 3_600_000
    sources = original['download_receipt'].get('funding_completion', {})
    latest_end_ms = last_ms + 1
    for pair in pairs:
        interval = intervals[pair]
        if interval == 'ARCHIVE_EXACT' and scope in ('panel', 'trend'):
            tail_hours = 1
        elif type(interval) is int and 1 <= interval <= 24 and 24 % interval == 0:
            tail_hours = interval
        else:
            raise ValueError(f'historical_{scope}_funding_interval')
        name = pair.replace('/', '_').replace(':', '_') + '-1h-funding_rate.json'
        stream = sources.get(name, {})
        stream_end_ms = stream.get('end_ms')
        if (stream.get('event_identity') != Funding.EVENT_IDENTITY
                or stream.get('rate_types') != ['Regular'] or stream.get('start_ms') != first_ms
                or type(stream_end_ms) is not int or not last_ms < stream_end_ms <= last_ms + tail_hours * hour):
            raise ValueError(f'historical_{scope}_funding_window')
        latest_end_ms = max(latest_end_ms, stream_end_ms)
    # Source bounds are half-open in milliseconds. Check them before reading
    # settlement pages, including the evidence that can extend past the exit.
    through = end + timedelta(milliseconds=latest_end_ms - last_ms)
    if datetime.fromisoformat(as_of.replace('Z', '+00:00')) < through - timedelta(milliseconds=1):
        raise ValueError('historical_window_not_mature')
    if reserved:
        from continuing_plan import research_reserved_overlap
        if research_reserved_overlap(reserved, [(end, through)]) is not None:
            raise ValueError(f'historical_{scope}_reserved_window')
    binding = Funding.make_binding(data, original, pairs, manifest_bytes=manifest_bytes)
    events = Funding.load_events(binding)
    for pair in pairs:
        # The final slot must have an observed settlement even if it arrived
        # after cutoff open. The SDK still charges by original milliseconds.
        observed = [t // hour * hour for t, _, _ in events[pair]]
        if intervals[pair] == 'ARCHIVE_EXACT':
            name = pair.replace('/', '_').replace(':', '_') + '-1h-funding_rate.json'
            expected = Funding.official_archive_events(data, pair, sources[name])
            if (not observed or observed[-1] != last_ms
                    or expected != [(stamp, rate) for stamp, rate, _ in events[pair]]):
                raise ValueError(f'historical_{scope}_funding_archive_mismatch')
        elif observed != list(range(first_ms, last_ms + 1, intervals[pair] * hour)):
            raise ValueError(f'historical_{scope}_funding_coverage')
        _trend_history_coverage(data, plan, as_of, required_warmup=warmup,
                                pair=pair, funding_events=events[pair], scope=scope)
    return binding


def panel_history_config(identity):
    fields = ('pairs', 'lookback_hours', 'rebalance_hours', 'volatility_stake_cap')
    return {key: identity[key] for key in fields if key in identity}


def _delisted_panel_pairlists(identity, warmup, markets):
    """Keep the fixed historical cohort inside its listing and new-entry bounds."""
    cutoffs = identity['historical_delisted_entry_cutoffs_ms']
    pairs = identity['pairs']
    if type(cutoffs) is not dict or not cutoffs or not set(cutoffs) <= set(pairs):
        raise ValueError('historical_panel_delisted_scope')
    start, end = (datetime.strptime(day, '%Y%m%d').replace(tzinfo=timezone.utc)
                  for day in identity['timerange'].split('-'))
    first_ms = int((start - timedelta(hours=warmup)).timestamp()) * 1000
    last_ms = int(end.timestamp()) * 1000
    symbols = {pair.split('/')[0] + 'USDT': pair for pair in pairs}
    matched = {}
    for row in markets:
        if type(row) is not dict or type(row.get('symbol')) is not str:
            raise ValueError('historical_panel_market_identity')
        symbol = row['symbol']
        if symbol in symbols:
            if symbol in matched:
                raise ValueError('historical_panel_market_identity')
            matched[symbol] = row
    if set(matched) != set(symbols):
        raise ValueError('historical_panel_market_identity')
    for symbol, pair in symbols.items():
        row = matched[symbol]
        listed, delivery = row.get('onboardDate'), row.get('deliveryDate')
        if (row.get('contractType') != 'PERPETUAL'
                or row.get('quoteAsset') != 'USDT' or row.get('marginAsset') != 'USDT'
                or type(listed) is not int or type(delivery) is not int
                or not 0 < listed <= first_ms < last_ms <= delivery):
            raise ValueError('historical_panel_market_window')
        if pair in cutoffs:
            cutoff = cutoffs[pair]
            if (row.get('status') not in ('SETTLING', 'DELIVERED', 'CLOSE')
                    or type(cutoff) is not int or not last_ms <= cutoff <= delivery):
                raise ValueError('historical_panel_delisted_entry_cutoff')
        elif row.get('status') != 'TRADING':
            raise ValueError('historical_panel_undeclared_inactive_pair')
    # The existing final report check still binds the full cohort.
    return [{'method': 'StaticPairList', 'allow_inactive': True}]


def _validate_fee(plan, *, backend):
    """Keep the original fee and permit a pinned 2x rule-only sensitivity."""
    identity = plan['recipe_identity']
    parent_pin = plan.get('commission_stress_base')
    if identity['fee_per_side'] == .0007 and parent_pin is None:
        return
    if (backend != 'NATIVE_RULE_BACKTEST' or parent_pin is None or identity['fee_per_side'] != .0014
            or plan.get('validation_stage') != 'IS_COMMISSION_STRESS_2X'):
        raise ValueError('historical_frozen_recipe')
    parent = json.loads(pinned_bytes(parent_pin, limit=500_000))
    if (parent.get('commission_stress_base') is not None
            or parent['recipe_identity']['fee_per_side'] != .0007
            or dict(parent['recipe_identity'], fee_per_side=.0014) != identity):
        raise ValueError('historical_commission_stress_identity')
    allowed = {'commission_stress_base', 'recipe_identity', 'source_files', 'validation_stage'}
    if {k:v for k,v in plan.items() if k not in allowed} != {k:v for k,v in parent.items() if k not in allowed}:
        raise ValueError('historical_commission_stress_inputs')
    dispatch = {'producer/freqai_research.py', 'producer/freqai_historical_run.py'}
    if ({k:v for k,v in plan['source_files'].items() if k not in dispatch}
            != {k:v for k,v in parent['source_files'].items() if k not in dispatch}):
        raise ValueError('historical_commission_stress_sources')


HISTORY_BACKENDS = ('NATIVE_FREQAI_BACKTEST','NATIVE_RULE_BACKTEST','PAIRED_COST_BACKTEST')


def other_running(root, experiment_id, *, backends=HISTORY_BACKENDS):
    S = F._core_supply(root)
    root = Path(root).resolve()
    # A child can outlive the parent that held flock. Consult this same journal
    # before spawning, not just the IDs passed to the current finite call.
    pending = {}
    for row in S.journal_rows(root/'records/qfthin_research.jsonl'):
        body = row.get('result', {})
        if body.get('kind') != F.OFFLINE_BATCH_KIND:continue
        name = row.get('experiment_id')
        if body.get('state') == 'READY' and body.get('spec', {}).get('backend') in backends:
            pending[name] = 'READY'
        elif name in pending:
            pending[name] = body.get('state')
            if pending[name] in ('FAILED', 'DECIDED'):del pending[name]
    return sorted(name for name,state in pending.items() if state == 'RUNNING' and name != experiment_id)


def _has_host_request(root, name):
    try:
        state = _controls(root)
        key = _slot(state,name=name)
        if key is None or state[key].get('phase') != 'REQUESTED':return False
        _request(root,state[key],expected_slot=key)
        return True
    except (OSError,ValueError,KeyError,TypeError,InspectRunning):
        return False


def paired_conflicts(root, name):
    peers = other_running(root,name)
    if not _host_mode():return peers
    return [peer for peer in peers if not _has_host_request(root,peer)]


def cohort_commitments(root):
    """Read the same immutable RUNNING claims used by the original claim lock.

    Includes unpublished requests: a crash after RUNNING cannot free a budget.
    Existing legacy claims recover normally, but cannot lend an invented lease.
    """
    names = other_running(root, None)
    source = _source_manifest(Path(__file__).resolve().parents[1])
    result = dict(state='BOUND', active=len(names), source_manifest_sha256=source)
    if not names:return result
    rows, _ = F._offline_records(root, names)
    envelopes = []
    for name in names:
        row = rows[name]
        spec = row['origin']['result']['spec']
        try: _, running = _running(root, name, spec)
        except InspectRunning:return dict(result,state='UNKNOWN')
        budget = running['result'].get('resource_admission',{}).get('history_cohort_budget')
        if not isinstance(budget,dict) or budget.get('source_manifest_sha256') != source:
            return dict(result,state='UNKNOWN')
        envelopes.append(budget)
    if any(item != envelopes[0] for item in envelopes[1:]):return dict(result,state='UNKNOWN')
    return dict(result,envelope=envelopes[0])


def can_share(root, peers, admission):
    """Check the admission of this claim against its current original Host peers."""
    capacity = (admission or {}).get('safe_concurrency')
    if (not _host_mode() or not admission or admission.get('ok') is not True
            or type(capacity) is not int or not 0 < len(peers) < capacity):
        return False
    return all(_has_host_request(root,name) for name in peers)


def _freqai_deps_ready():
    from importlib.machinery import PathFinder
    if (FREQAI_DEPS.is_symlink() or not FREQAI_DEPS.is_dir()
            or FREQAI_DEPS.resolve() != FREQAI_DEPS):return False
    spec = PathFinder.find_spec('datasieve', [str(FREQAI_DEPS)])
    return (spec is not None and spec.origin is not None
            and Path(spec.origin).resolve().is_relative_to(FREQAI_DEPS))


def host_wait_reason(spec):
    """The original Host verifies and inherits this RO dependency volume."""
    if spec.get('backend') != 'NATIVE_FREQAI_BACKTEST':return None
    if not _freqai_deps_ready():
        return 'WAIT_NATIVE_HOST_FREQAI_DEPS'
    return None


def _engine_matches(identity, profile):
    version = identity.get('engine_version', '2026.10')
    return (version == profile['version']
            and (version == '2026.10'
                 or identity.get('engine_manifest_digest') == profile['manifest_digest']))


def claim_wait_reason(spec):
    if spec.get('backend') not in ('NATIVE_RULE_BACKTEST', 'NATIVE_FREQAI_BACKTEST'):
        return None
    from producer import runtime_context_v1 as R
    plan = json.loads(pinned_bytes(spec['inputs']['plan'], limit=500_000))
    if not _engine_matches(plan['recipe_identity'], R.configured_engine()[1]):
        return 'WAIT_NATIVE_HISTORY_ENGINE'
    return host_wait_reason(spec) if _host_mode() else None


def _legacy_btc_prediction_cache(identity):
    return identity['pair'] == 'BTC/USDT:USDT' and identity['timerange'] == '20250101-20260101'


def _prediction_window_names(coin, timerange):
    start, end = (datetime.strptime(s, '%Y%m%d').replace(tzinfo=timezone.utc)
                  for s in timerange.split('-'))
    return {f'cb_{coin.lower()}_{int((start + timedelta(days=n)).timestamp())}_prediction.feather'
            for n in range((end-start).days)}


def _prediction_files_sha256(modeldir, coin, timerange):
    """Commit every frozen per-market prediction day at parent RESULT collection."""
    directory = modeldir/'backtesting_predictions'
    paths = sorted(directory.glob('*.feather'))
    if {path.name for path in paths} != _prediction_window_names(coin, timerange):
        return None
    pins = {}
    for path in paths:
        raw = _regular(path, 64_000_000)
        pins[path.name] = dict(bytes=len(raw), sha256=F.digest(raw))
    return F.digest(pins)


def _prediction_cache(root, plan, *, match_neighbor=False):
    """Keep the original model/forecast identity, not the current renderer's ID."""
    identity, reuse = plan['recipe_identity'], plan['prediction_cache']
    if type(reuse) is not dict or set(reuse) != {'experiment_id','result_record_id','files'}:
        raise ValueError('historical_cache_reuse')
    parent_id = reuse['experiment_id']
    if not re.fullmatch('[A-Za-z0-9_-]{1,160}', str(parent_id)):
        raise ValueError('historical_cache_parent_identity')
    rows, _ = F._offline_records(root, [parent_id]); parent = rows[parent_id]
    if (parent['result'] is None or parent['latest']['result']['state'] != 'DECIDED'
            or parent['result']['record_id'] != reuse['result_record_id']):
        raise ValueError('historical_cache_parent_result')
    prior = json.loads(pinned_bytes(parent['origin']['result']['spec']['inputs']['plan'], limit=500_000))
    if ('verification' in plan
            and plan['verification']['parent_plan'] != parent['origin']['result']['spec']['inputs']['plan']):
        raise ValueError('historical_verification_parent_plan_changed')
    coin = identity['pair'].split('/')[0]
    for key in ('model_recipe','data_sha256','pair','timeframe'):
        if identity[key] != prior['recipe_identity'][key]:
            raise ValueError('historical_cache_recipe_changed')
    output = parent['result']['result']['output']
    if not _legacy_btc_prediction_cache(identity) or match_neighbor:
        # Each newly supported cache starts with one frozen change.
        baseline = prior['recipe_identity']
        changed = {k for k in set(identity) | set(baseline)
                   if k not in identity or k not in baseline or identity[k] != baseline[k]}
        engineering_replay = 'verification' in plan
        if (changed not in ({'threshold_multiple'}, {'holding_mode'})
                and not (engineering_replay and changed <= {'mechanism_sha256'})):
            raise ValueError('historical_cache_recipe_changed')
        if any(plan[k] != prior[k] for k in ('base_config','data_files','backtest_valuation_grid',
                                             'public_freeze_sha256','public_ledger_sha256')):
            raise ValueError('historical_cache_inputs_changed')
        prior_sources = prior['source_files']
        cached_reader = 'producer/freqai/QFCachedPredictionReader.py'
        if any(plan['source_files'].get(k) != v for k,v in prior_sources.items() if k != cached_reader):
            raise ValueError('historical_cache_sources_changed')
        if output.get('prediction_files_sha256') != F.digest(reuse['files']):
            raise ValueError('historical_cache_parent_predictions')
    identifier = identity['model_recipe']['identifier']
    if not re.fullmatch('[A-Za-z0-9_-]{1,160}', str(identifier)):
        raise ValueError('historical_cache_identifier')
    base = Path(root)/'records'/parent_id/'native_history/user_data/models'/identifier
    directory = base/'backtesting_predictions'
    names = sorted(p.name for p in directory.glob('*.feather'))
    expected = _prediction_window_names(coin, identity['timerange'])
    if not expected or set(names) != expected or set(reuse['files']) != expected:
        raise ValueError('historical_cache_window_required')
    pins, metadata = [], {}
    original = output['model_metadata']
    by_path = {r['path']:r['sha256'] for r in original}
    if len(by_path) != len(original):raise ValueError('historical_cache_metadata_identity')
    for name in names:
        match = re.fullmatch(r'cb_' + re.escape(coin.lower()) + r'_([0-9]+)_prediction\.feather', name)
        if not match:raise ValueError('historical_prediction_cache_name')
        pins.append(dict(reuse['files'][name],path=str(directory/name)))
        relative = f'sub-train-{coin}_{match[1]}/cb_{coin.lower()}_{match[1]}_metadata.json'
        path = base/relative
        if str(path) not in by_path:raise ValueError('historical_cache_metadata_identity')
        raw = _regular(path,65_536)
        if F.digest(raw) != by_path[str(path)]:raise ValueError('historical_cache_metadata_changed')
        metadata[relative] = raw
    for pin in pins:pinned(pin,limit=64_000_000)
    return pins, metadata


def _build(root, experiment_id, spec, *, host=False, write=True, admit=True, direct_admission=None):
    # Resolve installed runner dependencies before creating immutable stage
    # files; a missing import is not a partially prepared execution.
    import research_item
    import throughput
    from producer import node_runtime_v1 as Node, public_market_proxy_v1 as Public
    from producer import runtime_context_v1 as R
    recipe_key(spec)
    S = F._core_supply(root)
    root = Path(root).resolve()
    if not re.fullmatch('[A-Za-z0-9_-]{1,160}', str(experiment_id)):
        raise ValueError('historical_experiment_id')
    if not host and other_running(root, experiment_id):
        raise InspectRunning('prior_native_stage_unreconciled_no_new_child')
    plan = json.loads(pinned_bytes(spec['inputs']['plan'], limit=500_000))
    if 'prediction_cache' in plan and spec['backend'] != 'NATIVE_FREQAI_BACKTEST':
        raise ValueError('rule_prediction_cache_not_applicable')
    if host and host_wait_reason(spec) is not None:
        raise ValueError('historical_host_freqai_dependencies_unavailable')
    source = Path(__file__).resolve().parents[1]
    if host:
        origin, running = _running(root, experiment_id, spec)
        manifest = _source_manifest(source)
    freqai = spec['backend']=='NATIVE_FREQAI_BACKTEST'
    identity = plan['recipe_identity']
    panel = not freqai and identity.get('strategy') == 'QFHistoricalPanel'
    coarse = coarse_panel_replay(plan) if 'coarse_replay' in plan else None
    generated = not freqai and identity.get('strategy') == RETURN_STRATEGY
    exact_panel = panel and coarse is None and (identity['timerange'] != '20250101-20260101'
                             or plan.get('raw_funding_manifest') is not None)
    exact_freqai = freqai and identity['timerange'] != '20250101-20260101'
    exact_trend = (not (freqai or panel or generated) and identity['timerange'] != '20250101-20260101'
                   and plan.get('raw_funding_manifest') is not None)
    exact_scope = 'panel' if exact_panel else 'freqai' if exact_freqai else 'trend' if exact_trend else None
    # New admission reads the current seal. A pre-existing Host stage keeps
    # its original source and request checks during reconciliation.
    if (generated or coarse) and admit and (not host or write):
        from continuing_plan import research_reserved_overlap, research_reserved_windows
        span = coarse['span'] if coarse else generated_input_span(plan)
        if research_reserved_overlap(research_reserved_windows(root), [span]) is not None:
            raise ValueError('historical_coarse_reserved_window' if coarse else 'historical_generated_reserved_window')
        if coarse and datetime.fromisoformat(spec['as_of'].replace('Z','+00:00')) < span[1]:
            raise ValueError('historical_window_not_mature')
    return_config, return_costs = _generated_return(plan, experiment_id) if generated else (None,None)
    strategy_file = ('producer/freqai_historical_strategy.py' if freqai
        else 'producer/historical_panel_strategy.py' if panel
        else 'producer/historical_return_strategy.py' if generated
        else 'producer/historical_trend_strategy.py')
    names = SOURCES if freqai else tuple(n for n in SOURCES if n not in (
        'producer/freqai_historical_strategy.py','producer/freqai_multi_target_strategy.py',
        'producer/freqai/QFMultiTargetRegressor.py'))+(strategy_file,)
    if 'prediction_cache' in plan:
        names += ('producer/freqai/QFCachedPredictionReader.py',)
    funding_source = 'producer/research_funding_clock.py'
    funding_manifest = plan.get('raw_funding_manifest')
    if funding_manifest is not None:
        names += (funding_source,)
    if set(plan['source_files']) != set(names):
        raise ValueError('historical_sources')
    sources = pinned_sources(source, plan['source_files'])
    pairs = identity.get('pairs') if panel else [identity['pair']]
    if (panel and (type(pairs) is not list or len(pairs) < 2
            or pairs != sorted(set(pairs))
            or any(not re.fullmatch('[A-Z0-9]{1,24}/USDT:USDT', str(p)) for p in pairs)
            or (coarse is None and (type(identity.get('lookback_hours')) is not int
                or identity['lookback_hours'] not in (168,720)
                or type(identity.get('rebalance_hours')) is not int
                or identity['rebalance_hours'] not in (24,168))))):
        raise ValueError('historical_panel_recipe')
    if (identity['strategy'] != ('QFMinuteHistorical' if freqai else
                'QFHistoricalPanel' if panel else RETURN_STRATEGY if generated else 'QFHistoricalTrend')
            or (not generated and not coarse and not _frozen_history_window(plan, spec['backend']))
            or (not panel and not re.fullmatch('[A-Z0-9]{1,24}/USDT:USDT', str(identity['pair'])))
            or identity['timeframe'] not in (('1m',) if freqai else ('1h',) if panel or generated else ('4h','1d'))
            or (coarse is None and identity['capital'] != 2500) or identity['stake_amount'] <= 0
            or not math.isfinite(identity['stake_amount']) or identity['stake_amount'] > identity['capital']
            or (freqai and (identity['threshold_multiple'] not in (1, 2)
                or identity['holding_mode'] not in ('fixed', 'opposite_or_time')))
            or (not freqai and not panel and not generated
                and (identity['fast'],identity['slow']) not in ((20,80),(50,200)))):
        raise ValueError('historical_frozen_recipe')
    exact_reserved = None
    exact_warmup = 1500 if exact_trend else PANEL_WARMUP_BARS
    if exact_freqai:
        from freqtrade.data.dataprovider import DataProvider
        from producer.freqai_historical_strategy import QFMinuteHistorical
        startup = dict(freqai=F.render()['freqai'], startup_candle_count=QFMinuteHistorical.startup_candle_count)
        exact_warmup = DataProvider(startup, None).get_required_startup('1m')
        if plan['warmup_bars'] != exact_warmup:
            raise ValueError('historical_freqai_warmup')
    if exact_scope and admit and (not host or write):
        from continuing_plan import research_reserved_overlap, research_reserved_windows
        exact_reserved = research_reserved_windows(root)
        if exact_freqai or exact_trend:
            start, end = (datetime.strptime(day, '%Y%m%d').replace(tzinfo=timezone.utc)
                          for day in identity['timerange'].split('-'))
            bar = {'1m': timedelta(minutes=1), '4h': timedelta(hours=4), '1d': timedelta(days=1)}
            span = (start - max(exact_warmup * bar[identity['timeframe']], timedelta(days=1)),
                    end + timedelta(milliseconds=1))
        else:
            span = generated_input_span(plan)
        if research_reserved_overlap(exact_reserved, [span]) is not None:
            raise ValueError(f'historical_{exact_scope}_reserved_window')
    if not generated and not coarse:
        _validate_fee(plan, backend=spec['backend'])
    data = Path(plan['datadir'])
    if not data.is_absolute() or data.resolve() != data:
        raise ValueError('historical_datadir')
    if not coarse and set(plan['data_files']) != {p.replace('/','_').replace(':','_')+'-'+suffix+'.json.gz'
            for p in pairs for suffix in (identity['timeframe']+'-futures','1h-mark','1h-funding_rate')}:
        raise ValueError('historical_data_set')
    for name, pin in plan['data_files'].items():
        if Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('historical_data_path')
        pinned(dict(pin, path=str(data/'futures'/name)), limit=2_000_000_000)
    if identity['data_sha256'] != {k:v['sha256'] for k,v in plan['data_files'].items()}:
        raise ValueError('historical_recipe_data')
    raw_funding = None
    if funding_manifest is not None:
        from producer import research_funding_clock as Funding
        if Path(funding_manifest['path']) != data/'MANIFEST.json' or Path(Funding.__file__).resolve() != sources[funding_source]:
            raise ValueError('historical_raw_funding_source')
        captured_bytes = pinned_bytes(funding_manifest, limit=S.MAX_STATE)
        original = json.loads(captured_bytes)
        if exact_scope:
            binding = _exact_history_coverage(data, plan, spec['as_of'], original, exact_reserved,
                pairs=pairs, warmup=exact_warmup, scope=exact_scope, manifest_bytes=captured_bytes)
        else:
            binding = Funding.make_binding(data, original, pairs, manifest_bytes=captured_bytes)
        raw_funding = dict(path=str(sources[funding_source]), **plan['source_files'][funding_source],
                           contract=binding)
    if generated:
        # The rule's minimum warmup is checked by _generated_return.
        _trend_history_coverage(data, plan, spec['as_of'], required_warmup=plan['warmup_bars'])
    elif not exact_scope and not coarse and (identity['timerange'] != '20250101-20260101'
                              or (not freqai and not panel and pairs[0] != 'BTC/USDT:USDT')):
        _trend_history_coverage(data, plan, spec['as_of'])
    if freqai:
        declared, current = identity['model_recipe'], F.render()['freqai']
        if 'prediction_cache' in plan:
            # Identifier embeds whole source hashes. The original parent ID is
            # retained, and this reader cannot run any current model or fit.
            declared = {k:v for k,v in declared.items() if k != 'identifier'}
            current = {k:v for k,v in current.items() if k != 'identifier'}
        if declared != current:raise ValueError('historical_model_recipe')
    engine = R.engine_metadata()
    declared_engine = identity.get('engine_version', '2026.10')
    if (engine['machine'] != 'aarch64'
            or engine['freqtrade'] != declared_engine
            or not _engine_matches(identity, R.configured_engine()[1])):
        raise ValueError('historical_engine')
    # The original RUNNING binds the admission made before claiming. Both
    # prepare and the finite child retain its effective thread/CPU decision.
    guard = running['result'].get('resource_admission') if host else direct_admission
    if guard is None and admit:guard=R.execution_guard(root)
    if guard is not None and guard['ok'] is not True:
        raise BlockingIOError('historical_resource_wait')
    cache = Public.FrozenPublicCache(plan['public_cache_dir'], plan['public_freeze'],
        ledger_sha256=plan['public_ledger_sha256'], freeze_sha256=plan['public_freeze_sha256'])
    if cache.sha256 != identity['public_metadata_sha256']:
        raise ValueError('historical_public_source')
    delisted_pairlists = None
    if 'historical_delisted_entry_cutoffs_ms' in identity:
        delisted_pairlists = _delisted_panel_pairlists(
            identity, exact_warmup, Public.document(cache.raw)['symbols'])
    if not host:F._joint_once_loopback()
    # The direct runner can share the resident's namespace and its cache already owns 8080.
    # Hosted children keep their original config in their separate namespace.
    cache_port = 8080 if host else 8081
    stage = root/'records'/experiment_id/'native_history'
    userdir = stage/'user_data'
    cache_pins, cache_metadata = [], {}
    if 'prediction_cache' in plan:
        if not freqai:raise ValueError('rule_prediction_cache_not_applicable')
        if not host:raise ValueError('historical_cache_requires_readonly_host')
        cache_pins, cache_metadata = _prediction_cache(root,plan,match_neighbor='parent_feedback' in spec)
    with S.snapshot_writes(root) if write else nullcontext():
        if write:(stage/'user_data/backtest_results').mkdir(parents=True, exist_ok=False)
        if cache_pins:
            modeldir = userdir/'models'/identity['model_recipe']['identifier']
            if write:(modeldir/'backtesting_predictions').mkdir(parents=True,exist_ok=False)
            for relative, raw in cache_metadata.items():
                path = modeldir/relative
                if write:S.exclusive(path,raw)
                elif _regular(path,65_536) != raw:raise ValueError('historical_cache_metadata_changed')
        # The userdir model cache belongs to this recipe, not a paper/live model.
        config = Node.local_backtest_config(dict(config=plan['base_config']))
        endpoints = config['exchange']['ccxt_config']['urls']['api']
        endpoints['fapiPublic'] = Public.ENDPOINT.replace(':8080/', f':{cache_port}/', 1)
        if freqai:config.update(F.render())
        if cache_pins:
            config['freqai'] = identity['model_recipe']
            config['freqaimodel'] = 'QFCachedPredictionReader'
        codec = 'json' if coarse else 'jsongz'
        config.update(strategy=identity['strategy'], timeframe=identity['timeframe'],
            strategy_path=str(sources[strategy_file].parent), datadir=str(data),
            dataformat_ohlcv=codec, dry_run=True, dry_run_wallet=identity['capital'], available_capital=identity['capital'],
            stake_amount=identity['stake_amount'], max_open_trades=coarse['maximum'] if coarse else len(pairs),
            fee=identity['fee_per_side'], user_data_dir=str(userdir), db_url='sqlite:///'+str(stage/'research.sqlite'))
        if coarse:
            if config['trading_mode'] != 'futures' or config['margin_mode'] != 'isolated':
                raise ValueError('historical_coarse_trading_mode')
            config['tradable_balance_ratio'] = 1
        if freqai:
            config['qf_freqai_historical']=dict(horizon=60,cost_floor_rate='0.0014',
                threshold_multiple=identity['threshold_multiple'],holding_mode=identity['holding_mode'])
            if 'residual_calibration' in identity:
                config['qf_freqai_historical']['residual_calibration'] = identity['residual_calibration']
        elif panel:
            config['qf_panel_history'] = coarse['settings'] if coarse else panel_history_config(identity)
            if delisted_pairlists is not None:
                config['pairlists'] = delisted_pairlists
        elif generated:
            config['qf_return_history']=return_config
        else:
            config['qf_trend_history']=dict(fast=identity['fast'],slow=identity['slow'])
        config['exchange']['pair_whitelist'] = pairs
        config_raw = S.canonical(config)+b'\n'
        if write:S.exclusive(stage/'config.json', config_raw)
        elif _regular(stage/'config.json', 65_536) != config_raw:
            raise ValueError('historical_host_config_changed')
    binding = dict(experiment_id=experiment_id, recipe_key=recipe_key(spec),
        source_sha256=spec['source_sha256'], data_sha256=identity['data_sha256'],
        strategy_sha256=plan['source_files'][strategy_file]['sha256'],
        execution_config_sha256=S.file_hash(stage/'config.json'),
        backtest_observation=dict(path=str(sources['producer/backtest_observation.py']),
            **plan['source_files']['producer/backtest_observation.py'], codec='gzip'))
    if coarse:
        binding['coarse_replay'] = dict(packet_sha256=coarse['packet_sha256'],
            fee_multiplier=coarse['fee_multiplier'], book=coarse['settings']['frozen_book'])
        if 'selection_scope' in coarse['recipe']:
            binding['coarse_replay']['selection_scope'] = coarse['recipe']['selection_scope']
    else:
        binding['backtest_valuation_grid'] = plan['backtest_valuation_grid']
    if declared_engine == '2026.11':
        binding['backtest_observation']['engine'] = declared_engine
    if raw_funding is not None:
        binding['research_funding_clock'] = raw_funding
    if generated:
        binding['generated_return_costs'] = return_costs
    if cache_pins:
        binding['prediction_cache'] = dict(parent_experiment_id=plan['prediction_cache']['experiment_id'],
            parent_result_record_id=plan['prediction_cache']['result_record_id'],
            model_recipe_sha256=F.digest(identity['model_recipe']),manifest_sha256=F.digest(plan['prediction_cache']))
    args = ['-m', 'freqtrade', 'backtesting', '--config', str(stage/'config.json'),
        '--datadir', str(data), '--data-format-ohlcv', codec, '--userdir', str(userdir),
        '--strategy-path', str(sources[strategy_file].parent), '--strategy', identity['strategy'],
        '--timeframe', identity['timeframe'], '--timerange', identity['timerange'], '--cache', 'none',
        '--export', 'trades', '--backtest-directory', str(stage/'user_data/backtest_results')]
    if freqai:args += ['--freqaimodel','QFCachedPredictionReader' if cache_pins else 'QFMultiTargetRegressor',
        '--freqaimodel-path',str(sources['producer/freqai/QFMultiTargetRegressor.py'].parent)]
    request = dict(argv=args, binding=binding, engine=engine)
    if host:
        binding.update(registration_record_id=origin['record_id'], running_record_id=running['record_id'],
                       source_manifest_sha256=manifest)
        request.update(schema=HOST_SCHEMA, plan=spec['inputs']['plan'], spec=spec,
                       registration_record_id=origin['record_id'], running_record_id=running['record_id'],
                       source_manifest_sha256=manifest)
    raw = S.canonical(request)+b'\n'
    if host and len(raw)>65_536:raise ValueError('historical_host_request_bound')
    with S.snapshot_writes(root) if write else nullcontext():
        if write:S.exclusive(stage/'REQUEST.json', raw)
        elif _regular(stage/'REQUEST.json', 65_536) != raw:
            raise ValueError('historical_host_request_changed')
    return dict(root=root, source=source, sources=sources, plan=plan, spec=spec, stage=stage,
        userdir=userdir, guard=guard, cache=cache, cache_port=cache_port,
        cache_pins=cache_pins, freqai=freqai, request=request)


def _run(context, *, readonly=False):
    import research_item as Core
    import throughput as T
    from producer import public_market_proxy_v1 as Public
    root, source, sources, stage = (context[k] for k in ('root','source','sources','stage'))
    S = F._core_supply(root)
    args, binding = (context['request'][k] for k in ('argv','binding'))
    prior = {k:(hasattr(Core,k),getattr(Core,k,None)) for k in ('ROOT','PY','INPUT_BINDING')}
    threads = T.child_environment(root, admission=context['guard'], history_container=readonly)
    paths = [str(source),
        str(sources['core/producer/supply_core.py'].parent),
        str(sources['core/runner/research_item.py'].parent), str(source/'producer')]
    paths.extend(['/freqtrade','/home/ftuser/.local/lib/python3.14/site-packages',str(FREQAI_DEPS)]
                 if readonly else [os.environ.get('PYTHONPATH','')])
    threads['PYTHONPATH'] = os.pathsep.join(paths)
    environment = {k:os.environ.get(k) for k in threads}
    server = Public.Server(('127.0.0.1', context['cache_port']), context['cache'])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        Core.ROOT, Core.PY, Core.INPUT_BINDING = str(stage), sys.executable, binding
        os.environ.update(threads)
        try:
            with _readonly_snapshot(root) if readonly else S.snapshot_writes(root):
                with _child_once(stage) if readonly else nullcontext():
                    runner = Core.run_freqtrade(args, 'main', str(stage))
        except Exception as error:
            raise InspectRunning('historical_child_requires_inspection:'+str(stage)) from error
    finally:
        for k,(exists,value) in prior.items():
            if exists:setattr(Core,k,value)
            else:delattr(Core,k)
        for k,value in environment.items():
            if value is None:os.environ.pop(k,None)
            else:os.environ[k]=value
        server.shutdown(); server.server_close(); thread.join()
    return runner


def _output(context, runner, *, stderr=None):
    from producer import node_runtime_v1 as Node
    root, stage, userdir, spec = (context[k] for k in ('root','stage','userdir','spec'))
    S = F._core_supply(root)
    args, binding = (context['request'][k] for k in ('argv','binding'))
    # Failed SDK runs stay durable failures, never a fabricated zero-trade score.
    if runner['exit_code'] or runner['timed_out'] or runner['resource_stop']:
        raise ValueError('historical_engine_failed:'+str(stage/'main.execution.json'))
    for pin in context['cache_pins']:pinned(pin,limit=64_000_000)
    metrics, evidence = Node.exact_backtest_metrics(runner['artifacts'], dict(argv=args,
        input_binding=binding, execution_config_sha256=binding['execution_config_sha256']))
    models = sorted((userdir/'models').rglob('*_metadata.json'))
    if stderr is None:
        stderr = _regular(Path(runner['stderr_path']), 16_000_000, empty=True)
    fit_lines = sum(b'Starting training' in line for line in stderr.splitlines())
    if context['cache_pins'] and fit_lines:
        raise ValueError('historical_cached_run_trained')
    verification = context['plan'].get('verification')
    purpose = (dict(verification=verification, counts_as_new_hypothesis=False)
               if verification is not None else {})
    identity = context['plan']['recipe_identity']
    if 'coarse_replay' in binding:
        purpose['coarse_replay'] = binding['coarse_replay']
        purpose['counts_as_new_hypothesis'] = False
    if 'generated_return_costs' in binding:
        purpose['generated_return_costs'] = binding['generated_return_costs']
        purpose['generation_trial_id'] = binding['experiment_id']
        purpose['counts_as_new_hypothesis'] = context['plan']['counts_as_new_hypothesis']
    if context['freqai'] and not context['cache_pins'] and not _legacy_btc_prediction_cache(identity):
        coin = identity['pair'].split('/')[0]
        modeldir = userdir/'models'/identity['model_recipe']['identifier']
        # The verified research result remains usable if its optional reuse cache is damaged.
        try:
            pin = _prediction_files_sha256(modeldir, coin, identity['timerange'])
        except (ValueError, OSError) as error:
            pin = None
            reason = str(error) if isinstance(error, ValueError) else f'{type(error).__name__}:{error.errno}'
            purpose['prediction_cache_unavailable'] = reason[:128]
        purpose['prediction_files_sha256'] = pin
    return dict(scope='NATIVE_FREQAI_COST_SCENARIO' if context['freqai'] else 'NATIVE_RULE_COST_SCENARIO', recipe_key=recipe_key(spec),
        engine=context['request']['engine'], runner=runner, metrics=metrics, evidence=evidence,
        fits=fit_lines, persisted_model_checkpoints=0 if context['cache_pins'] else len(models),
        reused_prediction_files=len(context['cache_pins']),
        prediction_cache_source=context['request']['binding'].get('prediction_cache'),
        model_metadata=[dict(path=str(p),sha256=S.file_hash(p)) for p in models],
        ranking_eligible=False, economic_qualification='NOT_GRANTED',
        actual_costs='UNKNOWN_CONFIGURED_FEE_AND_HISTORICAL_FUNDING_ARE_NOT_ACTUAL_FILLS', **purpose)


def _regular(path, maximum, *, empty=False):
    import stat
    path = Path(path)
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError('historical_host_regular_path')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                or not (0 if empty else 1) <= st.st_size <= maximum):
            raise ValueError('historical_host_regular_bound')
        with os.fdopen(fd, 'rb', closefd=False) as source:raw = source.read(maximum+1)
        if (len(raw) != st.st_size or (st.st_dev, st.st_ino) != (path.stat().st_dev, path.stat().st_ino)):
            raise ValueError('historical_host_regular_changed')
        return raw
    finally:os.close(fd)


def _source_manifest(source):
    from producer import node_runtime_v1 as Node
    Node._local_source_contract(source)
    return hashlib.sha256(_regular(Path(source)/'NODE_SOURCE_MANIFEST.json', 524_288)).hexdigest()


def _running(root, name, spec, *, running_id=None, terminal=False, historical=False,
             observe_terminal=None):
    if not re.fullmatch('[A-Za-z0-9_-]{1,160}', str(name)):
        raise ValueError('historical_experiment_id')
    records, _ = F._offline_records(root, [name])
    row = records[name]; origin, latest = row['origin'], row['latest']
    if (origin['result']['spec'] != spec
            or not historical and spec['source_sha256'] != F.digest(Path(F.__file__).read_bytes())):
        raise ValueError('historical_host_registration_changed')
    if historical and latest['result']['state'] not in ('DECIDED','FAILED'):
        raise InspectRunning('historical_host_prior_request_unsettled')
    running = latest
    if terminal and latest['result']['state'] in ('RESULT','DECIDED','FAILED'):
        running = next((r for r in F._core_supply(root).journal_rows(Path(root)/'records/qfthin_research.jsonl')
                        if r.get('record_id') == running_id and r.get('experiment_id') == name), {})
    if (running.get('result', {}).get('state') != 'RUNNING'
            or running_id is not None and running.get('record_id') != running_id
            or running['result']['registration_record_id'] != origin['record_id']
            or running['result']['recipe_key'] != recipe_key(spec)):
        raise InspectRunning('historical_host_original_running_required')
    if observe_terminal is not None and terminal and latest['result']['state'] in ('DECIDED','FAILED'):
        observe_terminal(latest['record_id'])
    return origin, running


def _completion(pointer, value):
    fields = {'container_id','container_name','request_sha256','running_record_id',
              'source_manifest_sha256','exit_code','finished_at'}
    if (type(value) is not dict or set(value) != fields
            or not re.fullmatch('[a-f0-9]{64}', str(value.get('container_id')))
            or value.get('container_name') != 'qf-native-history-'+pointer['running_record_id'][:24]
            or value.get('request_sha256') != pointer['request']['sha256']
            or value.get('running_record_id') != pointer['running_record_id']
            or value.get('source_manifest_sha256') != pointer['source_manifest_sha256']
            or type(value.get('exit_code')) is not int or not 0 <= value['exit_code'] <= 255
            or type(value.get('finished_at')) is not str):
        raise ValueError('historical_host_completion_identity')
    try:clock = datetime.fromisoformat(value['finished_at'].replace('Z','+00:00'))
    except ValueError as error:raise ValueError('historical_host_completion_utc') from error
    if clock.utcoffset() != timedelta(0):raise ValueError('historical_host_completion_utc')
    return value


def _request(root, pointer, *, historical=False, expected_slot=None, observe_terminal=None):
    S = F._core_supply(root); root = Path(root).resolve()
    fields = {'schema','experiment_id','registration_record_id','running_record_id','recipe_key',
              'source_manifest_sha256','request','phase','host_exit'}
    if (type(pointer) is not dict or set(pointer) != fields or pointer.get('schema') != HOST_SCHEMA
            or pointer.get('phase') not in ('REQUESTED','EXITED')
            or any(not re.fullmatch('[a-f0-9]{64}',str(pointer.get(k))) for k in (
                'registration_record_id','running_record_id','recipe_key','source_manifest_sha256'))):
        raise ValueError('historical_host_pointer')
    name = pointer['experiment_id']
    if historical and pointer['phase'] != 'EXITED':
        raise InspectRunning('historical_host_prior_request_unsettled')
    if not re.fullmatch('[A-Za-z0-9_-]{1,160}', str(name)):raise ValueError('historical_experiment_id')
    expected = root/'records'/name/'native_history/REQUEST.json'
    pin = pointer['request']; raw = pinned_bytes(pin, limit=65_536); path = Path(pin['path'])
    if path != expected:raise ValueError('historical_host_request_path')
    request = json.loads(raw)
    if (type(request) is not dict or set(request) != {'schema','plan','spec','argv','binding','engine',
            'registration_record_id','running_record_id','source_manifest_sha256'}
            or request['schema'] != HOST_SCHEMA or request['plan'] != request['spec']['inputs']['plan']
            or request['spec'].get('backend') not in ('NATIVE_RULE_BACKTEST','NATIVE_FREQAI_BACKTEST')
            or any(request.get(k) != pointer[k] or request['binding'].get(k) != pointer[k]
                   for k in ('registration_record_id','running_record_id','source_manifest_sha256'))
            or request['binding'].get('experiment_id') != name
            or request['binding'].get('recipe_key') != pointer['recipe_key']
            or not historical and request['source_manifest_sha256'] != _source_manifest(Path(__file__).resolve().parents[1])):
        raise ValueError('historical_host_request_identity')
    origin, running = _running(root, name, request['spec'], running_id=pointer['running_record_id'],
                               terminal=pointer['phase']=='EXITED', historical=historical,
                               observe_terminal=observe_terminal)
    if expected_slot is not None:
        # Pre-slot journals used only the original pointer.
        claim = running['result'].get('host_slot',{'key':HOST_POINTER})
        if not isinstance(claim,dict) or claim.get('key') != expected_slot:
            raise ValueError('historical_host_original_slot_required')
    plan = json.loads(pinned_bytes(request['plan'], limit=500_000))
    if 'prediction_cache' in plan:
        expected_cache = dict(parent_experiment_id=plan['prediction_cache']['experiment_id'],
            parent_result_record_id=plan['prediction_cache']['result_record_id'],
            model_recipe_sha256=F.digest(plan['recipe_identity']['model_recipe']),
            manifest_sha256=F.digest(plan['prediction_cache']))
        if request['binding'].get('prediction_cache') != expected_cache:
            raise ValueError('historical_host_cache_binding')
    elif 'prediction_cache' in request['binding']:
        raise ValueError('historical_host_cache_binding')
    if origin['record_id'] != pointer['registration_record_id']:
        raise ValueError('historical_host_registration_changed')
    if pointer['phase'] == 'REQUESTED':
        if pointer['host_exit'] is not None:raise ValueError('historical_host_pointer_phase')
    else:
        _completion(pointer, pointer['host_exit'])
        if historical and _regular(path.with_name('HOST_EXIT.json'),65_536) != S.canonical(_host_evidence(pointer))+b'\n':
            raise ValueError('historical_host_prior_exit_changed')
    return request


def _controls(root):
    root = Path(root).resolve(); S = F._core_supply(root)
    control = json.loads(_regular(root/'state/continuation.json', S.MAX_STATE))
    if type(control) is not dict:raise ValueError('historical_host_control_shape')
    return control


def _slot_key(index):
    if type(index) is not int or index < 1:raise ValueError('historical_host_slot_number')
    return HOST_POINTER if index==1 else HOST_POINTER+'_'+str(index)


def _slot_numbers(state):
    """Bound discovery by actual persisted control fields, never the configured maximum."""
    indices = [1]
    for name in state:
        if name.startswith(HOST_POINTER+'_'):
            suffix = name[len(HOST_POINTER)+1:]
            if not re.fullmatch('[1-9][0-9]*',suffix) or int(suffix)<2:
                raise InspectRunning('historical_host_slot_number')
            indices.append(int(suffix))
    return sorted(indices)


def _slot(state, *, name=None, sha=None):
    """Return the original slot for this exact experiment or request identity."""
    found = []
    for index in _slot_numbers(state):
        key = _slot_key(index); pointer = state.get(key)
        if type(pointer) is not dict:continue
        if name is not None and pointer.get('experiment_id') != name:continue
        if sha is not None and (type(pointer.get('request')) is not dict or pointer['request'].get('sha256') != sha):continue
        found.append(key)
    if len(found)>1:raise InspectRunning('historical_host_duplicate_identity')
    return found[0] if found else None


def _pointer_read(root, key=HOST_POINTER):
    return _controls(root).get(key)


def read_host_request(root, *, name=None, sha=None, key=HOST_POINTER):
    """Read original custody; default to the original single-slot interface."""
    root = Path(root).resolve()
    state = _controls(root)
    if name is not None or sha is not None:key = _slot(state,name=name,sha=sha)
    pointer = state.get(key)
    if pointer is not None:
        historical = isinstance(pointer,dict) and pointer.get('source_manifest_sha256') != _source_manifest(Path(__file__).resolve().parents[1])
        _request(root, pointer, historical=historical)
        if historical:return None  # Settled custody stays on disk; the new Host must not execute it.
    return pointer


def history_compute_active(root, state):
    """Only a bound no-key child's held execution lock evidences heavy compute."""
    import errno
    import stat
    for key,value in state.items():
        if (key!=HOST_POINTER and not re.fullmatch(HOST_POINTER+r'_(?:[2-9]|[1-9][0-9]+)',key)
                or not isinstance(value,dict) or value.get('phase') != 'REQUESTED'):
            continue
        name=value.get('experiment_id')
        if not isinstance(name,str) or not re.fullmatch('[A-Za-z0-9_-]{1,160}',name):continue
        path=Path(root)/'records'/name/'native_history/.host-child.lock'
        try:
            if path.resolve()!=path:continue
            fd = os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            try:
                st = os.fstat(fd)
                if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1
                        or (st.st_dev,st.st_ino)!=(path.stat().st_dev,path.stat().st_ino)):continue
                try:os.lockf(fd,os.F_TEST,0)  # F_GETLK only; never acquire or contend with the starter.
                except OSError as error:
                    if error.errno not in (errno.EAGAIN,errno.EACCES):raise
                    # Read the original request/journal only for a busy inode.
                    original=read_host_request(root,key=key)
                    if original==value and Path(original['request']['path']).with_name(path.name)==path:return True
            finally:os.close(fd)
        except (OSError,ValueError,KeyError,TypeError,InspectRunning):
            # Its own claim remains under inspection, never reclaimed here.
            continue
    return False


def host_read_view(root, index=None, *, include_terminal=False):
    state = _controls(root)
    indices = _slot_numbers(state)
    if index is not None:
        if index not in indices:raise InspectRunning('historical_host_slot_changed')
        return _host_view(root,_slot_key(index),include_terminal=include_terminal)
    if indices == [1]:return _host_view(root, HOST_POINTER,include_terminal=include_terminal)
    names = set(); running = set()
    for slot in indices:
        item = state.get(_slot_key(slot))
        if type(item) is not dict:continue
        if item.get('experiment_id') in names or item.get('running_record_id') in running:
            raise InspectRunning('historical_host_duplicate_identity')
        names.add(item.get('experiment_id'));running.add(item.get('running_record_id'))
    # A compact directory keeps each original reader reply within its current limit.
    # The Host reads each named slot separately, including positions above a lowered cap.
    return {'history_slots':indices}


def host_read_view_with_terminal(root, index=None):
    return host_read_view(root,index,include_terminal=True)


def _host_view(root, key, *, include_terminal=False):
    """Transient mount facts; the original durable pointer/ACK stays unchanged."""
    pointer = read_host_request(root,key=key)
    if pointer is None:return None
    terminal = []
    request = _request(root,pointer,observe_terminal=terminal.append if include_terminal else None)
    if include_terminal and pointer['phase']=='EXITED':
        pointer = dict(pointer,_terminal_record_id=terminal[0] if terminal else None)
    if 'prediction_cache' not in request['binding']:return pointer
    plan = json.loads(pinned_bytes(request['plan'], limit=500_000))
    return dict(pointer, _prediction_cache_mount=dict(
        parent_experiment_id=plan['prediction_cache']['experiment_id'],
        model_identifier=plan['recipe_identity']['model_recipe']['identifier'],
        request_sha256=pointer['request']['sha256']))


def _host_mode():
    from producer import runtime_context_v1 as R
    return (os.environ.get('QF_NATIVE_HISTORY_HOST') == '1' and R.native_mode()
            and os.environ.get('QF_NATIVE_TEST_OFFLINE_ONCE') != '1')


def claim_slot(root, maximum):
    """Bind the exact prior contents before the coordinator records its one claim."""
    if type(maximum) is not int or maximum<1:
        raise InspectRunning('historical_host_claim_capacity_unknown')
    state = F._core_supply(root).state_locked(root)
    key = None
    for index in range(1,min(maximum,len(_slot_numbers(state))+1)+1):
        candidate = _slot_key(index)
        previous = state.get(candidate)
        if previous is not None:
            if type(previous) is not dict or previous.get('phase') != 'EXITED':continue
            rows, _ = F._offline_records(root, [previous['experiment_id']])
            if rows[previous['experiment_id']]['latest']['result']['state'] not in ('DECIDED','FAILED'):continue
            # Includes the immutable exit receipt and original journal identity.
            try:_request(root, previous, historical=True)
            except (OSError,ValueError,KeyError,TypeError) as error:
                raise InspectRunning('historical_host_prior_request_requires_inspection') from error
        key = candidate
        break
    if key is None:raise InspectRunning('historical_host_prior_request_unsettled')
    return {'key':key, 'previous_sha256':F.digest(state.get(key))}


def _valid_claim_key(key,state,running):
    maximum = running.get('resource_admission',{}).get('safe_concurrency',1)
    return type(maximum) is int and any(key==_slot_key(i)
        for i in range(1,min(maximum,len(_slot_numbers(state))+1)+1))


def unpublished_slot(root, latest):
    frozen = latest['result'].get('host_slot')
    if not _host_mode() or type(frozen) is not dict:return False
    state = _controls(root)
    name = latest['experiment_id']
    if not _valid_claim_key(frozen.get('key'),state,latest['result']):return False
    if _slot(state,name=name) is not None or F.digest(state.get(frozen['key'])) != frozen.get('previous_sha256'):
        return False
    stage = Path(root)/'records'/name/'native_history'
    if stage.resolve()!=stage:return False
    # Only an untouched stage or a complete immutable preparation can resume.
    # A partial directory, evidence of a prior child, or changed state stays unknown.
    return (not os.path.lexists(stage) or ((stage/'REQUEST.json').is_file()
        and not any(os.path.lexists(stage/path) for path in ('.host-child.lock','HOST_EXIT.json','main.execution.json'))))


def prepare(root, experiment_id, spec):
    """Publish one original RUNNING request, not a second work queue."""
    if not _host_mode():raise ValueError('historical_host_explicit_resident_required')
    root = Path(root).resolve(); S = F._core_supply(root)
    origin, running = _running(root, experiment_id, spec)
    state = S.state_locked(root)
    existing = _slot(state,name=experiment_id)
    if existing:
        previous = state[existing]
        if previous['running_record_id'] != running['record_id']:
            raise InspectRunning('historical_host_original_running_required')
        try:_request(root, previous)
        except (ValueError,OSError,KeyError,TypeError) as error:
            raise InspectRunning('historical_host_prior_request_requires_inspection') from error
        return previous
    admission = running['result'].get('resource_admission', {})
    maximum = admission.get('safe_concurrency', 1)
    peers = other_running(root, experiment_id)
    if peers and not can_share(root, peers, admission):
        raise InspectRunning('historical_host_prior_request_unknown')
    frozen = running['result'].get('host_slot')
    if frozen is None:frozen = claim_slot(root,maximum)
    key = frozen['key']; before = state.get(key)
    if not _valid_claim_key(key,state,running['result']) or F.digest(before) != frozen['previous_sha256']:
        raise InspectRunning('historical_host_publish_changed')
    stage = root/'records'/experiment_id/'native_history'
    if stage.resolve() != stage:raise ValueError('historical_host_stage_path')
    fresh = not os.path.lexists(stage)
    if not fresh and not unpublished_slot(root,running):
        raise InspectRunning('historical_host_prior_stage_requires_inspection')
    context = _build(root, experiment_id, spec, host=True, write=fresh)
    path = context['stage']/'REQUEST.json'; raw = _regular(path, 65_536)
    pointer = dict(schema=HOST_SCHEMA, experiment_id=experiment_id,
        registration_record_id=origin['record_id'], running_record_id=running['record_id'],
        recipe_key=recipe_key(spec), source_manifest_sha256=context['request']['source_manifest_sha256'],
        request=dict(path=str(path), bytes=len(raw), sha256=S.digest(raw)), phase='REQUESTED', host_exit=None)
    with S.snapshot_writes(root), S.lock(root/'state/.core-write.lock'):
        state = S.state_locked(root)
        if state.get(key) != before:raise InspectRunning('historical_host_publish_changed')
        _request(root, pointer)
        state[key] = pointer
        try:S.save_state(root, state)
        except Exception as error:
            # replace may have committed before directory fsync failed. The
            # original request is unknown, never a proved FAILED execution.
            raise InspectRunning('historical_host_publish_unknown') from error
    return pointer


@contextmanager
def _child_once(stage):
    import fcntl
    import stat
    path = Path(stage)/'.host-child.lock'
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1:
            raise InspectRunning('historical_host_child_lock_type')
        if (st.st_dev,st.st_ino) != (path.stat().st_dev,path.stat().st_ino):
            raise InspectRunning('historical_host_child_lock_changed')
        try:fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:raise InspectRunning('historical_host_child_lock_busy') from error
        if sys.platform.startswith('linux'):
            # Linux separates flock and POSIX locks. Keep the original exclusive
            # flock for launch/recovery and expose its lifetime to the F_TEST reader.
            os.lockf(fd,os.F_TLOCK,0)
        if os.path.lexists(Path(stage)/'main.execution.json'):
            raise InspectRunning('historical_host_prior_child_requires_inspection')
        yield
    finally:os.close(fd)


@contextmanager
def _readonly_snapshot(root):
    """Same original lock inodes on a readonly state mount; never create."""
    import fcntl
    import stat
    descriptors = []
    try:
        for name in ('.core-snapshot-gate.lock','.core-snapshot.lock'):
            path = Path(root)/'state'/name
            if path.resolve() != path:raise ValueError('historical_host_fence_path')
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW); descriptors.append(fd)
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1:
                raise ValueError('historical_host_fence_owner_or_type')
            fcntl.flock(fd, fcntl.LOCK_SH)
            if (st.st_dev,st.st_ino) != (path.stat().st_dev,path.stat().st_ino):
                raise ValueError('historical_host_fence_changed')
        fcntl.flock(descriptors[0], fcntl.LOCK_UN)
        yield
    finally:
        for fd in reversed(descriptors):os.close(fd)


def run_request(root, request_path, request_sha256):
    """One fixed no-key child; it cannot write state or the research journal."""
    from producer import runtime_context_v1 as R
    if (not R.native_mode() or os.environ.get('QF_NATIVE_TEST_OFFLINE_ONCE') != '1'
            or os.environ.get('QF_LOCAL_RESEARCH_ONLY') != '1'
            or os.environ.get('QF_RESEARCH_CONCURRENCY') != '1'):
        raise ValueError('historical_host_explicit_child_required')
    pointer = read_host_request(root,sha=request_sha256)
    if (pointer is None or pointer['phase'] != 'REQUESTED'
            or pointer['request']['path'] != str(request_path) or pointer['request']['sha256'] != request_sha256):
        raise InspectRunning('historical_host_child_request_changed')
    request = _request(root, pointer)
    # The original prepared RUNNING was already admitted. Do not turn a
    # transient second admission into an exited child with no runner receipt.
    # Fixed Docker limits and the original cgroup-bounded thread setup remain.
    context = _build(root, pointer['experiment_id'], request['spec'], host=True, write=False, admit=False)
    if os.path.lexists(context['stage']/'main.execution.json'):
        raise InspectRunning('historical_host_prior_child_requires_inspection')
    F._joint_once_loopback()
    runner = _run(context, readonly=True)
    return 1 if runner['exit_code'] or runner['timed_out'] or runner['resource_stop'] else 0


def _host_evidence(pointer):
    return {k:pointer[k] for k in ('schema','experiment_id','registration_record_id','running_record_id',
            'recipe_key','source_manifest_sha256','request','host_exit')}


def host_complete(root, request_sha256, host_exit):
    """CAS only the same original REQUESTED pointer; identical exit is idempotent."""
    root = Path(root).resolve(); S = F._core_supply(root)
    with S.snapshot_writes(root), S.lock(root/'state/.core-write.lock'):
        state = S.state_locked(root); key = _slot(state,sha=request_sha256); pointer = state.get(key)
        if pointer is None:raise InspectRunning('historical_host_complete_request_changed')
        _request(root, pointer)
        if pointer['request']['sha256'] != request_sha256:
            raise InspectRunning('historical_host_complete_request_changed')
        _completion(pointer, host_exit)
        if pointer['phase'] == 'EXITED':
            if pointer['host_exit'] != host_exit:raise ValueError('historical_host_complete_conflict')
            return pointer
        pointer = dict(pointer, phase='EXITED', host_exit=dict(host_exit))
        stage = Path(pointer['request']['path']).parent
        S.exclusive(stage/'HOST_EXIT.json', S.canonical(_host_evidence(pointer))+b'\n')
        state[key] = pointer; S.save_state(root, state)
        return pointer


def collect(root, pointer):
    """No new child: only original confirmed EXITED evidence can settle RUNNING."""
    if type(pointer) is not dict:raise InspectRunning('historical_host_collect_pointer_required')
    root = Path(root).resolve(); S = F._core_supply(root)
    try:
        current = read_host_request(root,sha=pointer['request']['sha256'])
        if (current is None or current['phase'] != 'EXITED'
                or {k:v for k,v in current.items() if k not in ('phase','host_exit')}
                    != {k:v for k,v in pointer.items() if k not in ('phase','host_exit')}):
            raise ValueError('completion_not_available')
        request = _request(root, current)
        _running(root, current['experiment_id'], request['spec'], running_id=current['running_record_id'])
        context = _build(root, current['experiment_id'], request['spec'], host=True, write=False, admit=False)
        stage = context['stage']
        if _regular(stage/'HOST_EXIT.json', 65_536) != S.canonical(_host_evidence(current))+b'\n':
            raise ValueError('host_exit_original_changed')
        invocation = dict(argv=request['argv'], python=sys.executable, input_binding=request['binding'])
        try:receipt = json.loads(_regular(stage/'main.execution.json', 1_048_576))
        except FileNotFoundError:receipt = None
        # A killed no-key container cannot keep its process tree alive. Treat only
        # its own confirmed interruption as a failed execution, never as a result.
        if current['host_exit']['exit_code'] in (137,143) and (receipt is None or
                (receipt.get('status') in ('STARTING','RUNNING') and 'result' not in receipt
                 and receipt.get('invocation') == invocation and receipt.get('binding') == S.digest(invocation))):
            error = InterruptedExecution('historical_container_interrupted_without_result')
            error.host_execution = _host_evidence(current)
            raise error
        if receipt is None:raise ValueError('runner_not_confirmed')
        if (receipt.get('status') != 'EXITED' or receipt.get('invocation') != invocation
                or receipt.get('binding') != S.digest(invocation)):
            raise ValueError('runner_not_confirmed')
        runner = receipt['result']
        if (type(runner.get('exit_code')) is not int or type(runner.get('timed_out')) is not bool
                or runner.get('resource_stop') is not None and type(runner['resource_stop']) is not str):
            raise ValueError('runner_exit_shape')
        logs = {}
        for stream in ('stdout','stderr'):
            path = stage/('main.'+stream+'.txt')
            if runner.get(stream+'_path') != str(path):raise ValueError('runner_log_path')
            logs[stream] = _regular(path, 16_000_000, empty=True)
        artifacts = runner['artifacts']
        if type(artifacts) is not list:
            raise ValueError('runner_artifact_list')
        paths = set()
        artifact_bytes = 0
        for artifact in artifacts:
            path = Path(artifact['path'])
            size = artifact['bytes']
            if path.parent != stage/'user_data/backtest_results' or path in paths:
                raise ValueError('runner_artifact_path')
            if type(size) is not int or size <= 0:
                raise ValueError('runner_artifact_size')
            artifact_bytes += size
            if artifact_bytes > 2_000_000_000:
                raise ValueError('runner_artifact_bound')
            paths.add(path)
        for artifact in artifacts:
            pinned(artifact, limit=2_000_000_000)
        failed = bool(runner['exit_code'] or runner['timed_out'] or runner['resource_stop'])
        if current['host_exit']['exit_code'] != int(failed):raise ValueError('host_runner_exit_differs')
    except KnownExitedFailure:
        raise
    except (ValueError,OSError,KeyError,TypeError,ImportError,InspectRunning) as error:
        raise InspectRunning('historical_host_collect_requires_inspection:'+str(error)) from error
    if failed:
        error = KnownExitedFailure('historical_engine_failed:'+str(stage/'main.execution.json'))
        error.host_execution = _host_evidence(current)
        raise error
    try:output = _output(context, runner, stderr=logs['stderr'])
    except (ValueError,OSError,KeyError,TypeError,ImportError) as error:
        raise InspectRunning('historical_host_output_requires_inspection:'+str(error)) from error
    output['host_execution'] = _host_evidence(current)
    return output


def execute(root, experiment_id, spec):
    if not _host_mode():
        if other_running(root, experiment_id):
            raise InspectRunning('prior_native_stage_unreconciled_no_new_child')
        _, running = _running(root, experiment_id, spec)
        context = _build(root, experiment_id, spec, direct_admission=running['result'].get('resource_admission'))
        return _output(context, _run(context))
    S = F._core_supply(root); root = Path(root).resolve()
    if str(root) in getattr(S._snapshot_scopes, 'active', set()):
        raise InspectRunning('historical_host_wait_inside_snapshot')
    pointer = prepare(root, experiment_id, spec)
    # A dual-slot resident dispatches without holding the sole journal writer
    # across child runtime. Recovery still requires the same immutable host exit.
    import throughput
    if throughput.history_limit() > 1:
        raise HostDispatched(pointer['running_record_id'])
    key = _slot(_controls(root), sha=pointer['request']['sha256'])
    deadline = time.monotonic()+360
    while True:
        try:
            current = _pointer_read(root) if key==HOST_POINTER else _pointer_read(root,key)
            if (type(current) is not dict or set(current) != set(pointer)
                    or current.get('phase') not in ('REQUESTED','EXITED')
                    or {k:v for k,v in current.items() if k not in ('phase','host_exit')}
                        != {k:v for k,v in pointer.items() if k not in ('phase','host_exit')}
                    or current['phase']=='REQUESTED' and current['host_exit'] is not None):
                raise InspectRunning('historical_host_wait_request_changed')
        except (OSError,ValueError,KeyError,TypeError) as error:
            raise InspectRunning('historical_host_wait_requires_inspection') from error
        if current['phase'] == 'EXITED':return collect(root, pointer)
        if time.monotonic() >= deadline:raise InspectRunning('historical_host_wait_timeout')
        time.sleep(.25)

