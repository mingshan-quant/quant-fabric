"""Package only the byte-verified frozen manifest; exclude private runtime state."""
from pathlib import Path
import hashlib,json,zipfile
A=Path(__file__).resolve().parent
F=A/'remote-frozen'
sha=lambda b:hashlib.sha256(b).hexdigest()
m=json.loads((F/'supporting_manifest.json').read_bytes())
assert sha((F/'supporting_manifest.json').read_bytes())=='afe502da2e97a83a1ed3da988838fed352f35b5ab0161514135ad23c1c45f311'
out=A/'claim-no-result-delivery.zip'
with zipfile.ZipFile(out,'x',zipfile.ZIP_DEFLATED) as z:
    for row in m['files']:
        p=F/row['path']
        assert p.resolve().is_relative_to(F.resolve()) and not p.is_symlink()
        b=p.read_bytes()
        assert len(b)==row['bytes'] and sha(b)==row['sha256'],row['path']
        z.writestr(row['path'],b)
    for name in ('supporting_manifest.json','freeze_receipt.json'):
        z.writestr(name,(F/name).read_bytes())
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None
receipt={'archive':out.name,'bytes':out.stat().st_size,'sha256':sha(out.read_bytes()),'manifest_sha256':sha((F/'supporting_manifest.json').read_bytes()),'verified_files':len(m['files']),'private_runtime_cache_included':False}
(A/'package-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt))
