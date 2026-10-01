"""Synthetic-only writer, consumer, restart and size regressions. No Hub calls."""
import ast
import contextlib
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
PRE = BASE / 'preimage/10_scripts'
RUNS = BASE / '.test-runs'
RUNS.mkdir(exist_ok=True)
sys.path.insert(0, str(PRE))
NOW = datetime(2026, 9, 19, 16, 0, tzinfo=timezone.utc)
REL = '14_ledgers/research_program_state.json'
DETAILS = {}


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def inert(*args, **kwargs):
    raise AssertionError('unrelated runtime invoked')


STUBS = {}
for name, names in {
    'research_program_recovery': 'pre_execution_transport_failure economic_execution_identity retry_task pre_execution_local_materialization_failure validate_materialization_repair',
    'strategy_compatibility': 'legacy_indicator_failure legacy_custody prove_intent V5 V6 V5_SHA FAILURE_SHA',
    'development_economic_interpretation': 'cashflow_branch development_scope interpretation validated_cashflow',
}.items():
    stub = types.ModuleType(name)
    for symbol in names.split():
        setattr(stub, symbol, inert)
    STUBS[name] = stub
with patch.dict(sys.modules, STUBS):
    OLD = load(PRE / 'research_program_controller.py', 'controller_old')
    NEW = load(BASE / 'candidate/10_scripts/research_program_controller.py', 'controller_new')
import observer_knowledge_projection as knowledge
import mission_live_facts as facts
REPORT = load(BASE / 'candidate/10_scripts/reporting_snapshot.py', 'report_candidate')
with patch.dict(sys.modules, {'reporting_snapshot': REPORT}):
    OPERATING = load(PRE / 'operating_report.py', 'operating_actual')
