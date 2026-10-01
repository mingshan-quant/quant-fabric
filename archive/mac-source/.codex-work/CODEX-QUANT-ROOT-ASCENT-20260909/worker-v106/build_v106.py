"""CAS-bound v106 staging; no publication, installation or economic execution."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
OLD = ROOT.parent/'worker-v105'
CHANGED = ('local_worker_client.py', 'qf_original_export_recovery.py', 'qf_original_export_audit.py')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def build():
    pins = json.loads((ROOT/'BASE_PINS.json').read_bytes())
    pins.update({
        'local-worker-client_windows_v1_v105_manifest.json': '13ff52149c395fc3922f472013f2741fa93813f5ca568737f562d232c1347659',
        'CAS_RECEIPT.json': 'ff4fd80b73a4f4e398474f1cfb303e1a3e440cf4b0e5541847f9a992b8f8783b',
        'HANDOFF.md': '4a8cab4b5fafacb2a73fa5f6431ae04fe95248712968c20ceb91a27387520ab4',
    })
    for name, expected in pins.items():
        assert sha((OLD/name).read_bytes()) == expected, 'published v105 CAS mismatch: '+name
    manifest = json.loads((OLD/'local-worker-client_windows_v1_v105_manifest.json').read_bytes())
    with zipfile.ZipFile(OLD/'local-worker-client_windows_v1_v105.zip') as previous:
        members = {n: previous.read(n) for n in previous.namelist()}
    for item in manifest['files']:
        assert sha(members[item['path']]) == item['sha256']
    for name in CHANGED:
        members[name] = (ROOT/name).read_bytes()
    for name, raw in members.items():
        if name.endswith('.py'):
            compile(raw, name, 'exec')
    assert b'VERSION = "1.1.23.106"' in members['local_worker_client.py']
    verification = json.loads((ROOT/'verification.json').read_bytes())
    assert verification['passed'] and verification['source_sha256'] == sha(members['local_worker_client.py'])
    target = ROOT/'local-worker-client_windows_v1_v106.zip'
    with zipfile.ZipFile(target, 'w') as archive:
        for name, raw in sorted(members.items()):
            assert Path(name).name == name and '/' not in name and '\\' not in name
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 9, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    previous_correction = manifest.pop('staged_correction', None)
    if previous_correction:
        manifest['inherited_v105_staging_history'] = previous_correction
    diagnostic = dict(schema_version='original_export_recovery_diagnostic_v1',
        scope='same_original_execution_no_engine', new_capability=False,
        task_type='freqtrade_original_export_recovery', request_schema_unchanged=True,
        fields=['stage','source_role','exception_class','errno','error_code'],
        exception_messages=False, absolute_paths=False, secrets=False,
        failed_inventory_candidate_limit=1, failed_inventory_audit_validated=False,
        failed_inventory_recovery_allowed=False,
        original_config_scope='original_config_before_cli_overrides',
        resolved_setting_source='native_strategy_stats',
        max_open_trades_binding='max_open_trades_setting_not_pair_capped_max',
        starting_balance='actual_native_value_not_rewritten_to_requested_initial_balance',
        initial_balance_mismatch='observed_boundary_not_arithmetic_rewrite_or_recovery_failure',
        fee_validation='unchanged_per_trade_cashflow_contract', economic_rerun=False)
    now = datetime.now(timezone.utc).isoformat()
    manifest.update(worker_version='V1.1.23.106', current_worker_version='V1.1.23.106',
        manifest_id='local-worker-client_windows_v1_V1.1.23.106', generated_at=now, updated_at=now,
        package_hash=sha(target.read_bytes()), zip_sha256=sha(target.read_bytes()),
        source_hash=sha(members['local_worker_client.py']), package_size_bytes=target.stat().st_size,
        files=[dict(path=n, sha256=sha(raw)) for n, raw in sorted(members.items())],
        rollback=dict(scope='Main-owned formal v105 rollback', restores_worker_version='V1.1.23.105'),
        original_export_diagnostics=diagnostic,
        supersedes_published_release=dict(version='1.1.23.105', source_sha256=pins['local_worker_client.py'],
                                         package_sha256=pins['local-worker-client_windows_v1_v105.zip']))
    manifest_path = ROOT/'local-worker-client_windows_v1_v106_manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    receipt = dict(status='SEALED_STAGED_NOT_PUBLISHED', version='1.1.23.106',
        cas_bases={str(Path('worker-v105')/n): value for n, value in pins.items()},
        source_sha256=manifest['source_hash'], package_sha256=manifest['package_hash'],
        manifest_sha256=sha(manifest_path.read_bytes()),
        manifest_identity_sha256=sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',',':')).encode()),
        changed_source_sha256={n:sha(members[n]) for n in CHANGED},
        cashflow_helper_unchanged=True, capabilities_unchanged=True, diagnostic_contract=diagnostic,
        tests=verification['tests'])
    with zipfile.ZipFile(target) as archive:
        for name, raw in members.items():
            assert archive.read(name) == raw
            if name not in CHANGED:
                with zipfile.ZipFile(OLD/'local-worker-client_windows_v1_v105.zip') as previous:
                    assert archive.read(name) == previous.read(name)
    (ROOT/'CAS_RECEIPT.json').write_text(json.dumps(receipt, indent=2)+'\n')
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    build()
