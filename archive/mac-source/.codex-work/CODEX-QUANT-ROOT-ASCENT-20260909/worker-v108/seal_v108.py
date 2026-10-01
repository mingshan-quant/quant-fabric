"""Verify immutable package pins, then exclusively write the local final seal."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


receipt = json.loads((ROOT / 'CAS_RECEIPT.json').read_bytes())
for directory, pins in receipt['cas_bases'].items():
    base = (ROOT.parent / 'independent-cashflow-check/execution-contract-target'
            if directory == 'independent_field_review' else ROOT.parent / directory)
    for name, expected in pins.items():
        assert sha((base / name).read_bytes()) == expected, (directory, name)
names = {
    'source_sha256': 'local_worker_client.py',
    'package_sha256': 'local-worker-client_windows_v1_v108.zip',
    'manifest_sha256': 'local-worker-client_windows_v1_v108_manifest.json',
    'test_output_sha256': 'TEST_OUTPUT.txt',
    'verification_sha256': 'verification.json',
}
for key, name in names.items():
    assert sha((ROOT / name).read_bytes()) == receipt[key], name
for name, expected in receipt['paired_hub_modules'].items():
    assert sha((ROOT / name).read_bytes()) == expected, name
manifest = json.loads((ROOT / names['manifest_sha256']).read_bytes())
assert sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')).encode()) == receipt['manifest_identity_sha256']
assert manifest['source_hash'] == receipt['source_sha256']
assert manifest['package_hash'] == manifest['zip_sha256'] == receipt['package_sha256']
with zipfile.ZipFile(ROOT / names['package_sha256']) as archive:
    assert archive.testzip() is None
    assert len(archive.namelist()) == 22
    assert set(archive.namelist()) == {item['path'] for item in manifest['files']}
    for item in manifest['files']:
        raw = archive.read(item['path'])
        assert raw == (ROOT / item['path']).read_bytes()
        assert sha(raw) == item['sha256']
for path in ROOT.glob('*.py'):
    compile(path.read_bytes(), path.name, 'exec')
verification = json.loads((ROOT / 'verification.json').read_bytes())
assert verification['passed'] and verification['tests'] == 107
assert verification['sealed107_unchanged'] and verification['synthetic_only']
assert (ROOT / 'HANDOFF.md').is_file()
assert not (ROOT / 'RELEASE.json').exists()
assert all(path.is_file() and not path.is_symlink() for path in ROOT.iterdir())
files = {path.name: sha(path.read_bytes()) for path in sorted(ROOT.iterdir())}
release = {
    'schema_version': 'worker_local_staged_release_seal_v1',
    'status': 'FROZEN_STAGED_NOT_PUBLISHED_AWAITING_INDEPENDENT_PACKAGE_REVIEW',
    'version': receipt['version'],
    'files': files,
    'package_sha256': receipt['package_sha256'],
    'manifest_identity_sha256': receipt['manifest_identity_sha256'],
    'tested_main_custody_caller_sha256': receipt['tested_main_custody_caller_sha256'],
    'independent_package_acceptance': False,
    'published': False,
    'activated': False,
    'economic_acceptance': False,
    'formal_acceptance': False,
}
raw = (json.dumps(release, indent=2) + '\n').encode()
with (ROOT / 'RELEASE.json').open('xb') as handle:
    handle.write(raw)
assert all(sha((ROOT / name).read_bytes()) == value for name, value in files.items())
print(json.dumps({'release_sha256': sha(raw), 'handoff_sha256': files['HANDOFF.md'],
                  'cas_receipt_sha256': files['CAS_RECEIPT.json'],
                  'frozen_files_excluding_self': len(files), 'published': False}, indent=2))
