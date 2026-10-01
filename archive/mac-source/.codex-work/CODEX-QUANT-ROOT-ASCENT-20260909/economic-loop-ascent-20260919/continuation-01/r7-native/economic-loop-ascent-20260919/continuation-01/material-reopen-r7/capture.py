"""Read-only current-source and prior-ABSTAIN custody. Local outputs only."""
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

CODE = r'''
import base64,datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric');P='economic-loop-supply-c01-20260919-repair4'
names=['00_root_seed/current_root_package.json','09_configs/research_programs_v1.json',
 '10_scripts/research_development_supply.py','10_scripts/research_development_supply_contract.py',
 '14_ledgers/research_development_supply_state.json',f'11_packages/research_supply/{P}/policy.json',
 f'11_packages/research_supply/{P}/requests/001/request.json',f'11_packages/research_supply/{P}/requests/001/decision.json']
files={}
def read(name):
 p=R/name
 if p.resolve()!=p or not p.is_file() or p.stat().st_size>16777216:raise ValueError('capture_path')
 raw=p.read_bytes();files[name]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
 return raw
for name in names:read(name)
policy=json.loads(base64.b64decode(files[f'11_packages/research_supply/{P}/policy.json']['base64']))
for key in ('mission_source','sop_source','template'):read(policy[key]['path'])
decision=json.loads(base64.b64decode(files[f'11_packages/research_supply/{P}/requests/001/decision.json']['base64']))
rawpath=Path(decision['source_reference']['path']);rawpath.relative_to(R);read(str(rawpath.relative_to(R)))
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
history={}
for name in ('tasks','evidence_index','results'):
 rows=c.execute("SELECT payload_json,commit_seq FROM outbox WHERE commit_seq>=? AND ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 101",(policy['canonical_floor'],str(R/'14_ledgers'/f'{name}.jsonl'),P+'-idea-01')).fetchall()
 if len(rows)>100:raise ValueError('history_bound')
 history[name]=[dict(json.loads(v),_v8_commit_seq=n) for v,n in rows]
head=c.execute('SELECT max(commit_seq) FROM outbox').fetchone()[0];c.close()
inventory={p.name:sorted(x.name for x in p.iterdir()) for p in (R/f'11_packages/research_supply/{P}/requests').iterdir() if p.is_dir()}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'history':history,'canonical_head':head,'inventory':inventory}))
'''


if __name__ == '__main__':
    from context import run
    data = run(CODE, 30)
    output = HERE/'captures'; output.mkdir(exist_ok=True)
    path = output/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    raw = (json.dumps(data, sort_keys=True, indent=2)+'\n').encode()
    with path.open('xb') as stream: stream.write(raw)
    for name in ('research_development_supply.py', 'research_development_supply_contract.py'):
        entry = data['files']['10_scripts/'+name]; source = base64.b64decode(entry['base64'], validate=True)
        if hashlib.sha256(source).hexdigest() != entry['sha256']: raise ValueError('source_hash')
        dest = HERE/'preimage'/name; dest.parent.mkdir(exist_ok=True)
        if dest.exists():
            if dest.read_bytes() != source: raise ValueError('preimage_already_frozen')
        else:
            with dest.open('xb') as stream: stream.write(source)
    print(json.dumps({'capture':str(path),'sha256':hashlib.sha256(raw).hexdigest(),
                      'at':data['at'],'head':data['canonical_head'],'inventory':data['inventory']}))
