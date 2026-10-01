"""CAS-bound unpublished successor build. Writes only beside this script."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent
PINS = {
    'worker-transport/local_worker_client.py': 'd661c3c9132c1dafe2ac6bc1cfbf45db6e1e25ff038c59bc9f210a088f2f9cfd',
    'worker-transport/local-worker-client_windows_v1_v104.zip': '40f2b67e46bcb7fa153d4604289e56fa76bea060c99fc426aa794a4622bad39f',
    'worker-transport/local-worker-client_windows_v1_v104_manifest.json': '50a093c4c1b8570c88ac6cae85ac1030d9ff45f58217bc300fa42c9caac32ef9',
    'worker-candidate/qf_research_cashflow.py': '27c0915d0b274eae610950c71c33c9067e1f0a523e989c5f27ef32348c45f6c0',
}
CHANGED = ('local_worker_client.py', 'qf_research_cashflow.py',
           'qf_original_export_recovery.py', 'qf_original_export_audit.py')
CAPABILITIES = ['native_profit_decimal_serialization_v1123_105',
                'native_stake_rounding_interval_v1123_105',
                'freqtrade_original_export_recovery_v1123_105']
PREDECESSOR = 'dd0e15b80ee640235151ec7f84b45ed22cc991d69cb50a64b65246ba41961858'
PRESERVED = 'superseded/r1-' + PREDECESSOR
CORRECTION = dict(
    schema_version='unpublished_worker_stage_correction_v1', stage_revision='r2',
    predecessor_package_sha256=PREDECESSOR,
    predecessor_source_sha256='6695121dbbab8c003b65863cf743468df88bfbf8da758a642f0b731942e8ab61',
    predecessor_manifest_sha256='3a32a24407d3e380f64a4d85bf08679fd1b3bdc02789b2fad2b639beb8dfdddf',
    predecessor_manifest_identity_sha256='bf7bfd42a3df23381c4262765ec0b7f6e926509b0899e503603a373a373ef913',
    preserved_release_directory=PRESERVED, predecessor_published=False,
    authorized_version_reuse='unpublished_105_staging_revision_only',
    findings=['R2-F1_original_task_handler_boundary', 'cross_task_duplicate_archive_false_success'],
    corrected_members=['local_worker_client.py'],
    changes=['actual_execute_task_and_live_claim_context_required_before_recovery_reads',
             'original_task_and_claim_forbidden_current_runtime_generation_required',
             'local_duplicate_sentinel_is_not_current_claim_upload_receipt'],
    generic_upload_behavior_changed=False, economic_contract_changed=False,
    request_schema_changed=False, original_task_mutated=False, economic_rerun=False)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build():
    preservation = json.loads((ROOT / PRESERVED / 'PRESERVATION.json').read_bytes())
    for name, expected in preservation['files'].items():
        assert sha((ROOT / PRESERVED / name).read_bytes()) == expected, 'preserved R1 changed: ' + name
    for name in CHANGED:
        if name not in CORRECTION['corrected_members']:
            assert (ROOT / name).read_bytes() == (ROOT / PRESERVED / name).read_bytes(), 'R2 scope drift: ' + name
    for name, expected in PINS.items():
        assert sha((BASE / name).read_bytes()) == expected, 'CAS base changed: ' + name
    old_manifest = BASE / 'worker-transport/local-worker-client_windows_v1_v104_manifest.json'
    manifest = json.loads(old_manifest.read_bytes())
    with zipfile.ZipFile(BASE / 'worker-transport/local-worker-client_windows_v1_v104.zip') as archive:
        members = {info.filename: archive.read(info) for info in archive.infolist()}
    assert len(members) == len(manifest['files'])
    for item in manifest['files']:
        assert sha(members[item['path']]) == item['sha256']
    assert sha(members['local_worker_client.py']) == PINS['worker-transport/local_worker_client.py']
    assert sha(members['qf_research_cashflow.py']) == PINS['worker-candidate/qf_research_cashflow.py']
    for name in CHANGED:
        members[name] = (ROOT / name).read_bytes()
    for name, raw in members.items():
        if name.endswith('.py'):
            compile(raw, name, 'exec')
    assert b'VERSION = "1.1.23.105"' in members['local_worker_client.py']
    target = ROOT / 'local-worker-client_windows_v1_v105.zip'
    with zipfile.ZipFile(target, 'w') as archive:
        for name, data in sorted(members.items()):
            assert Path(name).name == name and '/' not in name and '\\' not in name
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 9, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    for key in ('capabilities', 'required_capabilities', 'routing_capabilities', 'runtime_capabilities'):
        manifest[key] = list(dict.fromkeys(manifest.get(key, []) + CAPABILITIES))
    for key in ('worker_version', 'current_worker_version'):
        manifest[key] = 'V1.1.23.105'
    manifest.update(manifest_id='local-worker-client_windows_v1_V1.1.23.105',
                    generated_at=datetime.now(timezone.utc).isoformat(), updated_at=datetime.now(timezone.utc).isoformat(),
                    package_hash=sha(target.read_bytes()), zip_sha256=sha(target.read_bytes()),
                    source_hash=sha(members['local_worker_client.py']), package_size_bytes=target.stat().st_size,
                    files=[dict(path=name, sha256=sha(raw)) for name, raw in sorted(members.items())],
                    rollback=dict(scope='Main-owned formal v104 package rollback', restores_worker_version='V1.1.23.104'),
                    cashflow_serialization_patch=dict(selected_fields_only=True, global_default_str=False,
                        decimal_encoding='lossless_decimal_string', native_profit_tolerance='0.0000001',
                        stake_rounding_interval='0.000000005_times_leverage_for_native_8dp_stake',
                        economic_threshold_changes=False),
                    original_export_recovery=dict(task_type='freqtrade_original_export_recovery',
                        protocol='original_export_recovery_request_v1', operation=['inventory', 'recover'],
                        new_maintenance_claim_required=True, original_worker_version='1.1.23.104',
                        original_task_id='root-ascent-20260909-carry-001-r1-compat1',
                        local_audit_pins_required=True, economic_rerun=False,
                        arbitrary_paths=False, protected_oos_access=False),
                    staged_correction=CORRECTION)
    manifest_path = ROOT / 'local-worker-client_windows_v1_v105_manifest.json'
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n')
    receipt = dict(status='STAGED_NOT_PUBLISHED', version='1.1.23.105', cas_bases=PINS,
                   source_sha256=manifest['source_hash'],
                   changed_source_sha256={name: sha(members[name]) for name in CHANGED},
                   package_sha256=manifest['package_hash'], manifest_sha256=sha(manifest_path.read_bytes()),
                   manifest_identity_sha256=sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                                          separators=(',', ':')).encode()),
                   required_new_capabilities=CAPABILITIES, staged_correction=CORRECTION)
    (ROOT / 'CAS_RECEIPT.json').write_text(json.dumps(receipt, indent=2) + '\n')
    correction = dict(CORRECTION, status='SEALED_STAGED_NOT_PUBLISHED',
                      source_sha256=receipt['source_sha256'], package_sha256=receipt['package_sha256'],
                      manifest_sha256=receipt['manifest_sha256'],
                      manifest_identity_sha256=receipt['manifest_identity_sha256'])
    (ROOT / 'STAGE_CORRECTION.json').write_text(json.dumps(correction, indent=2) + '\n')
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    build()
