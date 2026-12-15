"""Result-side checks of the node runtime: run lists, engine binding, H9 budget use and recursive traces."""
import copy
import unittest

from producer import node_runtime_v1 as N

HEX = 'ab' * 32


class Startups(tuple):
    pass


def refused(case, reason, call, *args, **kwargs):
    with case.assertRaises(ValueError) as caught:
        call(*args, **kwargs)
    case.assertEqual(str(caught.exception), reason)


class Binding(unittest.TestCase):
    def job(self, **extra):
        return dict({'strategy_sha256': 's', 'data_sha256': 'd', 'config_sha256': 'c', 'evaluation_sha256': 'e',
                     'input_version': 'i', 'stage': 'LOCAL_DEV_H9', 'param_id': 'P1', 'item': 'x'}, **extra)

    def test_a_job_without_a_native_version_is_not_native(self):
        self.assertIs(N._is_native_h9(self.job()), False)
        self.assertEqual(N._local_binding(self.job()), {'strategy_sha256': 's', 'data_sha256': 'd', 'config_sha256': 'c',
                                                        'evaluation_sha256': 'e', 'input_version': 'i'})

    def test_a_native_job_carries_its_version_into_the_binding(self):
        for param in ('P1', 'BO1', 'MR1'):
            with self.subTest(param=param):
                job = self.job(native_h9_version=HEX, param_id=param)
                self.assertIs(N._is_native_h9(job), True)
                self.assertEqual(N._local_binding(job)['native_h9_version'], HEX)
                self.assertEqual(len(N._local_binding(job)), 6)

    def test_a_native_version_outside_its_scope_is_refused(self):
        for change in (dict(native_h9_version=HEX.upper()), dict(native_h9_version=HEX[:-1]),
                       dict(native_h9_version=HEX + '0'), dict(native_h9_version=None),
                       dict(native_h9_version=HEX, stage='LOCAL_DEV'), dict(native_h9_version=HEX, param_id='P2'),
                       dict(native_h9_version=HEX, param_id=None)):
            with self.subTest(change=change):
                refused(self, 'native_h9_job_scope', N._is_native_h9, self.job(**change))
                refused(self, 'native_h9_job_scope', N._local_binding, self.job(**change))
        job = self.job(native_h9_version=HEX)
        del job['stage']
        refused(self, 'native_h9_job_scope', N._is_native_h9, job)

    def test_the_binding_needs_every_hash(self):
        for field in ('strategy_sha256', 'data_sha256', 'config_sha256', 'evaluation_sha256', 'input_version'):
            job = self.job()
            del job[field]
            with self.subTest(field=field), self.assertRaises(KeyError):
                N._local_binding(job)


