"""Observe exact R2/R3 identity discovery and file custody; never refresh/ACK/accept."""
from datetime import datetime,timezone
import hashlib,json
from pathlib import Path
import sys
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909');ROOT=D.parents[1]
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent));from deploy_api_pin_guard import host_identity,record,sha
host=host_identity();now=datetime.now(timezone.utc)
state=json.loads((ROOT/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
def observe(path,expected):
    assert sha(path.read_bytes())==expected
    manifest=json.loads(path.read_bytes());bad=[]
    for x in manifest['files']:
        try:good=sha(Path(x['path']).read_bytes())==x['sha256']
        except OSError:good=False
        if not good:bad.append(x['path'])
    rows=[r for r in state.get('deliveries',[]) if r.get('manifest_sha256')==expected]
    safe=[]
    for r in rows:
        d={k:r.get(k) for k in ('delivery_identity','manifest_id','manifest_sha256','registry_role','status','canonical_accepted','acceptance_evidence_path','acceptance_evidence_sha256','supersedes_delivery_identity')}
        d['notification_ack']=r.get('delivery_identity') in state.get('notified_delivery_identities',[])
        safe.append(d)
    return {'manifest':str(path),'sha256':expected,'file_count':len(manifest['files']),'mismatches':bad,'registry_matches':safe,'not_found_is_not_acceptance':True}
value={'host':host,'observed_at':now.isoformat(),'read_only':True,'independent_acceptance':False,
       'r2':observe(D/'closure_R2_manifest.json','96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469'),
       'r3':observe(D/'r3/operating_delivery_manifest.json','ecb148b53eca9f655beaa9d4ad54618cd8f84ad046fe7943d40975cc994aaf24')}
out=D/'r3'/('postfreeze-readback-'+now.strftime('%Y%m%dT%H%M%SZ')+'.json');record(out,value)
print(json.dumps({'receipt':str(out),'sha256':sha(out.read_bytes()),**value}))
