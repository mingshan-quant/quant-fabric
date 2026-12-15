"""Binding tests for signed net-order pricing and projection in LiveAccountRoot.

Pins each refusal in _signed_entry_bracket, _priced_open_entry,
offer_priced_rule_net_order and project_rule_net_order, one condition at a
time, plus the edges of their time windows.
"""
import json
import sqlite3
import sys
import unittest
from base64 import b64encode
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.account_native_client as client_module  # noqa: E402
import executor.live_account_v1 as L  # noqa: E402
import executor.position_policy as position_policy  # noqa: E402
from executor.account_gate_v1 import digest, encoded, stamp  # noqa: E402
from producer.contract_v1 import ContractError, sha256  # noqa: E402

NOW = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
PAIR = 'BTC/USDT:USDT'
Root = L.LiveAccountRoot


class SignedEntryBracket(unittest.TestCase):
    def source(self, raw=b'[{"brackets": [{"notionalCap": 5.5}]}]', **over):
        value = {'endpoint': '/fapi/v1/leverageBracket', 'body_base64': b64encode(raw).decode(),
                 'bytes': len(raw), 'sha256': sha256(raw), 'received_at': stamp(NOW - timedelta(seconds=5))}
        value.update(over)
        return value

    def test_accepts_signed_bracket_and_unwraps_single_list(self):
        value = Root._signed_entry_bracket(self.source(), NOW)
        self.assertEqual(value, {'brackets': [{'notionalCap': Decimal('5.5')}]})
        raw = b'{"a": 1}'
        self.assertEqual(Root._signed_entry_bracket(self.source(raw), NOW), {'a': 1})

    def test_each_source_mismatch_alone_is_refused(self):
        cases = {'endpoint': dict(endpoint='/fapi/v1/commissionRate'), 'bytes': dict(bytes=3),
                 'sha256': dict(sha256='0' * 64), 'future': dict(received_at=stamp(NOW + timedelta(milliseconds=1))),
                 'old': dict(received_at=stamp(NOW - timedelta(seconds=20, milliseconds=1)))}
        for name, over in cases.items():
            with self.subTest(name):
                with self.assertRaisesRegex(ContractError, 'live_net_entry_bracket_source'):
                    Root._signed_entry_bracket(self.source(**over), NOW)

    def test_age_window_edges_are_inclusive(self):
        for age in (timedelta(0), timedelta(seconds=20)):
            with self.subTest(age=age):
                Root._signed_entry_bracket(self.source(received_at=stamp(NOW - age)), NOW)


