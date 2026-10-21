"""Forward finite zero-model grants in the original research Registry.

No scheduler or task writer. A scoped, canonically consumed Hermes delegation
authenticates the issuer program. Existing supply locks, immutable intents/spent
files, Registry CAS and the program/result controller remain the owners.
"""
import argparse
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
from contextlib import contextmanager
import re
import sys
from contextvars import ContextVar

from research_development_supply_contract import encoded, sha, digest, timestamp, QUIESCENT

MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
BATCH = 'g1g2-ascent-20260926'
OWNER_SHA = '4acbb2e7b3787e9f4af4e0cd7fd5083316d3925fb9e969c57b66a8a9ac9d9b99'
SCHEMA = 'deterministic_research_allocation_v1'
ISSUER_SCHEMA = 'hermes_deterministic_program_delegation_v1'
EPOCH_ISSUER_SCHEMA = 'hermes_deterministic_epoch_plan_delegation_v2'
RUN_ISSUER_SCHEMA = 'hermes_deterministic_RUN_role_delegation_v3'
DOMAIN = b'quant-fabric/deterministic-research-grant/v1\0'
REGISTRY = Path('09_configs/research_programs_v1.json')
SCOPE_FILE = Path('09_configs/deterministic_research_issuer.json')
KEY_FILE = Path('09_configs/canonical_delivery_acceptance.key')
PREFIX = 'economic-loop-c01-finite-det-'
ZERO = {'model_calls': 0, 'provider_calls': 0, 'real_funds': False,
        'production_configuration_changes': False, 'automatic_promotion': False}
TERMINAL = {'completed', 'success', 'failed', 'partial', 'rejected', 'cancelled',
            'expired', 'superseded', 'archived'}
SHA = re.compile('[0-9a-f]{64}')
_IMPORTED_SELF_SHA = sha(Path(__file__).read_bytes())
_PROSPECTIVE_REGISTRY = ContextVar('deterministic_prospective_registry',default=None)
RECOVERY_DECISION = '04_reports/r19-owned-v2-r8e1-unmaterialized-recovery-r1/Main-expired-unstarted-recovery-decision.json'
RECOVERY_OLD_GRANT = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921f-e1/issued-grant.json',
    'sha256':'21f8b0b17c8ae2803930f53d973d7a0c24e430d4e161d703930aae10e27754d7'}
RECOVERY_OLD_POLICY = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921f-e1/policy.json',
    'sha256':'7c38d09719204dd85329e84b5205977055c7a620685c8bf3cb5931e46523b393'}
RECOVERY_LIMITS = {'cumulative_reserved_executions':4,'old_reserved_executions':1,
    'old_reserved_worker_seconds':300,'old_actual_worker_seconds':None,
    'new_executions':3,'new_wall_seconds':900,'new_cpu_seconds':540,
    'new_persistent_bytes':805306368,'new_output_bytes':402653184,
    'actual_execution_ceiling':3,'parallel':1,'paid_API_calls':0}
RECOVERY_TASK_IDS = ('ft9-first-real-research-20261018-r1-owned-v2-bnb-001',
    'ft9-first-real-research-20261018-r1-owned-v2-btc-001',
    'ft9-first-real-research-20261018-r1-owned-v2-eth-001')
RECOVERY_CUT_SPEC = {'schema_version':'hermes_deterministic_unmaterialized_recovery_cut_v1',
    'location':'new_epoch1_policy_dir/recovery-unmaterialized-cut.json',
    'signer':'original_qualified_issuer_same_key_DOMAIN',
    'history':'verify_frozen_only_no_current_TaskID_absence'}
EXPIRED_RECOVERY_DECISION = '04_reports/r19-owned-v2-h-expired-unmaterialized-recovery-r2/Main-expired-unmaterialized-recovery-decision.json'
EXPIRED_OLD_GRANT = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921h-e1/issued-grant.json',
    'sha256':'7be0f51bba44f853dc204b09f56962cda63aedafc722f423f101b54a6dcb5018'}
EXPIRED_OLD_POLICY = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921h-e1/policy.json',
    'sha256':'db432962f55c810ab51050b2f81f96a74bfe48e8b435b3f5f3e23c77f3757fe9'}
EXPIRED_OLD_INTENT = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921h-e1/registration-intent.json',
    'sha256':'c07913b980affd7049a9e5f848e09d197363849bcc90bd81b8a2e243e69a007a'}
EXPIRED_OLD_DELEGATION = {'path':'11_packages/research_supply/intake-3e46c59071edc5bf48e1402d5aabb108afcb5de27938228ce9a5c75ec937d3fc/delegation-receipt.json',
    'sha256':'d1e25594c690f8e7f8050012f935f1d30096a234eaf411ffdfb15f58110f3244'}
EXPIRED_OLD_REVOCATION = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921h-e1/revocation.json',
    'sha256':'739e3431fd57abafeae8fdaf8da35a770a54d177cd741b4f03d890597944a735'}
EXPIRED_DISPOSITION = {'status':'EXPIRED_UNMATERIALIZED','actual_worker_seconds':None,
    'no_refund':True,'not_success':True}
EXPIRED_RECOVERY_LIMITS = {'cumulative_reserved_executions':5,'old_reserved_executions':2,
    'old_reserved_worker_seconds':600,'old_actual_worker_seconds':None,
    'new_executions':3,'new_wall_seconds':900,'new_cpu_seconds':540,
    'new_persistent_bytes':805306368,'new_output_bytes':402653184,
    'actual_execution_ceiling':3,'parallel':1,'paid_API_calls':0}


def require(ok, reason):
    if not ok:
        raise ValueError('deterministic_grant:' + reason)


def decode(raw):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            require(k not in out, 'duplicate_json_key')
            out[k] = v
        return out
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'nonfinite_json'))


def physical(root, rel):
    root = Path(root)
    rel = PurePosixPath(str(rel))
    require(root.is_absolute() and root.resolve() == root and root.is_dir(), 'physical_root')
    require(not rel.is_absolute() and rel.parts and '.' not in rel.parts and '..' not in rel.parts,
            'relative_path')
    p = root / rel
    require(p.resolve() == p, 'physical_path')
    return p


def raw_file(path, limit=1048576):
    require(path.is_file() and path.resolve() == path and path.stat().st_size <= limit,
            'file_bound_or_identity')
    raw = path.read_bytes()
    require(len(raw) <= limit, 'file_bound')
    return raw


def executable_hash(path):
    """Physical executable only: <=128MiB hashed in <=1MiB reads.

    Text/JSON/source readers keep their existing limits. Check the opened object
    and final pathname as well as size/mtime/ctime; replacement or in-place drift
    rejects. This assumes the existing protected immutable installation policy.
    """
    import stat
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path, 'executable_physical_path')
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= 128*1024*1024,
          'executable_size_bound')
    def identity(st):
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        require(identity(os.fstat(stream.fileno())) == identity(before), 'executable_open_changed')
        value = hashlib.sha256(); count = 0
        for _ in range(129):
            block = stream.read(1024*1024)
            if not block:
                break
            count += len(block)
            require(count <= before.st_size, 'executable_read_changed')
            value.update(block)
        require(count == before.st_size and identity(os.fstat(stream.fileno())) == identity(before),
              'executable_read_changed')
    require(path.resolve(strict=True) == path and identity(path.lstat()) == identity(before),
          'executable_path_changed')
    return value.hexdigest()


def executable_ref(root, value):
    require(type(value) is dict and set(value) == {'path', 'sha256'}
            and type(value['sha256']) is str and SHA.fullmatch(value['sha256']), 'reference_shape')
    path = physical(root, value['path'])
    require(executable_hash(path) == value['sha256'], 'reference_drift:' + value['path'])
    return path


def ref(root, value, limit=1048576):
    require(type(value) is dict and set(value) == {'path', 'sha256'}
            and type(value['sha256']) is str and SHA.fullmatch(value['sha256']), 'reference_shape')
    raw = raw_file(physical(root, value['path']), limit)
    require(sha(raw) == value['sha256'], 'reference_drift:' + value['path'])
    return raw


def obj(root, value, limit=1048576):
    result = decode(ref(root, value, limit))
    require(type(result) is dict, 'reference_object')
    return result


def reference(root, path):
    path = Path(path)
    return {'path': str(path.relative_to(root)), 'sha256': sha(raw_file(path, 16777216))}


def key(root):
    # No caller-supplied key, environment key, key copying or output.
    path = physical(root, KEY_FILE)
    st = path.stat()
    require(st.st_uid == 0 and st.st_mode & 0o077 == 0, 'issuer_key_permissions')
    value = raw_file(path, 4096).decode().strip().encode()
    require(len(value) >= 64, 'issuer_key_unavailable')
    return value


def root_identity(root):
    from active_root_contract import load_active_root
    return load_active_root(root)['sha256']


def authenticated_scope(root, receipt, field):
    """Use the actual original HMAC verifier and exact append-only event lookup."""
    import canonical_delivery_registry as registry
    require(not os.environ.get(registry.ACCEPTANCE_SIGNING_KEY_ENV), 'acceptance_environment_key_forbidden')
    value = obj(root, receipt)
    require(set(value) == {'signature', 'registry_readback'}, 'acceptance_receipt')
    require(PurePosixPath(value['signature']['path']).parent == PurePosixPath('15_hub_acceptance'),
            'signature_authority_path')
    sig = obj(root, value['signature'])
    require(Path(registry.ROOT) == root and not registry.acceptance_contract_errors(sig),
            'original_signature_invalid')
    require(sig['reviewed_by'] == 'cloud-hub-01 / Hermes'
            and sig['active_root_sha256'] == root_identity(root), 'original_issuer_or_root')
    manifest_path = Path(sig['manifest_path'])
    require(manifest_path.is_relative_to(root), 'signed_manifest_path')
    manifest_ref = {'path': str(manifest_path.relative_to(root)), 'sha256': sig['manifest_sha256']}
    manifest = obj(root, manifest_ref)
    scope = manifest.get(field)
    require(type(scope) is dict, 'signed_scope_missing:' + field)
    row = obj(root, value['registry_readback'])
    identity = registry.manifest_identity(manifest_path, root_binding=sig['active_root_sha256'])
    require(all(row.get(k) == v == sig.get(k) for k, v in identity.items())
            and row.get('event_type') == row.get('status') == 'CANONICAL_ACCEPTED'
            and row.get('canonical_accepted') is True
            and row.get('canonical_revalidation_required') is False
            and row.get('canonical_decision') == sig['decision']
            and row.get('source') == 'signed_hub_acceptance_v3'
            and row.get('acceptance_evidence_path') == str(root / value['signature']['path'])
            and row.get('acceptance_evidence_sha256') == value['signature']['sha256']
            and all(row.get(k) == sig[k] for k in
                    ('reviewed_by', 'reviewed_at', 'p0_snapshot_sha256',
                     'p1_snapshot_sha256', 'p2_snapshot_sha256')), 'registry_receipt_identity')
    found = False
    ledger = physical(root, '14_ledgers/canonical_delivery_registry.jsonl')
    with ledger.open('rb') as stream:
        while True:
            raw = stream.readline(262145)
            if not raw:
                break
            require(len(raw) <= 262144 and stream.tell() <= 268435456, 'registry_lookup_bound')
            if raw.strip():
                event = decode(raw)
                if event.get('event_id') == row.get('event_id'):
                    require(event == row, 'registry_event_drift')
                    found = True
                    break
    require(found and type(row.get('event_id')) is str, 'registry_consumption_missing')
    return scope


