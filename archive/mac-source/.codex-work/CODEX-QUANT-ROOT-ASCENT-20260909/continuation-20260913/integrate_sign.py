"""CAS one current producer; preserve history and test recovery outside production."""
import base64
import hashlib
import json
from pathlib import Path
import sys
from deploy_worker import run, save, REMOTE

B=Path(__file__).resolve().parent
OLD='e23e4cc183c49f6842f45d6b08ca58752913800c49c7cd73b9b43f3099afeb9b'

def deploy():
 candidate=(B/'integration/v81_information_gain_controller.py').read_bytes()
 tests=json.loads((B/'integration/test-sign-results.json').read_bytes())
 assert tests['status']=='PASS' and tests['failed']==0 and tests['passed']==tests['total']
 assert tests['inputs']['integrated']['sha256']==hashlib.sha256(candidate).hexdigest()
 assert tests['inputs']['test']['sha256']==hashlib.sha256((B/'integration/test_sign.py').read_bytes()).hexdigest()
 payload={n:base64.b64encode((B/'integration'/n).read_bytes()).decode() for n in
          ('v81_information_gain_controller.py','test_sign.py','test-sign-results.json')}
 code='PAYLOAD='+repr(payload)+'; BASE='+repr(REMOTE)+'; OLD='+repr(OLD)+r'''
import base64,datetime,fcntl,hashlib,json,os,pathlib,stat,tempfile
R=pathlib.Path('/opt/quant-fabric');B=pathlib.Path(BASE)
p=R/'10_scripts/v81_information_gain_controller.py'
root=R/'00_root_seed/current_root_package.json'
sha=lambda b:hashlib.sha256(b).hexdigest()
assert sha(root.read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
candidate=base64.b64decode(PAYLOAD['v81_information_gain_controller.py']);compile(candidate,str(p),'exec')
assert not p.is_symlink() and stat.S_ISREG(p.stat().st_mode)
lock=R/'14_ledgers/v81_information_gain_state.lock'
with lock.open('a') as f:
 fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 before=p.read_bytes();assert sha(before)==OLD,'source CAS conflict'
 mode=stat.S_IMODE(p.stat().st_mode)
 pre=B/'integration/preimage';pre.mkdir(parents=True,exist_ok=True)
 backup=pre/p.name
 with backup.open('xb') as q:q.write(before)
 for name,data in PAYLOAD.items():
  dest=B/'integration'/name
  with dest.open('xb') as q:q.write(base64.b64decode(data))
 fd,tmp=tempfile.mkstemp(prefix='.v81-sign-cas-',dir=p.parent)
 try:
  with os.fdopen(fd,'wb') as q:q.write(candidate);q.flush();os.fsync(q.fileno());os.fchmod(q.fileno(),mode)
  assert p.read_bytes()==before and sha(root.read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
  os.replace(tmp,p)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
 assert p.read_bytes()==candidate and backup.read_bytes()==before
 result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'path':str(p),'before':OLD,'after':sha(candidate),
  'preimage':str(backup),'mode':oct(mode),'root_pointer_unchanged':True,'history_rewritten':False,
  'service_restart':False,'economic_dispatches':0,'native_observer_owner_unchanged':True,
  'rollback':'Under the same existing controller lock, CAS current after hash, atomically restore full preimage bytes/mode; do not restore or reset economic ledgers.'}
 with (B/'sign-deployment.json').open('x') as q:json.dump(result,q,indent=2)
 print(json.dumps(result))
'''
 save('sign-deployment.json',run(code))

if __name__=='__main__':deploy()
