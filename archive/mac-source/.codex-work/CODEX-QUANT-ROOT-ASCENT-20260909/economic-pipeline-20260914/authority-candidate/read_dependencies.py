"""Read exact existing governance consumers and public program references."""
from read_authority import c, save
import json
from pathlib import Path

CODE=r'''
import ast,datetime,hashlib,json,re
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'programs':[],'snippets':[]}
names=['research_program_recovery.py','strategy_compatibility.py','development_economic_interpretation.py','paired_program_runtime.py','safe_task_ingestion.py']
for name in names:
 p=R/'10_scripts'/name;assert p.stat().st_size<500000;raw=p.read_bytes()
 out['files'].append({'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()})
 out.setdefault('imports',{})[name]=[ast.unparse(n) for n in ast.parse(raw).body if isinstance(n,(ast.Import,ast.ImportFrom))]
p=R/'06_services/cloud-hub-api/main.py';raw=p.read_bytes();lines=raw.decode().splitlines();hits=[]
for i,l in enumerate(lines):
 if any(s in l for s in ['validate_registered_task','admission_guard','research_programs_v1','program_admission','paired_pending_claim']):
  hits.append({'line':i+1,'context':'\n'.join(lines[max(0,i-8):i+16])})
out['snippets'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'matches':hits})
reg=json.loads((R/'09_configs/research_programs_v1.json').read_bytes())
for ref in reg['programs']:
 p=R/ref['path'];assert p.stat().st_size<65536;raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==ref['sha256'];program=json.loads(raw)
 out['programs'].append({'path':str(p),'sha256':ref['sha256'],'enabled':ref['enabled'],'program':program})
out['governance_sources']=[]
for rec in out['programs']:
 if not rec['enabled']:continue
 program=rec['program'];refs=[]
 owner=program.get('owner_allocation')
 if owner:refs.append({'path':owner['source'],'sha256':owner['sha256']})
 refs.extend((program.get('paired_governance') or {}).values())
 for ref in refs:
  p=Path(ref['path']);p=p if p.is_absolute() else R/p
  assert p.is_relative_to(R/'04_reports') or p.is_relative_to(R/'11_packages/research_programs')
  assert not p.is_symlink() and p.stat().st_size<20000
  raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==ref['sha256'];out['governance_sources'].append({'path':str(p),'sha256':ref['sha256'],'bytes':len(raw),'text':raw.decode()})
out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();print(json.dumps(out))
'''
if __name__=='__main__':
    out=c.run(CODE,45)
    save('dependencies.raw.json',(json.dumps(out,ensure_ascii=False,indent=2)+'\n').encode())
    for row in out['files']:save('source/'+Path(row['path']).name,row['text'].encode())
    print(json.dumps({'at':out['ended_at'],'imports':out['imports'],'programs':[{'id':p['program']['program_id'],'budget':p['program']['budget'],'active':p['enabled'],'trial_count':len(p['program']['trials'])} for p in out['programs']],'snippets':out['snippets']}))
