"""An intent's order record moves only from the state and evidence it names.

AccountGate keeps one row per intent.  revalidate_unconsumed_permit only
rechecks a grant that is still SUBMITTING with no order; order_returned takes
one venue order id of 1 to 128 characters for a dispatched intent and never
changes it; unknown only marks a dispatched intent; observe_entry takes only
an original-entry receipt for this intent, at most 20 seconds old, that
names this row's order and pair, this reconciled observation and an
unfilled amount within the intent; and the incident request needs the
original adapter for the incident's own target.  Each case changes one
input while every other input stays valid.  Synthetic SQLite only; no key,
network or order.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sqlite3
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import AccountGate, GateError, encoded, stamp  # noqa: E402
from executor.position_policy import dynamic_policy  # noqa: E402

PAIR = 'ETH/USDT:USDT'
RUN, PACKAGE = 'run-writer', 'a' * 64
VERSION = 'c' * 40
SOURCE = 'd' * 64
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
ORDER = 'ETHUSDT:101'


class OrderRecordTransitions(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        self.now = NOW
        record = dict(run_id=RUN, package_sha256=PACKAGE, strategy_class='Fixture', mode='DRYRUN',
                      pairs=[PAIR], expires_at=stamp(NOW + timedelta(minutes=2)))
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
            c.execute('INSERT INTO runs VALUES (?,?,?,?)', (PACKAGE, RUN, 'RUNNING', encoded(record)))
        self.policy = dynamic_policy()
        self.gate = AccountGate(self.path, environment='TEST', exchange='binance', account_id='fixture',
                                policy=self.policy, clock=lambda: self.now)
        self.observe()
        self.serial = 0

    def observe(self, **change):
        self.gate.observe_account(dict(dict(environment='TEST', exchange='binance', account_id='fixture',
            source_kind='SIMULATOR_ALL_RUNS', source_sha256=SOURCE, observed_at=stamp(self.now), equity='500',
            position_margin='0', pair_notionals={}, unknown_orders=0, reconciled=True,
            execution_version=VERSION, available_balance='500', reflected_client_order_ids=[]), **change))

    def body(self):
        self.serial += 1
        client = f'qf-{self.serial}'
        plan = dict(leverage='2', notional='12', margin='6', policy=self.policy, price='2000',
                    stop_price='1900', liquidation_price='1000', side='long')
        return dict(intent_id=client, client_order_id=client, signal_id=f'signal-{self.serial}',
                    signal_at=stamp(self.now), run_id=RUN, package_sha256=PACKAGE, execution_version=VERSION,
                    strategy_id='Fixture', pair=PAIR, notional='12', leverage='2', position_plan=plan)

    def reserved(self):
        body = self.body()
        self.assertEqual(self.gate.reserve_intent(body)['state'], 'RESERVED')
        return body['intent_id']

    def submitting(self):
        intent = self.reserved()
        self.assertTrue(self.gate.begin_submit(intent)['submit_once'])
        return intent

    def known(self, order=ORDER):
        intent = self.submitting()
        self.gate.order_returned(intent, order)
        return intent

    def row(self, intent):
        with self.gate.tx() as c:
            return self.gate._row(c, intent)

    def set_column(self, intent, **columns):
        with self.gate.tx() as c:
            for name, value in columns.items():
                c.execute(f'UPDATE account_gate_intents SET {name}=? WHERE scope=? AND intent_id=?',
                          (value, self.gate.scope, intent))

    def refused(self, why, call, *args):
        with self.assertRaisesRegex(GateError, why):
            call(*args)

    # --- an unconsumed permit ---------------------------------------------

    def test_submitting_grant_without_an_order_is_rechecked(self):
        intent = self.submitting()
        self.assertEqual(self.gate.revalidate_unconsumed_permit(intent),
                         {'allowed': True, 'reason': 'PASS', 'reservation_held': True})

    def test_only_a_submitting_grant_without_an_order_is_rechecked(self):
        self.refused('unconsumed_original_permit_only', self.gate.revalidate_unconsumed_permit, 'qf-none')
        self.refused('unconsumed_original_permit_only', self.gate.revalidate_unconsumed_permit, self.reserved())

    def test_submitting_grant_that_already_has_an_order_is_not_rechecked(self):
        intent = self.submitting()
        self.set_column(intent, order_id=ORDER)
        self.refused('unconsumed_original_permit_only', self.gate.revalidate_unconsumed_permit, intent)

    # --- the returned order id --------------------------------------------

    def test_order_id_of_one_and_of_128_characters_is_kept(self):
        for order in ('X', 'X' * 128):
            with self.subTest(length=len(order)):
                intent = self.submitting()
                self.gate.order_returned(intent, order)
                row = self.row(intent)
                self.assertEqual((row['state'], row['order_id']), ('ORDER_KNOWN', order))
                self.set_column(intent, state='CLOSED')

    def test_order_id_that_is_empty_too_long_or_not_text_is_refused(self):
        intent = self.submitting()
        for order in ('', 'X' * 129, 101, None):
            with self.subTest(order=order if order is None or len(str(order)) < 10 else len(order)):
                self.refused('original_order_id_required', self.gate.order_returned, intent, order)
        self.assertEqual(self.row(intent)['state'], 'SUBMITTING')

    def test_order_id_needs_a_dispatched_intent(self):
        self.refused('order_not_dispatched', self.gate.order_returned, 'qf-none', ORDER)
        self.refused('order_not_dispatched', self.gate.order_returned, self.reserved(), ORDER)

    def test_returned_order_id_never_changes(self):
        intent = self.known()
        self.gate.order_returned(intent, ORDER)
        self.refused('original_order_id_changed', self.gate.order_returned, intent, 'ETHUSDT:102')
        self.gate.unknown(intent)
        self.gate.order_returned(intent, ORDER)
        self.assertEqual(self.row(intent)['order_id'], ORDER)

    # --- an unknown order -------------------------------------------------

    def test_unknown_needs_a_dispatched_intent(self):
        self.refused('unknown_without_dispatch', self.gate.unknown, 'qf-none')
        self.refused('unknown_without_dispatch', self.gate.unknown, self.reserved())

    def test_dispatched_intent_can_be_marked_unknown(self):
        intent = self.submitting()
        self.gate.unknown(intent)
        self.assertEqual(self.row(intent)['state'], 'UNKNOWN')

    # --- the original entry receipt ---------------------------------------

    def receipt(self, intent, **change):
        return dict(dict(source='ORIGINAL_ENTRY_EXPOSURE', source_sha256=SOURCE, intent_id=intent,
                         order_id=ORDER, pair=PAIR, observed_at=stamp(self.now), unfilled_notional='0'), **change)

    def test_receipt_for_this_known_order_is_kept(self):
        for order, unfilled in (('ETHUSDT:201', '0'), ('ETHUSDT:202', '12')):
            with self.subTest(unfilled=unfilled):
                intent = self.known(order)
                self.gate.observe_entry(intent, self.receipt(intent, order_id=order, unfilled_notional=unfilled))
                self.assertEqual(self.row(intent)['receipt']['unfilled_notional'], unfilled)
                self.set_column(intent, state='CLOSED')

    def test_receipt_may_be_twenty_seconds_old_but_no_older_and_not_from_the_future(self):
        intent = self.known()
        self.gate.observe_entry(intent, self.receipt(intent, observed_at=stamp(self.now - timedelta(seconds=20))))
        for at in (self.now - timedelta(seconds=21), self.now + timedelta(seconds=1)):
            with self.subTest(at=stamp(at)):
                self.refused('original_entry_exposure_required', self.gate.observe_entry, intent,
                             self.receipt(intent, observed_at=stamp(at)))

    def test_receipt_of_the_wrong_shape_or_origin_is_refused(self):
        intent = self.known()
        good = self.receipt(intent)
        extra = dict(good, note='x')
        short = dict(good)
        short.pop('pair')
        cases = {
            'not a record': list(good.items()),
            'extra field': extra,
            'missing field': short,
            'other source': dict(good, source='OTHER_EXPOSURE'),
            'other intent': dict(good, intent_id='qf-other'),
            'source not a digest': dict(good, source_sha256='D' * 64),
        }
        for name, receipt in cases.items():
            with self.subTest(name):
                self.refused('original_entry_exposure_required', self.gate.observe_entry, intent, receipt)
        self.assertIsNone(self.row(intent)['receipt'])

    def test_receipt_must_bind_this_row_and_this_observation(self):
        intent = self.known()
        cases = {
            'other order': self.receipt(intent, order_id='ETHUSDT:102'),
            'other pair': self.receipt(intent, pair='BTC/USDT:USDT'),
            'other observation': self.receipt(intent, source_sha256='1' * 64),
            'negative unfilled': self.receipt(intent, unfilled_notional='-0.01'),
            'unfilled above the intent': self.receipt(intent, unfilled_notional='12.01'),
        }
        for name, receipt in cases.items():
            with self.subTest(name):
                self.refused('entry_exposure_original_binding', self.gate.observe_entry, intent, receipt)
        self.assertIsNone(self.row(intent)['receipt'])

    def test_receipt_needs_a_known_order(self):
        self.refused('entry_exposure_original_binding', self.gate.observe_entry, 'qf-none', self.receipt('qf-none'))
        intent = self.submitting()
        self.refused('entry_exposure_original_binding', self.gate.observe_entry, intent, self.receipt(intent))

    def test_receipt_needs_a_reconciled_observation(self):
        intent = self.known()
        self.now += timedelta(seconds=1)
        self.observe(reconciled=False)
        self.refused('entry_exposure_original_binding', self.gate.observe_entry, intent, self.receipt(intent))

    # --- the incident request adapter -------------------------------------

    def adapter(self, **change):
        return SimpleNamespace(**dict(dict(gate=self.gate, incident=self.gate.incident,
                                           consumer=SimpleNamespace(db=self.path)), **change))

    def test_incident_request_needs_an_incident(self):
        intent = self.body()
        self.refused('incident_batch_original_adapter_only', self.gate.authorize_incident_request,
                     intent, self.adapter(), {'new_entries_allowed': True}, None, None)

    def test_incident_request_needs_the_original_adapter_for_its_own_target(self):
        target = self.body()
        self.gate.incident = SimpleNamespace(target=target)
        closed = {'new_entries_allowed': False}
        # With the original adapter, the request reaches the control check.
        self.refused('incident_batch_original_control_closed', self.gate.authorize_incident_request,
                     target, self.adapter(), closed, None, None)
        other_gate = AccountGate(self.path, environment='TEST', exchange='binance', account_id='other',
                                 policy=self.policy, clock=lambda: self.now)
        cases = {
            'other gate': (target, self.adapter(gate=other_gate)),
            'other incident': (target, self.adapter(incident=SimpleNamespace(target=target))),
            'other consumer': (target, self.adapter(consumer=SimpleNamespace(db=self.path.with_name('x.sqlite3')))),
            'other intent': (self.body(), self.adapter()),
        }
        for name, (intent, adapter) in cases.items():
            with self.subTest(name):
                self.refused('incident_batch_original_adapter_only', self.gate.authorize_incident_request,
                             intent, adapter, closed, None, None)

    def test_incident_request_needs_open_control(self):
        target = self.body()
        self.gate.incident = SimpleNamespace(target=target)
        for control in ({'new_entries_allowed': 'yes'}, {'new_entries_allowed': True, 'capacity_blocker': 'full'}):
            with self.subTest(control=control):
                self.refused('incident_batch_original_control_closed', self.gate.authorize_incident_request,
                             target, self.adapter(), control, None, None)


if __name__ == '__main__':
    unittest.main()
