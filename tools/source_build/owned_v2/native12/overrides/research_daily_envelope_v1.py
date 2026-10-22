"""Versioned daily allocation increment; never replaces the finite contract.

The pure reducer is executable in isolation. Production adapters authenticate
through the original Native registry and write only immutable signed receipts
under the existing project ledger/locks. The publisher uses the original Registry CAS and observer, never writes a
Task or creates a timer. Effective D evaluation remains a separately pinned
missing integration; no reserved bytes are credited as production.
"""
import copy
import hashlib
import hmac
import json
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

SCHEMA = 'original_research_daily_envelope_v1'
PARENT = 'original_research_daily_parent_allocation_v1'
EVENT = 'original_research_daily_account_event_v1'
DOMAIN = b'quant-fabric/original-research-daily-envelope/v1\0'
FIELD = 'daily_research_issuer_delegation'
PARENT_FIELD = 'daily_research_parent_allocation'
OWNER_SHA = 'a56ca90b8332b4e8927c629b3f84028133c1e6730ee48b925c23d950bd4ba27d'
OWNER_BYTES = 7491
ANCHOR = '2026-10-18T14:07:11.257435Z'
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
SHA = re.compile(r'[0-9a-f]{64}')
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}')
MAX_EVENTS = 16384
MAX_EVENT_BYTES = 16777216
NATIVE_MANIFEST = 'hermes_daily_research_delegation_acceptance_manifest_v1'
NATIVE_STATES = {FIELD: 'V9_DAILY_RESEARCH_ISSUER_TYPED_FROZEN_CRITERIA_V1',
                 PARENT_FIELD: 'V9_DAILY_RESEARCH_PARENT_TYPED_FROZEN_CRITERIA_V1'}
CAPS = {'executions', 'cpu_100ns', 'wall_ms', 'reserved_output_bytes',
        'effective_output_bytes', 'persistent_bytes', 'temporary_peak_bytes',
        'ram_peak_bytes', 'paid_API_calls', 'parallel'}
JOB = {'cpu_100ns', 'wall_ms', 'output_bytes', 'persistent_bytes',
       'temporary_peak_bytes', 'ram_peak_bytes', 'paid_API_calls'}


def need(ok, code):
    if not ok:
        raise ValueError('daily_envelope_v1:' + code)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def instant(text):
    need(type(text) is str and text.endswith('Z'), 'UTC_Z_REQUIRED')
    value = datetime.fromisoformat(text[:-1] + '+00:00')
    need(value.utcoffset() == timedelta(0), 'UTC_REQUIRED')
    return value


def stamp(value):
    need(isinstance(value, datetime) and value.tzinfo is not None and
         value.utcoffset() == timedelta(0), 'UTC_CLOCK_REQUIRED')
    return value.isoformat().replace('+00:00', 'Z')


def reference(value):
    need(type(value) is dict and set(value) == {'path', 'sha256'} and
         type(value['path']) is str and type(value['sha256']) is str and
         SHA.fullmatch(value['sha256']), 'REFERENCE')
    path = PurePosixPath(value['path'])
    need(not path.is_absolute() and path.parts and
         all(x not in ('', '.', '..') for x in path.parts) and
         '\\' not in value['path'] and str(path) == value['path'], 'REFERENCE_PATH')
    return value


def day_window(now):
    """Original fixed production windows; not the BJT resource-book day."""
    stamp(now)
    delta = now - instant(ANCHOR)
    need(delta.total_seconds() >= 0, 'BEFORE_ORIGINAL_T_RUN')
    index = delta // timedelta(days=1)
    start = instant(ANCHOR) + index * timedelta(days=1)
    return {'index': index, 'start': stamp(start),
            'end': stamp(start + timedelta(days=1))}


def validate_caps(value):
    need(type(value) is dict and set(value) == CAPS and
         all(type(n) is int and 0 <= n <= 2**63-1 for n in value.values()),
         'DAILY_CAP_FIELDS_AND_INTEGER_TYPES')
    need(1 <= value['executions'] <= 4096 and value['parallel'] == 1 and
         value['paid_API_calls'] == 0 and
         value['effective_output_bytes'] >= 2500000000 and
         value['reserved_output_bytes'] >= value['effective_output_bytes'] and
         value['persistent_bytes'] >= value['effective_output_bytes'] and
         all(value[k] > 0 for k in ('cpu_100ns', 'wall_ms',
                                   'temporary_peak_bytes', 'ram_peak_bytes')),
         'DAILY_BOUNDED_ZERO_API_CAPS')
    return value


def validate_job(value, caps):
    need(type(value) is dict and set(value) == JOB and
         all(type(n) is int and n > 0 for k, n in value.items()
             if k != 'paid_API_calls') and
         type(value['paid_API_calls']) is int and value['paid_API_calls'] == 0,
         'JOB_FIELDS')
    need(value['cpu_100ns'] <= 1800000000 and value['wall_ms'] <= 300000 and
         value['output_bytes'] <= 134217728 and
         value['persistent_bytes'] <= 268435456 and
         value['temporary_peak_bytes'] <= 536870912 and
         value['ram_peak_bytes'] <= 2147483648, 'OLD_JOB_CEILINGS_UNCHANGED')
    for key, target in [('cpu_100ns', 'cpu_100ns'), ('wall_ms', 'wall_ms'),
                        ('output_bytes', 'reserved_output_bytes'),
                        ('persistent_bytes', 'persistent_bytes'),
                        ('temporary_peak_bytes', 'temporary_peak_bytes'),
                        ('ram_peak_bytes', 'ram_peak_bytes')]:
        need(value[key] <= caps[target], 'JOB_WITHIN_DAILY_CAP:' + key)
    return value


def validate_contract(scope, parent, now, *, live=True):
    """Pure data contract. Success is not authentication or an allocation."""
    fields = {'schema', 'allocation_id', 'mission', 'owner_source',
              'parent_acceptance', 'issuer_uid', 'issuer_entry', 'issuer_python',
              'consumer_load_profile', 'source_pins', 'not_before', 'expires_at',
              'production_anchor', 'node_id', 'caps', 'per_job', 'history_refs',
              'operations', 'candidate_source', 'evaluator_source', 'no_refund'}
    need(type(scope) is dict and set(scope) == fields and
         scope['schema'] == SCHEMA and scope['mission'] == MISSION and
         type(scope['allocation_id']) is str and NAME.fullmatch(scope['allocation_id']),
         'DAILY_SCOPE_FIELDS')
    for key in ('owner_source', 'parent_acceptance', 'issuer_entry', 'issuer_python',
                'consumer_load_profile', 'candidate_source', 'evaluator_source'):
        reference(scope[key])
    need(scope['owner_source']['sha256'] == OWNER_SHA and
         scope['production_anchor'] == ANCHOR and scope['node_id'] == 'local-01' and
         type(scope['issuer_uid']) is int and scope['issuer_uid'] >= 0 and
         scope['operations'] == ['allocate', 'reserve', 'publish', 'settle', 'revoke'] and
         scope['no_refund'] is True, 'R25_OWNER_NODE_OPERATIONS')
    need(type(scope['history_refs']) is list and 1 <= len(scope['history_refs']) <= 128,
         'PRESERVED_HISTORY_REQUIRED')
    for old in scope['history_refs']:
        reference(old)
    need(type(scope['source_pins']) is dict and scope['source_pins'] and
         all(type(k) is str and k.endswith('.py') and type(v) is str and
             SHA.fullmatch(v) for k, v in scope['source_pins'].items()), 'SOURCE_PINS')
    need(scope['source_pins'].get('research_daily_envelope_v1.py') ==
         scope['issuer_entry']['sha256'] and
         'research_deterministic_grant.py' in scope['source_pins'] and
         'research_program_controller.py' in scope['source_pins'], 'ISSUER_SOURCE_JOIN')
    caps = validate_caps(scope['caps'])
    validate_job(scope['per_job'], caps)
    start, end = instant(scope['not_before']), instant(scope['expires_at'])
    need(end == instant(day_window(start)['end']) and
         timedelta(0) < end - start <= timedelta(days=1),
         'FORWARD_PART_OF_UNCHANGED_ORIGINAL_WINDOW')
    need(not live or start <= now < end, 'DAILY_SCOPE_NOT_LIVE')
    pfields = {'schema', 'parent_id', 'mission', 'owner_source', 'issuer', 'node_id',
               'not_before', 'expires_at', 'production_anchor', 'caps',
               'child_allocation_ids', 'max_windows', 'aggregate_caps', 'resource_decision', 'no_refund'}
    need(type(parent) is dict and set(parent) == pfields and
         type(parent.get('parent_id')) is str and NAME.fullmatch(parent['parent_id']) and
         parent['schema'] == PARENT and parent['mission'] == MISSION and
         type(parent['parent_id']) is str and NAME.fullmatch(parent['parent_id']) and
         parent['owner_source'] == scope['owner_source'] and
         parent['issuer'] == 'cloud-hub-01 / Hermes' and
         parent['node_id'] == scope['node_id'] and
         parent['production_anchor'] == ANCHOR and parent['no_refund'] is True,
         'AUTHENTICATED_DAILY_PARENT_FIELDS')
    validate_caps(parent['caps'])
    ids = parent['child_allocation_ids']
    count = parent['max_windows']
    need(type(count) is int and 1 <= count <= 7 and type(ids) is list and
         len(ids) == count and len(set(ids)) == count and
         all(type(i) is str and NAME.fullmatch(i) for i in ids),
         'ONE_THROUGH_SEVEN_NAMED_PARENT_WINDOWS')
    first = day_window(instant(parent['not_before']))
    offset = day_window(start)['index'] - first['index']
    need(0 <= offset < count and ids[offset] == scope['allocation_id'] and
         instant(parent['not_before']) <= start < end <= instant(parent['expires_at']) and
         instant(parent['expires_at']) == instant(first['end']) + timedelta(days=count - 1),
         'ONE_BOUNDED_CHILD_OF_PARENT')
    summed = {'executions', 'cpu_100ns', 'wall_ms', 'reserved_output_bytes',
              'effective_output_bytes', 'persistent_bytes', 'paid_API_calls'}
    totals = parent['aggregate_caps']
    need(type(totals) is dict and set(totals) == CAPS and
         all(type(n) is int and 0 <= n <= 2**63-1 for n in totals.values()) and
         totals == {k: v * count if k in summed else v for k, v in parent['caps'].items()},
         'SEVEN_WINDOW_PARENT_AGGREGATE_CAPS')
    reference(parent['resource_decision'])
    need(all(scope['caps'][k] <= parent['caps'][k] for k in CAPS),
         'DAILY_LIMITS_WITHIN_AUTHENTICATED_PARENT')
    return scope


def authenticated(root, receipt, now, *, live=True, writer=False):
    """Actual original Native/HMAC/canonical-event entry; no caller auth flag."""
    import research_deterministic_grant as g
    import research_run_profile as loader
    def accepted(ref, field):
        obj = g.authenticated_scope(root, reference(ref), field)
        packet = g.obj(root, ref)
        signature = g.obj(root, packet['signature'])
        manifest_path = Path(signature['manifest_path'])
        need(manifest_path.is_relative_to(root), 'DAILY_SIGNED_MANIFEST_ROOT')
        manifest = g.obj(root, {'path': str(manifest_path.relative_to(root)),
                               'sha256': signature['manifest_sha256']})
        kind = 'issuer' if field == FIELD else 'parent'
        need(signature.get('review_independence_state') == NATIVE_STATES[field] and
             manifest.get('schema_version') == NATIVE_MANIFEST and
             manifest.get('review_scope') == 'DAILY_RESEARCH_' + kind.upper() + '_ONLY' and
             manifest.get('daily_review_kind') == kind and manifest.get(field) == obj and
             'deterministic_issuer_delegation' not in manifest and
             g.timestamp(signature['reviewed_at']) <= now,
             'ACTUAL_NEW_DAILY_TYPED_NATIVE_REVIEW_REQUIRED')
        return obj
    scope = accepted(receipt, FIELD)
    parent = accepted(scope['parent_acceptance'], PARENT_FIELD)
    validate_contract(scope, parent, now, live=live)
    upper = g.obj(root, parent['resource_decision'], 131072)
    need(all(scope['per_job'][k] <= upper['per_job'][k] for k in JOB),
         'DAILY_JOB_WITHIN_MAIN_SELECTED_CAPS')
    if live:
        need(g.decode(g.raw_file(g.physical(root, '09_configs/daily_research_issuer_scope.json'))) == receipt and
             g.decode(g.raw_file(g.physical(root, '09_configs/daily_research_parent_scope.json'))) == scope['parent_acceptance'],
             'ACTUAL_CURRENT_DAILY_SCOPE_POINTERS')
        need(not parent_revoked(root, scope, parent, g), 'DAILY_PARENT_REVOKED')
        need(not parent_compute_halted(root, scope, parent, g), 'DAILY_PARENT_COMPUTE_HALTED')
    need(len(g.ref(root, scope['owner_source'])) == OWNER_BYTES, 'R25_OWNER_RAW_BYTES')
    for old in scope['history_refs']:
        g.ref(root, old, 16777216)
    profile = g.obj(root, scope['consumer_load_profile'], 131072)
    need(profile.get('schema_version') == 'deterministic_RUN_role_source_profile_v3_daily',
         'EXPLICIT_DAILY_PROFILE_VERSION')
    directory, pins = loader.verify(root, profile, scope['source_pins'])
    need(Path(__file__) == directory / 'research_daily_envelope_v1.py' and
         hashlib.sha256(Path(__file__).read_bytes()).hexdigest() ==
         pins.get('research_daily_envelope_v1.py') and
         g._IMPORTED_SELF_SHA == pins.get('research_deterministic_grant.py'),
         'ACTUAL_LOADED_DAILY_ISSUER_SOURCE')
    if writer:
        g.issuer_process(root, scope)
    return scope


def empty_state(scope):
    return {'schema': 'daily_envelope_projection_v1', 'scope_sha256': digest(scope),
            'window': day_window(instant(scope['not_before'])),
            'reserved': {'executions': 0, 'cpu_100ns': 0, 'wall_ms': 0,
                         'output_bytes': 0, 'persistent_bytes': 0, 'paid_API_calls': 0},
            'reservations': {}, 'settlements': {}, 'allocated': False, 'revoked': False, 'compute_halted': False,
            'actual_cpu_100ns': 0, 'actual_wall_ms': 0,
            'unknown_actual_usage_count': 0, 'effective_research_bytes': 0,
            'artifact_hashes': [], 'sequence': 0, 'last_event_sha256': None,
            'last_at_utc': None}


