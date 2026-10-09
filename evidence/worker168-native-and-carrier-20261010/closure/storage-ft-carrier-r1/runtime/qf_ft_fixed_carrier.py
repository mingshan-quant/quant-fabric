"""One original DIO STARTED reservation -> one offline FT child. Not admission."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import re

from qf_d_storage.checkpoint import plain, decode
import qf_ft_fixed_export as export

LIMIT = 128 * 1024
CONFIG_LIMIT = 64 * 1024
EXPORT_SHA = '778b2b7302b76d53fdf12e8fd848ad51dd75c59fc61a0c8f8e75d24e71424759'
METADATA_SHA = 'ff1e0e382af0d427c1e5e533edf853ce9d40bfecf46520291f664aeb2a08aff2'
LOGGER_SHA = '39c5ff64674ee14f6ae15be83c91707b88e72309377614b9bdfadd2807e334c5'
FIELD = 'fixed_export_carrier_v1'
CODE_NAMES = ('qf_ft_fixed_carrier.py', 'qf_ft_fixed_export.py',
              'qf_freqtrade_offline_launcher.py', 'qf_freqtrade_offline_metadata.py')
META_KEYS = ('BUNDLE', 'BUNDLE_SHA256', 'CONTRACT_SHA256', 'CONTRACT_HASH_ALGORITHM',
             'REQUIRED_SYMBOLS', 'AUDIT_PATH')
META_PREFIX = 'QF_FREQTRADE_OFFLINE_METADATA_'
CONFIG_KEYS = frozenset(('max_open_trades stake_currency stake_amount dry_run_wallet '
    'tradable_balance_ratio fiat_display_currency dry_run dataformat_ohlcv dataformat_trades '
    'cancel_open_orders_on_exit trading_mode exchange pairlists api_server bot_name '
    'initial_state internals margin_mode entry_pricing exit_pricing order_types '
    'order_time_in_force unfilledtimeout telegram').split())


def need(ok, code):
    if not ok:
        raise ValueError(code)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canon(value):
    return export.encoded(value)


def checked(path):
    path = Path(path)
    need(path.is_absolute() and '..' not in path.parts, 'carrier_absolute_owned_path_required')
    plain(path)
    return path


def read(path, limit):
    path = checked(path)
    before = path.stat()
    need(path.is_file() and before.st_size <= limit, 'carrier_file_bound')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        need((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), 'carrier_file_changed')
        raw = stream.read(limit + 1)
    after = path.stat()
    plain(path)
    need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
         (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
         and len(raw) == before.st_size, 'carrier_file_changed')
    return raw


def in_root(path, root):
    path, root = checked(path), checked(root)
    need(path == root or root in path.parents, 'carrier_owned_path_escape')
    return path


def no_env_override(env):
    need(not any(key.upper().startswith('FREQTRADE__') for key in env), 'carrier_config_env_override')
    need(not any(env.get(key) for key in ('PYTHONPATH', 'PYTHONHOME')), 'carrier_python_env_override')


def config_check(raw):
    cfg = decode(raw)
    need(isinstance(cfg, dict) and set(cfg) <= CONFIG_KEYS, 'carrier_config_extra_or_writer_key')
    need(cfg.get('dry_run') is True and cfg.get('max_open_trades') == 1
         and cfg.get('trading_mode') == 'futures' and cfg.get('margin_mode') == 'isolated'
         and cfg.get('dataformat_ohlcv') == 'json' and cfg.get('dataformat_trades') == 'json',
         'carrier_config_fixed_scope')
    ex = cfg.get('exchange', {})
    need(set(ex) == {'name', 'key', 'secret', 'ccxt_config', 'ccxt_async_config',
                    'pair_whitelist', 'pair_blacklist'}
         and ex['name'] == 'binanceusdm' and ex['key'] == ex['secret'] == ''
         and ex['ccxt_config'] == ex['ccxt_async_config'] == {}
         and ex['pair_whitelist'] == ['BTC/USDT:USDT'] and ex['pair_blacklist'] == [],
         'carrier_config_exchange_override')
    need(cfg.get('pairlists') == [{'method': 'StaticPairList'}]
         and cfg.get('api_server', {}).get('enabled') is False
         and cfg.get('telegram', {}).get('enabled') is False, 'carrier_config_service_scope')
    return cfg


def live(io, task_id):
    need(io is not None and io.active and io._task and
         io._task['task_id'] == io.active['task_id'] == task_id, 'carrier_D_execution_not_started')
    recovery = io.checkpoint.recovery()
    need(recovery['pending'] is None, 'carrier_pending_reconciliation_required')
    state, head = io.checkpoint.load()
    record = state['reservations'].get(task_id)
    task = io._task
    intent = {'task_type': str(task['task_type']).lower().replace('-', '_'), 'params': task['params']}
    need(record is not None and record['status'] == 'STARTED'
         and record['request']['task_id'] == task_id
         and record['request']['input_sha256'] == digest(canon(intent))
         and record['claim_id'] == task['claim_id']
         and record['generation'] == task['worker_generation'], 'carrier_original_reservation_changed')
    need(io.active['paths'] == io.paths(task_id, record['request']['input_sha256']),
         'carrier_active_root_changed')
    return state, head, record


def precheck(worker, task_id):
    """Before original materialization/list-strategies; does not reserve or admit."""
    io = getattr(worker, '_research_d_io', None)
    need(io is not None, 'carrier_original_DIO_required')
    with io._guard():
        _, _, record = live(io, task_id)
        need(FIELD not in record, 'carrier_original_checkpoint_no_replay')
        no_env_override(os.environ)
        p = io._task['params']
        need(p.get('strategy_class') == p.get('strategy') == export.STRATEGY_NAME
             and p.get('strategy_file_name') == export.STRATEGY_NAME + '.py'
             and p.get('strategy_file_sha256') == p.get('strategy_artifact_sha256') == export.STRATEGY_SHA
             and digest(p.get('strategy_file_content', '').encode('utf-8')) == export.STRATEGY_SHA,
             'carrier_precheck_selected_strategy_required')
        # Original list-strategies precedes the full carrier. Do not let it discover other code.
        for directory in (Path(__file__).resolve().parent / 'strategies_to_deploy',
                          io.active_path('userdir') / 'strategies'):
            plain(directory)
            if directory.exists():
                with os.scandir(directory) as entries:
                    for index, entry in enumerate(entries):
                        need(index < 2 and entry.name == export.STRATEGY_NAME + '.py'
                             and not entry.is_symlink() and entry.is_file(follow_symlinks=False),
                             'carrier_unselected_strategy_directory_member')
                        need(digest(read(Path(entry.path), export.STRATEGY_BYTES)) == export.STRATEGY_SHA,
                             'carrier_precheck_strategy_changed')
        for root in (io.active_path('task'), io.active_path('userdir')):
            need(not os.path.lexists(root / 'config.json'), 'carrier_implicit_config_forbidden')
        cfg = io.active_path('userdir') / 'config_quant_fabric_public.json'
        if os.path.lexists(cfg):
            config_check(read(cfg, CONFIG_LIMIT))


def argument_check(args, task, paths):
    p = task['params']
    expected = ['backtesting', '--config', paths['config'], '--userdir', paths['userdir'],
        '--datadir', paths['data'], '--strategy', export.STRATEGY_NAME,
        '--strategy-path', paths['strategies'], '--timeframe', '1h',
        '--timerange', '20250601-20260712', '--export', 'trades',
        '--backtest-directory', paths['run'], '--export-filename',
        'backtest-result-' + task['task_id'] + '.zip', '--cache', 'none', '--pairs', 'BTC/USDT:USDT']
    for field, flag in (('initial_balance', '--dry-run-wallet'), ('fee', '--fee'),
                        ('stake_amount', '--stake-amount'), ('max_open_trades', '--max-open-trades')):
        if p.get(field) is not None:
            value = float(p[field]) if field == 'initial_balance' else p[field]
            expected.extend([flag, str(value)])
    need(args == expected, 'carrier_original_arguments_changed')


def prepare(worker, task_id, layout, artifact, metadata, run_dir, strategy_file, config_path, arguments):
    """Called immediately before the single original _run_process branch."""
    io = getattr(worker, '_research_d_io', None)
    need(io is not None, 'carrier_original_DIO_required')
    with io._guard() as boundary:
        state, head, record = live(io, task_id)
        need(FIELD not in record, 'carrier_original_checkpoint_no_replay')
        no_env_override(os.environ)
        task = {key: deepcopy(io._task[key]) for key in ('task_id', 'task_type', 'params')}
        need(artifact.get('ok') is True and artifact.get('verification') == 'revalidated_materialized_artifact',
             'carrier_original_artifact_required')
        root = in_root(artifact['root'], io.active_path('artifact'))
        manifest_raw = read(root / 'manifest.json', 65536)
        fingerprint = record['request']['input_sha256']
        export.fixed_request(task, manifest_raw, fingerprint)
        need(decode(manifest_raw) == artifact['manifest']
             and artifact['manifest_sha256'] == digest(manifest_raw), 'carrier_prepared_manifest_changed')
        expected_layout = io.layout({**task['params'], '_prepared_research_input_artifact': artifact,
                                     'data_path': artifact['data_root']})
        need(all(Path(layout[k]) == Path(expected_layout[k]) for k in (
            'user_data_path', 'strategies_path', 'data_path', 'backtest_results_path',
            'config_path', 'python_exe', 'repo_dir')), 'carrier_original_layout_changed')
        expected_run = Path(layout['backtest_results_path']) / 'quant_fabric_structured' / task_id
        need(Path(run_dir) == expected_run and Path(config_path) == Path(layout['config_path'])
             and Path(strategy_file) == Path(layout['strategies_path']) / (export.STRATEGY_NAME + '.py'),
             'carrier_original_paths_changed')
        for path in (run_dir, config_path, strategy_file):
            in_root(path, io.active_path('task'))
        need(checked(run_dir).is_dir() and Path(artifact['data_root']) == root / 'data', 'carrier_run_or_data_root')
        config_raw = read(config_path, CONFIG_LIMIT)
        config_check(config_raw)
        export.FixedExport(task, manifest_raw, fingerprint, run_dir, strategy_file)
        paths = {key: str(checked(value)) for key, value in {
            'run': run_dir, 'config': config_path, 'strategy': strategy_file,
            'userdir': layout['user_data_path'], 'strategies': layout['strategies_path'],
            'data': layout['data_path'], 'task': io.active_path('task'),
            'temp': io.active_path('temp'), 'cache': io.active_path('cache'),
            'checkpoint': io.checkpoint.path, 'engine': Path(layout['repo_dir']) / 'freqtrade'}.items()}
        argument_check(arguments, task, paths)
        need(metadata.get('required') is True and metadata.get('all_ready') is True,
             'carrier_offline_metadata_required')
        home = Path(__file__).resolve().parent
        code = {name: digest(read(home / name, LIMIT)) for name in CODE_NAMES}
        need(code['qf_ft_fixed_export.py'] == EXPORT_SHA
             and code['qf_freqtrade_offline_metadata.py'] == METADATA_SHA, 'carrier_dependency_changed')
        launcher = checked(metadata['launcher_path'])
        need(launcher == home / 'qf_freqtrade_offline_launcher.py'
             and metadata['launcher_sha256'] == code[launcher.name], 'carrier_original_launcher_changed')
        env = {META_PREFIX + key: metadata['environment'][META_PREFIX + key] for key in META_KEYS}
        bundle = in_root(env[META_PREFIX + 'BUNDLE'], layout['backtest_results_path'])
        audit = in_root(env[META_PREFIX + 'AUDIT_PATH'], layout['backtest_results_path'])
        need(bundle != audit and digest(read(bundle, 1024 * 1024)) == env[META_PREFIX + 'BUNDLE_SHA256'],
             'carrier_metadata_bundle_changed')
        # No generic task/environment relay. Original DIO supplies only its fixed temp/cache routes.
        routed = io.child_environment({})
        env.update({k: routed[k] for k in ('TEMP', 'TMP', 'TMPDIR', 'PYTHONDONTWRITEBYTECODE',
                                         'XDG_CACHE_HOME', 'MPLCONFIGDIR', 'NUMBA_CACHE_DIR', 'JOBLIB_TEMP_FOLDER')})
        env.update({k: os.environ[k] for k in ('SystemRoot', 'WINDIR') if k in os.environ})
        env['PATH'] = str(Path(layout['python_exe']).parent)
        value = {'schema': FIELD, 'task': task, 'manifest': decode(manifest_raw),
            'manifest_sha256': digest(manifest_raw), 'manifest_path': str(root / 'manifest.json'),
            'input_sha256': fingerprint, 'paths': paths, 'arguments': list(arguments),
            'config_sha256': digest(config_raw), 'environment': env, 'code_pins': code,
            'scope_sha256': io.scope_hash, 'claim_id': record['claim_id'],
            'generation': record['generation'], 'lease_expires_at': boundary['lease_expires_at']}
        need(len(canon(value)) <= LIMIT, 'carrier_document_bound')
        ref = io.checkpoint.immutable('fixed-export-carrier', value)
        record[FIELD] = {'ref': ref, 'run_root': paths['run']}
        io.checkpoint.commit(state, head, boundary, 'fixed-export-carrier:' + task_id)
        return {'command': [str(layout['python_exe']), '-I', '-B', str(launcher),
                '--qf-fixed-carrier', str(io.checkpoint.path / ref['path']), ref['sha256'], *arguments],
                'environment': env, 'ref': ref}


def checkpoint_check(value, carrier_path, carrier_sha):
    root = checked(value['paths']['checkpoint'])
    need(carrier_path.parent == root, 'carrier_checkpoint_path_changed')
    need(not os.path.lexists(root / 'pending.json'), 'carrier_pending_reconciliation_required')
    head_raw = read(root / 'checkpoint.json', 512 * 1024)
    reference = decode(head_raw)
    need(Path(reference['path']).name == reference['path'], 'carrier_checkpoint_leaf')
    state_raw = read(root / reference['path'], 512 * 1024)
    state = decode(state_raw)
    need(digest(state_raw) == reference['sha256'] and canon(state) == state_raw
         and state['scope_sha256'] == value['scope_sha256'], 'carrier_checkpoint_hash_changed')
    record = state['reservations'].get(value['task']['task_id'])
    need(record is not None and record['status'] == 'STARTED'
         and record['claim_id'] == value['claim_id'] and record['generation'] == value['generation']
         and record['request']['input_sha256'] == value['input_sha256']
         and record.get(FIELD) == {'ref': {'path': carrier_path.name, 'sha256': carrier_sha},
                                  'run_root': value['paths']['run']}, 'carrier_checkpoint_binding_changed')
    need(read(root / 'checkpoint.json', 512 * 1024) == head_raw
         and not os.path.lexists(root / 'pending.json'), 'carrier_checkpoint_read_race')
    expiry = datetime.fromisoformat(value['lease_expires_at'].replace('Z', '+00:00'))
    need(expiry.tzinfo is not None and expiry > datetime.now(timezone.utc), 'carrier_start_lease_expired')


def child_load(path, expected_sha, arguments, environment):
    path = checked(path)
    raw = read(path, LIMIT)
    need(digest(raw) == expected_sha, 'carrier_hash_changed')
    value = decode(raw)
    need(value['schema'] == FIELD and canon(value) == raw, 'carrier_schema_or_encoding')
    home = Path(__file__).resolve().parent
    need(set(value['code_pins']) == set(CODE_NAMES), 'carrier_code_pin_set')
    for name, expected in value['code_pins'].items():
        need(digest(read(home / name, LIMIT)) == expected, 'carrier_code_changed')
    need(value['code_pins']['qf_ft_fixed_export.py'] == EXPORT_SHA
         and value['code_pins']['qf_freqtrade_offline_metadata.py'] == METADATA_SHA, 'carrier_dependency_changed')
    no_env_override(environment)
    need(all(environment.get(k) == v for k, v in value['environment'].items()), 'carrier_environment_changed')
    need(arguments == value['arguments'], 'carrier_command_changed')
    argument_check(arguments, value['task'], value['paths'])
    manifest = read(value['manifest_path'], 65536)
    need(digest(manifest) == value['manifest_sha256'] and decode(manifest) == value['manifest'], 'carrier_manifest_changed')
    boundary = export.FixedExport(value['task'], manifest, value['input_sha256'],
                                 value['paths']['run'], value['paths']['strategy'])
    recheck(value, path, expected_sha)
    # Deterministic original-checkpoint namespace, independent of requested export root.
    name = 'fixed-export-child-' + digest(canon([value['task']['task_id'], value['input_sha256']])) + '.once'
    once = checked(Path(value['paths']['checkpoint']) / name)
    try:
        with once.open('xb') as stream:
            stream.write(canon({'carrier_sha256': expected_sha, 'automatic_retry': False}))
            stream.flush(); os.fsync(stream.fileno())
    except FileExistsError:
        raise ValueError('carrier_child_no_replay') from None
    recheck(value, path, expected_sha)
    return value, boundary


def recheck(value, path, expected_sha):
    checkpoint_check(value, path, expected_sha)
    raw = read(value['paths']['config'], CONFIG_LIMIT)
    need(digest(raw) == value['config_sha256'], 'carrier_config_changed')
    config_check(raw)
    for root in (value['paths']['task'], value['paths']['userdir']):
        need(not os.path.lexists(Path(root) / 'config.json'), 'carrier_implicit_config_forbidden')


def install_hooks(value, boundary, carrier_path, carrier_sha):
    root = checked(value['paths']['engine'])
    for name, expected in {**export.ENGINE_PINS, 'loggers/__init__.py': LOGGER_SHA}.items():
        need(digest(read(root / name, 256 * 1024)) == expected, 'carrier_engine_pin_changed')
    bt = importlib.import_module('freqtrade.optimize.backtesting')
    storage = importlib.import_module('freqtrade.optimize.optimize_reports.bt_storage')
    logs = importlib.import_module('freqtrade.loggers')
    need(Path(bt.__file__).resolve() == root / 'optimize/backtesting.py'
         and Path(storage.__file__).resolve() == root / 'optimize/optimize_reports/bt_storage.py'
         and Path(logs.__file__).resolve() == root / 'loggers/__init__.py', 'carrier_loaded_engine_changed')
    original_log = logs._create_log_config
    def checked_log(config):
        recheck(value, carrier_path, carrier_sha)
        need(not config.get('logfile') and 'log_config' not in config, 'carrier_resolved_log_writer')
        return original_log(config)
    logs._create_log_config = checked_log
    export.install(bt, storage, boundary)
    original_init, original_start = bt.Backtesting.__init__, bt.Backtesting.start
    def check_resolved(config):
        recheck(value, carrier_path, carrier_sha)
        need(not config.get('logfile') and 'log_config' not in config, 'carrier_resolved_log_writer')
        need(config.get('export') == 'trades' and config.get('backtest_cache') == 'none'
             and config.get('strategy') == export.STRATEGY_NAME, 'carrier_resolved_execution_changed')
        for key, name in (('user_data_dir', 'userdir'), ('datadir', 'data'), ('strategy_path', 'strategies')):
            need(Path(config[key]) == Path(value['paths'][name]), 'carrier_resolved_path_changed')
        output = Path(config['exportdirectory'])
        need(output == Path(value['paths']['run']) or output == Path(value['paths']['run']) /
             ('backtest-result-' + value['task']['task_id'] + '.zip'), 'carrier_resolved_export_changed')
    def checked_init(instance, config, *args, **kwargs):
        check_resolved(config)
        return original_init(instance, config, *args, **kwargs)
    def checked_start(instance, *args, **kwargs):
        check_resolved(instance.config)
        return original_start(instance, *args, **kwargs)
    bt.Backtesting.__init__, bt.Backtesting.start = checked_init, checked_start

