"""Observe already-completed Hermes request metadata; no new model invocation."""
import json
from pathlib import Path
import subprocess
import sys
B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent/'integrated-20260912'))
from context import SSH,PY

CODE=r'''
from pathlib import Path
import datetime,hashlib,json,re
p=Path('/opt/quant-fabric/09_configs/hermes/logs/agent.log')
with p.open('rb') as f:f.seek(max(0,p.stat().st_size-524288));data=f.read()
pattern=re.compile(r'^(?P<at>\d{4}-\d\d-\d\d [\d:,]+) INFO \[(?P<session>[A-Za-z0-9_]+)\] agent.conversation_loop: API call #(?P<call>\d+): model=(?P<model>[A-Za-z0-9._-]+) provider=(?P<provider>[A-Za-z0-9_-]+) in=(?P<input>\d+) out=(?P<output>\d+) total=(?P<total>\d+) latency=(?P<latency>[0-9.]+)s cache=(?P<cache>\d+)/(?P<cache_denominator>\d+) \((?P<cache_percent>\d+)%\) id=(?P<request_id>[A-Za-z0-9-]+)$')
rows=[]
for line in data.decode('utf-8','replace').splitlines():
 m=pattern.fullmatch(line)
 if m and m['model']=='deepseek-flash' and m['at'].startswith('2026-09-12 23:5'):
  rows.append({**m.groupdict(),'event_sha256':hashlib.sha256(line.encode()).hexdigest()})
print(json.dumps({'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':str(p),'bounded_tail_bytes':len(data),'events':rows,'new_requests_made':0,'scope':'prior actual Hermes agent API events; not DSH Windows proof','provider_model_claim_not_weights_attestation':True}))
'''

if __name__=='__main__':
 p=subprocess.run(SSH+[PY+' -B -'],input=CODE,text=True,capture_output=True,check=True,timeout=30)
 obj=json.loads(p.stdout)
 with (B/'Hermes-model-events.json').open('x') as f:json.dump(obj,f,ensure_ascii=False,indent=2)
 print(json.dumps({'requests_observed':len(obj['events']),'last':obj['events'][-1] if obj['events'] else None,'new_requests_made':0}))
