"""An entry is held to the account it was observed against, one bound at a time.

After the signal window, AccountGate._entry_reason refuses an entry while the
account is unreconciled or has an unknown order, while the pair is already
owned on the venue or by another intent held here, while a live target OPEN
lacks a matching proof from the installed live check, and while the margin
it needs is above what the account can carry: on a dynamic policy the lesser
of equity and available balance, on a legacy policy the lesser of the total
margin cap and equity, after the margin already in positions.  Each case
changes one input while every other input stays valid, and the limits are
tried at exact equality.  Synthetic SQLite only; no key, network or order.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import (AccountGate, LiveTargetAccountFeeUnavailable,  # noqa: E402
                                      LiveTargetOpenRiskUnavailable, encoded, stamp)
from executor.position_policy import LEGACY_POLICY, dynamic_policy  # noqa: E402

PAIR = 'ETH/USDT:USDT'
RUN, PACKAGE = 'run-writer', 'a' * 64
VERSION = 'c' * 40
SOURCE = 'd' * 64
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)


class EntryAccountBounds(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        self.now = NOW
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        self.put_run('DRYRUN')
        self.serial = 0
        self.proofs = []

    def put_run(self, mode, **change):
        record = dict(run_id=RUN, package_sha256=PACKAGE, strategy_class='Fixture', mode=mode,
                      pairs=[PAIR], expires_at=stamp(NOW + timedelta(minutes=2)), **change)
        with sqlite3.connect(self.path) as c:
            c.execute('DELETE FROM runs')
            c.execute('INSERT INTO runs VALUES (?,?,?,?)', (PACKAGE, RUN, 'RUNNING', encoded(record)))

    def make_gate(self, policy, environment='TEST', **observed):
        self.policy = policy
        self.gate = AccountGate(self.path, environment=environment, exchange='binance', account_id='fixture',
                                policy=policy, clock=lambda: self.now, live_target_order_check=self.check)
        if environment == 'LIVE':
            self.gate.set_live_enabled(True)
        observation = dict(environment=environment, exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS' if environment == 'LIVE' else 'SIMULATOR_ALL_RUNS',
            source_sha256=SOURCE, observed_at=stamp(self.now), equity='500', position_margin='0',
            pair_notionals={}, unknown_orders=0, reconciled=True, execution_version=VERSION)
        if self.gate.dynamic:
            observation.update(available_balance='500', reflected_client_order_ids=[])
        observation.update(observed)
        self.gate.observe_account(observation)
        return self.gate

    def check(self, c, record, body, observation, now):
        """The installed live check: by default it proves exactly this target."""
        if self.proofs:
            outcome = self.proofs.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome(body, observation)
        return dict(target_order=body['position_plan']['live_target_order'],
                    source_sha256=observation['source_sha256'])

    def plan(self, **change):
        return dict(dict(leverage='2', notional='12', margin='6', policy=self.policy, price='2000',
                         stop_price='1900', liquidation_price='1000', side='long'), **change)

    def target(self, client, **change):
        return dict(dict(run_id=RUN, writer_package_sha256=PACKAGE, trade_id=None, target_trade=None,
            position_quantity='0', target_quantity='0.006', in_flight_quantity='0', client_order_id=client,
            pair=PAIR, amount='0.006', rate='2000', leverage='2', order_type='market', limit_price=None,
            side='buy', reduce_only=False, signal_at=stamp(self.now),
            valid_until=stamp(self.now + timedelta(seconds=60)), revision_sha256='e' * 64,
            decision_sha256='f' * 64, action='OPEN'), **change)

    def body(self, **change):
        self.serial += 1
        client = f'qf-{self.serial}'
        body = dict(intent_id=client, client_order_id=client, signal_id=f'signal-{self.serial}',
                    signal_at=stamp(self.now), run_id=RUN, package_sha256=PACKAGE, execution_version=VERSION,
                    strategy_id='Fixture', pair=PAIR)
        if self.gate.dynamic:
            body.update(notional='12', leverage='2', position_plan=self.plan())
        else:
            body.update(notional='50', leverage='1')
        body.update(change)
        return body

    def reason(self, **change):
        return self.gate.reserve_intent(self.body(**change))['reason']

    def live_open(self, **target):
        body = self.body()
        body['position_plan']['live_target_order'] = self.target(body['client_order_id'], **target)
        return self.gate.reserve_intent(body)['reason']

    # --- reconciliation ---------------------------------------------------

    def test_reconciled_account_without_unknown_orders_reserves(self):
        self.make_gate(dynamic_policy())
        self.assertEqual(self.reason(), 'PASS')

    def test_unreconciled_account_alone_is_refused(self):
        self.make_gate(dynamic_policy(), reconciled=False)
        self.assertEqual(self.reason(), 'UNRECONCILED_OR_UNKNOWN_ORDER')

    def test_one_unknown_order_alone_is_refused(self):
        self.make_gate(dynamic_policy(), unknown_orders=1)
        self.assertEqual(self.reason(), 'UNRECONCILED_OR_UNKNOWN_ORDER')

    # --- pair ownership ---------------------------------------------------

    def test_pair_with_a_zero_venue_notional_and_no_held_intent_reserves(self):
        self.make_gate(dynamic_policy(), pair_notionals={PAIR: '0'})
        self.assertEqual(self.reason(), 'PASS')

    def test_venue_notional_on_the_pair_alone_is_refused(self):
        self.make_gate(dynamic_policy(), pair_notionals={PAIR: '0.01'})
        self.assertEqual(self.reason(), 'SAME_PAIR_ALREADY_OWNED')

    def test_known_order_held_on_the_pair_alone_is_refused(self):
        self.make_gate(dynamic_policy())
        first = self.body()
        self.assertEqual(self.gate.reserve_intent(first)['reason'], 'PASS')
        self.assertTrue(self.gate.begin_submit(first['intent_id'])['submit_once'])
        self.gate.order_returned(first['intent_id'], 'ETHUSDT:101')
        self.assertEqual(self.reason(), 'SAME_PAIR_ALREADY_OWNED')

    # --- a live target OPEN -----------------------------------------------

    def live_gate(self):
        self.put_run('LIVE', account_gate_scope={'entry_mode': 'STRATEGY'})
        return self.make_gate(dynamic_policy(), 'LIVE')

    def test_live_open_with_a_matching_proof_reserves(self):
        self.live_gate()
        self.assertEqual(self.live_open(), 'PASS')

    def test_live_open_without_an_installed_check_waits(self):
        self.live_gate()
        self.gate.live_target_order_check = None
        self.assertEqual(self.live_open(), 'LIVE_TARGET_OPEN_UNVERIFIED')

    def test_target_that_is_not_a_live_open_waits_even_when_the_check_would_prove_it(self):
        self.live_gate()
        self.assertEqual(self.live_open(action='CLOSE'), 'LIVE_TARGET_OPEN_UNVERIFIED')
        body = self.body()
        body['position_plan']['live_target_order'] = ['OPEN']
        self.assertEqual(self.gate.reserve_intent(body)['reason'], 'LIVE_TARGET_OPEN_UNVERIFIED')

    def test_target_outside_a_live_gate_waits_even_when_the_check_would_prove_it(self):
        self.make_gate(dynamic_policy())
        self.assertEqual(self.live_open(), 'LIVE_TARGET_OPEN_UNVERIFIED')

    def test_proof_must_name_this_target_and_this_observation(self):
        self.live_gate()
        cases = {
            'other target': lambda body, obs: dict(target_order=dict(body['position_plan']['live_target_order'],
                                                                     amount='0.005'),
                                                   source_sha256=obs['source_sha256']),
            'other source': lambda body, obs: dict(target_order=body['position_plan']['live_target_order'],
                                                   source_sha256='1' * 64),
        }
        for name, proof in cases.items():
            with self.subTest(name):
                self.proofs = [proof]
                self.assertEqual(self.live_open(), 'LIVE_TARGET_OPEN_UNVERIFIED')

    def test_each_check_failure_has_its_own_wait(self):
        self.live_gate()
        cases = [
            (LiveTargetAccountFeeUnavailable('fee'), 'LIVE_TARGET_ACCOUNT_FEE_UNAVAILABLE'),
            (LiveTargetOpenRiskUnavailable('risk'), 'LIVE_TARGET_OPEN_RISK_UNAVAILABLE'),
            (KeyError('field'), 'LIVE_TARGET_OPEN_UNVERIFIED'),
            (sqlite3.OperationalError('locked'), 'LIVE_TARGET_OPEN_UNVERIFIED'),
        ]
        for error, expected in cases:
            with self.subTest(expected=expected, error=type(error).__name__):
                self.proofs = [error]
                self.assertEqual(self.live_open(), expected)

    # --- dynamic margin: the lesser of equity and available balance ------

    def test_dynamic_margin_may_use_exactly_the_available_balance(self):
        self.make_gate(dynamic_policy(), available_balance='6')
        self.assertEqual(self.reason(), 'PASS')

    def test_dynamic_margin_above_the_available_balance_is_refused(self):
        self.make_gate(dynamic_policy(), available_balance='5.99')
        self.assertEqual(self.reason(), 'INSUFFICIENT_AVAILABLE_BALANCE')

    def test_dynamic_margin_may_use_exactly_the_equity(self):
        self.make_gate(dynamic_policy(), equity='6')
        self.assertEqual(self.reason(), 'PASS')

    def test_dynamic_margin_above_the_equity_is_refused(self):
        self.make_gate(dynamic_policy(), equity='5.99')
        self.assertEqual(self.reason(), 'INSUFFICIENT_AVAILABLE_BALANCE')

    def test_dynamic_margin_counts_the_entry_fee(self):
        self.make_gate(dynamic_policy(), available_balance='6.12')
        self.assertEqual(self.reason(fee_rate='0.01'), 'PASS')

    def test_dynamic_margin_short_by_the_entry_fee_is_refused(self):
        self.make_gate(dynamic_policy(), available_balance='6.11')
        self.assertEqual(self.reason(fee_rate='0.01'), 'INSUFFICIENT_AVAILABLE_BALANCE')

    # --- legacy margin: the lesser of the total cap and equity ------------

    def test_legacy_margin_may_fill_the_total_cap_exactly(self):
        self.make_gate(dict(LEGACY_POLICY), position_margin='450')
        self.assertEqual(self.reason(), 'PASS')

    def test_legacy_margin_above_the_total_cap_is_refused(self):
        self.make_gate(dict(LEGACY_POLICY), position_margin='450.01')
        self.assertEqual(self.reason(), 'ACCOUNT_OR_PAIR_CAP')

    # A 100 USDT account that is 4% down: equity sits below the total cap
    # without reaching either loss halt.
    SMALL = dict(LEGACY_POLICY, capital_usdt='100', max_total_margin='100')

    def test_legacy_margin_may_fill_equity_below_the_cap_exactly(self):
        self.make_gate(dict(self.SMALL), equity='96', position_margin='46')
        self.assertEqual(self.reason(), 'PASS')

    def test_legacy_margin_above_equity_below_the_cap_is_refused(self):
        self.make_gate(dict(self.SMALL), equity='96', position_margin='46.01')
        self.assertEqual(self.reason(), 'ACCOUNT_OR_PAIR_CAP')


if __name__ == '__main__':
    unittest.main()
