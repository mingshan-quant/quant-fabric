"""Read source identity and native function proof only; no live API invocation."""
import json
from pathlib import Path
import subprocess

HERE=Path(__file__).resolve().parent
REMOTE=r'''
import ast,datetime,hashlib,json
from pathlib import Path
p=Path('/opt/quant-fabric/06_services/cloud-hub-api/main.py'); raw=p.read_bytes(); source=raw.decode()
sha=hashlib.sha256(raw).hexdigest(); assert sha=='ee31e46c8af33d40897c57b0c15ffb640fc6c71971f22f88c5ee4ed74bbbd780'
names={'task_claim','claim_task_atomically','latest_node_state','latest_node_record','parse_worker_version','task_worker_version_state'}
print(json.dumps({'read_only':True,'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'path':str(p),'sha256':sha,
 'functions':[{'name':n.name,'start_line':n.lineno,'end_line':n.end_lineno,'source':ast.get_source_segment(source,n)}
 for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name in names]}))
'''

if __name__=='__main__':
    p=subprocess.run(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no','-o','ConnectTimeout=8',
        '-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
        input=REMOTE,text=True,capture_output=True,timeout=20)
    if p.returncode:raise RuntimeError(p.stderr[-1000:])
    result=json.loads(p.stdout); (HERE/'LIVE_READBACK.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='functions'}))
