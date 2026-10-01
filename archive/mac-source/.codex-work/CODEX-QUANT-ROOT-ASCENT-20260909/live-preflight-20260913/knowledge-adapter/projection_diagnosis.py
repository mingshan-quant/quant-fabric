"""Read-only exact pending publication evidence; never invokes apply."""
import json
import sys

sys.dont_write_bytecode = True
import publish_knowledge as p


def main():
    code = "D=" + repr(p.PARENT) + "\nTARGET=" + repr(p.TARGET) + "\nN=" + repr(p.REMOTE) + r'''
from pathlib import Path
import datetime,hashlib,json
D=Path(D);N=Path(N);T=D/TARGET
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'sources':{}}
def get(path,limit=131072,body=True):
 path=Path(path)
 if not path.exists():return {'exists':False}
 assert path.resolve()==path and path.is_file() and path.stat().st_size<=limit
 raw=path.read_bytes();row={'exists':True,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
 if body:row['text']=raw.decode('utf-8')
 return row
for path in [Path('/opt/quant-fabric/10_scripts/observer_knowledge_projection.py'),D/'research-operating-20260913/knowledge-finalization-r2/knowledge_finalize.py']:
 out['sources'][str(path)]=get(path)
for path in [D/'knowledge/delivery-checkpoint.json',D/'knowledge/latest_handoff.md',T/'request.json',T/'index-preimage.json',T/'index-publication-receipt.json',N/'knowledge-adapter/inputs/request.json']:
 out['files'][str(path)]=get(path)
attempts=sorted(T.glob('projection-attempt-*.json'))
assert len(attempts)<=16
for path in attempts:out['files'][str(path)]=get(path,16384)
index=json.loads(out['files'][str(D/'knowledge/delivery-checkpoint.json')]['text'])
for entry in index['entries']:
 if entry['role'] in ('source_record','coordination','google_upload'):
  path=D/entry['path'];assert path.is_relative_to(T)
  out['files'][str(path)]=get(path,65536,False)
out['frozen_receipt_identity']=get(N/'frozen-receipt.json',16384,False)
out['Hub_writes']=0;out['observer_invocations']=0;out['credential_reads']=0
print(json.dumps(out))
'''
    result = p.transport().run(code, 45)
    name = "projection-diagnosis-capture-" + p.k.sha(p.k.encode(result)) + ".json"
    dest = p.save(name, result)
    summary = {"capture": str(dest), "at": result["at"], "sources": {
        key: {k: v for k, v in value.items() if k != "text"} for key, value in result["sources"].items()},
        "files": {key: {k: v for k, v in value.items() if k != "text"}
                  for key, value in result["files"].items()},
        "frozen_receipt_identity": result["frozen_receipt_identity"], "Hub_writes": 0}
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
