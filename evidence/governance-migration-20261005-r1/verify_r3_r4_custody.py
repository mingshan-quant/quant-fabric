"""Bounded custody verification, not permission or deployment."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
ROWS = [('sdk-terminal-stop-r3-20261005', '23cab5d6db1529ea9e12f1291e590e0d974b5ddb',
         'f003def002def80cc0f84ce34cf6277559940106', 9, 53361),
        ('sdk-install-binding-r4-20261005', 'df9e0e71bdebd90632e872b9d801c6bd49ac57d5',
         '46a5045b362b5412a3b018a4cc3096e8351e05e4', 8, 36905)]

receipts = []
for namespace, payload, metadata, count, size in ROWS:
    directory = HERE / namespace
    raw = (directory / 'delivery-manifest.json').read_bytes()
    assert len(raw) <= 32768
    manifest = json.loads(raw)
    assert manifest['repository_id'] == 1400728485 and manifest['commit'] == payload
    assert manifest['total_files'] == count and manifest['total_bytes'] == size
    rows = []
    for entry in manifest['files']:
        prefix = 'evidence/' + namespace + '/'
        assert entry['path'].startswith(prefix)
        name = entry['path'][len(prefix):]
        assert name not in ('', '.', '..') and '/' not in name
        path = directory / name
        assert path.resolve().parent == directory.resolve()
        body = path.read_bytes()
        assert len(body) == entry['size_bytes']
        assert hashlib.sha256(body).hexdigest() == entry['sha256']
        rows.append(entry)
    assert len(rows) == count and sum(row['size_bytes'] for row in rows) == size
    receipts.append({'payload_commit': payload, 'metadata_commit': metadata,
                     'manifest_sha256': hashlib.sha256(raw).hexdigest(),
                     'files': rows, 'all_match': True, 'path': str(directory)})
value = {'schema': 'quant-fabric/bounded-sdk-custody/1',
         'observed_at_utc': datetime.now(timezone.utc).isoformat(),
         'receiver': 'MAC_ONSITE_SSH_INTEGRATOR_HUB_STAGING', 'receipts': receipts,
         'custody_only': True, 'hermes_claim': False, 'financial_allocation': False,
         'canonical_acceptance': False, 'production_adoption': False}
with (HERE / 'R3_R4_HUB_CUSTODY.json').open('x') as handle:
    json.dump(value, handle, ensure_ascii=False, indent=2)
    handle.write('\n')
print(json.dumps({key: val for key, val in value.items() if key != 'receipts'}))
