"""Offline hypothetical policy ledger; this is not a production signer."""
import hashlib,json,resource,time
from pathlib import Path
start=time.monotonic();cpu=time.process_time()
raw=Path('/tmp/input/REVISION_CHAIN_RO.json').read_bytes();chain=json.loads(raw)['revisions']
assert [v['revision'] for v in chain]==[1,2,3]
assert all(chain[i]['previous']==chain[i-1]['sha256'] for i in (1,2))
old={r['package']:r['strategy'] for r in chain[-1]['rules']};assert len(old)==6
candidate1='d'*64;candidate2='e'*64
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def make(prev,expected,index,desired):
 if prev is None:
  if expected is not None or index!=1:raise ValueError('origin')
  registry={}
 else:
  body={k:v for k,v in prev.items() if k!='sha256'}
  if digest(body)!=prev['sha256'] or expected!=prev['sha256'] or index!=prev['revision']+1:raise ValueError('chain')
  registry=dict(prev['registry'])
 for package,policy in desired.items():
  if package in registry and registry[package]!=policy:raise ValueError('immutable')
  registry[package]=policy
 body={'revision':index,'previous':expected,'registry':registry,'active':dict(desired)}
 return dict(body,sha256=digest(body))
def policy(source,limit):return {'source':source,'native_request_limit':limit}
initial={p:policy(s,499) for p,s in old.items()}
v1=make(None,None,1,initial)
v2=make(v1,v1['sha256'],2,{**initial,candidate1:policy('1'*64,676)})
v3=make(v2,v2['sha256'],3,{**v2['active'],candidate2:policy('2'*64,901)})
retired={p:v for p,v in v3['active'].items() if p!=candidate1}
v4=make(v3,v3['sha256'],4,retired)
v5=make(v4,v4['sha256'],5,{**retired,candidate1:policy('1'*64,676)})
def limit_map(v):return {p:d['native_request_limit'] for p,d in v['active'].items()}
# Naive A reclassifies all previously admitted packages as old on every revision.
a_v3={**{p:499 for p in v2['active']},candidate2:901}
# Naive B gives all packages the current maximum page length.
b_v3={p:901 for p in v3['active']}
expected=limit_map(v3)
neg={}
bad=json.loads(json.dumps(v3));bad['active'][candidate1]['native_request_limit']=499
for name,fn in {
 'tampered':lambda:make(bad,bad['sha256'],4,bad['active']),
 'rollback':lambda:make(v3,v3['sha256'],3,v3['active']),
 'wrong_parent':lambda:make(v3,'0'*64,4,v3['active']),
 'same_package_changed_window':lambda:make(v3,v3['sha256'],4,{**v3['active'],candidate1:policy('1'*64,499)}),
 'same_package_changed_source':lambda:make(v3,v3['sha256'],4,{**v3['active'],candidate1:policy('9'*64,676)})}.items():
 try:fn()
 except ValueError as e:neg[name]=str(e)
 else:raise AssertionError(name+' accepted')
out={'input_revision_counts':[len(v['rules']) for v in chain],'input_chain_sha256':hashlib.sha256(raw).hexdigest(),
 'A_changed_packages':sum(a_v3[p]!=expected[p] for p in expected),
 'B_changed_packages':sum(b_v3[p]!=expected[p] for p in expected),
 'C_active_windows':sorted(expected.values()),'C_retired_registry_preserved':candidate1 in v4['registry'],
 'C_reentry_same_window':v5['active'][candidate1]['native_request_limit']==676,'negative':neg,
 'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
print(json.dumps(out,sort_keys=True))
assert out['A_changed_packages']>0 and out['B_changed_packages']>0 and out['C_retired_registry_preserved'] and out['C_reentry_same_window'] and len(neg)==5
