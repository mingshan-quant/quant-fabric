"""Nine bounded public GETs, no keys, tasks, accounts, models, or return analysis."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent))
from run_challenge import SSH,PY,VERIFY
events=json.loads((B/'frozen/events-precommit.json').read_bytes())['rows']
start,end=events[0]['timestamp_ms'],events[-1]['timestamp_ms']+4*3600000
CODE=VERIFY+'\nSTART='+str(start)+'\nEND='+str(end)+r'''
import datetime,hashlib,json,time,urllib.request,urllib.parse
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'start_inclusive_ms':START,'end_exclusive_ms':END,'scope':'authorized public market data GET only; no task dispatch','requests':[]}
for symbol in ('BNBUSDT','BTCUSDT','ETHUSDT'):
 for component,endpoint in (('ohlcv','klines'),('mark','markPriceKlines'),('funding','fundingRate')):
  params={'symbol':symbol,'startTime':START,'endTime':END-1,'limit':1000 if component=='funding' else 499}
  if component!='funding':params['interval']='1h'
  url='https://fapi.binance.com/fapi/v1/'+endpoint+'?'+urllib.parse.urlencode(params)
  before=time.monotonic();row={'symbol':symbol,'component':component,'url':url,'params':params}
  try:
   with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'QF-public-input-preparation/1'}),timeout=15) as r:
    body=r.read(2000000);row.update(status=r.status,headers={k:v for k,v in r.headers.items() if k.lower() in ('date','content-type','x-mbx-used-weight-1m')},body=body.decode(),sha256=hashlib.sha256(body).hexdigest())
  except Exception as exc:row.update(error=type(exc).__name__+':'+str(exc))
  row['elapsed_seconds']=round(time.monotonic()-before,6);out['requests'].append(row)
print(json.dumps(out))
'''
if (B/'public-fetch-receipt.json').exists():
    raise SystemExit('Already fetched; no automatic retry or source revision.')
r=subprocess.run(SSH+[PY+' -B -'],input=CODE,text=True,capture_output=True,timeout=165)
if r.returncode:print(r.stderr);r.check_returncode()
data=json.loads(r.stdout)
for row in data['requests']:
    if 'body' not in row:continue
    body=row.pop('body').encode()
    path=B/'frozen/public'/str(row['symbol']+'.'+row['component']+'.raw.json')
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(body)
    assert hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256']
    row['path']=str(path.relative_to(B))
    values=json.loads(body)
    if not isinstance(values,list):row['invalid_envelope']=True;continue
    timestamps=[v['fundingTime'] if row['component']=='funding' else v[0] for v in values]
    row['rows']=len(values);row['first_ms']=min(timestamps) if timestamps else None;row['last_ms']=max(timestamps) if timestamps else None
    row['duplicates']=len(timestamps)-len(set(timestamps))
    row['ordered']=timestamps==sorted(timestamps)
    row['all_within_window']=all(start<=t<end for t in timestamps)
    if row['component']!='funding':
        row['missing_hour_timestamps']=sorted(set(range(start,end,3600000))-set(timestamps))
        row['window_complete']=bool(timestamps) and not row['missing_hour_timestamps'] and row['duplicates']==0 and row['ordered'] and row['all_within_window']
    else:
        row['not_limit_truncated']=len(values)<1000
        row['settlement_intervals_ms']=sorted({b-a for a,b in zip(timestamps,timestamps[1:])})
        row['all_marks_present']=all(isinstance(v.get('markPrice'),str) and float(v['markPrice'])>0 for v in values)
        row['window_complete']=bool(timestamps) and row['not_limit_truncated'] and row['duplicates']==0 and row['ordered'] and row['all_within_window'] and row['all_marks_present']
        row['completeness_semantics']='official bounded history response below limit; actual settlement timestamps, no assumed 8h grid or zero-fill'
data['documentation']='https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data'
data['all_nine_complete']=len(data['requests'])==9 and all(r.get('window_complete') for r in data['requests'])
data['economic_tasks']=0;data['model_calls']=0;data['public_get_count']=len(data['requests'])
with (B/'public-fetch-receipt.json').open('x') as f:json.dump(data,f,indent=2)
print(json.dumps({k:v for k,v in data.items() if k!='requests'}|{'components':[{k:v for k,v in r.items() if k not in ('params','headers','url','missing_hour_timestamps')} for r in data['requests']]},indent=2))