class Runs(unittest.TestCase):
    def rows(self, count, last=True):
        rows = [{'metrics': {'n': i}} for i in range(count)]
        if not last:
            rows[-1] = {'metrics': None}
        return rows

    def test_a_complete_record_has_every_stage_measured(self):
        for count in (4, 7, 12):
            with self.subTest(count=count):
                rows = self.rows(count)
                self.assertIs(N._local_result_runs({'research_status': 'LOCAL_UNSIGNED_COMPLETE', 'runs': rows}, count), rows)
        refused(self, 'local_result_stop_at_first_failure', N._local_result_runs,
                {'research_status': 'LOCAL_UNSIGNED_COMPLETE', 'runs': self.rows(4)}, 5)
        refused(self, 'local_result_stop_at_first_failure', N._local_result_runs,
                {'research_status': 'LOCAL_UNSIGNED_COMPLETE', 'runs': self.rows(4, last=False)})

    def test_a_failed_record_stops_at_its_first_unmeasured_stage(self):
        for count in (1, 3, 4):
            with self.subTest(count=count):
                rows = self.rows(count, last=False)
                self.assertIs(N._local_result_runs({'research_status': 'LOCAL_UNSIGNED_FAILED', 'runs': rows}), rows)
        refused(self, 'local_result_stop_at_first_failure', N._local_result_runs,
                {'research_status': 'LOCAL_UNSIGNED_FAILED', 'runs': self.rows(2)})
        broken = self.rows(3, last=False)
        broken[0] = {'metrics': None}
        refused(self, 'local_result_stop_at_first_failure', N._local_result_runs,
                {'research_status': 'LOCAL_UNSIGNED_FAILED', 'runs': broken})
        refused(self, 'local_result_stop_at_first_failure', N._local_result_runs,
                {'research_status': 'LOCAL_UNSIGNED_FAILED', 'runs': [{}, {'metrics': None}]})
        for status in (None, 'COMPLETE', 'LOCAL_UNSIGNED_UNKNOWN'):
            with self.subTest(status=status):
                refused(self, 'local_result_stop_at_first_failure', N._local_result_runs,
                        {'research_status': status, 'runs': self.rows(4, last=False)})
                refused(self, 'local_result_stop_at_first_failure', N._local_result_runs,
                        {'research_status': status, 'runs': self.rows(4)})

    def test_the_stage_count_and_the_run_list_are_bounded(self):
        good = {'research_status': 'LOCAL_UNSIGNED_FAILED', 'runs': self.rows(1, last=False)}
        for count in (3, 13, True, 4.0, '4', None):
            with self.subTest(count=count):
                refused(self, 'local_result_stage_count', N._local_result_runs, good, count)
        for runs in ([], self.rows(5), tuple(self.rows(2, last=False)), [{'metrics': None}, None], None):
            with self.subTest(runs=runs):
                refused(self, 'local_result_stage_count', N._local_result_runs,
                        {'research_status': 'LOCAL_UNSIGNED_FAILED', 'runs': runs})
        refused(self, 'local_result_stage_count', N._local_result_runs, {'research_status': 'LOCAL_UNSIGNED_FAILED'})
        self.assertEqual(len(N._local_result_runs({'research_status': 'LOCAL_UNSIGNED_FAILED', 'runs': self.rows(12, last=False)}, 12)), 12)


class Engine(unittest.TestCase):
    def case(self, version):
        observed = {'freqtrade': version, 'python': '3'}
        identity = {'engine': version}
        if version == '2026.11':
            identity['engine_manifest_digest'] = N.LOCAL_ENGINE_11['manifest_digest']
        return {'identity': identity}, {'actual_engine': dict(observed), 'engine_version': version}, observed

    def test_both_engines_bind_when_everything_agrees(self):
        for version in ('2026.10', '2026.11'):
            with self.subTest(version=version):
                self.assertIsNone(N._check_local_result_engine(*self.case(version)))

    def test_any_disagreement_is_refused(self):
        for version in ('2026.10', '2026.11'):
            plan, record, observed = self.case(version)
            changes = [
                (plan, dict(record, actual_engine=dict(observed, python='4')), observed),
                (plan, {k: v for k, v in record.items() if k != 'actual_engine'}, observed),
                (plan, dict(record, engine_version='2026.09'), observed),
                ({'identity': dict(plan['identity'], engine='2026.09')}, record, observed),
            ]
            for args in changes:
                with self.subTest(version=version, args=args):
                    refused(self, 'local_result_engine_binding', N._check_local_result_engine, *args)
        plan, record, observed = self.case('2026.11')
        for digest in (None, N.LOCAL_ENGINE['manifest_digest'], 'sha256:' + '0' * 64):
            with self.subTest(digest=digest):
                refused(self, 'local_result_engine_binding', N._check_local_result_engine,
                        {'identity': dict(plan['identity'], engine_manifest_digest=digest)}, record, observed)
        bare = {'identity': {'engine': '2026.11'}}
        refused(self, 'local_result_engine_binding', N._check_local_result_engine, bare, record, observed)
        self.assertIsNone(N._check_local_result_engine({'identity': {'engine': '2026.10', 'engine_manifest_digest': 'x'}},
                                                       *self.case('2026.10')[1:]))

    def test_an_unknown_engine_is_refused_even_when_consistent(self):
        for version in ('2026.12', '2026.9', ''):
            plan, record, observed = self.case(version)
            plan['identity']['engine_manifest_digest'] = N.LOCAL_ENGINE_11['manifest_digest']
            with self.subTest(version=version):
                refused(self, 'local_result_engine_binding', N._check_local_result_engine, plan, record, observed)


