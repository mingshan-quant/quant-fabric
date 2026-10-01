"""Bounded guarded read-only source audit. Never invokes governance functions."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('authority_guarded_context', B.parent / 'context.py')
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


def save(name, raw):
    p = B / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        assert p.read_bytes() == raw, str(p)
    else:
        with p.open('xb') as f:
            f.write(raw)


CODE = r'''
import datetime,hashlib,json,re
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'names':{},'files':[]}
for parent in ['10_scripts','09_configs','14_ledgers']:
 out['names'][parent]=[p.name for p in (R/parent).iterdir() if re.search(r'research.*(?:program|budget|govern|alloc)|(?:budget|alloc).*research|owner.*grant',p.name,re.I)]
paths=['10_scripts/research_program_controller.py','10_scripts/paired_research_contract.py','09_configs/research_programs_v1.json','00_root_seed/current_root_package.json','04_reports/economic_bottleneck_and_ticket_mechanism_20260914_R1.json']
for rel in paths:
 p=R/rel
 if not p.exists():out['files'].append({'path':str(p),'missing':True});continue
 assert not p.is_symlink() and p.is_file() and p.stat().st_size<=400000,rel
 raw=p.read_bytes();out['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();print(json.dumps(out))
'''

if __name__ == '__main__':
    out = c.run(CODE, 45)
    save('fresh-authority.raw.json', (json.dumps(out, ensure_ascii=False, indent=2)+'\n').encode())
    for row in out['files']:
        if row.get('text') is not None and row['path'].endswith('.py'):
            save('source/' + Path(row['path']).name, row['text'].encode())
    inputs = [Path('/Users/dengmingshan/Downloads/20260914__给原Mac_Codex__经济闭环与真实交付接续.txt'),
              B.parent/'intake/SOP-2.13.md', B.parent/'context.py']
    save('intake.json', (json.dumps({'scope':'READ_ONLY_UNACTIVATED_AUTHORITY_CANDIDATE',
        'inputs':[{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size} for p in inputs],
        'authority_granted':False,'remote_writes':False},ensure_ascii=False,indent=2)+'\n').encode())
    print(json.dumps({'at':out['ended_at'],'names':out['names'],'files':[{k:v for k,v in r.items() if k!='text'} for r in out['files']]}))
