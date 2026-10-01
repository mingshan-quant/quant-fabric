"""Use the existing one-writer knowledge index; receipts are observations, not authority."""
import datetime,fcntl,hashlib,importlib.util,json,socket,sys,urllib.request
from pathlib import Path
B=Path(__file__).resolve().parent;D=B.parent
assert socket.gethostname()=='cloud-hub-01'
for key,value in [('instance-id','i-j6c5p1lit9c8w4oq4wlr'),('region-id','cn-hongkong'),('eipv4','47.239.19.85')]:
 assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+key,timeout=3).read().decode().strip()==value
phase=sys.argv[1]
assert phase in ('source','sync')
spec=importlib.util.spec_from_file_location('existing_index',D/'offline-collaboration-20260911/existing_index_writer.py')
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
dest=B/('index-'+phase+'-receipt.json')
if dest.exists():
 print(dest.read_text());raise SystemExit()
replacements={'source_record':'receipt.json','coordination':'coordination.json',
              'native_approval':'launch_end.json','google_upload':'cloud-reference.json'} if phase=='source' else {
              'google_upload':'cloud-final-reference.json','mac_mirror':'mac-reference.json'}
with w.LOCK.open('a+') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX)
 before=w.INDEX.read_bytes();current=json.loads(before)
 assert current['mission']==D.name and current['schema']=='mission-knowledge-index/v1'
 if phase=='source':
  assert current==json.loads((B/'fresh-p0.json').read_text())['current_index'],'FRESH_INDEX_CHANGED'
 else:
  prior=json.loads((B/'index-source-receipt.json').read_text())
  assert hashlib.sha256(before).hexdigest()==prior['after_sha256'],'INDEX_CAS_CHANGED'
 pre=B/('index-'+phase+'-preimage.json')
 with pre.open('xb') as f:f.write(before)
 now=datetime.datetime.now(datetime.timezone.utc).isoformat()
 for entry in current['entries']:
  if entry['role'] in replacements:
   rel=B.name+'/'+replacements[entry['role']]
   entry.update(path=rel,sha256=sha(D/rel),recorded_at=now)
  w.validate_entry(entry)
 w.atomic_json(w.INDEX,current)
 assert json.loads(w.INDEX.read_text())==current
 result={'at':now,'status':'UPDATED_AND_READBACK_MATCH','before_sha256':hashlib.sha256(before).hexdigest(),
  'after_sha256':sha(w.INDEX),'roles':list(replacements),'preimage':str(pre),
  'canonical_write':False,'native_session_start':False,'new_scheduler':False,
  'rollback':'Restore preimage under the existing index lock only if current hash still equals this after_sha256.'}
 with dest.open('x') as f:json.dump(result,f,indent=2)
 print(json.dumps(result))
