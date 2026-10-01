"""Small CAS deployment on the existing observer lock; no service restart."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile

import settlement_relay as R

HUB = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
TARGET = HUB + '/auto-successor-r1'
OBSERVER = '10_scripts/observer_candidate_bridge.py'
RELAY = '10_scripts/research_settlement_relay.py'
RUNNER = '10_scripts/research_settlement_runner.py'
ADAPTER = '10_scripts/research_settlement_qualification.py'
SOURCES = {RELAY: 'settlement_relay.py', RUNNER: 'settlement_runner.py',
           ADAPTER: 'qualification_adapter.py', OBSERVER: 'observer_candidate_bridge.py'}
INSTALL_ORDER = (RELAY, RUNNER, ADAPTER, R.CONFIG, OBSERVER)
OLD = 'f7df3847e258607e56142e0fc7cf7271fdd1cbb917bd657aec33e082f5372cfb'


def ref(root, rel):
    return {'path': rel, 'sha256': R.sha(R.raw(root / rel))}


def current(path):
    return R.raw(path) if path.exists() or path.is_symlink() else None


def sync_parent(path):
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def progress(base, phase, name, state, inventory):
    R.freeze(base / 'transaction' / phase / (Path(name).name + '.' + state + '.json'),
             {'target': name, 'state': state, **inventory[name]})


def replace(path, before, after):
    R.require(current(path) == before, 'deployment_cas:' + str(path))
    if after is None:
        path.unlink()
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=path.name + '.settlement-new-', dir=path.parent)
        temp = Path(name)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(after)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temp, path.stat().st_mode & 0o777 if path.exists() else 0o644)
            R.require(current(path) == before, 'deployment_cas:' + str(path))
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    sync_parent(path)


def initial_predecessor(root):
    current = R.decode(R.raw(root / '09_configs/research_programs_v1.json'))['development_supply']
    predecessor = {k: current[k] for k in ('path', 'sha256')}
    R.require(predecessor == {'path': '11_packages/research_supply/economic-loop-c01-finite-governed-successor-08/policy.json',
                             'sha256': '54946bf5cee42543d93c1f71ae20a359c6e8c0ef4d7d9608a876e5ed2a7b3809'}, 'initial_predecessor_changed')
    return predecessor


def configuration(root, base, files):
    prefix = str(base.relative_to(root))
    previous = root / HUB / 'installed-finite-intake-r1/intake.json'
    rows = R.decode(R.raw(previous))['evidence']
    index = {role: [row['reference'] for row in rows if row['role'] == role]
             for role in ('governance_candidates', 'jev_scope_only', 'context_only')}
    index['governance_candidates'].append(ref(root, prefix + '/RECEIVED.md'))
    index['context_only'].append(ref(root, prefix + '/RESEARCH_FEEDBACK.md'))
    R.freeze(base / 'evidence-index.json', index)
    predecessor = initial_predecessor(root)
    c = {'schema_version': 'research_settlement_receiver_v1', 'enabled': True,
         'expires_at': (datetime.now(timezone.utc) + timedelta(hours=72)).isoformat(),
         'max_events': 3, 'include_registered_descendants': True, 'eligible_predecessors': [predecessor],
         'authorization': {'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
                           'scope': 'Existing authorized finite Hermes governance, not research allocation',
                           'source': ref(root, prefix + '/RECEIVED.md'),
                           'native_max_calls': 6, 'automatic_paid_retries': 0,
                           'per_native_seconds': 240, 'parallel': 1,
                           'research_caps': 'Selected by genuine Hermes decision; original F/independent signature gates'},
         'reports': prefix + '/events'}
    for key, path in {
        'research_feedback': prefix + '/RESEARCH_FEEDBACK.md', 'evidence_index': prefix + '/evidence-index.json',
        'intake_helper': HUB + '/allocation-integration-r1/prepare_native_intake.py',
        'release': HUB + '/allocation-integration-r1/intake-release.json',
        'governance_invocation': HUB + '/installed-finite-intake-r1/invocation.json',
        'acceptor_invocation': HUB + '/deploy-versioned-r1/qualification-integration-r1/r6-invocation.json',
        'engineering_manifest': HUB + '/deploy-versioned-r1/qualification-integration-r1/runs/main-r9-accept-20260929-01/manifest.json'
    }.items():
        c[key] = ref(root, path)
    # Pins come from the verified package, before protected targets exist.
    c['runner'] = {'path': RUNNER, 'sha256': R.sha(files[SOURCES[RUNNER]])}
    c['qualification_adapter'] = {'path': ADAPTER, 'sha256': R.sha(files[SOURCES[ADAPTER]])}
    c['pinned_inputs'] = [value for value in c.values() if isinstance(value, dict) and set(value) == {'path', 'sha256'}]
    c['pinned_inputs'] += [{'path': prefix + '/' + SOURCES[name], 'sha256': R.sha(files[SOURCES[name]])}
                           for name in (RELAY, RUNNER, ADAPTER)]
    c['pinned_inputs'].append(ref(root, prefix + '/RECEIVED.md'))
    return c


def apply(root, base):
    R.require(root == Path('/opt/quant-fabric') and base == root / TARGET, 'deployment_scope')
    release_raw = R.raw(base / 'package-manifest.json')
    release = R.decode(release_raw)
    files = {}
    for name, pin in release['files'].items():
        data = R.raw(base / name)
        R.require(R.sha(data) == pin, 'package_hash:' + name)
        if name.endswith('.py'):
            compile(data, name, 'exec')
        files[name] = data
    R.require(set(SOURCES.values()) <= files.keys(), 'package_missing_code')
    # The old observer flock is the only scheduling fence. No second scheduler.
    with R.locked(Path('/run/lock/quant-fabric-research-observer.lock')):
        R.require(R.sha(R.raw(root / OBSERVER)) == OLD, 'observer_changed')
        R.require(not (base / 'deployment.json').exists(), 'already_deployed_inspect_receipt')
        predecessor = initial_predecessor(root)
        prepared = base / 'deployment-config.json'
        if not prepared.exists():
            R.freeze(prepared, {'package_sha256': R.sha(release_raw),
                                'config': configuration(root, base, files)})
        record = R.decode(R.raw(prepared))
        R.require(record['package_sha256'] == R.sha(release_raw), 'deployment_package_changed')
        config = record['config']
        R.require(config['eligible_predecessors'] == [predecessor], 'initial_predecessor_changed')
        expires = datetime.fromisoformat(config['expires_at'])
        R.require(expires.tzinfo is not None and datetime.now(timezone.utc) < expires, 'receiver_resource_window')
        targets = {name: files[source] for name, source in SOURCES.items()}
        targets[R.CONFIG] = R.encoded(config)
        old = {name: current(root / name) for name in targets}
        inventory = {}
        for name, content in old.items():
            stored = base / 'preimage' / name
            if content is not None:
                R.freeze(stored, content)
            inventory[name] = {'before_sha256': R.sha(content) if content is not None else None,
                               'after_sha256': R.sha(targets[name]), 'before_absent': content is None}
        R.freeze(base / 'change-inventory.json', inventory)
        attempted = []
        try:
            for name in INSTALL_ORDER:
                if name == OBSERVER:
                    R.validate_config(root, config, config['eligible_predecessors'][0])
                # A rename can commit even when replace subsequently raises.
                attempted.append(name)
                progress(base, 'apply', name, 'intent', inventory)
                replace(root / name, old[name], targets[name])
                R.require(current(root / name) == targets[name], 'deployed_readback:' + name)
                progress(base, 'apply', name, 'installed', inventory)
            R.require(all(R.raw(root / p) == targets[p] for p in targets), 'deployed_readback')
            R.freeze(base / 'deployment.json', {'at_utc': R.now(), 'status': 'DEPLOYED_NOT_ACCEPTED',
                     'inventory': ref(root, TARGET + '/change-inventory.json'), 'natural_trigger': 'existing observer cron',
                     'observer_manually_called': False, 'config': ref(root, R.CONFIG)})
        except BaseException as failure:
            errors = []
            for name in reversed(attempted):
                try:
                    actual = current(root / name)
                    R.require(actual in (old[name], targets[name]), 'compensation_current_drift:' + name)
                    progress(base, 'compensate', name, 'intent', inventory)
                    if actual != old[name]:
                        replace(root / name, targets[name], old[name])
                    else:
                        sync_parent(root / name)
                    R.require(current(root / name) == old[name], 'compensation_readback:' + name)
                    progress(base, 'compensate', name, 'restored', inventory)
                except BaseException as error:
                    errors.append(name + ':' + str(error))
            if errors:
                raise RuntimeError('deployment_compensation_incomplete:' + json.dumps(errors)) from failure
            raise
    return R.decode(R.raw(base / 'deployment.json'))


def rollback(root, base):
    with R.locked(Path('/run/lock/quant-fabric-research-observer.lock')):
        pending = [p for p in (root / R.STATE).glob('*/launch-intent.json')
                   if not (p.parent / 'completion.json').exists()]
        R.require(not pending, 'inflight_receiver_drain_required')
        inventory = R.decode(R.raw(base / 'change-inventory.json'))
        R.require(set(inventory) == set(INSTALL_ORDER), 'rollback_inventory_targets')
        old, snapshots = {}, {}
        # No journal or target writes until every preimage and current state passes.
        for name in INSTALL_ORDER:
            item = inventory[name]
            R.require(type(item.get('before_absent')) is bool
                      and item['before_absent'] == (item.get('before_sha256') is None),
                      'rollback_inventory_before:' + name)
            pin = item.get('after_sha256')
            R.require(isinstance(pin, str) and len(pin) == 64
                      and all(c in '0123456789abcdef' for c in pin), 'rollback_inventory_after:' + name)
            old[name] = None if item['before_absent'] else R.raw(base / 'preimage' / name)
            R.require(old[name] is None or R.sha(old[name]) == item['before_sha256'], 'preimage_changed:' + name)
        R.require(old[OBSERVER] is not None and R.sha(old[OBSERVER]) == OLD, 'observer_preimage_changed')
        for name in INSTALL_ORDER:
            actual = current(root / name)
            R.require(actual == old[name] or (actual is not None and R.sha(actual) == inventory[name]['after_sha256']),
                      'rollback_current_drift:' + name)
            snapshots[name] = actual
        for name in reversed(INSTALL_ORDER):
            progress(base, 'rollback', name, 'intent', inventory)
            if snapshots[name] != old[name]:
                replace(root / name, snapshots[name], old[name])
            else:
                R.require(current(root / name) == old[name], 'rollback_current_drift:' + name)
                sync_parent(root / name)
            R.require(current(root / name) == old[name], 'rollback_readback:' + name)
            progress(base, 'rollback', name, 'restored', inventory)
        R.require(all(current(root / name) == old[name] for name in INSTALL_ORDER), 'rollback_readback')
        if not (base / 'rollback.json').exists():
            R.freeze(base / 'rollback.json', {'at_utc': R.now(), 'restored_observer': OLD,
                                             'history_retained': True, 'economic_tickets_unchanged': True})
    return R.decode(R.raw(base / 'rollback.json'))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('action', choices=['apply', 'rollback'])
    args = p.parse_args()
    root = Path('/opt/quant-fabric')
    sys.path.insert(0, str(root / '10_scripts'))
    print(json.dumps((apply if args.action == 'apply' else rollback)(root, Path(__file__).resolve().parent)))
