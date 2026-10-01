"""Builder readback of independent signed scope and Registry; never signs."""
import json
from context import B,REMOTE,run,save

value=run('BASE='+repr(REMOTE)+'\n'+r'''
import base64,datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);V=B/'independent-review-08'
receipt=json.loads((V/'receipt.json').read_bytes());identity=json.loads((B/'feasibility-frozen/identity.json').read_bytes())
sha=lambda raw:hashlib.sha256(raw).hexdigest()
signed=Path(receipt['signing']['acceptance_path']);raw=signed.read_bytes();record=json.loads(raw)
if sha(raw)!=receipt['signing']['acceptance_sha256_recomputed_on_readback'] or sha(raw)!='8064ff9f9193261e735c766feca2af7573527539d7be7b4102687c975ddbbb16':raise ValueError('signed_record_hash')
if record['delivery_identity']!=identity['delivery_identity'] or record['manifest_sha256']!=identity['manifest_sha256']:raise ValueError('identity_mismatch')
if sha(Path(identity['manifest_path']).read_bytes())!=identity['manifest_sha256']:raise ValueError('manifest_changed')
events=[]
with (R/'14_ledgers/canonical_delivery_registry.jsonl').open() as f:
 for line in f:
  row=json.loads(line)
  if row.get('delivery_identity')==identity['delivery_identity'] and row.get('event_type')=='CANONICAL_ACCEPTED' and row.get('acceptance_evidence_sha256')==sha(raw):events.append(row)
if not events or events[-1]['event_id']!=receipt['registry_consumption_readback']['event_id']:raise ValueError('consumer_missing')
snapshots={}
for key in ('p0','p1','p2'):
 expected=receipt['signed_file_readback'][key+'_snapshot_sha256']
 if sha((V/(key+'.json')).read_bytes())!=expected or record[key+'_snapshot_sha256']!=expected:raise ValueError('snapshot_hash')
 snapshots[key]=expected
custody=[]
for folder in ('tests','evidence'):
 for p in (V/folder).glob('*'):
  if p.is_file() and p.stat().st_size<2097152:
   data=p.read_bytes();custody.append({'path':str(p.relative_to(V)),'sha256':sha(data),'bytes':len(data),'base64':base64.b64encode(data).decode()})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'classification':'BUILDER_READBACK_OF_NATIVE_INDEPENDENT_ACCEPTANCE',
 'identity':identity,'signed_record':{'path':str(signed),'sha256':sha(raw),'decision':record['decision']},'registry_event':events[-1],
 'snapshots':snapshots,'receipt_path':str(V/'receipt.json'),'receipt_sha256':sha((V/'receipt.json').read_bytes()),
 'native_exit':json.loads((V/'exit.json').read_bytes()),'native_output_sha256':sha((V/'native-output.private.log').read_bytes()),
 'operational_receipt':receipt['operational_receipt'],'not_builder_acceptance':True,'secret_or_key_read':False,'custody':custody}))
''',60)
import base64,hashlib
for row in value['custody']:
    raw=base64.b64decode(row.pop('base64'));p=B/'independent-review-08-custody'/row['path'];p.parent.mkdir(parents=True,exist_ok=True)
    if hashlib.sha256(raw).hexdigest()!=row['sha256']:raise ValueError('transport_hash')
    if p.exists():
        if p.read_bytes()!=raw:raise ValueError('immutable_custody')
    else:
        with p.open('xb') as f:f.write(raw)
save('r8-acceptance-consumed-readback.json',value)
print(json.dumps({k:value[k] for k in ('at','signed_record','receipt_sha256','native_exit','operational_receipt')},indent=2))
