"""Admission guard for the existing v81 producer and Windows consumer contract.

No scheduler, task writer, outcome reader, or new research authority lives here.
Existing admitted tasks are untouched; new requests must match a live precommit.
"""
import hashlib
import json
import math
import re
from datetime import datetime

CONTRACT = 'v81_blind_admission_parity_v1'
FIELDS = ('relative_basis_z', 'relative_taker_flow_z', 'relative_oi_change_z', 'lagged_relative_return_z')
FORBIDDEN = ('subsequent_return', 'forward_return', 'future_return', 'realized_return',
             'profit', 'pnl', 'outcome', 'target_label', 'trade_result')
PINNED_FIELDS = ('protocol', 'input_artifact', 'allowed_operators', 'allowed_responses',
                 'allowed_horizons_hours', 'validation_escrow_sha256', 'challenge_nonce', 'research_request')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def positive_int(value):
    return type(value) is int and value > 0


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def leakage_paths(value, path='$'):
    found = []
    if isinstance(value, dict):
        for key, child in value.items():
            name = str(key).strip().lower().replace('-', '_')
            subpath = path + '.' + str(key)
            if name.startswith('ret_') or any(word in name for word in FORBIDDEN):
                found.append(subpath)
            else:
                found.extend(leakage_paths(child, subpath))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(leakage_paths(child, '%s[%d]' % (path, index)))
    return found


