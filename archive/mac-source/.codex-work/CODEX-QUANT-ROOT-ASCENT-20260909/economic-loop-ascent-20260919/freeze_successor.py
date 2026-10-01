"""Freeze the actual correction; preserve the original PARTIAL target."""
import datetime
import hashlib
import json
from context import B, REMOTE, run, save, stage_files


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    old = json.loads((B / 'frozen/delivery-manifest.json').read_bytes())
    old_id = json.loads((B / 'frozen/identity.json').read_bytes())
    assert old_id['manifest_sha256'] == sha((B / 'frozen/delivery-manifest.json').read_bytes())
    retired = json.loads((B / 'cold-retirement-execution.json').read_bytes())
    assert retired['status'] == 'TWO_OLD_TREES_RETIRED_NOT_INDEPENDENT_ACCEPTANCE'
    assert all(retired['source_absent'].values())
    assert retired['root_services_active_rollback_private_preimage_unchanged']
    selected = [
        'knowledge-dedup-deployment.json', 'knowledge-natural-after-correction.json',
        'knowledge-dedup/HANDOFF.md', 'knowledge-dedup/package-manifest.json',
        'knowledge-dedup/mission_live_facts.patch', 'knowledge-dedup/verification.json',
        'cold-retirement-execution.json',
        'cold-retirement-native-tests.json', 'cold-retirement-native-test-scope.json',
        'cold-retirement-prepare-transport-correction.json',
        'cold-retirement/main-reviewed-plan.json',
        'knowledge-post-retirement-natural.json',
        'hermes-upgrade/cold-archive/CUSTODY.json',
        'hermes-upgrade/cold-archive/MANIFEST.json',
        'hermes-upgrade/cold-archive/final-stage.json',
        'hermes-upgrade/cold-archive/ADOPTION.md',
        'hermes-upgrade/cold-archive/ADOPTION.manifest.json',
        'hermes-upgrade/cold-archive/link-accounting.json',
        'independent-review-02/intake.json', 'independent-review-02/P0.json',
        'independent-review-02/P1.json', 'independent-review-02/P2.json',
        'independent-review-02/decision.json', 'independent-review-02/governance-intake.json',
        'standing-research-governance-consumer.json',
        'standing-research-governance-job-binding.json',
    ]
    assert all((B / name).is_file() for name in selected)
    assert json.loads((B / 'independent-review-02/decision.json').read_bytes())['decision'] == 'PARTIAL'
    staged = stage_files([B / name for name in selected])
    save('successor-input-stage.json', staged)
    inventory = run('BASE=' + repr(REMOTE) + r'''
import datetime,hashlib,json
from pathlib import Path
B=Path(BASE);R=Path('/opt/quant-fabric')
names=['canonical_delivery_registry.py','reporting_snapshot.py','research_program_controller.py',
       'observer_knowledge_projection.py','hub_canonical_accept.py','mission_live_facts.py']
files=[]
for name in names:
 p=R/'10_scripts'/name;raw=p.read_bytes()
 files.append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'role':'deployed_source'})
assert files[-1]['sha256']=='9ac825afe06de8ef12f59258b533e404ec6a6c9b3a776d74154bb13c53ef5e66'
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files}))
''')
    assert inventory['files'][:5] == old['deployed_runtime'], 'unrelated_frozen_source_drift'
    manifest = {
        **old,
        'manifest_id': 'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1-CORRECTION-02',
        'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'status': 'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
        'independent_acceptance': False,
        'supersedes_delivery_identity': old_id['delivery_identity'],
        'supersedes_manifest_sha256': old_id['manifest_sha256'],
        'supersede_semantics': 'Append-only same-batch correction. Original frozen target and independent PARTIAL decisions remain unchanged. Reuse valid scoped findings; independently review the corrected projection and actual cold-retirement delta. No Root, economic or historical acceptance supersession.',
        'scope': old['scope'] + ['deterministic_knowledge_render_replay',
                                'exact_old_runtime_cold_custody_and_retirement'],
        'files': old['files'] + staged['files'],
        'deployed_runtime': inventory['files'],
        'deferred_same_batch': ['final_operational_governance_consumption_and_current_knowledge_index'],
        'limits': {
            'whole_mission_complete': False,
            'independent_positive_delta': 0,
            'real_money_result_delta': 0,
            'bounded_two_trial_program_complete_not_global_research_exhaustion': True,
            'natural_morning_cycle_not_yet_observed': True,
            'old_runtime_retirement_not_live_database_rewind': True,
        },
        'review_reuse': {'path': REMOTE + '/independent-review-02/decision.json',
                        'sha256': sha((B / 'independent-review-02/decision.json').read_bytes()),
                        'decision': 'PARTIAL', 'must_not_be_rewritten_as_old_PASS': True},
    }
    save('successor-frozen/delivery-manifest.json', manifest)
    raw = (B / 'successor-frozen/delivery-manifest.json').read_bytes()
    identity = sha(json.dumps({'manifest_id': manifest['manifest_id'],
        'manifest_sha256': sha(raw), 'active_root_sha256': manifest['active_root_sha256']},
        sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())
    obj = {'manifest_id': manifest['manifest_id'],
           'manifest_path': REMOTE + '/successor-frozen/delivery-manifest.json',
           'manifest_sha256': sha(raw), 'delivery_identity': identity,
           'active_root_sha256': manifest['active_root_sha256']}
    save('successor-frozen/identity.json', obj)
    save('successor-freeze-receipt.json', stage_files([B / 'successor-frozen/delivery-manifest.json', B / 'successor-frozen/identity.json']))
    print(json.dumps(obj, indent=2))


if __name__ == '__main__':
    main()
