"""Final bounded metadata/source cut, no runtime calls or governance mutation."""
import json
import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import run, save

CODE = r'''
import datetime,hashlib,json,re,sqlite3,subprocess,time
from pathlib import Path
R=Path('/opt/quant-fabric');H=R/'06_services/hermes/hermes-agent';C=R/'09_configs/hermes'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sources':[],'files':[]}
def hashb(b):return hashlib.sha256(b).hexdigest()
def snippet(p,ranges):
 p=Path(p)
 if not p.is_file():out['sources'].append({'path':str(p),'exists':False});return
 raw=p.read_bytes();lines=raw.decode().splitlines()
 out['sources'].append({'path':str(p),'sha256':hashb(raw),'bytes':len(raw),'ranges':[{'start':a,'end':b,'text':'\n'.join(lines[a-1:b])} for a,b in ranges]})
snippet(H/'tools/approval.py',[(1063,1165)])
snippet(H/'tools/code_execution_tool.py',[(659,716)])
snippet(H/'gateway/control_socket.py',[(1,100)])
snippet(C/'scripts/canonical_delivery_notification_dispatch.py',[(232,252)])
snippet(H/'gateway/platforms/qqbot.py',[(1,65)])
snippet(R/'10_scripts/paired_research_contract.py',[(272,328),(350,374),(398,430)])
snippet(R/'10_scripts/research_program_controller.py',[(1,55)])
p=R/'11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w117/program.json';program=json.loads(p.read_bytes())
tp=R/program['trials'][0]['task_payload_path'];raw=tp.read_bytes();assert hashb(raw)==program['trials'][0]['task_payload_sha256'];task=json.loads(raw)
out['task_template']={'path':str(tp),'sha256':hashb(raw),'task_id':task.get('task_id'),'params':{k:v for k,v in task.get('params',{}).items() if k in ['paired_execution','require_cashflow_worker_identity','research_semantic_sha256','paired_input']}}
rp=Path(program['paired_governance']['reopen']['path']);ro=json.loads(rp.read_bytes());ref=ro['source_receipt'];p=Path(ref['path']);raw=p.read_bytes();assert hashb(raw)==ref['sha256']
out['files'].append({'path':str(p),'sha256':hashb(raw),'text':raw.decode()})
cn=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);cn.execute('PRAGMA query_only=ON');stop=time.monotonic()+15;cn.set_progress_handler(lambda:int(time.monotonic()>stop),10000);cn.execute('BEGIN')
head=cn.execute('select max(commit_seq) from outbox').fetchone()[0];out['canonical_head']=head;out['canonical_records']=[]
tid=task['task_id'];aid='owner-alloc-paired-620b42b9e73a15f4-117-1'
for seq,ordn,ledger,raw in cn.execute('select commit_seq,ordinal,ledger_path,payload_json from outbox where commit_seq>? order by commit_seq,ordinal',(max(0,head-250),)):
 if tid not in raw and aid not in raw:continue
 o=json.loads(raw);out['canonical_records'].append({'commit_seq':seq,'ordinal':ordn,'ledger_path':ledger,'payload_sha256':hashb(raw.encode()),'metadata':{k:v for k,v in o.items() if k in ['task_id','record_id','result_id','evidence_id','claim_id','worker_id','worker_generation','status','event','event_type','record_type','timestamp','created_at','updated_at','allocation_id','charged_attempts','remaining_allocation','result','details'] and not isinstance(v,(dict,list))},'content_top_keys':sorted(o)})
assert len(out['canonical_records'])<120
cn.close()
for p in [R/'14_ledgers/research_program_state.json']:
 raw=p.read_bytes();obj=json.loads(raw);matches=[]
 def find(x,path):
  if isinstance(x,dict):
   if any(v==program['program_id'] for v in x.values() if isinstance(v,str)):matches.append({'jsonpath':path,'value':x});return
   for k,v in x.items():
    if k==program['program_id']:matches.append({'jsonpath':path+'/'+k,'value':v})
    else:find(v,path+'/'+k)
  elif isinstance(x,list):
   for i,v in enumerate(x):find(v,path+'/'+str(i))
 find(obj,'');out['program_state']={'path':str(p),'sha256':hashb(raw),'matches':matches}
listener=subprocess.check_output(['ss','-ltnp'],text=True)
out['listener_processes']=[]
for pid in sorted(set(re.findall(r'pid=(\d+)',listener))):
 pp=Path('/proc')/pid
 argv=(pp/'cmdline').read_bytes().split(b'\x00');safe=[]
 for i,a in enumerate(argv):
  s=a.decode(errors='replace')
  if i==0 or s.startswith('-') or (s.startswith('/opt/quant-fabric/') and s.endswith(('.py','/python','/python3','/uvicorn'))):safe.append(s)
 out['listener_processes'].append({'pid':pid,'exe':str((pp/'exe').resolve()),'cwd':str((pp/'cwd').resolve()),'argument_shape':safe})
out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();print(json.dumps(out,ensure_ascii=False))
'''
if __name__ == '__main__':
    result = run(CODE, 55)
    save('governance-sidecar/final-bounds.json', result)
    print(json.dumps(result, ensure_ascii=False))
