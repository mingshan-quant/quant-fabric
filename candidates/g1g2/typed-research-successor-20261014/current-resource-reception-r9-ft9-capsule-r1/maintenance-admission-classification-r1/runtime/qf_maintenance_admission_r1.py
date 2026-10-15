"""Caller-only classification binding, not an authorization issuer or CLI.

Only the already-authorized original ingestor may supply this in-process value.
JSON task data cannot enable it. Original admission/capacity/canonical guards run.
"""
import hashlib
import json
from datetime import datetime, timezone
from collections import namedtuple

SCHEMA = 'caller_bound_original_worker_maintenance_r1'
RELEASE = {
    'target_worker_version': '1.1.23.195',
    'package_hash': '36ad1d28224bac49c25d92291c699000384d7a3c010896ae3da8144dd6402119',
    'source_hash': '0204c4bd7626bb402a1bc8c4441d649187c3db8b360b26604a0043ae679d7f33',
    'manifest_identity_hash': '0a09dbe016e8972ba89acffa4824695ea1a77682ba36d8ceef3094c85766f7d8',
}
SAFE_FLAGS = frozenset(('no_trading', 'live_forbidden', 'forward_forbidden',
                        'dry_run_forbidden', 'deploy_forbidden', 'enforce_capabilities'))
PARAM_KEYS = frozenset(RELEASE) | SAFE_FLAGS | {'bootstrap_self_update_staging', 'research_only'}

def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def fail(code):
    raise ValueError('maintenance_admission:' + code)

def utc(value):
    if not isinstance(value, str):
        fail('WINDOW_TYPE')
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        fail('WINDOW_FORMAT')
    if result.tzinfo is None or result.utcoffset().total_seconds() != 0:
        fail('WINDOW_UTC_REQUIRED')
    return result

# These fields record an ORIGINAL caller's accepted authority; they do not verify
# or create that authority. No external/raw-payload constructor is wired in e9.
MaintenanceAdmission = namedtuple('MaintenanceAdmission',
    'task_id raw_sha256 source authority_ref authority_sha256 not_before expires')

def check_context(binding, *, source, clock=None):
    if type(binding) is not MaintenanceAdmission:
        fail('CALLER_BINDING_TYPE')
    if not isinstance(source, str) or not source or binding.source != source:
        fail('CALLER_SOURCE')
    if (not isinstance(binding.authority_ref, str) or not binding.authority_ref
            or len(binding.authority_ref) > 512):
        fail('AUTHORITY_REFERENCE')
    for field in ('raw_sha256', 'authority_sha256'):
        value = getattr(binding, field)
        if not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value):
            fail('IDENTITY_FORMAT')
    start, end = utc(binding.not_before), utc(binding.expires)
    current = datetime.now(timezone.utc) if clock is None else clock
    if not start <= current < end:
        fail('WINDOW')
    if not start < end:
        fail('WINDOW_ORDER')

def validate_raw(raw, source, binding, *, clock=None):
    check_context(binding, source=source, clock=clock)
    if digest(raw) != binding.raw_sha256:
        fail('RAW_IDENTITY')
    if not isinstance(raw, dict) or raw.get('task_type') != 'worker_self_update':
        fail('EXACT_TASK_TYPE')
    if (raw.get('target_node') != 'local-01' or not isinstance(raw.get('task_id'), str)
            or not raw['task_id'] or raw['task_id'] != binding.task_id):
        fail('EXACT_TARGET_TASK')
    p = raw.get('params')
    if not isinstance(p, dict) or set(p) - PARAM_KEYS:
        fail('PARAMETER_SCOPE')
    if p.get('bootstrap_self_update_staging') is not True:
        fail('EXACT_OPERATION')
    for key, value in RELEASE.items():
        if p.get(key) != value:
            fail('RELEASE_IDENTITY')
    for key in SAFE_FLAGS:
        if key in p and p[key] is not True:
            fail('PROTECTION_FLAG')
    if 'research_only' in p and p['research_only'] is not False:
        fail('RESEARCH_FLAG')
    # No protected/hot-lane, embedded tasks, URL/path/command, D resource or
    # capability bypass can be smuggled through an otherwise bound task.
    if set(raw) - {'task_id', 'task_type', 'target_node', 'params'}:
        fail('ENVELOPE_SCOPE')

def apply_classification(rec, manifest, binding, *, clock=None):
    check_context(binding, source=rec.get('ingestion_source'), clock=clock)
    if (rec.get('task_id') != binding.task_id or rec.get('task_type') != 'worker_self_update' or rec.get('target_node') != 'local-01'
            or rec.get('task_risk_class') != 'RECOVERY_SAFE'):
        fail('NORMALIZED_CLASS')
    p = rec['params']
    # Original validator already checks its four fields. Also pin the WHOLE
    # canonical publication manifest, including member list and download URL.
    if digest(manifest) != RELEASE['manifest_identity_hash']:
        fail('PUBLISHED_MANIFEST')
    for key, value in RELEASE.items():
        if p.get(key) != value:
            fail('NORMALIZED_RELEASE')
    # Original schema's own fixed fields are the only new parameter keys.
    if set(p) - (PARAM_KEYS | {'handler_schema', 'mutation_scope'}):
        fail('NORMALIZED_SCOPE')
    p['research_only'] = False
    p.update({key: True for key in SAFE_FLAGS})
    # Keep ORIGINAL Worker handler/schema and all source/hash/member checks.
    rec['maintenance_admission'] = {
        'schema': SCHEMA, 'raw_sha256': binding.raw_sha256,
        'authority_ref': binding.authority_ref, 'authority_sha256': binding.authority_sha256,
        'not_before': binding.not_before, 'expires': binding.expires,
        'scope': 'original_worker_self_update_stage_ack_system_host_handoff',
        'research_authority_created': False,
    }