class H9Usage(unittest.TestCase):
    BUDGET = {'max_stages': 3, 'aggregate_wall_seconds': 500, 'aggregate_cpu_budget_charge': 700}

    def row(self, wall=100, charge=150, cpu=90):
        return {'core_result': {'wall_seconds': wall, 'cpu_seconds_budget_charge': charge}, 'cpu_seconds': cpu}

    def usage(self, runs, budget=None, **extra):
        return N._native_h9_usage(dict({'runs': runs}, **extra), budget or self.BUDGET)

    def test_the_charge_and_the_measured_time_are_kept_apart(self):
        got = self.usage([self.row(), self.row(50.5, 60, 7)])
        self.assertEqual(got, {'stages_observed': 2, 'wall_seconds': 150.5, 'cpu_budget_charge': 210.0,
                               'kernel_waited_child_cpu_seconds': 97.0, 'budget_charge_is_not_measured_CPU': True,
                               'old_H9_spend_or_remaining': 'UNKNOWN_NOT_RESET', 'within_single_candidate_bound': True})

    def test_the_lookahead_and_recursive_rows_count_only_when_they_ran(self):
        got = self.usage([self.row()], lookahead=self.row(10, 20, 3), recursive=self.row(1, 2, 3))
        self.assertEqual((got['stages_observed'], got['wall_seconds'], got['cpu_budget_charge']), (3, 111.0, 172.0))
        for extra in (dict(lookahead={'status': 'skipped'}), dict(recursive=None), dict(lookahead=[self.row()]), {}):
            with self.subTest(extra=extra):
                self.assertEqual(self.usage([self.row()], **extra)['stages_observed'], 1)
        self.assertFalse(self.usage([self.row()], lookahead=self.row(), recursive=self.row(),
                                    budget=dict(self.BUDGET, max_stages=2))['within_single_candidate_bound'])

    def test_single_stage_bounds_are_inclusive(self):
        self.assertTrue(self.usage([self.row(300, 400)])['within_single_candidate_bound'])
        self.assertTrue(self.usage([self.row(0, 0, 0)])['within_single_candidate_bound'])
        for row in (self.row(300.001, 400), self.row(300, 400.001)):
            with self.subTest(row=row):
                self.assertFalse(self.usage([row])['within_single_candidate_bound'])

    def test_aggregate_bounds_are_inclusive(self):
        self.assertTrue(self.usage([self.row(250, 350), self.row(250, 350)])['within_single_candidate_bound'])
        self.assertFalse(self.usage([self.row(250, 350), self.row(250.5, 300)])['within_single_candidate_bound'])
        self.assertFalse(self.usage([self.row(200, 350), self.row(200, 350.5)])['within_single_candidate_bound'])
        self.assertTrue(self.usage([self.row()] * 3)['within_single_candidate_bound'])
        self.assertFalse(self.usage([self.row()] * 4)['within_single_candidate_bound'])

    def test_an_unreadable_figure_invalidates_and_is_not_counted(self):
        for bad in (-1, -0.5, float('nan'), float('inf'), True, None, '1'):
            for where in ('wall', 'charge', 'cpu'):
                row = self.row(**{where: bad})
                with self.subTest(bad=bad, where=where):
                    got = self.usage([row, self.row(10, 20, 30)])
                    self.assertFalse(got['within_single_candidate_bound'])
                    self.assertEqual((got['stages_observed'], got['wall_seconds'], got['cpu_budget_charge'],
                                      got['kernel_waited_child_cpu_seconds']), (2, 10.0, 20.0, 30.0))
        missing = {'core_result': {'wall_seconds': 1}, 'cpu_seconds': 1}
        self.assertFalse(self.usage([missing])['within_single_candidate_bound'])
        self.assertTrue(self.usage([self.row(0, 0, 0)])['within_single_candidate_bound'])

    def test_a_valid_stage_after_an_invalid_one_does_not_restore_validity(self):
        got = self.usage([self.row(wall=-1), self.row(1, 1, 1), self.row(1, 1, 1)])
        self.assertFalse(got['within_single_candidate_bound'])
        self.assertEqual(got['wall_seconds'], 2.0)


