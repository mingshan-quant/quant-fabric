"""Bounded readback of the new scoped review and natural supply consumer."""
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,REMOTE,SSH
SSH.insert(1,'-C')
review=('abstention-authority-independent' if '--authority' in sys.argv else
        'abstention-independent-completion' if '--completion' in sys.argv else 'abstention-independent-review')
value=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nREVIEW='+repr(review)+'\n'+r'''
import datetime,hashlib,json,os,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/REVIEW
sha=lambda b:hashlib.sha256(b).hexdigest()
def read(p):
 raw=p.read_bytes();return {'path':str(p),'sha256':sha(raw),'value':json.loads(raw)}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'review_files':[],'review':{}}
if D.exists():
 for p in sorted(D.iterdir()):
  if not p.is_file():continue
  raw=p.read_bytes();out['review_files'].append({'name':p.name,'sha256':sha(raw),'bytes':len(raw)})
  if p.suffix=='.json' and len(raw)<500000:
   try:out['review'][p.name]=json.loads(raw)
   except json.JSONDecodeError:out['review'][p.name]='INCOMPLETE_JSON_NOT_VERDICT'
out['supply']=read(R/'14_ledgers/research_development_supply_state.json')
out['program']=read(R/'14_ledgers/research_program_state.json')
Q=R/'11_packages/research_supply/economic-loop-c01-governed-r10-child-05/requests/001'
out['old_decision']=read(Q/'decision.json')
if (Q/'planning-abstention-disposition.json').exists():out['disposition']=read(Q/'planning-abstention-disposition.json')
out['reserved_requests']=[str(p.relative_to(R)) for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/requests/*/request.json'))]
identity=B/('abstention-authority-frozen/identity.json' if REVIEW=='abstention-authority-independent' else 'abstention-frozen/identity.json')
if identity.exists():
 out['identity']=read(identity)
 did=out['identity']['value']['delivery_identity']
 reg=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
 out['registry']=[row for row in reg['deliveries'] if did in json.dumps(row)]
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','current_task','worker_generation')}
print(json.dumps(out))
''',60)
stamp=value['at'].replace('-','').replace(':','').split('.')[0]
p=save('r48-continuation/observations/abstention-'+stamp+'.json',value)
print(json.dumps({'path':str(p),'at':value['at'],'review_files':value['review_files'],
 'review':value['review'],'supply':value['supply']['value'],'registry':value.get('registry'),
 'reserved_requests':len(value['reserved_requests']),'old_decision_sha256':value['old_decision']['sha256'],'worker':value['worker']}))