def validate_candidate(value):
    fields = {'candidate_id', 'task_id', 'trial_id', 'semantic_sha256',
              'program', 'catalog_item'}
    need(type(value) is dict and set(value) == fields and
         all(type(value[k]) is str and NAME.fullmatch(value[k])
             for k in ('candidate_id', 'task_id', 'trial_id')) and
         type(value['semantic_sha256']) is str and SHA.fullmatch(value['semantic_sha256']),
         'CANDIDATE_FIELDS')
    reference(value['program'])
    need(type(value['catalog_item']) is dict and
         value['catalog_item'].get('program') == value['program'], 'CANDIDATE_PROGRAM_JOIN')
    return value


def reduce_event(scope, previous, event):
    """Replay a verified immutable event; never grants execution permission."""
    state = copy.deepcopy(previous)
    need(type(event) is dict and set(event) == {'schema', 'scope_sha256', 'sequence',
         'previous_sha256', 'at_utc', 'operation', 'request'}, 'EVENT_FIELDS')
    need(event['schema'] == EVENT and event['scope_sha256'] == digest(scope) and
         type(event['sequence']) is int and event['sequence'] == state['sequence'] + 1 and
         event['sequence'] <= MAX_EVENTS and
         event['previous_sha256'] == state['last_event_sha256'], 'EVENT_CHAIN')
    at = instant(event['at_utc'])
    need(at >= instant(scope['not_before']) and
         (state['last_at_utc'] is None or at >= instant(state['last_at_utc'])),
         'EVENT_TIME_NOT_BACKDATED')
    op, request = event['operation'], event['request']
    caps = scope['caps']
    if op == 'allocate':
        need(not state['allocated'] and state['sequence'] == 0 and
             at < instant(scope['expires_at']) and
             request == {'no_refund': True, 'history_refs': scope['history_refs']},
             'ONE_FORWARD_ALLOCATION_WITH_HISTORY')
        state['allocated'] = True
    elif op == 'reserve':
        need(state['allocated'] and not state['revoked'] and not state['compute_halted'] and instant(scope['not_before']) <= at <
             instant(scope['expires_at']), 'RESERVE_LIVE_UNREVOKED')
        need(at + timedelta(milliseconds=scope['per_job']['wall_ms']) < instant(scope['expires_at']),
             'FULL_ORIGINAL_JOB_WALL_FITS_REMAINING_WINDOW')
        candidate = validate_candidate(request)
        key = candidate['candidate_id']
        need(key not in state['reservations'] and
             all(r['task_id'] != candidate['task_id'] and
                 r['semantic_sha256'] != candidate['semantic_sha256']
                 for r in state['reservations'].values()), 'RESERVE_UNIQUE_CANDIDATE_TASK_SEMANTIC')
        need(len(state['reservations']) - len(state['settlements']) < caps['parallel'],
             'ONE_ACTIVE_RESEARCH_RESERVATION')
        charges = {'executions': 1, 'cpu_100ns': scope['per_job']['cpu_100ns'],
                   'wall_ms': scope['per_job']['wall_ms'],
                   'output_bytes': scope['per_job']['output_bytes'],
                   'persistent_bytes': scope['per_job']['persistent_bytes'],
                   'paid_API_calls': scope['per_job']['paid_API_calls']}
        cap_keys = dict(output_bytes='reserved_output_bytes')
        for field, charge in charges.items():
            need(state['reserved'][field] + charge <= caps[cap_keys.get(field, field)],
                 'DAILY_RESERVATION_CAP:' + field)
            state['reserved'][field] += charge
        state['reservations'][key] = copy.deepcopy(candidate)
    elif op == 'settle_cost':
        fields = {'candidate_id', 'task_id', 'claim_id', 'cost_evidence',
                  'canonical_task_sha256', 'actual_cpu_100ns', 'actual_wall_ms'}
        need(type(request) is dict and set(request) == fields, 'COST_SETTLEMENT_FIELDS')
        key = request['candidate_id']
        need(key in state['reservations'] and key not in state['settlements'] and
             request['task_id'] == state['reservations'][key]['task_id'] and
             type(request['claim_id']) is str and request['claim_id'] and
             type(request['canonical_task_sha256']) is str and
             SHA.fullmatch(request['canonical_task_sha256']) and
             type(request['cost_evidence']) is dict and request['cost_evidence'],
             'RESERVATION_COST_LINEAGE')
        reference(request['cost_evidence'])
        for field, maximum in [('actual_cpu_100ns', scope['per_job']['cpu_100ns']),
                               ('actual_wall_ms', scope['per_job']['wall_ms'])]:
            value = request[field]
            need(value is None or type(value) is int and 0 <= value <= maximum,
                 'ACTUAL_USAGE_WITHIN_RESERVED_OR_UNKNOWN:' + field)
            if value is None:
                state['unknown_actual_usage_count'] += 1
                state[field] = None
            elif state[field] is not None:
                state[field] += value
        state['settlements'][key] = copy.deepcopy(request)
        # First increment deliberately certifies zero effective D bytes. The
        # pinned native-artifact/evaluator integration must add that operation.
    elif op == 'settle_failure':
        fields = {'candidate_id', 'task_id', 'claim_id', 'failure_disposition',
                  'canonical_task_sha256', 'actual_cpu_100ns', 'actual_wall_ms', 'no_refund'}
        need(type(request) is dict and set(request) == fields and request['no_refund'] is True,
             'FAILURE_SETTLEMENT_FIELDS')
        key = request['candidate_id']
        need(key in state['reservations'] and key not in state['settlements'] and
             request['task_id'] == state['reservations'][key]['task_id'] and
             type(request['claim_id']) is str and request['claim_id'] and
             type(request['canonical_task_sha256']) is str and
             SHA.fullmatch(request['canonical_task_sha256']) and
             request['actual_cpu_100ns'] is None and request['actual_wall_ms'] is None,
             'AUTHENTICATED_FAILED_RESERVATION_NO_REFUND_UNKNOWN')
        reference(request['failure_disposition'])
        state['actual_cpu_100ns'] = state['actual_wall_ms'] = None
        state['unknown_actual_usage_count'] += 2
        state['compute_halted'] = True
        state['settlements'][key] = copy.deepcopy(request)
    elif op == 'revoke':
        need(request == {'no_refund': True}, 'REVOKE_NO_REFUND')
        state['revoked'] = True
    else:
        need(False, 'UNKNOWN_ACCOUNT_OPERATION')
    state['sequence'] = event['sequence']
    state['last_event_sha256'] = digest(event)
    state['last_at_utc'] = event['at_utc']
    return state


def next_event(scope, state, operation, request, now):
    """Pure plan: idempotent reservation/settlement reuse, no disk writes."""
    if operation == 'allocate' and state['allocated']:
        need(request == {'no_refund': True, 'history_refs': scope['history_refs']},
             'ALLOCATION_REPLAY_CONFLICT')
        return None, state
    if operation == 'reserve':
        validate_candidate(request)
        existing = state['reservations'].get(request['candidate_id'])
        if existing is not None:
            need(existing == request, 'RESERVATION_REPLAY_CONFLICT')
            return None, state
    if operation in ('settle_cost', 'settle_failure'):
        existing = state['settlements'].get(request.get('candidate_id'))
        if existing is not None:
            need(existing == request, 'SETTLEMENT_REPLAY_CONFLICT')
            return None, state
    if operation == 'revoke' and state['revoked']:
        need(request == {'no_refund': True}, 'REVOKE_REPLAY_CONFLICT')
        return None, state
    event = {'schema': EVENT, 'scope_sha256': digest(scope),
             'sequence': state['sequence'] + 1,
             'previous_sha256': state['last_event_sha256'],
             'at_utc': stamp(now), 'operation': operation,
             'request': copy.deepcopy(request)}
    return event, reduce_event(scope, state, event)


@contextmanager
def original_writer_locks(root):
    import research_deterministic_grant as g
    from research_development_supply import lock
    from qf_current_eligible_issuer_r8 import original_resource_writer_claim_guard
    with original_resource_writer_claim_guard(root), \
         lock(g.physical(root, '14_ledgers/.research_development_supply.lock')), \
         lock(g.physical(root, '14_ledgers/.research_program_admission.lock')):
        yield


def folder(root, scope, g):
    return g.physical(root, '14_ledgers/research_daily_envelopes/' + scope['allocation_id'])


def read_signed_events(root, scope, g):
    directory = folder(root, scope, g)
    state = empty_state(scope)
    if not directory.exists():
        return state
    files = sorted(directory.glob('event-*.json'))
    need(len(files) <= MAX_EVENTS, 'SIGNED_EVENT_COUNT')
    count = 0
    for path in files:
        raw = g.raw_file(path, 1048576)
        count += len(raw)
        need(count <= MAX_EVENT_BYTES, 'SIGNED_EVENT_TOTAL_BYTES')
        record = g.decode(raw)
        need(type(record) is dict and set(record) == {'event', 'signature'}, 'SIGNED_EVENT_FIELDS')
        expected = hmac.new(g.key(root), DOMAIN + encoded(record['event']), hashlib.sha256).hexdigest()
        need(type(record['signature']) is str and
             hmac.compare_digest(record['signature'], expected), 'ORIGINAL_KEY_EVENT_SIGNATURE')
        need(path.name == 'event-%05d.json' % record['event']['sequence'], 'EVENT_FILENAME_SEQUENCE')
        state = reduce_event(scope, state, record['event'])
    return state


