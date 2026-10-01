"""Additive read-only closure snapshot; acceptance is read, never authored."""
import json
import sys
from pathlib import Path
W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,stage_files,REMOTE,SSH
SSH.insert(1,'-C')
out=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,hashlib,json,sqlite3,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
def read(p):
 raw=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'value':json.loads(raw)}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'whole_mission_complete':False,'builder_self_acceptance':False}
identity=read(B/'abstention-authority-frozen/identity.json');out['identity']=identity
did=identity['value']['delivery_identity']
out['deployment']=read(B/'abstention-authority-deployment/receipt.json')
out['restore']=read(B/'abstention-authority-deployment/restore-verification/receipt.json')
out['hub_regression']=read(B/'abstention-authority-rehearsal/receipt.json')
out['independent_artifacts']={}
for p in (B/'abstention-authority-independent').glob('*.json'):
 if p.stat().st_size<1000000:out['independent_artifacts'][p.name]=read(p)
out['signed_artifacts']=[read(p) for p in (R/'15_hub_acceptance').glob(did+'.*.json')]
registry=read(R/'14_ledgers/canonical_delivery_registry_state.json')
out['registry']={'path':registry['path'],'sha256':registry['sha256'],'deliveries':[x for x in registry['value']['deliveries'] if did in json.dumps(x)]}
out['prior_accepted_verdict']=read(B/'successor-independent-completion/verdict.json')
out['prior_accepted_consumption']=read(B/'successor-independent-completion/registry-consumption-readback.json')
out['native_acceptance_boundary']=read(B/'native-acceptance-boundary-receipt.json')
out['new_scope_independent_acceptance']='NOT_COMPLETE; stopped native session crossed from refused inline execution to file-based probes; those probes are not adopted as qualifying acceptance'
out['limited_operational_prior']=read(B/'abstention-file-governance/decision.json')
out['limited_prior_not_policy']=['No production grant or policy is issued by this file-only receipt.','TRUE_NEW_SOURCE is not an Owner-imposed universal precondition: valid changed research questions on existing data may be development or calibration, not new source independence.','Receipt custody does not prove an automatic source-adjudication consumer.']
out['supply']=read(R/'14_ledgers/research_development_supply_state.json')
out['program']=read(R/'14_ledgers/research_program_state.json')
out['parent_envelope']=read(B/'parent-allocation/envelope.json')
out['root_pointer_sha256']=hashlib.sha256((R/'00_root_seed/current_root_package.json').read_bytes()).hexdigest()
manifest=read(B/'abstention-authority-frozen/delivery-manifest.json')
out['runtime_pins']=[{'path':x['path'],'expected':x['sha256'],'actual':hashlib.sha256(Path(x['path']).read_bytes()).hexdigest()} for x in manifest['value']['deployed_runtime']]
out['all_runtime_pins_match']=all(x['expected']==x['actual'] for x in out['runtime_pins'])
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','current_task','worker_generation')}
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','NRestarts'],text=True)
out['hermes_runtime_path']=str((R/'06_services/hermes/hermes-agent').resolve())
out['requests']=[{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/requests/*/request.json'))]
out['allocations']=[read(p) for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/allocation.json'))]
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
out['recent_events']=[]
for seq,ledger,raw in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>=4555 AND payload_json LIKE '%economic-loop-c01-governed-r10%' ORDER BY commit_seq,ordinal LIMIT 100"):
 x=json.loads(raw);out['recent_events'].append({'commit':seq,'ledger':ledger,**{k:x.get(k) for k in ('timestamp','task_id','status','result_id','summary','content_sha256')}})
c.close()
Q=R/'11_packages/research_supply/economic-loop-c01-governed-r10-child-05/requests/001'
out['old_decision']=read(Q/'decision.json');out['natural_disposition']=read(Q/'planning-abstention-disposition.json')
out['knowledge_checkpoint']=read(R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/delivery-checkpoint.json')
out['notes']=['This snapshot does not assert whole-Mission or long-run profit completion.','The last capacity sample is a separately timed same-filesystem measurement after publication.','No new economic experiment was created to test this corrective delta.']
print(json.dumps(out))
''',120)
p=save('r48-continuation/r48-delta-closing-readback.json',out)
print(json.dumps(stage_files([p])))
print(json.dumps({'at':out['at'],'registry':out['registry'],'all_runtime_pins_match':out['all_runtime_pins_match'],'worker':out['worker'],'requests':len(out['requests']),'services':out['services'],'supply':out['supply']['value']}))
