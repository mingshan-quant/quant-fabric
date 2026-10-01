"""Exact authorized nonprotected summaries and native metadata only."""
from discover import c, save
import json

CODE=r'''
import datetime,hashlib,json,re,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';C=R/'09_configs/hermes'
o={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'child_metadata':[],'native_flow':[]}
def capture(p,limit=65536):
 p=Path(p);p.relative_to(R);assert p.is_file() and not p.is_symlink();st=p.stat();assert st.st_size<=limit
 raw=p.read_bytes();o['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
for p in [R/'04_reports/defect_package_knowledge_projection_state_bound_20260914_R1.json',R/'04_reports/correction_negative_result_reconciliation_20260914_C1.json',R/'04_reports/paired_w118_real_economic_result_20260914_R1.json',R/'04_reports/hypothesis_closure_basis_sign_calibration_20260914_R1.json',R/'04_reports/successor_research_proposal_20260914_R1.json',D/'knowledge/delivery-checkpoint.json',D/'knowledge/latest_handoff.md']:
 if p.exists():capture(p)
for root in [D/'knowledge-closure-20260914-negative-result-to-successor',D/'knowledge-continuity-20260914-negative-to-successor']:
 for p in root.iterdir():
  o['child_metadata'].append({'path':str(p),'bytes':p.stat().st_size,'directory':p.is_dir()})
  if p.is_file() and p.suffix in ['.json','.md','.txt'] and p.stat().st_size<=32768:capture(p,32768)
p=R/'14_ledgers/canonical_delivery_registry_state.json';v=json.loads(p.read_bytes());row=next(r for r in v['deliveries'] if r.get('delivery_id')=='QF-20260914-PRIVATE-DOWNLOAD-SAME-ROOT-CLOSURE-R1')
capture(row['acceptance_evidence_path']);assert o['files'][-1]['sha256']==row['acceptance_evidence_sha256']
capture(row['manifest_path']);assert o['files'][-1]['sha256']==row['manifest_sha256']
o['accepted_registry_record']=row
p=R/'14_ledgers/research_program_state.json';st=p.stat();o['oversize_source_metadata']={'path':str(p),'bytes':st.st_size,'mtime_ns':st.st_mtime_ns,'body_read':False}
db=sqlite3.connect((C/'state.db').as_uri()+'?mode=ro',uri=True,timeout=5);db.execute('pragma query_only=on')
for mid,sid,role,ts,tool,calls,content in db.execute('select id,session_id,role,timestamp,tool_name,tool_calls,content from messages where id>=93001 and id<=93026 order by id'):
 rec={'id':mid,'session_id':sid,'role':role,'utc':datetime.datetime.fromtimestamp(ts,datetime.timezone.utc).isoformat(),'tool':tool,'content_sha256':hashlib.sha256((content or '').encode()).hexdigest()}
 if role=='user':rec['attachment_reference']=(content or '') if (content or '').startswith('[file:') and len(content)<1000 else None
 if calls:
  parsed=json.loads(calls);rec['tools']=[(tc.get('function',tc)).get('name') for tc in parsed];rec['tool_calls_sha256']=hashlib.sha256(calls.encode()).hexdigest()
 if role=='tool':
  try:
   obj=json.loads(content);rec['execution_metadata']={k:v for k,v in obj.items() if k in ['exit_code','status'] and isinstance(v,(str,int,bool))}
  except (ValueError,AttributeError):pass
 o['native_flow'].append(rec)
db.close()
j=json.loads((C/'cron/jobs.json').read_bytes())['jobs'];o['registry_observer_job']=[{k:v for k,v in r.items() if k in ['id','name','enabled','no_agent','script','last_run_at','last_status','next_run_at','state']} for r in j if r.get('id')=='d786d873fc34']
for p in [R/'10_scripts/observer_knowledge_projection.py',D/'offline-collaboration-20260911/existing_index_writer.py']:
 raw=p.read_bytes();text=raw.decode();o.setdefault('source_refs',[]).append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'lines':[{'line':i,'text':l[:350]} for i,l in enumerate(text.splitlines(),1) if re.search(r'INDEX|pending|outbox|queue|upload|STATE|research_program_state|65536|64 \* 1024',l,re.I)][:90]})
o['google_auth_presence_only']={'home':str(C),'values':{n:(C/n).exists() for n in ['google_token.json','google_client_secret.json']},'content_read':False,'no_google_call':True}
o['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();print(json.dumps(o,ensure_ascii=False))
'''
if __name__=='__main__':
    x=c.run(CODE,50);save('exact-summaries.raw.json',x)
    print(json.dumps({'at':x['ended_at'],'files':[{'path':f['path'],'bytes':f['bytes'],'sha256':f['sha256']} for f in x['files']],'oversize_source_metadata':x['oversize_source_metadata'],'source_refs':x['source_refs']},ensure_ascii=False))
