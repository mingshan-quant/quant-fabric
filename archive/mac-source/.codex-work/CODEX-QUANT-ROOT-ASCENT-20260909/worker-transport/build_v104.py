"""Build an unpublished v104 package ONLY in this owned staging directory."""
import hashlib
from datetime import datetime, timezone
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent
PINS = {
    'worker-candidate/local_worker_client.py': 'cb8cfb18e732b17cbeb85021fa313bb004a090eb7bb1c39519df1c8a156e72cb',
    'economic-audit/candidate/patched/local_worker_client.py': 'ee0f6d811bee82065f138fe50600ed4f04ad3238394b0613dcb468c426e78658',
    'worker-package/local-worker-client_windows_v1_manifest.json': '0ddb5a38516ff6d25e67e69ee2134d337516acda0e7ec14cc899b5c316486801',
    'worker-package/local-worker-client_windows_v1.zip': 'ddf7e18f9dac61b83056b2d0bd3eccf60321dd57fc353a16c8d29348a32b7e36',
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build():
    for name, expected in PINS.items():
        assert sha((BASE / name).read_bytes()) == expected, 'CAS base changed: ' + name
    manifest = json.loads((BASE / 'worker-package/local-worker-client_windows_v1_manifest.json').read_text())
    with zipfile.ZipFile(BASE / 'worker-package/local-worker-client_windows_v1.zip') as archive:
        members = {info.filename: archive.read(info) for info in archive.infolist()}
    for item in manifest['files']:
        assert sha(members[item['path']]) == item['sha256']
    assert sha(members['local_worker_client.py']) == PINS['worker-candidate/local_worker_client.py']
    for name in ('local_worker_client.py', 'qf_research_artifact_transport.py'):
        members[name] = (ROOT / name).read_bytes()
        compile(members[name], name, 'exec')
    assert b'VERSION = "1.1.23.104"' in members['local_worker_client.py']
    destination = ROOT / 'local-worker-client_windows_v1_v104.zip'
    with zipfile.ZipFile(destination, 'w') as archive:
        for name, data in sorted(members.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 9, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    capability = 'research_input_artifact_bounded_transport_v1123_104'
    for key in ('capabilities', 'required_capabilities', 'routing_capabilities', 'runtime_capabilities'):
        manifest[key] = list(dict.fromkeys(manifest.get(key, []) + [capability]))
    manifest.update(worker_version='V1.1.23.104', current_worker_version='V1.1.23.104',
                    manifest_id='local-worker-client_windows_v1_V1.1.23.104',
                    generated_at=datetime.now(timezone.utc).isoformat(), updated_at=datetime.now(timezone.utc).isoformat(),
                    package_hash=sha(destination.read_bytes()), zip_sha256=sha(destination.read_bytes()),
                    source_hash=sha(members['local_worker_client.py']), package_size_bytes=destination.stat().st_size,
                    files=[dict(path=name, sha256=sha(data)) for name, data in sorted(members.items())],
                    rollback=dict(scope='formal v103 package rollback by Main only', restores_worker_version='V1.1.23.103'),
                    research_artifact_transport_patch=dict(max_attempts=3, manifest_max_bytes=1048576,
                        bundle_max_bytes=134217728, manifest_total_seconds=120, bundle_total_seconds=300,
                        atomic=True, pinned_hash=True, subprocess_deadline=True, redirects=False,
                        fallback=False, economic_threshold_changes=False))
    # v103 claimed all native metrics unchanged; v104 includes the exact Kepler
    # percent fallback correction, so do not carry that broader claim forward.
    manifest['cashflow_evidence_patch']['legacy_native_metrics_preserved'] = False
    manifest['profit_percent_semantics'] = 'native_pct_or_ratio_times_100_v1'
    target = ROOT / 'local-worker-client_windows_v1_v104_manifest.json'
    target.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n')
    receipt = dict(status='STAGED_NOT_PUBLISHED', version='1.1.23.104', cas_bases=PINS,
                   source_sha256=manifest['source_hash'], helper_sha256=sha(members['qf_research_artifact_transport.py']),
                   package_sha256=manifest['package_hash'], manifest_sha256=sha(target.read_bytes()),
                   manifest_identity_sha256=sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                                          separators=(',', ':')).encode()))
    (ROOT / 'CAS_RECEIPT.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    build()
