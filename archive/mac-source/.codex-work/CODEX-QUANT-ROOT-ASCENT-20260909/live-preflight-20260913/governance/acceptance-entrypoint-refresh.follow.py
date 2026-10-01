"""Read native hook source and exact nonsecret historical command metadata."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from context import run,save
CODE=r'''
from pathlib import Path
import datetime,hashlib,json,re,sqlite3,subprocess
R=Path('/opt/quant-fabric');H=R/'06_services/hermes/hermes-agent';C=R/'09_configs/hermes'
x={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[]}
for name in ['gateway/run_startup.py','gateway/hooks.py','hermes_cli/subcommands/gateway.py','hermes_cli/hooks.py']:
 p=H/name;assert p.is_file() and not p.is_symlink() and p.stat().st_size<900000
 raw=p.read_bytes();x['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
x['unix_listeners']=subprocess.check_output(['ss','-xlpn'],text=True)
c=sqlite3.connect((C/'state.db').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('pragma query_only=on')
x['historical_commands']=[]
for mid,calls in c.execute('select id,tool_calls from messages where id in (92594,92596,92598,92600,92602,92604,92607,92609,92611,92613,92615,92617,92619,92621) order by id'):
 for call in json.loads(calls or '[]'):
  f=call.get('function',call);args=f.get('arguments',{});args=json.loads(args) if isinstance(args,str) else args
  row={'message_id':mid,'call_id':call.get('id'),'function':f.get('name'),'arguments_sha256':hashlib.sha256(json.dumps(args,ensure_ascii=False).encode()).hexdigest()}
  p=args.get('path')
  if p:row['target_path_redacted_if_sensitive']='SENSITIVE_PATH_NOT_EXPORTED' if any(t in str(p).lower() for t in ['secret','token','credential','key.json','key.txt']) else p
  if f.get('name')=='terminal':
   command=args.get('command','');assert len(command)<12000
   if not any(t in command.lower() for t in ['token=','secret=','authorization:','api_key=','password=','bearer ']):row['command_source']=command
   else:row['command_source']='REDACTED_POTENTIAL_CREDENTIAL_LITERAL'
  elif f.get('name') in ['write_file','patch']:
   source=args.get('content',args.get('new_string',''))
   row['source_bytes']=len(source.encode());row['source_sha256']=hashlib.sha256(source.encode()).hexdigest()
   row['import_lines']=[line for line in source.splitlines() if line.startswith(('import ','from '))]
   row['acceptance_fields_mentioned']=[k for k in ['decision','schema_version','scope','manifest_sha256','p0_snapshot','p1_snapshot','p2_snapshot','signature_algorithm','signature'] if k in source]
   row['uses_hmac_new']='hmac.new' in source
  x['historical_commands'].append(row)
c.close();print(json.dumps(x))
'''
if __name__=='__main__':
    x=run(CODE,45);save('governance/acceptance-entrypoint-refresh.raw2.json',x)
    print(json.dumps({'at':x['at'],'files':[(r['path'],r['sha256']) for r in x['files']], 'unix_listeners':x['unix_listeners'],'historical_commands':x['historical_commands']},ensure_ascii=False))
