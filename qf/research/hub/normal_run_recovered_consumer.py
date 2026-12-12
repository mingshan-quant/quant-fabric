"""Read-only recovered projection of an existing development execution.

Maintenance custody is supplied by normal_run_recovery_custody. Original task,
claim, result, charges and received bytes remain immutable. This module does not
admit tasks, run a Worker, interpret stdout, relax parsers or grant acceptance.
"""
import base64
import hashlib
import json
import math
from pathlib import Path
import time

from development_economic_interpretation import development_scope, interpretation, validated_cashflow
from native_execution_result_custody import CLOCK_SKEW_SECONDS, seconds
from qf_native_execution_artifact import (
    execution_window, json_object, read_capsule, recompute_native_execution, sha,
)
from qf_research_cashflow import build_cashflow_evidence, load_export_bytes, native_profit_fields_for_json


def require(ok, reason):
    if not ok:
        raise ValueError('normal_recovered_consumer:' + reason)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def deadline_check(deadline):
    require(deadline is None or time.monotonic() < deadline, 'deadline')


def eligible(task, evidence):
    params = task.get('params') or {}
    command = evidence.get('backtest_command') or {}
    return bool(task.get('task_type') == 'freqtrade_min_backtest'
                and task.get('status') in {'partial', 'success', 'completed'}
                and development_scope(params) and params.get('candidate_stage') == 'discovery'
                and params.get('require_native_execution_contract_v1') is True
                and params.get('require_trade_cashflows') is True
                and params.get('live_forbidden') is True and params.get('dry_run_forbidden') is True
                and type(command.get('returncode')) is int and command['returncode'] == 0
                and command.get('timeout') is False and command.get('preflight_blocked') is not True)


def structured_projection(export, params):
    """Only fields required by the existing native and development consumers.

Float summary projections match Worker extraction; lossless native fields and
cashflow remain separate. No reported success or fallback defaults are used.
"""
    strategy = params['strategy_class']
    native = export['strategy'][strategy]
    cash = build_cashflow_evidence(export, strategy, params)
    require(cash.get('status') == 'VALID' and cash.get('valid') is True
            and cash.get('complete') is True, 'cashflow_not_valid')
    pct = (float(native['profit_total_pct']) if native.get('profit_total_pct') is not None
           else float(native['profit_total']) * 100)
    result = {'strategy': strategy, 'pairs': native['pairlist'], 'timeframe': native['timeframe'],
              'timerange': native['timerange'], 'total_trades': native['total_trades'],
              'profit_total_abs': float(native['profit_total_abs']), 'profit_total_pct': pct,
              'native_profit_fields': native_profit_fields_for_json(native),
              'trade_cashflow_evidence': cash}
    validated_cashflow(result, params)
    return result


