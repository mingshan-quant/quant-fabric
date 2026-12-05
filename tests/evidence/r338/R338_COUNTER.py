import json,resource,time
from pathlib import Path
import ccxt
from window_prototype import project
start=time.monotonic();cpu=time.process_time()
root=Path('/tmp/capture');raw=json.loads((root/'R333_676.json').read_bytes())
boundary=json.loads((root/'R333_SUMMARY.json').read_bytes())['boundary']
api=ccxt.binanceusdm();pairs=['RULE_A','RULE_B','OUTSIDE']
raws={pairs[0]:raw[:-1],pairs[1]:raw[:-1],pairs[2]:raw}
ticks={p:api.parse_ohlcvs(v,None,'1h') for p,v in raws.items()};attest={p:True for p in pairs}
own=project({p:raws[p] for p in pairs[:2]},{p:ticks[p] for p in pairs[:2]},
            {p:True for p in pairs[:2]},boundary,499,pairs[:2])
global_=project(raws,ticks,attest,boundary,499,pairs)
try:
 shifted=project({'ETH':raw},{'ETH':api.parse_ohlcvs(raw,None,'1h')},{'ETH':True},boundary+3600000,499,['ETH'])
 accepted=True;shift_rows=shifted['price_rows']
except ValueError:
 accepted=False;shift_rows=None
out={'rule_scope_rows':own['price_rows'],'global_scope_rows':global_['price_rows'],
 'outside_pair_changed_rule':own['price_rows']!=global_['price_rows'],
 'forming_row_accepted_as_closed':accepted,'shifted_rows':shift_rows,
 'acceptance':'FAIL' if own['price_rows']!=global_['price_rows'] or accepted else 'PASS',
 'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
print(json.dumps(out,sort_keys=True))
