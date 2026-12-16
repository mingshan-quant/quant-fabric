"""Signed return contract: how the pinned strategy source is read for its frozen rule binding and its eight strategy
settings by parsing alone.  Every source here is a string; nothing is imported, executed or written."""
import textwrap
from unittest import mock
import unittest

from executor import live_first_entry_v1 as L
from producer.contract_v1 import ContractError

FROZEN = {'rule': 'momentum', 'window': [24, 48], 'nested': {'side': 'long', 'weight': 0.5}}
SETTINGS = {'signal_kind': 'return', 'timeframe': '1h', 'lookback_hours': 24, 'hold_hours': 6, 'threshold': 0.015,
            'stoploss': -0.1, 'can_short': True, 'startup_candle_count': 48}


def source(*, module='', header='', body='', frozen=None, settings=None, name='SignedReturn', drop=(), extra=''):
    frozen = FROZEN if frozen is None else frozen
    settings = dict(SETTINGS if settings is None else settings)
    lines = [f'    {key} = {value!r}' for key, value in settings.items() if key not in drop]
    text = (f'{header}\nFROZEN_RULE_BINDING = {frozen!r}\n{module}\n'
            f'class {name}(IStrategy):\n' + '\n'.join(lines) + '\n' + textwrap.indent(textwrap.dedent(body), '    ')
            + '\n' + extra)
    return text


def read(text, strategy_class='SignedReturn'):
    return L.signed_return_contract(text, strategy_class)


class Accepted(unittest.TestCase):
    def test_the_frozen_binding_and_the_eight_settings_are_returned(self):
        frozen, settings = read(source())
        self.assertEqual(frozen, FROZEN)
        self.assertEqual(settings, SETTINGS)
        self.assertEqual(type(settings['can_short']), bool)
        self.assertEqual(type(settings['lookback_hours']), int)

    def test_the_source_is_never_executed(self):
        header = 'import module_that_does_not_exist\nraise SystemExit("must not run")\n'
        body = 'def populate_indicators(self, frame, metadata):\n    raise SystemExit("must not run")\n'
        self.assertEqual(read(source(header=header, body=body))[1], SETTINGS)

    def test_other_assignments_and_members_are_ignored(self):
        body = '''
            minimal_roi = {"0": 1}
            a, b = 1, 2
            self_value = len("x")
            def helper(self):
                timeframe = "5m"
                return timeframe
            if True:
                hold_hours = 99
            class Inner:
                stoploss = -0.9
        '''
        module = 'OTHER = open\ntimeframe = "1d"\nclass Other:\n    stoploss = -0.5\n'
        self.assertEqual(read(source(body=body, module=module)), (FROZEN, SETTINGS))

    def test_only_the_named_class_is_read(self):
        extra = 'class SecondStrategy(IStrategy):\n' + '\n'.join(
            f'    {key} = {value!r}' for key, value in dict(SETTINGS, timeframe='4h').items()) + '\n'
        text = source(extra=extra)
        self.assertEqual(read(text)[1]['timeframe'], '1h')
        self.assertEqual(read(text, 'SecondStrategy')[1]['timeframe'], '4h')

    def test_literal_values_keep_their_shape(self):
        frozen = {'tuple': (1, 2), 'set': {3}, 'none': None, 'negative': -2, 'bytes': b'x'}
        frozen_read, settings = read(source(frozen=frozen, settings=dict(SETTINGS, threshold=1e-3)))
        self.assertEqual(frozen_read, frozen)
        self.assertEqual(settings['threshold'], 0.001)

    def test_bytes_source_is_parsed_the_same_way(self):
        self.assertEqual(read(source().encode()), (FROZEN, SETTINGS))


