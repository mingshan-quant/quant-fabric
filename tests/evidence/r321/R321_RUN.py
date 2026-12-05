import hashlib,json,resource,statistics,tempfile,time
from pathlib import Path
from executor.account_native_ordinary import ClosedHistoryPrefetch
from executor.account_native_client import h

boundary=1796414400000
assert boundary%3600000==0
pairs=[f'P{i:02d}/USDT:USDT' for i in range(30)]
markets={p:f'P{i:02d}USDT' for i,p in enumerate(pairs)}
pin='a'*64; required=674; now=boundary+5000
rows=tuple((boundary-(required+1-i)*3600000,'100','102','98','101','5',boundary-(required-i)*3600000-1,'505',1,'2','202') for i in range(500))
expected=h([list(r) for r in rows])
def stats(xs):
 return {'count':len(xs),'min_ms':min(xs)*1000,'median_ms':statistics.median(xs)*1000,'p95_ms':sorted(xs)[28]*1000,'max_ms':max(xs)*1000}
with tempfile.TemporaryDirectory() as directory:
 root=Path(directory).resolve(); requirements={p:required for p in pairs}
 kw=dict(markets=markets,candle_limit=500,clock_ms=lambda:now,plan=lambda:(pin,requirements),state_dir=root)
 seed=ClosedHistoryPrefetch(**kw)
 for pair in pairs:
  seed._persist(dict(pair=pair,market_id=markets[pair],boundary=boundary,revision_sha256=pin,required=required,
                     since=boundary-(required+1)*3600000,request_id='b'*32,observed_ms=boundary-1000,raw=rows))
 sizes=[seed._path(p).stat().st_size for p in pairs]
 out={'input':{'pairs':30,'rows_per_pair':500,'bytes_total':sum(sizes),'page_sha256':expected},'groups':{}}
 empty=[];start=time.process_time()
 for i in range(30):
  t=time.monotonic();dict(requirements);empty.append(time.monotonic()-t)
 out['groups']['A']={'timings':stats(empty),'cpu_seconds':time.process_time()-start}
 for label in ('B','C'):
  samples=[];cpu=time.process_time();bank=ClosedHistoryPrefetch(**kw)
  for i in range(30):
   if label=='B':bank=ClosedHistoryPrefetch(**kw)
   t=time.monotonic();bank.restore(boundary);samples.append(time.monotonic()-t)
  elapsed=time.process_time()-cpu
  loaded=[bank.get(p,boundary) for p in pairs]
  valid=sum(v is not None and h([list(r) for r in v['raw']])==expected for v in loaded)
  out['groups'][label]={'timings':stats(samples),'cpu_seconds':elapsed,'valid_pages':valid}
  assert valid==30
 broken=seed._path(pairs[0]); value=json.loads(broken.read_bytes());value['raw'][0][1]='999';broken.write_text(json.dumps(value));seed._path(pairs[1]).unlink()
 check=ClosedHistoryPrefetch(**kw);check.restore(boundary)
 out['negative']={'tampered_accepted':check.get(pairs[0],boundary) is not None,'missing_accepted':check.get(pairs[1],boundary) is not None,
                  'unaffected_pages':sum(check.get(p,boundary) is not None for p in pairs[2:])}
 out['rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
 print(json.dumps(out,sort_keys=True))
 assert out['negative']=={'tampered_accepted':False,'missing_accepted':False,'unaffected_pages':28}
