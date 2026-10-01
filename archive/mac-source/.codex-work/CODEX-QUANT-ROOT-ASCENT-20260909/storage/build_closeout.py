#!/usr/bin/env python3
"""Bind this owned delivery and verify retained original audit artifacts."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
baseline = {}
for line in (ROOT/'SHA256SUMS').read_text().splitlines():
    digest, rel = line.split('  ', 1)
    assert sha(ROOT/rel) == digest, 'original audit artifact changed: '+rel
    baseline[rel] = digest
assert sha(ROOT/'native-dnf/pre-delete.json') == json.loads(
    (ROOT/'native-dnf/execution-receipt.json').read_text())['predelete_manifest_sha256']
weekly = json.loads((ROOT/'weekly-minimal/execution-receipt.json').read_text())
assert sha(ROOT/'weekly-minimal/maintenance_retention_v2.py') == weekly['new_sha256']
assert weekly['status'] == 'COMPLETE' and all(c['exit'] == 0 for c in weekly['checks'])
excluded = {'EXECUTED_FILES.json', 'CLOSEOUT_SHA256SUMS'}
files = []
for p in sorted(ROOT.rglob('*')):
    if not p.is_file() or p.name in excluded or '__pycache__' in p.parts:
        continue
    rel = str(p.relative_to(ROOT))
    files.append({'path': str(p), 'relative': rel, 'sha256': sha(p), 'bytes': p.stat().st_size,
                  'baseline': 'PRESERVED_ORIGINAL_AUDIT' if rel in baseline else 'ADDED_OWNED_WORK'})
receipt = {'schema': 'storage-execution-local-files-v1', 'original_bundle_files_verified': len(baseline),
           'local_write_scope': str(ROOT), 'files': files,
           'production_code_files_changed': [weekly['target']],
           'production_cache_deletion_manifest': str(ROOT/'native-dnf/pre-delete.json'),
           'remote_owned_paths': str(ROOT/'native-weekly-closeout.json')}
(ROOT/'EXECUTED_FILES.json').write_text(json.dumps(receipt, indent=2, sort_keys=True)+'\n')
files.append({'relative': 'EXECUTED_FILES.json', 'sha256': sha(ROOT/'EXECUTED_FILES.json')})
(ROOT/'CLOSEOUT_SHA256SUMS').write_text(''.join(x['sha256']+'  '+x['relative']+'\n' for x in files))
for row in files:
    assert sha(ROOT/row['relative']) == row['sha256']
print(json.dumps({'original_files_preserved': len(baseline), 'closeout_files_verified': len(files),
                  'manifest': str(ROOT/'EXECUTED_FILES.json'), 'status': 'PASS'}, indent=2))
