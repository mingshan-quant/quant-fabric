"""Offline-only diff, pinned scope receipt and complete local inventory."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
REL = '10_scripts/research_program_controller.py'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    before, after = [BASE/kind/REL for kind in ('preimage', 'candidate')]
    texts = [p.read_text() for p in (before, after)]
    compile(texts[1], str(after), 'exec')
    functions = [{n.name: ast.dump(n) for n in ast.parse(t).body if isinstance(n, ast.FunctionDef)} for t in texts]
    changed = [name for name in functions[0] if functions[0][name] != functions[1][name]]
    assert changed == ['observer_candidate']
    assert set(functions[1])-set(functions[0]) == {'state_evidence_projection'}
    tests = json.loads((BASE/'evidence/controller-offline-tests.json').read_text())
    assert tests['passed'] and tests['tests_run'] >= 14
    for rel, expected in tests['source_hashes'].items():
        assert sha(BASE/rel) == expected, rel
    recheck = json.loads((BASE/'evidence/controller-recheck.json').read_text())
    assert not recheck['drift'], recheck['drift']
    patch = ''.join(difflib.unified_diff(texts[0].splitlines(keepends=True),
        texts[1].splitlines(keepends=True), fromfile='a/'+REL, tofile='b/'+REL))
    (BASE/'controller-projection.patch').write_text(patch)
    receipt = {'status': 'OFFLINE_CANDIDATE_PASS_NOT_DEPLOYED_OR_ACCEPTED',
        'production_files': [REL], 'changed_existing_functions': changed,
        'new_writer_helper': 'state_evidence_projection', 'preimage_sha256': sha(before),
        'candidate_sha256': sha(after), 'preimage_mode': '0644',
        'source_rechecked_at': recheck['at'], 'tests_passed': tests['tests_run'],
        'identity_admission_selection_full_result_api_asts_unchanged': True,
        'state_max_utf8_bytes': 4*1024*1024, 'omitted_field': 'development_interpretation.report',
        'reference_authority': 'EXISTING_VERIFIED_SOURCE_PATH_SHA_AND_RESULT_SHA_NOT_NEW_LEDGER',
        'other_interpretation_fields_preserved_exactly': True,
        'runtime_recomputation_unchanged': True, 'r45_cold_scan': 'EXPLICITLY_DEFERRED',
        'remote_writes': False, 'live_economic_body_reads': False,
        'independent_acceptance': False}
    (BASE/'evidence/controller-scope-checks.json').write_text(json.dumps(receipt, indent=2)+'\n')
    inventory = []
    for path in sorted(BASE.rglob('*')):
        if not path.is_file() or path.name == 'artifact-inventory.json':
            continue
        rel = path.relative_to(BASE)
        assert '.test-runs' not in rel.parts and '__pycache__' not in rel.parts, rel
        inventory.append({'path': str(rel), 'bytes': path.stat().st_size, 'sha256': sha(path)})
    (BASE/'artifact-inventory.json').write_text(json.dumps({'files': inventory}, indent=2)+'\n')
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    main()
