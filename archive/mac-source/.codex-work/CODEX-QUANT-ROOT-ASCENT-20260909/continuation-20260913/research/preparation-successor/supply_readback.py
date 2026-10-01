"""Project public input identity/coverage, never task outcomes or return values."""
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent))
from run_challenge import SSH,PY,VERIFY
events=json.loads((B.parent/'events-precommit.json').read_bytes())
CODE=VERIFY+'\nSELECTED='+repr([r['timestamp_ms'] for r in events['rows']])+r'''
import datetime,hashlib,json,pathlib
R=pathlib.Path('/opt/quant-fabric')
p=R/'14_ledgers/multi_asset_factory_state_v7.json';raw=p.read_bytes();state=json.loads(raw)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'market_state_sha256':hashlib.sha256(raw).hexdigest(),'research_input_state':state['research_input_state'],'data_proof_registry':state['data_proof_registry'],'public_features':{},'scope':'public input projection; no outcome fields inspected'}
p=R/'14_ledgers/usdm_microstructure_1h.jsonl';raw=p.read_bytes()
out['public_ledger_sha256']=hashlib.sha256(raw).hexdigest()
wanted=set(SELECTED)
seen={}
for line in raw.splitlines():
 try:r=json.loads(line)
 except ValueError:continue
 if r.get('timestamp_ms') not in wanted or r.get('metric') not in ('basis','open_interest','taker_buy_sell'):continue
 key=(r['pair'],r['metric']);seen.setdefault(key,set()).add(r['timestamp_ms'])
for pair in ('BNB/USDT:USDT','BTC/USDT:USDT','ETH/USDT:USDT'):
 for metric in ('basis','open_interest','taker_buy_sell'):
  ts=seen.get((pair,metric),set());out['public_features'][pair+'|'+metric]={'required':len(wanted),'found':len(wanted&ts),'missing':sorted(wanted-ts)}
print(json.dumps(out))
'''
r=subprocess.run(SSH+[PY+' -B -'],input=CODE,text=True,capture_output=True,timeout=45)
if r.returncode:print(r.stderr);r.check_returncode()
data=json.loads(r.stdout)
with (B/'supply-readback.json').open('x') as f:json.dump(data,f,indent=2)
print(json.dumps({'at':data['at'],'features':data['public_features'],'market_state_sha256':data['market_state_sha256']},indent=2))