class Refused(unittest.TestCase):
    def refused(self, text, strategy_class='SignedReturn', cause=None):
        with self.assertRaises(ContractError) as caught:
            read(text, strategy_class)
        self.assertEqual(str(caught.exception), 'native_rule_probe_strategy_mismatch')
        if cause is not None:
            self.assertIsInstance(caught.exception.__cause__, cause)
        return caught.exception

    def test_the_class_must_exist_exactly_once_at_module_level(self):
        self.refused(source(), 'MissingStrategy', ValueError)
        for other in ('signedreturn', 'SIGNEDRETURN', 'Signedreturn', 'SignedReturn ', ' SignedReturn'):
            with self.subTest(strategy_class=other):
                self.refused(source(), other, ValueError)
        for other in ('signedreturn', 'SIGNEDRETURN'):
            with self.subTest(defined=other):
                self.refused(source(name=other), cause=ValueError)
        twice = source(extra='class SignedReturn(IStrategy):\n' + '\n'.join(
            f'    {key} = {value!r}' for key, value in SETTINGS.items()) + '\n')
        self.refused(twice, cause=ValueError)
        # The frozen binding stays at module level; only the class is moved into a function.
        text = source()
        head, cls = text.split('class SignedReturn(IStrategy):\n')
        nested = head + 'def factory():\n' + textwrap.indent('class SignedReturn(IStrategy):\n' + cls, '    ')
        self.refused(nested, cause=ValueError)

    def test_each_setting_must_be_declared(self):
        for key in SETTINGS:
            with self.subTest(key):
                self.refused(source(drop=(key,)), cause=ValueError)

    def test_a_setting_may_not_be_declared_twice(self):
        for key, value in SETTINGS.items():
            with self.subTest(key):
                self.refused(source(body=f'{key} = {value!r}'), cause=ValueError)

    def test_the_frozen_binding_must_be_declared_once_at_module_level(self):
        text = source()
        self.refused(text.replace('FROZEN_RULE_BINDING =', 'OTHER_BINDING ='), cause=ValueError)
        self.refused(text + f'\nFROZEN_RULE_BINDING = {FROZEN!r}\n', cause=ValueError)
        self.refused(text.replace('FROZEN_RULE_BINDING =', 'OTHER_BINDING =')
                     .replace('class SignedReturn(IStrategy):\n',
                              f'class SignedReturn(IStrategy):\n    FROZEN_RULE_BINDING = {FROZEN!r}\n'),
                     cause=ValueError)

    def test_a_declaration_must_be_a_plain_single_name_assignment(self):
        cases = {
            'annotated': ('    timeframe = ', '    timeframe: str = '),
            'chained': ('    timeframe = ', '    alias = timeframe = '),
            'chained first': ('    timeframe = ', '    timeframe = alias = '),
            'tuple target': ("    timeframe = '1h'", "    timeframe, alias = '1h', '1h'"),
            'augmented': ("    timeframe = '1h'", "    timeframe += '1h'"),
            'frozen chained': ('FROZEN_RULE_BINDING = ', 'ALIAS = FROZEN_RULE_BINDING = '),
            'frozen chained first': ('FROZEN_RULE_BINDING = ', 'FROZEN_RULE_BINDING = ALIAS = '),
        }
        for name, (old, new) in cases.items():
            with self.subTest(name):
                text = source()
                self.assertEqual(text.count(old), 1)
                self.refused(text.replace(old, new), cause=ValueError)

    def test_a_declaration_must_be_a_literal(self):
        for key, expression in (('timeframe', 'str("1h")'), ('hold_hours', 'HOURS'), ('threshold', '0.01 * 2'),
                                ('can_short', 'not False'), ('stoploss', '-abs(0.1)')):
            with self.subTest(key=key):
                text = source(drop=(key,), body=f'{key} = {expression}')
                self.refused(text, cause=ValueError)
        self.refused(source().replace(f'FROZEN_RULE_BINDING = {FROZEN!r}', 'FROZEN_RULE_BINDING = dict(a=1)'),
                     cause=ValueError)

    def test_unparsable_or_missing_source_is_refused(self):
        self.refused(source() + '\nclass Broken(:\n', cause=SyntaxError)
        self.refused(None, cause=TypeError)
        self.refused('', cause=ValueError)

    def test_a_source_too_complex_to_parse_is_not_reported_as_a_mismatch(self):
        with self.assertRaises((MemoryError, RecursionError)):
            read(source(module='DEEP = ' + '-' * 100000 + '1'))
        for kind in (MemoryError, RecursionError):
            with self.subTest(kind=kind):
                error = kind('stand_in_parser_limit')

                def parse(*args, **kwargs):
                    raise error
                with mock.patch.object(L.ast, 'parse', parse):
                    with self.assertRaises(kind) as caught:
                        read(source())
                self.assertIs(caught.exception, error)

    def test_each_reader_error_from_the_parser_is_a_mismatch(self):
        for kind in (KeyError, TypeError, ValueError, SyntaxError):
            with self.subTest(kind=kind):
                error = kind('stand_in_parser_error')

                def parse(*args, **kwargs):
                    raise error
                with mock.patch.object(L.ast, 'parse', parse):
                    self.assertIs(self.refused(source()).__cause__, error)


if __name__ == '__main__':
    unittest.main()
