import ast
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
D=HERE.parents[1]
OWNER=D/'research/transport108-investigation'
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
report=json.loads((HERE/'REPLAY.json').read_text())
for name,expected in report['pins'].items():
    assert sha(OWNER/name)==expected, 'OWNER_CHANGED:'+name
base=ast.parse((D/'worker-v106/runtime-investigation/route/base/hub_main.py').read_bytes())
candidate=ast.parse((OWNER/'candidate_main.py').read_bytes())
def functions(tree):
    return {n.name:ast.dump(n,include_attributes=False) for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
old,new=functions(base),functions(candidate)
changed=sorted(n for n in old if new.get(n)!=old[n])
assert changed==['ensure_worker_upgrade_task'],changed
checks={}
for name in ('node_heartbeat','task_claim','claim_task_atomically','renew_worker_task_lease','unhandled_exception_handler','append_jsonl','append_task_generation'):
    assert old[name]==new[name]
    checks[name]='AST_UNCHANGED'
rows=[r for r in report['cases'] if r['source']=='composed_file']
for r in rows:
    if r['scenario']=='post_release':
        assert (r['returned'],r['task_writes'],r['supersedes'],r['generation_events'],r['error'])==('',0,0,1,None)
    if r['scenario']=='deadline': assert r['task_writes']==1 and r['error'] is None
    if r['scenario']=='active_claim': assert r['task_writes']==r['supersedes']==0 and r['returned'].endswith('-active')
    if r['scenario']=='db_error': assert r['task_writes']==1 and r['error'] is None
    if r['scenario'] in {'malformed_index','unrelated_bad_params'}: assert r['error'].startswith('AttributeError:')
    assert r['evidence_writes']==0
summary={'reviewed_main_sha256':report['pins']['candidate_main.py'],'reviewed_helper_sha256':report['pins']['backoff_candidate.py'],
         'owner_files_unchanged_since_replay':True,'composed_matches_owner_sources':report['composed_matches_owner_sources'],
         'changed_existing_functions':changed,'unchanged_api_functions':checks,'independent_probe_cases':len(rows),
         'positive_actual_tasks':['077','078','079','080'],'post_release_077_task_seq':2673,'post_release_080_task_seq':2687,
         'findings':['P2 canonical proof errors silently permit retry','P2 malformed metadata aborts heartbeat producer'],
         'live_HTTP_acceptance':False,'hub_writes':False}
(HERE/'SUMMARY.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
files=[{'path':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(HERE.iterdir()) if p.is_file() and p.name!='FILES_SHA256.json']
(HERE/'FILES_SHA256.json').write_text(json.dumps({'files':files,'hub_writes':False},indent=2,sort_keys=True)+'\n')
print(json.dumps(summary))
print('seal_sha256='+sha(HERE/'FILES_SHA256.json'))
