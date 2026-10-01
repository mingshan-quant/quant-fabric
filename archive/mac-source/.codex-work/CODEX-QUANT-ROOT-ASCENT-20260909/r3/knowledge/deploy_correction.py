"""Correct the unfrozen R3 projection with exact preimages and the existing lock."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path('/opt/quant-fabric')
D=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
HERE=D/'r3/knowledge'
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent))
from deploy_api_pin_guard import host_identity,install,metadata,record,frozen,require,sha
BEFORE={'mission_live_facts.py':'967282eb5fdbe94283f42b1859e0d5ef6c2d979b912a7c92198df18f0ec22796',
        'observer_knowledge_projection.py':'ca12052fdf75de301de6ee00eb258a445f8a98621ac0244fb87027406b808a15'}
OUT=D/'knowledge'

def main():
    p=argparse.ArgumentParser();p.add_argument('--pins-sha256',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    host=host_identity();raw=(HERE/'correction-pins.json').read_bytes();require(sha(raw)==a.pins_sha256,'PINS_CAS')
    pins=json.loads(raw)
    for name,digest in pins.items():require(sha((HERE/name).read_bytes())==digest,'CANDIDATE_CAS')
    for name,digest in BEFORE.items():require(sha((ROOT/'10_scripts'/name).read_bytes())==digest,'LIVE_CAS')
    sys.path[:0]=[str(HERE/'candidate'),str(ROOT/'10_scripts')]
    import observer_knowledge_projection as candidate
    projection=candidate.project_status(ROOT);candidate.render(projection,100)
    if not a.apply:
        print(json.dumps({'status':'PREVIEW','host':host,'projection':projection}));return
    op=HERE/('correction-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'));op.mkdir(mode=0o700)
    pre=op/'preimage';pre.mkdir();infos={}
    for name,digest in BEFORE.items():
        path=ROOT/'10_scripts'/name;require(not path.is_symlink() and sha(path.read_bytes())==digest,'PREIMAGE_CAS')
        frozen(pre/name,path.read_bytes());infos[name]=metadata(path)
    record(op/'PREIMAGE.json',{'host':host,'before':BEFORE,'metadata':infos,'candidate_pins':pins})
    def old(action, directory):
        code="import sys,json;sys.path[:0]=[sys.argv[1],sys.argv[2]];import observer_knowledge_projection as p;from pathlib import Path;d=Path(sys.argv[3]);a=sys.argv[4];r=p.reconcile(d) if a=='reconcile' else p.commit_unlocked(d,p.project_status(p.ROOT)) if a=='unlocked' else p.run(p.ROOT,d,True);print(json.dumps(r))"
        result=subprocess.run([sys.executable,'-B','-c',code,str(pre),str(ROOT/'10_scripts'),str(directory),action],capture_output=True,text=True,timeout=10)
        require(result.returncode==0,'ORIGINAL_BEHAVIOR_FAILED')
        return json.loads(result.stdout)
    receipt={'host':host,'preimage':str(op),'independent_acceptance':False,'root_or_authority_changed':False,'scheduler_changed':False}
    changed=[]
    with candidate.writer(OUT):
        # Finish an old v3 journal using its own hash-bound source, never reinterpret it.
        receipt['old_journal_recovered']=old('reconcile',OUT)
        require(not (OUT/'runtime/observer-publication-pending.json').exists(),'OLD_JOURNAL_UNSETTLED')
        fixture=op/'isolated';fixture.mkdir()
        for name in ('latest_handoff.md','publication.json'):frozen(fixture/name,(OUT/name).read_bytes())
        candidate.commit_projection(fixture,projection)
        old('run',fixture)
        require(old('run',fixture)['status']=='DEDUP_NOOP','ORIGINAL_RESTORE_BEHAVIOR')
        receipt['isolated_original_functional_restore']='PASS'
        try:
            for name,digest in BEFORE.items():
                install(ROOT/'10_scripts'/name,(HERE/'candidate'/name).read_bytes(),infos[name],expected_sha256=digest);changed.append(name)
            for name in BEFORE:require(sha((ROOT/'10_scripts'/name).read_bytes())==pins['candidate/'+name],'LIVE_READBACK')
            receipt['publication']=candidate.commit_unlocked(OUT,candidate.project_status(ROOT))
            receipt['status']='CORRECTED_BUILDER_TESTED_NOT_ACCEPTED'
            record(op/'receipt.json',receipt)
        except BaseException:
            candidate.reconcile(OUT)
            for name in reversed(changed):install(ROOT/'10_scripts'/name,(pre/name).read_bytes(),infos[name],expected_sha256=pins['candidate/'+name])
            old('run',fixture)
            receipt['restored_publication']=old('unlocked',OUT)
            receipt['status']='FAILED_RESTORED';record(op/'failure.json',receipt);raise
    print(json.dumps({'status':receipt['status'],'receipt':str(op/'receipt.json'),'sha256':sha((op/'receipt.json').read_bytes()),'publication':receipt['publication']}))

if __name__=='__main__':main()
