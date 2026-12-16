"""Development pool stage original: how one analysis stage's raw receipt and output streams are tied to the pinned
receipt digest, the recorded core result, the fine analysis attempt, the frozen pool input, the strategy source and
the request window, and, for a forward pool, to the adapter contract and the command line.  Everything is built in
memory; no engine, process, file, account, venue or order is touched."""
import collections
import copy
import hashlib
import json
import unittest

from executor import live_first_entry_v1 as L
from producer.contract_v1 import ContractError

ATTEMPT = 'a' * 64
CANDIDATE = 'b' * 64
STRATEGY = 'c' * 64
WINDOW = '1699996400-1700600000'
CLOCK = 1700006400000
GENERIC = 'generic_recursive_%d' % CLOCK
GENERIC_INTERVAL = '1699920000-1700010000'


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def binding_sha(invocation):
    return digest(json.dumps(invocation, sort_keys=True, separators=(',', ':')))


class Fixture:
    """A stage that passes; each test breaks one part of it."""

    def __init__(self, tag='lookahead', forward=False):
        self.tag = tag
        self.forward = forward
        self.result = {'attempt_id': ATTEMPT, 'candidate_hash': CANDIDATE, 'analysis_plan_id': 'p' * 64,
                       'analysis_request_id': 'r' * 64}
        self.freeze = {'pool_input_version': 'pool-input-7', 'pool_packet_sha256': 'q' * 64}
        self.stdout = 'stage output line\nsecond line\n'
        self.stderr = 'stage error line\n'
        mode = 'lookahead-analysis' if tag == 'lookahead' else 'recursive-analysis'
        clock = CLOCK if tag == GENERIC else None
        interval = GENERIC_INTERVAL if tag == GENERIC else WINDOW
        self.mode, self.interval, self.clock = mode, interval, clock
        self.plan = {'packet_sha256': 'd' * 64, 'startup_proposal': {'effective': [30, 60, 90, 120],
                                                                       'strategy_startup': 30},
                     'strategy_class': 'PoolStrategy', 'finite_source_sha256': 'e' * 64,
                     'terminal_target_sha256': 'f' * 64}
        # Keys are inserted out of order so only a sorted digest matches.
        binding = {'window_unused': 1, 'stage_tag': tag, 'strategy_sha256': STRATEGY, 'input_version': 'pool-input-7',
                   'fine_analysis_execution': True, 'candidate_hash': CANDIDATE, 'attempt_id': ATTEMPT,
                   'generic_original_request_window': WINDOW}
        if forward:
            adapter = {'timerange': interval, 'mode': mode, 'packet_sha256': 'd' * 64, 'attempt_id': ATTEMPT,
                       'candidate_hash': CANDIDATE, 'strategy_sha256': STRATEGY,
                       'v4_startup': copy.deepcopy(self.plan['startup_proposal']),
                       'forward': {'strategy_class': 'PoolStrategy', 'analysis_plan_id': 'p' * 64,
                                   'finite_source_sha256': 'e' * 64, 'terminal_target_sha256': 'f' * 64}}
            if clock is not None:
                adapter['clock_ms'] = clock
            binding['generic_analysis_adapter'] = {'contract': adapter}
        self.invocation = {'input_binding': binding,
                           'argv': ['-m', 'freqtrade', mode, '--config', 'pool.json', '--strategy', 'PoolStrategy',
                                    '--timerange', interval]}
        self.core = {'tag': tag, 'exit_code': 0, 'timed_out': False, 'resource_stop': None, 'attempt_id': ATTEMPT,
                     'stdout_sha256': digest(self.stdout), 'stderr_sha256': digest(self.stderr)}
        self.receipt = {'status': 'EXITED', 'invocation': self.invocation, 'result': self.core}
        self.row = {'tag': tag, 'stdout_sha256': digest(self.stdout), 'stderr_sha256': digest(self.stderr)}
        self.repin = True
        self.text = None
        self.original = None

    @property
    def binding(self):
        return self.invocation['input_binding']

    @property
    def adapter(self):
        return self.binding['generic_analysis_adapter']['contract']

    def call(self, *, tag=None, window=WINDOW, strategy=STRATEGY, plan=True):
        if self.repin:
            sha = binding_sha(self.invocation)
            self.receipt.setdefault('binding', sha)
            self.core.setdefault('invocation_binding', sha)
            self.row.setdefault('core_result', copy.deepcopy(self.core))
        text = json.dumps(self.receipt) if self.text is None else self.text
        self.row.setdefault('core_receipt_sha256', digest(text) if isinstance(text, str) else 'x' * 64)
        original = self.original or {'receipt': text, 'stdout': self.stdout, 'stderr': self.stderr}
        return L._pool_stage_original(self.row, original, tag=self.tag if tag is None else tag, result=self.result,
                                      freeze=self.freeze, strategy_sha256=strategy, window=window,
                                      forward_plan=self.plan if (self.forward and plan) else None)


