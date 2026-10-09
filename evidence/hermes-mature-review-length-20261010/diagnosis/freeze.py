"""Create-only evidence inventory; does not import analyzed runtime code."""
import hashlib
import json
from pathlib import Path

here=Path(__file__).resolve().parent
records=[]
for path in sorted(here.iterdir()):
    if path.is_file() and path.name!='MANIFEST.json':
        raw=path.read_bytes()
        records.append({'path':path.name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
manifest={'schema':'r6_length_narrow_diagnosis_v1','files':records,
          'file_count':len(records),'bytes':sum(r['bytes'] for r in records),
          'no_paid_or_production_execution':True}
raw=(json.dumps(manifest,indent=2)+'\n').encode()
with (here/'MANIFEST.json').open('xb') as out:out.write(raw)
print(json.dumps({'manifest_sha256':hashlib.sha256(raw).hexdigest(),
                  'files':len(records),'bytes':manifest['bytes']}))
