"""Versioned choices preflight for accepted source35 F; never allocation authority."""
from datetime import datetime, timezone
import json
import re

FINITE_SHA = 'faea522e5393ae78e0b8eb7d8b0fd577bce411063dcef6cd588c48259a78238c'
ID = r'[A-Za-z0-9][A-Za-z0-9_.-]{1,80}'
POLICY_ID = r'economic-loop-c01-finite-[A-Za-z0-9][A-Za-z0-9_.-]{0,40}'
FIELDS = ('allocate', 'exclusive_new_reservation', 'policy_id', 'decision_id',
          'resource_id', 'at_utc', 'not_before', 'expires_at', 'resource_source_ids', 'caps')
CAPS = {'max_proposals': (1, 12), 'max_economic_executions': (0, 8),
        'max_model_seconds': (60, 300), 'max_task_seconds': (60, 1800),
        'max_concurrent_executions': (1, 1), 'max_output_tokens_per_call': (1, None)}


def require(ok, reason):
    if not ok:
        raise ValueError('choices_contract:' + reason)


def contract(intake):
    require(intake['source_pins']['research_development_finite_allocation.py'] == FINITE_SHA,
            'accepted_source35_F_pin')
    profile = intake['skeletons']['policy']['research_profile']['policy']
    caps = {}
    for key, (lower, upper) in CAPS.items():
        if key == 'max_model_seconds':
            lower = max(lower, profile['timeout_seconds'])
        if key == 'max_output_tokens_per_call':
            lower = max(lower, profile['max_tokens'])
        caps[key] = {'type': 'integer', 'minimum': lower}
        if upper is not None:
            caps[key]['maximum'] = upper
    props = {key: {'const': True} for key in ('allocate', 'exclusive_new_reservation')}
    for key in ('decision_id', 'resource_id', 'policy_id'):
        props[key] = {'type': 'string', 'pattern': POLICY_ID if key == 'policy_id' else ID,
                      'minLength': 2, 'maxLength': 81}
    predecessor = intake.get('predecessor_policy', {}).get('path')
    require(isinstance(predecessor, str) and predecessor.endswith('/policy.json'), 'predecessor_binding')
    props['policy_id']['not'] = {'const': predecessor.split('/')[-2]}
    props.update({key: {'type': 'string', 'format': 'date-time'}
                  for key in ('at_utc', 'not_before', 'expires_at')})
    available = [r['id'] for r in intake['evidence'] if r['role'] == 'governance_candidates']
    props['resource_source_ids'] = {'type': 'array', 'minItems': 1, 'uniqueItems': True,
                                    'items': {'enum': available}}
    props['caps'] = {'type': 'object', 'additionalProperties': False,
                     'required': list(CAPS), 'properties': caps}
    return {'type': 'object', 'additionalProperties': False,
            'required': list(FIELDS), 'properties': props}


def prompt(intake):
    return ('\nAccepted source35 choices contract (restrictions, not resource authority):\n' +
            json.dumps(contract(intake), sort_keys=True) +
            '\nPatterns require a FULL ASCII match, not a substring. Decision/resource IDs '
            'are 2..81 characters TOTAL, including prefixes and separators. '
            'Do not concatenate a timestamp and full policy ID without checking that bound. '
            'Dates must be absolute UTC: at_utc <= not_before < expires_at. '
            'Use a NEW policy_id, never the predecessor identity. The reservation must '
            'be currently active: at_utc <= now, not_before <= now < expires_at. '
            'All six caps are JSON integers, never booleans or strings. '
            'Keep original evidence/authority gates. Unsupported authority means WITHHOLD, '
            'not invented resources. Output exact JSON only.\n')


def validate(intake, value, *, invalid_original_id=False):
    schema = contract(intake)
    require(isinstance(value, dict) and set(value) == set(FIELDS), 'fields')
    require(value['allocate'] is True and value['exclusive_new_reservation'] is True, 'affirmative_only')
    for key in ('decision_id', 'resource_id', 'policy_id'):
        text = value[key]
        if key == 'decision_id' and invalid_original_id:
            require(isinstance(text, str) and len(text) > 81
                    and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', text), 'original_defect_not_oversize_id')
        else:
            rule = schema['properties'][key]
            require(isinstance(text, str) and 2 <= len(text) <= 81
                    and re.fullmatch(rule['pattern'], text), key)
    require(value['policy_id'] != schema['properties']['policy_id']['not']['const'],
            'new_policy_not_predecessor')
    caps = value['caps']
    require(isinstance(caps, dict) and set(caps) == set(CAPS), 'cap_fields')
    for key, rule in schema['properties']['caps']['properties'].items():
        require(type(caps[key]) is int and caps[key] >= rule['minimum']
                and ('maximum' not in rule or caps[key] <= rule['maximum']), 'cap:' + key)
    selected = value['resource_source_ids']
    available = schema['properties']['resource_source_ids']['items']['enum']
    require(isinstance(selected, list) and bool(selected)
            and all(isinstance(v, str) and v in available for v in selected)
            and len(selected) == len(set(selected)), 'resource_source_ids')
    dates = []
    for key in ('at_utc', 'not_before', 'expires_at'):
        require(isinstance(value[key], str), 'date_type:' + key)
        at = datetime.fromisoformat(value[key].replace('Z', '+00:00'))
        require(at.tzinfo is not None and at.utcoffset() == timezone.utc.utcoffset(at), 'UTC:' + key)
        dates.append(at)
    require(dates[0] <= dates[1] < dates[2], 'absolute_window')
    now = datetime.now(timezone.utc)
    require(dates[0] <= now and dates[1] <= now < dates[2], 'currently_active_window')
    return value


def correction(intake, original, revised):
    validate(intake, original, invalid_original_id=True)
    validate(intake, revised)
    require(all(revised[k] == original[k] for k in FIELDS if k != 'decision_id'),
            'only_decision_id_may_change')
    return revised
