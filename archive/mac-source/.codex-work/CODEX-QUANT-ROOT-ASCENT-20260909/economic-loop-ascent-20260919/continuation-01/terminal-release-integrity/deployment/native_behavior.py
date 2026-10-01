"""Four isolated key-behavior checks against exact on-disk source; no API import."""
import argparse
import ast
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads((args.bundle/'deployment-plan.json').read_bytes())
    paths = {r['path']: args.root/r['path'] for r in plan['changes']}
    hashes = {r: hashlib.sha256(p.read_bytes()).hexdigest() for r, p in paths.items()}
    roles = {row['path']: ('candidate' if hashes[row['path']] == row['candidate_sha256'] else
                            'preimage' if hashes[row['path']] == row['preimage_sha256'] else 'unknown')
             for row in plan['changes']}
    if 'unknown' in roles.values() or len(set(roles.values())) != 1:
        raise ValueError('DEPLOYED_BEHAVIOR_SOURCE_IDENTITY')
    role = next(iter(roles.values()))
    source = args.bundle/'terminal-release-integrity'
    tests = module(source/'revision2/test_revision2.py', '_frozen_tests')
    api = paths['06_services/cloud-hub-api/main.py']
    reader = paths['10_scripts/reporting_snapshot.py']

    class ApiBehavior(unittest.TestCase):
        def setUp(self):
            self.tmp = tempfile.TemporaryDirectory(dir=args.output.parent, prefix='key-fixture-')
            self.root = Path(self.tmp.name)
            self.ns, self.rows = tests.base.load(api, self.root)

        def tearDown(self):
            self.tmp.cleanup()

        def test_original_or_candidate_writer_single_event_hash_binding(self):
            row = self.ns['write_recovery_evidence']('synthetic-node', 'synthetic-task',
                {'release_id': 'isolated-no-economic-event'}, evidence_type='current_task_terminal_release')
            raw = (self.root/'inbox'/row['stored_as']).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), row['content_sha256'])
            self.assertEqual(len(self.rows), 1)

        def test_original_or_candidate_release_behavior(self):
            case = tests.Producer('test_preimage_clobber_reproduces_missing_fallback')
            case.root, case.ns, case.rows = self.root, self.ns, self.rows
            task, row = case.release()
            self.assertEqual(row['result_id'], task['result_id'])
            self.assertEqual(row['status'], task['status'])
            self.assertEqual(row['result_status'], 'failed' if role == 'candidate'
                             else 'current_task_released_result_evidence_truth')

    class ReaderBehavior(tests.ReportReader):
        # Load no economic data; only this reader's real code and isolated SQLite metadata.
        def setUp(self):
            super().setUp()
            ns = {'__name__': '_installed_reader', '__file__': str(reader)}
            exec(compile(reader.read_bytes(), str(reader), 'exec'), ns)
            ns['read_development_bindings'] = lambda root: ({}, {'status': 'READ', 'test_fixture': True})
            ns['development_binding'] = lambda row, bindings: False
            self.module = ns

        def test_key_healthy_terminal(self):
            self.add(1)
            value = self.run_reader()
            self.assertEqual(value['status'], 'READ')
            self.assertEqual(value['buckets'], {'research_run_non_economic': 1})

        def test_key_pending_receipt(self):
            self.add(1, self.pending())
            value = self.run_reader()
            self.assertEqual(value['status'], 'READ' if role == 'candidate' else 'UNKNOWN')
            if role == 'candidate':
                self.assertEqual(value['buckets'], {})
                self.assertEqual(value['nonterminal_receipt_count'], 1)
            else:
                self.assertIn('RESULT_TERMINAL_COMMIT_BINDING', value['reason'])

    suite = unittest.TestSuite([
        ApiBehavior('test_original_or_candidate_writer_single_event_hash_binding'),
        ApiBehavior('test_original_or_candidate_release_behavior'),
        ReaderBehavior('test_key_healthy_terminal'), ReaderBehavior('test_key_pending_receipt')])
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    receipt = {'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
               'role': role, 'source_hashes': hashes, 'output': log.getvalue(),
               'scope': 'deployed-source AST/isolated synthetic SQLite/filesystem; no live task',
               'business_chain_rollback_proven': False, 'canonical_writes': False}
    with args.output.open('xb') as stream:
        stream.write((json.dumps(receipt, indent=2)+'\n').encode())
    print(json.dumps({k: v for k, v in receipt.items() if k != 'output'}))
    raise SystemExit(not result.wasSuccessful())


if __name__ == '__main__':
    main()
