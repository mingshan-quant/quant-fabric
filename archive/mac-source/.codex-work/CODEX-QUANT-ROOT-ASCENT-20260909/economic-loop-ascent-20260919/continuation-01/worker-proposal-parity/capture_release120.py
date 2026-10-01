import base64
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent))
from context import run
out=run(r'''
from pathlib import Path
import base64,datetime,hashlib,json
R=Path('/opt/quant-fabric')
m=(R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes()
d=json.loads(m);p=Path(d['zip_path']);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()==d['zip_sha256']
assert d['worker_version']=='V1.1.23.120'
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest':base64.b64encode(m).decode(),'archive':base64.b64encode(raw).decode(),'manifest_sha256':hashlib.sha256(m).hexdigest(),'archive_sha256':hashlib.sha256(raw).hexdigest()}))
''')
raw=base64.b64decode(out.pop('archive'));manifest=base64.b64decode(out.pop('manifest'))
m=json.loads(manifest)
pre=B/'release120';pre.mkdir(exist_ok=True)
(pre/'package.zip').write_bytes(raw)
(pre/'manifest.json').write_bytes(manifest)
with zipfile.ZipFile(io.BytesIO(raw)) as z:
 for item in z.infolist():
  path=Path(item.filename)
  assert not path.is_absolute() and '..' not in path.parts
  if item.is_dir():continue
  p=pre/'tree'/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(item))
source=next((pre/'tree').rglob('local_worker_client.py'))
assert hashlib.sha256(source.read_bytes()).hexdigest()==m['source_hash']
out['source_sha256']=m['source_hash'];out['tree_root']=str(source.parent)
out['helper_sha256']=hashlib.sha256(source.with_name('deepseek_harness_canary.py').read_bytes()).hexdigest()
(B/'release120-capture.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out))
