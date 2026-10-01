"""Verify the built release and seal local delivery evidence without live access."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    receipt = json.loads((ROOT / 'CAS_RECEIPT.json').read_bytes())
    manifest_raw = (ROOT / 'local-worker-client_windows_v1_v107_manifest.json').read_bytes()
    manifest = json.loads(manifest_raw)
    assert sha(manifest_raw) == receipt['manifest_sha256']
    identity = sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())
    assert identity == receipt['manifest_identity_sha256']
    assert sha((ROOT / 'local_worker_client.py').read_bytes()) == receipt['source_sha256']
    assert sha((ROOT / 'local-worker-client_windows_v1_v107.zip').read_bytes()) == receipt['package_sha256']
    assert sha((ROOT / 'verification.json').read_bytes()) == receipt['verification_sha256']
    assert sha((ROOT / 'test_results.txt').read_bytes()) == receipt['test_output_sha256']
    for name, expected in receipt['cas_bases'].items():
        assert sha((ROOT.parent / name).read_bytes()) == expected
    with zipfile.ZipFile(ROOT / 'local-worker-client_windows_v1_v107.zip') as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == len(manifest['files']) == 20
        assert set(archive.namelist()) == {item['path'] for item in manifest['files']}
        for item in manifest['files']:
            assert sha(archive.read(item['path'])) == item['sha256']
            assert archive.read(item['path']) == (ROOT / item['path']).read_bytes()
    delivery = {path.name: sha(path.read_bytes()) for path in sorted(ROOT.iterdir())
                if path.is_file() and path.name != 'RELEASE.json'}
    release = dict(status='SEALED_STAGED_NOT_PUBLISHED', version='1.1.23.107',
                   files=delivery, tests=93, native_windows_engine_acceptance=False,
                   live_writes=False, task_dispatch=False,
                   historical_actual_balance='UNKNOWN', historical_rebasing=False)
    with (ROOT / 'RELEASE.json').open('x') as handle:
        handle.write(json.dumps(release, indent=2) + '\n')
    print(json.dumps(dict(sealed=True, files=len(delivery),
        handoff_sha256=delivery['HANDOFF.md'], cas_receipt_sha256=delivery['CAS_RECEIPT.json'],
        release_sha256=sha((ROOT / 'RELEASE.json').read_bytes())), indent=2))


if __name__ == '__main__':
    main()