def run_profile_contract(value, primary):
    need = require
    ROLES = ('control', 'material', 'result')
    SCHEMA = 'deterministic_RUN_role_source_profile_v1'
    need(type(value) is dict and set(value) == {'schema_version', 'mission',
         'profiles', 'dependencies', 'source_directory'}, 'fields')
    need(value['schema_version'] in {SCHEMA,'deterministic_RUN_role_source_profile_v2_owned_leaf'} and
         value['mission'] == 'CODEX-QUANT-ROOT-ASCENT-20260909', 'scope')
    profiles = value['profiles']
    need(type(profiles) is dict and set(profiles) == set(ROLES), 'roles')
    pins = {}
    for role in ROLES:
        members = profiles[role]
        bound=36 if value['schema_version']=='deterministic_RUN_role_source_profile_v2_owned_leaf' else 32
        need(type(members) is dict and 1 <= len(members) <= bound, 'role_bound:' + role)
        for name, pin in members.items():
            need(type(name) is str and not name.startswith('/') and
                 1 <= len(name.split('/')) <= 2 and name.endswith('.py') and
                 all(p.isidentifier() for p in name[:-3].split('/')) and
                 type(pin) is str and SHA.fullmatch(pin), 'member')
            need(name not in pins, 'overlapping_role')
            pins[name] = pin
    need(type(primary) is dict and profiles['control'] == primary, 'primary_binding')
    deps = value['dependencies']
    need(type(deps) is dict and set(deps) == set(pins), 'dependency_inventory')
    for name, names in deps.items():
        need(type(names) is list and names == sorted(set(names)) and
             all(n in pins for n in names), 'uncovered_dependency:' + name)
    identity = hashlib.sha256(json.dumps({'profiles': profiles, 'dependencies': deps},
        sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    expected = '11_packages/research_supply/run-source-' + identity + '/runtime'
    need(value['source_directory'] == expected, 'content_directory')
    return pins


def installed_sources(root, pins):
    require(type(pins) is dict and 1 <= len(pins) <= 32, 'qualified_source_bound')
    require({'research_deterministic_grant.py','research_development_supply.py',
             'research_program_controller.py','research_development_supply_contract.py',
             'canonical_delivery_registry.py','active_root_contract.py',
             'research_consumer_bootstrap.py','safe_task_ingestion.py','hypothesis_execution_gate.py',
             'worker_dispatch_gate.py','v8_canonical_kernel.py','qf_claim_reply_cache.py',
             'deterministic_preengine_snapshot.py','deterministic_snapshot_query.py','deterministic_snapshot_sandbox.py'} <= set(pins), 'critical_consumer_source_pins')
    require(pins.get('research_deterministic_grant.py') == _IMPORTED_SELF_SHA, 'loaded_issuer_source_identity')
    for name, pin in pins.items():
        require(Path(name).name == name and name.endswith('.py') and name[:-3].isidentifier(),
                'qualified_source_name')
        file = physical(root, '10_scripts/' + name)
        require(sha(raw_file(file, 524288)) == pin, 'qualified_source_drift:' + name)
        module = sys.modules.get(name[:-3])
        if module is not None:
            require(Path(module.__file__) == file and
                    getattr(module, '_QF_VERIFIED_SOURCE_SHA', None) == pin,
                    'fresh_qualified_import_required:' + name)


def delegation(root, *, live=True, scope_ref=None, allow_expired=False):
    current_ref = decode(raw_file(physical(root, SCOPE_FILE)))
    scope_ref = current_ref if scope_ref is None else scope_ref
    if live:
        require(scope_ref == current_ref, 'issuer_delegation_replaced')
    scope = authenticated_scope(root, scope_ref, 'deterministic_issuer_delegation')
    validate_delegation_scope(root, scope, live=live, allow_expired=allow_expired)
    return scope_ref, scope


def validate_delegation_scope(root, scope, *, live=True, allow_expired=False):
    """Pure source/scope checks also usable before an initial delegation exists."""
    expected_fields = {'schema_version', 'mission', 'batch', 'owner_source', 'issuer',
            'issuer_uid', 'issuer_entry', 'issuer_python', 'source_pins', 'consumer_owners', 'not_before', 'expires_at',
            'max_epochs', 'max_total_executions', 'limits', 'operations', 'revocation_generation', 'catalog_sha256'}
    if scope.get('schema_version') in {EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA}:
        expected_fields.add('epoch_plan')
    if scope.get('schema_version') == RUN_ISSUER_SCHEMA:
        expected_fields.add('consumer_load_profile')
    require(set(scope) == expected_fields, 'issuer_delegation_fields')
    require(scope['schema_version'] in {ISSUER_SCHEMA, EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA} and scope['mission'] == MISSION
            and scope['batch'] == BATCH and scope['issuer'] == 'cloud-hub-01 / Hermes'
            and scope['owner_source']['sha256'] == OWNER_SHA, 'issuer_delegation_scope')
    require(len(ref(root, scope['owner_source'])) == 14122, 'owner_bytes')
    require(type(scope['catalog_sha256']) is str and SHA.fullmatch(scope['catalog_sha256']), 'delegated_catalog_pin')
    require(scope['operations'] == ['issue', 'revoke'] and type(scope['issuer_uid']) is int
            and scope['issuer_uid'] >= 0 and type(scope['revocation_generation']) is int
            and scope['revocation_generation'] >= 0, 'issuer_capability')
    require(type(scope['max_epochs']) is int and 1 <= scope['max_epochs'] <= 128
            and type(scope['max_total_executions']) is int
            and 1 <= scope['max_total_executions'] <= 1024, 'finite_delegation_caps')
    validate_limits(scope['limits'])
    if scope['schema_version'] in {EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA}:
        epoch_plan(root, scope)
    run_profile = None
    if scope['schema_version'] == RUN_ISSUER_SCHEMA:
        run_profile = obj(root, scope['consumer_load_profile'], 131072)
        run_profile_contract(run_profile, scope['source_pins'])
        require({'research_deterministic_grant.py','research_development_supply.py',
            'research_program_controller.py','research_development_supply_contract.py',
            'canonical_delivery_registry.py','active_root_contract.py',
            'research_consumer_bootstrap.py','safe_task_ingestion.py','hypothesis_execution_gate.py',
            'worker_dispatch_gate.py','v8_canonical_kernel.py','qf_claim_reply_cache.py',
            'deterministic_preengine_snapshot.py','deterministic_snapshot_query.py',
            'deterministic_snapshot_sandbox.py','research_run_profile.py','research_run_bootstrap.py'}
            <= set(scope['source_pins']), 'critical_consumer_source_pins')
        expected_entry = run_profile['source_directory'] + '/research_deterministic_grant.py'
    else:
        expected_entry = '10_scripts/research_deterministic_grant.py'
    require(scope['issuer_entry']['path'] == expected_entry, 'issuer_entry')
    require(scope['source_pins'].get('research_deterministic_grant.py') ==
            scope['issuer_entry']['sha256'], 'issuer_entry_source_binding')
    if live:
        ref(root, scope['issuer_entry'], 524288)
        executable_ref(root, scope['issuer_python'])
        if run_profile is None:
            installed_sources(root, scope['source_pins'])
        else:
            import research_run_profile as loader
            directory, pins = loader.verify(root, run_profile, scope['source_pins'])
            require(pins.get('research_deterministic_grant.py') == _IMPORTED_SELF_SHA
                and Path(__file__) == directory/'research_deterministic_grant.py',
                'loaded_issuer_source_identity')
            require({'research_run_profile.py','research_run_bootstrap.py'} <= set(scope['source_pins']),
                'RUN_loader_source_binding')
        owners = scope['consumer_owners']
        require(type(owners) is dict and set(owners) == {'main','observer_candidate_bridge'},
                'qualified_consumer_owners')
        for name,binding in owners.items():
            ref(root,binding,1048576)
            module = sys.modules.get(name)
            if module is not None:
                require(Path(module.__file__) == physical(root,binding['path'])
                        and getattr(module,'_QF_VERIFIED_SOURCE_SHA',None) == binding['sha256'],
                        'fresh_qualified_consumer_owner:'+name)
        now = datetime.now(timezone.utc)
        require(allow_expired or timestamp(scope['not_before']) <= now < timestamp(scope['expires_at']),
                'issuer_delegation_expired')
    return scope


def validate_intake_delegation(root, scope):
    """Bind future consumer identities without requiring their deployment.

    Enrollment grants a finite issuer delegation, not executable consumer
    qualification. Default live validation above remains mandatory for issue,
    register and execution. Actual control sources are checked by native intake.
    """
    validate_delegation_scope(root, scope, live=False)
    pins=scope['source_pins']
    profile = obj(root,scope['consumer_load_profile'],131072) if scope.get('schema_version')==RUN_ISSUER_SCHEMA else {}
    bound = 36 if profile.get('schema_version')=='deterministic_RUN_role_source_profile_v2_owned_leaf' else 32
    require(type(pins) is dict and 1<=len(pins)<=bound and
            all(Path(n).name==n and n.endswith('.py') and n[:-3].isidentifier()
                and type(p) is str and SHA.fullmatch(p) for n,p in pins.items()),
            'future_consumer_source_contract')
    owners=scope['consumer_owners']
    require(type(owners) is dict and set(owners)=={'main','observer_candidate_bridge'},
            'qualified_consumer_owners')
    for value in owners.values():
        require(type(value) is dict and set(value)=={'path','sha256'} and
                type(value['path']) is str and not PurePosixPath(value['path']).is_absolute()
                and '..' not in PurePosixPath(value['path']).parts and
                type(value['sha256']) is str and SHA.fullmatch(value['sha256']),
                'future_consumer_owner_contract')
    now=datetime.now(timezone.utc)
    require(timestamp(scope['not_before'])<=now<timestamp(scope['expires_at']),
            'issuer_delegation_expired')
    return scope



def epoch_plan(root, scope):
    """Exact pre-reviewed finite catalogs; new v2 authority, never a v1 reset.

    The original signed manifest binds this immutable plan reference. Catalogs,
    windows and resource ceilings are fixed before issuer intake. Reading the plan
    does not sign, register or dispatch any task. Cap32 epochs/256 program records.
    """
    plan = obj(root, scope['epoch_plan'])
    require(set(plan) == {'schema_version', 'epochs'} and
            plan['schema_version'] == 'deterministic_finite_epoch_plan_v2', 'epoch_plan_schema')
    require(digest(plan) == scope['catalog_sha256'], 'signed_epoch_plan_scope')
    rows = plan['epochs']
    require(type(rows) is list and 1 <= len(rows) <= 32 and
            len(rows) == scope['max_epochs'], 'epoch_plan_count')
    fields = {'epoch', 'policy_id', 'grant_id', 'resource_id', 'not_before',
              'expires_at', 'limits', 'catalog'}
    ids, semantics, tasks, programs = set(), set(), set(), set()
    total, previous_end = 0, timestamp(scope['not_before'])
    for index, row in enumerate(rows, 1):
        require(type(row) is dict and set(row) == fields and row['epoch'] == index
                and type(row['epoch']) is int, 'epoch_plan_fields_or_sequence')
        validate_limits(row['limits'])
        policy_dir(row)
        for field in ('policy_id', 'grant_id', 'resource_id'):
            name = row[field]
            require(type(name) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{1,80}', name)
                    and name not in ids, 'epoch_plan_reused_identity')
            ids.add(name)
        start, end = timestamp(row['not_before']), timestamp(row['expires_at'])
        require(previous_end <= start < end <= timestamp(scope['expires_at']) and
                (end-start).total_seconds() <= row['limits']['max_epoch_seconds'], 'epoch_plan_window')
        previous_end = end
        require(all(row['limits'][k] <= scope['limits'][k] for k in row['limits']),
                'epoch_plan_resource_bounds')
        require(type(row['catalog']) is list and len(row['catalog']) == row['limits']['max_executions'],
                'epoch_plan_catalog_count')
        total += len(row['catalog'])
        require(total <= min(256, scope['max_total_executions']), 'epoch_plan_cumulative_cap')
        for item in row['catalog']:
            require(type(item) is dict and set(item) == {'family', 'program', 'dependencies',
                    'execution_inputs'} and item['family'] in {'trend','reversion','breakout'},
                    'epoch_plan_catalog_shape')
            program = obj(root, item['program'], 65536)
            require(program.get('program_id') not in programs and
                    program.get('expires_at') == row['expires_at'] and
                    type(program.get('trials')) is list and len(program['trials']) == 1,
                    'epoch_plan_program_identity')
            programs.add(program['program_id'])
            trial = program['trials'][0]
            marker = digest(trial['research_identity'])
            task_ref = {'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']}
            if Path(task_ref['path']).is_absolute():
                task_ref['path'] = str(Path(task_ref['path']).relative_to(root))
            task = obj(root, task_ref)
            require(type(task.get('task_id')) is str and marker not in semantics and
                    task['task_id'] not in tasks, 'epoch_plan_duplicate_computation')
            semantics.add(marker);tasks.add(task['task_id'])
    return plan


def catalog_scope(root, scope, policy):
    if scope.get('schema_version') not in {EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA}:
        # Byte-identical v1 authority remains a single exact catalog.
        require(digest(policy['catalog']) == scope['catalog_sha256'], 'signed_catalog_scope')
        return
    plan = epoch_plan(root, scope)
    number = policy['epoch']
    require(type(number) is int and 1 <= number <= len(plan['epochs']), 'epoch_plan_selection')
    row = plan['epochs'][number-1]
    require(all(policy[field] == row[field] for field in row), 'epoch_plan_policy_drift')


def epoch_predecessor(root, scope_ref, scope, prior, pointer, registry):
    """Shared v2 authority gate, including the real original result consumer.

    Terminal task text alone is insufficient. Every fixed prior program must
    have its original publication, exact task lineage and consumed economic
    evidence. Engineering UNKNOWN/failure without valid custody remains held.
    """
    import research_program_controller as controller
    require(prior.get('delegation') == scope_ref and
            prior.get('revocation_generation') == scope['revocation_generation'] and
            pointer.get('enabled') is True, 'epoch_plan_predecessor_authority')
    catalog_scope(root, scope, prior)
    registration = verify_policy(root, prior, registry, live=False)
    states = latest_tasks(root)
    binding = registration['receipt']['policy']
    for sequence, item in enumerate(prior['catalog'], 1):
        publication = decode(raw_file(physical(root, policy_dir(prior) / 'requests' /
                                  ('%03d' % sequence) / 'publication.json')))
        require(publication.get('catalog') == item and
                publication.get('grant') == registration['grant'], 'epoch_plan_publication_identity')
        program = obj(root, publication['program'])
        expected_program = obj(root, item['program'])
        expected_program.update(enabled=True, registered=True, deterministic_grant=binding)
        require(program == expected_program, 'epoch_plan_active_program_identity')
        trial = program['trials'][0]
        task_ref = {'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']}
        if Path(task_ref['path']).is_absolute():
            task_ref['path'] = str(Path(task_ref['path']).relative_to(root))
        task_id = obj(root, task_ref)['task_id']
        state = states.get(task_id)
        require(type(state) is dict and state.get('status') in TERMINAL,
                'epoch_plan_predecessor_not_consumed')
        expected = controller.build_task(program, {'trial':trial,
                    'research_semantic_sha256':digest(trial['research_identity'])}, root)
        params = state.get('params') or {}
        require(all(params.get(k) == v for k,v in expected['params'].items()) and
                all(state.get(k) == v for k,v in expected.items()
                    if k not in {'params','status','event','timestamp','created_at'}),
                'epoch_plan_terminal_identity')
        # This reads original accepted result/cashflow custody, not status alone.
        evidence = controller.observed_program_evidence(program, root)
        require(trial['trial_id'] in evidence, 'epoch_plan_result_not_consumed')
    require(not any(t.get('status') not in TERMINAL and
            (t.get('params') or {}).get('deterministic_grant',{}).get('path') == binding['path']
            for t in states.values()), 'predecessor_unknown_work')


# Added only to the original issuer. This WORKING fragment is not qualified.
PUBLISHED_RECOVERY_DECISION = '04_reports/r19-owned-v2-k-published-unmaterialized-recovery-r1/Main-k-published-unmaterialized-recovery-decision.json'
PUBLISHED_OLD_BASE = '11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1'
PUBLISHED_OLD_GRANT = {'path': '11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/issued-grant.json', 'sha256': '8c0ab6b0b2180ff95e7c6350eeb7643e54fddc2e8b5ce1edbfae9f18a431b1f2'}
PUBLISHED_OLD_POLICY = {'path': '11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/policy.json', 'sha256': '8616116e3bc424573f541a7e11dbd55b9a196ee52d51763c36c8612cdfd57e17'}
PUBLISHED_OLD_INTENT = {'path': '11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/registration-intent.json', 'sha256': '9d87ff7bb93676feb18efed249cacda7ca5e89599c57d3589716a948ba2d9dd0'}
PUBLISHED_OLD_REGISTRATION = {'path': '11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/publication.json', 'sha256': 'd7bc938fbe323dad6f290b55969b40d8663662a3d35c3104a13713a2e1f177c4'}
PUBLISHED_OLD_DELEGATION = {'path':'11_packages/research_supply/intake-53daaa2e2d622e9dd49cba3eb3aeb6eb0e2fd83e99361c488cc3e109d6e21b1e/delegation-receipt.json','sha256':'7aa5e512d752305ad89bbc5d21ca7da1e4b6dadbf47ad95a8019c5a8132f8422'}
PUBLISHED_OLD_PUBLICATION = {'path': '11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/requests/001/publication.json', 'sha256': '893905fe13b5f4df32cd76d8d9c536ae49c23da93c0c00fc7bad18575b633b84'}
PUBLISHED_OLD_PUBLICATION_INTENT = {'path': '11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/requests/001/publication-intent.json', 'sha256': '893905fe13b5f4df32cd76d8d9c536ae49c23da93c0c00fc7bad18575b633b84'}
PUBLISHED_OLD_ACTIVE = {'path': '11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/requests/001/active-program.json', 'sha256': '50d69c06db6850c164f98ae93053d7264f82bbde3aa240c5068ec7e69c585ac6'}
PUBLISHED_OLD_PREVALIDATION = {'path': '11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/requests/001/prepublication-validation.json', 'sha256': '3de01f9b1322357ace31fe941a134793648a4296f4de84f9211957a444fc91a5'}
PUBLISHED_RECOVERY_LIMITS = {'cumulative_reserved_executions':6,'old_reserved_executions':3,
    'old_reserved_worker_seconds':900,'old_actual_worker_seconds':None,
    'new_executions':3,'new_wall_seconds':900,'new_cpu_seconds':540,
    'new_persistent_bytes':805306368,'new_output_bytes':402653184,
    'actual_execution_ceiling':3,'parallel':1,'paid_API_calls':0}
PUBLISHED_DISPOSITION = {'status':'EXPIRED_PROGRAM_PUBLISHED_TASK_MATERIALIZATION_UNPROVEN','actual_worker_seconds':None,
    'no_refund':True,'not_success':True}


def published_k_limits(value):
    require(type(value) is dict and set(value) == set(PUBLISHED_RECOVERY_LIMITS)|{'epoch_window_seconds'} and
        encoded({k:value[k] for k in PUBLISHED_RECOVERY_LIMITS}) == encoded(PUBLISHED_RECOVERY_LIMITS) and
        type(value['epoch_window_seconds']) is int and 900 <= value['epoch_window_seconds'] <= 28800,
        'published_k_explicit_retained_three_plus_new_three')
    return value


def published_k_measurement(root, decision, scope):
    budget = obj(root,decision['fresh_upper_bounds']['measurement_ref'],65536)
    require(type(budget) is dict and budget.get('schema') ==
        'Main_k_published_recovery_finite_measurement_budget_v1' and budget.get('status') ==
        'MEASURED_FINITE_BOUNDS_NOT_RUNTIME_ACCEPTANCE' and
        budget.get('no_refund') is True and budget.get('old_unknown_not_refunded') is True,
        'published_k_measured_budget_not_DRAFT_or_refund')
    limits = budget.get('limits')
    require(type(limits) is dict and all(k in limits and encoded(limits[k]) == encoded(v)
        for k,v in PUBLISHED_RECOVERY_LIMITS.items()), 'published_k_measured_finite_bounds')
    refs = budget.get('source_refs')
    require(type(refs) is dict and set(refs) == {'issuer_entry','run_profile','observer_candidate_bridge',
        'Native_Source','main_API'} and refs['issuer_entry'] == scope['issuer_entry'] and
        refs['run_profile'] == scope['consumer_load_profile'] and
        refs['observer_candidate_bridge'] == scope['consumer_owners']['observer_candidate_bridge'] and
        refs['main_API'] == scope['consumer_owners']['main'], 'published_k_measured_current_Source_refs')
    for value in refs.values():
        ref(root,value,16777216)
    require(not refs['Native_Source']['path'].endswith('/delegation-receipt.json') and
        timestamp(budget['observed_at']) <= timestamp(decision['decided_at']),
        'published_k_measured_Source_not_future_receipt_cycle')
    # This source-bound static budget is not a live capacity sample. Prepare,
    # issue and register still run the unchanged current resource validator.
    return budget


def published_k_retired_registry(before, active_ref):
    """Pure exact CAS formula; never a generic program-disable facility."""
    require(active_ref == PUBLISHED_OLD_ACTIVE and type(before) is dict and
        type(before.get('programs')) is list, 'published_k_fixed_program_only')
    require(sum(r.get('enabled') is True for r in before['programs']) == 1,
        'published_k_one_original_program')
    after = copy.deepcopy(before)
    matches = [r for r in after['programs'] if
        {k:r.get(k) for k in ('path','sha256')} == active_ref]
    require(len(matches) == 1 and matches[0].get('enabled') is True,
        'published_k_exact_enabled_program')
    matches[0]['enabled'] = False
    matches[0]['historical_economic_result_preserved'] = True
    require(after.get('development_supply') == before.get('development_supply') and
        not any(r.get('enabled') is True for r in after['programs']),
        'published_k_only_program_bit_changed')
    return after


