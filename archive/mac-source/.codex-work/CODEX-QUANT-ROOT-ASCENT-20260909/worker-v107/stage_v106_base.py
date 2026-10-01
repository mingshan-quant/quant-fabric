"""Stage exact sealed 106 members into a new private 107 tree; never publish."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
OLD = ROOT.parent/'worker-v106'
AUDIT = ROOT.parent/'storage/initial-balance-audit'
PINS = {
    'local_worker_client.py':'47cb59dbf9bc45028cfc0147ca30d1e1d4bdd42a6d5cd8cf1326784cfdfe8268',
    'local-worker-client_windows_v1_v106.zip':'5dc5ecea158a64e26b06eff52a1016e3d5e2e68f951cda776a09e12a7e7a73c9',
    'local-worker-client_windows_v1_v106_manifest.json':'f413b29902750d8393b5eeb7aa14f7df18ad8c7fa1e08bd278b33e9f1c87c7db',
    'HANDOFF.md':'a9786b26449e72c2fff3b186f0991f17d6812da80375fbeda2119e190dd624f0',
    'CAS_RECEIPT.json':'217494ce4628a18b7a78a857a63b3692f24643f7a3b54e16e904563ea6a557c3',
}
for name,expected in PINS.items():
    assert hashlib.sha256((OLD/name).read_bytes()).hexdigest() == expected,name
patch = (AUDIT/'future-only-initial-balance.patch').read_bytes()
assert hashlib.sha256(patch).hexdigest() == '4607e14700d95eafd6d10a90d6febd147bb9c00581151e6c03698b0b4bff1c45'
manifest = json.loads((OLD/'local-worker-client_windows_v1_v106_manifest.json').read_bytes())
with zipfile.ZipFile(OLD/'local-worker-client_windows_v1_v106.zip') as archive:
    assert set(archive.namelist()) == {item['path'] for item in manifest['files']}
    for item in manifest['files']:
        name=item['path'];raw=archive.read(name)
        assert Path(name).name==name and hashlib.sha256(raw).hexdigest()==item['sha256'],name
        with (ROOT/name).open('xb') as handle:handle.write(raw)
with (ROOT/'BASE_PINS.json').open('x') as handle:
    json.dump({'worker-v106':PINS,'audited_patch_sha256':hashlib.sha256(patch).hexdigest()},handle,indent=2)
with (ROOT/'audited-initial-balance.patch').open('xb') as handle:handle.write(patch)
print('All exact 106 package members staged; no sealed source modified.')
