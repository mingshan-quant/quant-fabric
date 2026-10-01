"""Append a small, separately sealed handoff without altering the frozen archive evidence."""
import base64
import hashlib
import json
from pathlib import Path

import control

B = Path(__file__).resolve().parent
names = ('ADOPTION.md', 'adoption_probe.py', 'adoption-probe.json', 'seal_adoption.py')
files = {}
for name in names:
    raw = (B / name).read_bytes()
    files[name] = {'base64': base64.b64encode(raw).decode(), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
prior = hashlib.sha256((B / 'MANIFEST.json').read_bytes()).hexdigest()
seal = {'frozen_archive_manifest_sha256': prior, 'files': {n: {k: r[k] for k in ('bytes', 'sha256')} for n, r in files.items()}}
raw = (json.dumps(seal, indent=2) + '\n').encode()
(B / 'ADOPTION.manifest.json').write_bytes(raw)
files['ADOPTION.manifest.json'] = {'base64': base64.b64encode(raw).decode(), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
result = control.context.run('DEST=' + repr(control.REMOTE) + '\nFILES=' + repr(files) + '\nPRIOR=' + repr(prior) + r'''
import base64,hashlib,json,os,subprocess
from pathlib import Path
B=Path(DEST);os.umask(0o077)
assert hashlib.sha256((B/'MANIFEST.json').read_bytes()).hexdigest()==PRIOR
for name,row in FILES.items():
 assert Path(name).name==name
 raw=base64.b64decode(row['base64']);assert len(raw)==row['bytes']<100000
 assert hashlib.sha256(raw).hexdigest()==row['sha256']
 p=B/name
 if p.exists():assert p.read_bytes()==raw
 else:
  with p.open('xb') as stream:stream.write(raw)
assert all(hashlib.sha256((B/n).read_bytes()).hexdigest()==r['sha256'] for n,r in FILES.items())
out={'status':'ADOPTION_ATTACHMENT_READBACK_VERIFIED','historical_records_modified':False,
 'new_scheduler_or_authoritative_registry':False,'original_installs_retained':True,
 'archive_manifest_unchanged':PRIOR,'adoption_manifest_sha256':FILES['ADOPTION.manifest.json']['sha256']}
(B/'ADOPTION.receipt.json').write_text(json.dumps(out,indent=2)+'\n')
for _ in range(3):
 allocated=int(subprocess.check_output(['du','-sxB1',str(B)],text=True).split()[0])
 fs=os.statvfs(B);free=fs.f_bavail*fs.f_frsize
 account=json.loads((B/'link-accounting.json').read_text())
 out.update(own_retained_allocated_bytes=allocated,
  prospective_exclusive_net_upper_bytes=account['estimated_exclusive_freeable_upper_bytes']-allocated,
  original_install_actual_reclaimed_bytes=0,available_bytes=free,
  observed_free_delta_since_first_admission=free-json.loads((B/account['deletion_set'][0]/'admission.json').read_text())['free_bytes'])
 (B/'ADOPTION.receipt.json').write_text(json.dumps(out,indent=2)+'\n')
 if int(subprocess.check_output(['du','-sxB1',str(B)],text=True).split()[0])==allocated:break
else:raise AssertionError('ALLOCATION_NOT_STABLE')
print(json.dumps(out))
''', 45)
(B / 'ADOPTION.receipt.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
