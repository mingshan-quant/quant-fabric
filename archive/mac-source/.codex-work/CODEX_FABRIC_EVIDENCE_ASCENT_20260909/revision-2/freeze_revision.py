import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent
PARENT = BASE.parent
ID = 'CODEX_FABRIC_EVIDENCE_ASCENT_20260909'
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def emit(name, value):
    with (BASE / name).open('x') as out:
        json.dump(value, out, indent=2)
        out.write('\n')
def load(path):
    return json.loads(path.read_text())

original = load(PARENT / 'deployment_plan.json')
plan = load(BASE / 'deployment_plan.json')
final = [dict(row) for row in original['entries']]
for row in final:
    if row['name'] == 'v81_information_gain_controller.py':
        row.update(plan['entries'][0])
    assert sha(Path(row['path'])) == row['after_sha256']
stamp = datetime.now(timezone.utc).isoformat()
emit('builder_delivery.json', {
    'task_id': ID, 'revision': 2, 'generated_at': stamp,
    'builder_status': 'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
    'parent_manifest_path': str(PARENT / 'frozen_delivery_manifest.json'),
    'parent_manifest_sha256': sha(PARENT / 'frozen_delivery_manifest.json'),
    'parent_review': 'interrupted by Builder after two reproducible additional defects, not accepted or erased',
    'parent_failure_evidence': ['r1_failure_reproduction.log',
        '/opt/quant-fabric/14_ledgers/failure_pattern_ledger.jsonl#V81_INFORMATION_GAIN_CONTROLLER_FAILED@2026-09-09T01:34:46.894782+00:00'],
    'corrections': ['missing/corrupt/unrecognized controller state is ERROR, not first admission; historical trial memory cannot reset',
                    'ordinary unclosed current source hour is deterministically excluded; actual future timestamps still fail closed'],
    'inherited_changes': 'all four-file R1 changes retain their tests, identities, cost/threshold/Root constraints',
    'final_live_files': final,
    'tests': {'controller_regressions': 15, 'supply_autonomy': 38, 'state_and_unclosed_hour': 2,
              'all_pass': True, 'independent_acceptance': False},
    'root_sha256': plan['root_sha256'], 'root_transition': False,
    'economic_evidence_new_at_freeze': 0,
    'rollback': {'one_file': str(BASE / 'deploy_revision.py') + ' rollback',
                 'then_full_baseline': str(PARENT / 'deploy_candidate.py') + ' rollback',
                 'history_rollback': 'FORBIDDEN',
                 'known_baseline_faults_not_hidden': 'original exact-version pin and R1 state-corruption/current-hour faults are preserved as failure evidence'},
    'remaining_mission_limits': ['new economic result and sustained high-value throughput require actual independent evidence',
                                 'live basis source freshness remains scoped; this does not prevent valid historical samples'],
})
emit('independent_acceptance_package.json', {
    'task_id': ID, 'revision': 2, 'target': str(BASE / 'frozen_delivery_manifest.json'),
    'parent': str(PARENT / 'independent_acceptance_package.json'),
    'current_prompt': str(BASE / 'hermes_acceptance_prompt.md'),
    'consumer': 'cloud-hub-01 / Hermes independent acceptance and existing registry',
    'self_acceptance': False,
})
names = ['builder_delivery.json', 'independent_acceptance_package.json', 'hermes_acceptance_prompt.md',
         'candidate/v81_information_gain_controller.py', 'preimage/v81_information_gain_controller.py',
         'tests/test_state_integrity.py', 'r1_failure_reproduction.log', 'integrity_tests_final.log',
         'controller_tests_final.log', 'deployment_plan.json', 'rollback_restore_test.json',
         'deploy_revision.py', 'preflight.py', 'preflight_fresh.json']
names += [p.name for p in BASE.glob('deploy_receipt_*.json')]
artifacts = [{'path': str(BASE / name), 'sha256': sha(BASE / name), 'size_bytes': (BASE / name).stat().st_size}
             for name in sorted(names)]
parent = load(PARENT / 'frozen_delivery_manifest.json')
artifacts += parent['artifacts']
artifacts.append({'path': str(PARENT / 'frozen_delivery_manifest.json'),
                  'sha256': sha(PARENT / 'frozen_delivery_manifest.json'),
                  'size_bytes': (PARENT / 'frozen_delivery_manifest.json').stat().st_size,
                  'role': 'HISTORICAL_PARENT_NOT_CURRENT_RUNTIME'})
emit('frozen_delivery_manifest.json', {
    'schema_version': 'codex_frozen_delivery_manifest_v1', 'task_id': ID, 'delivery_id': ID,
    'manifest_id': ID + '-R2', 'revision': 2, 'generated_at': stamp,
    'registry_role': 'CURRENT_FROZEN_DELIVERY',
    'supersedes_delivery_identity': '10b0374e9d93cfbb6446fb82d2c00156af10644b364a6c6900145c3999b0573b',
    'active_root_sha256': plan['root_sha256'], 'builder_status': 'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
    'independent_acceptance_status': 'PENDING', 'artifact_count': len(artifacts), 'artifacts': artifacts})
print(json.dumps({'manifest': str(BASE / 'frozen_delivery_manifest.json'),
                  'sha256': sha(BASE / 'frozen_delivery_manifest.json'), 'artifacts': len(artifacts)}))
