"""Run exactly the authorized synthetic canary in the existing Hub key scope."""
import hashlib
import io
import json
import subprocess
import tarfile
from context import B,D,PY,SSH

path=B/'flash-migration/flash_canary.py'
assert hashlib.sha256(path.read_bytes()).hexdigest()=='3bdca047db3480824c391e739e6bec1bdeb9235002b2b17af2d46be0a7e2bba2'
buffer=io.BytesIO()
with tarfile.open(fileobj=buffer,mode='w') as tar:tar.add(path,arcname='integrated-20260912/flash-migration/flash_canary.py')
subprocess.run(SSH+['tar -xf - --no-same-owner -C '+D],input=buffer.getvalue(),check=True,timeout=30)
code=r'''
import hashlib,json,os,pathlib,subprocess,sys
from dotenv import dotenv_values
B=pathlib.Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912/flash-migration')
script=B/'flash_canary.py';assert hashlib.sha256(script.read_bytes()).hexdigest()=='3bdca047db3480824c391e739e6bec1bdeb9235002b2b17af2d46be0a7e2bba2'
attempt=B/'authorized-compatibility-once'
if attempt.exists():
 receipt=attempt/'receipt.json'
 print(receipt.read_text() if receipt.exists() else json.dumps({'status':'EXISTING_ATTEMPT_RECONCILE_NO_RETRY'}));raise SystemExit(0)
values=dotenv_values('/opt/quant-fabric/09_configs/hermes/.env')
assert values.get('OPENAI_BASE_URL','').rstrip('/')=='https://api.deepseek.com'
assert values.get('HERMES_INFERENCE_PROVIDER')=='deepseek'
key=values.get('DEEPSEEK_API_KEY');assert key,'EXISTING_AUTHORIZED_KEY_MISSING'
env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','DEEPSEEK_API_KEY':key,'PYTHONNOUSERSITE':'1'}
p=subprocess.run([sys.executable,'-B',str(script),'--output',str(attempt),'--execute-authorized-non-economic'],env=env,capture_output=True,text=True,timeout=120)
if (attempt/'receipt.json').exists():print((attempt/'receipt.json').read_text())
else:print(json.dumps({'status':'PROCESS_FAILED_NO_PROVIDER_RECEIPT','rc':p.returncode}))
'''
p=subprocess.run(SSH+[PY+' -B -'],input=code,text=True,capture_output=True,timeout=145)
if p.returncode:raise RuntimeError('Canary launcher failed; reconcile controlled Hub attempt, do not retry: '+p.stderr[-1000:])
data=json.loads(p.stdout)
with (B/'flash-canary-result.json').open('x') as f:json.dump(data,f,indent=2)
print(json.dumps(data,indent=2))
