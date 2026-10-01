"""Bounded source/receipt and invocation evidence, without running consumers."""
import json
from pathlib import Path
from read_proof import HERE, context

CODE = r'''
import datetime,hashlib,json,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');M=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
o={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for rel in ['10_scripts/mission_live_facts.py',
 '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/native-publication/publication-state.json']:
    p=R/rel;assert p.stat().st_size<=180000
    b=p.read_bytes();o['files'][rel]={'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode()}
o['observer_units']=subprocess.check_output(['systemctl','list-units','--all','*observer*','--no-pager'],text=True,timeout=10)
o['observer_timers']=subprocess.check_output(['systemctl','list-timers','--all','*observer*','--no-pager'],text=True,timeout=10)
p=R/'09_configs/hermes/cron/jobs.json'
if p.exists():
    raw=p.read_bytes();assert len(raw)<=2*1024*1024
    data=json.loads(raw)
    o['observer_jobs']=[{k:r.get(k) for k in ('id','name','enabled','schedule','last_run_at','next_run_at','last_status')}
        for r in data.get('jobs',[]) if 'observer' in str(r.get('name','')).lower()]
print(json.dumps(o))
'''

if __name__ == "__main__":
    r = context.run(CODE, limit=45)
    for rel, row in r["files"].items():
        p = HERE / "snapshot" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("x") as handle:
            handle.write(row["text"])
    r["files"] = {k:{"sha256":v["sha256"]} for k,v in r["files"].items()}
    with (HERE / "consumer-source-read.json").open("x") as handle:
        json.dump(r, handle, indent=2)
    print(json.dumps(r, indent=2))
