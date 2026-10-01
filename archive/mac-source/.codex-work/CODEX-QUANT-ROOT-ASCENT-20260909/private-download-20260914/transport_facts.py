"""Raw failure, exact helpers, scoped service metadata and bounded access timeline."""
import hashlib,json
from context import B,run,save,stage_files
CODE=r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3,subprocess,time
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':{},'files':{}}
for n in ['11_packages/local-worker-client_windows_v1/qf_research_artifact_transport.py',
 '10_scripts/private_paired_artifact.py','09_configs/research_programs_v1.json']:
 p=R/n;raw=p.read_bytes();assert len(raw)<=262144
 out['source'][n]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=4)
c.execute('PRAGMA query_only=ON');deadline=time.monotonic()+8;c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
out['raw_commits']=[{'commit':s,'ledger':p,'record':json.loads(t)} for s,p,t in c.execute(
 'SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq IN (3375,3377) ORDER BY commit_seq,ordinal')]
c.close()
refs=[]
def walk(v):
 if isinstance(v,dict):
  for k,x in v.items():
   if isinstance(x,str) and x.startswith('/opt/quant-fabric/03_evidence/') and x.endswith('.json'):refs.append(x)
   else:walk(x)
 elif isinstance(v,list):
  for x in v:walk(x)
walk(out['raw_commits'])
for name in sorted(set(refs)):
 p=Path(name);assert p.resolve().is_relative_to(R/'03_evidence') and p.stat().st_size<=262144
 raw=p.read_bytes();out['files'][name]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
out['unit_metadata']=subprocess.check_output(['systemctl','show','cloud-hub-api.service','cloud-hub-api-tls.service',
 '-p','Id','-p','ExecStart','-p','WorkingDirectory','-p','FragmentPath','-p','StandardOutput','-p','StandardError',
 '-p','EnvironmentFiles','-p','TasksCurrent','-p','MemoryCurrent','-p','CPUUsageNSec'],text=True)
out['access_window']=subprocess.check_output(['journalctl','-u','cloud-hub-api.service','-u','cloud-hub-api-tls.service',
 '--since','2026-09-14 00:40:00','--until','2026-09-14 00:50:00','--no-pager','-o','short-iso','-n','600'],text=True)
assert len(out['access_window'])<=262144
for p in [R/'15_hub_acceptance/1d7407ffd4377ded5fb2280b9bad2341a4f040b9e9338876b3306d280fb6a555.paired_live_preflight_acceptance.json']:
 raw=p.read_bytes();assert len(raw)<=262144;out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
print(json.dumps(out))
'''
result=run(CODE,90);receipt=save('transport-facts.json',result)
for name,row in result['source'].items():
 p=B/'source'/name;p.parent.mkdir(parents=True,exist_ok=True)
 raw=row['text'].encode();assert hashlib.sha256(raw).hexdigest()==row['sha256']
 if p.exists():assert p.read_bytes()==raw
 else:
  with p.open('xb') as f:f.write(raw)
stage_files([receipt,B/'transport_facts.py'])
print(json.dumps({k:v for k,v in result.items() if k!='source'},ensure_ascii=False))
