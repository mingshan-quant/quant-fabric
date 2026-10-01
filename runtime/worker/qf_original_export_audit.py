"""Exact original-task local evidence binding; never probes current installs."""
import base64
import hashlib
import io
import json
from pathlib import Path
import re
from datetime import datetime, timezone
from decimal import Decimal
import zipfile
from qf_research_cashflow import load_export_bytes, _unique_object, _invalid_constant, _number
from qf_original_export_recovery import ORIGINAL, ORIGINAL_TASK, START, END, require, valid_sha, fingerprint, reject_link, read_original, recovery_step


def json_object(raw):
    value = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    require(isinstance(value, dict), 'original_audit_object_required')
    return value


def utc_epoch(value):
    stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    require(stamp.tzinfo is not None, 'original_audit_timezone_missing')
    return stamp.timestamp()


def bind_original_sources(request, results_root, work_root, task_dir, export_path, export_raw):
    params, strategy = request['original_params'], request['strategy']
    artifact = params['research_input_artifact']
    contract = params.get('deterministic_validator_metadata')
    require(isinstance(contract, dict) and valid_sha(contract.get('bundle_sha256'))
            and valid_sha(contract.get('execution_contract_sha256')),
            'original_offline_execution_contract_required')
    require(fingerprint({k: v for k, v in contract.items() if k != 'execution_contract_sha256'})
            == contract['execution_contract_sha256'], 'original_metadata_contract_hash_mismatch')
    for key, maximum in (('artifact_id', 160), ('artifact_version', 80)):
        require(isinstance(artifact.get(key), str)
                and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,%d}' % maximum, artifact[key]),
                'original_artifact_path_identity_invalid')
    source_raw = {}

    def retained(kind, path, limit):
        with recovery_step('source_read', kind):
            absolute = Path(path).absolute()
            for parent in (*reversed(absolute.parents),):
                reject_link(parent)
            raw = read_original(absolute, max_bytes=limit, check_timestamp=False)
        source_raw[kind] = raw
        with recovery_step('source_parse', kind):
            return json_object(raw)

    def retained_time(value, role):
        with recovery_step('source_parse', role):
            return utc_epoch(value)

    # Exact legacy error archive name, never scan the shared log/outbox/archive.
    error_names = [
        'error_' + datetime.fromtimestamp(stamp, timezone.utc).strftime('%Y-%m-%dT%H-%M-%S')
        + '_' + ORIGINAL_TASK + '.json'
        for stamp in range(int(START) - 2, int(END) + 3)
    ]
    with recovery_step('source_select', 'local_task_error'):
        error_names = [name for name in error_names if (work_root / 'error_archive' / name).exists()]
        require(len(error_names) == 1, 'original_local_task_error_missing_or_ambiguous')
    error_name = error_names[0]
    error = retained('local_task_error', work_root / 'error_archive' / error_name, 256 * 1024)
    require(error.get('task_id') == ORIGINAL_TASK
            and error.get('error') == 'Object of type Decimal is not JSON serializable'
            and START <= retained_time(error.get('timestamp'), 'local_task_error') <= END + 2,
            'original_local_task_error_mismatch')
    trace = error.get('traceback') or ''
    require(all(name in trace for name in ('_execute_freqtrade_min_backtest', '_finalize_light_evidence', '_safe_write_json')),
            'original_local_execution_stack_mismatch')
    artifact_root = work_root / 'research_input_artifacts' / ORIGINAL_TASK / (
        artifact['artifact_id'] + '-' + artifact['artifact_version'])
    manifest = retained('input_manifest', artifact_root / 'manifest.json', 1024 * 1024)
    marker = retained('input_materialization', artifact_root / '.materialization.json', 64 * 1024)
    require(hashlib.sha256(source_raw['input_manifest']).hexdigest() == artifact['manifest_sha256']
            and marker.get('task_id') == ORIGINAL_TASK and marker.get('consumer_node') == ORIGINAL['node_id']
            and marker.get('bundle_sha256') == artifact['bundle_sha256']
            and marker.get('manifest_sha256') == artifact['manifest_sha256'], 'original_input_materialization_mismatch')
    require(manifest.get('research_identity') == artifact.get('research_identity')
            and isinstance(artifact.get('research_identity'), dict)
            and all(params.get(key) == value for key, value in artifact['research_identity'].items()),
            'original_input_research_identity_mismatch')
    require(marker.get('artifact_id') == manifest.get('artifact_id') == artifact['artifact_id']
            and str(marker.get('artifact_version')) == str(manifest.get('artifact_version')) == artifact['artifact_version'],
            'original_input_artifact_identity_mismatch')
    with recovery_step('source_read', 'input_bundle'):
        input_bundle_raw = read_original(artifact_root / 'transport.zip', max_bytes=128 * 1024 * 1024,
                                         check_timestamp=False)
    input_bundle_sha = hashlib.sha256(input_bundle_raw).hexdigest()
    require(input_bundle_sha == artifact['bundle_sha256'], 'original_input_bundle_hash_mismatch')
    del input_bundle_raw
    components = manifest.get('components')
    require(isinstance(components, list) and 0 < len(components) <= 256, 'original_input_components_missing')
    component_hashes, total_input_bytes = {}, 0
    for component in components:
        relative = component.get('artifact_path', '')
        require(isinstance(relative, str) and relative.startswith('data/')
                and '\\' not in relative and ':' not in relative
                and all(part not in {'', '.', '..'} for part in relative.split('/'))
                and relative not in component_hashes and valid_sha(component.get('sha256')),
                'original_input_component_path_invalid')
        path = artifact_root / relative
        with recovery_step('source_read', 'input_component'):
            for parent in path.parents:
                reject_link(parent)
            total_input_bytes += reject_link(path).st_size
            require(total_input_bytes <= 1024 * 1024 * 1024, 'original_input_component_total_limit')
            raw = read_original(path, max_bytes=128 * 1024 * 1024, check_timestamp=False)
        digest = hashlib.sha256(raw).hexdigest()
        require(digest == component['sha256'], 'original_input_component_hash_mismatch')
        component_hashes[relative] = digest
    seed = '\x00'.join((str(task_dir), contract['bundle_sha256'].lower(), contract['execution_contract_sha256'].lower()))
    compact = results_root / '.qf_meta' / hashlib.sha256(seed.encode()).hexdigest()[:24]
    bundle = retained('metadata_bundle', compact / 'bundle.json', 8 * 1024 * 1024)
    audit = retained('metadata_runtime_audit', compact / 'runtime_audit.json', 256 * 1024)
    require(hashlib.sha256(source_raw['metadata_bundle']).hexdigest() == contract['bundle_sha256']
            and audit.get('bundle_sha256') == contract['bundle_sha256']
            and audit.get('contract_sha256') == contract['execution_contract_sha256']
            and audit.get('status') == 'installed'
            and audit.get('network_block') == 'ccxt_sync_and_async_fetch_for_binanceusdm'
            and START - 2 <= retained_time(audit.get('installed_at'), 'metadata_runtime_audit') <= END + 2,
            'original_offline_runtime_audit_mismatch')
    native_version = audit.get('freqtrade_version')
    require(isinstance(native_version, str) and native_version
            == contract.get('freqtrade_version_expected')
            == (bundle.get('exchange') or {}).get('freqtrade_version_expected')
            == params['cashflow_evidence_contract'].get('freqtrade_version'),
            'original_native_runtime_version_mismatch')
    require(export_path.suffix == '.zip', 'original_native_zip_required')
    metadata = retained('export_metadata', export_path.with_suffix('.meta.json'), 1024 * 1024)
    meta = metadata.get(strategy)
    with recovery_step('source_validate', 'export_metadata'):
        require(set(metadata) == {strategy} and isinstance(meta, dict)
                and isinstance(meta.get('run_id'), str) and re.fullmatch('[0-9a-f]{40,64}', meta['run_id'])
                and START - 2 <= float(meta.get('backtest_start_time', -1)) <= END
                and meta.get('timeframe') == params['timeframe'], 'original_native_metadata_mismatch')
    with recovery_step('zip_open', 'native_export'), zipfile.ZipFile(io.BytesIO(export_raw)) as archive:
        infos = archive.infolist()
        require(len(infos) <= 128 and len({info.filename for info in infos}) == len(infos), 'original_zip_members_invalid')
        for kind, name, limit in (
            ('native_config', export_path.stem + '_config.json', 1024 * 1024),
            ('embedded_strategy', export_path.stem + '_' + strategy + '.py', 1024 * 1024),
        ):
            with recovery_step('zip_member_read', kind):
                info = archive.getinfo(name)
                require(info.file_size <= limit, 'original_zip_audit_byte_limit')
                with archive.open(info) as stream:
                    raw = stream.read(limit + 1)
                require(len(raw) <= limit, 'original_zip_audit_byte_limit')
            source_raw[kind] = raw
    require(hashlib.sha256(source_raw['embedded_strategy']).hexdigest() == params['strategy_artifact_sha256'],
            'original_embedded_strategy_hash_mismatch')
    with recovery_step('source_parse', 'native_config'):
        config = json_object(source_raw['native_config'])
        exchange = config.get('exchange') or {}
        require(config.get('trading_mode') == params.get('market_type')
                and config.get('stake_currency') == params['cashflow_evidence_contract']['stake_currency']
                and sorted(exchange.get('pair_whitelist') or []) == sorted(params.get('pairs') or [params['pair']]),
                'original_native_config_identity_mismatch')
    with recovery_step('export_parse', 'native_export'):
        native = load_export_bytes(export_raw, True)['strategy'].get(strategy) or {}
        require(native.get('strategy_name') == strategy and native.get('timerange') == params['timerange']
                and native.get('timeframe') == params['timeframe']
                and START - 2 <= float(native.get('backtest_run_start_ts', -1))
                <= float(native.get('backtest_run_end_ts', -1)) <= END + 2,
                'original_native_execution_dimensions_mismatch')
        require(float(meta['backtest_start_time']) == float(native['backtest_run_start_ts']),
                'original_native_run_start_mismatch')
    # Freqtrade stores original_config before CLI overrides. Only native stats
    # prove resolved stake/max-open; the capped max_open_trades is not the setting.
    with recovery_step('source_validate', 'native_resolved_settings'):
        settings = {}
        for key in ('stake_amount', 'max_open_trades_setting', 'max_open_trades', 'starting_balance'):
            require(key in native, 'original_resolved_setting_missing')
            settings[key] = str(_number(native[key], 'native.' + key))
        require(native.get('trading_mode') == params['market_type']
                and native.get('stake_currency') == params['cashflow_evidence_contract']['stake_currency'],
                'original_resolved_market_identity_mismatch')
        for parameter, field in (('stake_amount', 'stake_amount'), ('max_open_trades', 'max_open_trades_setting')):
            if params.get(parameter) is not None:
                require(Decimal(settings[field]) == _number(params[parameter], 'original_params.' + parameter),
                        'original_native_resolved_settings_mismatch')
        requested_balance = params.get('initial_balance')
        requested_balance = (None if requested_balance is None
                             else str(_number(requested_balance, 'original_params.initial_balance')))
        settings.update(source='native_strategy_stats',
                        trading_mode=native['trading_mode'], stake_currency=native['stake_currency'],
                        requested_initial_balance=requested_balance,
                        starting_balance_matches_requested=(None if requested_balance is None else
                            Decimal(settings['starting_balance']) == Decimal(requested_balance)),
                        initial_balance_scope='observed_only_no_original_cli_injection_proven',
                        fee_proof_scope='per_trade_cashflow_recomputation_not_original_config')
    export_version = native.get('freqtrade_version')
    require(export_version is None or export_version == native_version, 'original_export_runtime_version_mismatch')
    return {
        'schema_version': 'original_local_execution_binding_v1',
        'source_sha256': {kind: hashlib.sha256(raw).hexdigest() for kind, raw in source_raw.items()},
        'source_bodies_base64': {kind: base64.b64encode(raw).decode('ascii') for kind, raw in source_raw.items()},
        'freqtrade_version': native_version, 'native_export_version': export_version,
        'native_config_scope': 'original_config_before_cli_overrides',
        'native_execution_settings': settings,
        'native_run_id': meta['run_id'], 'original_local_task_error_bound': True,
        'local_task_error_basename': error_name,
        'input_component_sha256': component_hashes,
        'input_bundle_sha256': input_bundle_sha,
        'original_input_manifest_bound': True, 'original_runtime_audit_bound': True,
        'original_zip_config_strategy_bound': True,
        'original_worker_runtime_identity_proof': 'hub_canonical_claim_and_commit_required_not_inferred_from_current_install',
        'filesystem_timestamp_role': 'exclusion_only_not_custody_proof',
    }
