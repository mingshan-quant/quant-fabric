"""Undeployed activation increment; Main must separately qualify this source.

Receipt repair only reconciles an exact durable journal, never renews admission.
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
SCHEMA = 'qualified_layout_resume_activation_v1'
INTENT_SCHEMA = 'qualified_layout_resume_activation_intent_v2'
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
    R = U.retained_helpers()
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
            receipt = json.loads(U.raw(receipt_path))
            validate_receipt(U, receipt, out, scope, migration, acceptance, current)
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
                durable_frozen(U, receipt_path, U.encoded(intent['receipt']))
                print(json.dumps({'activation': U.ref(receipt_path), 'enabled': True, 'receipt_recovered': True}))
                return
            U.require(changed, 'activation_journal_projection')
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
        U.require(U.raw(target) == before, 'final_CAS')
        live(U, policy)
        R.atomic(target, payload, target.stat().st_mode & 0o777)
        U.require(U.raw(target) == payload, 'actual_readback')
        durable_frozen(U, receipt_path, U.encoded(intent['receipt']))
        print(json.dumps({'activation': U.ref(receipt_path), 'enabled': True, 'economic_result': None}))


if __name__ == '__main__':
    main()
