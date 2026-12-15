"""A worker's net-target quantity is accepted only when it binds to the frozen request.

LiveAccountRoot.verify_rule_net_pricing reads the guardian heartbeat and the
worker's priced-target proof, replays the lot against the retained public
limit, checks both market source files, and records the result next to the
frozen pricing request.  Each check here is broken alone while every other
input stays valid, so a check that silently stops binding shows up as a
verified quantity that should have been refused.

The replay itself and the endorsement step are stand-ins; the gate database is
a small in-memory sqlite with the real publication, run and pricing tables.
"""
import inspect
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import digest, encoded, stamp  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from producer.contract_v1 import ContractError, sha256  # noqa: E402

# The interface that passes priced=(disposition, pin) to the endorsement step
# also reports endorsed_quantity_sha256 (#1331); with it, the key is required.
REPORTS_ENDORSED = 'priced' in inspect.signature(LiveAccountRoot.require_decision_endorsed).parameters

PAIR = 'ETH/USDT:USDT'
RUN, SCOPE, TICKS = 'run-1', 'scope-a', 4242
REV, DECISION = '1' * 64, '2' * 64
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
SOURCE, METADATA = b'{"limit":"source"}', b'{"limit":"metadata"}'


def at(seconds):
    return stamp(NOW + timedelta(seconds=seconds))