SENTINEL = load(PRE / 'evolution_sentinel.py', 'sentinel_actual')
WATCHDOG = load(PRE / 'self_operating_watchdog.py', 'watchdog_actual')


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=RUNS)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.state = self.root / REL
        self.program_rel = '11_packages/research_programs/paired-fixture/program.json'
        self.program = {
            'program_id': 'paired-fixture', 'schema_version': OLD.SCHEMA,
            'owner_contract': knowledge.MISSION, 'execution_task_type': 'research_paired_calibration',
            'sample_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
            'research_only': True, 'no_real_funds': True, 'no_automatic_promotion': True,
            'expires_at': '2026-09-21T00:00:00+00:00', 'review_consumer': 'existing-review',
        }
        raw = self.write(self.program_rel, self.program)
        self.write(knowledge.REGISTRY_REL, {'schema_version': 'governed_research_program_registry_v1',
            'programs': [{'enabled': True, 'path': self.program_rel, 'sha256': hashlib.sha256(raw).hexdigest()}]})
        self.write(knowledge.RELEASE_REL, {'worker_version': 'V1.104', 'source_hash': 'a'*64, 'package_hash': 'b'*64})

    def write(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = value if isinstance(value, bytes) else (json.dumps(value, sort_keys=True) + '\n').encode()
        path.write_bytes(raw)
        return raw

    def evidence(self, size=20):
        raw = self.write('03_evidence/inbox/synthetic.json', b'{"synthetic_only":true}')
        source_sha = hashlib.sha256(raw).hexdigest()
        paired = {'path': str(self.root/'03_evidence/inbox/synthetic.json'), 'sha256': source_sha,
                  'kernel_commit_seq': 12, 'evidence_id': 'synthetic', 'trial_id': 'pair',
                  'task_id': 'task', 'claim_id': 'claim', 'receipt_task_id': 'receipt',
                  'original_execution_binding': {'original_task_id': 'task'},
                  'development_interpretation': {'status': 'COMPLETED', 'charged_attempts': 1,
                    'remaining_allocation': 0, 'classification': 'SYNTHETIC_PAIRED_CLASSIFICATION',
                    'result_sha256': 'c'*64, 'recomputed': True, 'formal_acceptance': False,
                    'report': {'result_sha256': 'c'*64, 'result': {
                        'details': [{'synthetic_exact_fraction': '1/' + '9'*size}],
                        'cashflows': [{'synthetic_amount': '12.3400000000000000001'}]}}}}
        legacy = {'path': '/synthetic/legacy.json', 'sha256': facts.RESULTS[0][2],
                  'kernel_commit_seq': 7, 'development_interpretation': {
                    'classification': 'DEVELOPMENT_THIN_SAMPLE', 'formal_acceptance': False,
                    'cashflow': {'count': 7, 'canonical_sha256': 'e'*64, 'totals': {'net': '1.000000000000000001'}},
                    'actual_notional_costs': {'totals': {'net_after_slippage': '12.3400000000000000001',
                                                        'stress_net': '-0.000000000000000001'},
                                              'fees': '4.001', 'preregistered_stress_net': '-2.001'},
                    'checks': {'verified_development_only': True}}}
        return {'pair': paired, 'legacy': legacy}

    def publish(self, module, refs, status='BUDGET_COMPLETE'):
        task = {'params': {'pair': 'SYNTHETIC/USDT'}, 'task_id': 'unchanged'}
        paired = types.ModuleType('paired_program_runtime')
        paired.original_context = lambda *a: ({}, {}, None)
        paired.build_recovery = lambda *a: task
        with patch.multiple(module, ROOT=self.root, STATE=self.state,
                            REGISTRY=self.root/knowledge.REGISTRY_REL, datetime=FrozenDatetime), \
             patch.object(module, 'resolve', side_effect=lambda rel: self.root/rel), \
             patch.object(module, 'program_runtime', return_value=({'status': status}, refs)), \
             patch.object(module, 'build_task', return_value=task), \
             patch.object(module, 'canonical_program_rows', return_value=([], [])), \
             patch.dict(sys.modules, {'paired_program_runtime': paired}):
            return module.observer_candidate()

    def snapshot(self):
        aux = types.ModuleType('reporting_dimensions')
        aux.collect_auxiliary = lambda *a: ({}, {})
        aux.lifecycle_records = lambda *a: []
        with patch.dict(sys.modules, {'reporting_dimensions': aux}), \
             patch.object(REPORT, 'read_canonical', return_value=([], {'status': 'READ', 'source_observed_at': NOW.isoformat(), 'first_commit_at': '2026-09-01T00:00:00+00:00'})), \
             patch.object(REPORT, 'read_execution_separations', return_value={'status': 'READ'}), \
             patch.object(REPORT, 'read_delivery_health', return_value=({}, {'status': 'OK'})), \
             patch.object(REPORT, 'read_paired_receipts', return_value=([], {'status': 'UNKNOWN', 'reason': 'OFFLINE_NOT_INVOKED'})):
            result = REPORT.collect_snapshot(self.root, window_end='2026-09-18T22:00:00+00:00', observed_at=NOW.isoformat())
        result.pop('operating_input')
        return result

    def test_api_and_admission_identity_selection_ast_unchanged(self):
        trees = [ast.parse(p.read_text()) for p in [PRE/'research_program_controller.py', BASE/'candidate/10_scripts/research_program_controller.py']]
        functions = [{n.name: ast.dump(n) for n in t.body if isinstance(n, ast.FunctionDef)} for t in trees]
        changed = [n for n in functions[0] if functions[0][n] != functions[1][n]]
        self.assertEqual(changed, ['observer_candidate'])
        self.assertEqual(set(functions[1])-set(functions[0]), {'state_evidence_projection'})
        self.assertEqual([ast.dump(n) for n in trees[0].body if not isinstance(n, ast.FunctionDef)],
                         [ast.dump(n) for n in trees[1].body if not isinstance(n, ast.FunctionDef)])
        DETAILS['unchanged_existing_functions'] = [n for n in functions[0] if n not in changed]

    def test_full_result_api_returns_original_reference_unchanged(self):
        refs = self.evidence(50000)
        runtime = types.ModuleType('paired_program_runtime')
        result = ({'status': 'BUDGET_COMPLETE'}, refs)
        runtime.runtime = lambda *a, **kw: result
        for module in (OLD, NEW):
            with patch.dict(sys.modules, {'paired_program_runtime': runtime}), \
                 patch.object(module, 'canonical_program_rows', return_value=([], [])):
                self.assertIs(module.program_runtime(self.program, self.root), result)
        self.assertIn('report', result[1]['pair']['development_interpretation'])

    def test_summary_exact_refs_complete_deterministic_no_mutation(self):
        refs = self.evidence()
        before = copy.deepcopy(refs)
        projected = NEW.state_evidence_projection(refs)
        self.assertEqual(refs, before)
        self.assertEqual(set(projected), set(refs))
        self.assertEqual(projected['legacy'], refs['legacy'])
        original = refs['pair']['development_interpretation']
        compact = projected['pair']['development_interpretation']
        self.assertEqual({k:v for k,v in compact.items() if k != 'state_projection'},
                         {k:v for k,v in original.items() if k != 'report'})
        metadata = compact['state_projection']
        self.assertEqual(metadata['omitted_fields'], ['report'])
        self.assertEqual(metadata['report_reference']['sha256'], refs['pair']['sha256'])
        self.assertEqual(metadata['report_reference']['result_sha256'], original['result_sha256'])
        self.assertEqual(json.dumps(projected, sort_keys=True), json.dumps(NEW.state_evidence_projection(refs), sort_keys=True))

    def test_no_report_traversal_or_source_rehash(self):
        class PoisonReport(dict):
            def items(self):
                raise AssertionError('report traversed')
            def __iter__(self):
                raise AssertionError('report traversed')
        refs = self.evidence()
        refs['pair']['development_interpretation']['report'] = PoisonReport(result_sha256='c'*64)
        with patch.object(NEW, 'file_sha', side_effect=AssertionError('source rehashed')), \
             patch.object(NEW, 'digest', side_effect=AssertionError('result rehashed')):
            NEW.state_evidence_projection(refs)

    def test_ready_recovery_and_completed_return_contracts(self):
        for status in ('READY', 'RESULT_RECOVERY_READY', 'BUDGET_COMPLETE', 'WAIT_RESULT_CUSTODY', 'FAILED'):
            with self.subTest(status=status):
                refs = self.evidence()
                old = self.publish(OLD, refs, status)
                new = self.publish(NEW, refs, status)
                self.assertEqual(old, new)
                self.assertEqual(json.loads(self.state.read_text())['programs'][0]['status'], status)

    def test_actual_knowledge_mission_consumers_large_and_monetary_equivalence(self):
        refs = self.evidence(7*1024*1024)
        raw_evidence = Path(refs['pair']['path']).read_bytes()
        outputs = []
        sizes = []
        for module in (OLD, NEW):
            self.publish(module, refs)
            sizes.append(self.state.stat().st_size)
            outputs.append(knowledge.project_status(self.root, NOW))
        self.assertGreater(sizes[0], 4*1024*1024)
        self.assertLess(sizes[1], 10000)
        self.assertEqual(outputs[0]['semantic_sha256'], outputs[1]['semantic_sha256'])
        for output in outputs:
            payload = output['payload']
            self.assertEqual(payload['evidence_reference_count'], 2)
            self.assertEqual(payload['program_state_status'], 'BUDGET_COMPLETE')
            self.assertEqual(payload['economic_acceptance'], 'NOT_ASSERTED')
            summary = payload['runtime_facts']['programs'][0]['evidence'][0]
            self.assertEqual(summary['net_after_slippage'], '12.3400000000000000001')
            self.assertEqual(summary['stress_net'], '-0.000000000000000001')
            self.assertFalse(summary['formal_acceptance'])
            self.assertIn('12.3400000000000000001', facts.render(payload['runtime_facts']))
            knowledge.render(output, 1)
        normalized = copy.deepcopy(outputs)
        for item in normalized:
            item['payload']['runtime_facts']['program_state_source'].update(sha256=None, bytes=None)
        self.assertEqual(*normalized)
        self.assertEqual(Path(refs['pair']['path']).read_bytes(), raw_evidence)
        DETAILS['actual_knowledge_consumers'] = {'old_bytes': sizes[0], 'compact_bytes': sizes[1],
            'semantic_sha_equal': True, 'all_summary_fields_equal': True,
            'only_raw_state_hash_and_bytes_differ': True, 'full_scope_count': 2,
            'raw_evidence_unchanged': True, 'render_validated': True}

    def test_actual_report_and_sentinel_equivalence_and_large_recovery(self):
        snapshots, reports = [], []
        for module in (OLD, NEW):
            self.publish(module, self.evidence())
            snapshot = self.snapshot()
            snapshots.append(snapshot)
            reports.append(OPERATING.project_report(snapshot, as_of=NOW.isoformat(), generated_at=NOW.isoformat()))
        self.assertNotEqual(reports[0]['source_identity'], reports[1]['source_identity'])
        def normalize_identity(value):
            if isinstance(value, dict):
                return {k: None if k == 'source_identity' else normalize_identity(v) for k,v in value.items()}
            if isinstance(value, list):
                return [normalize_identity(v) for v in value]
            return value
        normalized = [normalize_identity(r) for r in reports]
        for r in normalized:
            r['source_watermarks']['programs']['sha256'] = None
        self.assertEqual(*normalized)
        for report in reports:
            self.assertIn('Admission/', OPERATING.render_markdown(report))
        # Real watchdog consumption of the real generated report. UNKNOWN stays
        # UNKNOWN; compact metadata cannot promote coverage or economic results.
        monitor = {'report_id': reports[0]['report_id'], 'report': None,
            'observed_at': NOW.isoformat(), 'issues': [{'subject': 'canonical_report', 'code': 'REPORT_ECONOMIC_SOURCE_COVERAGE_INCOMPLETE'}],
            'migration_pending': False, 'migration_status': 'DUTIES_REPRESENTED_BY_CURRENT_REPORT'}
        views = [SENTINEL.operating_production_view(r, monitor) for r in reports]
        self.assertEqual(*views)
        self.assertEqual(views[0]['status'], 'SOURCE_OR_COVERAGE_UNKNOWN')
        evaluated = []
        for report in reports:
            folder = self.root/'04_reports/operating_daily'/report['report_id']
            folder.mkdir(parents=True, exist_ok=True)
            pointer = {'json': {'path': 'revisions/1.json', 'sha256': 'a'*64},
                       'md': {'path': 'revisions/1.md', 'sha256': 'b'*64}}
            for name, data in [('current.json', pointer), ('seal.json', {}),
                               ('revisions/1.json', report), ('revisions/1.md', b'synthetic')]:
                self.write(str((folder/name).relative_to(self.root)), data)
            evaluated.append(SENTINEL.evaluate(self.root, NOW,
                report_reader=lambda *a, _report=report: (_report, 'synthetic', pointer)))
        self.assertIsNotNone(evaluated[0]['report'])
        for key in ('issues', 'knowledge_gaps', 'status', 'migration_status'):
            self.assertEqual(evaluated[0][key], evaluated[1][key])
        self.publish(OLD, self.evidence(7*1024*1024))
        self.assertEqual(REPORT._read_projection(self.root, REL, NOW.isoformat())[1]['status'], 'UNKNOWN')
        self.publish(NEW, self.evidence(7*1024*1024))
        self.assertEqual(REPORT._read_projection(self.root, REL, NOW.isoformat())[1]['status'], 'READ')
        self.assertEqual(self.snapshot()['current_state']['programs'], snapshots[1]['current_state']['programs'])
        DETAILS['report_and_watchdog'] = {'metadata_and_metrics_equal': True,
            'unknown_coverage_preserved': True, 'large_state_unknown_to_read': True,
            'full_sentinel_evaluate_issues_equal': True,
            'report_source_identities_change_as_required': True}

    def test_all_selector_statuses_and_empty_evidence_preserved(self):
        for status in sorted(knowledge.STATES):
            outputs = []
            for module in (OLD, NEW):
                self.publish(module, {}, status)
                outputs.append(knowledge._project_selector_status(self.root, NOW))
            self.assertEqual(*outputs)
            self.assertEqual(outputs[1]['payload']['evidence_reference_count'], 0)
        DETAILS['selector_statuses_checked'] = sorted(knowledge.STATES)

    def test_stale_missing_and_malformed_consumers_do_not_promote(self):
        outputs = []
        for module in (OLD, NEW):
            self.publish(module, self.evidence())
            outputs.append(knowledge.project_status(self.root, NOW.replace(hour=18)))
        self.assertEqual(outputs[0]['semantic_sha256'], outputs[1]['semantic_sha256'])
        self.assertTrue(outputs[1]['payload']['program_state_stale'])
        self.state.unlink()
        self.assertEqual(knowledge._project_selector_status(self.root, NOW)['payload']['program_state_status'], 'MISSING_PROGRAM_STATE')
        self.write(REL, b'{broken')
        self.assertEqual(knowledge._project_selector_status(self.root, NOW)['payload']['program_state_status'], 'CACHE_INPUT_INVALID')

    def test_watchdogs_have_no_program_state_dependency(self):
        names = ['self_operating_watchdog.py', 'results_watchdog.py', 'evolution_sentinel.py', 'daily_evolution_organ.py']
        for name in names:
            source = (PRE/name).read_text()
            self.assertNotIn('research_program_state', source)
            self.assertNotIn('development_interpretation', source)
        outputs = []
        for module in (OLD, NEW):
            self.publish(module, self.evidence())
            heartbeat = self.root/'heartbeat.json'
            heartbeat.write_text(json.dumps({'timestamp': NOW.isoformat()}))
            with patch.multiple(WATCHDOG, HEARTBEAT=heartbeat, LOG=self.root/'watchdog.log'), \
                 patch.object(WATCHDOG, 'now', return_value=NOW), \
                 patch.object(WATCHDOG, 'service_active', return_value=True), \
                 patch.object(WATCHDOG, 'restart_service') as restart:
                outputs.append(WATCHDOG.main())
                restart.assert_not_called()
        self.assertEqual(outputs, [0, 0])
        DETAILS['watchdog_dependency_proof'] = names

    def test_invalid_reference_fails_without_publishing(self):
        for field, value in [('sha256', 'bad'), ('path', 'relative')]:
            refs = self.evidence()
            refs['pair'][field] = value
            self.write(REL, b'{"previous":"intact"}')
            with self.assertRaisesRegex(ValueError, 'reference_invalid'):
                self.publish(NEW, refs)
            self.assertEqual(self.state.read_bytes(), b'{"previous":"intact"}')
        refs = self.evidence()
        refs['pair']['development_interpretation']['report']['result_sha256'] = 'd'*64
        with self.assertRaisesRegex(ValueError, 'reference_invalid'):
            self.publish(NEW, refs)

    def test_residual_oversize_fails_no_truncation_previous_intact(self):
        refs = self.evidence()
        refs['legacy']['unrecognized_field'] = 'x'*(4*1024*1024)
        previous = self.write(REL, b'{"previous":"intact"}')
        with self.assertRaisesRegex(ValueError, 'projection_size_limit'):
            self.publish(NEW, refs)
        self.assertEqual(self.state.read_bytes(), previous)
        self.assertFalse(list(self.state.parent.glob('*.tmp')))

    def test_failed_replace_restart_replay_and_rollback(self):
        refs = self.evidence()
        self.publish(OLD, refs)
        previous = self.state.read_bytes()
        with patch.object(NEW.os, 'replace', side_effect=OSError('synthetic crash')):
            with self.assertRaises(OSError):
                self.publish(NEW, refs)
        self.assertEqual(self.state.read_bytes(), previous)
        self.publish(NEW, refs)
        compact = self.state.read_bytes()
        self.publish(NEW, refs)
        self.assertEqual(self.state.read_bytes(), compact)
        self.assertFalse(list(self.state.parent.glob('*.tmp')))
        self.publish(OLD, refs)
        self.assertEqual(self.state.read_bytes(), previous)

    def test_large_result_bound_and_raw_serialization_performance(self):
        rows = []
        for size in (1024, 7*1024*1024, 24*1024*1024):
            refs = self.evidence(size)
            old_times, new_times = [], []
            for _ in range(5):
                started = time.perf_counter()
                old_raw = json.dumps(refs, sort_keys=True, indent=2).encode()
                old_times.append((time.perf_counter()-started)*1000)
                started = time.perf_counter()
                new_raw = json.dumps(NEW.state_evidence_projection(refs), sort_keys=True, indent=2).encode()
                new_times.append((time.perf_counter()-started)*1000)
            self.assertLess(len(new_raw), 10000)
            rows.append({'report_detail_bytes': size, 'old_evidence_bytes': len(old_raw),
                'compact_evidence_bytes': len(new_raw), 'old_ms': old_times, 'compact_ms': new_times,
                'old_median_ms': statistics.median(old_times), 'compact_median_ms': statistics.median(new_times)})
        self.assertEqual(len({r['compact_evidence_bytes'] for r in rows}), 1)
        DETAILS['synthetic_serialization_performance'] = rows
        DETAILS['timing_scope'] = 'WARM_LOCAL_SERIALIZATION_ONLY_NOT_RUNTIME_RECOMPUTATION_OR_R45'


if __name__ == '__main__':
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ProjectionTests))
    record = {'at': datetime.now(timezone.utc).isoformat(), 'synthetic_only': True,
        'tests_run': result.testsRun, 'passed': result.wasSuccessful(), 'raw_test_output': output.getvalue(),
        'details': DETAILS, 'source_hashes': {str(path.relative_to(BASE)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (PRE/'research_program_controller.py', BASE/'candidate/10_scripts/research_program_controller.py', Path(__file__))}}
    (BASE/'evidence/controller-offline-tests.json').write_text(json.dumps(record, indent=2)+'\n')
    print(json.dumps(record, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
