"""Development pool stage stdout: the startup identity lines and the one recursive trace whose per pair and startup
samples must match the rebalance point.  Stdout is built here as text; no engine, venue, account, order or credential
is touched."""
import copy
import json
import unittest

from executor import live_first_entry_v1 as L
from producer.contract_v1 import ContractError

CLOCK = 1_800_000_000_000
PAIRS = ['BTC/USDT:USDT', 'ETH/USDT:USDT']
STARTUPS = [1, 2]
RESULT = {'attempt_id': 'a' * 64, 'candidate_hash': 'c' * 64, 'analysis_plan_id': 'p' * 64}
FREEZE = {'pool_packet_sha256': 'k' * 64}
PACKET = {'coarse_original_receipt': 'r' * 64}
STRATEGY = 's' * 64
FORWARD = {'strategy_class': 'ForwardStrategy', 'finite_source_sha256': 'f' * 64, 'finite_last_execution_ms': 123,
           'terminal_target_sha256': 't' * 64, 'unused': 'left out'}
V4 = 'QF_V4_STARTUP_BINDING_V1 '
FWD = 'QF_FORWARD_STARTUP_BINDING_V1 '
TRACE = 'QF_GENERIC_RECURSIVE_V1 '


def identity(**changes):
    value = {'schema': 'qf.expression-startup-binding-research.v1', 'scope': 'ISOLATED_UNAUTHENTICATED',
             'qualification': 'NOT_GRANTED', 'attempt_id': 'a' * 64, 'candidate_hash': 'c' * 64,
             'source_sha256': 's' * 64, 'packet_sha256': 'k' * 64, 'receipt_sha256': 'r' * 64, 'startup_hours': 1}
    value.update(changes)
    return value


def forward_identity(**changes):
    value = identity(schema='qf.expression-forward-startup-binding-research.v1', analysis_plan_id='p' * 64,
                     strategy_class='ForwardStrategy', finite_source_sha256='f' * 64, finite_last_execution_ms=123,
                     terminal_target_sha256='t' * 64)
    value.update(changes)
    return value


def line(prefix, value):
    return prefix + json.dumps(value)


def startup(stdout, forward_plan=None, startups=None):
    return L._pool_startup(stdout, startups=STARTUPS if startups is None else startups, freeze=FREEZE, result=RESULT,
                           packet=PACKET, strategy_sha256=STRATEGY, forward_plan=forward_plan)


class Startup(unittest.TestCase):
    def refused(self, stdout, forward_plan=None, reason='live_development_pool_startup_identity'):
        with self.assertRaisesRegex(ContractError, '^' + reason + '$'):
            startup(stdout, forward_plan)

    def test_one_matching_identity_line_is_accepted_among_other_output(self):
        self.assertIsNone(startup('engine started\n' + line(V4, identity()) + '\nfinished\n'))

    def test_repeated_identity_lines_must_all_match(self):
        self.assertIsNone(startup(line(V4, identity()) + '\n' + line(V4, identity())))
        self.refused(line(V4, identity()) + '\n' + line(V4, identity(attempt_id='b' * 64)))
        self.refused(line(V4, identity(attempt_id='b' * 64)) + '\n' + line(V4, identity()))

    def test_output_without_an_identity_line_is_refused(self):
        for stdout in ('', 'engine started\n', ' ' + line(V4, identity()), 'x' + line(V4, identity()),
                       line(V4.strip(), identity()), line(FWD, identity())):
            with self.subTest(stdout=stdout[:40]):
                self.refused(stdout)

    def test_each_field_is_bound(self):
        for key, value in identity().items():
            with self.subTest(key=key):
                self.refused(line(V4, identity(**{key: value + 'x' if type(value) is str else 2})))
                broken = identity()
                del broken[key]
                self.refused(line(V4, broken))
        self.refused(line(V4, identity(extra=1)))

    def test_the_startup_hours_are_the_first_startup_and_an_integer(self):
        for hours in (2, True, 1.0, '1', None):
            with self.subTest(hours=hours):
                self.refused(line(V4, identity(startup_hours=hours)))
        self.assertIsNone(startup(line(V4, identity(startup_hours=7)), startups=[7, 1]))

    def test_identity_values_come_from_the_inputs(self):
        result = dict(RESULT, attempt_id='x' * 64, candidate_hash='y' * 64)
        L._pool_startup(line(V4, identity(attempt_id='x' * 64, candidate_hash='y' * 64, source_sha256='z' * 64,
                                          packet_sha256='q' * 64, receipt_sha256='w' * 64)),
                        startups=STARTUPS, freeze={'pool_packet_sha256': 'q' * 64}, result=result,
                        packet={'coarse_original_receipt': 'w' * 64}, strategy_sha256='z' * 64)

    def test_identity_lines_are_strict_json(self):
        self.refused(V4 + '{"schema": 1, "schema": 2}', reason='live_development_pool_duplicate_key')
        self.refused(V4 + '{"startup_hours": NaN}', reason='live_development_pool_number')
        with self.assertRaises(ValueError):
            startup(V4 + '{not json')

    def test_forward_stages_use_the_forward_identity_and_forbid_the_v4_line(self):
        self.assertIsNone(startup(line(FWD, forward_identity()), FORWARD))
        self.refused(line(FWD, forward_identity()) + '\n' + line(V4, identity()), FORWARD)
        self.refused(line(V4, identity()), FORWARD)
        self.refused(line(FWD, identity()), FORWARD)
        self.refused(line(FWD, forward_identity(unused='left out')), FORWARD)
        for key in ('schema', 'analysis_plan_id', 'strategy_class', 'finite_source_sha256',
                    'finite_last_execution_ms', 'terminal_target_sha256', 'attempt_id', 'startup_hours'):
            with self.subTest(key=key):
                self.refused(line(FWD, forward_identity(**{key: 9})), FORWARD)

    def test_a_v4_line_that_is_only_indented_does_not_count_against_a_forward_stage(self):
        self.assertIsNone(startup(' ' + line(V4, identity()) + '\n' + line(FWD, forward_identity()), FORWARD))


