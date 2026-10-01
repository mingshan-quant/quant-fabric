"""CAS one existing index role; preserve C1 and all held original payloads."""
import json
from context import B, REMOTE, run, save, stage_files

def main():
    folder=B/'pending/reference-integration'
    plan=json.loads((folder/'REFERENCE_PLAN.json').read_bytes())
    assert plan['changed_roles']==['google_upload'] and plan['google_calls']==0
    names=['pending/pending-transfer-manifest.json','support/submission-receipt.json',
           'pending/reference-integration/REFERENCE_PLAN.json',
           'pending/reference-integration/index-before.json','pending/reference-integration/index-after.json',
           'pending/reference-integration/cloud-reference.pending-20260914-r1.json']
    save('pending/stage-receipt.json',stage_files([B/name for name in names]))
    result=run('K='+repr(REMOTE)+r'''
import datetime,fcntl,hashlib,importlib.util,json,os
from pathlib import Path
K=Path(K);D=K.parent; P=K/'pending/reference-integration'
plan=json.loads((P/'REFERENCE_PLAN.json').read_bytes())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def once(p,raw):
 if p.exists():assert p.read_bytes()==raw
 else:
  with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
for ref in [plan['root_guard']]+plan['preconditions']:
 p=Path(ref['path']);assert p.resolve()==p and sha(p)==ref['sha256'] and p.stat().st_size==ref['bytes']
for ref in plan['references']:
 p=D/ref['path'];assert p.resolve()==p and sha(p)==ref['sha256'] and p.stat().st_size==ref['bytes']
writer=D/plan['writer_path'];assert sha(writer)==plan['writer_sha256']
spec=importlib.util.spec_from_file_location('retained_index_writer',writer)
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
fd=os.open(str(D/plan['existing_lock']),os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
with os.fdopen(fd,'r+') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX)
 index=D/plan['index_path']; before=index.read_bytes();before_sha=hashlib.sha256(before).hexdigest()
 after=json.loads((P/'index-after.json').read_bytes())
 assert before_sha in (plan['index_before_sha256'],plan['index_after_sha256']),'CURRENT_INDEX_CHANGED'
 target=D/plan['new_cloud_path'];assert target.resolve()==target and target.parent.is_dir()
 body=(P/'cloud-reference.pending-20260914-r1.json').read_bytes()
 assert hashlib.sha256(body).hexdigest()==plan['new_cloud_sha256']
 once(target,body)
 assert after['mission']==D.name and after['schema']=='mission-knowledge-index/v1'
 for entry in after['entries']:mod.validate_entry(entry)
 assert [e for e in after['entries'] if e['role']!='google_upload']==plan['preserved_entries']
 if before_sha==plan['index_before_sha256']:
  assert before==(P/'index-before.json').read_bytes()
  mod.atomic_json(index,after)
 assert sha(index)==plan['index_after_sha256']
 result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
  'status':'DEDUP_NOOP' if before_sha==plan['index_after_sha256'] else 'REFERENCE_UPDATED',
  'index_path':str(index),'before_sha256':before_sha,'after_sha256':sha(index),
  'role':'google_upload','reference_path':str(target),'reference_sha256':sha(target),
  'C1_roles_preserved':True,'original_cloud_reference_preserved':True,
  'new_payload_transfers':0,'google_calls':0,'canonical':False,'new_queue':False,
  'rollback':'under same lock, restore exact index-before only if current hash equals index-after; retain successor files'}
 print(json.dumps(result))
''')
    save('pending/integration-receipt.json',result)
    print(json.dumps(result))

if __name__=='__main__':main()
