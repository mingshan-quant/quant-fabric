"""Freeze local receiver delivery and raw qualification refs; no deployment."""
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
C=B.parent


def sha(raw):return hashlib.sha256(raw).hexdigest()


def frozen(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if path.read_bytes()!=raw:raise ValueError('frozen_conflict:'+str(path))
    else:
        with path.open('xb') as stream:stream.write(raw)


def encoded(obj):return (json.dumps(obj,sort_keys=True,indent=2)+'\n').encode()


if __name__=='__main__':
    name='research_development_supply.py'
    old=(B/'preimage'/name).read_bytes();new=(B/'candidate'/name).read_bytes()
    compile(new,str(B/'candidate'/name),'exec')
    diff=''.join(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),
                                   fromfile='deployed-r3/'+name,tofile='candidate-r4/'+name))
    frozen(B/'diffs'/ (name+'.diff'),diff.encode())
    source=C/'runtime-pin-review/isolated-runtime/node_modules/@deepseek-ai/dsh-llm-deepseek/lib/index.js'
    raw=source.read_bytes();lines=raw.decode().splitlines()
    matches=[{'line':i+1,'text':line} for i,line in enumerate(lines) if 'const PROVIDER = ' in line or 'provider: PROVIDER' in line]
    if not any(x['text']=='const PROVIDER = "deepseek-official";' for x in matches):raise ValueError('official_route_identity')
    frozen(B/'evidence/official-provider-id.json',encoded({'source':str(source),'sha256':sha(raw),
        'source_statements':matches,'scope':'Official local adapter registration, not observed Windows selection or served identity'}))
    tests=[]
    for p in sorted((B/'qualification').glob('*/result.json')):
        obj=json.loads(p.read_bytes())
        tests.append({'path':str(p.relative_to(B)),'sha256':sha(p.read_bytes()),
                      **{k:obj[k] for k in ('variant','tests','failures','errors','source_unchanged','platform','python')}})
    for variant in ('candidate','preimage'):
        latest=[r for r in tests if r['variant']==variant][-1]
        if latest['failures'] or latest['errors'] or not latest['source_unchanged']:raise ValueError('qualification_failed')
    files=[]
    for p in sorted(B.rglob('*')):
        if not p.is_file() or p.name in ('MANIFEST.json','DELIVERY.json') or 'isolated-state' in p.parts:continue
        files.append({'path':str(p.relative_to(B)),'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size})
    manifest={'schema':'supply_completion_receiver_r4_manifest_v1','generated_at':datetime.now(timezone.utc).isoformat(),
              'production_target':'/opt/quant-fabric/10_scripts/'+name,'preimage_sha256':sha(old),
              'candidate_sha256':sha(new),'files':files,'qualification':tests,'independent_acceptance':False}
    frozen(B/'MANIFEST.json',encoded(manifest))
    delivery={'status':'LOCAL_SCOPED_COMPLETION_RECEIVER_R4_READY','candidate_path':str(B/'candidate'/name),
              'candidate_sha256':sha(new),'preimage_sha256':sha(old),'manifest_sha256':sha((B/'MANIFEST.json').read_bytes()),
              'manifest_path':str(B/'MANIFEST.json'),'qualification':tests,
              'native_hub_qualification':'PORTABLE_RUNNER_READY_NOT_RUN_HERE',
              'production_writes':0,'model_calls':0,'dispatches':0,'independent_acceptance':False,
              'next_owner':'Main: native qualification, exact preimage CAS install, receipt, new policy activation',
              'gaps':['Windows API-extension package bytes unobserved; not a proven mismatch',
                      'No actual129 paid-run completion result established by this receiver-only delivery']}
    frozen(B/'DELIVERY.json',encoded(delivery))
    print(json.dumps({'delivery_sha256':sha((B/'DELIVERY.json').read_bytes()),**delivery}))
