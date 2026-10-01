"""Derive one source-bound v5 edge after scope acceptance; no reservation."""
import argparse
import copy
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import resource_runtime as R

def prepare(accepted_ref):
    scope=json.loads(R.raw(HERE/'review/consumer_migration_scope.json'))
    accepted=json.loads(R.checked(accepted_ref))
    signature=json.loads(R.checked(accepted['signature']))
    R.require(signature['manifest_path']==str(HERE/'review/manifest.json')
              and signature['manifest_sha256']==R.ref(HERE/'review/manifest.json')['sha256'],
              'this_scope_signature')
    policy=json.loads(R.checked(scope['policy']))
    original_pointer=json.loads(R.raw(ROOT/'09_configs/research_programs_v1.json'))['development_supply']
    initial=json.loads(R.checked(original_pointer['initial_material']))
    program=ROOT/Path(scope['policy']['path']).parent
    prior_ref=R.ref(program/'requests/001/request.json')
    decision_ref=R.ref(program/'requests/001/decision.json')
    prior=json.loads(R.checked(prior_ref));decision=json.loads(R.checked(decision_ref))
    R.require(decision['status']=='HONEST_ABSTAIN' and len(decision['reopen_if'])==8,
              'original_direct_abstention')
    migration={'schema_version':scope['schema_version'],'scope':scope,'acceptance':accepted_ref}
    R.freeze(HERE/'review/accepted-consumer-migration.json',migration)
    migration_ref=R.ref(HERE/'review/accepted-consumer-migration.json')
    descriptor={k:copy.deepcopy(initial[k]) for k in ('policy_sha256','policy_reference',
        'authority_reference','expires_at','projection_reference','specification_reference',
        'source_inputs','material_fingerprint')}
    descriptor.update(schema_version='research_supply_material_reopen_v5_expression_capability',
        max_new_requests=1,source_sequence=1,target_sequence=2,prior_request=prior_ref,
        prior_decision=decision_ref,prior_evidence_sha256=decision['source_reference']['sha256'],
        addressed_limitation_sha256=R.sha(decision['reopen_if'][0].encode()),
        relevance_basis='NEW_INDEPENDENTLY_ACCEPTED_EXPRESSION_CAPABILITY',
        request_contract='typed_material_guidance_v3',
        previous_material_fingerprint=initial['material_fingerprint'],
        expression_migration_reference=migration_ref)
    # The exact first limitation names absent cross-feature arithmetic. No economic
    # outcome or altered hypothesis is used to choose this engineering edge.
    R.require(any(x in decision['reopen_if'][0].lower() for x in ('ratio','subtract','divide','dsl','比率')),
              'actual_arithmetic_limitation')
    R.freeze(HERE/'material-v5/reopen.json',descriptor)
    record={'consumer_migration':migration_ref,'material_reopen':R.ref(HERE/'material-v5/reopen.json'),
            'prior_request':prior_ref,'prior_decision':decision_ref,'source_unchanged':initial['source_inputs'],
            'economic_reservation':False,'paid_call':False}
    R.freeze(HERE/'material-v5/derived-receipt.json',record)
    return record

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--acceptance',type=Path,required=True)
    parser.add_argument('--acceptance-sha256',required=True);args=parser.parse_args()
    value=prepare({'path':str(args.acceptance.relative_to(ROOT)),'sha256':args.acceptance_sha256})
    print(json.dumps(value,ensure_ascii=False))
