"""CAS three current report consumers; read-only smoke, no seal or delivery."""
import ast
from datetime import datetime,timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request

B=Path(__file__).resolve().parent;R=Path('/opt/quant-fabric');LIVE=R/'10_scripts'
S=B/'knowledge-capacity/scope-candidate/final-label-correction';PRE=B/'report-preimage'
NAMES=['reporting_snapshot.py','operating_report.py','daily_control_plane.py']
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def atomic(p,b,mode):
    temp=p.with_name('.integrated-'+p.name+'.tmp')
    with temp.open('xb') as f:f.write(b);f.flush();os.fsync(f.fileno())
    temp.chmod(mode);os.replace(temp,p)

def smoke(root):
    code="""
from datetime import datetime,timezone
import json,sys
from pathlib import Path
sys.path[:0]=[sys.argv[1],'/opt/quant-fabric/10_scripts']
from reporting_snapshot import collect_snapshot,window_for
from operating_report import project_report,render_markdown
at=datetime.now(timezone.utc)
s=collect_snapshot(Path('/opt/quant-fabric'),window_end=window_for(at)['end'],observed_at=at)
r=project_report(s,as_of=at,generated_at=at)
md=render_markdown(r)
print(json.dumps({'coverage':r['coverage_complete'],'scope':s['coverage_scope'],
'metrics':{k:v.get('value') for k,v in r['metrics'].items()},
'metadata_task_ids':[e['identity']['task_id'] for e in s['events'] if e['kind'] in ('discovery_task','readonly_attestation')],
'sealed_window_metadata_task_ids':[e['identity']['task_id'] for e in r['changes'] if e['kind'] in ('discovery_task','readonly_attestation')],
'render_bytes':len(md.encode()),'report_sealed':False,'notification_sent':False}))
"""
    p=subprocess.run([sys.executable,'-B','-c',code,str(root)],text=True,capture_output=True,timeout=50)
    assert p.returncode==0,p.stderr[-2000:]
    return json.loads(p.stdout)

def main():
    for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
        assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
    assert sha(S/'manifest.json')=='b06433e0812202b9c2e7274e9af9701e8fe194a7b3b294c8d30ab0624a6fdb4c'
    pins={n:{'before':sha(S/'preimage'/n),'after':sha(S/n)} for n in NAMES}
    assert not PRE.exists() and all(sha(LIVE/n)==v['before'] for n,v in pins.items())
    for name in NAMES:compile((S/name).read_bytes(),name,'exec')
    staged=smoke(S)
    assert 'hermes-cross-asset-blind-hypothesis-20260912-003' in staged['metadata_task_ids']
    assert 'root-ascent-20260909-dsh-runtime-attestation-20260912' in staged['metadata_task_ids']
    PRE.mkdir(mode=0o700)
    for n in NAMES:shutil.copy2(LIVE/n,PRE/n)
    before=smoke(PRE)
    try:
        for n in NAMES:
            assert sha(LIVE/n)==pins[n]['before']
            atomic(LIVE/n,(S/n).read_bytes(),(PRE/n).stat().st_mode&0o777)
        after=smoke(LIVE)
        assert after['metadata_task_ids']==staged['metadata_task_ids']
        assert after['metrics']['economic_runs']==before['metrics']['economic_runs']
    except Exception:
        for n in reversed(NAMES):atomic(LIVE/n,(PRE/n).read_bytes(),(PRE/n).stat().st_mode&0o777)
        raise
    # Physically materialize and execute the retained original behavior in isolation.
    with tempfile.TemporaryDirectory(prefix='qf-report-restore-') as temp:
        restored=Path(temp)
        for n in NAMES:shutil.copy2(PRE/n,restored/n)
        recovery=smoke(restored)
        assert recovery['metrics']['economic_runs']==before['metrics']['economic_runs']
        assert recovery['metadata_task_ids']==[]
    receipt={'at':datetime.now(timezone.utc).isoformat(),'pins':pins,'staged':staged,'live':after,
      'isolated_restored_original':recovery,'rollback_preimage':str(PRE),'economic_task_writes':0,
      'root_changed':False,'morning_schedule_changed':False,'notification_sent':False,'independent_acceptance':False}
    with (B/'report-deployment.json').open('x') as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
    print(json.dumps(receipt,ensure_ascii=False))

if __name__=='__main__':main()