def published_k_original_history(root, prior, registry, decision):
    """Immutable old history and original revocation, not current absence."""
    fixed = {'old_grant':PUBLISHED_OLD_GRANT,'old_policy':PUBLISHED_OLD_POLICY,
        'old_delegation':PUBLISHED_OLD_DELEGATION,'old_registration_intent':PUBLISHED_OLD_INTENT,
        'old_publication':PUBLISHED_OLD_REGISTRATION,
        'old_program':PUBLISHED_OLD_ACTIVE,'old_program_publication':PUBLISHED_OLD_PUBLICATION}
    require(all(decision.get(k) == v for k,v in fixed.items()), 'published_k_exact_history_refs')
    require(sha(encoded(prior)) == PUBLISHED_OLD_POLICY['sha256'] and
        prior['delegation'] == PUBLISHED_OLD_DELEGATION and prior['epoch'] == 1 and
        prior['revocation_generation'] == 12, 'published_k_fixed_predecessor')
    old_grant, old_scope = signed_grant(root,PUBLISHED_OLD_GRANT,live=False)
    require(old_grant['policy'] == prior and old_scope['revocation_generation'] == 12 and
        old_scope['consumer_load_profile']['sha256'] ==
        '1e8e9b06006927019b6868fc92b2d2fa7f9e0350f9ad185018259cde45b2fea6',
        'published_k_original_gen12_profile')
    old_plan = verify_policy(root,prior,registry,live=False)
    require(old_plan == obj(root,PUBLISHED_OLD_INTENT,16777216) and
        old_plan['grant'] == PUBLISHED_OLD_GRANT and old_plan['total_reserved_executions'] == 3 and
        old_plan['receipt'] == obj(root,PUBLISHED_OLD_REGISTRATION) and
        old_plan['receipt']['reserved_executions'] == 1 and
        old_plan['receipt']['reserved_worker_seconds'] == 300 and
        old_plan['receipt']['actual_worker_seconds'] is None and
        old_plan['receipt']['acceptance'] is False, 'published_k_three_reservations_retained')
    tx = obj(root,PUBLISHED_OLD_PUBLICATION,16777216)
    require(tx == obj(root,PUBLISHED_OLD_PUBLICATION_INTENT,16777216) and
        tx['grant'] == PUBLISHED_OLD_GRANT and tx['program'] == PUBLISHED_OLD_ACTIVE and
        tx['catalog'] == prior['catalog'][0] and tx['task_write'] is False and
        tx['economic_acceptance'] is False and type(tx['new_model_calls']) is int and tx['new_model_calls'] == 0,
        'published_k_original_committed_publication')
    program = obj(root,prior['catalog'][0]['program'])
    program.update(enabled=True,registered=True,deterministic_grant=PUBLISHED_OLD_POLICY)
    require(obj(root,PUBLISHED_OLD_ACTIVE) == program, 'published_k_original_program_whole')
    proof = obj(root,PUBLISHED_OLD_PREVALIDATION)
    require(proof.get('semantic_admission') == 'PASS' and proof.get('canonical_write') is False and
        proof.get('registry_after_sha256') == sha(tx['after'].encode()) and
        proof.get('program_sha256') == digest(program), 'published_k_original_prevalidation')
    revoke_ref = decision['old_revocation']
    require(revoke_ref['path'] == '11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1'+'/revocation.json', 'published_k_original_revoke_path')
    record = obj(root,revoke_ref,16777216)
    unsigned = {k:v for k,v in record.items() if k != 'signature'}
    signature = hmac.new(key(root),DOMAIN+encoded(unsigned),hashlib.sha256).hexdigest()
    require(set(unsigned) == {'schema_version','grant','delegation','registry_before','registry_after','at_utc','no_refund'} and
        record.get('schema_version') == 'hermes_deterministic_revoke_v1' and
        record.get('grant') == PUBLISHED_OLD_GRANT and record.get('delegation') == PUBLISHED_OLD_DELEGATION and
        record.get('no_refund') is True and type(record.get('signature')) is str and
        hmac.compare_digest(record['signature'],signature), 'published_k_original_revoke_HMAC')
    before = decode(record['registry_before'])
    require(record['registry_before'] == tx['after'] and
        before['development_supply'] == decode(old_plan['registry_after'])['development_supply'],
        'published_k_revoke_after_exact_publication')
    after = copy.deepcopy(before)
    after['development_supply']['enabled'] = False
    after['development_supply']['revocation_path'] = revoke_ref['path']
    require(encoded(after).decode() == record['registry_after'] and
        timestamp(prior['expires_at']) <= timestamp(record['at_utc']) <= timestamp(decision['decided_at']),
        'published_k_expired_original_revocation')
    return dict(old_plan=old_plan,old_scope=old_scope,old_revoke=record,
        old_program=program,revoked_registry=after)


def published_k_no_legal_execution(node):
    """Scoped logical proof; does not claim Windows outbox file enumeration."""
    require(type(node) is dict and node.get('canonical_authoritative') is True and
        node.get('credential_scope') == 'node_bound' and node.get('runtime_instance_id') ==
        '77710446d5e44de69aab8a02d17e999c' and node.get('runtime_pid') == 15648 and
        node.get('worker_version') == '1.1.23.213' and
        node.get('current_task') in (None,'') and node.get('current_claim_id') in (None,''),
        'published_k_current_original_idle_213_generation')
    require(node.get('package_hash') == '426293c741dab66a5615186ad222075edc4fae9882553a1a9939ccf2519263b8' and
        node.get('source_hash') == node.get('runtime_source_hash') ==
        '1bf0c33fcbca1e3503efcaff168e115078689a64dc0a66227a908c3e4b2b35ae' and
        node.get('manifest_identity_hash') == '8f76ab6eb4250c420ba95d9677004177db115ef90c6fefee87f18e2d61ba6ce5',
        'published_k_current_original_loaded_identity')
    return dict(fixed_task_ids=list(RECOVERY_TASK_IDS),node='local-01',
        generation=node['runtime_instance_id'],legal_k_Host_Job_claim_execution='ABSENT_BY_COMPLETE_CANONICAL_HISTORY_AND_SOURCE_GUARD',
        local_Windows_outbox_file_read=False,local_Windows_outbox_contents='UNKNOWN_NOT_ENUMERATED',
        global_outbox_or_financial_history_cleared=False,actual_worker_seconds=None,no_refund=True)


def published_k_decision(root, scope_ref, scope):
    plan = epoch_plan(root,scope)
    require(scope.get('schema_version') == RUN_ISSUER_SCHEMA and scope['max_epochs'] == 3 and
        scope['max_total_executions'] == 6 and type(scope['revocation_generation']) is int and
        scope['revocation_generation'] == 13, 'published_k_new_finite_scope13_six')
    refs = [r for row in plan['epochs'] for item in row['catalog'] for r in item['dependencies']
        if r.get('path') == PUBLISHED_RECOVERY_DECISION]
    require(len(refs) == 1 and refs[0] in plan['epochs'][0]['catalog'][0]['dependencies'],
        'published_k_unique_Main_dependency')
    decision_ref = refs[0]; decision = obj(root,decision_ref,65536)
    fields = {'schema_version','status','mission','batch','owner_source','Main_scope_ref','initial_budget_ref',
        'decided_by','decided_at','old_grant','old_policy','old_delegation','old_registration_intent',
        'old_publication','old_program','old_program_publication','old_revocation','new_profile',
        'new_generation','new_observer_owner','limits','absence_cut','disposition','fixed_worker',
        'fresh_upper_bounds','retirement','original_T_run_and_deadlines_unchanged',
        'old_unknown_not_refunded','old_failed_tasks_not_retried'}
    require(type(decision) is dict and set(decision) == fields and
        decision['schema_version'] == 'Main_k_published_unmaterialized_recovery_v3' and
        decision['status'] == 'FINITE_REVIEWED_NOT_RUNTIME_ACCEPTANCE' and
        decision['mission'] == MISSION and decision['batch'] == BATCH and
        decision['owner_source'] == scope['owner_source'] and decision['decided_by'] == 'Main' and
        all(decision[k] is True for k in ('original_T_run_and_deadlines_unchanged',
        'old_unknown_not_refunded','old_failed_tasks_not_retried')), 'published_k_finite_Main_decision_not_DRAFT')
    published_k_limits(decision['limits'])
    require(decision['Main_scope_ref'] == {'path':'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json',
        'sha256':'2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'} and
        decision['initial_budget_ref'] == {'path':'MAIN_OWNED_V2_FIRST_COST_BUDGET_AND_INITIAL_CAPTURE_R1.json',
        'sha256':'e01d4a0bf763d6e3070099281f7275a531ccdb2baa9d42abdf857eba2cf2eee1'} and
        decision['new_profile'] == scope['consumer_load_profile'] and decision['new_generation'] == 13 and
        type(decision['new_generation']) is int and
        decision['new_observer_owner'] == scope['consumer_owners']['observer_candidate_bridge'] and
        timestamp(decision['decided_at']) <= timestamp(plan['epochs'][0]['not_before']) and
        encoded(decision['disposition']) == encoded(PUBLISHED_DISPOSITION),
        'published_k_exact_Main_sources_generation_and_disposition')
    for name in ('owner_source','Main_scope_ref','initial_budget_ref'):
        ref(root,decision[name],16777216)
    require(decision['fixed_worker'] == {'node_id':'local-01','runtime_instance_id':
        '77710446d5e44de69aab8a02d17e999c','worker_version':'1.1.23.213'},
        'published_k_only_fixed_current_worker')
    upper = decision['fresh_upper_bounds']
    numeric = {'new_CPU_seconds':540,'new_wall_seconds':900,'new_persistent_bytes':805306368,
        'new_output_bytes':402653184,'new_paid_API_calls':0,'parallel':1,
        'actual_new_execution_ceiling':3,'RAM_after_new_job_min_fraction':0.25,'real_money':'CLOSED'}
    require(type(upper) is dict and set(upper) == set(numeric)|{'Owner_source','D_free_floor',
        'current_capacity_and_future_peak','measurement_ref'} and
        all(encoded(upper[k]) == encoded(v) for k,v in numeric.items()), 'published_k_fresh_upper_limits')
    ref(root,upper['measurement_ref'],65536)
    published_k_measurement(root,decision,scope)
    require(type(decision['absence_cut']) is dict and decision['absence_cut'].get('schema_version') ==
        'hermes_deterministic_published_unmaterialized_recovery_cut_v1' and
        decision['absence_cut'].get('location') == 'new_epoch1_policy_dir/published-unmaterialized-recovery-cut.json' and
        decision['absence_cut'].get('signer') == 'original_qualified_issuer_same_key_DOMAIN',
        'published_k_cut_contract')
    require(type(decision['retirement']) is dict and decision['retirement'].get('operation') ==
        'new original issuer narrow prepare/reconcile phase', 'published_k_retirement_contract')
    return decision_ref, decision, plan


def published_k_authority(root, scope_ref, scope, prior, pointer, registry, policy=None, *, before_retirement=False):
    require(prior.get('delegation') != scope_ref, 'published_k_new_Scope_only')
    decision_ref,decision,plan = published_k_decision(root,scope_ref,scope)
    history = published_k_original_history(root,prior,registry,decision)
    old_scope = history['old_scope']
    require(scope['consumer_owners']['main'] == old_scope['consumer_owners']['main'] ==
        {'path':'06_services/cloud-hub-api/main.py',
         'sha256':'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'} and
        scope['source_pins']['v8_canonical_kernel.py'] == old_scope['source_pins']['v8_canonical_kernel.py'] ==
        '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97',
        'published_k_original_API_Kernel_pairing')
    def same_limits(old,new):
        return set(old) == set(new) and all(old[k] == new[k] for k in old if k != 'max_epoch_seconds')
    seconds = decision['limits']['epoch_window_seconds']
    require(same_limits(old_scope['limits'],scope['limits']) and scope['limits']['max_epoch_seconds'] == seconds and
        (timestamp(scope['expires_at'])-timestamp(scope['not_before'])).total_seconds() <= 86400,
        'published_k_original_per_leaf_caps')
    old_rows = epoch_plan(root,old_scope)['epochs']
    require(len(old_rows) == len(plan['epochs']) == 3, 'published_k_same_three_leaves')
    for index,(old_row,new_row) in enumerate(zip(old_rows,plan['epochs'])):
        require(len(old_row['catalog']) == len(new_row['catalog']) == 1 and
            same_limits(old_row['limits'],new_row['limits']) and new_row['limits']['max_epoch_seconds'] == seconds and
            (timestamp(new_row['expires_at'])-timestamp(new_row['not_before'])).total_seconds() == seconds,
            'published_k_fixed_leaf_resource_limits')
        a,b = old_row['catalog'][0],new_row['catalog'][0]
        old_program,new_program = obj(root,a['program']),obj(root,b['program'])
        require({k:v['sha256'] for k,v in a['execution_inputs'].items()} ==
            {k:v['sha256'] for k,v in b['execution_inputs'].items()} and
            encoded(old_program['cost_model']) == encoded(new_program['cost_model']) and
            encoded(old_program['budget']) == encoded(new_program['budget']) and
            encoded(old_program['trials'][0]['research_identity']) == encoded(new_program['trials'][0]['research_identity']),
            'published_k_same_economic_computations')
        for program in (old_program,new_program):
            trial = program['trials'][0]
            task = obj(root,{'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']})
            require(task['task_id'] == RECOVERY_TASK_IDS[index], 'published_k_fixed_TaskIDs')
    retired = published_k_retired_registry(history['revoked_registry'],PUBLISHED_OLD_ACTIVE)
    expected = history['revoked_registry'] if before_retirement else retired
    require(encoded(registry) == encoded(expected) and pointer == expected['development_supply'],
        'published_k_exact_revoke_or_retirement_preimage')
    if policy is not None:
        row = plan['epochs'][0]
        require(policy['epoch'] == 1 and all(policy[k] == row[k] for k in row) and
            policy['delegation'] == scope_ref and policy['predecessor'] == PUBLISHED_OLD_POLICY,
            'published_k_new_first_leaf_only')
    recovery = dict(history,decision_ref=decision_ref,decision=decision,task_id=RECOVERY_TASK_IDS[0],
        new_scope=scope_ref,old_grant_ref=PUBLISHED_OLD_GRANT,old_policy_ref=PUBLISHED_OLD_POLICY,
        disposition=copy.deepcopy(PUBLISHED_DISPOSITION),published_k_v1=True,
        retired_registry=retired,plan=plan)
    if not before_retirement:
        first = dict(copy.deepcopy(plan['epochs'][0]),schema_version=SCHEMA,enabled=True,
            mission=MISSION,batch=BATCH,delegation=scope_ref,revocation_generation=scope['revocation_generation'],
            boundaries=copy.deepcopy(ZERO),predecessor=PUBLISHED_OLD_POLICY,
            registry_before_sha256=sha(encoded(retired)))
        published_k_retirement_record(root,recovery,first)
    return recovery


