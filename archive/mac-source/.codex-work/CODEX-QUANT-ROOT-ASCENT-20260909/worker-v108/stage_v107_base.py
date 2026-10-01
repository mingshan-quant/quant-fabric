"""Stage exact sealed107 and the independently tested native field checker."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
OLD = ROOT.parent/'worker-v107'
REVIEW = ROOT.parent/'independent-cashflow-check/execution-contract-target'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


pins = {
    'local_worker_client.py':'2748c30830019efb05237a1dc3ebc131084e966ed1b04ec1d7113b2419639309',
    'local-worker-client_windows_v1_v107.zip':'cb43ff6bee54675c9128e835a8a5c00a24f8ebef9b84dfe8b30beff8be26a6be',
    'local-worker-client_windows_v1_v107_manifest.json':'923c4eb7e716c38e6e45881ff5b459eb4dc12c848c9e5aa8ccf4c52f8c955b29',
    'CAS_RECEIPT.json':'7215b77123d1a18c1cf06d59e11aa84a784ecfb3fe441df108b8fd2367e50a41',
    'HANDOFF.md':'31e576b6da3c21fc3a1a33e82b4a04cad0af28b412970bd9f1dfc2926325965d',
    'RELEASE.json':'fdda8c315ee3d5d312828efb2c5822a29656ab74c79dd9811174d1cc6f43565f',
}
review_pins = {'native_execution_contract.py':'765ea4a24297f2337ecc8178439c94ebc8369621c785eeaefa1264f73dfee673',
               'RESULTS-final.json':'183c2d9574754ad9ad2e5453e0d7c2049038c1a2b215196b75279a23206e6d46'}
for name, expected in pins.items():
    assert sha((OLD/name).read_bytes()) == expected, name
for name, expected in review_pins.items():
    assert sha((REVIEW/name).read_bytes()) == expected, name
checks = json.loads((REVIEW/'RESULTS-final.json').read_bytes())
assert checks['passed'] == checks['total'] == 36
manifest = json.loads((OLD/'local-worker-client_windows_v1_v107_manifest.json').read_bytes())
with zipfile.ZipFile(OLD/'local-worker-client_windows_v1_v107.zip') as archive:
    assert len(archive.namelist()) == len(manifest['files']) == 20
    for item in manifest['files']:
        raw = archive.read(item['path'])
        assert sha(raw) == item['sha256']
        with (ROOT/item['path']).open('xb') as handle:
            handle.write(raw)
with (ROOT/'qf_native_execution_contract.py').open('xb') as handle:
    handle.write((REVIEW/'native_execution_contract.py').read_bytes())
with (ROOT/'BASE_PINS.json').open('x') as handle:
    json.dump({'worker-v107':pins, 'independent_field_review':review_pins}, handle, indent=2)
print('Staged sealed107 plus exact independent checker; no runtime bindings or dispatch.')
