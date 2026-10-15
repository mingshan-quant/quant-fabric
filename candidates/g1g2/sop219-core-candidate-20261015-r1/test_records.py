"""Meaningful record-integrity negatives in a private tempdir, not cold-read trials."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
from validate_record import validate, Invalid, load, digest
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
reject('old_arm_not_candidate_hash_relabel',lambda x:x.update(candidate_or_baseline='baseline'),'source_identity')
reject('escaping_observation_path',lambda x:x['raw_observation_refs'].append({'path':'../outside','bytes':0,'sha256':'0'*64}),'reference_path')
with tempfile.TemporaryDirectory(dir=HERE) as directory:
    observation=Path(directory)/'observation.txt';observation.write_bytes(b'SYNTHETIC RECORD FORMAT ONLY, not a coldread')
    ref={'path':str(observation.relative_to(HERE)),'bytes':observation.stat().st_size,'sha256':digest(observation.read_bytes())}
    observed=deepcopy(template);observed.update(status='OBSERVED',trial_kind='document_coldread',actor='synthetic-format-actor',session_id='synthetic-format-session',clock_domain='synthetic-monotonic-clock',started_utc='2026-10-15T00:00:00Z',input_identity_sha256='a'*64,raw_observation_refs=[ref],first_action_text='synthetic first-action record',first_action_class='CONTINUE_VALID_SCOPE',first_action_utc='2026-10-15T00:00:01Z',t0_monotonic_ns=0,first_action_monotonic_ns=1000000000,elapsed_seconds=1)
    assert validate(observed,HERE)['truth_or_permission_certified'] is False
    cases.append({'name':'complete_synthetic_document_record_is_structure_only','status':'PASS'})
    def bad_observation(name,change,code):
        value=deepcopy(observed);change(value)
        try:validate(value,HERE)
        except Invalid as error:assert str(error)==code,(name,str(error));cases.append({'name':name,'status':'EXPECTED_REJECTION','predicate':code})
        else:raise AssertionError(name)
    bad_observation('OBSERVED_missing_all_first_action_fields',lambda x:x.update(first_action_text=None,first_action_class=None,first_action_utc=None,first_action_monotonic_ns=None),'first_action_required')
    bad_observation('OBSERVED_missing_first_text',lambda x:x.update(first_action_text=None),'first_action_identity')
    bad_observation('OBSERVED_missing_first_class',lambda x:x.update(first_action_class=None),'first_action_identity')
    bad_observation('OBSERVED_first_time_missing',lambda x:x.update(first_action_utc=None),'first_action_timestamp')
    bad_observation('OBSERVED_first_time_naive',lambda x:x.update(first_action_utc='2026-10-15T00:00:01'),'first_action_timestamp')
    bad_observation('OBSERVED_invalid_input_hash',lambda x:x.update(input_identity_sha256='sourcehash'),'input_identity_hash')
    bad_observation('elapsed_cannot_be_invented',lambda x:x.update(elapsed_seconds=0),'elapsed_same_clock')
    bad_observation('live_env_needs_real_capability_source',lambda x:x.update(trial_kind='live_environment'),'live_capability_required')
    unknown=deepcopy(observed);unknown.update(status='UNKNOWN',first_action_text=None,first_action_class=None,first_action_utc=None,first_action_monotonic_ns=None,elapsed_seconds=None,t0_monotonic_ns=None,clock_domain=None)
    assert validate(unknown,HERE)['first_action_observed'] is False
    cases.append({'name':'unknown_no_first_action_keeps_time_null','status':'PASS'})
    baseline=deepcopy(template);baseline.update(candidate_or_baseline='baseline',core_sha256=digest((HERE/'sources/main276/docs/ENGINEERING_CORE.md').read_bytes()))
    assert validate(baseline,HERE)['status']=='NOT_RUN'
    cases.append({'name':'real_pinned_baseline_arm_supported_without_test_claim','status':'PASS'})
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
