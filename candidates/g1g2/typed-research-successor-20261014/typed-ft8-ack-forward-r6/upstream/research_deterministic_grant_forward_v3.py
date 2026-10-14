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
    need(value['schema_version'] == SCHEMA and
         value['mission'] == 'CODEX-QUANT-ROOT-ASCENT-20260909', 'scope')
    profiles = value['profiles']
    need(type(profiles) is dict and set(profiles) == set(ROLES), 'roles')
    pins = {}
    for role in ROLES:
        members = profiles[role]
        need(type(members) is dict and 1 <= len(members) <= 32, 'role_bound:' + role)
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
    require(type(pins) is dict and 1<=len(pins)<=32 and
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


def runtime_resources(root, policy, tasks=None, current_task=None):
    values = decode(raw_file(physical(root, '14_ledgers/latest_node_state.json'), 16777216))
    node = values.get('workers', values).get('local-01') or {}
    return fresh_resource(root, policy['limits'], 'local-01', node.get('runtime_instance_id'),
                          datetime.now(timezone.utc), latest_tasks(root) if tasks is None else tasks,
                          current_task=current_task)


def fresh_resource(root, limits, node, generation, now, tasks, *, current_task=None, retained_reply_token=None):
    # Only the existing node-authenticated canonical API heartbeat projection.
    values = decode(raw_file(physical(root, '14_ledgers/latest_node_state.json'), 16777216))
    nodes = values.get('workers', values)
    require(type(nodes) is dict and type(nodes.get(node)) is dict, 'resource_node_missing')
    value = nodes[node]
    require(value.get('canonical_authoritative') is True and value.get('credential_scope') == 'node_bound'
            and value.get('runtime_instance_id') == generation
            and 0 <= (now - timestamp(value['timestamp'])).total_seconds() <= 90,
            'fresh_authenticated_runtime_resources')
    resource = value.get('deterministic_resources')
    require(not (type(resource) is dict and resource.get('schema_version') ==
            'worker_deterministic_resource_partial_v2'), 'resource_observation_incomplete')
    require(type(resource) is dict and set(resource) == {'schema_version', 'generation',
            'observed_utc', 'business_day', 'ram_total_bytes', 'ram_available_bytes',
            'd_free_bytes', 'd_project_net_growth_bytes', 'active_compute_processes',
            'temporary_peak_bytes', 'outstanding_task_ids', 'source_identity', 'd_retained_growth_reservation_bytes'}, 'resource_observation_fields')
    require(resource['schema_version'] == 'worker_deterministic_resources_v3'
            and resource['generation'] == generation and resource['business_day'] == business_day(now)
            and 0 <= (now - timestamp(resource['observed_utc'])).total_seconds() <= 90
            and type(resource['source_identity']) is str and SHA.fullmatch(resource['source_identity']),
            'resource_observation_identity')
    for field in ('ram_total_bytes', 'ram_available_bytes', 'd_free_bytes',
                  'd_project_net_growth_bytes', 'active_compute_processes', 'temporary_peak_bytes', 'd_retained_growth_reservation_bytes'):
        require(type(resource[field]) is int and resource[field] >= 0, 'resource_integer:' + field)
    require(resource['source_identity'] == value.get('runtime_source_hash'), 'resource_producer_source')
    active = sorted(t['task_id'] for t in tasks.values() if t.get('target_node') == node
                    and t.get('status') not in TERMINAL and t.get('task_type') == 'freqtrade_min_backtest')
    observed_active = sorted(t['task_id'] for t in tasks.values() if t.get('target_node') == node
        and t.get('task_type') == 'freqtrade_min_backtest' and t.get('status') not in TERMINAL | {'pending'})
    # Pending canonical reservations have not been transported to the Worker.
    # They still occupy the Hub's slot and output reservation below.
    inventory = resource['outstanding_task_ids']
    require(type(inventory) is list and all(type(t) is str for t in inventory)
            and len(inventory) == len(set(inventory)), 'cross_day_unknown_inventory')
    expected_inventory = observed_active
    if retained_reply_token is not None:
        # A local private cache has authenticated this SAME committed claim.
        # Missing delivery knowledge permits only this one task to be absent;
        # every other canonical reservation/UNKNOWN remains counted below.
        claim = tasks.get(current_task) or {}
        require(claim.get('task_id') == current_task and current_task in observed_active
                and claim.get('status') in {'claimed', 'running'}
                and claim.get('claimed_by') == node and claim.get('worker_generation') == generation
                and type(claim.get('claim_id')) is str and bool(claim['claim_id'])
                and type(retained_reply_token) is str and len(retained_reply_token) == 64
                and sha(retained_reply_token.encode()) == claim.get('lease_token_sha256')
                and now < timestamp(claim['lease_expires_at']), 'retained_reply_claim_identity')
        if current_task not in inventory:
            expected_inventory = [t for t in observed_active if t != current_task]
    require(sorted(inventory) == expected_inventory, 'cross_day_unknown_inventory')
    other = [t for t in active if t != current_task]
    require(not other and resource['active_compute_processes'] <= (1 if current_task else 0),
            'conservative_single_compute_slot')
    reserved = sum((t.get('params') or {}).get('deterministic_resource_reservation', {}).get('output_bytes', 0)
                   for t in tasks.values() if t.get('target_node') == node and t.get('status') not in TERMINAL)
    require(resource['ram_total_bytes'] > 0
            and resource['ram_available_bytes'] - limits['ram_peak_bytes'] >= (resource['ram_total_bytes'] + 3) // 4,
            'ram_margin_25pct')
    peak = resource['temporary_peak_bytes'] + limits['temporary_peak_bytes']
    require(resource['d_free_bytes'] >= max(20 * 1024**3, 2 * peak), 'd_free_margin')
    additional = 0 if current_task else limits['max_output_bytes_per_execution']
    require(resource['d_project_net_growth_bytes'] + resource['d_retained_growth_reservation_bytes'] + reserved + additional
            <= limits['max_project_bytes_per_business_day'], 'd_business_day_cap')
    return value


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
    with lock(physical(root, '14_ledgers/.research_development_supply.lock')):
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
        if prior_policy.get('schema_version') == SCHEMA:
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
        payload = {'schema_version': 'hermes_deterministic_finite_grant_v1', 'policy': policy,
                   'issued_at': now.isoformat(), 'issuer_delegation': scope_ref}
        # A bounded future start is fixed before signing; registration waits for it.
        require(timestamp(policy['not_before']) >= now, 'issuance_before_policy_start')
        payload['signature'] = hmac.new(key(root), DOMAIN + encoded(payload), hashlib.sha256).hexdigest()
        delegation(root); issuer_process(root, scope)
        if scope.get('schema_version') in {EPOCH_ISSUER_SCHEMA, RUN_ISSUER_SCHEMA} and prior_policy.get('schema_version') == SCHEMA:
            epoch_predecessor(root,scope_ref,scope,prior_policy,prior,registry)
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
                    epoch_predecessor(root,policy['delegation'],scope,prior,pointer,decode(before))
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
    fresh_resource(root, limits, node, generation, now, states, current_task=task.get('task_id') if task['task_id'] in states else None, retained_reply_token=retained_reply_token)
    value = fresh_resource(root, limits, node, generation, datetime.now(timezone.utc), states,
                           current_task=task.get('task_id') if task['task_id'] in states else None, retained_reply_token=retained_reply_token)
    # Pure final clock checks follow all fallible source/resource reads.
    final_now = datetime.now(timezone.utc)
    validate_policy(policy, final_now)
    if retained_reply_token is not None:
        require(final_now < timestamp(task['lease_expires_at']), 'retained_reply_lease_expired')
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
    require(len(active) == 1, 'one_program_owner')
    prior = obj(root, {k: active[0][k] for k in ('path', 'sha256')})
    state, evidence = controller.program_runtime(prior, root)
    if state['status'] not in QUIESCENT:
        return None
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
    parser.add_argument('--operation', choices=['issue', 'register', 'verify', 'observe', 'revoke', 'advance'], required=True)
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
    else:
        value = observe(args.root)
    print(json.dumps(value, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
