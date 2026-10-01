"""CAS only our staged tooling; preserve failed-run identity and scratch index."""
import base64
import hashlib
import json
import sys
from pathlib import Path
import run_probe as r

B=Path(__file__).resolve().parent
prior_name,receipt_name=sys.argv[1:] if len(sys.argv)>1 else ('staging-receipt.json','staging-successor-receipt.json')
assert Path(prior_name).name==prior_name and Path(receipt_name).name==receipt_name
assert not (B/receipt_name).exists()
old=json.loads((B/prior_name).read_bytes())
expected={Path(x['path']).name:x['sha256'] for x in old['files']}
payload={n:base64.b64encode((B/n).read_bytes()).decode() for n in ('dnf_cleanup.py','prepare_remote.py','test_dnf_cleanup.py')}
code='EXPECTED='+repr(expected)+'\nPAYLOAD='+repr(payload)+'\n'+r'''
import base64,hashlib,json,os,shutil,datetime
from pathlib import Path
B=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/paired-readiness-20260913/capacity')
assert B.resolve()==B
pre=B/'preimage';pre.mkdir(exist_ok=True,mode=0o700)
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'discarded_isolated_scratch':[]}
for name,encoded in PAYLOAD.items():
 p=B/name;before=p.read_bytes();assert hashlib.sha256(before).hexdigest()==EXPECTED[name]
 raw=base64.b64decode(encoded)
 if raw==before:
  receipt['files'].append({'path':str(p),'sha256':EXPECTED[name],'unchanged':True})
  continue
 backup=pre/(name+'.'+EXPECTED[name]);assert not backup.exists()
 with backup.open('xb') as f:f.write(before);f.flush();os.fsync(f.fileno())
 raw=base64.b64decode(encoded);temp=B/(name+'.successor')
 with temp.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 assert p.read_bytes()==before
 os.replace(temp,p)
 receipt['files'].append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'preimage':str(backup)})
# Only scratch created by the aborting prepare process, never project history.
for trial in B.glob('isolated-recovery-*'):
 assert trial.is_dir() and not trial.is_symlink() and trial.resolve()==trial
 files=[]
 for p in trial.rglob('*'):
  assert not p.is_symlink()
  if p.is_file():
   s=p.stat();assert s.st_nlink==1
   files.append({'path':str(p.relative_to(trial)),'size':s.st_size,'allocated':s.st_blocks*512,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
 for proc in Path('/proc').glob('[0-9]*'):
  try:
   assert str(trial).encode() not in (proc/'cmdline').read_bytes()
   for fd in (proc/'fd').iterdir():
    try:assert not os.readlink(fd).startswith(str(trial)+'/')
    except FileNotFoundError:pass
  except (FileNotFoundError,ProcessLookupError):pass
 record={'path':str(trial),'role':'ABORTED_ISOLATED_PACKAGE_REGENERATION_COPY','items':files,'unique_project_evidence':False}
 index=B/('failed-scratch-'+trial.name+'.json')
 with index.open('x') as f:json.dump(record,f,sort_keys=True);f.flush();os.fsync(f.fileno())
 shutil.rmtree(trial)
 receipt['discarded_isolated_scratch'].append({'path':str(trial),'predelete_index':str(index),'allocated_bytes':sum(x['allocated'] for x in files),'absent':not trial.exists(),'production_reclaim_claim':False})
print(json.dumps(receipt))
'''
result=r.context.run(code,60)
r.context.save('capacity/'+receipt_name,result)
print(json.dumps(result))
