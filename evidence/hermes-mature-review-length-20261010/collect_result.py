"""Read the completed review and retain only nonsecret outcome metadata."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

REMOTE = r'''
import hashlib,json
from pathlib import Path
from datetime import datetime,timezone
root=Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009')
stage=root/'cost-source-independent-review'
result={'observed_utc':datetime.now(timezone.utc).isoformat(),'records':{},'originals':[]}
paths=[root/'mature-review-launch-20261010/finished.json']+[stage/n for n in ('execution-start.json','execution-native-identity.json','physical-send-reservation.json','provider-observation.json','provider-response-metadata.json','execution-terminal-cap100.json')]
for path in paths:
    raw=path.read_bytes()
    assert len(raw)<=131072
    result['records'][path.name]=json.loads(raw)
    result['originals'].append({'path':str(path),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
raw=(stage/'execution-native-result.private.json').read_bytes()
assert len(raw)<=2097152
sdk=json.loads(raw)
result['sdk']={k:sdk.get(k) for k in ('completed','failed','api_calls','billing_unverified','turn_id')}
final=sdk.get('final_response')
result['sdk'].update(final_response_bytes=len(final.encode()) if isinstance(final,str) else None,raw_sha256=hashlib.sha256(raw).hexdigest())
raw=(stage/'provider-response.private').read_bytes()
obs=result['records']['provider-observation.json']
if obs.get('encoding')=='br':
    import importlib.util
    decoder_path=root/'cost-r6-installed/closure/runtime/decoded_protocol.py'
    spec=importlib.util.spec_from_file_location('review_metadata_decoder',decoder_path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    decoded=module.brotli_bytes(raw,2097152)
else: decoded=raw
assert len(decoded)<=2097152
provider=json.loads(decoded)
result['provider']={k:provider.get(k) for k in ('id','model','created','usage')}
result['provider']['choices']=[{'index':c.get('index'),'finish_reason':c.get('finish_reason'),'content_bytes':len((c.get('message',{}).get('content') or '').encode()),'reasoning_bytes':len((c.get('message',{}).get('reasoning_content') or '').encode())} for c in provider.get('choices',[])]
wire_raw=(stage/'execution-wire.raw.json').read_bytes()
wire=json.loads(wire_raw)
result['wire']={'sha256':hashlib.sha256(wire_raw).hexdigest(),'bytes':len(wire_raw),'settings':{k:v for k,v in wire.items() if k in ('model','max_tokens','max_completion_tokens','stream','reasoning_effort','thinking','temperature','tool_choice')},'messages':[{'role':m.get('role'),'content_bytes':len(json.dumps(m.get('content'),ensure_ascii=False).encode())} for m in wire.get('messages',[])]}
result['acceptance_signed']=False
result['research_dispatched']=False
result['reasoning_exported']=False
print(json.dumps(result,ensure_ascii=False,indent=2))
'''

def main():
    command=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01','/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -']
    proc=subprocess.run(command,input=REMOTE.encode(),capture_output=True,timeout=40)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode(errors='replace'))
    value=json.loads(proc.stdout)
    raw=(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()
    target=Path(__file__).parent/'cost-r6-mature-controls/MAIN_NATIVE_RESULT_20261010.json'
    if target.exists():
        raise FileExistsError(str(target))
    with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    print(json.dumps({'path':str(target),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'provider':value['provider'],'wire':value['wire'],'sdk':value['sdk'],'terminal':value['records']['execution-terminal-cap100.json']},ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
