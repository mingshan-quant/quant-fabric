"""Stage an explicitly selected unsigned NR package for an independent Mini paper worker.

Run the module once inside the fixed ARM image with its inputs mounted read-only.
A staged or resolver-loaded receipt is never evidence of a running account.
plan_before_entry is called by the owner of a dedicated native TEST worker.
"""
import argparse
import ast
from contextlib import nullcontext
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import logging
from numbers import Integral
import os
from pathlib import Path
import platform
import re
import stat
import sys

from producer import freqai_frozen_strategy as renderer
from producer import freqai_research as research
from producer.node_runtime_v1 import LOCAL_ENGINE
from executor.account_native_client import MINI_PAPER_ENGINES, paper_run_id


FILES = ('strategy.py', 'params.json', 'config_fragment.json', 'evidence.json')
core = research._core_supply()


def _need(ok, reason):
    if not ok:
        raise ValueError('nr_paper_' + reason)


def _time(value):
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    _need(dt.tzinfo is not None, 'timezone')
    return dt


def _raw(path, maximum=524288):
    path = Path(path)
    _need(path.is_absolute() and path == path.resolve(), 'physical_original')
    try:
        info = path.stat()
    except FileNotFoundError as error:
        raise ValueError('nr_paper_physical_original') from error
    _need(stat.S_ISREG(info.st_mode) and info.st_size <= maximum, 'physical_original')
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    _need(0 < len(raw) <= maximum, 'original_size')
    return raw


def _engine(version='2026.10'):
    from freqtrade import __version__
    engine = MINI_PAPER_ENGINES.get(version) if type(version) is str else None
    _need(engine is not None and platform.system() == 'Linux' and platform.machine() == 'aarch64'
          and __version__ == version
          and platform.python_version() == LOCAL_ENGINE['python']
          and str(Path(sys.executable).resolve()) == engine['python_entry'], 'engine')
    return engine


def _window(start, end):
    now = datetime.now(timezone.utc)
    _need(_time(start) <= now < _time(end), 'expired_or_future')


def _private(root):
    _need(root.is_absolute() and root == root.resolve() and root.is_dir()
          and root.stat().st_uid == os.getuid() and not root.stat().st_mode & 0o022,
          'private_state_root')


def _paper_minimum_opening(entry_sizing, simulation_wallet):
    from executor.position_policy import MINIMUM_ENTRY_SIZING

    if entry_sizing is None:
        return {}
    _need(entry_sizing == MINIMUM_ENTRY_SIZING, 'paper_entry_sizing')
    try:
        wallet = Decimal(str(simulation_wallet))
    except InvalidOperation:
        raise ValueError('nr_paper_simulation_wallet') from None
    _need(wallet.is_finite() and wallet > 0, 'simulation_wallet')
    return dict(entry_sizing=entry_sizing, simulation_wallet=str(simulation_wallet))


def development_inputs(prepared, prepared_sha256):
    """Use the original validated development graph rather than re-exporting it."""
    from pack_new import _development_inputs

    prepared = Path(prepared)
    original = prepared.parent
    _need(type(prepared_sha256) is str and re.fullmatch('[a-f0-9]{64}', prepared_sha256)
          and original.name == 'development' and original.parent.name == 'freeze'
          and prepared.name == prepared_sha256 + '.json'
          and prepared == prepared.resolve(), 'development_request_pin')
    request, files, evaluated, _ = _development_inputs(original.parent.parent, prepared_sha256)
    return request, files, evaluated


def check_paper_opening(public_config, scope):
    expected = _paper_minimum_opening(scope.get('entry_sizing'), scope.get('simulation_wallet'))
    actual = {k: public_config[k] for k in ('entry_sizing', 'simulation_wallet') if k in public_config}
    _need(actual == expected, 'paper_opening_config_changed')


