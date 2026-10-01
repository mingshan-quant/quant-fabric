"""Bounded current-stage readback; it never dispatches, repairs or evaluates."""
import datetime,json
from context import B,REMOTE,run,save
now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
out=run('BASE='+repr(REMOTE)+r'''
import datetime,hashlib,json,sqlite3,sys,time
from pathlib import Path
R=Path('/opt/quant-fabric');BASE=Path(BASE)
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'worker':{k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','worker_generation','startup_owner')},'events':[],'supply':None}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
deadline=time.monotonic()+15;c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
for name in ('tasks','results','evidence_index'):
    for seq,raw in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>=? AND ledger_path=? ORDER BY commit_seq,ordinal',(3991,str(R/'14_ledgers'/f'{name}.jsonl'))):
        row=json.loads(raw);tid=row.get('task_id','')
        if not (tid.startswith(('economic-loop-supply-c01-','worker-self-update-local-01-001-102','durable-autonomy-ba61f7d214730ee0-')) or row.get('task_type') in ('worker_self_update','worker_startup_governance_check')):continue
        out['events'].append({'seq':seq,'ledger':name,'task_id':tid,**{k:row.get(k) for k in ('event','timestamp','status','claim_id','attempt','evidence_type','stored_as','content_sha256','reason','summary') if k in row}})
c.close()
p=R/'14_ledgers/research_development_supply_state.json'
if p.exists():out['supply']=json.loads(p.read_bytes())
requests=R/'11_packages/research_supply/economic-loop-supply-c01-20260919/requests'
out['rounds']=[]
if requests.exists():
    for p in sorted(requests.glob('*/request.json')):
        row={'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
        d=p.with_name('decision.json')
        if d.exists():row['decision']=json.loads(d.read_bytes())
        out['rounds'].append(row)
log=R/'05_logs/cron/research_observer.log'
if log.exists():
    with log.open('rb') as f:
        f.seek(max(0,log.stat().st_size-10000));out['observer_tail']=f.read().decode(errors='replace')
print(json.dumps(out))
''',40)
save('runtime-observations/'+now+'.json',out)
print(json.dumps({k:v for k,v in out.items() if k!='observer_tail'},ensure_ascii=False))
if out.get('observer_tail'):print(out['observer_tail'][-4000:])
