"""Source-only v2 companion for the existing authenticated maintenance task.

No dispatch, upload, writes, engine calls or acceptance. Hub authenticates the
original task/claim; Worker checks retained evidence and exact native sources.
Historical original_export_recovery_request_v1 is deliberately not handled here.
"""
from datetime import datetime
from decimal import Decimal
import base64
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re

from qf_native_execution_artifact import (
    ARCHIVE_LIMIT, AUDIT_LIMIT, AUDIT_KEYS, META_LIMIT, archive_parts,
    execution_window, json_object, make_capsule, read_bounded, sha,
)
from qf_research_cashflow import _unique_object, _invalid_constant

SCHEMA = 'normal_run_source_recovery_request_v2'
EVIDENCE_SCHEMA = 'normal_run_source_recovery_evidence_v2'
CAPSULE_TYPE = 'freqtrade_normal_run_recovered_sources'
TASK_FIELDS = ('task_id', 'task_type', 'target_node', 'params',
               'require_worker_version', 'required_capabilities')
CLAIM_FIELDS = ('task_id', 'claim_id', 'worker_generation')
HASH = re.compile('[0-9a-f]{64}')
IDENTITY = re.compile('[A-Za-z0-9_-][A-Za-z0-9_.-]{0,159}')
REF_ID = re.compile('[A-Za-z0-9_.:-]{1,180}')


def require(ok, reason):
    if not ok:
        raise ValueError('normal_source_recovery:' + reason)


