"""Guarded read-only capture; all local output confined to grammar-r6."""
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

HERE=Path(__file__).resolve().parent
def sha(raw):return hashlib.sha256(raw).hexdigest()
def enc(v):return (json.dumps(v,sort_keys=True,ensure_ascii=True,indent=2)+'\n').encode()
def freeze(p,raw):
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():
        if p.read_bytes()!=raw:raise ValueError('immutable conflict:'+str(p))
        return
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.freeze-')
    try:
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        os.link(tmp,p)
    finally:os.unlink(tmp)

def main():
    sys.path.insert(0,str(HERE.parent));import context
    raw_path='/opt/quant-fabric/03_evidence/inbox/2026-09-20T01-06-37_local-01_563c7ad62a8d_deepseek_harness_real_research_local-01_20260920T010634Z.json'
    code='''
import base64,datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric')
files={}
paths=[R/'10_scripts'/n for n in ['research_development_supply_contract.py','deterministic_hypothesis_dsl.py','research_development_materializer.py','artifact_rebind_template.py']]
paths.extend([Path(%r),R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/supply-inputs/template.json'])
for p in paths:
 b=p.read_bytes();assert len(b)<2000000
 files[str(p)]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'base64':base64.b64encode(b).decode()}
reg=json.loads((R/'09_configs/research_programs_v1.json').read_bytes())
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'registry':reg,'production_writes':0}))
''' % raw_path
    out=context.run(code,60)
    records=[]
    for path,item in out.pop('files').items():
        raw=base64.b64decode(item.pop('base64'),validate=True)
        assert sha(raw)==item['sha256'] and len(raw)==item['bytes']
        name=Path(path).name
        target=HERE/('actual130.json' if path==raw_path else ('template.json' if name=='template.json' else 'preimage/'+name))
        freeze(target,raw);records.append(dict(item,path=path,local=str(target.relative_to(HERE))))
    assert sha((HERE/'actual130.json').read_bytes())=='cf0b96526b0c01297af817db1d664833af70147b44e9426af07ed44a418da072'
    out['files']=records
    freeze(HERE/'snapshot.json',enc(out))
    print(json.dumps({'at':out['at'],'files':records,'registry_keys':list(out['registry'])}))

if __name__=='__main__':main()
