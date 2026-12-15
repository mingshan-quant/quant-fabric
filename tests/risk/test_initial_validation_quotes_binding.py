"""Binding tests for LiveAccountRoot._initial_validation_quotes and the
reduction-only set in _reconcile_rule_decision.

Initial validation quotes are fetched only while entries are allowed, for
a batch book or at most three pairs, for a net-envelope revision, for
unblocked flat symbols, and only before the boundary's targets exist.
"""
import hashlib
import json
import sqlite3
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.freqtrade_supervisor as supervisor  # noqa: E402
import executor.live_account_v1 as L  # noqa: E402
import executor.live_net_targets as net_targets  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

A, B, C, D = 'AAA/USDT:USDT', 'BBB/USDT:USDT', 'CCC/USDT:USDT', 'DDD/USDT:USDT'


class InitialValidationQuotes(unittest.TestCase):
    def setUp(self):
        self.revision = {'validation_weights': {'method': net_targets.NET_VALIDATION_ENVELOPE}}
        self.raw = json.dumps(self.revision).encode()
        self.pin = hashlib.sha256(self.raw).hexdigest()
        self.db = sqlite3.connect(':memory:')
        self.root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        self.root.base = Path('/base')
        self.root.owner = 0
        self.root.record = {'pairs': [A, B, C]}
        self.root.venue = {'quantities': {}}
        self.root.gate = SimpleNamespace(scope='S')
        self.root.clock = 'clock'

        @contextmanager
        def connect():
            yield self.db
        self.root.consumer = SimpleNamespace(connect=connect)
        self.sides = {A: 'long', B: 'short'}
        self.metadata_error = None
        self.quote_errors = set()
        self.reads = []
        self.quoted = []

    def quotes(self, *, allowed=True, batch_book=None, blocked=frozenset(), trades=()):
        def read_fixed_bytes(path, owner, limit):
            self.reads.append(Path(path).name)
            return self.raw

        def metadata(clock):
            if self.metadata_error:
                raise self.metadata_error
            return {'clock': clock}

        def quote(s, symbol, side, market_metadata, *, batch_book, single_fallback):
            self.quoted.append((symbol, side, batch_book, single_fallback))
            if symbol in self.quote_errors:
                raise ValueError('quote')
            return {'q': symbol, 'meta': market_metadata}

        decision = {'revision_sha256': self.pin, 'run_id': 'r', 'revision': 1, 'boundary': 'b'}
        with patch.object(L, 'read_fixed_bytes', read_fixed_bytes), \
                patch.object(supervisor, 'live_limit_market_metadata', metadata), \
                patch.object(net_targets, 'validation_vote_sides', lambda revision, d: dict(self.sides)), \
                patch.object(L.LiveAccountRoot, '_rule_limit_quote', quote):
            return self.root._initial_validation_quotes(
                {'new_entries_allowed': allowed}, {'trades': list(trades)}, decision, set(blocked),
                batch_book=batch_book)

    def test_quotes_each_flat_symbol_without_single_fallback(self):
        out = self.quotes()
        self.assertEqual(sorted(out), [A, B])
        self.assertEqual(self.quoted, [(A, 'long', None, False), (B, 'short', None, False)])
        self.assertEqual(out[A]['meta'], {'clock': 'clock'})
        self.assertEqual(self.reads, [self.pin + '.json'])

    def test_entries_closed_reads_nothing(self):
        self.assertEqual(self.quotes(allowed=False), {})
        self.assertEqual(self.reads, [])

    def test_more_than_three_pairs_need_a_batch_book(self):
        self.root.record['pairs'] = [A, B, C, D]
        self.assertEqual(self.quotes(), {})
        self.assertEqual(self.reads, [])
        self.assertEqual(sorted(self.quotes(batch_book='book')), [A, B])
        self.assertEqual(self.quoted[0][2], 'book')

    def test_three_pairs_need_no_batch_book(self):
        self.assertEqual(len(self.quotes()), 2)

    def test_changed_revision_bytes_are_refused(self):
        self.pin = '0' * 64
        with self.assertRaisesRegex(ContractError, 'live_net_rule_revision_changed'):
            self.quotes()

    def test_other_method_quotes_nothing(self):
        self.revision['validation_weights']['method'] = 'EQUAL'
        self.raw = json.dumps(self.revision).encode()
        self.pin = hashlib.sha256(self.raw).hexdigest()
        self.assertEqual(self.quotes(), {})
        self.assertEqual(self.quoted, [])

    def test_blocked_open_or_held_symbols_are_skipped(self):
        self.sides = {A: 'long', B: 'long', C: 'long', D: 'short'}
        self.root.venue['quantities'] = {C: '0.5', D: '0'}
        out = self.quotes(blocked={A}, trades=[{'pair': B, 'is_open': True}, {'pair': D, 'is_open': False}])
        self.assertEqual(sorted(out), [D])

    def test_no_sides_left_quotes_nothing(self):
        self.root.venue['quantities'] = {A: '1', B: '-1'}
        self.assertEqual(self.quotes(), {})
        self.assertEqual(self.quoted, [])

    def test_existing_targets_for_boundary_stop_quotes(self):
        self.db.execute('CREATE TABLE live_rule_net_targets(scope,run_id,revision,boundary)')
        self.db.execute("INSERT INTO live_rule_net_targets VALUES('S','r',2,'b')")
        self.assertEqual(len(self.quotes()), 2)
        self.db.execute("INSERT INTO live_rule_net_targets VALUES('S','r',1,'b')")
        self.assertEqual(self.quotes(), {})

    def test_metadata_and_quote_errors(self):
        self.metadata_error = OSError('x')
        self.assertEqual(self.quotes(), {})
        self.metadata_error = None
        self.quote_errors = {A}
        self.assertEqual(sorted(self.quotes()), [B])


class ReductionOnly(unittest.TestCase):
    def test_unsupported_non_positive_targets_are_reduction_only(self):
        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        root.venue = {'v': 1}
        targets = {'targets': {A: '0', B: '0.1', C: '-1', D: '-1'}, 'contributions': {'m': {D: '2'}},
                   'unavailable_rules': {'m': [D]}}
        calls = {}

        def reconcile(effective, snapshot, venue, **kw):
            calls.update(kw)
            return 'rows'
        with patch.object(net_targets, 'unavailable_rule_stocks', lambda t: (set(), {A, B, C, D}, set())), \
                patch.object(net_targets, 'reconcile_rule_targets', reconcile), \
                patch.object(L.LiveAccountRoot, '_timed_target_inputs',
                             lambda s, c, t, snap, now, unavailable: (t, {}, set())), \
                patch.object(L.LiveAccountRoot, '_expiry_projections', lambda s, *a, **k: {}):
            out = root._reconcile_rule_decision(None, targets, {}, {}, set(), 'now',
                                                {'live_rule_timed_exit_v1': True}, retain=False)
        self.assertEqual(out[0], 'rows')
        self.assertEqual(calls['unavailable_short_reductions'], {A, C})
        self.assertEqual(calls['unknown_pairs'], {B, D})


if __name__ == '__main__':
    unittest.main()
