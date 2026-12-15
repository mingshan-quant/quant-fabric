"""Binding tests for live_account_v1.paper_incumbent_commission_provider.

The paper carrier loads only the exact pinned historical venue reader, only
for the same producer and account as the primary policy, only with a
different reader commit and a subset of its pairs, only when the module has
the reader interface, and only while the frozen descriptor is still current.
"""
import copy
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.live_venue_v1 import ReadError  # noqa: E402

PAIRS = ['ETH/USDT:USDT', 'BTC/USDT:USDT']


def policy(commit, pairs=PAIRS, **over):
    return dict({'producer_id': 'p1', 'account_scope': ['LIVE', 'binance', 'acct'], 'reader_source_commit': commit,
                 'max_age_seconds': 600,
                 'coverage': {'pairs': list(pairs), 'source_refs': [{'path': 'x', 'bytes': 1, 'sha256': 'b' * 64}]}},
                **over)


VENUE = b'''
class ReadError(Exception):
    pass

class BinanceReads:
    def __init__(self, path, *, credential_identity):
        self.args = (path, credential_identity)
        self.sources = ['s']

    def commission(self, symbol):
        if symbol == 'BAD':
            raise ReadError('venue_refused')
        return {'symbol': symbol, 'args': self.args}
'''


class PaperIncumbent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.release = self.base / 'release'
        (self.release / 'executor').mkdir(parents=True)
        self.venue(VENUE)
        self.primary = policy('a' * 40)
        self.current = None

    def venue(self, raw):
        path = self.release / 'executor' / 'paper_incumbent_commission_venue.py'
        path.write_bytes(raw)
        os.chmod(path, 0o644)
        self.descriptor = {'policy': policy('c' * 40, PAIRS[:1]), 'venue_sha256': hashlib.sha256(raw).hexdigest()}

    def load(self, descriptor=None, primary=None):
        descriptor = self.descriptor if descriptor is None else descriptor
        if self.current is None:
            self.current = copy.deepcopy(descriptor) if isinstance(descriptor, dict) else descriptor
        return L.paper_incumbent_commission_provider(self.base / 'state', self.release, descriptor,
                                                     primary_policy=self.primary if primary is None else primary,
                                                     current_descriptor=lambda: self.current)

    def refused(self, reason, **kw):
        with self.assertRaises(ReadError) as caught:
            self.load(**kw)
        self.assertEqual(str(caught.exception), reason)

    def test_pinned_reader_builds_paper_provider(self):
        provider = self.load()
        self.assertEqual(provider.policy, self.descriptor['policy'])
        self.assertEqual(provider.current_name, 'COMMISSION_PAPER_INCUMBENT.json')
        reader = provider.reader_factory('/cred', credential_identity='id')
        self.assertEqual(reader.commission('ETHUSDT'), {'symbol': 'ETHUSDT', 'args': ('/cred', 'id')})
        self.assertEqual(reader.sources, ['s'])
        with self.assertRaises(ReadError) as caught:
            reader.commission('BAD')
        self.assertEqual(str(caught.exception), 'venue_refused')

    def test_descriptor_shape_and_pin(self):
        good = self.descriptor
        cases = {'not_dict': [good], 'extra': dict(good, extra=1), 'missing': {'policy': good['policy']},
                 'short_pin': dict(good, venue_sha256='a' * 63), 'upper_pin': dict(good, venue_sha256='A' * 64)}
        for name, descriptor in cases.items():
            # A malformed descriptor is refused before the venue file is read.
            with self.subTest(name=name), patch.object(L, 'read_fixed_bytes', wraps=L.read_fixed_bytes) as read:
                self.refused('paper_incumbent_commission_reader_pin', descriptor=descriptor)
                read.assert_not_called()

    def test_venue_bytes_must_match_pin(self):
        with patch.object(L, 'read_fixed_bytes', wraps=L.read_fixed_bytes) as read:
            self.refused('paper_incumbent_commission_reader_pin',
                         descriptor=dict(self.descriptor, venue_sha256='0' * 64))
        read.assert_called_once()

    def test_scope_must_match_primary(self):
        paper = self.descriptor['policy']
        cases = {'producer': dict(paper, producer_id='p2'),
                 'account': dict(paper, account_scope=['LIVE', 'binance', 'other']),
                 'same_reader': dict(paper, reader_source_commit='a' * 40),
                 'extra_pair': policy('c' * 40, ['ETH/USDT:USDT', 'SOL/USDT:USDT'])}
        for name, value in cases.items():
            with self.subTest(name=name), patch.object(L, 'read_fixed_bytes', wraps=L.read_fixed_bytes) as read:
                self.refused('paper_incumbent_commission_reader_scope', descriptor=dict(self.descriptor, policy=value))
                read.assert_not_called()

    def test_same_pair_set_as_primary_is_accepted(self):
        descriptor = dict(self.descriptor, policy=policy('c' * 40, list(reversed(PAIRS))))
        self.assertEqual(self.load(descriptor=descriptor).policy['coverage']['pairs'], list(reversed(PAIRS)))

    def test_reader_interface_required(self):
        bodies = {
            'no_reader': b'class ReadError(Exception):\n    pass\n',
            'reader_not_callable': b'class ReadError(Exception):\n    pass\nBinanceReads = 1\n',
            'no_error': b'class BinanceReads:\n    pass\n',
            'error_not_type': b'class BinanceReads:\n    pass\nReadError = "x"\n',
            'error_not_exception': b'class BinanceReads:\n    pass\nclass ReadError:\n    pass\n',
        }
        for name, raw in bodies.items():
            with self.subTest(name=name):
                self.venue(raw)
                self.current = None
                self.refused('paper_incumbent_commission_reader_interface')

    def test_active_only_while_frozen_descriptor_is_current(self):
        provider = self.load()
        self.assertEqual(provider.current_policy(), self.descriptor['policy'])
        self.descriptor['policy']['producer_id'] = 'mutated'  # the provider keeps its own frozen copy
        self.assertEqual(provider.current_policy()['producer_id'], 'p1')
        self.current = dict(self.current, venue_sha256='0' * 64)
        self.assertIsNone(provider.current_policy())


if __name__ == '__main__':
    unittest.main()
