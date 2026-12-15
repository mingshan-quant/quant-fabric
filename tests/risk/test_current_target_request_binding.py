"""Binding tests for LiveAccountRoot._current_target_request.

A pending request names the published target order only when every field
matches the protected entry gate and the clock is inside both the order's
and the gate's window. Each mismatch alone must yield None.
"""
import copy
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import stamp  # noqa: E402

NOW = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
PAIR = 'BTC/USDT:USDT'


def at(seconds):
    return stamp(NOW + timedelta(seconds=seconds))


class CurrentTargetRequest(unittest.TestCase):
    def setUp(self):
        self.order = {'action': 'OPEN', 'client_order_id': 'c1', 'pair': PAIR, 'run_id': 'r',
                      'writer_package_sha256': 'pk', 'revision_sha256': 'rev',
                      'signal_at': at(-10), 'valid_until': at(10)}
        self.entry = {'position_plan': {'p': 1}, 'order_plan': {'o': 1}, 'commission_quote': {'q': 1}}
        self.control = {'live_target_order': copy.deepcopy(self.order), 'live_target_entry': copy.deepcopy(self.entry),
                        'live_rule_execution': 'SIGNED_NET_TARGET_V1', 'new_entries_allowed': True,
                        'live_rule_revision_sha256': 'rev', 'observed_at': at(-5), 'valid_until': at(5)}
        self.intent = dict(copy.deepcopy(self.entry), client_order_id='c1', pair=PAIR)
        self.intent['position_plan']['live_target_order'] = self.order
        self.entry['position_plan'] = self.intent['position_plan']
        self.control['live_target_entry'] = copy.deepcopy(self.entry)
        self.root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        self.root.base = Path('/nonexistent')
        self.root.owner = 0
        self.root.record = {'pairs': [PAIR], 'run_id': 'r', 'package_sha256': 'pk'}
        self.now = NOW
        self.root.clock = lambda: self.now
        self.reads = []

    def sync(self):
        self.control['live_target_order'] = copy.deepcopy(self.order)
        self.control['live_target_entry']['position_plan'] = copy.deepcopy(self.intent['position_plan'])

    def current(self):
        def read_fixed(path, owner, limit):
            self.reads.append((Path(path).name, limit))
            if isinstance(self.control, Exception):
                raise self.control
            return self.control
        with patch.object(L, 'read_fixed', read_fixed):
            return self.root._current_target_request({'intent': self.intent})

    def test_matching_request_returns_order(self):
        self.assertEqual(self.current(), self.order)
        self.assertEqual(self.reads, [('entry_gate.json', 50_000)])
        self.order['action'] = 'ADD'
        self.sync()
        self.assertEqual(self.current(), self.order)

    def test_each_mismatch_alone_returns_none(self):
        cases = {
            'action': lambda: (self.order.update(action='CLOSE'), self.sync()),
            'published order': lambda: self.control['live_target_order'].update(run_id='r2'),
            'client id': lambda: self.intent.update(client_order_id='c2'),
            'intent pair': lambda: self.intent.update(pair='ETH/USDT:USDT'),
            'record pairs': lambda: self.root.record.update(pairs=['ETH/USDT:USDT']),
            'run': lambda: self.root.record.update(run_id='r2'),
            'package': lambda: self.root.record.update(package_sha256='pk2'),
            'execution': lambda: self.control.update(live_rule_execution='LEGACY'),
            'entries closed': lambda: self.control.update(new_entries_allowed=False),
            'entries truthy': lambda: self.control.update(new_entries_allowed=1),
            'position plan': lambda: self.control['live_target_entry'].update(position_plan={'p': 2}),
            'order plan': lambda: self.control['live_target_entry'].update(order_plan={'o': 2}),
            'commission quote': lambda: self.control['live_target_entry'].update(commission_quote=None),
            'revision': lambda: self.control.update(live_rule_revision_sha256='rev2'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                change()
                self.assertIsNone(self.current())

    def test_window_is_the_intersection_of_order_and_gate(self):
        cases = {'before order signal': (at(1), at(-5), at(10), at(5), False),
                 'before gate observation': (at(-10), at(1), at(10), at(5), False),
                 'at later start': (at(-10), at(0), at(10), at(5), True),
                 'order expires first': (at(-10), at(-5), at(0), at(5), False),
                 'gate expires first': (at(-10), at(-5), at(10), at(0), False),
                 'just before earlier end': (at(-10), at(-5), stamp(NOW + timedelta(milliseconds=1)), at(5), True)}
        for name, (signal, observed, order_until, gate_until, ok) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.order.update(signal_at=signal, valid_until=order_until)
                self.sync()
                self.control.update(observed_at=observed, valid_until=gate_until)
                self.assertEqual(self.current(), self.order if ok else None)

    def test_missing_entry_and_read_errors_return_none(self):
        self.control.pop('live_target_entry')
        self.assertIsNone(self.current())
        for error in (OSError('x'), ValueError('x')):
            with self.subTest(type(error).__name__):
                self.setUp()
                self.control = error
                self.assertIsNone(self.current())
        self.setUp()
        del self.intent['position_plan']['live_target_order']
        self.assertIsNone(self.current())


if __name__ == '__main__':
    unittest.main()
