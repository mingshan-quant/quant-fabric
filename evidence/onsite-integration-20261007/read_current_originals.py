import subprocess, shlex, json, base64, hashlib
from pathlib import Path

base=Path(__file__).resolve().parent
remote=r'''import os, json, stat, hashlib, base64, fcntl, ast, re
from pathlib import Path
from datetime import datetime, timezone
root=Path('/opt/quant-fabric');live=root/'10_scripts'
result={'schema':'quant-fabric/r11-current-originals-readonly/1','started_at_utc':datetime.now(timezone.utc).isoformat(),'files':{},'blobs':{},'missing':[],'project_modules_imported':False,'database_queried':False,'production_written':False}
total=0
def read(rel,limit=1048576,optional=False):
 global total
 p=root/rel
 if not p.exists():
  if optional:result['missing'].append(rel);return None
  raise FileNotFoundError(rel)
 assert p.resolve()==p and p.is_file() and not p.is_symlink()
 before=p.stat();assert before.st_size<=limit
 raw=p.read_bytes();after=p.stat()
 assert (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)==(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns)
 total+=len(raw);assert total<=8388608 and len(result['files'])<32
 result['files'][rel]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'uid':after.st_uid,'gid':after.st_gid,'mode':oct(stat.S_IMODE(after.st_mode)),'dev':after.st_dev,'inode':after.st_ino}
 result['blobs'][rel]=base64.b64encode(raw).decode()
 return raw
lock=live/'.qf-report-closure/entry.lock';fd=os.open(lock,os.O_RDONLY|os.O_NOFOLLOW)
try:
 fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
 ls=os.fstat(fd);named=lock.stat();assert (ls.st_dev,ls.st_ino)==(named.st_dev,named.st_ino)
 result['common_lock']={'path':str(lock),'dev':ls.st_dev,'inode':ls.st_ino,'shared_nonblocking_acquired':True}
 raw=read('10_scripts/operating_report.py')
 tree=ast.parse(raw);sid=None
 for node in tree.body[:2]:
  if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) and node.targets[0].id=='_SPEC_ID':sid=ast.literal_eval(node.value)
 assert type(sid) is str and re.fullmatch('[a-f0-9]{64}',sid),'CURRENT_BRIDGE_IDENTITY_REQUIRED'
 result['current_spec_id']=sid
 prefix='10_scripts/.qf-report-closure/'+sid
 active=json.loads(read(prefix+'/active.json',4096));descriptor=json.loads(read(prefix+'/descriptor.json',16384))
 assert active['spec_id']==sid and descriptor['spec_id']==sid
 result['active']=active;result['descriptor']=descriptor
 for name,pin in descriptor['spec'][active['generation']].items():
  if pin is None:continue
  member=prefix+'/generations/'+active['generation']+'/'+name;body=read(member)
  assert len(body)==pin['size_bytes'] and hashlib.sha256(body).hexdigest()==pin['sha256']
 for name in ['reporting_snapshot.py','reporting_dimensions.py','reporting_evidence.py','reporting_front.py']:
  read('10_scripts/'+name,optional=True)
 for name in ['daily_report.sh','daily_report_v6.py']:
  read('10_scripts/'+name)
 read('09_configs/hermes/scripts/daily_report_deliver_existing.sh')
 folder='04_reports/operating_daily/qf-daily-20261007-bj0600'
 for name in ['current.json','seal.json','revisions/0001.json','revisions/0001.md','delivery.json','delivery_message.md']:
  read(folder+'/'+name)
 report=json.loads(base64.b64decode(result['blobs'][folder+'/revisions/0001.json']))
 result['sealed_report_identity']={k:report[k] for k in ['report_id','revision','source_identity','window','as_of']}
 read('14_ledgers/operating_report_inputs.json',4096,optional=True)
 receipt_raw=read('04_reports/github_delivery_receiver_install/receipt.json',65536,optional=True)
 if receipt_raw is not None:
  receipt=json.loads(receipt_raw);tx=receipt.get('transaction')
  result['receiver_receipt_schema']=receipt.get('schema')
  if type(tx) is str and re.fullmatch('[a-f0-9]{64}',tx):
   witness=read('04_reports/github_delivery_receiver_install/transaction-'+tx+'.json',65536,optional=True)
   if witness is not None:result['receiver_witness_schema']=json.loads(witness).get('schema')
  else:result['missing'].append('receiver receipt lacks exact transaction identity')
 assert (lock.stat().st_dev,lock.stat().st_ino)==(ls.st_dev,ls.st_ino)
 result['status']='CURRENT_ORIGINALS_READ';result['total_bytes']=total
finally:
 fcntl.flock(fd,fcntl.LOCK_UN);os.close(fd)
 result['finished_at_utc']=datetime.now(timezone.utc).isoformat()
print(json.dumps(result,sort_keys=True))
'''
cmd='exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -c '+shlex.quote(remote)
r=subprocess.run(['ssh','-o','BatchMode=yes','cloud-hub-01',cmd],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90)
(base/'current-read-stderr-private.txt').write_bytes(r.stderr)
if r.returncode:
 (base/'current-read-failure-private.txt').write_bytes(r.stdout)
 raise SystemExit('Readonly current input read failed; no retry or write performed')
x=json.loads(r.stdout);blobs=x.pop('blobs');local=[]
for rel,encoded in blobs.items():
 p=base/'current-originals'/rel;p.parent.mkdir(parents=True,exist_ok=True)
 raw=base64.b64decode(encoded);i=x['files'][rel]
 assert len(raw)==i['bytes'] and hashlib.sha256(raw).hexdigest()==i['sha256']
 p.write_bytes(raw);p.chmod(0o400);local.append(str(p))
(base/'current-preflight.json').write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'status':x['status'],'observed_at_utc':x['finished_at_utc'],'files':len(local),'total_bytes':x['total_bytes'],'current_spec_id':x['current_spec_id'],'entry':x['files']['10_scripts/operating_report.py'],'receiver_receipt_schema':x.get('receiver_receipt_schema'),'receiver_witness_schema':x.get('receiver_witness_schema'),'missing':x['missing']}))
