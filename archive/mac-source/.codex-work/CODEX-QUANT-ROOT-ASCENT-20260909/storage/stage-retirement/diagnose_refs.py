#!/usr/bin/env python3
"""Read-only projection: only matching JSON key paths, never registry raw data."""
import hashlib
import json
from pathlib import Path
import socket
import urllib.request

identity = {'host':socket.gethostname()}
for k in ('region-id','instance-id','eipv4'):
    with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k, timeout=3) as r:
        identity[k] = r.read(256).decode().strip()
assert identity == {'host':'cloud-hub-01','region-id':'cn-hongkong','instance-id':'i-j6c5p1lit9c8w4oq4wlr','eipv4':'47.239.19.85'}
root = Path('/opt/quant-fabric')
stage = str(root/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade/candidate')
p = root/'14_ledgers/canonical_delivery_registry_state.json'
assert p.stat().st_size < 32*1024**2
raw = p.read_bytes()
data = json.loads(raw)
matches = []


def walk(value, path=(), parent=None):
    if isinstance(value, dict):
        for k,v in value.items():
            walk(v,path+(k,),value)
    elif isinstance(value, list):
        for i,v in enumerate(value):
            walk(v,path+(i,),parent)
    elif isinstance(value,str) and stage in value:
        safe = {k:v for k,v in (parent or {}).items() if k in
                ('status','classification','role','registry_role','canonical_accepted','canonical_revalidation_required',
                 'delivery_identity','registered_at','recorded_at','sha256','path','exists')
                and isinstance(v,(str,int,bool,type(None)))}
        matches.append({'key_path':path,'matching_value':value if value.startswith(stage) and len(value)<512
                        else '<embedded reference; bytes='+str(len(value.encode()))+'>',
                        'parent_keys':sorted((parent or {}).keys()),'safe_siblings':safe})


walk(data)
unknown = root/'03_evidence/inbox/2026-08-20T17-34-30_local-01_846613ccc63d_smoke_worker-auth-canary-local-01-55ad48a860f9_local-01.json'
assert unknown.stat().st_size < 1024**2
opaque = unknown.read_bytes()
print(json.dumps({'identity':identity,'registry_sha256':hashlib.sha256(raw).hexdigest(),
    'registry_bytes':len(raw),'match_count':len(matches),'matches':matches[:60],
    'unknown_evidence':{'path':str(unknown),'bytes':len(opaque),'sha256':hashlib.sha256(opaque).hexdigest(),
        'exact_stage_reference':stage.encode() in opaque,
        'mission_reference':b'CODEX-QUANT-ROOT-ASCENT-20260909' in opaque},'writes':False},indent=2))
