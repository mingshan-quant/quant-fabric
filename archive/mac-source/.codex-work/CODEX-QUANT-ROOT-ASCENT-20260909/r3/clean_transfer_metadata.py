"""Remove only this delivery's AppleDouble transfer sidecars after recording identity."""
from pathlib import Path
import hashlib,json
from datetime import datetime,timezone
import sys
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent));from deploy_api_pin_guard import host_identity,record,sha
host=host_identity();rows=[]
for p in (D/'r3').rglob('._*'):
    if p.is_symlink() or not p.is_file() or p.stat().st_size>65536:continue
    raw=p.read_bytes()
    if raw[:4]!=b'\x00\x05\x16\x07':continue
    sibling=p.with_name(p.name[2:])
    if not sibling.exists():continue
    rows.append({'path':str(p),'size':len(raw),'sha256':sha(raw),'reason':'APPLEDOUBLE_TRANSFER_METADATA_NOT_APPLICATION_INPUT','paired_object':str(sibling)})
out=D/'r3'/('transfer-cleanup-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
record(out,{'host':host,'scope':'THIS_R3_TRANSFER_ONLY','planned':rows,'raw_economic_or_canonical_deleted':False})
for r in rows:
    p=Path(r['path']);assert sha(p.read_bytes())==r['sha256'];p.unlink()
record(out.with_suffix('.receipt.json'),{'deleted_files':len(rows),'logical_bytes':sum(r['size'] for r in rows),'manifest':str(out)})
print(json.dumps({'files':len(rows),'logical_bytes':sum(r['size'] for r in rows),'manifest':str(out)}))
