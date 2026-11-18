"""One historical FreqAI backend for the existing registered research lifecycle.

No venue access, strategy export or production adoption. Full execution costs
and independent confirmation remain separate evidence, not inferred from ZIP.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import threading

from producer import freqai_research as F

SOURCES = ('producer/freqai_research.py', 'producer/freqai_historical_run.py',
    'producer/freqai_historical_strategy.py', 'producer/freqai_multi_target_strategy.py',
    'producer/freqai/QFMultiTargetRegressor.py', 'producer/backtest_observation.py',
    'core/runner/research_item.py', 'producer/node_runtime_v1.py',
    'producer/public_market_proxy_v1.py', 'producer/runtime_context_v1.py',
    'core/producer/supply_core.py', 'core/producer/throughput.py')


class InspectRunning(RuntimeError):
    """Do not treat an uncertain child result as permission to run it again."""


def pinned(pin, *, limit):
    if (type(pin) is not dict or set(pin) != {'path', 'bytes', 'sha256'}
            or type(pin['path']) is not str or not Path(pin['path']).is_absolute()
            or type(pin['bytes']) is not int or not 0 < pin['bytes'] <= limit
            or not re.fullmatch('[a-f0-9]{64}', str(pin['sha256']))):
        raise ValueError('historical_input_pin')
    path = Path(pin['path'])
    if path.is_symlink() or path.resolve() != path or not path.is_file() or path.stat().st_size != pin['bytes']:
        raise ValueError('historical_input_changed')
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != pin['sha256']:
            raise ValueError('historical_input_changed')
    return path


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


def recipe_key(spec):
    fields = {'backend', 'hypothesis', 'data_use', 'source_sha256', 'as_of', 'ready_at', 'inputs'}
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
    plan = json.loads(pinned(spec['inputs']['plan'], limit=500_000).read_bytes())
    expected_schema = ('QF_NATIVE_FREQAI_HISTORY_V1' if spec['backend']=='NATIVE_FREQAI_BACKTEST'
        else 'QF_NATIVE_RULE_HISTORY_V1')
    if plan.get('schema') != expected_schema:
        raise ValueError('historical_plan_schema')
    identity = dict(plan['recipe_identity'])
    if spec['backend']=='NATIVE_FREQAI_BACKTEST':
        identity['model_recipe'] = {k:v for k,v in identity['model_recipe'].items() if k != 'identifier'}
    return F.digest(dict(backend=spec['backend'], recipe=identity))


def _validate_fee(plan, *, panel):
    """Keep the original fee contract and allow only a pinned 2x panel sensitivity."""
    identity = plan['recipe_identity']
    parent_pin = plan.get('commission_stress_base')
    if identity['fee_per_side'] == .0007 and parent_pin is None:
        return
    if (not panel or parent_pin is None or identity['fee_per_side'] != .0014
            or plan.get('validation_stage') != 'IS_COMMISSION_STRESS_2X'):
        raise ValueError('historical_frozen_recipe')
    parent = json.loads(pinned(parent_pin, limit=500_000).read_bytes())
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


def other_running(root, experiment_id):
    S = F._core_supply(root)
    root = Path(root).resolve()
    # A child can outlive the parent that held flock. Consult this same journal
    # before spawning, not just the IDs passed to the current finite call.
    pending = {}
    for row in S.journal_rows(root/'records/qfthin_research.jsonl'):
        body = row.get('result', {})
        if body.get('kind') != F.OFFLINE_BATCH_KIND:continue
        name = row.get('experiment_id')
        if body.get('state') == 'READY' and body.get('spec', {}).get('backend') in ('NATIVE_FREQAI_BACKTEST','NATIVE_RULE_BACKTEST','PAIRED_COST_BACKTEST'):
            pending[name] = 'READY'
        elif name in pending:
            pending[name] = body.get('state')
            if pending[name] in ('FAILED', 'DECIDED'):del pending[name]
    return sorted(name for name,state in pending.items() if state == 'RUNNING' and name != experiment_id)


def execute(root, experiment_id, spec):
    import research_item as Core
    from producer import node_runtime_v1 as Node, public_market_proxy_v1 as Public
    from producer import runtime_context_v1 as R
    import throughput as T
    recipe_key(spec)
    S = F._core_supply(root)
    root = Path(root).resolve()
    if not re.fullmatch('[A-Za-z0-9_-]{1,160}', str(experiment_id)):
        raise ValueError('historical_experiment_id')
    if other_running(root, experiment_id):
        raise InspectRunning('prior_native_stage_unreconciled_no_new_child')
    plan = json.loads(pinned(spec['inputs']['plan'], limit=500_000).read_bytes())
    source = Path(__file__).resolve().parents[1]
    freqai = spec['backend']=='NATIVE_FREQAI_BACKTEST'
    identity = plan['recipe_identity']
    panel = not freqai and identity.get('strategy') == 'QFHistoricalPanel'
    strategy_file = ('producer/freqai_historical_strategy.py' if freqai
        else 'producer/historical_panel_strategy.py' if panel
        else 'producer/historical_trend_strategy.py')
    names = SOURCES if freqai else tuple(n for n in SOURCES if n not in (
        'producer/freqai_historical_strategy.py','producer/freqai_multi_target_strategy.py',
        'producer/freqai/QFMultiTargetRegressor.py'))+(strategy_file,)
    if set(plan['source_files']) != set(names):
        raise ValueError('historical_sources')
    sources = pinned_sources(source, plan['source_files'])
    pairs = identity.get('pairs') if panel else [identity['pair']]
    if (panel and (type(pairs) is not list or not 2 <= len(pairs) <= 8
            or pairs != sorted(set(pairs))
            or any(not re.fullmatch('[A-Z0-9]{1,24}/USDT:USDT', str(p)) for p in pairs)
            or type(identity.get('lookback_hours')) is not int
            or identity['lookback_hours'] not in (168,720)
            or type(identity.get('rebalance_hours')) is not int
            or identity['rebalance_hours'] not in (24,168))):
        raise ValueError('historical_panel_recipe')
    if (identity['strategy'] != ('QFMinuteHistorical' if freqai else
                'QFHistoricalPanel' if panel else 'QFHistoricalTrend')
            or identity['timerange'] != '20250101-20260101'
            or not panel and identity['pair'] != 'BTC/USDT:USDT'
            or identity['timeframe'] not in (('1m',) if freqai else ('1h',) if panel else ('4h','1d'))
            or identity['capital'] != 2500 or identity['stake_amount'] <= 0
            or not math.isfinite(identity['stake_amount']) or identity['stake_amount'] > identity['capital']
            or (freqai and (identity['threshold_multiple'] not in (1, 2)
                or identity['holding_mode'] not in ('fixed', 'opposite_or_time')))
            or (not freqai and not panel and (identity['fast'],identity['slow']) not in ((20,80),(50,200)))):
        raise ValueError('historical_frozen_recipe')
    _validate_fee(plan, panel=panel)
    data = Path(plan['datadir'])
    if not data.is_absolute() or data.resolve() != data:
        raise ValueError('historical_datadir')
    if set(plan['data_files']) != {p.replace('/','_').replace(':','_')+'-'+suffix+'.json.gz'
            for p in pairs for suffix in (identity['timeframe']+'-futures','1h-mark','1h-funding_rate')}:
        raise ValueError('historical_data_set')
    for name, pin in plan['data_files'].items():
        if Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('historical_data_path')
        pinned(dict(pin, path=str(data/'futures'/name)), limit=2_000_000_000)
    if identity['data_sha256'] != {k:v['sha256'] for k,v in plan['data_files'].items()}:
        raise ValueError('historical_recipe_data')
    if freqai and identity['model_recipe'] != F.render()['freqai']:
        raise ValueError('historical_model_recipe')
    engine = R.engine_metadata()
    if engine['freqtrade'] != '2026.10' or engine['machine'] != 'aarch64':
        raise ValueError('historical_engine')
    guard = R.execution_guard(root)
    if not guard['ok']:
        raise BlockingIOError('historical_resource_wait')
    cache = Public.FrozenPublicCache(plan['public_cache_dir'], plan['public_freeze'],
        ledger_sha256=plan['public_ledger_sha256'], freeze_sha256=plan['public_freeze_sha256'])
    if cache.sha256 != identity['public_metadata_sha256']:
        raise ValueError('historical_public_source')
    F._joint_once_loopback()
    stage = root/'records'/experiment_id/'native_history'
    userdir = stage/'user_data'
    cache_pins = []
    if 'prediction_cache' in plan:
        if not freqai:raise ValueError('rule_prediction_cache_not_applicable')
        reuse = plan['prediction_cache']
        prior_rows,_ = F._offline_records(root,[reuse['experiment_id']])
        parent = prior_rows[reuse['experiment_id']]
        if (parent['result'] is None or parent['latest']['result']['state'] != 'DECIDED'
                or parent['result']['record_id'] != reuse['result_record_id']):
            raise ValueError('historical_cache_parent_result')
        parent_plan = json.loads(pinned(parent['origin']['result']['spec']['inputs']['plan'],limit=500_000).read_bytes())
        for key in ('model_recipe','data_sha256','pair','timeframe'):
            if identity[key] != parent_plan['recipe_identity'][key]:
                raise ValueError('historical_cache_recipe_changed')
        userdir = root/'records'/reuse['experiment_id']/'native_history/user_data'
        directory = userdir/'models'/identity['model_recipe']['identifier']/'backtesting_predictions'
        expected = sorted(p.name for p in directory.glob('*.feather'))
        if expected != sorted(reuse['files']) or len(expected) != 365:
            raise ValueError('historical_cache_full_year_required')
        for name,pin in reuse['files'].items():
            if Path(name).name != name or not name.endswith('.feather'):
                raise ValueError('historical_prediction_cache_name')
            cache_pins.append(dict(pin,path=str(directory/name)))
        for pin in cache_pins:pinned(pin,limit=64_000_000)
    with S.snapshot_writes(root):
        (stage/'user_data/backtest_results').mkdir(parents=True, exist_ok=False)
        # The userdir model cache belongs to this recipe, not a paper/live model.
        config = Node.local_backtest_config(dict(config=plan['base_config']))
        if freqai:config.update(F.render())
        config.update(strategy=identity['strategy'], timeframe=identity['timeframe'],
            strategy_path=str(sources[strategy_file].parent), datadir=str(data),
            dataformat_ohlcv='jsongz', dry_run=True, dry_run_wallet=2500, available_capital=2500,
            stake_amount=identity['stake_amount'], max_open_trades=len(pairs), fee=identity['fee_per_side'],
            user_data_dir=str(userdir), db_url='sqlite:///'+str(stage/'research.sqlite'))
        if freqai:
            config['qf_freqai_historical']=dict(horizon=60,cost_floor_rate='0.0014',
                threshold_multiple=identity['threshold_multiple'],holding_mode=identity['holding_mode'])
        elif panel:
            config['qf_panel_history']=dict(lookback_hours=identity['lookback_hours'],
                rebalance_hours=identity['rebalance_hours'],pairs=pairs)
        else:
            config['qf_trend_history']=dict(fast=identity['fast'],slow=identity['slow'])
        config['exchange']['pair_whitelist'] = pairs
        S.exclusive(stage/'config.json', S.canonical(config)+b'\n')
    binding = dict(experiment_id=experiment_id, recipe_key=recipe_key(spec),
        source_sha256=spec['source_sha256'], data_sha256=identity['data_sha256'],
        strategy_sha256=plan['source_files'][strategy_file]['sha256'],
        execution_config_sha256=S.file_hash(stage/'config.json'),
        backtest_observation=dict(path=str(sources['producer/backtest_observation.py']),
            **plan['source_files']['producer/backtest_observation.py'], codec='gzip'),
        backtest_valuation_grid=plan['backtest_valuation_grid'])
    args = ['-m', 'freqtrade', 'backtesting', '--config', str(stage/'config.json'),
        '--datadir', str(data), '--data-format-ohlcv', 'jsongz', '--userdir', str(userdir),
        '--strategy-path', str(sources[strategy_file].parent), '--strategy', identity['strategy'],
        '--timeframe', identity['timeframe'], '--timerange', identity['timerange'], '--cache', 'none',
        '--export', 'trades', '--backtest-directory', str(stage/'user_data/backtest_results')]
    if freqai:args += ['--freqaimodel','QFMultiTargetRegressor','--freqaimodel-path',
        str(sources['producer/freqai/QFMultiTargetRegressor.py'].parent)]
    with S.snapshot_writes(root):
        S.exclusive(stage/'REQUEST.json', S.canonical(dict(argv=args, binding=binding, engine=engine))+b'\n')
    prior = {k:(hasattr(Core,k),getattr(Core,k,None)) for k in ('ROOT','PY','INPUT_BINDING')}
    threads = T.child_environment(root, admission=guard)
    threads['PYTHONPATH'] = os.pathsep.join([str(source),
        str(sources['core/producer/supply_core.py'].parent),
        str(sources['core/runner/research_item.py'].parent), str(source/'producer'),
        os.environ.get('PYTHONPATH','')])
    environment = {k:os.environ.get(k) for k in threads}
    server = Public.Server(('127.0.0.1', 8080), cache)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        Core.ROOT, Core.PY, Core.INPUT_BINDING = str(stage), sys.executable, binding
        os.environ.update(threads)
        try:
            with S.snapshot_writes(root):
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
    # Failed SDK runs stay durable failures, never a fabricated zero-trade score.
    if runner['exit_code'] or runner['timed_out'] or runner['resource_stop']:
        raise ValueError('historical_engine_failed:'+str(stage/'main.execution.json'))
    for pin in cache_pins:pinned(pin,limit=64_000_000)
    metrics, evidence = Node.exact_backtest_metrics(runner['artifacts'], dict(argv=args,
        input_binding=binding, execution_config_sha256=binding['execution_config_sha256']))
    models = sorted((userdir/'models').rglob('*_metadata.json'))
    fit_lines = sum('Starting training' in line for line in
        Path(runner['stderr_path']).read_text().splitlines())
    return dict(scope='NATIVE_FREQAI_COST_SCENARIO' if freqai else 'NATIVE_RULE_COST_SCENARIO', recipe_key=recipe_key(spec),
        engine=engine, runner=runner, metrics=metrics, evidence=evidence,
        fits=fit_lines, persisted_model_checkpoints=len(models),
        reused_prediction_files=len(cache_pins),
        model_metadata=[dict(path=str(p),sha256=S.file_hash(p)) for p in models],
        ranking_eligible=False, economic_qualification='NOT_GRANTED',
        actual_costs='UNKNOWN_CONFIGURED_FEE_AND_HISTORICAL_FUNDING_ARE_NOT_ACTUAL_FILLS')
