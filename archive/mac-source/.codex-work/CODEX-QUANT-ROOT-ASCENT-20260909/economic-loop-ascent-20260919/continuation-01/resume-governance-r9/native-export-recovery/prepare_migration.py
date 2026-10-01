import datetime,hashlib,importlib.util,json,sys
from pathlib import Path
X=Path(__file__).resolve().parent;N=X.parent;C=X.parents[1];sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE
spec=importlib.util.spec_from_file_location('migration_prepare',X/'upgrade-policy-analysis/prepare_worker_binding_migration.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
env=N/'delegation-envelope.json';value=json.loads(env.read_bytes());child=N/'preview-child-policy-ee3e008482f6d9bc.json';cd=json.loads(child.read_bytes())
base=N/'fresh/20260920T041628901830Z'/value['base_policy']['path']
manifest=X/'package132/stage-v132/local-worker-client_windows_v1_v132_manifest.json'
child_ref={'path':'11_packages/research_supply/'+cd['policy_id']+'/policy.json','sha256':m.sha(child.read_bytes())}
eref=cd['delegated_allocation']['envelope']
fresh=run('REFS='+repr([eref,value['base_policy'],child_ref])+'\n'+r'''
import hashlib,json
from pathlib import Path
r=Path('/opt/quant-fabric');out=[]
for ref in REFS:
 p=r/ref['path'];actual=hashlib.sha256(p.read_bytes()).hexdigest()
 if actual!=ref['sha256']:raise ValueError('preserved_prefix_changed')
 out.append(dict(ref,actual=actual))
dirs=[str(p.relative_to(r)) for p in (r/'11_packages/research_supply').glob('economic-loop-c01-governed-r9-child-*/policy.json')]
if dirs!=[REFS[-1]['path']]:raise ValueError('reserved_prefix_changed')
print(json.dumps({'refs':out,'reserved_children':dirs}))
''',30)
proposal=m.propose(envelope_raw=env.read_bytes(),envelope_ref=eref,base_raw=base.read_bytes(),prior_children=[(child_ref,child.read_bytes())],target_manifest_raw=manifest.read_bytes(),target_manifest_ref={'path':str((Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01')/manifest.relative_to(C))),'sha256':m.sha(manifest.read_bytes())},last_child_index=1,now=datetime.datetime.now(datetime.timezone.utc))
save('resume-governance-r9/native-export-recovery/migration/request.json',proposal['request'])
save('resume-governance-r9/native-export-recovery/migration/intake.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'fresh_prefix':fresh,'request_sha256':proposal['request_sha256'],'target':proposal['request']['target_worker_identity']})
print(json.dumps({'request_sha256':proposal['request_sha256'],'target':proposal['request']['target_worker_identity']},indent=2))
