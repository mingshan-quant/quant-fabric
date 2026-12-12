"""Recompute authenticated original exports without replaying their economics."""
import base64
import hashlib
import io
import json
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import zipfile

from original_export_custody import (TYPE, ORIGINAL_TASK, TASK_PREFIX, original_custody,
    task_rows, read_received, require, digest)
from qf_research_cashflow import (load_export_bytes, build_cashflow_evidence,
    native_profit_fields_for_json, _unique_object, _invalid_constant, _number)
from development_economic_interpretation import interpretation


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def epoch(value):
    stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    require(stamp.tzinfo is not None, 'audit_timezone')
    return stamp.timestamp()


def resolved_execution_settings(native, params):
    settings = {key: str(_number(native[key], 'native.'+key)) for key in
        ('stake_amount', 'max_open_trades_setting', 'max_open_trades', 'starting_balance')}
    require(native.get('trading_mode') == params['market_type'] and
        native.get('stake_currency') == params['cashflow_evidence_contract']['stake_currency'],
        'native_resolved_market')
    for parameter, field in (('stake_amount', 'stake_amount'), ('max_open_trades', 'max_open_trades_setting')):
        require(Decimal(settings[field]) == _number(params[parameter], 'params.'+parameter),
            'native_resolved_setting:'+field)
    pair_count = len(set(params.get('pairs') or [params['pair']]))
    require(Decimal(settings['max_open_trades']) == min(
        Decimal(settings['max_open_trades_setting']), Decimal(pair_count)),
        'native_resolved_pair_cap')
    requested = params.get('initial_balance')
    requested = None if requested is None else str(_number(requested, 'params.initial_balance'))
    settings.update(source='native_strategy_stats', trading_mode=native['trading_mode'],
        stake_currency=native['stake_currency'], requested_initial_balance=requested,
        starting_balance_matches_requested=(None if requested is None else
            Decimal(settings['starting_balance']) == Decimal(requested)),
        initial_balance_scope='observed_only_no_original_cli_injection_proven',
        fee_proof_scope='per_trade_cashflow_recomputation_not_original_config')
    return settings


