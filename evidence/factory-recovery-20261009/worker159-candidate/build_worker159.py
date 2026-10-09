"""Build only: exact158 package + fixed Cloud catalog diagnostic R4 + explicit006/v6 identity."""
import ast
import copy
import ctypes
from datetime import datetime, timezone
import difflib
import hashlib
import importlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import zipfile

OUT = Path(__file__).resolve().parent
RUN = OUT.parent
BASE = RUN / 'worker158'
REPO = RUN.parent / 'github-hub-step4-20261002/source'
REF = 'b0876479471b6d8ed3f5b33574d3d3f5bc15fca5'
NS = 'evidence/windows-catalog-diagnostic-r4-20261009'
CLOUD_MANIFEST_SHA = '81437636f5682945046e5c3687651e762ac813df063723f5910201d58f117252'
OLD_ZIP = '69db32095b5ede5eff291e45ca87c9f33da9c80a86904cc97876b656f7696400'
OLD_MANIFEST = '3ecddbfecb4901608696f40fed636d190c1f7c9418b4ec413ef378236ff7ba3e'
OLD_PUBLISHER = 'd0fef04f1128dfaf779cba51d589335815a0f5dd6ac69f71136b096368e14da4'
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def save(name, raw):
    path = OUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        info = path.lstat()
        assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not path.is_symlink()
        assert path.read_bytes() == raw, ('partial_build_identity_mismatch', name)
        return
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def replacement(raw, old, new):
    assert raw.count(old) == 1, ('ambiguous literal', old)
    return raw.replace(old, new)


