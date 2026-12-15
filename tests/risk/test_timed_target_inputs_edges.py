"""Edges of limiting old desired contributions to their surviving stock.

LiveAccountRoot._timed_target_inputs refuses an unavailable-input scope that
names no package or a package outside the contributions, and one whose package
holds no long stock for the pair.  It only watches pairs with a positive
contribution, reads owned stock only for an open trade with a positive
holding, and limits a member only when its retained stock is below its
contribution.  The collaborators that read records and stock are stand-ins.
"""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

ETH, BTC = 'ETH/USDT:USDT', 'BTC/USDT:USDT'
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)


class TimedTargetInputs(unittest.TestCase):

    def setUp(self):
        self.targets = {'contributions': {'p1': {ETH: '0.002'}, 'p2': {ETH: '0.001', BTC: '0'}},
                        'targets': {ETH: '0.003', BTC: '0'}}
        self.snapshot = {'trades': [{'pair': ETH, 'id': 7, 'is_open': True}]}
        self.expired = {}
        self.stock = {'a': {'package': 'p1', 'quantity': (2, 1000)}, 'b': {'package': 'p2', 'quantity': (1, 1000)}}
        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.venue = {'quantities': {ETH: '0.003'}}
        account._rule_entry_records = Mock(return_value={'records': True})
        account._expired_entry_packages = Mock(side_effect=lambda *a: {k: set(v) for k, v in self.expired.items()})
        account._owned_rule_lots = Mock(side_effect=lambda *a: self.stock)
        self.account = account

    def inputs(self, unavailable=None):
        return self.account._timed_target_inputs(object(), self.targets, self.snapshot, NOW, unavailable=unavailable)

    def test_unavailable_scope_must_name_known_packages(self):
        for unavailable in ({ETH: []}, {ETH: ['p9']}, {ETH: ['p1', 'p9']}):
            with self.subTest(unavailable=unavailable):
                with self.assertRaisesRegex(ContractError, 'live_rule_unavailable_scope_changed'):
                    self.inputs(unavailable)

    def test_unavailable_scope_may_name_every_package(self):
        targets, limits, unproved = self.inputs({ETH: ['p1', 'p2']})
        self.assertEqual((limits, unproved), ({}, set()))

    def test_only_a_short_contribution_leaves_unavailable_stock_unproved(self):
        self.targets['contributions']['p3'] = {ETH: '0'}
        self.assertEqual(self.inputs({ETH: ['p1', 'p2']})[2], set())
        self.setUp()
        self.targets['contributions']['p3'] = {ETH: '-0.001'}
        self.assertEqual(self.inputs({ETH: ['p1', 'p2']})[2], {ETH})

    def test_unavailable_package_needs_long_stock(self):
        for value in ('0', '-0.001'):
            with self.subTest(value=value):
                self.setUp()
                self.targets['contributions']['p2'][ETH] = value
                with self.assertRaisesRegex(ContractError, 'live_rule_unavailable_stock_unsupported'):
                    self.inputs({ETH: ['p2']})

    def test_only_positive_contributions_are_watched(self):
        self.targets['contributions'] = {'p1': {ETH: '0'}, 'p2': {BTC: '-1'}}
        self.assertEqual(self.inputs(), (self.targets, {}, set()))
        self.account._rule_entry_records.assert_not_called()
        self.setUp()
        self.inputs()
        self.assertEqual(self.account._rule_entry_records.call_args.args[2], {ETH})

    def test_zero_holding_reads_no_stock(self):
        self.account.venue['quantities'][ETH] = '0'
        self.expired = {ETH: {'p1'}}
        targets, limits, unproved = self.inputs()
        self.account._owned_rule_lots.assert_not_called()
        self.assertEqual(limits, {ETH: {'p1': '0'}})
        self.assertEqual(unproved, set())

    def test_member_is_limited_only_below_its_contribution(self):
        self.expired = {ETH: {'p1'}}
        self.assertEqual(self.inputs(), (self.targets, {}, set()))
        self.setUp()
        self.stock['a']['quantity'] = (1, 1000)
        self.expired = {ETH: {'p1'}}
        targets, limits, _ = self.inputs()
        self.assertEqual(limits, {ETH: {'p1': '0.001'}})
        self.assertEqual(targets['contributions']['p1'][ETH], '0.001')
        self.assertEqual(targets['targets'][ETH], '0.002')


if __name__ == '__main__':
    unittest.main()
