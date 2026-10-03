"""Versioned Source24 loader pre-write gate candidate; CLI never retires.

Requires separate acceptance of the exact new loader binding. Original R14
qualification and proof checks are retained as read-only historical gates.
"""
import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone, timedelta
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time
import types

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
R4 = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4')
OWNED = R4 / 'receiver-terminal-r14'
HELPER = R4 / 'registration-recovery-r10/candidate/recover_registered_custody_r10.py'
HELPER_SHA = 'cecb84c4def7f5d0497eba7d6d4413617eee05c69eaa838bdc514d81118598d4'
BASELINE = R4 / 'closure-r12/original-63-custody.fenced.actual.json'
BASELINE_SHA = '6d1a81d8b8a620fde2d10f9d51d27f7318530d4e7f866a8c73490a49c8f6f65f'
EVENT = 'a284815558cd9332687d4768a24e03e67a9e2ff2693027e95b3f227d49d686be'
STATE = Path('09_configs/research_settlement_receiver_state')
CONTROL = STATE / EVENT
ACTIVE = Path('09_configs/research_settlement_receiver.json')
LIVE = Path('09_configs/research_programs_v1.json')
AFTER_REGISTRY = '6837422a22f3ba437bf7f9bdd7da902794841496a8500f7d03922b6283b725bf'
UNKNOWN = {'path': str(CONTROL / 'observation-1790863049025428275.json'),
           'sha256': '818733244dc5106818fde794d36970a7ceebf379d49095615d06d4a838bea1f7'}
SCHEMA = 'receiver_terminal_r14_v1'
REVIEW = R4 / 'closure-r14'
REVIEW_RESOURCE = STATE / 'scoped-reviews-closure-r14/resource-v2.json'
PREPARED_V1 = STATE / 'scoped-reviews-closure-r14/resource-v1.json'
PREPARED_V1_SHA = 'f8f1b8e4b6a9c6e407865c7824c2d5bcf3ec4717cea60fc956a382c0e523dcd0'
REVIEW_DRIVER = REVIEW / 'scoped_review_r14_v2.py'
OLD_TERMINALS = (R4 / 'receiver-terminal-r12', R4 / 'receiver-terminal-r13')
OLD_REVIEW = R4 / 'closure-r13'
OLD_REVIEW_RESOURCE = STATE / 'scoped-reviews-closure-r13/resource-v2.json'
OLD_REVIEW_RESOURCE_SHA = 'bea2af4a4e348a8099a78e5f9b4a1c52e65fda25f34df04464711fa975a1a63e'
SOP_SHA = 'f5675939c00903a0c6587a0e1ac1f459d36001d695f5881b67ea0626e93a854e'
OLD_REVIEW_INTENT = STATE / ('scoped-reviews-closure-r13/'
    'closure-r13-corrective-qualification/native-attempts/acceptor/launch-intent.json')
OLD_REVIEW_INTENT_SHA = 'e0c967841dae194ef5041392ea10fb79666f930a73a24bf41ae9a542d2c008d1'
LEGACY_DRIVER = OLD_REVIEW / 'scoped_review_r13.py'
LEGACY_DRIVER_SHA = 'f3ccf534c8a2144edaf0833a141876b6be6eb0581153b342175e1884df7988bf'
RUN_ID = 'closure-r14-phase-legal-review'
NEW_INTENT = STATE / ('scoped-reviews-closure-r14/' + RUN_ID +
    '/native-attempts/acceptor/launch-intent.json')
REVIEW_LIMITS = dict(historical_debits=65, additional_calls=1, global_total=66,
                     parallel=1, paid_retries=0, max_turns=32, run_seconds=240,
                     timeout=270)
LOCKS = (Path('/run/lock/quant-fabric-research-observer.lock'),
         ROOT / '14_ledgers/.research_development_supply.lock',
         ROOT / '14_ledgers/.research_program_admission.lock',
         ROOT / STATE / '.lock',
         ROOT / STATE / '.native-call-reservations.lock')


def require(ok, reason):
    if not ok:
        raise ValueError('receiver_terminal_r14:' + reason)


def digest(body):
    return hashlib.sha256(body).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False,
                       allow_nan=False, indent=2) + '\n').encode()


def decode(body):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, 'duplicate_key')
            out[key] = value
        return out
    return json.loads(body, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'nonfinite'))


def physical(root, relative):
    relative = Path(relative)
    require(not relative.is_absolute() and '..' not in relative.parts, 'path_scope')
    path = root / relative
    require(path.resolve() == path and path.is_relative_to(root), 'symlink_or_escape')
    return path


def read(path, limit=2097152):
    require(path.resolve() == path and path.is_file(), 'physical_file')
    with path.open('rb') as stream:
        body = stream.read(limit + 1)
    require(len(body) <= limit, 'read_bound')
    return body


def ref(root, relative):
    return {'path': str(relative), 'sha256': digest(read(physical(root, relative)))}