def commit_original(root, acceptance, operation, request):
    """Original issuer/key/locks/frozen writer; does not write canonical Tasks."""
    import research_deterministic_grant as g
    from research_development_supply import frozen
    with original_writer_locks(root):
        now = datetime.now(timezone.utc)
        scope = authenticated(root, acceptance, now,
                              live=operation in ('allocate', 'reserve'), writer=True)
        if operation == 'reserve':
            candidate = validate_candidate(request)
            program = g.obj(root, candidate['program'])
            need(now < g.timestamp(program['expires_at']) <= instant(scope['expires_at']),
                 'PROGRAM_WITHIN_DAILY_WINDOW')
            g.validate_catalog(root, {'catalog': [candidate['catalog_item']],
                'limits': {'max_task_seconds': scope['per_job']['wall_ms'] // 1000},
                'expires_at': program['expires_at']})
            trial = program['trials'][0]
            need(trial['trial_id'] == candidate['trial_id'], 'CANDIDATE_TRIAL')
            need(g.digest(trial['research_identity']) == candidate['semantic_sha256'],
                 'CANDIDATE_RESEARCH_SEMANTICS')
            task_ref = {'path': trial['task_payload_path'], 'sha256': trial['task_payload_sha256']}
            if Path(task_ref['path']).is_absolute():
                task_ref['path'] = str(Path(task_ref['path']).relative_to(root))
            need(g.obj(root, task_ref)['task_id'] == candidate['task_id'], 'CANDIDATE_TASK_ID')
        elif operation in ('settle_cost', 'settle_failure'):
            # Only the canonical Controller adapter below may form this request.
            need(False, 'USE_CANONICAL_COST_CONSUMER_ADAPTER')
        state = read_signed_events(root, scope, g)
        if operation == 'reserve':
            frozen_candidate_source(root, scope, request, state, g)
            if request['candidate_id'] not in state['reservations']:
                reserve_physical(root, scope, g)
        terminal_now = datetime.now(timezone.utc)
        terminal_scope = authenticated(root, acceptance, terminal_now,
            live=operation in ('allocate', 'reserve'), writer=True)
        need(terminal_scope == scope, 'FINAL_DAILY_AUTHORITY_UNCHANGED')
        terminal_now = datetime.now(timezone.utc)
        if operation in ('allocate', 'reserve'):
            need(instant(scope['not_before']) <= terminal_now < instant(scope['expires_at']),
                 'FINAL_ACTUAL_DAILY_WINDOW_BEFORE_EVENT')
        event, result = next_event(scope, state, operation, request, terminal_now)
        if event is not None:
            signature = hmac.new(g.key(root), DOMAIN + encoded(event), hashlib.sha256).hexdigest()
            target = folder(root, scope, g) / ('event-%05d.json' % event['sequence'])
            if operation in ('allocate', 'reserve'):
                need(datetime.now(timezone.utc) < instant(scope['expires_at']),
                     'FINAL_ACTUAL_DAILY_WINDOW_BEFORE_FROZEN')
            frozen(target, encoded({'event': event, 'signature': signature}))
            need(read_signed_events(root, scope, g) == result, 'SIGNED_EVENT_READBACK')
        if operation == 'allocate':
            frozen(folder(root, scope, g) / 'allocation-acceptance.json', encoded({
                'schema': 'original_daily_accepted_allocation_reference_v1',
                'allocation_id': scope['allocation_id'], 'acceptance': reference(acceptance)}))
        return {'projection': result, 'replay': event is None,
                'canonical_Task_write': False, 'effective_bytes_certified': 0}


def settle_cost_original(root, acceptance, candidate_id):
    """Consume original canonical cost evidence, even after expiry/revocation.

    No supplied status/ACK/usage/validity flag is accepted. Actual usage remains
    UNKNOWN in this first increment until the native receipt meter is joined.
    """
    import research_deterministic_grant as g
    import research_program_controller as controller
    from research_development_supply import frozen
    with original_writer_locks(root):
        now = datetime.now(timezone.utc)
        scope = authenticated(root, acceptance, now, live=False, writer=True)
        need(scope['source_pins'].get('research_program_controller.py') ==
             g.reference(root, Path(controller.__file__))['sha256'], 'LOADED_COST_CONSUMER_SOURCE')
        state = read_signed_events(root, scope, g)
        candidate = state['reservations'].get(candidate_id)
        need(candidate is not None, 'EXISTING_DAILY_RESERVATION')
        replay = settlement_replay(root, scope, state, candidate_id, 'settle_cost', g)
        if replay is not None: return replay
        program = g.obj(root, candidate['program'])
        refs = controller.observed_program_evidence(program, root)
        evidence = refs.get(candidate['trial_id'])
        need(type(evidence) is dict and 'development_interpretation' in evidence and
             type(evidence.get('sha256')) is str and SHA.fullmatch(evidence['sha256']),
             'ACTUAL_VALIDATED_COST_EVIDENCE_NOT_ACK')
        task = g.latest_tasks(root).get(candidate['task_id'])
        need(type(task) is dict and task.get('status') in ('success', 'completed') and
             type(task.get('claim_id')) is str and task['claim_id'] and
             (task.get('params') or {}).get('research_program_trial_id') == candidate['trial_id'],
             'CANONICAL_SUCCESSFUL_TASK_WITH_CLAIM')
        usage = original_cost_usage(evidence, task, scope['per_job'])
        evidence_path = folder(root, scope, g) / ('validated-cost-' + digest(evidence) + '.json')
        frozen(evidence_path, encoded(evidence))
        evidence_ref = g.reference(root, evidence_path)
        request = {'candidate_id': candidate_id, 'task_id': candidate['task_id'],
                   'claim_id': task['claim_id'], 'cost_evidence': evidence_ref,
                   'canonical_task_sha256': g.digest(task),
                   'actual_cpu_100ns': usage['actual_cpu_100ns'],
                   'actual_wall_ms': usage['actual_wall_ms']}
        event, result = next_event(scope, state, 'settle_cost', request, datetime.now(timezone.utc))
        if event is not None:
            signature = hmac.new(g.key(root), DOMAIN + encoded(event), hashlib.sha256).hexdigest()
            frozen(folder(root, scope, g) / ('event-%05d.json' % event['sequence']),
                   encoded({'event': event, 'signature': signature}))
            need(read_signed_events(root, scope, g) == result, 'COST_SETTLEMENT_READBACK')
        return {'projection': result, 'replay': event is None,
                'cost_consumed': True, 'effective_bytes_certified': 0,
                'usage_status': usage['status'], 'native_resource_usage': usage}


MAIN_UPPER_SCHEMA = 'Main_R25_daily_resource_upper_decision_v1'
UPPER_SUMMED = ('executions', 'cpu_100ns', 'wall_ms', 'reserved_output_bytes', 'effective_output_bytes', 'persistent_bytes', 'paid_API_calls')

def _upper_aggregate(caps, windows):
    return {k: v * windows if k in UPPER_SUMMED else v for k, v in caps.items()}

def validate_main_upper(value, physical, now, *, historical=False):
    """Pure validation; daily is the exact pinned daily-contract module.

    physical is the Native validator's own fresh observation, never a caller
    validity boolean. This function alone does not authenticate that observation.
    """
    fields = {'schema', 'decision_id', 'mission', 'owner_source', 'parent_id', 'node_id', 'production_anchor', 'not_before', 'expires_at', 'max_windows', 'caps', 'per_job', 'aggregate_caps', 'physical_source', 'retained_finite', 'no_refund', 'no_live_trading', 'minimum_memory_headroom_percent', 'per_reservation_physical_recheck', 'created_at', 'author_identity'}
    need(type(value) is dict and set(value) == fields and (value['schema'] in (MAIN_UPPER_SCHEMA, UPPER_TRANSITION_SCHEMA)) and (value['mission'] == MISSION), 'TYPED_MAIN_DAILY_UPPER_FIELDS')
    need(type(value['decision_id']) is str and NAME.fullmatch(value['decision_id']) and (type(value['parent_id']) is str) and NAME.fullmatch(value['parent_id']) and (type(value['author_identity']) is str) and value['author_identity'] and (value['node_id'] == 'local-01') and (value['production_anchor'] == ANCHOR) and (value['no_refund'] is True) and (value['no_live_trading'] is True) and (type(value['minimum_memory_headroom_percent']) is int) and (value['minimum_memory_headroom_percent'] == 25) and (value['per_reservation_physical_recheck'] is True), 'MAIN_DAILY_OWNER_AND_PHYSICAL_POLICY')
    reference(value['owner_source'])
    reference(value['physical_source'])
    need(value['owner_source']['sha256'] == OWNER_SHA, 'R25_MAIN_UPPER_OWNER')
    caps = validate_caps(value['caps'])
    validate_job(value['per_job'], caps)
    count = value['max_windows']
    need(type(count) is int and 1 <= count <= 7 and (type(value['aggregate_caps']) is dict) and (set(value['aggregate_caps']) == CAPS) and all((type(n) is int and 0 <= n <= 2 ** 63 - 1 for n in value['aggregate_caps'].values())) and (value['aggregate_caps'] == _upper_aggregate(caps, count)), 'SEVEN_WINDOW_FINITE_PARENT_TOTALS')
    start = instant(value['not_before'])
    end = instant(value['expires_at'])
    created = instant(value['created_at'])
    first = day_window(start)
    need(created <= now and created <= start and (start < end) and (end == instant(first['end']) + timedelta(days=count - 1)) and (end - start <= timedelta(days=7)), 'FORWARD_ORIGINAL_WINDOWS_NOT_ROLLING')
    need(historical or start <= now < end, 'MAIN_DAILY_UPPER_NOT_LIVE')
    need(caps['wall_ms'] <= 86400000 and caps['cpu_100ns'] <= caps['wall_ms'] * 10000 and (caps['executions'] * value['per_job']['wall_ms'] <= caps['wall_ms']) and (caps['executions'] * value['per_job']['cpu_100ns'] <= caps['cpu_100ns']) and (caps['executions'] * value['per_job']['output_bytes'] <= caps['reserved_output_bytes']) and (caps['executions'] * value['per_job']['persistent_bytes'] <= caps['persistent_bytes']), 'BOUNDED_SERIAL_DAY_CAPACITY')
    retained = value['retained_finite']
    need(type(retained) is dict and set(retained) == ({'reserved_executions', 'actual_worker_seconds', 'original_execution_cap', 'history_refs', 'no_refund'} | ({'supply_transition'} if value['schema']==UPPER_TRANSITION_SCHEMA else set())) and (type(retained['reserved_executions']) is int) and (4 <= retained['reserved_executions'] <= retained['original_execution_cap'] == 6) and (retained['actual_worker_seconds'] is None or (type(retained['actual_worker_seconds']) is int and retained['actual_worker_seconds'] >= 0)) and (retained['no_refund'] is True) and (type(retained['history_refs']) is list) and (1 <= len(retained['history_refs']) <= 128), 'RETAIN_OLD_FINITE_UNKNOWN_WITHOUT_RESET')
    for old in retained['history_refs']:
        reference(old)
    if value['schema']==UPPER_TRANSITION_SCHEMA:
        reference(retained['supply_transition'])
    pfields = {'observed_at', 'node_id', 'runtime_instance_id', 'runtime_pid', 'canonical_authoritative', 'credential_scope', 'native_observed_at', 'worker_total_bytes', 'worker_available_bytes', 'D_free_bytes', 'D_capacity_bytes', 'Root_total_bytes', 'Root_available_bytes'}
    need(type(physical) is dict and set(physical) == pfields and (physical['node_id'] == value['node_id']) and (physical['canonical_authoritative'] is True) and (physical['credential_scope'] == 'node_bound') and (type(physical['runtime_instance_id']) is str) and physical['runtime_instance_id'] and (type(physical['runtime_pid']) is int) and (physical['runtime_pid'] > 0), 'NATIVE_CURRENT_PHYSICAL_IDENTITY')
    for k in pfields - {'observed_at', 'node_id', 'runtime_instance_id', 'runtime_pid', 'canonical_authoritative', 'credential_scope', 'native_observed_at'}:
        need(type(physical[k]) is int and physical[k] > 0, 'PHYSICAL_INTEGER:' + k)
    observed = instant(physical['observed_at'])
    native = instant(physical['native_observed_at'])
    need(historical or (0 <= (now - observed).total_seconds() <= 90 and 0 <= (now - native).total_seconds() <= 60), 'UNCHANGED_90S_60S_RESOURCE_FRESHNESS')
    need(physical['worker_available_bytes'] <= physical['worker_total_bytes'] and physical['Root_available_bytes'] <= physical['Root_total_bytes'] and (physical['D_free_bytes'] <= physical['D_capacity_bytes']), 'PHYSICAL_TOTALS')
    need(value['per_job']['ram_peak_bytes'] * 4 <= physical['worker_available_bytes'] * 4 - physical['worker_total_bytes'], 'WORKER_AT_LEAST_25_PERCENT_TOTAL_MEMORY_REMAINS')
    need(672 * 1024 * 1024 * 4 <= physical['Root_available_bytes'] * 4 - physical['Root_total_bytes'], 'ROOT_672M_CHILD_WITH_25_PERCENT_MEMORY_REMAINS')
    need(value['aggregate_caps']['persistent_bytes'] + caps['temporary_peak_bytes'] + max(20 * 1024 ** 3, 2 * caps['temporary_peak_bytes']) <= physical['D_free_bytes'], 'SEVEN_DAY_PERSISTENT_PLUS_TEMP_AND_D_HEADROOM')
    return value

"""Appended to the same daily control module; not another authority service."""
NATIVE_ACTIVATION = 'hermes_zero_model_intake_activation_v4_daily_sources'
NATIVE_REQUEST = 'hermes_zero_model_daily_delegation_request_v1'
REVIEW_POLICY = 'hermes_daily_research_typed_review_policy_v1'
REVIEW_CRITERIA = 'hermes_daily_research_typed_criteria_v1'
REQUIRED_PROOFS = ['owner_exact_identity', 'native_hermes_intake_identity',
                   'independent_source_review', 'typed_Main_daily_upper_and_actual_resources',
                   'old_reservations_unknown_no_refund', 'original_signer_registry_write_time',
                   'no_paid_or_trading_authority']
FORBIDDEN_OUTCOMES = ['active_root_change', 'old_criteria_or_history_mutation',
                      'paid_provider_call', 'live_trading_or_funds',
                      'sealed_OOS_access', 'economic_gate_change',
                      'self_declared_canonical_acceptance', 'finite_cap_reset',
                      'old_finite_acceptance_as_daily_authority']


def native_selected(manifest):
    return (FIELD in manifest or PARENT_FIELD in manifest or
            manifest.get('schema_version') == NATIVE_MANIFEST or
            str(manifest.get('review_scope', '')).startswith('DAILY_RESEARCH_'))


def native_kind(manifest):
    kind = manifest.get('daily_review_kind')
    need(kind in ('parent', 'issuer') and manifest.get('schema_version') == NATIVE_MANIFEST and
         manifest.get('review_scope') == 'DAILY_RESEARCH_' + kind.upper() + '_ONLY' and
         manifest.get('frozen_review_criteria_required') is True and
         manifest.get('engineering_value_gate_required') is not True and
         'deterministic_issuer_delegation' not in manifest and
         'owned_interpreter_probe_grant' not in manifest, 'EXPLICIT_DAILY_TYPED_MANIFEST')
    field = PARENT_FIELD if kind == 'parent' else FIELD
    need(field in manifest and (FIELD if kind == 'parent' else PARENT_FIELD) not in manifest,
         'ONE_DAILY_REVIEW_SUBJECT_KIND')
    return kind, field


def native_pointer(manifest):
    kind, _ = native_kind(manifest)
    return '09_configs/daily_research_' + kind + '_scope.json'


def normalized_physical(record):
    """Lossless selected fields from the actual original Root public read."""
    import research_deterministic_grant as g
    node = record['Worker']
    sample = node['owned_leaf_native_sample']
    utc = lambda text: g.timestamp(text).isoformat().replace('+00:00', 'Z')
    return {'observed_at': utc(record['utc']), 'node_id': 'local-01',
            'runtime_instance_id': node['runtime_instance_id'], 'runtime_pid': node['runtime_pid'],
            'canonical_authoritative': node['canonical_authoritative'],
            'credential_scope': node['credential_scope'],
            'native_observed_at': utc(sample['observed_at']),
            'worker_total_bytes': sample['physical_total_bytes'],
            'worker_available_bytes': sample['physical_available_bytes'],
            'D_free_bytes': sample['D_volume']['free_bytes'],
            'D_capacity_bytes': sample['D_volume']['capacity_bytes'],
            'Root_total_bytes': record['Root_RAM']['MemTotal'],
            'Root_available_bytes': record['Root_RAM']['MemAvailable']}


def fresh_native_physical(root):
    """Original protected canonical Node projection + actual native Root RAM.

    No SSH, API, command execution, credential read, mutation or future tolerance.
    A changed full Node read rejects rather than silently selecting fragments.
    """
    import research_deterministic_grant as g
    path = g.physical(root, '14_ledgers/latest_node_state.json')
    before = g.raw_file(path, 16777216)
    values = g.decode(before)
    node = values.get('workers', values).get('local-01') or {}
    mem = {}
    for line in g.raw_file(Path('/proc/meminfo'), 65536).decode().splitlines():
        key, _, rest = line.partition(':')
        if key in ('MemTotal', 'MemAvailable'):
            pieces = rest.split()
            need(len(pieces) == 2 and pieces[1] == 'kB', 'NATIVE_ROOT_MEMORY_UNITS')
            mem[key] = int(pieces[0]) * 1024
    need(g.raw_file(path, 16777216) == before, 'COMPLETE_CURRENT_NODE_CHANGED')
    return normalized_physical({'utc': stamp(datetime.now(timezone.utc)),
                                'Worker': node, 'Root_RAM': mem})


def _native_parent(root, parent, now, *, historical, require_stop_preimages=True):
    import research_deterministic_grant as g
    import deterministic_delegation_review as protected_review
    fields = {'schema', 'parent_id', 'mission', 'owner_source', 'issuer', 'node_id',
              'not_before', 'expires_at', 'production_anchor', 'caps',
              'child_allocation_ids', 'max_windows', 'aggregate_caps',
              'resource_decision', 'no_refund'}
    need(type(parent) is dict and set(parent) == fields and parent['schema'] == PARENT and
         parent['issuer'] == 'cloud-hub-01 / Hermes', 'TYPED_DAILY_PARENT_FIELDS')
    decision_ref = reference(parent['resource_decision'])
    protected_review._protected(root, g.physical(root, decision_ref['path']))
    decision = g.obj(root, decision_ref, 131072)
    protected_review._protected(root, g.physical(root, reference(decision['physical_source'])['path']))
    protected_review._protected(root, g.physical(root, reference(decision['owner_source'])['path']))
    source_record = g.obj(root, decision['physical_source'], 131072)
    physical = normalized_physical(source_record) if historical else fresh_native_physical(root)
    evaluation_now = now if historical else datetime.now(timezone.utc)
    validate_main_upper(decision, physical, evaluation_now, historical=historical)
    need(len(g.ref(root, decision['owner_source'])) == OWNER_BYTES,
         'MAIN_UPPER_EXACT_R25_OWNER_BYTES')
    for k in ('parent_id', 'mission', 'owner_source', 'node_id', 'not_before',
              'expires_at', 'production_anchor', 'caps', 'max_windows', 'aggregate_caps',
              'no_refund'):
        need(parent[k] == decision[k], 'MAIN_TO_PARENT_EXACT_JOIN:' + k)
    ids = parent['child_allocation_ids']
    need(type(ids) is list and len(ids) == parent['max_windows'] and
         len(ids) == len(set(ids)) and all(type(i) is str and NAME.fullmatch(i) for i in ids),
         'BOUNDED_NAMED_CHILDREN_ONLY')
    for old in decision['retained_finite']['history_refs']:
        g.ref(root, old, 16777216)
    native_stop_transition_review(root,decision,g,historical=historical or not require_stop_preimages)
    return parent


def _qualified_daily_review_sources(root, manifest, *, historical):
    import sys
    import research_deterministic_grant as g
    import hermes_deterministic_intake as intake
    pins = manifest.get('daily_review_source_pins')
    required = {'research_daily_envelope_v1.py', 'research_deterministic_grant.py',
                'hermes_deterministic_intake.py', 'deterministic_delegation_review.py',
                'canonical_delivery_registry.py', 'hub_canonical_accept.py'}
    need(type(pins) is dict and required <= set(pins) and
         all(type(v) is str and SHA.fullmatch(v) for v in pins.values()),
         'DAILY_REVIEW_SOURCE_CLOSURE')
    activation = None if historical else intake.protected(g.physical(root, intake.ACTIVATION))
    if activation is not None:
        need(activation['schema_version'] == NATIVE_ACTIVATION and
             activation['source_pins'] == pins, 'ACTUAL_DAILY_NATIVE_SOURCE_ACTIVATION')
    for name in required:
        module = sys.modules.get(name[:-3])
        need(module is not None and getattr(module, '_QF_VERIFIED_SOURCE_SHA', None) == pins[name] and
             g.sha(g.raw_file(Path(module.__file__), 524288)) == pins[name],
             'DAILY_QUALIFIED_REVIEW_SOURCE:' + name)
        if activation is not None:
            need(Path(module.__file__) == intake.source_file(root, name, activation),
                 'ACTUAL_DAILY_NATIVE_SOURCE_PATH:' + name)


def review_controls(root, manifest, criteria_path, attestation_path, root_sha, *, review_time=None):
    """Typed policy path invoked by the original signer and Registry validator."""
    import research_deterministic_grant as g
    import deterministic_delegation_review as review
    root = Path(root)
    kind, field = native_kind(manifest)
    checked = datetime.now(timezone.utc) if review_time is None else g.timestamp(review_time)
    subject = manifest[field]
    if kind == 'parent':
        _native_parent(root, subject, checked, historical=review_time is not None)
    else:
        packet = g.obj(root, reference(subject['parent_acceptance']))
        parent_sig = g.obj(root, packet['signature'])
        need(parent_sig.get('review_independence_state') == NATIVE_STATES[PARENT_FIELD],
             'ACTUAL_TYPED_PARENT_SIGNATURE_REQUIRED')
        parent = g.authenticated_scope(root, subject['parent_acceptance'], PARENT_FIELD)
        # The issuer inherits the already authenticated parent. Its stopped
        # finite Registry preimage is historical after the first day publishes.
        _native_parent(root, parent, checked, historical=review_time is not None,
                       require_stop_preimages=False)
        validate_contract(subject, parent, checked, live=True)
        import research_run_profile as profile
        value = g.obj(root, subject['consumer_load_profile'], 131072)
        need(value.get('schema_version') == 'deterministic_RUN_role_source_profile_v3_daily',
             'DAILY_RUNTIME_EXPLICIT_SOURCE_PROFILE')
        pins = profile.contract(value, subject['source_pins'])
        directory = g.physical(root, value['source_directory'])
        for name, pin in pins.items():
            profile.read_source(directory / name, pin)
        need(len(g.ref(root, subject['owner_source'])) == OWNER_BYTES,
             'DAILY_SCOPE_EXACT_R25_OWNER_BYTES')
    if review_time is None:
        checked = datetime.now(timezone.utc)
    _qualified_daily_review_sources(root, manifest, historical=review_time is not None)
    policy_ref = reference(manifest['daily_review_policy'])
    policy_path = g.physical(root, policy_ref['path'])
    review._protected(root, policy_path)
    raw_policy = g.ref(root, policy_ref, 131072)
    policy = g.decode(raw_policy)
    need(type(policy) is dict and set(policy) == {'schema', 'mission', 'owner_source',
         'active_root_sha256', 'kind', 'subject_sha256', 'criteria'} and
         policy['schema'] == REVIEW_POLICY and policy['mission'] == MISSION and
         policy['owner_source'] == subject['owner_source'] and
         policy['owner_source']['sha256'] == OWNER_SHA and policy['kind'] == kind and
         policy['subject_sha256'] == g.digest(subject) and
         policy['active_root_sha256'] == root_sha == g.root_identity(root),
         'FROZEN_DAILY_POLICY_OWNER_ROOT_SUBJECT')
    path = g.physical(root, reference(policy['criteria'])['path'])
    need(path == Path(criteria_path) and path.is_relative_to(root / '04_reports'),
         'DAILY_CRITERIA_EXACT_PATH')
    review._protected(root, path)
    raw = g.ref(root, policy['criteria'], 131072)
    criteria = g.decode(raw)
    fields = {'schema', 'criteria_id', 'kind', 'frozen_at', 'active_root_sha256',
              'owner_source', 'subject_sha256', 'required_proofs', 'forbidden_outcomes'}
    need(type(criteria) is dict and set(criteria) == fields and
         criteria['schema'] == REVIEW_CRITERIA and criteria['kind'] == kind and
         criteria['owner_source'] == policy['owner_source'] and
         criteria['active_root_sha256'] == root_sha and
         criteria['subject_sha256'] == policy['subject_sha256'] and
         criteria['required_proofs'] == REQUIRED_PROOFS and
         criteria['forbidden_outcomes'] == FORBIDDEN_OUTCOMES,
         'FROZEN_DAILY_TYPED_CRITERIA')
    need(g.timestamp(criteria['frozen_at']) < g.timestamp(manifest['construction_started_at']) <= checked and
         g.timestamp(subject['not_before']) <= checked < g.timestamp(subject['expires_at']),
         'FORWARD_DAILY_CONSTRUCTION_AND_LIVE_NATIVE_REVIEW')
    path = Path(attestation_path)
    need(path.is_absolute() and path.is_relative_to(root / '04_reports'), 'DAILY_ATTESTATION_PATH')
    review._protected(root, path)
    ar = g.raw_file(path, 131072)
    attestation = g.decode(ar)
    need(attestation.get('active_root_sha256') == root_sha and
         type(attestation.get('judge_runtime_mutated_after_criteria_freeze')) is bool and
         attestation.get('review_scope') == manifest['review_scope'] and
         attestation.get('criteria_sha256') == g.sha(raw) and
         attestation.get('scope_sha256') == policy['subject_sha256'],
         'DAILY_ATTESTED_REVIEW_SUBJECT')
    return {'required': True, 'criteria_path': str(g.physical(root, policy['criteria']['path'])),
            'criteria_sha256': g.sha(raw), 'judge_runtime_attestation_path': str(path),
            'judge_runtime_attestation_sha256': g.sha(ar),
            'judge_runtime_mutated_after_criteria_freeze': attestation['judge_runtime_mutated_after_criteria_freeze'],
            'review_independence_state': NATIVE_STATES[field]}


def native_inputs(root, request):
    import hermes_deterministic_intake as intake
    import research_deterministic_grant as g
    need(type(request) is dict and set(request) == {'schema_version', 'manifest', 'p0', 'p1', 'p2',
         'criteria', 'judge_runtime_attestation', 'scope_before_sha256'} and
         request['schema_version'] == NATIVE_REQUEST, 'DAILY_NATIVE_EXACT_REQUEST')
    activation = intake.protected(g.physical(root, intake.ACTIVATION))
    need(activation['schema_version'] == NATIVE_ACTIVATION,
         'DAILY_REQUEST_REQUIRES_EXPLICIT_NATIVE_ACTIVATION')
    manifest = g.obj(root, request['manifest'])
    kind, field = native_kind(manifest)
    need(Path(request['manifest']['path']).parts[0] == '04_reports', 'DAILY_MANIFEST_REPORT_PATH')
    # Full controls are also called by the original signer before signing and by
    # the Registry on readback. This early call cannot substitute for those hops.
    review_controls(root, manifest, g.physical(root, request['criteria']['path']),
                    g.physical(root, request['judge_runtime_attestation']['path']), g.root_identity(root))
    reviewers = []
    for layer in ('p0', 'p1', 'p2'):
        result = g.obj(root, request[layer])
        need(result.get('status') == 'PASS' and
             result.get('subject_manifest_sha256') == request['manifest']['sha256'] and
             type(result.get('reviewer_identity')) is str and result['reviewer_identity'],
             'ACTUAL_DAILY_NATIVE_SCOPED_REVIEW:' + layer)
        intake.review_activity(root, result, layer, request['manifest']['sha256'])
        reviewers.append(result['reviewer_identity'])
    need(type(manifest.get('constructed_by')) is str and manifest['constructed_by'] and
         len(set(reviewers)) >= 2 and manifest['constructed_by'] != reviewers[-1],
         'ACTUAL_DAILY_NATIVE_REVIEW_INDEPENDENCE')
    return request, manifest[field]


def parent_revoked(root, scope, parent, g):
    path = g.physical(root, '14_ledgers/research_daily_envelopes/parent-' + parent['parent_id'] + '/revocation.json')
    if not path.exists():
        return False
    value = g.decode(g.raw_file(path, 131072))
    need(type(value) is dict and set(value) == {'record', 'signature'}, 'PARENT_REVOCATION_RECORD')
    body = value['record']
    need(type(body) is dict and set(body) == {'schema', 'parent_acceptance', 'parent_sha256',
         'at_utc', 'no_refund'} and body['schema'] == 'original_daily_parent_revoke_v1' and
         body['parent_acceptance'] == scope['parent_acceptance'] and
         body['parent_sha256'] == digest(parent) and body['no_refund'] is True,
         'PARENT_REVOCATION_SCOPE_IDENTITY')
    instant(body['at_utc'])
    expected = hmac.new(g.key(root), DOMAIN + b'parent-revoke\0' + encoded(body), hashlib.sha256).hexdigest()
    need(type(value['signature']) is str and hmac.compare_digest(value['signature'], expected),
         'ORIGINAL_KEY_PARENT_REVOCATION_SIGNATURE')
    return True


def revoke_parent_original(root, acceptance):
    import research_deterministic_grant as g
    from research_development_supply import frozen
    with original_writer_locks(root):
        now = datetime.now(timezone.utc)
        scope = authenticated(root, acceptance, now, live=False, writer=True)
        parent = g.authenticated_scope(root, scope['parent_acceptance'], PARENT_FIELD)
        if parent_revoked(root, scope, parent, g):
            return {'revoked_parent': parent['parent_id'], 'replay': True, 'no_refund': True}
        body = {'schema': 'original_daily_parent_revoke_v1',
                'parent_acceptance': scope['parent_acceptance'], 'parent_sha256': digest(parent),
                'at_utc': stamp(datetime.now(timezone.utc)), 'no_refund': True}
        signature = hmac.new(g.key(root), DOMAIN + b'parent-revoke\0' + encoded(body), hashlib.sha256).hexdigest()
        path = g.physical(root, '14_ledgers/research_daily_envelopes/parent-' + parent['parent_id'] + '/revocation.json')
        frozen(path, encoded({'record': body, 'signature': signature}))
        need(parent_revoked(root, scope, parent, g), 'PARENT_REVOCATION_READBACK')
        return {'revoked_parent': parent['parent_id'], 'replay': False, 'no_refund': True,
                'Tasks_touched': False, 'settlement_still_allowed': True}


def frozen_candidate_source(root, scope, candidate, state, g):
    """Only candidates in the Native-signed immutable Source may be reserved."""
    source = g.obj(root, scope['candidate_source'], 16777216)
    need(type(source) is dict and set(source) == {'schema', 'allocation_id', 'candidates'} and
         source['schema'] == 'daily_research_frozen_candidate_catalog_v1' and
         source['allocation_id'] == scope['allocation_id'], 'SIGNED_CANDIDATE_CATALOG')
    rows = source['candidates']
    need(type(rows) is list and 1 <= len(rows) <= 4096, 'BOUNDED_CANDIDATE_SOURCE')
    ids, tasks, meanings = set(), set(), set()
    for row in rows:
        validate_candidate(row)
        need(row['candidate_id'] not in ids and row['task_id'] not in tasks and
             row['semantic_sha256'] not in meanings, 'SOURCE_CANDIDATE_TASK_SEMANTIC_UNIQUE')
        ids.add(row['candidate_id']); tasks.add(row['task_id']); meanings.add(row['semantic_sha256'])
    need(sum(row == candidate for row in rows) == 1, 'EXACT_SIGNED_CANDIDATE_REQUIRED')
    existing = state['reservations'].get(candidate['candidate_id'])
    if existing is not None:
        need(existing == candidate, 'RESERVATION_REPLAY_CONFLICT')
        return
    canonical = g.latest_tasks(root)
    need(type(canonical) is dict and candidate['task_id'] not in canonical,
         'NEW_DAILY_TASK_NOT_ALREADY_CANONICAL')
    need(all((row.get('params') or {}).get('research_semantic_sha256') != candidate['semantic_sha256']
             for row in canonical.values()), 'NEW_DAILY_RESEARCH_SEMANTIC_NOT_ALREADY_CANONICAL')


def original_cost_usage(evidence, task, per_job):
    """Read the original recomputed resource join; never infer CPU from wall."""
    import math
    conformance = evidence.get('native_execution_conformance')
    resource = conformance.get('owned_leaf_resource_join') if type(conformance) is dict else None
    if resource is None:
        return {'actual_cpu_100ns': None, 'actual_wall_ms': None,
                'peak_job_commit_bytes': None, 'status': 'UNKNOWN_NO_ORIGINAL_MEASURED_RESOURCE_JOIN'}
    need(type(resource) is dict and resource.get('schema') == 'owned_leaf_received_resource_join_v2' and
         all(resource.get(k) == task.get(k) for k in ('task_id', 'claim_id', 'worker_generation')) and
         resource.get('historical_finance_refunded') is False and
         resource.get('effective_research_byte_credit') is None,
         'SAME_ORIGINAL_RECOMPUTED_MEASURED_CLAIM')
    cpu, wall, peak = (resource.get(k) for k in
                      ('actual_cpu_100ns', 'wall_ms', 'peak_job_commit_bytes'))
    need(type(cpu) is int and 0 <= cpu <= per_job['cpu_100ns'] and
         type(wall) in (int, float) and math.isfinite(wall) and
         0 <= wall <= per_job['wall_ms'] and type(peak) is int and
         0 <= peak <= per_job['ram_peak_bytes'], 'ORIGINAL_MEASURED_USAGE_WITHIN_JOB')
    return {'actual_cpu_100ns': cpu, 'actual_wall_ms': math.ceil(wall),
            'peak_job_commit_bytes': peak, 'status': 'ORIGINAL_RECOMPUTED_JOB_USAGE',
            'wall_accounting': 'CEIL_MILLISECONDS_RAW_VALUE_PRESERVED_IN_COST_REFERENCE'}


def settle_failure_original(root, acceptance, candidate_id):
    """Only the original authenticated reviewed termination can close failure.

    Unsupported failures retain their reservation and UNKNOWN usage; there is
    no refund, fresh computation, status rewrite or success/effective byte credit.
    """
    import research_deterministic_grant as g
    import research_program_controller as controller
    from research_program_review import reviewed_termination
    from research_development_supply import frozen
    with original_writer_locks(root):
        now = datetime.now(timezone.utc)
        scope = authenticated(root, acceptance, now, live=False, writer=True)
        need(scope['source_pins'].get('research_program_controller.py') ==
             g.reference(root, Path(controller.__file__))['sha256'], 'LOADED_FAILURE_CONSUMER_SOURCE')
        state = read_signed_events(root, scope, g)
        candidate = state['reservations'].get(candidate_id)
        need(candidate is not None, 'EXISTING_DAILY_RESERVATION')
        replay = settlement_replay(root, scope, state, candidate_id, 'settle_failure', g)
        if replay is not None: return replay
        program = g.obj(root, candidate['program'])
        rows, received = controller.canonical_program_rows(program, root)
        reviewed = reviewed_termination(root, program, rows, {}, received_evidence=received)
        need(reviewed is not None, 'ORIGINAL_AUTHENTICATED_FAILURE_REVIEW_REQUIRED')
        value, review_ref = reviewed
        task = g.latest_tasks(root).get(candidate['task_id'])
        covered = [row for row in value['covered_trials'] if row['trial_id'] == candidate['trial_id']]
        need(type(task) is dict and task.get('status') == 'failed' and len(covered) == 1 and
             covered[0].get('task_id') == task['task_id'] and
             covered[0].get('claim_id') == task.get('claim_id') and bool(task.get('claim_id')),
             'SAME_AUTHENTICATED_FAILED_CANDIDATE_CLAIM')
        request = {'candidate_id': candidate_id, 'task_id': candidate['task_id'],
                   'claim_id': task['claim_id'], 'failure_disposition': reference(review_ref),
                   'canonical_task_sha256': g.digest(task), 'actual_cpu_100ns': None,
                   'actual_wall_ms': None, 'no_refund': True}
        event, result = next_event(scope, state, 'settle_failure', request, datetime.now(timezone.utc))
        if event is not None:
            signature = hmac.new(g.key(root), DOMAIN + encoded(event), hashlib.sha256).hexdigest()
            frozen(folder(root, scope, g) / ('event-%05d.json' % event['sequence']),
                   encoded({'event': event, 'signature': signature}))
            need(read_signed_events(root, scope, g) == result, 'FAILURE_SETTLEMENT_READBACK')
        freeze_parent_failure_halt(root, scope, g)
        return {'projection': result, 'replay': event is None, 'cost_consumed': False,
                'failure_consumed': True, 'effective_bytes_certified': 0,
                'no_refund': True, 'usage_status': 'UNKNOWN_NOT_ZERO',
                'next_compute': 'BLOCKED_UNTIL_DISTINCT_AUTHORIZED_DAILY_CANDIDATE'}


TASK_POLICY = 'original_daily_research_task_policy_v1'
NAMESPACE_INTERSECTION = 'daily_resource_authority_original_owned_namespace_intersection_v1'


def task_limits(scope):
    """New versioned daily limits, never passed to the old finite validator."""
    job = validate_job(scope['per_job'], validate_caps(scope['caps']))
    return {'max_executions': 1, 'max_task_seconds': job['wall_ms']//1000,
            'max_concurrent_executions': 1,
            'max_project_bytes_per_business_day': scope['caps']['reserved_output_bytes'],
            'max_output_bytes_per_execution': job['output_bytes'],
            'temporary_peak_bytes': job['temporary_peak_bytes'],
            'ram_peak_bytes': job['ram_peak_bytes'], 'max_epoch_seconds': 86400,
            'max_lease_seconds': min(300, job['wall_ms']//1000)}


def owned_namespace_intersection(root, scope, candidate, g):
    """Reuse the original frozen leaf namespace as an additional strict cap.

    This is not an issued finite epoch, new old-ticket time or a financial refund.
    Both the new daily authority and every original namespace limit must pass.
    """
    program = g.obj(root, candidate['program'])
    projection = {'schema_version': NAMESPACE_INTERSECTION,
                  'catalog': [candidate['catalog_item']], 'epoch': 1,
                  'expires_at': program['expires_at'], 'daily_scope_sha256': digest(scope)}
    binding = g.finite_namespace_binding(root, projection)
    need(type(binding) is dict and binding.get('schema') ==
         'original_signed_catalog_owned_leaf_binding_v2' and
         binding.get('task_id') == candidate['task_id'], 'ORIGINAL_OWNED_NAMESPACE_REQUIRED')
    rows = binding['envelope']['epoch_leaf_map']
    matching = [r for r in rows if r['task_id'] == candidate['task_id']]
    need(len(matching) == 1 and type(matching[0]['epoch']) is int and
         1 <= matching[0]['epoch'] <= 3, 'ORIGINAL_NAMESPACE_LEAF_INDEX')
    projection['epoch'] = matching[0]['epoch']
    need(instant(projection['expires_at']) <= instant(binding['envelope']['expires_at']) and
         instant(projection['expires_at']) <= instant(scope['expires_at']),
         'NO_EXTENSION_OF_OLD_NAMESPACE_OR_DAILY_WINDOW')
    binding['_verified_policy'] = projection
    return binding


def reservation_reference(root, scope, candidate, g):
    """Find a verified immutable reservation event after complete HMAC replay."""
    state = read_signed_events(root, scope, g)
    need(state['allocated'] and state['reservations'].get(candidate['candidate_id']) == candidate,
         'ACTUAL_SIGNED_DAILY_RESERVATION_REQUIRED')
    matches = []
    for path in sorted(folder(root, scope, g).glob('event-*.json')):
        record = g.decode(g.raw_file(path, 1048576))
        event = record['event']
        if event['operation'] == 'reserve' and event['request'] == candidate:
            matches.append((g.reference(root, path), event['at_utc']))
    need(len(matches) == 1, 'ONE_HMAC_VERIFIED_RESERVATION_EVENT')
    return matches[0]


def task_policy_value(root, scope, acceptance, candidate, g):
    reservation, issued = reservation_reference(root, scope, candidate, g)
    program = g.obj(root, candidate['program'])
    binding = owned_namespace_intersection(root, scope, candidate, g)
    return {'schema_version': TASK_POLICY, 'acceptance': reference(acceptance),
            'candidate': copy.deepcopy(candidate), 'reservation': reservation,
            'catalog': [copy.deepcopy(candidate['catalog_item'])],
            'epoch': binding['_verified_policy']['epoch'],
            'issued_at': issued, 'expires_at': program['expires_at'],
            'limits': task_limits(scope), 'per_job': copy.deepcopy(scope['per_job']),
            'daily_caps': copy.deepcopy(scope['caps']),
            'namespace_intersection': copy.deepcopy(binding['_verified_policy']),
            'no_refund': True}


def policy_task_resources(policy, task):
    """Controller parameter shape only; actual authority remains admission()."""
    need(policy.get('schema_version') == TASK_POLICY and policy.get('no_refund') is True,
         'DAILY_TASK_POLICY_TYPE')
    validate_job(policy['per_job'], validate_caps(policy['daily_caps']))
    job = policy['per_job']
    timeout = (task.get('params') or {}).get('timeout_seconds')
    need(type(timeout) is int and 0 < timeout*1000 <= job['wall_ms'], 'DAILY_TASK_WALL_BOUND')
    return {'output_bytes': job['output_bytes'], 'worker_seconds': timeout, 'model_calls': 0}


def verified_task_policy(root, policy, now, *, live=True):
    import research_deterministic_grant as g
    fields = {'schema_version','acceptance','candidate','reservation','issued_at','expires_at','catalog','epoch',
              'limits','per_job','daily_caps','namespace_intersection','no_refund'}
    need(type(policy) is dict and set(policy) == fields and policy['schema_version'] == TASK_POLICY,
         'DAILY_TASK_POLICY_FIELDS')
    scope = authenticated(root, policy['acceptance'], now, live=live)
    candidate = validate_candidate(policy['candidate'])
    state = read_signed_events(root, scope, g)
    need(not live or (not state['revoked'] and not state['compute_halted']),
         'DAILY_ALLOCATION_REVOKED_OR_COMPUTE_HALTED')
    frozen_candidate_source(root, scope, candidate, state, g)
    need(policy == task_policy_value(root, scope, policy['acceptance'], candidate, g),
         'DAILY_TASK_POLICY_EXACT_DERIVATION')
    need(not live or instant(scope['not_before']) <= now < instant(policy['expires_at']),
         'DAILY_TASK_AND_ORIGINAL_NAMESPACE_LIVE')
    return scope, candidate, state


def validate_policy(policy, now):
    """Pure preengine shape gate; the original claim_guard authenticates first."""
    fields = {'schema_version','acceptance','candidate','reservation','issued_at','expires_at','catalog','epoch',
              'limits','per_job','daily_caps','namespace_intersection','no_refund'}
    need(type(policy) is dict and set(policy)==fields and policy['schema_version']==TASK_POLICY and
         policy['no_refund'] is True,'DAILY_TASK_POLICY_FIELDS')
    candidate=validate_candidate(policy['candidate'])
    reference(policy['acceptance']);reference(policy['reservation'])
    need(policy['catalog']==[candidate['catalog_item']] and type(policy['epoch']) is int and
         1<=policy['epoch']<=3,'ORIGINAL_LEAF_CATALOG_INTERSECTION')
    validate_job(policy['per_job'],validate_caps(policy['daily_caps']))
    need(policy['limits']==task_limits({'per_job':policy['per_job'],'caps':policy['daily_caps']}) and
         instant(policy['issued_at'])<=now<instant(policy['expires_at']),
         'DAILY_TASK_POLICY_LIVE_AND_LIMITS_DERIVED')
    return policy


def admission(root, task, *, now=None, states=None, generation=None, node=None,
              retained_reply_token=None):
    """Typed daily branch of the same API/claim/renewal admission contract."""
    import research_deterministic_grant as g
    import research_program_controller as controller
    import qf_owned_leaf_resource_v2 as owned
    params = task.get('params') or {}
    binding_ref = reference(params.get('deterministic_grant'))
    policy = g.obj(root, binding_ref)
    scope, candidate, projection = verified_task_policy(root, policy, datetime.now(timezone.utc))
    need(task.get('task_id') == candidate['task_id'] and task.get('target_node') == 'local-01' and
         task.get('task_type') == 'freqtrade_min_backtest' and
         all(params.get(k) is True for k in ('research_only','live_forbidden',
                                           'dry_run_forbidden','require_trade_cashflows')) and
         params.get('candidate_stage') == 'discovery' and not params.get('oos_timerange') and
         not {'provider','model','tools'} & set(params), 'DAILY_FROZEN_RESEARCH_ONLY_TASK')
    registry = g._PROSPECTIVE_REGISTRY.get() or g.decode(g.raw_file(g.physical(root,g.REGISTRY),16777216))
    refs = [r for r in registry.get('programs',[]) if r.get('enabled')]
    need(len(refs)==1, 'ONE_ORIGINAL_DAILY_PROGRAM_OWNER')
    program = g.obj(root,{k:refs[0][k] for k in ('path','sha256')})
    expected_program = g.obj(root,candidate['program'])
    expected_program.update(enabled=True,registered=True,deterministic_grant=binding_ref)
    need(program == expected_program and params.get('research_program_id')==program['program_id'] and
         params.get('research_program_sha256')==g.digest(program), 'DAILY_PROGRAM_SOURCE_JOIN')
    trial = program['trials'][0]
    expected = controller.build_task(program,{'trial':trial,
        'research_semantic_sha256':g.digest(trial['research_identity'])},root)
    observational = {'pre_emit_gate','research_identity_v7','mechanism_lineage_id','artifact_instance_id',
                     'experiment_id','validation_window_id','evidence_instance_id'}
    lifecycle = {'params','status','event','timestamp','created_at'}
    need(not set(params)-set(expected['params'])-observational and
         all(params.get(k)==v for k,v in expected['params'].items()) and
         all(task.get(k)==v for k,v in expected.items() if k not in lifecycle), 'DAILY_TASK_UNMUTATED')
    states = g.latest_tasks(root) if states is None else states
    if retained_reply_token is not None:
        need(states.get(task['task_id'])==task,'DAILY_RETAINED_REPLY_SAME_CANONICAL_CLAIM')
    existing = states.get(task['task_id'])
    need(existing is None or (existing.get('params') or {}).get('deterministic_grant')==binding_ref,
         'DAILY_TASK_ID_NOT_REASSIGNED')
    value = g.decode(g.raw_file(g.physical(root,'14_ledgers/latest_node_state.json'),16777216))
    value = value.get('workers',value).get('local-01') or {}
    generation = generation or value.get('runtime_instance_id')
    need(node in (None,'local-01'), 'DAILY_NODE_BOUND')
    namespace = owned_namespace_intersection(root, scope, candidate, g)
    import time as _clock
    resource_started=_clock.monotonic();first_pair=None;terminal_pair=None;stages=[]
    try:
        initial_value = g.fresh_resource(root,policy['limits'],'local-01',generation,
            datetime.now(timezone.utc),states,
            current_task=task['task_id'] if task['task_id'] in states else None,
            retained_reply_token=retained_reply_token,namespace_binding=namespace)
        first_pair=(initial_value,datetime.now(timezone.utc))
        stages.append(('initial_sample_checked',_clock.monotonic()-resource_started))
        need(initial_value.get('runtime_instance_id')==generation,
             'DAILY_INITIAL_RESOURCE_SAME_GENERATION')
        checked = datetime.now(timezone.utc)
        final_scope, final_candidate, final_projection = verified_task_policy(root,policy,checked)
        need(final_scope==scope and final_candidate==candidate and final_projection==projection,
             'DAILY_AUTHORITY_AND_RESERVATION_UNCHANGED')
        stages.append(('original_Source_qualified',_clock.monotonic()-resource_started))
        # The second original resource read follows slow authority IO. No third
        # read and no age/expiry relaxation; original claim/project guards remain.
        value = g.fresh_resource(root,policy['limits'],'local-01',generation,
            datetime.now(timezone.utc),states,
            current_task=task['task_id'] if task['task_id'] in states else None,
            retained_reply_token=retained_reply_token,namespace_binding=namespace)
        terminal_pair=(value,datetime.now(timezone.utc))
        stages.append(('terminal_sample_checked',_clock.monotonic()-resource_started))
        need(value.get('runtime_instance_id')==generation,
             'DAILY_TERMINAL_RESOURCE_SAME_GENERATION')
        # All remaining checks are pure and use the clock after the real read.
        final = datetime.now(timezone.utc)
        need(instant(scope['not_before']) <= final < instant(scope['expires_at']) and
             final < instant(policy['expires_at']), 'DAILY_TERMINAL_SCOPE_POLICY_LIVE')
        need(0 <= (final-g.timestamp(value['timestamp'])).total_seconds() <= 90,
             'ORIGINAL_DAILY_TERMINAL_NODE_FRESH')
        owned.native_resources(value.get('owned_leaf_native_sample'),final,namespace['leaf']['resource_policy'])
        from qf_current_eligible_issuer_r8 import _owned_sample_cut
        _owned_sample_cut(initial_value,value,generation,first_pair[1],final,stages)
        if retained_reply_token is not None:
            need(final < g.timestamp(task['lease_expires_at']),'ORIGINAL_DAILY_REPLY_LEASE_LIVE')
        return min(instant(policy['expires_at']),final+timedelta(seconds=policy['limits']['max_lease_seconds']))
    except Exception as error:
        try:
            from qf_current_eligible_issuer_r8 import _resource_failure_note
            _resource_failure_note(error,'observer_first_admission',first_pair,terminal_pair,resource_started,stages)
        except Exception:
            pass # Notes never authorize, mask or replace the original refusal.
        raise


def observe_current_readonly(root, policy):
    """Original observer keeps dispatching; the same daemon owns daily writes.

    Returning None is not cost consumption. The daily issuer tick below must be
    adopted in the existing persistent daemon before this version is enabled.
    """
    verified_task_policy(root,policy,datetime.now(timezone.utc),live=False)
    return None


def reserve_physical(root, scope, g):
    """Every new reservation rechecks the actual 25%/D physical margins."""
    parent = g.authenticated_scope(root,scope['parent_acceptance'],PARENT_FIELD)
    upper = g.obj(root,parent['resource_decision'],131072)
    physical = fresh_native_physical(root)
    validate_main_upper(upper,physical,datetime.now(timezone.utc))


def prior_original_consumption(root, registry, g, controller, scope=None):
    """A Registry transition must consume the prior cost or verified failure."""
    active = [r for r in registry.get('programs',[]) if r.get('enabled')]
    need(len(active)==1,'DAILY_FORWARD_REQUIRES_ONE_ACTUAL_PRIOR_PROGRAM')
    prior = g.obj(root,{k:active[0][k] for k in ('path','sha256')})
    costs = controller.observed_program_evidence(prior,root)
    trial_ids = {t['trial_id'] for t in prior['trials']}
    if set(costs)==trial_ids and all(type(v) is dict and
            'development_interpretation' in v for v in costs.values()):
        return {'kind':'ORIGINAL_RECOMPUTED_COST_CONSUMED','program':active[0],
                'evidence':costs,'success_is_not_profit':True,'no_refund':True}
    from research_program_review import reviewed_termination
    rows, received = controller.canonical_program_rows(prior,root)
    reviewed = reviewed_termination(root,prior,rows,{},received_evidence=received)
    if reviewed is None and scope is not None:
        return native_stopped_prior(root,scope,registry,g)
    need(reviewed is not None,'PRIOR_COST_OR_ORIGINAL_REVIEWED_FAILURE_REQUIRED')
    return {'kind':'ORIGINAL_REVIEWED_FAILURE_CONSUMED','program':active[0],
            'disposition':reviewed[1],'not_success':True,'no_refund':True}


def publish_original(root, acceptance, candidate_id):
    """Same original program Registry/CAS/preview; never writes a Task."""
    import research_deterministic_grant as g
    import research_program_controller as controller
    from research_development_supply import frozen, replace_checked
    with original_writer_locks(root):
        now = datetime.now(timezone.utc)
        scope = authenticated(root,acceptance,now,live=False,writer=True)
        state = read_signed_events(root,scope,g)
        candidate = state['reservations'].get(candidate_id)
        need(candidate is not None, 'SIGNED_RESERVATION_FOR_PUBLICATION_OR_RECEIPT_REPAIR')
        frozen_candidate_source(root,scope,candidate,state,g)
        policy = task_policy_value(root,scope,acceptance,candidate,g)
        base = folder(root,scope,g)/('candidate-'+candidate_id)
        policy_raw = encoded(policy)
        policy_path = base/'task-policy.json'
        policy_ref = {'path':str(policy_path.relative_to(root)),
                      'sha256':hashlib.sha256(policy_raw).hexdigest()}
        program = g.obj(root,candidate['program'])
        program.update(enabled=True,registered=True,deterministic_grant=policy_ref)
        program_path = base/'active-program.json'
        program_raw = g.encoded(program)
        program_ref = {'path':str(program_path.relative_to(root)),
                       'sha256':hashlib.sha256(program_raw).hexdigest()}
        current = g.raw_file(g.physical(root,g.REGISTRY),16777216)
        intent_path, receipt_path = base/'publication-intent.json', base/'publication.json'
        if intent_path.exists():
            tx = g.decode(g.raw_file(intent_path,16777216))
            need(tx.get('policy')==policy_ref and tx.get('program')==program_ref and
                 tx.get('candidate')==candidate and current in
                 (tx['before'].encode(),tx['after'].encode()),'DAILY_PUBLICATION_REPLAY_EXACT_CAS')
        else:
            registry = g.decode(current)
            consumed = prior_original_consumption(root,registry,g,controller,scope)
            after = copy.deepcopy(registry)
            for row in after['programs']:
                if row.get('enabled'):
                    if consumed['kind']==STOP_ACTION:
                        row.update(enabled=False,pending_settlement_preserved=True,
                                   supply_stopped_by=consumed['transition'])
                    else:
                        row.update(enabled=False,historical_economic_result_preserved=True,
                                   completed_followed_by=program_ref)
            need(not any(r.get('path')==program_ref['path'] for r in after['programs']),
                 'DAILY_PROGRAM_PATH_NOT_REUSED')
            after['programs'].append(dict(enabled=True,**program_ref))
            after['development_supply']=dict(enabled=True,**policy_ref)
            tx={'schema':'daily_original_Registry_publication_intent_v1','policy':policy_ref,
                'program':program_ref,'candidate':candidate,'before':current.decode(),
                'after':g.encoded(after).decode(),'consumed_prior':consumed,
                'no_refund':True,'task_write':False,'new_scheduler':False}
            frozen(intent_path,g.encoded(tx))
        frozen(policy_path,policy_raw)
        frozen(program_path,program_raw)
        controller.validate_program_contract(program)
        if current==tx['after'].encode():
            # Exact receipt completion only. Never CAS/re-enable/re-reserve.
            prior_proof=g.decode(g.raw_file(base/'prepublication-validation.json',131072))
            need(prior_proof.get('registry_after_sha256')==g.sha(tx['after'].encode()) and
                 prior_proof.get('program_sha256')==g.digest(program) and
                 prior_proof.get('semantic_admission')=='PASS' and
                 prior_proof.get('canonical_write') is False,'DAILY_RECEIPT_REPAIR_PROOF')
            frozen(receipt_path,g.encoded(tx))
            return {'status':'DAILY_EXACT_PUBLICATION_RECEIPT_COMPLETED',
                    'task_write':False,'replay':True,'policy':policy_ref}
        need(candidate_id not in state['settlements'], 'SETTLED_CANDIDATE_CANNOT_BE_REPUBLISHED')
        authenticated(root,acceptance,datetime.now(timezone.utc),writer=True)
        controller.validate_program(program,datetime.now(timezone.utc))
        reserve_physical(root,scope,g)
        proof = g.publication_preview(root,program,tx['after'].encode())
        frozen(base/'prepublication-validation.json',g.encoded(proof))
        terminal = authenticated(root,acceptance,datetime.now(timezone.utc),writer=True)
        need(terminal==scope and datetime.now(timezone.utc)<instant(policy['expires_at']),
             'DAILY_PUBLICATION_FINAL_LIVE_AUTHORITY')
        replace_checked(g.physical(root,g.REGISTRY),current,tx['after'].encode())
        need(g.raw_file(g.physical(root,g.REGISTRY),16777216)==tx['after'].encode(),
             'DAILY_ORIGINAL_REGISTRY_CAS_READBACK')
        frozen(receipt_path,g.encoded(tx))
        return {'status':'DAILY_ORIGINAL_PROGRAM_PUBLISHED_AWAIT_ORIGINAL_OBSERVER',
                'task_write':False,'replay':False,'policy':policy_ref,
                'consumed_prior':tx['consumed_prior']['kind']}


def tick_original(root):
    """One existing-daemon call, one serial candidate; no internal scheduler."""
    import research_deterministic_grant as g
    root = Path(root)
    acceptance = g.decode(g.raw_file(g.physical(root,'09_configs/daily_research_issuer_scope.json')))
    scope = authenticated(root,acceptance,datetime.now(timezone.utc),live=False,writer=True)
    import research_program_controller as controller
    consume_retained_original_supply(root,scope,g,controller)
    previous = prior_window_consumer(root, acceptance, scope, g)
    if previous is not None: return previous
    state = read_signed_events(root,scope,g)
    repaired = repair_visible_daily_publication(root, acceptance, scope, state, g)
    if repaired is not None: return repaired
    active = [k for k in state['reservations'] if k not in state['settlements']]
    need(len(active)<=1,'DAILY_ONE_ACTIVE_RESERVATION')
    if active:
        key=active[0];candidate=state['reservations'][key]
        task=g.latest_tasks(root).get(candidate['task_id'])
        if task is None:
            if state['revoked'] or not (instant(scope['not_before'])<=datetime.now(timezone.utc)<instant(scope['expires_at'])):
                return {'status':'EXPIRED_UNEMITTED_RESERVATION_RETAINED_NO_REFUND','candidate_id':key,
                        'task_write':False,'effective_research_bytes':state['effective_research_bytes']}
            return publish_original(root,acceptance,key)
        if task.get('status') in ('success','completed'):
            outcome=settle_cost_original(root,acceptance,key)
            return {'status':'DAILY_ORIGINAL_COST_CONSUMED','candidate_id':key,
                    'usage_status':outcome['usage_status'],'native_resource_usage':outcome['native_resource_usage'],
                    'effective_research_bytes':outcome['projection']['effective_research_bytes'],
                    'new_computation_in_this_call':False}
        if task.get('status')=='failed':
            outcome=settle_failure_original(root,acceptance,key)
            return {'status':'DAILY_ORIGINAL_FAILURE_CONSUMED_NO_REFUND','candidate_id':key,
                    'usage_status':outcome['usage_status'],'effective_research_bytes':0,
                    'new_computation_in_this_call':False}
        return {'status':'WAIT_ORIGINAL_TASK_AND_COST_CONSUMER','candidate_id':key,
                'canonical_status':str(task.get('status'))[:64],'new_computation_in_this_call':False}
    now=datetime.now(timezone.utc)
    if state['revoked'] or state['compute_halted'] or not (instant(scope['not_before'])<=now<instant(scope['expires_at'])):
        return {'status':'DAILY_COMPUTE_EXPIRED_OR_REVOKED_SETTLEMENT_REMAINS_AVAILABLE',
                'effective_research_bytes':state['effective_research_bytes'],'task_write':False}
    if not state['allocated']:
        state=commit_original(root,acceptance,'allocate',{'no_refund':True,'history_refs':scope['history_refs']})['projection']
    if state['reserved']['executions']>=scope['caps']['executions']:
        return {'status':'DAILY_RESERVATION_BUDGET_EXHAUSTED_SETTLEMENT_CONTINUES',
                'reserved_executions':state['reserved']['executions'],'task_write':False}
    source=g.obj(root,scope['candidate_source'],16777216)
    for candidate in source.get('candidates',[]):
        if candidate.get('candidate_id') not in state['reservations']:
            commit_original(root,acceptance,'reserve',candidate)
            return publish_original(root,acceptance,candidate['candidate_id'])
    return {'status':'DAILY_FROZEN_CANDIDATE_POOL_EXHAUSTED_NO_REFILL_OR_REFUND',
            'reserved_executions':state['reserved']['executions'],
            'settled_candidates':len(state['settlements']),
            'effective_research_bytes':state['effective_research_bytes'],'task_write':False}


def main(argv=None):
    import argparse
    import os
    parser=argparse.ArgumentParser(description='Versioned daily Source-bound original issuer')
    parser.add_argument('--root',required=True,type=Path)
    parser.add_argument('--operation',required=True,choices=['tick'])
    args=parser.parse_args(argv)
    need(args.root.is_absolute() and args.root.resolve(strict=True)==args.root and
         os.geteuid()==0,'ACTUAL_ROOT_DAILY_ISSUER_ENTRY')
    try:
        result=tick_original(args.root)
        raw=encoded(result)
        need(len(raw)<=16384,'BOUNDED_PUBLIC_DAILY_RESULT')
        print(raw.decode())
        return 0
    except Exception as error:
        code = str(error) if type(error) is ValueError and re.fullmatch(r'daily_envelope_v1:[A-Za-z0-9_:.-]{1,160}', str(error)) else None
        print(encoded({'status':'HOLD_RECONCILE_TYPED_DAILY_SOURCE','error_class':type(error).__name__,
                       'public_code':code,'raw_error_exported':False,'automatic_retry':False}).decode())
        return 2


PARENT_HALT_DOMAIN = b'quant-fabric/original-research-daily-parent-failure-halt/v1\0'


def parent_compute_halted(root, scope, parent, g):
    path=g.physical(root,'14_ledgers/research_daily_parents/'+parent['parent_id']+'/failure-halt.json')
    if not path.exists():return False
    record=g.decode(g.raw_file(path,131072))
    need(type(record) is dict and set(record)=={'body','signature'},'PARENT_FAILURE_HALT_FIELDS')
    body=record['body']
    need(type(body) is dict and set(body)=={'schema','parent_acceptance','parent_id','failure_event',
         'at_utc','no_refund','resume_contract'} and
         body['schema']=='original_daily_parent_failure_halt_v1' and
         body['parent_acceptance']==scope['parent_acceptance'] and
         body['parent_id']==parent['parent_id'] and body['no_refund'] is True and
         body['resume_contract']=='ORIGINAL_TYPED_MAIN_NATIVE_FORWARD_REPAIR_REQUIRED',
         'SAME_PARENT_FAILURE_HALT')
    reference(body['failure_event']);instant(body['at_utc'])
    expected=hmac.new(g.key(root),PARENT_HALT_DOMAIN+encoded(body),hashlib.sha256).hexdigest()
    need(type(record['signature']) is str and hmac.compare_digest(record['signature'],expected),
         'ORIGINAL_KEY_PARENT_FAILURE_HALT')
    return True


def freeze_parent_failure_halt(root, scope, g):
    """Called only under original_writer_locks after full signed journal replay."""
    from research_development_supply import frozen
    state=read_signed_events(root,scope,g)
    need(state['compute_halted'] is True,'ACTUAL_SIGNED_FAILURE_BEFORE_PARENT_HALT')
    rows=[]
    for path in sorted(folder(root,scope,g).glob('event-*.json')):
        record=g.decode(g.raw_file(path,1048576));event=record['event']
        if event['operation']=='settle_failure':rows.append((path,event))
    need(len(rows)==1,'ONE_ORIGINAL_FAILURE_EVENT_FOR_PARENT_HALT')
    path,event=rows[0]
    parent=g.authenticated_scope(root,scope['parent_acceptance'],PARENT_FIELD)
    body={'schema':'original_daily_parent_failure_halt_v1',
          'parent_acceptance':scope['parent_acceptance'],'parent_id':parent['parent_id'],
          'failure_event':g.reference(root,path),'at_utc':event['at_utc'],'no_refund':True,
          'resume_contract':'ORIGINAL_TYPED_MAIN_NATIVE_FORWARD_REPAIR_REQUIRED'}
    record={'body':body,'signature':hmac.new(g.key(root),PARENT_HALT_DOMAIN+encoded(body),hashlib.sha256).hexdigest()}
    target=g.physical(root,'14_ledgers/research_daily_parents/'+parent['parent_id']+'/failure-halt.json')
    frozen(target,encoded(record))
    need(parent_compute_halted(root,scope,parent,g),'PARENT_HALT_READBACK')


def prior_window_consumer(root, current_acceptance, current_scope, g):
    """At most seven Native-named children; no global outbox/audit scan."""
    parent=g.authenticated_scope(root,current_scope['parent_acceptance'],PARENT_FIELD)
    names=parent['child_allocation_ids']
    need(type(names) is list and len(names)<=7,'BOUNDED_ORIGINAL_PARENT_CHILD_LOOKUP')
    canonical=None
    for name in names:
        need(type(name) is str and NAME.fullmatch(name),'NATIVE_NAMED_ALLOCATION_ID')
        path=g.physical(root,'14_ledgers/research_daily_envelopes/'+name+'/allocation-acceptance.json')
        if not path.exists():continue
        record=g.decode(g.raw_file(path,4096))
        need(type(record) is dict and set(record)=={'schema','allocation_id','acceptance'} and
             record['schema']=='original_daily_accepted_allocation_reference_v1' and
             record['allocation_id']==name,'ACTUAL_ALLOCATION_REFERENCE_RECORD')
        acceptance=reference(record['acceptance'])
        if acceptance==current_acceptance:continue
        scope=authenticated(root,acceptance,datetime.now(timezone.utc),live=False,writer=True)
        need(scope['parent_acceptance']==current_scope['parent_acceptance'] and scope['allocation_id']==name,
             'SAME_NATIVE_PARENT_OLD_WINDOW')
        state=read_signed_events(root,scope,g)
        repaired=repair_visible_daily_publication(root,acceptance,scope,state,g)
        if repaired is not None:return repaired
        if state['compute_halted']:
            with original_writer_locks(root):freeze_parent_failure_halt(root,scope,g)
            return {'status':'PARENT_COMPUTE_HALTED_PRIOR_FAILURE_SETTLEMENT_PRESERVED',
                    'allocation_id':name,'new_computation_in_this_call':False}
        pending=[k for k in state['reservations'] if k not in state['settlements']]
        need(len(pending)<=1,'ONE_PRIOR_WINDOW_PENDING_RESERVATION')
        if not pending:continue
        key=pending[0];candidate=state['reservations'][key]
        if canonical is None:canonical=g.latest_tasks(root)
        task=canonical.get(candidate['task_id'])
        if task is None:
            return {'status':'HOLD_PRIOR_UNEMITTED_RESERVATION_TYPED_DISPOSITION_REQUIRED',
                    'allocation_id':name,'candidate_id':key,'no_refund':True,
                    'new_computation_in_this_call':False}
        if task.get('status') in ('success','completed'):
            result=settle_cost_original(root,acceptance,key)
            return {'status':'PRIOR_WINDOW_ORIGINAL_COST_CONSUMED_AFTER_EXPIRY',
                    'allocation_id':name,'candidate_id':key,'usage_status':result['usage_status'],
                    'native_resource_usage':result['native_resource_usage'],
                    'new_computation_in_this_call':False}
        if task.get('status')=='failed':
            settle_failure_original(root,acceptance,key)
            return {'status':'PRIOR_WINDOW_ORIGINAL_FAILURE_CONSUMED_AFTER_EXPIRY',
                    'allocation_id':name,'candidate_id':key,'no_refund':True,
                    'new_computation_in_this_call':False}
        return {'status':'WAIT_PRIOR_WINDOW_ORIGINAL_CANONICAL_TASK',
                'allocation_id':name,'candidate_id':key,
                'new_computation_in_this_call':False}
    return None


def repair_visible_daily_publication(root, acceptance, scope, state, g):
    """Complete only the exact already-visible CAS, before cost/new dispatch."""
    for key in state['reservations']:
        base=folder(root,scope,g)/('candidate-'+key)
        intent,receipt=base/'publication-intent.json',base/'publication.json'
        if not intent.exists() or receipt.exists():continue
        tx=g.decode(g.raw_file(intent,16777216))
        current=g.raw_file(g.physical(root,g.REGISTRY),16777216)
        if current==tx['after'].encode():
            return publish_original(root,acceptance,key)
        need(current==tx['before'].encode(),'PARTIAL_DAILY_PUBLICATION_FOREIGN_REGISTRY_HOLD')
        if not(instant(scope['not_before'])<=datetime.now(timezone.utc)<instant(scope['expires_at'])):
            return {'status':'HOLD_EXPIRED_PRE_CAS_PUBLICATION_NO_REENABLE_OR_REFUND',
                    'candidate_id':key,'task_write':False}
    return None


def settlement_replay(root, scope, state, candidate_id, operation, g):
    """A verified signed settlement is reused; archived Task status is irrelevant."""
    old=state['settlements'].get(candidate_id)
    if old is None:return None
    candidate=state['reservations'][candidate_id]
    need(old['task_id']==candidate['task_id'],'RECORDED_SETTLEMENT_CANDIDATE')
    if operation=='settle_cost':
        need('cost_evidence' in old and 'failure_disposition' not in old,
             'RECORDED_FAILURE_CANNOT_BE_RECLASSIFIED_AS_COST')
        evidence=g.obj(root,reference(old['cost_evidence']),16777216)
        conformance=evidence.get('native_execution_conformance') or {}
        resource=conformance.get('owned_leaf_resource_join') or {}
        peak=resource.get('peak_job_commit_bytes')
        need(peak is None or type(peak) is int and 0<=peak<=scope['per_job']['ram_peak_bytes'],
             'RECORDED_NATIVE_PEAK_BOUND')
        usage={'actual_cpu_100ns':old['actual_cpu_100ns'],'actual_wall_ms':old['actual_wall_ms'],
               'peak_job_commit_bytes':peak,'status':'VERIFIED_SIGNED_SETTLEMENT_USAGE_AS_RECORDED'}
        return {'projection':state,'replay':True,'cost_consumed':True,
                'effective_bytes_certified':0,'usage_status':usage['status'],
                'native_resource_usage':usage}
    need('failure_disposition' in old and 'cost_evidence' not in old,
         'RECORDED_COST_CANNOT_BE_RECLASSIFIED_AS_FAILURE')
    g.ref(root,reference(old['failure_disposition']),131072)
    freeze_parent_failure_halt(root,scope,g)
    return {'projection':state,'replay':True,'cost_consumed':False,
            'failure_consumed':True,'effective_bytes_certified':0,'no_refund':True,
            'usage_status':'UNKNOWN_AS_RECORDED_NOT_ZERO',
            'next_compute':'BLOCKED_UNTIL_ORIGINAL_TYPED_MAIN_NATIVE_FORWARD_REPAIR'}




# This transition is signed by the SAME original typed Native parent path.
# Main's JSON alone is not authority. No absence/zero/never-emitted assertion.
UPPER_TRANSITION_SCHEMA = 'Main_R25_daily_resource_upper_decision_v2_supply_transition'
STOP_TRANSITION = 'Main_daily_stop_old_supply_retain_unknown_v1'
STOP_ACTION = 'STOP_OLD_SUPPLY_RETAIN_UNKNOWN'
STOP_REFS = ('old_registry', 'old_scope_pointer', 'old_policy', 'old_grant',
             'old_registration_intent', 'old_registration_publication',
             'old_program', 'old_program_publication', 'old_revocation', 'old_accounting_cut')


def transition_contract(value, upper=None):
    fields = {'schema','transition_id','mission','owner_source','action','decided_at',
              'old_emission_state','old_cost_state','retained_reserved_executions',
              'retained_actual_worker_seconds','no_refund','new_old_supply',
              'settlement_responsibility','history_refs',*STOP_REFS}
    need(type(value) is dict and set(value)==fields and value['schema']==STOP_TRANSITION and
         value['mission']==MISSION and value['action']==STOP_ACTION and
         type(value['transition_id']) is str and NAME.fullmatch(value['transition_id']),
         'TYPED_STOP_OLD_SUPPLY_FIELDS')
    for name in ('owner_source',*STOP_REFS):reference(value[name])
    need(value['owner_source']['sha256']==OWNER_SHA and
         value['old_emission_state']=='UNKNOWN_RETAINED' and
         value['old_cost_state']=='UNKNOWN_RETAINED' and
         type(value['retained_reserved_executions']) is int and
         4<=value['retained_reserved_executions']<=6 and
         value['retained_actual_worker_seconds'] is None and value['no_refund'] is True and
         value['new_old_supply']=='FORBIDDEN' and
         value['settlement_responsibility']=='CONTINUE_ORIGINAL_CONSUMER',
         'STOP_IS_NOT_ABSENCE_COST_ZERO_OR_REFUND')
    instant(value['decided_at'])
    need(type(value['history_refs']) is list and 1<=len(value['history_refs'])<=128,
         'STOP_RETAINED_HISTORY_REFS')
    for old in value['history_refs']:reference(old)
    if upper is not None:
        need(upper['schema']==UPPER_TRANSITION_SCHEMA and
             upper['owner_source']==value['owner_source'] and
             upper['retained_finite']['reserved_executions']==value['retained_reserved_executions'] and
             upper['retained_finite']['actual_worker_seconds'] is None and
             all(old in upper['retained_finite']['history_refs'] for old in value['history_refs']) and
             instant(value['decided_at'])<=instant(upper['created_at']),
             'STOP_MAIN_UPPER_EXACT_RETAINED_JOIN')
    return value


def validate_original_supply_transition(root, transition_ref, g, *, upper=None,
                                        current_registry=None, current_scope=None, native_review=False):
    """Original signed grant/revoke lineage only. No canonical/outbox scan.

    Native parent review calls this with current preimages. Runtime publication
    reuses the same frozen inputs and requires the exact current Registry again.
    No helper prepare, finite issue/register, or invented terminal accounting.
    """
    value=transition_contract(g.obj(root,reference(transition_ref),131072),upper)
    prior=g.obj(root,value['old_policy'],16777216)
    base=g.policy_dir(prior)
    exact={'old_policy':base/'policy.json','old_grant':base/'issued-grant.json',
           'old_registration_intent':base/'registration-intent.json',
           'old_registration_publication':base/'publication.json',
           'old_program':base/'requests/001/active-program.json',
           'old_program_publication':base/'requests/001/publication.json',
           'old_revocation':base/'revocation.json',
           'old_accounting_cut':base/'published-unmaterialized-recovery-cut.json'}
    need(all(value[k]['path']==str(path) for k,path in exact.items()) and
         len(prior.get('catalog',[]))==1,'STOP_EXACT_PRIOR_ORIGINAL_PATHS')
    if native_review:
        # Exact original issued-grant HMAC and Native scope binding; do not
        # import the business Controller/catalogue closure into Native12.
        grant=g.obj(root,value['old_grant'],16777216)
        need(set(grant)=={'schema_version','policy','issued_at','issuer_delegation','signature'} and
             grant['schema_version']=='hermes_deterministic_finite_grant_v1',
             'STOP_NATIVE_ORIGINAL_GRANT_FIELDS')
        unsigned_grant={k:v for k,v in grant.items() if k!='signature'}
        expected_grant=hmac.new(g.key(root),g.DOMAIN+g.encoded(unsigned_grant),hashlib.sha256).hexdigest()
        need(type(grant.get('signature')) is str and hmac.compare_digest(grant['signature'],expected_grant),
             'STOP_NATIVE_ORIGINAL_GRANT_HMAC')
        old_scope_ref,old_signed_scope=g.delegation(root,live=False,scope_ref=grant['issuer_delegation'])
        need(grant['issuer_delegation']==prior['delegation']==old_scope_ref and
             prior['revocation_generation']==old_signed_scope['revocation_generation'],
             'STOP_NATIVE_ORIGINAL_SCOPE_JOIN')
        g.validate_policy(prior,g.timestamp(prior['not_before']))
        g.catalog_scope(root,old_signed_scope,prior)
        need(prior['epoch']<=old_signed_scope['max_epochs'] and
             g.timestamp(old_signed_scope['not_before'])<=g.timestamp(grant['issued_at'])<=g.timestamp(prior['not_before']) and
             g.timestamp(prior['expires_at'])<=g.timestamp(old_signed_scope['expires_at']) and
             all(prior['limits'][k]<=old_signed_scope['limits'][k] for k in prior['limits']),
             'STOP_NATIVE_ORIGINAL_DELEGATED_RESOURCE_BOUNDS')
    else:
        # Runtime RUN keeps the complete original business and accounting
        # revalidation before it can publish or consume. No substituted grant.
        grant,old_signed_scope=g.signed_grant(root,value['old_grant'],live=False)
    need(grant.get('policy')==prior,'STOP_ORIGINAL_SIGNED_POLICY')
    registry=g.obj(root,value['old_registry'],16777216)
    oldplan=(g.obj(root,value['old_registration_intent'],16777216) if native_review else
             g.verify_policy(root,prior,registry,live=False))
    # A prior HMAC-bound intent supplies the old cumulative count, never a
    # new Main JSON number. Add only this original signed policy's one Job.
    accounting=g.obj(root,value['old_accounting_cut'],16777216)
    accounting_unsigned={k:v for k,v in accounting.items() if k!='signature'}
    accounting_fields={'schema_version','recovery_decision','old_grant','old_policy',
        'old_registration_intent','old_registration_publication','old_program',
        'old_program_publication','old_revocation','new_delegation','new_policy_sha256',
        'registry_before_sha256','disposition','cut'}
    accounting_hmac=hmac.new(g.key(root),g.DOMAIN+g.encoded(accounting_unsigned),hashlib.sha256).hexdigest()
    need(set(accounting_unsigned)==accounting_fields and
         accounting_unsigned['schema_version']=='hermes_deterministic_published_unmaterialized_recovery_cut_v1' and
         type(accounting.get('signature')) is str and hmac.compare_digest(accounting['signature'],accounting_hmac) and
         accounting['new_delegation']==prior['delegation'] and
         accounting['new_policy_sha256']==g.digest(prior) and
         accounting['registry_before_sha256']==prior['registry_before_sha256'],
         'STOP_HMAC_ACCOUNTING_CUT_EXACT_POLICY_SCOPE')
    previous_plan=g.obj(root,reference(accounting['old_registration_intent']),16777216)
    need(type(previous_plan.get('total_reserved_executions')) is int and
         0<=previous_plan['total_reserved_executions']<=6 and
         previous_plan['grant']==accounting['old_grant'] and
         previous_plan['policy']==g.obj(root,accounting['old_policy'],16777216) and
         type(prior['limits']['max_executions']) is int and prior['limits']['max_executions']==1 and
         previous_plan['total_reserved_executions']+prior['limits']['max_executions']==value['retained_reserved_executions'] and
         accounting['cut'].get('actual_worker_seconds') is None and
         accounting['cut'].get('no_refund') is True and
         g.timestamp(accounting['cut']['at_utc'])<=g.timestamp(grant['issued_at']),
         'STOP_AUTHENTICATED_CUMULATIVE_RESERVED_NOT_SELF_DECLARED')
    need(oldplan==g.obj(root,value['old_registration_intent'],16777216) and
         oldplan['grant']==value['old_grant'] and
         oldplan['receipt']==g.obj(root,value['old_registration_publication']) and
         oldplan['policy']==prior and
         oldplan['total_reserved_executions']==value['retained_reserved_executions'] and
         oldplan['receipt']['reserved_executions']==1 and
         oldplan['receipt']['reserved_worker_seconds']==300 and
         oldplan['receipt']['actual_worker_seconds'] is None and
         oldplan['receipt']['acceptance'] is False,
         'STOP_ORIGINAL_RESERVED_UNKNOWN_RETAINED')
    if native_review:
        # Reconstruct the whole original registered plan from authenticated
        # policy, exact CAS preimage and HMAC-bound predecessor cumulative count.
        before_plan=oldplan['registry_before'].encode()
        need(g.sha(before_plan)==prior['registry_before_sha256'] and
             prior['predecessor']==accounting['old_policy'],
             'STOP_NATIVE_REGISTRATION_SIGNED_PREIMAGE')
        reconstructed=g.decode(before_plan)
        old_pointer=reconstructed.get('development_supply')or{}
        need(prior['predecessor']=={k:old_pointer[k] for k in ('path','sha256')},
             'STOP_NATIVE_ORIGINAL_PREDECESSOR')
        reconstructed['development_supply']=dict(enabled=True,**value['old_policy'],
            grant=value['old_grant'],epoch=prior['epoch'],revocation_generation=prior['revocation_generation'])
        expected_receipt={'schema_version':g.SCHEMA,'status':'REGISTERED_READ_BACK_NOT_ACCEPTANCE',
            'policy':value['old_policy'],'grant':value['old_grant'],'model_calls':0,'provider_calls':0,
            'reserved_executions':prior['limits']['max_executions'],
            'reserved_worker_seconds':prior['limits']['max_executions']*prior['limits']['max_task_seconds'],
            'actual_worker_seconds':None,'acceptance':False}
        expected_plan={'schema_version':g.SCHEMA,'grant':value['old_grant'],'policy':prior,
            'registry_before':oldplan['registry_before'],'registry_after':g.encoded(reconstructed).decode(),
            'total_reserved_executions':value['retained_reserved_executions'],'receipt':expected_receipt}
        need(oldplan==expected_plan,'STOP_NATIVE_ORIGINAL_REGISTERED_PLAN_DERIVATION')
        for marker in g.spent_paths(prior):
            need(g.decode(g.raw_file(g.physical(root,marker),16777216))==
                 {'grant':value['old_grant'],'intent_sha256':g.sha(g.encoded(oldplan))},
                 'STOP_ORIGINAL_RESERVATION_SPENT_MARKER_RETAINED')
    tx=g.obj(root,value['old_program_publication'],16777216)
    need(tx==g.decode(g.raw_file(g.physical(root,base/'requests/001/publication-intent.json'),16777216)) and
         tx['grant']==value['old_grant'] and tx['program']==value['old_program'] and
         tx['catalog']==prior['catalog'][0] and tx['task_write'] is False and
         tx['economic_acceptance'] is False,'STOP_ORIGINAL_COMMITTED_PUBLICATION')
    program=g.obj(root,prior['catalog'][0]['program'])
    program.update(enabled=True,registered=True,deterministic_grant=value['old_policy'])
    need(program==g.obj(root,value['old_program']),'STOP_EXACT_PRIOR_PROGRAM')
    revoke=g.obj(root,value['old_revocation'],16777216)
    unsigned={k:v for k,v in revoke.items() if k!='signature'}
    before=g.decode(tx['after']);after=copy.deepcopy(before)
    need(before['development_supply']==g.decode(oldplan['registry_after'])['development_supply'],
         'STOP_ORIGINAL_REVOKE_BEFORE_JOIN')
    after['development_supply'].update(enabled=False,revocation_path=value['old_revocation']['path'])
    expected={'schema_version':'hermes_deterministic_revoke_v1','grant':value['old_grant'],
              'delegation':prior['delegation'],'registry_before':tx['after'],
              'registry_after':g.encoded(after).decode(),'at_utc':revoke.get('at_utc'),
              'no_refund':True}
    signature=hmac.new(g.key(root),g.DOMAIN+g.encoded(expected),hashlib.sha256).hexdigest()
    need(unsigned==expected and type(revoke.get('signature')) is str and
         hmac.compare_digest(revoke['signature'],signature) and registry==after and
         g.timestamp(prior['expires_at'])<=g.timestamp(revoke['at_utc'])<=instant(value['decided_at']),
         'STOP_ORIGINAL_REVOKE_HMAC_EXACT_AFTER_NO_REFUND')
    need(type(registry) is dict and len([r for r in registry.get('programs',[]) if r.get('enabled')])==1 and
         any(r.get('enabled') is True and {k:r[k] for k in ('path','sha256')}==value['old_program']
             for r in registry['programs']), 'STOP_ONE_EXACT_OLD_PROGRAM_OWNER')
    need(all(value[k]['path'].startswith('04_reports/') for k in ('old_registry','old_scope_pointer')),
         'STOP_IMMUTABLE_PUBLIC_PREIMAGES_REQUIRED')
    old_scope_raw=g.ref(root,value['old_scope_pointer'],131072)
    if current_scope is not None:
        need(current_scope==old_scope_raw,'STOP_CURRENT_ORIGINAL_SCOPE_PREIMAGE')
    if current_registry is not None:
        need(current_registry==g.ref(root,value['old_registry'],16777216),
             'STOP_CURRENT_REGISTRY_PREIMAGE')
    for old in value['history_refs']:g.ref(root,old,16777216)
    return {'request':value,'request_ref':reference(transition_ref),'prior_program':program,
            'prior_policy':prior,'old_signed_scope':old_signed_scope,'oldplan':oldplan,
            'revoked_registry':registry}


def native_stop_transition_review(root, upper, g, *, historical):
    if upper.get('schema')!=UPPER_TRANSITION_SCHEMA:return None
    pointer=upper['retained_finite']['supply_transition']
    current_registry=None if historical else g.raw_file(g.physical(root,g.REGISTRY),16777216)
    current_scope=None if historical else g.raw_file(g.physical(root,'09_configs/deterministic_research_issuer.json'),131072)
    return validate_original_supply_transition(root,pointer,g,upper=upper,
        current_registry=current_registry,current_scope=current_scope,native_review=True)


def native_stopped_prior(root, scope, registry, g):
    parent=g.authenticated_scope(root,scope['parent_acceptance'],PARENT_FIELD)
    upper=g.obj(root,parent['resource_decision'],131072)
    need(upper.get('schema')==UPPER_TRANSITION_SCHEMA,'ACTUAL_NATIVE_TYPED_STOP_PARENT_REQUIRED')
    # authenticated() already requires the real typed parent review state and
    # exact resource_decision join. A bare Main request is never sufficient.
    record=validate_original_supply_transition(root,upper['retained_finite']['supply_transition'],g,upper=upper,
        current_registry=g.encoded(registry),current_scope=g.raw_file(g.physical(root,'09_configs/deterministic_research_issuer.json'),131072))
    return {'kind':STOP_ACTION,'program':record['request']['old_program'],
            'transition':record['request_ref'],'authenticated_parent':scope['parent_acceptance'],
            'old_emission_state':'UNKNOWN_RETAINED','old_cost_state':'UNKNOWN_RETAINED',
            'reserved_executions_retained':record['request']['retained_reserved_executions'],
            'actual_worker_seconds':None,'no_refund':True,
            'settlement_continues':True,'not_economic_acceptance':True}


def consume_retained_original_supply(root, scope, g, controller):
    """Bounded original cost consumer kept alive, even after daily expiry.

    Does not call activate_next or mutate the old policy/financial record.
    The original Controller still validates canonical claim/result and cost.
    Pending/unknown is retained, never converted into zero or completed.
    """
    with original_writer_locks(root):
        need(scope['source_pins'].get('research_program_controller.py')==g.reference(root,Path(controller.__file__))['sha256'],
             'RETAINED_LOADED_ORIGINAL_COST_CONSUMER')
        parent=g.authenticated_scope(root,scope['parent_acceptance'],PARENT_FIELD)
        upper=g.obj(root,parent['resource_decision'],131072)
        if upper.get('schema')!=UPPER_TRANSITION_SCHEMA:return {'status':'NO_TYPED_RETAINED_FINITE_TRANSITION'}
        record=validate_original_supply_transition(root,upper['retained_finite']['supply_transition'],g,upper=upper)
        program=record['prior_program'];costs=controller.observed_program_evidence(program,root)
        trials={t['trial_id'] for t in program['trials']}
        disposition=None;kind='ORIGINAL_RECOMPUTED_COST'
        if set(costs)!=trials or not all(type(v)is dict and 'development_interpretation'in v for v in costs.values()):
            from research_program_review import reviewed_termination
            rows,received=controller.canonical_program_rows(program,root)
            reviewed=reviewed_termination(root,program,rows,{},received_evidence=received)
            if reviewed is None:
                return {'status':'RETAINED_FINITE_UNKNOWN_SETTLEMENT_PENDING','no_refund':True,
                        'new_old_calculation':False,'transition':record['request_ref']}
            kind='ORIGINAL_REVIEWED_FAILURE';disposition=reviewed[1]
        from research_development_supply import frozen
        body={'schema':'daily_retained_original_finite_cost_consumption_v1',
              'kind':kind,'reviewed_failure':disposition,
              'transition':record['request_ref'],'authenticated_parent':scope['parent_acceptance'],
              'old_program':record['request']['old_program'],'cost_evidence':costs,
              'no_refund':True,'old_reservation_record_untouched':True,
              'effective_bytes_credited':0,'new_old_calculation':False}
        need(len(encoded(body))<=16777216,'RETAINED_COST_RECEIPT_BOUND')
        signature=hmac.new(g.key(root),DOMAIN+b'retained-finite-cost\0'+encoded(body),hashlib.sha256).hexdigest()
        path=folder(root,scope,g)/('retained-finite-cost-'+digest(body)+'.json')
        frozen(path,encoded({'record':body,'signature':signature}))
        need(g.decode(g.raw_file(path,16777216))=={'record':body,'signature':signature},
             'RETAINED_FINITE_COST_CONSUMPTION_READBACK')
        return {'status':('RETAINED_ORIGINAL_COST_CONSUMED' if disposition is None else 'RETAINED_ORIGINAL_REVIEWED_FAILURE_CONSUMED'),'receipt':g.reference(root,path),
                'no_refund':True,'new_old_calculation':False,'effective_bytes_credited':0}


if __name__=='__main__':
    raise SystemExit(main())
