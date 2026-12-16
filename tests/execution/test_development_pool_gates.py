"""Development full-pool gates before the per-stage originals.

`_verify_development_pool` (generic, not forward) first pins the frozen pool
packet and result, then checks the 30 pairs, the result identity, the decision
clock, every point's targets, the declared coverage, the stage set and the
lookahead original.  The per-stage receipt, trace and recursive-output checks
have their own tests; here they are replaced by recording stand-ins so each
gate can be moved on its own.  Pure data only: nothing is read from disk and no
process, account or venue is touched.
"""
import copy
import json
import unittest
from unittest import mock

from executor import live_first_entry_v1 as L
from producer.contract_v1 import ContractError, sha256

HOUR = 3_600_000
START = '2026-11-01T00:00:00Z'
END = '2026-11-04T00:00:00Z'
START_S = 1_793_491_200  # 2026-11-01T00:00:00Z, checked against utc(START) below
END_S = START_S + 3 * 86_400
SYMBOLS = [f'X{i:02d}USDT' for i in range(30)]
PAIRS = [s[:-4] + '/USDT:USDT' for s in SYMBOLS]
STARTUPS = [100, 200, 300, 400]
HEX = 'a' * 64
CSV = 'strategy,has_bias\nS,False\n'


class Fixture:
    """A minimal generic full-pool diagnostic that reaches the stage checks."""

    def __init__(self):
        clocks = [START_S * 1000 - HOUR + n * 24 * HOUR for n in range(3)]
        self.packet = {
            'pool': list(SYMBOLS), 'period_hours': 24, 'data_end_ms': END_S * 1000,
            'rebalance_points': [
                {'decision_candle_open_ms': clocks[0], 'executable_open_ms': clocks[0] + HOUR,
                 'long': [SYMBOLS[0], SYMBOLS[1]], 'short': [SYMBOLS[2]]},
                {'decision_candle_open_ms': clocks[1], 'executable_open_ms': clocks[1] + HOUR,
                 'long': [], 'short': [SYMBOLS[3]]},
                {'decision_candle_open_ms': clocks[2], 'executable_open_ms': clocks[2] + HOUR,
                 'long': [], 'short': []}]}
        tags = ['generic_recursive_' + str(c) for c in clocks[:2]]
        self.coverage = dict(status='PASS', scope=L._COVERAGE, qualification='NOT_GRANTED',
                             decision_count=2, pair_count=30, samples=2 * 30 * 4,
                             startup_candles=list(STARTUPS))
        self.result = {
            'schema': 'qf.fine-analysis-result.v1', 'execution_status': 'COMPLETE',
            'qualification': 'NOT_GRANTED', 'diagnostic_scope': 'GENERIC_ADAPTED_FULL_POOL',
            'attempt_id': '1' * 64, 'candidate_hash': '2' * 64, 'analysis_request_id': '3' * 64,
            'decision_coverage': {'coverage': self.coverage,
                                  'stages': [{'tag': tag, 'core_receipt_sha256': HEX} for tag in tags]},
            'bounded_recursive': copy.deepcopy(self.coverage),
            'reports': {'lookahead': {'analysis_status': 'PASS',
                                      'analysis_artifacts': [{'bytes': len(CSV.encode()),
                                                              'sha256': sha256(CSV.encode())}]},
                        'recursive': {'analysis_status': 'PASS'}}}
        self.diagnostics = {
            'lookahead': {'csv': CSV},
            'recursive': {'lookahead': {'tag': 'lookahead'}, 'recursive': {'stdout': 'R', 'stderr': ''},
                          **{tag: {'tag': tag} for tag in tags}}}
        self.freeze = {'start': START, 'end': END}
        self.pairs = list(PAIRS)

    @property
    def points(self):
        return self.packet['rebalance_points']

    def build(self, *, packet_text=None, result_text=None):
        diagnostics = copy.deepcopy(self.diagnostics)
        packet_text = json.dumps(self.packet) if packet_text is None else packet_text
        result_text = json.dumps(self.result) if result_text is None else result_text
        diagnostics['packet_original'] = packet_text
        diagnostics['result_original'] = result_text
        freeze = dict(self.freeze, pool_packet_sha256=sha256(packet_text.encode()),
                      pool_result_sha256=sha256(result_text.encode()))
        return freeze, diagnostics


