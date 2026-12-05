import hashlib,json,os,re,resource,time,urllib.error,urllib.request
from datetime import datetime,timezone
from pathlib import Path
root=Path(__file__).resolve().parent;root.mkdir(exist_ok=True)
ledger=root/'R336_JOURNAL.jsonl'
source=json.loads(Path('tests/evidence/r328/input/CURRENT_SOURCES_RO.json').read_bytes())
pairs=sorted({p for m in source['members'] for p in m['rule']['pairs']})
previous=json.loads(Path('tests/evidence/r333/R333_SUMMARY.json').read_bytes())
boundary=int(time.time()//3600)*3600000
assert len(pairs)==30 and previous['boundary']==boundary and previous['comparison']['long_closed']==675
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
opener=urllib.request.build_opener(NoRedirect())
start=time.monotonic();cpu=time.process_time();count=0;reason=None
with ledger.open('x',encoding='utf-8') as log:
 def record(v):
  log.write(json.dumps(v,sort_keys=True)+'\n');log.flush();os.fsync(log.fileno())
 record({'state':'START','boundary':boundary,'revision':source['revision_sha256'],'pairs':len(pairs)})
 for pair in pairs:
  if pair=='ETH/USDT:USDT':continue
  if int(time.time()//3600)*3600000!=boundary:reason='boundary_changed';break
  symbol=pair.replace('/','').replace(':USDT','')
  if not re.fullmatch('[A-Z0-9]{3,30}',symbol):reason='invalid_symbol';break
  url=f'https://fapi.binance.com/fapi/v1/klines?symbol={symbol}&interval=1h&limit=499'
  record({'state':'REQUESTING','symbol':symbol,'url':url,'at':datetime.now(timezone.utc).isoformat()})
  started=time.monotonic()
  try:
   with opener.open(urllib.request.Request(url,headers={'User-Agent':'qf-public-research/1'}),timeout=8) as response:
    body=response.read(2_100_001);status=response.status
    headers={k.lower():v for k,v in response.headers.items() if k.lower() in ('date','retry-after','x-mbx-used-weight-1m')}
   if len(body)>2_100_000:raise ValueError('body_over_limit')
   data=json.loads(body)
   if status!=200 or type(data) is not list or not data:raise ValueError('unexpected_response')
   p=root/(symbol+'.json')
   with p.open('xb') as f:f.write(body);f.flush();os.fsync(f.fileno())
   weight=headers.get('x-mbx-used-weight-1m')
   record({'state':'RECEIVED','symbol':symbol,'status':status,'headers':headers,'rows':len(data),
           'sha256':hashlib.sha256(body).hexdigest(),'elapsed':time.monotonic()-started})
   count+=1
   if weight is None or not weight.isdecimal() or int(weight)>=1200:reason='weight_unknown_or_high';break
  except Exception as e:
   item={'state':'FAILED_OR_UNKNOWN','symbol':symbol,'error':type(e).__name__,'elapsed':time.monotonic()-started}
   if isinstance(e,urllib.error.HTTPError):item['status']=e.code
   record(item);reason='request_failed_or_unknown';break
 record({'state':'END','received':count,'reason':reason,'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,
         'rss_raw_macos_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
print(json.dumps({'received':count,'reason':reason,'wall':time.monotonic()-start}))
