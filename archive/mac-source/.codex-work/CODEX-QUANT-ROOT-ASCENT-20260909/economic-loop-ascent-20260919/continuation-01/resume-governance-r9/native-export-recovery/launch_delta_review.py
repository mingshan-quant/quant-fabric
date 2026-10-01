import hashlib,json,sys
from pathlib import Path
X=Path(__file__).resolve().parent;C=X.parents[1];sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE,PY
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
F=X/'frozen';J=X/'independent-review-final-prep';RX=REMOTE+'/resume-governance-r9/native-export-recovery'
i=json.loads((F/'identity.json').read_bytes());m=json.loads((F/'delivery-manifest.json').read_bytes())
b={'manifest':{'path':i['manifest_path'],'sha256':i['manifest_sha256']},'identity':{'path':RX+'/frozen/identity.json','sha256':sha(F/'identity.json')},'delivery_identity':i['delivery_identity'],'deployment_receipt':{'path':RX+'/consumer-deployment.json','sha256':sha(X/'consumer-deployment.json')},'modules':[{k:r[k] for k in ('path','sha256')} for r in m['deployed_runtime']],'worker':{'version':'1.1.23.132','source_hash':'c3090357025785e0561eb9b7f0ef1ab9fd01dcf41bb096af7ec0a2537edf2dfa','package_hash':'adf9a5979fca2bfbdbf5d7a918e42410b8567ce0ff785d916433cd31c427cfbc','manifest_identity_hash':'9fa93261c903b3926f38796001f039d6ef2294db853974e4840c2e75c4d08dde','manifest':{'path':RX+'/package132/stage-v132/local-worker-client_windows_v1_v132_manifest.json','sha256':'d3992b4b0b5ed7ca668c1a7cc5f7de61aa6d748816766b77d9c82b4ac436808e'},'package':{'path':RX+'/package132/stage-v132/local-worker-client_windows_v1_v132.zip','sha256':'adf9a5979fca2bfbdbf5d7a918e42410b8567ce0ff785d916433cd31c427cfbc'}},'review_output_dir':RX+'/independent-review','owner_deadline_utc':'2026-09-20T06:54:00Z'}
save('resume-governance-r9/native-export-recovery/independent-review-final-prep/bindings.json',b)
stage_files([J/'bindings.json',J/'run_review.py',J/'REVIEW_REQUEST.template.md',X.parent/'version-binding-correction/finalization-readback.json'])
v=run('BASE='+repr(RX)+'\nPY='+repr(PY)+'\n'+r'''
import json,subprocess
from pathlib import Path
X=Path(BASE);J=X/'independent-review-final-prep'
probe=subprocess.run([PY,str(J/'run_review.py'),'--bindings',str(J/'bindings.json')],capture_output=True,text=True)
if probe.returncode:raise ValueError(probe.stderr)
if (X/'independent-review').exists():raise ValueError('review_exists_reconcile')
log=(J/'launcher.log').open('xb')
p=subprocess.Popen([PY,str(J/'run_review.py'),'--bindings',str(J/'bindings.json'),'--launch'],stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'pid':p.pid,'native_independent_review_requested':True,'accepted':False}))
''',35)
save('resume-governance-r9/native-export-recovery/review-launch.json',v);print(json.dumps(v))
