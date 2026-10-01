"""Freeze Builder facts; independent Acceptance is deliberately absent."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path('/opt/quant-fabric')
ID = 'CODEX_FABRIC_EVIDENCE_ASCENT_20260909'
BASE = ROOT / '04_reports' / ID
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def read(name):
    return json.loads((BASE / name).read_text())
def emit(name, body):
    with (BASE / name).open('x') as f:
        json.dump(body, f, ensure_ascii=False, indent=2)
        f.write('\n')

plan = read('deployment_plan.json')
for row in plan['entries']:
    assert sha(Path(row['path'])) == row['after_sha256']
    assert sha(BASE / 'candidate' / row['name']) == row['after_sha256']
    assert sha(BASE / 'preimage' / row['name']) == row['before_sha256']
benchmark = read('compiler_benchmark.json')
comparison = read('count_basis_comparison.json')
assert benchmark['complete_projection_equal'] is True
assert comparison['same_snapshot']['preimage']['counts'] == comparison['same_snapshot']['candidate']['counts']
now = datetime.now(timezone.utc).isoformat()
emit('builder_delivery.json', {
    'task_id': ID, 'generated_at': now, 'role': 'ENGINEERING_BUILDER',
    'builder_status': 'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
    'mission_completion': 'SCOPED_REPAIR_DELIVERED_BROAD_ECONOMIC_ASCENT_NOT_PROVEN',
    'root_sha256': plan['root_sha256'], 'root_changed': False,
    'changes': plan['entries'],
    'root_causes': [
        'exact Worker81 equality contradicted desired/canonical Worker102; use existing identity and capability gate',
        'phase label without task identity incorrectly reported active research',
        'panel gaps could compress elapsed time or advance partial previous-asset state',
        'unacknowledged proposal could be rebuilt from changed source rather than replay its sealed identity',
        'compiler recomputed identical asset/cutoff input counts 25 times per refresh'],
    'implementation': {
        'owners_added': 0, 'schedulers_added': 0, 'databases_added': 0,
        'runtime_files_changed': 4, 'worker_package_changed': False,
        'data_time_policy': 'complete_aligned_utc_hours_no_fill_v1',
        'historical_outcomes_rewritten': False,
        'minimum_events': 60, 'familywise_alpha': 0.10, 'planned_hypotheses': 3,
        'worker_identity_guard': 'unchanged shared worker_dispatch_gate; exact desired package/source plus minimum capability version',
        'pending_proposal': 'persist candidate and hash before task handoff; repeat same identity, no rebuild while pending',
        'compiler_cache': 'one-refresh-only source snapshot and (asset, cutoff) counts; no persistent cache',
        'schema_compatibility': 'additive provenance; existing v81 protocol and market packet contract unchanged'},
    'builder_tests': {'controller': 15, 'supply_autonomy': 38, 'all_passed': True,
                      'scope': 'synthetic isolated tests plus real readonly runtime; not independent Acceptance'},
    'performance': benchmark,
    'count_scope_resolution': {
        'previous_projection_count': 61, 'current_frozen_source_count': 64,
        'old_new_same_source_counts_equal': True,
        'evidence': str(BASE / 'count_basis_comparison.json'),
        'historical_completed_trials_recomputed': False},
    'hermes_preflight_correction_candidate': {
        'prior_report': str(BASE / 'hermes_research_scope_review.json'),
        'keep': 'remaining preregistered operator is not shown as terminal duplicate; no new hypothesis invented',
        'revise': '61 versus 64 is different input cutoff, not different count on the same scoped input',
        'reject': 'controller suffix v9 is an internal code revision, not Root transition; no Root authority used',
        'final_governance_owner': 'cloud-hub-01 / Hermes'},
    'economic_delta_at_freeze': {'positive': 0, 'independent_economic': 0, 'trading_promotion': 0,
                                'note': 'future natural observer research is not precredited as evidence'},
    'cleanup': {'purged_unique_assets': 0, 'disk_reclaimed_bytes': 0,
                'retired_code_paths': ['exact-version Worker81 local gate', 'repeated per-refresh count evaluation'],
                'preimage': str(BASE / 'preimage'), 'snapshot_is_public_replay_input': True},
    'hermes_version_action': {
        'installed': '0.21.0', 'installed_commit': '29112bef099274229cadff79cdff7bf7b99c4b77',
        'stable': '0.21.1', 'stable_tag': 'v2026.9.7',
        'stable_commit': '2237be355906fbe6065ce1815711eee52b2d646e',
        'official_source': 'https://github.com/NousResearch/hermes-agent/releases/tag/v2026.9.7',
        'action': 'DEFER_UPGRADE', 'reason': 'no demonstrated fix for project defects; substantial migration and dependency compatibility remain unproven'},
    'open_mission_gaps': [
        'natural task/claim/result/evidence after deployment not yet credited at freeze',
        'sustained independent economic evidence production is not proven by this engineering repair',
        'current basis stream event freshness is stale while OI/taker streams are fresh; scoped data producer recheck remains',
        'exact model/backend identity beyond observed Hermes usage and Worker evidence remains layer-scoped'],
    'independent_acceptance': 'PENDING',
    'rollback': {'command': f'{ROOT}/06_services/cloud-hub-api/venv/bin/python {BASE}/deploy_candidate.py rollback',
                 'scope': 'code-only CAS; never rewind ledger, task, escrow or canonical history',
                 'functional_test': str(BASE / 'rollback_restore_test.json')},
})
emit('independent_acceptance_package.json', {
    'task_id': ID, 'builder': 'OpenAI Codex', 'acceptor': 'cloud-hub-01 / Hermes',
    'target': str(BASE / 'frozen_delivery_manifest.json'),
    'instruction': str(BASE / 'hermes_acceptance_prompt.md'),
    'acceptance_not_presigned': True,
    'tests': ['controller_tests.log', 'supply_tests.log', 'compiler_benchmark.json',
              'count_basis_comparison.json', 'runtime_smoke_deployed.json', 'rollback_restore_test.json'],
    'runtime_consumer': '/etc/cron.d/quant-fabric-research-observer -> observer_candidate_bridge.py',
    'projection_consumer': 'quant-fabric-autonomy-sleep-wake.timer',
    'acceptance_receipt_required': 'exact revision signed independently and consumed by existing canonical delivery registry',
    'forbidden': ['Root transition', 'gate relaxation', 'new trading authorization', 'Builder self-acceptance', 'rewrite historical evidence'],
})
names = ['builder_delivery.json', 'independent_acceptance_package.json', 'hermes_acceptance_prompt.md',
         'deployment_plan.json', 'rollback_restore_test.json', 'deploy_candidate.py', 'runtime_smoke.py',
         'runtime_smoke_before.json', 'runtime_smoke_candidate.json', 'runtime_smoke_deployed.json',
         'controller_tests.log', 'supply_tests.log', 'compiler_benchmark.json', 'compare_count_basis.py',
         'count_basis_comparison.json', 'public_input_snapshot.jsonl.gz', 'hermes_upgrade_preflight.md',
         'tests/test_controller_recovery.py', 'tests/benchmark_compiler.py',
         'candidate/tests/test_supply_truth.py', 'hermes_research_scope_review.json', 'hermes_scope_usage.json']
names += [str(p.relative_to(BASE)) for p in BASE.glob('deploy_receipt_*.json')]
for row in plan['entries']:
    names += ['candidate/' + row['name'], 'preimage/' + row['name']]
artifacts = [{'path': str(BASE / name), 'sha256': sha(BASE / name), 'size_bytes': (BASE / name).stat().st_size}
             for name in sorted(names)]
for name in ['worker_dispatch_gate.py', 'observer_candidate_bridge.py', 'canonical_delivery_registry.py']:
    path = ROOT / '10_scripts' / name
    artifacts.append({'path': str(path), 'sha256': sha(path), 'size_bytes': path.stat().st_size,
                      'role': 'UNCHANGED_RUNTIME_DEPENDENCY'})
emit('frozen_delivery_manifest.json', {
    'schema_version': 'codex_frozen_delivery_manifest_v1', 'manifest_id': ID,
    'delivery_id': ID, 'task_id': ID, 'generated_at': now,
    'registry_role': 'CURRENT_FROZEN_DELIVERY', 'active_root_sha256': plan['root_sha256'],
    'builder_status': 'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
    'independent_acceptance_status': 'PENDING', 'artifact_count': len(artifacts), 'artifacts': artifacts})
print(json.dumps({'manifest': str(BASE / 'frozen_delivery_manifest.json'),
                  'sha256': sha(BASE / 'frozen_delivery_manifest.json'), 'artifacts': len(artifacts)}))
