"""CAS install, fail-closed verification and reversible local source custody."""
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.request

R=Path('/opt/quant-fabric'); D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
B=D/'integrated-20260912'; LIVE=R/'10_scripts'; SOURCE=B/'source/10_scripts'
NAMES=['blind_hypothesis_admission.py','safe_task_ingestion.py','v81_information_gain_controller.py']
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()


def atomic(path,content,mode=0o644):
    temp=path.with_name(path.name+'.ascent-tmp')
    with temp.open('xb') as f:
        f.write(content);f.flush();os.fsync(f.fileno())
    os.chmod(temp,mode);os.replace(temp,path)


def main():
    expected={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
    assert socket.gethostname()=='cloud-hub-01'
    assert all(urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v for k,v in expected.items())
    suffix='-r2' if '--r2' in sys.argv else ''
    receipt=B/('research-deployment'+suffix+'.json')
    if receipt.exists():
        print(receipt.read_text());return
    plan=json.loads((B/('research-install-plan'+suffix+'.json')).read_text())
    for name in NAMES:
        assert sha(SOURCE/name)==plan[name]['after'],name+' staged mismatch'
        actual=sha(LIVE/name) if (LIVE/name).exists() else None
        assert actual==plan[name]['before'],name+' live CAS mismatch'
        compile((SOURCE/name).read_bytes(),str(SOURCE/name),'exec')
    before_root=sha(R/'00_root_seed/current_root_package.json')
    preimage=B/('research-preimage'+suffix);preimage.mkdir()
    for name in NAMES:
        if (LIVE/name).exists():shutil.copy2(LIVE/name,preimage/name)
    (preimage/'manifest.json').write_text(json.dumps(plan,indent=2)+'\n')
    # Functional restore uses a physical copy of the preimage in isolation.
    # It verifies the prior legitimate task path, not merely compilation.
    with tempfile.TemporaryDirectory(prefix='qf-research-restore-') as td:
        restore=Path(td)
        for p in preimage.glob('*.py'):shutil.copy2(p,restore/p.name)
        code=r'''
import importlib.util,json,pathlib,sys,tempfile
R=pathlib.Path('/opt/quant-fabric');B=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912'
sys.path.insert(0,str(R/'10_scripts'))
import observer_candidate_bridge as bridge
spec=importlib.util.spec_from_file_location('restored_ingestion',pathlib.Path(sys.argv[1])/'safe_task_ingestion.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
raw=json.loads((B/'research-context.json').read_text());candidate=raw['precommit']['pending_candidate']
task=bridge.build_task('v81_blind_hypothesis',bridge.HANDLER_MAP['v81_blind_hypothesis'],'20260912',candidate=candidate)
with tempfile.TemporaryDirectory() as td:
 m.ROOT=pathlib.Path(td);(m.ROOT/'14_ledgers').mkdir()
 state=raw['precommit'];state['phase']='HYPOTHESIS_PENDING'
 (m.ROOT/'14_ledgers/v81_information_gain_state.json').write_text(json.dumps(state))
 m.validate_task_semantics(json.loads(json.dumps(task)))
print(json.dumps({'restored_valid_task_semantics':True,'task_writes':0,'model_calls':0}))
'''
        restore_test=subprocess.run([sys.executable,'-B','-c',code,str(restore)],capture_output=True,text=True,timeout=30)
        assert restore_test.returncode==0,restore_test.stderr
    changed=[]
    try:
        for name in NAMES:
            target=LIVE/name
            mode=target.stat().st_mode & 0o777 if target.exists() else 0o644
            atomic(target,(SOURCE/name).read_bytes(),mode);changed.append(name)
        smoke=subprocess.run([sys.executable,'-B',str(B/'research_probe_remote.py'),'--live'],capture_output=True,text=True,timeout=90)
        assert smoke.returncode==0,smoke.stdout+smoke.stderr
        assert sha(R/'00_root_seed/current_root_package.json')==before_root
        state={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'BUILDER_DEPLOYED_NOT_ACCEPTED',
               'files':plan,'behavior_smoke':json.loads(smoke.stdout),'rollback_functional_restore':json.loads(restore_test.stdout),
               'root_pointer_sha256':before_root,'new_economic_attempts':0,'canonical_acceptance':False,
               'preimage_path':str(preimage),'restart_required':False,
               'restart_reason':'New ingestion/observer process imports files; API does not import this admission module.'}
        atomic(receipt,(json.dumps(state,indent=2)+'\n').encode())
        print(json.dumps(state,indent=2))
    except BaseException:
        for name in reversed(changed):
            target=LIVE/name
            if (preimage/name).exists():atomic(target,(preimage/name).read_bytes(),(preimage/name).stat().st_mode&0o777)
            else:target.unlink()
        raise


if __name__=='__main__':main()
