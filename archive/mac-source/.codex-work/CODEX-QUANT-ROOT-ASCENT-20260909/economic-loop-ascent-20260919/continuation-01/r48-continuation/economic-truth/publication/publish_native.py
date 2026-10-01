"""Invoke only existing local projection and native Drive publishers."""
import json
import sys
from pathlib import Path
from prepare import HERE,C,io
sys.path.insert(0,str(C));import context
context.SSH.insert(1,'-C')
code=r'''
import datetime,hashlib,json,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';K=R/'04_reports/knowledge_publication_20260916'
B=D/'economic-loop-ascent-20260919/continuation-01/r48-continuation/economic-truth/publication'
sys.path.insert(0,str(R/'10_scripts'))
from qf_knowledge_publication.contract import load_projection
manifest,docs=load_projection(K/'qf-publication-manifest-20260915.json')
assert manifest['revision']==27
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'invocations':[]}
commands=[['-m','qf_knowledge_publication.publisher','--manifest',str(K/'qf-publication-manifest-20260915.json'),'--state-dir',str(K),'--apply'],[str(R/'10_scripts/observer_knowledge_projection.py'),'--apply'],['-m','qf_knowledge_publication.publisher','--manifest',str(D/'knowledge/publication.json'),'--state-dir',str(D/'knowledge/native-publication'),'--apply']]
for command in commands:
 started=datetime.datetime.now(datetime.timezone.utc).isoformat()
 try:
  p=subprocess.run([sys.executable,'-B']+command,cwd=R/'10_scripts',capture_output=True,text=True,timeout=100)
  try:result=json.loads(p.stdout)
  except ValueError:result={'status':'UNPARSEABLE_OUTPUT','stdout_sha256':hashlib.sha256(p.stdout.encode()).hexdigest(),'stderr_sha256':hashlib.sha256(p.stderr.encode()).hexdigest()}
  out['invocations'].append({'command':command,'started_at':started,'finished_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':p.returncode,'result':result})
 except subprocess.TimeoutExpired:out['invocations'].append({'command':command,'started_at':started,'status':'NATIVE_TIMEOUT_NO_SUCCESS_CLAIM'})
out['readbacks']={}
for p in [K/'publication-last-verified.json',D/'knowledge/native-publication/publication-last-verified.json',D/'knowledge/latest_handoff.md',D/'knowledge/publication.json']:
 raw=p.read_bytes();out['readbacks'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
raw=(json.dumps(out,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode()
path=B/'native-publication-readback.json'
if path.exists():assert path.read_bytes()==raw,'immutable output already exists'
else:
 with path.open('xb') as f:f.write(raw)
print(json.dumps(out))
'''
o=context.run(code,320)
io.frozen(HERE/'native-publication-readback.json',io.encoded(o))
print(json.dumps({k:v for k,v in o.items() if k!='readbacks'},indent=2))
