"""Seal only the new review and report source CAS without touching shared files."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    tests = json.loads((HERE/'test_results.json').read_text())
    assert tests['passed'] and tests['tests'] == 10
    source = json.loads((HERE/'source_inventory.json').read_text())
    current = {name: {'reviewed': row['sha256'], 'current': sha(Path(row['path']))}
               for name, row in source['local'].items()}
    for row in current.values():
        row['unchanged_since_snapshot'] = row['current'] == row['reviewed']
    parent_seal = HERE.parent/'FILES_SHA256.json'
    old = json.loads(parent_seal.read_text())
    parent_checks = {row['path']: sha(HERE.parent/row['path']) == row['sha256'] for row in old['new_files']}
    target = HERE/'FILES_SHA256.json'
    files = [{'path': str(p.relative_to(HERE)), 'bytes': p.stat().st_size, 'sha256': sha(p)}
             for p in sorted(HERE.rglob('*')) if p.is_file() and p != target]
    result = {'sealed_at': datetime.now(timezone.utc).isoformat(), 'files': files,
              'excluded_self': target.name, 'source_CAS': current,
              'prior_initial_balance_audit_files_unchanged': all(parent_checks.values()),
              'prior_changed_paths': [p for p, ok in parent_checks.items() if not ok],
              'status': 'BUILDER_REVIEW_COMPLETE_NOT_ACCEPTANCE', 'tests': '10_PASS',
              'hub_mutation': False, 'original_outcome_read': False, 'windows_access': False,
              'shared_code_or_noether_files_modified': False}
    target.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps({'manifest_sha256': sha(target), 'file_count': len(files)+1,
                      'source_CAS': current, 'prior_audit_unchanged': result['prior_initial_balance_audit_files_unchanged'],
                      'patch_sha256': sha(HERE/'UNAPPLIED-minimal-recovery-scope-guard.patch'),
                      'tests': '10_PASS'}, indent=2))


if __name__ == '__main__':
    main()
