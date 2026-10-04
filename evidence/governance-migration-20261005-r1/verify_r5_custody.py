"""Exact eleven-file R5 custody; not admission or production acceptance."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
directory = HERE / 'sdk-config-import-r5-20261005'
raw = (directory / 'delivery-manifest.json').read_bytes()
assert hashlib.sha256(raw).hexdigest() == '23eee95028d456e4fe8e37d855c299df7bf3d5a0f96554998c448f4903753035'
manifest = json.loads(raw)
assert manifest['commit'] == '63f43da68a2eaa545d7c6a0e84fc2946a63b9994'
assert manifest['repository_id'] == 1400728485 and manifest['file_count'] == 11
assert manifest['total_bytes'] == 43444
for row in manifest['files']:
    prefix = 'evidence/sdk-config-import-r5-20261005/'
    assert row['path'].startswith(prefix)
    name = row['path'][len(prefix):]
    assert name not in ('', '.', '..') and '/' not in name
    path = directory / name
    assert path.resolve().parent == directory.resolve()
    body = path.read_bytes()
    assert len(body) == row['size_bytes'] and hashlib.sha256(body).hexdigest() == row['sha256']
assert sum(row['size_bytes'] for row in manifest['files']) == 43444
value = {'schema': 'quant-fabric/r5-custody/1', 'observed_at_utc': datetime.now(timezone.utc).isoformat(),
         'payload_commit': manifest['commit'], 'metadata_commit': '4336df3d25d8e50f09c3240fb95c05d0e537e8b7',
         'manifest_sha256': hashlib.sha256(raw).hexdigest(), 'all_11_files_match': True,
         'receiver': 'MAC_ONSITE_SSH_INTEGRATOR_HUB_STAGING', 'path': str(directory),
         'financial_admission': False, 'canonical_acceptance': False, 'production_adoption': False}
with (HERE / 'R5_HUB_CUSTODY.json').open('x') as output:
    json.dump(value, output, ensure_ascii=False, indent=2)
    output.write('\n')
print(json.dumps(value))
