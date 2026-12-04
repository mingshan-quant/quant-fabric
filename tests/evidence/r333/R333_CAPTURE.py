import hashlib,json,resource,time,urllib.error,urllib.request
from pathlib import Path
from datetime import datetime,timezone

out=Path(__file__).resolve().parent; result=[];begin=time.time();cpu=time.process_time()
boundary=int(begin//3600)*3600000
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
opener=urllib.request.build_opener(NoRedirect())
for limit in (499,676):
 url=f'https://fapi.binance.com/fapi/v1/klines?symbol=ETHUSDT&interval=1h&limit={limit}'
 item={'url':url,'started':datetime.now(timezone.utc).isoformat()};t=time.monotonic()
 try:
  with opener.open(urllib.request.Request(url,headers={'User-Agent':'qf-public-research/1'}),timeout=8) as response:
   body=response.read(2_100_001);item['status']=response.status
   item['headers']={k:v for k,v in response.headers.items() if k.lower() in ('date','retry-after','x-mbx-used-weight-1m')}
  if len(body)>2_100_000:raise ValueError('body_over_limit')
  (out/f'R333_{limit}.json').write_bytes(body)
  item['sha256']=hashlib.sha256(body).hexdigest();item['rows']=len(json.loads(body));item['elapsed_seconds']=time.monotonic()-t
 except Exception as e:
  item['error']=type(e).__name__
  if isinstance(e,urllib.error.HTTPError):
   item['status']=e.code;item['headers']={k:v for k,v in e.headers.items() if k.lower() in ('date','retry-after','x-mbx-used-weight-1m')}
  item['elapsed_seconds']=time.monotonic()-t;result.append(item);break
 result.append(item)
 if int(time.time()//3600)*3600000!=boundary:break
summary={'boundary':boundary,'requests':result,'wall':time.time()-begin,'cpu':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
if len(result)==2 and all(x.get('status')==200 and 'error' not in x for x in result):
 short=json.loads((out/'R333_499.json').read_bytes());long=json.loads((out/'R333_676.json').read_bytes())
 a={row[0]:row for row in short if row[0]<boundary};b={row[0]:row for row in long if row[0]<boundary}
 overlap=set(a)&set(b)
 summary['comparison']={'short_rows':len(short),'long_rows':len(long),'short_closed':len(a),'long_closed':len(b),
  'short_tail_open':short[-1][0] if short else None,'long_tail_open':long[-1][0] if long else None,
  'overlap':len(overlap),'closed_overlap_identical':all(a[k]==b[k] for k in overlap),
  'grid_valid':all(y[0]-x[0]==3600000 for rows in (short,long) for x,y in zip(rows,rows[1:])),
  'same_boundary':int(time.time()//3600)*3600000==boundary}
(out/'R333_SUMMARY.json').write_text(json.dumps(summary,sort_keys=True,indent=2))
print(json.dumps(summary,sort_keys=True))
