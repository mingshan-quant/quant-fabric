"""An entry fill is attributed to rules only when it binds to its frozen offer.

LiveAccountRoot._retain_entry_attribution seals one proof per filled entry
order.  It needs a complete filled receipt on the trade's own side from one of
our client ids, the frozen offer and its stored net targets unchanged, the
recomputed attribution basis and inventory equal to the frozen ones, and the
worker's leg adopted for that very offer.  A proof already sealed is returned
only if it still matches the receipt, trade and native order.  Each condition
is broken alone while the rest stays valid.

The leg reader, attribution basis and fill attribution are stand-ins; the
consumer and worker reads use small sqlite files.
"""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import digest, encoded  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402

ETH = 'ETH/USDT:USDT'
RUN, SCOPE, PACKAGE = 'run-1', 'scope-a', 'a' * 64
BASIS, SNAP = {'rules': ['r1']}, '4' * 64
SIGNAL = '2026-12-15T06:00:00Z'
CLIENT = 'qf-abc'


class RetainEntryAttribution(unittest.TestCase):

    def setUp(self, *, inventory=None):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / 'root.sqlite3'
        self.native = {'ft_is_open': False, 'ft_order_side': 'buy', 'order_id': 101, 'ft_pair': ETH,
                       'ft_trade_id': 7, 'amount': 0.002}
        self.trade = {'id': 7, 'is_short': False}
        self.receipt = {'complete': True, 'fills': [{'qty': '0.002'}], 'order': {'clientOrderId': CLIENT}}
        payload = {'decision_sha256': '2' * 64}
        self.targets = dict(payload, targets_sha256=digest(payload))
        self.offer = {'run_id': RUN, 'writer_package_sha256': PACKAGE, 'signal_at': SIGNAL,
                      'targets_sha256': self.targets['targets_sha256'], 'pair': ETH}
        self.source = {'entry_attribution_basis': BASIS, 'net_plan': {'native_snapshot_sha256': SNAP}}
        if inventory is not None:
            self.source['entry_inventory'] = inventory
        self.leg = {'state': 'ADOPTED', 'seed': {'live_target_order': self.offer}}
        self.attributed = {'venue_receipt_sha256': digest(self.receipt), 'trade_id': 7, 'rules': ['r1']}

        db = sqlite3.connect(self.path)
        db.executescript('''
            CREATE TABLE live_rule_net_order_offers(scope TEXT, client_id TEXT, order_sha256 TEXT, body TEXT,
                                                    source TEXT);
            CREATE TABLE live_rule_net_targets(scope TEXT, run_id TEXT, boundary TEXT, targets_sha256 TEXT,
                                               body TEXT);
        ''')
        db.commit()
        db.close()
        self.store_offer()
        self.store_targets()

        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.record = {'run_id': RUN, 'package_sha256': PACKAGE}
        account.gate = SimpleNamespace(scope=SCOPE)
        account.consumer = SimpleNamespace(connect=lambda: sqlite3.connect(self.path))
        account.base = Path(work.name)
        account.uid = 65532
        account._entry_attribution_basis = Mock(side_effect=lambda *a, **k: BASIS)
        account._target_entry_leg = Mock(side_effect=lambda *a: self.leg)
        self.account = account
        for target, value in (
                ('executor.account_native_root.connect_ro', Mock(side_effect=lambda *a: sqlite3.connect(':memory:'))),
                ('executor.live_net_targets.attributed_entry_fill',
                 Mock(side_effect=lambda *a: None if self.attributed is None else dict(self.attributed)))):
            started = patch(target, value)
            started.start()
            self.addCleanup(started.stop)

    def sql(self, statement, *args):
        if len(args) == 1 and isinstance(args[0], tuple):
            args = args[0]
        db = sqlite3.connect(self.path)
        try:
            rows = db.execute(statement, args).fetchall()
            db.commit()
            return rows
        finally:
            db.close()

    def store_offer(self, *, pin=None, body=None, source=None, scope=SCOPE, client=CLIENT):
        self.sql('DELETE FROM live_rule_net_order_offers')
        self.sql('INSERT INTO live_rule_net_order_offers VALUES (?,?,?,?,?)',
                 (scope, client, pin or digest(self.offer), body or encoded(self.offer),
                  source or encoded(self.source)))

    def store_targets(self, *, body=None, boundary=SIGNAL):
        self.sql('DELETE FROM live_rule_net_targets')
        self.sql('INSERT INTO live_rule_net_targets VALUES (?,?,?,?,?)',
                 (SCOPE, RUN, boundary, self.offer['targets_sha256'], body or encoded(self.targets)))

    def retain(self):
        return self.account._retain_entry_attribution(self.native, self.trade, self.receipt)

    def sealed(self):
        try:
            return self.sql('SELECT scope,run_id,pair,order_id,client_id,proof_sha256,body FROM live_rule_entry_fills')
        except sqlite3.OperationalError:
            return []

    def assertNothing(self):
        self.assertIsNone(self.retain())
        self.assertEqual(self.sealed(), [])

    # -- the accepted path ---------------------------------------------------

    def test_seals_one_proof_and_returns_it_again(self):
        proof = self.retain()
        self.assertEqual(proof, dict(self.attributed, native_order_sha256=digest(self.native)))
        self.assertEqual(self.sealed(), [(SCOPE, RUN, ETH, '101', CLIENT, digest(proof), encoded(proof))])
        args = self.account._target_entry_leg.call_args.args
        self.assertEqual(args[:3], ({'record': self.account.record}, self.trade, '101'))
        self.assertEqual(str(args[3]), '0.002')
        self.account._target_entry_leg.reset_mock()
        self.assertEqual(self.retain(), proof)
        self.account._target_entry_leg.assert_not_called()

    def test_short_trade_takes_sell_fills(self):
        self.trade['is_short'] = True
        self.native['ft_order_side'] = 'sell'
        self.assertIsNotNone(self.retain())

    def test_inventory_must_be_for_the_planned_snapshot(self):
        self.setUp(inventory={'snapshot_sha256': SNAP})
        self.assertIsNotNone(self.retain())
        self.setUp(inventory={'snapshot_sha256': '9' * 64})
        self.assertNothing()

    # -- the fill itself ---------------------------------------------------------

    def test_fill_must_be_complete_closed_and_on_the_trade_side(self):
        changes = {
            'incomplete': lambda: self.receipt.__setitem__('complete', False),
            'no trade': lambda: setattr(self, 'trade', None),
            'still open': lambda: self.native.__setitem__('ft_is_open', True),
            'no fills': lambda: self.receipt.__setitem__('fills', []),
            'other side': lambda: self.native.__setitem__('ft_order_side', 'sell'),
            'short buy': lambda: self.trade.__setitem__('is_short', True),
            'no client': lambda: self.receipt['order'].pop('clientOrderId'),
            'numeric client': lambda: self.receipt['order'].__setitem__('clientOrderId', 7),
            'foreign client': lambda: self.receipt['order'].__setitem__('clientOrderId', 'web-abc'),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                self.assertNothing()
                self.account._target_entry_leg.assert_not_called()

    # -- a proof already sealed ------------------------------------------------

    def test_sealed_proof_must_still_match(self):
        changes = {
            'receipt': lambda: self.receipt.__setitem__('fills', [{'qty': '0.003'}]),
            'trade': lambda: self.reseal(trade_id=8),
            'native order': lambda: self.native.__setitem__('amount', 0.003),
            'client': lambda: self.sql("UPDATE live_rule_entry_fills SET client_id='qf-other'"),
            'pin': lambda: self.sql("UPDATE live_rule_entry_fills SET proof_sha256=?", '9' * 64),
            'bytes': lambda: self.sql("UPDATE live_rule_entry_fills SET body=body||' '"),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                self.assertIsNotNone(self.retain())
                change()
                self.assertIsNone(self.retain())

    def reseal(self, **over):
        proof = dict(json.loads(self.sealed()[0][6]), **over)
        self.sql('UPDATE live_rule_entry_fills SET proof_sha256=?, body=?', digest(proof), encoded(proof))

    def test_seal_conflict_with_another_order_returns_nothing(self):
        self.assertIsNotNone(self.retain())
        self.native['order_id'] = 102
        self.assertIsNone(self.retain())
        self.assertEqual(len(self.sealed()), 1)

    # -- the frozen offer and targets ---------------------------------------

    def test_offer_must_be_frozen_unchanged_for_this_run(self):
        changes = {
            'no table': lambda: self.sql('DROP TABLE live_rule_net_order_offers'),
            'missing': lambda: self.sql('DELETE FROM live_rule_net_order_offers'),
            'other scope': lambda: self.store_offer(scope='scope-b'),
            'other client': lambda: self.store_offer(client='qf-other'),
            'no basis': lambda: (self.source.pop('entry_attribution_basis'), self.store_offer()),
            'pin': lambda: self.store_offer(pin='9' * 64),
            'body bytes': lambda: self.store_offer(body=encoded(self.offer) + ' '),
            'source bytes': lambda: self.store_offer(source=encoded(self.source) + ' '),
            'run': lambda: self.reoffer(run_id='run-2'),
            'package': lambda: self.reoffer(writer_package_sha256='b' * 64),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                self.assertNothing()

    def reoffer(self, **over):
        self.offer.update(over)
        self.leg['seed']['live_target_order'] = self.offer
        self.store_offer()

    def test_targets_must_be_the_offers_and_unchanged(self):
        changes = {
            'missing': lambda: self.sql('DELETE FROM live_rule_net_targets'),
            'other boundary': lambda: self.store_targets(boundary='2026-12-15T06:01:00Z'),
            'bytes': lambda: self.store_targets(body=encoded(self.targets) + ' '),
            'inner pin': lambda: self.store_targets(body=encoded(dict(self.targets, targets_sha256='9' * 64))),
            'body': lambda: self.store_targets(body=encoded(dict(self.targets, decision_sha256='9' * 64))),
            'basis': lambda: setattr(self.account._entry_attribution_basis, 'side_effect',
                                     lambda *a, **k: {'rules': ['r2']}),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                self.assertNothing()

    def test_basis_is_recomputed_from_the_stored_targets(self):
        self.setUp(inventory={'snapshot_sha256': SNAP})
        self.retain()
        call = self.account._entry_attribution_basis.call_args
        self.assertEqual(call.args[1:], (self.offer, self.targets))
        self.assertEqual(call.kwargs, {'inventory': {'snapshot_sha256': SNAP}})

    # -- the worker leg and attribution --------------------------------------

    def test_leg_must_be_adopted_for_this_offer(self):
        changes = {
            'not adopted': lambda: self.leg.__setitem__('state', 'PENDING'),
            'other offer': lambda: self.leg.__setitem__('seed', {'live_target_order': dict(self.offer, pair='BTC')}),
            'not attributed': lambda: setattr(self, 'attributed', None),
            'leg error': lambda: setattr(self.account._target_entry_leg, 'side_effect', KeyError('leg')),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                self.assertNothing()


if __name__ == '__main__':
    unittest.main()
