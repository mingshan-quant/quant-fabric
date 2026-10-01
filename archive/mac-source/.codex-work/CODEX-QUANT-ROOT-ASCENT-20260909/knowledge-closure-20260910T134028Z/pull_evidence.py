"""Download explicit post-publication evidence; never start a consumer or reviewer."""
import base64,json,subprocess,shlex
from pathlib import Path
A=Path(__file__).resolve().parent
program=r'''
import base64,json,sys
from pathlib import Path
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909');A=D/'knowledge-closure-20260910T134028Z'
sys.path.insert(0,'/opt/quant-fabric/10_scripts');import observer_knowledge_projection as k
out={}
with k.writer(D/'knowledge'):
    k.current_publication(D/'knowledge')
    for n in ('deployment_receipt.json','final_reference_receipt.json','supporting_manifest.json','MISSION.preimage.md','MISSION.successor.md'):
        out[n]=base64.b64encode((A/n).read_bytes()).decode()
    out['hub-latest.md']=base64.b64encode((D/'knowledge/latest_handoff.md').read_bytes()).decode()
print(json.dumps(out))
'''
cmd=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(program)]
p=subprocess.run(cmd,capture_output=True,timeout=40,check=True)
out=json.loads(p.stdout)
for n,b in out.items():
    raw=base64.b64decode(b)
    if (A/n).exists():assert (A/n).read_bytes()==raw
    else:
        with (A/n).open('xb') as f:f.write(raw)
before=(A/'MISSION.preimage.md').read_bytes();after=(A/'MISSION.successor.md').read_bytes()
assert (A.parent/'MISSION.md').read_bytes() in (before,after)
(A.parent/'MISSION.md').write_bytes(after)
print(json.dumps({'files':list(out),'mission_synced':True}))
