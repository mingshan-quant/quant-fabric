"""Offline equivalence/failure/performance tests; all fixtures are synthetic."""
import ast
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import statistics
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
LIMIT = 4 * 1024 * 1024
OBSERVED = '2026-09-19T16:00:00+00:00'
REL = '14_ledgers/research_program_state.json'
RUNS = BASE / '.test-runs'
RUNS.mkdir(exist_ok=True)
DETAILS = {}


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


OLD = load(BASE / 'preimage/10_scripts/reporting_snapshot.py', 'report_old')
NEW = load(BASE / 'candidate/10_scripts/reporting_snapshot.py', 'report_new')


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=RUNS)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / REL
        self.path.parent.mkdir(parents=True)

    def write(self, value):
        self.path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())

    def read(self, module):
        return module._read_projection(self.root, REL, OBSERVED)

    def assert_equivalent(self):
        before, after = self.read(OLD), self.read(NEW)
        self.assertEqual(before, after)
        return after

    def test_valid_current_metadata_equal(self):
        self.write({'generated_at': OBSERVED, 'programs': [
            {'program_id': 'paired-synthetic', 'status': 'BUDGET_COMPLETE',
             'next_consumer': 'existing-review', 'evidence': {'ref': 'original'}}]})
        data, source = self.assert_equivalent()
        self.assertEqual(source['status'], 'READ')
        self.assertEqual(source['sha256'], hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual(data['programs'][0]['status'], 'BUDGET_COMPLETE')

    def test_valid_other_projection_unchanged(self):
        self.write({'timestamp': OBSERVED, 'root': {'version': 'synthetic'}})
        self.assertEqual(self.assert_equivalent()[1]['status'], 'READ')

    def test_missing_equal_unknown(self):
        self.assertEqual(self.assert_equivalent()[1]['reason'], 'MISSING_INVALID_OR_OVERSIZE')

    def test_invalid_json_equal_unknown(self):
        self.write(b'{invalid')
        self.assertEqual(self.assert_equivalent()[1]['status'], 'UNKNOWN')

    def test_invalid_unicode_equal_unknown(self):
        self.write(b'\xff\xfe\xfa')
        self.assertEqual(self.assert_equivalent()[1]['status'], 'UNKNOWN')

    def test_non_object_equal_unknown(self):
        for value in ([], 42, 'string', None):
            with self.subTest(value=value):
                self.write(value)
                self.assertEqual(self.assert_equivalent()[1]['status'], 'UNKNOWN')

    def test_exact_limit_still_read(self):
        self.write(b'{}' + b' ' * (LIMIT - 2))
        self.assertEqual(self.assert_equivalent()[1]['status'], 'READ')

    def test_one_over_limit_equal_unknown(self):
        self.write(b'{}' + b' ' * (LIMIT - 1))
        self.assertEqual(self.assert_equivalent()[1]['status'], 'UNKNOWN')

    def test_large_projection_equal_unknown_without_body_read(self):
        self.write(b'{"fixture":"' + b'x' * 6185799 + b'"}')
        real_open = Path.open
        counts = {'old': 0, 'new': 0}

        class Counted:
            def __init__(self, stream, label):
                self.stream, self.label = stream, label
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return self.stream.__exit__(*args)
            def fileno(self):
                return self.stream.fileno()
            def read(self, amount=-1):
                raw = self.stream.read(amount)
                counts[self.label] += len(raw)
                return raw

        results = {}
        for label, module in [('old', OLD), ('new', NEW)]:
            with patch.object(Path, 'open', lambda path, *a, _label=label, **kw:
                              Counted(real_open(path, *a, **kw), _label)):
                results[label] = self.read(module)
        self.assertEqual(results['old'], results['new'])
        self.assertEqual(counts, {'old': LIMIT + 1, 'new': 0})
        DETAILS['oversize_body_bytes'] = counts

    def test_growth_after_fstat_still_bounded_unknown(self):
        self.write(b'{}')
        real_fstat = os.fstat
        def grow(fd):
            stat = real_fstat(fd)
            self.path.write_bytes(b'{}' + b' ' * LIMIT)
            return stat
        with patch.object(NEW.os, 'fstat', grow):
            data, source = self.read(NEW)
        self.assertEqual(data, {})
        self.assertEqual(source['status'], 'UNKNOWN')

    def test_atomic_replacement_uses_opened_inode(self):
        old_bytes = b'{"version":"opened"}'
        self.write(old_bytes)
        real_fstat = os.fstat
        def replace_path(fd):
            replacement = self.path.with_suffix('.new')
            replacement.write_bytes(b'x' * (LIMIT + 1))
            os.replace(replacement, self.path)
            return real_fstat(fd)
        with patch.object(NEW.os, 'fstat', replace_path):
            data, source = self.read(NEW)
        self.assertEqual(data, {'version': 'opened'})
        self.assertEqual(source['sha256'], hashlib.sha256(old_bytes).hexdigest())

    def test_fstat_failure_is_unknown_not_empty_success(self):
        self.write({})
        with patch.object(NEW.os, 'fstat', side_effect=OSError('synthetic')):
            data, source = self.read(NEW)
        self.assertEqual(data, {})
        self.assertEqual(source['status'], 'UNKNOWN')

    def test_oversize_to_compact_recovery_needs_no_cache_reset(self):
        self.write(b'x' * (LIMIT + 1))
        self.assertEqual(self.read(NEW)[1]['status'], 'UNKNOWN')
        self.write({'programs': [{'program_id': 'paired', 'status': 'BUDGET_COMPLETE'}]})
        self.assertEqual(self.assert_equivalent()[1]['status'], 'READ')

    def test_current_program_consumer_has_separate_hardcoded_filter(self):
        legacy = 'carry-cashflow-development-20260909-v9'
        self.write({'generated_at': OBSERVED, 'programs': [
            {'program_id': legacy, 'status': 'PROGRAM_COMPLETE', 'next_consumer': 'legacy-review'},
            {'program_id': 'paired-synthetic', 'status': 'BUDGET_COMPLETE', 'next_consumer': 'paired-review'}]})
        auxiliary = types.ModuleType('reporting_dimensions')
        auxiliary.collect_auxiliary = lambda *args: ({}, {})
        auxiliary.lifecycle_records = lambda rows: []
        outputs = []
        for module in (OLD, NEW):
            with patch.dict(sys.modules, {'reporting_dimensions': auxiliary}), \
                 patch.object(module, 'read_canonical', return_value=([], {'status': 'READ', 'first_commit_at': '2026-09-01T00:00:00+00:00'})), \
                 patch.object(module, 'read_execution_separations', return_value={'status': 'READ'}), \
                 patch.object(module, 'read_delivery_health', return_value=({}, {'status': 'OK'})), \
                 patch.object(module, 'read_paired_receipts', return_value=([], {'status': 'UNKNOWN', 'reason': 'OFFLINE_NOT_INVOKED'})):
                outputs.append(module.collect_snapshot(self.root, window_end='2026-09-18T22:00:00+00:00', observed_at=OBSERVED))
        self.assertEqual([p['program_id'] for p in outputs[0]['current_state']['programs']], [legacy])
        self.assertEqual([p['program_id'] for p in outputs[1]['current_state']['programs']], [legacy, 'paired-synthetic'])
        self.assertEqual(outputs[1]['current_state']['programs'][1], {
            'program_id': 'paired-synthetic', 'status': 'BUDGET_COMPLETE', 'next_consumer': 'paired-review'})
        self.assertEqual(outputs[1]['current_state']['programs'][0], outputs[0]['current_state']['programs'][0])
        # The only intentional output delta is additive current-state metadata.
        before_programs = outputs[0]['current_state'].pop('programs')
        after_programs = outputs[1]['current_state'].pop('programs')
        self.assertEqual(outputs[0], outputs[1])
        outputs[0]['current_state']['programs'] = before_programs
        outputs[1]['current_state']['programs'] = after_programs
        # Exercise the existing pure report/Markdown consumers, not a replacement
        # renderer. Unrelated seven-dimension input is omitted in this narrow fixture.
        with patch.dict(sys.modules, {'reporting_snapshot': NEW}):
            consumer = load(BASE / 'preimage/10_scripts/operating_report.py', 'offline_consumer')
        reports, bodies = [], []
        for snapshot in outputs:
            narrow = copy.deepcopy(snapshot)
            narrow.pop('operating_input')
            report = consumer.project_report(narrow, as_of=OBSERVED, generated_at=OBSERVED)
            reports.append(report)
            bodies.append(consumer.render_markdown(report))
        self.assertEqual(reports[0]['metrics'], reports[1]['metrics'])
        self.assertEqual(reports[0]['coverage_complete'], reports[1]['coverage_complete'])
        self.assertNotIn('Admission/', bodies[0])
        self.assertIn('Admission/', bodies[1])
        DETAILS['compact_consumer_gap'] = {
            'source_status': outputs[1]['source_watermarks']['programs']['status'],
            'source_program_count': 2, 'preimage_program_count': len(before_programs),
            'candidate_program_count': len(after_programs),
            'paired_visible': True, 'economic_calls': 0,
            'other_snapshot_fields_identical': True,
            'existing_markdown_consumer_shows_budget_complete': True,
            'closed_window_metrics_and_coverage_identical': True,
            'status': 'COMPACT_SOURCE_INTEGRATION_STILL_REQUIRED_ON_MAIN'}

    def test_r45_and_economic_functions_ast_unchanged(self):
        paths = [BASE / 'preimage/10_scripts/reporting_snapshot.py',
                 BASE / 'candidate/10_scripts/reporting_snapshot.py']
        trees = [ast.parse(path.read_text()) for path in paths]
        functions = [{node.name: ast.dump(node, include_attributes=False)
                      for node in tree.body if isinstance(node, ast.FunctionDef)} for tree in trees]
        self.assertEqual(functions[0].keys(), functions[1].keys())
        changed = [name for name in functions[0] if functions[0][name] != functions[1][name]]
        self.assertEqual(changed, ['_read_projection', 'collect_snapshot'])
        DETAILS['changed_functions'] = changed

    def test_r45_only_timeout_retries_unknown_stays_unknown(self):
        for module in (OLD, NEW):
            for reason, expected in [('SEPARATIONS_READ_TIME_BUDGET_EXCEEDED', 2), ('MISSING', 1)]:
                with self.subTest(module=module.__name__, reason=reason):
                    with patch.object(module, '_read_execution_separations_once', return_value={
                        'status': 'UNKNOWN', 'reason': reason, 'failure_reason': reason}) as reader:
                        result = module.read_execution_separations(self.root, OBSERVED, OBSERVED, OBSERVED)
                    self.assertEqual(reader.call_count, expected)
                    self.assertEqual(result['status'], 'UNKNOWN')
                    self.assertEqual(result['attempts'], expected)

    def test_metadata_timestamp_shortcut_is_not_unconditionally_equivalent(self):
        c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.executescript('CREATE TABLE commands(command_id TEXT PRIMARY KEY, command_type TEXT, created_at TEXT, status TEXT);'
                        'CREATE TABLE commits(command_id TEXT UNIQUE, created_at TEXT);')
        c.execute('INSERT INTO commands VALUES(?,?,?,?)', ('outside-commit', 'task_result_acceptance', '2026-09-18', 'accepted'))
        c.execute('INSERT INTO commits VALUES(?,?)', ('outside-commit', '2026-09-17'))
        original = c.execute("SELECT command_id FROM commands WHERE command_type='task_result_acceptance' AND created_at>=? AND created_at<?", ('2026-09-18', '2026-09-19')).fetchall()
        shortcut = c.execute("SELECT m.command_id FROM commits c JOIN commands m USING(command_id) WHERE m.command_type='task_result_acceptance' AND c.created_at>=? AND c.created_at<?", ('2026-09-18', '2026-09-19')).fetchall()
        self.assertEqual(len(original), 1)
        self.assertEqual(len(shortcut), 0)
        DETAILS['rejected_commit_time_shortcut'] = {'original_rows': 1, 'shortcut_rows': 0,
            'condition': 'command timestamp differs from commit timestamp; schema permits it'}

    def test_metadata_join_drops_orphan_command_without_explicit_guard(self):
        c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.executescript('CREATE TABLE commands(command_id TEXT PRIMARY KEY, command_type TEXT, created_at TEXT);'
                       'CREATE TABLE commits(command_id TEXT UNIQUE, created_at TEXT);')
        c.execute('INSERT INTO commands VALUES(?,?,?)', ('orphan', 'task_result_acceptance', OBSERVED))
        self.assertEqual(c.execute('SELECT COUNT(*) FROM commands').fetchone()[0], 1)
        self.assertEqual(c.execute('SELECT COUNT(*) FROM commands JOIN commits USING(command_id)').fetchone()[0], 0)


def benchmark():
    with tempfile.TemporaryDirectory(dir=RUNS) as folder:
        root = Path(folder)
        path = root / REL
        path.parent.mkdir()
        # The captured byte count is used only as a size, never as production data.
        prefix, suffix = b'{"synthetic_fraction":"', b'"}'
        raw = prefix + b'7' * (6185813 - len(prefix) - len(suffix)) + suffix
        path.write_bytes(raw)
        result = {'fixture_bytes': len(raw), 'cache_condition': 'LOCAL_WARM_NO_OS_CACHE_MANIPULATION', 'runs': {}}
        for label, module in [('preimage', OLD), ('candidate', NEW)]:
            samples = []
            for _ in range(30):
                start = time.perf_counter_ns()
                data, source = module._read_projection(root, REL, OBSERVED)
                samples.append((time.perf_counter_ns() - start) / 1e6)
                assert data == {} and source['status'] == 'UNKNOWN'
            result['runs'][label] = {'elapsed_ms': samples, 'median_ms': statistics.median(samples)}
        result['median_speedup'] = result['runs']['preimage']['median_ms'] / result['runs']['candidate']['median_ms']
        return result


if __name__ == '__main__':
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(ReaderTests))
    evidence = {'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
                'output': output.getvalue(), 'details': DETAILS, 'benchmark': benchmark(),
                'source_sha256': hashlib.sha256((BASE / 'preimage/10_scripts/reporting_snapshot.py').read_bytes()).hexdigest(),
                'candidate_sha256': hashlib.sha256((BASE / 'candidate/10_scripts/reporting_snapshot.py').read_bytes()).hexdigest(),
                'synthetic_only': True, 'live_economic_body_reads': False, 'independent_acceptance': False}
    if len(sys.argv) > 1:
        with (BASE / 'evidence' / sys.argv[1]).open('x') as stream:
            json.dump(evidence, stream, indent=2)
            stream.write('\n')
    print(output.getvalue())
    print(json.dumps({k: v for k, v in evidence.items() if k not in {'output', 'benchmark'}}))
    print(json.dumps(evidence['benchmark']))
    raise SystemExit(not result.wasSuccessful())
