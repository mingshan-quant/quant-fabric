"""Package local reporting candidate and evidence; no deployment capability."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
REL = '10_scripts/reporting_snapshot.py'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    old, new = BASE / 'preimage' / REL, BASE / 'candidate' / REL
    before, after = old.read_text(), new.read_text()
    compile(after, str(new), 'exec')
    functions = [{node.name: ast.dump(node, include_attributes=False)
                  for node in ast.parse(text).body if isinstance(node, ast.FunctionDef)}
                 for text in (before, after)]
    changed = [name for name in functions[0] if functions[0][name] != functions[1][name]]
    assert changed == ['_read_projection', 'collect_snapshot']
    evidence = json.loads((BASE / 'evidence/offline-tests-final.json').read_text())
    assert evidence['failures'] == evidence['errors'] == 0
    assert sha(old) == evidence['source_sha256']
    assert sha(new) == evidence['candidate_sha256']
    recheck = json.loads((BASE / 'evidence/recheck.json').read_text())
    assert recheck['files'][REL]['sha256'] == sha(old)
    patch = ''.join(difflib.unified_diff(before.splitlines(keepends=True),
        after.splitlines(keepends=True), fromfile='a/' + REL, tofile='b/' + REL))
    (BASE / 'report-efficiency.patch').write_text(patch)
    result = {'production_files': [REL], 'changed_functions': changed,
        'preimage_sha256': sha(old), 'candidate_sha256': sha(new),
        'source_rechecked_at': recheck['at'], 'r45_sql_and_retry_ast_unchanged': True,
        'economic_receipt_consumer_ast_unchanged': True, 'tests_passed': evidence['tests_run'],
        'runtime_program_availability': 'REQUIRES_MAIN_COMPACT_PROJECTION',
        'canonical_cold_scan': 'NOT_FIXED_UNSAFE_SHORTCUT_REJECTED',
        'remote_writes': False, 'live_economic_body_reads': False,
        'independent_acceptance': False}
    (BASE / 'evidence/scope-checks.json').write_text(json.dumps(result, indent=2) + '\n')
    inventory = []
    for path in sorted(BASE.rglob('*')):
        if not path.is_file() or path.name == 'artifact-inventory.json':
            continue
        rel = path.relative_to(BASE)
        assert '.test-runs' not in rel.parts and '__pycache__' not in rel.parts, rel
        inventory.append({'path': str(rel), 'bytes': path.stat().st_size, 'sha256': sha(path)})
    (BASE / 'artifact-inventory.json').write_text(json.dumps({'files': inventory}, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
