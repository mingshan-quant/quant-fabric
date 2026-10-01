"""Exact session metadata/tool provenance plus current governance references, read only."""
import json
import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import run, save

CODE = r'''
import datetime,hashlib,json,re,sqlite3,time,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');C=R/'09_configs/hermes';H=R/'06_services/hermes/hermes-agent'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'messages':[],'files':[]}
def digest(raw):return hashlib.sha256(raw).hexdigest()
def cap(p,kind='json'):
 p=Path(p);p.relative_to(R);assert p.is_file() and not p.is_symlink() and p.stat().st_size<500000
 raw=p.read_bytes();item={'path':str(p),'sha256':digest(raw),'bytes':len(raw)}
 if kind=='json':item['value']=json.loads(raw)
 out['files'].append(item);return item
conn=sqlite3.connect((C/'state.db').as_uri()+'?mode=ro',uri=True,timeout=5);conn.execute('pragma query_only=on')
stop=time.monotonic()+20;conn.set_progress_handler(lambda:int(time.monotonic()>stop),10000);conn.execute('BEGIN')
sid='20260713_095816_b6be3838'
cols=['id','source','started_at','ended_at','end_reason','parent_session_id','handoff_state','handoff_platform','profile_name','archived','hidden','last_activity_at','last_activity_provenance']
out['session']=dict(zip(cols,conn.execute('select '+','.join(cols)+' from sessions where id=?',(sid,)).fetchone()))
for mid,role,ts,tool,calls,content in conn.execute('select id,role,timestamp,tool_name,tool_calls,content from messages where session_id=? and id>=92930 and id<=92999 order by id',(sid,)):
 content=content or '';r={'id':mid,'role':role,'timestamp':ts,'utc':datetime.datetime.fromtimestamp(ts,datetime.timezone.utc).isoformat(),'tool_name':tool,'content_sha256':digest(content.encode()),'content_bytes':len(content.encode())}
 if role=='user':
  # Owner task text only; refusal to export accidental credential-shaped input.
  assert len(content)<14000
  sensitive=bool(re.search(r'(?i)(?:api[_-]?key|password|access[_-]?token|secret)\s*[:=]\s*\S+',content))
  r['request_text']=None if sensitive else content;r['redacted_sensitive_pattern']=sensitive
 if calls:
  r['tool_calls_sha256']=digest(calls.encode());parsed=json.loads(calls)
  if isinstance(parsed,dict):parsed=[parsed]
  r['calls']=[]
  for tc in parsed:
   f=tc.get('function',tc);args=f.get('arguments',{})
   if isinstance(args,str):args=json.loads(args)
   text=json.dumps(args,ensure_ascii=False)
   r['calls'].append({'id':tc.get('id'),'function':f.get('name'),'argument_keys':list(args) if isinstance(args,dict) else [],'arguments_sha256':digest(text.encode()),'control_markers':[t for t in ['hub_canonical_accept.py','canonical_delivery_registry.py','--apply','--consume','hmac.new','write_text','native','approval','research_program_controller','allocation','authorize','reopen'] if t in text], 'paths':sorted(set(re.findall(r'/opt/quant-fabric/(?:10_scripts|04_reports|15_hub_acceptance|11_packages|14_ledgers)/[A-Za-z0-9_./-]+',text)))[:40]})
 if role=='tool':
  try:
   val=json.loads(content)
   if isinstance(val,dict):r['return_metadata']={k:val[k] for k in ['exit_code','returncode','error','success','session_id','status','process_id'] if k in val and isinstance(val[k],(str,int,bool,type(None))) and len(str(val[k]))<240}
  except ValueError:pass
  r['result_markers']=[t for t in ['ACCEPTED_WITH_NOTES','ACCEPTED','CANONICAL_ACCEPTED','PAIRED_PROGRAM','AUTHORIZED','permission','approval','timed out','Permission denied','OWNER_GRANTED','remaining_attempts','NATIVE_TIMEOUT'] if t in content]
 out['messages'].append(r)
conn.close()
reg=cap(R/'09_configs/research_programs_v1.json')['value']
entries=reg.get('programs',[])
if isinstance(entries,dict):entries=list(entries.values())
for e in entries:
 if not isinstance(e,dict):continue
 path=e.get('path') or e.get('program_path')
 if path and ('paired-620b42b9e73a15f4-w117' in path):
  p=Path(path);p=p if p.is_absolute() else R/p
  obj=cap(p)['value'];out['program_registry_entry']=e
  # Exact file references only, never credential material or generic directory walk.
  refs=[]
  def walk(x):
   if isinstance(x,dict):
    for k,v in x.items():
     if isinstance(v,str) and k.endswith(('path','file')) and any(t in k.lower() for t in ['grant','allocation','reopen','intent']):refs.append(v)
     else:walk(v)
   elif isinstance(x,list):
    for v in x:walk(v)
  walk(obj)
  out['governance_declared_refs']=refs
  for ref in sorted(set(refs)):
   q=Path(ref);q=q if q.is_absolute() else R/q
   if q.is_file() and q.suffix=='.json' and not any(s in q.parts for s in ['secrets','credentials']):cap(q)
out['service']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','Id','-p','ActiveState','-p','SubState','-p','MainPID','-p','NRestarts','-p','FragmentPath'],text=True)
out['listeners']=subprocess.check_output(['ss','-ltnp'],text=True)
out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
print(json.dumps(out,ensure_ascii=False))
'''
if __name__ == '__main__':
    result = run(CODE, 55)
    save('governance-sidecar/native-flow-and-governance.json', result)
    print(json.dumps(result, ensure_ascii=False))
