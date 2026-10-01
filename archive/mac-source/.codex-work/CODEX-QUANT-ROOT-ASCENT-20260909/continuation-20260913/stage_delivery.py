"""Preserve existing raw receipts; bind actual Hub bytes, not JSON formatting."""
import base64
import hashlib
import json
from pathlib import Path
from deploy_worker import run, REMOTE

B=Path(__file__).resolve().parent

def main():
    refs=json.loads((B/'freeze-inputs.json').read_bytes())
    names=[str(Path(x['path']).relative_to(REMOTE)) for x in refs if x['path'].startswith(REMOTE+'/')]
    names+=['DELIVERY.md','ACCEPTANCE-DELTA.md','delivery-facts.json','freeze_continuation.py',
            'publish_knowledge.py','assemble_delivery.py','stage_delivery.py','check_live_recovery.py']
    payload={n:base64.b64encode((B/n).read_bytes()).decode() for n in names}
    code='PAYLOAD='+repr(payload)+'; BASE='+repr(REMOTE)+'; REFERENCES='+repr(refs)+r'''
import base64,datetime,hashlib,json,pathlib
B=pathlib.Path(BASE);sha=lambda b:hashlib.sha256(b).hexdigest();plan=[]
for n,v in PAYLOAD.items():
 p=B/n;assert p.is_relative_to(B) and '..' not in pathlib.Path(n).parts
 raw=base64.b64decode(v)
 if p.exists():
  assert p.is_file() and not p.is_symlink()
  old=p.read_bytes()
  if old!=raw:
   assert p.suffix=='.json' and json.loads(old)==json.loads(raw),'different existing artifact: '+n
  kind='REUSE_RAW_HUB_BYTES' if old!=raw else 'EXACT_EXISTING_BYTES'
 else:old=raw;kind='NEW_EXCLUSIVE_CUSTODY_COPY'
 plan.append((p,old,{'path':str(p),'local_sha256':sha(raw),'Hub_sha256':sha(old),'status':kind}))
for p,raw,entry in plan:
 if entry['status']=='NEW_EXCLUSIVE_CUSTODY_COPY':
  p.parent.mkdir(parents=True,exist_ok=True)
  with p.open('xb') as f:f.write(raw)
 assert sha(p.read_bytes())==entry['Hub_sha256']
result=[]
for entry in REFERENCES:
 p=pathlib.Path(entry['path']);assert p.is_file() and not p.is_symlink()
 result.append({**entry,'sha256':sha(p.read_bytes())})
with (B/'freeze-inputs.json').open('x') as f:json.dump(result,f,ensure_ascii=False,indent=2)
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'custody':[x[2] for x in plan],
 'reference_count':len(result),'freeze_inputs_sha256':sha((B/'freeze-inputs.json').read_bytes()),
 'formatting_differences_do_not_mean_runtime_conflict':True}
with (B/'delivery-stage-receipt.json').open('x') as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
print(json.dumps(receipt))
'''
    result=run(code,limit=100)
    with (B/'delivery-stage-receipt.json').open('x') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({'references':result['reference_count'],'preserved_formatting':[x for x in result['custody'] if x['status']=='REUSE_RAW_HUB_BYTES']}))

if __name__=='__main__':main()
