"""Use the canonical shared guard unchanged; one bounded pass, no retries."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent))
from run_challenge import SSH,PY,VERIFY
previous=json.loads((B/'public-fetch-receipt.json').read_bytes())
requests=[{k:r[k] for k in ('symbol','component','url','params')} for r in previous['requests']]
code=VERIFY+'\nREQUESTS='+repr(requests)+r'''
import datetime,hashlib,json,pathlib,sys,time
sys.path.insert(0,'/opt/quant-fabric/10_scripts')
import binance_rate_limit_guard as guard
assert hashlib.sha256(pathlib.Path(guard.__file__).read_bytes()).hexdigest()=='003647623763590c3728090e905bd51f1b54a2463923e47bdab19d8d5a0ad497'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'guard_source_sha256':hashlib.sha256(pathlib.Path(guard.__file__).read_bytes()).hexdigest(),'requests':[],'policy':'canonical shared guard, weight reservation 10, default minimum interval 30s, 11s sequential spacing, stop first rejection, retries 0'}
out['guard_state_before_sha256']=hashlib.sha256(guard.STATE_PATH.read_bytes()).hexdigest()
for index,request in enumerate(REQUESTS):
 if index:time.sleep(11)
 row=dict(request)
 try:
  body=guard.fetch_bytes(request['url'],producer='QF-R1-research-preparation-successor-public-input',timeout=15,weight=10)
  row.update(body=body.decode(),sha256=hashlib.sha256(body).hexdigest(),guard_completed=True)
 except guard.GuardedRequestError as exc:
  row.update(guard_completed=False,error=str(exc),category=exc.category,status=exc.status,retry_at_ms=exc.retry_at_ms)
 out['requests'].append(row)
 if not row['guard_completed']:break
state_raw=guard.STATE_PATH.read_bytes();state=json.loads(state_raw)
out['guard_state_after_sha256']=hashlib.sha256(state_raw).hexdigest()
out['guard_events']=[e for e in state['events'] if e.get('producer')=='QF-R1-research-preparation-successor-public-input']
out['finished_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
print(json.dumps(out))
'''
if (B/'guarded-public-fetch-receipt.json').exists():raise SystemExit('Already attempted; no automatic retry.')
r=subprocess.run(SSH+[PY+' -B -'],input=code,text=True,capture_output=True,timeout=255)
if r.returncode:print(r.stderr);r.check_returncode()
data=json.loads(r.stdout)
for row in data['requests']:
    if 'body' not in row:continue
    body=row.pop('body').encode()
    path=B/'frozen/public-guarded'/str(row['symbol']+'.'+row['component']+'.raw.json')
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(body)
    assert hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256']
    row['path']=str(path.relative_to(B))
    prior=next(p for p in previous['requests'] if p['symbol']==row['symbol'] and p['component']==row['component'])
    row['same_bytes_as_prior_diagnostic']=row['sha256']==prior['sha256']
    values=json.loads(body)
    assert isinstance(values,list)
    ts=[v['fundingTime'] if row['component']=='funding' else v[0] for v in values]
    row.update(rows=len(ts),first_ms=min(ts) if ts else None,last_ms=max(ts) if ts else None,
               duplicates=len(ts)-len(set(ts)),ordered=ts==sorted(ts))
    start,end=previous['start_inclusive_ms'],previous['end_exclusive_ms']
    row['all_within_window']=all(start<=t<end for t in ts)
    if row['component']=='funding':
        row['window_complete']=bool(ts) and len(ts)<1000 and row['duplicates']==0 and row['ordered'] and row['all_within_window'] and all(float(v.get('markPrice',0))>0 for v in values)
        row['completeness_semantics']='all events returned by bounded official history request below limit; no fabricated cadence or fills'
    else:
        row['missing_hour_timestamps']=sorted(set(range(start,end,3600000))-set(ts))
        row['window_complete']=bool(ts) and not row['missing_hour_timestamps'] and row['duplicates']==0 and row['ordered'] and row['all_within_window']
data.update(start_inclusive_ms=previous['start_inclusive_ms'],end_exclusive_ms=previous['end_exclusive_ms'],
            all_nine_complete=len(data['requests'])==9 and all(r.get('window_complete') for r in data['requests']),
            model_calls=0,economic_tasks=0,task_ledger_writes=0,
            permitted_shared_effect='normal canonical guard reservation/response accounting only',
            prior_direct_fetch='9 successful unguarded GETs retained as diagnostic, not used as readiness authority')
with (B/'guarded-public-fetch-receipt.json').open('x') as f:json.dump(data,f,indent=2)
print(json.dumps({'all_nine_complete':data['all_nine_complete'],'count':len(data['requests']),'guard_event_count':len(data['guard_events']),'at':data['at'],'finished_at':data['finished_at']},indent=2))
