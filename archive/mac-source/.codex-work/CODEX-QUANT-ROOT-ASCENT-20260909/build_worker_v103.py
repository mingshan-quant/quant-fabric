import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent / 'CODEX_SINGLE_RELAY_RESEARCH_SUPPLY_AND_TRANSPORT_CLOSURE_20260907'
ZIP_BASE = BASE / 'local-worker-client_windows_v1_v102.zip'
MANIFEST_BASE = BASE / 'local-worker-client_windows_v1_v102_manifest.json'
STAGE = ROOT / 'worker-package'
STAGE.mkdir(exist_ok=True)


def sha(data):
    return hashlib.sha256(data).hexdigest()


manifest = json.loads(MANIFEST_BASE.read_text())
assert sha(ZIP_BASE.read_bytes()) == manifest['package_hash'] == '5b2bc34214b1f1278a2ef417324c501125d17210ecf49aaa35b3e6cc414a079a'
with zipfile.ZipFile(ZIP_BASE) as archive:
    members = {info.filename: archive.read(info) for info in archive.infolist()}
for item in manifest['files']:
    assert sha(members[item['path']]) == item['sha256']
for name in ('local_worker_client.py', 'qf_research_cashflow.py', 'qf_worker_host_observability.py'):
    members[name] = (ROOT / 'worker-candidate' / name).read_bytes()
    compile(members[name], name, 'exec')
assert b'VERSION = "1.1.23.103"' in members['local_worker_client.py']
destination = STAGE / 'local-worker-client_windows_v1.zip'
with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for name, content in sorted(members.items()):
        assert '/' not in name and '\\' not in name and not name.startswith('.')
        info = zipfile.ZipInfo(name, date_time=(2026, 9, 9, 0, 0, 0))
        info.external_attr = 0o644 << 16
        archive.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
capabilities = ['freqtrade_trade_cashflow_evidence_v1', 'worker_host_observability_v1']
for key in ('capabilities', 'required_capabilities', 'routing_capabilities', 'runtime_capabilities'):
    manifest[key] = list(dict.fromkeys(manifest.get(key, []) + capabilities))
manifest.update(worker_version='V1.1.23.103', current_worker_version='V1.1.23.103',
                manifest_id='local-worker-client_windows_v1_V1.1.23.103',
                generated_at=datetime.now(timezone.utc).isoformat(),
                updated_at=datetime.now(timezone.utc).isoformat(),
                package_hash=sha(destination.read_bytes()), zip_sha256=sha(destination.read_bytes()),
                source_hash=sha(members['local_worker_client.py']), package_size_bytes=destination.stat().st_size,
                files=[{'path': name, 'sha256': sha(content)} for name, content in sorted(members.items())],
                rollback={'scope': 'restore pre-publication V1.1.23.102 package via formal Worker update',
                          'restores_worker_version': 'V1.1.23.102',
                          'preimage': '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/preimage-worker-v102'},
                cashflow_evidence_patch={'contract': 'cashflow_evidence_v1', 'required_only_when_requested': True,
                                        'legacy_native_metrics_preserved': True, 'economic_acceptance': False})
manifest_path = STAGE / 'local-worker-client_windows_v1_manifest.json'
manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n')
identity = sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())
task = json.loads((BASE / 'worker_self_update_v102_payload.json').read_text())
task.update(task_id='root-ascent-20260909-worker-v103-update-001', require_worker_version='V1.1.23.102')
task['params'].update(package_hash=manifest['package_hash'], source_hash=manifest['source_hash'],
                      manifest_identity_hash=identity, target_worker_version='1.1.23.103',
                      mutation_scope='requested_cashflow_evidence_and_readonly_host_capacity',
                      task_source='CODEX-QUANT-ROOT-ASCENT-20260909')
(STAGE / 'worker_self_update.json').write_text(json.dumps(task, indent=2) + '\n')
result = {'package_sha256': manifest['package_hash'], 'source_sha256': manifest['source_hash'],
          'manifest_sha256': sha(manifest_path.read_bytes()), 'manifest_identity_sha256': identity,
          'base_package_sha256': sha(ZIP_BASE.read_bytes()), 'package_files': len(members)}
(STAGE / 'build_receipt.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
