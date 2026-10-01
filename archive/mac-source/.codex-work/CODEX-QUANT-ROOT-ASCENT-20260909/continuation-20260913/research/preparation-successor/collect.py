"""Fresh source/artifact metadata custody for preparation; no live writes."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent))
from run_challenge import SSH,PY,VERIFY

CODE=VERIFY+r'''
import datetime,hashlib,json,pathlib
R=pathlib.Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
names=['10_scripts/'+n for n in ('research_program_controller.py','research_artifact_revision_producer.py','research_artifact_publication.py','research_artifact_publication_state.py','research_artifact_transport.py','research_data_time_contract.py','safe_task_ingestion.py')]
names+=['11_packages/local-worker-client_windows_v1/'+n for n in ('local_worker_client.py','qf_research_cashflow.py','qf_native_execution_contract.py','qf_native_execution_artifact.py','qf_research_artifact_transport.py')]
names+=['11_packages/research_programs/carry-cashflow-development-20260909-v10/'+n for n in ('program.json','calendar_control.task.json','carry-cashflow-development-20260909-v10-calendar_control.contract.json')]
names+=['11_packages/local-worker-client_windows_v1_manifest.json']
for rel in names:
 p=R/rel
 if not p.is_file():out['files'][rel]={'missing':True};continue
 b=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'text':b.decode()}
out['artifact_source_module_names']=[p.name for p in (R/'10_scripts').iterdir() if any(s in p.name for s in ('research_artifact','funding','data_time'))]
out['artifact_registry_names']=[p.name for p in (R/'09_configs').iterdir() if 'research' in p.name and not p.is_dir()]
state=json.loads((R/'14_ledgers/research_artifact_publication_state.json').read_bytes())
out['published_bindings']=[{'binding_id':k,'manifest_filename':v.get('latest',{}).get('manifest_filename'),'bundle_filename':v.get('latest',{}).get('bundle_filename'),'manifest_sha256':v.get('latest',{}).get('manifest_sha256'),'source_hashes':v.get('source_hashes'),'requested_window':v.get('latest',{}).get('requested_window')} for k,v in state.get('bindings',{}).items()]
print(json.dumps(out))
'''

def main():
    r=subprocess.run(SSH+[PY+' -B -'],input=CODE,text=True,capture_output=True,timeout=50)
    if r.returncode:print(r.stderr);r.check_returncode()
    data=json.loads(r.stdout)
    with (B/'source-custody.json').open('x') as f:json.dump(data,f,indent=2)
    for rel,v in data['files'].items():
        if v.get('missing'):continue
        p=B/'source'/rel;p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('x') as f:f.write(v['text'])
        assert hashlib.sha256(p.read_bytes()).hexdigest()==v['sha256']
    print(json.dumps({'at':data['at'],'files':{k:v.get('sha256','MISSING') for k,v in data['files'].items()},
        'module_names':data['artifact_source_module_names'],'registry_names':data['artifact_registry_names']},indent=2))

if __name__=='__main__':main()