class PricedOpenEntry(unittest.TestCase):
    def setUp(self):
        self.root = Root.__new__(Root)
        self.root.cfg = {'entry_sizing': 'VENUE_MINIMUM'}
        self.root.record = {}
        self.root.gate = SimpleNamespace(scope='S')
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE live_rule_validation_inputs(scope,run_id,validation_sha256,body)')
        self.proof = {'pairs': {PAIR: {'stoploss': '-0.05'}}}
        self.pin = digest(self.proof)
        self.store(dict(self.proof, validation_sha256=self.pin))
        self.dynamic = True
        self.calls = {}

    def store(self, body):
        self.db.execute('DELETE FROM live_rule_validation_inputs')
        self.db.execute('INSERT INTO live_rule_validation_inputs VALUES(?,?,?,?)',
                        ('S', 'r', self.pin, json.dumps(body)))

    def run_entry(self, initial_stop=None):
        def risk(offer, *, bracket, stoploss, price_tick, fee_rate):
            self.calls.update(bracket=bracket, stoploss=stoploss, price_tick=price_tick, fee=fee_rate)
            return {'risk': 1}

        with patch.object(L, 'is_dynamic', lambda cfg: self.dynamic), \
                patch.object(position_policy, 'live_target_open_risk', risk), \
                patch.object(Root, '_check_target_account_fee', staticmethod(lambda o, s, now: {'fee_rate': '0.0004'})), \
                patch.object(Root, '_signed_entry_bracket', staticmethod(lambda s, now: ('bracket', s))), \
                patch.object(Root, '_priced_entry_plan', lambda s, plan, offer, fee, risk: ('plan', fee, risk)):
            return self.root._priced_open_entry(
                self.db, {'validation_basis_sha256': self.pin, 'run_id': 'r'}, {'pair': PAIR},
                {'market': {'price_tick': '0.1'}}, {'commission': 'c', 'bracket': 'b'}, NOW,
                initial_stop=initial_stop)

    def test_prices_with_stored_stop(self):
        self.assertEqual(self.run_entry(), ('plan', '0.0004', {'risk': 1}))
        self.assertEqual(self.calls, {'bracket': ('bracket', 'b'), 'stoploss': '-0.05',
                                      'price_tick': '0.1', 'fee': '0.0004'})

    def test_each_scope_condition_alone_is_refused(self):
        for name in ('sizing', 'commission read', 'fixed'):
            with self.subTest(name):
                self.setUp()
                if name == 'sizing':
                    self.root.cfg['entry_sizing'] = 'ALLOCATION'
                elif name == 'commission read':
                    self.root.record['execution_commission_read'] = {}
                else:
                    self.dynamic = False
                with self.assertRaisesRegex(ContractError, 'live_net_open_risk_scope'):
                    self.run_entry()

    def test_changed_validation_original_is_refused(self):
        for name, body in (('pin', dict(self.proof, validation_sha256='0' * 64)),
                           ('body', dict(self.proof, pairs={}, validation_sha256=self.pin))):
            with self.subTest(name):
                self.store(body)
                with self.assertRaisesRegex(ContractError, 'live_net_worker_validation_original_changed'):
                    self.run_entry()

    def test_initial_stop_must_be_inside_minus_one_and_zero(self):
        for stop in ('-1', '0', '0.01', '-1.5'):
            with self.subTest(stop=stop):
                self.proof['pairs'] = {}
                self.pin = digest(self.proof)
                self.store(dict(self.proof, validation_sha256=self.pin))
                with self.assertRaisesRegex(ContractError, 'live_net_pricing_initial_stoploss_changed'):
                    self.run_entry(initial_stop=stop)
        self.run_entry(initial_stop='-0.999')
        self.assertEqual(self.calls['stoploss'], '-0.999')

    def test_initial_stop_must_match_stored_stop(self):
        with self.assertRaisesRegex(ContractError, 'live_net_pricing_initial_stoploss_changed'):
            self.run_entry(initial_stop='-0.06')
        self.run_entry(initial_stop='-0.050')
        self.assertEqual(self.calls['stoploss'], '-0.050')

    def test_missing_stop_is_refused(self):
        self.proof['pairs'] = {}
        self.pin = digest(self.proof)
        self.store(dict(self.proof, validation_sha256=self.pin))
        with self.assertRaisesRegex(ContractError, 'live_net_open_risk_scope'):
            self.run_entry()


