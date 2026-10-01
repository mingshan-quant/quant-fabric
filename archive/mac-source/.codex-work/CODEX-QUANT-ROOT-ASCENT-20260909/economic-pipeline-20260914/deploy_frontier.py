"""Existing terminal observer projection only; state, trials and quota unchanged."""
import json
from context import B, REMOTE, run, save, stage_files


def main():
    paths = [p for p in (B / 'frontier-candidate').rglob('*') if p.is_file() and p.suffix != '.pyc']
    if not (B / 'runtime/frontier-stage.json').exists():
        save('runtime/frontier-stage.json', stage_files(paths))
    result = run('BASE=' + repr(REMOTE) + r'''
from pathlib import Path
import datetime,fcntl,hashlib,importlib.util,json,os,subprocess,sys
R=Path('/opt/quant-fabric');B=Path(BASE);P=R/'10_scripts/v81_information_gain_controller.py'
source=B/'frontier-candidate/candidate/v81_information_gain_controller.py'
old='c8983a54529fbf65b70ff7f5c97f73cc062350f72367c115da578158b631d7b0'
new='346ff2a4302d42ee8fd7602f06a513b72bdc4fc739045da35c7193b945e4293d'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(R/'00_root_seed/current_root_package.json')=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
tests=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s',str(B/'frontier-candidate'),'-p','test_frontier.py','-v'],capture_output=True,text=True,timeout=40)
assert tests.returncode==0,tests.stderr[-2000:]
sys.path.insert(0,str(R/'10_scripts'))
spec=importlib.util.spec_from_file_location('scoped_candidate',source);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
state_path=R/'14_ledgers/v81_information_gain_state.json'
with state_path.with_suffix('.lock').open('a') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert P.resolve()==P and sha(P)==old and sha(source)==new
 state_raw=state_path.read_bytes();state=json.loads(state_raw)
 assert state.get('phase')=='ORTHOGONAL_FRONTIER_EXHAUSTED','CURRENT_PHASE_CHANGED'
 projection=m.exhausted_frontier_observation(state)
 assert projection['status']=='ORTHOGONAL_FRONTIER_EXHAUSTED' and not projection['remaining_operator_ids']
 assert not projection['admission_authorized'] and not projection['automatic_reopen']
 pre=B/'runtime/preimage/v81_information_gain_controller.py';pre.parent.mkdir(parents=True,exist_ok=True)
 if pre.exists():assert sha(pre)==old
 else:
  with pre.open('xb') as f:f.write(P.read_bytes());f.flush();os.fsync(f.fileno())
 mode=P.stat().st_mode & 0o777
 tmp=P.with_name(P.name+'.frontier-'+str(os.getpid()))
 with tmp.open('xb') as f:f.write(source.read_bytes());f.flush();os.fsync(f.fileno())
 tmp.chmod(mode);os.replace(tmp,P)
 fd=os.open(str(P.parent),os.O_RDONLY);os.fsync(fd);os.close(fd)
 assert sha(P)==new and state_path.read_bytes()==state_raw
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'DEPLOYED_EXISTING_OBSERVER_ONLY',
 'path':str(P),'preimage':str(pre),'before_sha256':old,'sha256':new,'state_sha256_unchanged':hashlib.sha256(state_raw).hexdigest(),
 'actual_frontier_observation':projection,'test_exit':tests.returncode,'test_stdout':tests.stdout,'test_stderr':tests.stderr,
 'new_candidates':0,'dispatches':0,'models_called':0,'new_authority':False,'manual_refresh':False,
 'next_consumer':'existing observer_candidate_bridge natural cron', 'natural_use_not_yet_proved':True}
print(json.dumps(out))
''')
    save('runtime/frontier-deployment.json', result)
    stage_files([B / 'runtime/frontier-deployment.json'])
    print(json.dumps(result))


if __name__ == '__main__':
    main()