def base(pair, **changes):
    value = {'clock_ms': CLOCK, 'score': 0.5, 'eligible': 3, 'rebalance': True,
             'long': pair == PAIRS[0], 'short': pair == PAIRS[1]}
    value.update(changes)
    return value


def samples():
    return [{'pair': pair, 'startup': hours, 'base_rows': 10, 'part_rows': 5, 'base': base(pair), 'part': base(pair)}
            for pair in PAIRS for hours in STARTUPS]


def trace(rows=None, **changes):
    value = {'packet_sha256': 'k' * 64, 'clock_ms': CLOCK, 'samples': samples() if rows is None else rows}
    value.update(changes)
    return value


POINT = {'decision_candle_open_ms': CLOCK, 'long': ['BTCUSDT'], 'short': ['ETHUSDT']}


def run(trace_text, *, point=POINT, pairs=PAIRS, head=None, forward_plan=None):
    stdout = (line(V4, identity()) if head is None else head) + '\n' + trace_text + '\n'
    return L._pool_trace(stdout, point, pairs=pairs, startups=STARTUPS, freeze=FREEZE, result=RESULT, packet=PACKET,
                         strategy_sha256=STRATEGY, forward_plan=forward_plan)


class Trace(unittest.TestCase):
    def refused(self, value, reason='live_development_pool_samples', **kwargs):
        text = value if type(value) is str else line(TRACE, value)
        with self.assertRaisesRegex(ContractError, '^' + reason + '$'):
            run(text, **kwargs)

    def with_sample(self, index, **changes):
        rows = samples()
        rows[index].update(changes)
        return trace(rows)

    def with_both(self, index, **changes):
        rows = samples()
        rows[index]['base'].update(changes)
        rows[index]['part'].update(changes)
        return trace(rows)

    def test_a_complete_trace_is_accepted_in_any_sample_order(self):
        self.assertIsNone(run(line(TRACE, trace())))
        self.assertIsNone(run(line(TRACE, trace(list(reversed(samples()))))))

    def test_the_startup_identity_is_checked_first(self):
        self.refused(line(TRACE, trace()), 'live_development_pool_startup_identity', head='no identity')
        self.refused(line(TRACE, trace(packet_sha256='x')), 'live_development_pool_startup_identity', head='')
        self.assertIsNone(run(line(TRACE, trace()), head=line(FWD, forward_identity()), forward_plan=FORWARD))
        self.refused(line(TRACE, trace()), 'live_development_pool_startup_identity', forward_plan=FORWARD)

    def test_exactly_one_trace_line(self):
        self.refused('', 'live_development_pool_trace')
        self.refused(' ' + line(TRACE, trace()), 'live_development_pool_trace')
        self.refused(line(TRACE, trace()) + '\n' + line(TRACE, trace()), 'live_development_pool_trace')

    def test_the_trace_names_the_frozen_packet_and_the_point_clock(self):
        self.refused(trace(packet_sha256='x' * 64), 'live_development_pool_trace')
        self.refused(trace(clock_ms=CLOCK + 1), 'live_development_pool_trace')
        self.refused(line(TRACE, trace()), 'live_development_pool_trace',
                     point=dict(POINT, decision_candle_open_ms=CLOCK - 1))
        with self.assertRaises(KeyError):
            run(line(TRACE, {'clock_ms': CLOCK, 'samples': samples()}))

    def test_every_pair_and_startup_appears_once(self):
        rows = samples()
        self.refused(trace(rows[:-1]))
        self.refused(trace(rows + [copy.deepcopy(rows[0])]))
        self.refused(trace(rows[:-1] + [copy.deepcopy(rows[0])]))
        self.refused(trace({str(index): row for index, row in enumerate(rows)}))
        self.refused(trace('four'))
        self.refused(self.with_sample(0, pair='SOL/USDT:USDT'))
        self.refused(self.with_sample(0, startup=3))

    def test_the_startup_is_an_integer(self):
        self.refused(self.with_sample(0, startup=True))
        self.refused(self.with_sample(0, startup=1.0))

    def test_row_counts_are_positive_integers(self):
        for key in ('base_rows', 'part_rows'):
            for value in (0, -1, True, 1.0, '1'):
                with self.subTest(key=key, value=value):
                    self.refused(self.with_sample(2, **{key: value}))
            with self.subTest(key=key, value=1):
                self.assertIsNone(run(line(TRACE, self.with_sample(2, **{key: 1}))))

    def test_base_and_part_agree_in_value_type_and_sign(self):
        rows = samples()
        rows[1]['part']['eligible'] = 4
        self.refused(trace(rows))
        rows = samples()
        rows[1]['part']['eligible'] = 3.0
        self.refused(trace(rows))
        rows = samples()
        rows[1]['base']['score'] = rows[1]['part']['score'] = 0.0
        self.assertIsNone(run(line(TRACE, trace(rows))))
        rows[1]['part']['score'] = -0.0
        self.refused(trace(rows))
        rows = samples()
        rows[1]['base']['score'], rows[1]['part']['score'] = 1, 1.0
        self.refused(trace(rows))

    def test_the_sample_has_exactly_the_listed_fields(self):
        self.refused(self.with_both(0, extra=1))
        rows = samples()
        for sample in (rows[0]['base'], rows[0]['part']):
            del sample['eligible']
        self.refused(trace(rows))

    def test_each_sample_is_at_the_point_clock(self):
        self.refused(self.with_both(0, clock_ms=CLOCK + 1))
        self.refused(self.with_both(0, clock_ms=float(CLOCK)))

    def test_eligible_is_a_positive_integer(self):
        for value in (0, -2, True, 3.0):
            with self.subTest(value=value):
                self.refused(self.with_both(0, eligible=value))
        self.assertIsNone(run(line(TRACE, self.with_both(0, eligible=1))))

    def test_the_score_is_a_finite_number(self):
        self.assertIsNone(run(line(TRACE, self.with_both(0, score=-3))))
        for value in ('0.5', True, None):
            with self.subTest(value=value):
                self.refused(self.with_both(0, score=value))
        text = line(TRACE, self.with_both(0, score=0.25)).replace('0.25', '1e400')
        self.refused(text)
        self.refused(line(TRACE, self.with_both(0, score=0.25)).replace('0.25', 'NaN'),
                     'live_development_pool_number')

    def test_rebalance_is_true_and_sides_are_booleans(self):
        for value in (False, 1, None):
            with self.subTest(rebalance=value):
                self.refused(self.with_both(0, rebalance=value))
        for key in ('long', 'short'):
            with self.subTest(key=key):
                self.refused(self.with_both(1, **{key: 0}))

    def test_sides_must_match_the_point_targets_for_the_pair_symbol(self):
        self.refused(self.with_both(0, long=False), 'live_development_pool_targets')
        self.refused(self.with_both(0, short=True), 'live_development_pool_targets')
        self.refused(self.with_both(3, short=False), 'live_development_pool_targets')
        self.refused(line(TRACE, trace()), 'live_development_pool_targets', point=dict(POINT, long=['BTC']))
        self.refused(line(TRACE, trace()), 'live_development_pool_targets',
                     point=dict(POINT, long=['BTCUSDT', 'ETHUSDT']))
        pairs = ['BTC/USDC:USDC', 'ETH/USDT:USDT']
        rows = samples()
        for row in rows[:2]:
            row['pair'] = pairs[0]
        self.assertIsNone(run(line(TRACE, trace(rows)), pairs=pairs))

    def test_a_pair_in_neither_list_has_no_side(self):
        point = dict(POINT, short=[])
        rows = samples()
        for row in rows[2:]:
            row['base']['short'] = row['part']['short'] = False
        self.assertIsNone(run(line(TRACE, trace(rows)), point=point))


if __name__ == '__main__':
    unittest.main()
