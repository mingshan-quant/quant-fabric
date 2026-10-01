"""Guarded Hub source/custody read only; writes snapshots solely beside this script."""
import base64
import importlib.util
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parents[1]
s = importlib.util.spec_from_file_location('c_readonly_context', C / 'context.py')
context = importlib.util.module_from_spec(s)
s.loader.exec_module(context)
CODE = r'''
import base64, datetime, hashlib, json, os, sys
from pathlib import Path
R=Path('/opt/quant-fabric')
def readonly(event,args):
 if event in {'subprocess.Popen','os.system'} or event.startswith('socket.'):
  raise RuntimeError('analysis_external_action_denied')
 if event=='open':
  mode,flags=args[1],args[2]
  if (isinstance(mode,str) and any(x in mode for x in 'wax+')) or (isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)):
   raise RuntimeError('analysis_write_denied')
sys.addaudithook(readonly)
names=['research_program_recovery.py','research_program_controller.py','original_export_custody.py',
       'original_export_consumer.py','original_export_repair.py','safe_task_ingestion.py']
files={}
for name in names:
 p=R/'10_scripts'/name
 if p.is_file():
  raw=p.read_bytes()
  if len(raw)>1000000: raise ValueError('source_size')
  files[str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
W=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/worker-publication/targets/v130/stage-v130'
for name in ['qf_original_export_recovery.py','qf_original_export_audit.py','qf_research_cashflow.py','local_worker_client.py']:
 p=W/name
 if p.is_file():
  raw=p.read_bytes()
  if len(raw)>4000000: raise ValueError('worker_source_size')
  files[str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
related=[p.name for p in (R/'10_scripts').iterdir() if p.is_file() and any(x in p.name for x in ('export','repair','recovery','cashflow','parser'))]
state=R/'14_ledgers/latest_node_state.json'
node=json.loads(state.read_bytes()).get('workers',{}).get('local-01',{})
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'related_script_names':sorted(related),
     'worker':{k:node.get(k) for k in ['timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','runtime_instance_id']},
     'scope':'GUARDED_HUB_READ_ONLY_NO_OPERATIONAL_FUNCTION_IMPORT_OR_CALL'}
print(json.dumps(out))
'''
result = context.run(CODE, 60)
stamp = result['at'].replace(':', '').replace('-', '').replace('+', '_')
out = HERE / ('hub-source-' + stamp)
out.mkdir(parents=True, exist_ok=False)
for remote, record in result['files'].items():
    relative = Path(remote).relative_to('/opt/quant-fabric')
    target = out / 'snapshot' / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(record.pop('base64'), validate=True)
    import hashlib
    if hashlib.sha256(raw).hexdigest() != record['sha256']:
        raise ValueError('snapshot_hash')
    with target.open('xb') as stream:
        stream.write(raw)
    record['local'] = str(target)
with (out / 'receipt.json').open('x') as stream:
    json.dump(result, stream, indent=2)
print(json.dumps({'directory':str(out),**result},indent=2))