def published_k_unmaterialized_cut(root, recovery, policy):
    """Original ReaderR2 EOF/task-frontier cut; no new history SQL scan.

    Atomic canonical Task lifecycle plus the fixed API/Host source establishes
    no *legal* k claim/lease/result submission. Windows outbox files and global
    historical finance are explicitly not enumerated or cleared by this cut.
    """
    import fcntl
    import time
    from qf_typed_migration_r2 import loaded
    import qf_current_reader_binding_r8_r2 as binding
    import qf_current_eligible_p_r8 as dispatch
    import qf_current_dispatch_selector_r8_r2 as selector
    loaded.module(binding);loaded.module(dispatch);loaded.module(selector)
    reader = binding.load()
    started = time.monotonic()
    directory = physical(root,'14_ledgers')
    lock_path = physical(root,'14_ledgers/v8_canonical_core.project.lock')
    with lock_path.open('rb') as held:
        fcntl.flock(held.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
        lock_identity = (os.fstat(held.fileno()).st_dev,os.fstat(held.fileno()).st_ino)
        require(lock_identity == (lock_path.stat().st_dev,lock_path.stat().st_ino),
            'published_k_original_project_lock')
        # The unchanged original resource route imports/qualifies the actual
        # API and makes its canonical/native double read; no new API initializer.
        node = runtime_resources(root,policy)
        execution_absence = published_k_no_legal_execution(node)
        api = selector.loaded_api(dispatch.API_SOURCE_PATH)
        require(api.PROJECT_ROOT == root and type(api.READ_LEGACY_TASKS) is bool,
            'published_k_original_API_Task_domain')
        include_legacy = api.READ_LEGACY_TASKS
        first = reader.pending_query(root,include_legacy=include_legacy)
        require(first.get('pending') is False, 'published_k_original_projection_pending')
        frontier = reader.task_frontier_value(first)
        seconds = reader.MAX_LEDGER_SCAN_SECONDS
        require(type(seconds) is float and seconds == 2.0, 'published_k_original_reader_limit')
        try:
            reader.MAX_LEDGER_SCAN_SECONDS = 10.0
            states,evidence = reader.inventory_current_dispatch_snapshot_evidence(root,include_legacy=include_legacy)
        finally:
            reader.MAX_LEDGER_SCAN_SECONDS = seconds
        binding.qualification(reader)
        require(type(states) is dict and not set(RECOVERY_TASK_IDS)&set(states) and
            type(evidence) is dict and evidence.get('accepted_projection_complete_eof') is True and
            evidence.get('original_last_record_selection') is True and
            evidence.get('dispatch_fields_backfilled') is False,
            'published_k_complete_Task_EOF_absence_required')
        terminal = reader.pending_query(root,include_legacy=include_legacy,task_frontier=frontier)
        require(terminal.get('pending') is False and terminal.get('task_delta_present') is False and
            reader.task_frontier_value(terminal) == frontier and
            reader.source_physical_identities(first) == reader.source_physical_identities(terminal),
            'published_k_Task_frontier_pending_changed_or_UNKNOWN')
        # Repeat only the source-bound current node/native/resource gate. This
        # does not rewrite or release any old claim, local outbox or reservation.
        final_node = runtime_resources(root,policy)
        require(final_node == node, 'published_k_same_current_node_changed')
        published_k_no_legal_execution(final_node)
        # Resource reads may span unrelated commits. An original PK delta check
        # again rejects every Task change, including one already projected.
        final = reader.pending_query(root,include_legacy=include_legacy,task_frontier=frontier)
        require(final.get('pending') is False and final.get('task_delta_present') is False and
            reader.task_frontier_value(final) == frontier and
            reader.source_physical_identities(first) == reader.source_physical_identities(final),
            'published_k_final_Task_frontier_changed_or_UNKNOWN')
        require(lock_identity == (lock_path.stat().st_dev,lock_path.stat().st_ino) and
            0 <= time.monotonic()-started <= 30, 'published_k_cut_elapsed_or_lock_changed')
        binding.qualification(reader)
    return dict(at_utc=datetime.now(timezone.utc).isoformat(),task_id=RECOVERY_TASK_IDS[0],
        fixed_task_ids=list(RECOVERY_TASK_IDS),generation=node['runtime_instance_id'],
        node_timestamp=node['timestamp'],node_sha256=digest(node),include_legacy=include_legacy,
        original_ReaderR2_source_sha256=binding.PINS[binding.NAME+'.py'],
        accepted_projection_complete_eof=True,original_task_frontier=frontier,
        first_canonical_head=first.get('canonical_head'),terminal_canonical_head=final.get('canonical_head'),
        original_EOF_evidence=evidence,original_PK_delta_reply=final,
        accepted_result_scope='SOURCE_INFERRED_f065_atomic_Task_lifecycle_and_valid_claim',
        accepted_evidence_scope='SOURCE_INFERRED_f065_valid_Task_claim_required_NOT_file_or_global_outbox_scan',
        legal_execution_proof=execution_absence,local_Windows_outbox_file_read=False,
        full_outbox_history_scan=False,whole_database_read=False,
        actual_worker_seconds=None,no_refund=True)


def published_k_recovery_proof(root, recovery, policy, *, create=False, fresh=False, grant=None):
    """New k proof only. Old recovery proof schemas and old cuts stay unchanged."""
    from research_development_supply import frozen
    path = physical(root,policy_dir(policy)/'published-unmaterialized-recovery-cut.json')
    expected = dict(schema_version='hermes_deterministic_published_unmaterialized_recovery_cut_v1',
        recovery_decision=recovery['decision_ref'],old_grant=PUBLISHED_OLD_GRANT,
        old_policy=PUBLISHED_OLD_POLICY,old_registration_intent=PUBLISHED_OLD_INTENT,
        old_registration_publication=PUBLISHED_OLD_REGISTRATION,old_program=PUBLISHED_OLD_ACTIVE,
        old_program_publication=PUBLISHED_OLD_PUBLICATION,old_revocation=recovery['decision']['old_revocation'],
        new_delegation=recovery['new_scope'],new_policy_sha256=digest(policy),
        registry_before_sha256=policy['registry_before_sha256'],disposition=PUBLISHED_DISPOSITION)
    created = False
    if not path.exists():
        require(create, 'published_k_frozen_cut_missing')
        cut = published_k_unmaterialized_cut(root,recovery,policy)
        value = dict(expected,cut=cut)
        value['signature'] = hmac.new(key(root),DOMAIN+encoded(value),hashlib.sha256).hexdigest()
        frozen(path,encoded(value)); created = True
    value = decode(raw_file(path,16777216))
    unsigned = {k:v for k,v in value.items() if k != 'signature'}
    signature = hmac.new(key(root),DOMAIN+encoded(unsigned),hashlib.sha256).hexdigest()
    require(set(value) == set(expected)|{'cut','signature'} and
        type(value.get('signature')) is str and hmac.compare_digest(value['signature'],signature) and
        all(value.get(k) == v for k,v in expected.items()), 'published_k_frozen_cut_identity_or_HMAC')
    cut = value['cut']
    require(type(cut) is dict and cut.get('fixed_task_ids') == list(RECOVERY_TASK_IDS) and
        cut.get('task_id') == RECOVERY_TASK_IDS[0] and cut.get('actual_worker_seconds') is None and
        cut.get('no_refund') is True and cut.get('local_Windows_outbox_file_read') is False and
        type(cut.get('legal_execution_proof')) is dict and
        cut['legal_execution_proof'].get('generation') == '77710446d5e44de69aab8a02d17e999c' and
        cut['legal_execution_proof'].get('local_Windows_outbox_file_read') is False and
        cut.get('accepted_result_scope') == 'SOURCE_INFERRED_f065_atomic_Task_lifecycle_and_valid_claim' and
        cut.get('full_outbox_history_scan') is False and cut.get('whole_database_read') is False and
        timestamp(recovery['decision']['decided_at']) <= timestamp(cut['at_utc']) and
        timestamp(recovery['old_revoke']['at_utc']) <= timestamp(cut['at_utc']) <= timestamp(policy['not_before']),
        'published_k_frozen_cut_scope_time_and_no_refund')
    if grant is not None:
        require(timestamp(cut['at_utc']) <= timestamp(grant['issued_at']), 'published_k_cut_before_issuance')
    if fresh and not created:
        published_k_unmaterialized_cut(root,recovery,policy)
    return value


def published_k_retirement_record(root, recovery, policy, *, create=False):
    """One immutable signed preimage; current Registry can only be before/after."""
    from research_development_supply import frozen
    cut = published_k_recovery_proof(root,recovery,policy)
    before,after = encoded(recovery['revoked_registry']),encoded(recovery['retired_registry'])
    path = physical(root,policy_dir(policy)/'published-k-retirement.json')
    expected = dict(schema_version='hermes_deterministic_k_published_retirement_v1',
        decision=recovery['decision_ref'],new_delegation=recovery['new_scope'],old_grant=PUBLISHED_OLD_GRANT,
        old_program=PUBLISHED_OLD_ACTIVE,old_revocation=recovery['decision']['old_revocation'],
        registry_before=before.decode(),registry_after=after.decode(),
        cut={'path':str((policy_dir(policy)/'published-unmaterialized-recovery-cut.json')),
             'sha256':sha(encoded(cut))},at_utc=cut['cut']['at_utc'],no_refund=True,actual_worker_seconds=None)
    if not path.exists():
        require(create,'published_k_retirement_record_missing')
        signed = dict(expected)
        signed['signature'] = hmac.new(key(root),DOMAIN+encoded(signed),hashlib.sha256).hexdigest()
        frozen(path,encoded(signed))
    record = decode(raw_file(path,16777216))
    unsigned = {k:v for k,v in record.items() if k != 'signature'}
    signature = hmac.new(key(root),DOMAIN+encoded(unsigned),hashlib.sha256).hexdigest()
    require(set(record) == set(expected)|{'signature'} and unsigned == expected and
        type(record.get('signature')) is str and hmac.compare_digest(record['signature'],signature),
        'published_k_retirement_exact_record_or_HMAC')
    ref(root,record['cut'],16777216)
    return record


def published_k_typed_disposition(root, recovery, policy):
    """Explicit reviewed retirement; never a fabricated Controller result."""
    require(recovery.get('published_k_v1') is True and policy['epoch'] == 1 and
        recovery['old_program'] == obj(root,PUBLISHED_OLD_ACTIVE),
        'published_k_exact_retired_program_disposition')
    proof = published_k_recovery_proof(root,recovery,policy)
    record = published_k_retirement_record(root,recovery,policy)
    return dict(schema_version='hermes_deterministic_expired_published_unmaterialized_transition_v1',
        status='EXPIRED_PUBLISHED_UNMATERIALIZED_NO_REFUND',old_program=PUBLISHED_OLD_ACTIVE,
        recovery_decision=recovery['decision_ref'],disposition=copy.deepcopy(PUBLISHED_DISPOSITION),
        cut_sha256=sha(encoded(proof)),retirement_sha256=sha(encoded(record)),
        economic_acceptance=False,actual_worker_seconds=None,no_refund=True)


def prepare_k_published_recovery(root):
    """Narrow original-issuer phase; no Task/claim/lease/outbox writer."""
    from research_development_supply import lock, replace_checked
    root = Path(root)
    with lock(physical(root,'14_ledgers/.research_development_supply.lock')), \
            lock(physical(root,'14_ledgers/.research_program_admission.lock')):
        scope_ref,scope = delegation(root)
        issuer_process(root,scope)
        decision_ref,decision,plan = published_k_decision(root,scope_ref,scope)
        prior = obj(root,PUBLISHED_OLD_POLICY)
        current = raw_file(physical(root,REGISTRY),16777216)
        history = published_k_original_history(root,prior,decode(current),decision)
        before = encoded(history['revoked_registry'])
        after = encoded(published_k_retired_registry(history['revoked_registry'],PUBLISHED_OLD_ACTIVE))
        require(current in (before,after), 'published_k_prepare_foreign_registry')
        recovery = published_k_authority(root,scope_ref,scope,prior,
            decode(current)['development_supply'],decode(current),before_retirement=current == before)
        row = copy.deepcopy(plan['epochs'][0])
        policy = dict(row,schema_version=SCHEMA,enabled=True,mission=MISSION,batch=BATCH,
            delegation=scope_ref,revocation_generation=scope['revocation_generation'],
            boundaries=copy.deepcopy(ZERO),predecessor=PUBLISHED_OLD_POLICY,
            registry_before_sha256=sha(after))
        require(not physical(root,policy_dir(policy)/'issued-grant.json').exists() and
            all(not physical(root,p).exists() for p in spent_paths(policy)),
            'published_k_prepare_before_new_issue_or_spend')
        validate_catalog(root,policy)
        # For an interrupted before-CAS replay, fresh absence must pass again;
        # the immutable original cut is preserved rather than overwritten.
        proof = published_k_recovery_proof(root,recovery,policy,create=True,fresh=current == before)
        record = published_k_retirement_record(root,recovery,policy,create=True)
        delegation(root); issuer_process(root,scope)
        require(raw_file(physical(root,REGISTRY),16777216) == current,
            'published_k_prepare_registry_changed')
        if current == before:
            replace_checked(physical(root,REGISTRY),before,after)
        require(raw_file(physical(root,REGISTRY),16777216) == after, 'published_k_prepare_CAS_readback')
        return dict(status='EXPIRED_K_PROGRAM_RETIRED_NO_REFUND_NOT_ACCEPTANCE',
            old_reserved_executions=3,old_reserved_worker_seconds=900,actual_worker_seconds=None,
            new_reserved_executions=0,new_grant=False,task_write=False,claim_write=False,
            lease_write=False,outbox_write=False,no_refund=True,local_Windows_outbox_file_read=False,
            replay=current == after,cut_sha256=sha(encoded(proof)),retirement_sha256=sha(encoded(record)))


def recovery_authority(root, scope_ref, scope, prior, pointer, registry, policy=None):
    """One fixed revoked R8e1 bridge; a reviewed dependency is not caller authority."""
    if scope.get('max_total_executions') == 6:
        return published_k_authority(root,scope_ref,scope,prior,pointer,registry,policy)
    if scope.get('max_total_executions') == 5:
        return expired_unmaterialized_authority(root,scope_ref,scope,prior,pointer,registry,policy)
    require(prior.get('delegation') != scope_ref and scope.get('schema_version') == RUN_ISSUER_SCHEMA,
            'recovery_new_RUN_scope_only')
    plan = epoch_plan(root, scope)
    require(scope['max_epochs'] == 3 and scope['max_total_executions'] == 4 and
            type(scope['revocation_generation']) is int and scope['revocation_generation'] > 8,
            'recovery_explicit_cumulative_four')
    refs = [r for row in plan['epochs'] for item in row['catalog'] for r in item['dependencies']
            if r.get('path') == RECOVERY_DECISION]
    require(len(refs) == 1 and refs[0] in plan['epochs'][0]['catalog'][0]['dependencies'],
            'recovery_unique_reviewed_dependency')
    decision_ref = refs[0]; decision = obj(root, decision_ref)
    fields = {'schema_version','mission','batch','owner_source','Main_scope_ref','initial_budget_ref',
        'decided_by','decided_at','old_grant','old_policy','old_delegation','old_registration_intent',
        'old_revocation','old_publication_intent','old_active_program','new_profile','new_generation',
        'limits','absence_cut','original_T_run_and_deadlines_unchanged','old_unknown_not_refunded',
        'old_failed_tasks_not_retried'}
    require(set(decision) == fields and decision['schema_version'] == 'Main_R8e1_unmaterialized_recovery_v1'
            and decision['mission'] == MISSION and decision['batch'] == BATCH
            and decision['owner_source'] == scope['owner_source'] and decision['decided_by'] == 'Main'
            and all(decision[k] is True for k in ('original_T_run_and_deadlines_unchanged',
                'old_unknown_not_refunded','old_failed_tasks_not_retried')),
            'recovery_finite_Main_decision')
    require(decision['Main_scope_ref'] == {'path':'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json',
        'sha256':'2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'} and
        decision['initial_budget_ref'] == {'path':'MAIN_OWNED_V2_FIRST_COST_BUDGET_AND_INITIAL_CAPTURE_R1.json',
        'sha256':'e01d4a0bf763d6e3070099281f7275a531ccdb2baa9d42abdf857eba2cf2eee1'} and
        encoded(decision['limits']) == encoded(RECOVERY_LIMITS) and
        decision['absence_cut'] == RECOVERY_CUT_SPEC, 'recovery_exact_Main_bounds')
    ref(root, decision['Main_scope_ref']); ref(root, decision['initial_budget_ref'])
    require(decision['new_profile'] == scope['consumer_load_profile'] and
            type(decision['new_generation']) is int and
            decision['new_generation'] == scope['revocation_generation'] and
            timestamp(decision['decided_at']) <= timestamp(plan['epochs'][0]['not_before']),
            'recovery_reviewed_successor')
    require(decision['old_grant'] == RECOVERY_OLD_GRANT and decision['old_policy'] == RECOVERY_OLD_POLICY
            and decision['old_delegation'] == prior['delegation'] and
            sha(encoded(prior)) == RECOVERY_OLD_POLICY['sha256'] and
            prior['epoch'] == 1 and prior['revocation_generation'] == 8,
            'recovery_fixed_old_R8e1')
    old_grant, old_scope = signed_grant(root, RECOVERY_OLD_GRANT, live=False)
    require(old_grant['policy'] == prior and old_scope['revocation_generation'] == 8 and
            old_scope['consumer_load_profile']['sha256'] ==
            '745ac78a8b415d5c2dac6745267c6374072691ab68faf164413c1dab824c7f80',
            'recovery_original_old_scope')
    require(scope['consumer_owners']['main'] == old_scope['consumer_owners']['main'] ==
            {'path':'06_services/cloud-hub-api/main.py',
             'sha256':'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'} and
            scope['source_pins']['v8_canonical_kernel.py'] == old_scope['source_pins']['v8_canonical_kernel.py'] ==
            '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97' and
            scope['limits'] == old_scope['limits'], 'recovery_original_acceptance_pairing_and_caps')
    old_epochs = epoch_plan(root,old_scope)['epochs']
    for index,(old_row,new_row) in enumerate(zip(old_epochs,plan['epochs'])):
        require(len(old_row['catalog']) == len(new_row['catalog']) == 1 and
                old_row['limits'] == new_row['limits'], 'recovery_three_original_leaf_limits')
        old_item,new_item = old_row['catalog'][0],new_row['catalog'][0]
        old_program,new_program = obj(root,old_item['program']),obj(root,new_item['program'])
        require({k:v['sha256'] for k,v in old_item['execution_inputs'].items()} ==
                {k:v['sha256'] for k,v in new_item['execution_inputs'].items()} and
                old_program['cost_model'] == new_program['cost_model'] and
                old_program['budget'] == new_program['budget'] and
                old_program['trials'][0]['research_identity'] == new_program['trials'][0]['research_identity'],
                'recovery_same_three_economic_computations')
        for program in (old_program,new_program):
            trial = program['trials'][0]
            task = obj(root,{'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']})
            require(task['task_id'] == RECOVERY_TASK_IDS[index], 'recovery_same_three_task_ids')
    old_plan = verify_policy(root, prior, registry, live=False)
    require(old_plan['grant'] == RECOVERY_OLD_GRANT and old_plan['total_reserved_executions'] == 1
            and old_plan['receipt']['reserved_executions'] == 1
            and old_plan['receipt']['reserved_worker_seconds'] == 300
            and old_plan['receipt']['actual_worker_seconds'] is None,
            'recovery_old_reservation_retained')
    old_base = policy_dir(prior)
    require(decision['old_registration_intent']['path'] == str(old_base/'registration-intent.json') and
            obj(root, decision['old_registration_intent'],16777216) == old_plan and
            decision['old_revocation']['path'] == str(old_base/'revocation.json'),
            'recovery_original_history_refs')
    revoke_record = obj(root, decision['old_revocation'],16777216)
    unsigned = {k:v for k,v in revoke_record.items() if k != 'signature'}
    expected = hmac.new(key(root),DOMAIN+encoded(unsigned),hashlib.sha256).hexdigest()
    require(type(revoke_record.get('signature')) is str and
            hmac.compare_digest(revoke_record['signature'],expected) and
            set(unsigned) == {'schema_version','grant','delegation','registry_before',
                'registry_after','at_utc','no_refund'} and
            revoke_record['schema_version'] == 'hermes_deterministic_revoke_v1' and
            revoke_record['grant'] == RECOVERY_OLD_GRANT and revoke_record['delegation'] == prior['delegation']
            and revoke_record['no_refund'] is True, 'recovery_original_revoke_HMAC')
    before = decode(revoke_record['registry_before']); after = copy.deepcopy(before)
    require(before['development_supply'] == decode(old_plan['registry_after'])['development_supply'],
            'recovery_revoke_original_preimage')
    after['development_supply']['enabled'] = False
    after['development_supply']['revocation_path'] = str(old_base/'revocation.json')
    require(encoded(after).decode() == revoke_record['registry_after'] and
            encoded(registry) == encoded(after) and pointer == after['development_supply'] and
            timestamp(prior['expires_at']) <= timestamp(revoke_record['at_utc']),
            'recovery_exact_disabled_preimage')
    folder = old_base/'requests/001'
    require(decision['old_publication_intent']['path'] == str(folder/'publication-intent.json') and
            decision['old_active_program']['path'] == str(folder/'active-program.json') and
            not physical(root,folder/'prepublication-validation.json').exists() and
            not physical(root,folder/'publication.json').exists(), 'recovery_uncommitted_partial_only')
    tx = obj(root,decision['old_publication_intent'],16777216)
    program = obj(root,prior['catalog'][0]['program'])
    program.update(enabled=True,registered=True,deterministic_grant=RECOVERY_OLD_POLICY)
    require(obj(root,decision['old_active_program']) == program and
            tx['catalog'] == prior['catalog'][0] and tx['grant'] == RECOVERY_OLD_GRANT and
            tx['program'] == decision['old_active_program'] and
            tx['before'] == revoke_record['registry_before'] and
            tx['task_write'] is False and tx['economic_acceptance'] is False and
            type(tx['new_model_calls']) is int and tx['new_model_calls'] == 0,
            'recovery_original_partial_intent')
    visible = decode(tx['before'])
    for row in visible['programs']:
        if row.get('enabled'):
            row.update(enabled=False,historical_economic_result_preserved=True,
                       completed_followed_by=decision['old_active_program'])
    require(not any(r['path'] == decision['old_active_program']['path'] for r in visible['programs']),
            'recovery_old_program_not_already_visible')
    visible['programs'].append(dict(enabled=True,**decision['old_active_program']))
    require(encoded(visible).decode() == tx['after'], 'recovery_exact_partial_CAS_formula')
    row = plan['epochs'][0]
    if policy is not None:
        require(policy['epoch'] == 1 and all(policy[k] == row[k] for k in row) and
                policy['delegation'] == scope_ref and policy['predecessor'] == RECOVERY_OLD_POLICY,
                'recovery_new_BNB_local_epoch_one')
    require(row['epoch'] == 1 and len(row['catalog']) == 1 and
            obj(root,row['catalog'][0]['program'])['trials'][0]['research_identity'] ==
            obj(root,prior['catalog'][0]['program'])['trials'][0]['research_identity'],
            'recovery_same_first_computation')
    trial = program['trials'][0]
    task_ref = {'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']}
    require(not Path(task_ref['path']).is_absolute(), 'recovery_relative_task_ref')
    task_id = obj(root,task_ref)['task_id']
    require(task_id == 'ft9-first-real-research-20261018-r1-owned-v2-bnb-001',
            'recovery_fixed_BNB_task')
    return dict(decision_ref=decision_ref,decision=decision,old_plan=old_plan,
                old_revoke=revoke_record,task_id=task_id,new_scope=scope_ref)


