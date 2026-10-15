"""Mechanical checks on this fixed small candidate only; no cold-read task."""
import hashlib
import json
from pathlib import Path
import re
from validate_record import validate
HERE=Path(__file__).absolute().parent
def digest(raw):return hashlib.sha256(raw).hexdigest()
def run():
    checks=[]
    def check(name,value):
        assert value,name
        checks.append(name)
    sop=(HERE/'sources/SOP2.19.actual.md').read_bytes();core=(HERE/'CORE_CANDIDATE.md').read_bytes()
    check('actual_SOP_exact52295B',len(sop)==52295 and digest(sop)=='dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9')
    lines=core.decode().splitlines();check('core_UTF8_bytes_le8192',len(core)<=8192)
    check('core_nonblank_physical_lines_le40',len([x for x in lines if x.strip()])<=40)
    check('no_hidden_line_splitting',b'\r' not in core and b'\t' not in core and '\u2028' not in core.decode())
    source_lines=sop.decode().splitlines(True);mapping=json.loads((HERE/'SOURCE_MAP.json').read_text())
    check('every_core_line_mapped',set(x['core_line'] for x in mapping['mappings'])==set(range(1,len(lines)+1)))
    check('mapped_core_identity',mapping['core']['sha256']==digest(core))
    for row in mapping['mappings']:
        check('line_identity_'+str(row['core_line']),digest(lines[row['core_line']-1].encode())==row['core_text_sha256'])
        for r in row['source_ranges']:
            assert 1<=r['start']<=r['end']<=len(source_lines)
            assert digest(''.join(source_lines[r['start']-1:r['end']]).encode())==r['sha256']
    check('all_source_ranges_exact',True)
    for text in (core.decode(),(HERE/'README.md').read_text()):
        for ref in re.findall(r'\[[^\]]+\]\(([^)]+)\)',text):
            if ref.startswith('https://'):continue
            f=HERE/ref.split('#')[0];assert f.is_file(),ref
    check('candidate_relative_links_exist',True)
    reuse=json.loads((HERE/'REUSE_AND_GAPS.json').read_text())
    for row in reuse['main_sources']:
        raw=(HERE/row['path']).read_bytes();assert len(raw)==row['bytes'] and digest(raw)==row['sha256']
        assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()==row['git_blob_sha1']
    check('main_preimages_exact_pinned_bytes',True)
    defs=json.loads((HERE/'CASE_DEFINITIONS.json').read_text())['cases']
    check('eight_unique_states',len(defs)==8 and {x['state_id'] for x in defs}=={'S'+str(i) for i in range(1,9)})
    check('goal_G1G2O1_covered',all(any(g.startswith(prefix+'.') for s in defs for g in s['goal_addresses']) for prefix in ('G1','G2','O1')))
    for row in defs:
        assert set(row['per_endpoint'])=={'Cloud','Hub','Windows'} and row['appropriate_action'] and row['counterexample']
        for r in row['source_ranges']:assert 1<=r['start']<=r['end']<=len(source_lines)
    check('eight_actions_counterexamples_three_endpoints',True)
    register=json.loads((HERE/'COLDREAD_RECORDS.json').read_text());records=register['records']
    check('unique3x8_definitions',len(records)==24 and {x['case_id'] for x in records}=={r+'-S'+str(i) for r in ('Cloud','Hub','Windows') for i in range(1,9)})
    for r in records:validate(r,HERE)
    check('definitions_are_NOT_RUN_no_score_or_cost',all(x['status']=='NOT_RUN' for x in records) and register['completed_coldread_cases']==0)
    check('Hub_Windows16_environment_unverified',sum(x['endpoint']!='Cloud' and not x['machine_capability_observed'] for x in records)==16)
    comparison=json.loads((HERE/'COMPARISON_PLAN.json').read_text())
    check('comparison_unexecuted_no_improvement_claim',comparison['status']=='NOT_RUN_NO_PERFORMANCE_CLAIM' and comparison['missing_actual_inputs'])
    result={'schema':'sop219_candidate_mechanical_checks','checks':checks,'check_count':len(checks),'core_bytes':len(core),'core_logical_lines':len(lines),'coldread_trials_executed':0,'Hub_Windows_environment_trials_executed':0,'SOP_changed':False,'production_or_Provider_actions':0}
    return result
if __name__=='__main__':print(json.dumps(run(),ensure_ascii=False,sort_keys=True))
