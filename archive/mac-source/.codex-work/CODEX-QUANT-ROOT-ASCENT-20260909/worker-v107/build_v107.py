"""Build the bounded, unpublished 107 successor from the sealed 106 release."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
OLD = ROOT.parent / 'worker-v106'
SOURCE_SHA = '2748c30830019efb05237a1dc3ebc131084e966ed1b04ec1d7113b2419639309'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def create(name, raw):
    with (ROOT / name).open('xb') as handle:
        handle.write(raw)


def build():
    pins = json.loads((ROOT / 'BASE_PINS.json').read_bytes())
    bases = pins['worker-v106']
    for name, expected in bases.items():
        assert sha((OLD / name).read_bytes()) == expected, 'sealed 106 CAS mismatch: ' + name
    assert sha((ROOT / 'audited-initial-balance.patch').read_bytes()) == pins['audited_patch_sha256']
    old_manifest = json.loads((OLD / 'local-worker-client_windows_v1_v106_manifest.json').read_bytes())
    manifest = json.loads(json.dumps(old_manifest))
    with zipfile.ZipFile(OLD / 'local-worker-client_windows_v1_v106.zip') as previous:
        assert len(previous.namelist()) == len(set(previous.namelist())) == 20
        previous_members = {name: previous.read(name) for name in previous.namelist()}
    assert set(previous_members) == {item['path'] for item in old_manifest['files']}
    members = {}
    for item in old_manifest['files']:
        name = item['path']
        assert Path(name).name == name and '/' not in name and '\\' not in name
        assert sha(previous_members[name]) == item['sha256']
        members[name] = (ROOT / name).read_bytes()
        if name != 'local_worker_client.py':
            assert members[name] == previous_members[name], 'unrelated member changed: ' + name
        if name.endswith('.py'):
            compile(members[name], name, 'exec')
    assert sha(members['local_worker_client.py']) == SOURCE_SHA
    assert b'VERSION = "1.1.23.107"' in members['local_worker_client.py']
    verification = json.loads((ROOT / 'verification.json').read_bytes())
    assert verification['passed'] and verification['tests'] == 93
    assert verification['source_sha256'] == SOURCE_SHA
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, raw in sorted(members.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 9, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    package = buffer.getvalue()
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(members)
        for name, raw in members.items():
            assert archive.read(name) == raw
    contract = dict(
        scope='future_structured_backtest_execution_binding_only',
        parameter='initial_balance', native_flag='--dry-run-wallet',
        validation='present_JSON_number_finite_positive_nonboolean_before_artifact_IO',
        absent_parameter='unchanged_legacy_behavior',
        native_argument_encoding='Python_float_then_string',
        native_configuration_fixture_version='2026.8',
        audited_patch_sha256=pins['audited_patch_sha256'],
        minimum_worker_version='1.1.23.107', exact_release_identity_required=True,
        new_capability=False, request_schema_changed=False,
        original_export_recovery_unchanged=True,
        historical_actual_balance='UNKNOWN_until_original_native_evidence',
        historical_rebasing=False, economic_rerun_authorized=False,
        economic_threshold_changes=False, transport_retry_changes=False,
    )
    now = datetime.now(timezone.utc).isoformat()
    manifest.update(
        worker_version='V1.1.23.107', current_worker_version='V1.1.23.107',
        manifest_id='local-worker-client_windows_v1_V1.1.23.107',
        generated_at=now, updated_at=now, source_hash=SOURCE_SHA,
        package_hash=sha(package), zip_sha256=sha(package), package_size_bytes=len(package),
        files=[dict(path=name, sha256=sha(raw)) for name, raw in sorted(members.items())],
        rollback=dict(scope='Main-owned formal v106 rollback', restores_worker_version='V1.1.23.106'),
        supersedes_published_release=dict(version='1.1.23.106',
            source_sha256=bases['local_worker_client.py'],
            package_sha256=bases['local-worker-client_windows_v1_v106.zip']),
        future_initial_balance_binding=contract,
    )
    changed_keys = {key for key in set(manifest) | set(old_manifest)
                    if manifest.get(key) != old_manifest.get(key)}
    assert changed_keys == {
        'worker_version', 'current_worker_version', 'manifest_id', 'generated_at', 'updated_at',
        'source_hash', 'package_hash', 'zip_sha256', 'package_size_bytes', 'files', 'rollback',
        'supersedes_published_release', 'future_initial_balance_binding',
    }
    for name in ('original_export_recovery', 'original_export_diagnostics', 'capabilities'):
        assert manifest[name] == old_manifest[name]
    raw_manifest = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode()
    receipt = dict(
        status='SEALED_STAGED_NOT_PUBLISHED', version='1.1.23.107',
        cas_bases={str(Path('worker-v106') / name): digest for name, digest in bases.items()},
        source_sha256=SOURCE_SHA, package_sha256=sha(package),
        manifest_sha256=sha(raw_manifest), manifest_identity_sha256=sha(canonical(manifest)),
        changed_source_sha256={'local_worker_client.py': SOURCE_SHA},
        unchanged_helper_sha256={name: sha(raw) for name, raw in sorted(members.items())
                                 if name.endswith('.py') and name != 'local_worker_client.py'},
        package_members=len(members), unchanged_package_members=19,
        manifest_changed_keys=sorted(changed_keys),
        helper_identities_unchanged=True, capabilities_unchanged=True,
        original_export_recovery_unchanged=True, future_initial_balance_binding=contract,
        tests=verification['tests'], focused_balance_tests=14, inherited_v106_tests=77,
        release_scope_tests=2, verification_sha256=sha((ROOT / 'verification.json').read_bytes()),
        test_output_sha256=sha((ROOT / 'test_results.txt').read_bytes()),
        windows_native_engine_acceptance=False, live_writes=False, task_dispatch=False,
    )
    for name, expected in bases.items():
        assert sha((OLD / name).read_bytes()) == expected
    create('local-worker-client_windows_v1_v107.zip', package)
    create('local-worker-client_windows_v1_v107_manifest.json', raw_manifest)
    create('CAS_RECEIPT.json', (json.dumps(receipt, indent=2) + '\n').encode())
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    build()