def main():
    assert not (OUT / 'build.json').exists(), 'immutable_build_already_exists'
    def blob(path):
        return subprocess.check_output(['git', '-C', str(REPO), 'show', REF + ':' + NS + '/' + path])
    cloud_manifest_raw = blob('manifest.json')
    assert sha(cloud_manifest_raw) == CLOUD_MANIFEST_SHA
    cloud_manifest = json.loads(cloud_manifest_raw)
    cloud = {}
    for entry in cloud_manifest['files']:
        assert entry['path'].startswith(NS + '/')
        name = entry['path'].removeprefix(NS + '/')
        raw = blob(name)
        assert len(raw) == entry['size_bytes'] and sha(raw) == entry['sha256']
        cloud[name] = raw
    assert len(cloud) == 15 and sum(map(len, cloud.values())) == 157371
    # No more subprocess or networking once all fixed Git objects are in memory.
    def audit(event, args):
        if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.exec', 'ctypes.dlopen'):
            raise RuntimeError('BUILD_NO_NATIVE_PROCESS_OR_NETWORK')
    sys.addaudithook(audit)
    sys.dont_write_bytecode = True
    old_zip = (BASE / 'local-worker-client_windows_v1.1.23.158.zip').read_bytes()
    old_manifest_raw = (BASE / 'local-worker-client_windows_v1.1.23.158_manifest.json').read_bytes()
    old_publisher = (BASE / 'publish_worker158.py').read_bytes()
    assert sha(old_zip) == OLD_ZIP and sha(old_manifest_raw) == OLD_MANIFEST
    assert sha(old_publisher) == OLD_PUBLISHER
    manifest = json.loads(old_manifest_raw)
    with zipfile.ZipFile(io.BytesIO(old_zip)) as archive:
        infos = archive.infolist()
        original = {i.filename: archive.read(i.filename) for i in infos}
    assert len(original) == len(infos) == len(manifest['files']) == 72
    assert len({n.casefold() for n in original}) == 72
    for info in infos:
        name = PurePosixPath(info.filename)
        assert not name.is_absolute() and '..' not in name.parts and '\\' not in info.filename
        assert not stat.S_ISLNK(info.external_attr >> 16)
    for entry in manifest['files']:
        assert sha(original[entry['path']]) == entry['sha256']
        assert len(original[entry['path']]) == entry['size_bytes']
    for name in ('qf_harness_maintenance.py', 'qf_process_scope.py', 'qf_worker_lifecycle.py'):
        assert original[name] == cloud['runtime/worker/' + name]
    helper = cloud['runtime/worker/qf_system_executable_custody.py']
    assert sha(helper) == '0c6f48fb5375b8c9e08a14e180d1b1369f0f21df2ce884fc98e298285a838133'
    private_cloud = cloud['runtime/worker/qf_windows_private_maintenance.py']
    assert sha(private_cloud) == '5ce13cccc5a98d88f3cd4f8ee753894d0d44bfc3d8699649957b442f957083b8'
    # Cloud's old v3/003 private helper is comparison-only, never packaged.
    expected_old_cloud = replacement(original['qf_windows_private_maintenance.py'],
        b'qf-windows-private-preflight-20261009-v5', b'qf-windows-private-preflight-20261009-v3')
    expected_old_cloud = replacement(expected_old_cloud,
        b'qf-ft-upgrade-capacity-20261007-windows-private-preflight-005',
        b'qf-ft-upgrade-capacity-20261007-windows-private-preflight-003')
    assert private_cloud == expected_old_cloud
    private = replacement(original['qf_windows_private_maintenance.py'],
        b'qf-windows-private-preflight-20261009-v5', b'qf-windows-private-preflight-20261009-v6')
    private = replacement(private,
        b'qf-ft-upgrade-capacity-20261007-windows-private-preflight-005',
        b'qf-ft-upgrade-capacity-20261007-windows-private-preflight-006')
    client = replacement(original['local_worker_client.py'], b'VERSION = "1.1.23.158"', b'VERSION = "1.1.23.159"')
    client = replacement(client, b'qf-windows-private-preflight-20261009-v5', b'qf-windows-private-preflight-20261009-v6')
    files = dict(original)
    files.update({'local_worker_client.py': client, 'qf_windows_private_maintenance.py': private,
                  'qf_system_executable_custody.py': helper})
    changed = sorted(n for n in files if files[n] != original[n])
    assert changed == ['local_worker_client.py', 'qf_system_executable_custody.py', 'qf_windows_private_maintenance.py']
    assert files['qf_factory_maintenance_snapshot.py'] == original['qf_factory_maintenance_snapshot.py']
    save('cloud/manifest.json', cloud_manifest_raw)
    for name, raw in cloud.items():
        save('cloud/' + name, raw)
    modules = ('local_worker_client.py', 'qf_windows_private_maintenance.py', 'qf_system_executable_custody.py',
               'qf_factory_maintenance_snapshot.py', 'qf_worker_lifecycle.py', 'qf_harness_maintenance.py',
               'qf_process_scope.py', 'deepseek_harness_canary.py')
    for name in modules:
        save('runtime/worker/' + name, files[name])
    sys.path.insert(0, str(OUT / 'runtime/worker'))
    private_module = importlib.import_module('qf_windows_private_maintenance')
    snapshot = importlib.import_module('qf_factory_maintenance_snapshot')
    assert private_module.TASK_ID.endswith('-006') and private_module.CONTRACT.endswith('-v6')
    assert snapshot.SCOPE == manifest['factory_maintenance_snapshot']
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for info in infos:
            archive.writestr(copy.copy(info), files[info.filename])
    package = out.getvalue()
    new_manifest = copy.deepcopy(manifest)
    new_manifest.update(worker_version='V1.1.23.159', current_worker_version='V1.1.23.159',
        generated_at=datetime.now(timezone.utc).isoformat(), package_hash=sha(package),
        package_size_bytes=len(package), zip_sha256=sha(package), source_hash=sha(client),
        download_url=manifest['download_url'].replace('1.1.23.158.zip', '1.1.23.159.zip'),
        windows_private_maintenance=copy.deepcopy(private_module.SCOPE),
        files=[{'path': n, 'sha256': sha(raw), 'size_bytes': len(raw)} for n, raw in sorted(files.items())])
    allowed = {'worker_version', 'current_worker_version', 'generated_at', 'package_hash', 'package_size_bytes',
               'source_hash', 'download_url', 'windows_private_maintenance', 'files', 'zip_sha256'}
    assert all(new_manifest[k] == v for k, v in manifest.items() if k not in allowed)
    save('MANIFEST_ALIAS_CORRECTION.json', encoded({
        'old_manifest_sha256': OLD_MANIFEST, 'old_zip_sha256_alias': manifest.get('zip_sha256'),
        'old_actual_package_sha256': OLD_ZIP, 'new_package_hash': sha(package),
        'new_zip_sha256_alias': sha(package), 'old_frozen_unchanged': True,
        'active_consumers': ['local_worker_client._identity_from_manifest reads package_hash',
                             'local_worker_client._execute_worker_update reads package_hash',
                             'publisher pins SHA256 of actual archive'],
        'source': 'fixed158 client and manifest; 158/review/results.json nonblocking observation',
        'reason': 'Correct inherited stale transport alias only in new159 manifest; do not relabel old bytes.'}))
    manifest_raw = encoded(new_manifest)
    values = {'NEW_ZIP': sha(package), 'NEW_MANIFEST': sha(manifest_raw), 'NEW_SOURCE': sha(client),
              'OLD_ZIP': OLD_ZIP, 'OLD_MANIFEST': OLD_MANIFEST, 'OLD_SOURCE': manifest['source_hash']}
    assignments = {n.targets[0].id: n.value.value for n in ast.parse(old_publisher).body
                   if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant)}
    changes = {(k + ' = "' + assignments[k] + '"').encode(): (k + ' = "' + v + '"').encode() for k, v in values.items()}
    changes.update({b'1.1.23.158.zip': b'1.1.23.159.zip', b'1.1.23.158_manifest': b'1.1.23.159_manifest',
                    b'1.1.23.157"': b'1.1.23.158"', b'worker157-preimage': b'worker158-preimage',
                    b'idle157': b'idle158', b'read-only158': b'read-only159', b'qf158-r1-next': b'qf159-r1-next',
                    b'fixed_zero_model_readonly_private005_catalog_diagnostic_only_snapshot003_and004_preserved_no_redispatch': b'fixed_zero_model_readonly_private006_catalog_path_diagnostic_only_snapshot003_and004_and005_preserved_no_redispatch'})
    assert all(old in old_publisher for old in changes)
    pattern = re.compile(b'|'.join(re.escape(k) for k in sorted(changes, key=len, reverse=True)))
    publisher = pattern.sub(lambda m: changes[m[0]], old_publisher)
    assert not any(x in publisher for x in (b'1.1.23.157', b'worker157', b'idle157', b'qf158-r1-next', b'two_tasks_only'))
    # Real independent review is intentionally absent; build never self-signs it.
    assert not (OUT / 'review/results.json').exists()
    payload = {'task_id': private_module.TASK_ID, 'task_type': 'worker_system_observability',
        'target_node': 'local-01', 'priority': 30, 'require_worker_version': '1.1.23.159',
        'params': {'maintenance_contract': private_module.CONTRACT, 'read_only': True, 'no_model_call': True,
                   'research_only': True, 'trading_forbidden': True, 'live_forbidden': True, 'deploy_forbidden': True}}
    payload_raw = encoded(payload)
    record = {'schema': 'qf_worker159_candidate_v1', 'phase': 'BUILT_NOT_REVIEWED_NOT_PUBLISHED',
        'builder_thread_id': os.environ.get('CODEX_THREAD_ID'), 'package_sha256': sha(package),
        'manifest_sha256': sha(manifest_raw), 'publisher_sha256': sha(publisher), 'source_hash': sha(client),
        'baseline_package_sha256': OLD_ZIP, 'baseline_manifest_sha256': OLD_MANIFEST,
        'baseline_publisher_sha256': OLD_PUBLISHER, 'cloud_metadata_commit': REF,
        'cloud_payload_commit': cloud_manifest['commit'], 'cloud_manifest_sha256': CLOUD_MANIFEST_SHA,
        'source_pins': {n: sha(files[n]) for n in changed + ['qf_factory_maintenance_snapshot.py']},
        'files': 72, 'changed': changed, 'added': [], 'preserved_files': 69,
        'payload': {'filename': private_module.TASK_ID + '.json', 'sha256': sha(payload_raw)},
        'snapshot003_preserved_no_new_payload': True, 'old003_failure_preserved': True, 'old005_original_preserved': True, 'catalog_review_required_before_publication': True,
        'model_calls': 0, 'economic_results': 0, 'formal_acceptance': False,
        'native_qualification': 'NOT_RUN', 'production_modified': False, 'publication_executed': False}
    for name, raw in [('local-worker-client_windows_v1.1.23.159.zip', package),
                      ('local-worker-client_windows_v1.1.23.159_manifest.json', manifest_raw),
                      ('publish_worker159.py', publisher), (private_module.TASK_ID + '.json', payload_raw),
                      ('build.json', encoded(record))]:
        save(name, raw)
    for name in changed:
        save('diff/' + name + '.diff', ''.join(difflib.unified_diff(original[name].decode().splitlines(True),
            files[name].decode().splitlines(True), fromfile='158/' + name, tofile='159/' + name)).encode())
    save('diff/private-cloud-to159.diff', ''.join(difflib.unified_diff(private_cloud.decode().splitlines(True),
        private.decode().splitlines(True), fromfile='cloud-r2/private', tofile='159/private')).encode())
    save('diff/publisher.diff', ''.join(difflib.unified_diff(old_publisher.decode().splitlines(True),
        publisher.decode().splitlines(True), fromfile='qualified158/publisher', tofile='159/publisher')).encode())
    print(json.dumps(record))


if __name__ == '__main__':
    main()