class Trace(unittest.TestCase):
    CLOCK = 1795824000000

    def setUp(self):
        self.packet = {'pool': ['C%02dUSDT' % i for i in range(30)]}
        self.packet['rebalance_points'] = [
            {'decision_candle_open_ms': self.CLOCK - 3600000, 'long': [], 'short': []},
            {'decision_candle_open_ms': self.CLOCK, 'long': ['C00USDT', 'C01USDT'], 'short': ['C02USDT']}]

    def trace(self, startups=(25, 30, 40)):
        rows = []
        for symbol in self.packet['pool']:
            for start in startups:
                value = {'clock_ms': self.CLOCK, 'score': 0.5, 'eligible': 30, 'rebalance': True,
                         'long': symbol in ('C00USDT', 'C01USDT'), 'short': symbol == 'C02USDT'}
                rows.append({'pair': symbol[:-4] + '/USDT:USDT', 'startup': start, 'base_rows': 1, 'part_rows': 1,
                             'base': value, 'part': dict(value)})
        return {'packet_sha256': HEX, 'clock_ms': self.CLOCK, 'samples': rows}

    def check(self, trace, **kwargs):
        return N._generic_validate_trace(trace, self.packet, self.CLOCK, HEX, **kwargs)

    def test_a_complete_trace_counts_its_samples(self):
        self.assertEqual(self.check(self.trace()), 90)
        self.assertEqual(self.check(self.trace((1, 25, 30, 40)), expected_startups=(1, 25, 30, 40)), 120)
        self.assertEqual(self.check(self.trace((7,)), expected_startups=(7,), v4=True), 30)

    def test_the_startup_list_is_checked_before_the_trace(self):
        for startups, v4 in (([25, 30, 40], False), ((30, 25, 40), False), ((25, 25, 30, 40), False),
                             ((25, 30), False), ((0, 25, 30, 40), False), ((25.0, 30, 40), False),
                             ((-5, 25, 30, 40), False), ((0,), True), ((True,), True), ((), False),
                             (Startups((25, 30, 40)), False)):
            with self.subTest(startups=startups):
                refused(self, 'generic_recursive_startups_invalid', self.check, self.trace(),
                        expected_startups=startups, v4=v4)
        self.assertEqual(self.check(self.trace((24, 25, 30, 40)), expected_startups=(24, 25, 30, 40)), 120)

    def test_the_trace_must_be_for_this_packet_and_clock(self):
        for change in (dict(packet_sha256='cd' * 32), dict(clock_ms=self.CLOCK + 1), dict(samples=None)):
            with self.subTest(change=change):
                refused(self, 'generic_recursive_trace_changed', self.check, dict(self.trace(), **change))
        short = self.trace()
        short['samples'].pop()
        refused(self, 'generic_recursive_trace_changed', self.check, short)
        self.packet['pool'] = self.packet['pool'][:-1]
        refused(self, 'generic_recursive_trace_changed', self.check, self.trace())
        self.packet['pool'] += ['C00USDT']
        refused(self, 'generic_recursive_trace_changed', self.check, self.trace())

    def test_the_targets_must_be_a_single_clean_rebalance(self):
        good = copy.deepcopy(self.packet)
        target = good['rebalance_points'][1]
        changes = [dict(long='C00USDT'), dict(short=None), dict(long=['C00USDT', 'C01USDT', 'C00USDT']),
                   dict(short=['C02USDT', 'C02USDT']), dict(long=['C00USDT', 'C01USDT', 'X99USDT']),
                   dict(short=['C00USDT'])]
        for change in changes:
            self.packet = copy.deepcopy(good)
            self.packet['rebalance_points'][1] = dict(target, **change)
            with self.subTest(change=change):
                refused(self, 'generic_recursive_targets_changed', self.check, self.trace())
        for points in ([], [good['rebalance_points'][0]], good['rebalance_points'] + [dict(target)]):
            self.packet = dict(good, rebalance_points=points)
            with self.subTest(points=len(points)):
                refused(self, 'generic_recursive_targets_changed', self.check, self.trace())
        self.packet = {k: v for k, v in good.items() if k != 'rebalance_points'}
        refused(self, 'generic_recursive_targets_changed', self.check, self.trace())

    def test_each_sample_is_well_formed(self):
        for field, value in (('pair', 'C00/USDT'), ('startup', 99), ('base_rows', 0), ('part_rows', 0),
                             ('base_rows', 1.0), ('part_rows', True), ('part_rows', None)):
            trace = self.trace()
            trace['samples'][5][field] = value
            with self.subTest(field=field, value=value):
                refused(self, 'generic_recursive_sample_invalid', self.check, trace)
        trace = self.trace()
        trace['samples'][3] = None
        refused(self, 'generic_recursive_sample_invalid', self.check, trace)

    def test_the_two_runs_of_a_sample_must_match_exactly(self):
        def both(field, value):
            trace = self.trace()
            for side in ('base', 'part'):
                trace['samples'][4][side] = dict(trace['samples'][4][side], **{field: value})
            return trace
        for field, value in (('clock_ms', self.CLOCK + 1), ('clock_ms', float(self.CLOCK)), ('score', float('inf')),
                             ('score', '1'), ('eligible', 0), ('eligible', 30.0), ('rebalance', False),
                             ('rebalance', 1), ('long', 1), ('short', None)):
            with self.subTest(field=field, value=value):
                refused(self, 'generic_recursive_sample_changed', self.check, both(field, value))
        trace = self.trace()
        trace['samples'][4]['part'] = dict(trace['samples'][4]['part'], score=0.25)
        refused(self, 'generic_recursive_sample_changed', self.check, trace)
        trace = self.trace()
        trace['samples'][4]['part'] = dict(trace['samples'][4]['part'], eligible=30.0)
        refused(self, 'generic_recursive_sample_changed', self.check, trace)
        trace = self.trace()
        trace['samples'][4]['base'] = dict(trace['samples'][4]['base'], extra=1)
        trace['samples'][4]['part'] = dict(trace['samples'][4]['part'], extra=1)
        refused(self, 'generic_recursive_sample_changed', self.check, trace)
        trace = self.trace()
        trace['samples'][4]['base'] = None
        refused(self, 'generic_recursive_sample_changed', self.check, trace)
        self.assertEqual(self.check(both('score', 3)), 90)
        self.assertEqual(self.check(both('score', -0.0)), 90)

    def test_the_targets_may_cover_the_whole_pool(self):
        pool = self.packet['pool']
        self.packet['rebalance_points'][1] = {'decision_candle_open_ms': self.CLOCK, 'long': pool[:15], 'short': pool[15:]}
        trace = self.trace()
        for row in trace['samples']:
            symbol = row['pair'].split('/')[0] + 'USDT'
            for side in ('base', 'part'):
                row[side]['long'], row[side]['short'] = symbol in pool[:15], symbol in pool[15:]
        self.assertEqual(self.check(trace), 90)

    def test_a_pair_cannot_be_both_long_and_short(self):
        self.packet['rebalance_points'][1]['short'] = ['C02USDT', 'C00USDT']
        trace = self.trace()
        for row in trace['samples']:
            if row['pair'].startswith('C00/'):
                row['base']['short'] = row['part']['short'] = True
        refused(self, 'generic_recursive_targets_changed', self.check, trace)

    def test_a_signed_zero_score_is_a_change(self):
        trace = self.trace()
        trace['samples'][4]['base']['score'] = 0.0
        trace['samples'][4]['part']['score'] = -0.0
        refused(self, 'generic_recursive_sample_changed', self.check, trace)
        trace['samples'][4]['part']['score'] = 0.0
        self.assertEqual(self.check(trace), 90)

    def test_each_sample_must_follow_the_targets(self):
        for index, field in ((0, 'long'), (6, 'short'), (9, 'long')):
            trace = self.trace()
            for side in ('base', 'part'):
                trace['samples'][index][side][field] = not trace['samples'][index][side][field]
            with self.subTest(index=index, field=field):
                refused(self, 'generic_recursive_targets_changed', self.check, trace)

    def test_every_pair_and_startup_appears_once(self):
        trace = self.trace()
        trace['samples'][1] = copy.deepcopy(trace['samples'][0])
        refused(self, 'generic_recursive_duplicate_sample', self.check, trace)
        trace = self.trace()
        trace['samples'][0]['startup'] = 30
        refused(self, 'generic_recursive_duplicate_sample', self.check, trace)


if __name__ == '__main__':
    unittest.main()
