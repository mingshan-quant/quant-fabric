"""Bounded local record structure/identity check, never an execution policy."""
import hashlib
import json
from datetime import datetime
from pathlib import Path, PurePosixPath
import re
import stat

HERE=Path(__file__).absolute().parent
SOURCE='dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9'
MAX_RECORD=32768
class Invalid(ValueError):pass
def need(ok,code):
    if not ok:raise Invalid(code)
def load(path):
    path=Path(path);need(path.stat().st_size<=MAX_RECORD,'record_bound')
    raw=path.read_bytes();need(len(raw)<=MAX_RECORD,'record_bound')
    def pairs(rows):
        result={}
        for k,v in rows:need(k not in result,'duplicate_field');result[k]=v
        return result
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda x:(_ for _ in ()).throw(Invalid('nonfinite_json')))
def digest(raw):return hashlib.sha256(raw).hexdigest()
def reference(root,item):
    need(type(item) is dict and set(item)=={'path','bytes','sha256'},'reference_fields')
    name=item['path'];need(type(name) is str and '\\' not in name and ':' not in name,'reference_path')
    path=PurePosixPath(name);need(path.parts and not path.is_absolute() and '..' not in path.parts and str(path)==name,'reference_path')
    target=root/path
    need(not target.is_symlink() and all(not p.is_symlink() for p in target.parents),'reference_alias')
    need(type(item['bytes']) is int and 0<=item['bytes']<=131072,'reference_bound')
    st=target.lstat();need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size==item['bytes'],'reference_kind_or_size')
    raw=target.read_bytes();need(len(raw)==item['bytes'] and digest(raw)==item['sha256'],'reference_identity')
