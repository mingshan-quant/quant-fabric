"""R3 source-CAS transition; same publication lock and observer, no new scheduler."""
import argparse
from datetime import datetime,timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path('/opt/quant-fabric')
D=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
HERE=D/'r3/knowledge'
HELPER=D/'research/deploy_api_pin_guard.py'
import hashlib
assert hashlib.sha256(HELPER.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(HELPER.parent))
from deploy_api_pin_guard import host_identity,install,metadata,record,frozen,require,sha
BASE='ec5392fafc9ca40b99552c78a992f70b4c24d43d7091014a8f8f1417717b04c2'
LIVE=ROOT/'10_scripts/observer_knowledge_projection.py'
MODULE=LIVE.with_name('mission_live_facts.py')
OUT=D/'knowledge'

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj);return obj

def main():
    p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--pins-sha256',required=True);a=p.parse_args()
    host=host_identity()
    raw=(HERE/'pins.json').read_bytes();require(sha(raw)==a.pins_sha256,'PINS_CHANGED')
    pins=json.loads(raw)
    for name,digest in pins.items():require(sha((HERE/name).read_bytes())==digest,'CANDIDATE_CHANGED:'+name)
    require(sha(LIVE.read_bytes())==BASE and not LIVE.is_symlink(),'LIVE_CAS')
    require(not MODULE.exists() and not MODULE.is_symlink(),'NEW_MODULE_CONFLICT')
    sys.path[:0]=[str(HERE/'candidate'),str(ROOT/'10_scripts')]
    candidate=load('candidate',HERE/'candidate/observer_knowledge_projection.py')
    original=load('original',LIVE)
    before=original.project_status(ROOT)
    after=candidate.project_status(ROOT)
    candidate.render(after,100)
    if not a.apply:
        print(json.dumps({'status':'PREVIEW','host':host,'before':before,'candidate':after}));return
    op=HERE/('transition-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    op.mkdir(mode=0o700)
    info=metadata(LIVE);old=LIVE.read_bytes();new=(HERE/'candidate/observer_knowledge_projection.py').read_bytes();mod=(HERE/'candidate/mission_live_facts.py').read_bytes()
    frozen(op/LIVE.name,old)
    record(op/'PREIMAGE.json',{'target':str(LIVE),'before_sha256':BASE,'after_sha256':sha(new),'module_sha256':sha(mod),'metadata':info,'host':host,'pins_sha256':sha(raw)})
    with candidate.writer(OUT):
        candidate.reconcile(OUT)
        # Restore proof performs real projection, publication replacement and dedup,
        # using isolated output while reading only current authorized input surfaces.
        fixture=op/'isolated';fixture.mkdir()
        for name in ('latest_handoff.md','publication.json'):
            frozen(fixture/name,(OUT/name).read_bytes())
        candidate.commit_projection(fixture,after)
        restored=original.commit_projection(fixture,before)
        require(original.commit_projection(fixture,before)['status']=='DEDUP_NOOP','RESTORE_BEHAVIOR')
        require(original.current_publication(fixture)[2]==original.render(before,restored['revision']),'RESTORE_RENDER')
        receipt={'host':host,'preimage':str(op),'isolated_restore_behavior':'PASS','no_task_or_authority_write':True,'independent_acceptance':False,'files':pins}
        try:
            install(MODULE,mod,info)
            install(LIVE,new,info,expected_sha256=BASE)
            require(sha(MODULE.read_bytes())==sha(mod) and sha(LIVE.read_bytes())==sha(new),'LIVE_READBACK')
            receipt['publication']=candidate.commit_unlocked(OUT,after)
            require(candidate.commit_unlocked(OUT,after)['status']=='DEDUP_NOOP','LIVE_DUPLICATE')
            receipt['status']='DEPLOYED_BUILDER_TESTED'
            record(op/'receipt.json',receipt)
        except BaseException:
            candidate.reconcile(OUT)
            if sha(LIVE.read_bytes())==sha(new):install(LIVE,old,info,expected_sha256=sha(new))
            original.commit_unlocked(OUT,before)
            if MODULE.exists() and sha(MODULE.read_bytes())==sha(mod):MODULE.unlink()
            receipt['status']='FAILED_RESTORED';record(op/'failure.json',receipt);raise
    print(json.dumps({'status':receipt['status'],'receipt':str(op/'receipt.json'),'sha256':sha((op/'receipt.json').read_bytes()),'publication':receipt['publication']}))

if __name__=='__main__':main()
