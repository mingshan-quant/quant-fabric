"""Forward typed effects on the ORIGINAL canonical task record; no second ledger.

Registration is an occupied promise, not admission. Terminal task status,
expiration, restart and an empty record set never release it. Only the registered
source component is summed; legacy storage obligations remain separate UNKNOWN.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re

SCHEMA = 'original_D_finite_effect_participant_v2'
LEGACY_SCHEMA = 'original_D_finite_effect_participant_v1'
LEGACY_BOOTSTRAP_MODE = 'original_finite_positive_D_control_bootstrap_v1'
FIELD = 'D_finite_effect_participant_v1'
MODE = 'original_D_finite_effect_participant_stage_v1'
BOOTSTRAP_MODE = 'original_finite_positive_D_operational_bootstrap_v2'
MAX_STATES = 65536
MAX_RECORDS = 256
MAX_BYTES = 1048576
RESERVATION = 268435456
WINDOW_SECONDS = 240
SEAL = object()
CODES = frozenset(('WIRE_BOUND','IDENTITY_FIELDS','SOURCE_SCOPE_SHA','CLOCK_TYPE','CLOCK_ZONE',
    'CANONICAL_SOURCE_SHAPE','ORIGINAL_CLAIM_FENCE','ORIGINAL_LEASE_TOKEN','LEASE_EXPIRED',
    'NATIVE_GENERATION_OR_HEARTBEAT','SOURCE_FIXED_STAGE_TASK','CLAIM_BOUND_SCOPE',
    'ORIGINAL_INTENT_SHA','ORIGINAL_INTENT_BINDING','ORIGINAL_INTENT_SCOPE',
    'RETAINED_RECORD_SHAPE','RETAINED_RECORD_IDENTITY','SOURCE_BOUND',
    'ONE_ORIGINAL_ACTIVE_CLAIM','OCCUPIED_IDENTITY_CONFLICT','PROJECT_INPUT',
    'STATE_SHAPE','EFFECT_ID_CONFLICT','NO_TRUNCATION_RECORD_BOUND','CUT_CHANGED',
    'LOADED_API_IDENTITY','API_SOURCE_CHANGED','ORIGINAL_API_READER','ORIGINAL_CANONICAL_WRITER',
    'CANONICAL_CLAIM_TAIL_BOUND','CANONICAL_CLAIM_BYTES_BOUND','ACCEPTED_CLAIM_UNOBSERVED',
    'ORIGINAL_CLAIM_LOCK','READBACK_FENCE_CHANGED','ORIGINAL_TASK_PROJECTION_PENDING',
    'ACCEPTED_CLAIM_CAS_CHANGED','TERMINAL_API_SOURCE_CHANGED','REGISTERED_PROJECTION_READBACK_UNKNOWN',
    'PARTICIPANT_IMPORT','ORIGINAL_PARTICIPANT_SOURCE_CHANGED','ACTUAL_ORIGINAL_WINDOWS',
    'ACTUAL_TASK_OWNER_SCOPE','WORKER_IDENTITY_CHANGED','LOADED_PARTICIPANT_CHANGED',
    'CLAIM_WINDOW_CHANGED','FINITE_CALLBACK_WINDOW_CHANGED','FINITE_ORIGINAL_LEASE_WINDOW',
    'ACTUAL_LEASE_CUSTODY','NO_AUTOMATIC_REPEAT_REGISTRATION','ORIGINAL_CANONICAL_ACK_REQUIRED',
    'ACK_IDENTITY_CHANGED','OCCUPIED_ACK_REQUIRED','READBACK_CHANGED',
    'DISJOINT_REGISTERED_COMPONENT_REQUIRED','ACTUAL_RECEIVED_WINDOW_REQUIRED',
    'CUT_ORIGINAL_RECEIVER_CHANGED','CUT_WINDOW_CHANGED','INSTALLED_PARTICIPANT_REQUIRED',
    'INSTALLED_PARTICIPANT_CHANGED','UNADOPTED_ONLY','ORIGINAL_CONFIG_PREIMAGE',
    'ORIGINAL_FT2026_8_RUNTIME','ACTUAL_PHYSICAL_SCOPE_CHANGED','ORIGINAL_RESULT_BOUND',
    'TERMINAL_PARTICIPANT_CHANGED','RECONCILIATION_IDENTITY','RECONCILIATION_INPUT_CHANGED'))
CODES = CODES | frozenset(('REGISTERED_BYTES_BOUND','ACCEPTED_REGISTRATION_IDENTITY',
    'REGISTERED_TASK_CONFLICT','ORIGINAL_DATABASE_IDENTITY','LOADED_SOURCE_BODY',
    'ORIGINAL_KERNEL_SOURCE_CHANGED'))


def safe_code(value):
    code = value[9:] if type(value) is str and value.startswith('D_effect:') else None
    return code if code in CODES else 'UNMAPPED'


def reconcile_fence(task, request):
    """Expired/terminal readback is evidence only; no lease/charge revival."""
    b = binding(request)
    need(type(task) is dict and task.get('task_id') == b['task_id']
        and task.get('claimed_by') == b['node_id'] and task.get('claim_id') == b['claim_id']
        and task.get('worker_generation') == b['worker_generation']
        and identifier(request.get('lease_token'),512)
        and sha(task.get('lease_token_sha256'))
        and hmac.compare_digest(hashlib.sha256(request['lease_token'].encode()).hexdigest(),
                                task['lease_token_sha256']), 'RECONCILIATION_IDENTITY')
    record = validate_record(task.get(FIELD))
    need(binding(record) == b and record['input_sha256'] == digest(task['params']),
         'RECONCILIATION_INPUT_CHANGED')
    return record


def need(ok, code):
    if not ok:
        raise ValueError('D_effect:' + code)


def encoded(value):
    raw = json.dumps(value, ensure_ascii=True, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode('ascii')
    need(len(raw) <= MAX_BYTES, 'WIRE_BOUND')
    return raw


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def sha(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def identifier(value, limit=256):
    return type(value) is str and 0 < len(value) <= limit and value == value.strip() \
        and not any(c in value for c in '\x00\r\n')


def instant(value):
    need(type(value) is str, 'CLOCK_TYPE')
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    need(result.utcoffset() is not None, 'CLOCK_ZONE')
    return result


def binding(request):
    keys = ('node_id', 'task_id', 'claim_id', 'worker_generation',
        'runtime_source_sha256', 'scope_sha256', 'volume_id', 'project_id')
    need(type(request) is dict and all(identifier(request.get(k)) for k in keys),
        'IDENTITY_FIELDS')
    need(sha(request['runtime_source_sha256']) and sha(request['scope_sha256']),
        'SOURCE_SCOPE_SHA')
    return {k: request[k] for k in keys}


def fence(task, request, node, now):
    """No legacy unfenced claim is accepted for a new participant."""
    b = binding(request)
    need(type(task) is dict and type(node) is dict, 'CANONICAL_SOURCE_SHAPE')
    need(task.get('task_id') == b['task_id'] and task.get('status') in ('claimed', 'running')
        and task.get('claimed_by') == b['node_id'] and task.get('claim_id') == b['claim_id']
        and task.get('worker_generation') == b['worker_generation']
        and task.get('lease_fencing_required') is True, 'ORIGINAL_CLAIM_FENCE')
    token = request.get('lease_token')
    need(identifier(token, 512) and sha(task.get('lease_token_sha256'))
        and hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(),
                                task['lease_token_sha256']), 'ORIGINAL_LEASE_TOKEN')
    need(instant(now) < instant(task.get('lease_expires_at')), 'LEASE_EXPIRED')
    need(node.get('runtime_instance_id') == b['worker_generation']
        and node.get('runtime_source_hash') == b['runtime_source_sha256']
        and 0 <= (instant(now)-instant(node.get('timestamp'))).total_seconds() <= 90,
        'NATIVE_GENERATION_OR_HEARTBEAT')
    params = task.get('params')
    maintenance = type(params) is dict and params.get('D_first_adopt') == BOOTSTRAP_MODE \
        and params.get('action') == 'adopt' and params.get('read_only') is False
    staging = type(params) is dict and params.get('D_effect_participant') == MODE \
        and params.get('read_only') is True
    need(task.get('task_type') in ('system_observability', 'worker_system_observability')
        and (maintenance or staging) and params.get('no_model_call') is True
        and params.get('live_forbidden') is True, 'SOURCE_FIXED_STAGE_TASK')
    declared = params.get('D_effect_scope')
    if maintenance:
        intent = params.get('intent')
        need(type(intent) is dict and digest(intent) == params.get('intent_sha256'), 'ORIGINAL_INTENT_SHA')
        bound = intent.get('binding')
        need(type(bound) is dict, 'ORIGINAL_INTENT_BINDING')
        scope = bound.get('scope')
        need(type(scope) is dict, 'ORIGINAL_INTENT_SCOPE')
        declared = {'scope_sha256':bound.get('scope_sha256'),
                    'volume_id':b['volume_id'], 'project_id':scope.get('project_id')}
        # API authenticates the claim-bound roots/scope; Windows authenticates
        # physical volume in the source-owned native/C window before this call.
    need(type(declared) is dict and set(declared) == {'scope_sha256', 'volume_id', 'project_id'}
        and all(declared[k] == b[k] for k in declared), 'CLAIM_BOUND_SCOPE')
    return b


def validate_record(record):
    need(type(record) is dict and record.get('schema') in (SCHEMA,LEGACY_SCHEMA)
        and record.get('state') == 'OCCUPIED_UNSETTLED'
        and type(record.get('persistent_growth_bytes')) is int
        and type(record.get('peak_bytes')) is int
        and record.get('persistent_growth_bytes') == RESERVATION
        and record.get('peak_bytes') == RESERVATION
        and type(record.get('window_seconds')) is int
        and record.get('window_seconds') == WINDOW_SECONDS
        and record.get('effect_kind') in (BOOTSTRAP_MODE,LEGACY_BOOTSTRAP_MODE)
        and record.get('historical_charge_released') is False
        and record.get('execution_eligible') is False and record.get('new_grant') is False
        and record.get('refund') is False
        and record.get('old_storage_obligations') == 'UNKNOWN_RETAINED', 'RETAINED_RECORD_SHAPE')
    binding(record)
    need(sha(record.get('effect_id')) and sha(record.get('request_sha256'))
        and sha(record.get('input_sha256')), 'RETAINED_RECORD_IDENTITY')
    instant(record.get('registered_at'))
    return record


def register(states, node, request, now, api_source_sha256):
    """Pure source-owned transition. The API adapter durably CASes this row."""
    need(type(states) is dict and len(states) <= MAX_STATES and sha(api_source_sha256),
        'SOURCE_BOUND')
    task = states.get(request.get('task_id'))
    b = fence(task, request, node, now)
    active = [t for t in states.values() if type(t) is dict
        and t.get('claimed_by') == b['node_id'] and t.get('status') in ('claimed', 'running')]
    need(len(active) == 1 and active[0]['task_id'] == b['task_id'], 'ONE_ORIGINAL_ACTIVE_CLAIM')
    public = dict(b, schema=SCHEMA, effect_kind=BOOTSTRAP_MODE)
    request_sha = digest(public)
    old = task.get(FIELD)
    # Null is a corrupt/unknown occupied field, not absence.
    if FIELD in task:
        validate_record(old)
        need(old['request_sha256'] == request_sha and binding(old) == b,
            'OCCUPIED_IDENTITY_CONFLICT')
        return deepcopy(task), acknowledgement(old, api_source_sha256), False
    # Bounds are compiled from the exact reviewed finite initialization plan,
    # never supplied by caller and never inferred from free space.
    record = dict(public, effect_id=digest({'origin': b, 'kind': BOOTSTRAP_MODE}),
        request_sha256=request_sha, input_sha256=digest(task['params']),
        registered_at=now, state='OCCUPIED_UNSETTLED',
        persistent_growth_bytes=RESERVATION, peak_bytes=RESERVATION,
        window_seconds=WINDOW_SECONDS, historical_charge_released=False,
        execution_eligible=False, new_grant=False, refund=False,
        old_storage_obligations='UNKNOWN_RETAINED')
    validate_record(record)
    changed = deepcopy(task)
    changed[FIELD] = record
    # Keep the full original task/lifecycle/status/input; no pseudo task or new
    # latest-by-task event with omitted command fields is created.
    changed['event'] = 'task_lifecycle'
    changed['timestamp'] = now
    return changed, acknowledgement(record, api_source_sha256), True


def acknowledgement(record, api_source):
    validate_record(record)
    result = dict(schema=SCHEMA, status='REGISTERED_OCCUPIED_NOT_ADMISSION',
        record=deepcopy(record), record_sha256=digest(record),
        receiver_source_sha256=api_source, canonical_write=True,
        full_external_pending_coverage=False, execution_eligible=False,
        old_storage_obligations_released=False, automatic_retry=False)
    encoded(result)
    return result


def project(states, *, volume_id, project_id, excluding_effect_id=None):
    """Exact effect-id disjoint sum, retaining terminal and expired promises."""
    need(type(states) is dict and len(states) <= MAX_STATES
        and identifier(volume_id) and identifier(project_id), 'PROJECT_INPUT')
    records = {}
    for task in states.values():
        need(type(task) is dict, 'STATE_SHAPE')
        if FIELD not in task:
            continue
        record = validate_record(task[FIELD])
        key = record['effect_id']
        if key in records:
            need(records[key] == record, 'EFFECT_ID_CONFLICT')
        records[key] = record
        need(len(records) <= MAX_RECORDS, 'NO_TRUNCATION_RECORD_BOUND')
    relevant = [r for r in records.values() if r['volume_id'] == volume_id
        and r['effect_id'] != excluding_effect_id]
    growth = sum(r['persistent_growth_bytes'] for r in relevant if r['project_id'] == project_id)
    peak = sum(r['peak_bytes'] for r in relevant)
    return dict(schema=SCHEMA, component='SOURCE_REGISTERED_FINITE_EFFECTS',
        registered_records_complete=True, registered_effect_count=len(relevant),
        registered_project_growth_bytes=growth, registered_shared_volume_peak_bytes=peak,
        excluding_effect_id=excluding_effect_id,
        registered_snapshot_sha256=digest(sorted(relevant, key=lambda r:r['effect_id'])),
        full_external_pending_coverage=False,
        external_pending_growth_bytes=None, external_pending_peak_bytes=None,
        legacy_and_unregistered_storage_obligations='UNKNOWN_RETAINED',
        execution_eligible=False, old_charge_released=False)


class Cut:
    """Sealed registered component, deliberately insufficient for global P."""
    def __init__(self, records, volume_id, project_id, excluding_effect_id):
        self.seal = SEAL
        self.value = project(records, volume_id=volume_id, project_id=project_id,
                             excluding_effect_id=excluding_effect_id)
        self.identity = digest(self.value)

    def observation(self):
        need(self.seal is SEAL and digest(self.value) == self.identity, 'CUT_CHANGED')
        return deepcopy(self.value)
