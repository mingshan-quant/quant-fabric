"""Bounded read-only actual authority dependency capture, no remote file writes."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from context import run, SSH

if '-C' not in SSH:
    SSH.insert(1, '-C')
result = run(r'''
import base64,datetime,hashlib,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
R=Path('/opt/quant-fabric')
sys.path.insert(0,str(R/'10_scripts'))
import research_development_governance as G
import research_development_supply as S
original_bytes=Path.read_bytes
original_text=Path.read_text
files={}
def record(path,raw):
 p=path.resolve()
 if not p.is_relative_to(R):return
 rel=str(p.relative_to(R))
 if rel.startswith('10_scripts/'):return
 allowed=('11_packages/research_supply/','11_packages/research_artifacts/',
          '11_packages/research_programs/','11_packages/local-worker-client_windows_',
          '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/', '09_configs/research_programs_v1.json')
 if not rel.startswith(allowed):raise ValueError('unapproved_fixture_read:'+rel)
 assert len(raw)<=2000000,rel
 value={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
 if rel in files:assert files[rel]==value,'changed_during_read:'+rel
 else:files[rel]=value
 assert len(files)<=320 and sum(x['bytes'] for x in files.values())<=12000000,'fixture_bound'
def read_bytes(self):
 raw=original_bytes(self);record(self,raw);return raw
def read_text(self,*args,**kw):
 value=original_text(self,*args,**kw);record(self,original_bytes(self));return value
Path.read_bytes=read_bytes
Path.read_text=read_text
p=R/'11_packages/research_supply/economic-loop-c01-governed-r10-child-05/policy.json'
policy=json.loads(p.read_bytes())
binding,projection=G.material_context(R,policy)
inherited=G.inherited_feedback(R,policy)
for name in ('request.json','decision.json'):
 (p.parent/'requests/001'/name).read_bytes()
registry=json.loads((R/S.REGISTRY).read_bytes())
desired=G.desired_worker_identity(R)
Path.read_bytes=original_bytes;Path.read_text=original_text
sources={}
for name in ('research_development_supply.py','research_development_governance.py',
 'research_development_material_reopen.py','research_development_supply_contract.py',
 'research_material_projection.py','research_development_feedback.py','research_proposal_guidance.py',
 'research_proposal_rejection.py','research_proposal_abstention.py'):
 raw=(R/'10_scripts'/name).read_bytes()
 sources[name]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'read_only':True,'production_writes':False,'policy_path':str(p.relative_to(R)),
 'policy':policy,'material_binding':binding,'projection':projection,
 'inherited_feedback':inherited,'desired_worker_identity':desired,'registry':registry,
 'files':files,'sources':sources,'total_bytes':sum(x['bytes'] for x in files.values())}))
''', 75)
path = HERE / 'actual-authority-fixture.json'
with path.open('x') as stream:
    json.dump(result, stream, indent=2)
    stream.write('\n')
print(json.dumps({'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                  'files': len(result['files']), 'bytes': result['total_bytes'],
                  'policy_authority': result['policy']['mission_source'],
                  'material_authority': result['material_binding']['authority_reference']}))
