"""Deterministic165 candidate from exact164; no publisher or task execution."""
import ast
import copy
import difflib
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import zipfile

BASE = Path(__file__).resolve().parent
CONT = BASE.parent
PARENT = CONT/'worker-d-io-deployment-preparation/bootstrap-binding-delta'
PACKAGE = 'local-worker-client_windows_v1.1.23.165.zip'
WHEEL = 'tzdata-2026.4-py2.py3-none-any.whl'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, indent=2, ensure_ascii=True)+'\n').encode()
identity = lambda value: sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())


def save(name, raw):
    target = BASE/name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        assert target.read_bytes() == raw, name
    else:
        with target.open('xb') as stream:
            stream.write(raw)


def replace_one(raw, before, after):
    assert raw.count(before) == 1, before
    return raw.replace(before, after, 1)


def build():
    oldzip = (PARENT/'prepared/local-worker-client_windows_v1.1.23.164.zip').read_bytes()
    oldmanifest = (PARENT/'prepared/local-worker-client_windows_v1.1.23.164_manifest.json').read_bytes()
    assert sha(oldzip) == 'd32a4487648af9373c429aca13af6189e584693da3cc279a73834e9d37f900cf'
    assert sha(oldmanifest) == 'c1eb16d9d20c0a688bd447ee855af848b94e65ad0ccc2267ba2a6f591ea93386'
    manifest = json.loads(oldmanifest)
    assert identity(manifest) == 'e240da6bbddbf90c041ae221a167f3686dbbb438a21e5f1a5c744b12abb50f80'
    with zipfile.ZipFile(io.BytesIO(oldzip)) as archive:
        infos = archive.infolist()
        before = {info.filename: archive.read(info) for info in infos}
    assert len(before) == len(infos) == 85
    assert all(sha(before[row['path']]) == row['sha256'] and len(before[row['path']]) == row['size_bytes'] for row in manifest['files'])
    files = dict(before)
    files['local_worker_client.py'] = replace_one(files['local_worker_client.py'], b'VERSION = "1.1.23.164"', b'VERSION = "1.1.23.165"')
    v2 = files['qf_d_storage/storage_v2.py']
    assert sha(v2) == '93e621fad27c8bda942201d839c621f31bb72548acabb5c07561ffbce1965c80'
    v2 = replace_one(v2, b'from zoneinfo import ZoneInfo', b'from .shanghai_zone import load_shanghai')
    v2 = replace_one(v2, b'SHANGHAI = ZoneInfo("Asia/Shanghai")', b'SHANGHAI = load_shanghai()')
    files['qf_d_storage/storage_v2.py'] = v2
    files['qf_d_storage/consumer.py'] = replace_one(files['qf_d_storage/consumer.py'],
        b'93e621fad27c8bda942201d839c621f31bb72548acabb5c07561ffbce1965c80', sha(v2).encode())
    files['qf_d_readonly_bootstrap.py'] = replace_one(files['qf_d_readonly_bootstrap.py'],
        b'"qf_d_storage/sampler.py", "qf_d_storage/checkpoint.py")',
        b'"qf_d_storage/sampler.py", "qf_d_storage/checkpoint.py",\n'
        b'    "qf_d_storage/shanghai_zone.py", "qf_d_storage/tzdata-2026.4-py2.py3-none-any.whl")')
    files['qf_d_storage/shanghai_zone.py'] = (BASE/'runtime/qf_d_storage/shanghai_zone.py').read_bytes()
    wheel = (BASE/'sources'/WHEEL).read_bytes()
    assert sha(wheel) == 'c2169a8b0a7a5e9674da5a135ccdfb2b3e671b333ed9fed17b41f73c34476e81'
    files['qf_d_storage/'+WHEEL] = wheel
    files['qf_d_storage/THIRD_PARTY_TZDATA.txt'] = (BASE/'THIRD_PARTY_TZDATA.txt').read_bytes()
    changed = sorted(name for name in before if before[name] != files[name])
    assert changed == ['local_worker_client.py', 'qf_d_readonly_bootstrap.py', 'qf_d_storage/consumer.py', 'qf_d_storage/storage_v2.py']
    added = sorted(set(files)-set(before))
    assert len(files) == 88 and len(added) == 3
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for info in infos:
            archive.writestr(copy.copy(info), files[info.filename])
        for name in added:
            info = zipfile.ZipInfo(name, (2026, 10, 9, 0, 0, 0))
            info.create_system, info.external_attr = 3, 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, files[name])
    package = buffer.getvalue()
    for name in changed + added:
        save('runtime/'+name, files[name])
    patch = ''.join(''.join(difflib.unified_diff(before[name].decode().splitlines(True), files[name].decode().splitlines(True),
                       fromfile='164/'+name, tofile='165/'+name)) for name in changed)
    save('AFFECTED_DELTA.patch', patch.encode())
    manifest.update(worker_version='V1.1.23.165', current_worker_version='V1.1.23.165',
        manifest_id='local-worker-client_windows_v1_V1.1.23.165',
        generated_at='2026-10-09T15:30:34Z', package_hash=sha(package), zip_sha256=sha(package),
        source_hash=sha(files['local_worker_client.py']), package_size_bytes=len(package),
        download_url='https://47.239.19.85:18080/api/package/'+PACKAGE,
        files=[{'path': name, 'size_bytes': len(raw), 'sha256': sha(raw)} for name, raw in sorted(files.items())],
        independent_package_acceptance=False)
    manifest['D_io_candidate_preparation']['timezone_dependency'] = {
        'package': 'tzdata', 'version': '2026.4', 'IANA_version': '2026d',
        'wheel_sha256': sha(wheel), 'loader_scope': 'Shanghai_only_on_ZoneInfoNotFoundError',
        'native_acceptance': False, 'no_install_or_global_path_change': True}
    # Ensure the existing readonly closure bound still holds, including the wheel.
    tree = ast.parse(files['qf_d_readonly_bootstrap.py'])
    closure = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == 'READ_CLOSURE' for t in n.targets))
    closure_bytes = sum(len(files[name]) for name in (*closure, 'D_readonly_binding.local-01.json', 'd_drive_storage_policy.readonly.json'))
    assert closure_bytes <= 2*1024*1024
    for name, raw in files.items():
        path = PurePosixPath(name)
        assert not path.is_absolute() and '..' not in path.parts and ':' not in name
        if name.endswith('.py'):
            ast.parse(raw)
    save('prepared/'+PACKAGE, package)
    save('prepared/local-worker-client_windows_v1.1.23.165_manifest.json', encode(manifest))
    task = json.loads((PARENT/'DIAGNOSTIC_TASK.NOT_ISSUED.json').read_bytes())
    task['require_worker_version'] = '1.1.23.165'
    ref = task['params']['D_readonly_bundle_ref']
    ref.update(worker_version='1.1.23.165', package_hash=sha(package),
               source_hash=manifest['source_hash'], manifest_identity_hash=identity(manifest))
    task['status'] = 'PINS_ONLY_NOT_ISSUED_NO_001_RETRY_OR_NEW_TASK_AUTHORIZATION'
    save('DIAGNOSTIC_PINS.NOT_ISSUED.json', encode(task))
    outcome = {'status': 'FIXED165_DEPENDENCY_CANDIDATE_NOT_PUBLISHED',
        'version_proposal_not_reserved': '1.1.23.165', 'package_sha256': sha(package),
        'package_bytes': len(package), 'manifest_sha256': sha(encode(manifest)),
        'manifest_identity_hash': identity(manifest), 'source_hash': manifest['source_hash'],
        'base164_zip_sha256': sha(oldzip), 'base164_manifest_sha256': sha(oldmanifest),
        'changed_members': changed, 'added_members': added, 'unchanged_members': 81,
        'member_count': len(files), 'readonly_closure_bytes': closure_bytes,
        'original_task': 'qf-worker164-D-readonly-20261009-001',
        'original_task_preserved_failed': True, 'SDK_Provider_Windows_calls': 0,
        'published_or_installed': False, 'scope_policy_descriptor_unchanged': True}
    save('BUILD_RESULT.json', encode(outcome))
    print(json.dumps(outcome))


if __name__ == '__main__':
    build()