def recovered_outcome(program, task, original_index, evidence, root, *, deadline_monotonic=None):
    """Return (cashflow, reference), or None when no completed recovery exists.

Only the established one-step recovery identity discovered by the custody API is
used. An authenticated but invalid capsule raises; it never becomes a success.
"""
    if not eligible(task, evidence):
        return None
    deadline_check(deadline_monotonic)
    root = Path(root)
    params = task['params']
    require(params.get('research_program_id') == program['program_id']
            and params.get('research_program_sha256') == digest(program), 'program_binding')
    trials = [t for t in program['trials'] if t['trial_id'] == params.get('research_program_trial_id')]
    require(len(trials) == 1 and params.get('research_semantic_sha256') == digest(trials[0]['research_identity']),
            'trial_semantic_binding')
    require(original_index.get('task_id') == task['task_id']
            and original_index.get('evidence_type') == 'freqtrade_min_backtest', 'original_index_scope')
    import normal_run_recovery_custody as custody
    request = custody.request_for(root, task['task_id'], original_index['content_sha256'])
    require(digest(request['original_task']) == digest({k: task[k] for k in custody.FIELDS}),
            'canonical_task_projection')
    require(request['hub_evidence']['evidence_id'] == original_index.get('evidence_id')
            and request['hub_evidence']['commit_seq'] == original_index.get('kernel_commit_seq'),
            'canonical_original_index')
    raw = base64.b64decode(request['original_evidence_base64'], validate=True)
    original = json.loads(raw)
    require(digest(original) == digest(evidence), 'canonical_original_body')
    request['operation'] = 'recover'
    recovery_id = custody.task_id_for(request)
    rows = custody.history(root, recovery_id)
    maintenance_tasks = [v for path, v in rows if path.endswith('/tasks.jsonl')]
    if not rows or (maintenance_tasks and maintenance_tasks[-1].get('status')
                    not in {'success', 'completed'}):
        return None
    deadline_check(deadline_monotonic)
    recovered = custody.recovered_sources(root, task['task_id'], original_index['content_sha256'])
    require(recovered is not None, 'recovery_disappeared')
    capsule, receipt, receipt_index = recovered
    deadline_check(deadline_monotonic)
    require(receipt_index.get('task_id') == recovery_id
            and receipt.get('original_task_id') == task['task_id']
            and receipt.get('original_claim') == {k: request['original_claim'][k]
                                                 for k in ('task_id', 'claim_id', 'worker_generation')}
            and receipt.get('hub_evidence') == request['hub_evidence']
            and receipt.get('hub_result') == request['hub_result'], 'recovery_original_binding')
    binding = {k: v for k, v in request.items() if k not in {'operation', 'source_pins', 'inventory_reference'}}
    require(receipt.get('original_binding_sha256') == digest(binding)
            and receipt.get('engine_started') is False and receipt.get('economic_rerun') is False
            and receipt.get('model_called') is False and receipt.get('external_fetch_allowed') is False,
            'source_only_receipt')
    source, parts = read_capsule(capsule)
    pins = receipt.get('source_pins') or {}
    require(pins.get('capsule') == sha(capsule) and pins.get('hub_evidence') == sha(raw)
            and pins.get('native_zip') == source['worker_observed_native_zip_sha256']
            and receipt.get('export_basename') == source['worker_observed_native_zip_basename']
            and all(pins.get(key) == sha(parts[name]) for key, name in (
                ('stats', 'stats.json'), ('export_metadata', 'export_metadata.json'),
                ('embedded_strategy', 'strategy.py'), ('runtime_audit', 'runtime_audit.json'))),
            'source_pin_binding')
    command = original['backtest_command']
    window = execution_window(command)
    require(window == source['execution_window_seconds'] == receipt.get('execution_window_seconds')
            and receipt.get('original_command_window') == {k: command[k]
                                                         for k in ('started_at', 'finished_at', 'returncode')},
            'original_command_window')
    require(window[0] >= math.floor(seconds(request['original_claim']['claimed_at'], 'claim_time')) - CLOCK_SKEW_SECONDS
            and window[1] <= math.ceil(seconds(request['hub_evidence']['received_at'], 'receipt_time')) + CLOCK_SKEW_SECONDS,
            'original_claim_time_bound')
    artifact = original.get('research_input_artifact') or {}
    expected = params['research_input_artifact']
    require(artifact.get('ok') is True and all(artifact.get(k) == expected[k] for k in
            ('artifact_id', 'artifact_version', 'bundle_sha256', 'manifest_sha256', 'research_identity')),
            'original_input_identity')
    metadata = original.get('deterministic_validator_metadata') or {}
    require(metadata.get('runtime_audit_valid') is True
            and metadata.get('execution_contract_sha256') == params['execution_contract_sha256']
            and metadata.get('runtime_audit') == json_object(parts['runtime_audit.json']),
            'original_runtime_audit_binding')
    require(original.get('timerange') == params['timerange']
            and original.get('external_fetch_allowed') is False, 'original_window_network')
    structured = structured_projection(load_export_bytes(parts['stats.json']), params)
    report = recompute_native_execution(capsule, params, structured, window)
    require(report.get('conformant') is True and len(report.get('checks', {})) == 8
            and all(v.get('quality') == 'MATCH' for v in report['checks'].values()), 'native_not_conformant')
    cash = structured['trade_cashflow_evidence']
    require(report.get('cashflow_sha256') == cash['canonical_sha256']
            and report.get('cashflow_status') == 'VALID', 'native_cashflow_binding')
    deadline_check(deadline_monotonic)
    reference = {
        'path': str(root / '03_evidence/inbox' / receipt_index['stored_as']),
        'sha256': receipt_index['content_sha256'], 'evidence_id': receipt_index['evidence_id'],
        'kernel_commit_seq': receipt_index['kernel_commit_seq'],
        'development_interpretation': interpretation(structured, params, 'DEVELOPMENT_ONLY', None, {},
                                                     original_index, original),
        'native_execution_conformance': {'report': report, 'hub_recomputed': True,
                                        'formal_acceptance': False, 'economic_promotion': False},
        'recovered_projection': {
            'schema_version': 'normal_run_recovered_development_projection_v1',
            'original_task_id': task['task_id'], 'original_trial_id': params['research_program_trial_id'],
            'original_evidence_id': original_index['evidence_id'], 'original_sha256': sha(raw),
            'original_result_status': original['result_status'], 'original_records_unchanged': True,
            'maintenance_task_id': recovery_id, 'source_pins': pins,
            'structured_projection': structured,
            'projection_sha256': digest({'structured': structured, 'native': report, 'source_pins': pins}),
            'economic_execution_increment': 0, 'budget_refund': 0, 'independent_mechanism_increment': 0,
            'formal_acceptance': False, 'oos_promotion_eligible': False, 'live_trading_authorized': False,
            'native_zip_scope': 'WORKER_OBSERVED_HASH_ONLY_FILTERED_CAPSULE_NOT_FULL_ZIP',
        },
    }
    return cash, reference
