"""Freeze exact repair evidence and deliver to the existing native Acceptor."""
import json
from pathlib import Path
import sys
N=Path(__file__).resolve().parent
sys.path.insert(0,str(N.parent.parent))
from context import run,save,stage_files,REMOTE,SSH
if '-C' not in SSH:SSH.insert(1,'-C')
review=N/'independent-r55-review/candidate-review-r8'
paths=[review/'REPORT.md',review/'run_successor_review.py',review/'before-hashes.json']
paths+=list((review/'successor-runs').glob('*/results.json'))
paths += [N/'reload-failure-diagnostic.json',N/'freeze_closeout.py']
stage_files(paths)
v=run('BASE='+repr(REMOTE+'/r48-continuation/r55-successor-closure')+'\n'+r"""
import datetime,hashlib,json,os,subprocess,sys
from pathlib import Path
import yaml
R=Path('/opt/quant-fabric');B=Path(BASE);T=B/'frozen-r9';D=B/'hermes-independent-r9'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,encoded
sha=lambda b:hashlib.sha256(b).hexdigest()
def ref(p):return {'path':str(p),'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size}
assert not T.exists() and not D.exists(),'reconcile_existing_delivery'
receipt=json.loads((B/'build-r9/deployment/receipt.json').read_bytes())
runtime=[]
for name,pin in receipt['after'].items():
 p=R/'10_scripts'/name;assert sha(p.read_bytes())==pin;runtime.append(ref(p))
prior=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/r48-continuation/abstention-authority-frozen/delivery-manifest.json'
old=json.loads(prior.read_bytes())
files=[]
for directory in ('build-r9','build-r6/deployment','activation','material-v1','governance-receipt','independent-r55-review/candidate-review-r8'):
 for p in (B/directory).rglob('*'):
  if p.is_file() and p.suffix in ('.py','.md','.json') and p.name!='runner.py':files.append(ref(p))
for name in ('scope.json','shared-sop.md','navigation.md','reload-failure-diagnostic.json'):
 p=B/name
 if p.exists():files.append(ref(p))
manifest={k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')}
manifest.update(manifest_id='QF-C01-R55-SUCCESSOR-CLOSURE-20260921-R9',created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
 builder='OpenAI Codex',registry_role='CURRENT_FROZEN_DELIVERY',immutable_delivery_manifest=True,
 status='DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',independent_acceptance=False,whole_mission_complete=False,
 scope=['Exact own-request canonical custody independent of unrelated floor','Source-bound full bar material and prompt transport preflight',
 'Canonical failure disposition and parent context binding','Raw cashflow correction without historical overwrite','Existing bounded allocation and observer continuation'],
 excluded=['Profitability','New independent economic result without actual execution','Future natural cycles','Whole Mission acceptance'],
 files=files,deployed_runtime=runtime,predecessor=ref(prior),
 rollback={'original_preimage':str(B/'build-r6/deployment/preimage'),'actual_recovery_receipt':str(B/'build-r8/deployment/service-transition.json'),
 'preserve':'Never rewind canonical, consumed allocation, claims or old evidence; pause new admissions before code restore'},
 limitations=['Independent review is scoped; Hermes must produce its own verdict and signed Registry consumption.',
 'Raw instr prefilter is bounded to canonical ASCII task serialization; arbitrary escaped historical encodings not audited.',
 'Operational receipt semantic policy digest is not its file SHA; different scopes are not mutation.'])
frozen(T/'delivery-manifest.json',encoded(manifest))
identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((T/'delivery-manifest.json').read_bytes()),'active_root_sha256':manifest['active_root_sha256']}
identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
identity['manifest_path']=str(T/'delivery-manifest.json');frozen(T/'identity.json',encoded(identity))
prompt='''Same existing Mission / C01 / R55. You are a fresh uninvolved Hermes independent Acceptor and existing operations owner. Do not implement production, edit criteria, expand allocations, refund fees or call research models. Native current permissions apply, no bypass. Reuse valid old evidence after exact identity checks. Independently inspect this immutable target and current deployment, the original R55 findings/spec (9d7cf039...), actual child06 disposition, old successor001 canonical commits4652-4656 versus floor4660, and actual source/material/remaining budget. The implementation preserves old failed/abstained results and fees. Check affected behavior, failure rejection, replay, and actual receipt path. Builder26 tests and independent R8 12 tests are scoped evidence, not final acceptance. R6 independent earlier49 checks passed; do not relabel old runs R9. R9 production code equals tested R8, service probe timing changed after false-negative startup timeout and real recovery. Check recovery proof and API/worker state. If the material request is in flight, observe without duplicate enqueue or economic retry. Distinguish operational continuation, claimed/returned model work, economic result and signed acceptance. Scope any verdict accordingly. Write your own verdict.json even if PARTIAL, with evidence references and next real consumer. Use unchanged hub_canonical_accept.py only for a qualifying exact scoped delivery, then read signed artifact and registry consumption. Do not self-certify your R55 implementation without the separate uninvolved review proofs. Do not claim full Mission or profitability. After allocation exhaustion, existing governance consumers must reconcile, no new unbounded budget. Preserve original evidence. Publish the scoped status through the existing knowledge publisher if legitimately available; record Google and Mac readbacks separately. No new scheduler. Stop at real permission boundary and retain exact completed facts. Finish with verdict/receipt rather than only prose.
'''+json.dumps(identity)+'\nOutput directory: '+str(D)+'\n'
frozen(D/'request.md',prompt.encode())
cfg=yaml.safe_load((R/'09_configs/hermes/config.yaml').read_text());assert cfg['approvals']['single_query_mode']=='approve'
runner='''import datetime,json,os,subprocess
from pathlib import Path
D=Path(__file__).resolve().parent;H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
env=dict(os.environ)
for key in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):env.pop(key,None)
env['HERMES_HOME']='/opt/quant-fabric/09_configs/hermes'
cmd=['timeout','--kill-after=15s','240s','nice','-n','15',str(H/'venv/bin/hermes'),'chat','-Q','--provider','deepseek','--model','deepseek-flash','--reasoning','max','--toolsets','terminal,file','--max-turns','20','--run-budget','210','--query-file',str(D/'request.md')]
with (D/'native-output.private.log').open('xb') as f:
 p=subprocess.Popen(cmd,cwd=H,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
 (D/'process.json').write_text(json.dumps({'pid':p.pid,'command':cmd,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'approval_override':False}))
 rc=p.wait()
(D/'exit.json').write_text(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':rc,'exit_is_not_acceptance':True}))
'''
frozen(D/'runner.py',runner.encode())
H=(R/'06_services/hermes/hermes-agent').resolve()
with (D/'launcher.log').open('xb') as f:
 p=subprocess.Popen([str(H/'venv/bin/python'),str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'identity':identity,'review_pid':p.pid,'receiver':str(D),'native_approval_override':False,'scope':'INDEPENDENT_REVIEW_PENDING','runtime':runtime}))
""",60)
save('r48-continuation/r55-successor-closure/frozen-r9-receipt.json',v)
print(json.dumps(v))
