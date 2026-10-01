"""Bounded read-only preimage and caller/failure custody; no business effects."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import os

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
OLD = HERE.parents[0] / 'deployment/runtime-review/manifest.json'

def raw(path, limit=1048576):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > limit:
        raise ValueError('read_bound_or_physical:' + str(path))
    body = path.read_bytes()
    if len(body) > limit:
        raise ValueError('read_growth')
    return body

def sha(b):
    return hashlib.sha256(b).hexdigest()

def freeze(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())

def main():
    oldraw=raw(OLD)
    if sha(oldraw) != '62b92e9e0ec56404b1e99e8e24bc158d2ea84eec76bb30d061351c08221df644':
        raise ValueError('source58_manifest')
    old=json.loads(oldraw)
    pins=old['consumer_migration_scope']['replacement_source_pins']
    source=[]
    for name,pin in pins.items():
        body=raw(ROOT/'10_scripts'/name,524288)
        if sha(body)!=pin:
            raise ValueError('source_changed:'+name)
        source.append(dict(path='10_scripts/'+name,sha256=pin,bytes=len(body)))
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out=HERE/'preflight'/stamp
    copies={}
    for path in [ROOT/'10_scripts/observer_candidate_bridge.py',
                 ROOT/'09_configs/research_programs_v1.json',
                 ROOT/'09_configs/research_settlement_receiver.json',
                 *[Path(row['target']) for row in old['launcher_plan']['launchers']]]:
        body=raw(path)
        target=out/'preimage'/path.relative_to('/')
        freeze(target,body)
        copies[str(path)]=dict(sha256=sha(body),bytes=len(body),
                             preimage=str(target.relative_to(ROOT)))
    callers={}
    for relative in ['10_scripts/observer_candidate_bridge.py',
                     '10_scripts/self_operating_daemon.py',
                     '06_services/cloud-hub-api/main.py']:
        body=raw(ROOT/relative)
        tree=ast.parse(body,filename=relative)
        rows=[]
        for n in ast.walk(tree):
            if isinstance(n,ast.ImportFrom) and n.module=='research_development_supply':
                rows.append(dict(line=n.lineno,names=[a.name for a in n.names],kind='from_import'))
            elif isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='observer_candidate':
                rows.append(dict(line=n.lineno,call=ast.unparse(n.func),kind='attribute_call'))
        callers[relative]=dict(sha256=sha(body),matches=rows)
    path=ROOT/'14_ledgers/self_audit_actions.jsonl'
    st=path.stat()
    budget=4*1024*1024
    start=max(0,st.st_size-budget)
    matches=[]
    with path.open('rb') as f:
        f.seek(start)
        if start:
            f.readline(budget+1)
        covered=f.tell()
        while f.tell()<st.st_size:
            line=f.readline(min(st.st_size-f.tell(),budget)+1)
            if not line.endswith(b'\n') or f.tell()>st.st_size:
                raise ValueError('audit_incomplete_record')
            if b'research_development_supply_fail_closed' in line and b'decision' in line:
                matches.append(dict(raw_sha256=sha(line),record=json.loads(line)))
                if len(matches)>16:
                    matches=matches[-16:]
    body=(json.dumps(dict(at_utc=datetime.now(timezone.utc).isoformat(),source24=source,
        preimages=copies,caller_inventory=callers,audit_recent=dict(path=str(path.relative_to(ROOT)),
        covered_start=covered,snapshot_end=st.st_size,matches=matches),
        signing=False,dispatch=False),ensure_ascii=False,indent=2)+'\n').encode()
    target=out/'preflight.json'
    freeze(target,body)
    print(json.dumps(dict(path=str(target.relative_to(ROOT)),sha256=sha(body),
        source24_verified=len(source),caller_inventory=callers,
        matching_failures=len(matches),latest_failure=matches[-1]['record'] if matches else None)))

if __name__=='__main__':
    main()

