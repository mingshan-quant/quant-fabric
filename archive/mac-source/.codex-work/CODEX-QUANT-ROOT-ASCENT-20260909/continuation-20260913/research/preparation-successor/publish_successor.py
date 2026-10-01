"""Append-only successor publication and exact readback, confined to report directory."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent))
from run_challenge import SSH,PY,VERIFY


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


parent_manifest=json.loads((B.parent/'branch-manifest.json').read_bytes())
prior=parent_manifest['published_report_files']+parent_manifest['local_only_candidates']
assert all(sha(B.parent/r['path'])==r['sha256'] for r in prior)
predecessor={'checked_files':len(prior),'all_unchanged':True,'branch_manifest_sha256':sha(B.parent/'branch-manifest.json'),
             'pre_fetch_ENTRY_sha256':sha(B/'ENTRY.json')}
with (B/'predecessor-preservation.json').open('x') as f:json.dump(predecessor,f,indent=2)
files=[]
for p in sorted(B.rglob('*')):
    if not p.is_file() or p.name in ('successor-manifest.json','hub-readback.json'):continue
    assert not p.is_symlink()
    files.append({'path':str(p.relative_to(B)),'sha256':sha(p),'bytes':p.stat().st_size})
manifest={'schema':'research_preparation_successor_manifest_v1','entry':{'path':'PREPARED-INPUT.json','sha256':sha(B/'PREPARED-INPUT.json')},
          'formal_acceptance':False,'files':files}
with (B/'successor-manifest.json').open('x') as f:json.dump(manifest,f,indent=2)
uploads=files+[{'path':'successor-manifest.json','sha256':sha(B/'successor-manifest.json')}]
payload=[dict(r,data=base64.b64encode((B/r['path']).read_bytes()).decode()) for r in uploads]
remote='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260913/research/preparation-successor'
code=VERIFY+'\nUPLOADS='+repr(payload)+'\nPRIOR='+repr(parent_manifest['published_report_files'])+'\nDEST='+repr(remote)+r'''
import base64,datetime,hashlib,json,pathlib
D=pathlib.Path(DEST)
assert D.parent.name=='research' and D.name=='preparation-successor'
assert not D.is_symlink()
D.mkdir(exist_ok=True)
old=[]
for item in PRIOR:
 p=D.parent/item['path']
 assert hashlib.sha256(p.read_bytes()).hexdigest()==item['sha256'],'old_hub_branch_changed:'+item['path']
 old.append(item['path'])
verified=[]
for item in UPLOADS:
 p=D/item['path'];p.resolve().relative_to(D.resolve());assert not p.is_symlink()
 data=base64.b64decode(item['data']);assert hashlib.sha256(data).hexdigest()==item['sha256']
 p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():assert p.read_bytes()==data,'existing_successor_conflict:'+str(p)
 else:
  with p.open('xb') as f:f.write(data)
 assert hashlib.sha256(p.read_bytes()).hexdigest()==item['sha256']
 verified.append({'path':item['path'],'sha256':item['sha256'],'bytes':len(data)})
report={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'target':{'instance_id':'i-j6c5p1lit9c8w4oq4wlr','region':'cn-hongkong','ip':'47.239.19.85'},'destination':str(D),'verified_files':verified,'file_count':len(verified),'old_hub_branch_files_unchanged':len(old),'shared_index_or_drive_writes':False}
raw=(json.dumps(report,indent=2,sort_keys=True)+'\n').encode()
with (D/'hub-readback.json').open('xb') as f:f.write(raw)
print(raw.decode(),end='')
'''
r=subprocess.run(SSH+[PY+' -B -'],input=code,text=True,capture_output=True,timeout=65)
if r.returncode:print(r.stderr);r.check_returncode()
report=json.loads(r.stdout)
with (B/'hub-readback.json').open('x') as f:f.write(json.dumps(report,indent=2,sort_keys=True)+'\n')
print(json.dumps({'at':report['at'],'file_count':report['file_count'],'old_hub_branch_files_unchanged':report['old_hub_branch_files_unchanged'],
                  'entry_sha256':sha(B/'PREPARED-INPUT.json'),'manifest_sha256':sha(B/'successor-manifest.json'),
                  'hub_readback_sha256':sha(B/'hub-readback.json')},indent=2))
