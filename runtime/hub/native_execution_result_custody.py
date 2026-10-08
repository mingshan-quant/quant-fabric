"""Bind a received native-source capsule to its authenticated execution claim.

The canonical index is the authority for receipt identity. Worker-supplied upload
acknowledgements and conformance labels never substitute for these reads.
"""
from pathlib import Path
from datetime import datetime
import math
import re

CLOCK_SKEW_SECONDS = 2


def require(condition, message):
    if not condition:
        raise ValueError('native_execution_custody:' + message)


def identity(value, role):
    require(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', value), role)
    return value


def seconds(value, role):
    require(isinstance(value, str), role)
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(stamp.tzinfo is not None, role)
    return stamp.timestamp()


def receipt_identity(row, node):
    att = row.get('producer_attestation') or {}
    lineage = att.get('lineage') or {}
    require(row.get('node_id') == node and
            ('node_id' not in att or att['node_id'] == node) and
            ('node_id' not in lineage or lineage['node_id'] == node), 'receipt_node')
    require('evidence_id' not in lineage or lineage['evidence_id'] == row.get('evidence_id'),
            'receipt_evidence_identity')
    if 'artifact_binding' in att:
        binding = att['artifact_binding']
        require(isinstance(binding, dict) and binding.get('bound') is True and
                binding.get('hub_computed') is True and
                binding.get('artifact_id') == row.get('stored_as') and
                binding.get('artifact_sha256') == row.get('content_sha256'),
                'receipt_artifact_binding')


def recompute_received(ev, result_index, evidence_indexes, params, claim, root):
    from native_cost_result_custody import requested, recompute_result
    if requested(params):
        # Supplied identities are selectors only; reread the canonical authority.
        return recompute_result(root, result_index['task_id'], result_index['result_id'])
    from qf_native_execution_artifact import (
        ARCHIVE_TYPE, CAPSULE_LIMIT, SCHEMA, execution_window,
        read_bounded, recompute_native_execution, sha,
    )
    require(params.get('require_native_execution_contract_v1') is True, 'not_requested')
    require(params.get('research_only') is True and params.get('candidate_stage') == 'discovery'
            and params.get('live_forbidden') is True and params.get('dry_run_forbidden') is True
            and not params.get('oos_timerange'), 'not_development_scope')
    structured = ev.get('structured_backtest_result') or {}
    reported = structured.get('native_execution_conformance') or {}
    require(reported.get('schema_version') == SCHEMA and reported.get('requested') is True,
            'descriptor_missing')
    task_id = identity(result_index['task_id'], 'task_id')
    claim_id = identity(claim['claim_id'], 'claim_id')
    require(claim.get('task_id') == task_id and claim.get('target_node') == 'local-01',
            'canonical_claim_target')
    receipt_identity(result_index, 'local-01')
    runtime = params['require_cashflow_worker_identity']
    outer = result_index['producer_attestation']
    generation = identity(claim.get('worker_generation'), 'canonical_generation')
    require(outer['runtime_identity'].get('runtime_instance_id') == generation,
            'result_generation_vs_claim')
    command_window = execution_window(ev['backtest_command'])
    claim_start = math.floor(seconds(claim.get('claimed_at'), 'canonical_claim_time'))
    require(command_window[0] >= claim_start - CLOCK_SKEW_SECONDS,
            'execution_predates_claim')
    body_claim = reported.get('producer_claim') or {}
    require(body_claim == {'task_id':task_id, 'claim_id':claim_id, 'worker_generation':generation},
            'reported_claim_mismatch')
    sources = []
    for row in evidence_indexes:
        if row.get('task_id') != task_id or row.get('evidence_type') != ARCHIVE_TYPE:
            continue
        att = row.get('producer_attestation') or {}
        if (att.get('lineage') or {}).get('claim_id') != claim_id:
            continue
        # A replay is evaluated against the history available at its own receipt.
        if int(row['kernel_commit_seq']) >= int(result_index['kernel_commit_seq']):
            continue
        receipt_identity(row, 'local-01')
        require(att.get('attestation_status') == 'VERIFIED' and
                att.get('runtime_identity_match') is True and
                att.get('authenticated_scope') == 'node_bound' and not att.get('conflicts'),
                'source_not_authenticated')
        require((att.get('lineage') or {}).get('task_id') == task_id, 'source_task_mismatch')
        observed = att.get('runtime_identity') or {}
        require(observed.get('runtime_instance_id') == generation, 'source_generation_mismatch')
        require(str(observed.get('worker_version', '')).lstrip('Vv') == runtime['version'] and
                all(observed.get(key) == runtime[key]
                    for key in ('package_hash','source_hash','manifest_identity_hash')),
                'source_runtime_mismatch')
        require(int(claim.get('_v8_commit_seq',0)) < int(row['kernel_commit_seq'])
                < int(result_index['kernel_commit_seq']), 'source_receipt_order')
        receipt_time = seconds(row.get('timestamp'), 'canonical_source_receipt_time')
        require(command_window[1] <= math.ceil(receipt_time) + CLOCK_SKEW_SECONDS,
                'execution_after_source_receipt')
        sources.append(row)
    require(bool(sources), 'source_receipt_missing')
    require(len({row.get('content_sha256') for row in sources}) == 1,
            'conflicting_current_claim_capsules')
    root = Path(root)
    recomputed, refs = None, []
    for row in sources:
        name = row.get('stored_as')
        require(isinstance(name,str) and name not in ('.','..') and
                Path(name).name == name and '/' not in name and '\\' not in name,
                'source_path')
        path = root/'03_evidence/inbox'/name
        raw = read_bounded(path, CAPSULE_LIMIT, 'received_native_capsule')
        require(sha(raw) == row.get('content_sha256'), 'received_bytes_mutated')
        value = recompute_native_execution(raw, params, structured, command_window)
        require(value == reported.get('report'), 'producer_report_not_reproduced')
        require(value.get('conformant') is True, 'resolved_contract_not_conformant')
        require(recomputed is None or recomputed == value, 'replay_recompute_conflict')
        recomputed = value
        refs.append({'path':str(path),'sha256':sha(raw),'evidence_id':row.get('evidence_id'),
                     'kernel_commit_seq':row['kernel_commit_seq']})
    return {'report':recomputed, 'sources':refs, 'hub_recomputed':True,
            'claim_time_bound': {'claimed_at':claim['claimed_at'],
                'worker_generation':generation, 'clock_skew_seconds':CLOCK_SKEW_SECONDS,
                'native_second_resolution':True, 'end_bound':'canonical_source_receipt'},
            'formal_acceptance':False, 'economic_promotion':False}
