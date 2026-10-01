"""Read back Acceptor artifacts and the existing consumer; never signs."""
import json
from context import B, REMOTE, run, save

value=run('BASE='+repr(REMOTE)+'\n'+r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);review=B/'independent-review-06'
receipt=json.loads((review/'receipt.json').read_bytes())
signed=Path(receipt['signed_record_path']);raw=signed.read_bytes();record=json.loads(raw)
sha=lambda b:hashlib.sha256(b).hexdigest()
if sha(raw)!=receipt['signed_record_sha256']:raise ValueError('signed_record_bytes')
identity=receipt['delivery_identity']
if record['delivery_identity']!=identity or record['manifest_sha256']!=receipt['manifest_sha256']:raise ValueError('signed_identity')
events=[]
with (R/'14_ledgers/canonical_delivery_registry.jsonl').open() as stream:
 for line in stream:
  row=json.loads(line)
  if row.get('delivery_identity')==identity:events.append(row)
accepted=[row for row in events if row.get('event_type')=='CANONICAL_ACCEPTED' and row.get('acceptance_evidence_sha256')==sha(raw)]
if not accepted:raise ValueError('no_matching_consumption')
snapshots={}
for key,meta in receipt['snapshots'].items():
 current=sha(Path(meta['dest']).read_bytes())
 if current!=meta['recorded_sha256'] or current!=sha((review/(key+'.json')).read_bytes()):raise ValueError('snapshot_mismatch')
 snapshots[key]=current
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'classification':'BUILDER_READBACK_OF_INDEPENDENT_SIGNED_DECISION_AND_EXISTING_REGISTRY',
 'delivery_identity':identity,'manifest_sha256':receipt['manifest_sha256'],
 'signed_record':{'path':str(signed),'sha256':sha(raw),'decision':record['decision']},
 'registry_event':accepted[-1],'snapshots':snapshots,
 'not_builder_acceptance':True,'signature_key_read':False,'mutation':False,
 'scope_notes':receipt['notes']}))
''',60)
save('r7-acceptance-consumed-readback.json',value)
print(json.dumps({k:v for k,v in value.items() if k!='registry_event'},indent=2))
