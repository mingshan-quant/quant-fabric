"""Bounded independent frozen-successor check; owner files are read-only."""
import ast
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
D = HERE.parents[2]
OWNER = D / 'research/transport108-investigation/successor-terminal-delay'
PINS = {
    'candidate_main.py': 'ee31e46c8af33d40897c57b0c15ffb640fc6c71971f22f88c5ee4ed74bbbd780',
    'retry_delay.py': 'f61da92ce414a787d0e9ca60dc8072c270bcdb57c14f8fe376d4d33e6729d096',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    for name, expected in PINS.items():
        assert sha(OWNER / name) == expected, 'FROZEN_SOURCE_DRIFT:' + name
    names = tuple(PINS) + ('BUILD.json', 'HANDOFF.md', 'VERIFICATION.json', 'test_retry_delay.py',
                           'ACTUAL_FIXTURE.json', 'build.py', 'collect_fixture.py', 'TESTS.txt')
    before = {name: sha(OWNER / name) for name in names}
    original = json.loads((HERE.parent / 'FILES_SHA256.json').read_text())
    for item in original['files']:
        assert sha(HERE.parent / item['path']) == item['sha256'], 'ORIGINAL_REVIEW_DRIFT'
    sys.path.insert(0, str(OWNER))
    spec = importlib.util.spec_from_file_location('terminal_delay_owner_tests', OWNER / 'test_retry_delay.py')
    tests = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tests)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(tests.Tests))
    assert result.wasSuccessful(), stream.getvalue()

    previous = json.loads((HERE.parent / 'REPLAY.json').read_text())
    earlier = {row['task_id']: row for row in previous['metadata']}
    fixture = json.loads((OWNER / 'ACTUAL_FIXTURE.json').read_text())
    for tid, task in fixture['tasks'].items():
        assert task['_v8_commit_seq'] == earlier[tid]['task_seq']
        assert task['completed_at'] == earlier[tid]['completed_at']
        assert task['result_fence_status'] == earlier[tid]['result_fence_status']
    tree = ast.parse((OWNER / 'retry_delay.py').read_bytes())
    calls = {node.func.id for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    assert not calls & {'open', 'sqlite3', '_transport_evidence', 'latest_evidence_by_task'}
    helper_defs = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
    assert helper_defs == ['worker_update_retry_delay', 'record_worker_update_retry_delay']
    base, candidate = tests.compose()
    def functions(source):
        return {node.name: ast.dump(node, include_attributes=False) for node in ast.parse(source).body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    old, new = functions(base), functions(candidate)
    changed = [name for name in old if old[name] != new.get(name)]
    assert changed == ['ensure_worker_upgrade_task']
    assert hashlib.sha256(candidate.encode()).hexdigest() == PINS['candidate_main.py']
    for name, expected in before.items():
        assert sha(OWNER / name) == expected, 'OWNER_CHANGED_DURING_REVIEW:' + name

    report = {
        'verdict': 'PASS_BOUNDED_BUILDER_REVIEW_NO_NEW_BLOCKER',
        'source_pins': PINS, 'owner_file_pins': before, 'owner_files_unchanged': True,
        'old_review_unchanged': True, 'tests': result.testsRun, 'passed': result.wasSuccessful(),
        'test_output': stream.getvalue(), 'proofs': tests.PROOFS,
        'previous_independent_postrelease_metadata_matches': True,
        'changed_existing_functions': changed, 'added_functions': helper_defs,
        'p2_proof_error_silence': 'CLOSED_BY_REMOVING_EXTRA_PROOF_LOOKUP_AND_TYPED_UNPROVEN_DIAGNOSTICS',
        'p2_malformed_metadata_heartbeat_failure': 'CLOSED_BY_SHAPE_CHECKS_AND_EARLY_TARGET_FILTER',
        'runtime_raw_evidence_read': False, 'runtime_second_canonical_lookup': False,
        'new_remote_actions': False, 'live_HTTP_acceptance': False,
        'worker_online_or_108_ready_claimed': False,
        'scope': 'Exact frozen successor; 11 rerun tests with memory-only API write sinks; no deployment or new task',
    }
    (HERE / 'RESULT.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    files = [{'path': path.name, 'bytes': path.stat().st_size, 'sha256': sha(path)}
             for path in sorted(HERE.iterdir()) if path.is_file() and path.name != 'FILES_SHA256.json']
    (HERE / 'FILES_SHA256.json').write_text(json.dumps({'files': files, 'hub_writes': False}, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'verdict': report['verdict'], 'tests': result.testsRun, 'source_pins': PINS,
                      'old_review_and_owner_files_unchanged': True, 'seal_sha256': sha(HERE / 'FILES_SHA256.json')}))


if __name__ == '__main__':
    main()