def expired_unmaterialized_authority(root, scope_ref, scope, prior, pointer, registry, policy=None):
    """New reviewed authority for one fixed registered, revoked, unmaterialized h1.

    This is a disposition, never economic consumption or a reservation refund.
    The new signed Scope/profile is required; no old Scope or deadline is edited.
    """
    require(prior.get('delegation') != scope_ref and scope.get('schema_version') == RUN_ISSUER_SCHEMA,
            'expired_recovery_new_RUN_scope_only')
    plan = epoch_plan(root,scope)
    require(scope['max_epochs'] == 3 and scope['max_total_executions'] == 5 and
            type(scope['revocation_generation']) is int and scope['revocation_generation'] > 9,
            'expired_recovery_explicit_cumulative_five')
    refs = [r for row in plan['epochs'] for item in row['catalog'] for r in item['dependencies']
            if r.get('path') in {RECOVERY_DECISION,EXPIRED_RECOVERY_DECISION}]
    require(len(refs) == 1 and refs[0].get('path') == EXPIRED_RECOVERY_DECISION and
            refs[0] in plan['epochs'][0]['catalog'][0]['dependencies'],
            'expired_recovery_unique_reviewed_dependency')
    decision_ref=refs[0]; decision=obj(root,decision_ref)
    fields={'schema_version','mission','batch','owner_source','Main_scope_ref','initial_budget_ref',
        'decided_by','decided_at','old_grant','old_policy','old_delegation','old_registration_intent',
        'old_revocation','new_profile','new_generation','limits','absence_cut','disposition',
        'original_T_run_and_deadlines_unchanged','old_unknown_not_refunded','old_failed_tasks_not_retried'}
    require(set(decision) == fields and decision['schema_version'] == 'Main_expired_unmaterialized_recovery_v2'
            and decision['mission'] == MISSION and decision['batch'] == BATCH
            and decision['owner_source'] == scope['owner_source'] and decision['decided_by'] == 'Main'
            and all(decision[k] is True for k in ('original_T_run_and_deadlines_unchanged',
                'old_unknown_not_refunded','old_failed_tasks_not_retried')),
            'expired_recovery_finite_Main_decision')
    limits=decision['limits']
    require(type(limits) is dict and set(limits) == set(EXPIRED_RECOVERY_LIMITS)|{'epoch_window_seconds'}
            and encoded({k:limits[k] for k in EXPIRED_RECOVERY_LIMITS}) == encoded(EXPIRED_RECOVERY_LIMITS)
            and type(limits['epoch_window_seconds']) is int and 900 <= limits['epoch_window_seconds'] <= 28800
            and decision['disposition'] == EXPIRED_DISPOSITION and
            encoded(decision['disposition']) == encoded(EXPIRED_DISPOSITION)
            and decision['absence_cut'] == RECOVERY_CUT_SPEC,
            'expired_recovery_exact_Main_bounds')
    require(decision['Main_scope_ref'] == {'path':'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json',
        'sha256':'2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'} and
        decision['initial_budget_ref'] == {'path':'MAIN_OWNED_V2_FIRST_COST_BUDGET_AND_INITIAL_CAPTURE_R1.json',
        'sha256':'e01d4a0bf763d6e3070099281f7275a531ccdb2baa9d42abdf857eba2cf2eee1'},
        'expired_recovery_original_Main_refs')
    ref(root,decision['Main_scope_ref']); ref(root,decision['initial_budget_ref'])
    require(decision['new_profile'] == scope['consumer_load_profile'] and
            type(decision['new_generation']) is int and decision['new_generation'] == scope['revocation_generation']
            and timestamp(decision['decided_at']) <= timestamp(plan['epochs'][0]['not_before']),
            'expired_recovery_reviewed_successor')
    require(decision['old_grant'] == EXPIRED_OLD_GRANT and decision['old_policy'] == EXPIRED_OLD_POLICY
            and decision['old_delegation'] == EXPIRED_OLD_DELEGATION == prior['delegation']
            and decision['old_registration_intent'] == EXPIRED_OLD_INTENT
            and decision['old_revocation'] == EXPIRED_OLD_REVOCATION
            and sha(encoded(prior)) == EXPIRED_OLD_POLICY['sha256'] and
            prior['epoch'] == 1 and prior['revocation_generation'] == 9,
            'expired_recovery_fixed_h1_refs')
    old_grant,old_scope=signed_grant(root,EXPIRED_OLD_GRANT,live=False)
    require(old_grant['policy'] == prior and old_scope['revocation_generation'] == 9
            and old_scope['consumer_load_profile']['sha256'] ==
            '26857ca8c76f385ee65e0504a6b7baeada69ed0ba4ccdc804a6c527f50c52e69',
            'expired_recovery_original_h_scope')
    require(scope['consumer_owners']['main'] == old_scope['consumer_owners']['main'] ==
            {'path':'06_services/cloud-hub-api/main.py',
             'sha256':'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'} and
            scope['source_pins']['v8_canonical_kernel.py'] == old_scope['source_pins']['v8_canonical_kernel.py'] ==
            '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97',
            'expired_recovery_original_acceptance_pairing')
    def same_limits(old,new):
        return set(old) == set(new) and all(old[k] == new[k] for k in old if k != 'max_epoch_seconds')
    require(same_limits(old_scope['limits'],scope['limits']) and
            scope['limits']['max_epoch_seconds'] == limits['epoch_window_seconds'] and
            (timestamp(scope['expires_at'])-timestamp(scope['not_before'])).total_seconds() <= 86400,
            'expired_recovery_original_caps_only_allocation_window_changes')
    old_rows=epoch_plan(root,old_scope)['epochs']
    require(len(old_rows) == len(plan['epochs']) == 3,'expired_recovery_three_serial_epochs')
    for index,(old_row,new_row) in enumerate(zip(old_rows,plan['epochs'])):
        require(len(old_row['catalog']) == len(new_row['catalog']) == 1 and
                same_limits(old_row['limits'],new_row['limits']) and
                new_row['limits']['max_epoch_seconds'] == limits['epoch_window_seconds'] and
                (timestamp(new_row['expires_at'])-timestamp(new_row['not_before'])).total_seconds() ==
                limits['epoch_window_seconds'],'expired_recovery_three_original_leaf_limits')
        old_item,new_item=old_row['catalog'][0],new_row['catalog'][0]
        old_program,new_program=obj(root,old_item['program']),obj(root,new_item['program'])
        require({k:v['sha256'] for k,v in old_item['execution_inputs'].items()} ==
                {k:v['sha256'] for k,v in new_item['execution_inputs'].items()} and
                encoded(old_program['cost_model']) == encoded(new_program['cost_model']) and
                encoded(old_program['budget']) == encoded(new_program['budget']) and
                encoded(old_program['trials'][0]['research_identity']) == encoded(new_program['trials'][0]['research_identity']),
                'expired_recovery_same_three_economic_computations')
        for program in (old_program,new_program):
            trial=program['trials'][0]
            require(obj(root,{'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']})['task_id'] ==
                    RECOVERY_TASK_IDS[index],'expired_recovery_same_three_task_ids')
    old_plan=verify_policy(root,prior,registry,live=False)
    require(old_plan['grant'] == EXPIRED_OLD_GRANT and old_plan['total_reserved_executions'] == 2
            and old_plan['receipt']['reserved_executions'] == 1 and
            old_plan['receipt']['reserved_worker_seconds'] == 300 and
            old_plan['receipt']['actual_worker_seconds'] is None and
            obj(root,EXPIRED_OLD_INTENT,16777216) == old_plan,
            'expired_recovery_two_reservations_retained')
    revoke_record=obj(root,EXPIRED_OLD_REVOCATION,16777216)
    unsigned={k:v for k,v in revoke_record.items() if k != 'signature'}
    expected=hmac.new(key(root),DOMAIN+encoded(unsigned),hashlib.sha256).hexdigest()
    require(type(revoke_record.get('signature')) is str and
            hmac.compare_digest(revoke_record['signature'],expected) and
            set(unsigned) == {'schema_version','grant','delegation','registry_before','registry_after','at_utc','no_refund'}
            and revoke_record['schema_version'] == 'hermes_deterministic_revoke_v1' and
            revoke_record['grant'] == EXPIRED_OLD_GRANT and revoke_record['delegation'] == EXPIRED_OLD_DELEGATION
            and revoke_record['no_refund'] is True,'expired_recovery_original_revoke_HMAC')
    before=decode(revoke_record['registry_before']);after=copy.deepcopy(before)
    require(before['development_supply'] == decode(old_plan['registry_after'])['development_supply'],
            'expired_recovery_revoke_original_preimage')
    after['development_supply']['enabled']=False
    after['development_supply']['revocation_path']=EXPIRED_OLD_REVOCATION['path']
    require(encoded(after).decode() == revoke_record['registry_after'] and
            encoded(registry) == encoded(after) and pointer == after['development_supply'] and
            timestamp(prior['expires_at']) <= timestamp(revoke_record['at_utc']) <= timestamp(decision['decided_at']),
            'expired_recovery_exact_disabled_expired_preimage')
    folder=policy_dir(prior)/'requests/001'
    require(all(not physical(root,folder/name).exists() for name in
                ('publication-intent.json','active-program.json','prepublication-validation.json','publication.json')),
            'expired_recovery_no_materialization_files')
    row=plan['epochs'][0]
    if policy is not None:
        require(policy['epoch'] == 1 and all(policy[k] == row[k] for k in row) and
                policy['delegation'] == scope_ref and policy['predecessor'] == EXPIRED_OLD_POLICY,
                'expired_recovery_new_BNB_local_epoch_one')
    return dict(decision_ref=decision_ref,decision=decision,old_plan=old_plan,old_revoke=revoke_record,
        task_id=RECOVERY_TASK_IDS[0],new_scope=scope_ref,old_grant_ref=EXPIRED_OLD_GRANT,
        old_policy_ref=EXPIRED_OLD_POLICY,disposition=copy.deepcopy(EXPIRED_DISPOSITION))