def recompute_original(document, archive, request):
    """Pure byte-level replay. No code import, filesystem lookup or external fetch."""
    params = request['original_params']
    strategy = request['strategy']
    require(document.get('schema_version') == 'original_export_recovery_evidence_v1' and
        document.get('result_status') == 'success' and
        document.get('status_ok') is True and document.get('operation') == 'recover' and
        document.get('engine_started') is False and document.get('economic_rerun') is False and
        document.get('external_fetch_allowed') is False and
        document.get('recovery_request_sha256') == digest(request), 'recovered_document_scope')
    claim = document.get('recovery_maintenance_claim') or {}
    require(set(claim) == {'task_id', 'claim_id', 'worker_generation'} and
        claim.get('task_id') == document.get('task_id') and
        all(isinstance(value, str) and re.fullmatch('[A-Za-z0-9_.:-]{1,160}', value)
            for value in claim.values()) and
        claim['claim_id'] != request['original_custody']['claim_id'] and
        claim['worker_generation'] == document.get('recovery_runtime_instance_id'), 'maintenance_body_claim')
    require(document.get('original_custody') == request['original_custody'] and
        document.get('original_params_sha256') == request['original_params_sha256'] and
        document.get('original_identity') == request['original_identity'], 'recovered_original_binding')
    require(sha(archive) == request['export_sha256'] == document.get('original_export_sha256') and
        document.get('original_export_basename') == request['export_basename'], 'original_archive_pin')
    audit = document.get('original_execution_audit') or {}
    pins = request['local_audit_pins']
    bodies = audit.get('source_bodies_base64') or {}
    fields = {'local_task_error','input_manifest','input_materialization','metadata_bundle',
        'metadata_runtime_audit','export_metadata','native_config','embedded_strategy'}
    require(set(bodies) == set(pins) == fields and audit.get('source_sha256') == pins, 'audit_source_set')
    decoded = {}
    for name, value in bodies.items():
        require(isinstance(value, str) and len(value) <= 12*1024*1024, 'audit_source_size')
        raw = base64.b64decode(value, validate=True)
        require(sha(raw) == pins[name], 'audit_source_bytes:'+name)
        decoded[name] = raw
    require(sha(decoded['embedded_strategy']) == params['strategy_artifact_sha256'], 'original_strategy_bytes')
    docs = {name:json.loads(raw, object_pairs_hook=_unique_object,
                           parse_constant=_invalid_constant)
            for name,raw in decoded.items() if name != 'embedded_strategy'}
    require(all(isinstance(value, dict) for value in docs.values()), 'audit_source_objects')
    artifact = params['research_input_artifact']
    require(sha(decoded['input_manifest']) == artifact['manifest_sha256'] and
        docs['input_materialization'].get('task_id') == ORIGINAL_TASK and
        docs['input_materialization'].get('consumer_node') == 'local-01' and
        docs['input_materialization'].get('bundle_sha256') == artifact['bundle_sha256'] and
        docs['input_manifest'].get('research_identity') == artifact['research_identity'], 'original_input_audit')
    component_pins = {v['artifact_path']:v['sha256'] for v in docs['input_manifest']['components']}
    require(component_pins == audit.get('input_component_sha256') and
        audit.get('input_bundle_sha256') == artifact['bundle_sha256'], 'original_component_audit')
    contract = params['deterministic_validator_metadata']
    native_audit = docs['metadata_runtime_audit']
    require(sha(decoded['metadata_bundle']) == contract['bundle_sha256'] and
        native_audit.get('bundle_sha256') == contract['bundle_sha256'] and
        native_audit.get('contract_sha256') == contract['execution_contract_sha256'] and
        native_audit.get('status') == 'installed' and
        native_audit.get('network_block') == 'ccxt_sync_and_async_fetch_for_binanceusdm' and
        native_audit.get('freqtrade_version') == contract['freqtrade_version_expected'] ==
            params['cashflow_evidence_contract']['freqtrade_version'], 'original_offline_runtime_audit')
    lower = epoch('2026-09-09T08:15:20Z')
    upper = epoch('2026-09-09T08:15:45.615061Z')
    error = docs['local_task_error']
    require(error.get('task_id') == ORIGINAL_TASK and
        error.get('error') == 'Object of type Decimal is not JSON serializable' and
        lower <= epoch(error.get('timestamp')) <= upper and
        lower <= epoch(native_audit.get('installed_at')) <= upper, 'original_time_and_error')
    config = docs['native_config']
    require(config.get('trading_mode') == params['market_type'] and
        config.get('stake_currency') == params['cashflow_evidence_contract']['stake_currency'] and
        sorted((config.get('exchange') or {}).get('pair_whitelist') or []) == sorted(params.get('pairs') or [params['pair']]),
        'native_config_market')
    basename = Path(request['export_basename']).stem
    with zipfile.ZipFile(io.BytesIO(archive)) as reader:
        require(len(reader.infolist()) <= 128 and len(reader.namelist()) == len(set(reader.namelist())), 'native_zip_members')
        for kind,name in (('native_config',basename+'_config.json'),
                          ('embedded_strategy',basename+'_'+strategy+'.py')):
            info = reader.getinfo(name)
            require(info.file_size == len(decoded[kind]) and info.file_size <= 1024*1024, 'native_zip_audit_size')
            require(reader.read(info) == decoded[kind], 'native_zip_audit_binding')
    native = load_export_bytes(archive, True)
    require(isinstance(native.get('strategy'), dict) and set(native['strategy']) == {strategy} and
        set(docs['export_metadata']) == {strategy}, 'native_exact_strategy_set')
    value = native['strategy'][strategy]
    settings = resolved_execution_settings(value, params)
    require(audit.get('native_config_scope') == 'original_config_before_cli_overrides' and
        audit.get('native_execution_settings') == settings, 'resolved_execution_settings_binding')
    require(_number(params['fee'], 'params.fee') ==
        _number(params['cashflow_evidence_contract']['fee_rate_per_leg'], 'contract.fee'),
        'original_fee_contract')
    metadata = docs['export_metadata'][strategy]
    require(isinstance(metadata.get('run_id'), str) and
        re.fullmatch('[0-9a-f]{40,64}', metadata['run_id']), 'native_run_id_required')
    require(value.get('strategy_name') == strategy and value.get('timerange') == params['timerange'] and
        value.get('timeframe') == params['timeframe'] and
        lower <= float(value['backtest_run_start_ts']) <= float(value['backtest_run_end_ts']) <= upper and
        float(metadata['backtest_start_time']) == float(value['backtest_run_start_ts']) and
        metadata['run_id'] == audit.get('native_run_id'), 'native_original_execution_identity')
    cash = build_cashflow_evidence(native, strategy, params)
    structured = document.get('structured_backtest_result') or {}
    require(structured.get('native_profit_fields') == native_profit_fields_for_json(value) and
        type(structured.get('total_trades')) is int and
        structured['total_trades'] == value.get('total_trades'), 'native_summary_binding')
    # The existing Worker summary uses float; the raw native field stays lossless.
    require(_number(structured.get('profit_total_abs'), 'summary.profit_total_abs') ==
        _number(float(_number(value.get('profit_total_abs'), 'native.profit_total_abs')),
                'native.summary_float'), 'native_summary_scalar_binding')
    supplied = structured.get('trade_cashflow_evidence')
    require(cash == supplied, 'independent_recompute_not_equal_received')
    return cash


