"""Bounded metadata-only discovery. No economic body, model or Hub write."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import zipfile
sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent
M = B.parents[1]
CONTEXT = M / 'private-download-20260914/context.py'
spec = importlib.util.spec_from_file_location('guarded_previous_transport', CONTEXT)
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)

def save(name, obj):
    raw = (json.dumps(obj, ensure_ascii=False, indent=2) + '\n').encode()
    p = B / name
    if p.exists():
        assert p.read_bytes() == raw
    else:
        with p.open('xb') as f:
            f.write(raw)
    return p

CODE = r'''
import datetime,hashlib,json,re,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';C=R/'09_configs/hermes'
o={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'candidate_paths':[],'knowledge_names':[]}
terms=r'knowledge|continuity|private.download|w118|paired.*118|defect|correction'
for root in [R/'04_reports',R/'14_ledgers',D,D/'knowledge']:
 for p in root.iterdir():
  if re.search(terms,p.name,re.I):
   st=p.stat();o['candidate_paths'].append({'path':str(p),'directory':p.is_dir(),'bytes':st.st_size,'mtime_ns':st.st_mtime_ns})
  if root==D/'knowledge':o['knowledge_names'].append({'name':p.name,'directory':p.is_dir(),'bytes':p.stat().st_size})
reg=R/'14_ledgers/canonical_delivery_registry_state.json';raw=reg.read_bytes();v=json.loads(raw)
o['registry']={'path':str(reg),'sha256':hashlib.sha256(raw).hexdigest(),'records':[r for r in v['deliveries'] if 'PRIVATE-DOWNLOAD' in r.get('delivery_id','').upper() or '20260914' in r.get('delivery_id','') or 'private-download-20260914' in r.get('manifest_path','')]}
db=sqlite3.connect((C/'state.db').as_uri()+'?mode=ro',uri=True,timeout=5);db.execute('pragma query_only=on');stop=time.monotonic()+15;db.set_progress_handler(lambda:int(time.monotonic()>stop),10000);head=db.execute('select max(id) from messages').fetchone()[0]
o['native_scope']={'head':head,'lower_exclusive':max(0,head-1200)};o['native_matches']=[]
need=['QF-DEFECT-KNOWLEDGE-PROJECTION-STATE-BOUND-20260914','QF-20260914-RESEARCH-CONTINUITY-CORRECTION-C1','PRIVATE-DOWNLOAD','6185813','d7259ea0']
for mid,sid,role,ts,content,calls in db.execute('select id,session_id,role,timestamp,content,tool_calls from messages where id>? and role in (?,?) order by id',(max(0,head-1200),'user','assistant')):
 text=(content or '')+'\n'+(calls or '');hits=[t for t in need if t in text]
 if hits:o['native_matches'].append({'id':mid,'session_id':sid,'role':role,'utc':datetime.datetime.fromtimestamp(ts,datetime.timezone.utc).isoformat(),'terms':hits,'content_sha256':hashlib.sha256((content or '').encode()).hexdigest(),'tool_calls_sha256':hashlib.sha256((calls or '').encode()).hexdigest(),'nonprotected_refs':sorted(set(re.findall(r'(?:/opt/quant-fabric/)?(?:04_reports|10_scripts|14_ledgers|15_hub_acceptance)/[A-Za-z0-9_./-]+',text)))[:25]})
db.close()
p=R/'09_configs/research_programs_v1.json';raw=p.read_bytes();o['program_registry']={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'value':json.loads(raw)}
cn=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);cn.execute('pragma query_only=on');stop=time.monotonic()+15;cn.set_progress_handler(lambda:int(time.monotonic()>stop),10000);head=cn.execute('select max(commit_seq) from outbox').fetchone()[0];o['canonical_head']=head
query="""select commit_seq,ordinal,ledger_path,json_extract(payload_json,'$.task_id'),json_extract(payload_json,'$.status'),json_extract(payload_json,'$.timestamp'),json_extract(payload_json,'$.claim_id'),json_extract(payload_json,'$.result_id'),json_extract(payload_json,'$.evidence_id') from outbox where commit_seq>? and (json_extract(payload_json,'$.task_id') like '%paired%118%' or json_extract(payload_json,'$.task_id') like '%paired%117%') order by commit_seq,ordinal"""
o['paired_metadata']=[dict(zip(['commit','ordinal','ledger','task_id','status','timestamp','claim_id','result_id','evidence_id'],r)) for r in cn.execute(query,(max(0,head-400),))];cn.close()
o['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();print(json.dumps(o,ensure_ascii=False))
'''

if __name__ == '__main__':
    p = Path('/Users/dengmingshan/Downloads/Codex_知识投影修复与平台报障_唯一任务包.zip')
    raw = p.read_bytes()
    with zipfile.ZipFile(p) as z:
        names = [i for i in z.infolist() if i.filename.startswith('00_')]
        assert len(names) == 1 and names[0].file_size < 16000
        task = z.read(names[0])
        save('owner-task-intake.json', {'zip_path':str(p),'zip_sha256':hashlib.sha256(raw).hexdigest(),'zip_bytes':len(raw),'task_member':names[0].filename,'task_sha256':hashlib.sha256(task).hexdigest(),'task_bytes':len(task),'task_text':task.decode(),'scope':'read-only governance sidecar only','transport_context':str(CONTEXT),'transport_context_sha256':hashlib.sha256(CONTEXT.read_bytes()).hexdigest()})
    result = c.run(CODE, 50)
    save('discovery.raw.json', result)
    print(json.dumps(result, ensure_ascii=False))
