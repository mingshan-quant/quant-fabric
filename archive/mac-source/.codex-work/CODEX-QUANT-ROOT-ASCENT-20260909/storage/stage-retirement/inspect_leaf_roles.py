import json
from pathlib import Path
import socket
import urllib.request

identity={'host':socket.gethostname()}
for key in ('region-id','instance-id','eipv4'):
    with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+key,timeout=3) as r:
        identity[key]=r.read(256).decode().strip()
assert identity=={'host':'cloud-hub-01','region-id':'cn-hongkong','instance-id':'i-j6c5p1lit9c8w4oq4wlr','eipv4':'47.239.19.85'}
root=Path('/opt/quant-fabric')
target=root/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade/candidate'
out={'identity':identity,'candidate_exists':target.is_dir(),'referrers':[]}
needle='2026-08-20T17-34-30_local-01_846613ccc63d_smoke_worker-auth-canary-local-01-55ad48a860f9_local-01.json'
for name in ('v8_deepseek_harness_formal_capability_v61_revalidation_20260820.manifest.json',
             'v8_deepseek_harness_formal_capability_v61_revalidation_topology_filtered_20260820.manifest.json'):
    p=root/'04_reports'/name
    assert p.stat().st_size<8*1024**2
    data=json.loads(p.read_bytes())
    found=[]
    def walk(v,key=()):
        if isinstance(v,dict):
            for k,x in v.items():walk(x,key+(k,))
        elif isinstance(v,list):
            for i,x in enumerate(v):walk(x,key+(i,))
        elif isinstance(v,str) and needle in v:found.append(key)
    walk(data)
    out['referrers'].append({'path':str(p),'matching_key_paths':found,'top_keys':list(data)[:30]})
print(json.dumps(out,indent=2))
