"""Undeployed v4 increment; implementer verification, not independent acceptance.

Publication guard is userspace, not an atomic clock/rename primitive. A late
post-rename observation restores the exact preimage under cooperative locks.
An unrecorded publication is reconciled by rollback, never guessed successful.
Receipt repair requires the full journal and re-established durability.
Run with the existing qualified rollout's deploy_accepted import environment.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
import subprocess

from deploy_accepted import helpers, accepted, command

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parents[2] / 'layout-resume-r24'
SCHEMA = 'qualified_layout_resume_activation_v3'
INTENT_SCHEMA = 'qualified_layout_resume_activation_intent_v3'
EFFECTS = {'manual_dispatch': False, 'new_model_calls': 0, 'new_allocation': False,
           'refund': False, 'old_requests_decisions_and_debits_preserved': True}
NEXT = 'Existing checked observer cron and self-operating daemon'


def transform(registry, scope, migration):
    result = json.loads(json.dumps(registry))
    pointer = result['development_supply']
    if pointer.get('consumer_migration') != migration:
        raise ValueError('exact_qualified_migration')
    if ({k: pointer[k] for k in ('path', 'sha256')} != scope['policy']
            or pointer.get('enabled') is not True):
        raise ValueError('same_enabled_policy')
    if 'proposal_layout_resume' in pointer:
        if pointer['proposal_layout_resume'] != scope['proposal_layout_resume']:
            raise ValueError('conflicting_resume')
        return result, False
    pointer['proposal_layout_resume'] = json.loads(json.dumps(scope['proposal_layout_resume']))
    return result, True


def durable_frozen(U, path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    parent = os.open(path.parent.parent, os.O_RDONLY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)
    if path.exists():
        U.require(U.raw(path) == data, 'immutable_activation_journal')
        sync_exact(U, path, data)
        return
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(name, path)
        except FileExistsError:
            U.require(U.raw(path) == data, 'immutable_activation_journal')
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        os.unlink(name)
    sync_exact(U, path, data)


def sync_exact(U, path, data):
    U.require(path.resolve() == path and not path.is_symlink() and path.is_file(), 'physical_durability_target')
    U.require(U.raw(path) == data, 'durability_exact_bytes')
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    U.require(U.raw(path) == data, 'durability_exact_readback')


def sync_journal(U, out, include_publication=False):
    names = ['registry-before.json', 'registry-after.json', 'held-probe.json', 'intent.json']
    if include_publication:
        names.append('publication-boundary.json')
    for name in names:
        path = out / name
        sync_exact(U, path, U.raw(path))
    parent = os.open(out.parent, os.O_RDONLY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def replace_exact(U, target, before, payload, policy=None, *, prepared_at=None):
    fd, name = tempfile.mkstemp(prefix='.' + target.name + '.activation-', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), target.stat().st_mode & 0o777)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        U.require(U.raw(target) == before, 'publication_registry_CAS')
        if policy is None:
            # Restoration does not depend on the clock that invalidated the
            # attempted publication; the exact byte CAS remains mandatory.
            os.replace(name, target)
            sync_exact(U, target, payload)
            return None, None
        prepared = datetime.fromisoformat(prepared_at.replace('Z', '+00:00'))
        deadline = datetime.fromisoformat(policy['expires_at'].replace('Z', '+00:00'))
        guarded_at = datetime.now(timezone.utc)
        U.require(prepared.tzinfo is not None and guarded_at.tzinfo is not None
                  and prepared <= guarded_at, 'publication_guard_before_intent')
        U.require(deadline.tzinfo is not None and guarded_at < deadline, 'original_policy_window')
        os.replace(name, target)
        try:
            observed_at = datetime.now(timezone.utc)
            U.require(observed_at.tzinfo is not None
                      and prepared <= guarded_at <= observed_at < deadline, 'publication_invalid_observation')
        except (ValueError, TypeError, AttributeError) as exc:
            # No immutable boundary or receipt may survive a bad observation.
            # Rollback still runs under the caller's held fences and exact CAS.
            replace_exact(U, target, payload, before)
            raise ValueError('publication_window_violation_registry_restored') from exc
        return guarded_at.isoformat(), observed_at.isoformat()
    finally:
        if os.path.exists(name):
            os.unlink(name)


def checked_publication(U, out, intent, policy, *, value=None):
    if value is None:
        value = json.loads(U.raw(out / 'publication-boundary.json'))
    U.require(set(value) == {'schema_version', 'status', 'intent', 'guarded_at', 'observed_at', 'receipt'},
              'publication_boundary_schema')
    U.require(value['schema_version'] == 'activation_publication_boundary_v3'
              and value['status'] == 'RENAME_OBSERVED_AWAITING_DURABILITY'
              and value['intent'] == U.ref(out / 'intent.json'), 'publication_boundary_binding')
    prepared = datetime.fromisoformat(intent['receipt']['at'].replace('Z', '+00:00'))
    guard = datetime.fromisoformat(value['guarded_at'].replace('Z', '+00:00'))
    observed = datetime.fromisoformat(value['observed_at'].replace('Z', '+00:00'))
    deadline = datetime.fromisoformat(policy['expires_at'].replace('Z', '+00:00'))
    U.require(all(t.tzinfo is not None for t in (prepared, guard, observed, deadline))
              and prepared <= guard <= observed < deadline, 'publication_boundary_original_window')
    expected = dict(intent['receipt'], at=value['observed_at'])
    U.require(value['receipt'] == expected, 'publication_receipt_exact_intent')
    return expected


def live(U, policy):
    deadline = datetime.fromisoformat(policy['expires_at'].replace('Z', '+00:00'))
    U.require(deadline.tzinfo is not None and datetime.now(timezone.utc) < deadline,
              'original_policy_window')


def held_probe(U):
    U.require(os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize >= 4294967296, 'capacity_floor')
    for service in U.SERVICES:
        U.require(subprocess.run(['systemctl', 'is-active', '--quiet', service]).returncode == 0, 'healthy_owner')
    result = subprocess.run(command(U), capture_output=True, text=True, timeout=70,
                            env=dict(os.environ, PYTHONPATH=str(ROOT / '10_scripts')))
    result.check_returncode()
    proof = json.loads(result.stdout)
    U.require(proof['status'] == 'R21_ACTUAL_HELD_CONSUMER_PREFLIGHT_PASS'
              and proof['layout_resume_enabled'] is False, 'fresh_held_probe')
    return proof


def validate_preimage(U, out, scope, migration, current):
    before = U.raw(out / 'registry-before.json')
    after, changed = transform(json.loads(before), scope, migration)
    U.require(changed and U.encoded(after) == current, 'activation_preimage_transition')
    return before


def validate_receipt(U, receipt, out, scope, migration, acceptance, current):
    fields = {'schema_version', 'at', 'independent_runtime_acceptance', 'policy', 'plan',
              'registry_before_sha256', 'registry_after_sha256', 'next_consumer'} | set(EFFECTS)
    U.require(set(receipt) == fields and receipt['schema_version'] == SCHEMA,
              'activation_receipt_schema')
    U.require(receipt['policy'] == scope['policy']
              and receipt['plan'] == scope['proposal_layout_resume']
              and receipt['independent_runtime_acceptance'] == acceptance,
              'activation_receipt_binding')
    U.require(all(type(receipt[k]) is type(v) and receipt[k] == v for k, v in EFFECTS.items())
              and receipt['next_consumer'] == NEXT, 'activation_receipt_effects')
    at = datetime.fromisoformat(receipt['at'].replace('Z', '+00:00'))
    U.require(at.tzinfo is not None, 'activation_receipt_time')
    for key in ('registry_before_sha256', 'registry_after_sha256'):
        U.require(isinstance(receipt[key], str) and re.fullmatch('[0-9a-f]{64}', receipt[key]),
                  'activation_receipt_hash')
    before = validate_preimage(U, out, scope, migration, current)
    U.require(receipt['registry_before_sha256'] == U.sha(before)
              and receipt['registry_after_sha256'] == U.sha(current), 'activation_receipt_registry')


def checked_journal(U, out, scope, migration, acceptance, policy):
    paths = [out / n for n in ('registry-before.json', 'registry-after.json', 'held-probe.json', 'intent.json')]
    U.require(all(p.is_file() for p in paths), 'partial_activation_journal')
    value = json.loads(U.raw(out / 'intent.json'))
    U.require(set(value) == {'schema_version', 'policy', 'plan', 'migration', 'acceptance',
                            'expires_at', 'before', 'after', 'probe', 'receipt'}, 'activation_intent_schema')
    U.require(value['schema_version'] == INTENT_SCHEMA
              and value['policy'] == scope['policy'] and value['plan'] == scope['proposal_layout_resume']
              and value['migration'] == migration and value['acceptance'] == acceptance
              and value['expires_at'] == policy['expires_at'], 'activation_intent_binding')
    for key, path in zip(('before', 'after', 'probe'), paths[:3]):
        U.require(value[key] == U.ref(path), 'activation_intent_custody:' + key)
    before, after = U.raw(paths[0]), U.raw(paths[1])
    validate_receipt(U, value['receipt'], out, scope, migration, acceptance, after)
    probe = json.loads(U.raw(paths[2]))
    U.require(probe['status'] == 'R21_ACTUAL_HELD_CONSUMER_PREFLIGHT_PASS'
              and probe['layout_resume_enabled'] is False, 'activation_intent_probe')
    at = datetime.fromisoformat(value['receipt']['at'].replace('Z', '+00:00'))
    deadline = datetime.fromisoformat(policy['expires_at'].replace('Z', '+00:00'))
    U.require(at < deadline, 'activation_intent_original_window')
    return value, before, after


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--acceptance', type=Path, required=True)
    parser.add_argument('--acceptance-sha256', required=True)
    args = parser.parse_args()
    U = helpers()
    accepted(U, args.acceptance, args.acceptance_sha256, HERE / 'runtime-review/manifest.json')
    manifest = json.loads(U.raw(HERE / 'runtime-review/manifest.json'))
    scope = manifest['consumer_migration_scope']
    policy = json.loads(U.checked(scope['policy']))
    acceptance = U.ref(args.acceptance)
    migration = U.ref(HERE / 'accepted/consumer_migration.json')
    target = ROOT / '09_configs/research_programs_v1.json'
    out = HERE / 'activation'
    with ExitStack() as locks:
        for path in (Path('/run/lock/quant-fabric-research-observer.lock'), ROOT / '14_ledgers/.research_development_supply.lock',
                     ROOT / '14_ledgers/.research_program_admission.lock', ROOT / '09_configs/research_settlement_receiver_state/.lock'):
            stream = locks.enter_context(path.open('a'))
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = U.raw(target)
        after, changed = transform(json.loads(current), scope, migration)
        for relative, pin in manifest['history_unchanged'].items():
            U.require(U.sha(U.raw(ROOT / relative)) == pin, 'old_history')
        for name, pin in scope['replacement_source_pins'].items():
            U.require(U.sha(U.raw(ROOT / '10_scripts' / name)) == pin, 'actual_source:' + name)
        for row in manifest['launcher_plan']['launchers']:
            U.require(U.sha(U.raw(Path(row['target']))) == row['after_sha256'], 'actual_launcher')
        U.checked(manifest['launcher_plan']['receiver_config_unchanged'])
        receipt_path = out / 'receipt.json'
        if receipt_path.exists():
            U.require(not changed, 'receipt_without_activation')
            intent, before, payload = checked_journal(U, out, scope, migration, acceptance, policy)
            U.require(current == payload, 'activation_journal_registry_CAS')
            expected = checked_publication(U, out, intent, policy)
            receipt = json.loads(U.raw(receipt_path))
            validate_receipt(U, receipt, out, scope, migration, acceptance, current)
            U.require(receipt == expected, 'receipt_exact_full_journal')
            sync_journal(U, out, include_publication=True)
            sync_exact(U, target, payload)
            sync_exact(U, receipt_path, U.encoded(expected))
            print(U.raw(receipt_path).decode())
            return
        journal = any((out / n).exists() for n in ('registry-before.json', 'registry-after.json', 'held-probe.json', 'intent.json'))
        if journal:
            intent, before, payload = checked_journal(U, out, scope, migration, acceptance, policy)
            U.require(current in (before, payload), 'activation_journal_registry_CAS')
            if current == payload:
                # An exact completed CAS is already visible. Repair only its
                # local receipt, including after expiry; never call the probe.
                U.require(not changed, 'activation_journal_projection')
                sync_journal(U, out)
                if not (out / 'publication-boundary.json').exists():
                    sync_exact(U, target, payload)
                    replace_exact(U, target, payload, before)
                    raise ValueError('publication_time_missing_registry_restored')
                try:
                    expected = checked_publication(U, out, intent, policy)
                except (ValueError, TypeError, KeyError, AttributeError) as exc:
                    replace_exact(U, target, payload, before)
                    raise ValueError('publication_boundary_invalid_registry_restored') from exc
                sync_journal(U, out, include_publication=True)
                sync_exact(U, target, payload)
                durable_frozen(U, receipt_path, U.encoded(expected))
                print(json.dumps({'activation': U.ref(receipt_path), 'enabled': True, 'receipt_recovered': True}))
                return
            U.require(changed, 'activation_journal_projection')
            U.require(not (out / 'publication-boundary.json').exists(), 'publication_marker_without_activation')
            sync_journal(U, out)
            live(U, policy)
            held_probe(U)
            live(U, policy)
        else:
            U.require(changed, 'activation_missing_durable_intent')
            live(U, policy)
            proof = held_probe(U)
            live(U, policy)
            payload = U.encoded(after)
            receipt = {'schema_version': SCHEMA, 'at': datetime.now(timezone.utc).isoformat(),
                       'independent_runtime_acceptance': acceptance, 'policy': scope['policy'],
                       'plan': scope['proposal_layout_resume'], 'registry_before_sha256': U.sha(current),
                       'registry_after_sha256': U.sha(payload), **EFFECTS, 'next_consumer': NEXT}
            for name, raw in (('registry-before.json', current), ('registry-after.json', payload), ('held-probe.json', U.encoded(proof))):
                durable_frozen(U, out / name, raw)
            intent = {'schema_version': INTENT_SCHEMA, 'policy': scope['policy'], 'plan': scope['proposal_layout_resume'],
                      'migration': migration, 'acceptance': acceptance, 'expires_at': policy['expires_at'],
                      'before': U.ref(out / 'registry-before.json'), 'after': U.ref(out / 'registry-after.json'),
                      'probe': U.ref(out / 'held-probe.json'), 'receipt': receipt}
            durable_frozen(U, out / 'intent.json', U.encoded(intent))
            before = current
        sync_journal(U, out)
        U.require(U.raw(target) == before, 'final_CAS')
        guarded_at, observed_at = replace_exact(U, target, before, payload, policy,
                                                prepared_at=intent['receipt']['at'])
        U.require(U.raw(target) == payload, 'actual_readback')
        receipt = dict(intent['receipt'], at=observed_at)
        boundary = {'schema_version': 'activation_publication_boundary_v3',
                    'status': 'RENAME_OBSERVED_AWAITING_DURABILITY',
                    'intent': U.ref(out / 'intent.json'), 'guarded_at': guarded_at,
                    'observed_at': observed_at, 'receipt': receipt}
        # This marker records observation, not successful durability. Recovery
        # must fsync the exact Registry file and directory before a receipt.
        try:
            checked_publication(U, out, intent, policy, value=boundary)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            replace_exact(U, target, payload, before)
            raise ValueError('publication_boundary_invalid_registry_restored') from exc
        durable_frozen(U, out / 'publication-boundary.json', U.encoded(boundary))
        try:
            checked_publication(U, out, intent, policy)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            replace_exact(U, target, payload, before)
            raise ValueError('publication_boundary_invalid_registry_restored') from exc
        sync_exact(U, target, payload)
        durable_frozen(U, receipt_path, U.encoded(receipt))
        print(json.dumps({'activation': U.ref(receipt_path), 'enabled': True, 'economic_result': None}))


if __name__ == '__main__':
    main()

