import hashlib,json,resource,time
from pathlib import Path
start=time.monotonic();cpu=time.process_time()
root=Path('tests/evidence');short=root/'r336';long=root/'r334'
j=[json.loads(s) for s in (short/'R336_JOURNAL.jsonl').read_text().splitlines()]
before=[json.loads(s) for s in (long/'R334_JOURNAL.jsonl').read_text().splitlines()]
boundary=j[0]['boundary'];assert before[0]['boundary']==boundary
expected={r['symbol'] for r in before if r['state']=='RECEIVED'}
received={r['symbol'] for r in j if r['state']=='RECEIVED'}
results={}
for sym in sorted(expected|received):
 if sym not in expected or sym not in received:
  results[sym]={'state':'MISSING'};continue
 a=json.loads((short/(sym+'.json')).read_bytes());b=json.loads((long/(sym+'.json')).read_bytes())
 closed_a=[r for r in a if r[0]<boundary];closed_b={r[0]:r for r in b if r[0]<boundary}
 same=bool(closed_a) and all(r[0] in closed_b and closed_b[r[0]]==r for r in closed_a)
 grid=all(y[0]-x[0]==3600000 for x,y in zip(closed_a,closed_a[1:]))
 suffix=closed_a==[r for r in b[-499:] if r[0]<boundary]
 results[sym]={'short_rows':len(a),'closed':len(closed_a),'same':same,'grid':grid,'suffix':suffix,
               'last':closed_a[-1][0] if closed_a else None}
eth=json.loads((root/'r333'/'R333_SUMMARY.json').read_bytes())['comparison']
ok=(len(expected)==len(received)==29 and len(results)==29 and eth['closed_overlap_identical']
    and all(v.get('same') and v.get('grid') and v.get('suffix') and v.get('last')==boundary-3600000 for v in results.values()))
out={'boundary':boundary,'eth_original':eth,'pairs':results,'acceptance':'PASS' if ok else 'FAIL',
     'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,'rss_raw_macos_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
(short/'R336_COMPARE.json').write_text(json.dumps(out,sort_keys=True,indent=2))
print(json.dumps({'acceptance':out['acceptance'],'received':len(received),'expected':len(expected),
 'failures':{k:v for k,v in results.items() if not(v.get('same') and v.get('grid') and v.get('suffix') and v.get('last')==boundary-3600000)},'wall':out['wall']}))
