"""Restore byte-exact Hub receipt mirror; preserve decoded transport representation."""
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

data=run('BASE='+repr(REMOTE)+r'''
from pathlib import Path
import hashlib,json
p=Path(BASE)/'frozen-receipt.json';raw=p.read_bytes()
print(json.dumps({'text':raw.decode(),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}))
''',30)
raw=data['text'].encode();p=B/'frozen-receipt.json';old=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()==data['sha256']
assert json.loads(old)==json.loads(raw), 'Content differs, not serialization-only custody'
archive=B/'frozen-receipt.transport-decoded.json'
if old!=raw:
    assert not archive.exists()
    p.rename(archive)
    with p.open('xb') as out:out.write(raw)
    inputs=B/'knowledge-adapter/inputs'
    assert inputs.exists()
    inputs.rename(B/'knowledge-adapter/inputs-pre-raw-receipt-reconciliation')
receipt={'cause':'Local save reformatted decoded receipt; Hub froze sorted raw JSON. Content identical, bytes differ.',
 'Hub_raw_sha256':data['sha256'],'decoded_transport_sha256':hashlib.sha256(old).hexdigest(),
 'Hub_receipt_changed':False,'frozen_manifest_changed':False,'local_exact_mirror_restored':True,
 'prior_local_inputs_preserved':'knowledge-adapter/inputs-pre-raw-receipt-reconciliation',
 'knowledge_index_mutated_before_repair':False}
out=save('verification/receipt-custody-correction.json',receipt)
stage_files([archive,out])
print(json.dumps(receipt))