def recovery_unmaterialized_cut(root, recovery, policy):
    """First-bridge cut under original project SH and bounded SQLite snapshots.

    Only the original append-only Kernel/API protocol is proved. The result
    writer atomically pairs TASKS; evidence has its own outbox ledger. No result
    file scan, legacy result refund or privileged historical SQL claim is made.
    """
    import fcntl
    import sqlite3
    import stat
    import time
    from qf_typed_migration_r2 import loaded
    import qf_current_reader_binding_r8_r2 as binding
    loaded.module(binding)
    reader = binding.load()
    task_id = recovery['task_id']; directory = physical(root,'14_ledgers')
    lock_path = physical(root,'14_ledgers/v8_canonical_core.project.lock')
    database = physical(root,'14_ledgers/v8_canonical_core.sqlite3')
    def metadata():
        values = {}
        for suffix in ('','-wal','-shm','-journal'):
            path = Path(str(database)+suffix)
            if not path.exists():
                values[suffix or 'database'] = None
                continue
            st = path.lstat()
            require(stat.S_ISREG(st.st_mode) and path.resolve() == path,
                    'recovery_physical_SQLite_file')
            require(suffix != '-journal' or st.st_size == 0, 'recovery_hot_journal_unknown')
            values[suffix or 'database'] = [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns]
        require(values['database'] is not None, 'recovery_database_missing')
        return values
    observed = [metadata()]
    database_id = observed[0]['database'][:2]
    count = 0; total = 0; vm_steps = 0; sql_seconds = 0.0
    tasks = {}; generation = None
    with lock_path.open('rb') as held:
        fcntl.flock(held.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
        lock_identity = (os.fstat(held.fileno()).st_dev,os.fstat(held.fileno()).st_ino)
        require(lock_identity == (lock_path.stat().st_dev,lock_path.stat().st_ino),
                'recovery_physical_project_lock')
        seconds = reader.MAX_LEDGER_SCAN_SECONDS
        require(type(seconds) is float and seconds == 2.0, 'recovery_original_reader_limit')
        try:
            reader.MAX_LEDGER_SCAN_SECONDS = 10.0
            states = {}; sizes = {}
            proof = reader.fold_current_stream(directory/'tasks.jsonl',states,sizes,
                quarantine_evidence=True,commitment_fields=True)
            require(proof['complete_eof'] is True and not set(RECOVERY_TASK_IDS)&set(states),
                    'recovery_old_task_or_result_in_ledger')
        finally:
            reader.MAX_LEDGER_SCAN_SECONDS = seconds
        binding.qualification(reader)
        db = sqlite3.connect(database.as_uri()+'?mode=ro',uri=True,timeout=0.05,isolation_level=None)
        deadline = time.monotonic()+5.0
        def progress():
            nonlocal vm_steps
            vm_steps += 1000
            return int(vm_steps > 50000000 or time.monotonic() > deadline)
        def snapshot(after):
            nonlocal generation,count,total
            db.execute('BEGIN')
            current = dict(db.execute('SELECT key,value FROM kernel_meta WHERE key IN (?,?)',
                                     ('writer_epoch','schema_version')))
            require(set(current) == {'writer_epoch','schema_version'} and
                    type(current['writer_epoch']) is str and bool(current['writer_epoch']) and
                    current['schema_version'] == 'v8.0.1', 'recovery_original_kernel_generation')
            require(generation is None or current == generation, 'recovery_kernel_generation_changed')
            generation = current
            head = db.execute('SELECT COALESCE(MAX(commit_seq),0) FROM commits').fetchone()[0]
            require(type(head) is int and head >= after, 'recovery_canonical_head')
            # Existing UNIQUE(commit_seq,ordinal) supplies an ordered bounded
            # cursor; no new index, JSON predicate or results payload scan.
            cursor = db.execute('SELECT ledger_path,payload_json,projected_at FROM outbox '
                'INDEXED BY sqlite_autoindex_outbox_2 WHERE commit_seq>? AND commit_seq<=? '
                'AND ledger_path IN (?,?) ORDER BY commit_seq,ordinal LIMIT 1000001',
                (after,head,str(directory/'tasks.jsonl'),str(directory/'evidence_index.jsonl')))
            for ledger,raw,projected_at in cursor:
                length = len(raw.encode()); count += 1; total += length
                require(count <= 1000000 and total <= 134217728 and length <= 1048576,
                        'recovery_canonical_history_bound')
                value = decode(raw)
                require(type(value) is dict and value.get('task_id') not in RECOVERY_TASK_IDS and
                        projected_at is not None, 'recovery_old_task_result_evidence_or_pending')
                if ledger == str(directory/'tasks.jsonl') and value.get('task_id'):
                    tasks[value['task_id']] = value
            for selected in RECOVERY_TASK_IDS:
                prefix = 'task_result:local-01:' + selected + ':'
                hit = db.execute('SELECT command_id FROM commands INDEXED BY sqlite_autoindex_commands_1 '
                    'WHERE command_id>=? AND command_id<? LIMIT 1',(prefix,prefix[:-1]+';')).fetchone()
                require(hit is None, 'recovery_exact_accepted_result_command')
            db.execute('COMMIT')
            return head
        try:
            db.set_progress_handler(progress,1000)
            db.execute('PRAGMA query_only=ON');db.execute('PRAGMA mmap_size=0')
            db.execute('PRAGMA cache_size=-4096')
            began = time.monotonic()
            first_head = snapshot(0)
            sql_seconds += time.monotonic()-began
            observed.append(metadata())
            # Original resource reader retains its canonical pending checks,
            # complete EOFs and fresh node custody; no cached resource result.
            node = runtime_resources(root,policy,tasks=tasks)
            require(node.get('current_task') in (None,'') and node.get('current_claim_id') in (None,'') and
                    type(node.get('runtime_instance_id')) is str and node.get('canonical_authoritative') is True,
                    'recovery_current_idle_custody')
            # A legal writer can COMMIT pending outbox under project SH. Fresh
            # second SQL snapshot checks only the PK-bounded delta, not history.
            deadline = time.monotonic()+max(0.0,5.0-sql_seconds)
            began = time.monotonic()
            head = snapshot(first_head)
            sql_seconds += time.monotonic()-began
            require(sql_seconds <= 5.0 and vm_steps <= 50000000,
                    'recovery_SQLite_time_or_VM_bound')
        finally:
            db.close()
        observed.append(metadata())
        st = (directory/'tasks.jsonl').stat()
        require(proof['ledger_identity'] == [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns],
                'recovery_final_ledger_changed')
        _,_,_,current = reader.quarantine_source(directory/'tasks.jsonl')
        require(current == proof['quarantine_source'], 'recovery_quarantine_changed')
        require(all(item['database'][:2] == database_id for item in observed) and
                lock_identity == (lock_path.stat().st_dev,lock_path.stat().st_ino),
                'recovery_final_canonical_or_lock_changed')
        binding.qualification(reader)
    return dict(at_utc=datetime.now(timezone.utc).isoformat(),task_id=task_id,
        canonical_commit_watermark=head,canonical_first_watermark=first_head,
        canonical_rows=count,canonical_bytes=total,SQLite_VM_steps=vm_steps,SQLite_seconds=sql_seconds,
        kernel_generation=generation,database_identity=database_id,SQLite_file_observations=observed,
        ledgers=[dict(name='tasks.jsonl',proof=proof)],node_sha256=digest(node),
        generation=node['runtime_instance_id'],node_timestamp=node['timestamp'],
        fixed_task_ids=list(RECOVERY_TASK_IDS),
        accepted_result_scope='f065_atomic_task_lifecycle_and_exact_local01_command_prefix',
        accepted_evidence_scope='original_canonical_evidence_index_history_and_final_delta',
        actual_worker_seconds=None,no_refund=True)


def recovery_proof(root, recovery, policy, *, create=False, fresh=False, grant=None):
    """Freeze once with original HMAC; history verifies this cut, never live absence."""
    if recovery.get('published_k_v1') is True:
        return published_k_recovery_proof(root,recovery,policy,create=create,fresh=fresh,grant=grant)
    from research_development_supply import frozen
    path = physical(root,policy_dir(policy)/'recovery-unmaterialized-cut.json')
    created = False
    expected = dict(schema_version='hermes_deterministic_unmaterialized_recovery_cut_v1',
        recovery_decision=recovery['decision_ref'],old_grant=recovery.get('old_grant_ref',RECOVERY_OLD_GRANT),
        old_policy=recovery.get('old_policy_ref',RECOVERY_OLD_POLICY),new_delegation=recovery['new_scope'],
        new_policy_sha256=digest(policy),registry_before_sha256=policy['registry_before_sha256'],
        old_registration_intent=recovery['decision']['old_registration_intent'],
        old_revocation=recovery['decision']['old_revocation'],
        old_publication_intent=recovery['decision'].get('old_publication_intent'),
        old_active_program=recovery['decision'].get('old_active_program'))
    if 'disposition' in recovery:
        require(recovery['disposition'] == EXPIRED_DISPOSITION,'expired_recovery_disposition')
        expected.update(schema_version='hermes_deterministic_expired_unmaterialized_disposition_v2',
                        disposition=copy.deepcopy(EXPIRED_DISPOSITION))
    if not path.exists():
        require(create, 'recovery_frozen_cut_missing')
        value = dict(expected,cut=recovery_unmaterialized_cut(root,recovery,policy))
        value['signature'] = hmac.new(key(root),DOMAIN+encoded(value),hashlib.sha256).hexdigest()
        frozen(path,encoded(value))
        created = True
    value = decode(raw_file(path,16777216))
    unsigned = {k:v for k,v in value.items() if k != 'signature'}
    signature = hmac.new(key(root),DOMAIN+encoded(unsigned),hashlib.sha256).hexdigest()
    require(set(value) == set(expected)|{'cut','signature'} and
            type(value['signature']) is str and hmac.compare_digest(value['signature'],signature) and
            all(value[k] == v for k,v in expected.items()), 'recovery_frozen_cut_identity_or_HMAC')
    cut = value['cut']
    require(type(cut) is dict and cut.get('task_id') == recovery['task_id'] and
            cut.get('actual_worker_seconds') is None and cut.get('no_refund') is True and
            cut.get('fixed_task_ids') == list(RECOVERY_TASK_IDS) and
            cut.get('accepted_result_scope') == 'f065_atomic_task_lifecycle_and_exact_local01_command_prefix' and
            cut.get('accepted_evidence_scope') == 'original_canonical_evidence_index_history_and_final_delta' and
            timestamp(recovery['decision']['decided_at']) <= timestamp(cut['at_utc']) and
            timestamp(recovery['old_revoke']['at_utc']) <= timestamp(cut['at_utc']) <= timestamp(policy['not_before']),
            'recovery_frozen_cut_time')
    if grant is not None:
        require(timestamp(cut['at_utc']) <= timestamp(grant['issued_at']), 'recovery_cut_before_issuance')
    if fresh and not created:
        recovery_unmaterialized_cut(root,recovery,policy)
    return value


def advance_epoch(root):
    """One finite original issuer invocation; no scheduler or paid gate.

    Preparation signs once within the original future-start limit. A later call
    registers that exact signed grant during its window. An already committed
    Registry CAS first recovers its original receipt, never creates a successor
    from incomplete publication. All v2 transitions share the predecessor gate.
    """
    from research_development_supply import frozen
    root = Path(root)
    scope_ref, scope = delegation(root)
    issuer_process(root, scope)
    require(scope.get('schema_version') in {EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA}, 'epoch_plan_authority_required')
    plan = epoch_plan(root, scope)
    before = raw_file(physical(root, REGISTRY), 16777216)
    registry = decode(before); pointer = registry.get('development_supply') or {}
    predecessor = {k:pointer[k] for k in ('path','sha256')}
    prior = obj(root, predecessor)
    if prior.get('schema_version') == SCHEMA:
        if prior.get('delegation') != scope_ref:
            recovery_authority(root,scope_ref,scope,prior,pointer,registry)
            number = 1
        else:
            require(prior.get('delegation') == scope_ref and pointer.get('enabled') is True,
                    'epoch_plan_predecessor_authority')
            # CAS may have committed before original publication. Recover only that
            # same signed grant; register enforces exact immutable intent/readback.
            if not physical(root, policy_dir(prior)/'publication.json').exists():
                recovered = register(root, pointer['grant'])
                return {'status':'FINITE_EPOCH_REGISTRATION_RECOVERED','epoch':prior['epoch'],
                        'registration':recovered,'new_grant':False,'task_write':False}
            epoch_predecessor(root,scope_ref,scope,prior,pointer,registry)
            number = prior['epoch'] + 1
    else:
        require(timestamp(prior['expires_at']) <= datetime.now(timezone.utc),
                'legacy_predecessor_not_expired')
        number = 1
    if number > len(plan['epochs']):
        return {'status':'FINITE_EPOCH_PLAN_EXHAUSTED','new_grant':False,'task_write':False}
    row = copy.deepcopy(plan['epochs'][number-1])
    require(datetime.now(timezone.utc) < timestamp(row['expires_at']), 'epoch_plan_window_expired')
    policy = dict(row, schema_version=SCHEMA, enabled=True, mission=MISSION, batch=BATCH,
                  delegation=scope_ref, revocation_generation=scope['revocation_generation'],
                  boundaries=copy.deepcopy(ZERO), predecessor=predecessor,
                  registry_before_sha256=sha(before))
    catalog_scope(root,scope,policy);validate_catalog(root,policy);runtime_resources(root,policy)
    path = physical(root,policy_dir(policy)/'epoch-policy-input.json')
    issued = physical(root,policy_dir(policy)/'issued-grant.json')
    created = False
    if issued.exists():
        grant_ref = reference(root,issued)
        value,_ = signed_grant(root,grant_ref,live=False)
        require(value['policy'] == policy and value['issuer_delegation'] == scope_ref,
                'epoch_plan_prepared_grant_changed')
    else:
        delegation(root);issuer_process(root,scope)
        require(raw_file(physical(root,REGISTRY),16777216) == before, 'epoch_plan_registry_changed')
        now = datetime.now(timezone.utc)
        require(now <= timestamp(row['not_before']) <= now+timedelta(seconds=300),
                'epoch_plan_start_not_ready')
        frozen(path,encoded(policy))
        grant_ref = issue(root,reference(root,path));created = True
    if datetime.now(timezone.utc) < timestamp(row['not_before']):
        return {'status':'FINITE_EPOCH_ISSUED_WAITING_START','epoch':number,'grant':grant_ref,
                'new_grant':created,'registered':False,'task_write':False,'provider_calls':0}
    receipt = register(root,grant_ref)
    return {'status':'FINITE_EPOCH_REGISTERED','epoch':number,'grant':grant_ref,
            'new_grant':created,'registration':receipt,'task_write':False,'provider_calls':0}


def issuer_process(root, scope):
    # These are local process facts, never actor/uid values supplied to the CLI.
    require(os.geteuid() == scope['issuer_uid'], 'issuer_process_uid')
    require(Path(sys.argv[0]).resolve() == physical(root, scope['issuer_entry']['path'])
            and Path(sys.executable).resolve() == physical(root, scope['issuer_python']['path']),
            'issuer_process_identity')


def validate_limits(value):
    require(type(value) is dict and set(value) == {'max_executions', 'max_task_seconds',
            'max_concurrent_executions', 'max_project_bytes_per_business_day',
            'max_output_bytes_per_execution', 'temporary_peak_bytes', 'ram_peak_bytes',
            'max_epoch_seconds', 'max_lease_seconds'}, 'resource_limits_fields')
    require(all(type(v) is int and v >= 0 for v in value.values()), 'integer_resources')
    require(1 <= value['max_executions'] <= 8 and 60 <= value['max_task_seconds'] <= 1800
            and value['max_concurrent_executions'] == 1
            and 1 <= value['max_project_bytes_per_business_day'] <= 2000000000
            and 1 <= value['max_output_bytes_per_execution'] <= value['max_project_bytes_per_business_day']
            and value['temporary_peak_bytes'] > 0 and value['ram_peak_bytes'] > 0
            and 60 <= value['max_epoch_seconds'] <= 86400
            and 1 <= value['max_lease_seconds'] <= 300, 'bounded_resources')
    return value


def policy_dir(policy):
    name = policy.get('policy_id', '')
    require(type(name) is str and re.fullmatch(PREFIX + r'[A-Za-z0-9][A-Za-z0-9_.-]{0,40}', name),
            'new_policy_identity')
    return Path('11_packages/research_supply') / name


def validate_policy(policy, now):
    require(policy.get('schema_version') == SCHEMA and policy.get('enabled') is True
            and policy.get('mission') == MISSION and policy.get('batch') == BATCH
            and policy.get('boundaries') == ZERO, 'typed_zero_model_scope')
    policy_dir(policy)
    require(set(policy) == {'schema_version', 'enabled', 'mission', 'batch', 'policy_id',
            'grant_id', 'resource_id', 'epoch', 'delegation', 'revocation_generation', 'not_before',
            'expires_at', 'boundaries', 'limits', 'catalog', 'predecessor', 'registry_before_sha256'},
            'policy_fields')
    require(all(type(policy[k]) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{1,80}', policy[k])
                for k in ('grant_id', 'resource_id')) and type(policy['epoch']) is int
            and policy['epoch'] >= 1, 'epoch_identity')
    validate_limits(policy['limits'])
    require(timestamp(policy['not_before']) <= now < timestamp(policy['expires_at']), 'grant_expiry')
    require(0 < (timestamp(policy['expires_at']) - timestamp(policy['not_before'])).total_seconds()
            <= policy['limits']['max_epoch_seconds'], 'epoch_window_bound')
    require(type(policy['catalog']) is list and 1 <= len(policy['catalog']) <= 12
            and len(policy['catalog']) == policy['limits']['max_executions'], 'catalog_execution_cap')
    return policy


def latest_tasks(root):
    # Original canonical projection, read-only. Unknown/active rows remain spent.
    import sqlite3
    path = physical(root, '14_ledgers/v8_canonical_core.sqlite3')
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)
    try:
        rows = db.execute("SELECT payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq, ordinal LIMIT 1000001",
                          (str(root / '14_ledgers/tasks.jsonl'),)).fetchall()
        require(len(rows) <= 1000000, 'canonical_task_bound')
        result = {}
        for row in rows:
            value = decode(row[0])
            if value.get('task_id'):
                result[value['task_id']] = value
        return result
    finally:
        db.close()


def business_day(now):
    return (now.astimezone(timezone(timedelta(hours=8))) - timedelta(hours=6)).date().isoformat()


def finite_namespace_binding(root, policy):
    # Only an already authenticated catalog can select the new finite branch.
    # Missing D_finite_namespace keeps the exact original v5 reader.
    from qf_typed_migration_r2 import loaded
    import qf_owned_leaf_resource_v2 as owned
    loaded.module(owned)
    selected = owned.resolve(root, policy, sys.modules[__name__])
    if selected is not None:
        return selected
    import qf_finite_namespace_issuer_r19 as namespace
    loaded.module(namespace)
    return namespace.resolve(root, policy, sys.modules[__name__])


def runtime_resources(root, policy, tasks=None, current_task=None):
    values = decode(raw_file(physical(root, '14_ledgers/latest_node_state.json'), 16777216))
    node = values.get('workers', values).get('local-01') or {}
    return fresh_resource(root, policy['limits'], 'local-01', node.get('runtime_instance_id'),
                          datetime.now(timezone.utc), latest_tasks(root) if tasks is None else tasks,
                          current_task=current_task, namespace_binding=finite_namespace_binding(root, policy))


def fresh_resource(root, limits, node, generation, now, tasks, *, current_task=None, retained_reply_token=None, namespace_binding=None):
    # Original resource reader/claim locks and old v5 validation are unchanged.
    from qf_current_eligible_issuer_r8 import read_resources
    return read_resources(root, limits, node, generation, now, tasks,
                          current_task=current_task, retained_reply_token=retained_reply_token,
                          namespace_binding=namespace_binding)



