"""Stored rule-expiry projections are reused only when each row still binds.

LiveAccountRoot._expiry_projections reads, per pair, the newest projection at
or before this revision and boundary.  A row is refused if its pair, bytes or
pin changed on its own, or if this boundary's row was made for other targets.
Rows of this boundary are handed on as already retained, earlier ones as
preceding; new projections are stored only when asked to retain.

project_rule_expiry is a stand-in so each of those checks can be broken alone.
"""
import sqlite3
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import digest, encoded  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

ETH, BTC = 'ETH/USDT:USDT', 'BTC/USDT:USDT'
RUN, SCOPE, TARGETS = 'run-1', 'scope-a', '4' * 64
B1, B2 = '2026-12-15T05:59:00Z', '2026-12-15T06:00:00Z'


class ExpiryProjections(unittest.TestCase):

    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        self.targets = {'run_id': RUN, 'revision': 3, 'boundary': B2, 'targets_sha256': TARGETS,
                        'expiry_inputs': {ETH: {}}}
        self.projected = []
        self.calls = []
        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.gate = SimpleNamespace(scope=SCOPE)
        account.venue = {'venue': 'v'}
        self.account = account
        started = patch('executor.live_net_targets.project_rule_expiry', side_effect=self.project)
        started.start()
        self.addCleanup(started.stop)
        self.run_projections(retain=False)  # creates the table

    def project(self, targets, snapshot, venue, **kwargs):
        self.calls.append((targets, snapshot, venue, kwargs))
        return list(self.projected)

    def run_projections(self, *, retain):
        return self.account._expiry_projections(self.db, self.targets, {'trades': []}, {ETH: 7}, {BTC},
                                                retain=retain)

    def store(self, pair, revision, boundary, *, targets=TARGETS, body_pair=None, raw=None, pin=None, scope=SCOPE,
              run=RUN):
        body = {'pair': body_pair or pair, 'targets_sha256': targets, 'revision': revision, 'boundary': boundary}
        self.db.execute('INSERT INTO live_rule_expiry_projections VALUES (?,?,?,?,?,?,?)',
                        (scope, run, pair, revision, boundary, raw or encoded(body), pin or digest(body)))
        return body

    def test_no_expiry_inputs_reads_nothing(self):
        self.targets['expiry_inputs'] = {}
        self.assertIsNone(self.run_projections(retain=True))
        self.assertEqual(self.calls, [])

    def test_current_and_preceding_rows_are_split(self):
        current = self.store(ETH, 3, B2)
        earlier = self.store(BTC, 3, B1)
        self.store(BTC, 2, B1)
        self.store(ETH, 4, B2)  # a later revision is not read
        self.store(ETH, 3, '2026-12-15T06:01:00Z')  # nor a later boundary
        self.store(BTC, 3, B2, scope='scope-b')  # nor another scope
        self.assertEqual(self.run_projections(retain=False), {ETH: current})
        self.assertEqual(self.calls, [])
        self.assertEqual(self.run_projections(retain=True), {ETH: current})
        _, snapshot, venue, kwargs = self.calls[0]
        self.assertEqual((snapshot, venue), ({'trades': []}, {'venue': 'v'}))
        self.assertEqual(kwargs, {'target_trade_ids': {ETH: 7}, 'unknown_pairs': {BTC},
                                  'retained': {ETH: current}, 'preceding': {BTC: earlier}})

    def test_retained_projections_are_stored_and_returned(self):
        body = {'pair': BTC, 'targets_sha256': TARGETS, 'revision': 3, 'boundary': B2}
        self.projected = [(BTC, body)]
        self.assertEqual(self.run_projections(retain=True), {BTC: body})
        self.assertEqual(self.run_projections(retain=False), {BTC: body})

    def test_changed_row_is_refused(self):
        changes = {
            'pair': dict(body_pair=BTC),
            'bytes': dict(raw=encoded({'pair': ETH, 'targets_sha256': TARGETS, 'revision': 3,
                                       'boundary': B2}) + ' '),
            'pin': dict(pin='9' * 64),
        }
        for boundary in (B2, B1):
            for name, change in changes.items():
                with self.subTest(boundary=boundary, change=name):
                    self.setUp()
                    self.store(ETH, 3, boundary, **change)
                    with self.assertRaisesRegex(ContractError, 'live_net_expiry_stock_projection_changed'):
                        self.run_projections(retain=False)

    def test_current_row_must_be_for_these_targets(self):
        self.store(ETH, 3, B2, targets='9' * 64)
        with self.assertRaisesRegex(ContractError, 'live_net_expiry_stock_projection_changed'):
            self.run_projections(retain=False)
        self.setUp()
        # An earlier boundary may have had other targets.
        earlier = self.store(ETH, 3, B1, targets='9' * 64)
        self.assertEqual(self.run_projections(retain=True), {})
        self.assertEqual(self.calls[0][3]['preceding'], {ETH: earlier})


    def test_same_revision_takes_the_latest_earlier_boundary(self):
        self.store(BTC, 3, '2026-12-15T05:58:00Z')
        latest = self.store(BTC, 3, B1)
        self.assertEqual(self.run_projections(retain=True), {})
        self.assertEqual(self.calls[0][3]['preceding'], {BTC: latest})

    def test_rows_of_another_run_are_not_read(self):
        self.store(ETH, 3, B2, run='run-2')
        self.store(BTC, 3, B1, run='run-2')
        self.assertEqual(self.run_projections(retain=True), {})
        self.assertEqual((self.calls[0][3]['retained'], self.calls[0][3]['preceding']), ({}, {}))


if __name__ == '__main__':
    unittest.main()
