"""Guarded read-only capture of repair2 terminal history, never activation."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CODE = r'''
import base64,datetime,hashlib,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
ID='economic-loop-supply-c01-20260919';OLD=ID+'-repair2';TASK=OLD+'-idea-01'
paths={
 'original.json':R/'11_packages/research_supply'/ID/'policy.json',
 'repair1-policy.json':R/'11_packages/research_supply'/(ID+'-repair1')/'policy.json',
 'repair1-receipt.json':B/'same-allocation-repair1-v128/receipt.json',
 'predecessor.json':R/'11_packages/research_supply'/OLD/'policy.json',
 'repair2-receipt.json':B/'same-allocation-repair2-v129/receipt.json',
 'request.json':R/'11_packages/research_supply'/OLD/'requests/001/request.json',
 'decision.json':R/'11_packages/research_supply'/OLD/'requests/001/decision.json',
 'state.json':R/'14_ledgers/research_development_supply_state.json',
}
def sha(b):return hashlib.sha256(b).hexdigest()
root=sha((R/'00_root_seed/current_root_package.json').read_bytes())
if root!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('ROOT_CHANGED')
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON');deadline=time.monotonic()+10
c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000);c.execute('BEGIN')
head=c.execute('SELECT max(commit_seq) FROM outbox').fetchone()[0];history={}
for name in ('tasks','results','evidence_index'):
 rows=c.execute("SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>=4290 AND ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 101",
  (str(R/'14_ledgers'/f'{name}.jsonl'),TASK)).fetchall()
 if len(rows)>100:raise ValueError('HISTORY_BOUND')
 history[name]=[dict(json.loads(raw),_v8_commit_seq=seq) for seq,raw in rows]
c.close()
matches=[x for x in history['evidence_index'] if x.get('evidence_type')=='deepseek_harness_real_research']
if not matches or len({x['content_sha256'] for x in matches})!=1:raise ValueError('EVIDENCE_CONFLICT')
index=matches[0];name=index['stored_as']
if Path(name).name!=name:raise ValueError('EVIDENCE_PATH')
paths['failure.json']=R/'03_evidence/inbox'/name
files={}
for name,path in paths.items():
 if path.resolve()!=path or not path.is_file() or path.stat().st_size>2097152:raise ValueError('READ_BOUNDARY_'+name)
 raw=path.read_bytes();files[name]={'path':str(path),'sha256':sha(raw),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
if files['failure.json']['sha256']!='e551671ca15db7c65909f9e89678a0229375107f21af1c6c3b1168be97428d1f':raise ValueError('RAW_CHANGED')
if files['failure.json']['sha256']!=index['content_sha256']:raise ValueError('INDEX_HASH')
state=json.loads(base64.b64decode(files['state.json']['base64']))
decision=json.loads(base64.b64decode(files['decision.json']['base64']))
settlement={'state':state,'decisions':[{'sha256':files['decision.json']['sha256'],'value':decision}]}
stable=all(sha(path.read_bytes())==files[name]['sha256'] for name,path in paths.items())
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'canonical_head':head,
 'root_sha256':root,'history':history,'files':files,'settlement':settlement,'stable':stable,
 'status':'CAPTURED_SETTLED_FAILURE' if stable and state.get('status')=='EXECUTION_FAILURE' and state.get('task_id')==TASK else 'NOT_SETTLED_OR_CHANGED'}))
'''


def main():
    spec = importlib.util.spec_from_file_location('repair3_guarded', HERE.parent / 'context.py')
    ctx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ctx)
    result = ctx.run('BASE=' + repr(ctx.REMOTE) + '\n' + CODE, limit=35)
    if result['status'] != 'CAPTURED_SETTLED_FAILURE':
        print(json.dumps({k: result[k] for k in ('status', 'at', 'stable')}))
        return 2
    destination = HERE / 'fixtures'
    destination.mkdir(exist_ok=True)
    outputs = {name: base64.b64decode(row['base64'], validate=True) for name, row in result['files'].items()}
    for name, row in result['files'].items():
        if hashlib.sha256(outputs[name]).hexdigest() != row['sha256']:
            raise ValueError('TRANSFER_HASH')
    for name, value in [('failure-history.json', result['history']), ('settlement.json', result['settlement'])]:
        outputs[name] = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    for name, raw in outputs.items():
        path = destination / name
        if path.exists():
            if path.read_bytes() != raw:raise ValueError('EXISTING_FIXTURE_CONFLICT')
        else:
            with path.open('xb') as stream:stream.write(raw)
    custody = {k: result[k] for k in ('at', 'canonical_head', 'root_sha256', 'stable', 'status')}
    custody['sources'] = {name: {k: v for k, v in row.items() if k != 'base64'} for name, row in result['files'].items()}
    custody['files'] = {name: hashlib.sha256(raw).hexdigest() for name, raw in outputs.items()}
    custody['scope'] = 'READ_ONLY_HUB_EXACT_BYTES; normalized canonical rows and settlement observation; not Worker130 proof'
    with (destination / 'CUSTODY.json').open('x') as stream:
        json.dump(custody, stream, sort_keys=True, indent=2)
    print(json.dumps(custody))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
