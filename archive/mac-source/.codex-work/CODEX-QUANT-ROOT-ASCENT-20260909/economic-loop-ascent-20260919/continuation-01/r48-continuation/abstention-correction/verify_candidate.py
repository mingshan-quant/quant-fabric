"""Run all local candidate tests; emit portable dependencies and a new receipt."""
import argparse
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import test_abstention as T
import test_observer as O
import test_material as M

C = here.parent.parent
candidate_names = ('research_proposal_abstention.py', 'research_development_supply.py',
                   'research_development_governance.py', 'research_development_material_reopen.py')
entries = [(here / n, 'candidate') for n in candidate_names]
entries += [(here / n, 'test') for n in ('test_abstention.py', 'test_observer.py', 'test_material.py', 'verify_candidate.py')]
entries += [(here / 'actual-fixture.json', 'raw_fixture'),
            (here / 'test-results.json', 'preserved_12_test_receipt'),
            (here / 'DESIGN.md', 'scope_and_limits'),
            (T.W / 'child05-failure-readback.json', 'original_decision_fixture'),
            (C / 'MISSION.received.md', 'authority_bytes_fixture'),
            (M.CAPTURE, 'legacy_v1_fixture'),
            (M.PACKAGE / M.BUNDLE_REL, 'frozen_market_bundle'),
            (M.PACKAGE / M.MANIFEST_REL, 'frozen_market_manifest'),
            (M.PACKAGE / M.TASK_REL, 'frozen_market_task'),
            (T.WORKER, 'worker_schema_AST_only'),
            (Path(T.BASE.__file__), 'baseline_supply'),
            (T.W / 'dedup-delta/research_development_governance.py', 'baseline_governance'),
            (Path(M.BASE_M.__file__), 'baseline_material'),
            (Path(T.C.__file__), 'unchanged_contract'),
            (T.W / 'preimage/research_proposal_guidance.py', 'unchanged_guidance'),
            (T.W / 'format-rejection/research_proposal_rejection.py', 'unchanged_negative_helpers'),
            (Path(M.P.__file__), 'unchanged_projection')]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory():
    return [{'relative_to_C': os.path.relpath(p, C),
             'transfer_path': p.relative_to(C.parent).as_posix(),
             'role': role, 'bytes': p.stat().st_size, 'sha256': sha(p)} for p, role in entries]


def save_json(path, value, immutable=False):
    raw = (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()
    if immutable and path.exists():
        if path.read_bytes() != raw:
            raise ValueError('existing_dependency_manifest_differs:' + str(path))
        return
    with path.open('xb') as stream:
        stream.write(raw)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='test-results-v2.json')
    args = parser.parse_args()
    output = here / args.output
    if Path(args.output).name != args.output or output.exists():
        raise ValueError('new_local_receipt_filename_required')
    before = inventory()
    baseline = next(x for x in before if x['role'] == 'baseline_material')
    expected = '386a4c649a53119268f638e92669ee2a2244789c9bab9bf9e169f08024b8caf1'
    if baseline['sha256'] != expected:
        raise ValueError('material_baseline_mismatch')
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(module) for module in (T, O, M))
    counts = {module.__name__: unittest.defaultTestLoader.loadTestsFromModule(module).countTestCases()
              for module in (T, O, M)}
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    unchanged = before == inventory()
    manifest = {'schema_version': 'local_abstention_hub_test_dependencies_v2',
        'anchor': 'C = continuation-01',
        'transfer_anchor': 'parent of C; transfer_path has no parent traversal',
        'layout': 'Keep continuation-01/ and sibling research-input/ under one isolated sandbox.',
        'entrypoint_relative_to_C': 'r48-continuation/abstention-correction/verify_candidate.py',
        'run_from_sandbox': '$PY -I -B continuation-01/r48-continuation/abstention-correction/verify_candidate.py',
        'runtime': 'Python standard library, POSIX fcntl, no pip installation or network required',
        'files': before, 'file_count': len(before), 'total_bytes': sum(x['bytes'] for x in before),
        'production_writes': False,
        'mocked_boundaries': ['parent authority/verify_child', 'program runtime status',
                              'inherited feedback', 'compact context'],
        'real_paths_exercised': ['SQLite canonical read', 'raw claim/input/runtime verification',
            'completion verifier', 'frozen projection rebuild', 'observer freeze/replay',
            'material resolve/eligible/reconstruct', 'governed validate_context', 'request renderer/validation']}
    manifest_path = here / 'hub-test-dependencies.json'
    save_json(manifest_path, manifest, immutable=True)
    receipt = {'scope': 'LOCAL_BUILDER_CANDIDATE_NOT_INDEPENDENT_ACCEPTANCE',
        'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'python': sys.version, 'platform': sys.platform,
        'tests_run': result.testsRun, 'test_suites': counts,
        'failures': len(result.failures), 'errors': len(result.errors), 'skipped': len(result.skipped),
        'files_unchanged_during_test': unchanged, 'output': log.getvalue(),
        'candidate_hashes': {n: sha(here / n) for n in candidate_names},
        'dependencies': {'path': manifest_path.name, 'sha256': sha(manifest_path)},
        'preserved_old_receipt_sha256': sha(here / 'test-results.json'),
        'material_baseline_sha256': baseline['sha256'], 'main_baseline_match': True,
        'actual_raw_evidence_sha256': T.FIXTURE['evidence']['sha256'],
        'actual_request_sha256': T.FIXTURE['request']['sha256'],
        'actual_classification': T.A.verified_null_execution_abstention(T.EV, T.EXPECTED),
        'v2_relevance_basis': 'NEW_MODEL_VISIBLE_RESEARCH_CONTEXT',
        'v1_relevance_basis_unchanged': 'NEW_MODEL_VISIBLE_PER_BAR_OHLCV',
        'fixture_limit': 'Technical source-context change, not proof model limitations resolved or live research authorized.',
        'production_changes': False, 'old_records_rewritten': False,
        'model_calls': 0, 'economic_executions': 0, 'independent_acceptance': False}
    receipt['successful'] = result.wasSuccessful() and unchanged
    save_json(output, receipt)
    print(log.getvalue(), end='')
    for p in (manifest_path, output):
        print(p.name, sha(p))
    return 0 if receipt['successful'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
