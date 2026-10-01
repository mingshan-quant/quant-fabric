"""Pure supplied-evidence evaluator. No DB, service, network or restore operation."""
import argparse
import datetime as dt
import json
import re
import sys

HOST = {'hostname': 'cloud-hub-01', 'instance_id': 'i-j6c5p1lit9c8w4oq4wlr',
        'region': 'cn-hongkong', 'public_ip': '47.239.19.85'}
OLD = '345cd2b057a452236de401d3534b8502a7465e8d'
TARGET = 'f97608f178d1ffeca59860195ab7da295f7c8e5f'
GATES = ('runtime_chain', 'target_commit_and_dependencies', 'target_kernel_smoke',
         'qq_custom_guard_and_hook_compatibility', 'r69_policy_and_in_use_cleanup',
         'r70_tail_and_worker_scope_limits', 'current_generation_recovery_drill',
         'fts_space_time_admission_budget', 'writer_inventory_and_start_interlock')


def evidence_pass(value):
    return (isinstance(value, dict) and value.get('status') == 'PASS'
            and isinstance(value.get('evidence_sha256'), str)
            and re.fullmatch('[0-9a-f]{64}', value['evidence_sha256']) is not None)


def evaluate(value, now=None):
    """PASS means input completeness only, never independent runtime attestation."""
    now = now or dt.datetime.now(dt.timezone.utc)
    reasons = []
    if value.get('schema') != 'upgrade_review_evidence_v1':
        reasons.append('EVIDENCE_SCHEMA')
    try:
        observed = dt.datetime.fromisoformat(value['observed_at'].replace('Z', '+00:00'))
        age = (now - observed).total_seconds()
        if not -30 <= age <= 1800:
            reasons.append('EVIDENCE_NOT_FRESH')
    except (KeyError, TypeError, ValueError):
        reasons.append('EVIDENCE_TIME_MISSING')
    if any(value.get('host', {}).get(k) != v for k, v in HOST.items()):
        reasons.append('HOSTGUARD_INCOMPLETE_OR_MISMATCH')
    if value.get('active_commit') != OLD or value.get('target_commit') != TARGET:
        reasons.append('CODE_IDENTITY')
    controller = value.get('controller', {})
    gateway = controller.get('gateway_cgroup')
    own = controller.get('controller_cgroup')
    ancestors = controller.get('ancestor_pids')
    pid = controller.get('gateway_pid')
    separate = (isinstance(gateway, str) and gateway.startswith('/') and gateway != '/'
        and isinstance(own, str) and own.startswith('/') and own != '/'
        and own != gateway and not own.startswith(gateway.rstrip('/') + '/')
        and type(pid) is int and pid > 0 and isinstance(ancestors, list) and bool(ancestors)
        and all(type(p) is int and p > 0 for p in ancestors) and pid not in ancestors
        and evidence_pass(controller.get('out_of_band_recovery_access')))
    if not separate:
        reasons.append('INDEPENDENT_CONTROLLER_NOT_PROVEN')
    for gate in GATES:
        if not evidence_pass(value.get('gates', {}).get(gate)):
            reasons.append('GATE:' + gate)
    state = value.get('recovery', {})
    recovery = 'HOLD_NO_AUTOMATIC_STATE_REWIND'
    if (state.get('all_writers_quiesced') is True and state.get('old_runtime_available') is True
            and evidence_pass(state.get('old_runtime_recovery_smoke'))):
        if state.get('target_opened_shared_state') is False and state.get('shared_state_unchanged_proven') is True:
            recovery = 'CODE_RESTORE_ONLY_CANDIDATE_NO_DB_REWIND'
        elif (state.get('target_opened_shared_state') is True
              and state.get('transaction_writes_only_proven') is True
              and state.get('later_writes') is False
              and state.get('preimage_covers_all_mutated_shared_state') is True
              and evidence_pass(state.get('current_generation_preimage'))
              and state.get('preimage_generation') == state.get('migration_input_generation')
              and isinstance(state.get('preimage_generation'), str) and bool(state['preimage_generation'])
              and state.get('preimage_schema') == 30 and state.get('preimage_fts') == 2):
            recovery = 'MATCHING_GENERATION_RESTORE_REQUIRES_MAIN_CONTROL'
    if reasons:
        recovery = 'HOLD_NO_AUTOMATIC_STATE_REWIND'
    return {'kind': 'SUPPLIED_EVIDENCE_EVALUATION_NOT_RUNTIME_ATTESTATION',
        'preconditions': 'HOLD' if reasons else 'COMPLETE_REQUIRES_MAIN_AUTHORIZATION',
        'reasons': reasons, 'recovery': recovery, 'automatic_action_authorized': False,
        'schema_30_does_not_prove_fts_2_to_3_rollback_safe': True,
        'production_mutated': False, 'formal_acceptance': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence', help='Non-secret JSON path, or - for stdin')
    args = parser.parse_args()
    if args.evidence == '-':
        raw = sys.stdin.buffer.read(65537)
    else:
        with open(args.evidence, 'rb') as stream:
            raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError('EVIDENCE_BYTE_CAP')
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError('EVIDENCE_OBJECT_REQUIRED')
    result = evaluate(value)
    print(json.dumps(result, indent=2))
    return 2 if result['preconditions'] == 'HOLD' else 0


if __name__ == '__main__':
    raise SystemExit(main())
