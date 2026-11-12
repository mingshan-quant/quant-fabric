"""One-time Owner adoption reads original forward outbox; no signer or POST."""
from pathlib import Path
import json,subprocess,time
D=['/Users/macmini/.local/bin/docker','--context','colima-quant-fabric']
READ=r'''from pathlib import Path
import json,hashlib,zipfile,sys
from datetime import datetime,timezone
root=Path('/qf/runtime');sys.path.insert(0,str(root));from producer.contract_v1 import canonical_bytes
before=set(json.load(sys.stdin));rows=[];now=datetime.now(timezone.utc)
for p in sorted((root/'outbox').glob('research-01-forward-*.queued')):
 row=json.loads(p.read_bytes());digest=row['manifest_sha256']
 if digest in before:continue
 state=row.get('status');brief={'digest':digest,'status':state,'outbox':str(p),'package_id':row['package_id']}
 if state=='VERIFIED':
  archive=Path(row['zip']);assert archive.is_file()and not archive.is_symlink()and archive.is_relative_to(root/'packages')
  raw=archive.read_bytes();assert hashlib.sha256(raw).hexdigest()==row['archive_sha256']
  with zipfile.ZipFile(archive)as z:
   manifest=json.loads(z.read('manifest.json'));fragment=json.loads(z.read('config_fragment.json'))
   for name,meta in manifest['files'].items():
    data=z.read(name);assert len(data)==meta['bytes']and hashlib.sha256(data).hexdigest()==meta['sha256']
  receipt_raw=(root/row['receipt_ref']).read_bytes();assert hashlib.sha256(receipt_raw).hexdigest()==row['receipt_sha256'];receipt=json.loads(receipt_raw)
  assert receipt==row['receipt']and receipt['manifest_sha256']==digest and receipt['receipt_id']=='package-'+digest and receipt['status']=='VERIFIED'
  assert hashlib.sha256(canonical_bytes({k:v for k,v in manifest.items()if k!='signature'})).hexdigest()==digest
  assert manifest['producer_id']=='research-01'and row['package_id']=='research-01-forward-'+row['checkpoint_id'][:32]
  expiry=datetime.fromisoformat(manifest['expires_at'].replace('Z','+00:00'))
  assert expiry<=datetime.fromisoformat(row['not_after'].replace('Z','+00:00'))
  brief.update(checkpoint_id=row['checkpoint_id'],not_after=row['not_after'],receipt_id=receipt['receipt_id'],receipt_ref=row['receipt_ref'],receipt_sha256=row['receipt_sha256'],
   archive_sha256=row['archive_sha256'],expires_at=manifest['expires_at'],expired=now>=expiry,pairs=fragment['pairs'],
   producer_id=manifest['producer_id'],received_at=row['received_at'])
 rows.append(brief)
print(json.dumps({'at':now.isoformat(),'rows':rows}))
'''

def read_original_forward_rows(container_id,before):
    r=subprocess.run(D+['exec','-i',container_id,'/usr/local/bin/python3.14','-I','-B','-c',READ],input=json.dumps(list(before)).encode(),capture_output=True,timeout=30)
    if r.returncode:raise RuntimeError(r.stderr.decode('utf-8','replace'))
    return json.loads(r.stdout)

def wait_original_unique_receipt(container_id,before,deadline_seconds=180):
    end=time.monotonic()+deadline_seconds
    while True:
        original=read_original_forward_rows(container_id,before)
        valid=[x for x in original['rows']if x['status']=='VERIFIED'and not x['expired']]
        if valid:
            # Existing publisher may finish both pair checkpoints around retrain.
            # Choose latest original signed validity, never re-sign/rewrite a row.
            return max(valid,key=lambda r:(r['expires_at'],r['received_at'],r['digest']))
        if time.monotonic()>=end:raise RuntimeError('ORIGINAL_FORWARD_RECEIPT_NOT_READY_INSPECT:'+json.dumps(original))
        time.sleep(2)