def chain_reference(root, relative):
    path = physical(root, relative)
    if path.name not in {'stdout.raw', 'stderr.raw'}:
        return ref(root, relative)
    require(any(path.is_relative_to(root / review / 'native/qualification/capture')
        for review in (REVIEW, OLD_REVIEW, R4 / 'closure-r12')),
        'native_stream_scope')
    value, size = hashlib.sha256(), 0
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        for chunk in iter(lambda: stream.read(131072), b''):
            size += len(chunk)
            require(size <= 8388608, 'native_stream_bound')
            value.update(chunk)
        after = os.fstat(stream.fileno())
    current = path.stat(follow_symlinks=False)
    identity = lambda item: (item.st_dev, item.st_ino, item.st_size,
                             item.st_mtime_ns, item.st_ctime_ns)
    require(stat.S_ISREG(current.st_mode) and identity(before) == identity(after)
        and identity(after) == identity(current) and path.resolve() == path
        and size == after.st_size,
        'native_stream_changed')
    return dict(path=str(relative), sha256=value.hexdigest())


LOADER_NAMESPACE = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/loader-integration-r1')
LOADER_HELPER_SHA = '3f1cb0f7b036019e5ce7f97b348c5dd6a77ae160e1f15f713d1273ba10e3022d'
LOADER_BINDING_REF = None


def load_helper(root):
    path = physical(root, HELPER)
    require(digest(read(path, 131072)) == HELPER_SHA, 'original_helper_pin')
    require(LOADER_BINDING_REF is not None, 'explicit_loader_binding_required')
    versioned_path = physical(root, LOADER_NAMESPACE / 'loader_custody_helper.py')
    body = read(versioned_path, 131072)
    require(digest(body) == LOADER_HELPER_SHA,
            'versioned_helper_pin')
    module = types.ModuleType('_versioned_loader_custody')
    module.__file__ = str(versioned_path)
    exec(compile(body, str(versioned_path), 'exec', dont_inherit=True), module.__dict__)
    return module.bind(root, LOADER_BINDING_REF)


