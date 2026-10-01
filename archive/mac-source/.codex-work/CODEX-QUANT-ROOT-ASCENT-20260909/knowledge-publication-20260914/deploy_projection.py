"""Same-Mission guarded two-file switch after isolated Hub behavior tests."""
import json
from context import B, REMOTE, PY, run, save, stage_files

def main():
    folder=B/'projection';plan=json.loads((folder/'deployment-plan.json').read_bytes())
    import hashlib
    for row in plan['files']:
        assert hashlib.sha256((folder/row['source']).read_bytes()).hexdigest()==row['source_sha256']
        assert hashlib.sha256((folder/row['preimage']).read_bytes()).hexdigest()==row['expected_preimage_sha256']
    paths=[folder/name for name in ('deployment-plan.json','test_projection.py','DELIVERY.json','INTEGRATION.md','coordination-20260913T193747197592Z.json')]
    paths += [p for sub in ('candidate','preimage','test_dependencies') for p in (folder/sub).rglob('*.py')]
    save('runtime/stage-candidate-r2.json',stage_files(paths))
    test=run('K='+repr(REMOTE)+'\nPY='+repr(PY)+r'''
from pathlib import Path
import datetime,json,subprocess,time
K=Path(K);P=K/'projection'
start=time.monotonic()
p=subprocess.run([PY,'-B',str(P/'test_projection.py')],cwd=P,text=True,capture_output=True,timeout=30)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':p.returncode,'seconds':time.monotonic()-start,
     'stdout':p.stdout,'stderr':p.stderr,'scope':'ISOLATED_HUB_BUILDER_TESTS','production_state_mutated':False}
print(json.dumps(out))
''')
    save('runtime/hub-isolated-tests-r2.json',test)
    assert test['returncode']==0,test
    result=run('K='+repr(REMOTE)+'\nPY='+repr(PY)+r'''
from pathlib import Path
import contextlib,datetime,fcntl,hashlib,importlib.util,json,os,stat,subprocess,sys,tempfile,time
K=Path(K);P=K/'projection';R=Path('/opt/quant-fabric');D=K.parent
plan=json.loads((P/'deployment-plan.json').read_bytes())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(R/'00_root_seed/current_root_package.json')=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
assert all(sha(P/r['source'])==r['source_sha256'] and sha(P/r['preimage'])==r['expected_preimage_sha256'] for r in plan['files'])
live=[R/r['target'] for r in plan['files']]
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'deployed':[],'service_restart':False,'economic_attempts':0,'google_calls':0,'canonical':False}
def once(p,raw):
 p.parent.mkdir(exist_ok=True,parents=True)
 if p.exists():assert p.read_bytes()==raw
 else:
  with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
def replace(p,raw,metadata):
 fd,tmp=tempfile.mkstemp(prefix=p.name+'.knowledge-cas-',dir=p.parent)
 try:
  os.fchown(fd,metadata.st_uid,metadata.st_gid);os.fchmod(fd,stat.S_IMODE(metadata.st_mode))
  with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
  os.replace(tmp,p)
  d=os.open(str(p.parent),os.O_RDONLY)
  try:os.fsync(d)
  finally:os.close(d)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
with contextlib.ExitStack() as stack:
 for name in plan['locks']:
  fd=os.open(name,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
  stack.callback(os.close,fd);assert stat.S_ISREG(os.fstat(fd).st_mode)
  fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert not (D/'knowledge/runtime/observer-publication-pending.json').exists(),'ACTIVE_PUBLICATION_TRANSACTION'
 hashes=[sha(p) for p in live]
 old=[r['expected_preimage_sha256'] for r in plan['files']];new=[r['source_sha256'] for r in plan['files']]
 assert hashes in (old,new),'LIVE_SOURCE_CONFLICT'
 if hashes==old:
  before=subprocess.run([PY,'-B',str(live[0])],capture_output=True,text=True,timeout=8)
  out['old_live_readonly_reproduction']={'returncode':before.returncode,'stdout':before.stdout,'stderr':before.stderr}
  assert before.returncode==3 and json.loads(before.stdout)['status']=='NON_BOUNDED_REGULAR_INPUT'
  for name in ('publication.json','latest_handoff.md'):
   once(K/'runtime/pre-switch-publication'/name,(D/'knowledge'/name).read_bytes())
  sys.path.insert(0,str(P/'candidate'))
  import observer_knowledge_projection as candidate
  started=time.monotonic();probe=candidate.run(R,D/'knowledge',False)
  out['candidate_readonly_seconds']=time.monotonic()-started
  out['candidate_readonly']=probe
  assert probe['status']=='INSPECTED_READ_ONLY' and probe['published'] is False
  source=probe['projection']['payload']['runtime_facts']['program_state_source']
  assert source['status']=='PARSED' and source['bytes']>65536
  metadata=[p.stat() for p in live]; changed=[]
  try:
   for i,(p,row) in enumerate(zip(live,plan['files'])):
    assert sha(p)==row['expected_preimage_sha256'];replace(p,(P/row['source']).read_bytes(),metadata[i]);changed.append(i)
   assert [sha(p) for p in live]==new
   after=subprocess.run([PY,'-B',str(live[0])],capture_output=True,text=True,timeout=8)
   out['new_live_readonly_probe']={'returncode':after.returncode,'stdout':after.stdout,'stderr':after.stderr}
   assert after.returncode==0 and json.loads(after.stdout)['status']=='INSPECTED_READ_ONLY'
  except BaseException:
   for i in reversed(changed):
    assert sha(live[i])==new[i];replace(live[i],(P/plan['files'][i]['preimage']).read_bytes(),metadata[i])
   raise
  out['status']='DEPLOYED_PENDING_NATURAL_CONSUMER'
 else:out['status']='ALREADY_DEPLOYED_NO_REPLAY'
 for p,row in zip(live,plan['files']):
  out['deployed'].append({'path':str(p),'sha256':sha(p),'preimage_sha256':row['expected_preimage_sha256'],'bytes':p.stat().st_size,'mode':oct(stat.S_IMODE(p.stat().st_mode))})
print(json.dumps(out))
''')
    save('runtime/deployment.json',result)
    print(json.dumps({k:v for k,v in result.items() if k not in ('candidate_readonly','new_live_readonly_probe')},ensure_ascii=False))

if __name__=='__main__':main()
