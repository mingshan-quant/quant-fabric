"""Each held leg behind a live target ADD must be proven, one field at a time.

After the live check returns its proof, the account gate walks every other
intent held on the pair: each must be a known order whose original-entry
receipt names this observation, this order, this intent and this pair with
nothing left unfilled, and each must be either the one original OPEN at the
held trade's entry order or an earlier ADD to that same trade.  Here one
field of one held leg is changed on an otherwise valid ADD, and the ADD must
wait with LIVE_TARGET_ADD_UNVERIFIED.  Synthetic SQLite only; no key,
network or order.
"""
from datetime import timedelta
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_live_target_add_gate as fixture

from executor.account_gate_v1 import encoded, stamp


class HeldLegs(fixture.LiveTargetAddGate):
    # Only the shared fixture's helpers are wanted here, not its own tests.
    locals().update({n: None for n in dir(fixture.LiveTargetAddGate) if n.startswith('test')})

    def stored(self, intent_id):
        with self.add_gate.tx() as c:
            body, receipt = c.execute('SELECT body,receipt FROM account_gate_intents WHERE scope=? AND intent_id=?',
                                      (self.add_gate.scope, intent_id)).fetchone()
        return json.loads(body), receipt and json.loads(receipt)

    def rewrite(self, intent_id, *, body=None, receipt=None, **columns):
        sets, values = [], []
        if body is not None:
            sets.append('body=?'); values.append(encoded(body))
        if receipt is not None:
            sets.append('receipt=?'); values.append(encoded(receipt) if receipt != 'NULL' else None)
        for name, value in columns.items():
            sets.append(name + '=?'); values.append(value)
        with self.add_gate.tx() as c:
            c.execute('UPDATE account_gate_intents SET ' + ','.join(sets) + ' WHERE scope=? AND intent_id=?',
                      (*values, self.add_gate.scope, intent_id))

    def reason(self):
        return self.add_gate.reserve_intent(self.add).get('reason')

    def assertReserved(self):
        self.assertEqual(self.add_gate.reserve_intent(self.add)['state'], 'RESERVED')

    def assertUnverified(self):
        self.assertEqual(self.reason(), 'LIVE_TARGET_ADD_UNVERIFIED')

    def prior_add(self, **target):
        prior = self.intent('qf-prior', 'ADD')
        prior['position_plan']['live_target_order'].update(target)
        self.seed_known(prior, '102')
        self.proof['position_intent_ids'].append('qf-prior')

    def test_proven_original_leg_reserves(self):
        self.assertReserved()

    def test_receipt_must_name_this_observation_order_intent_and_pair(self):
        changes = {
            'source': 'OTHER_EXPOSURE',
            'source_sha256': '1' * 64,
            'observed_at': '2026-12-03T23:59:59Z',
            'order_id': 'ETHUSDT:999',
            'intent_id': 'qf-other',
            'pair': 'BTC/USDT:USDT',
            'unfilled_notional': '1',
        }
        _, receipt = self.stored('qf-origin')
        for field, value in changes.items():
            with self.subTest(field=field):
                self.rewrite('qf-origin', receipt=dict(receipt, **{field: value}))
                self.assertUnverified()
        self.rewrite('qf-origin', receipt=receipt)
        self.assertReserved()

    def test_leg_without_a_receipt_or_an_order_is_unverified(self):
        for change in (dict(receipt='NULL'), dict(order_id='')):
            with self.subTest(change=change):
                self.setUp()
                self.rewrite('qf-origin', **change)
                self.assertUnverified()

    def test_original_leg_must_be_an_open_without_a_trade(self):
        changes = {
            'action is ADD': dict(action='ADD'),
            'trade already named': dict(trade_id=7),
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.setUp()
                body, _ = self.stored('qf-origin')
                body['position_plan']['live_target_order'].update(change)
                self.rewrite('qf-origin', body=body)
                self.assertUnverified()

    def test_leg_at_another_order_must_be_an_add_to_this_trade(self):
        self.prior_add()
        self.assertReserved()
        trade = dict(self.add['position_plan']['live_target_order']['target_trade'], open_date='2026-12-03T00:00:00')
        changes = {
            'open at a later order': dict(action='OPEN', trade_id=None, target_trade=None),
            'add to another trade id': dict(trade_id=8),
            'add to another trade body': dict(target_trade=trade),
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.setUp()
                self.prior_add(**change)
                self.assertUnverified()

    def test_exactly_one_original_leg(self):
        body, receipt = self.stored('qf-origin')
        body['position_plan']['live_target_order'].update(action='ADD', trade_id=7,
                                                          target_trade=self.add['position_plan']['live_target_order']['target_trade'])
        self.rewrite('qf-origin', body=body)
        self.assertUnverified()

    def test_proof_must_bind_this_target_source_holding_and_risk(self):
        good = self.proof
        target = dict(self.add['position_plan']['live_target_order'], amount='0.005')
        changes = {
            'not a dict': lambda: None,
            'other target': lambda: dict(good, target_order=target),
            'other source': lambda: dict(good, source_sha256='1' * 64),
            'other held quantity': lambda: dict(good, held_quantity='0.008'),
            'other held leverage': lambda: dict(good, held_leverage='3'),
            'risk not passed': lambda: dict(good, combined_risk_pass='true'),
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.proof = change()
                self.assertUnverified()
        self.proof = good
        self.assertReserved()

    def test_proof_must_approve_exactly_the_held_legs(self):
        changes = {
            'tuple': ('qf-origin',),
            'not an id': ['qf origin'],
            'other leg': ['qf-other'],
            'repeated': ['qf-origin', 'qf-origin'],
            'none': [],
        }
        for name, approved in changes.items():
            with self.subTest(name):
                self.proof['position_intent_ids'] = approved
                self.assertUnverified()

    def test_pair_with_no_held_notional_is_unverified(self):
        self.now += timedelta(seconds=1)
        self.add_gate.observe_account(dict(environment='LIVE', exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256=fixture.SOURCE, observed_at=stamp(self.now),
            equity='500', position_margin='7', pair_notionals={fixture.PAIR: '0'}, unknown_orders=0, reconciled=True,
            execution_version=fixture.VERSION, available_balance='100', reflected_client_order_ids=['qf-origin']))
        self.add_gate.observe_entry('qf-origin', dict(source='ORIGINAL_ENTRY_EXPOSURE', source_sha256=fixture.SOURCE,
            intent_id='qf-origin', order_id='ETHUSDT:101', pair=fixture.PAIR, observed_at=stamp(self.now),
            unfilled_notional='0'))
        self.assertUnverified()
        self.assertEqual(self.calls, [])

    def test_order_plan_must_match_the_target_amount_price_and_type(self):
        def planned(client, **change):
            # A refused intent keeps its id, so each case is a new add for the same target.
            self.add = self.intent(client, 'ADD')
            self.proof['target_order'] = self.add['position_plan']['live_target_order']
            self.add['order_plan'] = dict(dict(amount='0.006', price='2000', notional='12', fee_rate='0.01',
                                               ordertype='market'), **change)
        # The frozen plan must price the intent's notional, so amount and price can only move together.
        for client, change in (('qf-amount', dict(amount='0.005', price='2400')), ('qf-type', dict(ordertype='limit'))):
            with self.subTest(**change):
                planned(client, **change)
                self.assertEqual(self.reason(), 'LIVE_TARGET_ADD_INVALID')
        planned('qf-planned')
        self.assertReserved()

if __name__ == '__main__':
    import unittest
    unittest.main()
