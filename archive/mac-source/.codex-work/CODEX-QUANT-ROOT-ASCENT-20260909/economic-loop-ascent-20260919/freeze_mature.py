"""Freeze actual mature scope; never synthesize independent acceptance."""
import datetime
import hashlib
import json
from pathlib import Path

from context import B, REMOTE, run, save, stage_files


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    selected = [
        'MISSION.received.md', 'SOP.received.md', 'OWNER_APPROVAL.received.md',
        'intake-receipt.json', 'DELIVERY-SCOPE.md',
        'research-input/TWO-RUN-DEVELOPMENT-RESULT.md',
        'research-input/TWO-RUN-DEVELOPMENT-RESULT.json',
        'research-input/builder-test-results.json',
        'program-terminal-consumption.json', 'research-activation-r1.json',
        'research-metadata-registration-r1.json', 'research-input-publication-receipt-r1.json',
        'notification-deploy-receipt.json', 'reporting-deployment.json',
        'knowledge-cardinality-deployment.json', 'post-upgrade-fresh-smoke.json',
        'cutover-observation-6.json', 'hermes-upgrade/verification-summary.json',
        'hermes-upgrade/provenance.json', 'hermes-upgrade/official-release.json',
        'hermes-upgrade/real-restore-drill/result.json',
        'acceptance-serialization-deployment.json',
        'google-revision569-proof.json', 'google-revision569-tool-receipt.json',
    ]
    files = [B / p for p in selected]
    assert all(p.is_file() for p in files), [str(p) for p in files if not p.is_file()]
    restore = json.loads((B / 'hermes-upgrade/real-restore-drill/result.json').read_bytes())
    assert restore['status'] == 'ACTUAL_PREIMAGE_FUNCTIONAL_RESTORE_PASS'
    staged = stage_files(files)
    save('mature-inputs-stage.json', staged)
    frozen = B / 'frozen'
    assert not (frozen / 'delivery-manifest.json').exists(), 'already_frozen'
    frozen.mkdir(exist_ok=True)
    inventory = run('BASE=' + repr(REMOTE) + r'''
import datetime,hashlib,json,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
def pin(p,role):
 p=Path(p);raw=p.read_bytes()
 return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'role':role}
code=[pin(R/'10_scripts'/n,'deployed_source') for n in ['canonical_delivery_registry.py','reporting_snapshot.py','research_program_controller.py','observer_knowledge_projection.py','hub_canonical_accept.py']]
evidence=[]
for rel in ['notification-deployment/receipt.json','notification-deployment/canonical_delivery_registry.preimage.py','reporting-deployment/receipt.json','reporting-deployment/reporting_snapshot.py.preimage','reporting-deployment/research_program_controller.py.preimage','knowledge-cardinality-deployment/receipt.json','knowledge-cardinality-deployment/preimage.py','acceptance-serialization-deployment/receipt.json','acceptance-serialization-deployment/hub_canonical_accept.preimage.py','hermes-upgrade/main-cutover-attempt1/receipt.json','hermes-upgrade/real-restore-drill/result.json']:
 evidence.append(pin(B/rel,'deployment_or_recovery'))
program=R/'11_packages/research_programs/economic-loop-btc-turnover-20260919-r1/program.json'
evidence.append(pin(program,'registered_program_raw_bytes'))
evidence.append(pin(R/'11_packages/research_programs/economic-loop-btc-turnover-20260919/allocation.json','owner_allocation'))
root=pin(R/'00_root_seed/distributed_quant_self_operating_root_v9.txt','active_root_package')
pointer=pin(R/'00_root_seed/current_root_package.json','active_root_pointer')
assert root['sha256']=='30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619'
assert pointer['sha256']=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
live=(R/'06_services/hermes/hermes-agent').resolve()
assert live.name=='hermes-agent-v0.21.3-345cd2b057a45-20260919'
assert subprocess.check_output(['git','-C',str(live),'rev-parse','HEAD'],text=True).strip()=='345cd2b057a452236de401d3534b8502a7465e8d'
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'root':root,'pointer':pointer,'code':code,'evidence':evidence,'active_runtime':str(live)}))
''')
    save('frozen/runtime-inventory.json', inventory)
    manifest = {
        'manifest_id': 'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1-MATURE-01',
        'task_id': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'batch_id': 'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1',
        'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'builder': 'OpenAI Codex', 'registry_role': 'CURRENT_FROZEN_DELIVERY',
        'immutable_delivery_manifest': True,
        'status': 'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
        'independent_acceptance': False, 'qualified_review_claimed': False,
        'whole_mission_complete': False,
        'active_root_sha256': inventory['root']['sha256'],
        'active_root_pointer_sha256': inventory['pointer']['sha256'],
        'criteria_authority': [x for x in staged['files'] if Path(x['path']).name in selected[:3]],
        'scope': ['bounded_development_and_actual_result_driven_successor',
                  'registered_notification_ack', 'bounded_report_state_projection',
                  'knowledge_registry_historical_cardinality', 'official_hermes_stable_upgrade',
                  'actual_preimage_isolated_behavioral_recovery',
                  'acceptance_optional_field_serialization_against_unchanged_validator'],
        'external_gaps': ['natural_next_0600_0605_report_cycle_not_yet_observed',
                          'independent_economic_confirmation_and_real_profit_not_claimed'],
        'deferred_same_batch': ['qualified_old_environment_cold_archive_cleanup',
                                'final_operational_governance_consumption_and_current_knowledge_index'],
        'supersede_semantics': 'Append-only new batch candidate. Preserve all prior accepted scopes, failed drafts, old research results and spent budgets. Does not supersede Owner root or historical acceptance.',
        'files': staged['files'] + [{'path': REMOTE + '/frozen/runtime-inventory.json',
                                   'sha256': sha((frozen / 'runtime-inventory.json').read_bytes()),
                                   'bytes': (frozen / 'runtime-inventory.json').stat().st_size}],
        'evidence_references': inventory['evidence'],
        'deployed_runtime': inventory['code'],
        'hermes_runtime': inventory['active_runtime'],
        'economic_scope': {'development_negative_delta': 2, 'independent_positive_delta': 0,
                           'real_money_result_delta': 0, 'raw_results_preserved': True},
        'acceptance_recording': 'Qualified independent Hermes only; Codex does not sign a positive record.',
    }
    save('frozen/delivery-manifest.json', manifest)
    raw = (frozen / 'delivery-manifest.json').read_bytes()
    identity = sha(json.dumps({'manifest_id': manifest['manifest_id'],
                              'manifest_sha256': sha(raw),
                              'active_root_sha256': manifest['active_root_sha256']},
                             sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())
    save('frozen/identity.json', {'manifest_id': manifest['manifest_id'],
        'manifest_path': REMOTE + '/frozen/delivery-manifest.json',
        'manifest_sha256': sha(raw), 'delivery_identity': identity,
        'active_root_sha256': manifest['active_root_sha256']})
    receipt = stage_files([frozen / n for n in ['runtime-inventory.json','delivery-manifest.json','identity.json']])
    save('mature-freeze-receipt.json', receipt)
    print(json.dumps(json.loads((frozen / 'identity.json').read_bytes()), indent=2))


if __name__ == '__main__':
    main()
