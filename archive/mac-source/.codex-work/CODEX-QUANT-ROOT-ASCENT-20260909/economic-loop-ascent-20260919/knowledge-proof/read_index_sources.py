"""Read indexed knowledge inputs and locate the existing observer run receipt."""
import json
from read_proof import HERE, context

CODE = r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');M=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
o={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'cron_names':{}}
index=json.loads((M/'knowledge/delivery-checkpoint.json').read_bytes())
for entry in index['entries']:
    if entry['role']=='native_approval':continue
    rel=Path(entry['path']);assert not rel.is_absolute() and '..' not in rel.parts and rel.parts[0].startswith('knowledge-closure-')
    p=M/rel;assert p.is_file() and not p.is_symlink() and p.stat().st_size<=65536
    raw=p.read_bytes();actual=hashlib.sha256(raw).hexdigest();assert actual==entry['sha256']
    o['files'][str(p.relative_to(R))]={'sha256':actual,'bytes':len(raw),'role':entry['role'],'text':raw.decode()}
base=R/'09_configs/hermes/cron'
for p in [base,base/'output',base/'outputs',base/'runs']:
    if p.is_dir():
        rows=sorted(p.iterdir(),key=lambda q:q.stat().st_mtime,reverse=True)[:15]
        o['cron_names'][str(p.relative_to(R))]=[{'name':q.name,'directory':q.is_dir(),'bytes':q.stat().st_size} for q in rows]
print(json.dumps(o))
'''

if __name__ == "__main__":
    r = context.run(CODE, limit=40)
    for rel,row in r["files"].items():
        p=HERE/"snapshot"/rel
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open("x") as h:
            h.write(row["text"])
    r["files"]={k:{a:b for a,b in v.items() if a!="text"} for k,v in r["files"].items()}
    with (HERE/"index-source-read.json").open("x") as h:
        json.dump(r,h,indent=2)
    print(json.dumps(r,indent=2))
