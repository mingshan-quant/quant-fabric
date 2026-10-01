"""Bounded text evidence export; keys, active DBs and binary preimages stay on Hub."""
import hashlib,json,shlex,subprocess
from pathlib import Path
from stage import SSH,P
B=Path(__file__).resolve().parent
program='''
import datetime,hashlib,io,json,pathlib,sys,zipfile
B=pathlib.Path('''+repr(P)+''')
sha=lambda b:hashlib.sha256(b).hexdigest()
m=json.loads((B/'supporting_manifest_r1.json').read_text())
files={r['path']:r['sha256'] for r in m['files'] if not r['path'].startswith('preimage/')}
extra=['supporting_manifest.json','supporting_manifest_r1.json','ENTRY.md','receipt.json','coordination.json',
 'native-result-capture.json','launch_started.json','launch_end.json','cloud-reference.json',
 'cloud-final-reference.json','mac-reference.json','index-source-receipt.json','index-sync-receipt.json',
 'desktop-install-preimage.json','desktop-install-receipt.json']
for name in extra:files[name]=sha((B/name).read_bytes())
buf=io.BytesIO();index=[]
with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
 for name,expected in sorted(files.items()):
  p=B/name
  assert not p.is_symlink() and '..' not in pathlib.Path(name).parts and p.stat().st_size<2000000
  b=p.read_bytes();assert sha(b)==expected,name
  z.writestr(name,b)
  index.append({'path':name,'sha256':expected,'bytes':len(b)})
 z.writestr('CLOUD_CUSTODY_INDEX.json',json.dumps({'scope':'TEXT_EVIDENCE_EXPORT_NOT_OFFLINE_BINARY_ROLLBACK',
  'mission':B.parent.name,'files':index,'binary_preimage_retained_on_hub':str(B/'preimage/tirith'),
  'live_binary_and_official_archive_hashes':'scanner-repair-receipt.json and scanner-candidate/release-receipt.json',
  'canonical_acceptance':False},indent=2))
sys.stdout.buffer.write(buf.getvalue())
'''
p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -c '+shlex.quote(program)],
                  capture_output=True,timeout=45)
if p.returncode:raise RuntimeError(p.stderr.decode())
assert len(p.stdout)<2000000
out=B/'approval-interaction-text-evidence.zip'
with out.open('xb') as f:f.write(p.stdout)
print(json.dumps({'path':str(out),'bytes':len(p.stdout),'sha256':hashlib.sha256(p.stdout).hexdigest()}))
