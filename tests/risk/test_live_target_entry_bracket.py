"""The leverage-bracket read captured for an unregistered net-target entry.

LiveAccountRoot._target_entry_bracket reads one symbol's bracket and returns
(client order id, bracket, the reader's last source), or None when there is no
order or the read fails.  No existing test calls it directly.
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

from executor.live_account_v1 import LiveAccountRoot  # noqa: E402

ORDER = {'pair': 'ETH/USDT:USDT', 'client_order_id': 'qf-open'}
ROW = {'symbol': 'ETHUSDT', 'brackets': [{'bracket': 1, 'initialLeverage': 20}]}


class Reader:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls, self.sources = result, error, [], []

    def read(self, endpoint, params, *, timeout):
        self.calls.append((endpoint, params, timeout))
        self.sources.append({'endpoint': endpoint, 'n': len(self.sources)})
        if self.error is not None:
            raise self.error
        return self.result


def bracket(reader, order=ORDER):
    return LiveAccountRoot._target_entry_bracket(SimpleNamespace(), reader, order)


class TargetEntryBracket(unittest.TestCase):

    def test_no_order_reads_nothing(self):
        reader = Reader([ROW])
        self.assertIsNone(bracket(reader, None))
        self.assertEqual(reader.calls, [])

    def test_reads_the_order_symbol_with_a_short_timeout(self):
        reader = Reader([ROW])
        bracket(reader, dict(ORDER, pair='1000PEPE/USDT:USDT'))
        self.assertEqual(reader.calls, [('/fapi/v1/leverageBracket', {'symbol': '1000PEPEUSDT'}, 3)])

    def test_single_row_list_is_unwrapped_and_bound_to_the_order_and_last_source(self):
        reader = Reader([ROW])
        reader.sources.append({'endpoint': 'earlier'})
        client, value, source = bracket(reader)
        self.assertEqual((client, value), ('qf-open', ROW))
        self.assertIs(source, reader.sources[-1])
        self.assertEqual(source['endpoint'], '/fapi/v1/leverageBracket')

    def test_other_shapes_are_kept_as_read(self):
        two = [ROW, dict(ROW, symbol='BTCUSDT')]
        for name, value in {'two rows': two, 'empty list': [], 'object': ROW, 'tuple of one': (ROW,)}.items():
            with self.subTest(name):
                self.assertEqual(bracket(Reader(value))[1], value)

    def test_failed_or_malformed_read_gives_none(self):
        for name, reader, order in (
                ('socket error', Reader(error=OSError('reset')), ORDER),
                ('bad body', Reader(error=ValueError('json')), ORDER),
                ('missing field', Reader(error=KeyError('symbol')), ORDER),
                ('wrong type', Reader(error=TypeError('x')), ORDER),
                ('order without client id', Reader([ROW]), {'pair': 'ETH/USDT:USDT'}),
                ('order without pair', Reader([ROW]), {'client_order_id': 'qf-open'})):
            with self.subTest(name):
                self.assertIsNone(bracket(reader, order))

    def test_unexpected_errors_are_not_swallowed(self):
        with self.assertRaises(RuntimeError):
            bracket(Reader(error=RuntimeError('bug')))


if __name__ == '__main__':
    unittest.main()
