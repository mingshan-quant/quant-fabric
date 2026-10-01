"""Read-only native ingress provenance; no HTTP calls, models or credential reads."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from context import run,save

CODE=r'''
from pathlib import Path
import datetime,hashlib,json,re,sqlite3,subprocess
R=Path('/opt/quant-fabric');H=R/'06_services/hermes/hermes-agent';C=R/'09_configs/hermes'
out={'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[]}
def capture(p):
 p=Path(p);p.relative_to(R);assert p.is_file() and not p.is_symlink() and p.stat().st_size<900000
 raw=p.read_bytes();out['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
out['service']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','Id','-p','ActiveState','-p','SubState','-p','MainPID','-p','NRestarts','-p','FragmentPath'],text=True)
pid=next(line.split('=',1)[1] for line in out['service'].splitlines() if line.startswith('MainPID='))
out['current_process']={'pid':int(pid),'exe':str((Path('/proc')/pid/'exe').resolve()),'cwd':str((Path('/proc')/pid/'cwd').resolve())}
out['listeners']=subprocess.check_output(['ss','-ltnp'],text=True)
g=C/'gateway_state.json';raw=g.read_bytes();out['gateway']={'path':str(g),'sha256':hashlib.sha256(raw).hexdigest(),'state':json.loads(raw)}
out['source_candidates']=subprocess.run(['grep','-rlE','--include=*.py',r'accept_hooks|hooks_server|/hooks|--accept-hooks',str(H/'gateway'),str(H/'hermes_cli')],capture_output=True,text=True,timeout=10).stdout.splitlines()
for p in [H/'gateway/run.py',H/'gateway/run_inbound.py',C/'scripts/canonical_delivery_notification_dispatch.py']:
 if p.is_file():capture(p)
reg=R/'14_ledgers/canonical_delivery_registry_state.json';raw=reg.read_bytes();obj=json.loads(raw)
out['registry']={'path':str(reg),'sha256':hashlib.sha256(raw).hexdigest(),'records':[r for r in obj['deliveries'] if any(t in str(r.get('delivery_id','')) for t in ['20260913-PAIRED','LIVE-PREFLIGHT'])]}
for row in out['registry']['records']:
 if row.get('canonical_accepted') and row.get('acceptance_evidence_path'):capture(row['acceptance_evidence_path'])
conn=sqlite3.connect((C/'state.db').as_uri()+'?mode=ro',uri=True,timeout=5);conn.execute('pragma query_only=on');conn.execute('BEGIN')
sid='20260713_095816_b6be3838';out['prior_native_flow']=[]
for mid,role,ts,tool,calls,content in conn.execute('select id,role,timestamp,tool_name,tool_calls,content from messages where session_id=? and id>=92582 and id<92626 order by id',(sid,)):
 row={'id':mid,'role':role,'timestamp':ts,'tool_name':tool,'content_sha256':hashlib.sha256((content or '').encode()).hexdigest(),'content_bytes':len((content or '').encode())}
 if calls:
  row['tool_calls_sha256']=hashlib.sha256(calls.encode()).hexdigest()
  try:parsed=json.loads(calls)
  except (ValueError,TypeError):parsed=[];row['parse_error']=True
  if isinstance(parsed,dict):parsed=[parsed]
  row['calls']=[]
  for tc in parsed:
   f=tc.get('function',tc);args=f.get('arguments',{})
   if isinstance(args,str):
    try:args=json.loads(args)
    except ValueError:args={'unparsed':True}
   rendered=json.dumps(args,ensure_ascii=False)
   marks=['hub_canonical_accept.py','canonical_delivery_registry.py','paired_readiness_acceptance','paired_ready_independent_accept','hmac.new','signing','signature','write_text','consume','--apply']
   row['calls'].append({'id':tc.get('id'),'function':f.get('name'),'argument_keys':list(args) if isinstance(args,dict) else [],'arguments_sha256':hashlib.sha256(rendered.encode()).hexdigest(),'control_markers':[t for t in marks if t in rendered],
    'nonsecret_control_path_refs':sorted(set(re.findall(r'/opt/quant-fabric/(?:10_scripts|04_reports|15_hub_acceptance)/[A-Za-z0-9_./-]+',rendered)))[:30]})
 if role=='tool':
  try:
   parsed=json.loads(content)
   if isinstance(parsed,dict):row['return_metadata']={k:parsed[k] for k in ['exit_code','returncode','error','success','session_id'] if k in parsed and not isinstance(parsed[k],(dict,list)) and len(str(parsed[k]))<200}
  except (ValueError,TypeError):pass
 out['prior_native_flow'].append(row)
assert len(out['prior_native_flow'])<80
head=conn.execute('select max(id) from messages').fetchone()[0] or 0
terms=['QF-DEFECT-PAIRED-LIVE-PREFLIGHT-20260913','live-preflight-20260913']
out['successor_intake_matches']=[]
for mid,session,ts,content in conn.execute('select id,session_id,timestamp,content from messages where id>? and role=? order by id',(max(0,head-4000),'user')):
 hits=[t for t in terms if t in (content or '')]
 if hits:out['successor_intake_matches'].append({'message_id':mid,'session_id':session,'timestamp':ts,'terms':hits,'content_sha256':hashlib.sha256((content or '').encode()).hexdigest()})
out['message_scope']={'head':head,'exclusive_lower':max(0,head-4000),'role':'user','truncated':False}
conn.close()
out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
print(json.dumps(out))
'''
if __name__=='__main__':
    x=run(CODE,65);save('governance/acceptance-entrypoint-refresh.raw1.json',x)
    print(json.dumps({'cutoff':x['ended_at'],'source_candidates':x['source_candidates'],'service':x['service'],'listeners':x['listeners'],'prior_flow':x['prior_native_flow'],'successor_matches':x['successor_intake_matches']},ensure_ascii=False))
