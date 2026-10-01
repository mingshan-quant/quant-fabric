#!/usr/bin/env python3
"""Bounded, non-canonical publication writer for one main-designated handoff.

Default: read-only inspection. --apply: existing observer's local-only epilogue.
No queue/controller imports, credential reads, network publication, or raw export.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import stat
import sys
from qf_knowledge_publication.contract import ContractError, FOLDER, HEADER, MISSION, SCHEMA, atomic_write, digest, metadata_valid, validate_document
ROOT = Path('/opt/quant-fabric')
OUTPUT_REL = '04_reports/' + MISSION + '/knowledge'
REGISTRY_REL = '09_configs/research_programs_v1.json'
STATE_REL = '14_ledgers/research_program_state.json'
# The producer retains full development interpretation. Parse that one bounded
# object once; both consumers share it, and a streaming hash fences publication.
PROGRAM_STATE_LIMIT = 16 * 1024 * 1024
RELEASE_REL = '11_packages/local-worker-client_windows_v1_manifest.json'
FILE_ID = '1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg'
PROGRAM_PATTERN = '[a-z0-9][a-z0-9_-]{0,95}'
LEGACY_PROGRAM_PATTERN = 'carry-cashflow-development-20260909-v[1-9][0-9]{0,3}'
CURRENT_COVERAGE = 'CURRENT_MISSION_REGISTRY_PROGRAMS_ONLY'
CURRENT_MAIN_CONTEXT = '20260909-worker104-indicator-compat-v2'
MAIN_HISTORY = {'20260909-carry-pre-engine-failure-v1': 'Main reported the carry attempt failed at 2026-09-09 07:12 UTC before\nengine execution, during artifact-read timeout. At that report, v104/v5\nengineering correction was pending with the hypothesis unchanged. This\nis a fixed historical report, not a live claim that the correction remains\npending or has succeeded. No strategy outcome is inferred from that failure.\n\n', CURRENT_MAIN_CONTEXT: 'Main reported an earlier carry attempt failed at 2026-09-09 07:12 UTC\nbefore engine execution, during artifact-read timeout. Main later reported\nthe first Worker104 carry attempt failed in the indicators stage because\nof pandas ms/us timestamp-unit compatibility, with no result export.\nAt that report, Kepler was preparing v6 strategy compatibility correction\nwith the same economic intent, not a changed economic hypothesis.\nThis is a fixed historical report, not a live claim that v6 is registered,\nrunning or successful. The registered program above is read afresh from\nthe exact registry. No economic outcome is inferred from either failure.\n\n'}
CURRENT_MAIN_CONTEXT = '20260909-owner-roles-and-original-custody-v3'
MAIN_HISTORY[CURRENT_MAIN_CONTEXT] = (
    'Owner role correction received directly in the continuation message:\n'
    'Hermes belongs to cloud-hub-01, not local-01. The Windows worker has\n'
    'DeepSeek Harness; CodeBuddy is local emergency-only and normally off.\n'
    'This is the declared role boundary, not a fresh liveness attestation.\n'
    'MacBook is an engineering entry and optional mirror, not a production node.\n\n'
    'The original carry execution was later recovered without rerunning it.\n'
    'Builder recomputation of its frozen entry rule found zero qualifying\n'
    'signals at all 13 registered weekly entry points. The separate initial\n'
    'balance mismatch does not explain zero signals. Recovery and diagnosis\n'
    'do not create new independent economic evidence or economic rejection.\n'
    'Evidence: research/original-recompute-20260909T110317Z.json in the\n'
    'mission report directory; SHA256\n'
    '6db433e4663c435c48d7c4d3e9baaff9cc93e7e8867ce2fd4057ae37f71d8c75.\n\n'
    'Scoped Builder delivery S1 was frozen, not self-accepted. Manifest:\n'
    'closure_S1_manifest.json; SHA256\n'
    '3dd7f1243b9b8b885e4e9150d2a75cb47f38fa91b9d9158c828e8c5efd8e656d.\n'
    'Current acceptance must be read from the identity-bound registry/receipt,\n'
    'not inferred from this historical handoff or notification delivery.\n'
    'The prospective v7 is development/calibration, not a new independent\n'
    'mechanism. Only its actual task, result and evidence can prove execution.\n\n'
    'Drive continuation R2 and its companion 00_START_HERE.md were not read\n'
    'during the 2026-09-09 15:54 UTC reception attempt: connector unavailable,\n'
    'browser login/policy gaps. This records that attempt, not their contents\n'
    'or a permanent access verdict. Do not relabel cached R1 as R2.\n\n'
)
CURRENT_MAIN_CONTEXT = '20260909-r2-received-and-v7-development-v4'
MAIN_HISTORY[CURRENT_MAIN_CONTEXT] = (
    'Owner roles: Hermes belongs to cloud-hub-01, not local-01. Windows\n'
    'local-01 has DeepSeek Harness; CodeBuddy is local emergency-only,\n'
    'normally off. MacBook is an engineering entry, not a production node.\n'
    'Roles are not a fresh liveness attestation.\n'
    'Stale heartbeat is not proof of shutdown or network loss.\n\n'
    'R2 and 00_START_HERE.md were actually read: RECEIVED_AND_READ at\n'
    '2026-09-09T16:31:50Z; knowledge/r2-received/receipt.json. R2 SHA256:\n'
    '075d243f11ee4b1c5315c32c7a08e82bd0afa3ec1c91d63c1b00a3fade3844bd.\n'
    'The prior 15:54 read gap is historical, not current. Receipt is not\n'
    'independent Acceptance or proof of all downstream consumers. Source\n'
    'records do not execute old instructions or create a new Mission.\n'
    'Owner controls stop/resume; no self-restart after Owner stop.\n\n'
    'Actual v7 native-source capsule and result; local\n'
    'recomputation: research/v7-economic-recompute/EVIDENCE.json, SHA256\n'
    '49e4528a87d452669e52b52093888219ffa26a435c330ad016fd15d004a41733.\n'
    '7 short trades: positive development arithmetic on a thin exposed\n'
    'sample; not independent positive expectancy, OOS or promotion.\n'
    'This is a filtered native-source capsule, not full original ZIP proof.\n'
    'The old zero-signal diagnosis is history, not a new discovery or a\n'
    'replacement for v7 results. Registry selection above remains dynamic.\n\n'
    'At this handoff S1 remains NEW_UNREVIEWED, not self-accepted. Manifest\n'
    'closure_S1_manifest.json SHA256:\n'
    '3dd7f1243b9b8b885e4e9150d2a75cb47f38fa91b9d9158c828e8c5efd8e656d.\n'
    'Later acceptance requires the exact identity-bound registry/receipt;\n'
    'notification ACK != Acceptance. Main owns Mission, acceptor and policy.\n\n'
)
CURRENT_MAIN_CONTEXT = '20260909-owner-authority-and-automation-deleted-v5'
MAIN_HISTORY[CURRENT_MAIN_CONTEXT] = (
    "Owner roles: Hermes belongs to cloud-hub-01, not local-01. Windows\n"
    "local-01 has DeepSeek Harness; CodeBuddy is local emergency-only,\n"
    "normally off. MacBook is not a production node.\n"
    "Roles are not a fresh liveness attestation.\n"
    "Stale heartbeat is not proof of shutdown or network loss.\n"
    "\n"
    "R2/00_START_HERE.md: RECEIVED_AND_READ 2026-09-09T16:31:50Z;\n"
    "knowledge/r2-received/receipt.json. R2 SHA256:\n"
    "075d243f11ee4b1c5315c32c7a08e82bd0afa3ec1c91d63c1b00a3fade3844bd.\n"
    "The 15:54 read gap is historical. Receipt is not Acceptance or\n"
    "proof of all downstream consumers. Source records do not execute old instructions\n"
    "or create a new Mission; no self-restart after Owner stop.\n"
    "\n"
    "Actual v7 capsule/result; research/v7-economic-recompute/EVIDENCE.json:\n"
    "49e4528a87d452669e52b52093888219ffa26a435c330ad016fd15d004a41733.\n"
    "7 short trades: positive development arithmetic, thin exposed sample;\n"
    "not independent positive expectancy, OOS or promotion.\n"
    "Filtered capsule, not full original ZIP proof. Old zero-signal diagnosis\n"
    "is history, not a new discovery. Registry selection remains dynamic.\n"
    "\n"
    "S1 remains NEW_UNREVIEWED, not self-accepted. closure_S1_manifest.json:\n"
    "3dd7f1243b9b8b885e4e9150d2a75cb47f38fa91b9d9158c828e8c5efd8e656d.\n"
    "Acceptance needs the exact identity-bound registry/receipt;\n"
    "notification ACK != Acceptance. Codex is Builder/delivery coordinator;\n"
    "Hermes is independent Acceptor/canonical acceptance role.\n"
    "Context grants no authorization; Owner controls stop/resume.\n"
    "Main reports R2 automation DELETED at Owner request 2026-09-09T17:59:26Z;\n"
    "no Codex scheduled next wake.\n"
    "\n"
)
STATES = {'READY', 'WAIT_IN_FLIGHT', 'WAIT_RESULT_CUSTODY_OR_REPAIR', 'WAIT_RESULT_CUSTODY', 'WAIT_ZERO_SIGNAL_REVIEW', 'BUDGET_COMPLETE', 'OBSERVED_IDENTITY_REQUIRES_SUCCESSOR', 'PROGRAM_COMPLETE', 'WAIT_TRANSPORT_RETRY_COOLDOWN', 'RECOVERY_UNKNOWN', 'COMPLETED', 'SUCCESS', 'FAILED', 'PARTIAL', 'REJECTED', 'CANCELLED', 'EXPIRED', 'SUPERSEDED', 'ARCHIVED', 'UNKNOWN_CACHED_SELECTOR_STATE'}
CACHE_STATES = {'MISSING_PROGRAM_STATE', 'WAIT_FOR_MATCHING_PROGRAM_STATE', 'NO_ACTIVE_PROGRAM', 'CACHE_INPUT_INVALID', 'CACHE_RECORD_INVALID'}
PAYLOAD_KEYS = {'schema', 'mission', 'canonical', 'program_id', 'program_spec_sha256', 'program_state_status', 'program_state_stale', 'evidence_reference_count', 'release_manifest_identity', 'economic_acceptance', 'worker_runtime_identity', 'source_semantics', 'main_context_version'}
V2_KEYS = {'program_registration_status', 'program_expiry_status', 'program_expires_at', 'coverage'}
MANIFEST_KEYS = {'schema', 'mission', 'revision', 'classification', 'canonical', 'designated_by', 'drive_folder_id', 'documents'}

def fail(code):
    raise ContractError(code)

def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('ascii')

def strict_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail('DUPLICATE_JSON_KEY')
        result[key] = value
    return result

def read_bytes(path, limit=65536):
    path = Path(path).absolute()
    if path.resolve() != path:
        fail('NON_REGULAR_PATH')
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        st = os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
            fail('NON_BOUNDED_REGULAR_INPUT')
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        fail('INPUT_TOO_LARGE')
    return raw

def parse_json(raw):
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=strict_pairs, parse_constant=lambda _: fail('NON_FINITE_JSON'))
    except (UnicodeError, ValueError, RecursionError):
        fail('INVALID_JSON')
    if not isinstance(value, dict):
        fail('JSON_OBJECT_REQUIRED')
    return value

class ProgramStateSnapshot:
    def __init__(self, root):
        self.path = Path(root).absolute() / STATE_REL
        self.sha256 = None
        self.size = None
        self.value = None
        self.error = None
        raw, self.identity = self._read(retain=True)
        if raw is not None:
            self.sha256 = digest(raw)
            self.size = len(raw)
            try:
                self.value = parse_json(raw)
                # Bound pathological object graphs as well as serialized bytes.
                stack = [iter((self.value,))]
                nodes = 0
                while stack:
                    value = next(stack[-1], ...)
                    if value is ...:
                        stack.pop()
                        continue
                    nodes += 1
                    if nodes > 1000000 or len(stack) > 64:
                        fail('PROGRAM_STATE_STRUCTURE_LIMIT')
                    if isinstance(value, dict):
                        stack.append(iter(value.values()))
                    elif isinstance(value, list):
                        stack.append(iter(value))
            except ContractError as exc:
                self.error = str(exc)
                self.value = {}

    def _read(self, retain=False):
        if self.path.resolve() != self.path:
            fail('PROGRAM_STATE_NON_REGULAR_PATH')
        try:
            fd = os.open(str(self.path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None, None
        with os.fdopen(fd, 'rb') as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                fail('PROGRAM_STATE_NOT_REGULAR')
            if before.st_size > PROGRAM_STATE_LIMIT:
                fail('PROGRAM_STATE_TOO_LARGE')
            import hashlib
            sha = hashlib.sha256()
            content = bytearray() if retain else None
            size = 0
            for chunk in iter(lambda: stream.read(65536), b''):
                size += len(chunk)
                if size > PROGRAM_STATE_LIMIT:
                    fail('PROGRAM_STATE_TOO_LARGE')
                sha.update(chunk)
                if retain:
                    content.extend(chunk)
            after = os.fstat(stream.fileno())
            try:
                current = self.path.stat(follow_symlinks=False)
            except FileNotFoundError:
                fail('INPUT_CHANGED_DURING_PROJECTION')
            key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
            if key(before) != key(after) or key(after) != key(current) or size != after.st_size:
                fail('INPUT_CHANGED_DURING_PROJECTION')
            identity = (key(after), sha.hexdigest())
            return (bytes(content) if retain else sha.hexdigest()), identity

    def verify(self):
        _, identity = self._read()
        if identity != self.identity:
            fail('INPUT_CHANGED_DURING_PROJECTION')

    def source(self):
        return {'path': STATE_REL, 'sha256': self.sha256, 'bytes': self.size,
                'limit_bytes': PROGRAM_STATE_LIMIT,
                'status': self.error or ('MISSING' if self.value is None else 'PARSED'),
                'scope': 'COMPLETE_BOUNDED_SOURCE_NOT_ECONOMIC_ACCEPTANCE'}

def timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        fail('INVALID_SOURCE_TIME')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        fail('INVALID_SOURCE_TIME')
    if parsed.tzinfo is None:
        fail('TIMEZONE_REQUIRED')
    return parsed.astimezone(timezone.utc)

def sha_valid(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None

def semantic_sha(payload):
    material = payload
    if payload.get('runtime_facts', {}).get('schema') == 'mission-live-facts/v4':
        material = json.loads(json.dumps(payload, allow_nan=False))
        # Full raw identity belongs to the last actual publication, not to the
        # decision to publish. Cache clock-only rewrites are not new findings.
        material['selector_source_generated_at'] = None
        source = material['runtime_facts']['program_state_source']
        source['sha256'], source['bytes'] = None, None
        for program in material['runtime_facts']['programs']:
            program['source_generated_at'] = None
        supply = material['runtime_facts'].get('research_supply')
        if supply:
            supply['view']['generated_at'] = None
            for key in ('source_observed_at', 'source_generated_at', 'sha256'):
                supply['source'][key] = None
    return digest(json.dumps(material, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii'))

def state_provenance(payload):
    facts = payload['runtime_facts']
    source = facts['program_state_source']
    result = {'sha256': source['sha256'], 'bytes': source['bytes'],
            'selector_time': payload['selector_source_generated_at'],
            'program_times': {p['program_id']: p['source_generated_at'] for p in facts['programs']}}
    if 'research_supply' in facts:
        result['supply_provenance'] = {'generated_at': facts['research_supply']['view']['generated_at'],
            'source': facts['research_supply']['source']}
    return result

def preserve_published_provenance(projection, meta):
    frozen = json.loads(json.dumps(projection, allow_nan=False))
    frozen['source_generated_at'] = meta.get('source_generated_at')
    p = frozen['payload']
    if p.get('runtime_facts', {}).get('schema') != 'mission-live-facts/v4':
        return frozen
    prior = meta.get('program_state_provenance')
    expected = {'sha256','bytes','selector_time','program_times'}
    if 'research_supply' in p['runtime_facts']:
        expected.add('supply_provenance')
    if not isinstance(prior, dict) or set(prior) != expected:
        fail('PUBLISHED_PROVENANCE_REQUIRED')
    p['selector_source_generated_at'] = prior['selector_time']
    p['runtime_facts']['program_state_source'].update(sha256=prior['sha256'], bytes=prior['bytes'])
    programs = p['runtime_facts']['programs']
    if not isinstance(prior['program_times'], dict) or set(prior['program_times']) != {r['program_id'] for r in programs}:
        fail('PUBLISHED_PROVENANCE_PROGRAM_SCOPE')
    for program in programs:
        program['source_generated_at'] = prior['program_times'][program['program_id']]
    if 'research_supply' in p['runtime_facts']:
        p['runtime_facts']['research_supply']['source'] = prior['supply_provenance']['source']
        p['runtime_facts']['research_supply']['view']['generated_at'] = prior['supply_provenance']['generated_at']
    return frozen

def _validate_selector_projection(projection):
    if not isinstance(projection, dict) or set(projection) != {'payload', 'source_generated_at', 'semantic_sha256'}:
        fail('PROJECTION_SHAPE')
    p = projection['payload']
    if not isinstance(p, dict):
        fail('PROJECTION_ALLOWLIST')
    v2 = p.get('schema') == 'quant-knowledge-status-projection/v2'
    if set(p) != PAYLOAD_KEYS | (V2_KEYS if v2 else set()):
        fail('PROJECTION_ALLOWLIST')
    constants = {'schema': 'quant-knowledge-status-projection/v2' if v2 else 'quant-knowledge-status-projection/v1', 'mission': MISSION, 'canonical': False, 'economic_acceptance': 'NOT_ASSERTED', 'worker_runtime_identity': 'NOT_ASSERTED', 'source_semantics': 'CACHED_SELECTOR_STATE_NOT_CURRENT_QUEUE_STATE'}
    if any((p.get(k) != v for k, v in constants.items())) or p['canonical'] is not False:
        fail('PROJECTION_BOUNDARY')
    if not isinstance(p['main_context_version'], str) or p['main_context_version'] not in MAIN_HISTORY:
        fail('MAIN_CONTEXT_NOT_APPROVED')
    inactive = v2 and p.get('program_registration_status') == 'NO_ACTIVE_PROGRAM'
    if v2:
        if p['coverage'] not in {CURRENT_COVERAGE, 'CURRENT_MISSION_CARRY_FAMILY_ONLY'} or p['program_registration_status'] not in {'ACTIVE', 'NO_ACTIVE_PROGRAM'} or p['program_expiry_status'] not in {'VALID_AT_PROJECTION', 'EXPIRED', 'EXPIRY_UNKNOWN', 'NOT_APPLICABLE'}:
            fail('PROGRAM_LIFECYCLE_ALLOWLIST')
        expiry = p['program_expiry_status']
        if expiry in {'VALID_AT_PROJECTION', 'EXPIRED'}:
            timestamp(p['program_expires_at'])
        elif p['program_expires_at'] is not None:
            fail('PROGRAM_EXPIRY_SHAPE')
        if inactive != (expiry == 'NOT_APPLICABLE'):
            fail('PROGRAM_REGISTRATION_SHAPE')
    if inactive:
        if p['program_id'] is not None or p['program_spec_sha256'] is not None or p['program_state_status'] != 'NO_ACTIVE_PROGRAM':
            fail('INACTIVE_PROGRAM_MISREPRESENTED')
    elif not isinstance(p['program_id'], str) or not re.fullmatch(PROGRAM_PATTERN if v2 and p['coverage'] == CURRENT_COVERAGE else LEGACY_PROGRAM_PATTERN, p['program_id']):
        fail('PROGRAM_NOT_DESIGNATED')
    if not inactive and (not sha_valid(p['program_spec_sha256'])) or type(p['program_state_stale']) is not bool:
        fail('PROJECTION_IDENTITY')
    if not inactive and p['program_state_status'] == 'NO_ACTIVE_PROGRAM':
        fail('INACTIVE_PROGRAM_MISREPRESENTED')
    if not isinstance(p['program_state_status'], str) or p['program_state_status'] not in STATES | CACHE_STATES:
        fail('UNKNOWN_PROGRAM_STATUS')
    count = p['evidence_reference_count']
    if p['program_state_status'] in CACHE_STATES:
        if count is not None or p['program_state_stale'] is not True or projection['source_generated_at'] is not None:
            fail('MISSING_CACHE_MISREPRESENTED')
    else:
        if type(count) is not int or not 0 <= count <= 1000:
            fail('EVIDENCE_COUNT_INVALID')
        timestamp(projection['source_generated_at'])
    release = p['release_manifest_identity']
    if not isinstance(release, dict) or set(release) != {'worker_version', 'package_hash', 'source_hash'}:
        fail('RELEASE_ALLOWLIST')
    if not isinstance(release['worker_version'], str) or len(release['worker_version']) > 32 or (not re.fullmatch('V?[0-9]+(?:\\.[0-9]+){1,5}', release['worker_version'])):
        fail('RELEASE_VERSION_INVALID')
    if not all((sha_valid(release[k]) for k in ('package_hash', 'source_hash'))):
        fail('RELEASE_HASH_INVALID')
    if semantic_sha(p) != projection['semantic_sha256']:
        fail('SEMANTIC_HASH_MISMATCH')
    return projection

def _project_selector_status(root=ROOT, now=None, program_snapshot=None):
    root = Path(root).absolute()
    now = now or datetime.now(timezone.utc)
    observed = {}
    owns_snapshot = program_snapshot is None
    program_snapshot = program_snapshot or ProgramStateSnapshot(root)

    def read(relative, limit=65536, optional=False):
        path = root / relative
        try:
            raw = read_bytes(path, limit)
        except FileNotFoundError:
            if not optional:
                raise
            observed[path] = (None, limit)
            return None
        observed[path] = (digest(raw), limit)
        return parse_json(raw)
    registry = read(REGISTRY_REL)
    refs = registry.get('programs')
    if registry.get('schema_version') != 'governed_research_program_registry_v1' or not isinstance(refs, list):
        fail('REGISTRY_CONTRACT')
    if any((not isinstance(r, dict) or type(r.get('enabled')) is not bool for r in refs)):
        fail('REGISTRY_ENTRY_SHAPE')
    active = [r for r in refs if r['enabled']]
    if len(active) > 1:
        fail('EXACTLY_ONE_ACTIVE_PROGRAM_REQUIRED')
    program_id, program_sha, expires_at, expiry = (None, None, None, 'NOT_APPLICABLE')
    if active:
        ref = active[0]
        name = ref.get('path')
        match = re.fullmatch('11_packages/research_programs/(' + PROGRAM_PATTERN + ')/(?:active-)?program\\.json', name or '') if isinstance(name, str) else None
        if not match or not sha_valid(ref.get('sha256')):
            fail('PROGRAM_REFERENCE_SCOPE')
        program = read(name, 1048576)
        if observed[root / name][0] != ref['sha256']:
            fail('PROGRAM_SPEC_HASH_MISMATCH')
        # The registry pins storage identity; the hashed program declares logical identity.
        program_id, program_sha = (program.get('program_id'), ref['sha256'])
        if not isinstance(program_id, str) or not re.fullmatch(PROGRAM_PATTERN, program_id):
            fail('PROGRAM_ID_INVALID')
        if program.get('owner_contract') != MISSION or program.get('schema_version') != 'governed_research_program_v1' or (program.get('sample_class') != 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS') or any((program.get(k) is not True for k in ('research_only', 'no_real_funds', 'no_automatic_promotion'))):
            fail('PROGRAM_OWNER_OR_BOUNDARY')
        try:
            expires = timestamp(program.get('expires_at'))
            expires_at = expires.isoformat()
            expiry = 'EXPIRED' if expires <= now else 'VALID_AT_PROJECTION'
        except ContractError:
            expiry = 'EXPIRY_UNKNOWN'
    try:
        state = program_snapshot.value if active else None
    except ContractError as exc:
        if str(exc) not in {'INVALID_JSON', 'JSON_OBJECT_REQUIRED', 'DUPLICATE_JSON_KEY', 'NON_FINITE_JSON'}:
            raise
        state = {}
    status, stale, count, generated = ('MISSING_PROGRAM_STATE', True, None, None)
    if not active:
        status = 'NO_ACTIVE_PROGRAM'
    if state is not None:
        rows = state.get('programs')
        if state.get('schema_version') != 'governed_research_program_v1' or state.get('task_owner') != 'observer_candidate_bridge' or (not isinstance(rows, list)) or (len(rows) > 8) or any((not isinstance(r, dict) for r in rows)):
            status, matching = ('CACHE_INPUT_INVALID', [])
        else:
            matching = [r for r in rows if r.get('program_id') == program_id]
            status = 'CACHE_RECORD_INVALID' if len(matching) > 1 else 'WAIT_FOR_MATCHING_PROGRAM_STATE'
        if len(matching) == 1:
            row = matching[0]
            raw_status = row.get('status')
            status = raw_status.upper() if isinstance(raw_status, str) and len(raw_status) <= 80 else None
            if status not in STATES:
                status = 'UNKNOWN_CACHED_SELECTOR_STATE'
            try:
                evidence = row.get('evidence')
                if not isinstance(evidence, dict) or len(evidence) > 1000:
                    fail('EVIDENCE_COUNT_INVALID')
                generated = timestamp(state.get('generated_at')).isoformat()
                age = (now - timestamp(generated)).total_seconds()
                if age < -60:
                    fail('SOURCE_TIME_IN_FUTURE')
                count, stale = (len(evidence), age > 1800)
            except ContractError:
                status, stale, count, generated = ('CACHE_RECORD_INVALID', True, None, None)
    manifest = read(RELEASE_REL, 262144)
    payload = {'schema': 'quant-knowledge-status-projection/v2', 'mission': MISSION, 'canonical': False, 'program_id': program_id, 'program_spec_sha256': program_sha, 'program_state_status': status, 'program_state_stale': stale, 'evidence_reference_count': count, 'release_manifest_identity': {k: manifest.get(k) for k in ('worker_version', 'package_hash', 'source_hash')}, 'economic_acceptance': 'NOT_ASSERTED', 'worker_runtime_identity': 'NOT_ASSERTED', 'source_semantics': 'CACHED_SELECTOR_STATE_NOT_CURRENT_QUEUE_STATE', 'main_context_version': CURRENT_MAIN_CONTEXT, 'program_registration_status': 'ACTIVE' if active else 'NO_ACTIVE_PROGRAM', 'program_expiry_status': expiry, 'program_expires_at': expires_at, 'coverage': CURRENT_COVERAGE}
    projection = validate_projection({'payload': payload, 'semantic_sha256': semantic_sha(payload), 'source_generated_at': generated})
    for path, (sha, limit) in observed.items():
        try:
            current = digest(read_bytes(path, limit))
        except FileNotFoundError:
            current = None
        if current != sha:
            fail('INPUT_CHANGED_DURING_PROJECTION')
    if owns_snapshot:
        program_snapshot.verify()
    return projection

def validate_projection(projection):
    if projection.get('payload', {}).get('schema') != 'quant-knowledge-status-projection/v4':
        return _validate_selector_projection(projection)
    from mission_live_facts import validate
    p = dict(projection['payload'])
    extra = p.pop('runtime_facts')
    selector_time = p.pop('selector_source_generated_at')
    p['schema'] = 'quant-knowledge-status-projection/v2'
    _validate_selector_projection(dict(projection, payload=p, source_generated_at=selector_time, semantic_sha256=semantic_sha(p)))
    timestamp(projection['source_generated_at'])
    validate(extra)
    if semantic_sha(projection['payload']) != projection['semantic_sha256']:
        fail('SEMANTIC_HASH_MISMATCH')
    return projection

def project_status(root=ROOT, now=None):
    from mission_live_facts import collect
    now = now or datetime.now(timezone.utc)
    root = Path(root)
    snapshot = ProgramStateSnapshot(root)
    old = _project_selector_status(root, now, program_snapshot=snapshot)
    payload = dict(old['payload'], schema='quant-knowledge-status-projection/v4',
                   selector_source_generated_at=old['source_generated_at'],
                   runtime_facts=collect(root, now, read_bytes, selector=old,
                                         program_snapshot=snapshot))
    snapshot.verify()
    return validate_projection({'payload':payload, 'semantic_sha256':semantic_sha(payload),
                                'source_generated_at':now.isoformat()})

def base_meta(revision):
    return {'schema': SCHEMA, 'mission': MISSION, 'revision': revision, 'classification': 'sanitized-publication', 'canonical': False, 'designated_by': 'main'}

def _render_selector(projection, revision):
    validate_projection(projection)
    meta = base_meta(revision)
    metadata_valid(meta)
    meta.update(projection_semantic_sha256=projection['semantic_sha256'], source_generated_at=projection['source_generated_at'])
    p = projection['payload']
    release = p['release_manifest_identity']
    text = HEADER + json.dumps(meta, sort_keys=True, separators=(',', ':')) + ' -->\n'
    text += '# QuantFabric Mission Handoff\n\nMission: ' + MISSION + '\n\n'
    text += '## Cached Program Projection\n\n'
    text += '- Registered mission program: ' + (p['program_id'] or 'none active') + '\n'
    text += '- Registered program SHA256: ' + (p['program_spec_sha256'] or 'not applicable') + '\n'
    if p['schema'] == 'quant-knowledge-status-projection/v2':
        text += '- Registry selection: ' + p['program_registration_status'] + '\n'
        text += '- Registered program expiry at projection: ' + p['program_expiry_status'] + '\n'
        text += '- Registered expiry timestamp: ' + (p['program_expires_at'] or 'unavailable') + '\n'
    text += '- Cached selector status: ' + p['program_state_status'] + '\n'
    text += '- Cache stale or unavailable: ' + str(p['program_state_stale']).lower() + '\n'
    text += '- Source cache timestamp at last semantic publication: ' + (projection['source_generated_at'] or 'unavailable') + '\n'
    text += '- Evidence reference count: ' + (str(p['evidence_reference_count']) if p['evidence_reference_count'] is not None else 'unavailable') + '\n\n'
    text += 'This is cached selector state, not the current queue, a running worker, or\n'
    text += 'an economic acceptance result. Clock-only cache refreshes do not rewrite\n'
    text += 'this handoff. A stale/fresh transition does produce a semantic revision.\n\n'
    if p['schema'] == 'quant-knowledge-status-projection/v2':
        text += 'Expiry is checked separately from cached status: cached READY does not\n'
        text += 'override EXPIRED or EXPIRY_UNKNOWN. Neither validity nor a terminal cache\n'
        text += 'label establishes current execution, recovery, or an economic outcome.\n'
        text += 'Unknown selector labels are replaced by UNKNOWN_CACHED_SELECTOR_STATE;\n'
        text += 'their source text is never published. RECOVERY_UNKNOWN means unknown.\n\n'
        if p['coverage'] == 'CURRENT_MISSION_CARRY_FAMILY_ONLY':
            text += 'Coverage is this mission and its registry-bound carry-family successors\n'
            text += 'only (v1 through v9999), not all future programs or ChatGPT tasks.\n'
            text += 'Other program families require a separately reviewed designation change.\n\n'
        else:
            text += 'Coverage is registry-controlled programs owned by this exact mission,\n'
            text += 'including other safely named program families, not all future missions\n'
            text += 'or ChatGPT tasks. ID syntax is not authorization. The exact registry\n'
            text += 'reference, spec hash, owner contract, schema and research boundaries\n'
            text += 'must match. Artifact access remains limited to the designated paths.\n\n'
    text += '## Release Manifest Identity\n\n'
    text += '- Package version: ' + release['worker_version'] + '\n'
    text += '- Package SHA256: ' + release['package_hash'] + '\n'
    text += '- Source SHA256: ' + release['source_hash'] + '\n\n'
    text += 'Package metadata is not attestation that a worker runs this release.\n\n'
    text += '## Main-Reported Engineering History\n\n'
    text += MAIN_HISTORY[p['main_context_version']]
    text += '## Publication Boundaries\n\n'
    text += 'This main-designated derivative is not canonical, a trading authorization,\n'
    text += 'or independent acceptance. No raw evidence or conversation archive is copied.\n'
    text += 'The local observer projection does not test Google authorization. Hub-native\n'
    text += 'offline Google authorization remains unestablished by this surface; only a\n'
    text += 'separate live native refresh and private-file readback can establish it.\n'
    text += 'Mac or Drive failure cannot control Hub research work.\n\n'
    text += '[Private mission Drive folder](https://drive.google.com/drive/folders/' + FOLDER + ')\n\n'
    text += 'Full-account ChatGPT conversation auto-export is not established.\n'
    content = text.encode('ascii')
    validate_document(content)
    return content

def render(projection, revision):
    if projection['payload']['schema'] != 'quant-knowledge-status-projection/v4':
        return _render_selector(projection, revision)
    from mission_live_facts import render as render_facts
    validate_projection(projection)
    meta = base_meta(revision)
    meta.update(projection_semantic_sha256=projection['semantic_sha256'],
                source_generated_at=projection['source_generated_at'], coverage='MISSION_RUNTIME_RESULTS_ACCEPTANCE_AND_PROGRAMS')
    if projection['payload']['runtime_facts']['schema'] == 'mission-live-facts/v4':
        meta['program_state_provenance'] = state_provenance(projection['payload'])
    text = HEADER + json.dumps(meta, sort_keys=True, separators=(',', ':')) + ' -->\n'
    text += '# Quant Fabric 原任务接棒\n\n'
    text += '任务：' + MISSION + '\n\n'
    text += '来源读取时刻：' + projection['source_generated_at'] + '。重要事实变化即时修订，至少每小时刷新；不是读取后的持续在线保证。\n\n'
    p = projection['payload']
    text += '注册计划选择器：' + p['program_state_status'] + '；源时点：' + (p['selector_source_generated_at'] or 'UNKNOWN') + '；陈旧=' + str(p['program_state_stale']) + '。\n\n'
    text += render_facts(projection['payload']['runtime_facts'])
    text += '\n[稳定阅读入口](https://drive.google.com/file/d/1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB/view)\n'
    content = text.encode('utf-8')
    validate_document(content)
    return content

def make_manifest(content):
    meta = validate_document(content)
    manifest = base_meta(meta['revision'])
    manifest.update(drive_folder_id=FOLDER, documents=[{'key': 'latest_handoff', 'path': 'latest_handoff.md', 'sha256': digest(content), 'drive_file_id': FILE_ID}])
    return manifest

def manifest_guard(manifest):
    metadata_valid(manifest)
    if set(manifest) != MANIFEST_KEYS or manifest.get('drive_folder_id') != FOLDER:
        fail('EXACT_PUBLICATION_MANIFEST_REQUIRED')
    refs = manifest.get('documents')
    if not isinstance(refs, list) or len(refs) != 1 or (not isinstance(refs[0], dict)):
        fail('EXACT_HANDOFF_REFERENCE_REQUIRED')
    ref = refs[0]
    if set(ref) != {'key', 'path', 'sha256', 'drive_file_id'} or ref['key'] != 'latest_handoff' or ref['path'] != 'latest_handoff.md' or (ref['drive_file_id'] != FILE_ID) or (not sha_valid(ref['sha256'])):
        fail('EXACT_HANDOFF_REFERENCE_REQUIRED')
    return manifest

def current_publication(directory):
    raw = read_bytes(directory / 'publication.json')
    manifest = manifest_guard(parse_json(raw))
    content = read_bytes(directory / 'latest_handoff.md')
    meta = validate_document(content)
    if manifest['revision'] != meta['revision'] or manifest['documents'][0]['sha256'] != digest(content):
        fail('PUBLICATION_PAIR_MISMATCH')
    return (raw, manifest, content, meta)

def sync_dir(directory):
    fd = os.open(str(directory), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

@contextmanager
def writer(directory):
    directory = Path(directory).absolute()
    if not directory.is_dir() or directory.resolve() != directory:
        fail('EXISTING_PUBLICATION_DIRECTORY_REQUIRED')
    runtime = directory / 'runtime'
    if runtime.is_symlink():
        fail('STATE_DIRECTORY_REJECTED')
    runtime.mkdir(mode=448, exist_ok=True)
    fd = os.open(str(runtime / 'observer-publication.lock'), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 384)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            fail('LOCK_NOT_REGULAR')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail('WRITER_BUSY')
        yield
    finally:
        os.close(fd)

def reconcile(directory, fault=lambda _: None):
    pending = directory / 'runtime/observer-publication-pending.json'
    if not pending.exists() and (not pending.is_symlink()):
        return False
    journal = parse_json(read_bytes(pending))
    keys = {'schema', 'mission', 'base_manifest_sha256', 'base_document_sha256', 'target_revision', 'projection'}
    if set(journal) != keys or journal['schema'] != 'quant-knowledge-atomic-replace/v1' or journal['mission'] != MISSION or (not sha_valid(journal['base_manifest_sha256'])) or (not sha_valid(journal['base_document_sha256'])) or (type(journal['target_revision']) is not int) or (not 2 <= journal['target_revision'] <= 1000000000):
        fail('PENDING_TRANSACTION_REJECTED')
    target = render(journal['projection'], journal['target_revision'])
    target_manifest = json_bytes(make_manifest(target))
    before = read_bytes(directory / 'publication.json')
    current_manifest = manifest_guard(parse_json(before))
    current_doc = read_bytes(directory / 'latest_handoff.md')
    before_sha, doc_sha = (digest(before), digest(current_doc))
    old_manifest = before_sha == journal['base_manifest_sha256']
    new_manifest = before == target_manifest
    if not old_manifest and (not new_manifest):
        fail('PUBLICATION_MANIFEST_CONFLICT')
    if old_manifest and (current_manifest['revision'] != journal['target_revision'] - 1 or current_manifest['documents'][0]['sha256'] != journal['base_document_sha256']):
        fail('PENDING_BASE_IDENTITY_CONFLICT')
    if doc_sha not in {journal['base_document_sha256'], digest(target)}:
        fail('PUBLICATION_DOCUMENT_CONFLICT')
    if new_manifest and current_doc != target:
        fail('MANIFEST_ADVANCED_WITH_OLD_DOCUMENT')
    if current_doc != target:
        validate_document(current_doc)
        atomic_write(directory / 'latest_handoff.md', target)
    fault('after_document')
    if not new_manifest:
        atomic_write(directory / 'publication.json', target_manifest)
    fault('after_manifest')
    _, manifest, content, _ = current_publication(directory)
    if content != target or manifest != make_manifest(target):
        fail('PUBLICATION_READBACK_FAILED')
    fault('before_journal_remove')
    pending.unlink()
    sync_dir(pending.parent)
    return True

def commit_unlocked(directory, projection, fault=lambda _: None):
    recovered = reconcile(directory, fault)
    projection = validate_projection(projection)
    before, manifest, content, meta = current_publication(directory)
    if meta.get('projection_semantic_sha256') == projection['semantic_sha256']:
        frozen = preserve_published_provenance(projection, meta)
        if render(frozen, meta['revision']) != content:
            fail('MANAGED_HANDOFF_CONTENT_CONFLICT')
        return {'status': 'DEDUP_NOOP', 'revision': meta['revision'], 'sha256': digest(content), 'recovered_transaction': recovered, 'readback_verified': True, 'canonical': False}
    journal = {'schema': 'quant-knowledge-atomic-replace/v1', 'mission': MISSION, 'base_manifest_sha256': digest(before), 'base_document_sha256': digest(content), 'target_revision': manifest['revision'] + 1, 'projection': projection}
    render(projection, journal['target_revision'])
    atomic_write(directory / 'runtime/observer-publication-pending.json', json_bytes(journal))
    fault('after_journal')
    reconcile(directory, fault)
    _, after, final, _ = current_publication(directory)
    return {'status': 'UPDATED', 'revision': after['revision'], 'sha256': digest(final), 'recovered_transaction': recovered, 'readback_verified': True, 'canonical': False}

def commit_projection(directory, projection, fault=lambda _: None):
    directory = Path(directory).absolute()
    with writer(directory):
        return commit_unlocked(directory, projection, fault)

def run(root, directory, apply=False):
    directory = Path(directory).absolute()
    if apply:
        with writer(directory):
            recovered = reconcile(directory)
            _, recovered_manifest, recovered_content, _ = current_publication(directory)
            try:
                result = commit_unlocked(directory, project_status(root))
                result['recovered_transaction'] |= recovered
                return result
            except Exception:
                # Recovery may have committed even if reading the next snapshot fails.
                if not recovered:
                    raise
                return {'status':'RECOVERED_BUT_CURRENT_PROJECTION_FAILED',
                        'published':True, 'recovered_transaction':True,
                        'revision':recovered_manifest['revision'],
                        'sha256':digest(recovered_content),
                        'current_projection':'FAILED', 'canonical':False}
    projection = project_status(root)
    current_publication(directory)
    return {'status': 'INSPECTED_READ_ONLY', 'projection': projection, 'published': False}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--publication-dir', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    directory = args.publication_dir or args.root / OUTPUT_REL

    def deadline(_signum, _frame):
        fail('PROJECTION_DEADLINE_EXCEEDED')
    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(5)
    try:
        if args.apply and args.root.absolute() == ROOT:
            if directory.absolute() != ROOT / OUTPUT_REL:
                fail('HUB_OUTPUT_SCOPE_REJECTED')
            from qf_knowledge_publication.reader import identity
            identity()
        result = run(args.root, directory, args.apply)
        print(json.dumps(result, sort_keys=True, allow_nan=False))
        return 3 if result.get('current_projection') == 'FAILED' else 0
    except ContractError as exc:
        print(json.dumps({'status': str(exc), 'published': False, 'canonical': False}))
        return 3
    except Exception:
        print(json.dumps({'status': 'PROJECTION_INPUT_OR_IO_FAILURE', 'published': False, 'canonical': False}))
        return 4
    finally:
        signal.alarm(0)
if __name__ == '__main__':
    raise SystemExit(main())
