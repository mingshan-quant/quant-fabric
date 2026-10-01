"""Source-bound R3 report/attention transition; no service, scheduler or authority change."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path('/opt/quant-fabric')
D=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
HERE=D/'r3'
HELPER=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(HELPER.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(HELPER.parent))
from deploy_api_pin_guard import host_identity,install,metadata,record,frozen,require,sha,health,services
ALLOWED={'10_scripts/reporting_snapshot.py','10_scripts/operating_report.py','10_scripts/daily_report_v6.py',
         '10_scripts/daily_report.sh','09_configs/hermes/scripts/daily_report_deliver_existing.sh',
         '10_scripts/owner_attention_gate.py','10_scripts/worker_sleep_sentinel.sh',
         '09_configs/hermes/scripts/evolution_sentinel.sh'}

def verify(root, rows, which):
    for row in rows:
        path=root/row['target'];expected=row[which]
        require(not path.is_symlink(),'SYMLINK_TARGET')
        require(not path.exists() if expected is None else path.is_file() and sha(path.read_bytes())==expected,'SOURCE_CAS:'+row['target'])

def main():
    p=argparse.ArgumentParser();p.add_argument('--plan',required=True);p.add_argument('--plan-sha256',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    host=host_identity()
    planpath=HERE/a.plan
    require(planpath.resolve().is_relative_to(HERE) and not planpath.is_symlink(),'PLAN_PATH')
    raw=planpath.read_bytes();require(sha(raw)==a.plan_sha256,'PLAN_SHA')
    plan=json.loads(raw);rows=plan['files']
    require(0<len(rows)<=len(ALLOWED) and len({x['target'] for x in rows})==len(rows),'UNIQUE_TARGETS')
    require({x['target'] for x in rows}<=ALLOWED,'SCOPE')
    for item in plan['proofs']:
        proof=HERE/item['path'];require(proof.resolve().is_relative_to(HERE) and sha(proof.read_bytes())==item['sha256'],'PROOF_IDENTITY')
    verify(ROOT,rows,'before_sha256')
    for row in rows:
        src=HERE/row['candidate'];require(src.resolve().is_relative_to(HERE),'CANDIDATE_PATH')
        data=src.read_bytes();require(sha(data)==row['after_sha256'],'CANDIDATE_SHA')
        if row['target'].endswith('.py'):compile(data,str(src),'exec')
        else:subprocess.run(['/bin/bash','-n',str(src)],check=True,capture_output=True,timeout=10)
    before={'services':services(),'health':health()}
    if not a.apply:
        print(json.dumps({'status':'PREVIEW','host':host,'plan_sha256':sha(raw),'files':rows,'before':before}));return
    op=HERE/('transition-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'));op.mkdir(mode=0o700)
    saved=[]
    for row in rows:
        target=ROOT/row['target']
        if target.exists():
            pre=op/'preimage'/row['target'];pre.parent.mkdir(parents=True,exist_ok=True);frozen(pre,target.read_bytes());info=metadata(target)
        else:
            info=metadata(ROOT/'10_scripts/owner_attention_gate.py');info['mode']=0o644
        saved.append(dict(row,metadata=info))
    record(op/'PREIMAGE.json',{'host':host,'files':saved,'before':before,'plan_sha256':sha(raw)})
    # Exercise the exact install/restore path without changing actual runtime state.
    for row in saved:
        replica=op/'isolated'/row['target'];replica.parent.mkdir(parents=True,exist_ok=True)
        install(replica,(HERE/row['candidate']).read_bytes(),row['metadata'])
        if row['before_sha256']:
            install(replica,(op/'preimage'/row['target']).read_bytes(),row['metadata'],expected_sha256=row['after_sha256'])
            require(sha(replica.read_bytes())==row['before_sha256'] and metadata(replica)==row['metadata'],'RESTORE_FILE_AND_METADATA')
    changed=[]
    receipt={'host':host,'plan_sha256':sha(raw),'before':before,'files':saved,'preimage':str(op),'independent_acceptance':False,
             'root_authority_unchanged':True,'scheduler_changed':False,'services_restarted':False,'research_tasks_created':0,
             'isolated_file_restore':'PASS','behavior_proofs':plan['proofs']}
    try:
        verify(ROOT,rows,'before_sha256')
        for row in saved:
            install(ROOT/row['target'],(HERE/row['candidate']).read_bytes(),row['metadata'],expected_sha256=row['before_sha256'])
            changed.append(row)
        verify(ROOT,rows,'after_sha256')
        host_identity();receipt['after']={'services':services(),'health':health()}
        receipt['status']='DEPLOYED_BUILDER_TESTED_NOT_ACCEPTED';record(op/'receipt.json',receipt)
    except BaseException:
        for row in reversed(changed):
            target=ROOT/row['target'];require(sha(target.read_bytes())==row['after_sha256'],'ROLLBACK_FOREIGN_CHANGE')
            if row['before_sha256']:install(target,(op/'preimage'/row['target']).read_bytes(),row['metadata'],expected_sha256=row['after_sha256'])
            else:target.unlink()
        verify(ROOT,rows,'before_sha256');receipt['status']='FAILED_RESTORED';receipt['after']={'services':services(),'health':health()};record(op/'failure.json',receipt);raise
    print(json.dumps({'status':receipt['status'],'receipt':str(op/'receipt.json'),'sha256':sha((op/'receipt.json').read_bytes())}))

if __name__=='__main__':main()
