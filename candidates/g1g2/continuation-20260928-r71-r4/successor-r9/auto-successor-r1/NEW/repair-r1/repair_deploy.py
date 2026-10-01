"""Versioned same-contract repair, with the original observer's deployment fence."""
import argparse
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import settlement_relay as R

ROOT = Path('/opt/quant-fabric')
HB = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
TARGET = HB + '/repair-r3'
EVENT = '65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d'
RELAY = '10_scripts/research_settlement_relay.py'
RUNNER = '10_scripts/research_settlement_runner_r1.py'
CONTRACT = '10_scripts/research_settlement_choices_contract.py'
OLD_RELAY = '2012c7b0eacfd8aae34e2c3f07d35f1ec22708ed049afdacac52eb4965e5c52b'
OLD_CONFIG = '10a8536cc6b26aad69cf6131e0e7fa002fa3a8d659264062f1bb714ba79d46dc'
FAILURE = 'ba3ce71c16538abc2de43d4dbaf1a89486cbd01f9e1da60826fc262b174ef853'
CHOICES = '846e8092834142da68afe846d71862ca47d2d0e84df15623f50b2092141eb6d1'


def reference(root, path):
    return {'path': str(path.relative_to(root)), 'sha256': R.sha(R.raw(path))}


def legacy_writer_preflight(root, query=subprocess.run):
    """New debit locks do not protect old code: every admitted old writer must end."""
    paths = sorted((root / R.STATE).glob('*/launch-intent.json'))
    R.require(len(paths) <= 6, 'legacy_writer_inventory_bound')
    R.require(any(p.parent.name == EVENT for p in paths), 'original_launch_intent_missing')
    evidence = []
    for path in paths:
        directory = path.parent
        R.require(len(directory.name) == 64 and all(c in '0123456789abcdef' for c in directory.name),
                  'legacy_writer_identity')
        R.raw(path)
        R.require((directory / 'completion.json').exists(), 'legacy_writer_not_terminal')
        completion = reference(root, directory / 'completion.json')
        units = ['qf-settlement-' + directory.name[:24]]
        for recovery in sorted(directory.glob('recovery-[12].json')):
            units.append(units[0] + '-recovery-' + recovery.stem.split('-')[1])
        for unit in units:
            result = query(['systemctl', 'show', unit + '.service', '--property=LoadState', '--property=ActiveState'],
                           capture_output=True, text=True, timeout=8)
            state = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
            R.require(state.get('ActiveState') in {'inactive', 'failed'} and
                      (result.returncode == 0 and state.get('LoadState') == 'loaded' or
                       result.returncode in {0, 1, 4} and state.get('LoadState') == 'not-found'),
                      'legacy_writer_can_still_run:' + unit)
            evidence.append({'unit': unit, 'returncode': result.returncode, 'state': state,
                             'launch_intent': reference(root, path), 'completion': completion})
    return evidence


def prepared(root, base, files):
    original = root / R.STATE / EVENT
    config_raw = R.raw(root / R.CONFIG)
    R.require(R.sha(config_raw) == OLD_CONFIG and config_raw == R.raw(original / 'config.json'), 'unchanged_original_config')
    R.require(R.sha(R.raw(original / 'completion.json')) == FAILURE, 'unchanged_original_failure')
    R.require(R.sha(R.raw(root / RELAY)) == OLD_RELAY, 'unchanged_original_relay')
    old = R.decode(config_raw)
    for pin in old['pinned_inputs']:
        R.checked(root, pin)
    report = root / old['reports'] / EVENT
    R.require(R.sha(R.raw(report / 'intake/choices.json')) == CHOICES, 'unchanged_original_choices')
    R.require(not (original / 'registration-intent.json').exists()
              and not (original / 'native-attempts/acceptor/launch-intent.json').exists(), 'no_prior_registration')
    active = copy.deepcopy(old)
    active['max_events'] = 2
    active['runner'] = {'path': RUNNER, 'sha256': R.sha(files['settlement_runner.py'])}
    active['pinned_inputs'] = [pin for pin in old['pinned_inputs'] if pin != old['runner']]
    active['pinned_inputs'] += [active['runner'],
        {'path': CONTRACT, 'sha256': R.sha(files['settlement_choices_contract.py'])},
        {'path': RELAY, 'sha256': R.sha(files['settlement_relay.py'])}]
    active_path = base / 'active-config.json'
    R.freeze(active_path, active)
    directory = original / 'repairs/repair-r1'
    instruction = {
        'schema_version': 'settlement_same_contract_repair_r1', 'event_id': EVENT,
        'authorization': 'ONE_EXPLICIT_DECISION_ID_CORRECTION',
        'original_config': reference(root, original / 'config.json'),
        'completion': reference(root, original / 'completion.json'),
        'choices': reference(root, report / 'intake/choices.json'),
        'capture_binding': reference(root, original / 'native-attempts/governance/capture-binding.json'),
        'active_config': reference(root, active_path)}
    instruction_path = directory / 'instruction.json'
    data = R.encoded(instruction)
    active['repair_instructions'] = [{'path': str(instruction_path.relative_to(root)), 'sha256': R.sha(data)}]
    return active, instruction_path, data