def request_errors(params):
    errors = []
    if not isinstance(params, dict):
        return ['params_not_object']
    if params.get('research_only') is not True or params.get('trading_forbidden') is not True:
        errors.append('research_only_trading_forbidden_required')
    if params.get('protocol') != 'v81_blind_hypothesis_v1':
        errors.append('protocol_invalid')
    if not isinstance(params.get('challenge_nonce'), str) or not params['challenge_nonce'].strip():
        errors.append('challenge_nonce_missing')
    if not re.fullmatch('[0-9a-f]{64}', str(params.get('validation_escrow_sha256') or '')):
        errors.append('escrow_identity_invalid')
    operators = params.get('allowed_operators')
    ids = []
    if not isinstance(operators, list) or not operators:
        errors.append('allowed_operators_required')
    else:
        for operator in operators:
            if not isinstance(operator, dict) or any(not isinstance(operator.get(k), str) or not operator[k].strip()
                  for k in ('operator_id', 'economic_axis', 'trigger', 'event_sign')):
                errors.append('allowed_operator_contract_invalid')
            else:
                ids.append(operator['operator_id'])
        if len(set(ids)) != len(ids):
            errors.append('duplicate_operator_identity')
    responses = params.get('allowed_responses')
    if not isinstance(responses, list) or not responses or any(x not in ('continuation', 'reversal') for x in responses):
        errors.append('response_space_incompatible_with_evaluator')
    horizons = params.get('allowed_horizons_hours')
    if not isinstance(horizons, list) or not horizons or any(not positive_int(x) or x not in (1, 4, 12) for x in horizons):
        errors.append('horizon_space_incompatible_with_precommit')
    artifact = params.get('input_artifact')
    if not isinstance(artifact, dict):
        return sorted(set(errors + ['input_artifact_not_object']))
    if artifact.get('fixture_id') or artifact.get('is_fixture') is True:
        errors.append('fixture_not_research_input')
    if leakage_paths(artifact) or leakage_paths(operators):
        errors.append('outcome_leakage')
    for key in ('market_type', 'asset'):
        if not isinstance(artifact.get(key), str) or not artifact[key].strip():
            errors.append('input_artifact.'+key)
    try:
        observed = datetime.fromisoformat(str(artifact.get('observed_at_utc', '')).replace('Z', '+00:00'))
        if observed.utcoffset() is None:
            raise ValueError('timezone_absent')
        observed_ms = int(observed.timestamp()*1000)
    except (ValueError, OverflowError):
        observed_ms = 0
        errors.append('observation_time_invalid')
    cutoff = artifact.get('validation_cutoff_timestamp_ms')
    if not positive_int(cutoff) or cutoff > observed_ms or cutoff % 3600000:
        errors.append('cutoff_invalid')
        cutoff = 0
    try:
        actual = digest({k: v for k, v in artifact.items() if k != 'source_artifact_sha256'})
    except (ValueError, TypeError):
        actual = None
    if not actual or artifact.get('source_artifact_sha256') != actual:
        errors.append('source_content_identity_mismatch')
    blacklist = artifact.get('observed_lineage_blacklist_mechanism_level', [])
    if not isinstance(blacklist, list) or any(not isinstance(x, str) for x in blacklist):
        errors.append('observed_lineage_constraint_invalid')
    elif set(ids).intersection(blacklist):
        # A textual claim of reopen is not governance authorization. A legal
        # reopen must already be represented by the producer's new precommit.
        errors.append('observed_operator_requires_governed_reopen')
    schema = artifact.get('schema_version')
    if schema == 'v81_outcome_blind_market_packet_v2':
        summary = artifact.get('visible_summary')
        if not isinstance(summary, dict):
            errors.append('visible_summary_required')
        else:
            count = summary.get('window_event_count')
            members = summary.get('operators')
            if not positive_int(count):
                errors.append('visible_window_count_invalid')
            if not isinstance(members, dict) or not members:
                errors.append('visible_operators_required')
            else:
                for identity in ids:
                    member = members.get(identity)
                    if not isinstance(member, dict):
                        errors.append('allowed_operator_has_no_visible_observations')
                        continue
                    n = member.get('event_count')
                    pos, neg = member.get('positive_sign_count'), member.get('negative_sign_count')
                    if (not positive_int(n) or not positive_int(count) or n > count or
                            type(pos) is not int or type(neg) is not int or min(pos, neg) < 0 or pos+neg != n):
                        errors.append('operator_event_counts_invalid')
                    first, last = member.get('first_timestamp_ms'), member.get('last_timestamp_ms')
                    if (not positive_int(first) or not positive_int(last) or not first <= last <= cutoff
                            or first % 3600000 or last % 3600000):
                        errors.append('operator_time_scope_invalid')
                    features = member.get('feature_summary')
                    if not isinstance(features, dict) or any(not isinstance(features.get(f), dict) or
                          any(not finite(features[f].get(q)) for q in ('mean', 'p10', 'p50', 'p90')) for f in FIELDS):
                        errors.append('operator_feature_summary_invalid')
    elif schema == 'v81_outcome_blind_market_packet_v1':
        rows = artifact.get('observations')
        if not isinstance(rows, list) or not rows:
            errors.append('observations_required')
        else:
            seen = set()
            for row in rows:
                timestamp = row.get('timestamp_ms') if isinstance(row, dict) else None
                if not positive_int(timestamp) or timestamp > cutoff or timestamp % 3600000 or timestamp in seen:
                    errors.append('observation_time_scope_invalid')
                if positive_int(timestamp):
                    seen.add(timestamp)
    else:
        errors.append('market_packet_schema_unsupported')
    return sorted(set(errors))


def validate_admission(task, root):
    """Bind new admission to the existing controller, never read hidden outcomes."""
    params = task.get('params')
    errors = request_errors(params)
    if errors:
        raise ValueError(CONTRACT+':'+','.join(errors))
    try:
        state = json.loads((root/'14_ledgers/v81_information_gain_state.json').read_text())
        candidate = state['pending_candidate']
        if state.get('phase') != 'HYPOTHESIS_PENDING':
            raise ValueError('precommit_not_pending')
        if digest(candidate) != state.get('pending_candidate_sha256'):
            raise ValueError('precommit_identity_mismatch')
        pinned = candidate['task_params']
        if (any(key not in pinned for key in PINNED_FIELDS) or
                any(params.get(key) != value for key, value in pinned.items())):
            raise ValueError('request_does_not_match_governed_precommit')
        if candidate.get('task_id') != task.get('task_id'):
            raise ValueError('precommit_task_identity_mismatch')
        if (state.get('source_artifact_sha256') != params['input_artifact']['source_artifact_sha256'] or
                state.get('validation_escrow_sha256') != params['validation_escrow_sha256']):
            raise ValueError('precommit_source_or_escrow_mismatch')
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(CONTRACT+':governed_precommit_unavailable_or_mismatch:'+str(exc)) from exc