class VerifyRuleNetPricing(unittest.TestCase):

    def setUp(self, *, timed=False, initial=False):
        self.clock = NOW
        self.advance = None
        self.disposition = 'READY'
        self.lot = {'amount': '0.002', 'minimum_amount': '0.002'}
        self.stop = '-0.05'
        self.control = {'run_id': RUN, 'new_entries_allowed': True}
        self.protected = None
        self.sources = {sha256(SOURCE): SOURCE, sha256(METADATA): METADATA}
        self.loaded = {'run_id': RUN, 'process_start_ticks': TICKS}
        quote = {'pair': PAIR, 'side': 'buy', 'rate': '2000', 'valid_until': at(30),
                 'source_sha256': sha256(SOURCE), 'metadata_sha256': sha256(METADATA)}
        body = {'run_id': RUN, 'revision_sha256': REV, 'decision_sha256': DECISION, 'pair': PAIR,
                'delta': {'state': 'OPEN', 'trade_id': None, 'residual_quantity': '0.002'},
                'quote': quote, 'leverage': '1', 'valid_until': at(30)}
        if timed:
            body['timed_exit'] = {'kind': 'horizon'}
        if initial:
            body['initial_minimum'] = True
        self.request = dict(body, pricing_sha256=digest(body))
        self.build_proof()
        self.heartbeat = {'run_id': RUN, 'process_start_ticks': TICKS, 'at': at(-5),
                          'live_rule_inputs': self.inputs(timed)}

        self.gate_db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.gate_db.close)
        self.gate_db.executescript('''
            CREATE TABLE runs(run_id TEXT, status TEXT);
            CREATE TABLE live_rule_publications(scope TEXT, run_id TEXT, revision INTEGER, revision_sha256 TEXT);
            CREATE TABLE live_rule_pricing_requests(scope TEXT, run_id TEXT, decision_sha256 TEXT, pair TEXT,
                                                    pricing_sha256 TEXT, body TEXT,
                                                    PRIMARY KEY(scope,run_id,pricing_sha256));
            CREATE TABLE live_rule_pricing_results(scope TEXT, run_id TEXT, pricing_sha256 TEXT, state TEXT,
                                                   body BLOB, PRIMARY KEY(scope,run_id,pricing_sha256));
        ''')
        self.gate_db.execute('INSERT INTO runs VALUES (?,?)', (RUN, 'RUNNING'))
        self.gate_db.execute('INSERT INTO live_rule_publications VALUES (?,?,?,?)', (SCOPE, RUN, 3, REV))
        self.freeze(self.request)

        @contextmanager
        def tx():
            yield self.gate_db

        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.record = {'run_id': RUN}
        account.gate = SimpleNamespace(scope=SCOPE, tx=tx)
        account.consumer = SimpleNamespace(directory=work.name)
        account.base = Path(work.name)
        account.owner = 0
        account.uid = 65532
        account.clock = lambda: self.clock
        account.require_decision_endorsed = Mock()
        self.account = account

        for target, value in (
                ('executor.position_policy.replay_live_limit_lot', Mock(side_effect=self.replay)),):
            started = patch(target, value)
            started.start()
            self.addCleanup(started.stop)
        for name, value in (('read_fixed', Mock(side_effect=self.read_fixed)),
                            ('read_fixed_bytes', Mock(side_effect=self.read_fixed_bytes))):
            started = patch.object(L, name, value)
            started.start()
            self.addCleanup(started.stop)

    def inputs(self, timed):
        receipt = {'quantity_sha256': self.pin, 'state': 'READY'}
        if timed:
            return {'revision_sha256': REV, 'native_timed_target_pricing': receipt}
        return {'decision': {'decision_sha256': DECISION, 'native_target_pricing': receipt}}

    def receipt(self):
        inputs = self.heartbeat['live_rule_inputs']
        if 'decision' in inputs:
            return inputs['decision']['native_target_pricing']
        return inputs['native_timed_target_pricing']

    def build_proof(self, **extra):
        scope = {key: self.request[key] for key in ('run_id', 'revision_sha256', 'decision_sha256',
                                                    'pricing_sha256')}
        scope['process_start_ticks'] = TICKS
        if self.request.get('initial_minimum') is True:
            scope['initial_stoploss'] = self.stop
        self.pin = digest(dict(scope, quantity=self.lot))
        self.proof = dict(scope, quantity=self.lot, quantity_sha256=self.pin, **extra)
        self.raw = encoded(self.proof).encode()

    def freeze(self, request):
        self.gate_db.execute('DELETE FROM live_rule_pricing_requests')
        self.gate_db.execute('INSERT INTO live_rule_pricing_requests VALUES (?,?,?,?,?,?)',
                             (SCOPE, RUN, DECISION, PAIR, request['pricing_sha256'], encoded(request)))

    def replay(self, lot, delta, quote, leverage, *, initial_minimum):
        self.replayed = (lot, delta, quote, leverage, initial_minimum)
        if isinstance(self.disposition, Exception):
            raise self.disposition
        return self.disposition

    def read_fixed(self, path, owner, limit):
        if path.name == 'guardian_heartbeat.json':
            self.assertEqual(owner, 65532)
            return self.heartbeat
        self.assertEqual(path.name, 'entry_gate.json')
        self.assertEqual(owner, 0)
        if self.advance is not None:
            self.clock = self.advance
        return self.protected if self.protected is not None else self.control

    def read_fixed_bytes(self, path, owner, limit):
        if path.name == 'live_rule_priced_target.json':
            self.assertEqual(owner, 65532)
            return self.raw
        self.assertEqual(owner, 0)
        self.assertTrue(path.name.endswith('.limit-market.json'))
        self.assertEqual(path.parent.name, 'live_sources')
        return self.sources[path.name[:64]]

    def verify(self):
        return self.account.verify_rule_net_pricing(self.control, self.loaded, self.request)

    def results(self):
        return self.gate_db.execute('SELECT state FROM live_rule_pricing_results').fetchall()

    def assertVerified(self, result, state, archived_pin):
        """One verify result, checked field by field.

        quantity_sha256 names the archived original. The interface that endorses
        with priced= must also report the current generation's pin, and both
        must be this proof's pin; an older interface may report it or not.
        """
        self.assertEqual(result['state'], state)
        self.assertEqual(result['quantity_sha256'], archived_pin)
        if REPORTS_ENDORSED:
            self.assertEqual(result['endorsed_quantity_sha256'], self.pin)
            disposition = 'READY' if state == 'SDK_QUANTITY_VERIFIED' else state
            self.assertEqual(self.account.require_decision_endorsed.call_args.kwargs['priced'],
                             (disposition, self.pin))
        elif 'endorsed_quantity_sha256' in result:
            self.assertEqual(result['endorsed_quantity_sha256'], self.pin)

    def archive(self):
        return self.gate_db.execute('SELECT state, body FROM live_rule_pricing_results').fetchall()

    def assertRefused(self, error=None):
        if error is None:
            self.assertIsNone(self.verify())
        else:
            with self.assertRaisesRegex(ContractError, error):
                self.verify()
        self.assertEqual(self.results(), [])

    def test_accepts_bound_quantity_and_records_it(self):
        self.assertVerified(self.verify(), 'SDK_QUANTITY_VERIFIED', self.pin)
        self.assertEqual(self.archive(), [('READY', self.raw)])
        self.assertEqual(self.replayed, (self.lot, self.request['delta'], self.request['quote'], '1', False))
        args = self.account.require_decision_endorsed.call_args.args
        self.assertEqual(args[:2], (self.loaded, self.request))
        # The same result can be verified again without changing the stored row.
        self.assertEqual(self.verify()['state'], 'SDK_QUANTITY_VERIFIED')
        self.assertEqual(self.results(), [('READY',)])

    def test_non_ready_disposition_is_returned_as_is(self):
        self.disposition = 'BELOW_MINIMUM'
        self.receipt()['state'] = 'BELOW_MINIMUM'
        self.assertVerified(self.verify(), 'BELOW_MINIMUM', self.pin)
        self.assertEqual(self.archive(), [('BELOW_MINIMUM', self.raw)])

    def test_heartbeat_must_belong_to_this_process(self):
        for key, value in (('run_id', 'run-2'), ('process_start_ticks', TICKS + 1)):
            with self.subTest(key=key):
                self.setUp()
                self.heartbeat[key] = value
                self.assertRefused()

    def test_heartbeat_age_window(self):
        for age, accepted in ((-1, False), (0, True), (20, True), (21, False)):
            with self.subTest(age=age):
                self.setUp()
                self.heartbeat['at'] = at(-age)
                if accepted:
                    self.assertEqual(self.verify()['state'], 'SDK_QUANTITY_VERIFIED')
                else:
                    self.assertRefused()

    def test_request_must_still_be_valid(self):
        for offset, accepted in ((-1, True), (0, False), (1, False)):
            with self.subTest(offset=offset):
                self.setUp()
                self.clock = NOW + timedelta(seconds=30 + offset)
                self.heartbeat['at'] = stamp(self.clock - timedelta(seconds=1))
                if accepted:
                    self.assertEqual(self.verify()['state'], 'SDK_QUANTITY_VERIFIED')
                else:
                    self.assertRefused()

    def test_untimed_receipt_must_match_this_decision(self):
        for change in ('decision', 'receipt', 'pin'):
            with self.subTest(change=change):
                self.setUp()
                decision = self.heartbeat['live_rule_inputs']['decision']
                if change == 'decision':
                    decision['decision_sha256'] = '9' * 64
                elif change == 'receipt':
                    del decision['native_target_pricing']
                else:
                    decision['native_target_pricing']['quantity_sha256'] = ''
                self.assertRefused()
        self.setUp()
        # A timed receipt alone does not price an untimed request.
        self.heartbeat['live_rule_inputs']['native_timed_target_pricing'] = dict(self.receipt())
        del self.heartbeat['live_rule_inputs']['decision']
        self.assertRefused()

    def test_timed_receipt_must_match_this_revision(self):
        self.setUp(timed=True)
        self.assertEqual(self.verify()['state'], 'SDK_QUANTITY_VERIFIED')
        for change in ('revision', 'receipt'):
            with self.subTest(change=change):
                self.setUp(timed=True)
                inputs = self.heartbeat['live_rule_inputs']
                if change == 'revision':
                    inputs['revision_sha256'] = '9' * 64
                else:
                    inputs['decision'] = {'decision_sha256': DECISION, 'native_target_pricing': self.receipt()}
                    del inputs['native_timed_target_pricing']
                self.assertRefused()

    def test_proof_must_be_for_this_request_and_receipt(self):
        for key in ('pricing_sha256', 'quantity_sha256'):
            with self.subTest(key=key):
                self.setUp()
                self.proof[key] = '9' * 64
                self.raw = encoded(self.proof).encode()
                self.assertRefused()
        self.setUp()
        self.receipt()['quantity_sha256'] = '9' * 64
        self.assertRefused()

    def test_replay_failure_is_a_quantity_change(self):
        for error in (KeyError('amount'), ValueError('x'), TypeError('x'), ArithmeticError('x')):
            with self.subTest(error=type(error).__name__):
                self.setUp()
                self.disposition = error
                self.assertRefused('live_net_pricing_quantity_changed')

    def test_proof_bytes_and_pin_must_bind(self):
        changes = {
            'extra key': lambda: self.build_proof(note='x'),
            'other ticks': lambda: (self.proof.__setitem__('process_start_ticks', TICKS + 1),
                                    setattr(self, 'raw', encoded(self.proof).encode())),
            'other bytes': lambda: setattr(self, 'raw', json.dumps(self.proof, indent=1).encode()),
            'other pin': lambda: self.receipt_and_proof_pin('8' * 64),
            'other state': lambda: self.receipt().__setitem__('state', 'BELOW_MINIMUM'),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                self.assertRefused('live_net_pricing_quantity_changed')

    def receipt_and_proof_pin(self, pin):
        self.proof['quantity_sha256'] = pin
        self.receipt()['quantity_sha256'] = pin
        self.raw = encoded(self.proof).encode()

    def test_initial_minimum_binds_stoploss(self):
        self.setUp(initial=True)
        self.assertEqual(self.verify()['state'], 'SDK_QUANTITY_VERIFIED')
        self.assertIs(self.replayed[-1], True)
        for stop in ('-0.9999', '-0.0001'):
            with self.subTest(stop=stop):
                self.setUp(initial=True)
                self.stop = stop
                self.build_proof()
                self.receipt()['quantity_sha256'] = self.pin
                self.assertEqual(self.verify()['state'], 'SDK_QUANTITY_VERIFIED')
        for stop in ('-1', '0', '0.05', -0.05, None):
            with self.subTest(stop=stop):
                self.setUp(initial=True)
                self.stop = stop
                self.build_proof()
                self.receipt()['quantity_sha256'] = self.pin
                self.assertRefused('live_net_pricing_initial_stoploss_changed')
        self.setUp(initial=True)
        # The stoploss is part of the bound scope, not an optional field.
        del self.proof['initial_stoploss']
        self.raw = encoded(self.proof).encode()
        self.assertRefused('live_net_pricing_initial_stoploss_changed')

    def test_untimed_proof_carrying_a_stoploss_is_refused(self):
        # Without initial_minimum the stoploss is not part of the scope, so a proof that carries it is refused.
        self.proof['initial_stoploss'] = '-0.05'
        self.raw = encoded(self.proof).encode()
        self.assertRefused('live_net_pricing_quantity_changed')

    def test_initial_minimum_ready_lot_must_be_the_minimum(self):
        self.setUp(initial=True)
        self.lot = {'amount': '0.003', 'minimum_amount': '0.002'}
        self.build_proof()
        self.receipt()['quantity_sha256'] = self.pin
        self.assertRefused('live_net_pricing_initial_minimum_changed')
        self.setUp(initial=True)
        self.lot = {'amount': '0.0020', 'minimum_amount': '0.002'}
        self.build_proof()
        self.receipt()['quantity_sha256'] = self.pin
        self.assertEqual(self.verify()['state'], 'SDK_QUANTITY_VERIFIED')
        self.setUp(initial=True)
        self.lot = {'amount': '0.003', 'minimum_amount': '0.002'}
        self.build_proof()
        self.receipt().update(quantity_sha256=self.pin, state='BELOW_MINIMUM')
        self.disposition = 'BELOW_MINIMUM'
        self.assertEqual(self.verify()['state'], 'BELOW_MINIMUM')
        self.setUp()
        # Without initial_minimum a larger lot is fine.
        self.lot = {'amount': '0.003', 'minimum_amount': '0.002'}
        self.build_proof()
        self.receipt()['quantity_sha256'] = self.pin
        self.assertEqual(self.verify()['state'], 'SDK_QUANTITY_VERIFIED')

    def test_market_sources_must_be_retained_bytes(self):
        for key in ('source_sha256', 'metadata_sha256'):
            for change in ('upper', 'short', 'bytes'):
                with self.subTest(key=key, change=change):
                    self.setUp()
                    pin = self.request['quote'][key]
                    if change == 'upper':
                        self.request['quote'][key] = pin.upper()
                    elif change == 'short':
                        self.request['quote'][key] = pin[:63]
                    else:
                        self.sources[pin] = b'{"limit":"changed"}'
                    self.assertRefused('live_net_offer_market_source')

    def test_gate_must_still_hold_the_same_control_revision_and_deadline(self):
        changes = {
            'control': lambda: setattr(self, 'protected', dict(self.control, new_entries_allowed=False)),
            'deadline': lambda: setattr(self, 'advance', NOW + timedelta(seconds=30)),
            'revision': lambda: self.gate_db.execute(
                'INSERT INTO live_rule_publications VALUES (?,?,?,?)', (SCOPE, RUN, 4, '9' * 64)),
            'run': lambda: self.gate_db.execute("UPDATE runs SET status='STOPPED'"),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                self.assertRefused()
                self.account.require_decision_endorsed.assert_not_called()
        self.setUp()
        self.advance = NOW + timedelta(seconds=29)
        self.assertEqual(self.verify()['state'], 'SDK_QUANTITY_VERIFIED')

    def test_frozen_request_must_be_the_same_bytes(self):
        for name in ('missing', 'other'):
            with self.subTest(change=name):
                self.setUp()
                if name == 'missing':
                    self.gate_db.execute('DELETE FROM live_rule_pricing_requests')
                else:
                    self.gate_db.execute('UPDATE live_rule_pricing_requests SET body=?',
                                         (encoded(dict(self.request, leverage='2')),))
                self.assertRefused('live_net_pricing_original_changed')

    def test_endorsement_failure_records_nothing(self):
        self.account.require_decision_endorsed.side_effect = ContractError('live_rule_decision_unendorsed')
        self.assertRefused('live_rule_decision_unendorsed')

    def test_stored_result_must_match(self):
        changes = {
            'state': lambda: ('BELOW_MINIMUM', self.raw),
            'body': lambda: ('READY', encoded(dict(self.proof, quantity={'amount': '0.009'})).encode()),
            'pin': lambda: ('READY', encoded(dict(self.proof, quantity_sha256='7' * 64)).encode()),
            'spacing': lambda: ('READY', json.dumps(self.proof, indent=1).encode()),
        }
        for name, row in changes.items():
            with self.subTest(change=name):
                self.setUp()
                state, body = row()
                self.gate_db.execute('INSERT INTO live_rule_pricing_results VALUES (?,?,?,?,?)',
                                     (SCOPE, RUN, self.request['pricing_sha256'], state, body))
                with self.assertRaisesRegex(ContractError, 'live_net_pricing_quantity_changed'):
                    self.verify()

    def test_stored_result_from_an_earlier_process_still_binds(self):
        # A result retained by an earlier guardian process keeps its own ticks.
        earlier = dict(self.proof, process_start_ticks=TICKS - 1)
        del earlier['quantity_sha256']
        pin = digest(earlier)
        body = encoded(dict(earlier, quantity_sha256=pin)).encode()
        self.assertNotEqual(pin, self.pin)
        self.gate_db.execute('INSERT INTO live_rule_pricing_results VALUES (?,?,?,?,?)',
                             (SCOPE, RUN, self.request['pricing_sha256'], 'READY', body))
        self.assertVerified(self.verify(), 'SDK_QUANTITY_VERIFIED', pin)
        self.assertEqual(self.archive(), [('READY', body)])

    def test_stored_result_from_an_earlier_process_must_hold_the_same_quantity(self):
        # Same keys and a self-consistent pin, but another lot: still a changed quantity.
        earlier = dict(self.proof, process_start_ticks=TICKS - 1, quantity={'amount': '0.004',
                                                                         'minimum_amount': '0.002'})
        del earlier['quantity_sha256']
        body = encoded(dict(earlier, quantity_sha256=digest(earlier))).encode()
        self.gate_db.execute('INSERT INTO live_rule_pricing_results VALUES (?,?,?,?,?)',
                             (SCOPE, RUN, self.request['pricing_sha256'], 'READY', body))
        with self.assertRaisesRegex(ContractError, 'live_net_pricing_quantity_changed'):
            self.verify()
        self.assertEqual(self.archive(), [('READY', body)])


if __name__ == '__main__':
    unittest.main()
