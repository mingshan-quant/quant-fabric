import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path('/opt/quant-fabric')
PKG = ROOT / '11_packages'
V64_PACKAGE = PKG / 'local-worker-client_windows_v1_v64.zip'
V64_MANIFEST = PKG / 'local-worker-client_windows_v1_v64_manifest.json'
FIXED_PACKAGE = PKG / 'local-worker-client_windows_v1.zip'
FIXED_MANIFEST = PKG / 'local-worker-client_windows_v1_manifest.json'
FIXED_SOURCE = PKG / 'local-worker-client_windows_v1/local_worker_client.py'
REPORT = ROOT / '04_reports/v8_v64_promotion_dry_run_20260821.json'


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


manifest = json.loads(V64_MANIFEST.read_text(encoding='utf-8'))
identity = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
if manifest.get('worker_version') != 'V1.1.23.64':
    raise SystemExit('v64_manifest_version_unexpected')
if sha(V64_PACKAGE) != manifest.get('package_hash'):
    raise SystemExit('v64_package_hash_mismatch')
if len(manifest.get('capabilities', [])) != 144:
    raise SystemExit('v64_capability_count_unexpected')
preimage = {str(path.relative_to(ROOT)): sha(path) for path in (FIXED_PACKAGE, FIXED_MANIFEST, FIXED_SOURCE)}
record = {
    'schema_version': 'v8_worker_release_promotion_dry_run_v1',
    'event': 'v8_worker_release_promotion_dry_run',
    'delivery_id': 'v8_deepseek_capability_report_alignment_v64_promotion_20260821',
    'generated_at': datetime.now(timezone.utc).isoformat(),
    'action': 'replace fixed package, manifest and source atomically after preimage review',
    'source': {
        'version': manifest['worker_version'],
        'package_hash': sha(V64_PACKAGE),
        'source_hash': manifest['source_hash'],
        'manifest_identity': identity,
        'manifest_file_sha256': sha(V64_MANIFEST),
        'capability_count': len(manifest['capabilities']),
    },
    'preimage': preimage,
    'rollback': 'restore the three preimage files from the promotion backup and validate hashes',
    'consumer_impact': 'local-01 worker release endpoint and subsequent self-update task only',
    'trading_boundary': 'research-only engineering; no forward dry-run, live-small, live trading, funds or API key changes',
    'status': 'DRY_RUN_READY',
}
REPORT.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
print(json.dumps({'status': record['status'], 'report': str(REPORT), 'report_sha256': sha(REPORT), 'preimage': preimage, 'source': record['source']}, ensure_ascii=False))