def append_exact(path, body):
    """Exclusive, durable append; a partial temp never becomes a receipt."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists():
        require(read(path) == body, 'append_conflict:' + path.name)
        return False
    temp = path.with_name(path.name + '.tmp-' + str(os.getpid()))
    try:
        with temp.open('xb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, path)
        sync_dir(path.parent)
        return True
    except FileExistsError as exc:
        require(path.exists() and read(path) == body, 'append_race_conflict')
        return False
    finally:
        temp.unlink(missing_ok=True)


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_exact(path, before, after):
    current = read(path)
    if current == after:
        return False
    require(current == before, 'config_CAS_conflict')
    mode = stat.S_IMODE(path.stat().st_mode)
    temp = path.with_name(path.name + '.r12-' + str(os.getpid()))
    try:
        with temp.open('xb') as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        require(read(path) == before, 'config_changed_before_replace')
        os.replace(temp, path)
        sync_dir(path.parent)
        require(read(path) == after, 'config_readback')
        return True
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def fences(paths=LOCKS):
    with ExitStack() as stack:
        for path in paths:
            require(path.resolve() == path and path.is_file(), 'missing_original_fence')
            stream = stack.enter_context(path.open('rb'))
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield



def timestamp(value):
    at = datetime.fromisoformat(value)
    require(at.tzinfo is not None, 'timezone_required')
    return at


def checked_ref(root, reference):
    require(type(reference) is dict and set(reference) == {'path', 'sha256'},
        'reference_shape')
    require(chain_reference(root, reference['path']) == reference, 'reference_hash')
    return read(physical(root, reference['path']))


def review_purpose():
    return dict(run_id=RUN_ID, target_path=str(REVIEW / 'qualification/manifest.json'),
        request_path=str(REVIEW / 'request.txt'))


def legacy_driver(root):
    path = physical(root, LEGACY_DRIVER)
    require(digest(read(path)) == LEGACY_DRIVER_SHA, 'legacy_driver_pin')
    spec = importlib.util.spec_from_file_location('_r14_preserved_r13_driver', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_resource(root, reference):
    require(reference['path'] == str(REVIEW_RESOURCE), 'new_resource_path')
    revision = decode(checked_ref(root, reference))
    require(revision['schema_version'] == 'same_mission_phase_legal_review_resource_v1'
        and revision['mission'] == 'CODEX-QUANT-ROOT-ASCENT-20260909'
        and revision['limits'] == REVIEW_LIMITS
        and all(type(revision['limits'][key]) is int for key in REVIEW_LIMITS)
        and revision['purposes'] == {'qualification': review_purpose()}
        and revision['driver']['path'] == str(REVIEW_DRIVER)
        and all(revision[key] is True for key in (
            'native_sandbox_unchanged', 'historical_charges_retained',
            'old_runtime_authorization_retired', 'no_runtime_purpose'))
        and all(revision[key] is False for key in (
            'automatic_retry', 'economic_allocation', 'refund', 'refill')),
        'fresh_bounded_resource66')
    require(len(revision['historical_intents']) == 65
        and len({item['path'] for item in revision['historical_intents']}) == 65,
        'exact_spent65_history')
    created, expires = map(timestamp, (revision['created_at'], revision['expires_at']))
    require(created <= datetime.now(timezone.utc)
        and expires == created + timedelta(hours=4), 'fresh_four_hour_window')
    superseded = revision['superseded_unspent_resource']
    require(superseded == {'path': str(PREPARED_V1), 'sha256': PREPARED_V1_SHA},
        'preserved_unspent_v1_pin')
    v1 = decode(checked_ref(root, superseded))
    require(v1['driver']['path'] == str(REVIEW / 'scoped_review_r14.py'),
        'preserved_v1_driver_path')
    checked_ref(root, v1['driver'])
    require(all(v1[key] == revision[key] for key in (
        'schema_version', 'mission', 'limits', 'historical_intents',
        'historical_qualification', 'recovery_contract', 'owner_source', 'sop_source',
        'prior_prepared_resource', 'created_at', 'expires_at', 'purposes',
        'native_sandbox_unchanged', 'historical_charges_retained',
        'old_runtime_authorization_retired', 'no_runtime_purpose',
        'automatic_retry', 'economic_allocation', 'refund', 'refill')),
        'v2_no_new_call_history_or_window')
    # Old expired allocation is evidence, never the expiry authority for the new grant.
    old_ref = revision['historical_qualification']['resource']
    require(old_ref == {'path': str(OLD_REVIEW_RESOURCE), 'sha256': OLD_REVIEW_RESOURCE_SHA},
        'old65_resource_path_and_pin')
    old = decode(checked_ref(root, old_ref))
    require(timestamp(old['expires_at']) <= created, 'old65_must_remain_expired')
    checked_ref(root, revision['driver'])
    q = legacy_driver(root)
    require(revision['owner_source']['path'] == str(REVIEW / 'OWNER_RECEIVED.txt')
        and revision['sop_source'] == {
            'path': str(REVIEW / 'OPERATING_PROFILE_SOP-2.16.md'), 'sha256': SOP_SHA}
        and revision['prior_prepared_resource'] == old_ref,
        'current_continuing_delegation_custody')
    owner = checked_ref(root, revision['owner_source']).decode('utf-8')
    require('\u4e0d\u590d\u6d3b\u5df2\u801765\u6b21\u65e7\u7968' in owner,
        'current_delegation_not_old65_refill')
    checked_ref(root, revision['sop_source'])
    require(old['upper_config'] == dict(path=str(q.UPPER.relative_to(q.ROOT)), sha256=q.UPPER_SHA)
        and old['prior_prepared_resource'] ==
            dict(path=str(q.PRIOR_RESOURCE.relative_to(q.ROOT)), sha256=q.PRIOR_SHA),
        'historical_governance_custody')
    upper = decode(checked_ref(root, old['upper_config']))
    require(type(upper['authorization']['per_native_seconds']) is int
        and REVIEW_LIMITS['run_seconds'] <= upper['authorization']['per_native_seconds']
        and upper['authorization']['parallel'] == 1
        and upper['authorization']['automatic_paid_retries'] == 0,
        'original_per_call_bounds')
    prior = decode(checked_ref(root, old['prior_prepared_resource']))
    require(prior['limits']['global_total'] == 63, 'original_resource63_intact')
    return revision


def historical_references(root, revision):
    """Whole old H65 graph is retained as unsigned, charged historical evidence."""
    history = revision['historical_qualification']
    require(type(history) is dict and set(history) == {
        'manifest', 'resource', 'intent', 'capture', 'outcome'}, 'historical_qualification_shape')
    expected = dict(manifest=OLD_REVIEW / 'qualification-r2/manifest.json',
        resource=OLD_REVIEW_RESOURCE, intent=OLD_REVIEW_INTENT,
        capture=OLD_REVIEW / 'native/qualification/capture-proof.json',
        outcome=OLD_REVIEW / 'native/qualification/outcome.json')
    references = []
    def retain(reference):
        checked_ref(root, reference)
        references.append(reference)
    for key, path in expected.items():
        require(history[key]['path'] == str(path), 'historical_qualification_path:' + key)
        retain(history[key])
    require(history['intent']['sha256'] == OLD_REVIEW_INTENT_SHA, 'original_h65_debit_pin')
    manifest = decode(read(physical(root, expected['manifest'])))
    old = decode(read(physical(root, expected['resource'])))
    debit = decode(read(physical(root, expected['intent'])))
    capture = decode(read(physical(root, expected['capture'])))
    outcome = decode(read(physical(root, expected['outcome'])))
    old_limits = dict(REVIEW_LIMITS, historical_debits=64, global_total=65, max_turns=24)
    require(old['schema_version'] == 'same_mission_corrective_qualification_resource_v1'
        and old['mission'] == revision['mission'] and old['limits'] == old_limits
        and old['driver'] == {'path': str(LEGACY_DRIVER), 'sha256': LEGACY_DRIVER_SHA}
        and old['purposes'] == {'qualification': dict(
            run_id='closure-r13-corrective-qualification',
            target_path=str(expected['manifest']),
            request_path=str(OLD_REVIEW / 'qualification-request.txt'))}
        and len(old['historical_intents']) == 64
        and revision['historical_intents'] == sorted(
            [*old['historical_intents'], history['intent']], key=lambda item: item['path'])
        and old['recovery_contract'] == revision['recovery_contract']
        and all(old[key] is False for key in ('automatic_retry', 'economic_allocation', 'refund', 'refill'))
        and all(old[key] is True for key in (
            'historical_charges_retained', 'native_sandbox_unchanged',
            'old_runtime_authorization_retired', 'no_runtime_purpose')),
        'spent65_resource_continuity')
    require(manifest['scoped_review_resource'] == old
        and manifest['scoped_review_resource_reference'] == history['resource']
        and manifest['recovery_contract'] == revision['recovery_contract'],
        'old65_frozen_manifest_resource')
    require(set(debit) == {'at', 'authorization_ref', 'resource_revision', 'status', 'unit'}
        and debit['authorization_ref'] == 'manifest-sha256:' + history['manifest']['sha256']
        and debit['resource_revision'] == history['resource']
        and debit['unit'] == 'qf-native-closure-r13-corrective-qualification'
        and debit['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'
        and timestamp(old['created_at']) <= timestamp(debit['at']) < timestamp(old['expires_at']),
        'old65_exact_charged_debit')
    execution = capture['execution']
    require(capture['native_success'] is True
        and execution['reason'] == 'exited' and type(execution['native_exit_code']) is int
        and execution['native_exit_code'] == 0 and execution['raw_complete'] is True
        and execution['error'] is None and execution['wrapper_signal'] is None
        and capture['binding']['task_id'] == revision['mission']
        and capture['binding']['run_id'] == 'closure-r13-corrective-qualification'
        and capture['binding']['authorization_ref'] == debit['authorization_ref']
        and outcome['status'] == 'NATIVE_SUCCESS_NOT_ACCEPTANCE'
        and type(outcome['independent_text']) is str and bool(outcome['independent_text'].strip())
        and outcome['receipt'] == capture['files']['receipt']
        and all(outcome[key] is False for key in ('signature_checked', 'automatic_retry', 'registration')),
        'old65_unsigned_complete_outcome')
    require(not os.path.lexists(physical(root, expected['manifest'].parent / 'accepted/actor-receipt.json'))
        and not os.path.lexists(physical(root, expected['manifest'].parent / 'accepted/registry-event.json')),
        'no_fabricated_old65_acceptance')
    rows = manifest['files']
    require(0 < len(rows) <= 96 and len({row['path'] for row in rows}) == len(rows),
        'old65_whole_frozen_inventory')
    for row in rows:
        reference = {key: row[key] for key in ('path', 'sha256')}
        body = checked_ref(root, reference)
        require(type(row['bytes']) is int and len(body) == row['bytes'], 'old65_file_bytes')
        references.append(reference)
    for reference in old['historical_intents']:
        retain(reference)
    recovery = revision['recovery_contract']
    require(set(recovery) == {'old_resource', 'old_manifest', 'failed_intent',
        'failed_capture', 'failed_outcome', 'failed_intent_copy', 'failed_invocation',
        'failed_invocation_copy', 'retired_unspent_runtime_intent_path'},
        'whole_h64_recovery_contract')
    for key, reference in recovery.items():
        if key != 'retired_unspent_runtime_intent_path':
            retain(reference)
    failed_capture = decode(checked_ref(root, recovery['failed_capture']))
    for key, reference in failed_capture['files'].items():
        if key in ('stdout', 'stderr'):
            path = physical(root, reference['path'])
            require(path.is_relative_to(root / R4 / 'closure-r12/native/qualification/capture')
                and path.name == key + '.raw', 'historical_h64_stream_custody')
            require(chain_reference(root, reference['path']) == reference,
                'historical_h64_stream_hash')
            references.append(reference)
        else:
            retain(reference)
    require(not os.path.lexists(physical(root, recovery['retired_unspent_runtime_intent_path'])),
        'old_runtime_retired_unspent')
    for key, reference in capture['files'].items():
        if key in ('stdout', 'stderr'):
            path = physical(root, reference['path'])
            require(path.is_relative_to(root / OLD_REVIEW / 'native/qualification/capture')
                and path.name == key + '.raw', 'historical_native_stream_custody')
            require(chain_reference(root, reference['path']) == reference, 'historical_native_stream_hash')
            references.append(reference)
        else:
            retain(reference)
    invocation_paths = (OLD_REVIEW / 'native/qualification/invocation.json',
        OLD_REVIEW_INTENT.parent / 'invocation.json')
    invocation = read(physical(root, invocation_paths[0]))
    require(invocation == read(physical(root, invocation_paths[1])), 'old65_dual_invocation')
    for path in invocation_paths:
        retain(ref(root, path))
    retain(ref(root, OLD_REVIEW / 'native/qualification/request.txt'))
    return list({item['path']: item for item in references}.values())


def exact_scope(root, manifest, signature, event_id, candidate):
    """The existing signer and Registry, not this Builder, authorize a mutation."""
    manifest, signature, candidate = map(Path, (manifest, signature, candidate))
    helper = load_helper(root)
    adapter, runtime, _, _ = helper.original_authority(root)
    h, _, _, registry, _, _ = runtime
    manifest_path = physical(root, manifest)
    signature_path = physical(root, signature)
    require(signature_path.parent == root / '15_hub_acceptance', 'original_signer_only')
    sig, _ = adapter._accepted(h, registry, root, manifest_path, signature_path, event_id)
    require(decode(read(signature_path)).get('decision') in {'ACCEPTED', 'ACCEPTED_WITH_NOTES'},
            'independent_acceptance_required')
    value = decode(read(manifest_path))
    scope = value.get('receiver_terminal_r14')
    require(value.get('scope') == 'EXACT_POST_REGISTRATION_TERMINAL_ONLY'
            and value.get('applicability') ==
                'THIS_TARGET_AUTHORIZES_ONLY_EXACT_SPENT_RECEIVER_CLOSEOUT; TRANSPORT_IS_NOT_RELEASED'
            and value.get('candidate_sources', {}).get('receiver_terminal_r14') == ref(root, candidate),
            'receiver_closeout_only_not_transport')
    require(type(scope) is dict and set(scope) == {
        'schema_version', 'event_id', 'candidate', 'original_engineering_manifest',
        'original_child_manifest', 'original_registration', 'expected_registry_sha256',
        'expected_config_sha256', 'native_intents', 'max_events', 'action',
        'paid_calls', 'database_restore', 'fenced_original_proof',
        'qualified_resource_revision', 'qualified_native_intent',
        'failed_h64', 'retired_old_runtime_intent_path', 'recovery_contract',
        'historical_qualification'},
        'qualification_scope')
    require(scope['schema_version'] == SCHEMA and scope['event_id'] == EVENT
            and scope['candidate'] == ref(root, candidate)
            and scope['original_engineering_manifest'] ==
                {'path': str(helper.FREEZE / 'manifest.json'), 'sha256': helper.ENGINEERING_PIN}
            and scope['original_child_manifest'] ==
                {'path': str(helper.REPORT / 'qualification/manifest.json'), 'sha256': helper.CHILD_PIN}
            and scope['original_registration'] ==
                {'path': str(helper.REPORT / 'qualification/registration/registered-receipt.json'),
                 'sha256': '729e38edaa8c7bbf4b4b55280200a32b40c0f27f2b0e819bd4a5eddef8cf82f7'}
            and scope['expected_registry_sha256'] == AFTER_REGISTRY
            and scope['fenced_original_proof'] == {'path': str(BASELINE), 'sha256': BASELINE_SHA}
            and scope['native_intents'] == 63 and scope['max_events'] == 4
            and scope['action'] == 'RETIRE_EXHAUSTED_EXACT_EPOCH'
            and scope['paid_calls'] == 0 and scope['database_restore'] is False,
            'qualification_exact_one_event')
    review = scope['qualified_resource_revision']
    revision = validate_resource(root, review)
    require(value.get('scoped_review_resource') == revision
        and value.get('scoped_review_resource_reference') == review
        and value.get('registry_role') == 'CURRENT_FROZEN_DELIVERY'
        and value.get('source24_changed') is False
        and value.get('no_runtime_authority') is True
        and value.get('candidate_sources') == {'receiver_terminal_r14': ref(root, candidate)}
        and manifest == REVIEW / 'qualification/manifest.json'
        and scope['recovery_contract'] == revision['recovery_contract']
        and value.get('recovery_contract') == revision['recovery_contract']
        and scope['historical_qualification'] == revision['historical_qualification']
        and value.get('historical_qualification') == revision['historical_qualification']
        and scope['failed_h64'] == revision['recovery_contract']['failed_intent']
        and scope['retired_old_runtime_intent_path'] ==
            revision['recovery_contract']['retired_unspent_runtime_intent_path'],
        'qualified_bounded_resource66')
    historical_references(root, revision)
    require(scope['qualified_native_intent'] == dict(
        path=str(NEW_INTENT), unit='qf-native-' + RUN_ID),
        'qualified_native_intent_scope')
    require(not os.path.lexists(physical(root,scope['retired_old_runtime_intent_path'])),
        'old_runtime_retired_unspent')
    require(all(not os.path.lexists(physical(root,old/name))
        for old in OLD_TERMINALS for name in
        ('retirement-intent.json','retirement-receipt.json','rollback-receipt.json')),
        'old_terminal_attempt_must_not_compete')
    chain = verified_consumption_chain(root, value)
    consumption = chain['receipt']
    require(consumption['manifest'] == ref(root, manifest)
        and consumption['resource'] == review and consumption['registry_event_id'] == event_id,
        'qualification_consumed_before_deployment')
    return helper, scope, {'manifest': ref(root, manifest), 'signature': sig,
                           'registry_event_id': event_id, 'consumption_chain': chain['chain']}


def verified_consumption_chain(root, manifest):
    consumer = REVIEW / 'consume_review_r14.py'
    rows = [row for row in manifest['files'] if row['path'] == str(consumer)]
    require(len(rows) == 1 and ref(root, consumer) ==
        {key: rows[0][key] for key in ('path', 'sha256')}, 'qualified_consumer_pin')
    result = subprocess.run([sys.executable, '-B', str(physical(root, consumer)),
        '--phase', 'qualification', '--verify-only'], capture_output=True, timeout=20)
    require(result.returncode == 0, 'complete_native_actor_consumption_unverified')
    value = decode(result.stdout)
    require(set(value) == {'verified_consumption', 'receipt', 'chain'}
        and value['verified_consumption'] is True and type(value['chain']) is list
        and 0 < len(value['chain']) <= 256, 'complete_consumption_proof')
    # The bounded chain now also includes the whole H64/H65 history graph.
    require(len({item['path'] for item in value['chain']}) == len(value['chain']),
        'unique_consumption_chain')
    for reference in value['chain']:
        require(set(reference) == {'path', 'sha256'} and chain_reference(root, reference['path']) == reference,
            'complete_consumption_reference')
    return value


def fenced_baseline(root, helper):
    record = decode(helper.raw(root, BASELINE, BASELINE_SHA))
    require(record['schema_version'] == 'original_registration_fenced_custody_v1'
            and record['all_five_original_fences_held'] is True
            and record['original_helper'] == {'path': str(HELPER), 'sha256': HELPER_SHA}
            and record['paid_calls'] == 0 and record['production_writes'] is False
            and record['signing'] is False, 'original_fenced_capture_identity')
    proof = record['original_proof']
    require(proof['status'] == 'ORIGINAL_REGISTRATION_PROVEN_RECEIVER_INTEGRATION_UNQUALIFIED'
            and proof['live_receiver_completion_written'] is False
            and proof['registration_calls'] == proof['paid_calls'] == 0
            and len(proof['retained_native_intents']) == 63
            and proof['registry_transition']['after_sha256'] == AFTER_REGISTRY,
            'full_original_fenced_helper_proof')
    return proof


def make_plan(root, helper, scope, qualification, proof):
    before = read(physical(root, ACTIVE))
    require(digest(before) == scope['expected_config_sha256']
            and before == read(physical(root, CONTROL / 'config.json')),
            'active_exact_original_config')
    config = decode(before)
    require(config['enabled'] is True and config['max_events'] == 4
            and config['include_registered_descendants'] is False
            and config['receiving_epoch']['epoch_id'] == 'successor11-terminal-r7-20261001',
            'one_event_exhausted_config')
    after = encode(dict(config, enabled=False))
    require(read(physical(root, LIVE)) and digest(read(physical(root, LIVE))) == AFTER_REGISTRY,
            'current_F_registered_registry')
    f_publication = physical(root, helper.POLICY / 'publication.json')
    receipt = decode(read(f_publication))
    require(receipt['status'] == 'REGISTERED_READ_BACK_NOT_ACCEPTANCE', 'actual_F_receipt')
    reg_bytes = encode(receipt)
    reg_ref = {'path': str(CONTROL / 'registration-result.json'), 'sha256': digest(reg_bytes)}
    completion = dict(status='REGISTERED_AWAITING_ORIGINAL_OBSERVER', event_id=EVENT,
        registration=reg_ref, next_consumer='observer_candidate_bridge -> existing Worker API/lease/result',
        economic_result=False, autonomous_research_execution_proven=False)
    body = encode(completion)
    plan = dict(schema_version=SCHEMA, event_id=EVENT, qualification=qualification,
        fenced_original_proof=scope['fenced_original_proof'],
        qualified_resource_revision=scope['qualified_resource_revision'],
        qualified_native_intent=scope['qualified_native_intent'],
        failed_h64=scope['failed_h64'],
        retired_old_runtime_intent_path=scope['retired_old_runtime_intent_path'],
        recovery_contract=scope['recovery_contract'],
        historical_qualification=scope['historical_qualification'],
        original_unknown=UNKNOWN, proof_sha256=digest(encode(proof)),
        original_F_publication=ref(root, helper.POLICY / 'publication.json'),
        original_H63_signature={'path': str(helper.SIGNATURE), 'sha256': helper.SIGNATURE_PIN},
        registry_after_sha256=AFTER_REGISTRY, config_before_sha256=digest(before),
        config_after_sha256=digest(after), registration_result_sha256=digest(reg_bytes),
        completion_sha256=digest(body), max_events=4, retained_native_intents=63,
        no_new_paid_calls=True, no_database_restore=True)
    return plan, proof, before, after, reg_bytes, body


def wrapper_quiet(root):
    unit = 'qf-settlement-' + EVENT[:24] + '.service'
    result = subprocess.run(['systemctl', 'show', unit, '--property=ActiveState', '--value'],
                            capture_output=True, text=True, timeout=6)
    require(result.returncode == 0 and result.stdout.strip() in {'inactive', 'failed'},
            'original_wrapper_not_quiet')


def exact_native_inventory(root, inventory, proof, plan):
    refs = proof['retained_native_intents']
    require(len(refs) == 63 and len({item['path'] for item in refs}) == 63,
        'retained_intent_contract')
    qualified = plan['qualified_native_intent']['path']
    failed = plan['failed_h64']
    old65 = plan['historical_qualification']['intent']
    history = sorted([*refs, failed, old65], key=lambda item: item['path'])
    require(len({item['path'] for item in history}) == 65
        and qualified == str(NEW_INTENT) and qualified not in {item['path'] for item in history}
        and set(inventory) == {item['path'] for item in history} | {qualified}
        and len(inventory) == 66, 'exact_63_plus_failed_h64_old_h65_new_h66')
    for reference in history:
        require(ref(root, reference['path']) == reference
            and decode(read(physical(root, reference['path']))) == inventory[reference['path']],
            'historical_debit_changed')
    require(not os.path.lexists(physical(root,plan['retired_old_runtime_intent_path'])),
        'retired_old_runtime_must_remain_unused')
    revision = validate_resource(root, plan['qualified_resource_revision'])
    require(revision['historical_intents'] == history
        and revision['recovery_contract'] == plan['recovery_contract']
        and revision['historical_qualification'] == plan['historical_qualification'],
        'signed_resource_drift')
    historical_references(root, revision)
    target = ref(root, REVIEW / 'qualification/manifest.json')
    require(target == plan['qualification']['manifest'], 'qualified_target_changed')
    value = decode(read(physical(root, qualified)))
    require(set(value) == {'at', 'authorization_ref', 'resource_revision', 'status', 'unit'}
        and value['authorization_ref'] == 'manifest-sha256:' + target['sha256']
        and value['resource_revision'] == plan['qualified_resource_revision']
        and value['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'
        and value['unit'] == plan['qualified_native_intent']['unit'] == 'qf-native-' + RUN_ID
        and inventory[qualified] == value, 'qualified_native_intent_identity')
    at = timestamp(value['at'])
    require(timestamp(revision['created_at']) <= at < timestamp(revision['expires_at'])
        and at <= datetime.now(timezone.utc), 'qualified_native_intent_time')


def recheck(root, helper, proof, plan, before, after, *, allow_after):
    require(all(not os.path.lexists(physical(root,old/name)) for old in OLD_TERMINALS for name in
        ('retirement-intent.json','retirement-receipt.json','rollback-receipt.json')),
        'old_terminal_attempt_must_not_compete')
    current = read(physical(root, ACTIVE))
    require(current in ((before, after) if allow_after else (before,)), 'active_config_conflict')
    require(digest(read(physical(root, LIVE))) == AFTER_REGISTRY, 'registry_changed')
    require(read(physical(root, CONTROL / 'config.json')) == before, 'original_event_config_changed')
    require(digest(read(physical(root, helper.SIGNATURE))) == helper.SIGNATURE_PIN,
            'original_signature_changed')
    require(digest(read(physical(root, UNKNOWN['path']))) == UNKNOWN['sha256'],
            'original_unknown_changed')
    require(digest(read(physical(root, helper.POLICY / 'publication.json')))
            == plan['original_F_publication']['sha256'], 'original_publication_changed')
    for item in proof['immutable_proof']:
        if item['path'] != helper.LIVE:
            require(digest(read(physical(root, item['path']))) == item['sha256'],
                    'immutable_ref_changed')
    for item in proof['retained_native_intents']:
        require(digest(read(physical(root, item['path']))) == item['sha256'],
                'native_intent_changed')
    config = decode(before)
    guard = helper.module(root, Path(config['operating_resource_guard']['path']),
                          config['operating_resource_guard']['sha256'])
    oldguard = guard.module(root, dict(path=str(guard.ORIGINAL_GUARD),
                                       sha256=guard.ORIGINAL_GUARD_SHA))
    exact_native_inventory(root, oldguard.inventory(root), proof, plan)
    # Recheck original Root/Source and signed H63 using the original authority.
    adapter, runtime, _, _ = helper.original_authority(root)
    h, _, _, registry, _, _ = runtime
    qualification = plan['qualification']
    for reference in qualification['consumption_chain']:
        require(chain_reference(root, reference['path']) == reference, 'fenced_consumption_chain_changed')
    manifest_ref, signature_ref = qualification['manifest'], qualification['signature']
    helper.checked(root, manifest_ref)
    helper.checked(root, signature_ref)
    helper.checked(root, plan['qualified_resource_revision'])
    actual, _ = adapter._accepted(h, registry, root,
        physical(root, manifest_ref['path']), physical(root, signature_ref['path']),
        qualification['registry_event_id'])
    require(actual == signature_ref, 'qualified_acceptance_changed')


def retirement_result(plan, before, after, registration_sha256, completion_sha256):
    return dict(schema_version=SCHEMA, status='EXACT_ONE_EVENT_RETIRED_NO_NEW_AUTHORITY',
        event_id=EVENT, intent_sha256=digest(encode(plan)),
        registration_result={'path': str(CONTROL / 'registration-result.json'), 'sha256': registration_sha256},
        completion={'path': str(CONTROL / 'completion.json'), 'sha256': completion_sha256},
        config_before_sha256=digest(before), config_after_sha256=digest(after),
        original_unknown=UNKNOWN, original_H63_signature=plan['original_H63_signature'],
        paid_calls=0, economic_evidence=False, research_dispatch=False,
        rollback='Restore only exact owned active config; keep historical receipts; never restore database')


def phase_write(root, plan, before, after, reg_bytes, completion_bytes, *, failure_after=None):
    """Called only with original fences, authenticated scope and rechecks held."""
    owned = physical(root, OWNED)
    intent = owned / 'retirement-intent.json'
    completion = physical(root, CONTROL / 'completion.json')
    registration = physical(root, CONTROL / 'registration-result.json')
    receipt = owned / 'retirement-receipt.json'
    result = retirement_result(plan, before, after, digest(reg_bytes), digest(completion_bytes))
    expected_receipt = encode(result)
    original = read(physical(root, ACTIVE))
    require(original in (before, after), 'active_conflict')
    capacity = os.statvfs(root)
    require(capacity.f_bavail * capacity.f_frsize >= 4294967296, 'recovery_capacity_floor')
    require(not (owned / 'rollback-receipt.json').exists(), 'rolled_back_epoch_not_rearmed')
    if receipt.exists():
        require(read(receipt) == expected_receipt, 'retirement_receipt_conflict')
    if intent.exists():
        require(read(intent) == encode(plan), 'intent_conflict')
    else:
        require(original == before and not registration.exists() and not completion.exists()
                and not receipt.exists(), 'unowned_partial_before_intent')
    for path, expected in ((registration, reg_bytes), (completion, completion_bytes)):
        if path.exists():
            require(read(path) == expected, 'append_conflict:' + path.name)
    if not intent.exists():
        append_exact(intent, encode(plan))
    if failure_after == 'intent':
        raise RuntimeError('injected_after_intent')
    append_exact(registration, reg_bytes)
    if failure_after == 'registration':
        raise RuntimeError('injected_after_registration')
    append_exact(completion, completion_bytes)
    if failure_after == 'completion':
        raise RuntimeError('injected_after_completion')
    atomic_exact(physical(root, ACTIVE), before, after)
    if failure_after == 'config':
        raise RuntimeError('injected_after_config')
    require(read(registration) == reg_bytes and read(completion) == completion_bytes
            and read(physical(root, ACTIVE)) == after, 'post_transition_readback')
    append_exact(receipt, expected_receipt)
    return result


def restore_config_only(root, plan, before, after):
    """Rollback this owned active pointer only; historical receipts are append-only."""
    expected_retirement = retirement_result(plan, before, after,
        plan['registration_result_sha256'], plan['completion_sha256'])
    require(read(physical(root, OWNED / 'retirement-receipt.json')) == encode(expected_retirement),
        'owned_receipt_required')
    require(digest(read(physical(root, LIVE))) == AFTER_REGISTRY, 'registry_changed')
    result = {'schema_version': SCHEMA, 'status': 'OWNED_ACTIVE_CONFIG_RESTORED',
              'event_id': EVENT, 'retirement_receipt': ref(root, OWNED / 'retirement-receipt.json'),
              'active_config_sha256': digest(before), 'receiver_operational': False,
              'historical_receipts_preserved': True, 'database_restored': False}
    rollback_receipt = physical(root, OWNED / 'rollback-receipt.json')
    if rollback_receipt.exists():
        require(read(rollback_receipt) == encode(result), 'rollback_receipt_conflict')
    atomic_exact(physical(root, ACTIVE), after, before)
    append_exact(rollback_receipt, encode(result))
    return result


def main():
    global LOADER_BINDING_REF
    require(sys.platform == 'linux' and HERE == ROOT / LOADER_NAMESPACE and HERE.resolve() == HERE,
            'actual_versioned_candidate_path_only')
    sys.path.insert(0, str(ROOT / '10_scripts'))
    parser = argparse.ArgumentParser()
    parser.add_argument('--qualified-manifest', required=True)
    parser.add_argument('--qualified-signature', required=True)
    parser.add_argument('--qualified-event-id', required=True)
    parser.add_argument('--loader-binding-path', required=True)
    parser.add_argument('--loader-binding-sha256', required=True)
    args = parser.parse_args()
    LOADER_BINDING_REF = {'path': args.loader_binding_path, 'sha256': args.loader_binding_sha256}
    helper, scope, qualification = exact_scope(ROOT, args.qualified_manifest,
        args.qualified_signature, args.qualified_event_id, OWNED / 'retire_epoch_r14.py')
    # Preserve the original proof and replay checks, then stop before mutation.
    intent_path = ROOT / OWNED / 'retirement-intent.json'
    proof = fenced_baseline(ROOT, helper)
    if intent_path.exists():
        plan = decode(read(intent_path))
        require(plan['qualification'] == qualification and plan['event_id'] == EVENT,
                'replay_qualification_identity')
        before = read(physical(ROOT, CONTROL / 'config.json'))
        after = encode(dict(decode(before), enabled=False))
        reg_bytes = encode(decode(read(physical(ROOT, helper.POLICY / 'publication.json'))))
        completion_bytes = encode(dict(status='REGISTERED_AWAITING_ORIGINAL_OBSERVER', event_id=EVENT,
            registration={'path': str(CONTROL / 'registration-result.json'), 'sha256': digest(reg_bytes)},
            next_consumer='observer_candidate_bridge -> existing Worker API/lease/result',
            economic_result=False, autonomous_research_execution_proven=False))
        require(plan['config_before_sha256'] == digest(before)
                and plan['config_after_sha256'] == digest(after)
                and plan['registration_result_sha256'] == digest(reg_bytes)
                and plan['completion_sha256'] == digest(completion_bytes), 'replay_exact_plan')
        require(plan['fenced_original_proof'] == scope['fenced_original_proof']
                and plan['qualified_resource_revision'] == scope['qualified_resource_revision']
                and plan['qualified_native_intent'] == scope['qualified_native_intent']
                and plan['failed_h64'] == scope['failed_h64']
                and plan['retired_old_runtime_intent_path'] ==
                    scope['retired_old_runtime_intent_path']
                and plan['recovery_contract'] == scope['recovery_contract']
                and plan['historical_qualification'] == scope['historical_qualification']
                and digest(encode(proof)) == plan['proof_sha256'], 'replay_original_fenced_proof')
    else:
        plan, proof, before, after, reg_bytes, completion_bytes = make_plan(
            ROOT, helper, scope, qualification, proof)
        require(digest(encode(proof)) == plan['proof_sha256'], 'original_full_proof_hash')
    require(plan['config_before_sha256'] == scope['expected_config_sha256'], 'qualified_config_pin')
    wrapper_quiet(ROOT)
    with fences():
        fence_started = time.monotonic()
        recheck(ROOT, helper, proof, plan, before, after, allow_after=intent_path.exists())
        wrapper_quiet(ROOT)
        require(time.monotonic() - fence_started <= 15, 'fenced_recheck_timeout_no_write')
        result = dict(status='VERSIONED_LOADER_PREWRITE_GATES_ONLY_NOT_RETIREMENT',
                      loader_binding=LOADER_BINDING_REF, original_qualification=qualification,
                      production_execution=False, phase_write_executed=False,
                      new_resource_consumed=False, transport_released=False)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