def _forecast_public(kw, manifest, payload, member, paper_engine, pairs):
    cfg = json.loads(payload['config_fragment.json'])
    _need(cfg == dict(pairs=pairs, timeframe='1m', trading_mode='futures', margin_mode='isolated',
                      leverage_max='EXCHANGE') and json.loads(payload['params.json']) == {}, 'pair_or_config')
    metadata = kw['outbox_metadata']
    deploy_ref = metadata['deployment_ref']
    logical = Path(deploy_ref['path'])
    _need(logical.name == 'deployment.json' and not logical.is_absolute() and '..' not in logical.parts
          and logical.parent == Path('freeze/forward')/(metadata['origin_trial_record_id']+'-'+metadata['checkpoint_id'])
          and kw['package_id'] == kw['producer_id']+'-forward-'+metadata['checkpoint_id'][:32], 'deployment_ref')

    def referenced(ref):
        path = Path(ref['path'])
        _need(path.parent == logical.parent, 'reference_parent')
        data = member(path.name)
        _need(core.digest(data) == ref['sha256'], 'reference_hash')
        return data

    deploy = json.loads(referenced(deploy_ref))
    # A newer paper engine can still observe a legacy package without giving it new signing eligibility.
    target_engine = deploy['freqtrade_version']
    _need(deploy['checkpoint_id'] == metadata['checkpoint_id'] and deploy['not_after'] == kw['not_after']
          and target_engine in (LOCAL_ENGINE['version'], paper_engine)
          and deploy['strategy_class'] == manifest['strategy_class'], 'deployment')
    if paper_engine != LOCAL_ENGINE['version']:
        _need(json.loads(payload['evidence.json'])['freqtrade_version'] == target_engine,
              'deployment_paper_evidence_engine')
    chosen = deploy['model_selection']['models']
    _need(set(chosen) == set(pairs) == set(deploy['model_valid_until']), 'model_pairs')
    models = {}
    for pair, selection in chosen.items():
        model = json.loads(referenced(deploy['original_refs'][selection['export_path']]))
        config = json.loads(referenced(deploy['original_refs'][selection['configuration_path']]))
        _need(model['configuration_sha256'] == research.digest(config) and model['pair'] == pair
              and selection['model_version'] == model['model_version'], 'model_source')
        models[pair] = model

    fees = deploy['execution_commission']
    fee_raw = referenced(fees['source_ref'])
    rates, observed = research._commission_rates(fee_raw)
    costs = fees['observations']
    current_policy = deploy.get('execution_commission_read')
    if current_policy is not None:
        from executor.current_commission import read_policy
        policy = read_policy(current_policy, producer=kw['producer_id'], pairs=pairs)
        research.execution_commission_projection(fee_raw, costs, producer=policy['producer_id'],
            account_scope=policy['account_scope'], reader_source_commit=policy['reader_source_commit'], at=fees['prepared_at'])
        _need(policy['model_valid_until'] == deploy['model_valid_until'], 'commission_model_deadline')
    evidence = json.loads(payload['evidence.json'])
    _need(set(costs) == set(pairs) and evidence['execution_fee_basis'] == core.digest(fee_raw)
          and evidence.get('execution_commission_read') == current_policy,
          'commission_source')
    for pair in pairs:
        cost = costs[pair]['60']
        _need(cost['complete'] is True and cost['source_ref'].rsplit('#', 1)[-1] == core.digest(fee_raw)
              and _time(cost['observed_at']) == observed[pair] and
              all(Decimal(str(cost[side][key])) == Decimal(str(rates[pair]))
                  for side in ('long','short') for key in ('entry_fee_rate','exit_fee_rate')), 'commission_projection')
        if current_policy is None:
            _window(cost['observed_at'], cost['valid_until'])
    # The renderer uses repr for these two mappings. Preserve the original
    # insertion order after verifying their values against the canonical deployment.
    _need(len(payload['strategy.py']) <= 1_000_000, 'strategy_size')
    pins = {n.targets[0].id:ast.literal_eval(n.value) for n in ast.parse(payload['strategy.py']).body
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
            and n.targets[0].id in {'MODEL_VALID_UNTIL','EXECUTION_COMMISSION_READ'}}
    _need(pins['MODEL_VALID_UNTIL'] == deploy['model_valid_until']
          and pins.get('EXECUTION_COMMISSION_READ') == current_policy, 'source_policy')
    source = renderer.render(models, costs, strategy_class=kw['strategy_class'],
                             valid_until=pins['MODEL_VALID_UNTIL'], execution_commission_read=pins.get('EXECUTION_COMMISSION_READ'))
    _need(source.encode() == payload['strategy.py'], 'rendered_source')
    return dict(model_export_sha256={p:models[p]['export_sha256'] for p in pairs},
                  configuration_sha256={p:models[p]['configuration_sha256'] for p in pairs},
                  execution_commission_sha256=core.digest(fee_raw), fee_rates={p:str(rates[p]) for p in pairs},
                  execution_commission_read=current_policy, timeframe='1m')