def validate_catalog(root, policy):
    import research_program_controller as controller
    names, tasks, semantics = set(), set(), set()
    for item in policy['catalog']:
        require(set(item) == {'family', 'program', 'dependencies', 'execution_inputs'} and type(item['family']) is str
                and item['family'] in {'trend', 'reversion', 'breakout'}, 'typed_template_family')
        program = obj(root, item['program'])
        controller.validate_program_contract(program)
        require(program.get('enabled') is False and program.get('registered') is False
                and program.get('execution_task_type', 'freqtrade_min_backtest') == 'freqtrade_min_backtest'
                and program.get('transport_retry_policy') is None
                and program['budget']['max_executions'] == 1 and len(program['trials']) == 1
                and program['budget']['max_task_seconds'] <= policy['limits']['max_task_seconds']
                and timestamp(program['expires_at']) == timestamp(policy['expires_at']), 'finite_program_template')
        require(type(item['dependencies']) is list and 1 <= len(item['dependencies']) <= 64,
                'program_dependency_closure')
        deps = {r['path']: r['sha256'] for r in item['dependencies']}
        require(len(deps) == len(item['dependencies']), 'duplicate_dependency')
        for r in item['dependencies']:
            ref(root, r, 16777216)
        execution = item['execution_inputs']
        require(type(execution) is dict and set(execution) == {'template','strategy','data','engine','cost'},
                'execution_input_closure')
        for r in execution.values():
            require(deps.get(r['path']) == r['sha256'], 'execution_input_dependency_pin')
            ref(root,r,16777216)
        template = obj(root,execution['template'])
        require(template.get('schema_version') == 'deterministic_research_template_v1'
                and template.get('family') == item['family']
                and template.get('model_generated_slots') is False, 'deterministic_template_identity')
        require(obj(root,execution['cost']) == program['cost_model'], 'execution_cost_identity')
        trial = program['trials'][0]
        task_ref = {'path': trial['task_payload_path'], 'sha256': trial['task_payload_sha256']}
        if Path(task_ref['path']).is_absolute():
            task_ref['path'] = str(Path(task_ref['path']).relative_to(root))
        require(deps.get(task_ref['path']) == task_ref['sha256'], 'task_dependency_pin')
        task = obj(root, task_ref)
        require(task['task_type'] == 'freqtrade_min_backtest' and task['target_node'] == 'local-01'
                and task['params'].get('research_only') is True
                and task['params'].get('live_forbidden') is True
                and task['params'].get('dry_run_forbidden') is True
                and task['params'].get('require_trade_cashflows') is True
                and not ({'research_model_proposal', 'provider', 'model', 'tools'} & set(task['params'])),
                'template_no_model_or_live')
        require(task['params'].get('deterministic_execution_inputs') == execution,
                'task_execution_inputs')
        contract_ref = {'path':trial['strategy_contract_path'],'sha256':trial['strategy_contract_sha256']}
        if Path(contract_ref['path']).is_absolute():
            contract_ref['path'] = str(Path(contract_ref['path']).relative_to(root))
        require(deps.get(contract_ref['path']) == contract_ref['sha256'], 'strategy_contract_dependency')
        contract = obj(root,contract_ref)
        artifact = PurePosixPath(contract_ref['path']).parent / contract['artifact_file']
        require(execution['strategy']['path'] == str(artifact)
                and task['params'].get('strategy_file_sha256') == execution['strategy']['sha256'],
                'strategy_input_identity')
        marker = digest(trial['research_identity'])
        require(program['program_id'] not in names and task['task_id'] not in tasks and marker not in semantics,
                'catalog_duplicate')
        names.add(program['program_id']); tasks.add(task['task_id']); semantics.add(marker)
    return tasks


def signed_grant(root, grant_ref, *, live=True):
    value = obj(root, grant_ref)
    require(set(value) == {'schema_version', 'policy', 'issued_at', 'issuer_delegation', 'signature'},
            'issued_grant_fields')
    require(value['schema_version'] == 'hermes_deterministic_finite_grant_v1', 'issued_grant_schema')
    payload = {k: v for k, v in value.items() if k != 'signature'}
    expected = hmac.new(key(root), DOMAIN + encoded(payload), hashlib.sha256).hexdigest()
    require(type(value['signature']) is str and hmac.compare_digest(value['signature'], expected),
            'issued_grant_signature')
    scope_ref, scope = delegation(root, live=live, scope_ref=value['issuer_delegation'])
    policy = value['policy']
    catalog_scope(root, scope, policy)
    require(value['issuer_delegation'] == policy['delegation'] == scope_ref
            and policy['revocation_generation'] == scope['revocation_generation']
            and policy['epoch'] <= scope['max_epochs'], 'issuer_epoch_or_revocation')
    validate_policy(policy, datetime.now(timezone.utc) if live else timestamp(policy['not_before']))
    require(timestamp(scope['not_before']) <= timestamp(value['issued_at']) <= timestamp(policy['not_before'])
            and timestamp(policy['expires_at']) <= timestamp(scope['expires_at'])
            and all(policy['limits'][k] <= scope['limits'][k] for k in policy['limits']),
            'delegated_resource_bounds')
    validate_catalog(root, policy)
    return value, scope


def spent_paths(policy):
    base = Path('11_packages/research_supply/.finite-consumed')
    return [base / (kind + '-' + sha(policy[field].encode()) + '.json')
            for kind, field in (('decision', 'grant_id'), ('resource', 'resource_id'))]


def issue(root, policy_ref):
    """Actual issuer program entry, not a caller actor field or source review."""
    from research_development_supply import lock, frozen
    root = Path(root)
    with lock(physical(root, '14_ledgers/.research_development_supply.lock')), \
            lock(physical(root, '14_ledgers/.research_program_admission.lock')):
        scope_ref, scope = delegation(root)
        issuer_process(root, scope)
        policy = obj(root, policy_ref)
        now = datetime.now(timezone.utc)
        validate_policy(policy, timestamp(policy['not_before']))
        require(now <= timestamp(policy['not_before']) <= now + timedelta(seconds=300), 'bounded_future_start')
        require(policy['delegation'] == scope_ref and policy['epoch'] <= scope['max_epochs']
                and policy['revocation_generation'] == scope['revocation_generation'], 'delegated_epoch')
        require(sha(raw_file(physical(root, REGISTRY), 16777216)) == policy['registry_before_sha256'],
                'issuer_registry_preimage')
        require(timestamp(policy['expires_at']) <= timestamp(scope['expires_at']) and
                all(policy['limits'][k] <= scope['limits'][k] for k in policy['limits']), 'issuer_resource_bounds')
        catalog_scope(root, scope, policy)
        validate_catalog(root, policy)
        runtime_resources(root, policy)
        # A finite renewed epoch is a new signed reservation, never a reset.
        registry = decode(raw_file(physical(root, REGISTRY), 16777216))
        prior = registry.get('development_supply') or {}
        require(policy['predecessor'] == {k: prior[k] for k in ('path', 'sha256')}, 'issuer_predecessor')
        prior_policy = obj(root, policy['predecessor'])
        total = policy['limits']['max_executions']
        recovery = None
        if prior_policy.get('schema_version') == SCHEMA:
            if prior_policy.get('delegation') != scope_ref:
                recovery = recovery_authority(root,scope_ref,scope,prior_policy,prior,registry,policy)
                prior_plan = recovery['old_plan']
                recovery_proof(root,recovery,policy,create=True,fresh=True)
            else:
                if scope.get('schema_version') in {EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA}:
                    epoch_predecessor(root,scope_ref,scope,prior_policy,prior,registry)
                require(policy['epoch'] == prior_policy['epoch'] + 1, 'epoch_successor')
                prior_plan = obj(root, reference(root, physical(root, policy_dir(prior_policy) / 'registration-intent.json')))
            total += prior_plan['total_reserved_executions']
            require(not any(t.get('status') not in TERMINAL and
                    (t.get('params') or {}).get('deterministic_grant', {}).get('path') == prior['path']
                    for t in latest_tasks(root).values()), 'predecessor_unknown_work')
        else:
            require(policy['epoch'] == 1 and timestamp(prior_policy['expires_at']) <= now,
                    'legacy_predecessor_not_expired')
        require(total <= scope['max_total_executions'], 'cumulative_delegation_cap')
        path = physical(root, policy_dir(policy) / 'issued-grant.json')
        if path.exists():
            prior_value = decode(raw_file(path))
            require(prior_value['policy'] == policy and prior_value['issuer_delegation'] == scope_ref,
                    'issue_replay_changed_policy')
            signed_grant(root, reference(root, path), live=False)
            return reference(root, path)
        # Recovery freezes its fresh cut after entry. Timestamp this signature
        # after that cut; ordinary same-Scope issuance retains the original now.
        issued_at = datetime.now(timezone.utc) if recovery is not None else now
        payload = {'schema_version': 'hermes_deterministic_finite_grant_v1', 'policy': policy,
                   'issued_at': issued_at.isoformat(), 'issuer_delegation': scope_ref}
        # A bounded future start is fixed before signing; registration waits for it.
        require(timestamp(policy['not_before']) >= issued_at, 'issuance_before_policy_start')
        payload['signature'] = hmac.new(key(root), DOMAIN + encoded(payload), hashlib.sha256).hexdigest()
        delegation(root); issuer_process(root, scope)
        if scope.get('schema_version') in {EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA} and prior_policy.get('schema_version') == SCHEMA:
            if recovery is None:
                epoch_predecessor(root,scope_ref,scope,prior_policy,prior,registry)
            else:
                recovery_authority(root,scope_ref,scope,prior_policy,prior,
                    decode(raw_file(physical(root,REGISTRY),16777216)),policy)
                recovery_proof(root,recovery,policy)
        require(datetime.now(timezone.utc) <= timestamp(policy['not_before']), 'issuance_before_policy_start')
        frozen(path, encoded(payload))
        signed_grant(root, reference(root, path), live=False)
        return reference(root, path)


def registration_plan(root, grant_ref, grant, scope, before, *, depth=0):
    """Reconstruct every durable field from the signed grant and exact preimage."""
    require(depth <= 128, 'registration_history_bound')
    policy = grant['policy']
    require(sha(before) == policy['registry_before_sha256'], 'registration_cas_conflict')
    prior = decode(before).get('development_supply') or {}
    require(policy['predecessor'] == {k: prior[k] for k in ('path','sha256')}, 'registered_predecessor')
    total = policy['limits']['max_executions']
    predecessor = obj(root, policy['predecessor'])
    if predecessor.get('schema_version') == SCHEMA:
        if predecessor.get('delegation') != policy['delegation']:
            recovery = recovery_authority(root,policy['delegation'],scope,predecessor,prior,decode(before),policy)
            recovery_proof(root,recovery,policy,grant=grant)
            expected_old = recovery['old_plan']
        else:
            require(policy['epoch'] == predecessor['epoch'] + 1, 'epoch_successor')
            old_plan = decode(raw_file(physical(root, policy_dir(predecessor) / 'registration-intent.json'),16777216))
            old_grant, old_scope = signed_grant(root, old_plan['grant'], live=False)
            expected_old = registration_plan(root, old_plan['grant'], old_grant, old_scope,
                                            old_plan['registry_before'].encode(), depth=depth+1)
            require(old_plan == expected_old and old_grant['policy'] == predecessor, 'predecessor_intent_identity')
        total += expected_old['total_reserved_executions']
    else:
        require(policy['epoch'] == 1 and timestamp(predecessor['expires_at']) <= timestamp(grant['issued_at']),
                'legacy_predecessor_not_expired')
    require(total <= scope['max_total_executions'], 'cumulative_delegation_cap')
    policy_ref = {'path':str(policy_dir(policy)/'policy.json'),'sha256':sha(encoded(policy))}
    after = decode(before)
    after['development_supply'] = dict(enabled=True, **policy_ref, grant=grant_ref,
        epoch=policy['epoch'], revocation_generation=policy['revocation_generation'])
    receipt = {'schema_version':SCHEMA,'status':'REGISTERED_READ_BACK_NOT_ACCEPTANCE',
        'policy':policy_ref,'grant':grant_ref,'model_calls':0,'provider_calls':0,
        'reserved_executions':policy['limits']['max_executions'],
        'reserved_worker_seconds':policy['limits']['max_executions']*policy['limits']['max_task_seconds'],
        'actual_worker_seconds':None,'acceptance':False}
    return {'schema_version':SCHEMA,'grant':grant_ref,'policy':policy,
        'registry_before':before.decode(),'registry_after':encoded(after).decode(),
        'total_reserved_executions':total,'receipt':receipt}


def register(root, grant_ref):
    from research_development_supply import lock, frozen, replace_checked
    root = Path(root)
    with lock(physical(root, '14_ledgers/.research_development_supply.lock')), \
            lock(physical(root, '14_ledgers/.research_program_admission.lock')):
        grant, scope = signed_grant(root, grant_ref, live=False)
        policy = grant['policy']; base = policy_dir(policy)
        intent = physical(root, base / 'registration-intent.json')
        receipt = physical(root, base / 'publication.json')
        policy_ref = {'path': str(base / 'policy.json'), 'sha256': sha(encoded(policy))}
        if intent.exists():
            plan = decode(raw_file(intent, 16777216))
            require(plan == registration_plan(root,grant_ref,grant,scope,plan['registry_before'].encode()),
                    'registration_replay_conflict')
            if receipt.exists():
                require(decode(raw_file(receipt)) == plan['receipt'], 'registration_receipt_drift')
                for p in spent_paths(policy):
                    require(decode(raw_file(physical(root, p))) == {'grant': grant_ref, 'intent_sha256': sha(encoded(plan))},
                            'spent_identity')
                return dict(plan['receipt'], replay=True, registry_mutated=False)
        else:
            signed_grant(root, grant_ref)
            runtime_resources(root, policy)
            before = raw_file(physical(root, REGISTRY), 16777216)
            require(sha(before) == policy['registry_before_sha256'], 'registration_cas_conflict')
            require(all(not physical(root,p).exists() for p in spent_paths(policy)), 'decision_or_resource_spent')
            plan = registration_plan(root,grant_ref,grant,scope,before)
            if scope.get('schema_version') in {EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA}:
                pointer = decode(before)['development_supply']; prior = obj(root,policy['predecessor'])
                if prior.get('schema_version') == SCHEMA:
                    if prior.get('delegation') != policy['delegation']:
                        recovery = recovery_authority(root,policy['delegation'],scope,prior,pointer,decode(before),policy)
                        recovery_proof(root,recovery,policy,grant=grant)
                    else:
                        epoch_predecessor(root,policy['delegation'],scope,prior,pointer,decode(before))
            frozen(intent, encoded(plan))
        before, after = plan['registry_before'].encode(), plan['registry_after'].encode()
        current = raw_file(physical(root, REGISTRY), 16777216)
        require(current in (before, after), 'registration_foreign_registry')
        for p in spent_paths(policy):
            frozen(physical(root, p), encoded({'grant': grant_ref, 'intent_sha256': sha(encoded(plan))}))
        frozen(physical(root, base / 'policy.json'), encoded(policy))
        if current == before:
            signed_grant(root, grant_ref)
            runtime_resources(root,policy)
            if scope.get('schema_version') in {EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA}:
                pointer = decode(before)['development_supply']; prior = obj(root,policy['predecessor'])
                if prior.get('schema_version') == SCHEMA:
                    if prior.get('delegation') != policy['delegation']:
                        recovery = recovery_authority(root,policy['delegation'],scope,prior,pointer,decode(before),policy)
                        recovery_proof(root,recovery,policy,grant=grant)
                    else:
                        epoch_predecessor(root,policy['delegation'],scope,prior,pointer,decode(before))
                if prior.get('schema_version') == SCHEMA and prior.get('delegation') != policy['delegation']:
                    recovery_proof(root,recovery,policy,fresh=True,grant=grant)
                delegation(root)
            validate_policy(policy,datetime.now(timezone.utc))
            replace_checked(physical(root, REGISTRY), before, after)
        require(raw_file(physical(root, REGISTRY), 16777216) == after, 'registration_readback')
        frozen(receipt, encoded(plan['receipt']))
        return plan['receipt']


def verify_policy(root, policy, registry, *, live=True):
    base = policy_dir(policy)
    plan = decode(raw_file(physical(root, base / 'registration-intent.json'), 16777216))
    require(plan['policy'] == policy, 'registered_policy_identity')
    grant, scope = signed_grant(root, plan['grant'], live=live)
    require(plan == registration_plan(root,plan['grant'],grant,scope,plan['registry_before'].encode()),
            'registered_intent_identity')
    require(grant['policy'] == policy, 'grant_policy_identity')
    require(decode(raw_file(physical(root, base / 'publication.json'))) == plan['receipt'],
            'registration_receipt')
    for p in spent_paths(policy):
        require(decode(raw_file(physical(root, p))) == {'grant': plan['grant'], 'intent_sha256': sha(encoded(plan))},
                'spent_identity')
    if live:
        require(registry.get('development_supply') == decode(plan['registry_after'])['development_supply'],
                'grant_revoked_or_replaced')
    return plan


