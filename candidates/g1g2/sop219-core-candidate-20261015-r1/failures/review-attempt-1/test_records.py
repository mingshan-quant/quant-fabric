"""Meaningful record-integrity negatives in a private tempdir, not cold-read trials."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
from validate_record import validate, Invalid, load
HERE=Path(__file__).absolute().parent
cases=[]
template=json.loads((HERE/'COLDREAD_RECORDS.json').read_text())['records'][0]
def reject(name,change,code):
    item=deepcopy(template);change(item)
    try:validate(item,HERE)
    except Invalid as error:assert str(error)==code,(name,str(error));cases.append({'name':name,'status':'EXPECTED_REJECTION','predicate':code})
    else:raise AssertionError(name)
validate(template,HERE);cases.append({'name':'unrun_definition_valid_without_fake_metric','status':'PASS'})
reject('NOT_RUN_cannot_have_elapsed',lambda x:x.update(elapsed_seconds=0),'not_run_metrics')
reject('NOT_RUN_cannot_inherit_old_score',lambda x:x['semantic_judgment'].update(correct=True),'not_run_judgment_cost')
reject('schema_is_not_native_acceptance',lambda x:x.update(native_or_production_accepted=True),'acceptance_not_certified_here')
reject('no_invented_improvement_percent',lambda x:x.update(improvement_percent=1),'acceptance_not_certified_here')
reject('wrong_SOP_hash',lambda x:x.update(source_sha256='0'*64),'source_identity')
reject('wrong_core_hash',lambda x:x.update(core_sha256='0'*64),'source_identity')
reject('zero_cost_needs_real_source',lambda x:x['cost'].update(actual_total_microCNY=0),'fee_source_required')
reject('bool_is_not_money',lambda x:x['cost'].update(actual_total_microCNY=False),'cost_value')
reject('Hub_not_Cloud_actor',lambda x:x.update(endpoint='Hub'),'case_identity')
reject('environment_claim_needs_observation',lambda x:x.update(status='OBSERVED',trial_kind='live_environment'),'observed_requires_raw_evidence')
reject('old_arm_not_candidate_hash_relabel',lambda x:x.update(candidate_or_baseline='baseline'),'baseline_requires_frozen_baseline_packet')
reject('escaping_observation_path',lambda x:x['raw_observation_refs'].append({'path':'../outside','bytes':0,'sha256':'0'*64}),'reference_path')
with tempfile.TemporaryDirectory(dir=HERE) as directory:
    p=Path(directory)/'record.json';p.write_text('{"x":1,"x":2}')
    try:load(p)
    except Invalid as e:assert str(e)=='duplicate_field';cases.append({'name':'duplicate_JSON_identity_rejected','status':'EXPECTED_REJECTION'})
    else:raise AssertionError('duplicate')
    p.write_text('x'*32769)
    try:load(p)
    except Invalid as e:assert str(e)=='record_bound';cases.append({'name':'bounded_record_input','status':'EXPECTED_REJECTION'})
    else:raise AssertionError('bound')
result={'schema':'record_format_isolated_cases','tests':len(cases),'cases':cases,'synthetic_format_only':True,'actual_coldread_or_native_cases_executed':0,'network_Provider_production_actions':0}
(HERE/'RECORD_TEST_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,sort_keys=True))