def apply(root, base, D, query=subprocess.run):
    manifest = R.decode(R.raw(base / 'package-manifest.json'))
    files = {}
    for name, digest in manifest['files'].items():
        R.require(Path(name).name == name, 'package_member_scope')
        data = R.raw(base / name)
        R.require(R.sha(data) == digest, 'package_hash:' + name)
        if name.endswith('.py'):
            compile(data, name, 'exec')
        files[name] = data
    with R.locked(Path('/run/lock/quant-fabric-research-observer.lock')):
        R.require(not (base / 'deployment.json').exists(), 'already_deployed_inspect_receipt')
        writers = legacy_writer_preflight(root, query)
        proof = {'at_utc': R.now(), 'writers': writers,
                 'meaning': 'all admitted legacy wrappers are terminal and inactive; no old debit writer admitted'}
        proof_path = base / 'legacy-writer-preflights' / (R.sha(R.encoded(proof)) + '.json')
        R.freeze(proof_path, proof)
        active, instruction_path, instruction = prepared(root, base, files)
        originals = {name: R.raw(root / name) for name in (RELAY, R.CONFIG)}
        for name, data in originals.items():
            R.freeze(base / 'preimage' / name, data)
        targets = {RUNNER: files['settlement_runner.py'], CONTRACT: files['settlement_choices_contract.py'],
                   RELAY: files['settlement_relay.py'], R.CONFIG: R.encoded(active)}
        inventory = {name: {'before_sha256': R.sha(originals[name]) if name in originals else None,
                            'after_sha256': R.sha(data)} for name, data in targets.items()}
        R.freeze(base / 'change-inventory.json', inventory)
        attempted = []
        try:
            # New implementation artifacts are immutable and cannot replace old pins.
            for name in (RUNNER, CONTRACT):
                R.freeze(root / name, targets[name])
            for name in (RELAY, R.CONFIG):
                attempted.append(name)
                D.replace(root / name, originals[name], targets[name])
            # Instruction is the last publication; observer cannot enter mid-deploy.
            R.freeze(instruction_path, instruction)
            for pin in active['pinned_inputs']:
                R.checked(root, pin)
            R.require(all(R.raw(root / name) == data for name, data in targets.items()), 'deployment_readback')
            R.freeze(base / 'deployment.json', {
                'at_utc': R.now(), 'status': 'DEPLOYED_DELTA_NOT_ACCEPTED',
                'event_id': EVENT, 'instruction': reference(root, instruction_path),
                'config': reference(root, root / R.CONFIG), 'inventory': reference(root, base / 'change-inventory.json'),
                'legacy_writer_preflight': reference(root, proof_path),
                'old_failure_retained': True, 'native_call_total_cap': 6, 'max_events': 2,
                'expiry_unchanged': True, 'main_invoked_receiver': False,
                'next_consumer': 'existing observer cron -> explicit repair once -> original independent qualification'})
        except BaseException as exc:
            errors = []
            for name in reversed(attempted):
                try:
                    actual = R.raw(root / name)
                    R.require(actual in (originals[name], targets[name]), 'compensation_drift:' + name)
                    if actual != originals[name]:
                        D.replace(root / name, targets[name], originals[name])
                    R.require(R.raw(root / name) == originals[name], 'compensation_readback:' + name)
                except BaseException as failure:
                    errors.append(name + ':' + str(failure))
            if errors:
                raise RuntimeError('repair_compensation_incomplete:' + json.dumps(errors)) from exc
            raise
    return R.decode(R.raw(base / 'deployment.json'))


def rollback(root, base, D):
    with R.locked(Path('/run/lock/quant-fabric-research-observer.lock')):
        directory = root / R.STATE / EVENT / 'repairs/repair-r1'
        R.require(not (directory / 'launch-intent.json').exists(),
                  'repair_started_requires_same_scope_reconciliation_not_blind_rollback')
        inventory = R.decode(R.raw(base / 'change-inventory.json'))
        originals = {name: R.raw(base / 'preimage' / name) for name in (RELAY, R.CONFIG)}
        snapshots = {}
        for name, data in originals.items():
            R.require(R.sha(data) == inventory[name]['before_sha256'], 'rollback_preimage_hash')
            actual = R.raw(root / name)
            R.require(actual == data or R.sha(actual) == inventory[name]['after_sha256'], 'rollback_current_drift')
            snapshots[name] = actual
        for name in (R.CONFIG, RELAY):
            if snapshots[name] != originals[name]:
                D.replace(root / name, snapshots[name], originals[name])
            R.require(R.raw(root / name) == originals[name], 'rollback_readback')
        expected = {'status': 'ORIGINAL_CONTROL_RESTORED', 'old_failure_and_history_retained': True,
                    'versioned_candidates_retained_for_audit': True,
                    'inventory': reference(root, base / 'change-inventory.json')}
        receipt = base / 'rollback.json'
        if receipt.exists():
            saved = R.decode(R.raw(receipt))
            R.require(set(saved) == set(expected) | {'at_utc'} and
                      {k: v for k, v in saved.items() if k != 'at_utc'} == expected,
                      'rollback_receipt_identity')
        else:
            R.freeze(receipt, dict(expected, at_utc=R.now()))
    return R.decode(R.raw(base / 'rollback.json'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['apply', 'rollback'])
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    R.require(base == ROOT / TARGET, 'deployment_scope')
    sys.path.insert(0, str(ROOT / '10_scripts'))
    path = ROOT / HB / 'deploy.py'
    R.require(R.sha(R.raw(path)) == 'dd50da2879752b4c3c02a48a00add39a85bb29aecece1e80a594fa95d83a4f98', 'reviewed_cas_deployer')
    spec = importlib.util.spec_from_file_location('original_deployer', path)
    D = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(D)
    print(json.dumps((apply if args.action == 'apply' else rollback)(ROOT, base, D)))
