"""Deterministic create-only166 package; two-file delta from adopted165."""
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
OLD = CONT / 'worker165-tzdata-candidate'
DIAGNOSTIC = CONT / 'worker165-D-failure-diagnostic'
PACKAGE = 'local-worker-client_windows_v1.1.23.166.zip'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, indent=2, ensure_ascii=True)+'\n').encode()
identity = lambda value: sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())


def save(name, raw):
    path = BASE/name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError('create_only_symlink:'+name)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('create_only_conflict:'+name)
    else:
        with path.open('xb') as stream:
            stream.write(raw)


def build():
    oldzip = (OLD/'prepared/local-worker-client_windows_v1.1.23.165.zip').read_bytes()
    oldmeta = (OLD/'prepared/local-worker-client_windows_v1.1.23.165_manifest.json').read_bytes()
    assert sha(oldzip) == '7206d08bea15a437d69c97069ee31919df81654e12d57a56d3b4f7c64b7b95a3'
    assert sha(oldmeta) == '07c1e600e7123c8b8e6d9a1d8b2689df361d865cedac5fdfa3111bb798287fba'
    assert sha((DIAGNOSTIC/'MANIFEST.json').read_bytes()) == 'e320009b94734422dd4396715817d61da37ec6730d7291146aadffa0e6672d3d'
    bootstrap = (DIAGNOSTIC/'candidate/qf_d_readonly_bootstrap.py').read_bytes()
    assert sha(bootstrap) == '24be3c17212570ac58c8d8566290ee1627b6f52d733251c268653858ac71d029'
    manifest = json.loads(oldmeta)
    assert identity(manifest) == 'ddb000d7c00161c1c4e864ac24865b55fc7fd7f488379b49f5f4abe2ad85a2fd'
    with zipfile.ZipFile(io.BytesIO(oldzip)) as archive:
        infos = archive.infolist()
        before = {info.filename: archive.read(info) for info in infos}
    assert len(before) == len(infos) == len(manifest['files']) == 88
    assert all(sha(before[row['path']]) == row['sha256'] and len(before[row['path']]) == row['size_bytes']
               for row in manifest['files'])
    files = dict(before)
    assert files['local_worker_client.py'].count(b'VERSION = "1.1.23.165"') == 1
    files['local_worker_client.py'] = files['local_worker_client.py'].replace(
        b'VERSION = "1.1.23.165"', b'VERSION = "1.1.23.166"', 1)
    files['qf_d_readonly_bootstrap.py'] = bootstrap
    changed = sorted(name for name in files if files[name] != before[name])
    assert changed == ['local_worker_client.py', 'qf_d_readonly_bootstrap.py']
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for info in infos:
            path = PurePosixPath(info.filename)
            assert not path.is_absolute() and '..' not in path.parts and ':' not in info.filename
            archive.writestr(copy.copy(info), files[info.filename])
    package = buffer.getvalue()
    # Same metadata synchronization and canonical identity algorithm as165.
    manifest.update(worker_version='V1.1.23.166', current_worker_version='V1.1.23.166',
        manifest_id='local-worker-client_windows_v1_V1.1.23.166', generated_at='2026-10-09T16:36:38Z',
        package_hash=sha(package), zip_sha256=sha(package), source_hash=sha(files['local_worker_client.py']),
        package_size_bytes=len(package), download_url='https://47.239.19.85:18080/api/package/'+PACKAGE,
        files=[{'path': name, 'size_bytes': len(raw), 'sha256': sha(raw)} for name, raw in sorted(files.items())],
        independent_package_acceptance=False)
    tree = ast.parse(bootstrap)
    closure = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == 'READ_CLOSURE' for target in node.targets))
    closure_bytes = sum(len(files[name]) for name in (*closure, 'D_readonly_binding.local-01.json',
                                                   'd_drive_storage_policy.readonly.json'))
    assert closure_bytes <= 2*1024*1024
    for name in changed:
        ast.parse(files[name])
        save('runtime/'+name, files[name])
    save('prepared/'+PACKAGE, package)
    save('prepared/local-worker-client_windows_v1.1.23.166_manifest.json', encode(manifest))
    delta = ''.join(''.join(difflib.unified_diff(before[name].decode().splitlines(True),
                files[name].decode().splitlines(True), fromfile='adopted165/'+name, tofile='candidate166/'+name))
                for name in changed)
    save('AFFECTED_DELTA.patch', delta.encode())
    task = json.loads((OLD/'DIAGNOSTIC_PINS.NOT_ISSUED.json').read_bytes())
    task.update(require_worker_version='1.1.23.166', status='PINS_ONLY_NOT_ISSUED_UNKNOWN_GENERATION')
    task['params']['D_readonly_bundle_ref'].update(worker_version='1.1.23.166', package_hash=sha(package),
        source_hash=manifest['source_hash'], manifest_identity_hash=identity(manifest))
    save('DIAGNOSTIC_PINS.NOT_ISSUED.json', encode(task))
    result = {'status': 'FIXED166_DIAGNOSTIC_CANDIDATE_NOT_PUBLISHED',
        'package_sha256': sha(package), 'package_bytes': len(package),
        'manifest_sha256': sha(encode(manifest)), 'manifest_identity_hash': identity(manifest),
        'source_hash': manifest['source_hash'], 'bootstrap_sha256': sha(bootstrap),
        'diagnostic_pins_sha256': sha(encode(task)), 'descriptor_sha256': sha(files['D_readonly_binding.local-01.json']),
        'policy_sha256': sha(files['d_drive_storage_policy.readonly.json']),
        'member_count': 88, 'changed_members': changed, 'added_members': [], 'removed_members': [],
        'unchanged_members': 86, 'readonly_closure_bytes': closure_bytes,
        'base165_package_sha256': sha(oldzip), 'base165_manifest_sha256': sha(oldmeta),
        'base165_builder_sha256': sha((OLD/'build_candidate.py').read_bytes()),
        'fixed_diagnostic_manifest_sha256': sha((DIAGNOSTIC/'MANIFEST.json').read_bytes()),
        'generation': None, 'published_or_installed': False, 'Provider_calls': 0,
        'scope_policy_descriptor_timezone_unchanged': True, 'DSH_Cloud_source_changed': False}
    save('BUILD_RESULT.json', encode(result))
    print(json.dumps(result))
    return result


if __name__ == '__main__':
    build()
