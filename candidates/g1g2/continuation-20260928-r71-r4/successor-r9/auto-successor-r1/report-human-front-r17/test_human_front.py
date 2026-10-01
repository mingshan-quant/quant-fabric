"""Builder fixtures, not independent acceptance; no network or production writes."""
import ast
import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / 'candidate/10_scripts'), str(HERE / 'preimage/10_scripts')]
import operating_report as R
import reporting_dimensions as D
from reporting_snapshot import stamp


def fixture():
    return json.loads((HERE / 'preimage/04_reports/0001.json').read_bytes())


class HumanFrontTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture()

    def front(self):
        return '\n'.join(R._owner_first_screen(self.data))

    def test_actual_render_is_bounded_and_has_all_six_faces(self):
        md = R.render_markdown(self.data)
        self.assertLessEqual(len(md), 3900)
        for face in ('经济等级', '实盘缺口', 'G2 改法采用', '实际接收', 'Jev', '资源样本', 'Owner必要动作', '知识覆盖'):
            self.assertIn(face, md)
        self.assertEqual(md.count('## 经营首屏'), 1)

    def test_actual_negative_is_not_live_profit(self):
        text = self.front()
        for value in ('846笔', '-194.36167095', '-270.7444894', 'DEVELOPMENT_ONLY', '非账户收益', '不是赚钱改善'):
            self.assertIn(value, text)

    def test_event_and_commit_times_are_distinct(self):
        text = self.front()
        self.assertIn('发生 2026-09-29T01:36:49+00:00', text)
        self.assertIn('入库 2026-09-29T01:37:08.012614+00:00', text)

    def test_render_does_not_mutate_json_or_seal(self):
        before = copy.deepcopy(self.data)
        R.render_markdown(self.data)
        self.assertEqual(self.data, before)

    def test_full_and_compact_share_identical_front(self):
        front = self.front().strip()
        self.assertIn(front, R._compact_operating_markdown(self.data))
        sparse = copy.deepcopy(self.data)
        sparse.pop('seven_dimensions')
        sparse['separations'] = {}
        self.assertIn('\n'.join(R._owner_first_screen(sparse)).strip(), R.render_markdown(sparse))

    def test_all_unknown_not_zeros(self):
        self.data['metrics']['economic_runs'] = {}
        self.data['changes'] = []
        self.data['seven_dimensions'] = {}
        text = self.front()
        for value in ('开发经济执行 UNKNOWN', '改法采用＋回归 UNKNOWN', '估计 UNKNOWN CNY', '可用 UNKNOWNB', '去重 UNKNOWN'):
            self.assertIn(value, text)

    def test_measured_zero_retained_only_as_source_value(self):
        self.data['seven_dimensions']['cost_observation']['projection']['estimated_cost_cny_derived'] = 0
        text = self.front()
        self.assertIn('估计 0 CNY', text)
        self.assertIn('非实付/本窗成本', text)
        self.assertIn('Jev UNKNOWN', text)

    def test_g2_no_inference_from_completion_or_adoption_alone(self):
        metric = self.data['seven_dimensions']['retrospective']['1d']['metrics']['lessons_adopted_and_regression_verified']
        metric.update(value=3, reason=None)
        text = self.front()
        self.assertIn('改法采用＋回归 3', text)
        self.assertIn('后效 UNKNOWN', text)
        self.assertIn('采用事实时点 UNKNOWN', text)

    def test_cost_clock_not_report_generation_clock(self):
        self.data['generated_at'] = '2099-01-01T00:00:00Z'
        text = self.front()
        self.assertIn('源 2026-09-29T21:00:38.729893+00:00', text)
        self.assertNotIn('2099', text)

    def test_capacity_sample_clock_not_observation_clock(self):
        text = self.front()
        self.assertIn('资源样本 2026-09-29T21:54:01.870683+00:00', text)
        self.assertIn('非清理净回收/封口累计', text)

    def test_program_envelope_refresh_not_program_fact_refresh(self):
        state = self.data['current_state']
        state['research_supply'] = {}
        state['programs_source_at'] = state['observed_at']
        state['programs'] = [dict(status='STALE_OLD_PROGRAM_BLOCK', next_consumer='old-planned-node')]
        text = self.front()
        self.assertIn('PROGRAM_FIELD_FACT_TIME_NOT_BOUND', text)
        self.assertNotIn('STALE_OLD_PROGRAM_BLOCK', text)
        self.assertIn('状态事实时点 UNKNOWN', text)

    def test_named_consumer_and_heartbeat_not_received(self):
        self.assertIn('实际接收 UNKNOWN', self.front())

    def bound_task(self, status='claimed', at='2026-09-29T21:59:00Z', task_id='bound-task'):
        self.data['current_state']['research_supply']['task_id'] = 'bound-task'
        self.data['current_state']['active_tasks'] = [dict(task_id=task_id, status=status, status_at=at, target_node='local-01')]

    def test_matching_claim_with_fact_clock_can_be_shown(self):
        self.bound_task()
        self.assertIn('实际接收 local-01／claimed／2026-09-29T21:59:00+00:00', self.front())

    def test_unrelated_or_pending_or_missing_or_future_claim_not_received(self):
        for kwargs in (dict(task_id='other'), dict(status='pending'), dict(at='UNKNOWN'),
                       dict(at='2026-09-30T00:00:00Z')):
            with self.subTest(kwargs=kwargs):
                self.bound_task(**kwargs)
                self.assertIn('实际接收 UNKNOWN', self.front())

    def test_owner_unknown_not_no_action(self):
        self.assertIn('Owner必要动作 UNKNOWN', self.front())
        self.assertIn('不能写成“无需处理”', self.front())

    def test_knowledge_not_from_live_publication_status(self):
        with patch.object(R, '_publication_status_line', side_effect=AssertionError('live read forbidden')):
            text = R.render_markdown(self.data)
        self.assertIn('知识覆盖 UNKNOWN', text)
        self.assertNotIn('Google 知识发布链：VERIFIED', text)

    def test_ack_and_cached_summary_cannot_increment_acceptance(self):
        before = self.front()
        self.data['formal_acceptance'] = {'notification_ack': 100, 'accepted': 100}
        self.data['owner_operating_summary']['accepted'] = 100
        self.assertEqual(self.front(), before)
        self.assertIn('去重 2（登记事件口径）', before)
        self.assertIn('最终接受/accepted_at UNKNOWN', before)

    def test_registry_duplicates_and_ack_are_not_extra_acceptance(self):
        end = stamp(self.data['window']['end'])
        start = stamp(self.data['window']['start'])
        record = dict(event_id='a', event_type='CANONICAL_ACCEPTED', recorded_at='2026-09-29T12:00:00Z',
                      delivery_identity='same-delivery-revision-hash', canonical_accepted=True,
                      canonical_revalidation_required=False, acceptance_contract_errors=[],
                      source='signed_hub_acceptance_v3', acceptance_evidence_sha256='a' * 64)
        duplicate = dict(record, event_id='b')
        ack = dict(record, event_id='c', event_type='NOTIFICATION_ACK')
        snap = copy.deepcopy(self.data)
        snap['operating_input'] = {'auxiliary': {'acceptance_registry': [record, record, duplicate, ack]},
                                   'sources': {'acceptance_registry': snap['source_watermarks']['acceptance_registry']}}
        result = D.period(snap, [], start, end, end)['metrics']['registry_recorded_acceptance']
        self.assertEqual(result['value'], 1)
        snap['operating_input']['sources']['acceptance_registry'] = {'status': 'UNKNOWN'}
        self.assertIsNone(D.period(snap, [], start, end, end)['metrics']['registry_recorded_acceptance']['value'])

    def test_seven_dimensions_order_and_original_schedules_preserved(self):
        md = R.render_markdown(self.data)
        previous = -1
        for dimension in self.data['seven_dimensions']['dimensions']:
            current = md.index('- ' + dimension['name'] + '：')
            self.assertGreater(current, previous)
            previous = current
        self.assertIn('北京时间 [09-29 06:00, 09-30 06:00)', md)
        self.assertIn('4-59/10 * * * *', md)
        self.assertIn('冻结批次 BATCH_NET', md)

    def test_only_two_renderers_and_helpers_change(self):
        def definitions(path):
            tree = ast.parse(path.read_bytes())
            return {n.name: ast.dump(n, include_attributes=False) for n in tree.body if isinstance(n, ast.FunctionDef)}
        before = definitions(HERE / 'preimage/10_scripts/operating_report.py')
        after = definitions(HERE / 'candidate/10_scripts/operating_report.py')
        changed = {name for name in before if before[name] != after.get(name)}
        self.assertEqual(changed, {'_owner_first_screen', '_compact_operating_markdown'})
        self.assertEqual(set(after) - set(before), {'_front_metric', '_front_time'})

    def test_invalid_times_stay_unknown(self):
        for value in (None, 'UNKNOWN', '2026-09-29', float('nan'), True):
            self.assertEqual(R._front_time(value), 'UNKNOWN')


def legacy_module():
    spec = importlib.util.spec_from_file_location('legacy_report_tests', HERE / 'preimage/test_reporting.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_tests(loader, tests, pattern):
    old = legacy_module()
    names = ('exact_utc_window', 'half_open_boundaries', 'before_six_is_previous_report',
             'event_at_six_belongs_to_next_report', 'naive_times_rejected', 'bad_cutoff_rejected',
             'history_sample_does_not_set_event_time', 'late_result_same_report_revision',
             'commit_after_seal_not_available_at_seal', 'old_window_correction_not_new_execution',
             'revision_replaces_same_run_without_double_count', 'receipt_duplicate_not_double_count',
             'missing_not_zero', 'acceptance_and_account_scope_remain_unknown',
             'fresh_generation_does_not_refresh_cached_state', 'pure_no_input_mutation',
             'incomplete_acceptance_trends_prevent_overall_complete')
    tests.addTests(old.PureTests('test_' + name) for name in names)
    return tests


if __name__ == '__main__':
    unittest.main(verbosity=2)
