"""Read and bind a genuine original signature/event; never sign or refresh."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
OUT=BASE/'finite-migration-r6/review-r6'
MANIFEST=OUT/'manifest.json'
PIN='3ab5abce334b7d867cd3ab0844eb047171667cc95eda65d02c4505099d97f8d2'

def save(path,data):
    if path.exists():
        if path.read_bytes()!=data:raise ValueError('immutable_acceptance_readback_conflict')
    else:
        with path.open('xb') as stream:stream.write(data)
    return {'path':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(data).hexdigest()}

def main():
    if hashlib.sha256(MANIFEST.read_bytes()).hexdigest()!=PIN:raise ValueError('candidate_manifest_changed')
    source=ROOT/'10_scripts/research_settlement_qualification.py'
    raw=source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!='b6056a78d4fa1e6cae636c2c822988c844e657fd4302ac3947c39192caa16c3b':
        raise ValueError('original_acceptance_verifier_changed')
    sys.path.insert(0,str(ROOT/'10_scripts'))
    spec=importlib.util.spec_from_loader('original_signature_readback',loader=None)
    adapter=importlib.util.module_from_spec(spec);adapter.__file__=str(source)
    exec(compile(raw,str(source),'exec'),adapter.__dict__)
    h,_,_,registry,_=adapter._runtime(ROOT)
    signature,event=adapter._accepted(h,registry,ROOT,MANIFEST)
    row=json.loads(event)
    event_ref=save(OUT/'signed-registry-readback.json',event)
    value={'schema_version':'research_supply_migration_acceptance_v1',
        'signature':signature,'registry_readback':event_ref}
    receipt=save(OUT/'acceptance.json',(json.dumps(value,sort_keys=True,indent=2)+'\n').encode())
    print(json.dumps({'status':'GENUINE_SCOPED_SIGNATURE_AND_CANONICAL_EVENT_READ_BACK',
        'manifest_sha256':PIN,'acceptance':receipt,'signature':signature,
        'event_id':row['event_id'],'decision':row['canonical_decision'],
        'builder_signed':False,'deployment_accepted':False,'whole_mission_accepted':False}))

if __name__=='__main__':main()