def digest(value):
    return sha(json.dumps(value, ensure_ascii=True, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode())


def stamp(value):
    require(isinstance(value, str), 'timestamp')
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(result.tzinfo is not None, 'timestamp_timezone')
    return result.timestamp()


def projection(task):
    return {key: task[key] for key in TASK_FIELDS}


def maintenance_task_id(request):
    return 'normal-source-recovery-' + request['operation'] + '-' + digest(request)


def original_bytes(request):
    encoded = request.get('original_evidence_base64')
    require(isinstance(encoded, str) and 0 < len(encoded) <= 4 * ((2 * 1024 * 1024 + 2) // 3),
            'original_body_transport_bound')
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, UnicodeError):
        raise ValueError('normal_source_recovery:original_body_base64') from None
    require(0 < len(raw) <= 2 * 1024 * 1024 and sha(raw) == request['hub_evidence']['sha256'],
            'hub_raw_hash')
    require(base64.b64encode(raw).decode('ascii') == encoded, 'canonical_base64_required')
    return raw


def validate_request(request, node_id, maintenance_claim=None):
    keys = {'schema_version', 'operation', 'original_task', 'original_task_sha256',
            'original_claim', 'hub_evidence', 'hub_result', 'original_evidence_base64'}
    pinned = 'source_pins' in request or 'inventory_reference' in request
    if pinned:
        keys |= {'source_pins', 'inventory_reference'}
    require(set(request) == keys and request.get('schema_version') == SCHEMA
            and request.get('operation') in {'inventory', 'recover'}
            and (not pinned or request['operation'] == 'recover'), 'closed_request_schema')
    task, claim = request['original_task'], request['original_claim']
    require(isinstance(task, dict) and set(task) == set(TASK_FIELDS)
            and task['task_type'] == 'freqtrade_min_backtest' and task['target_node'] == node_id,
            'original_normal_task')
    require(isinstance(task['task_id'], str) and IDENTITY.fullmatch(task['task_id']), 'task_id')
    require(digest(task) == request['original_task_sha256'], 'original_task_hash')
    require(set(claim) == {*CLAIM_FIELDS, 'claimed_at', 'commit_seq', 'commit_sha256'}
            and claim['task_id'] == task['task_id'], 'original_claim_fields')
    for value in (claim['claim_id'], claim['worker_generation']):
        require(isinstance(value, str) and REF_ID.fullmatch(value), 'original_claim_identity')
    if maintenance_claim is not None:
        require(set(maintenance_claim) == set(CLAIM_FIELDS)
                and all(isinstance(value, str) and REF_ID.fullmatch(value) for value in maintenance_claim.values())
                and maintenance_claim['task_id'] == maintenance_task_id(request)
                and maintenance_claim['task_id'] != task['task_id']
                and maintenance_claim['claim_id'] != claim['claim_id'], 'distinct_maintenance_claim')
    evidence, result = request['hub_evidence'], request['hub_result']
    require(set(evidence) == {'evidence_id', 'sha256', 'commit_seq', 'received_at'}, 'evidence_reference')
    require(set(result) == {'result_id', 'commit_sha256', 'commit_seq', 'received_at', 'status'}
            and result['status'] in {'partial', 'success', 'completed'}, 'original_result_reference')
    require(all(type(x['commit_seq']) is int for x in (claim, evidence, result))
            and 0 < claim['commit_seq'] < evidence['commit_seq'] < result['commit_seq'], 'canonical_order')
    require(all(isinstance(value, str) and HASH.fullmatch(value) for value in
                (claim['commit_sha256'], evidence['sha256'], result['commit_sha256'])), 'canonical_hashes')
    require(all(isinstance(value, str) and REF_ID.fullmatch(value)
                for value in (evidence['evidence_id'], result['result_id'])), 'canonical_ids')
    original_bytes(request)
    require(stamp(claim['claimed_at']) <= stamp(evidence['received_at']) <= stamp(result['received_at']),
            'canonical_times')
    p = task['params']
    require(isinstance(p, dict) and p.get('research_only') is True
            and p.get('candidate_stage') == 'discovery' and p.get('live_forbidden') is True
            and p.get('dry_run_forbidden') is True and not p.get('oos_timerange')
            and p.get('require_trade_cashflows') is True and p.get('require_native_execution_contract_v1') is True
            and (p.get('cashflow_evidence_contract') or {}).get('evidence_class') == 'development',
            'development_only')
    artifact, metadata = p.get('research_input_artifact') or {}, p.get('deterministic_validator_metadata') or {}
    require(artifact.get('source_mode') == 'hub_prepared_offline', 'offline_input')
    for value in (artifact.get('manifest_sha256'), artifact.get('bundle_sha256'),
                  p.get('strategy_artifact_sha256'), p.get('strategy_contract_sha256'),
                  p.get('execution_contract_sha256'), metadata.get('bundle_sha256')):
        require(isinstance(value, str) and HASH.fullmatch(value), 'original_input_hash')
    require(metadata.get('execution_contract_sha256') == p['execution_contract_sha256'], 'execution_contract')
    require(isinstance(p.get('strategy_class'), str)
            and re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,127}', p['strategy_class']), 'strategy_class')
    if pinned:
        inventory = request['inventory_reference']
        require(set(inventory) == {'task_id', 'claim_id', 'evidence_id', 'sha256'}
                and all(isinstance(inventory[k], str) and REF_ID.fullmatch(inventory[k])
                        for k in ('task_id', 'claim_id', 'evidence_id'))
                and isinstance(inventory['sha256'], str) and HASH.fullmatch(inventory['sha256'])
                and inventory['task_id'] != task['task_id'] and inventory['claim_id'] != claim['claim_id']
                and (maintenance_claim is None or (inventory['task_id'] != maintenance_claim['task_id']
                     and inventory['claim_id'] != maintenance_claim['claim_id'])),
                'distinct_inventory_reference')
        require(isinstance(request['source_pins'], dict), 'inventory_pins_required')
    return task, claim, p


def object_bytes(raw):
    value = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    require(isinstance(value, dict), 'object_required')
    return value


def recover_sources(request, *, node_id, maintenance_claim, results_root, evidence_root):
    """Return (safe receipt, capsule bytes or None); inventory never returns bodies.

    Roots are trusted Worker layout, never request fields. Hub proves original
    task/claim custody; no retained local task state is assumed or reconstructed.
    """
    require(isinstance(maintenance_claim, dict), 'current_maintenance_claim_required')
    task, claim, params = validate_request(request, node_id, maintenance_claim)
    hub_evidence_bytes = original_bytes(request)
    original = object_bytes(hub_evidence_bytes)
    evidence_dir = Path(evidence_root).absolute()
    evidence_path = PureWindowsPath(original.get('evidence_file') or '')
    require(re.fullmatch('freqtrade_min_backtest_' + re.escape(node_id) + r'_\d{8}T\d{6}Z\.json',
                             evidence_path.name), 'exact_original_evidence_file')
    local_evidence_bytes = read_bounded(evidence_dir / evidence_path.name, 2 * 1024 * 1024,
                                        'original_local_evidence')
    local = object_bytes(local_evidence_bytes)
    # The established finalizer adds only these upload annotations after sending.
    annotations = {'evidence_upload', 'evidence_id'}
    original_projection = {k: v for k, v in original.items() if k not in annotations}
    local_projection = {k: v for k, v in local.items() if k not in annotations}
    require(digest(local_projection) == digest(original_projection),
            'local_evidence_vs_received')
    require(original.get('task_id') == task['task_id'] and original.get('task_type') == task['task_type']
            and original.get('node_id') == node_id and original.get('result_status') == request['hub_result']['status']
            and original.get('external_fetch_allowed') is False, 'original_evidence_scope')
    command = original.get('backtest_command') or {}
    require(type(command.get('returncode')) is int and command['returncode'] == 0
            and command.get('timeout') is False and command.get('preflight_blocked') is not True
            and isinstance(command.get('command'), str) and 'backtesting' in command['command']
            and not command['command'].startswith('not_executed'), 'actual_engine_completed_required')
    start, end = stamp(command['started_at']), stamp(command['finished_at'])
    require(stamp(claim['claimed_at']) - 2 <= start <= end
            <= stamp(request['hub_evidence']['received_at']) + 2, 'original_command_window')
    for key in ('strategy_class', 'pair', 'timeframe', 'timerange'):
        require(original.get(key) == params.get(key), 'original_dimensions')
    artifact = original.get('research_input_artifact') or {}
    require(artifact.get('ok') is True and all(artifact.get(k) == params['research_input_artifact'].get(k)
            for k in ('bundle_sha256', 'manifest_sha256', 'research_identity')), 'original_input_evidence')
    root = Path(results_root).absolute()
    run = root / 'quant_fabric_structured' / task['task_id']
    recorded = PureWindowsPath(original.get('backtest_result_file') or '')
    require(recorded.parent.parts[-2:] == ('quant_fabric_structured', task['task_id'])
            and PureWindowsPath(original.get('backtest_results_dir') or '').parts[-2:] ==
                ('quant_fabric_structured', task['task_id'])
            and '..' not in recorded.parts,
            'exact_original_run_directory')
    basename = recorded.name
    require(re.fullmatch(r'backtest-result-(?:\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}|'
                         + re.escape(task['task_id']) + r')\.zip', basename), 'export_basename')
    archive = read_bounded(run / basename, ARCHIVE_LIMIT, 'original_archive')
    stats, embedded = archive_parts(archive, basename, params['strategy_class'])
    require(sha(embedded) == params['strategy_artifact_sha256'], 'embedded_strategy_hash')
    metadata_raw = read_bounded((run / basename).with_suffix('.meta.json'), META_LIMIT, 'original_metadata')
    metadata = json_object(metadata_raw)
    meta = metadata.get(params['strategy_class'])
    require(set(metadata) == {params['strategy_class']} and isinstance(meta, dict)
            and isinstance(meta.get('run_id'), str) and re.fullmatch('[0-9a-f]{40,64}', meta['run_id']),
            'original_native_run_id')
    window = execution_window(command)
    require(type(meta.get('backtest_start_time')) in (int, float, Decimal), 'native_start_type')
    require(window[0] <= meta['backtest_start_time'] <= window[1]
            and meta.get('timeframe') == params['timeframe'], 'native_metadata_command_window')
    contract = params['deterministic_validator_metadata']
    seed = '\x00'.join((str(run), contract['bundle_sha256'].lower(), contract['execution_contract_sha256'].lower()))
    audit_path = root / '.qf_meta' / sha(seed.encode())[:24] / 'runtime_audit.json'
    audit_raw = read_bounded(audit_path, AUDIT_LIMIT, 'original_offline_audit')
    audit = json_object(audit_raw)
    require(set(audit) <= AUDIT_KEYS and audit.get('status') == 'installed'
            and audit.get('schema_version') == 'freqtrade_offline_metadata_runtime_audit_v1'
            and audit.get('bundle_sha256') == contract['bundle_sha256']
            and audit.get('contract_sha256') == contract['execution_contract_sha256']
            and audit.get('network_block') == 'ccxt_sync_and_async_fetch_for_binanceusdm'
            and audit.get('freqtrade_version') == contract.get('freqtrade_version_expected')
            and start <= stamp(audit.get('installed_at')) <= end, 'offline_audit_original_window')
    observed = original.get('deterministic_validator_metadata') or {}
    require(observed.get('runtime_audit_valid') is True and observed.get('runtime_audit') == audit,
            'offline_audit_received_binding')
    # Deliberately do NOT call load_export_bytes, metrics or cashflow parsers.
    snapshot = {'archive': archive, 'basename': basename, 'stats': stats,
                'embedded': embedded, 'metadata': metadata_raw}
    capsule = make_capsule(snapshot, audit_raw, window)
    pins = {name: sha(raw) for name, raw in {
        'local_evidence': local_evidence_bytes,
        'hub_evidence': hub_evidence_bytes, 'native_zip': archive, 'stats': stats,
        'export_metadata': metadata_raw, 'embedded_strategy': embedded,
        'runtime_audit': audit_raw, 'capsule': capsule}.items()}
    if 'source_pins' in request:
        require(request['source_pins'] == pins, 'inventory_pin_drift')
    base = {k: v for k, v in request.items() if k not in {'operation', 'source_pins', 'inventory_reference'}}
    receipt = {'schema_version': EVIDENCE_SCHEMA, 'operation': request['operation'],
        'status': 'SOURCE_INVENTORY' if request['operation'] == 'inventory' else 'SOURCE_CAPSULE_READY',
        'request_sha256': digest(request), 'original_binding_sha256': digest(base),
        'original_evidence_projection_sha256': digest(original_projection),
        'original_task_id': task['task_id'], 'original_claim': {k: claim[k] for k in CLAIM_FIELDS},
        'maintenance_claim': dict(maintenance_claim), 'hub_evidence': request['hub_evidence'],
        'hub_result': request['hub_result'], 'source_pins': pins, 'export_basename': basename,
        'capsule_bytes': len(capsule), 'capsule_evidence_type': CAPSULE_TYPE,
        'original_command_window': {k: command[k] for k in ('started_at', 'finished_at', 'returncode')},
        'execution_window_seconds': window, 'parser_repaired': False, 'semantic_parse_performed': False,
        'engine_started': False, 'economic_rerun': False, 'model_called': False,
        'external_fetch_allowed': False, 'independent_acceptance': False,
        'custody_status': 'HUB_ASSERTIONS_REQUIRE_CANONICAL_VERIFICATION_OF_BOTH_CLAIMS',
        'native_zip_scope': 'WORKER_OBSERVED_HASH_ONLY_FILTERED_CAPSULE_NOT_FULL_ZIP'}
    if 'inventory_reference' in request:
        receipt['inventory_reference'] = request['inventory_reference']
    return receipt, capsule if request['operation'] == 'recover' else None