class Base(unittest.TestCase):
    def setUp(self):
        self.f = Fixture()
        self.calls = []

        def stage(row, original, **kw):
            self.calls.append(('stage', kw['tag'], kw['window'], original))
            return 'stdout:' + kw['tag']

        def trace(stdout, point, **kw):
            self.calls.append(('trace', stdout, point['decision_candle_open_ms'], kw['pairs'], kw['startups']))

        def recursive(value):
            self.calls.append(('recursive', value))
            return value['stdout']

        for name, fake in (('_pool_stage_original', stage), ('_pool_trace', trace), ('_recursive_output', recursive)):
            patcher = mock.patch.object(L, name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_gate(self, freeze=None, diagnostics=None, pairs=None):
        built = self.f.build()
        return L._verify_development_pool(built[0] if freeze is None else freeze,
                                          built[1] if diagnostics is None else diagnostics,
                                          self.f.pairs if pairs is None else pairs, 'f' * 64)

    def refused(self, reason, **kw):
        with self.assertRaises(ContractError) as caught:
            self.run_gate(**kw)
        self.assertEqual(str(caught.exception), reason)
        return caught.exception

    def tags(self):
        return ['generic_recursive_' + str(p['decision_candle_open_ms']) for p in self.f.points[:2]]


class Accepted(Base):
    def test_the_fixture_clock_is_the_frozen_start(self):
        from producer.contract_v1 import utc
        self.assertEqual((int(utc(START).timestamp()), int(utc(END).timestamp())), (START_S, END_S))

    def test_a_complete_generic_pool_reaches_every_stage_and_trace(self):
        self.assertIsNone(self.run_gate())
        window = f'{START_S - 3600}-{END_S}'
        a, b = self.tags()
        self.assertEqual(self.calls, [
            ('stage', 'lookahead', window, {'tag': 'lookahead'}),
            ('stage', 'recursive', window, {'stdout': 'R', 'stderr': ''}),
            ('recursive', {'exit_code': 0, 'stdout': 'R', 'stderr': ''}),
            ('stage', a, window, {'tag': a}),
            ('trace', 'stdout:' + a, self.f.points[0]['decision_candle_open_ms'], PAIRS, STARTUPS),
            ('stage', b, window, {'tag': b}),
            ('trace', 'stdout:' + b, self.f.points[1]['decision_candle_open_ms'], PAIRS, STARTUPS)])

    def test_long_only_and_short_only_points_are_both_active(self):
        self.f.points[0]['short'] = []
        self.assertIsNone(self.run_gate())
        traces = [call[2] for call in self.calls if call[0] == 'trace']
        self.assertEqual(traces, [self.f.points[0]['decision_candle_open_ms'],
                                  self.f.points[1]['decision_candle_open_ms']])
        self.assertEqual([call[1] for call in self.calls if call[0] == 'stage'][2:], self.tags())

    def test_the_recursive_adapter_may_report_unknown(self):
        self.f.result['reports']['recursive']['analysis_status'] = 'UNKNOWN'
        self.assertIsNone(self.run_gate())

    def test_a_flat_middle_decision_is_not_an_active_stage(self):
        self.f.points[1]['short'] = []
        self.f.coverage.update(decision_count=1, samples=1 * 30 * 4)
        self.f.result['bounded_recursive'] = copy.deepcopy(self.f.coverage)
        self.f.result['decision_coverage']['stages'].pop()
        del self.f.diagnostics['recursive']['generic_recursive_' + str(self.f.points[1]['decision_candle_open_ms'])]
        self.assertIsNone(self.run_gate())
        self.assertEqual([c[2] for c in self.calls if c[0] == 'trace'], [self.f.points[0]['decision_candle_open_ms']])

    def test_one_decision_may_use_the_whole_pool(self):
        self.f.points[0]['long'], self.f.points[0]['short'] = SYMBOLS[:15], SYMBOLS[15:]
        self.assertIsNone(self.run_gate())

    def test_more_startup_candles_scale_the_sample_count(self):
        startups = [10, 20, 30, 40, 50]
        self.f.coverage.update(startup_candles=startups, samples=2 * 30 * 5)
        self.f.result['bounded_recursive'] = copy.deepcopy(self.f.coverage)
        self.assertIsNone(self.run_gate())


class Pins(Base):
    def test_packet_and_result_must_match_their_frozen_digests(self):
        freeze, diagnostics = self.f.build()
        for key in ('pool_packet_sha256', 'pool_result_sha256'):
            with self.subTest(key=key):
                self.refused('live_development_pool_original_sha256', freeze=dict(freeze, **{key: HEX}),
                             diagnostics=diagnostics)
        bad = dict(diagnostics, packet_original=diagnostics['packet_original'].encode())
        self.refused('live_development_pool_original_sha256', freeze=freeze, diagnostics=bad)
        self.assertEqual(self.calls, [])

    def test_missing_keys_become_the_pool_original_refusal(self):
        freeze, diagnostics = self.f.build()
        for key in ('packet_original', 'result_original', 'recursive', 'lookahead'):
            with self.subTest(key=key):
                broken = {k: v for k, v in diagnostics.items() if k != key}
                error = self.refused('live_development_pool_original', freeze=freeze, diagnostics=broken)
                self.assertIsInstance(error.__cause__, KeyError)


class Pairs(Base):
    def test_exactly_the_thirty_pool_pairs_in_any_order(self):
        self.assertIsNone(self.run_gate(pairs=PAIRS[::-1]))

    def test_other_pair_lists_are_refused(self):
        for pairs in (PAIRS[:29], PAIRS + ['Y/USDT:USDT'], PAIRS[:29] + [PAIRS[0]],
                      PAIRS[:29] + ['Y/USDT:USDT'], tuple(PAIRS), [p.replace(':USDT', '') for p in PAIRS]):
            with self.subTest(pairs=pairs[-1:]):
                self.refused('live_development_pool_pairs', pairs=pairs)

    def test_one_duplicate_in_both_the_pool_and_the_pairs_is_still_refused(self):
        self.f.packet['pool'] = SYMBOLS + [SYMBOLS[0]]
        self.refused('live_development_pool_pairs', pairs=PAIRS + [PAIRS[0]])

    def test_thirty_entries_with_one_repeated_in_both_lists_are_refused(self):
        self.f.packet['pool'] = SYMBOLS[:29] + [SYMBOLS[0]]
        self.refused('live_development_pool_pairs', pairs=PAIRS[:29] + [PAIRS[0]])

    def test_a_symbol_with_text_after_usdt_is_not_a_pool_pair(self):
        self.f.packet['pool'] = SYMBOLS[:29] + ['X29USDTX']
        self.refused('live_development_pool_pairs', pairs=PAIRS[:29] + ['X29U/USDT:USDT'])

    def test_the_pool_must_be_thirty_plain_usdt_symbols(self):
        for pool in (SYMBOLS[:29] + ['x29USDT'], SYMBOLS[:29] + ['X29BUSD'], SYMBOLS + [SYMBOLS[0]],
                     SYMBOLS[:29] + [29], SYMBOLS[:29] + ['X29-USDT']):
            with self.subTest(last=pool[-1]):
                self.f.packet['pool'] = pool
                self.refused('live_development_pool_pairs')


class Result(Base):
    def test_each_result_identity_field_is_bound(self):
        for key, value in (('schema', 'qf.fine-analysis-result.v2'), ('execution_status', 'PARTIAL'),
                           ('qualification', 'GRANTED'), ('diagnostic_scope', 'FORWARD_ADAPTED_FULL_POOL'),
                           ('attempt_id', 'A' * 64), ('candidate_hash', '2' * 63),
                           ('analysis_request_id', '3' * 64 + '0')):
            with self.subTest(key=key):
                self.f = Fixture()
                self.f.result[key] = value
                self.refused('live_development_pool_result')


class Clock(Base):
    def test_the_period_must_be_a_positive_integer_and_data_end_the_frozen_end(self):
        for key, value in (('period_hours', 0), ('period_hours', -24), ('period_hours', 24.0),
                           ('period_hours', True), ('data_end_ms', END_S * 1000 - 1), ('data_end_ms', None)):
            with self.subTest(key=key, value=value):
                self.f = Fixture()
                self.f.packet[key] = value
                self.refused('live_development_pool_clock')
        self.f = Fixture()
        del self.f.packet['period_hours']
        self.refused('live_development_pool_clock')

    def test_the_points_must_be_the_whole_grid(self):
        self.f.points.pop()
        self.refused('live_development_pool_clock')
        self.f = Fixture()
        last = self.f.points[-1]['decision_candle_open_ms'] + 24 * HOUR
        self.f.points.append({'decision_candle_open_ms': last, 'executable_open_ms': last + HOUR,
                              'long': [], 'short': []})
        self.refused('live_development_pool_clock')
        self.f = Fixture()
        self.f.packet['rebalance_points'] = []
        self.refused('live_development_pool_clock')

    def test_each_decision_clock_is_its_grid_hour(self):
        for shift in (HOUR, -HOUR, 1, 24 * HOUR):
            with self.subTest(shift=shift):
                self.f = Fixture()
                point = self.f.points[1]
                point['decision_candle_open_ms'] += shift
                point['executable_open_ms'] += shift
                self.refused('live_development_pool_clock')

    def test_a_decision_clock_must_be_an_integer(self):
        self.f.points[0]['decision_candle_open_ms'] = float(self.f.points[0]['decision_candle_open_ms'])
        self.refused('live_development_pool_clock')

    def test_execution_opens_one_hour_after_the_decision(self):
        for delta in (0, 2 * HOUR, HOUR - 1):
            with self.subTest(delta=delta):
                self.f = Fixture()
                point = self.f.points[0]
                point['executable_open_ms'] = point['decision_candle_open_ms'] + delta
                self.refused('live_development_pool_clock')

    def test_the_final_decision_is_flat(self):
        for side in ('long', 'short'):
            with self.subTest(side=side):
                self.f = Fixture()
                self.f.points[-1][side] = [SYMBOLS[5]]
                self.refused('live_development_pool_clock')


class Targets(Base):
    def test_targets_are_disjoint_lists_inside_the_pool(self):
        cases = (('long', [SYMBOLS[0], SYMBOLS[0]]), ('long', [SYMBOLS[2]]), ('short', ['ZZUSDT']),
                 ('long', {SYMBOLS[0]: 1}), ('short', SYMBOLS[3]))
        for side, value in cases:
            with self.subTest(side=side, value=value):
                self.f = Fixture()
                self.f.points[0][side] = value
                self.refused('live_development_pool_targets')


class Coverage(Base):
    def change(self, **updates):
        self.f.coverage.update(updates)
        self.f.result['bounded_recursive'] = copy.deepcopy(self.f.coverage)

    def test_startup_candles_are_at_least_four_increasing_positive_integers(self):
        for startups in ([100, 200, 300], [100, 200, 300, 0], [0, 100, 200, 300], [-5, 100, 200, 300], [100, 300, 200, 400], [100, 100, 200, 300],
                         [100, 200, 300, 400.0], [100, 200, 300, True], '100,200,300,400'):
            with self.subTest(startups=startups):
                self.f = Fixture()
                self.change(startup_candles=startups, samples=2 * 30 * len(startups))
                self.refused('live_development_pool_coverage')

    def test_every_declared_coverage_field_is_bound(self):
        for key, value in (('status', 'FAIL'), ('scope', L._FORWARD_COVERAGE), ('qualification', 'GRANTED'),
                           ('decision_count', 3), ('decision_count', 1), ('pair_count', 29),
                           ('samples', 2 * 30 * 4 + 1), ('extra', 1)):
            with self.subTest(key=key, value=value):
                self.f = Fixture()
                self.change(**{key: value})
                self.refused('live_development_pool_coverage')

    def test_the_bounded_recursive_copy_must_equal_the_coverage(self):
        self.f.result['bounded_recursive']['samples'] += 1
        self.refused('live_development_pool_coverage')

    def test_a_pool_with_no_active_decision_is_refused(self):
        for point in self.f.points:
            point['long'] = point['short'] = []
        self.change(decision_count=0, samples=0)
        self.f.result['decision_coverage']['stages'] = []
        for tag in self.tags():
            del self.f.diagnostics['recursive'][tag]
        self.refused('live_development_pool_coverage')


class Stages(Base):
    def test_stage_tags_follow_the_active_decisions_in_order(self):
        stages = self.f.result['decision_coverage']['stages']
        stages.reverse()
        self.refused('live_development_pool_stage_set')
        self.f = Fixture()
        self.f.result['decision_coverage']['stages'].pop()
        self.refused('live_development_pool_stage_set')

    def test_recursive_originals_are_exactly_the_reports_and_the_stages(self):
        self.f.diagnostics['recursive']['extra'] = {}
        self.refused('live_development_pool_stage_set')
        self.f = Fixture()
        del self.f.diagnostics['recursive'][self.tags()[0]]
        self.refused('live_development_pool_stage_set')

    def test_reports_are_exactly_lookahead_and_recursive(self):
        self.f.result['reports']['extra'] = {'analysis_status': 'PASS'}
        self.refused('live_development_pool_stage_set')
        self.f = Fixture()
        del self.f.result['reports']['lookahead']
        self.refused('live_development_pool_stage_set')


class Lookahead(Base):
    def test_the_lookahead_csv_must_be_the_passed_original(self):
        artifact = self.f.result['reports']['lookahead']['analysis_artifacts'][0]
        for key, value in (('bytes', artifact['bytes'] + 1), ('sha256', HEX)):
            with self.subTest(key=key):
                self.f = Fixture()
                self.f.result['reports']['lookahead']['analysis_artifacts'][0][key] = value
                self.refused('live_development_pool_lookahead_original')
        self.f = Fixture()
        self.f.result['reports']['lookahead']['analysis_status'] = 'UNKNOWN'
        self.refused('live_development_pool_lookahead_original')
        self.f = Fixture()
        self.f.diagnostics['lookahead']['csv'] = CSV + 'S,True\n'
        self.refused('live_development_pool_lookahead_original')

    def test_exactly_one_lookahead_artifact(self):
        artifacts = self.f.result['reports']['lookahead']['analysis_artifacts']
        artifacts.append(dict(artifacts[0]))
        self.refused('live_development_pool_original')

    def test_the_recursive_report_must_pass_or_be_unknown(self):
        for status in ('FAIL', None, 'pass'):
            with self.subTest(status=status):
                self.f = Fixture()
                self.f.result['reports']['recursive']['analysis_status'] = status
                self.refused('live_development_pool_recursive_status')


if __name__ == '__main__':
    unittest.main()
