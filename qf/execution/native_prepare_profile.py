"""Main-only protected input for the original TEST native daily/account bridge.

The worker retains only its run state; Root account DB is never mounted. This
profile binds the fixed support bytes and requires the original native observer
and daily single writer. Existing unprofiled runs retain their prior behavior.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from decimal import Decimal
from datetime import timedelta, timezone

from producer.contract_v1 import ContractError, canonical, sha256, strict_json, utc
from executor.daily_probe_ctl import WINDOW, JST, next_slot, validate_config
from executor.account_native_client import HUB_LIVE_ENGINE_VERSIONS, OFFICIAL_FT10_ENGINE, hub_engine_for
from executor.position_policy import is_dynamic,validate_policy,LEGACY_POLICY,MINIMUM_ENTRY_SIZING

LEGACY_SUPPORT = frozenset(('executor/__init__.py', 'executor/daily_probe_ctl.py',
    'executor/daily_native_intents.py', 'executor/daily_native_bridge.py',
    'qf_daily_readonly_support.py','executor/account_native_client.py','executor/account_native_ordinary.py'))
SUPPORT = LEGACY_SUPPORT | {'executor/execution_environment.py','executor/position_policy.py'}
LIVE_SUPPORT = SUPPORT | {'executor/live_credentials_v1.py','executor/live_orders_v1.py'}
ADAPTER = 'TEST_NATIVE_SHARED_BRIDGE_V2'
LIVE_ADAPTER = 'LIVE_NATIVE_SHARED_BRIDGE_V1'


def expected_support(record):
    actual=set(record.get('daily_support_sha256',{}))
    old=LEGACY_SUPPORT|{'executor/execution_environment.py'}
    if not is_dynamic(record) and actual in (LEGACY_SUPPORT,old,old|{'executor/live_credentials_v1.py','executor/live_orders_v1.py'}):
        return actual  # immutable historical package support, not a new admission
    expected = LIVE_SUPPORT if record.get('mode')=='LIVE' else SUPPORT
    return expected|({'executor/current_commission.py'}if record.get('execution_commission_read') is not None else set())


def need(ok, reason):
    if not ok: raise ContractError(reason)


def support_file_limit(name):
    # Only the exact ordinary executor artifact needs the larger bound.
    return 200000 if name in ('executor/account_native_ordinary.py',
                              'qf_daily_support/executor/account_native_ordinary.py') else 100000


def protected(path, *, owner, maximum):
    path=Path(path)
    need(path.is_absolute() and path.resolve()==path, 'native_profile_physical_path')
    fd=os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st=os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_uid==owner and st.st_nlink==1
             and not st.st_mode & 0o022 and 0<=st.st_size<=maximum,
             'native_profile_protected_source')
        raw=os.read(fd, maximum+1)
        need(len(raw)==st.st_size and len(raw)<=maximum, 'native_profile_source_size_changed')
        return raw
    finally: os.close(fd)


# The telemetry-only change reviewed in PR580. Neither the release metadata
# nor a strategy package can authorize different sizing code.
REVIEWED_WORKER_POLICY_TRANSITION = (
    '3ffeec0b2fdcd8bb41204c007959f109681447f5ec8adf27f496f41b87bd0ba0',
    '95275c2dbd4020e60a36c9da455c078dbb4604449916521e543dbc97b7a2f7b1',
)
# PR1046 closes the SQLite handle after a frozen order lookup. The strategy,
# account scope and sizing policy remain the original ones.
REVIEWED_WORKER_ORDINARY_CLOSE_TRANSITION = (
    '6b26194a657bb84ee419350584cefc93eef4002837dae9291f93b985fecf5d66',
    '9b57cd7440bdfae7615f7274bbc95eb296f28e202bdc02b81c2faa5025163e91',
)

def rotation_worker_profile(configured, runtime_release, *, owner):
    """Use a reviewed support artifact without changing the live account scope."""
    configured = Path(configured)
    runtime_release = Path(runtime_release)
    manifest_path = runtime_release / 'SOURCE_MANIFEST.json'
    if not manifest_path.exists():
        return configured, None
    manifest = strict_json(protected(manifest_path, owner=owner, maximum=50000))
    need(type(manifest) is dict, 'native_rotation_worker_release_manifest')
    source = manifest.get('live_prepare_profile_source')
    if 'live_prepare_profile_sha256' not in manifest:
        need('live_prepare_profile_source' not in manifest, 'native_rotation_worker_profile_source')
        return configured, None
    need(runtime_release.parent == configured.parent.parent,
         'native_rotation_worker_release_scope')
    profile_release = runtime_release
    profile_manifest = manifest
    if 'live_prepare_profile_source' in manifest:
        # The absolute support path is part of every prepared worker profile.
        # A parent-only update can retain that identity through one pinned release.
        need(type(source) is dict and set(source) == {'release', 'manifest_sha256'}
             and type(source['release']) is str
             and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', source['release'])
             and source['release'] != runtime_release.name, 'native_rotation_worker_profile_source')
        profile_release = runtime_release.parent / source['release']
        source_raw = protected(profile_release / 'SOURCE_MANIFEST.json', owner=owner, maximum=50000)
        need(sha256(source_raw) == source['manifest_sha256'], 'native_rotation_worker_profile_source_changed')
        profile_manifest = strict_json(source_raw)
        need(type(profile_manifest) is dict and 'live_prepare_profile_source' not in profile_manifest
             and type(profile_manifest.get('files')) is dict
             and profile_manifest['files'].get('live-profile.json') == manifest['live_prepare_profile_sha256']
             and profile_manifest.get('live_prepare_profile_sha256') == manifest['live_prepare_profile_sha256'],
             'native_rotation_worker_profile_source_binding')
    candidate = profile_release / 'live-profile.json'
    candidate_raw = protected(candidate, owner=owner, maximum=16384)
    pin = sha256(candidate_raw)
    need(manifest['live_prepare_profile_sha256'] == pin,
         'native_rotation_worker_profile_pin')
    original = strict_json(protected(configured, owner=owner, maximum=16384))
    alternate = strict_json(candidate_raw)
    need(type(original) is type(alternate) is dict, 'native_rotation_worker_profile_shape')
    support_keys = {'support_directory', 'support_sha256'}
    need(canonical({k: v for k, v in alternate.items() if k not in support_keys})
         == canonical({k: v for k, v in original.items() if k not in support_keys}),
         'native_rotation_worker_profile_account_scope')
    need(alternate['support_directory'] == str(profile_release / 'live-input-support'),
         'native_rotation_worker_profile_support_path')
    policy = 'executor/position_policy.py'
    ordinary = 'executor/account_native_ordinary.py'
    baseline = original.get('support_sha256')
    updated = alternate.get('support_sha256')
    release_files = manifest.get('files')
    need(type(release_files) is type(baseline) is type(updated) is dict
         and updated.keys() == baseline.keys() and policy in baseline
         and updated[policy] == release_files.get(policy),
         'native_rotation_worker_profile_support_scope')
    changed = {name for name in updated if updated[name] != baseline[name]}
    if changed == {policy}:
        need((baseline[policy], updated[policy]) == REVIEWED_WORKER_POLICY_TRANSITION,
             'native_rotation_worker_unreviewed_policy')
    else:
        need(ordinary in updated and updated[ordinary] == release_files.get(ordinary),
             'native_rotation_worker_profile_support_scope')
        if configured == candidate:
            # The publisher and this rotation use the already approved profile.
            need(profile_manifest['files'].get('live-profile.json') == pin,
                 'native_rotation_worker_profile_manifest_pin')
        else:
            need(changed == {ordinary}, 'native_rotation_worker_profile_support_scope')
            need((baseline[ordinary], updated[ordinary]) == REVIEWED_WORKER_ORDINARY_CLOSE_TRANSITION,
                 'native_rotation_worker_unreviewed_ordinary')
        for path in (runtime_release / ordinary, profile_release / 'live-input-support' / ordinary):
            need(sha256(protected(path, owner=owner, maximum=support_file_limit(ordinary))) == updated[ordinary],
                 'native_rotation_worker_ordinary_source_mismatch')
    parent_policy = protected(runtime_release / policy, owner=owner, maximum=100000)
    need(sha256(parent_policy) == updated[policy], 'native_rotation_parent_worker_policy_mismatch')
    return candidate, pin


# No host path or image is supplied by the producer. Main freezes the exact
# mount pairs in the protected profile after a real host preflight.
def validate_execution_profile(profile, *, version=None):
    need(type(profile) is dict and set(profile) == {'schema_version','engine','readonly_runtime_mounts'}
         and type(profile['schema_version']) is int and profile['schema_version'] == 1
         and type(profile['engine']) is dict, 'native_fixed_hub_engine_required')
    declared = profile['engine'].get('freqtrade_version')
    engine = hub_engine_for(declared)
    need(engine is not None and profile['engine'] == engine
         and (version is None or declared == version), 'native_fixed_hub_engine_required')
    root = Path(engine['rootfs'])
    expected=[(src,dst) for src,dst in (
        ('/usr/local','/usr/local'),('/usr/lib','/usr/lib'),('/usr/lib','/lib'),
        ('/usr/lib/x86_64-linux-gnu','/lib64'),('/freqtrade','/freqtrade'),
        ('/usr/share','/usr/share'))]
    expected_mounts=[[str(root/src.lstrip('/')),dst] for src,dst in expected]
    expected_mounts.append([str(root.parent/'official-site'),'/qf-official-site'])
    need(profile['readonly_runtime_mounts']==expected_mounts,
         'native_official_mount_boundary')
    return profile

def execution_run_id(digest,version,mode='DRYRUN'):
    official = hub_engine_for(version)
    need(version == '2026.9' or official is not None, 'native_engine_version_not_accepted')
    need(mode in ('DRYRUN','LIVE') and (mode != 'LIVE' or version in HUB_LIVE_ENGINE_VERSIONS),
         'native_execution_mode')
    if mode=='LIVE':return 'live-'+sha256((digest+':freqtrade'+version+':LIVE:v1').encode())[:32]
    return 'dry-'+sha256((digest+':freqtrade'+version+':v1').encode())[:32]

def check_execution_binding(record):
    from executor.execution_environment import environment
    env=environment(record)
    version=record.get('freqtrade_version_required','2026.9')
    official = hub_engine_for(version)
    need(version == '2026.9' or official is not None, 'native_engine_version_not_accepted')
    if official is not None:
        profile = validate_execution_profile(record.get('execution_profile'), version=version)
        need(official == OFFICIAL_FT10_ENGINE or not record.get('account_gate_scope', {}).get('terminal_model_delete_v2'),
             'native_hub_engine_delete_unverified')
        need(record.get('run_id')==execution_run_id(record.get('package_sha256',''),version,record['mode'])
             and record.get('execution_profile_sha256')==sha256(canonical(profile))
             and record.get('native_account_adapter_status')==(LIVE_ADAPTER if env=='LIVE' else ADAPTER)
             and 'native_profile_sha256' in record
             and record.get('account_gate_scope',{}).get('environment')==env
             and record.get('account_gate_scope',{}).get('execution_profile_sha256')==record['execution_profile_sha256'],
             'native_official_execution_binding')
    return version


def prepare_profile(path, *, owner, record, manifest, now, expected_sha256=None):
    """No HTTP request or producer field supplies this protected local path."""
    raw=protected(path,owner=owner,maximum=16384)
    pin=sha256(raw)
    need(expected_sha256 is None or expected_sha256==pin, 'native_profile_preparation_pin')
    cfg=strict_json(raw)
    required={'schema_version','environment','exchange','account_id','source_commit',
        'signal_ttl_seconds','daily_diagnostic','legacy_run_ids','support_directory','support_sha256'}
    version=record.get('freqtrade_version_required')
    official = hub_engine_for(version)
    extra={'execution_profile'} if official is not None else set()
    live=record.get('mode')=='LIVE'
    if live:extra|={'credentials_file','credentials_identity','live_switch_file'}
    need(type(cfg) is dict and required|extra <= set(cfg)
         and set(cfg) <= required|extra|{'terminal_model_delete_v2','daily_window','account_policy','simulation_wallet','entry_sizing'},
         'native_profile_exact_fields')
    need('daily_window' not in cfg or cfg.get('daily_diagnostic') is True,
         'daily_window_requires_diagnostic_profile')
    need('terminal_model_delete_v2' not in cfg or type(cfg['terminal_model_delete_v2']) is bool,
         'native_profile_model_delete_bool_required')
    need(type(cfg['schema_version']) is int and cfg['schema_version']==1
         and cfg['environment']==('LIVE' if live else 'TEST') and cfg['exchange']=='binance'
         and re.fullmatch(r'[A-Za-z0-9_-]{1,80}',str(cfg['account_id']))
         and type(cfg['account_id']) is str
         and type(cfg['source_commit']) is str
         and re.fullmatch(r'[0-9a-f]{40}',cfg['source_commit']), 'native_profile_test_scope_required')
    need(type(cfg['signal_ttl_seconds']) is int and 1<=cfg['signal_ttl_seconds']<=120
         and type(cfg['daily_diagnostic']) is bool, 'native_profile_bounded_ttl_required')
    legacy=cfg['legacy_run_ids']
    need(type(legacy) is list and len(legacy)<=128
         and all(type(v) is str and re.fullmatch(r'dry-[0-9a-f]{32}',v) for v in legacy)
         and len(set(legacy))==len(legacy),
         'native_profile_legacy_scope_required')
    need(manifest.get('test') is True and record['mode']in('DRYRUN','LIVE')
         and (version == '2026.9' or official is not None), 'native_profile_TEST_package_required')
    engine = validate_execution_profile(cfg['execution_profile'], version=version) if official is not None else None
    if official is not None and official != OFFICIAL_FT10_ENGINE:
        need(not cfg.get('terminal_model_delete_v2'), 'native_hub_engine_delete_unverified')
    dynamic=is_dynamic(cfg)
    if dynamic:validate_policy(cfg['account_policy'])
    files={}
    scope={k:cfg[k] for k in ('environment','exchange','account_id','source_commit',
        'signal_ttl_seconds','legacy_run_ids')}
    if 'terminal_model_delete_v2' in cfg:
        scope['terminal_model_delete_v2']=cfg['terminal_model_delete_v2']
    if 'entry_sizing' in cfg:
        need(dynamic and cfg['entry_sizing']==MINIMUM_ENTRY_SIZING, 'native_entry_sizing_profile')
        scope['entry_sizing']=cfg['entry_sizing']
    scope.update(schema_version=1,run_id=record['run_id'],package_sha256=record['package_sha256'],
        adapter_status=LIVE_ADAPTER if live else ADAPTER,live_enabled=live,entry_mode='STRATEGY')
    if dynamic:
        scope['account_policy']=cfg['account_policy']
        if not live:
            wallet=cfg.get('simulation_wallet')
            need(wallet is not None and Decimal(str(wallet)).is_finite() and Decimal(str(wallet))>0,'native_simulation_wallet_required')
            scope['simulation_wallet']=str(wallet)
    else:
        scope.update(max_order_notional=LEGACY_POLICY['max_order_notional'],order_notional='20',
            target_order_notional='20',leverage=LEGACY_POLICY['max_leverage'])
    if live:
        need(version in HUB_LIVE_ENGINE_VERSIONS and not cfg.get('terminal_model_delete_v2', False),
             'native_live_execution_profile')
        for key in ('credentials_file','live_switch_file'):
            value=Path(cfg[key])
            need(value.is_absolute() and '..'not in value.parts and str(value).startswith('/opt/quant-fabric/09_configs/'),'native_live_protected_reference')
        scope.update(credentials_file=cfg['credentials_file'],credentials_identity=cfg['credentials_identity'],live_switch_file=cfg['live_switch_file'])
        need(type(cfg['credentials_identity'])is dict and set(cfg['credentials_identity'])=={'dev','ino','size','mtime_ns','ctime_ns'}
             and all(type(cfg['credentials_identity'][k])is int and 0<=cfg['credentials_identity'][k]<=2**53-1
                     for k in('dev','ino','size'))
             and all(type(cfg['credentials_identity'][k])is str and re.fullmatch(r'[0-9]{1,22}',cfg['credentials_identity'][k])
                     for k in('mtime_ns','ctime_ns')),'live_credential_identity')
    if engine is not None:
        scope.update(freqtrade_version_required=version,execution_profile_sha256=sha256(canonical(engine)))
    files['account_gate_config.json']=canonical(scope)
    fields={'native_profile_sha256':pin,'account_gate_config_sha256':sha256(files['account_gate_config.json']),
            'account_gate_scope':scope,'native_account_adapter_status':LIVE_ADAPTER if live else ADAPTER,
            'account_execution_role':'ORIGINAL_STRATEGY'}
    if engine is not None:
        fields.update(execution_profile=engine,execution_profile_sha256=scope['execution_profile_sha256'])
    support=(LIVE_SUPPORT if live else SUPPORT)|({'executor/position_policy.py'} if dynamic else set())
    if record.get('execution_commission_read') is not None:support|={'executor/current_commission.py'}
    available=set(cfg['support_sha256']) if type(cfg['support_sha256']) is dict else set()
    # One current dynamic profile also receives unmarked packages. Validate the
    # known extra helper, but keep their prepared Worker support exactly legacy.
    compatible=(dynamic and record.get('execution_commission_read') is None
                and available==support|{'executor/current_commission.py'})
    need(type(cfg['support_sha256']) is dict and (available==support or compatible),
         'daily_fixed_support_manifest_required')
    root=Path(cfg['support_directory'])
    need(root.is_absolute() and root.resolve()==root and root.is_dir(), 'daily_physical_support_directory_required')
    for relative in sorted(available):
        expected=cfg['support_sha256'][relative]
        need(type(expected) is str and re.fullmatch(r'[0-9a-f]{64}',expected), 'daily_support_hash_required')
        data=protected(root/relative,owner=owner,maximum=support_file_limit(relative))
        need(sha256(data)==expected, 'daily_support_hash_mismatch')
        if (official is not None and official != OFFICIAL_FT10_ENGINE
                and relative in ('executor/account_native_client.py', 'executor/daily_native_intents.py')):
            reviewed = Path(__file__).with_name(Path(relative).name)
            need(protected(reviewed, owner=owner, maximum=100000) == data,
                 'native_hub_engine_support_release_mismatch')
        if relative in support:
            files['qf_daily_support/'+relative]=data
    fields['daily_support_sha256']={name:cfg['support_sha256'][name] for name in sorted(support)}
    if cfg['daily_diagnostic'] and not dynamic and live and 'ETH/USDT:USDT' not in record['pairs']:
        fields['daily_diagnostic_status'] = 'NO_DIAGNOSTIC_PAIR_IN_SIGNED_PACKAGE'
    elif cfg['daily_diagnostic']:
        need(dynamic or 'ETH/USDT:USDT' in record['pairs'], 'daily_signed_ETH_pair_required')
        window=cfg.get('daily_window',WINDOW)
        if live and 'daily_window' not in cfg:
            hour, minute = map(int, WINDOW['slot_jst'].split(':'))
            start = now.astimezone(JST).replace(hour=hour, minute=minute, second=0, microsecond=0)
            end = utc(record['expires_at']).astimezone(JST).replace(
                hour=hour, minute=minute, second=0, microsecond=0)
            if end > utc(record['expires_at']):
                end -= timedelta(days=1)
            window = dict(WINDOW, first_date_jst=start.date().isoformat(),
                          last_date_jst=(end-timedelta(days=1)).date().isoformat(),
                          valid_from=start.astimezone(timezone.utc).isoformat().replace('+00:00','Z'),
                          valid_until=end.astimezone(timezone.utc).isoformat().replace('+00:00','Z'))
        need(type(window) is dict and set(window)==set(WINDOW),'daily_window_fields')
        if live and 'daily_window' not in cfg and next_slot(now) >= utc(window['valid_until']):
            fields['daily_diagnostic_status'] = 'NO_NEXT_SLOT_IN_SIGNED_VALIDITY'
        else:
            daily={'schema_version':1,'pair':record['pairs'][0] if dynamic else 'ETH/USDT:USDT','direction':'long',
                'slot_jst':window['slot_jst'],'entry_window_s':window['entry_window_s'],
                'max_hold_s':window['max_hold_s'],'capital_usdt':'ACCOUNT' if dynamic else LEGACY_POLICY['capital_usdt'],
                'leverage':'DYNAMIC' if dynamic else int(LEGACY_POLICY['max_leverage']),
                'account_id':cfg['account_id'],'writer_id':'original-native-worker',
                'native_run_id':record['run_id'],'mode':cfg['environment'],'window':dict(window),'default_enabled':False}
            if dynamic:daily['account_policy']=cfg['account_policy']
            try:validate_config(daily)
            except (TypeError,ValueError) as error:raise ContractError('daily_window_config') from error
            need(now<utc(window['valid_until']) and utc(record['expires_at'])>=utc(window['valid_until']),
                 'daily_signed_package_does_not_cover_frozen_window')
            files['daily_config.json']=canonical(daily)
            fields.update(daily_config_sha256=sha256(files['daily_config.json']),
                daily_execution_role='OWNER_DAILY_DIAGNOSTIC')
    fields['native_prepared_files']={k:sha256(v) for k,v in files.items()}
    return fields,files


def check_profile(inp, record, *, owner):
    """All trusted derived bytes are bound to the original SQLite record."""
    check_execution_binding(record)
    if 'native_profile_sha256' not in record: return
    adapter=LIVE_ADAPTER if record['mode']=='LIVE' else ADAPTER
    need(record.get('native_account_adapter_status')==adapter, 'native_adapter_candidate_status_changed')
    need(type(record.get('native_prepared_files')) is dict and 1<=len(record['native_prepared_files'])<=len(LIVE_SUPPORT)+2+int(record.get('execution_commission_read') is not None),
         'native_prepared_manifest_required')
    expected={'account_gate_config.json'}|{'qf_daily_support/'+x for x in expected_support(record)}
    if 'daily_config_sha256' in record:
        expected.add('daily_config.json')
    need(set(record['native_prepared_files'])==expected, 'native_prepared_fixed_files_required')
    for name,digest in record['native_prepared_files'].items():
        need(sha256(protected(inp/name,owner=owner,maximum=support_file_limit(name)))==digest,
             'native_prepared_source_changed')
    need(sha256(canonical(record['account_gate_scope']))==record['account_gate_config_sha256'],
         'native_scope_binding_changed')


def require_runtime_adapter(record):
    check_execution_binding(record)
    if 'native_profile_sha256' in record:
        mode=record.get('account_gate_scope',{}).get('entry_mode')
        role_ok=(mode=='DAILY' and record.get('daily_execution_role')=='OWNER_DAILY_DIAGNOSTIC'
            and record.get('account_execution_role')=='OWNER_DAILY_DIAGNOSTIC' and 'daily_config_sha256' in record
            or mode=='STRATEGY' and record.get('account_execution_role')=='ORIGINAL_STRATEGY'
            and ('daily_config_sha256' not in record
                 or record.get('daily_execution_role') == 'OWNER_DAILY_DIAGNOSTIC'))
        from executor.execution_environment import environment
        env=environment(record);adapter=LIVE_ADAPTER if env=='LIVE' else ADAPTER
        need(record.get('native_account_adapter_status')==adapter
             and role_ok
             and record.get('account_gate_scope',{}).get('environment')==env
             and record['account_gate_scope'].get('adapter_status')==adapter
             and set(record.get('daily_support_sha256',{}))==expected_support(record),
             'account_bridge_fixed_TEST_native_daily_required')
