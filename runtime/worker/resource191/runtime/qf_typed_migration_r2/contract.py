"""Explicit FT8/FT9 task and finite parent-effect contracts, never authority."""
from copy import deepcopy
from pathlib import PureWindowsPath
import hashlib
import json
from qf_typed_engine_r1.source import need

SCHEMA = 'typed_D_parent_effects_contract_r2'
MODE = 'original_typed_FT8_FT9_IO_migration_r2'
RESERVATION_BYTES = 96 * 1024**2
PAYLOAD_LIMIT = 64 * 1024**2
SAFETY_MARGIN_BYTES = RESERVATION_BYTES - PAYLOAD_LIMIT
MAX_FILES = 6
MAX_DIRECTORIES = 32
MAX_METADATA_RECORDS = 44
MAX_RECORD_BYTES = 512 * 1024
MAX_REQUEST_GROWTH = 128 * 1024**2

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
        allow_nan=False).encode()).hexdigest()

def parent_plan(task, scope_sha256, runtime_profile):
    """Finite operation inventory for source review and original reservations.

    Numerical reservation is an engineering plan, not a universal NTFS bound.
    The original owner/source writer must actually enforce this inventory.
    Merely inserting this object into task params is not writer qualification.
    """
    need(type(task) is dict and type(task.get('params')) is dict, 'typed_task_shape')
    p = task['params']
    version = p.get('freqtrade_version', '2026.8')
    need(version in ('2026.8', '2026.9'), 'typed_version')
    result={'schema': SCHEMA, 'mode': MODE, 'task_id': task['task_id'],
        'params_sha256': digest(p), 'scope_sha256': scope_sha256,
        'freqtrade_version': version, 'runtime_profile': runtime_profile,
        'reservation_bytes': RESERVATION_BYTES, 'payload_limit_bytes': PAYLOAD_LIMIT,
        'safety_margin_bytes': SAFETY_MARGIN_BYTES, 'max_created_files': 16 if version=='2026.9' and p.get('D_ft_child_export')=='typed-FT9-finite-backtesting-memory-r5' else MAX_FILES,
        'max_created_directories': MAX_DIRECTORIES, 'max_metadata_records': MAX_METADATA_RECORDS,
        'max_metadata_record_bytes': MAX_RECORD_BYTES,
        'effects': ['original_CP_reserve_STARTED_and_day', 'config_and_exact_inline_strategy',
            'offline_artifact_read_only', 'bounded_native_export_and_audit',
            'cost_request_process_sources_and_capsule', 'bounded_result_evidence_outbox',
            'retained_error_receipt_and_lease_callback'],
        'forbidden': ['install_or_pip', 'auto_download', 'FREQAI', 'unbounded_cache',
            'task_path_override', 'new_stream', 'link_or_reparse', 'C_persistence_fallback',
            'cleanup_refund', 'replay_failed_task'],
        'requires_source_enforced_parent_effects': True, 'allocation_free': False,
        'actual_overshoot_is_failure': True, 'authority': False, 'execution_eligible': False}

    if version=='2026.9' and p.get('D_ft_child_export')=='typed-FT9-finite-backtesting-memory-r5':
        result['schema']='typed_D_parent_effects_contract_r3_ft9_evidence'
        result['effects']=result['effects']+['two_immutable_original_evidence_sidecars_result_ACK_and_exact_sidecar_retirement']
    if p.get('D_ft_child_export') == 'typed-FT9-native-CLI-parent-capture-r19-v1':
        from qf_r19_native_cli_r1.contract import forward_parent_plan
        result = forward_parent_plan(result, task)
    return result

def validate_envelope(task, runtime_profile, native_contract, filename_validator):
    p = task['params']
    need(task.get('task_type', '').lower().replace('-', '_') in
         ('freqtrade_min_backtest', 'freqtrade_backtest_min', 'freqtrade_backtest'), 'typed_task_type')
    need(all(p.get(k) is True for k in ('research_only', 'live_forbidden', 'dry_run_forbidden')),
         'typed_research_only')
    need(p.get('freqtrade_version') == '2026.9' and p.get('runtime_profile') == runtime_profile and
         p.get('native_execution_contract') == native_contract and
         type(p.get('cashflow_evidence_contract')) is dict and
         p['cashflow_evidence_contract'].get('schema') == 'cashflow_evidence_v2' and
         p.get('require_trade_cashflows') is True, 'typed_exact_v2_v3_profile')
    need(type(p.get('deterministic_grant')) is dict and p['deterministic_grant'] and
         type(p.get('deterministic_execution_inputs')) is dict and p['deterministic_execution_inputs'],
         'typed_original_grant_and_inputs_required')
    need(p.get('auto_download_missing_data') is False and type(p.get('research_input_artifact')) is dict,
         'typed_offline_artifact_required')
    need(not any(v for k,v in p.items() if k.startswith('freqai')) and
         p.get('backtest_cache_policy', 'none') == 'none', 'typed_dynamic_writers_forbidden')
    forbidden = ('install_path','repo_dir','venv_path','python_exe','user_data_path','data_path',
        'logs_path','reports_path','strategy_path','strategy_file','strategy_file_url','strategy_url',
        'config_path_override','config_override','argv','cache','cache_policy','runtime_records')
    need(not any(k in p for k in forbidden), 'typed_path_or_command_override')
    timeout = p.get('timeout_seconds')
    need(type(timeout) is int and 1 <= timeout <= 1800, 'typed_bounded_timeout')
    filename_validator(p)
    return deepcopy(p)

def within(path, roots):
    value = PureWindowsPath(path)
    need(value.is_absolute() and value.drive.upper() == 'D:' and '..' not in value.parts,
         'typed_D_path_required')
    need(any(value == PureWindowsPath(root) or PureWindowsPath(root) in value.parents for root in roots),
         'typed_path_outside_original_11_roots')
    return value
