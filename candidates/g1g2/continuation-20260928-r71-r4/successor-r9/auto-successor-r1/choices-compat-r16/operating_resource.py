"""Owner-bounded receiver transport resources; never an economic allocator.

Main supplies STATE/resource-revisions/choices-compat-r16/revision.json:
schema_version=receiver_operating_resource_revision_v1, at, expires_at, source
(HERE RECEIVED.txt exact original388c bytes), quantity_basis=QUANTITY_BASIS,
source_references (nonempty refs including PARENT), original_config
(HERE/config-before.json ref), manifest (HERE/review-r16/manifest.json ref),
event (full settlement event ref), historical_debits (15 intent/receipt refs,
optional terminal_reconciliation), limits=LIMITS, purposes=purpose_map(event),
runtime_inputs (guard + operating_entry + immutable runner refs),
research_allocation=false. The CURRENT_FROZEN manifest contains files
{path,sha256,bytes} plus receiver_operating_config and
receiver_operating_config (complete config WITHOUT revisionref),
plus
receiver_operating_resource equal to this record WITHOUT schema_version/manifest.
This avoids a manifest/revision self-hash cycle; the revision is excluded from
manifest files. Later Main writes HERE/review-r16/actor-receipt.json with exactly
{signature:ref, registry_readback:ref}; it grants no unsigned authority.

validate(root, revision_ref) is read-only. reserve(..., revision_ref) writes ONLY
one protected launch intent after all gates. Existing matching intent returns
False, including unknown submissions: no retry, refund, launch, signing or API.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import types

ROOT = Path('/opt/quant-fabric')
STATE = Path('09_configs/research_settlement_receiver_state')
BASE = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1')
HERE = BASE / 'choices-compat-r16'
REVISION = STATE / 'resource-revisions/choices-compat-r16/revision.json'
OLD_EVENT = '65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d'
EVENT_PREFIX = '3c2b5fd2e9c3e8feb733'
RUNNER = Path('10_scripts/research_settlement_runner_r1.py')
RUNNER_PIN = '6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f'
IDENTITY = BASE / 'finite-migration-r13/receiver-compat/receiver_identity21.py'
IDENTITY_PIN = 'f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'
OWNER = HERE / 'RECEIVED.txt'
OWNER_PIN = '388c3ca7ac1189917b81c828cb880c849a91296f8c3d83c0a3fcdc9d6858a1b8'
BASELINE_PIN = '309a317324bcd21ae84ea139f6e17f1eb8080fcc9bac14ca03bd45bdc70567bb'
PARENT = STATE / 'resource-revisions/intake-identity-r15/revision.json'
PARENT_PIN = '751a2c1f207f5851f6082e5ce48b274ed6f17aefc314c6df292fc69e6adef44d'
QUANTITY_BASIS = 'MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL'
LIMITS = dict(historical_debits=15, additional_calls=3, global_total=18,
              parallel=1, paid_retries=0, max_turns=48, per_native_seconds=450)
FIELDS = {'schema_version', 'at', 'expires_at', 'source', 'source_references',
          'original_config', 'manifest', 'event', 'historical_debits', 'limits',
          'purposes', 'runtime_inputs', 'research_allocation', 'quantity_basis'}


def require(ok, reason):
    if not ok:
        raise ValueError('operating_resource:' + reason)


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()


def decode(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, 'duplicate_json_key')
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'nonfinite_json'))


def physical(root, rel):
    rel = Path(rel)
    require(not rel.is_absolute() and '..' not in rel.parts, 'reference_scope')
    path = root / rel
    require(path.resolve() == path and path.is_relative_to(root), 'physical_path')
    return path


def raw(path, limit=2097152):
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= limit, 'physical_file')
    with path.open('rb') as stream:
        value = stream.read(limit + 1)
    require(len(value) <= limit, 'file_bound')
    return value


def checked(root, ref, limit=2097152):
    require(isinstance(ref, dict) and set(ref) == {'path', 'sha256'}, 'reference_fields')
    require(isinstance(ref['sha256'], str) and len(ref['sha256']) == 64
            and all(c in '0123456789abcdef' for c in ref['sha256']), 'reference_pin')
    value = raw(physical(root, ref['path']), limit)
    require(hashlib.sha256(value).hexdigest() == ref['sha256'], 'reference_hash:' + ref['path'])
    return value


def module(root, rel, pin):
    path = physical(root, rel)
    value = types.ModuleType(path.stem)
    value.__file__ = str(path)
    exec(compile(checked(root, dict(path=str(rel), sha256=pin)), str(path), 'exec'), value.__dict__)
    return value


def qualified(root):
    identity = module(root, IDENTITY, IDENTITY_PIN)
    release = identity.release(root, root / identity.RELEASE, identity.RELEASE_SHA)
    registry = identity.authority_registry(root, release)
    identity.acceptance(root, release, registry)
    for name, pin in release['source_pins'].items():
        require(Path(name).name == name and name.endswith('.py'), 'source21_name')
        checked(root, dict(path='10_scripts/' + name, sha256=pin))
    require(len(release['source_pins']) == 21, 'source21_closure')
    h, adapter = identity.original(root)
    return h, adapter, registry, release['source_pins']


def purpose_map(event):
    eid = event['event_id']
    return {
        'qualification': dict(run_id='consumer-choices-r16-qual',
            control=str(STATE / OLD_EVENT / 'repairs/choices-r16-qual'), role='acceptor'),
        'governance': dict(run_id=EVENT_PREFIX + '-gov', control=str(STATE / eid / 'repairs/choices-r16'), role='governance'),
        'acceptor': dict(run_id=EVENT_PREFIX + '-qual', control=str(STATE / eid / 'repairs/choices-r16'), role='acceptor')}


def intent_rel(purpose):
    return str(Path(purpose['control']) / 'native-attempts' / purpose['role'] / 'launch-intent.json')


def inventory(root):
    paths = sorted((root / STATE).rglob('launch-intent.json'))
    require(len(paths) <= 128, 'inventory_bound')
    result = {}
    for path in paths:
        value = decode(raw(path))
        if 'native-attempts' in path.relative_to(root / STATE).parts:
            require(isinstance(value.get('unit'), str) and value['unit'].startswith('qf-native-'), 'unknown_native_intent')
            result[str(path.relative_to(root))] = value
        else:
            require(not str(value.get('unit', '')).startswith('qf-native-'), 'native_intent_wrong_scope')
    return result


def captured(receipt_path, entry, limit=16777216):
    name = entry.get('file')
    require(isinstance(name, str) and Path(name).name == name and name not in {'', '.', '..'}, 'raw_capture_scope')
    value = raw(receipt_path.parent / name, limit)
    require(hashlib.sha256(value).hexdigest() == entry.get('sha256'), 'raw_capture_hash')
    if 'bytes' in entry:
        require(type(entry['bytes']) is int and entry['bytes'] == len(value), 'raw_capture_bytes')
    return value


def historical(root, row, files, now):
    intent = decode(checked(root, row['intent']))
    receipt_path = physical(root, row['receipt']['path'])
    receipt = decode(checked(root, row['receipt']))
    binding, execution = receipt.get('binding', {}), receipt.get('execution', {})
    require(receipt.get('schema') == 'native-run/v1' and receipt.get('authority') == 'capture_only_not_acceptance'
            and binding.get('run_id') == intent.get('unit', '').removeprefix('qf-native-')
            and binding.get('authorization_ref') == intent.get('authorization_ref')
            and binding.get('task_id') == 'CODEX-QUANT-ROOT-ASCENT-20260909'
            and binding.get('source_id') == 'existing-hermes-governance-acceptor', 'historical_binding')
    manifest = decode(captured(receipt_path, dict(file='manifest.json', sha256=receipt['manifest_sha256'])))
    require(manifest.get('binding') == binding and manifest.get('schema') == 'native-run/v1', 'historical_manifest')
    require(decode(raw(receipt_path.parent / 'execution.json')) == execution
            and execution.get('origin') == 'observed_process' and execution.get('raw_complete') is True
            and type(execution.get('native_exit_code')) is int, 'historical_terminal')
    for stream in ('stdout', 'stderr'):
        captured(receipt_path, receipt['raw'][stream])
    if receipt.get('result_available') is True:
        captured(receipt_path, receipt['result_slice'])
    if execution.get('reason') == 'exited':
        require(execution.get('error') is None and execution.get('wrapper_signal') is None, 'historical_unknown_failure')
        return
    require(execution.get('reason') == 'timeout' and execution['native_exit_code'] == -9
            and intent['unit'] == 'qf-native-consumer-migration-r11-qual', 'historical_unknown_terminal')
    ref = row.get('terminal_reconciliation')
    require(isinstance(ref, dict) and files.get(ref.get('path')) == ref.get('sha256'), 'timeout_witness_manifest')
    witness = decode(checked(root, ref))
    require(witness.get('schema_version') == 'native_terminal_reconciliation_v1'
            and witness.get('intent') == row['intent'] and witness.get('receipt') == row['receipt']
            and witness.get('native_unit') == intent['unit'] + '.service', 'timeout_witness_identity')
    systemd = witness.get('systemd', {})
    require(systemd.get('ActiveState') in {'inactive', 'failed'}
            and type(systemd.get('ExecMainStatus')) is int and systemd['ExecMainStatus'] == 124
            and type(systemd.get('ExecMainCode')) is int and systemd['ExecMainCode'] == 1
            and witness.get('active_jobs') == [], 'timeout_not_terminal')
    deadline = datetime.fromisoformat(witness['native_deadline_at'])
    observed = datetime.fromisoformat(witness['observed_at'])
    require(deadline.tzinfo is not None and observed.tzinfo is not None and deadline < observed <= now
            and witness.get('terminal_status') == 'TIMEOUT_FAILURE_PRESERVED_NOT_ACCEPTANCE'
            and witness.get('acceptance') is False and witness.get('native_retry_allowed') is False, 'timeout_not_failure_preserved')


def actor(root, revision, trust):
    path = physical(root, HERE / 'review-r16/actor-receipt.json')
    envelope = decode(raw(path))
    require(set(envelope) == {'signature', 'registry_readback'}, 'actor_receipt_fields')
    signature = decode(checked(root, envelope['signature']))
    row = decode(checked(root, envelope['registry_readback']))
    require(signature.get('manifest_path') == str(root / revision['manifest']['path'])
            and signature.get('manifest_sha256') == revision['manifest']['sha256'], 'actor_frozen_manifest')
    h, adapter, registry, _ = trust
    sig_ref, event_raw = adapter._accepted(h, registry, root, root / revision['manifest']['path'],
                                         root / envelope['signature']['path'], row['event_id'])
    require(sig_ref == envelope['signature'] and decode(event_raw) == row, 'actor_original_acceptance')
    for label in ('p0', 'p1', 'p2'):
        rel = Path('15_hub_acceptance/review_snapshots') / (signature['delivery_identity'] + '.' + label + '.json')
        checked(root, dict(path=str(rel), sha256=signature[label + '_snapshot_sha256']))


def validate(root, revision_ref, *, observe=False):
    root = Path(root)
    require(root == ROOT and root.resolve() == root and root.is_dir(), 'fixed_root')
    state = physical(root, STATE)
    require(state.is_dir() and state.stat().st_mode & 0o777 == 0o700, 'protected_state_mode')
    require(revision_ref['path'] == str(REVISION), 'fixed_revision_path')
    revision = decode(checked(root, revision_ref))
    require(set(revision) == FIELDS and revision['schema_version'] == 'receiver_operating_resource_revision_v1'
            and revision['research_allocation'] is False and revision['limits'] == LIMITS
            and revision['quantity_basis'] == QUANTITY_BASIS, 'bounded_revision')
    require(revision['source'] == dict(path=str(OWNER), sha256=OWNER_PIN)
            and len(checked(root, revision['source'])) > 0, 'owner_source')
    refs = revision['source_references']
    require(isinstance(refs, list) and 0 < len(refs) <= 16
            and len({r['path'] for r in refs}) == len(refs), 'owner_basis_refs')
    for ref in refs:
        checked(root, ref)
    parent_ref = dict(path=str(PARENT), sha256=PARENT_PIN)
    require(parent_ref in refs, 'authoritative_r13_parent')
    parent = decode(checked(root, parent_ref))
    require(revision['original_config'] == dict(path=str(HERE / 'config-before.json'),sha256=BASELINE_PIN), 'original_config_path')
    baseline = decode(checked(root, revision['original_config']))
    now = datetime.now(timezone.utc)
    created, expires = map(datetime.fromisoformat, (revision['at'], revision['expires_at']))
    old_expires = datetime.fromisoformat(baseline['expires_at'])
    require(created.tzinfo is not None and expires.tzinfo is not None and old_expires.tzinfo is not None
            and created <= now and created < expires <= min(created + timedelta(hours=6), old_expires)
            and (observe or now < expires), 'resource_window')
    require(revision['manifest']['path'] == str(HERE / 'review-r16/manifest.json'), 'fixed_manifest_path')
    manifest = decode(checked(root, revision['manifest']))
    require(manifest.get('status') == 'CURRENT_FROZEN'
            and manifest.get('receiver_operating_resource') == {k: v for k, v in revision.items() if k not in {'schema_version', 'manifest'}}, 'frozen_resource_scope')
    entries = manifest['files']
    require(isinstance(entries, list) and 0 < len(entries) <= 128
            and len({r['path'] for r in entries}) == len(entries), 'manifest_closure')
    files = {}
    for entry in entries:
        require(set(entry) in ({'path', 'sha256'}, {'path', 'sha256', 'bytes'}), 'manifest_file_fields')
        ref = {k: entry[k] for k in ('path', 'sha256')}
        data=checked(root, ref)
        if 'bytes' in entry:
            require(type(entry['bytes']) is int and len(data) == entry['bytes'], 'manifest_file_bytes')
        files[ref['path']] = ref['sha256']
    require(str(REVISION) not in files, 'manifest_revision_hash_cycle')
    for key in ('receiver_operating_config',):
        require(isinstance(manifest.get(key), dict)
                and 'operating_resource_revision' not in manifest[key], 'config_revision_hash_cycle')
    event = decode(checked(root, revision['event']))
    eid = event.get('event_id')
    require(isinstance(eid, str) and len(eid) == 64 and eid[:20] == EVENT_PREFIX
            and all(c in '0123456789abcdef' for c in eid)
            and event.get('schema_version') == 'research_settlement_event_v1'
            and event.get('kind') == 'FINITE_ALLOCATION_SETTLED', 'exact_new09_event')
    stable = {k: event[k] for k in ('schema_version', 'policy', 'allocation', 'kind')}
    require(hashlib.sha256(encoded(stable)).hexdigest() == eid, 'event_identity_digest')
    require(revision['purposes'] == purpose_map(event), 'exact_three_purposes')
    inputs = revision['runtime_inputs']
    required = {str(HERE / name) for name in ('operating_resource.py', 'operating_entry.py')} | {str(RUNNER)}
    require(isinstance(inputs, list) and {r['path'] for r in inputs} == required
            and len(inputs) == len(required), 'runtime_input_closure')
    for ref in inputs:
        checked(root, ref)
        require(files.get(ref['path']) == ref['sha256'], 'signed_runtime_input')
    require(next(r['sha256'] for r in inputs if r['path'] == str(RUNNER)) == RUNNER_PIN, 'immutable_runner')
    trust = qualified(root)
    rows = revision['historical_debits']
    require(isinstance(rows, list) and len(rows) == 15
            and len({r['intent']['path'] for r in rows}) == 15, 'fifteen_historical_debits')
    require(rows[:14] == parent['historical_debits'], 'original_fourteen_history_exact')
    require(rows[14]['intent']['path'] == str(STATE / OLD_EVENT / 'repairs/intake-r15-qual/native-attempts/acceptor/launch-intent.json'), 'r15_qualification_history_exact')
    parent_guard=module(root, BASE/'intake-identity-r15/operating_resource.py',
        '4db685ccdd84af3d96dae966dc98a1af666e3618fe934cba205388bc6473b173')
    parent_guard.actor(root,parent,trust)
    for index, control in ((11, 'consumer-migration-r13'), (12, 'consumer-migration-r13-runtime')):
        require(rows[index]['intent']['path'] == str(STATE / OLD_EVENT / 'repairs' / control /
            'native-attempts/acceptor/launch-intent.json'), 'r13_eligibility_runtime_history_exact')
    for row in rows:
        historical(root, row, files, now)
    inv = inventory(root)
    history = {r['intent']['path'] for r in rows}
    require(len({inv[r]['unit'] for r in history if r in inv}) == 15
            and len({r['receipt']['path'] for r in rows}) == 15, 'unique_actual_historical_debits')
    planned = {intent_rel(p): name for name, p in revision['purposes'].items()}
    require(history <= set(inv) and (set(inv) - history) <= set(planned) and len(inv) <= 18, 'exact_global_inventory')
    for rel in set(inv) - history:
        purpose = revision['purposes'][planned[rel]]
        require(inv[rel].get('unit') == 'qf-native-' + purpose['run_id']
                and inv[rel].get('resource_revision') == revision_ref
                and inv[rel].get('status') == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'planned_intent_identity')
        invocation(root, root / purpose['control'], root / rel,
                   {k: inv[rel][k] for k in ('at', 'unit', 'authorization_ref', 'status')},
                   purpose, revision_ref, dict(revision=revision, baseline=baseline, event=event))
    if any(planned.get(rel) in {'governance', 'acceptor'} for rel in inv):
        actor(root, revision, trust)
    return dict(revision=revision, inventory=inv, trust=trust, event=event, baseline=baseline)


@contextmanager
def locked(path):
    require(path.resolve() == path, 'physical_lock')
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def quiet(root, purpose):
    wrapper = ('qf-settlement-choices-r16-qual.service' if purpose['run_id'] == 'consumer-choices-r16-qual'
               else 'qf-settlement-' + Path(purpose['control']).name[:24] + '.service')
    units = subprocess.run(['systemctl', 'list-units', 'qf-native-*', 'qf-settlement-*',
        '--state=active,activating,deactivating', '--no-legend', '--plain', '--no-pager'],
        check=True, capture_output=True, text=True, timeout=5).stdout
    require(all(line.split()[0] == wrapper for line in units.splitlines() if line.split()), 'parallel_native_or_receiver')
    jobs = subprocess.run(['systemctl', 'list-jobs', '--no-legend', '--plain', '--no-pager'],
        check=True, capture_output=True, text=True, timeout=5).stdout
    require(all(len(c := line.split()) < 2 or not c[1].startswith(('qf-native-', 'qf-settlement-'))
                or c[1] == wrapper for line in jobs.splitlines()), 'parallel_queued_job')


def invocation(root, directory, intent, value, purpose, revision_ref, context):
    require(directory == root / purpose['control'] and directory.resolve() == directory
            and intent == root / intent_rel(purpose), 'fixed_control_role')
    require(value.get('unit') == 'qf-native-' + purpose['run_id']
            and value.get('status') == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'
            and set(value) == {'at', 'unit', 'authorization_ref', 'status'}, 'native_intent_value')
    frozen = raw(directory / 'config.json')
    config = decode(frozen)
    received = decode(raw(directory / 'received.json'))
    require(received.get('config_sha256') == hashlib.sha256(frozen).hexdigest()
            and config.get('operating_resource_revision') == revision_ref, 'protected_control_config')
    baseline = context['baseline']
    manifest = decode(checked(root, context['revision']['manifest']))
    expected = dict(manifest['receiver_operating_config'], operating_resource_revision=revision_ref)
    require(config == expected, 'exact_frozen_config_payload')
    require(config['expires_at'] == baseline['expires_at']
            and {k: v for k, v in config['authorization'].items() if k != 'native_max_calls'}
            == {k: v for k, v in baseline['authorization'].items() if k != 'native_max_calls'}
            and config['authorization']['parallel'] == 1 and config['authorization']['automatic_paid_retries'] == 0
            and config['authorization']['native_max_calls'] == baseline['authorization']['native_max_calls'], 'original_permissions_and_window')
    invocation_bytes=raw(intent.parent / 'invocation.json')
    actual=decode(invocation_bytes)
    args = actual['args']
    require(isinstance(args, list) and all(isinstance(a, str) for a in args), 'invocation_args')
    def arg(flag):
        require(args.count(flag) == 1 and args.index(flag) + 1 < len(args), 'invocation_flag:' + flag)
        return args[args.index(flag) + 1]
    expected = {'--run-id': purpose['run_id'], '--attempt-id': 'event-bound-first-attempt',
        '--task-id': 'CODEX-QUANT-ROOT-ASCENT-20260909', '--source-id': 'existing-hermes-governance-acceptor',
        '--authorization-ref': value['authorization_ref'], '--max-turns': '48', '--run-budget': '450', '--timeout': '480'}
    require(all(arg(k) == v for k, v in expected.items()) and args.count('--unit=' + value['unit']) == 1
            and '--property=RuntimeMaxSec=510' in args and '--property=ProtectSystem=strict' in args
            and '--property=ProtectHome=yes' in args, 'bounded_native_invocation')
    require(any(a.startswith('--property=ReadOnlyPaths=') and str(root / STATE) in a.split('=', 2)[2].split()
                for a in args), 'protected_native_readonly_state')
    require(args.count('/usr/bin/env') == 1, 'original_env')
    i = args.index('/usr/bin/env')
    require(args[i + 1:i + 5] == ['-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS']
            and all(args.count(n) == 1 and not any(n + '=' in a for a in args)
                    for n in ('HERMES_YOLO', 'HERMES_ACCEPT_HOOKS')), 'original_env')
    if purpose['run_id'] == 'consumer-choices-r16-qual':
        require(value['authorization_ref'] == 'manifest-sha256:' + context['revision']['manifest']['sha256'], 'qualification_subject')
    else:
        require(decode(raw(directory / 'event.json')) == context['event'], 'new_event_control_identity')
        report = physical(root, Path(config['reports']) / context['event']['event_id'])
        path = report / ('intake/intake.json' if purpose['role'] == 'governance' else 'qualification/manifest.json')
        prefix = 'intake-sha256:' if purpose['role'] == 'governance' else 'manifest-sha256:'
        require(value['authorization_ref'] == prefix + hashlib.sha256(raw(path)).hexdigest(), 'original_native_subject')
    folder=(root / BASE / 'independent-intake-review-r16' if purpose['run_id']=='consumer-choices-r16-qual'
            else physical(root,Path(config['reports'])/context['event']['event_id']/purpose['role']))
    template_ref=config[purpose['role']+'_invocation']
    require(actual.get('template')==template_ref, 'exact_invocation_template_ref')
    template=decode(checked(root,template_ref))['args']
    require(isinstance(template,list) and all(isinstance(a,str) for a in template),'template_args')
    oldunit=next(a.split('=',1)[1] for a in template if a.startswith('--unit='))
    prior=str(Path(template[template.index('--query-file')+1]).parent)
    expected_args=[a.replace(prior,str(folder)).replace(oldunit,value['unit']) for a in template]
    expected_args.insert(expected_args.index('/usr/bin/env'),'--property=ReadOnlyPaths='+str(root/STATE))
    for flag,want in {'--query-file':str(folder/'request.txt'),'--state-dir':str(folder/'capture'),
        '--run-id':purpose['run_id'],'--attempt-id':'event-bound-first-attempt',
        '--authorization-ref':value['authorization_ref'],'--max-turns':'48'}.items():
        require(expected_args.count(flag)==1,'template_single_flag:'+flag)
        expected_args[expected_args.index(flag)+1]=want
    require(args==expected_args,'exact_original_invocation_transform')
    request=raw(folder/'request.txt')
    require(actual.get('request_sha256')==hashlib.sha256(request).hexdigest(),'request_identity')
    return dict(schema_version='receiver_submission_binding_v1',revision=revision_ref,
        identity={k:value[k] for k in ('unit','authorization_ref','status')},
        files=[dict(path=str(p.relative_to(root)),sha256=hashlib.sha256(data).hexdigest())
            for p,data in ((directory/'config.json',frozen),(directory/'received.json',raw(directory/'received.json')),
                           (intent.parent/'invocation.json',invocation_bytes),(folder/'request.txt',request))])


def submission_window(root,directory,intent,value,revision_ref):
    root,directory,intent=map(Path,(root,directory,intent))
    context=validate(root,revision_ref)
    matches=[(name,p) for name,p in context['revision']['purposes'].items() if root/intent_rel(p)==intent]
    require(len(matches)==1,'submission_purpose')
    name,purpose=matches[0]
    frozen=decode(raw(intent.parent/'reservation-binding.json'))
    for ref in frozen['files']:
        checked(root,ref)
    require(frozen==invocation(root,directory,intent,value,purpose,revision_ref,context),'submission_same_reserved_bytes')
    recorded=decode(raw(intent))
    require(recorded.get('resource_revision')==revision_ref
            and all(recorded.get(k)==value[k] for k in ('unit','authorization_ref','status')),'submission_intent_identity')
    if name!='qualification':
        actor(root,context['revision'],context['trust'])


def reserve(root, directory, intent, value, revision_ref):
    root, directory, intent = map(Path, (root, directory, intent))
    require(root == ROOT, 'fixed_root')
    with locked(physical(root, STATE / '.native-call-reservations.lock')):
        context = validate(root, revision_ref, observe=intent.exists())
        revision, inv = context['revision'], context['inventory']
        matches = [(name, p) for name, p in revision['purposes'].items() if root / intent_rel(p) == intent]
        require(len(matches) == 1, 'unplanned_purpose')
        name, purpose = matches[0]
        binding=invocation(root, directory, intent, value, purpose, revision_ref, context)
        if intent.exists():
            old = decode(raw(intent))
            require(all(old.get(k) == value[k] for k in ('unit', 'authorization_ref', 'status'))
                    and old.get('resource_revision') == revision_ref, 'existing_intent_identity')
            require(decode(raw(intent.parent/'reservation-binding.json'))==binding,'existing_submission_binding')
            return False
        order = ('qualification', 'governance', 'acceptor')
        index = order.index(name)
        require(len(inv) == 15 + index and all(intent_rel(revision['purposes'][n]) in inv for n in order[:index]), 'single_ordered_remaining_purpose')
        if name != 'qualification':
            actor(root, revision, context['trust'])
        quiet(root, purpose)
        # Recheck after unit/Registry reads. Original entry checks validate again
        # after fsync, before its unchanged native submit boundary.
        validate(root, revision_ref)
        require(invocation(root,directory,intent,value,purpose,revision_ref,context)==binding,'reservation_same_validated_bytes')
        if name != 'qualification':
            actor(root, revision, context['trust'])
        data = encoded(dict(value, resource_revision=revision_ref))
        require(intent.parent.is_dir() and intent.parent.resolve() == intent.parent, 'protected_attempt_directory')
        binding_path=intent.parent/'reservation-binding.json'
        if binding_path.exists():
            require(decode(raw(binding_path))==binding,'partial_reservation_binding_conflict')
        else:
            with binding_path.open('xb') as stream:
                stream.write(encoded(binding));stream.flush();os.fsync(stream.fileno())
        temp = intent.with_name('.launch-intent-' + str(os.getpid()))
        try:
            with temp.open('xb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(temp, intent)
            fd = os.open(intent.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            temp.unlink(missing_ok=True)
        return True
