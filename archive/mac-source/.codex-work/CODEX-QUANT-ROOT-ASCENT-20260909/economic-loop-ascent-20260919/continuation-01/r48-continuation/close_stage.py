"""Freeze read-only operational receipts; never mutate research or acceptance."""
import base64
import gzip
import hashlib
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,stage_files,REMOTE,SSH
SSH.insert(1,'-C')
observation=W/'observations/successor-20260920T233548Z.json'
raw=observation.read_bytes()
observed_receipt=run('PAYLOAD='+repr(base64.b64encode(gzip.compress(raw,mtime=0)).decode())+'\nDEST='+repr(REMOTE+'/r48-continuation/observations/'+observation.name)+'\nEXPECTED='+repr(hashlib.sha256(raw).hexdigest())+'\n'+r'''
import base64,gzip,hashlib,json
from pathlib import Path
p=Path(DEST);raw=gzip.decompress(base64.b64decode(PAYLOAD));assert hashlib.sha256(raw).hexdigest()==EXPECTED
p.parent.mkdir(parents=True,exist_ok=True)
if p.exists():assert p.read_bytes()==raw
else:
 with p.open('xb') as f:f.write(raw)
print(json.dumps({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':len(raw)}))
''',90)
value=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,hashlib,json,os,sqlite3,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
def file(p):
 raw=p.read_bytes();return {'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'value':json.loads(raw)}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'builder_stage_not_whole_mission_completion':True}
out['independent_verdict']=file(B/'successor-independent-completion/verdict.json')
out['independent_consumption']=file(B/'successor-independent-completion/registry-consumption-readback.json')
out['supply']=file(R/'14_ledgers/research_development_supply_state.json')
out['program']=file(R/'14_ledgers/research_program_state.json')
out['knowledge_checkpoint']=file(D/'knowledge/delivery-checkpoint.json')
out['root_pointer_sha256']=hashlib.sha256((R/'00_root_seed/current_root_package.json').read_bytes()).hexdigest()
pins={'research_development_supply.py':'39225ba7448b54e234a7e7212c1ae1b140344879effac8782463e32635aafcda','research_development_governance.py':'5adc0c81217d8a15ab6891b4de5111f07d5ad275693436a8a8ee4859427f57cd','research_proposal_rejection.py':'cd4c64f977b93e950bc111e9108b16652c51fc792f679be080c545d35d256f77','fresh_behavior_identity.py':'73887b7e8d2a2af30a9cbe19ee195258157ba390ff484824ef88acce2845d787','reporting_dimensions.py':'de43aa84b5e973fd18cf54d8e1ab385e17941d65df9880ef44f2e37ade4f2afe','operating_report.py':'e2fcf77203ab73ad492d6d46dd4b444dd9f8eeef6bf17d85a565f5be56c37cf7'}
out['installed_pins']={k:{'expected':v,'actual':hashlib.sha256((R/'10_scripts'/k).read_bytes()).hexdigest()} for k,v in pins.items()}
out['all_pins_match']=all(v['actual']==v['expected'] for v in out['installed_pins'].values())
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','current_task','worker_generation')}
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','NRestarts'],text=True)
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
out['post_economic_events']=[]
for seq,ledger,raw in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>=4555 AND payload_json LIKE '%economic-loop-c01-governed-r10%' ORDER BY commit_seq,ordinal LIMIT 100"):
 r=json.loads(raw);out['post_economic_events'].append({'commit':seq,'ledger':ledger,**{k:r.get(k) for k in ('timestamp','task_id','status','result_id','summary','content_sha256')}})
c.close()
out['active_children']=[]
for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/allocation.json')):
 out['active_children'].append(file(p))
out['notes']=['post-freeze operational observation, not an additional independent verdict','20 percent goal and long-run profitability remain unclosed','actual final capacity sample is taken after this receipt and publication files exist']
out['final_capacity_reference']={'path':str(B/'final-capacity-sample.json'),'scope':'post-publication same-filesystem readback; the referenced receipt, not this pre-sample pointer, proves final used bytes'}
print(json.dumps(out))
''',90)
receipt=next(W.rglob('FINAL_PUBLICATION_RECEIPT.json'),None)
value['natural_child04_consumption_snapshot']=observed_receipt
if receipt:
    raw=receipt.read_bytes()
    value['publication_receipt']={'path':str(receipt),'sha256':hashlib.sha256(raw).hexdigest(),'value':json.loads(raw)}
else:
    raise RuntimeError('Wait for the existing publisher final receipt before closure')
p=save('r48-continuation/closing-readback.json',value)
print(json.dumps(stage_files([p])))
print(json.dumps({'at':value['at'],'supply':value['supply']['value'],'program':value['program']['value'],'all_pins_match':value['all_pins_match'],'worker':value['worker']}))
