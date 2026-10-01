"""Final bounded CAS and hash inventory; writes only this audit's inventory."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from stage_candidate import HERE, candidate_source, patch_text


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    inventory = json.loads((HERE / 'source_inventory.json').read_text())
    for row in inventory['workers'].values():
        for path_key, hash_key in (('source_path', 'source_sha256'), ('zip_path', 'zip_sha256'),
                                   ('manifest_path', 'manifest_sha256')):
            assert sha(Path(row[path_key])) == row[hash_key], 'source_package_CAS_changed'
    for row in inventory['official']:
        assert sha(HERE / row['path']) == row['sha256'], 'official_reference_changed'
    tests = json.loads((HERE / 'test_results.json').read_text())
    assert tests['passed'] and tests['tests_run'] == 14 and tests['errors'] == tests['failures'] == 0
    before, after = candidate_source()
    assert (HERE / 'future-only-initial-balance.patch').read_text() == patch_text(before, after)
    metadata = json.loads((HERE / 'candidate_manifest.json').read_text())
    assert sha(HERE / 'future-only-initial-balance.patch') == metadata['patch_sha256']
    assert hashlib.sha256(after.encode()).hexdigest() == metadata['candidate_source_sha256']
    target = HERE / 'FILES_SHA256.json'
    files = []
    for path in sorted(HERE.rglob('*')):
        assert not path.is_symlink(), 'unexpected_symlink'
        if path.is_file() and path != target:
            assert path.stat().st_size <= 1_048_576, 'unexpected_large_audit_file'
            files.append({'path': str(path.relative_to(HERE)), 'bytes': path.stat().st_size,
                          'sha256': sha(path)})
    result = {
        'sealed_at': datetime.now(timezone.utc).isoformat(), 'root': str(HERE),
        'status': 'BUILDER_AUDIT_COMPLETE_NOT_ACCEPTANCE', 'historical_actual_balance': 'UNKNOWN',
        'new_files': files, 'excluded_self': 'FILES_SHA256.json',
        'final_104_106_source_zip_manifest_CAS': 'PASS', 'tests': '14_PASS',
        'live_changes': False, 'future_patch_applied': False,
        'protected_or_original_cash_outcome_read': False, 'windows_access': False,
        'outside_owned_directory_writes': False,
    }
    target.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'manifest': str(target), 'sha256': sha(target),
                      'new_file_count_including_manifest': len(files) + 1,
                      'new_bytes_including_manifest': sum(row['bytes'] for row in files) + target.stat().st_size,
                      'files': [row['path'] for row in files] + [target.name],
                      'CAS': 'PASS', 'tests': '14_PASS'}, indent=2))


if __name__ == '__main__':
    main()