def admission(root, task, *, now=None, states=None, generation=None, node=None, retained_reply_token=None):
    """Called at admission, final claim, reply replay and lease renewal."""
    params = task.get('params') or {}
    binding = params.get('deterministic_grant')
    registry = _PROSPECTIVE_REGISTRY.get() or decode(raw_file(physical(root, REGISTRY), 16777216))
    refs = [r for r in registry.get('programs', []) if r.get('enabled')]
    named = params.get('research_program_id')
    if binding is None:
        if named and len(refs) == 1:
            current = obj(root, {k: refs[0][k] for k in ('path', 'sha256')})
            require(not (current.get('program_id') == named and 'deterministic_grant' in current),
                    'task_grant_removed')
        return None
    policy = obj(root, binding)
    verify_policy(root, policy, registry)
    now = now or datetime.now(timezone.utc)
    validate_policy(policy, now)
    require(len(refs) == 1, 'current_program_owner')
    program = obj(root, {k: refs[0][k] for k in ('path', 'sha256')})
    require(program.get('deterministic_grant') == binding
            and program['program_id'] == params.get('research_program_id')
            and digest(program) == params.get('research_program_sha256'), 'program_grant_binding')
    require(task.get('task_type') == 'freqtrade_min_backtest'
            and task.get('target_node') == 'local-01'
            and all(params.get(k) is True for k in ('research_only', 'live_forbidden', 'dry_run_forbidden',
                                                   'require_trade_cashflows'))
            and params.get('candidate_stage') == 'discovery' and not params.get('oos_timerange')
            and not ({'provider', 'model', 'tools'} & set(params)), 'deterministic_task_scope')
    limits = policy['limits']
    import research_program_controller as controller
    trial = next((r for r in program['trials'] if r['trial_id'] == params.get('research_program_trial_id')), None)
    require(trial is not None, 'trial_identity')
    expected = controller.build_task(program, {'trial': trial,
                      'research_semantic_sha256': digest(trial['research_identity'])}, root)
    observational = {'pre_emit_gate', 'research_identity_v7', 'mechanism_lineage_id',
                     'artifact_instance_id', 'experiment_id', 'validation_window_id', 'evidence_instance_id'}
    require(not (set(params) - set(expected['params']) - observational), 'unfrozen_task_parameters')
    lifecycle = {'params', 'status', 'event', 'timestamp', 'created_at'}
    require(all(params.get(k) == v for k, v in expected['params'].items())
            and all(task.get(k) == v for k, v in expected.items() if k not in lifecycle), 'frozen_task_identity')
    require(type(params.get('timeout_seconds')) is int and 0 < params['timeout_seconds'] <= limits['max_task_seconds']
            and params.get('deterministic_resource_reservation') == {
                'output_bytes': limits['max_output_bytes_per_execution'],
                'worker_seconds': params['timeout_seconds'], 'model_calls': 0}, 'task_resource_binding')
    states = latest_tasks(root) if states is None else states
    if retained_reply_token is not None:
        require(states.get(task['task_id']) == task, 'retained_reply_canonical_claim')
    mine = {t['task_id'] for t in states.values() if (t.get('params') or {}).get('deterministic_grant') == binding}
    require(len(mine | {task['task_id']}) <= limits['max_executions'], 'spent_execution_cap')
    node = node or task['target_node']
    values = decode(raw_file(physical(root, '14_ledgers/latest_node_state.json'), 16777216))
    value = values.get('workers', values).get(node) or {}
    generation = generation or value.get('runtime_instance_id')
    namespace_binding = finite_namespace_binding(root, policy)
    fresh_resource(root, limits, node, generation, now, states, current_task=task.get('task_id') if task['task_id'] in states else None, retained_reply_token=retained_reply_token, namespace_binding=namespace_binding)
    value = fresh_resource(root, limits, node, generation, datetime.now(timezone.utc), states,
                           current_task=task.get('task_id') if task['task_id'] in states else None, retained_reply_token=retained_reply_token, namespace_binding=namespace_binding)
    # Pure final clock checks follow all fallible source/resource reads.
    final_now = datetime.now(timezone.utc)
    validate_policy(policy, final_now)
    if retained_reply_token is not None:
        require(final_now < timestamp(task['lease_expires_at']), 'retained_reply_lease_expired')
    if type(namespace_binding)is dict and namespace_binding.get('schema')=='original_signed_catalog_owned_leaf_binding_v2':
        import qf_owned_leaf_resource_v2 as owned
        require(0 <= (final_now-timestamp(value['timestamp'])).total_seconds() <= 90,'final_resource_time')
        owned.native_resources(value.get('owned_leaf_native_sample'),final_now,
            namespace_binding['leaf']['resource_policy'])
    else:
        resource = value['deterministic_resources']
        require(0 <= (final_now - timestamp(value['timestamp'])).total_seconds() <= 90
                and 0 <= (final_now - timestamp(resource['observed_utc'])).total_seconds() <= 90
                and resource['business_day'] == business_day(final_now), 'final_resource_time')
    return min(timestamp(policy['expires_at']), final_now + timedelta(seconds=limits['max_lease_seconds']))


@contextmanager
def claim_guard(root, task, states, node, generation, *, retained_reply_token=None, readonly=False):
    """Original claim lock is held by API; share revocation/admission lock.

    Yield a recheck callback, so final reply/cache work cannot cache eligibility.
    Legacy tasks bypass the new authority branch and retain their old gates.
    """
    params = task.get('params') or {}
    if not params.get('research_program_id') and 'deterministic_grant' not in params:
        yield lambda: None
        return
    from research_development_supply import lock
    path = physical(root, '14_ledgers/.research_program_admission.lock')
    @contextmanager
    def read_lock():
        # The original writer creates/owns this lock; a reader never creates it.
        import fcntl
        with path.open('rb') as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            yield
    with (read_lock() if readonly else lock(path)):
        def recheck():
            return admission(root, task, states=states, node=node, generation=generation,
                             retained_reply_token=retained_reply_token)
        recheck()
        yield recheck


def publication_preview(root, program, after):
    """The original full prepublication gates against a prospective Registry.

    Called only in the original isolated observer writer process under both
    original supply/admission locks; no task/Registry write occurs here.
    """
    import research_program_controller as controller
    import hypothesis_execution_gate as gate
    import safe_task_ingestion as ingestion
    old_load, old_gate = controller.load, gate.load_or_refresh
    token = _PROSPECTIVE_REGISTRY.set(decode(after))
    try:
        controller.load = lambda p:decode(after) if Path(p)==root/REGISTRY else old_load(p)
        choice,_ = controller.program_runtime(program,root)
        require(choice.get('status')=='READY','prospective_program_not_ready')
        task = controller.build_task(program,choice,root)
        controller.validate_registered_task(task,root)
        current = gate.build_registries(write=False)
        gate.load_or_refresh = lambda:current
        require(gate.annotate_task(task).get('status')=='PASS','prospective_hypothesis_gate')
        ingestion.validate_task_semantics(task)
        return {'first_task_id':task['task_id'],'task_sha256':digest(task),
            'registry_after_sha256':sha(after),'program_sha256':digest(program),
            'semantic_admission':'PASS','canonical_write':False}
    finally:
        controller.load,gate.load_or_refresh = old_load,old_gate
        _PROSPECTIVE_REGISTRY.reset(token)


def activate_next(root, policy, registry):
    """Freeze one program successor. Original observer/controller dispatch it."""
    from research_development_supply import frozen, replace_checked
    import research_program_controller as controller
    if recover_visible(root, policy, registry):
        return None
    plan = verify_policy(root, policy, registry)
    active = [r for r in registry['programs'] if r.get('enabled')]
    retired_k_transition = None
    if not active and policy['epoch'] == 1:
        _, current_scope = delegation(root)
        require(current_scope.get('max_total_executions') == 6, 'one_program_owner')
        predecessor = obj(root,policy['predecessor'])
        retirement = published_k_authority(root,policy['delegation'],current_scope,predecessor,
            decode(plan['registry_before'])['development_supply'],decode(plan['registry_before']),policy)
        prior = retirement['old_program']
        retired_k_transition = published_k_typed_disposition(root,retirement,policy)
    else:
        require(len(active) == 1, 'one_program_owner')
        prior = obj(root, {k: active[0][k] for k in ('path', 'sha256')})
    if retired_k_transition is None:
        state, evidence = controller.program_runtime(prior, root)
        if state['status'] not in QUIESCENT:
            return None
    else:
        # The original Controller rejects an expired program. This single new
        # Main-authorized typed disposition is not PROGRAM_COMPLETE/consumption.
        state, evidence = retired_k_transition, {}
    base = policy_dir(policy)
    for seq, item in enumerate(policy['catalog'], 1):
        folder = physical(root, base / 'requests' / str(seq).zfill(3))
        receipt = folder / 'publication.json'
        if receipt.exists():
            record = decode(raw_file(receipt))
            require(record['catalog'] == item and record['grant'] == plan['grant'], 'supply_spent_identity')
            continue
        intent = folder / 'publication-intent.json'
        program = obj(root, item['program'])
        program.update(enabled=True, registered=True, deterministic_grant=plan['receipt']['policy'])
        out = folder / 'active-program.json'
        program_ref = {'path': str(out.relative_to(root)), 'sha256': sha(encoded(program))}
        before = raw_file(physical(root, REGISTRY), 16777216)
        if intent.exists():
            tx = decode(raw_file(intent, 16777216))
            require(tx['catalog'] == item and tx['program'] == program_ref, 'supply_replay_identity')
            require(before in (tx['before'].encode(), tx['after'].encode()), 'supply_foreign_cas')
        else:
            after = decode(before)
            for row in after['programs']:
                if row.get('enabled'):
                    row.update(enabled=False, historical_economic_result_preserved=True, completed_followed_by=program_ref)
            require(not any(row['path'] == program_ref['path'] for row in after['programs']), 'program_reuse')
            after['programs'].append(dict(enabled=True, **program_ref))
            tx = {'catalog': item, 'program': program_ref, 'before': before.decode(), 'after': encoded(after).decode(),
                  'grant': plan['grant'], 'prior_result_state': state, 'consumed_evidence': evidence,
                  'new_model_calls': 0, 'task_write': False, 'economic_acceptance': False}
            frozen(intent, encoded(tx))
        frozen(out, encoded(program))
        controller.validate_program(program, datetime.now(timezone.utc))
        verify_policy(root, policy, decode(raw_file(physical(root, REGISTRY), 16777216)))
        runtime_resources(root, policy)
        proof = publication_preview(root,program,tx['after'].encode())
        frozen(folder/'prepublication-validation.json',encoded(proof))
        validate_policy(policy,datetime.now(timezone.utc))
        # No synthetic LLM proposal/evidence/usage is introduced.
        if before == tx['before'].encode():
            replace_checked(physical(root, REGISTRY), before, tx['after'].encode())
        frozen(receipt, encoded(tx))
        return None
    return None


def recover_visible(root, policy, registry):
    """Receipt repair only; no CAS, re-enable, fresh reservation or dispatch."""
    from research_development_supply import frozen
    base = policy_dir(policy)
    for seq, item in enumerate(policy['catalog'], 1):
        folder = physical(root, base / 'requests' / str(seq).zfill(3))
        intent, receipt = folder / 'publication-intent.json', folder / 'publication.json'
        if not intent.exists() or receipt.exists():
            continue
        tx = decode(raw_file(intent, 16777216))
        require(tx['catalog'] == item, 'recovery_catalog_identity')
        if encoded(registry) != tx['after'].encode():
            return False
        plan = verify_policy(root, policy, registry, live=False)
        require(tx['grant'] == plan['grant'], 'recovery_grant_identity')
        program = obj(root, tx['program'])
        require(program.get('deterministic_grant') == plan['receipt']['policy'], 'recovery_program_binding')
        expected = obj(root,item['program'])
        expected.update(enabled=True,registered=True,deterministic_grant=plan['receipt']['policy'])
        require(program == expected, 'recovery_exact_program')
        after = decode(tx['before'])
        for row in after['programs']:
            if row.get('enabled'):
                row.update(enabled=False,historical_economic_result_preserved=True,completed_followed_by=tx['program'])
        require(not any(row['path'] == tx['program']['path'] for row in after['programs']), 'recovery_program_reuse')
        after['programs'].append(dict(enabled=True,**tx['program']))
        require(encoded(after) == tx['after'].encode(), 'recovery_exact_cas_projection')
        validate_catalog(root, policy)
        proof = decode(raw_file(folder/'prepublication-validation.json'))
        require(proof.get('registry_after_sha256') == sha(tx['after'].encode())
                and proof.get('program_sha256') == digest(program)
                and proof.get('semantic_admission') == 'PASS' and proof.get('canonical_write') is False,
                'recovery_prepublication_proof')
        frozen(receipt, encoded(tx))
        return True
    return False


def is_current(root):
    root = Path(root)
    registry = decode(raw_file(physical(root, REGISTRY), 16777216))
    pointer = registry.get('development_supply') or {}
    if pointer.get('enabled') is not True:
        return False
    policy = obj(root, {k: pointer[k] for k in ('path', 'sha256')})
    opted = str(policy.get('policy_id', '')).startswith(PREFIX) or policy.get('schema_version') == SCHEMA
    if opted:
        require(policy.get('schema_version') == SCHEMA, 'deterministic_schema_stripped')
    return opted


def revoke(root):
    from research_development_supply import lock, frozen, replace_checked
    root = Path(root)
    with lock(physical(root,'14_ledgers/.research_development_supply.lock')), \
            lock(physical(root,'14_ledgers/.research_program_admission.lock')):
        # Expiry removes execution permission; it never prevents the original
        # qualified issuer from disabling its own still-visible grant.
        scope_ref, scope = delegation(root,allow_expired=True)
        issuer_process(root,scope)
        current = raw_file(physical(root,REGISTRY),16777216)
        registry = decode(current);pointer = registry.get('development_supply') or {}
        policy = obj(root,{k:pointer[k] for k in ('path','sha256')})
        plan = verify_policy(root,policy,registry,live=False)
        require(plan['grant'] == pointer.get('grant') and policy['delegation'] == scope_ref,
                'revocation_original_owner')
        path = physical(root,policy_dir(policy)/'revocation.json')
        if path.exists():
            record = decode(raw_file(path,16777216))
            unsigned = {k:v for k,v in record.items() if k != 'signature'}
            expected = hmac.new(key(root),DOMAIN+encoded(unsigned),hashlib.sha256).hexdigest()
            require(type(record.get('signature')) is str and hmac.compare_digest(record['signature'],expected),
                    'revocation_signature')
            require(set(unsigned) == {'schema_version','grant','delegation','registry_before',
                'registry_after','at_utc','no_refund'} and record['schema_version'] == 'hermes_deterministic_revoke_v1'
                and record['grant'] == pointer['grant'] and record['delegation'] == scope_ref
                and record['no_refund'] is True, 'revocation_identity')
            before = record['registry_before'].encode()
        else:
            require(pointer.get('enabled') is True and pointer == decode(plan['registry_after'])['development_supply'],
                    'no_active_grant')
            before = current
            after = decode(before);after['development_supply']['enabled'] = False
            # The digest of the signed transaction is not put inside itself.
            after['development_supply']['revocation_path'] = str(path.relative_to(root))
            record = {'schema_version':'hermes_deterministic_revoke_v1','grant':pointer['grant'],
                'delegation':scope_ref,'registry_before':before.decode(),
                'registry_after':encoded(after).decode(),'at_utc':datetime.now(timezone.utc).isoformat(),
                'no_refund':True}
            record['signature'] = hmac.new(key(root),DOMAIN+encoded(record),hashlib.sha256).hexdigest()
            frozen(path,encoded(record))
        old = decode(before)
        require(old['development_supply'] == decode(plan['registry_after'])['development_supply'],
                'revocation_preimage_grant')
        after = copy.deepcopy(old);after['development_supply']['enabled'] = False
        after['development_supply']['revocation_path'] = str(path.relative_to(root))
        after_raw = encoded(after)
        require(record['registry_after'].encode() == after_raw and current in (before,after_raw),
                'revocation_foreign_registry')
        delegation(root,allow_expired=True);issuer_process(root,scope)
        if current == before:replace_checked(physical(root,REGISTRY),before,after_raw)
        require(raw_file(physical(root,REGISTRY),16777216) == after_raw,'revocation_readback')
        return {'revoked':pointer['grant'],'no_refund':True,'task_write':False,'replay':current==after_raw}


def observe(root):
    from research_development_supply import lock
    root = Path(root)
    with lock(physical(root, '14_ledgers/.research_development_supply.lock')), \
            lock(physical(root, '14_ledgers/.research_program_admission.lock')):
        registry = decode(raw_file(physical(root, REGISTRY), 16777216))
        pointer = registry.get('development_supply') or {}
        if pointer.get('enabled') is not True:
            return None
        policy = obj(root, {k: pointer[k] for k in ('path', 'sha256')})
        require(policy.get('schema_version') == SCHEMA, 'wrong_branch')
        return activate_next(root, policy, registry)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Original finite zero-model issuer/consumer candidate')
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--operation', choices=['issue', 'register', 'verify', 'observe', 'revoke', 'advance', 'prepare-k-recovery'], required=True)
    parser.add_argument('--path')
    parser.add_argument('--sha256')
    args = parser.parse_args(argv)
    if args.operation in ('issue', 'register', 'verify'):
        binding = {'path': args.path, 'sha256': args.sha256}
    if args.operation == 'issue':
        value = issue(args.root, binding)
    elif args.operation == 'register':
        value = register(args.root, binding)
    elif args.operation == 'verify':
        value, _ = signed_grant(args.root, binding)
        value = {'schema_version': SCHEMA, 'grant_id': value['policy']['grant_id'], 'verified': True,
                 'production_grant': False, 'provider_calls': 0}
    elif args.operation == 'revoke':
        value = revoke(args.root)
    elif args.operation == 'advance':
        value = advance_epoch(args.root)
    elif args.operation == 'prepare-k-recovery':
        value = prepare_k_published_recovery(args.root)
    else:
        value = observe(args.root)
    print(json.dumps(value, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
