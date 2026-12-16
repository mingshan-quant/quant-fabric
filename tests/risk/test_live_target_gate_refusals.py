"""Refusals of the account gate for live target OPEN and ADD entries.

The gate reserves a live target entry only after the live check proves the held
position, the approved legs and the fee and risk inputs. Most of its refusal
branches never ran in a test: a proof that disagrees on quantity, leverage or
legs, a check that raises, an observation that goes stale during the check, and
every OPEN refusal. Each must end in a named refusal, never a reservation and
never an unhandled error. Synthetic SQLite only; no key, network or order.
"""
from datetime import timedelta
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_live_target_add_gate as fixture
from executor.account_gate_v1 import LiveTargetAccountFeeUnavailable, LiveTargetOpenRiskUnavailable, stamp


class Refusals(fixture.LiveTargetAddGate):
    # Only the shared fixture's helpers are wanted here, not its own tests.
    locals().update({n: None for n in dir(fixture.LiveTargetAddGate) if n.startswith('test')})

    def check(self, c, record, body, observation, now):
        # Same proof as the fixture, bound to whichever ADD body is being reserved.
        self.calls.append(now)
        return dict(self.proof, target_order=body['position_plan']['live_target_order'])

    def reason(self, body=None, gate=None):
        result = (gate or self.add_gate).reserve_intent(body or self.add)
        self.assertNotEqual(result.get('state'), 'RESERVED', result)
        return result.get('reason')

    def test_fixture_reserves_the_add_when_the_proof_holds(self):
        self.assertEqual(self.add_gate.reserve_intent(self.add)['state'], 'RESERVED')

    def test_proof_that_disagrees_with_the_held_position_refuses_the_add(self):
        for key, value in (('held_quantity', '0.008'), ('held_leverage', '3'),
                           ('combined_risk_pass', None), ('source_sha256', '1' * 64)):
            with self.subTest(key=key):
                saved = self.proof[key]
                self.proof[key] = value
                try:
                    self.assertEqual(self.reason(self.intent('qf-' + key[:8], 'ADD')), 'LIVE_TARGET_ADD_UNVERIFIED')
                finally:
                    self.proof[key] = saved

    def test_approved_legs_must_be_exactly_the_held_legs(self):
        for n, approved in enumerate((['qf-origin', 'qf-origin'], ['qf-origin', 'qf-ghost'], 'qf-origin', [])):
            with self.subTest(approved=approved):
                self.proof['position_intent_ids'] = approved
                self.assertEqual(self.reason(self.intent(f'qf-legs{n}', 'ADD')), 'LIVE_TARGET_ADD_UNVERIFIED')

    def test_check_errors_become_named_refusals(self):
        for n, (error, reason) in enumerate((
                (LiveTargetAccountFeeUnavailable('synthetic'), 'LIVE_TARGET_ACCOUNT_FEE_UNAVAILABLE'),
                (sqlite3.OperationalError('synthetic'), 'LIVE_TARGET_ADD_UNVERIFIED'),
                (OSError('synthetic'), 'LIVE_TARGET_ADD_UNVERIFIED'),
                (KeyError('synthetic'), 'LIVE_TARGET_ADD_UNVERIFIED'))):
            with self.subTest(error=type(error).__name__):
                def failing(*args, error=error):
                    raise error
                self.assertEqual(self.reason(self.intent(f'qf-err{n}', 'ADD'), self.gate(failing)), reason)

    def test_order_plan_or_shape_that_differs_from_the_target_is_invalid(self):
        planned = self.intent('qf-plan', 'ADD')
        planned['order_plan'] = dict(amount='0.006', price='2000', notional='12', fee_rate='0.01', ordertype='limit')
        self.assertEqual(self.reason(planned), 'LIVE_TARGET_ADD_INVALID')
        broken = self.intent('qf-broken', 'ADD')
        del broken['position_plan']['live_target_order']['target_trade']['entry_order_id']
        self.assertEqual(self.reason(broken), 'LIVE_TARGET_ADD_INVALID')

    def test_held_birth_receipt_must_match_the_current_observation(self):
        with self.add_gate.tx() as c:
            receipt = c.execute('SELECT receipt FROM account_gate_intents WHERE intent_id=?', ('qf-origin',)).fetchone()[0]
            changed = receipt.replace(fixture.SOURCE, '2' * 64)
            self.assertNotEqual(changed, receipt)
            c.execute('UPDATE account_gate_intents SET receipt=? WHERE intent_id=?', (changed, 'qf-origin'))
        self.assertEqual(self.reason(), 'LIVE_TARGET_ADD_UNVERIFIED')

    def test_held_leg_that_is_not_an_add_to_this_trade_is_unverified(self):
        for n, change in enumerate(({'trade_id': 8}, {'action': 'OPEN'}, {'target_trade': None})):
            with self.subTest(change=change):
                with self.add_gate.tx() as c:
                    c.execute('DELETE FROM account_gate_intents WHERE intent_id LIKE ?', ('qf-leg%',))
                leg = self.intent(f'qf-leg{n}', 'ADD')
                leg['position_plan']['live_target_order'].update(change)
                self.seed_known(leg, str(110 + n))
                self.proof['position_intent_ids'] = ['qf-origin', f'qf-leg{n}']
                self.assertEqual(self.reason(self.intent(f'qf-add{n}', 'ADD')), 'LIVE_TARGET_ADD_UNVERIFIED')

    def test_add_without_its_original_open_leg_is_unverified(self):
        prior = self.intent('qf-prior', 'ADD')
        self.seed_known(prior, '102')
        with self.add_gate.tx() as c:
            c.execute('DELETE FROM account_gate_intents WHERE intent_id=?', ('qf-origin',))
        self.proof['position_intent_ids'] = ['qf-prior']
        self.assertEqual(self.reason(), 'LIVE_TARGET_ADD_UNVERIFIED')

    def test_observation_gone_stale_during_the_check_refuses_the_add(self):
        proof = self.proof

        def slow(*args):
            self.now += timedelta(seconds=21)
            return proof
        self.assertEqual(self.reason(gate=self.gate(slow)), 'LIVE_TARGET_ADD_UNVERIFIED')

    # OPEN: no position is held, so the fixture's birth leg is removed first.
    def open_intent(self, client='qf-open'):
        with self.add_gate.tx() as c:
            c.execute('DELETE FROM account_gate_intents')
        self.now += timedelta(seconds=1)
        self.add_gate.observe_account(dict(environment='LIVE', exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256=fixture.SOURCE, observed_at=stamp(self.now),
            equity='500', position_margin='0', pair_notionals={}, unknown_orders=0, reconciled=True,
            execution_version=fixture.VERSION, available_balance='100', reflected_client_order_ids=[]))
        return self.intent(client, 'OPEN')

    def open_gate(self, outcome):
        def check(c, record, body, observation, now):
            if isinstance(outcome, Exception):
                raise outcome
            return dict(target_order=body['position_plan']['live_target_order'], source_sha256=fixture.SOURCE,
                        **outcome)
        return self.gate(check)

    def test_open_is_reserved_when_its_proof_matches(self):
        body = self.open_intent()
        self.assertEqual(self.open_gate({}).reserve_intent(body)['state'], 'RESERVED')

    def test_open_refusals(self):
        body = self.open_intent()
        cases = (
            (None, 'LIVE_TARGET_OPEN_UNVERIFIED'),
            ({'source_sha256': '3' * 64}, 'LIVE_TARGET_OPEN_UNVERIFIED'),
            (LiveTargetAccountFeeUnavailable('synthetic'), 'LIVE_TARGET_ACCOUNT_FEE_UNAVAILABLE'),
            (LiveTargetOpenRiskUnavailable('synthetic'), 'LIVE_TARGET_OPEN_RISK_UNAVAILABLE'),
            (sqlite3.OperationalError('synthetic'), 'LIVE_TARGET_OPEN_UNVERIFIED'),
        )
        for n, (outcome, reason) in enumerate(cases):
            with self.subTest(n=n):
                gate = self.gate() if outcome is None else self.open_gate(outcome)
                if isinstance(outcome, dict):
                    gate = self.gate(lambda c, record, body, obs, now, extra=outcome: dict(
                        target_order=body['position_plan']['live_target_order'], **extra))
                self.assertEqual(self.reason(dict(body, intent_id=f'qf-o{n}', client_order_id=f'qf-o{n}',
                                                  signal_id=f'sig-o{n}'), gate), reason)