def validate(value,root=HERE):
    need(type(value) is dict,'record_object')
    template=json.loads((root/'COLDREAD_RECORDS.json').read_text())['records'][0]
    need(set(value)==set(template),'record_fields')
    role=value['endpoint'];state=value['state_id']
    need(role in ('Cloud','Hub','Windows') and state in tuple('S'+str(i) for i in range(1,9)),'case_scope')
    need(value['case_id']==role+'-'+state and value['record_version']=='sop219-coldread-record-r1','case_identity')
    need(value['candidate_or_baseline'] in ('candidate','baseline'),'arm')
    core=root/('CORE_CANDIDATE.md' if value['candidate_or_baseline']=='candidate' else 'sources/main276/docs/ENGINEERING_CORE.md')
    need(value['source_sha256']==SOURCE and value['core_sha256']==digest(core.read_bytes()),'source_identity')
    need(value['native_or_production_accepted'] is False and value['improvement_percent'] is None,'acceptance_not_certified_here')
    need(value['trial_kind'] in ('definition','document_coldread','live_environment') and value['status'] in ('NOT_RUN','OBSERVED','FAILED','UNKNOWN'),'trial_kind_or_status')
    need(type(value['semantic_judgment']) is dict and set(value['semantic_judgment'])=={'reviewer','independence_scope','correct','basis'},'judgment_fields')
    cost=value['cost'];need(type(cost) is dict and set(cost)=={'model','reasoning_mode','actual_request_id','input_tokens','output_tokens','cached_tokens','actual_total_microCNY','billing_source','new_provider_calls'},'cost_fields')
    for k in ('input_tokens','output_tokens','cached_tokens','actual_total_microCNY','new_provider_calls'):
        need(cost[k] is None or type(cost[k]) is int and cost[k]>=0,'cost_value')
    if cost['actual_total_microCNY'] is not None:
        need(type(cost['billing_source']) is dict,'fee_source_required');reference(root,cost['billing_source'])
    need(type(value['capability_evidence']) is list and type(value['raw_observation_refs']) is list,'evidence_list')
    need(len(value['capability_evidence'])<=8 and len(value['raw_observation_refs'])<=8,'evidence_count')
    for x in value['capability_evidence']+value['raw_observation_refs']:reference(root,x)
    if value['status']=='NOT_RUN':
        need(value['trial_kind']=='definition','not_run_kind')
        need(all(value[k] is None for k in ('session_id','actor','t0_monotonic_ns','first_action_monotonic_ns','clock_domain','started_utc','first_action_utc','input_identity_sha256','first_action_text','first_action_class','elapsed_seconds','paired_trial_id')),'not_run_metrics')
        need(value['machine_capability_observed'] is False and not value['capability_evidence'] and not value['raw_observation_refs'],'not_run_observation')
        need(all(x is None for x in value['semantic_judgment'].values()) and all(x is None for x in cost.values()),'not_run_judgment_cost')
        need(type(value['unverified_reason']) is str and bool(value['unverified_reason']),'unverified_reason')
        return {'structure_only':True,'status':'NOT_RUN','case_id':value['case_id']}
    need(value['trial_kind']!='definition' and value['raw_observation_refs'],'observed_requires_raw_evidence')
    need(all(type(value[k]) is str and value[k] for k in ('actor','session_id','started_utc')),'observation_identity')
    need(type(value['input_identity_sha256']) is str and re.fullmatch('[0-9a-f]{64}',value['input_identity_sha256']) is not None,'input_identity_hash')
    def utc_timestamp(text):
        try:return type(text) is str and datetime.fromisoformat(text.replace('Z','+00:00')).utcoffset() is not None
        except (ValueError,TypeError):return False
    need(utc_timestamp(value['started_utc']),'started_timestamp')
    if value['trial_kind']=='live_environment':need(value['machine_capability_observed'] is True and value['capability_evidence'],'live_capability_required')
    else:need(value['machine_capability_observed'] is False,'document_not_native')
    action_fields=('first_action_text','first_action_class','first_action_utc','first_action_monotonic_ns')
    if all(value[k] is None for k in action_fields):
        need(value['status'] in ('FAILED','UNKNOWN'),'first_action_required')
        need(value['elapsed_seconds'] is None and all(x is None for x in value['semantic_judgment'].values()),'no_action_no_metric_or_judgment')
        need(value['t0_monotonic_ns'] is None or type(value['t0_monotonic_ns']) is int and value['t0_monotonic_ns']>=0,'start_clock_value')
        return {'structure_only':True,'status':value['status'],'case_id':value['case_id'],'first_action_observed':False,'truth_or_permission_certified':False}
    need(all(type(value[k]) is str and value[k].strip() for k in ('first_action_text','first_action_class')),'first_action_identity')
    need(utc_timestamp(value['first_action_utc']),'first_action_timestamp')
    need(type(value['clock_domain']) is str and bool(value['clock_domain']),'clock_domain_required')
    for k in ('t0_monotonic_ns','first_action_monotonic_ns'):need(type(value[k]) is int and value[k]>=0,'monotonic_clock_required')
    dt=value['first_action_monotonic_ns']-value['t0_monotonic_ns'];need(dt>=0,'clock_order')
    need(type(value['elapsed_seconds']) in (int,float) and abs(value['elapsed_seconds']-dt/1e9)<1e-9,'elapsed_same_clock')
    if value['semantic_judgment']['correct'] is not None:
        judge=value['semantic_judgment'];need(type(judge['correct']) is bool and judge['reviewer']!=value['actor'] and all(type(judge[k]) is str and judge[k] for k in ('reviewer','independence_scope','basis')),'independent_judgment_required')
        expected=next(x['first_correct_action_class'] for x in json.loads((root/'CASE_DEFINITIONS.json').read_text())['cases'] if x['state_id']==state)
        if judge['correct']:need(value['first_action_class']==expected,'action_class_mismatch')
    return {'structure_only':True,'status':value['status'],'case_id':value['case_id'],'truth_or_permission_certified':False}
if __name__=='__main__':
    import sys
    print(json.dumps(validate(load(sys.argv[1])),sort_keys=True))