TAGS = ('lookahead', 'recursive', GENERIC)


class Passing(unittest.TestCase):
    def test_each_stage_returns_its_own_stdout(self):
        for tag in TAGS:
            for forward in (False, True):
                with self.subTest(tag=tag, forward=forward):
                    fx = Fixture(tag, forward)
                    fx.call()
                    original = {'receipt': json.dumps(fx.receipt), 'stdout': fx.stdout, 'stderr': fx.stderr}
                    fx.original = original
                    self.assertIs(fx.call(), original['stdout'])

    def test_a_stage_without_a_forward_plan_needs_no_adapter(self):
        fx = Fixture('recursive')
        self.assertNotIn('generic_analysis_adapter', fx.binding)
        self.assertEqual(fx.call(), fx.stdout)

    def test_a_forward_binding_is_not_read_without_a_plan(self):
        fx = Fixture('lookahead', forward=True)
        fx.adapter['mode'] = 'wrong'
        self.assertEqual(fx.call(plan=False), fx.stdout)

    def test_a_fractional_number_in_the_receipt_is_kept(self):
        fx = Fixture()
        fx.receipt['measured_seconds'] = 1.25
        self.assertEqual(fx.call(), fx.stdout)


class Identity(unittest.TestCase):
    def refused(self, fx, reason='live_development_pool_stage_identity', **kw):
        with self.assertRaises(ContractError) as caught:
            fx.call(**kw)
        self.assertEqual(str(caught.exception), reason)

    def test_the_row_and_the_original_shape_are_checked_before_the_receipt(self):
        cases = {
            'row tag': lambda fx: fx.row.update(tag='recursive'),
            'list original': lambda fx: setattr(fx, 'original', [1, 2, 3]),
            'extra stream': lambda fx: setattr(fx, 'original', {'receipt': 'x', 'stdout': '', 'stderr': '',
                                                               'log': ''}),
            'missing stream': lambda fx: setattr(fx, 'original', {'receipt': 'x', 'stdout': ''}),
        }
        for name, change in cases.items():
            with self.subTest(name):
                fx = Fixture()
                fx.row['core_receipt_sha256'] = 'x' * 64  # a receipt check would refuse with another reason
                change(fx)
                self.refused(fx)

    def test_the_original_must_be_a_plain_mapping(self):
        for name, make in {'list of the names': lambda text: ['receipt', 'stdout', 'stderr'],
                           'ordered mapping': lambda text: collections.OrderedDict(receipt=text, stdout='', stderr='')
                           }.items():
            with self.subTest(name):
                fx = Fixture()
                fx.call()
                fx.original = make(json.dumps(fx.receipt))
                self.refused(fx)

    def test_an_overflowing_number_in_the_invocation_is_not_hashed(self):
        fx = Fixture()
        sha = binding_sha({**fx.invocation, 'input_binding': {**fx.binding, 'window_unused': float('inf')}})
        fx.receipt['binding'] = sha
        fx.core['invocation_binding'] = sha
        fx.text = json.dumps(fx.receipt).replace('"window_unused": 1,', '"window_unused": 1e999,')
        self.assertIn('1e999', fx.text)
        with self.assertRaises((ContractError, ValueError)):
            fx.call()

    def test_the_tag_argument_must_match_the_row(self):
        self.refused(Fixture(), tag='recursive')

    def test_the_receipt_must_have_the_pinned_digest(self):
        fx = Fixture()
        fx.row['core_receipt_sha256'] = digest(json.dumps(fx.receipt) + ' ')
        self.refused(fx, 'live_development_pool_original_sha256')
        fx = Fixture()
        fx.text = json.dumps(fx.receipt).encode()
        self.refused(fx, 'live_development_pool_original_sha256')

    def test_a_receipt_changed_only_by_surrounding_whitespace_is_refused(self):
        for tag in TAGS:
            for forward in (False, True):
                for change in (' ', '\n', '\t', '\r\n', '  \n'):
                    for where in ('after', 'before'):
                        with self.subTest(tag=tag, forward=forward, change=change, where=where):
                            fx = Fixture(tag, forward)
                            fx.call()  # pins the binding and the digest of the exact serialized receipt
                            pinned = fx.row['core_receipt_sha256']
                            exact = json.dumps(fx.receipt)
                            self.assertEqual(pinned, digest(exact))
                            fx.text = exact + change if where == 'after' else change + exact
                            self.refused(fx, 'live_development_pool_original_sha256')
                            self.assertEqual(fx.row['core_receipt_sha256'], pinned)
                            fx.text = exact
                            self.assertEqual(fx.call(), fx.stdout)

    def test_the_receipt_refuses_duplicate_keys_and_bare_constants(self):
        fx = Fixture()
        fx.text = '{"status":"EXITED","status":"EXITED"}'
        self.refused(fx, 'live_development_pool_duplicate_key')
        fx = Fixture()
        fx.text = '{"status":NaN}'
        self.refused(fx, 'live_development_pool_number')

    def test_the_receipt_must_have_exited(self):
        for status in ('KILLED', 'exited', None):
            with self.subTest(status):
                fx = Fixture()
                fx.receipt['status'] = status
                self.refused(fx)

    def test_the_receipt_binding_is_the_sorted_compact_invocation_digest(self):
        fx = Fixture()
        fx.call()
        self.assertEqual(fx.receipt['binding'], binding_sha(fx.invocation))
        for name, value in {'unsorted': digest(json.dumps(fx.invocation, separators=(',', ':'))),
                            'spaced': digest(json.dumps(fx.invocation, sort_keys=True)),
                            'stale': binding_sha({**fx.invocation, 'argv': []})}.items():
            with self.subTest(name):
                stale = Fixture()
                stale.receipt['binding'] = value
                stale.core['invocation_binding'] = value
                self.refused(stale)

    def test_the_core_must_name_the_same_binding(self):
        fx = Fixture()
        fx.core['invocation_binding'] = 'z' * 64
        self.refused(fx)

    def test_the_core_must_equal_the_recorded_core(self):
        fx = Fixture()
        fx.call()
        fx = Fixture()
        fx.row['core_result'] = {**copy.deepcopy(fx.core), 'invocation_binding': binding_sha(fx.invocation),
                                 'note': 'changed'}
        self.refused(fx)
        fx = Fixture()
        recorded = {**copy.deepcopy(fx.core), 'invocation_binding': binding_sha(fx.invocation)}
        del recorded['resource_stop']
        fx.row['core_result'] = recorded
        self.refused(fx)

    def test_the_core_tag_and_exit(self):
        cases = {
            'tag': ('tag', 'recursive'), 'exit one': ('exit_code', 1), 'exit false': ('exit_code', False),
            'exit float': ('exit_code', 0.0), 'exit text': ('exit_code', '0'), 'timed out zero': ('timed_out', 0),
            'timed out none': ('timed_out', None), 'timed out true': ('timed_out', True),
            'resource stop false': ('resource_stop', False), 'resource stop text': ('resource_stop', ''),
            'resource stop set': ('resource_stop', 'MEMORY'),
        }
        for name, (key, value) in cases.items():
            with self.subTest(name):
                fx = Fixture()
                fx.core[key] = value
                self.refused(fx)

    def test_the_attempt_is_the_same_in_core_binding_and_result(self):
        for where in ('core', 'binding', 'result'):
            with self.subTest(where):
                fx = Fixture()
                getattr(fx, where)['attempt_id'] = 'e' * 64
                self.refused(fx)

    def test_the_binding_names_this_candidate_input_strategy_stage_and_window(self):
        cases = {
            'candidate': lambda fx: fx.binding.update(candidate_hash='e' * 64),
            'result candidate': lambda fx: fx.result.update(candidate_hash='e' * 64),
            'input version': lambda fx: fx.binding.update(input_version='pool-input-8'),
            'frozen input version': lambda fx: fx.freeze.update(pool_input_version='pool-input-8'),
            'strategy': lambda fx: fx.binding.update(strategy_sha256='e' * 64),
            'fine analysis one': lambda fx: fx.binding.update(fine_analysis_execution=1),
            'fine analysis false': lambda fx: fx.binding.update(fine_analysis_execution=False),
            'stage tag': lambda fx: fx.binding.update(stage_tag='recursive'),
            'window': lambda fx: fx.binding.update(generic_original_request_window='1-2'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                fx = Fixture()
                change(fx)
                self.refused(fx)
        self.refused(Fixture(), strategy='e' * 64)
        self.refused(Fixture(), window='1-2')

    def test_identity_is_checked_before_the_streams(self):
        fx = Fixture()
        fx.core['exit_code'] = 2
        fx.stdout = 'changed'
        self.refused(fx)


class Streams(unittest.TestCase):
    def refused(self, fx):
        with self.assertRaises(ContractError) as caught:
            fx.call()
        self.assertEqual(str(caught.exception), 'live_development_pool_stage_stdio')

    def test_each_stream_must_match_the_core_and_the_row(self):
        for stream in ('stdout', 'stderr'):
            with self.subTest(stream=stream, where='original'):
                fx = Fixture()
                fx.call()
                fx.original = {'receipt': json.dumps(fx.receipt), 'stdout': fx.stdout, 'stderr': fx.stderr,
                               stream: getattr(fx, stream) + 'x'}
                self.refused(fx)
            with self.subTest(stream=stream, where='bytes'):
                fx = Fixture()
                fx.call()
                fx.original = {'receipt': json.dumps(fx.receipt), 'stdout': fx.stdout, 'stderr': fx.stderr,
                               stream: getattr(fx, stream).encode()}
                self.refused(fx)
            with self.subTest(stream=stream, where='row'):
                fx = Fixture()
                fx.row[stream + '_sha256'] = digest('other')
                self.refused(fx)
            with self.subTest(stream=stream, where='core'):
                fx = Fixture()
                fx.core[stream + '_sha256'] = digest('other')
                self.refused(fx)
            with self.subTest(stream=stream, where='core and row'):
                fx = Fixture()
                fx.core[stream + '_sha256'] = digest('other')
                fx.row[stream + '_sha256'] = digest('other')
                self.refused(fx)

    def test_streams_are_checked_before_the_forward_binding(self):
        fx = Fixture(GENERIC, forward=True)
        fx.adapter['mode'] = 'wrong'
        fx.row['stderr_sha256'] = digest('other')
        self.refused(fx)


class Forward(unittest.TestCase):
    def refused(self, fx):
        with self.assertRaises(ContractError) as caught:
            fx.call()
        self.assertEqual(str(caught.exception), 'live_development_forward_stage_binding')

    def test_mode_and_time_range_follow_the_tag(self):
        expected = {'lookahead': ('lookahead-analysis', WINDOW, None),
                    'recursive': ('recursive-analysis', WINDOW, None),
                    GENERIC: ('recursive-analysis', GENERIC_INTERVAL, CLOCK)}
        for tag, (mode, interval, clock) in expected.items():
            with self.subTest(tag):
                fx = Fixture(tag, forward=True)
                self.assertEqual((fx.adapter['mode'], fx.adapter['timerange'], fx.adapter.get('clock_ms')),
                                 (mode, interval, clock))
                self.assertEqual(fx.call(), fx.stdout)
        others = {'lookahead': 'recursive-analysis', 'recursive': 'lookahead-analysis',
                  GENERIC: 'lookahead-analysis'}
        for tag, mode in others.items():
            with self.subTest(tag=tag, wrong_mode=mode):
                fx = Fixture(tag, forward=True)
                fx.adapter['mode'] = mode
                self.refused(fx)

    def test_a_decision_stage_covers_one_day_before_and_one_hour_after_its_clock(self):
        for interval in (WINDOW, '1699920000-1700006400', '1699920000.0-1700010000.0', '1700006400-1700010000'):
            with self.subTest(interval):
                fx = Fixture(GENERIC, forward=True)
                fx.adapter['timerange'] = interval
                self.refused(fx)

    def test_the_clock_is_named_only_for_a_decision_stage(self):
        cases = {('lookahead', CLOCK), ('recursive', CLOCK), (GENERIC, None), (GENERIC, str(CLOCK)),
                 (GENERIC, CLOCK // 1000)}
        for tag, clock in cases:
            with self.subTest(tag=tag, clock=clock):
                fx = Fixture(tag, forward=True)
                fx.adapter['clock_ms'] = clock
                self.refused(fx)
        fx = Fixture(GENERIC, forward=True)
        del fx.adapter['clock_ms']
        self.refused(fx)
        fx = Fixture('recursive', forward=True)
        fx.adapter['clock_ms'] = None
        self.assertEqual(fx.call(), fx.stdout)

    def test_the_adapter_names_this_packet_attempt_candidate_strategy_and_startup(self):
        cases = {
            'packet': lambda fx: fx.adapter.update(packet_sha256='e' * 64),
            'plan packet': lambda fx: fx.plan.update(packet_sha256='e' * 64),
            'attempt': lambda fx: fx.adapter.update(attempt_id='e' * 64),
            'candidate': lambda fx: fx.adapter.update(candidate_hash='e' * 64),
            'strategy': lambda fx: fx.adapter.update(strategy_sha256='e' * 64),
            'startup': lambda fx: fx.adapter['v4_startup'].update(strategy_startup=60),
            'plan startup': lambda fx: fx.plan.update(startup_proposal={'effective': [30], 'strategy_startup': 30}),
            'plan id': lambda fx: fx.adapter['forward'].update(analysis_plan_id='e' * 64),
            'result plan id': lambda fx: fx.result.update(analysis_plan_id='e' * 64),
            'class': lambda fx: fx.adapter['forward'].update(strategy_class='OtherStrategy'),
            'finite source': lambda fx: fx.adapter['forward'].update(finite_source_sha256='0' * 64),
            'plan finite source': lambda fx: fx.plan.update(finite_source_sha256='0' * 64),
            'terminal': lambda fx: fx.adapter['forward'].update(terminal_target_sha256='0' * 64),
            'plan terminal': lambda fx: fx.plan.update(terminal_target_sha256='0' * 64),
        }
        for tag in TAGS:
            for name, change in cases.items():
                with self.subTest(tag=tag, case=name):
                    fx = Fixture(tag, forward=True)
                    change(fx)
                    self.refused(fx)

    def test_the_command_line_runs_this_mode_strategy_and_time_range_once(self):
        def argv(fx, *items):
            fx.invocation['argv'] = list(items)

        cases = {
            'text': lambda fx: fx.invocation.update(argv=' '.join(fx.invocation['argv'])),
            'other module': lambda fx: fx.invocation['argv'].__setitem__(1, 'freqtrade_alt'),
            'no module flag': lambda fx: fx.invocation['argv'].__setitem__(0, '-c'),
            'other mode': lambda fx: fx.invocation['argv'].__setitem__(
                2, 'lookahead-analysis' if fx.mode != 'lookahead-analysis' else 'recursive-analysis'),
            'strategy twice': lambda fx: fx.invocation['argv'].extend(['--strategy', 'PoolStrategy']),
            'time range twice': lambda fx: fx.invocation['argv'].extend(['--timerange', fx.interval]),
            'no strategy': lambda fx: argv(fx, '-m', 'freqtrade', fx.mode, '--timerange', fx.interval),
            'no time range': lambda fx: argv(fx, '-m', 'freqtrade', fx.mode, '--strategy', 'PoolStrategy'),
            'other strategy': lambda fx: argv(fx, '-m', 'freqtrade', fx.mode, '--strategy', 'OtherStrategy',
                                              '--timerange', fx.interval),
            'other time range': lambda fx: argv(fx, '-m', 'freqtrade', fx.mode, '--strategy', 'PoolStrategy',
                                                '--timerange', '1-2'),
            'time range value elsewhere': lambda fx: argv(fx, '-m', 'freqtrade', fx.mode, '--strategy',
                                                          'PoolStrategy', '--timerange', '1-2', '--note', fx.interval),
            'strategy value shifted': lambda fx: argv(fx, '-m', 'freqtrade', fx.mode, 'PoolStrategy', '--strategy',
                                                      '--timerange', fx.interval),
        }
        for tag in TAGS:
            for name, change in cases.items():
                with self.subTest(tag=tag, case=name):
                    fx = Fixture(tag, forward=True)
                    change(fx)
                    self.refused(fx)

    def test_strategy_and_time_range_may_come_in_any_order(self):
        fx = Fixture(GENERIC, forward=True)
        fx.invocation['argv'] = ['-m', 'freqtrade', 'recursive-analysis', '--timerange', GENERIC_INTERVAL,
                                 '--strategy', 'PoolStrategy', '--userdir', 'u']
        self.assertEqual(fx.call(), fx.stdout)


if __name__ == '__main__':
    unittest.main()
