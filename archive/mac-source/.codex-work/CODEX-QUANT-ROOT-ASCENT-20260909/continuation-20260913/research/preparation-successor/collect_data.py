"""Read exact registered public-input paths and installed engine source only."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B.parent))
from run_challenge import SSH, VERIFY

CODE = VERIFY + r'''
import datetime,hashlib,json,pathlib,importlib.util
import pandas as pd
R=pathlib.Path('/opt/quant-fabric')
registry=R/'09_configs/research_artifact_bindings_v1.json'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'registry_sha256':hashlib.sha256(registry.read_bytes()).hexdigest(),'registry':json.loads(registry.read_bytes()),'sources':[],'engine_sources':{}}
sources=sorted({c['source_path'] for b in out['registry']['bindings'] for c in b['components']})
for rel in sources:
 p=R/rel
 frame=pd.read_feather(p,columns=['date'])
 ts=[int(pd.Timestamp(x).timestamp()*1000) for x in frame['date']]
 out['sources'].append({'path':rel,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'rows':len(ts),'first_ms':min(ts),'last_ms':max(ts),'duplicates':len(ts)-len(set(ts)),'timestamps_in_spec_window':[x for x in ts if 1788444000000<=x<=1789225200000]})
 parent=p.parent
 out['sibling_input_filenames']=sorted(x.name for x in parent.iterdir() if x.is_file() and x.suffix in ('.feather','.json') and any(x.name.startswith(a+'_USDT') for a in ('BNB','BTC','ETH')))
spec=importlib.util.find_spec('freqtrade')
base=pathlib.Path(spec.origin).parent
out['engine_package_path']=str(base)
for rel in ('optimize/backtesting.py','exchange/exchange.py','exchange/binance.py','strategy/interface.py','persistence/trade_model.py'):
 p=base/rel;b=p.read_bytes();out['engine_sources'][rel]={'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode()}
out['public_producer_names']=[p.name for p in (R/'10_scripts').iterdir() if 'microstructure' in p.name]
p=R/'14_ledgers/usdm_microstructure_1h.jsonl'
out['public_ledger_sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
summary={};keys=set()
for line in p.read_text().splitlines():
 try:r=json.loads(line)
 except ValueError:continue
 keys.update(r)
 pair=str(r.get('symbol',r.get('pair','UNKNOWN')))
 s=summary.setdefault(pair,{'rows':0,'timestamp_fields':{}});s['rows']+=1
 for key,value in r.items():
  if 'time' in key and isinstance(value,(int,str)):
   x=s['timestamp_fields'].setdefault(key,{'first':value,'last':value})
   if type(value)==type(x['first']):x['first']=min(x['first'],value);x['last']=max(x['last'],value)
out['public_ledger_keys']=sorted(keys);out['public_ledger_summary']=summary
market=R/'14_ledgers/multi_asset_factory_state_v7.json'
state=json.loads(market.read_bytes())
out['market_inputs']={k:v for k,v in state.items() if k in ('inputs','input_readiness','data_inputs','market_inputs')}
out['market_state_keys']=list(state)
out['ledger_input_names']=[p.name for p in (R/'14_ledgers').iterdir() if any(x in p.name for x in ('funding','ohlcv','market_data'))]
print(json.dumps(out))
'''

def main():
    r = subprocess.run(SSH + ['/opt/quant-fabric/06_services/freqtrade/venv/bin/python -B -'], input=CODE, text=True, capture_output=True, timeout=65)
    if r.returncode:
        print(r.stderr)
        r.check_returncode()
    data = json.loads(r.stdout)
    for rel, v in data.pop('engine_sources').items():
        p = B / 'source/engine' / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        value=v.pop('text')
        if not p.exists():
            with p.open('x') as f:
                f.write(value)
        assert hashlib.sha256(p.read_bytes()).hexdigest() == v['sha256']
        data.setdefault('engine_sources', {})[rel] = v
    with (B / 'data-source-readback-r2.json').open('x') as f:
        json.dump(data, f, indent=2)
    print(json.dumps({k:v for k,v in data.items() if k not in ('registry',)}, indent=2))

if __name__ == '__main__':
    main()
