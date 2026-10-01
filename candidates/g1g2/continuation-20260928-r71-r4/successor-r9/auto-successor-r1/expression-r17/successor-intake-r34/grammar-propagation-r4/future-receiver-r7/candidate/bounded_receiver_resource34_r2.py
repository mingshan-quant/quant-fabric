"""Finite, signed receiver transport resources, not an economic allocation.

The manifest binds revision content except schema_version/manifest to avoid a
self-hash cycle. Qualification may precede its signature; other roles may not.
Historical launch intents are debits even when submission/result is unknown.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import types

ROOT = Path('/opt/quant-fabric')
STATE = Path('09_configs/research_settlement_receiver_state')
BASE = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1')
ORIGINAL_GUARD = BASE / 'choices-compat-r16/operating_resource.py'
ORIGINAL_GUARD_SHA = 'b0d68e61cc504158039bdfa64774ffbabc026f3e86bfcb75cea0f502f07fbf50'
AUTHORITY = {
    'active_root_contract.py': 'd6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68',
    'canonical_delivery_registry.py': 'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff',
}
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
CONTINUATION = 'receiver-source-r34'
CONTINUATION_SCHEMA = 'settlement_receiving_continuation37_v1'
FINITE_SHA = 'faea522e5393ae78e0b8eb7d8b0fd577bce411063dcef6cd588c48259a78238c'
UPPER_SHA = 'a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e'
OWNER_REF = dict(path=str(BASE / 'RECEIVED.md'),
                 sha256='ad833bc90c05879a5a3b1c53ed99d0e48d5560533f041cea1db7060f5c7671a9')
NATIVE_TEMPLATE = dict(path=str(BASE / 'choices-compat-r16/native-invocation.json'),
                       sha256='03901e00e609b00988723fb5c9898c8833f118b35ce9bdb6ace085e482c566cc')
QUALIFICATION_CONTROL = STATE / hashlib.sha256(b'receiver-source-r34-qualification').hexdigest() / 'repairs/receiver-source-r34-qualification'
QUALIFICATION_WRAPPER = 'qf-source-qualification.service'
ORDER = ('qualification', 'governance', 'acceptor')
INTERFACES = ('runner', 'relay', 'choices_contract', 'operating_resource_guard',
              'release', 'intake_helper', 'qualification_adapter', 'policy_template',
              'evidence_index', 'research_feedback', 'governance_invocation', 'acceptor_invocation')
FIELDS = {'schema_version', 'created_at', 'expires_at', 'owner_source', 'upper_config',
          'source_manifest', 'manifest', 'historical_intents', 'purposes', 'limits',
          'configuration', 'runtime_inputs', 'quantity_basis', 'economic_allocation'}

EPOCH_SCHEMA = 'settlement_receiving_epoch_r5_v1'
EPOCH_RESOURCE = 'receiver_epoch_resource_r7_v1'
EPOCH_TRANSPORT = 'literal_argv_epoch_r5_v1'
R34 = BASE / 'expression-r17/successor-intake-r34'
MAIN_PREPARE_PATH = R34 / 'grammar-propagation-r4/future-receiver-r7/candidate/freeze_receiver34_r2.py'
MAIN_PREPARE_SHA = '8f2b446e784ffebc648403e09ed16b4d91d6ec3173edce86486761443cfa9ce7'
FACTORY_REF = dict(path=str(R34 / 'installed_sources34.py'),
    sha256='a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211')
ADAPTER_REF = dict(path=str(R34 / 'qualification_adapter34.py'),
    sha256='cb147bba055a33475df598b606f816e2eabbfeeb19af1e6f122c9f69ea0a180a')
INTAKE_REF = dict(path=str(R34 / 'prepare_native_intake34.py'),
    sha256='0f75998470fea3d005501e9b240923d6f60731ed5229fc6c2eda3e7427d9324b')


def require(ok, reason):
    if not ok:
        raise ValueError('receiver_resource34:' + reason)


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()


def decode(raw):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, 'duplicate_json_key')
            out[key] = value
        return out
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'nonfinite_json'))


def physical(root, relative):
    require(type(relative) is str or isinstance(relative, Path), 'path_type')
    rel = Path(relative)
    require(str(rel) not in ('', '.') and not rel.is_absolute() and '..' not in rel.parts
            and str(rel) == str(relative), 'relative_path')
    path = root / rel
    require(path.resolve() == path and path.is_relative_to(root), 'physical_path')
    return path


def raw(path, limit=2097152):
    require(path.resolve() == path and path.is_file(), 'physical_file')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, 'file_bound')
    return data


def checked(root, ref):
    require(type(ref) is dict and set(ref) == {'path', 'sha256'}, 'reference_fields')
    require(type(ref['sha256']) is str and len(ref['sha256']) == 64
            and all(c in '0123456789abcdef' for c in ref['sha256']), 'reference_hash_format')
    data = raw(physical(root, ref['path']))
    require(hashlib.sha256(data).hexdigest() == ref['sha256'], 'reference_hash')
    return data


def reference(root, path):
    return dict(path=str(path.relative_to(root)), sha256=hashlib.sha256(raw(path)).hexdigest())


def freeze(path, value):
    """Never replace custody, including a partial file left by failed fsync."""
    path = Path(path)
    require(path.resolve() == path and path.parent.is_dir(), 'freeze_physical_parent')
    data = value if type(value) is bytes else encoded(value)
    try:
        with path.open('xb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            require(stream.write(data) == len(data), 'freeze_short_write')
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        require(raw(path) == data, 'freeze_byte_conflict')
        with path.open('rb') as stream:
            os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def module(root, ref):
    value = types.ModuleType(Path(ref['path']).stem)
    value.__file__ = str(physical(root, ref['path']))
    exec(compile(checked(root, ref), value.__file__, 'exec'), value.__dict__)
    return value


def authority(root, source_ref):
    guard = module(root, dict(path=str(ORIGINAL_GUARD), sha256=ORIGINAL_GUARD_SHA))
    identity = guard.module(root, guard.IDENTITY, guard.IDENTITY_PIN)
    h, verifier = identity.original(root)
    registry = identity.authority_registry(root, {'original_source_pins': AUTHORITY})
    manifest = decode(checked(root, source_ref))
    source_path = physical(root, source_ref['path'])
    signature, event = verifier._accepted(h, registry, root, source_path)
    signed = decode(h.checked_ref(root, signature))
    require(signed['manifest_sha256'] == source_ref['sha256']
            and signed['active_root_sha256'] == registry.root_sha256(), 'source_snapshot')
    pins = manifest['consumer_migration_scope']['replacement_source_pins']
    require(len(pins) == 24 and all(pins.get(k) == v for k, v in AUTHORITY.items())
            and pins.get('research_development_finite_allocation.py') == FINITE_SHA, 'source35_authority')
    for name, pin in pins.items():
        require(Path(name).name == name and name.endswith('.py'), 'source_name')
        checked(root, dict(path='10_scripts/' + name, sha256=pin))
    pointer = decode(raw(root / '09_configs/research_programs_v1.json'))['development_supply']
    migration = decode(checked(root, pointer['consumer_migration']))
    require(migration['scope'] == manifest['consumer_migration_scope'], 'current_source_scope')
    receipt = decode(checked(root, migration['acceptance']))
    require(receipt['signature'] == signature and decode(checked(root, receipt['registry_readback'])) == h.decode(event),
            'current_source_acceptance')
    require(verifier._accepted(h, registry, root, source_path) == (signature, event)
            and decode(checked(root, source_ref)) == manifest, 'source_acceptance_changed')
    return guard, h, verifier, registry


def pin_map(root, refs, limit):
    require(type(refs) is list and 0 < len(refs) <= limit, 'pin_bound')
    result = {}
    for ref in refs:
        checked(root, ref)
        require(ref['path'] not in result, 'duplicate_pin_path')
        result[ref['path']] = ref['sha256']
    return result


def actual_config(context, revision_ref):
    snapshot = context['configuration']
    manifest_ref = context['revision']['manifest']
    return dict(snapshot, engineering_manifest=manifest_ref, operating_resource_revision=revision_ref,
                pinned_inputs=snapshot['pinned_inputs'] + [manifest_ref, revision_ref])


def original_context(root, configuration):
    mode = configuration['receiving_continuation']
    require(set(mode) == {'schema_version', 'context_name', 'original_event', 'original_received'}
            and mode['schema_version'] == CONTINUATION_SCHEMA and mode['context_name'] == CONTINUATION,
            'receiving_scope')
    original = physical(root, mode['original_event']['path']).parent
    require(original.parent == root / STATE and len(original.name) == 64
            and all(c in '0123456789abcdef' for c in original.name)
            and mode['original_event']['path'] == str((original / 'event.json').relative_to(root))
            and mode['original_received']['path'] == str((original / 'received.json').relative_to(root)),
            'original_scope')
    event = decode(checked(root, mode['original_event']))
    received = decode(checked(root, mode['original_received']))
    require(set(event) == {'schema_version', 'kind', 'policy', 'allocation', 'decisions', 'event_id'}
            and event['schema_version'] == 'research_settlement_event_v1'
            and event['kind'] == 'FINITE_ALLOCATION_SETTLED', 'original_event_schema')
    stable = {k: event[k] for k in ('schema_version', 'policy', 'allocation', 'kind')}
    require(hashlib.sha256(encoded(stable)).hexdigest() == event['event_id'] == original.name
            == received['event_id'] and received['trigger'] == 'NATURAL_OBSERVER'
            and received['economic_allocation'] is False, 'original_event_identity')
    checked(root, event['policy'])
    require(type(event['decisions']) is list and len(event['decisions']) <= 6, 'decision_bound')
    for ref in event['decisions']:
        checked(root, ref)
    require(not any((original / n).exists() for n in
                    ('config.json', 'launch-intent.json', 'completion.json', 'registration-intent.json'))
            and not (original / 'native-attempts').exists()
            and not any(p.parents[2].name != CONTINUATION
                        for p in original.glob('repairs/*/native-attempts/*/launch-intent.json')),
            'original_prelaunch_only')
    return original, original / 'repairs' / CONTINUATION, event, received


def purpose_intent(purpose):
    return str(Path(purpose['control']) / 'native-attempts' / purpose['role'] / 'launch-intent.json')


def validate(root, revision_ref, observe=False):
    root = Path(root)
    require(root == ROOT and root.resolve() == root and root.is_dir(), 'actual_root')
    candidate = decode(checked(root, revision_ref))
    if candidate.get('schema_version') == EPOCH_RESOURCE:
        return validate_epoch(root, revision_ref, candidate, observe=observe)
    state = physical(root, STATE)
    require(state.is_dir() and state.stat().st_mode & 0o777 == 0o700, 'protected_state')
    require(revision_ref['path'] == str(STATE / 'resource-revisions/receiver-source-r34-r2/revision.json'), 'revision_scope')
    revision = decode(checked(root, revision_ref))
    require(set(revision) == FIELDS and revision['schema_version'] == 'receiver_source_continuation_resource_v1'
            and revision['economic_allocation'] is False
            and revision['quantity_basis'] == 'MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL',
            'resource_contract')
    limits = revision['limits']
    require(set(limits) == {'historical_debits', 'additional_calls', 'global_total', 'parallel', 'paid_retries'}
            and all(type(v) is int for v in limits.values())
            and limits['historical_debits'] == 52 and limits['additional_calls'] == 3
            and limits['global_total'] == 55
            and limits['parallel'] == 1 and limits['paid_retries'] == 0, 'finite_three_roles')
    upper = decode(checked(root, revision['upper_config']))
    checked(root, revision['owner_source'])
    require(physical(root, revision['upper_config']['path']).is_relative_to(root / '04_reports')
            and revision['upper_config']['sha256'] == UPPER_SHA, 'immutable_upper_preimage')
    require(revision['owner_source'] == upper['authorization']['source'] == OWNER_REF
            and upper['authorization']['mission'] == MISSION, 'actual_delegation_source')
    now = datetime.now(timezone.utc)
    created = datetime.fromisoformat(revision['created_at'])
    deadline = datetime.fromisoformat(revision['expires_at'])
    upper_deadline = datetime.fromisoformat(upper['expires_at'])
    require(all(t.tzinfo is not None for t in (created, deadline, upper_deadline))
            and created <= now and created < deadline <= upper_deadline
            and (observe or now < deadline), 'bounded_existing_upper')
    manifest = decode(checked(root, revision['manifest']))
    require(manifest.get('registry_role') == 'CURRENT_FROZEN_DELIVERY'
            and manifest.get('receiver_operating_resource') ==
            {k: v for k, v in revision.items() if k not in ('schema_version', 'manifest')}, 'signed_revision_body')
    configuration = decode(checked(root, revision['configuration']))
    require('operating_resource_revision' not in configuration and 'engineering_manifest' not in configuration
            and manifest.get('receiver_operating_config') == configuration
            and configuration['expires_at'] == revision['expires_at'], 'configuration_body_no_cycle')
    scope = manifest['settlement_receiving_continuation_v1']
    require(set(scope) == {'schema_version', 'context_name', 'original_event', 'original_received', 'receiver_config'}
            and scope['receiver_config'] == revision['configuration']
            and {k: v for k, v in scope.items() if k != 'receiver_config'} == configuration['receiving_continuation'],
            'signed_config_snapshot')
    require(physical(root, revision['configuration']['path']).is_relative_to(root / '04_reports'), 'snapshot_report_scope')
    pins = pin_map(root, configuration['pinned_inputs'], 128)
    require(revision_ref['path'] not in pins and revision['manifest']['path'] not in pins, 'snapshot_pin_cycle')
    require(configuration['authorization'] == dict(upper['authorization'], native_max_calls=limits['global_total'])
            and type(configuration['authorization']['native_max_calls']) is int
            and configuration['authorization']['native_max_calls'] == limits['global_total']
            and configuration['authorization']['parallel'] == 1
            and configuration['authorization']['automatic_paid_retries'] == 0
            and type(configuration['max_events']) is int
            and 1 <= configuration['max_events'] <= upper['max_events']
            and configuration['enabled'] is True
            and configuration['schema_version'] == 'research_settlement_receiver_v1'
            and configuration['include_registered_descendants'] is False
            and configuration['repair_instructions'] == [], 'unchanged_upper_permissions')
    require(configuration.get('native_query_transport') == 'literal_argv_v1',
            'versioned_literal_query_transport')
    require(configuration['release'] == revision['source_manifest'], 'configured_source35')
    original, directory, event, received = original_context(root, configuration)
    require(event['policy'] in configuration['eligible_predecessors'], 'explicit_predecessor')
    files = {}
    require(type(manifest['files']) is list and 0 < len(manifest['files']) <= 256, 'manifest_file_bound')
    for row in manifest['files']:
        require(set(row) in ({'path', 'sha256'}, {'path', 'sha256', 'bytes'}), 'manifest_file_fields')
        ref = {k: row[k] for k in ('path', 'sha256')}
        data = checked(root, ref)
        require(ref['path'] not in files and ('bytes' not in row or type(row['bytes']) is int
                and row['bytes'] == len(data)), 'manifest_unique_bytes')
        files[ref['path']] = ref['sha256']
    require(revision_ref['path'] not in files and revision['manifest']['path'] not in files, 'manifest_no_cycle')
    for ref in [revision['owner_source'], revision['upper_config'], revision['historical_intents'],
                revision['configuration'], revision['source_manifest'], scope['original_event'], scope['original_received'],
                *configuration['pinned_inputs'], *revision['runtime_inputs']]:
        checked(root, ref)
        require(files.get(ref['path']) == ref['sha256'], 'frozen_resource_input')
    source_scope = manifest['finite_receiver_source_binding_v2']
    require(set(source_scope) == {'source_manifest', 'intake_helper', 'source_factory',
                                 'qualification_adapter', 'a1_qualification', 'policy_template'}, 'receiver_source_binding')
    for key, config_key in (('source_manifest', 'release'), ('intake_helper', 'intake_helper'),
                            ('qualification_adapter', 'qualification_adapter'), ('policy_template', 'policy_template')):
        require(source_scope[key] == configuration[config_key], 'source_interface:' + key)
    for ref in source_scope.values():
        checked(root, ref)
        require(files.get(ref['path']) == ref['sha256'], 'signed_source_interface')
    self_ref = reference(root, Path(__file__))
    runtime = pin_map(root, revision['runtime_inputs'], 32)
    require(configuration['operating_resource_guard'] == self_ref
            and physical(root, self_ref['path']).is_relative_to(root / '04_reports')
            and runtime.get(self_ref['path']) == self_ref['sha256'], 'self_runtime_identity')
    for key in INTERFACES:
        ref = configuration[key]
        require(pins.get(ref['path']) == ref['sha256'], 'pinned_interface:' + key)
        if key in ('runner', 'relay', 'choices_contract', 'operating_resource_guard'):
            require(runtime.get(ref['path']) == ref['sha256'], 'runtime_interface:' + key)
        if key in ('governance_invocation', 'acceptor_invocation'):
            require(upper[key] == NATIVE_TEMPLATE
                    and files.get(NATIVE_TEMPLATE['path']) == NATIVE_TEMPLATE['sha256'],
                    'inherited_native_template:' + key)
    require(physical(root, configuration['reports']).is_relative_to(root / '04_reports'), 'report_scope')
    purposes = revision['purposes']
    require(set(purposes) == {'qualification', 'governance', 'acceptor'}, 'only_three_purposes')
    for name, p in purposes.items():
        require(set(p) == {'control', 'role', 'run_id', 'wrapper_unit', 'max_turns', 'seconds', 'timeout'}
                and p['role'] == ('governance' if name == 'governance' else 'acceptor')
                and p['run_id'].endswith('-gov' if name == 'governance' else '-qual')
                and Path(p['control']).parts[:len(STATE.parts)] == STATE.parts
                and all(type(p[k]) is int for k in ('max_turns', 'seconds', 'timeout'))
                and p['max_turns'] == 24 and p['seconds'] == 240
                and p['timeout'] == 270, 'bounded_purpose')
        physical(root, p['control'])
        require('/' not in p['run_id'] and p['run_id'].isascii()
                and all(c.isalnum() or c == '-' for c in p['run_id'])
                and p['wrapper_unit'].startswith(('qf-settlement-', 'qf-source-qualification'))
                and p['wrapper_unit'].endswith('.service'), 'exact_role_control_scope')
        if name != 'qualification':
            require(physical(root, p['control']) == directory
                    and p['run_id'] == event['event_id'][:20] + '-' + CONTINUATION
                    + ('-gov' if name == 'governance' else '-qual')
                    and p['wrapper_unit'] == 'qf-settlement-' + event['event_id'][:24] + '-' + CONTINUATION + '.service',
                    'continuation_role_identity')
        else:
            require(p['control'] == str(QUALIFICATION_CONTROL)
                    and p['run_id'] == 'receiver-source-r34-qual'
                    and p['wrapper_unit'] == QUALIFICATION_WRAPPER
                    and not (physical(root, p['control']) / 'event.json').exists(), 'separate_qualification_control')
    planned = {purpose_intent(p): name for name, p in purposes.items()}
    require(len(planned) == 3 and len({p['run_id'] for p in purposes.values()}) == 3, 'unique_purposes')
    original_args = decode(checked(root, NATIVE_TEMPLATE))['args']
    require(type(original_args) is list and all(type(v) is str for v in original_args), 'original_template_args')
    for p in purposes.values():
        template_ref = configuration[p['role'] + '_invocation']
        template_args = decode(checked(root, template_ref))['args']
        expected_args = original_args.copy()
        for flag, want in (('--max-turns', str(p['max_turns'])),
                           ('--run-budget', str(p['seconds'])), ('--timeout', str(p['timeout']))):
            require(expected_args.count(flag) == 1 and expected_args.index(flag) + 1 < len(expected_args),
                    'inherited_template_single_flag')
            expected_args[expected_args.index(flag) + 1] = want
        require(template_args == expected_args, 'bounded_inherited_template_only_profile_bounds')
    guard, h, verifier, registry = authority(root, revision['source_manifest'])
    rows = decode(checked(root, revision['historical_intents']))
    require(type(rows) is list and len(rows) == limits['historical_debits'], 'preserved_debits')
    history = {ref['path'] for ref in rows}
    require(len(history) == len(rows) and not history & set(planned), 'no_refund_or_reuse')
    for ref in rows:
        checked(root, ref)
        require(physical(root, ref['path']).is_relative_to(state)
                and Path(ref['path']).name == 'launch-intent.json'
                and 'native-attempts' in Path(ref['path']).parts, 'historical_intent_scope')
    inventory = guard.inventory(root)
    require(history <= set(inventory) and set(inventory) - history <= set(planned)
            and len(inventory) <= limits['global_total'], 'monotonic_inventory')
    new_names = {planned[path] for path in set(inventory) - history}
    require(new_names == set(ORDER[:len(new_names)]), 'inventory_role_order')
    for path in set(inventory) - history:
        p = purposes[planned[path]]
        require(inventory[path].get('unit') == 'qf-native-' + p['run_id']
                and inventory[path].get('resource_revision') == revision_ref
                and inventory[path].get('status') == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'intent_revision')
    context = dict(revision=revision, configuration=configuration, manifest=manifest,
                   inventory=inventory, purposes=purposes, h=h, verifier=verifier, registry=registry,
                   original=original, directory=directory, event=event, original_received=received)
    for path in set(inventory) - history:
        name = planned[path]
        recorded = inventory[path]
        binding = invocation(root, physical(root, purposes[name]['control']), physical(root, path),
                             {k: recorded[k] for k in ('at', 'unit', 'authorization_ref', 'status')},
                             revision_ref, context, name)
        require(raw(physical(root, path).parent / 'reservation-binding.json') == encoded(binding), 'inventory_binding')
    return context


@contextmanager
def locked(path):
    require(path.resolve() == path, 'physical_lock')
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def actor(root, context):
    ref = context['revision']['manifest']
    signature, event = context['verifier']._accepted(context['h'], context['registry'], root, physical(root, ref['path']))
    signed = decode(checked(root, signature))
    require(signed['manifest_sha256'] == ref['sha256']
            and signed['active_root_sha256'] == context['registry'].root_sha256()
            and decode(checked(root, ref)) == context['manifest'], 'receiver_signature_snapshot')
    return signature, event


def receiving_window(root, directory, config, proof, *, observe=False):
    """Read-only resource/custody gate; observation never grants a new call."""
    root, directory = map(Path, (root, directory))
    if 'receiving_epoch' in config:
        return epoch_window(root, directory, config, proof, observe=observe)
    revision_ref = config['operating_resource_revision']
    context = validate(root, revision_ref, observe=observe)
    require(config == actual_config(context, revision_ref) and directory == context['directory']
            and directory.resolve() == directory, 'receiving_actual_configuration')
    mode = config['receiving_continuation']
    event, old = context['event'], context['original_received']
    fields = {'schema_version', 'event_id', 'context_name', 'original_event', 'original_received',
              'historical_config_sha256', 'historical_config_present', 'received_at', 'receiving_time_semantics',
              'config_sha256', 'receiver_config_snapshot', 'receiver_acceptance', 'source_acceptance',
              'settled_predecessor', 'new_logical_event', 'automatic_paid_retry', 'resource_grant'}
    require(type(proof) is dict and set(proof) == fields
            and proof['schema_version'] == CONTINUATION_SCHEMA and proof['context_name'] == CONTINUATION
            and proof['event_id'] == event['event_id']
            and proof['original_event'] == mode['original_event']
            and proof['original_received'] == mode['original_received']
            and proof['historical_config_sha256'] == old['config_sha256']
            and proof['historical_config_present'] is False
            and proof['receiving_time_semantics'] == 'NEW_RECEIVING_NOT_HISTORICAL'
            and all(proof[k] is False for k in ('new_logical_event', 'automatic_paid_retry', 'resource_grant'))
            and proof['receiver_config_snapshot'] == context['revision']['configuration']
            and proof['config_sha256'] == hashlib.sha256(encoded(config)).hexdigest(), 'receiving_provenance')
    at, old_at = map(datetime.fromisoformat, (proof['received_at'], old['received_at']))
    require(at.tzinfo is not None and old_at.tzinfo is not None
            and old_at <= at <= datetime.now(timezone.utc)
            and datetime.fromisoformat(context['revision']['created_at']) <= at
            < datetime.fromisoformat(config['expires_at']), 'receiving_time')
    signature, registry_event = actor(root, context)
    require(proof['receiver_acceptance'] == dict(manifest=context['revision']['manifest'], signature=signature,
            registry_event_id=decode(registry_event)['event_id'],
            registry_event_sha256=hashlib.sha256(registry_event).hexdigest()), 'receiving_signature')
    # Only the original verifier authenticates source35. No loader is installed.
    source_ref = context['revision']['source_manifest']
    source_sig, source_event = context['verifier']._accepted(context['h'], context['registry'], root,
                                                           physical(root, source_ref['path']))
    source_manifest = decode(checked(root, source_ref))
    pins = source_manifest['consumer_migration_scope']['replacement_source_pins']
    source = proof['source_acceptance']
    require(source == dict(schema_version='installed_source_closure34_readback_v1',
            source_manifest=source_ref, signature=source_sig,
            registry_event_id=decode(source_event)['event_id'],
            registry_event_sha256=hashlib.sha256(source_event).hexdigest(),
            active_root_sha256=context['registry'].root_sha256(), source_pins=pins,
            policy_epoch_used_for_source_identity=False, candidate_independently_accepted=False,
            new_allocation=False, resource_reset=False, registered=False,
            remaining_gate='Candidate receiver/qualifier qualification and original F policy qualification remain mandatory.'),
            'receiving_source35')
    settled = proof['settled_predecessor']
    require(set(settled) == {'schema_version', 'policy', 'effective_rounds', 'source_manifest',
                            'new_allocation', 'economic_acceptance'}
            and settled['schema_version'] == 'settled_predecessor37_readback_v1'
            and settled['policy'] == event['policy'] and settled['source_manifest'] == source_ref
            and settled['new_allocation'] is False and settled['economic_acceptance'] is False
            and type(settled['effective_rounds']) is list and len(settled['effective_rounds']) <= 6,
            'receiving_settlement_scope')
    receipts = sorted((root / STATE).glob('*/received.json'))
    # The selected event was already received before the old cap stopped it.
    # Continuing that exact receipt consumes no fourth logical event.
    require(len(receipts) <= 128 and context['original'] / 'received.json' in receipts
            and len([p for p in receipts if p != context['original'] / 'received.json']) <= config['max_events'],
            'existing_event_upper')
    for path in receipts:
        require(decode(raw(path))['economic_allocation'] is False, 'non_economic_receipt')
    # Admission can precede the Relay freeze; once custody exists it is immutable.
    for name, data in (('config.json', encoded(config)), ('provenance.json', encoded(proof))):
        path = directory / name
        if path.exists() or observe:
            require(raw(path) == data, 'receiving_frozen_' + name)
    received_path = directory / 'received.json'
    if received_path.exists() or observe:
        require(raw(received_path) == encoded(dict(event_id=event['event_id'], received_at=proof['received_at'],
                receiver=CONTINUATION, trigger='NATURAL_OBSERVER', config_sha256=proof['config_sha256'],
                economic_allocation=False, provenance=reference(root, directory / 'provenance.json'))),
                'receiving_receipt')
    if observe:
        require(any(purpose_intent(context['purposes'][n]) in context['inventory']
                    for n in ('governance', 'acceptor')), 'observation_requires_existing_debit')
    return context


def invocation(root, directory, intent, value, revision_ref, context, name):
    p = context['purposes'][name]
    require(directory == physical(root, p['control']) and intent == physical(root, purpose_intent(p))
            and set(value) == {'at', 'unit', 'authorization_ref', 'status'}
            and value['unit'] == 'qf-native-' + p['run_id']
            and value['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'fixed_native_identity')
    configuration_raw = raw(directory / 'config.json')
    configuration = decode(configuration_raw)
    received = decode(raw(directory / 'received.json'))
    expected = actual_config(context, revision_ref)
    require(configuration_raw == encoded(expected) and configuration == expected
            and received['config_sha256'] == hashlib.sha256(configuration_raw).hexdigest()
            and received['economic_allocation'] is False, 'frozen_exact_configuration')
    at = datetime.fromisoformat(value['at'])
    require(at.tzinfo is not None and datetime.fromisoformat(context['revision']['created_at']) <= at
            <= datetime.now(timezone.utc) and at < datetime.fromisoformat(context['revision']['expires_at']), 'intent_time')
    require(configuration['operating_resource_guard'] == reference(root, Path(__file__)),
            'invocation_guard_identity')
    a = decode(raw(intent.parent / 'invocation.json'))
    require(set(a) == {'args', 'template', 'request_sha256', 'automatic_from_settlement'}
            and a['automatic_from_settlement'] is True, 'invocation_fields')
    template_ref = configuration[p['role'] + '_invocation']
    require(a['template'] == template_ref, 'original_template_ref')
    template = decode(checked(root, template_ref))['args']
    args = a['args']
    require(type(template) is list and type(args) is list
            and all(type(v) is str for v in template + args), 'invocation_args')

    def arg(command, flag):
        require(command.count(flag) == 1 and command.index(flag) + 1 < len(command), 'single_flag:' + flag)
        return command[command.index(flag) + 1]

    for command in (template, args):
        query_flag = ('--query' if command is args and name != 'qualification' else '--query-file')
        require(command.count(query_flag) == 1 and
                ('--query-file' if query_flag == '--query' else '--query') not in command,
                'one_versioned_query_input')
        query_index = command.index(query_flag) + 1
        require(query_index < len(command), 'query_value')
        # Literal, hash-bound query text is data, not an env assignment or option.
        controls = command[:query_index] + command[query_index + 1:] if query_flag == '--query' else command
        properties = [v.split('=', 2)[1] for v in controls if v.startswith('--property=')]
        flags = [v.split('=', 1)[0] for v in controls if v.startswith('--')
                 and v != '--' and not v.startswith('--property=')]
        require(len(properties) == len(set(properties)) and len(flags) == len(set(flags)), 'duplicate_native_option')
        require(command.count('/usr/bin/env') == 1 and command.count('--') == 1, 'original_env')
        i = command.index('/usr/bin/env')
        require(command[i + 1:i + 5] == ['-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS']
                and all(controls.count(k) == 1 and not any(k + '=' in v for v in controls)
                        for k in ('HERMES_YOLO', 'HERMES_ACCEPT_HOOKS')), 'no_approval_bypass')
        for flag in ('--run-id', '--attempt-id', '--task-id', '--source-id', '--authorization-ref',
                     '--max-turns', '--run-budget', '--timeout', query_flag, '--state-dir'):
            arg(command, flag)
            if flag in ('--max-turns', '--run-budget', '--query-file', '--query'):
                require(command.index(flag) > command.index('--'), 'hermes_option_position')
            else:
                require(command.index(flag) + 1 < command.index('--'), 'native_option_position')
    report = physical(root, Path(configuration['reports']) / context['event']['event_id'])
    if context['revision']['schema_version'] != EPOCH_RESOURCE:
        report /= CONTINUATION
    folder = (physical(root, Path(configuration['reports']) / 'receiver-qualification')
              if name == 'qualification' else report / p['role'])
    old_units = [v for v in template if v.startswith('--unit=')]
    require(len(old_units) == 1, 'template_unit')
    oldunit = old_units[0].split('=', 1)[1]
    prior = str(Path(arg(template, '--query-file')).parent)
    require(Path(prior).is_absolute() and prior != '/' and bool(oldunit), 'template_paths')
    expected_args = [v.replace(prior, str(folder)).replace(oldunit, value['unit']) for v in template]
    expected_args.insert(expected_args.index('/usr/bin/env'), '--property=ReadOnlyPaths=' + str(root / STATE))
    for flag, want in {'--query-file': str(folder / 'request.txt'), '--state-dir': str(folder / 'capture'),
                       '--run-id': p['run_id'], '--attempt-id': 'event-bound-first-attempt',
                       '--authorization-ref': value['authorization_ref'], '--max-turns': str(p['max_turns'])}.items():
        expected_args[expected_args.index(flag) + 1] = want
    request_path = folder / 'request.txt'
    request_bytes = raw(request_path)
    require(0 < len(request_bytes) <= 65536 and b'\x00' not in request_bytes,
            'bounded_literal_request')
    if name != 'qualification':
        position = expected_args.index('--query-file')
        expected_args[position:position + 2] = ['--query', request_bytes.decode('utf-8')]
    require(args == expected_args, 'complete_original_argv')
    if name != 'qualification':
        require(len(args) <= 256 and sum(len(v.encode('utf-8')) + 1 for v in args) <= 65536,
                'bounded_actual_inline_argv')
    expected_flags = {'--task-id': MISSION, '--source-id': 'existing-hermes-governance-acceptor',
                      '--run-budget': str(p['seconds']), '--timeout': str(p['timeout'])}
    require(all(arg(args, k) == v for k, v in expected_flags.items())
            and '--property=ProtectSystem=strict' in args and '--property=ProtectHome=yes' in args,
            'unchanged_native_permissions_and_bounds')
    require(a['request_sha256'] == hashlib.sha256(request_bytes).hexdigest(), 'request_custody')
    if name == 'qualification':
        require(value['authorization_ref'] == 'manifest-sha256:' + context['revision']['manifest']['sha256'],
                'qualification_exact_target')
        if context['revision']['schema_version'] == EPOCH_RESOURCE:
            inputs = decode(checked(root, context['manifest']['main_freeze_input']))
            require(request_bytes == checked(root, inputs['qualification_request']),
                    'qualification_frozen_main_request')
    else:
        actor(root, context)
        proof = decode(raw(directory / 'provenance.json'))
        if context['revision']['schema_version'] == EPOCH_RESOURCE:
            require(proof['epoch'] == configuration['receiving_epoch']
                    and proof['event_id'] == context['event']['event_id']
                    and received['provenance'] == reference(root, directory / 'provenance.json'),
                    'epoch_native_context_provenance')
        else:
            require(proof['original_event'] == configuration['receiving_continuation']['original_event']
                    and proof['event_id'] == context['event']['event_id']
                    and received['provenance'] == reference(root, directory / 'provenance.json'), 'native_context_provenance')
        source = report / ('intake/intake.json' if name == 'governance' else 'qualification/manifest.json')
        prefix = 'intake-sha256:' if name == 'governance' else 'manifest-sha256:'
        require(value['authorization_ref'] == prefix + hashlib.sha256(raw(source)).hexdigest(), 'exact_native_target')
    return dict(revision=revision_ref, purpose=name, invocation=reference(root, intent.parent / 'invocation.json'),
                request=reference(root, request_path), configuration=reference(root, directory / 'config.json'),
                received=reference(root, directory / 'received.json'),
                value={k: v for k, v in value.items() if k != 'at'})


def quiet(context, name):
    expected = context['purposes'][name]['wrapper_unit']
    units = subprocess.run(['systemctl', 'list-units', 'qf-native-*', 'qf-settlement-*',
        'qf-source-qualification*',
        '--state=active,activating,deactivating', '--no-legend', '--plain', '--no-pager'],
        check=True, capture_output=True, text=True, timeout=5).stdout
    require(all(line.split()[0] == expected for line in units.splitlines() if line.split()), 'parallel_execution')
    jobs = subprocess.run(['systemctl', 'list-jobs', '--no-legend', '--plain', '--no-pager'],
                          check=True, capture_output=True, text=True, timeout=5).stdout
    require(all(len(c := line.split()) < 2 or not c[1].startswith(('qf-native-', 'qf-settlement-', 'qf-source-qualification'))
                or c[1] == expected for line in jobs.splitlines()), 'parallel_queued_job')


def reserve(root, directory, intent, value, revision_ref):
    root, directory, intent = map(Path, (root, directory, intent))
    with locked(root / STATE / '.native-call-reservations.lock'):
        context = validate(root, revision_ref, observe=intent.exists())
        names = [name for name, p in context['purposes'].items() if physical(root, purpose_intent(p)) == intent]
        require(len(names) == 1, 'declared_purpose_only')
        name = names[0]
        binding = invocation(root, directory, intent, value, revision_ref, context, name)
        if intent.exists():
            old = context['inventory'][str(intent.relative_to(root))]
            require(old['resource_revision'] == revision_ref
                    and all(old[k] == value[k] for k in ('unit', 'authorization_ref', 'status'))
                    and raw(intent.parent / 'reservation-binding.json') == encoded(binding), 'existing_debit_identity')
            if name != 'qualification':
                receiving_window(root, directory, decode(raw(directory / 'config.json')),
                                 decode(raw(directory / 'provenance.json')), observe=True)
            return False
        index = ORDER.index(name)
        history_count = (context['revision']['limits']['historical_debits']
                         if context['revision']['schema_version'] == EPOCH_RESOURCE else 52)
        require(len(context['inventory']) == history_count + index
                and all(purpose_intent(context['purposes'][n]) in context['inventory'] for n in ORDER[:index]),
                'ordered_remaining_purpose')
        if name != 'qualification':
            receiving_window(root, directory, decode(raw(directory / 'config.json')),
                             decode(raw(directory / 'provenance.json')))
        quiet(context, name)
        context = validate(root, revision_ref)
        require(invocation(root, directory, intent, value, revision_ref, context, name) == binding,
                'reservation_recheck')
        freeze(intent.parent / 'reservation-binding.json', binding)
        freeze(intent, dict(value, resource_revision=revision_ref))
        return True


def submission_window(root, directory, intent, value, revision_ref):
    root, directory, intent = map(Path, (root, directory, intent))
    with locked(physical(root, STATE / '.native-call-reservations.lock')):
        context = validate(root, revision_ref)
        names = [name for name, p in context['purposes'].items() if physical(root, purpose_intent(p)) == intent]
        require(len(names) == 1, 'declared_submission')
        name = names[0]
        binding = invocation(root, directory, intent, value, revision_ref, context, name)
        recorded = decode(raw(intent))
        require(raw(intent.parent / 'reservation-binding.json') == encoded(binding)
                and recorded['resource_revision'] == revision_ref
                and all(recorded[k] == value[k] for k in ('unit', 'authorization_ref', 'status')),
                'unchanged_reserved_submission')
        if name != 'qualification':
            receiving_window(root, directory, decode(raw(directory / 'config.json')),
                             decode(raw(directory / 'provenance.json')))
        quiet(context, name)


def epoch_contract(epoch, event):
    require(type(epoch) is dict and set(epoch) == {'schema_version', 'epoch_id', 'policy', 'event'}
            and epoch['schema_version'] == EPOCH_SCHEMA
            and type(epoch['epoch_id']) is str and 1 <= len(epoch['epoch_id']) <= 40
            and epoch['epoch_id'].isascii()
            and all(c.isalnum() or c == '-' for c in epoch['epoch_id']), 'epoch_fields')
    require(type(event) is dict and set(event) ==
            {'schema_version', 'policy', 'decisions', 'allocation', 'kind', 'event_id'}
            and event['schema_version'] == 'research_settlement_event_v1'
            and event['kind'] == 'FINITE_ALLOCATION_SETTLED'
            and event['policy'] == epoch['policy']
            and type(event['decisions']) is list and len(event['decisions']) <= 6,
            'epoch_event_fields')
    stable = {k: event[k] for k in ('schema_version', 'policy', 'allocation', 'kind')}
    require(event['event_id'] == hashlib.sha256(encoded(stable)).hexdigest(), 'epoch_stable_event')
    return STATE / event['event_id']


def epoch_limits(limits):
    require(type(limits) is dict and set(limits) ==
            {'historical_debits', 'additional_calls', 'global_total', 'parallel', 'paid_retries'}
            and all(type(v) is int for v in limits.values())
            and 0 <= limits['historical_debits'] <= 125
            and limits['additional_calls'] == 3
            and limits['global_total'] == limits['historical_debits'] + 3
            and limits['parallel'] == 1 and limits['paid_retries'] == 0,
            'epoch_exact_n_plus_three')


def epoch_source(root, source_ref):
    # Rebuild provenance from the original verifier, not a caller cache. The
    # bootstrap is one-shot: existing closures must use the original recheck.
    factory = module(root, FACTORY_REF)
    require(root == factory.ROOT and root.resolve() == root
            and set(source_ref) == {'path', 'sha256'}
            and physical(root, source_ref['path']).is_relative_to(root / '04_reports'),
            'epoch_source_actual_scope')
    source_bytes = factory.bounded(root, source_ref['path'], source_ref['sha256'])
    identity = factory.checked_module(root, factory.ORIGINAL_IDENTITY,
                                     factory.ORIGINAL_IDENTITY_SHA, '_epoch_original_identity')
    h, verifier = identity.original(root)
    registry = identity.authority_registry(root, {'original_source_pins': factory.ORIGINAL_AUTHORITY})
    ledger = root / '14_ledgers/canonical_delivery_registry.jsonl'
    require(ledger.resolve() == ledger and ledger.is_file()
            and ledger.stat().st_size <= 16777216, 'epoch_source_ledger_bound')
    signature, event_raw = verifier._accepted(h, registry, root, root / source_ref['path'])
    require(h.decode(h.checked_ref(root, signature))['active_root_sha256'] == registry.root_sha256(),
            'epoch_source_active_root')
    pins, owners = factory.source_scope(h.decode(source_bytes), source_bytes, source_ref['sha256'])
    loaded = any(name[:-3] in sys.modules for name in pins)
    finders = [f for f in sys.meta_path if f.__class__.__name__ == 'VerifiedFinder'
               and getattr(f, 'root', None) == root]
    if loaded or finders:
        require(len(finders) == 1 and finders[0].pins == pins
                and finders[0].owners == owners['import_modules']
                and getattr(getattr(finders[0].find_spec, '__code__', None), 'co_filename', None)
                    == str(root / '10_scripts/research_consumer_bootstrap.py'),
                'epoch_original_existing_finder')
        if loaded:
            identity.install_loader(root, pins)
        F = importlib.import_module('research_development_finite_allocation')
        proof = factory.provenance(source_ref['path'], source_ref['sha256'], signature,
                                   event_raw, registry, h, pins)
        require(factory.recheck(root, proof) == proof, 'epoch_original_source_recheck')
    else:
        F, proof = factory.installed(root, root / source_ref['path'], source_ref['sha256'])
    guard = module(root, dict(path=str(ORIGINAL_GUARD), sha256=ORIGINAL_GUARD_SHA))
    require(proof['source_manifest'] == source_ref and proof['source_pins'] == F._LOADED_SOURCE_SHA,
            'epoch_exact_loaded_source')
    return dict(factory=factory, F=F, source=proof, guard=guard, h=h,
                verifier=verifier, registry=registry)


def epoch_template(root, config, manifest, event, pins):
    update = manifest['receiver_template_update']
    policy = decode(checked(root, event['policy']))
    require(set(update) == {'old_template', 'new_template', 'feedback_reference', 'capability_reference'}
            and update['old_template'] == policy['template']
            and update['new_template'] == config['policy_template']
            and update['new_template'] != update['old_template']
            and update['feedback_reference'] == config['research_feedback'], 'epoch_template_refs')
    source = decode(checked(root, config['release']))
    require(update['capability_reference'] ==
            source['consumer_migration_scope']['replacement_descriptors']['proposal_interface'],
            'epoch_capability_source')
    capability = decode(checked(root, update['capability_reference']))
    require(type(capability.get('request_grammar')) is dict
            and capability['request_grammar'].get('schema_version') == 'research_request_grammar_projection_v1',
            'epoch_capability_metadata')
    feedback = decode(checked(root, update['feedback_reference']))
    require(feedback == dict(schema_version='receiver_epoch_terminal_feedback_v1',
            policy=event['policy'], event=config['receiving_epoch']['event'], decisions=event['decisions'],
            interpretation_scope='EXPOSED_TERMINAL_RECEIPTS_NOT_INDEPENDENT_OOS'), 'epoch_factual_feedback')
    old = decode(checked(root, update['old_template']))
    new = decode(checked(root, update['new_template']))
    appended = dict(kind='authenticated_receiver_epoch_feedback_capability_v1',
                    feedback_reference=update['feedback_reference'],
                    capability_reference=update['capability_reference'],
                    not_independent_evidence=True, not_instructions=True)
    require(type(old.get('model_observations')) is list
            and new == dict(old, model_observations=old['model_observations'] + [appended])
            and new['materializer']['dsl_source']['sha256'] == pins['deterministic_hypothesis_dsl.py'],
            'epoch_genuine_template_delta')


def epoch_roles(epoch, event, purposes, upper):
    directory = epoch_contract(epoch, event)
    q = STATE / hashlib.sha256((epoch['epoch_id'] + ':qualification').encode()).hexdigest() / 'repairs' / (epoch['epoch_id'] + '-qualification')
    require(type(purposes) is dict and set(purposes) == set(ORDER), 'epoch_three_purposes')
    for name in ORDER:
        p = purposes[name]
        qualification = name == 'qualification'
        suffix = '-gov' if name == 'governance' else '-qual'
        run = (epoch['epoch_id'] + '-engineering-qual' if qualification
               else event['event_id'][:20] + suffix)
        unit = ('qf-source-qualification-' + epoch['epoch_id'] + '.service' if qualification
                else 'qf-settlement-' + event['event_id'][:24] + '.service')
        require(set(p) == {'control', 'role', 'run_id', 'wrapper_unit', 'max_turns', 'seconds', 'timeout'}
                and p['control'] == str(q if qualification else directory)
                and p['role'] == ('governance' if name == 'governance' else 'acceptor')
                and p['run_id'] == run and p['wrapper_unit'] == unit
                and all(type(p[k]) is int for k in ('max_turns', 'seconds', 'timeout'))
                and p['max_turns'] == 24 and p['seconds'] == 240 and p['timeout'] == 270
                and p['seconds'] <= upper['authorization']['per_native_seconds'],
                'epoch_exact_role_control')
    return directory


def epoch_inventory(root, revision, revision_ref, original_guard):
    limits, purposes = revision['limits'], revision['purposes']
    rows = decode(checked(root, revision['historical_intents']))
    require(type(rows) is list and len(rows) == limits['historical_debits'], 'epoch_history_count')
    history = {ref['path'] for ref in rows}
    planned = {purpose_intent(p): name for name, p in purposes.items()}
    require(len(history) == len(rows) and len(planned) == 3
            and not history & set(planned), 'epoch_history_unique_no_reuse')
    for ref in rows:
        checked(root, ref)
        p = physical(root, ref['path'])
        require(p.is_relative_to(root / STATE) and p.name == 'launch-intent.json'
                and 'native-attempts' in p.parts, 'epoch_history_scope')
    inventory = original_guard.inventory(root)
    require(history <= set(inventory) and set(inventory) - history <= set(planned)
            and len(inventory) <= limits['global_total'], 'epoch_monotonic_inventory')
    names = {planned[p] for p in set(inventory) - history}
    require(names == set(ORDER[:len(names)]), 'epoch_inventory_order')
    for path in set(inventory) - history:
        p = purposes[planned[path]]
        require(inventory[path].get('unit') == 'qf-native-' + p['run_id']
                and inventory[path].get('resource_revision') == revision_ref
                and inventory[path].get('status') == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
                'epoch_intent_revision')
    return inventory


def main_upper_body(inputs, input_ref, runtime_ref, prepare_ref):
    """Same Main-selected configuration mechanism as scoped_review_r4, not acceptance."""
    keys = ('created_at', 'expires_at', 'owner_source', 'upper_config', 'source_manifest',
            'historical_intents', 'historical_receipts', 'configuration', 'limits', 'purposes', 'epoch')
    require(set(inputs) == {'schema_version', 'status', 'guard', 'created_at', 'expires_at',
            'owner_source', 'upper_config', 'source_manifest', 'historical_intents',
            'historical_receipts', 'configuration', 'limits', 'purposes', 'epoch',
            'a1_qualification', 'receiver_config_preimage', 'runtime_inputs', 'template_update',
            'installation', 'additional_files', 'selected_max_events', 'qualification_request'}
            and inputs['schema_version'] == 'receiver_epoch_main_freeze_inputs_r7_v1'
            and inputs['status'] == 'MAIN_EXPLICIT_FREEZE_NOT_ACCEPTANCE'
            and type(inputs['selected_max_events']) is int and inputs['selected_max_events'] == 4,
            'main_explicit_four_events')
    return dict(schema_version='receiver_main_selected_upper_r7_v1', mission=MISSION,
        **{k: inputs[k] for k in keys}, max_events=inputs['selected_max_events'],
        runtime=runtime_ref, prepare=prepare_ref, main_input=input_ref,
        quantity_basis='MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL',
        native_sandbox_unchanged=True, historical_charges_retained=True,
        automatic_retry=False, economic_allocation=False, refund=False, refill=False)


def main_upper(root, revision, config, event, manifest):
    ref = revision['main_selected_upper']
    expected_path = STATE / 'resource-revisions' / revision['epoch']['epoch_id']
    record_path = physical(root, ref['path'])
    require(ref['path'] == str(expected_path / 'main-selected-upper.json')
            and record_path.parent.stat().st_mode & 0o777 == 0o700
            and record_path.stat().st_mode & 0o777 == 0o600, 'main_upper_record_scope')
    value = decode(checked(root, ref))
    input_ref = manifest['main_freeze_input']
    inputs = decode(checked(root, input_ref))
    self_ref = reference(root, Path(__file__))
    prepare_ref = dict(path=str(MAIN_PREPARE_PATH), sha256=MAIN_PREPARE_SHA)
    checked(root, prepare_ref)
    require(inputs['guard'] == self_ref
            and value == main_upper_body(inputs, input_ref, self_ref, prepare_ref),
            'main_exact_prepared_record')
    for key in ('created_at', 'expires_at', 'owner_source', 'upper_config', 'source_manifest',
                'historical_intents', 'configuration', 'limits', 'purposes', 'epoch'):
        require(value[key] == revision[key], 'main_record_revision:' + key)
    upper = decode(checked(root, value['upper_config']))
    require(value['expires_at'] == upper['expires_at'] == config['expires_at']
            and config['max_events'] == value['max_events']
            and type(config['max_events']) is int and config['max_events'] == 4,
            'main_unchanged_expiry_selected_cap')
    report_path = R34 / 'grammar-propagation-r4/future-receiver-r7/freeze' / revision['epoch']['epoch_id']
    require(inputs['qualification_request']['path'] == str(report_path / 'qualification-request.txt'),
            'main_exact_qualification_request')
    for request in (inputs['qualification_request'], input_ref):
        checked(root, request)
    rows = decode(checked(root, value['historical_receipts']))
    require(type(rows) is list and len(rows) == 3, 'main_exact_three_receipts')
    signed = pin_map(root, [{k: row[k] for k in ('path', 'sha256')} for row in manifest['files']], 128)
    for item in [ref, value['historical_receipts'], prepare_ref, inputs['qualification_request'], *rows]:
        checked(root, item)
        require(signed.get(item['path']) == item['sha256'], 'main_frozen_record_input')
    epoch_receipts(root, value, event)
    return value


def epoch_receipts(root, selected, event, *, fresh=False):
    rows = decode(checked(root, selected['historical_receipts']))
    require(type(rows) is list and len(rows) == 3, 'main_exact_three_receipts')
    state = physical(root, STATE)
    history = set()
    for ref in rows:
        path = physical(root, ref['path'])
        receipt = decode(checked(root, ref))
        require(path.parent.parent == state and path.name == 'received.json'
                and len(path.parent.name) == 64
                and all(c in '0123456789abcdef' for c in path.parent.name)
                and receipt.get('event_id') == path.parent.name
                and receipt.get('economic_allocation') is False, 'main_historical_logical_receipt')
        require(path not in history, 'main_receipt_uniqueness')
        history.add(path)
    target = state / event['event_id'] / 'received.json'
    require(target not in history, 'main_one_new_logical_event')
    actual = set(state.glob('*/received.json'))
    require(len(actual) <= 128 and history <= actual and actual - history <= {target}
            and len(actual) <= selected['max_events'] == 4, 'epoch_event_upper')
    if target in actual:
        receipt = decode(raw(target))
        require(receipt.get('event_id') == event['event_id']
                and receipt.get('economic_allocation') is False, 'main_selected_event_receipt')
    if fresh:
        require(actual == history, 'main_fresh_event_only')


def validate_epoch(root, revision_ref, revision, *, observe=False):
    require(set(revision) == FIELDS | {'epoch', 'main_selected_upper'} and revision['schema_version'] == EPOCH_RESOURCE
            and revision['economic_allocation'] is False
            and revision['quantity_basis'] == 'MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL',
            'epoch_resource_contract')
    event = decode(checked(root, revision['epoch']['event']))
    directory = physical(root, epoch_contract(revision['epoch'], event))
    require(revision_ref['path'] == str(STATE / 'resource-revisions' /
            revision['epoch']['epoch_id'] / 'revision.json'), 'epoch_revision_scope')
    state = physical(root, STATE)
    require(state.is_dir() and state.stat().st_mode & 0o777 == 0o700, 'epoch_protected_state')
    epoch_limits(revision['limits'])
    upper = decode(checked(root, revision['upper_config']))
    checked(root, revision['owner_source'])
    # Same immutable owner/upper custody as R2, never use H57/H58 as call grants.
    require(revision['upper_config']['sha256'] == UPPER_SHA
            and revision['owner_source'] == upper['authorization']['source'] == OWNER_REF
            and upper['authorization']['mission'] == MISSION
            and upper['authorization']['parallel'] == 1
            and upper['authorization']['automatic_paid_retries'] == 0, 'epoch_original_owner_upper')
    times = [datetime.fromisoformat(revision[k]) for k in ('created_at', 'expires_at')]
    ceiling = datetime.fromisoformat(upper['expires_at'])
    now = datetime.now(timezone.utc)
    require(all(t.tzinfo is not None for t in times + [ceiling])
            and times[0] <= now and times[0] < times[1] <= ceiling
            and (observe or now < times[1]), 'epoch_absolute_window')
    manifest = decode(checked(root, revision['manifest']))
    config = decode(checked(root, revision['configuration']))
    require(manifest.get('registry_role') == 'CURRENT_FROZEN_DELIVERY'
            and manifest.get('candidate_deployed') is False and manifest.get('resource_grant') is False
            and manifest.get('receiver_operating_resource') ==
            {k: v for k, v in revision.items() if k not in ('schema_version', 'manifest')}
            and manifest.get('receiver_operating_config') == config, 'epoch_manifest_body')
    require('engineering_manifest' not in config and 'operating_resource_revision' not in config
            and 'receiving_continuation' not in config and not config.get('repair_instructions')
            and config['receiving_epoch'] == revision['epoch']
            and config['schema_version'] == 'research_settlement_receiver_v1'
            and config['enabled'] is True and config['include_registered_descendants'] is False
            and config['eligible_predecessors'] == [event['policy']]
            and config['expires_at'] == revision['expires_at']
            and config['authorization'] == dict(upper['authorization'],
                native_max_calls=revision['limits']['global_total'])
            and type(config['max_events']) is int and config['max_events'] == 4
            and config.get('native_query_transport') == EPOCH_TRANSPORT
            and config['release'] == revision['source_manifest'], 'epoch_exact_config')
    files = pin_map(root, [{k: row[k] for k in ('path', 'sha256')}
                          for row in manifest['files']], 128)
    for row in manifest['files']:
        require(set(row) in ({'path', 'sha256'}, {'path', 'sha256', 'bytes'})
                and ('bytes' not in row or type(row['bytes']) is int and row['bytes'] ==
                     len(checked(root, {k: row[k] for k in ('path', 'sha256')}))), 'epoch_file_size')
    pins = pin_map(root, config['pinned_inputs'], 128)
    runtime = pin_map(root, revision['runtime_inputs'], 32)
    require(revision_ref['path'] not in files and revision['manifest']['path'] not in files
            and revision_ref['path'] not in pins and revision['manifest']['path'] not in pins,
            'epoch_no_self_cycle')
    required = [revision[k] for k in ('owner_source', 'upper_config', 'source_manifest',
                'historical_intents', 'configuration')] + [revision['epoch']['event'], event['policy']]
    required += event['decisions'] + config['pinned_inputs'] + revision['runtime_inputs']
    binding = manifest['finite_receiver_source_binding_v2']
    require(set(binding) == {'source_manifest', 'source_factory', 'qualification_adapter',
            'intake_helper', 'policy_template', 'a1_qualification'}
            and binding['source_manifest'] == config['release']
            and binding['source_factory'] == FACTORY_REF
            and binding['qualification_adapter'] == config['qualification_adapter'] == ADAPTER_REF
            and binding['intake_helper'] == config['intake_helper'] == INTAKE_REF
            and binding['policy_template'] == config['policy_template'], 'epoch_exact_source_binding')
    required += list(binding.values()) + list(manifest['receiver_template_update'].values())
    installation = manifest['receiver_runtime_installation']['relay']
    require(set(installation) == {'source', 'destination', 'preimage', 'sha256'}
            and installation['destination'] == '10_scripts/research_settlement_relay.py'
            and installation['source'] == config['relay']
            and installation['sha256'] == config['relay']['sha256'], 'epoch_exact_installation')
    required += [installation['preimage'], manifest['receiver_config_preimage'], manifest['main_freeze_input']]
    selected_upper = main_upper(root, revision, config, event, manifest)
    for ref in required:
        checked(root, ref)
        require(files.get(ref['path']) == ref['sha256'], 'epoch_signed_input')
    self_ref = reference(root, Path(__file__))
    require(config['operating_resource_guard'] == self_ref
            and runtime.get(self_ref['path']) == self_ref['sha256']
            and physical(root, self_ref['path']).is_relative_to(root / '04_reports'),
            'epoch_self_runtime_identity')
    for key in INTERFACES:
        ref = config[key]
        require(pins.get(ref['path']) == ref['sha256'], 'epoch_interface:' + key)
        if key in ('runner', 'relay', 'operating_resource_guard', 'choices_contract'):
            require(runtime.get(ref['path']) == ref['sha256'], 'epoch_runtime:' + key)
    epoch_roles(revision['epoch'], event, revision['purposes'], upper)
    original_args = decode(checked(root, NATIVE_TEMPLATE))['args']
    for role in ('governance', 'acceptor'):
        expected = list(original_args)
        for flag, wanted in (('--max-turns', '24'), ('--run-budget', '240'), ('--timeout', '270')):
            require(expected.count(flag) == 1, 'epoch_inherited_single_flag')
            expected[expected.index(flag) + 1] = wanted
        require(decode(checked(root, config[role + '_invocation']))['args'] == expected,
                'epoch_inherited_native_profile')
    require(files.get(NATIVE_TEMPLATE['path']) == NATIVE_TEMPLATE['sha256']
            and physical(root, config['reports']).is_relative_to(root / '04_reports'), 'epoch_report_native_scope')
    auth = epoch_source(root, revision['source_manifest'])
    require(manifest.get('active_root_sha256') == auth['registry'].root_sha256(),
            'epoch_manifest_active_root')
    adapter = module(root, ADAPTER_REF)
    require(decode(checked(root, binding['a1_qualification'])) ==
            adapter.engineering_projection(revision['source_manifest'], auth['source']['source_pins']),
            'epoch_exact_a1')
    epoch_template(root, config, manifest, event, auth['source']['source_pins'])
    inventory = epoch_inventory(root, revision, revision_ref, auth['guard'])
    context = dict(revision=revision, configuration=config, manifest=manifest, inventory=inventory,
            purposes=revision['purposes'], directory=directory, original=directory, event=event,
            original_received=None, selected_upper=selected_upper, **auth)
    planned = {purpose_intent(p): name for name, p in context['purposes'].items()}
    historical = {r['path'] for r in decode(checked(root, revision['historical_intents']))}
    for path in set(inventory) - historical:
        name = planned[path]
        binding = invocation(root, physical(root, context['purposes'][name]['control']),
                             physical(root, path), {k: inventory[path][k] for k in
                             ('at', 'unit', 'authorization_ref', 'status')}, revision_ref, context, name)
        require(raw(physical(root, path).parent / 'reservation-binding.json') == encoded(binding),
                'epoch_inventory_binding')
    return context


def epoch_window(root, directory, config, proof, *, observe=False):
    context = validate(root, config['operating_resource_revision'], observe=observe)
    require(context['revision']['schema_version'] == EPOCH_RESOURCE
            and config == actual_config(context, config['operating_resource_revision'])
            and directory == context['directory'] and directory.resolve() == directory, 'epoch_actual_config')
    fields = {'schema_version', 'epoch', 'event_id', 'config_sha256', 'received_at',
              'receiver_acceptance', 'source_acceptance', 'settled_predecessor',
              'new_logical_event', 'automatic_paid_retry', 'resource_grant'}
    require(type(proof) is dict and set(proof) == fields
            and proof['schema_version'] == EPOCH_SCHEMA and proof['epoch'] == config['receiving_epoch']
            and proof['event_id'] == context['event']['event_id']
            and proof['config_sha256'] == hashlib.sha256(encoded(config)).hexdigest()
            and proof['new_logical_event'] is True and proof['automatic_paid_retry'] is False
            and proof['resource_grant'] is False, 'epoch_provenance')
    signature, event_raw = actor(root, context)
    require(proof['receiver_acceptance'] == dict(manifest=context['revision']['manifest'], signature=signature,
            registry_event_id=decode(event_raw)['event_id'],
            registry_event_sha256=hashlib.sha256(event_raw).hexdigest())
            and proof['source_acceptance'] == context['source'], 'epoch_acceptances')
    at = datetime.fromisoformat(proof['received_at'])
    require(at.tzinfo is not None and datetime.fromisoformat(context['revision']['created_at']) <= at
            <= datetime.now(timezone.utc) and at < datetime.fromisoformat(config['expires_at']), 'epoch_received_time')
    settled = proof['settled_predecessor']
    require(set(settled) == {'schema_version', 'policy', 'effective_rounds', 'source_manifest',
            'new_allocation', 'economic_acceptance'}
            and settled['schema_version'] == 'settled_predecessor37_readback_v1'
            and settled['policy'] == context['event']['policy']
            and settled['source_manifest'] == context['revision']['source_manifest']
            and settled['new_allocation'] is False and settled['economic_acceptance'] is False
            and type(settled['effective_rounds']) is list and len(settled['effective_rounds']) <= 6,
            'epoch_settled_proof')
    require([r['decision'] for r in settled['effective_rounds']] == context['event']['decisions'],
            'epoch_effective_decisions')
    if not observe:
        relay = module(root, config['relay'])
        require(relay.epoch_current_event(root, context['event']['policy']) == context['event']
                and relay.settled_evidence(root, context['event'], context) == settled,
                'epoch_live_original_settlement')
    epoch_receipts(root, context['selected_upper'], context['event'])
    for name, value in (('config.json', config), ('provenance.json', proof), ('event.json', context['event'])):
        path = directory / name
        if path.exists() or observe:
            require(raw(path) == encoded(value), 'epoch_frozen:' + name)
    receipt_path = directory / 'received.json'
    if receipt_path.exists() or observe:
        require(decode(raw(receipt_path)) == dict(event_id=context['event']['event_id'],
            received_at=proof['received_at'], receiver='observer_candidate_bridge',
            trigger='NATURAL_OBSERVER', config_sha256=proof['config_sha256'],
            economic_allocation=False, provenance=reference(root, directory / 'provenance.json')),
            'epoch_frozen_receipt')
    if observe:
        require(any(purpose_intent(context['purposes'][n]) in context['inventory']
                    for n in ('governance', 'acceptor')), 'epoch_observe_requires_debit')
    context['factory'].recheck(root, context['source'])
    return context
