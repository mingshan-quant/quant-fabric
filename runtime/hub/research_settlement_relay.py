"""Existing observer's bounded settlement receiver, not a task/allocation writer."""
import contextlib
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
CONFIG = '09_configs/research_settlement_receiver.json'
# Native acceptors may write 14_ledgers/04_reports, never this control custody.
STATE = '09_configs/research_settlement_receiver_state'
TERMINAL = {'BUDGET_COMPLETE', 'PROGRAM_COMPLETE', 'PROGRAM_EXPIRED'}
CONTINUATION = 'receiver-source-r34'
CONTINUATION_SCHEMA = 'settlement_receiving_continuation37_v1'
BASE_RELAY_SHA256 = '47005ecde50b2eea10798ad09f6595f6b63c90967a33649dfd2ce724d26e74d5'
R34 = ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
       'r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/')
ADAPTER_PIN = 'cb147bba055a33475df598b606f816e2eabbfeeb19af1e6f122c9f69ea0a180a'
FACTORY_PIN = 'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211'
FINITE_PIN = 'faea522e5393ae78e0b8eb7d8b0fd577bce411063dcef6cd588c48259a78238c'
CANDIDATE_RELAY = R34 + 'relay-continuation-r37/research_settlement_relay_r37.py'
INSTALLED_RELAY = '10_scripts/research_settlement_relay.py'


def require(ok, message):
    if not ok:
        raise ValueError('settlement_receiver:' + message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'duplicate_json_key')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'nonfinite_json'))


def physical(root, rel):
    rel = Path(rel)
    require(not rel.is_absolute() and '..' not in rel.parts, 'path_scope')
    path = root / rel
    require(path.resolve() == path and path.is_relative_to(root), 'symlink_or_escape')
    return path


def raw(path, limit=2097152):
    require(path.is_file() and path.resolve() == path and path.stat().st_size <= limit, 'file_bound:' + str(path))
    with path.open('rb') as stream:
        value = stream.read(limit + 1)
    require(len(value) <= limit, 'read_bound')
    return value


def checked(root, ref):
    require(set(ref) == {'path', 'sha256'}, 'reference_fields')
    value = raw(physical(root, ref['path']))
    require(sha(value) == ref['sha256'], 'hash:' + ref['path'])
    return value


