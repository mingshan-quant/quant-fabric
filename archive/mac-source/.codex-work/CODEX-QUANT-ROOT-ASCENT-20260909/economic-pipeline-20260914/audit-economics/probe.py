"""Fixed read-only economic/authority audit probes through the existing guard."""
import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

H = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("economic_audit_guard", H.parent / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)

INVENTORY = r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
def meta(p):
 s=p.stat();return {'path':str(p),'bytes':s.st_size,'modified_ns':s.st_mtime_ns}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True}
out['ledgers']=[meta(p) for p in sorted((R/'14_ledgers').iterdir()) if p.is_file() and any(t in p.name.lower() for t in ('research','econom','budget','allocation','grant','hypothesis','opportunity','discovery','negative','failure','iigr'))]
out['scripts']=[meta(p) for p in sorted((R/'10_scripts').iterdir()) if p.is_file() and any(t in p.name.lower() for t in ('research','economic','budget','allocation','hypothesis','opportunity','discovery','paired','program'))]
out['reports']=[meta(p) for p in sorted((R/'04_reports').iterdir()) if p.is_file() and '20260914' in p.name and any(t in p.name.lower() for t in ('economic','research','bottleneck','ticket','ascent','pipeline'))]
out['mission_directories']=[p.name for p in sorted(D.iterdir()) if p.is_dir() and any(t in p.name for t in ('paired','economic','research','program','budget','authorization','governance','source','plan'))]
for name,p in [('root',R/'00_root_seed/current_root_package.json'),('mission',D/'MISSION.md')]:
 raw=p.read_bytes();out[name]={'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON')
out['canonical_head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
out['ledger_counts']=[{'path':p,'events':n,'first_commit':lo,'last_commit':hi} for p,n,lo,hi in c.execute('SELECT ledger_path,COUNT(*),MIN(commit_seq),MAX(commit_seq) FROM outbox GROUP BY ledger_path')]
c.close()
print(json.dumps(out,ensure_ascii=False))
'''


def capture(label, code, limit=120):
    value = context.run(code, limit)
    raw = (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = H / (label + "-" + stamp + ".json")
    with path.open("xb") as stream:
        stream.write(raw)
    print(json.dumps({"path":str(path),"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}))
    return value


if __name__ == '__main__':
    if sys.argv[1:] != ['inventory']:
        raise SystemExit('Only the fixed inventory probe is exposed')
    capture('inventory', INVENTORY)
