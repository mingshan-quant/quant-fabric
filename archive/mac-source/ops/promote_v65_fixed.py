import hashlib
import json
import os
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path('/opt/quant-fabric')
PKG = ROOT / '11_packages'
V65_PACKAGE = PKG / 'local-worker-client_windows_v1_v65.zip'
V65_MANIFEST = PKG / 'local-worker-client_windows_v1_v65_manifest.json'
FIXED_PACKAGE = PKG / 'local-worker-client_windows_v1.zip'
FIXED_MANIFEST = PKG / 'local-worker-client_windows_v1_manifest.json'
FIXED_SOURCE = PKG / 'local-worker-client_windows_v1/local_worker_client.py'


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_copy(source: Path, target: Path) -> None:
    temp = target.with_name(f'.{target.name}.v65.{os.getpid()}.tmp')
    shutil.copy2(source, temp)
    os.replace(temp, target)


manifest = json.loads(V65_MANIFEST.read_text(encoding='utf-8'))
identity = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
if manifest.get('worker_version') != 'V1.1.23.65':
    raise SystemExit('v65_manifest_version_unexpected')
if sha(V65_PACKAGE) != manifest.get('package_hash'):
    raise SystemExit('v65_package_hash_mismatch')
if len(manifest.get('capabilities', [])) != 144:
    raise SystemExit('v65_capability_count_unexpected')
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
backup = ROOT / '08_backups' / ('V8-V65-PROMOTION-' + stamp)
backup.mkdir(parents=True, exist_ok=False)
preimage = {}
for path in (FIXED_PACKAGE, FIXED_MANIFEST, FIXED_SOURCE):
    destination = backup / path.relative_to(ROOT)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, destination)
    preimage[str(path.relative_to(ROOT))] = sha(path)
atomic_copy(V65_PACKAGE, FIXED_PACKAGE)
atomic_copy(V65_MANIFEST, FIXED_MANIFEST)
with zipfile.ZipFile(V65_PACKAGE) as archive:
    source = archive.read('local_worker_client.py')
temp_source = FIXED_SOURCE.with_name(f'.{FIXED_SOURCE.name}.v65.{os.getpid()}.tmp')
temp_source.write_bytes(source)
os.replace(temp_source, FIXED_SOURCE)
if sha(FIXED_PACKAGE) != manifest['package_hash'] or sha(FIXED_SOURCE) != manifest['source_hash']:
    raise SystemExit('v65_fixed_endpoint_post_write_hash_mismatch')
record = {
    'schema_version': 'v8_worker_release_promotion_v1',
    'event': 'v8_worker_release_promoted',
    'delivery_id': 'v8_terminal_release_worker_cleanup_v65_promotion_20260821',
    'applied_at': datetime.now(timezone.utc).isoformat(),
    'source': {
        'version': manifest['worker_version'],
        'package_hash': sha(FIXED_PACKAGE),
        'source_hash': sha(FIXED_SOURCE),
        'manifest_identity': identity,
        'manifest_file_sha256': sha(FIXED_MANIFEST),
        'capability_count': len(manifest.get('capabilities', [])),
    },
    'fixed_paths': {'package': str(FIXED_PACKAGE), 'manifest': str(FIXED_MANIFEST), 'source': str(FIXED_SOURCE)},
    'backup_path': str(backup),
    'preimage': preimage,
    'rollback': 'restore backup_path files atomically and validate preimage hashes',
    'trading_boundary': 'research-only engineering; no forward dry-run, live-small, live trading, funds or API key changes',
}
report = ROOT / '04_reports/v8_v65_promotion_applied_20260821.json'
report.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
print(json.dumps({'status': 'PUBLISHED_FIXED_ENDPOINT', 'backup': str(backup), 'report': str(report), 'record_sha256': sha(report), 'source': record['source']}, ensure_ascii=False))