def recovered_outcome(program, root):
    if program.get('program_id') != 'carry-cashflow-development-20260909-v6':
        return None
    original, _ = original_custody(root)
    recovered = None
    for attempt in range(1, 4):
        history = task_rows(root, TASK_PREFIX+'recover-'+str(attempt).zfill(3))
        tasks = [v for p,v in history if p.endswith('/tasks.jsonl')]
        indexes = [v for p,v in history if p.endswith('/evidence_index.jsonl')]
        if not tasks:
            continue
        task = tasks[-1]
        params = task.get('params') or {}
        require(params.get('original_params') == original['params'], 'recovery_original_params_changed')
        for index in indexes:
            if index.get('evidence_type') != TYPE:
                continue
            document,_ = read_received(root,index,history,TYPE)
            if not document.get('status_ok'):
                continue
            att = index['producer_attestation']
            claim = document.get('recovery_maintenance_claim') or {}
            require(claim.get('claim_id') == att['lineage']['claim_id'] and
                claim.get('task_id') == index['task_id'] and
                claim.get('worker_generation') == att['runtime_identity']['runtime_instance_id'],
                'maintenance_authenticated_body_claim')
            matches = [row for row in indexes if row.get('evidence_type') == 'freqtrade_original_export_archive' and
                row.get('content_sha256') == params.get('export_sha256') and
                (row.get('producer_attestation') or {}).get('lineage',{}).get('claim_id') ==
                    (index.get('producer_attestation') or {}).get('lineage',{}).get('claim_id')]
            require(bool(matches), 'archive_current_claim_receipt_missing')
            archive,archive_index = read_received(root,matches[0],history,'freqtrade_original_export_archive')
            cash = recompute_original(document,archive,params)
            reference = dict(path=str(Path(root)/'03_evidence/inbox'/index['stored_as']),sha256=index['content_sha256'],
                evidence_id=index.get('evidence_id'),kernel_commit_seq=index['kernel_commit_seq'],
                archive_evidence_id=archive_index.get('evidence_id'),archive_sha256=sha(archive),
                original_execution_task_id=ORIGINAL_TASK,maintenance_task_id=task['task_id'],
                new_economic_execution=False,hub_arithmetic_recomputed=True,formal_acceptance=False)
            reference['native_execution_settings'] = document['original_execution_audit']['native_execution_settings']
            reference['development_interpretation'] = interpretation(document['structured_backtest_result'],
                original['params'], 'DEVELOPMENT_ONLY', None, {}, index, document)
            if recovered:
                require(recovered[0] == cash, 'conflicting_original_recovery')
            else:
                recovered = cash,reference
    return recovered