class OfferPricedNetOrder(unittest.TestCase):
    def setUp(self):
        self.root = Root.__new__(Root)
        self.root.cfg = {'entry_sizing': 'VENUE_MINIMUM', 'credentials_file': 'c', 'credentials_identity': 'i'}
        self.root.record = {}
        self.root.clock = lambda: NOW
        self.enabled = True
        self.dynamic = True
        self.reads = []
        reader = SimpleNamespace(sources=[])

        def commission(symbol, timeout):
            self.reads.append(('commission', symbol))
            return {'sources': [{'endpoint': '/fapi/v1/commissionRate'}]}

        def read(endpoint, params, timeout):
            self.reads.append((endpoint, params))
            reader.sources.append({'endpoint': endpoint})

        reader.commission, reader.read = commission, read
        self.root.reader_factory = lambda *a, **k: reader
        self.retained = []

    def offer(self, *, control=None, request=None, result=None):
        control = dict({'live_rule_execution': 'SIGNED_NET_TARGET_V1', 'new_entries_allowed': True}, **(control or {}))
        request = dict({'valid_until': stamp(NOW + timedelta(seconds=1)), 'delta': {'state': 'OPEN'},
                        'pair': PAIR, 'quote': 'q', 'leverage': '2'}, **(request or {}))
        result = {'state': 'SDK_QUANTITY_VERIFIED', 'quantity_sha256': 'qs'} if result is None else result

        def retain(s, snapshot, control, plan, pair, **kw):
            self.retained.append((plan, pair, kw))
            return 'offer'

        with patch.object(L, 'is_dynamic', lambda cfg: self.dynamic), \
                patch.object(Root, 'enabled', lambda s: self.enabled), \
                patch.object(Root, 'prepare_rule_net_targets', lambda s, snap, c, loaded: 'plan'), \
                patch.object(Root, 'retain_rule_net_order', retain):
            return self.root.offer_priced_rule_net_order({}, control, 'loaded', request, result)

    def test_open_reads_commission_and_bracket(self):
        self.assertEqual(self.offer(), 'offer')
        self.assertEqual(self.reads, [('commission', 'BTCUSDT'), ('/fapi/v1/leverageBracket', {'symbol': 'BTCUSDT'})])
        plan, pair, kw = self.retained[0]
        self.assertEqual((plan, pair), ('plan', PAIR))
        self.assertEqual(kw['priced'][1], 'qs')
        self.assertEqual(kw['entry_sources'], {'commission': {'endpoint': '/fapi/v1/commissionRate'},
                                               'bracket': {'endpoint': '/fapi/v1/leverageBracket'}})

    def test_each_outer_condition_alone_refuses(self):
        cases = {'execution': dict(control={'live_rule_execution': None}),
                 'result state': dict(result={'state': 'SDK_QUANTITY_UNVERIFIED', 'quantity_sha256': 'qs'}),
                 'no result': dict(result={}),
                 'expired': dict(request={'valid_until': stamp(NOW)})}
        for name, kw in cases.items():
            with self.subTest(name):
                self.setUp()
                self.assertIsNone(self.offer(**kw))
                self.assertEqual(self.reads, [])

    def test_each_entry_condition_alone_refuses_open_and_add(self):
        for state in ('OPEN', 'ADD'):
            for name in ('entries', 'disabled', 'fixed', 'sizing', 'commission read'):
                with self.subTest(state=state, condition=name):
                    self.setUp()
                    control = {}
                    if name == 'entries':
                        control['new_entries_allowed'] = False
                    elif name == 'disabled':
                        self.enabled = False
                    elif name == 'fixed':
                        self.dynamic = False
                    elif name == 'sizing':
                        self.root.cfg['entry_sizing'] = 'ALLOCATION'
                    else:
                        self.root.record['execution_commission_read'] = {}
                    self.assertIsNone(self.offer(control=control, request={'delta': {'state': state}}))
                    self.assertEqual(self.reads, [])

    def test_exit_needs_no_entry_evidence(self):
        self.enabled = False
        self.assertEqual(self.offer(control={'new_entries_allowed': False}, request={'delta': {'state': 'CLOSE'}}),
                         'offer')
        self.assertEqual(self.reads, [])
        self.assertIsNone(self.retained[0][2]['entry_sources'])


