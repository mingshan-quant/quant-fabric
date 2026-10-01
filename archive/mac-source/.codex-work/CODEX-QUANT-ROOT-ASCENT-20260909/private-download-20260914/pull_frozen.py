"""Byte-exact Hub custody readback, not JSON reserialization."""
import base64
import hashlib
import json
from context import B, REMOTE, run, save

code='BASE='+repr(REMOTE)+r'''
from pathlib import Path
import base64,hashlib,json
B=Path(BASE);paths=[B/'frozen-receipt.json']+sorted((B/'frozen').rglob('*'))
out={}
for p in paths:
 if p.is_file():
  assert not p.is_symlink() and p.stat().st_size<4000000
  raw=p.read_bytes();out[str(p.relative_to(B))]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
print(json.dumps(out))
'''
out=run(code,60)
for name,row in out.items():
    raw=base64.b64decode(row['base64']);assert len(raw)==row['bytes'] and hashlib.sha256(raw).hexdigest()==row['sha256']
    p=B/name;p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists() and p.read_bytes()!=raw:
        assert name=='frozen-receipt.json' and json.loads(p.read_bytes())==json.loads(raw)
        p.rename(B/'frozen-receipt-decoded.json')
    if p.exists():assert p.read_bytes()==raw
    else:
        with p.open('xb') as f:f.write(raw)
receipt={name:{k:v for k,v in row.items() if k!='base64'} for name,row in out.items()}
save('frozen-readback.json',receipt)
print(json.dumps({'manifest':receipt['frozen/delivery-manifest.json'],'receipt':json.loads((B/'frozen-receipt.json').read_bytes())}))
