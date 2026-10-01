import datetime,hashlib,json,sys
from pathlib import Path
T=Path(__file__).resolve().parent;C=T.parents[2];sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
RT=REMOTE+'/'+str(T.relative_to(C));parent=json.loads((T.parent/'frozen/delivery-manifest.json').read_bytes())
q=json.loads((T/'qualification.json').read_bytes())
if q['returncode']!=0:raise ValueError('qualification_failed')
files=[T/'preimage/research_material_projection.py',T/'candidate/research_material_projection.py',T/'qualify.py',T/'qualification.json']
m={**{k:parent[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')},'manifest_id':parent['manifest_id']+'-REVIEWED-TRANSPORT','created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,'builder':'OpenAI Codex','independent_acceptance':False,'whole_mission_complete':False,'status':'FROZEN_CANDIDATE_NOT_DEPLOYED','predecessor':json.loads((T.parent/'frozen/identity.json').read_bytes()),'scope':['governed material request transport permits only exact explicit approved Worker131/132 migration; legacy130 unchanged'],'files':[{'path':RT+'/'+str(p.relative_to(T)),'sha256':sha(p),'bytes':p.stat().st_size} for p in files],'deployed_runtime':[],'excluded':['new allocation','economic promotion','whole Mission completion']}
save('resume-governance-r9/native-export-recovery/transport-correction/frozen/delivery-manifest.json',m)
i={'manifest_id':m['manifest_id'],'manifest_sha256':sha(T/'frozen/delivery-manifest.json'),'active_root_sha256':m['active_root_sha256']};i['delivery_identity']=hashlib.sha256(json.dumps(i,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest();i['manifest_path']=RT+'/frozen/delivery-manifest.json'
save('resume-governance-r9/native-export-recovery/transport-correction/frozen/identity.json',i)
prompt=f'''Fresh independent Hermes reviewer, NOT Builder. Single-function transport delta only; prior independently accepted b64df7784586ace89d5443b7e16bb5c9dd229d0a864caeb3d48ed47e4e2f3870 remains valid. Target candidate NOT deployed. Manifest {i['manifest_path']} SHA {i['manifest_sha256']}, identity {i['delivery_identity']}. Read {RT}/qualification.json as Builder claim and {RT}/qualify.py; independently examine diff/current exact child02 policy, migration decision and accepted predecessor. Produce your own small negative tests, actual readonly request reconstruction and preimage restore. Builder observed legitimate approved132 rejected by old hardcoded130 transport. Only build_governed_material_request changed; exact policy/capability/context/admission verifier still authenticates migration. Test unsupported version, absent migration, mismatch tuple, wrong approved ref, unchanged legacy130 and exact approved132. No dispatch, no model research, no budget/refill, no production or frozen-source edit; no secret/key reads or hashes. Use isolated scripts/files through ordinary tools; if native approval denies an effect do not bypass it. All source/code/cost/hypothesis remains unchanged except candidate guard. Check for any adjacent transport refusal genuinely within this request, do not widen to unrelated history. Completion of builder tests alone is not acceptance.
Output only under {RT}/independent-review. You have 240 seconds/20 turns. Reserve last70s/6turns for YOUR p0.json,p1.json,p2.json and decision. If qualified use unchanged public /opt/quant-fabric/10_scripts/hub_canonical_accept.py --manifest {i['manifest_path']} --p0 {RT}/independent-review/p0.json --p1 {RT}/independent-review/p1.json --p2 {RT}/independent-review/p2.json --decision ACCEPTED_WITH_NOTES --notes YOUR_SCOPED_NOTES --validate-only, then same without --validate-only, then /opt/quant-fabric/10_scripts/canonical_delivery_registry.py --refresh. Do not invent flags. Helpers SHA b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d and e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff unchanged. Signing internal helper only, never keys. PARTIAL/REJECT unsigned. Read back exact signed record and registry event, write receipt if time. Candidate acceptance is not deployment, allocation or economics. Do not execute any release installer. No approval override, no oldsessionresume.''' 
save('resume-governance-r9/native-export-recovery/transport-correction/review-request.json',{'prompt':prompt})
stage_files(files+[T/'frozen/delivery-manifest.json',T/'frozen/identity.json',T/'review-request.json'])
v=run('BASE='+repr(RT)+'\n'+r'''
import json,subprocess,datetime
from pathlib import Path
T=Path(BASE);D=T/'independent-review';J=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
if D.exists():raise ValueError('review_exists')
if subprocess.check_output(['git','-C',str(J),'rev-parse','HEAD'],text=True).strip()!='939e45c91d751fadd94dcd1b873ac3cb44846213':raise ValueError('judge_changed')
D.mkdir();(D/'request.md').write_text(json.loads((T/'review-request.json').read_bytes())['prompt'])
runner="""import subprocess,json,os,datetime
from pathlib import Path
D=Path(__file__).resolve().parent
env=dict(os.environ)
for k in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):env.pop(k,None)
env['HERMES_HOME']='/opt/quant-fabric/09_configs/hermes'
cmd=['timeout','--kill-after=20s','260s','nice','-n','15','/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912/venv/bin/hermes','chat','-Q','--provider','deepseek','--model','deepseek-flash','--reasoning','max','--toolsets','terminal,file','--max-turns','20','--run-budget','240','--query-file',str(D/'request.md')]
with (D/'native-output.private.log').open('xb') as f:
 p=subprocess.Popen(cmd,cwd=D,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
 (D/'process.json').write_text(json.dumps({'pid':p.pid,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'approval_override':False}));rc=p.wait()
(D/'exit.json').write_text(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':rc,'exit_is_not_acceptance':True}))
"""
(D/'runner.py').write_text(runner)
with (D/'launcher.log').open('xb') as f:p=subprocess.Popen([str(J/'venv/bin/python'),str(D/'runner.py')],stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'pid':p.pid,'review_requested':True,'accepted':False}))
''',30)
save('resume-governance-r9/native-export-recovery/transport-correction/review-launch.json',v);print(json.dumps({'identity':i,'launch':v}))
