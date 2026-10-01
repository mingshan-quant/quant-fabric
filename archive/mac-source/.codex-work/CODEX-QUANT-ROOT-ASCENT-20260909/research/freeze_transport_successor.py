"""Engineering-only successor after a hash-bound, unexecuted input failure."""
import copy
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
REPORT = ROOT / '04_reports' / MISSION
sys.path.insert(0, str(REPORT / 'candidate'))
from research_program_recovery import pre_execution_transport_failure


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(path, value):
    raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('frozen_successor_collision')
        return
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    parent = ROOT / '11_packages/research_programs/carry-cashflow-development-20260909-v4/program.json'
    if sha(parent) != '4356e6db9d3c04061bcf29375818f636e2162ba64673e6447484fa55340d0444':
        raise ValueError('predecessor_program_changed')
    evidence = ROOT / '03_evidence/inbox/2026-09-09T07-11-50_local-01_078750af4149_freqtrade_min_backtest_local-01_20260909T071146Z.json'
    if sha(evidence) != '3dde74de1d0d6725f64b6bf5ecad04fb12c75fb4bc17d6b209e2283a03b27a4e':
        raise ValueError('predecessor_evidence_changed')
    if not pre_execution_transport_failure(json.loads(evidence.read_text())):
        raise ValueError('predecessor_has_no_legal_transport_reopen')
    program = json.loads(parent.read_text())
    old = copy.deepcopy(program)
    program_id = 'carry-cashflow-development-20260909-v5'
    destination = ROOT / '11_packages/research_programs' / program_id
    worker = json.loads((REPORT / 'worker-transport/CAS_RECEIPT.json').read_text())
    assert worker['version'] == '1.1.23.104'
    identity = {'version': worker['version'], 'package_hash': worker['package_sha256'],
                'source_hash': worker['source_sha256'], 'manifest_identity_hash': worker['manifest_identity_sha256']}
    program.update(program_id=program_id,
                   supersedes_engineering_program={'path': str(parent.relative_to(ROOT)), 'sha256': sha(parent),
                        'reason': 'Transport failed before economic execution; same frozen economics and input artifacts.'},
                   engineering_predecessors=[{'task_id': 'root-ascent-20260909-carry-001',
                        'trial_id': 'carry', 'evidence_sha256': sha(evidence),
                        'reason': 'pre_execution_transport_repair'}],
                   transport_retry_policy={'schema_version': 'pre_execution_transport_retry_v1',
                        'max_retries_per_trial': 1, 'cooldown_seconds': 600})
    program['budget']['max_executions'] = 6
    program['budget']['max_economic_trials'] = 3
    program['budget']['counting'] = 'At most three selected economic trials, each at most one proven pre-execution transport retry; never retry an outcome.'
    for trial in program['trials']:
        path = ROOT / trial['task_payload_path']
        if sha(path) != trial['task_payload_sha256']:
            raise ValueError('predecessor_task_payload_changed')
        task = json.loads(path.read_text())
        task['task_id'] += '-r1'
        task['require_worker_version'] = 'V1.1.23.104'
        task['params']['require_cashflow_worker_identity'] = identity
        new_path = destination / (trial['trial_id'] + '.task.json')
        freeze(new_path, task)
        trial['task_payload_path'] = str(new_path.relative_to(ROOT))
        trial['task_payload_sha256'] = sha(new_path)
        # Strategy contracts, source, artifact manifests and economic identity
        # remain the original v4 bytes, not newly packaged or renamed inputs.
        original = next(x for x in old['trials'] if x['trial_id'] == trial['trial_id'])
        assert trial['research_identity'] == original['research_identity']
        assert trial['strategy_contract_sha256'] == original['strategy_contract_sha256']
    freeze(destination / 'program.json', program)
    registry = {'schema_version': 'governed_research_program_registry_v1', 'programs': [{
        'enabled': True, 'path': str((destination / 'program.json').relative_to(ROOT)),
        'sha256': sha(destination / 'program.json')}]}
    freeze(REPORT / 'research/v5_registry_candidate.json', registry)
    receipt = {'program': str(destination / 'program.json'), 'sha256': sha(destination / 'program.json'),
               'parent_program_sha256': sha(parent), 'failed_evidence_sha256': sha(evidence),
               'economic_rules_changed': False, 'worker_identity': identity,
               'activation': 'NOT_ACTIVATED', 'economic_outcome': 'NOT_EXPOSED',
               'generated_at': datetime.now(timezone.utc).isoformat()}
    freeze(REPORT / 'research/v5_successor_freeze_receipt.json', receipt)
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
