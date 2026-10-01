"""Generate an append-only local handoff manifest; no network or deployment."""
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path

R = Path(__file__).resolve().parent
B = R.parent
rels = ['06_services/cloud-hub-api/main.py', '10_scripts/reporting_snapshot.py']


def save(path, raw):
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('frozen content differs: ' + str(path))
        return
    with path.open('xb') as stream:
        stream.write(raw)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


tests = json.loads((R/'test-results.json').read_text())
assert tests['tests'] == 36 and tests['errors'] == tests['failures'] == 0
for rel in rels:
    assert tests['source_hashes'][rel] == sha(R/'candidate'/rel)
    diff = ''.join(difflib.unified_diff((R/'preimage'/rel).read_text().splitlines(True),
                                      (R/'candidate'/rel).read_text().splitlines(True),
                                      fromfile=rel, tofile=rel))
    save(R/('api.patch' if rel.startswith('06_') else 'report-reader.patch'), diff.encode())

paths = [R/'README.md', R/'test_revision2.py', R/'test-results.json', R/'freeze.py',
         R/'api.patch', R/'report-reader.patch', B/'test_integrity.py', B/'report-p0.json',
         B/'source-p0.json', B/'custody-p0.json', B/'custody-conventions-p0.json',
         B/'correction-candidate.json', B/'MANIFEST.json']
paths.extend(R/scope/rel for scope in ('preimage', 'candidate') for rel in rels)
paths.extend((B/'custody').glob('*.json'))
manifest = {
    'schema': 'terminal_release_integrity_staged_revision_v2',
    'status': 'LOCAL_FROZEN_BUILDER_CANDIDATE_NOT_DEPLOYED',
    'frozen_at': datetime.now(timezone.utc).isoformat(),
    'parent_manifest': {'path': '../MANIFEST.json', 'sha256': sha(B/'MANIFEST.json')},
    'changes': [{'path': rel, 'preimage_sha256': sha(R/'preimage'/rel),
                 'candidate_sha256': sha(R/'candidate'/rel)} for rel in rels],
    'tests': {'count': tests['tests'], 'failures': 0, 'errors': 0,
              'builder_only': True, 'native_hub_validation': 'MAIN_PENDING'},
    'raw_4061': 'NOT_RECOVERED_IN_BOUNDED_SEARCH_NOT_FABRICATED',
    'raw_4062': 'EXACT_SURVIVING_BYTES_PRESERVED',
    'report_root': 'PENDING_ACTIVATION_RECEIPT_REJECTED_BY_TERMINAL_ONLY_FILTER',
    'later_release_is_cause_of_report_binding_error': False,
    'terminal_lifecycle_and_trust_signing_logic_changed': False,
    'remote_writes': False, 'production_deployment': False,
    'formal_acceptance': 'NOT_PERFORMED',
    'next_consumer': 'Main native tests/CAS/deployment; existing Hermes independent acceptance',
    'artifacts': [{'path': str(p.relative_to(B)), 'relative_to': 'terminal-release-integrity',
                   'sha256': sha(p), 'bytes': p.stat().st_size} for p in paths],
}
path = R/'MANIFEST.json'
if path.exists():
    prior = json.loads(path.read_text())
    manifest['frozen_at'] = prior['frozen_at']
save(path, (json.dumps(manifest, indent=2, ensure_ascii=True)+'\n').encode())
print(json.dumps({'manifest': str(path), 'sha256': sha(path), 'changes': manifest['changes']}, indent=2))
