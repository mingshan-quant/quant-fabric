"""Bounded fresh receipt collection; never dispatch, reopen or alter outcomes."""
import datetime
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from context import B,REMOTE,run,save
code=r'''
import datetime,hashlib,json,os,sqlite3,sys,time
from pathlib import Path
R=Path('/opt/quant-fabric');N=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import load,checked,rounds_at
from research_program_controller import program_runtime
sha=lambda raw:hashlib.sha256(raw).hexdigest()
def file(p):
 raw=p.read_bytes();return {'path':str(p),'sha256':sha(raw),'value':json.loads(raw)}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'root':file(R/'00_root_seed/current_root_package.json'),
 'registry':file(R/'09_configs/research_programs_v1.json'),'supply_state':file(R/'14_ledgers/research_development_supply_state.json')}
n=load(R/'14_ledgers/latest_node_state.json').get('workers',{}).get('local-01',{})
out['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','startup_owner','worker_generation','runtime_instance_id')}
out['children']=[]
for index in range(1,4):
 d=R/'11_packages/research_supply'/('economic-loop-c01-governed-r9-child-'+str(index).zfill(2))
 if not (d/'policy.json').exists():continue
 policy=load(d/'policy.json');rows=rounds_at(R,policy)
 item={'policy':file(d/'policy.json'),'rounds':[]}
 if (d/'publication.json').exists():item['publication']=file(d/'publication.json')
 for row in rows:
  v={'sequence':row['sequence'],'request':file(row['directory']/'request.json')}
  for name in ('decision.json','publication.json','publication-intent.json'):
   if (row['directory']/name).exists():v[name]=file(row['directory']/name)
  item['rounds'].append(v)
 out['children'].append(item)
active=[x for x in out['registry']['value']['programs'] if x.get('enabled')]
out['programs']=[]
ids=set(r['request']['value']['task']['task_id'] for c in out['children'] for r in c['rounds'])
for ref in active:
 program=load(checked(R,ref))
 if program.get('sample_class','DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS')!='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS':continue
 try:
  state,evidence=program_runtime(program,R)
 except sqlite3.OperationalError as exc:
  state,evidence={'status':'PROBE_GAP','error_type':type(exc).__name__,'reason':str(exc),'subject_failure_proven':False},{}
 out['programs'].append({'reference':ref,'program':program,'state':state,'evidence':evidence})
 for trial in program['trials']:
  if program['program_id'].startswith('economic-loop-c01-governed') or 'supply' in program['program_id']:
   payload=load(checked(R,{'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']}));ids.add(payload['task_id'])
deadline=time.monotonic()+10
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
out['canonical_head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
out['canonical']=[];out['raw']=[]
for tid in sorted(ids):
 rows=c.execute("SELECT ledger_path,payload_json,commit_seq FROM outbox WHERE commit_seq>=4359 AND ledger_path IN (?,?) AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 101",(str(R/'14_ledgers/tasks.jsonl'),str(R/'14_ledgers/evidence_index.jsonl'),tid)).fetchall()
 if len(rows)>100:raise ValueError('bounded_history_limit')
 for ledger,text,seq in rows:
  item=json.loads(text);out['canonical'].append({'ledger':ledger,'commit_seq':seq,'value':item})
  if ledger.endswith('/evidence_index.jsonl') and item.get('evidence_type')=='deepseek_harness_real_research':
   name=item['stored_as']
   if Path(name).name!=name:raise ValueError('raw_path')
   p=R/'03_evidence/inbox'/name
   if p.stat().st_size>500000:raise ValueError('bounded_raw_size')
   raw=p.read_bytes()
   if sha(raw)!=item['content_sha256']:raise ValueError('raw_identity')
   out['raw'].append({'path':str(p),'sha256':sha(raw),'value':json.loads(raw)})
c.close()
review=N/'independent-review';out['review']={}
if review.exists():
 out['review']['inventory']=[{'name':p.name,'bytes':p.stat().st_size} for p in review.iterdir() if p.is_file()]
 for name in ('launch.json','process.json','exit.json','receipt.json','scope-decision.json','decision.json'):
  if (review/name).exists():out['review'][name]=file(review/name)
completion=N/'independent-review-completion'
out['review_completion']={name:file(completion/name) for name in ('exit.json','receipt.json') if (completion/name).exists()}
fs=os.statvfs(R);out['capacity']={'total':fs.f_blocks*fs.f_frsize,'available':fs.f_bavail*fs.f_frsize}
print(json.dumps(out))
'''
result=run('BASE='+repr(REMOTE+'/resume-governance-r9')+'\n'+code,90)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
path=save('resume-governance-r9/observations/'+stamp+'.json',result)
print(json.dumps({'artifact':str(path),'at':result['at'],'supply':result['supply_state']['value'],
 'worker':result['worker'],'canonical_head':result['canonical_head'],
 'programs':[{'id':x['program']['program_id'],'state':x['state'],'evidence_count':len(x['evidence'])} for x in result['programs']],
 'new_children':[{'id':x['policy']['value']['policy_id'],'rounds':[{'seq':r['sequence'],'task':r['request']['value']['task']['task_id'],'decision':r.get('decision.json',{}).get('value',{}).get('status')} for r in x['rounds']]} for x in result['children']],
 'review':result['review'].get('exit.json',{}).get('value','RUNNING_OR_UNOBSERVED')},ensure_ascii=False,indent=2))
