"""Binding tests for LiveAccountRoot._entry_attribution_basis.

The basis compares the offer's targets with the latest earlier stored
targets for the same scope and run. Only an integer revision at the
offer's boundary qualifies, and the earlier row must be byte-exact.
"""
import sqlite3
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
import executor.live_net_targets as net_targets  # noqa: E402
from executor.account_gate_v1 import digest, encoded  # noqa: E402

B0, B1 = '2026-12-14T00:00:00Z', '2026-12-15T00:00:00Z'


def stored(body):
    sha = digest(body)
    full = dict(body, targets_sha256=sha)
    return sha, encoded(full), full


class EntryAttributionBasis(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE live_rule_net_targets(scope,run_id,boundary,revision,targets_sha256,body)')
        self.root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        self.root.gate = SimpleNamespace(scope='S')
        self.offer = {'signal_at': B1, 'run_id': 'r'}
        self.calls = []

    def insert(self, boundary, revision, body=None, *, scope='S', run='r', sha=None, raw=None):
        body = {'b': boundary, 'rev': revision} if body is None else body
        good_sha, good_raw, full = stored(body)
        self.db.execute('INSERT INTO live_rule_net_targets VALUES(?,?,?,?,?,?)',
                        (scope, run, boundary, revision, good_sha if sha is None else sha,
                         good_raw if raw is None else raw))
        return full

    def basis(self, targets=None, error=None):
        targets = {'revision': 2, 'boundary': B1} if targets is None else targets

        def fake(offer, targets, previous, *, inventory=None):
            if error:
                raise error
            self.calls.append(previous)
            return {'previous': previous, 'inventory': inventory}
        with patch.object(net_targets, 'entry_attribution_basis', fake):
            return self.root._entry_attribution_basis(self.db, self.offer, targets, inventory='inv')

    def test_latest_earlier_row_of_same_scope_and_run_is_previous(self):
        self.insert(B0, 9)
        want = self.insert(B1, 1)
        self.insert(B1, 2)
        self.insert(B1, 3)
        self.insert(B1, 1, {'other': 'scope'}, scope='T')
        self.insert(B1, 1, {'other': 'run'}, run='r2')
        self.assertEqual(self.basis(), {'previous': want, 'inventory': 'inv'})

    def test_earlier_boundary_counts_and_no_row_gives_empty_previous(self):
        self.assertEqual(self.basis()['previous'], {})
        want = self.insert(B0, 7)
        self.assertEqual(self.basis()['previous'], want)

    def test_revision_must_be_int_and_boundary_the_offers(self):
        for name, targets in (('text revision', {'revision': '2', 'boundary': B1}),
                              ('no revision', {'boundary': B1}),
                              ('other boundary', {'revision': 2, 'boundary': B0})):
            with self.subTest(name):
                self.assertIsNone(self.basis(targets))
        self.assertEqual(self.calls, [])

    def test_changed_earlier_row_is_refused(self):
        body = {'b': B0, 'rev': 1}
        sha, raw, full = stored(body)
        cases = {'column sha only': dict(sha='0' * 64),
                 'non canonical bytes': dict(raw=raw.replace(',', ', ')),
                 'body sha only': dict(raw=encoded(dict(full, targets_sha256='1' * 64)))}
        for name, kw in cases.items():
            with self.subTest(name):
                self.setUp()
                self.insert(B0, 1, body, **kw)
                self.assertIsNone(self.basis())
                self.assertEqual(self.calls, [])

    def test_errors_become_none(self):
        self.insert(B0, 1)
        for error in (ValueError('x'), KeyError('x'), TypeError('x'), ArithmeticError('x')):
            with self.subTest(type(error).__name__):
                self.assertIsNone(self.basis(error=error))
        self.db.execute('DROP TABLE live_rule_net_targets')
        self.assertIsNone(self.basis())


if __name__ == '__main__':
    unittest.main()
