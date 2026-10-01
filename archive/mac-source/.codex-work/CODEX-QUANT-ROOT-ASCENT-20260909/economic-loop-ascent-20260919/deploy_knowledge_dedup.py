"""CAS one deterministic render fix after the preceding review has ended."""
import json
from context import B, REMOTE, PY, run, save, stage_files


def main():
    directory = B / 'knowledge-dedup'
    files = [p for p in directory.rglob('*') if p.is_file()
             and '__pycache__' not in p.parts and 'test-runtime' not in p.parts]
    save('knowledge-dedup-deploy-stage.json', stage_files(files))
    result = run('BASE=' + repr(REMOTE) + '\nPY=' + repr(PY) + r'''
import datetime,hashlib,importlib.util,json,os,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);K=B/'knowledge-dedup'
assert (B/'independent-review-02/exit.json').is_file(),'preceding_review_in_flight'
spec=importlib.util.spec_from_file_location('activation_io',B/'program_activation.py')
io=importlib.util.module_from_spec(spec);spec.loader.exec_module(io)
target=R/'10_scripts/mission_live_facts.py'
before=(K/'preimage/mission_live_facts.py').read_bytes()
after=(K/'candidate/mission_live_facts.py').read_bytes()
assert io.sha(before)=='1a9a915968a01c8029e17eaf52fc0de90c3753e0042ecd070f7f7cadc248d032'
assert io.sha(after)=='9ac825afe06de8ef12f59258b533e404ec6a6c9b3a776d74154bb13c53ef5e66'
assert before.replace(b"for k,v in c['claims'].items():",b"for k,v in sorted(c['claims'].items()):")==after
compile(after,str(target),'exec')
env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
test=subprocess.run([PY,'-B','-m','unittest','test_dedup'],cwd=K,env=env,capture_output=True,text=True,timeout=60)
assert test.returncode==0, test.stderr[-8000:]
out=B/'knowledge-dedup-deployment';assert not out.exists(),'existing_deployment_reconcile_instead'
projector=R/'10_scripts/observer_knowledge_projection.py'
assert io.sha(projector.read_bytes())=='0690ff153472c5b188a5a60a72f16511ab114772da5017288ca68e35933a01b2'
with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')):
 assert target.read_bytes()==before,'concurrent_source_change'
 out.mkdir();io.frozen(out/'mission_live_facts.preimage.py',before)
 io.frozen(out/'native-tests.json',io.encoded({'returncode':test.returncode,'stdout':test.stdout,'stderr':test.stderr}))
 stat=target.stat()
 try:
  io.replace_checked(target,before,after)
  os.chmod(target,stat.st_mode & 0o7777);os.chown(target,stat.st_uid,stat.st_gid)
  assert target.read_bytes()==after
  receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
   'status':'DEPLOYED_AWAITING_NATURAL_CYCLE_AND_INDEPENDENT_REVIEW',
   'path':str(target),'before_sha256':io.sha(before),'after_sha256':io.sha(after),
   'tests':{'returncode':test.returncode,'stderr':test.stderr},
   'change':'Deterministic map-key order in attributed coordination rendering; meaningful list order unchanged',
   'managed_content_guard_unchanged':True,'projector_unchanged_sha256':io.sha(projector.read_bytes()),
   'old_publication_artifacts_changed':False,'research_tasks_created':0,
   'new_scheduler':False,'independent_acceptance':False}
  io.frozen(out/'receipt.json',io.encoded(receipt))
 except BaseException:
  if target.read_bytes()==after:io.replace_checked(target,after,before)
  raise
print(json.dumps(receipt))
''', limit=20000)
    save('knowledge-dedup-deployment.json', result)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