class ProjectNetOrder(unittest.TestCase):
    def setUp(self):
        self.root = Root.__new__(Root)
        self.root.clock = lambda: NOW
        self.root.reconciled = True
        self.root.record = {'run_id': 'r', 'package_sha256': 'pk'}
        self.root.venue_source_sha256 = 'v'
        self.root.venue = {'quantities': {PAIR: '0'}, 'open_orders': []}
        self.root.gate = SimpleNamespace(scope='S')
        self.root.base = Path('/nonexistent')
        self.root.owner = 0
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE live_rule_net_order_offers(scope,client_id,order_sha256,body,source)')

        @contextmanager
        def connect():
            yield self.db
        self.root.consumer = SimpleNamespace(connect=connect)
        self.order = {'revision_sha256': 'rev', 'reduce_only': False, 'signal_at': stamp(NOW - timedelta(minutes=1)),
                      'valid_until': stamp(NOW + timedelta(minutes=1)), 'run_id': 'r', 'writer_package_sha256': 'pk',
                      'pair': PAIR, 'position_quantity': '0', 'client_order_id': 'c1'}
        self.entry = {'e': 1}
        self.control = {'live_rule_revision_sha256': 'rev', 'reconciliation': 'PASS', 'new_entries_allowed': True,
                        'snapshot_sha256': 's', 'live_venue': {'source_sha256': 'v'},
                        'live_target_order': 'old', 'live_target_entry': 'old'}
        self.current = True
        self.deadline = NOW + timedelta(hours=1)

    def store(self, order=None, entry='same'):
        order = self.order if order is None else order
        self.db.execute('INSERT INTO live_rule_net_order_offers VALUES(?,?,?,?,?)',
                        ('S', 'c1', digest(order), encoded(order),
                         json.dumps({'entry': self.entry if entry == 'same' else entry})))

    def project(self, proposal=None):
        proposal = {'live_target_order': self.order, 'live_target_entry': self.entry} if proposal is None else proposal
        with patch.object(Root, '_pricing_revision_current', lambda s, c, run, rev: self.current), \
                patch.object(client_module, 'net_entry_deadline', lambda *a: self.deadline):
            return self.root.project_rule_net_order({'snapshot_sha256': 's'}, dict(self.control), proposal)

    def assertWithdrawn(self, projected):
        self.assertEqual(projected['live_rule_execution'], 'SIGNED_NET_TARGET_V1')
        self.assertNotIn('live_target_order', projected)
        self.assertNotIn('live_target_entry', projected)

    def test_publishes_order_and_entry(self):
        self.store()
        projected = self.project()
        self.assertEqual(projected['live_target_order'], self.order)
        self.assertEqual(projected['live_target_entry'], self.entry)

    def test_each_guard_alone_withdraws(self):
        cases = {
            'no order': lambda: {'live_target_order': None},
            'revision': lambda: self.control.update(live_rule_revision_sha256='other'),
            'reconciliation': lambda: self.control.update(reconciliation='UNKNOWN_OR_FAILED'),
            'unreconciled': lambda: setattr(self.root, 'reconciled', False),
            'retirement': lambda: self.control.update(live_retirement={'x': 1}),
            'retirement hold': lambda: self.control.update(live_retirement_hold=True),
            'retirement error': lambda: self.control.update(live_retirement_error='e'),
            'entries closed': lambda: self.control.update(new_entries_allowed=False),
            'before signal': lambda: self.order.update(signal_at=stamp(NOW + timedelta(milliseconds=1))),
            'at valid_until': lambda: self.order.update(valid_until=stamp(NOW)),
            'run': lambda: self.order.update(run_id='other'),
            'package': lambda: self.order.update(writer_package_sha256='other'),
            'snapshot': lambda: self.control.update(snapshot_sha256='other'),
            'venue source': lambda: self.control['live_venue'].update(source_sha256='other'),
            'quantity': lambda: self.order.update(position_quantity='0.001'),
            'open order': lambda: self.root.venue['open_orders'].append({'symbol': 'BTCUSDT'}),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                self.store()
                proposal = change()
                self.assertWithdrawn(self.project(proposal if isinstance(proposal, dict) else None))

    def test_window_starts_at_signal_and_other_pair_orders_pass(self):
        self.order['signal_at'] = stamp(NOW)
        self.root.venue['open_orders'].append({'symbol': 'ETHUSDT'})
        self.store()
        self.assertEqual(self.project()['live_target_order'], self.order)

    def test_reduce_only_skips_entry_checks(self):
        self.order['reduce_only'] = True
        self.control['new_entries_allowed'] = False
        self.deadline = NOW
        self.store(entry=None)
        projected = self.project({'live_target_order': self.order})
        self.assertEqual(projected['live_target_order'], self.order)
        self.assertNotIn('live_target_entry', projected)

    def test_stale_pricing_revision_withdraws(self):
        self.current = False
        self.store()
        self.assertWithdrawn(self.project())

    def test_changed_or_missing_offer_bytes_are_refused(self):
        with self.assertRaisesRegex(ContractError, 'live_net_offer_original_bytes_changed'):
            self.project()
        self.store(order=dict(self.order, position_quantity='1'))
        with self.assertRaisesRegex(ContractError, 'live_net_offer_original_bytes_changed'):
            self.project()

    def test_entry_must_match_and_beat_deadline(self):
        for name in ('no entry', 'other entry', 'at deadline'):
            with self.subTest(name):
                self.setUp()
                if name == 'no entry':
                    self.store(entry=None)
                    self.assertWithdrawn(self.project({'live_target_order': self.order, 'live_target_entry': None}))
                    continue
                self.store()
                if name == 'other entry':
                    self.assertWithdrawn(self.project({'live_target_order': self.order, 'live_target_entry': {'e': 2}}))
                else:
                    self.deadline = NOW
                    self.assertWithdrawn(self.project())


if __name__ == '__main__':
    unittest.main()
