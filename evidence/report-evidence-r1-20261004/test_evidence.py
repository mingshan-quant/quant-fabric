"""Only new bounded tests; synthetic sources, no live report or signature.

The full-layout test stubs the retained legacy live publication/disposition
callbacks explicitly. First-screen rendering is tested without file I/O.
Neither is a replay of qf-daily-20261004 revision1 or natural delivery.
"""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'candidate'))
import reporting_snapshot as S
import reporting_dimensions as D
import reporting_evidence as E
import operating_report as R


def baseline(name):
    path = HERE / 'baseline' / (name + '.py')
    spec = importlib.util.spec_from_file_location('_baseline_' + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


OLD_R, OLD_D = baseline('operating_report'), baseline('reporting_dimensions')
WINDOW = {'timezone': 'Asia/Shanghai', 'start': '2026-10-02T22:00:00+00:00',
          'end': '2026-10-03T22:00:00+00:00', 'interval': '[start,end)'}
OBSERVED = '2026-10-03T22:05:00+00:00'


def snapshot():
    canonical = {'status': 'READ', 'scope_complete': True, 'first_commit_at': '2026-09-01T00:00:00Z',
                 'source_observed_at': OBSERVED, 'sha256': '1' * 64}
    registry = {'status': 'READ', 'first_recorded_at': '2026-09-01T00:00:00Z',
                'last_recorded_at': '2026-10-03T21:00:00Z', 'sha256': '2' * 64}
    records = []
    for i in range(2):
        records.append({'event_id': 'SYNTHETIC_' + str(i), 'recorded_at': '2026-10-03T21:00:00Z',
            'event_type': 'CANONICAL_ACCEPTED', 'canonical_accepted': True,
            'canonical_revalidation_required': False, 'acceptance_contract_errors': [],
            'source': 'signed_hub_acceptance_v3', 'delivery_identity': 'SYNTHETIC_SAME_DELIVERY',
            'acceptance_evidence_sha256': '3' * 64, 'manifest_path': '04_reports/SYNTHETIC/manifest.json',
            'reviewed_at': '2026-10-03T20:59:00Z', 'acceptance_evidence_path': '15_hub_acceptance/SYNTHETIC.json'})
    return {'schema_version': S.SCHEMA, 'report_id': 'qf-daily-20261004-bj0600',
        'window': copy.deepcopy(WINDOW), 'source_observed_at': OBSERVED,
        'source_identity': '4' * 64, 'source_watermarks': {'canonical': canonical, 'acceptance_registry': registry},
        'coverage_complete': True, 'coverage_scope': 'SYNTHETIC_BOUND_SCOPE_NOT_MISSION',
        'events': [], 'gaps': [], 'identities': {'root': {'version': 'SYNTHETIC'}, 'report_schema': S.SCHEMA},
        'current_state': {'observed_at': OBSERVED, 'active_tasks': [], 'programs': [],
                          'workers': [], 'research_supply': {}},
        'separations': {'status': 'READ', 'buckets': {}},
        'operating_input': {'schema': 'operating_dimensions_input_v1', 'lifecycle': [], 'all_event_gaps': [],
            'auxiliary': {'acceptance_registry': records, 'capacity': [], 'frozen_capacity': None,
                'model_cost_projection': [{'generated_at': OBSERVED, 'window_days': 30, 'estimated_cost_cny_derived': 80}]},
            'sources': {'acceptance_registry': registry, 'frozen_capacity': {'status': 'ABSENT'}}}}


class Evidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.rows = []

    def ref(self, path, value):
        raw = S.json_bytes(value)
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        return {'path': path, 'sha256': hashlib.sha256(raw).hexdigest()}

    def fact(self, ident='SYNTHETIC_ADOPTION', category='adoption', value='SOURCE_REPORTED_HELD',
             event_at='2026-10-03T20:00:00Z', known_at='2026-10-03T21:00:00Z', **extra):
        ref = self.ref('04_reports/SYNTHETIC/' + ident + '.json',
            {'synthetic': True, 'not_a_signature': True, 'identity': ident, 'value': value,
             'event_at': event_at, 'known_at': known_at, **extra})
        fields = {k: [k] for k in ('identity', 'value', 'event_at', 'known_at')}
        fields.update({k: [k] for k in extra if k in {'coverage_complete', 'unit', 'is_billed_cost'}})
        row = {'id': ident, 'category': category, 'scope': 'SYNTHETIC_OFFLINE_PARSE_ONLY',
               'source': ref, 'fields': fields}
        self.rows.append(row)
        return row

    def read(self, **kwargs):
        ref = self.ref('04_reports/SYNTHETIC/index.json', {'schema': E.SCHEMA, 'records': self.rows})
        return E.read_sources(self.root, ref, observed_at=OBSERVED, **kwargs)

    def report(self, evidence=None, cutoff=OBSERVED):
        data = snapshot()
        if evidence is not None:
            data['owner_evidence_input'] = evidence
        return R.project_report(data, as_of=cutoff, generated_at=OBSERVED, revision=1)

    def test_fixed_three_sources_and_prior_front_counterexample(self):
        pins = {'reporting_snapshot.py': 'f6dc69c95264076a0bff58031db74f3c37b6199befd891a9f9a4648e6e2bcfde',
            'reporting_dimensions.py': '27d3601f37d0d71585684787ccff5f5015286f99489bd135b056c4bbfc9ab841',
            'operating_report.py': '026cc17ec05172422f70a6fd18539a5ac448eb34c873a6a3cd1c30a73d795f69'}
        for name, pin in pins.items():
            self.assertEqual(hashlib.sha256((HERE / 'baseline' / name).read_bytes()).hexdigest(), pin)
        self.fact(category='owner_action', value='SYNTHETIC_REVIEW_NEEDED')
        report = self.report(self.read())
        self.assertIn('Owner必要动作 UNKNOWN', '\n'.join(OLD_R._owner_first_screen(report)))
        self.assertIn('SYNTHETIC_REVIEW_NEEDED', '\n'.join(R._owner_first_screen(report)))

    def test_missing_connection_is_not_zero_or_business_nonoccurrence(self):
        value = E.read_sources(self.root, None, observed_at=OBSERVED)
        self.assertEqual(value['status'], 'FIELD_NOT_CONNECTED')
        self.assertIn('UNKNOWN［字段未接］', '\n'.join(R._owner_first_screen(self.report(value))))
        self.assertEqual(self.report(value)['metrics']['independently_accepted']['value'], None)

    def test_known_source_survives_other_unreachable_original(self):
        self.fact('KNOWN', value='SYNTHETIC_KNOWN')
        missing = self.fact('MISSING', category='owner_action')
        (self.root / missing['source']['path']).unlink()
        value = self.read()
        self.assertEqual(value['facts'][0]['value'], 'SYNTHETIC_KNOWN')
        self.assertEqual(value['facts'][1]['status'], 'SOURCE_UNAVAILABLE_OR_UNVERIFIED')
        text = '\n'.join(R._owner_first_screen(self.report(value)))
        self.assertIn('SYNTHETIC_KNOWN', text)
        self.assertIn('原件不可达/不可核', text)

    def test_source_pin_drift_is_unverified_not_accepted(self):
        row = self.fact()
        with (self.root / row['source']['path']).open('ab') as stream:
            stream.write(b' ')
        value = self.read()
        self.assertEqual(value['facts'][0]['status'], 'SOURCE_UNAVAILABLE_OR_UNVERIFIED')
        self.assertEqual(value['facts'][0]['reason'], 'SOURCE_PIN_DRIFT')

    def test_zero_needs_explicit_bound_coverage_before_nonoccurrence(self):
        self.fact('ZERO', category='owner_action', value=0, coverage_complete=True)
        self.fact('FALSE', category='adoption', value=False)
        facts = self.read()['facts']
        self.assertEqual(facts[0]['status'], 'NO_OBSERVED_OCCURRENCE_IN_BOUND_SCOPE')
        self.assertEqual(facts[1]['status'], 'SOURCE_REPORTED')
        self.assertNotIn('无需处理', '\n'.join(R._owner_first_screen(self.report(self.read()))))

    def test_half_open_window_historical_and_postseal_are_separate(self):
        self.fact('START', event_at=WINDOW['start'])
        self.fact('HISTORY', category='owner_action', event_at='2026-10-02T21:59:59Z')
        self.fact('END', category='knowledge_coverage', event_at=WINDOW['end'], known_at=OBSERVED,
                  value={'known': 7, 'expected': 10})
        view = self.report(self.read())['owner_evidence']
        self.assertEqual([f['period'] for f in view['facts']],
            ['CLOSED_WINDOW_SOURCE_REPORTED_FACT', 'HISTORICAL_SEPARATE_NOT_NEW_WINDOW_FACT', 'CURRENT_OR_LATER_CONTEXT_NOT_CLOSED_WINDOW'])
        self.assertTrue(all(f['closed_window_count_increment'] is False for f in view['facts']))
        self.assertEqual(S.window_for(WINDOW['end']), WINDOW)

    def test_late_receipt_not_backfilled_into_seal_and_changes_only_revision_fact_identity(self):
        self.fact(known_at='2026-10-03T22:02:00Z')
        data = self.read()
        sealed = self.report(data, cutoff=WINDOW['end'])
        corrected = self.report(data)
        self.assertEqual(sealed['owner_evidence']['facts'][0]['status'], 'NOT_KNOWN_AT_CUTOFF')
        self.assertIsNone(sealed['owner_evidence']['facts'][0]['value'])
        self.assertEqual(corrected['owner_evidence']['facts'][0]['value'], 'SOURCE_REPORTED_HELD')
        self.assertEqual(corrected['revision_kind'], 'LATE_CORRECTION')
        self.assertNotEqual(R.closed_fact_identity(sealed), R.closed_fact_identity(corrected))
        self.assertEqual(sealed['metrics'], corrected['metrics'])

    def test_generated_at_or_mtime_never_substitutes_for_arrival(self):
        row = self.fact()
        row['fields']['known_at'] = ['generated_at']
        value = self.read()
        self.assertEqual(value['status'], 'SOURCE_UNAVAILABLE_OR_UNVERIFIED')
        self.assertEqual(value['source']['reason'], 'KNOWN_CLOCK_SEMANTICS')

    def test_envelope_not_fact_clock_and_optional_read_budget_is_bounded(self):
        row = self.fact()
        row['fields']['event_at'] = ['generated_at']
        self.assertEqual(self.read()['source']['reason'], 'FACT_CLOCK_IS_NOT_ENVELOPE_OR_MTIME')
        self.assertEqual(self.read(budget_seconds=0)['source']['reason'], 'EVIDENCE_READ_BUDGET')

    def test_source_native_identity_cannot_be_relabelled_by_index(self):
        row = self.fact()
        row['id'] = 'SYNTHETIC_OTHER_NATIVE_ID'
        self.assertEqual(self.read()['source']['reason'], 'NATIVE_SOURCE_IDENTITY_NOT_BOUND')

    def test_duplicate_identity_traversal_secret_and_record_bounds_rejected(self):
        row = self.fact()
        self.rows.append(copy.deepcopy(row))
        self.assertEqual(self.read()['status'], 'SOURCE_UNAVAILABLE_OR_UNVERIFIED')
        self.rows = [row]
        for path in ('../secret', '/tmp/secret', '09_configs/secret.json'):
            with self.subTest(path=path):
                row['source']['path'] = path
                self.assertEqual(self.read()['facts'][0]['status'], 'SOURCE_UNAVAILABLE_OR_UNVERIFIED')
        self.rows = [dict(row, id='ID' + str(i)) for i in range(17)]
        self.assertEqual(self.read()['source']['reason'], 'RECORD_BOUND')

    def test_duplicate_json_keys_nan_and_oversize_fail_closed(self):
        row = self.fact()
        path = self.root / row['source']['path']
        for raw in (b'{"value":1,"value":2}', b'{"value":NaN}', b'x' * (E.MAX_SOURCE_BYTES + 1)):
            path.write_bytes(raw)
            row['source']['sha256'] = hashlib.sha256(raw).hexdigest()
            self.assertEqual(self.read()['facts'][0]['status'], 'SOURCE_UNAVAILABLE_OR_UNVERIFIED')

    def test_original_registry_dedupe_not_new_independent_acceptance(self):
        report = self.report()
        metric = report['seven_dimensions']['retrospective']['1d']['metrics']['registry_recorded_acceptance']
        self.assertEqual(metric['value'], 1)
        self.assertEqual(metric['observed'], 2)
        self.assertIsNone(report['metrics']['independently_accepted']['value'])
        self.assertIn('非accepted_at', '\n'.join(R._owner_first_screen(report)))
        self.fact(category='formal_acceptance', value='ACK')
        self.assertEqual(self.read()['facts'][0]['reason'], 'CUSTODY_OR_ACK_IS_NOT_ACCEPTANCE')

    def test_estimate_cannot_be_promoted_to_paid_cost(self):
        row = self.fact(category='actual_api_cost', value=80, unit='CNY', is_billed_cost=False)
        self.assertEqual(self.read()['facts'][0]['status'], 'FIELD_NOT_CONNECTED')
        text = '\n'.join(R._owner_first_screen(self.report(self.read())))
        self.assertIn('实付费用原件 UNKNOWN', text)
        self.assertNotIn('实付费用原件 80', text)
        row['fields']['is_billed_cost'] = ['billed']
        self.assertEqual(self.read()['facts'][0]['status'], 'FIELD_NOT_CONNECTED')
        self.assertIn('非实付/本窗成本', '\n'.join(R._owner_first_screen(self.report())))

    def test_real_field_shape_cost_and_coverage_remain_source_reported_not_score(self):
        self.fact(category='actual_api_cost', value=3.75, unit='CNY', is_billed_cost=True)
        self.fact('COVERAGE', category='knowledge_coverage', value={'known': 7, 'expected': 10})
        value = self.read()
        self.assertEqual(value['facts'][0]['status'], 'SOURCE_REPORTED')
        lines = '\n'.join(R._owner_first_screen(self.report(value)))
        self.assertIn('3.75', lines)
        self.assertIn('7/10已知字段/应有字段，非评分', lines)
        self.assertIn('非全', '非全Mission保全' if '全Mission保全' in lines else '')

    def test_baseline_counters_capacity_costs_and_score_unchanged(self):
        snap = snapshot()
        old = OLD_D.build_dimensions(snap, as_of=OBSERVED)
        new = D.build_dimensions(snap, as_of=OBSERVED)
        self.assertEqual({k: v for k, v in new.items() if k != 'registry_observation'}, old)
        original = OLD_R.project_report(snap, as_of=OBSERVED, generated_at=OBSERVED)
        new_report = self.report()
        self.assertEqual(new_report['metrics'], original['metrics'])
        self.assertEqual(new_report['coverage_complete'], original['coverage_complete'])
        self.assertIsNone(new_report['seven_dimensions']['score'])

    def test_same_json_front_readonly_full_render_stubs_explicit_and_budget_retained(self):
        self.fact(category='adoption')
        report = self.report(self.read())
        prior = copy.deepcopy(report)
        with patch.object(Path, 'open', side_effect=AssertionError('NO_RENDER_IO')), patch.object(Path, 'read_bytes', side_effect=AssertionError('NO_RENDER_IO')):
            first = R._owner_first_screen(report)
            second = R._owner_first_screen(json.loads(S.json_bytes(report)))
        self.assertEqual(first, second)
        with patch.object(R, '_publication_status_line', return_value='- SYNTHETIC legacy publication callback stub; no live read'), patch.object(R, '_result_dispositions', return_value={}):
            rendered = R.render_markdown(report)
        self.assertEqual(report, prior)
        self.assertLessEqual(len(rendered), 3900)
        self.assertIn('[10-03 06:00, 10-04 06:00)', R._compact_operating_markdown(report))
        self.assertIn('已知字段/应有字段', rendered)

    def test_original_scanner_and_delivery_guards_exact_ast_unchanged(self):
        def functions(path):
            return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(path.read_bytes()).body if isinstance(n, ast.FunctionDef)}
        old = functions(HERE / 'baseline/reporting_snapshot.py')
        new = functions(HERE / 'candidate/reporting_snapshot.py')
        for name in old:
            if name != 'collect_snapshot':
                self.assertEqual(old[name], new[name], name)
        old = functions(HERE / 'baseline/operating_report.py')
        new = functions(HERE / 'candidate/operating_report.py')
        for name in ('seal', 'read_ready', '_correction_delivery_bound', 'deliver', 'native_sender', 'run_delivery', 'generate', 'revise_previous_window'):
            self.assertEqual(old[name], new[name], name)


if __name__ == '__main__':
    unittest.main()
