"""R13 runtime transport caller. No new authority, purpose, retry or acceptance.

Future invocation only: python runtime_entry_compat.py [--observe]. Import is inert.
The frozen native body receives function-local dependencies; its module, original
window check and trust functions are never patched. Main must pin this forward
caller separately: it is intentionally not in the frozen R13 manifest.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import sys
import time
from types import FunctionType


HELPER_PIN = '782dd04e6f382e3051867bb67ad37ece6704ca6656b3ef0255246d305ce37817'
REVISION_PIN = '78d6c511f4e6c6950a441eb182d6d8fcfe0be8930ab105931c78799294e0b22a'
MANIFEST_PIN = '7b06ec4cc8584d608cfc4d092ac7ee0f72b23e8096007fb3ff7595075688b312'
SCOPE_PIN = 'd49f1c47a717689c47bb6552b5e6730d06e76c0f0b4ad0709a3dd3a6823960c1'
RUN_ID = 'consumer-migration-r13-runtime-qual'


def require(ok, message):
    if not ok:
        raise ValueError('runtime_entry_compat:' + message)


def checked(path, pin=None, limit=1048576):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical_input')
    require(path.stat().st_size <= limit, 'input_bound')
    raw = path.read_bytes()
    require(len(raw) <= limit, 'input_bound')
    require(pin is None or hashlib.sha256(raw).hexdigest() == pin, 'input_hash:' + str(path))
    return raw


def ref_path(root, ref):
    require(isinstance(ref, dict) and set(ref) == {'path', 'sha256'}, 'reference_shape')
    rel = Path(ref['path'])
    require(not rel.is_absolute() and '..' not in rel.parts, 'reference_scope')
    require(isinstance(ref['sha256'], str) and len(ref['sha256']) == 64
            and all(c in '0123456789abcdef' for c in ref['sha256']), 'reference_pin')
    path = root / rel
    checked(path, ref['sha256'])
    return path


def read_ref(root, ref):
    return json.loads(checked(ref_path(root, ref), ref['sha256']))


def load_resource():
    path = Path(__file__).resolve().parent / 'native_resource_extension.py'
    raw = checked(path, HELPER_PIN)
    spec = importlib.util.spec_from_loader('r13_frozen_runtime_resource', loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    require(path == module.HERE / path.name, 'installed_helper_location')
    require(module.MANIFEST_PIN == MANIFEST_PIN and module.SCOPE_PIN == SCOPE_PIN
            and module.RUNS['runtime'] == RUN_ID, 'parent_constants')
    return module


def load_qualified(resource, manifest, scope):
    pins = scope['replacement_source_pins']
    require(isinstance(pins, dict) and len(pins) == 21, 'source21_closure')
    rows = manifest['files']
    require(len(rows) == 85 and len({r['path'] for r in rows}) == 85, 'manifest85_closure')
    for row in rows:
        ref_path(resource.ROOT, {'path': row['path'], 'sha256': row['sha256']})
    candidate = resource.BASE / 'finite-migration-r13/10_scripts'
    for name, pin in pins.items():
        require(Path(name).name == name and name.endswith('.py')
                and name[:-3].isidentifier(), 'source_name')
        matches = [r for r in rows if r['path'] == str((candidate / name).relative_to(resource.ROOT))]
        require(len(matches) == 1 and matches[0]['sha256'] == pin, 'manifest_source_pin')
        checked(resource.ROOT / '10_scripts' / name, pin)
    boot_path = resource.ROOT / '10_scripts/research_consumer_bootstrap.py'
    spec = importlib.util.spec_from_loader('r13_qualified_runtime_bootstrap', loader=None)
    boot = importlib.util.module_from_spec(spec)
    exec(compile(checked(boot_path, pins['research_consumer_bootstrap.py']), str(boot_path), 'exec'), boot.__dict__)
    # Fresh-process loader rejects existing project modules: no sys.path fallback.
    boot.install(resource.ROOT, pins)
    module = importlib.import_module('research_supply_migration')
    require(Path(module.__file__) == resource.ROOT / '10_scripts/research_supply_migration.py'
            and module._QF_VERIFIED_SOURCE_SHA == pins['research_supply_migration.py'], 'loaded_identity')
    return module


def acceptance_fresh(root, accepted, signature):
    """Original _accepted latest/unique gates, without its old17 runtime loader."""
    row = read_ref(root, accepted['registry_readback'])
    manifest_path = signature['manifest_path']
    state = json.loads(checked(root / '14_ledgers/canonical_delivery_registry_state.json', limit=268435456))
    rows = [r for r in state['deliveries'] if r.get('manifest_path') == manifest_path]
    require(rows == [row], 'current_registry_identity')
    ledger = root / '14_ledgers/canonical_delivery_registry.jsonl'
    require(ledger.resolve() == ledger and ledger.is_file(), 'physical_ledger')
    matched, latest = [], None
    with ledger.open('rb') as stream:
        while True:
            raw = stream.readline(16777217)
            require(len(raw) <= 16777216 and stream.tell() <= 268435456, 'ledger_bound')
            if not raw:
                break
            if not raw.strip():
                continue
            event = json.loads(raw)
            if event.get('manifest_path') == manifest_path:
                latest = event
            if event.get('event_id') == row['event_id']:
                matched.append(event)
    require(matched == [row] and latest == row, 'exact_latest_event')
    sig_path = ref_path(root, accepted['signature'])
    candidates = sorted(sig_path.parent.glob(signature['delivery_identity'] + '.*.json'))
    require(sig_path in candidates and len(candidates) <= 64, 'signature_inventory')
    for path in candidates:
        if path != sig_path:
            other = json.loads(checked(path))
            require(datetime.fromisoformat(other['reviewed_at'])
                    < datetime.fromisoformat(signature['reviewed_at']), 'newer_or_ambiguous_signature')


def intent_gate(intent, observe):
    require(not intent.exists() or observe, 'attempt_exists_observe_only_no_relaunch')
    require(not observe or intent.exists(), 'observe_requires_existing_attempt')


def context(resource, observe):
    root = resource.ROOT
    revision = json.loads(checked(resource.REVISION, REVISION_PIN))
    _, inventory = resource.validate_revision(root, revision, datetime.now(timezone.utc), allow_expired=observe)
    control = resource.EVENT / 'repairs/consumer-migration-r13-runtime'
    intent = control / 'native-attempts/acceptor/launch-intent.json'
    intent_gate(intent, observe)
    eligibility = resource.EVENT / 'repairs/consumer-migration-r13/native-attempts/acceptor/launch-intent.json'
    require(str(eligibility.relative_to(root)) in inventory
            and len(inventory) == (13 if observe else 12), 'all_twelve_debits_required')
    manifest = json.loads(checked(resource.MANIFEST, MANIFEST_PIN))
    scope_path = resource.MANIFEST.parent / 'consumer_migration_scope.json'
    scope = json.loads(checked(scope_path, SCOPE_PIN))
    require(manifest.get('consumer_migration_scope') == scope, 'manifest_scope')
    deployment_path = resource.MANIFEST.parent / 'deployment.json'
    deployment_ref = resource.reference(deployment_path)
    deployed = read_ref(root, deployment_ref)
    require(deployed.get('status') == 'DEPLOYED_HEALTHY_PENDING_BOUND_RUNTIME_ACCEPTANCE'
            and deployed.get('manifest_sha256') == MANIFEST_PIN, 'successful_deployment_required')
    migration = read_ref(root, deployed['migration'])
    require(migration.get('schema_version') == 'research_supply_consumer_migration_v1'
            and migration.get('scope') == scope, 'migration_scope')
    pointer_path = root / '09_configs/research_programs_v1.json'
    pointer_ref = resource.reference(pointer_path)
    pointer = read_ref(root, pointer_ref)['development_supply']
    require(pointer.get('enabled') is True and pointer.get('consumer_migration') == deployed['migration']
            and {k: pointer[k] for k in ('path', 'sha256')} == scope['policy'], 'current_migration_pointer')
    config_ref = {'path': '09_configs/research_settlement_receiver.json',
                  'sha256': deployed['receiver_config_sha256']}
    ref_path(root, config_ref)
    verifier = load_qualified(resource, manifest, scope)
    accepted_ref = migration['acceptance']
    accepted = read_ref(root, accepted_ref)
    signature = verifier.signed_receipt(root, accepted_ref, scope)
    require(signature['manifest_path'] == str(resource.MANIFEST)
            and signature['manifest_sha256'] == MANIFEST_PIN, 'qualification_manifest')
    acceptance_fresh(root, accepted, signature)
    identity = signature['delivery_identity']
    require(isinstance(identity, str) and len(identity) == 64
            and all(c in '0123456789abcdef' for c in identity), 'delivery_identity')
    refs = [deployment_ref, deployed['migration'], accepted_ref, accepted['signature'],
            accepted['registry_readback'], config_ref, pointer_ref,
            {'path': str(resource.REVISION.relative_to(root)), 'sha256': REVISION_PIN},
            {'path': str(resource.MANIFEST.relative_to(root)), 'sha256': MANIFEST_PIN},
            {'path': str(scope_path.relative_to(root)), 'sha256': SCOPE_PIN}]
    protected = [str(ref_path(root, r)) for r in (accepted_ref, accepted['signature'])]
    for label in ('p0', 'p1', 'p2'):
        path = root / '15_hub_acceptance/review_snapshots' / (identity + '.' + label + '.json')
        ref = {'path': str(path.relative_to(root)), 'sha256': signature[label + '_snapshot_sha256']}
        protected.append(str(ref_path(root, ref)))
        refs.append(ref)
    refs.extend({'path': '10_scripts/' + name, 'sha256': pin}
                for name, pin in scope['replacement_source_pins'].items())
    refs.extend(inventory.values())

    def cas():
        for ref in refs:
            ref_path(root, ref)
        require(verifier.signed_receipt(root, accepted_ref, scope) == signature, 'qualification_changed')
        acceptance_fresh(root, accepted, signature)

    request_file = resource.HERE / 'request-runtime.txt'
    request = checked(request_file).decode()
    require(len(request.encode()) <= 24000, 'request_bound')
    return dict(revision=revision, control=control, intent=intent, protected=protected,
                request=request, request_file=request_file, cas=cas,
                deployment=deployment_ref, migration=deployed['migration'], qualification=accepted_ref)


def dependencies(resource, runner, ctx, observe):
    def window(directory):
        runner.check_native_window(directory)
        ctx['cas']()
        resource.validate_revision(resource.ROOT, ctx['revision'], datetime.now(timezone.utc))

    def reserve(root, directory, path, value):
        with runner.R.locked(resource.STATE / '.native-call-reservations.lock'):
            ctx['cas']()
            _, inventory = resource.validate_revision(root, ctx['revision'], datetime.now(timezone.utc), allow_expired=observe)
            require(root == resource.ROOT and directory == ctx['control'] and path == ctx['intent']
                    and value['unit'] == 'qf-native-' + RUN_ID, 'attempt_identity')
            require(value['authorization_ref'] == 'manifest-sha256:' + MANIFEST_PIN
                    and value['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'subject_binding')
            if path.exists():
                require(observe, 'attempt_exists_observe_only_no_relaunch')
                old = json.loads(checked(path))
                require(all(old.get(k) == value[k] for k in ('unit', 'authorization_ref', 'status'))
                        and old.get('resource_revision') == resource.reference(resource.REVISION), 'existing_intent_identity')
                return False
            require(not observe, 'observe_requires_existing_attempt')
            resource.require_quiet('runtime')
            require(len(inventory) == 12, 'single_remaining_runtime_purpose')
            runner.check_native_window(directory)
            runner.R.freeze(ctx['control'] / 'provider-availability-before-call.json', resource.availability())
            # Recheck after provider latency, before the only possible new debit.
            ctx['cas']()
            resource.validate_revision(root, ctx['revision'], datetime.now(timezone.utc))
            runner.R.freeze(path, dict(value, resource_revision=resource.reference(resource.REVISION)))
            return True

    # Function-local dependency injection preserves the pinned native code object
    # and leaves the frozen runner's functions and namespace untouched.
    namespace = dict(runner.native.__globals__, reserve_native=reserve, check_native_window=window)
    native = FunctionType(runner.native.__code__, namespace, runner.native.__name__,
                          runner.native.__defaults__, runner.native.__closure__)
    native.__kwdefaults__ = runner.native.__kwdefaults__
    return native, reserve


def run(observe=False):
    resource = load_resource()
    ctx = context(resource, observe)
    runner, _ = resource.load_runner()
    native, _ = dependencies(resource, runner, ctx, observe)
    report = resource.BASE / 'independent-runtime-review-r13'
    with runner.R.locked(resource.STATE / '.lock'):
        ctx['cas']()
        resource.validate_revision(resource.ROOT, ctx['revision'], datetime.now(timezone.utc), allow_expired=observe)
        intent_gate(ctx['intent'], observe)
        resource.require_quiet('runtime', observe=observe)
        control = ctx['control']
        runner.protected(resource.ROOT, control)
        template = json.loads(checked(resource.HERE / 'native-invocation.json'))
        template['args'].insert(template['args'].index('/usr/bin/env'),
            '--property=ReadOnlyPaths=' + ' '.join(ctx['protected']))
        template_path = resource.HERE / 'runtime-native-invocation.json'
        runner.R.freeze(template_path, template)
        config_bytes = checked(resource.HERE / 'baseline-config.json', resource.CONFIG_PIN)
        runner.R.freeze(control / 'config.json', config_bytes)
        runner.R.freeze(control / 'received.json', {'config_sha256': runner.R.sha(config_bytes),
            'resource_revision': resource.reference(resource.REVISION), 'request': resource.reference(ctx['request_file']),
            'manifest': resource.reference(resource.MANIFEST), 'builder_initiated_engineering_review': True,
            'automatic_research_successor_proof': False})
        report.mkdir(parents=True, exist_ok=True)
        runner.R.freeze(report / 'resource-binding.json', json.loads(checked(control / 'received.json')))
        binding = dict(schema_version='r13_runtime_entry_compat_transport_v1',
            caller=resource.reference(Path(__file__).resolve()),
            parent_helper={'path': str((resource.HERE / 'native_resource_extension.py').relative_to(resource.ROOT)), 'sha256': HELPER_PIN},
            parent_revision=resource.reference(resource.REVISION), run_id=RUN_ID,
            deployment=ctx['deployment'], migration=ctx['migration'], qualification=ctx['qualification'],
            qualification_acceptance=False, paid_retry=False, original_failures_preserved=True)
        runner.R.freeze(control / 'runtime-entry-compat-binding.json', binding)
        try:
            receipt, final = native(resource.ROOT, report, resource.reference(template_path), ctx['request'],
                'manifest-sha256:' + MANIFEST_PIN, RUN_ID, max_turns=48, control_dir=control)
            result = dict(status='NATIVE_EXIT0_CAPTURED_NOT_ACCEPTANCE', receipt=resource.reference(receipt), native_final=final)
            exit_code = 0
        except Exception as exc:
            result = dict(status=getattr(exc, 'status', 'NATIVE_FAILURE_PRESERVED'),
                          error=type(exc).__name__ + ':' + str(exc)[:1500])
            exit_code = 1
        result.update(resource_revision=resource.reference(resource.REVISION), qualification_acceptance=False, paid_retry=False)
        runner.R.freeze(control / ('runtime-entry-compat-observation-' + str(time.time_ns()) + '.json'), result)
        print(json.dumps(result), flush=True)
        return exit_code


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--observe', action='store_true')
    args = parser.parse_args()
    sys.exit(run(args.observe))