def freeze(path, value):
    data = value if isinstance(value, bytes) else encoded(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(raw(path) == data, 'immutable_conflict:' + str(path))
        return
    temp = path.with_name(path.name + '.tmp-' + str(os.getpid()))
    try:
        with temp.open('xb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        temp.unlink(missing_ok=True)


@contextlib.contextmanager
def locked(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def now():
    return datetime.now(timezone.utc).isoformat()


def reference(root, path):
    return {'path': str(path.relative_to(root)), 'sha256': sha(raw(path))}


def pinned_module(root, ref, name):
    value = types.ModuleType(name)
    value.__file__ = str(physical(root, ref['path']))
    exec(compile(checked(root, ref), value.__file__, 'exec', dont_inherit=True), value.__dict__)
    return value


def receiving_authority(root, config):
    """Original signatures first, exact config binding, no resource authority."""
    require(root == ROOT and root.resolve() == root, 'continuation_actual_root')
    mode = config['receiving_continuation']
    require(set(mode) == {'schema_version', 'context_name', 'original_event', 'original_received'}
            and mode['schema_version'] == CONTINUATION_SCHEMA
            and mode['context_name'] == CONTINUATION, 'continuation_fields')
    original = physical(root, mode['original_event']['path']).parent
    require(original.parent == physical(root, STATE) and len(original.name) == 64
            and all(c in '0123456789abcdef' for c in original.name)
            and mode['original_event']['path'] == str((original / 'event.json').relative_to(root))
            and mode['original_received']['path'] == str((original / 'received.json').relative_to(root)),
            'continuation_original_scope')
    frozen = decode(checked(root, mode['original_event']))
    received = decode(checked(root, mode['original_received']))
    require(set(frozen) == {'schema_version', 'policy', 'decisions', 'allocation', 'kind', 'event_id'}
            and frozen['schema_version'] == 'research_settlement_event_v1'
            and frozen['kind'] == 'FINITE_ALLOCATION_SETTLED', 'continuation_original_schema')
    stable = {k: frozen[k] for k in ('schema_version', 'policy', 'allocation', 'kind')}
    require(sha(encoded(stable)) == frozen['event_id'] == received['event_id'] == original.name
            and received['trigger'] == 'NATURAL_OBSERVER'
            and received['economic_allocation'] is False, 'continuation_logical_identity')
    old_at = datetime.fromisoformat(received['received_at'])
    require(old_at.tzinfo is not None and old_at <= datetime.now(timezone.utc), 'original_receiving_time')
    checked(root, frozen['policy'])
    require(type(frozen['decisions']) is list and len(frozen['decisions']) <= 6, 'original_decision_bound')
    for ref in frozen['decisions']:
        checked(root, ref)
    # This receiving revision cannot be a retry of an already launched old job.
    require(not any((original / name).exists() for name in
                    ('config.json', 'launch-intent.json', 'completion.json', 'registration-intent.json'))
            and not (original / 'native-attempts').exists()
            and not any(p.parents[2].name != CONTINUATION
                        for p in original.glob('repairs/*/native-attempts/*/launch-intent.json')),
            'continuation_prelaunch_only')
    directory = original / 'repairs' / CONTINUATION
    require(directory.resolve() == directory, 'continuation_physical_directory')
    require(not config.get('repair_instructions'), 'continuation_not_id_correction')

    adapter = pinned_module(root, {'path': R34 + 'qualification_adapter34.py',
                                   'sha256': ADAPTER_PIN}, '_relay37_original_adapter')
    identity = adapter._module(root / adapter.IDENTITY_PATH, adapter.IDENTITY_SHA)
    h, _ = identity.original(root)
    registry = identity.authority_registry(root, {'original_source_pins': adapter.AUTHORITY_PINS})
    manifest_ref = config['engineering_manifest']
    manifest_path = physical(root, manifest_ref['path'])
    require(manifest_path.is_relative_to(root / '04_reports'), 'receiver_manifest_report_scope')
    manifest_raw = checked(root, manifest_ref)
    sig, event_raw = adapter._accepted(h, registry, root, manifest_path)
    signature = decode(checked(root, sig))
    require(signature['manifest_sha256'] == sha(manifest_raw)
            and signature['active_root_sha256'] == registry.root_sha256(), 'signed_receiver_exact_bytes')
    manifest = decode(manifest_raw)
    require(manifest['registry_role'] == 'CURRENT_FROZEN_DELIVERY', 'receiver_manifest_role')
    scope = manifest['settlement_receiving_continuation_v1']
    require(set(scope) == {'schema_version', 'context_name', 'original_event',
                          'original_received', 'receiver_config'}
            and {k: scope[k] for k in mode} == mode, 'signed_receiving_scope')
    require(physical(root, scope['receiver_config']['path']).is_relative_to(root / '04_reports'),
            'receiver_snapshot_report_scope')
    snapshot_raw = checked(root, scope['receiver_config'])
    snapshot = decode(snapshot_raw)
    revision_ref = config['operating_resource_revision']
    require('engineering_manifest' not in snapshot and 'operating_resource_revision' not in snapshot
            and type(snapshot['pinned_inputs']) is list
            and manifest_ref['path'] != revision_ref['path']
            and all(ref['path'] not in (manifest_ref['path'], revision_ref['path'])
                    for ref in snapshot['pinned_inputs']), 'acyclic_receiver_snapshot')
    require(snapshot_raw == encoded(snapshot)
            and encoded(manifest.get('receiver_operating_config')) == snapshot_raw,
            'signed_receiver_operating_config')
    expected = dict(snapshot, engineering_manifest=manifest_ref, operating_resource_revision=revision_ref,
                    pinned_inputs=snapshot['pinned_inputs'] + [manifest_ref, revision_ref])
    require(encoded(config) == encoded(expected), 'signed_receiver_actual_config')
    require(physical(root, revision_ref['path']).is_relative_to(root / STATE / 'resource-revisions'),
            'receiver_revision_protected_scope')
    revision_raw = checked(root, revision_ref)
    revision = decode(revision_raw)
    require(revision.get('schema_version') == 'receiver_source_continuation_resource_v1'
            and revision.get('manifest') == manifest_ref, 'receiver_revision_manifest_binding')
    require(encoded(manifest.get('receiver_operating_resource')) ==
            encoded({k: v for k, v in revision.items() if k not in ('schema_version', 'manifest')}),
            'signed_receiver_resource_body')
    require(revision.get('configuration') == scope['receiver_config']
            and revision.get('source_manifest') == config['release']
            and revision.get('expires_at') == config['expires_at'], 'receiver_revision_config_binding')
    require(config['schema_version'] == 'research_settlement_receiver_v1'
            and config['enabled'] is True and frozen['policy'] in config['eligible_predecessors']
            and config.get('include_registered_descendants') is False, 'exact_receiver_delegation')
    require(type(config['pinned_inputs']) is list and len(config['pinned_inputs']) <= 128,
            'receiver_pin_bound')
    require(len({ref['path'] for ref in config['pinned_inputs']}) == len(config['pinned_inputs']),
            'receiver_unique_pins')
    files = manifest['files']
    require(type(files) is list and len(files) <= 256, 'receiver_file_bound')

    def signed_ref(ref):
        checked(root, ref)
        rows = [row for row in files if row.get('path') == ref['path']]
        require(len(rows) == 1 and rows[0]['sha256'] == ref['sha256'], 'signed_receiver_file')

    for ref in [scope['receiver_config'], mode['original_event'], mode['original_received'],
                *snapshot['pinned_inputs']]:
        signed_ref(ref)
    interfaces = manifest['finite_receiver_source_binding_v2']
    require(set(interfaces) == {'source_manifest', 'intake_helper', 'source_factory',
                               'qualification_adapter', 'a1_qualification', 'policy_template'},
            'receiver_source_scope')
    require(interfaces['qualification_adapter'] == {'path': R34 + 'qualification_adapter34.py',
                                                     'sha256': ADAPTER_PIN}
            and interfaces['source_factory'] == {'path': R34 + 'installed_sources34.py',
                                                  'sha256': FACTORY_PIN}, 'receiver_original_verifiers')
    require(interfaces['intake_helper']['path'] == R34 + 'prepare_native_intake34.py',
            'receiver_named_intake_helper')
    for key, source_key in (('release', 'source_manifest'), ('intake_helper', 'intake_helper'),
                            ('qualification_adapter', 'qualification_adapter'), ('policy_template', 'policy_template')):
        require(config[key] == interfaces[source_key], 'receiver_interface_binding:' + key)
    for ref in interfaces.values():
        signed_ref(ref)
    required_keys = ('runner', 'relay', 'choices_contract', 'operating_resource_guard',
                     'release', 'intake_helper', 'qualification_adapter',
                     'policy_template', 'evidence_index', 'research_feedback',
                     'governance_invocation', 'acceptor_invocation')
    for key in required_keys:
        require(config[key] in snapshot['pinned_inputs'], 'receiver_pinned_interface:' + key)
    consumed_refs = [config[key] for key in required_keys] + list(interfaces.values())
    require(all(ref in consumed_refs for ref in snapshot['pinned_inputs']), 'receiver_unconsumed_snapshot_pin')
    installation = manifest.get('receiver_runtime_installation')
    require(type(installation) is dict and set(installation) == {'relay'}, 'receiver_relay_installation_required')
    relay_install = installation['relay']
    require(type(relay_install) is dict and set(relay_install) == {'source', 'destination', 'sha256', 'preimage'}
            and config['relay']['path'] == CANDIDATE_RELAY
            and relay_install['source'] == config['relay']
            and relay_install['destination'] == INSTALLED_RELAY
            and relay_install['sha256'] == config['relay']['sha256'], 'receiver_relay_installation_binding')
    preimage = relay_install['preimage']
    require(preimage['sha256'] == BASE_RELAY_SHA256
            and physical(root, preimage['path']).is_relative_to(root / '04_reports')
            and preimage['path'] != CANDIDATE_RELAY, 'receiver_relay_preimage')
    signed_ref(preimage)
    require(not any(row.get('path') == INSTALLED_RELAY for row in files), 'receiver_relay_future_file_cycle')
    require(Path(__file__) in (root / CANDIDATE_RELAY, root / INSTALLED_RELAY)
            and sha(raw(Path(__file__))) == config['relay']['sha256'], 'receiver_relay_self_identity')
    require(physical(root, config['reports']).is_relative_to(root / '04_reports'), 'receiver_reports_scope')

    factory = pinned_module(root, interfaces['source_factory'], '_relay37_source_factory')
    source_ref = interfaces['source_manifest']
    if ('research_development_finite_allocation' in sys.modules
            or any(getattr(finder, 'root', None) == root for finder in sys.meta_path)):
        # Reuse only the original verified finder; never reinstall in this process.
        _, source_reader = identity.original(root)
        source_path = physical(root, source_ref['path'])
        source_raw = checked(root, source_ref)
        source_sig, source_event = source_reader._accepted(h, registry, root, source_path)
        pins, _ = factory.source_scope(decode(source_raw), source_raw, source_ref['sha256'])
        proof = factory.provenance(source_ref['path'], source_ref['sha256'], source_sig,
                                   source_event, registry, h, pins)
        identity.install_loader(root, pins)
        F = importlib.import_module('research_development_finite_allocation')
        factory.recheck(root, proof)
    else:
        F, proof = factory.installed(root, physical(root, source_ref['path']), source_ref['sha256'])
    require(proof['source_pins']['research_development_finite_allocation.py'] == FINITE_PIN,
            'required_r35_settled_predecessor')
    require(decode(checked(root, interfaces['a1_qualification'])) ==
            adapter.engineering_projection(source_ref, proof['source_pins']), 'receiver_a1_exact_projection')
    helper = pinned_module(root, interfaces['intake_helper'], '_relay37_intake_helper')
    require(helper.INSTALLED_SOURCES34_SHA256 == FACTORY_PIN, 'receiver_factory_helper_binding')
    require(adapter._accepted(h, registry, root, manifest_path) == (sig, event_raw)
            and checked(root, manifest_ref) == manifest_raw
            and checked(root, scope['receiver_config']) == snapshot_raw
            and checked(root, revision_ref) == revision_raw, 'receiver_acceptance_changed')
    return original, directory, frozen, dict(F=F, factory=factory, source=proof,
        receiver=dict(manifest=manifest_ref, signature=sig,
                      registry_event_id=decode(event_raw)['event_id'], registry_event_sha256=sha(event_raw)),
        snapshot=scope['receiver_config'])


def settled_evidence(root, frozen, authority):
    """F authenticates layout custody; original runtime proves published terminal."""
    registry_raw = raw(root / '09_configs/research_programs_v1.json')
    registry = decode(registry_raw)
    F = authority['F']
    F.settled_predecessor(root, frozen['policy'], registry)
    from research_development_supply import rounds_at
    policy = decode(checked(root, frozen['policy']))
    require(policy['finite_allocation'] == frozen['allocation'], 'settlement_allocation_binding')
    projected = decode(raw(root / '14_ledgers/research_development_supply_state.json'))
    require(projected['policy_id'] == policy['policy_id']
            and projected['status'] == 'WAIT_BOUNDED_ALLOCATION_REVIEW', 'settlement_projected_pointer')
    rows = rounds_at(root, policy)
    require(len(rows) <= policy['budget']['max_proposals'] <= 6, 'effective_round_bound')
    effective, published = [], 0
    for row in rows:
        folder = row['directory']
        ref = reference(root, folder / 'decision.json')
        decision = decode(checked(root, ref))
        require(decision == row['decision'], 'effective_round_readback')
        item = dict(sequence=row['sequence'], decision=ref)
        if decision['status'] == 'PROGRAM_PUBLISHED':
            publication_ref = reference(root, folder / 'publication.json')
            publication = decode(checked(root, publication_ref))
            require(decision['program'] == publication, 'effective_publication_binding')
            status = program_status(root, publication['program'])
            require(status in TERMINAL, 'effective_program_terminal')
            item.update(publication=publication_ref, program=publication['program'], terminal=status)
            published += 1
        effective.append(item)
    require(projected['programs_published'] == published, 'settlement_projected_publication_count')
    programs = decode(raw(root / '14_ledgers/research_program_state.json')).get('programs', [])
    require(type(programs) is list and len(programs) <= 64
            and all(p.get('status') in TERMINAL for p in programs), 'settlement_projected_terminal')
    authority['factory'].recheck(root, authority['source'])
    require(raw(root / '09_configs/research_programs_v1.json') == registry_raw, 'settlement_registry_changed')
    return dict(schema_version='settled_predecessor37_readback_v1', policy=frozen['policy'],
                effective_rounds=effective, source_manifest=authority['source']['source_manifest'],
                new_allocation=False, economic_acceptance=False)


def receiving_window(root, directory, config, proof):
    expires = datetime.fromisoformat(config['expires_at'])
    require(expires.tzinfo is not None and datetime.now(timezone.utc) < expires,
            'continuation_receiver_window')
    guard = pinned_module(root, config['operating_resource_guard'], '_relay37_resource_guard')
    guard.validate(root, config['operating_resource_revision'])
    require(callable(getattr(guard, 'receiving_window', None)), 'separate_receiving_resource_gate_required')
    # The separately accepted guard owns event upper/native upper and all legacy
    # debits. This module neither reserves native calls nor interprets max_events.
    guard.receiving_window(root, directory, config, proof)


def continuation_argv(root, original, directory, config):
    checked(root, config['runner'])
    require(directory == original / 'repairs' / CONTINUATION, 'receiving_wrapper_scope')
    unit = 'qf-settlement-' + original.name[:24] + '-' + CONTINUATION
    return ['systemd-run', '--unit=' + unit, '--property=CPUQuota=40%', '--property=MemoryMax=768M',
            '--property=RuntimeMaxSec=900', '--property=TimeoutStopSec=20',
            '--property=StandardOutput=append:' + str(directory / 'wrapper.stdout'),
            '--property=StandardError=append:' + str(directory / 'wrapper.stderr'),
            str(root / '06_services/cloud-hub-api/venv/bin/python'), '-B',
            str(physical(root, config['runner']['path'])), '--event', str(original / 'event.json'),
            '--config', str(directory / 'config.json'),
            '--receiving-continuation', str(directory / 'provenance.json')]


def continuation_context(root, config, provenance_path, *, for_admission=True, require_intent=False):
    """Runner-facing checker; restart collection need not re-admit old policy."""
    original, directory, frozen, authority = receiving_authority(root, config)
    require(provenance_path == directory / 'provenance.json', 'receiving_provenance_scope')
    proof = decode(raw(provenance_path))
    received = decode(raw(directory / 'received.json'))
    require(set(proof) == {'schema_version', 'event_id', 'context_name', 'original_event',
        'original_received', 'historical_config_sha256', 'historical_config_present', 'received_at',
        'receiving_time_semantics', 'config_sha256', 'receiver_config_snapshot', 'receiver_acceptance',
        'source_acceptance', 'settled_predecessor', 'new_logical_event', 'automatic_paid_retry', 'resource_grant'}
        and proof['schema_version'] == CONTINUATION_SCHEMA and proof['context_name'] == CONTINUATION
        and proof['event_id'] == frozen['event_id'], 'receiving_provenance_fields')
    require(proof['original_event'] == config['receiving_continuation']['original_event']
        and proof['original_received'] == config['receiving_continuation']['original_received']
        and proof['historical_config_sha256'] == decode(checked(root, proof['original_received']))['config_sha256']
        and proof['historical_config_present'] is False
        and proof['new_logical_event'] is False and proof['automatic_paid_retry'] is False
        and proof['resource_grant'] is False and proof['receiving_time_semantics'] == 'NEW_RECEIVING_NOT_HISTORICAL',
        'receiving_historical_provenance')
    require(proof['config_sha256'] == sha(raw(directory / 'config.json'))
        and raw(directory / 'config.json') == encoded(config)
        and proof['receiver_config_snapshot'] == authority['snapshot']
        and proof['receiver_acceptance'] == authority['receiver']
        and proof['source_acceptance'] == authority['source'], 'receiving_exact_authority_readback')
    at = datetime.fromisoformat(proof['received_at'])
    old_at = datetime.fromisoformat(decode(checked(root, proof['original_received']))['received_at'])
    require(at.tzinfo is not None and old_at <= at <= datetime.now(timezone.utc), 'new_receiving_time')
    require(received == dict(event_id=frozen['event_id'], received_at=proof['received_at'],
        receiver=CONTINUATION, trigger='NATURAL_OBSERVER', config_sha256=proof['config_sha256'],
        economic_allocation=False, provenance=reference(root, provenance_path)), 'receiving_receipt_binding')
    if require_intent or (directory / 'launch-intent.json').exists():
        intent = decode(raw(directory / 'launch-intent.json'))
        require(intent['argv'] == continuation_argv(root, original, directory, config)
            and intent['event_id'] == frozen['event_id']
            and intent['provenance'] == reference(root, provenance_path)
            and intent['no_automatic_paid_retry'] is True and intent['new_logical_event'] is False,
            'receiving_intent_identity')
    if for_admission:
        require(proof['settled_predecessor'] == settled_evidence(root, frozen, authority),
                'receiving_settlement_changed')
        receiving_window(root, directory, config, proof)
    return original, directory, frozen, proof


def continuation_pending(root, config, runner):
    original, directory, frozen, authority = receiving_authority(root, config)
    intents = [*physical(root, STATE).glob('*/launch-intent.json'),
               *physical(root, STATE).glob('*/repairs/*/launch-intent.json')]
    require(len(intents) <= 128, 'receiving_wrapper_inventory_bound')
    require(not any(p.parent != directory and not (p.parent / 'completion.json').exists()
                    for p in intents),
            'another_original_wrapper_unfinished')
    with locked(original / '.runner.lock'):
        if (directory / 'provenance.json').exists():
            proof = decode(raw(directory / 'provenance.json'))
        else:
            proof = dict(schema_version=CONTINUATION_SCHEMA, event_id=frozen['event_id'],
                context_name=CONTINUATION, original_event=config['receiving_continuation']['original_event'],
                original_received=config['receiving_continuation']['original_received'],
                historical_config_sha256=decode(checked(root, config['receiving_continuation']['original_received']))['config_sha256'],
                historical_config_present=False, received_at=now(), receiving_time_semantics='NEW_RECEIVING_NOT_HISTORICAL',
                config_sha256=sha(encoded(config)), receiver_config_snapshot=authority['snapshot'],
                receiver_acceptance=authority['receiver'], source_acceptance=authority['source'],
                settled_predecessor=settled_evidence(root, frozen, authority),
                new_logical_event=False, automatic_paid_retry=False, resource_grant=False)
        intent = directory / 'launch-intent.json'
        require(intent.exists() or not (directory / 'completion.json').exists(), 'completion_requires_intent')
        if not intent.exists():
            receiving_window(root, directory, config, proof)
        for path in (directory.parent, directory):
            require(path.resolve() == path, 'receiving_custody_physical')
            path.mkdir(mode=0o700, exist_ok=True)
            require(path.stat().st_mode & 0o777 == 0o700, 'receiving_custody_mode')
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        freeze(directory / 'config.json', encoded(config))
        freeze(directory / 'provenance.json', proof)
        freeze(directory / 'received.json', dict(event_id=frozen['event_id'], received_at=proof['received_at'],
            receiver=CONTINUATION, trigger='NATURAL_OBSERVER', config_sha256=proof['config_sha256'],
            economic_allocation=False, provenance=reference(root, directory / 'provenance.json')))
        continuation_context(root, config, directory / 'provenance.json', for_admission=not intent.exists())
        args = continuation_argv(root, original, directory, config)
        if intent.exists():
            previous = decode(raw(intent))
            require(previous['argv'] == args and previous['event_id'] == frozen['event_id']
                and previous['provenance'] == reference(root, directory / 'provenance.json'), 'receiving_intent_identity')
            completion = directory / 'completion.json'
            if completion.exists():
                result = decode(raw(completion))
                require(result['receiving_continuation'] == reference(root, directory / 'provenance.json'),
                        'receiving_completion_binding')
                return dict(status=result['status'], event_id=frozen['event_id'], launched=False,
                            duplicate_suppressed=True)
            return dict(status='RECEIVING_INTENT_PRESERVED_NO_AUTOMATIC_RESUBMISSION',
                        event_id=frozen['event_id'], launched=False, duplicate_suppressed=True)
        require(raw(physical(root, CONFIG)) == encoded(config), 'active_receiver_config_changed')
        freeze(intent, dict(at=now(), event_id=frozen['event_id'], argv=args,
            provenance=reference(root, directory / 'provenance.json'),
            no_automatic_paid_retry=True, new_logical_event=False))
        try:
            result = runner(args, capture_output=True, text=True, timeout=20)
            submission = dict(at=now(), status='SUBMITTED_NOT_COMPLETED' if result.returncode == 0 else 'SUBMISSION_FAILED',
                              returncode=result.returncode, stdout=result.stdout[-4000:], stderr=result.stderr[-4000:])
        except (OSError, subprocess.TimeoutExpired) as exc:
            submission = dict(at=now(), status='SUBMISSION_UNKNOWN', error=type(exc).__name__ + ':' + str(exc)[:500])
        freeze(directory / 'submission.json', submission)
        return dict(submission, event_id=frozen['event_id'], launched=submission['status'] == 'SUBMITTED_NOT_COMPLETED')


def delegated(root, config, policy):
    if policy in config['eligible_predecessors']:
        return True
    if config.get('include_registered_descendants') is not True:
        return False
    for path in (root / STATE).glob('*/completion.json'):
        completed = decode(raw(path))
        if completed.get('status') == 'REGISTERED_AWAITING_ORIGINAL_OBSERVER':
            registered = decode(checked(root, completed['registration']))
            if registered.get('policy') == policy:
                return True
    for ref in config.get('repair_instructions', []):
        instruction = decode(checked(root, ref))
        path = physical(root, ref['path']).parent / 'completion.json'
        if path.exists():
            completed = decode(raw(path))
            require(completed.get('repair_instruction') == ref, 'repair_completion_binding')
            if completed.get('status') == 'REGISTERED_AWAITING_ORIGINAL_OBSERVER':
                registered = decode(checked(root, completed['registration']))
                if registered.get('policy') == policy:
                    return True
    return False


def repair_argv(root, instruction_path, active, attempt=0):
    directory = instruction_path.parent
    original = directory.parent.parent
    require(directory.name == 'repair-r1' and directory.parent.name == 'repairs'
            and original.parent == physical(root, STATE)
            and len(original.name) == 64
            and all(c in '0123456789abcdef' for c in original.name), 'repair_wrapper_scope')
    checked(root, active['runner'])
    unit = 'qf-settlement-' + original.name[:24] + '-repair-r1'
    if attempt:
        unit += '-recovery-' + str(attempt)
    return ['systemd-run', '--unit=' + unit, '--property=CPUQuota=40%', '--property=MemoryMax=768M',
            '--property=RuntimeMaxSec=900', '--property=TimeoutStopSec=20',
            '--property=StandardOutput=append:' + str(directory / 'wrapper.stdout'),
            '--property=StandardError=append:' + str(directory / 'wrapper.stderr'),
            str(root / '06_services/cloud-hub-api/venv/bin/python'), '-B',
            str(physical(root, active['runner']['path'])),
            '--event', str(original / 'event.json'), '--config', str(original / 'config.json'),
            '--repair-instruction', str(instruction_path)]


def repair_pending(root, config, runner):
    refs = config.get('repair_instructions', [])
    require(isinstance(refs, list) and len(refs) <= 1, 'bounded_explicit_repair')
    for ref in refs:
        instruction_path = physical(root, ref['path'])
        instruction = decode(checked(root, ref))
        directory = instruction_path.parent
        original = directory.parent.parent
        require(instruction['schema_version'] == 'settlement_same_contract_repair_r1'
                and instruction['event_id'] == original.name
                and instruction['authorization'] == 'ONE_EXPLICIT_DECISION_ID_CORRECTION', 'explicit_repair_binding')
        active = decode(checked(root, instruction['active_config']))
        # The immutable active snapshot omits only this instruction's own reference.
        require(active == {k: v for k, v in config.items() if k != 'repair_instructions'}, 'repair_active_config_identity')
        old = decode(checked(root, instruction['original_config']))
        require(active['expires_at'] == old['expires_at'] and active['authorization'] == old['authorization']
                and active['max_events'] == 2, 'repair_no_resource_reset')
        for pin in active['pinned_inputs']:
            checked(root, pin)
        failure = decode(checked(root, instruction['completion']))
        require(failure['status'] == 'FAILURE_PRESERVED_NO_MODEL_RETRY'
                and failure['error'] == 'ValueError:finite_allocation:decision_identity', 'repair_exact_failure')
        completion = directory / 'completion.json'
        if completion.exists():
            completed = decode(raw(completion))
            require(completed.get('repair_instruction') == ref, 'repair_completion_binding')
            if completed.get('status') != 'REGISTERED_AWAITING_ORIGINAL_OBSERVER':
                return {'status': completed['status'], 'event_id': original.name, 'launched': False,
                        'completion_path': str(completion), 'duplicate_suppressed': True,
                        'error': completed.get('error'), 'next_consumer': completed.get('next_consumer')}
            continue
        args = repair_argv(root, instruction_path, active)
        intent = directory / 'launch-intent.json'
        attempt = 0
        if intent.exists():
            require(decode(raw(intent))['argv'] == args, 'repair_launch_identity')
            histories = sorted(directory.glob('recovery-[12].json'))
            for i, path in enumerate(histories, 1):
                require(path.name == 'recovery-' + str(i) + '.json'
                        and decode(raw(path))['argv'] == repair_argv(root, instruction_path, active, i),
                        'repair_recovery_identity')
            last = repair_argv(root, instruction_path, active, len(histories))
            unit = next(a.split('=', 1)[1] for a in last if a.startswith('--unit='))
            state = runner(['systemctl', 'show', unit + '.service', '--property=ActiveState', '--value'],
                           capture_output=True, text=True, timeout=8)
            require(state.returncode == 0, 'repair_wrapper_state_unknown')
            if state.stdout.strip() in {'active', 'activating', 'deactivating'}:
                return {'status': 'EXPLICIT_REPAIR_RUNNING', 'event_id': original.name, 'launched': False}
            if len(histories) >= 2:
                return {'status': 'REPAIR_RECOVERY_LIMIT', 'event_id': original.name, 'launched': False}
            attempt = len(histories) + 1
            args = repair_argv(root, instruction_path, active, attempt)
        else:
            expires = datetime.fromisoformat(active['expires_at'])
            require(expires.tzinfo is not None, 'timezone_required')
            if datetime.now(timezone.utc) >= expires:
                return {'status': 'WAIT_REPAIR_RESOURCE_WINDOW', 'event_id': original.name, 'launched': False}
        name = 'launch-intent.json' if not attempt else 'recovery-' + str(attempt) + '.json'
        freeze(directory / name, {'at': now(), 'argv': args, 'instruction': ref,
                                 'trigger': 'NATURAL_OBSERVER', 'automatic_paid_retry': False})
        try:
            result = runner(args, capture_output=True, text=True, timeout=20)
            outcome = {'at': now(), 'status': 'EXPLICIT_REPAIR_SUBMITTED' if result.returncode == 0 else 'REPAIR_SUBMISSION_FAILED',
                       'returncode': result.returncode, 'stderr': result.stderr[-2000:]}
        except (OSError, subprocess.TimeoutExpired) as exc:
            outcome = {'at': now(), 'status': 'REPAIR_SUBMISSION_UNKNOWN', 'error': type(exc).__name__ + ':' + str(exc)[:500]}
        freeze(directory / ('submission.json' if not attempt else 'recovery-result-' + str(attempt) + '.json'), outcome)
        return dict(outcome, event_id=original.name, launched=outcome['status'] == 'EXPLICIT_REPAIR_SUBMITTED')
    return None


def validate_config(root, config, policy):
    if 'receiving_epoch' in config:
        context = epoch_authority(root, config)
        require(context['event']['policy'] == policy, 'epoch_policy_binding')
        epoch_context(root, config, context['directory'], for_admission=True)
        return
    if 'receiving_continuation' in config:
        original, directory, frozen, _ = receiving_authority(root, config)
        require(frozen['policy'] == policy, 'receiving_policy_binding')
        continuation_context(root, config, directory / 'provenance.json')
        return
    require(config.get('schema_version') == 'research_settlement_receiver_v1'
            and config.get('enabled') is True, 'receiver_disabled_or_schema')
    expires = datetime.fromisoformat(config['expires_at'])
    require(expires.tzinfo is not None, 'timezone_required')
    require(datetime.now(timezone.utc) < expires, 'receiver_resource_window')
    for ref in config['pinned_inputs']:
        checked(root, ref)
    require(delegated(root, config, policy), 'predecessor_not_delegated')


def wrapper_argv(root, directory, config, attempt=0):
    require(directory.parent == physical(root, STATE)
            and len(directory.name) == 64
            and all(c in '0123456789abcdef' for c in directory.name), 'wrapper_identity')
    checked(root, config['runner'])
    unit = 'qf-settlement-' + directory.name[:24]
    if attempt:
        unit += '-recovery-' + str(attempt)
    return ['systemd-run', '--unit=' + unit, '--property=CPUQuota=40%', '--property=MemoryMax=768M',
            '--property=RuntimeMaxSec=900', '--property=TimeoutStopSec=20',
            '--property=StandardOutput=append:' + str(directory / 'wrapper.stdout'),
            '--property=StandardError=append:' + str(directory / 'wrapper.stderr'),
            str(root / '06_services/cloud-hub-api/venv/bin/python'), '-B',
            str(physical(root, config['runner']['path'])),
            '--event', str(directory / 'event.json'), '--config', str(directory / 'config.json')]


def recover_wrapper(root, directory, runner):
    """Resume custody/registration only; native launch intents prohibit paid replay."""
    if (directory / 'completion.json').exists():
        return {'status': decode(raw(directory / 'completion.json'))['status'], 'launched': False,
                'duplicate_suppressed': True}
    if not (directory / 'config.json').exists():
        return {'status': 'WAIT_VERSIONED_RECEIVING_CONTINUATION', 'launched': False}
    config_raw = raw(directory / 'config.json')
    config = decode(config_raw)
    received = decode(raw(directory / 'received.json'))
    require(received['config_sha256'] == sha(config_raw), 'recovery_config_identity')
    for ref in config['pinned_inputs']:
        checked(root, ref)
    intent = decode(raw(directory / 'launch-intent.json'))
    require(intent['event_id'] == directory.name
            and intent['argv'] == wrapper_argv(root, directory, config), 'recovery_intent_identity')
    histories = sorted(directory.glob('recovery-[12].json'))
    for i, path in enumerate(histories, 1):
        require(path.name == 'recovery-' + str(i) + '.json'
                and decode(raw(path))['argv'] == wrapper_argv(root, directory, config, i),
                'recovery_history_identity')
    last = wrapper_argv(root, directory, config, len(histories))
    active_unit = next(a.split('=', 1)[1] for a in last if a.startswith('--unit='))
    state = runner(['systemctl', 'show', active_unit + '.service', '--property=ActiveState', '--value'],
                   capture_output=True, text=True, timeout=8)
    require(state.returncode == 0, 'wrapper_state_unknown')
    if state.stdout.strip() in {'active', 'activating', 'deactivating'}:
        return {'status': 'RECEIVED_RUNNING', 'launched': False, 'duplicate_suppressed': True}
    if len(histories) >= 2:
        return {'status': 'RECOVERY_LIMIT_REQUIRES_SAME_SCOPE_REPAIR', 'launched': False}
    attempt = len(histories) + 1
    args = wrapper_argv(root, directory, config, attempt)
    freeze(directory / ('recovery-' + str(attempt) + '.json'),
           {'at': now(), 'argv': args, 'native_retry': False})
    result = runner(args, capture_output=True, text=True, timeout=20)
    freeze(directory / ('recovery-result-' + str(attempt) + '.json'),
           {'at': now(), 'returncode': result.returncode, 'stderr': result.stderr[-2000:]})
    return {'status': 'DETERMINISTIC_RECOVERY_SUBMITTED' if result.returncode == 0 else 'RECOVERY_SUBMISSION_FAILED',
            'launched': result.returncode == 0, 'native_retry': False}


def program_status(root, program_ref):
    from research_development_supply_contract import QUIESCENT
    from research_program_controller import program_runtime
    require(set(QUIESCENT) == TERMINAL, 'original_quiescent_contract_changed')
    state, _ = program_runtime(decode(checked(root, program_ref)), root)
    return state['status']


def legacy_event(root):
    """Select exact registered policy and immutable terminal receipts, never mtime."""
    config_path = physical(root, CONFIG)
    if config_path.exists():
        config = decode(raw(config_path))
        if 'receiving_continuation' in config:
            original, _, frozen, authority = receiving_authority(root, config)
            settled_evidence(root, frozen, authority)
            require(reference(root, original / 'event.json') == config['receiving_continuation']['original_event'],
                    'continuation_event_changed')
            return frozen
    registry = decode(raw(root / '09_configs/research_programs_v1.json'))
    pointer = registry.get('development_supply') or {}
    if pointer.get('enabled') is not True:
        return None
    ref = {k: pointer[k] for k in ('path', 'sha256')}
    policy = decode(checked(root, ref))
    if policy.get('finite_allocation', {}).get('schema_version') != 'research_finite_allocation_v1':
        return None
    projected = decode(raw(root / '14_ledgers/research_development_supply_state.json'))
    if projected.get('policy_id') != policy['policy_id'] or projected.get('status') != 'WAIT_BOUNDED_ALLOCATION_REVIEW':
        return None
    base = physical(root, ref['path']).parent
    require(ref['path'] == '11_packages/research_supply/' + policy['policy_id'] + '/policy.json', 'policy_path')
    decisions = []
    for directory in sorted((base / 'requests').glob('[0-9][0-9][0-9]')):
        decision_path = directory / 'decision.json'
        if not decision_path.exists():
            return None
        content = raw(decision_path)
        value = decode(content)
        require(value.get('status') in {'PROGRAM_PUBLISHED', 'HONEST_ABSTAIN', 'PROPOSAL_REJECTED',
                'EXECUTION_FAILURE', 'PROPOSAL_VALIDATED_NO_EXECUTION'}, 'nonterminal_proposal')
        decisions.append({'path': str(decision_path.relative_to(root)), 'sha256': sha(content)})
    expired = datetime.now(timezone.utc) >= datetime.fromisoformat(policy['expires_at'])
    require((decisions or expired) and len(decisions) <= policy['budget']['max_proposals'], 'round_bound')
    programs = decode(raw(root / '14_ledgers/research_program_state.json')).get('programs', [])
    require(isinstance(programs, list) and len(programs) <= 64, 'program_projection_bound')
    if any(p.get('status') not in TERMINAL for p in programs):
        return None
    published = 0
    for decision_ref in decisions:
        decision = decode(checked(root, decision_ref))
        if decision['status'] == 'PROGRAM_PUBLISHED':
            program_ref = decision['program']['program']
            # Current projection intentionally omits earlier disabled programs.
            # Resolve each exact publication through the original runtime reader.
            require(program_status(root, program_ref) in TERMINAL, 'published_program_terminal_binding')
            published += 1
    cap = policy['budget']['max_economic_executions']
    require(expired or len(decisions) == policy['budget']['max_proposals'] or (cap > 0 and published == cap), 'not_settled')
    identity = {'schema_version': 'research_settlement_event_v1', 'policy': ref, 'decisions': decisions,
                'allocation': policy['finite_allocation'], 'kind': 'FINITE_ALLOCATION_SETTLED'}
    stable = {k: identity[k] for k in ('schema_version', 'policy', 'allocation', 'kind')}
    return dict(identity, event_id=sha(encoded(stable)))


def legacy_reconcile(root=ROOT, runner=subprocess.run):
    root = Path(root)
    config_path = physical(root, CONFIG)
    if not config_path.exists():
        return {'status': 'NOT_CONFIGURED', 'launched': False}
    config = decode(raw(config_path))
    require(config.get('schema_version') == 'research_settlement_receiver_v1', 'config_schema')
    if config.get('enabled') is not True:
        return {'status': 'DISABLED', 'launched': False}
    # A committed registry switch can make the old settlement disappear before
    # its wrapper writes completion. Recover that old receipt before new work.
    state = physical(root, STATE)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(state.stat().st_mode & 0o077 == 0, 'control_custody_permissions')
    with locked(state / '.lock'):
        if 'receiving_continuation' in config:
            return continuation_pending(root, config, runner)
        repaired = repair_pending(root, config, runner)
        if repaired is not None:
            return repaired
        unfinished = [p.parent for p in state.glob('*/launch-intent.json')
                      if not (p.parent / 'completion.json').exists()]
        require(len(unfinished) <= 1, 'multiple_unfinished_receivers')
        if unfinished:
            result = recover_wrapper(root, unfinished[0], runner)
            return dict(result, event_id=unfinished[0].name)
    current = event(root)
    if current is None:
        return {'status': 'NO_SETTLEMENT_EVENT', 'launched': False}
    with locked(state / '.lock'):
        directory = state / current['event_id']
        directory.mkdir(exist_ok=True)
        frozen_event = directory / 'event.json'
        freeze(frozen_event, current)
        receipt = directory / 'received.json'
        already_received = receipt.exists()
        if already_received and not (directory / 'config.json').exists():
            return {'status': 'WAIT_VERSIONED_RECEIVING_CONTINUATION',
                    'event_id': current['event_id'], 'launched': False, 'duplicate_suppressed': True}
        if not receipt.exists():
            freeze(receipt, {'event_id': current['event_id'], 'received_at': now(),
                            'receiver': 'observer_candidate_bridge', 'trigger': 'NATURAL_OBSERVER',
                            'config_sha256': sha(raw(config_path)), 'economic_allocation': False})
        if (directory / 'launch-intent.json').exists():
            result = directory / 'completion.json'
            return {'status': decode(raw(result))['status'] if result.exists() else 'RECEIVED_RUNNING_OR_RECOVERY_REQUIRED',
                    'event_id': current['event_id'], 'launched': False, 'duplicate_suppressed': True,
                    'completion_path': str(result)}
        expires = datetime.fromisoformat(config['expires_at'])
        require(expires.tzinfo is not None, 'timezone_required')
        if datetime.now(timezone.utc) >= expires:
            return {'status': 'WAIT_RECEIVER_RESOURCE_WINDOW', 'event_id': current['event_id'], 'launched': False}
        require(type(config['max_events']) is int and 0 < config['max_events'] <= 6, 'receiver_event_cap')
        used = len(list(state.glob('*/received.json')))
        require(used <= 128, 'received_inventory_bound')
        if used > config['max_events']:
            return {'status': 'WAIT_RECEIVER_RESOURCE_CAP', 'event_id': current['event_id'], 'launched': False}
        for ref in config['pinned_inputs']:
            checked(root, ref)
        validate_config(root, config, current['policy'])
        unit = 'qf-settlement-' + current['event_id'][:24]
        args = wrapper_argv(root, directory, config)
        freeze(directory / 'config.json', config)
        freeze(directory / 'launch-intent.json', {'at': now(), 'event_id': current['event_id'], 'unit': unit,
               'argv': args, 'authorization': config['authorization'], 'no_automatic_paid_retry': True})
        try:
            result = runner(args, capture_output=True, text=True, timeout=20)
            submission = {'at': now(), 'status': 'SUBMITTED_NOT_COMPLETED' if result.returncode == 0 else 'SUBMISSION_FAILED',
                          'returncode': result.returncode, 'stdout': result.stdout[-4000:], 'stderr': result.stderr[-4000:]}
        except (OSError, subprocess.TimeoutExpired) as exc:
            submission = {'at': now(), 'status': 'SUBMISSION_UNKNOWN', 'error': type(exc).__name__ + ':' + str(exc)[:500]}
        freeze(directory / 'submission.json', submission)
        return dict(submission, event_id=current['event_id'], launched=submission['status'] == 'SUBMITTED_NOT_COMPLETED')


EPOCH_SCHEMA = 'settlement_receiving_epoch_r5_v1'
EPOCH_GUARD_PATH = R34 + 'grammar-propagation-r4/future-receiver-r7/candidate/bounded_receiver_resource34_r2.py'
EPOCH_GUARD_SHA = '2c11c792979d84c1c0138cb508c16dbd897e1df00bfc754d99e99443ccccdbb3'


def epoch_current_event(root, expected_policy):
    """Original finite settlement selector, without old receiver-config dispatch."""
    require(type(expected_policy) is dict and set(expected_policy) == {'path', 'sha256'},
            'epoch_current_policy_reference')
    registry = decode(raw(root / '09_configs/research_programs_v1.json'))
    pointer = registry.get('development_supply') or {}
    if pointer.get('enabled') is not True:
        return None
    ref = {k: pointer[k] for k in ('path', 'sha256')}
    require(ref == expected_policy, 'epoch_current_policy_changed')
    policy = decode(checked(root, ref))
    if policy.get('finite_allocation', {}).get('schema_version') != 'research_finite_allocation_v1':
        return None
    projected = decode(raw(root / '14_ledgers/research_development_supply_state.json'))
    if projected.get('policy_id') != policy['policy_id'] or projected.get('status') != 'WAIT_BOUNDED_ALLOCATION_REVIEW':
        return None
    base = physical(root, ref['path']).parent
    require(ref['path'] == '11_packages/research_supply/' + policy['policy_id'] + '/policy.json', 'policy_path')
    decisions = []
    for directory in sorted((base / 'requests').glob('[0-9][0-9][0-9]')):
        decision_path = directory / 'decision.json'
        if not decision_path.exists():
            return None
        content = raw(decision_path)
        value = decode(content)
        require(value.get('status') in {'PROGRAM_PUBLISHED', 'HONEST_ABSTAIN', 'PROPOSAL_REJECTED',
                'EXECUTION_FAILURE', 'PROPOSAL_VALIDATED_NO_EXECUTION'}, 'nonterminal_proposal')
        decisions.append({'path': str(decision_path.relative_to(root)), 'sha256': sha(content)})
    expired = datetime.now(timezone.utc) >= datetime.fromisoformat(policy['expires_at'])
    require((decisions or expired) and len(decisions) <= policy['budget']['max_proposals'], 'round_bound')
    programs = decode(raw(root / '14_ledgers/research_program_state.json')).get('programs', [])
    require(isinstance(programs, list) and len(programs) <= 64, 'program_projection_bound')
    if any(p.get('status') not in TERMINAL for p in programs):
        return None
    published = 0
    for decision_ref in decisions:
        decision = decode(checked(root, decision_ref))
        if decision['status'] == 'PROGRAM_PUBLISHED':
            program_ref = decision['program']['program']
            # Current projection intentionally omits earlier disabled programs.
            # Resolve each exact publication through the original runtime reader.
            require(program_status(root, program_ref) in TERMINAL, 'published_program_terminal_binding')
            published += 1
    cap = policy['budget']['max_economic_executions']
    require(expired or len(decisions) == policy['budget']['max_proposals'] or (cap > 0 and published == cap), 'not_settled')
    identity = {'schema_version': 'research_settlement_event_v1', 'policy': ref, 'decisions': decisions,
                'allocation': policy['finite_allocation'], 'kind': 'FINITE_ALLOCATION_SETTLED'}
    stable = {k: identity[k] for k in ('schema_version', 'policy', 'allocation', 'kind')}
    return dict(identity, event_id=sha(encoded(stable)))


def epoch_guard(root, config):
    require('receiving_epoch' in config and 'receiving_continuation' not in config,
            'epoch_exclusive_mode')
    require(config['operating_resource_guard'] == dict(path=EPOCH_GUARD_PATH, sha256=EPOCH_GUARD_SHA),
            'epoch_reviewed_guard')
    return pinned_module(root, config['operating_resource_guard'], '_epoch_resource_r5')


def epoch_authority(root, config, *, observe=False):
    require(root == ROOT and root.resolve() == root, 'epoch_actual_root')
    guard = epoch_guard(root, config)
    context = guard.validate(root, config['operating_resource_revision'], observe=observe)
    require(context['revision']['schema_version'] == guard.EPOCH_RESOURCE
            and config == guard.actual_config(context, config['operating_resource_revision']),
            'epoch_signed_configuration')
    guard.actor(root, context)
    require(config['relay'] == reference(root, Path(__file__))
            or (str(Path(__file__).relative_to(root)) == INSTALLED_RELAY
                and raw(Path(__file__)) == checked(root, config['relay'])),
            'epoch_actual_relay')
    return context


def epoch_context(root, config, directory, *, for_admission=True, require_intent=False):
    context = epoch_authority(root, config, observe=not for_admission)
    require(directory == context['directory'], 'epoch_exact_directory')
    proof = decode(raw(directory / 'provenance.json'))
    guard = epoch_guard(root, config)
    guard.epoch_window(root, directory, config, proof, observe=not for_admission)
    if for_admission:
        require(epoch_current_event(root, context['event']['policy']) == context['event'],
                'epoch_live_settlement_changed')
        require(settled_evidence(root, context['event'], context) == proof['settled_predecessor'],
                'epoch_effective_settlement_changed')
    if require_intent:
        intent = decode(raw(directory / 'launch-intent.json'))
        require(intent['event_id'] == context['event']['event_id']
                and intent['argv'] == wrapper_argv(root, directory, config)
                and intent['authorization'] == config['authorization']
                and intent['no_automatic_paid_retry'] is True, 'epoch_wrapper_intent')
    return context


def event(root):
    config_path = physical(root, CONFIG)
    if config_path.exists():
        config = decode(raw(config_path))
        if 'receiving_epoch' in config:
            context = epoch_authority(root, config)
            current = epoch_current_event(root, context['event']['policy'])
            if current is None:
                return None
            require(current == context['event'], 'epoch_exact_natural_event')
            settled_evidence(root, current, context)
            return current
    return legacy_event(root)


def epoch_pending(root, config, runner):
    state = physical(root, STATE)
    require(state.is_dir() and state.stat().st_mode & 0o777 == 0o700, 'epoch_protected_custody')
    with locked(state / '.lock'):
        # Replays must authenticate the old frozen scope, not demand a still
        # current predecessor after the original registration has advanced it.
        context = epoch_authority(root, config, observe=True)
        directory, frozen = context['directory'], context['event']
        if (directory / 'completion.json').exists():
            require(decode(raw(directory / 'config.json')) == config
                    and decode(raw(directory / 'event.json')) == frozen, 'epoch_completion_custody')
            return dict(status=decode(raw(directory / 'completion.json'))['status'],
                        launched=False, duplicate_suppressed=True, event_id=frozen['event_id'])
        if (directory / 'launch-intent.json').exists():
            epoch_context(root, config, directory, for_admission=False, require_intent=True)
            return recover_wrapper(root, directory, runner)
        context = epoch_authority(root, config)
        natural = epoch_current_event(root, frozen['policy'])
        if natural is None:
            return dict(status='NO_SETTLEMENT_EVENT', launched=False)
        require(natural == frozen, 'epoch_exact_natural_event')
        settled = settled_evidence(root, frozen, context)
        require([r['decision'] for r in settled['effective_rounds']] == frozen['decisions'],
                'epoch_exact_terminal_decisions')
        conflicts = [p for p in state.glob('*/launch-intent.json')
                     if p.parent != directory and not (p.parent / 'completion.json').exists()]
        require(not conflicts, 'epoch_other_unfinished_receiver')
        guard = epoch_guard(root, config)
        signature, accepted_event = guard.actor(root, context)
        proof = dict(schema_version=EPOCH_SCHEMA, epoch=config['receiving_epoch'],
            event_id=frozen['event_id'], config_sha256=sha(encoded(config)), received_at=now(),
            receiver_acceptance=dict(manifest=context['revision']['manifest'], signature=signature,
                registry_event_id=decode(accepted_event)['event_id'], registry_event_sha256=sha(accepted_event)),
            source_acceptance=context['source'], settled_predecessor=settled,
            new_logical_event=True, automatic_paid_retry=False, resource_grant=False)
        if (directory / 'provenance.json').exists():
            proof = decode(raw(directory / 'provenance.json'))
        if (directory / 'received.json').exists():
            require((directory / 'provenance.json').is_file(), 'epoch_partial_receipt_requires_provenance')
        guard.epoch_window(root, directory, config, proof)
        directory.mkdir(mode=0o700, exist_ok=True)
        freeze(directory / 'event.json', frozen)
        freeze(directory / 'config.json', config)
        freeze(directory / 'provenance.json', proof)
        freeze(directory / 'received.json', dict(event_id=frozen['event_id'], received_at=proof['received_at'],
            receiver='observer_candidate_bridge', trigger='NATURAL_OBSERVER', config_sha256=proof['config_sha256'],
            economic_allocation=False, provenance=reference(root, directory / 'provenance.json')))
        args = wrapper_argv(root, directory, config)
        unit = 'qf-settlement-' + frozen['event_id'][:24]
        freeze(directory / 'launch-intent.json', dict(at=now(), event_id=frozen['event_id'], unit=unit,
            argv=args, authorization=config['authorization'], no_automatic_paid_retry=True))
        try:
            result = runner(args, capture_output=True, text=True, timeout=20)
            outcome = dict(at=now(), status='SUBMITTED_NOT_COMPLETED' if result.returncode == 0 else 'SUBMISSION_FAILED',
                returncode=result.returncode, stdout=result.stdout[-4000:], stderr=result.stderr[-4000:])
        except (OSError, subprocess.TimeoutExpired) as exc:
            outcome = dict(at=now(), status='SUBMISSION_UNKNOWN', error=type(exc).__name__)
        freeze(directory / 'submission.json', outcome)
        return dict(outcome, event_id=frozen['event_id'], launched=outcome['status'] == 'SUBMITTED_NOT_COMPLETED')


def reconcile(root=ROOT, runner=subprocess.run):
    config_path = physical(root, CONFIG)
    if config_path.exists():
        config = decode(raw(config_path))
        if 'receiving_epoch' in config:
            if config.get('enabled') is not True:
                return dict(status='DISABLED', launched=False)
            return epoch_pending(root, config, runner)
    return legacy_reconcile(root, runner)
