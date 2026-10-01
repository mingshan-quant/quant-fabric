"""Registration-only WAIT policy; it never changes a native gate decision."""
import copy
import json
from pathlib import Path

import activate_v9 as strict

STRICT_SHA = '3efac499b93558637cbaa93de54eac599ec82969e221e827628b20deef1cdf6b'
strict.require(strict.sha(Path(strict.__file__).read_bytes()) == STRICT_SHA, 'strict_preimage_changed')
MANIFEST_SHA = '818efdb04a9bdbabcdbfe1fea9fa5d90bc9f996f3bab1e06245aeb6b8dce281f'
MANIFEST_PATH = '11_packages/local-worker-client_windows_v1_manifest.json'
OLD_WORKER = {'version': '1.1.23.108',
    'package_hash': '13932980864954c1ed680ca9daf8d69e4f83b5aabc72b87e824090dc2965a3fc',
    'source_hash': '850948d90b455c4265bc182b7e5dc257e514f8f4a6a858f25ec68474c1eb1c44',
    'manifest_identity_hash': 'cb4b2586fc28ee6952c0ec6a0de27f872179f5537665038ef0dbd7e22468f861'}
MISMATCHES = {'desired_worker_version_mismatch', 'desired_package_hash_mismatch',
              'desired_runtime_source_hash_mismatch', 'required_worker_version_below_minimum'}
UMBRELLA = 'desired_runtime_identity_mismatch'
CONCRETE_MISMATCHES = MISMATCHES - {'required_worker_version_below_minimum'}
WAIT_BLOCKERS = MISMATCHES | {UMBRELLA, 'canonical_runtime_stale', 'heartbeat_stale',
                            'missing_capabilities:' + strict.CAP}


def check_wait(dispatch, task, root, read):
    strict.require(task['params']['require_cashflow_worker_identity'] == strict.WORKER
                   and task['require_worker_version'] == 'V1.1.23.109'
                   and strict.CAP in task['required_capabilities'], 'wait_task_pins_unchanged_required')
    raw = read(root / MANIFEST_PATH, MANIFEST_SHA)
    strict.require(strict.sha(raw) == MANIFEST_SHA, 'wait_exact109_publication_required')
    manifest = json.loads(raw)
    canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    strict.require(strict.sha(canonical) == strict.WORKER['manifest_identity_hash']
                   and manifest.get('worker_version') == 'V1.1.23.109'
                   and manifest.get('source_hash') == strict.WORKER['source_hash']
                   and manifest.get('package_hash') == strict.WORKER['package_hash']
                   and strict.CAP in manifest.get('capabilities', []), 'wait_desired_manifest_identity')
    gate = dispatch.evaluate_worker_dispatch('local-01', required_capabilities=task['required_capabilities'],
        required_version=task['require_worker_version'], require_idle=True, root=root,
        task_risk_class='RESEARCH_EXECUTION', task_type=task['task_type'])
    blockers = gate.get('blockers')
    strict.require(gate.get('decision') == 'DEFER_EXTERNAL_BLOCKER' and gate.get('dispatch_eligible') is False
                   and isinstance(blockers, list) and blockers
                   and all(isinstance(b, str) and b in WAIT_BLOCKERS for b in blockers), 'wait_only_known_native_defer')
    identity = gate.get('canonical_identity') or {}
    version = identity.get('worker_version')
    expected = next((v for v in (OLD_WORKER, strict.WORKER)
                     if version in (v['version'], 'V' + v['version'])), None)
    strict.require(expected is not None and isinstance(identity.get('runtime_instance_id'), str)
                   and bool(identity['runtime_instance_id'])
                   and identity.get('startup_owner') == 'task_scheduler_worker_host', 'wait_known_canonical_generation')
    for wanted, actual in [('package_hash', 'package_hash'), ('source_hash', 'runtime_source_hash'),
                            ('manifest_identity_hash', 'manifest_identity_hash')]:
        strict.require(identity.get(actual) == expected[wanted], 'wait_exact_known_worker_pins')
    strict.require(UMBRELLA not in blockers or (expected == OLD_WORKER and bool(CONCRETE_MISMATCHES.intersection(blockers))),
                   'wait_umbrella_requires_concrete108_to109_mismatch')
    strict.require(expected == OLD_WORKER or not MISMATCHES.intersection(blockers), 'wait_inconsistent109_mismatch')
    desired = gate.get('desired_identity') or {}
    strict.require(desired == {'worker_version': '1.1.23.109', 'package_hash': strict.WORKER['package_hash'],
                              'source_hash': strict.WORKER['source_hash']}
                   and (gate.get('source_hashes') or {}).get('manifest') == MANIFEST_SHA, 'wait_native_desired_binding')
    state = {'native_decision': gate['decision'], 'dispatch_eligible': False,
             'blockers': sorted(blockers), 'canonical_identity': copy.deepcopy(identity),
             'desired_manifest_sha256': MANIFEST_SHA, 'desired_identity': copy.deepcopy(desired)}
    return dict(state, registration_state='WAIT', registration_is_not_execution=True,
                observed_at=gate.get('evaluated_at'), canonical_runtime_observed_at=gate.get('canonical_runtime_observed_at'),
                state_sha256=strict.sha(json.dumps(state, sort_keys=True, separators=(',', ':')).encode()))


def recheck_wait(dispatch, task, root, read, initial):
    latest = check_wait(dispatch, task, root, read)
    strict.require(latest['state_sha256'] == initial['state_sha256'], 'wait_generation_or_blockers_changed')
    return latest


def wait_fields(observation):
    return {'registration_mode': 'REGISTER_WAIT', 'worker_registration_state': 'WAIT',
            'admission': False, 'claim': False, 'enqueue': False,
            'native_worker_gate_observation': copy.deepcopy(observation)}


class WaitReceiptIO:
    """Keep v2 commit/status semantics; attach actual WAIT to every projection."""
    def __init__(self, delegate, old, observation):
        self.delegate, self.old, self.observation = delegate, old, observation

    def __getattr__(self, name):
        return getattr(self.delegate, name)

    def atomic(self, path, raw, *, label):
        if path.name in {'receipt.json', 'failure.json'}:
            value = json.loads(raw)
            value.update(wait_fields(self.observation))
            raw = self.old.encoded(value)
        return self.delegate.atomic(path, raw, label=label)
