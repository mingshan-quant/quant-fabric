"""Measure same-filesystem net use after stage and publication artifacts exist."""
import base64
import hashlib
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,REMOTE,SSH
SSH.insert(1,'-C')
value=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import base64,datetime,hashlib,json,os,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);p=B/'final-capacity-sample.json'
assert (B/'closing-readback.json').is_file()
if p.exists():
 out=json.loads(p.read_bytes())
else:
 # Reserve this receipt's blocks before measuring, then reuse the same inode.
 with p.open('x+b') as f:
  f.write(b' '*8192);f.flush();os.fsync(f.fileno())
  fs=os.statvfs(R);u0=33682391040;u1=(fs.f_blocks-fs.f_bfree)*fs.f_frsize
  target=u0//5;attributed=4604661760
  out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
   'measurement':'statvfs (f_blocks-f_bfree)*f_frsize; same /dev/vda3 root filesystem',
   'mount':json.loads(subprocess.check_output(['findmnt','-J','-T',str(R),'-o','SOURCE,FSTYPE,TARGET'],text=True)),
   'U0_bytes':u0,'U0_at':'2026-09-20T18:22:05Z','U1_bytes':u1,'net_reclaimed_bytes':u0-u1,
   'net_reduction_percent':100*(u0-u1)/u0,'target_net_bytes':target,'shortfall_bytes':max(0,target-(u0-u1)),
   'target_met':u0-u1>=target,'available_bytes':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail,
   'attributed_cleanup_after_retained_archives_bytes':attributed,
   'new_stage_evidence_concurrent_growth_and_accounting_residual_bytes':attributed-(u0-u1),
   'scope':'includes current new Hub archives, deployed evidence, stage closure, publication and this preallocated receipt; ongoing concurrent writes make later readings different',
   'guardrail':'No further deletion claimed safe; required runtime, unique evidence and minimum local recovery retained',
   'baseline_and_restore_manifest_sha256':'6e505f579dec10d5365ecb452964cbe0e1409e2daef25676ff7ed83fdba0e640'}
  raw=(json.dumps(out,indent=2)+'\n').encode();assert len(raw)<=8192
  f.seek(0);f.write(raw+b' '*(8192-len(raw)));f.flush();os.fsync(f.fileno())
 out=json.loads(p.read_bytes())
print(json.dumps({'receipt':out,'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size,'raw_base64':base64.b64encode(p.read_bytes()).decode()}))
''',90)
raw=base64.b64decode(value.pop('raw_base64'),validate=True)
assert hashlib.sha256(raw).hexdigest()==value['sha256']
local=W/'final-capacity-sample.json'
if local.exists():assert local.read_bytes()==raw
else:
 with local.open('xb') as f:f.write(raw)
save('r48-continuation/final-capacity-readback.json',value)
print(json.dumps(value))
