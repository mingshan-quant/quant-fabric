"""Freeze the reviewed 115->116 overlay; publication is a separate CAS action."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import zipfile
from context import B

P = B / 'publication116'
NAME = 'local-worker-client_windows_v1'
BASE = B.parent / 'research-operating-20260913/publication115/worker-v115'
OLD = {'archive': '6986f2fd4e9661599f4a7638a40542cce0fd1f5aac037dd0cec929345ccaa50c',
       'manifest': 'aa0d144c010d6eff9dfd37df9c5735f5f300d0c550ff38fecca4ec225f0acd77',
       'source': '1233f9c6f0bc6a965b06e9007c835850a1efe601bc0c5f6a98f303c2e619412a'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def enc(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def freeze(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw, str(path)
    else:
        with path.open('xb') as f:
            f.write(raw)


def main():
    archive = (BASE / (NAME + '_v115.zip')).read_bytes()
    manifest_raw = (BASE / (NAME + '_v115_manifest.json')).read_bytes()
    assert sha(archive) == OLD['archive'] and sha(manifest_raw) == OLD['manifest']
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        old = {n: z.read(n) for n in z.namelist()}
    assert len(old) == 24 and all(Path(n).name == n for n in old)
    receipt_path = B / 'worker/candidate-receipt.json'
    reviewed = json.loads(receipt_path.read_bytes())
    expected = {r['path']: r['sha256'] for r in reviewed['members']}
    target = dict(old)
    added = {'qf_paired_readiness.py', 'qf_paired_readiness_synthetic.json'}
    for name in set(old) | added:
        raw = (B / 'worker/candidate' / name).read_bytes()
        assert sha(raw) == expected[name], name
        target[name] = raw
    changed = {n for n in old if old[n] != target[n]}
    assert changed == {'local_worker_client.py'}, changed
    assert b'VERSION = "1.1.23.116"' in target['local_worker_client.py']
    assert sha(target['qf_paired_calibration.py']) == '0eb8096a9294799efe720b1502db8a68d601b553aa1ba8ced7081c326e1c8a05'
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for name, raw in sorted(target.items()):
            if name.endswith('.py'):
                compile(raw, name, 'exec')
            entry = zipfile.ZipInfo(name, date_time=(2026, 9, 13, 0, 0, 0))
            entry.compress_type, entry.external_attr = zipfile.ZIP_DEFLATED, 0o100644 << 16
            z.writestr(entry, raw)
            freeze(P / 'worker-v116' / name, raw)
    package = out.getvalue()
    stamp = P / 'build-time.json'
    if not stamp.exists():
        freeze(stamp, enc({'generated_at': datetime.now(timezone.utc).isoformat()}))
    now = json.loads(stamp.read_bytes())['generated_at']
    manifest = json.loads(manifest_raw)
    manifest.update(worker_version='V1.1.23.116', current_worker_version='V1.1.23.116',
        manifest_id=NAME + '_V1.1.23.116', generated_at=now, updated_at=now,
        source_hash=sha(target['local_worker_client.py']), package_hash=sha(package), zip_sha256=sha(package),
        package_size_bytes=len(package), files=[{'path': n, 'sha256': sha(raw)} for n, raw in sorted(target.items())],
        based_on_local_release={'version': '1.1.23.115', **OLD},
        rollback={'scope': 'retained115 formal updater; no direct Windows mutation', **OLD})
    manifest['capabilities'] = sorted(set(manifest['capabilities']) | {'worker_paired_readiness_v1'})
    manifest['supported_task_types'] = sorted(set(manifest['supported_task_types']) |
        {'research_paired_calibration', 'research_paired_result_recovery', 'worker_paired_readiness'})
    manifest['paired_readiness_patch'] = {'identity_proven_preserved': True,
        'task_type': 'worker_paired_readiness', 'authority_class': 'NON_ECONOMIC_ENGINEERING',
        'real_input_quality_only': True, 'synthetic_fixture_sha256': reviewed['synthetic_fixture_sha256'],
        'module_sha256': reviewed['module_sha256'], 'independent_acceptance': False}
    mr = enc(manifest) + b'\n'
    receipt = {'source_sha256': manifest['source_hash'], 'package_sha256': sha(package),
        'manifest_sha256': sha(mr), 'manifest_identity_sha256': sha(enc(manifest)),
        'package_members': len(target), 'independent_acceptance': False,
        'reviewed_overlay_sha256': sha(receipt_path.read_bytes())}
    for name, raw in ((NAME + '_v116.zip', package), (NAME + '_v116_manifest.json', mr),
                      ('CAS_RECEIPT.json', enc(receipt) + b'\n')):
        freeze(P / 'worker-v116' / name, raw)
    result = {'base': OLD, 'target': {'source': receipt['source_sha256'], 'archive': sha(package), 'manifest': sha(mr)},
        'receipt_sha256': sha(enc(receipt) + b'\n'), 'changed_members': sorted(changed), 'added_members': sorted(added),
        'published': False}
    freeze(P / 'build-receipt.json', enc(result) + b'\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