def _generated_rule_public(prepared, replay, record, manifest, payload, policy, pairs):
    from executor.current_commission import read_policy
    from executor.live_first_entry_v1 import _registered_return_rule
    from producer import generated_return_probe as rule

    kw = record['publish_kwargs']
    meta = kw['outbox_metadata']
    checkpoint = meta['checkpoint_id']
    prefix = 'freeze/forward/return-'+checkpoint+'/'
    _need(re.fullmatch('[0-9a-f]{64}',checkpoint) and set(record) == {'schema_version','publish_kwargs'}
          and kw['package_id'] == manifest['producer_id']+'-forward-'+checkpoint[:32]
          and manifest['strategy_class'] == rule.STRATEGY_CLASS and len(pairs) == 4, 'return_identity')

    def original(ref, name, maximum):
        _need(ref['path'] == prefix+name, 'return_member_path')
        raw = _raw(prepared.parent/name, maximum)
        _need(core.digest(raw) == ref['sha256'] and len(raw) == ref['bytes'], 'return_member_changed')
        return raw

    deploy = json.loads(original(meta['deployment_ref'],'deployment.json',524288))
    prereg = original(deploy['prereg_ref'],'prereg.json',50000)
    plan = original(deploy['registered_probe_plan_ref'],'probe-plan.json',50000)
    refs = deploy['generated_return_replay_ref']
    bundle = _raw(replay,1000000)
    replay_pin = core.digest(bundle)
    _need(refs == dict(path='freeze/forward/generated_return_inputs/'+replay_pin+'.json',
                       sha256=replay_pin,bytes=len(bundle)), 'return_replay_changed')
    sealed = json.loads(bundle)
    _need(sealed['registration'].encode() == prereg, 'return_registration_changed')
    row = json.loads(prereg)
    trial = row['result']
    scope = trial['execution_cost_sampling']
    evidence = json.loads(payload['evidence.json'])
    source_refs = {k:meta['source_refs'][k] for k in ('strategy.py','config_fragment.json','params.json')}
    _need(deploy['source_refs'] == evidence['forward_refs']['source_refs'] == source_refs
          and evidence['forward_refs']['deployment_ref'] == meta['deployment_ref']
          and deploy['timeframe'] == evidence['timeframe'] == meta['timeframe'] == '1h', 'return_source_binding')
    _need(deploy['freqtrade_version'] == evidence['freqtrade_version'] == rule.registered_probe_engine(trial) == '2026.11'
          and deploy['checkpoint_id'] == checkpoint and deploy['not_after'] == kw['not_after']
          and deploy['strategy_class'] == rule.STRATEGY_CLASS and deploy['producer_id'] == manifest['producer_id']
          and deploy['origin_trial_record_id'] == meta['origin_trial_record_id'] == evidence['origin_trial_record_id'] == row['record_id']
          and deploy['experiment_id'] == evidence['experiment_id'] == row['experiment_id']
          and evidence['qualification'] == scope['purpose'] and evidence['formal_qualification'] == 'NOT_GRANTED'
          and evidence['generated_return_replay_ref'] == refs and meta['prereg_ref'] == deploy['prereg_ref']
          and _time(trial['at']) < _time(scope['start']), 'return_registration_binding')
    rendered = rule.render(prereg, {k:v.encode() for k,v in sealed['originals'].items()},
                           expected_prereg_sha256=core.digest(prereg), authorization_source=scope['authorization_source'])
    _need(payload['strategy.py'] == rendered.encode() and len(payload['strategy.py']) <= 1_000_000, 'return_rendered_source')
    _need(json.loads(payload['params.json']) == {} and json.loads(payload['config_fragment.json']) ==
          dict(pairs=pairs,timeframe='1h',trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE'),
          'return_config')
    fees = read_policy(evidence['execution_commission_read'],producer=manifest['producer_id'],pairs=pairs)
    expected = rule.registered_fee_policy(plan,core.digest(plan),prereg,
        {k:core.digest(payload[k]) for k in FILES if k != 'evidence.json'},
        {k:fees[k] for k in ('account_scope','reader_source_commit')},manifest['producer_id'])
    _need(fees == expected == deploy['execution_commission_read'] and
          policy['rule_probe'] == dict(strategy_sha256=core.digest(payload['strategy.py']),plan_sha256=core.digest(plan)),
          'return_policy_binding')
    parsed_plan = json.loads(plan)
    _need(_time(parsed_plan['start']) <= _time(manifest['generated_at']) < _time(manifest['expires_at'])
          <= _time(parsed_plan['end']), 'return_plan_window')
    rule_fields = _registered_return_rule(payload,rule.STRATEGY_CLASS,parsed_plan,prereg)
    return dict(paper_rule=dict(registered_rule=rule_fields, plan_sha256=core.digest(plan),
                                prereg_sha256=core.digest(prereg), replay_sha256=replay_pin),
                timeframe='1h', execution_commission_read=fees)


def stage(prepared, prepared_sha256, manifest_raw, manifest_sha256, *, pairs, state_root, run_id, account_policy,
          entry_sizing=None, simulation_wallet=None, paper_engine='2026.10', generated_return_replay=None,
          development=False):
    """Consume the exact PREPARED and unsigned bytes chosen externally. No latest lookup."""
    from executor.position_policy import RULE_PROBE, MINIMUM_ENTRY_SIZING, validate_policy
    engine = _engine(paper_engine)
    registered = generated_return_replay is not None
    if development:
        _need(not registered and paper_engine == '2026.11' and entry_sizing == MINIMUM_ENTRY_SIZING
              and type(account_policy) is dict and account_policy.get('algorithm') == 'VOL_STOP_SIGNAL_V1',
              'development_policy')
    elif registered:
        _need(paper_engine == '2026.11' and entry_sizing == MINIMUM_ENTRY_SIZING and isinstance(account_policy,dict)
              and account_policy.get('algorithm') == RULE_PROBE, 'return_policy')
    else:
        _need(type(account_policy) is dict and account_policy.get('algorithm') == 'FORECAST_HORIZON_EXPOSURE_V1'
              and account_policy.get('horizon_minutes') == 60, 'position_policy')
    policy_sha = core.digest(validate_policy(account_policy))
    opening = _paper_minimum_opening(entry_sizing, simulation_wallet)
    prepared, state_root = Path(prepared), Path(state_root)
    _private(state_root)
    _need(not (state_root.is_relative_to(prepared.parent) or prepared.is_relative_to(state_root)),
          'separate_mounts')
    _need(isinstance(run_id, str) and re.fullmatch(r'paper-[A-Za-z0-9_.-]{1,100}', run_id), 'independent_run_id')
    if paper_engine != '2026.10':
        from producer.paper_forward_comparison import PAPER_SHARED_STATE
        _need(not state_root.is_relative_to(PAPER_SHARED_STATE), 'experiment_state_root')
        _need(type(manifest_sha256) is str and re.fullmatch('[0-9a-f]{64}', manifest_sha256)
              and run_id == paper_run_id(manifest_sha256, paper_engine), 'experiment_run_id')
    if development:
        request, files, evaluated = development_inputs(prepared, prepared_sha256)
        if pairs is None:
            pairs = json.loads(files['config_fragment.json'])['pairs']
    _need(type(pairs) in (list, tuple)
          and (len(pairs) > 1 if development else len(pairs) == (4 if registered else 2))
          and len(set(pairs)) == len(pairs)
          and all(re.fullmatch(r'[A-Z0-9]+/USDT:USDT', p) for p in pairs),
          'development_pairs' if development else 'return_pairs' if registered else 'two_pairs')
    pairs = list(pairs)
    if development:
        kw = dict(producer_id='research-01', package_version='development-'+prepared_sha256,
                  strategy_class=request['strategy_class'], not_after=request['not_after'])
    else:
        raw = _raw(prepared)
        _need(prepared.name == 'PREPARED.json' and core.digest(raw) == prepared_sha256, 'prepared_pin')
        record = json.loads(raw)
        _need(record.pop('body_sha256') == core.digest(record) and record['schema_version'] == 1, 'prepared_body')
        kw = record['publish_kwargs']
    _need(type(manifest_raw) is bytes and 0 < len(manifest_raw) <= 32000, 'manifest_size')
    manifest = json.loads(manifest_raw)
    _need(core.canonical(manifest) == manifest_raw and core.digest(manifest_raw) == manifest_sha256
          and set(manifest) == {'schema_version','producer_id','package_version','test','strategy_class',
                                'generated_at','expires_at','files'}
          and manifest['test'] is True and manifest['schema_version'] == 1
          and all(kw[k] == manifest[k] for k in ('producer_id','package_version','strategy_class'))
          and set(manifest['files']) == set(FILES) and _time(manifest['expires_at']) <= _time(kw['not_after']),
          'unsigned_manifest')
    _window(manifest['generated_at'], manifest['expires_at'])
    if development:
        _need(evaluated.replace(microsecond=0) <= _time(manifest['generated_at']), 'development_package_clock')

    source_is_readonly = bool(os.statvfs(prepared).f_flag & os.ST_RDONLY)

    def member(name):
        _need(Path(name).name == name, 'frozen_member')
        if development:
            data = files[name]
            _need({'bytes':len(data), 'sha256':core.digest(data)} == manifest['files'][name], 'manifest_file')
            return data
        original = prepared.parent/name
        _need(not source_is_readonly or os.statvfs(original).f_flag & os.ST_RDONLY, 'readonly_member_mount')
        data = _raw(original, 1000000 if name == 'strategy.py' else 524288)
        pin = {'bytes':len(data), 'sha256':core.digest(data)}
        if registered:
            ref = kw['outbox_metadata']['source_refs'][name]
            prefix = 'freeze/forward/return-'+kw['outbox_metadata']['checkpoint_id']+'/'
            _need(ref == dict(pin,path=prefix+name), 'return_file')
        else:
            _need(record['files'][name] == pin, 'prepared_file')
        if name in FILES:
            _need(pin == manifest['files'][name], 'manifest_file')
        return data

    payload = {name:member(name) for name in FILES}
    public = dict(dry_run=True, pairs=pairs, engine=paper_engine, package_sha256=manifest_sha256,
                  position_policy_sha256=policy_sha,
                  strategy_class=kw['strategy_class'], strategy_sha256=core.digest(payload['strategy.py']),
                  trading_mode='futures', margin_mode='isolated')
    if development:
        cfg = json.loads(payload['config_fragment.json'])
        _need(cfg == dict(pairs=pairs, timeframe='1h', trading_mode='futures', margin_mode='isolated',
                          leverage_max='EXCHANGE') and json.loads(payload['params.json']) == {},
              'development_pair_or_config')
        public.update(paper_development_request=prepared_sha256, timeframe=cfg['timeframe'],
                      execution_commission_read=None)
    elif registered:
        public.update(_generated_rule_public(prepared,generated_return_replay,record,manifest,payload,account_policy,pairs))
    else:
        public.update(_forecast_public(kw,manifest,payload,member,paper_engine,pairs))
    input_dir = state_root/manifest_sha256/'input'
    folder = input_dir/'strategies'
    _need(folder.resolve() == folder, 'input_directory')
    public.update(opening)
    receipt = dict(state='STAGED_UNSIGNED', run_id=run_id, package_sha256=manifest_sha256,
                   prepared_sha256=prepared_sha256, public_config_sha256=core.digest(public), input_dir=str(input_dir),
                   strategy_class=kw['strategy_class'], pairs=pairs, generated_at=manifest['generated_at'],
                   expires_at=manifest['expires_at'], registered_image=engine['image'])
    for name, data in payload.items():
        core.exclusive((folder if name == 'strategy.py' else input_dir)/name, data)
    core.exclusive(input_dir/'unsigned.json', manifest_raw)
    core.exclusive(input_dir/'public_config.json', core.canonical(public))
    core.exclusive(input_dir/'staged.json', core.canonical(receipt))
    return receipt


def read_stage(state_root, *, run_id, package_sha256, prepared_sha256, public_config_sha256=None,
               allow_expired=False):
    """Reader for the private stage original. Never convert this state to a running arm."""
    _need(re.fullmatch('[a-f0-9]{64}', package_sha256) is not None, 'manifest_digest')
    root = Path(state_root)
    _need(root.is_absolute() and root == root.resolve() and root.is_dir() and not root.stat().st_mode & 0o022,
          'private_source_root')
    folder = root/package_sha256/'input'
    record = json.loads(_raw(folder/'staged.json'))
    _need((record['state'],record['run_id'],record['package_sha256'],record['prepared_sha256'],record['input_dir'])
          == ('STAGED_UNSIGNED',run_id,package_sha256,prepared_sha256,str(folder)), 'stage_identity')
    raw = _raw(folder/'unsigned.json')
    manifest = json.loads(raw)
    public = _raw(folder/'public_config.json')
    _need(public_config_sha256 is None or core.digest(public) == public_config_sha256, 'public_config_pin')
    config = json.loads(public)
    version = config.get('engine')
    engine = MINI_PAPER_ENGINES.get(version) if type(version) is str else None
    _need(engine is not None and record.get('registered_image') == engine['image']
          and config.get('dry_run') is True, 'stage_engine')
    if version != '2026.10':
        _need(run_id == paper_run_id(package_sha256, version), 'experiment_run_id')
    _need(config['package_sha256'] == package_sha256 and config['strategy_sha256'] == manifest['files']['strategy.py']['sha256']
          and config['pairs'] == record['pairs'] == json.loads(_raw(folder/'config_fragment.json'))['pairs'], 'public_config')
    _need(core.digest(raw) == package_sha256 and core.digest(public) == record['public_config_sha256']
          and record['expires_at'] == manifest['expires_at'] and record['generated_at'] == manifest['generated_at']
          and record['strategy_class'] == manifest['strategy_class'], 'stage_source')
    if 'paper_development_request' in config:
        _need(config['paper_development_request'] == prepared_sha256
              and manifest['package_version'] == 'development-'+prepared_sha256
              and config['engine'] == '2026.11', 'stage_development_request')
    if allow_expired:
        _need(_time(record['generated_at']) <= datetime.now(timezone.utc), 'expired_or_future')
    else:
        _window(record['generated_at'], record['expires_at'])
    for name in FILES:
        data = _raw((folder/'strategies' if name == 'strategy.py' else folder)/name,
                    1000000 if name == 'strategy.py' else 524288)
        _need(manifest['files'][name] == {'bytes':len(data), 'sha256':core.digest(data)}, 'stage_file')
    return record


def _check_stage(receipt):
    folder = Path(receipt['input_dir'])
    current = read_stage(folder.parent.parent, run_id=receipt['run_id'], package_sha256=receipt['package_sha256'],
                         prepared_sha256=receipt['prepared_sha256'])
    _need(receipt == current, 'stage_changed')
    return folder, json.loads(_raw(folder/'public_config.json'))


def load_staged(receipt):
    from freqtrade.enums import RunMode, TradingMode
    from freqtrade.resolvers import StrategyResolver
    from executor.freqtrade_bootstrap import loaded_strategy_source
    folder, public = _check_stage(receipt)
    _engine(public['engine'])
    # The SDK scans/imports strategy modules before checking their class names.
    _need(set((folder/'strategies').iterdir()) == {folder/'strategies/strategy.py'}
          and not (folder/'unused-user-data').exists(), 'unexpected_strategy_module')
    strategy = StrategyResolver.load_strategy(dict(strategy=receipt['strategy_class'], strategy_path=str(folder/'strategies'),
        user_data_dir=folder/'unused-user-data', dry_run=True, runmode=RunMode.DRY_RUN,
        stake_currency='USDT', stake_amount='unlimited', timeframe=public['timeframe'], trading_mode=TradingMode.FUTURES,
        **({'exchange':{'pair_whitelist':public['pairs']}} if 'paper_development_request' in public else {})))
    loaded_strategy_source(public, strategy, input_root=folder)
    _need(strategy.timeframe == public['timeframe'], 'loaded_timeframe')
    if 'paper_rule' in public:
        _need(sorted(strategy._pairs) == public['paper_rule']['registered_rule']['pairs'], 'loaded_rule_pairs')
    elif 'paper_development_request' not in public:
        _need({p:m['export_sha256'] for p,m in strategy.model_exports.items()} == public['model_export_sha256'], 'loaded_exports')
    core.exclusive(folder/'loaded.json', core.canonical(_loaded_fields(receipt, public)))
    return strategy


def _loaded_fields(receipt, public):
    if 'paper_development_request' in public:
        source = {'paper_development_request':public['paper_development_request']}
    elif 'paper_rule' in public:
        source = {'paper_rule':public['paper_rule']}
    else:
        source = {'model_export_sha256':public['model_export_sha256']}
    return dict(state='RESOLVER_LOADED', run_id=receipt['run_id'], package_sha256=receipt['package_sha256'],
                    prepared_sha256=receipt['prepared_sha256'], public_config_sha256=receipt['public_config_sha256'],
                    expires_at=receipt['expires_at'], strategy_sha256=public['strategy_sha256'],
                    engine=public['engine'], **source)


def read_loaded(state_root, *, run_id, package_sha256, prepared_sha256, public_config_sha256):
    """Verify the point-in-time resolver receipt against the selector's exact pins."""
    stage_receipt = read_stage(state_root, run_id=run_id, package_sha256=package_sha256,
                               prepared_sha256=prepared_sha256, public_config_sha256=public_config_sha256)
    folder = Path(stage_receipt['input_dir'])
    public = json.loads(_raw(folder/'public_config.json'))
    loaded = _raw(folder/'loaded.json')
    _need(loaded == core.canonical(_loaded_fields(stage_receipt, public)), 'loaded_receipt')
    return json.loads(loaded)


def config_for_worker(receipt, *, account_policy, simulation_wallet, paper_commission=None):
    """Prepare native TEST config from an externally registered policy and paper seed."""
    from executor.freqtrade_consumer import config_for
    folder, public = _check_stage(receipt)
    _need(core.digest(account_policy) == public.get('position_policy_sha256'), 'worker_position_policy')
    state = folder.parent/'state'
    development = 'paper_development_request' in public
    if development:
        _need(account_policy['algorithm'] == 'VOL_STOP_SIGNAL_V1' and paper_commission is None,
              'worker_development_policy_or_fee')
        check_paper_opening(public, _paper_minimum_opening(public['entry_sizing'], simulation_wallet))
    if paper_commission is not None:
        from producer.nr_paper_fees import check_spec
        check_spec(paper_commission, public, folder.parent.parent)
    from executor.position_policy import RULE_PROBE
    if 'paper_rule' in public:
        _need(account_policy['algorithm'] == RULE_PROBE and paper_commission is not None, 'worker_rule_policy_or_fee')
    elif not development:
        _need(account_policy['algorithm'] == 'FORECAST_HORIZON_EXPOSURE_V1' and account_policy['horizon_minutes'] == 60
              and (paper_commission is not None or len(set(public['fee_rates'].values())) == 1), 'worker_policy_or_fee')
    _need(state.resolve() == state, 'worker_state_path')
    seed = Decimal(str(simulation_wallet))
    _need(seed.is_finite() and seed > 0, 'simulation_wallet')
    cfg = config_for(json.loads(_raw(folder/'config_fragment.json')), account_policy=account_policy, simulation_wallet=seed)
    cfg.update(strategy=public['strategy_class'], strategy_path=str(folder/'strategies'),
               user_data_dir=str(state/'user_data'), db_url='sqlite:///'+str(state/'trades.dryrun.sqlite'),
               # The ordinary worker must reach its guarded process callback.
               # EntryGuard keeps entries closed until Root's observation.
               initial_state='running')
    if paper_commission is None and not development:
        cfg['fee'] = float(public['fee_rates'][public['pairs'][0]])
    cfg['exchange']['enable_ws'] = False
    cfg['order_types']['emergency_exit'] = 'market'  # Official 2026.10 resolved default.
    core.exclusive(state/'nr_worker_config.json', core.canonical(cfg))
    return cfg


def _checked_worker_config(bot, receipt, scope, commission):
    from executor.position_policy import policy_for

    expected = config_for_worker(receipt, account_policy=policy_for(scope),
                                 simulation_wallet=scope['simulation_wallet'], paper_commission=commission)
    for key in ('db_url','timeframe','trading_mode','margin_mode','stake_currency','stake_amount','dry_run_wallet',
                'tradable_balance_ratio','amount_reserve_percent','liquidation_buffer','position_adjustment_enable'):
        _need(bot.config.get(key) == expected[key], 'worker_config_' + key)
    _need('available_capital' not in bot.config and bot.config['max_open_trades'] in (-1, float('inf'))
          and Path(bot.config['user_data_dir']) == Path(expected['user_data_dir']), 'worker_capital_or_data')
    _need(bot.config['order_types'] == expected['order_types'], 'worker_order_types')
    return expected


def _development_plan(bot, binding, receipt, folder, public, pair, rate, side):
    from datetime import timedelta
    from executor.account_native_client import check_entry_control, native_paper_engine, read_fixed
    from executor.freqtrade_bootstrap import process_start_ticks
    from executor.freqtrade_supervisor import collect_native
    from executor.position_policy import native_plan, policy_for
    from freqtrade.exchange import timeframe_to_seconds
    from freqtrade.persistence import Trade

    scope = binding['account_gate_scope']
    policy = policy_for(scope)
    check_paper_opening(public, scope)
    _need(binding == read_fixed(folder/'binding.json', 0, limit=32000)
          and binding['paper_stage_sha256'] == core.digest(receipt)
          and binding['paper_development_request'] == public['paper_development_request'] == receipt['prepared_sha256']
          and binding['mode'] == 'DRYRUN' and scope['environment'] == 'TEST'
          and scope['live_enabled'] is False and scope['legacy_run_ids'] == []
          and native_paper_engine(binding)['freqtrade_version'] == public['engine']
          and policy['algorithm'] == 'VOL_STOP_SIGNAL_V1'
          and not any(binding.get(key) for key in ('paper_commission','execution_commission_read'))
          and bot.config.get('fee') is None and getattr(bot, '_qf_paper_fees', None) is None
          and bot.strategy.timeframe == bot.config['timeframe'] == public['timeframe']
          and core.digest(policy) == public['position_policy_sha256'], 'development_plan_binding')
    expected = _checked_worker_config(bot, receipt, scope, None)
    control = read_fixed(folder.parent/'control/entry_gate.json', 0, limit=50000)
    clock = datetime.now(timezone.utc)
    check_entry_control(binding, control, now=clock)
    account = control['account_gate']
    _need(control['paper_process'] == dict(pid=os.getpid(), start_ticks=process_start_ticks())
          and control['reconciliation'] == 'PASS' and control['new_entries_allowed'] is True
          and account['scope'] == core.canonical([scope[k] for k in ('environment','exchange','account_id')]).decode()
          and account['scope_run_ids'] == [binding['run_id']] and account['live_enabled'] is False
          and account['drawdown_halt'] is False and 0 <= (clock - _time(account['observed_at'])).total_seconds() <= 20,
          'development_account_observation')
    state = folder.parent/'state'
    session = Trade.session()
    _need(Trade.use_db and not (session.new or session.dirty or session.deleted), 'development_committed_book')
    snapshot = collect_native(state, binding)
    _need(snapshot['snapshot_sha256'] == control['snapshot_sha256'], 'development_book_changed')
    _need(not any(o['status'] == 'open' and o['signal_at'] == 'UNKNOWN' for o in snapshot['events']),
          'development_unknown_order')
    _need(not any(t['is_open'] and t['pair'] == pair for t in snapshot['trades']), 'development_pair_owned')
    opportunities, flags, close_times = {}, {}, set()
    for symbol in public['pairs']:
        frame, _ = bot.dataprovider.get_analyzed_dataframe(symbol, public['timeframe'])
        _need(frame is not None and len(frame) >= 3, 'development_peer_missing')
        row = frame.iloc[-1]
        closed = row['date'].to_pydatetime() + timedelta(seconds=timeframe_to_seconds(public['timeframe']))
        close_times.add(closed)
        direction = [int(row.get('enter_long') == 1), int(row.get('enter_short') == 1)]
        _need(direction != [1,1], 'development_peer_ambiguous')
        if symbol == pair:
            _need(direction == ([1,0] if side == 'long' else [0,1]) and row.get('exit_'+side) != 1,
                  'development_selected_signal')
        flags[symbol] = direction
        tail = frame['close'].tail(max(2, bot.strategy.startup_candle_count)+1)
        opportunities[symbol] = dict(candle_closed_at=closed.isoformat(), close_sha256=core.digest(tail.astype(str).tolist()))
    _need(len(close_times) == 1 and 0 <= (clock - next(iter(close_times))).total_seconds() < policy['signal_ttl_seconds'],
          'development_signal_window')
    with session.no_autoflush:
        bot.wallets.update(require_update=True)
        spendable = str(bot.wallets.get_available_stake_amount())
        order, position = native_plan(bot, binding, control, pair, rate, side, bot.strategy.order_types['entry'])
    finished = datetime.now(timezone.utc)
    check_entry_control(binding, control, now=finished)
    position.update(paper_portfolio_control_sha256=core.digest(control), paper_planned_at=finished.isoformat())
    portfolio = dict(control=control, sdk_available_stake=spendable, native_snapshot_sha256=snapshot['snapshot_sha256'])
    plan = dict(state='PLANNED', run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                prepared_sha256=receipt['prepared_sha256'], public_config_sha256=receipt['public_config_sha256'],
                worker_config_sha256=core.digest(expected), account_source_sha256=account['source_sha256'],
                pair=pair, side=side, opportunities=opportunities, opportunity_flags=flags, order_plan=order,
                position_plan=position, portfolio_before_entry=portfolio)
    core.exclusive(state/'paper_entry_plans'/(core.digest(plan)+'.json'), core.canonical(plan))
    return order, position


def plan_before_entry(bot, binding, stage_receipt, pair, rate, side):
    """Persist the native plan and its prior wallet from the same registered paper worker."""
    from executor.freqtrade_bootstrap import loaded_strategy_source
    from executor.position_policy import LiquidationStopRefusal, native_plan, policy_for
    from freqtrade.freqtradebot import FreqtradeBot
    from producer.paper_account_snapshot import flat_wallet_before_entry
    folder, public = _check_stage(stage_receipt)
    _need(type(bot) is FreqtradeBot and pair in public['pairs'] and side in ('long','short')
          and bot.config['dry_run'] is True and bot.config['exchange']['pair_whitelist'] == public['pairs']
          and bot.config['exchange']['name'] == 'binance' and bot.wallets._config is bot.config,
          'registered_paper_worker')
    loaded_strategy_source(public, bot.strategy, input_root=folder)
    _need(not any(bot.config['exchange'].get(field) for field in
                  ('key', 'secret', 'password', 'uid', 'apiKey', 'privateKey', 'walletAddress')), 'keyless_worker')
    if 'paper_development_request' in public:
        return _development_plan(bot, binding, stage_receipt, folder, public, pair, rate, side)
    fees = getattr(bot, '_qf_paper_fees', None)
    dynamic_fees = binding.get('paper_commission') is not None
    if dynamic_fees:
        from producer.nr_paper_fees import PaperFees, _now, _rates, _source_path, decision_rows
        _need(type(fees) is PaperFees and fees.binding == binding and fees.policy == public['execution_commission_read']
              and bot.config.get('fee') is None, 'paper_fee_worker')
        raw_fees = fees.current()
        fee_sha = core.digest(raw_fees)
        quote, roles = _rates(raw_fees, fees.policy, pair, _now())
        expected_rate = Decimal(quote['fee_rate'])
    else:
        _need(public['execution_commission_read'] is None and fees is None, 'current_commission_bridge_required')
        fee_sha, expected_rate = public['execution_commission_sha256'], Decimal(public['fee_rates'][pair])
    registered = 'paper_rule' in public
    if registered:
        from executor.current_commission import REGISTERED_RULE_FEES
        from producer.nr_paper_fees import registered_rule_contexts

        _need(dynamic_fees and fees.policy['mode'] == REGISTERED_RULE_FEES and fees.policy == binding.get('paper_rule_commission')
              and public['paper_rule'] == binding.get('paper_rule') and bot.strategy.timeframe == bot.config['timeframe'] == '1h',
              'return_plan_binding')
        opportunities, opportunity_flags = registered_rule_contexts(bot,binding,raw_fees,fees.policy,datetime.now(timezone.utc))
    else:
        _need({p:research.digest({k:v for k,v in m.items() if k != 'export_sha256'})
               for p,m in bot.strategy.model_exports.items()} == public['model_export_sha256'], 'loaded_weights')
        _need(bot.strategy.timeframe == '1m' and bot.strategy.trade_horizon == 60
              and bot.config['timeframe'] == '1m', 'loaded_timeframe')
        opportunities, opportunity_flags = {}, {}
        import numpy as np
        for symbol in public['pairs']:
            frame, _ = bot.dataprovider.get_analyzed_dataframe(symbol, '1m')
            _need(frame is not None and not frame.empty, 'same_bar_opportunity')
            row = frame.iloc[-1]
            raw_context = row.get('qf_frozen_signal_context')
            _need(type(raw_context) is str and 0 < len(raw_context.encode()) <= 16000, 'signal_context')
            context = json.loads(raw_context)
            model = bot.strategy.model_exports[symbol]
            features = [float(row[column]) for column in model['features']]
            forecast = research.affine_predict(model, np.asarray([features], dtype='float64'))[0,2]
            _need(context['pair'] == symbol and context['model_version'] == model['model_version']
                  and context['feature_columns'] == model['features'] and context['feature_values'] == features
                  and context['do_predict'] == row['do_predict'] == 1 and context['prediction_column'] == '&-return_60m'
                  and float(context['prediction']) == float(row['&-return_60m'])
                  and abs(float(forecast) - float(context['prediction'])) <= 1e-12
                  and _time(context['candle_open_at']) == row['date']
                  and context['commission_funding_observation']['source_ref'].rsplit('#',1)[-1]
                      == fee_sha, 'frozen_prediction')
            _need(symbol != pair or context['entry_side'] == side, 'selected_side')
            opportunities[symbol] = raw_context
            flags = (row.get('enter_long'), row.get('enter_short'))
            if all(isinstance(v, Integral) for v in flags) and flags in ((0,0),(0,1),(1,0)):
                opportunity_flags[symbol] = list(map(int, flags))
            if not dynamic_fees:
                _need(Decimal(str(bot.config['fee'])) == Decimal(public['fee_rates'][symbol]), 'sdk_commission_rate')
    closed = {_time(json.loads(c)['candle_closed_at']) for c in opportunities.values()}
    _need(len(closed) == 1, 'same_bar_opportunity')
    run_id = stage_receipt['run_id']
    package = stage_receipt['package_sha256']
    check_paper_opening(public, binding['account_gate_scope'])
    policy = policy_for(binding['account_gate_scope'])
    signal_at, = closed
    _need(0 <= (datetime.now(timezone.utc)-signal_at).total_seconds() < policy['signal_ttl_seconds'],
          'signal_ttl')
    _need(core.digest(policy) == public.get('position_policy_sha256'), 'registered_position_policy')
    _need(binding['run_id'] == run_id and binding['package_sha256'] == package and binding['pairs'] == public['pairs']
          and binding['strategy_class'] == public['strategy_class'] and binding['strategy_sha256'] == public['strategy_sha256']
          and binding.get('execution_commission_read') is None
          and (policy['algorithm'] == 'REGISTERED_RETURN_RULE_MINIMUM_V1' if registered else
               policy['algorithm'] == 'FORECAST_HORIZON_EXPOSURE_V1' and policy['horizon_minutes'] == 60),
          'plan_binding')
    account = flat_wallet_before_entry(bot.wallets, registry=folder.parent.parent/'consumer.sqlite3', binding=binding)
    expected = _checked_worker_config(bot, stage_receipt, binding['account_gate_scope'], binding.get('paper_commission'))
    try:
        with fees.use(pair, roles) if dynamic_fees else nullcontext():
            order, position = native_plan(bot, binding, {'account_gate':account}, pair, rate, side,
                                          bot.strategy.order_types['entry'], **({'fee_rate':expected_rate} if registered else {}))
    except LiquidationStopRefusal as exc:
        from producer.paper_forward_comparison import paper_slot_directory

        closed_at = signal_at.isoformat().replace('+00:00', 'Z')
        try:
            original = dict(run_id=run_id, package_sha256=package, public_config_sha256=stage_receipt['public_config_sha256'],
                            pair=pair, side=side, signal_at=closed_at, at=datetime.now(timezone.utc).isoformat(),
                            context_sha256=core.digest(opportunities[pair].encode()), refusal=exc.observation)
            directory = paper_slot_directory(folder.parent/'state/paper_entry_refusals', pair, closed_at)
            raw = core.canonical(original)
            core.exclusive(directory/(core.digest(raw)+'.json'), raw)
        except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
            logging.getLogger(__name__).warning('paper_entry_refusal_evidence_unavailable type=%s', type(error).__name__)
        raise
    if dynamic_fees:
        position['paper_fee_source_sha256'] = fee_sha
        decisions = decision_rows(raw_fees, fees.policy, opportunities, opportunity_flags, **({'binding':binding} if registered else {}))
        _need(all(_time(row['quote']['decided_at']) <= _time(_now()) for row in decisions.values()), 'paper_fee_decision_time')
        position['paper_fee_decisions_sha256'] = core.digest(decisions)
        fees.check_plan_source(position, pair)
        core.exclusive(_source_path(fees.state, fee_sha), raw_fees)
    _need(core.digest(position['policy']) == public['position_policy_sha256'], 'planned_position_policy')
    if registered:
        observations = {symbol:json.loads(context)['observation'] for symbol,context in opportunities.items()}
        _need(position['signal_inputs'] == {p:v for p,v in observations.items() if v is not None}, 'plan_rule_inputs')
    else:
        _need(position['signal_inputs'][pair]['signal_context_sha256'] == core.digest(opportunities[pair].encode()),
              'plan_fee_or_source')
    _need(Decimal(order['fee_rate']) == expected_rate
          and position['source_sha256'] == account['source_sha256'], 'plan_fee_or_source')
    original = dict(state='PLANNED', run_id=run_id, package_sha256=package, prepared_sha256=stage_receipt['prepared_sha256'],
                    public_config_sha256=stage_receipt['public_config_sha256'], worker_config_sha256=core.digest(expected),
                    account_source_sha256=account['source_sha256'],
                    pair=pair, side=side, opportunities=opportunities, opportunity_flags=opportunity_flags,
                    order_plan=order, position_plan=position)
    core.exclusive(folder.parent/'state/paper_entry_plans'/(core.digest(original)+'.json'), core.canonical(original))
    return order, position


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--prepared', required=True, type=Path)
    cli.add_argument('--prepared-sha256', required=True)
    cli.add_argument('--request', required=True, type=Path, help='pack_new unsigned_manifest sidecar on its read-only mount')
    cli.add_argument('--manifest-sha256', required=True)
    cli.add_argument('--pair', required=True, action='append')
    cli.add_argument('--account-policy', required=True, type=Path, help='externally registered TEST position policy JSON')
    cli.add_argument('--state-root', required=True, type=Path)
    cli.add_argument('--run-id', required=True)
    cli.add_argument('--paper-engine', choices=tuple(MINI_PAPER_ENGINES), default='2026.10')
    args = cli.parse_args()
    for source in (args.prepared, args.request, args.account_policy, Path(__file__)):
        _need(source.resolve() == source and os.statvfs(source).f_flag & os.ST_RDONLY, 'readonly_input_mount')
    _need(not os.statvfs(args.state_root).f_flag & os.ST_RDONLY, 'writable_private_mount')
    pending = json.loads(_raw(args.request))
    _need(set(pending) == {'unsigned_manifest','shadow_arm'} and pending['shadow_arm'] is None, 'unsigned_request')
    receipt = stage(args.prepared, args.prepared_sha256, core.canonical(pending['unsigned_manifest']), args.manifest_sha256,
                    pairs=args.pair, state_root=args.state_root, run_id=args.run_id,
                    account_policy=json.loads(_raw(args.account_policy, 8192)), paper_engine=args.paper_engine)
    load_staged(receipt)
    print(_raw(Path(receipt['input_dir'])/'loaded.json').decode(), flush=True)


if __name__ == '__main__':
    main()
