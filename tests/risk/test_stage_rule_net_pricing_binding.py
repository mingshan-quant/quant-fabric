"""One net-target pricing request is staged only for the pair and inputs it binds to.

LiveAccountRoot.stage_rule_net_pricing picks the next pair of a signed net
target plan, freezes one public limit quote for it and stores the request the
worker will price.  It reuses a request already frozen for the same inputs,
skips pairs whose pricing failed or whose order offer is already frozen, keeps
the close/reduce/add/open order, and stops when the gate control, published
revision or deadline moved.

Planning, quoting, retaining originals and endorsement are stand-ins; the gate
and consumer databases are small in-memory sqlite files with the real tables,
so each of those choices can be broken alone while everything else stays valid.
"""
import sqlite3
import sys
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
from executor.live_net_targets import target_client_id  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

ETH, BTC, SOL = 'ETH/USDT:USDT', 'BTC/USDT:USDT', 'SOL/USDT:USDT'
RUN, SCOPE = 'run-1', 'scope-a'
REV, DECISION, BASIS, TARGETS = '1' * 64, '2' * 64, '3' * 64, '4' * 64
NOW = datetime(2026, 12, 15, 6, 0, 17, tzinfo=timezone.utc)
BOUNDARY = stamp(NOW.replace(second=0))


def at(seconds):
    return stamp(NOW + timedelta(seconds=seconds))


def delta(state, trade_id, residual):
    return {'state': state, 'trade_id': trade_id, 'residual_quantity': residual,
            'position_quantity': '0.004', 'effective_target_quantity': '0.002'}


class StageRuleNetPricing(unittest.TestCase):

    def setUp(self):
        self.clock = NOW
        self.book = object()
        self.trades = [dict(id=7, pair=ETH, is_open=True, leverage=2),
                       dict(id=8, pair=BTC, is_open=True, leverage='3.0'),
                       dict(id=9, pair=SOL, is_open=False, leverage=5)]
        self.snapshot = {'trades': self.trades}
        self.control = {'run_id': RUN, 'live_rule_execution': 'SIGNED_NET_TARGET_V1', 'live_target_order': None,
                        'new_entries_allowed': True}
        self.loaded = {'run_id': RUN, 'live_rule_native_validation_v1': True}
        self.plan = {'run_id': RUN, 'writer_package_sha256': 'a' * 64, 'revision_sha256': REV,
                     'decision_sha256': DECISION, 'boundary': BOUNDARY, 'targets_sha256': TARGETS,
                     'validation_basis_sha256': BASIS, 'valid_until': at(60),
                     'pairs': {ETH: delta('REDUCE', 7, '-0.002')}}
        self.timed_plan = self.plan
        self.protected = None
        self.on_protected = None
        self.on_retain = None

        self.gate_db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.gate_db.close)
        self.gate_db.executescript('''
            CREATE TABLE runs(run_id TEXT, status TEXT);
            CREATE TABLE live_rule_publications(scope TEXT, run_id TEXT, revision INTEGER, revision_sha256 TEXT);
        ''')
        self.gate_db.execute('INSERT INTO runs VALUES (?,?)', (RUN, 'RUNNING'))
        self.gate_db.execute('INSERT INTO live_rule_publications VALUES (?,?,?,?)', (SCOPE, RUN, 3, REV))
        self.consumer_db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.consumer_db.close)

        @contextmanager
        def tx():
            yield self.gate_db

        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.record = {'run_id': RUN}
        account.gate = SimpleNamespace(scope=SCOPE, tx=tx)
        account.consumer = SimpleNamespace(connect=lambda: self.consumer_db)
        account.base = Path('/nonexistent')
        account.owner = 0
        account.clock = lambda: self.clock
        account._timed_rule_plan = Mock(side_effect=lambda *a, **k: self.timed_plan)
        account.prepare_rule_net_targets = Mock(side_effect=lambda *a, **k: self.plan)
        account._rule_limit_quote = Mock(side_effect=self.quote)
        account._retain_rule_limit_originals = Mock(side_effect=self.retain)
        account.require_decision_endorsed = Mock()
        self.account = account
        started = patch.object(L, 'read_fixed', Mock(side_effect=self.read_fixed))
        started.start()
        self.addCleanup(started.stop)

    def quote(self, symbol, direction, *, batch_book=None):
        self.assertIs(batch_book, self.book)
        return ({'pair': symbol, 'side': direction, 'rate': '2000', 'valid_until': at(30)}, ('original', symbol))

    def retain(self, originals):
        if self.on_retain:
            self.on_retain()

    def read_fixed(self, path, owner, limit):
        self.assertEqual((path, owner), (Path('/nonexistent/control/entry_gate.json'), 0))
        if self.on_protected:
            self.on_protected()
        return self.protected if self.protected is not None else self.control

    def stage(self):
        return self.account.stage_rule_net_pricing(self.snapshot, self.control, self.loaded, batch_book=self.book)

    def stored(self):
        return self.gate_db.execute('SELECT pair,pricing_sha256,body FROM live_rule_pricing_requests '
                                    'ORDER BY rowid').fetchall()

    def frozen_request(self, symbol, **over):
        body = {field: self.plan[field] for field in ('run_id', 'writer_package_sha256', 'revision_sha256',
                                                      'decision_sha256', 'boundary', 'targets_sha256')}
        body.update(pair=symbol, delta=self.plan['pairs'][symbol], quote={'pair': symbol}, leverage='2',
                    valid_until=at(20), validation_basis_sha256=BASIS)
        body.update(over)
        return dict(body, pricing_sha256=digest(body))

    def preprice(self, request, state=None, *, raw=None):
        """Store an earlier request (and optionally its worker result) the way stage does."""
        self.stage_tables()
        self.gate_db.execute('INSERT INTO live_rule_pricing_requests VALUES (?,?,?,?,?,?)',
                             (SCOPE, RUN, DECISION, request['pair'], request['pricing_sha256'],
                              raw if raw is not None else encoded(request)))
        if state is not None:
            self.gate_db.execute('INSERT INTO live_rule_pricing_results VALUES (?,?,?,?,?)',
                                 (SCOPE, RUN, request['pricing_sha256'], state, b'{}'))

    def stage_tables(self):
        self.gate_db.executescript('''
            CREATE TABLE IF NOT EXISTS live_rule_pricing_requests (
                scope TEXT NOT NULL, run_id TEXT NOT NULL, decision_sha256 TEXT NOT NULL, pair TEXT NOT NULL,
                pricing_sha256 TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(scope,run_id,pricing_sha256));
            CREATE TABLE IF NOT EXISTS live_rule_pricing_results (
                scope TEXT NOT NULL, run_id TEXT NOT NULL, pricing_sha256 TEXT NOT NULL, state TEXT NOT NULL,
                body BLOB NOT NULL, PRIMARY KEY (scope,run_id,pricing_sha256));
            CREATE TABLE IF NOT EXISTS live_rule_net_order_offers (
                scope TEXT NOT NULL, client_id TEXT NOT NULL, order_sha256 TEXT NOT NULL,
                body TEXT NOT NULL, source TEXT NOT NULL, PRIMARY KEY(scope,client_id));
        ''')

    def freeze_offer(self, symbol, custody, *, valid_until=None, tamper=None):
        self.stage_tables()
        order = {'pair': symbol, 'valid_until': valid_until or at(20)}
        raw, source, pin = encoded(order), encoded(custody), digest(order)
        if tamper == 'pin':
            pin = '9' * 64
        elif tamper == 'body':
            raw = raw + ' '
        elif tamper == 'source':
            source = source + ' '
        self.gate_db.execute('INSERT INTO live_rule_net_order_offers VALUES (?,?,?,?,?)',
                             (SCOPE, target_client_id(self.plan, symbol), pin, raw, source))

    # -- the accepted path -------------------------------------------------

    def test_stages_one_request_bound_to_plan_and_quote(self):
        request = self.stage()
        body = {k: v for k, v in request.items() if k != 'pricing_sha256'}
        self.assertEqual(request['pricing_sha256'], digest(body))
        self.assertEqual(body, {
            'run_id': RUN, 'writer_package_sha256': 'a' * 64, 'revision_sha256': REV, 'decision_sha256': DECISION,
            'boundary': BOUNDARY, 'targets_sha256': TARGETS, 'pair': ETH, 'delta': self.plan['pairs'][ETH],
            'quote': {'pair': ETH, 'side': 'sell', 'rate': '2000', 'valid_until': at(30)}, 'leverage': '2',
            'valid_until': at(30), 'validation_basis_sha256': BASIS})
        self.assertEqual(self.stored(), [(ETH, request['pricing_sha256'], encoded(request))])
        self.account._retain_rule_limit_originals.assert_called_once_with(('original', ETH))
        call = self.account.require_decision_endorsed.call_args
        self.assertEqual(call.args[:2], (self.loaded, self.plan))
        self.assertEqual(call.kwargs, {'deadline': NOW + timedelta(seconds=30)})
        self.account.prepare_rule_net_targets.assert_not_called()

    def test_deadline_is_the_earlier_of_plan_and_quote(self):
        self.plan['valid_until'] = at(10)
        self.assertEqual(self.stage()['valid_until'], at(10))

    def test_buy_and_sell_follow_the_residual(self):
        for residual, side in (('0.001', 'buy'), ('-0.001', 'sell')):
            with self.subTest(residual=residual):
                self.setUp()
                self.plan['pairs'][ETH]['residual_quantity'] = residual
                self.assertEqual(self.stage()['quote']['side'], side)

    def test_leverage_is_read_from_the_open_trade(self):
        self.plan['pairs'] = {BTC: delta('REDUCE', 8, '-0.1')}
        self.assertEqual(self.stage()['leverage'], '3.0')

    def test_timed_exit_is_carried(self):
        self.plan['timed_exit'] = {'kind': 'horizon'}
        self.assertEqual(self.stage()['timed_exit'], {'kind': 'horizon'})

    # -- which plan is priced ------------------------------------------------

    def test_entry_guard(self):
        for change in ('execution', 'target_order', 'validation_missing', 'validation_truthy'):
            with self.subTest(change=change):
                self.setUp()
                if change == 'execution':
                    self.control['live_rule_execution'] = 'SIGNED_RULE_V1'
                elif change == 'target_order':
                    self.control['live_target_order'] = {'action': 'OPEN'}
                elif change == 'validation_missing':
                    del self.loaded['live_rule_native_validation_v1']
                else:
                    self.loaded['live_rule_native_validation_v1'] = 1
                self.assertIsNone(self.stage())
                self.account._timed_rule_plan.assert_not_called()

    def test_falls_back_to_the_net_target_plan(self):
        self.timed_plan = None
        self.assertEqual(self.stage()['pair'], ETH)
        call = self.account.prepare_rule_net_targets.call_args
        self.assertEqual(call.args, (self.snapshot, self.control, self.loaded))
        self.assertEqual(call.kwargs, {'price_initial': True, 'batch_book': self.book})

    def refused_with(self, rows, *, timed=True, results=True):
        self.loaded['live_rule_timed_exit_v1'] = timed
        self.consumer_db.executescript('''
            CREATE TABLE live_rule_pricing_requests(scope TEXT, run_id TEXT, decision_sha256 TEXT, pair TEXT,
                                                    pricing_sha256 TEXT, body TEXT);''')
        if results:
            self.consumer_db.execute('CREATE TABLE live_rule_pricing_results(scope TEXT, run_id TEXT, '
                                     'pricing_sha256 TEXT, state TEXT, body BLOB)')
        for index, (scope, run, boundary, timed_exit, state) in enumerate(rows):
            pin = '%064x' % index
            body = {'boundary': boundary}
            if timed_exit is not None:
                body['timed_exit'] = timed_exit
            self.consumer_db.execute('INSERT INTO live_rule_pricing_requests VALUES (?,?,?,?,?,?)',
                                     (scope, run, 'd%d' % index, ETH, pin, encoded(body)))
            if results:
                self.consumer_db.execute('INSERT INTO live_rule_pricing_results VALUES (?,?,?,?,?)',
                                         (scope, run, pin, state, b'{}'))
        self.stage()
        return self.account._timed_rule_plan.call_args.kwargs['refused']

    def test_timed_plan_skips_only_failed_pricing_of_this_minute(self):
        refused = self.refused_with([
            (SCOPE, RUN, BOUNDARY, {'kind': 'h'}, 'BELOW_MINIMUM'),
            (SCOPE, RUN, BOUNDARY, {'kind': 'h'}, 'READY'),
            (SCOPE, RUN, stamp(NOW.replace(second=0) - timedelta(minutes=1)), {'kind': 'h'}, 'BELOW_MINIMUM'),
            (SCOPE, RUN, BOUNDARY, None, 'BELOW_MINIMUM'),
            (SCOPE, RUN, BOUNDARY, 'h', 'BELOW_MINIMUM'),
            ('scope-b', RUN, BOUNDARY, {'kind': 'h'}, 'BELOW_MINIMUM'),
            (SCOPE, 'run-2', BOUNDARY, {'kind': 'h'}, 'BELOW_MINIMUM'),
        ])
        self.assertEqual(refused, {'d0'})
        call = self.account._timed_rule_plan.call_args
        self.assertEqual(call.args[1:], (self.snapshot, self.control, self.loaded))

    def test_no_refusals_without_timed_exits_or_results(self):
        rows = [(SCOPE, RUN, BOUNDARY, {'kind': 'h'}, 'BELOW_MINIMUM')]
        self.assertEqual(self.refused_with(rows, timed=1), set())
        self.setUp()
        self.assertEqual(self.refused_with(rows, results=False), set())

    # -- which pair is priced ------------------------------------------------

    def test_close_then_reduce_then_add_then_open(self):
        self.trades.append(dict(id=10, pair='ADA/USDT:USDT', is_open=True, leverage=1))
        pairs = {'ADA/USDT:USDT': delta('ADD', 10, '1'), SOL: delta('OPEN', None, '1'),
                 BTC: delta('REDUCE', 8, '-1'), ETH: delta('CLOSE', 7, '-1')}
        order = []
        for _ in range(4):
            self.plan['pairs'] = dict(pairs)
            request = self.stage()
            order.append(request['pair'])
            # Once priced, a pair's request is fresh until it expires; drop it to see the next choice.
            del pairs[request['pair']]
        self.assertEqual(order, [ETH, BTC, 'ADA/USDT:USDT', SOL])

    def test_same_action_goes_by_symbol(self):
        self.plan['pairs'] = {ETH: delta('REDUCE', 7, '-1'), BTC: delta('REDUCE', 8, '-1')}
        self.assertEqual(self.stage()['pair'], BTC)

    def test_entries_need_new_entries_allowed(self):
        self.trades.append(dict(id=10, pair='ADA/USDT:USDT', is_open=True, leverage=1))
        self.plan['pairs'] = {'ADA/USDT:USDT': delta('ADD', 10, '1'), SOL: delta('OPEN', None, '1')}
        self.control['new_entries_allowed'] = False
        self.assertIsNone(self.stage())
        self.control['new_entries_allowed'] = True
        self.assertEqual(self.stage()['pair'], 'ADA/USDT:USDT')

    def test_other_states_are_not_priced(self):
        self.plan['pairs'] = {ETH: delta('HOLD', 7, '0')}
        self.assertIsNone(self.stage())

    def test_open_without_trade_prices_at_leverage_one(self):
        self.plan['pairs'] = {SOL: delta('OPEN', None, '1')}
        request = self.stage()
        self.assertEqual((request['leverage'], request['quote']['side']), ('1', 'buy'))
        self.assertNotIn('initial_minimum', request)

    def test_reduce_without_an_open_trade_is_skipped(self):
        self.plan['pairs'] = {SOL: delta('REDUCE', 9, '-1'), ETH: delta('ADD', 77, '1')}
        self.assertIsNone(self.stage())

    def test_expired_plan_prices_nothing(self):
        for offset in (0, 1):
            with self.subTest(offset=offset):
                self.setUp()
                self.clock = NOW + timedelta(seconds=60 + offset)
                self.assertIsNone(self.stage())
                self.assertEqual(self.stored(), [])
        self.setUp()
        self.clock = NOW + timedelta(seconds=29)
        self.assertEqual(self.stage()['valid_until'], at(30))

    def test_revision_must_be_current_before_choosing(self):
        for change in ('revision', 'run'):
            with self.subTest(change=change):
                self.setUp()
                if change == 'revision':
                    self.gate_db.execute('INSERT INTO live_rule_publications VALUES (?,?,?,?)',
                                         (SCOPE, RUN, 4, '9' * 64))
                else:
                    self.gate_db.execute("UPDATE runs SET status='STOPPED'")
                self.assertIsNone(self.stage())
                self.account._rule_limit_quote.assert_not_called()

    # -- initial order quotes -------------------------------------------------

    def initial(self, **over):
        quote = {'pair': SOL, 'side': 'buy', 'rate': '20', 'valid_until': at(25)}
        quote.update(over)
        self.plan['pairs'] = {SOL: delta('OPEN', None, '1')}
        self.plan['initial_order_quotes'] = {SOL: quote}
        return quote

    def test_open_uses_its_initial_quote(self):
        quote = self.initial()
        request = self.stage()
        self.assertEqual((request['quote'], request['valid_until']), (quote, at(25)))
        self.assertIs(request['initial_minimum'], True)
        self.account._rule_limit_quote.assert_not_called()
        self.account._retain_rule_limit_originals.assert_called_once_with(())

    def test_expired_initial_quote_is_skipped(self):
        for offset, priced in ((-1, True), (0, False)):
            with self.subTest(offset=offset):
                self.setUp()
                self.initial()
                self.clock = NOW + timedelta(seconds=25 + offset)
                self.assertEqual(self.stage() is not None, priced)

    def test_initial_quote_must_be_for_this_pair_and_side(self):
        for over in ({'pair': ETH}, {'side': 'sell'}):
            with self.subTest(over=over):
                self.setUp()
                self.initial(**over)
                with self.assertRaisesRegex(ContractError, 'live_net_pricing_original_changed'):
                    self.stage()
                self.assertEqual(self.stored(), [])

    def test_initial_quotes_apply_only_to_open(self):
        self.initial()
        self.plan['pairs'][ETH] = delta('REDUCE', 7, '-1')
        self.plan['initial_order_quotes'][ETH] = {'pair': ETH, 'side': 'sell', 'valid_until': at(1)}
        request = self.stage()
        self.assertEqual(request['quote']['valid_until'], at(30))
        self.assertNotIn('initial_minimum', request)

    # -- requests already priced --------------------------------------------

    def test_reuses_a_still_valid_request_for_the_same_inputs(self):
        earlier = self.frozen_request(ETH)
        for state in (None, 'READY'):
            with self.subTest(state=state):
                self.setUp()
                self.preprice(earlier, state)
                self.assertEqual(self.stage(), earlier)
                self.assertEqual(len(self.stored()), 1)
                self.account._rule_limit_quote.assert_not_called()

    def test_failed_pricing_skips_the_pair(self):
        self.preprice(self.frozen_request(ETH), 'BELOW_MINIMUM')
        self.assertIsNone(self.stage())

    def test_expired_request_is_priced_again(self):
        earlier = self.frozen_request(ETH)
        for offset in (0, 1):
            with self.subTest(offset=offset):
                self.setUp()
                self.preprice(earlier)
                self.clock = NOW + timedelta(seconds=20 + offset)
                request = self.stage()
                self.assertNotEqual(request, earlier)
                self.assertEqual(len(self.stored()), 2)

    def test_fresh_pair_goes_before_an_expired_one(self):
        self.plan['pairs'] = {ETH: delta('CLOSE', 7, '-1'), BTC: delta('REDUCE', 8, '-1')}
        self.preprice(self.frozen_request(ETH, valid_until=at(-1)))
        self.assertEqual(self.stage()['pair'], BTC)

    def test_changed_inputs_price_a_new_request(self):
        changes = {
            'delta': {'delta': delta('REDUCE', 7, '-0.001')},
            'leverage': {'leverage': '3'},
            'targets': {'targets_sha256': '8' * 64},
            'basis': {'validation_basis_sha256': '8' * 64},
        }
        for name, over in changes.items():
            with self.subTest(change=name):
                self.setUp()
                earlier = self.frozen_request(ETH, **over)
                self.preprice(earlier, 'BELOW_MINIMUM')
                request = self.stage()
                self.assertEqual(request['pair'], ETH)
                self.assertNotEqual(request, earlier)

    def test_open_reuse_needs_the_same_initial_quote(self):
        quote = self.initial()
        same = self.frozen_request(SOL, quote=quote, initial_minimum=True, leverage='1')
        self.preprice(same)
        self.assertEqual(self.stage(), same)
        for over in ({'quote': dict(quote, rate='21'), 'initial_minimum': True},
                     {'quote': quote}, {'quote': quote, 'initial_minimum': 'yes'},
                     {'quote': quote, 'initial_minimum': 1}):
            with self.subTest(over=over):
                self.setUp()
                quote = self.initial()
                earlier = self.frozen_request(SOL, leverage='1', **over)
                self.preprice(earlier, 'BELOW_MINIMUM')
                self.assertEqual(self.stage()['quote'], quote)

    def test_latest_request_for_a_pair_is_the_one_compared(self):
        old = self.frozen_request(ETH, valid_until=at(25))
        new = self.frozen_request(ETH, leverage='9')
        self.preprice(old)
        self.preprice(new)
        # The newer row does not match, so a fresh request is priced even though the older one would.
        request = self.stage()
        self.assertIsNotNone(request)
        self.assertNotIn(request, (old, new))
        body = {k: v for k, v in request.items() if k != 'pricing_sha256'}
        self.assertEqual(request['pricing_sha256'], digest(body))
        self.assertEqual(self.stored()[-1], (ETH, request['pricing_sha256'], encoded(request)))
        self.assertEqual(len(self.stored()), 3)

    def test_tampered_request_is_refused(self):
        earlier = self.frozen_request(ETH)
        changes = {
            'pin': lambda: self.preprice(dict(earlier, pricing_sha256='9' * 64)),
            'body': lambda: self.gate_db.execute(
                'INSERT INTO live_rule_pricing_requests VALUES (?,?,?,?,?,?)',
                (SCOPE, RUN, DECISION, ETH, earlier['pricing_sha256'], encoded(dict(earlier, leverage='3')))),
            'bytes': lambda: self.preprice(earlier, raw=encoded(earlier) + ' '),
            # Body and row agree on the pin, but the request names another one inside.
            'inner pin': lambda: self.preprice(earlier, raw=encoded(dict(earlier, pricing_sha256='9' * 64))),
            # The request is self-consistent, but stored under another row pin.
            'row pin': lambda: self.gate_db.execute(
                'INSERT INTO live_rule_pricing_requests VALUES (?,?,?,?,?,?)',
                (SCOPE, RUN, DECISION, ETH, '9' * 64, encoded(earlier))),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                self.stage_tables()
                change()
                with self.assertRaisesRegex(ContractError, 'live_net_pricing_original_changed'):
                    self.stage()

    # -- offers already frozen -----------------------------------------------

    def test_frozen_offer_reuses_its_own_pricing(self):
        earlier = self.frozen_request(ETH)
        self.preprice(earlier)
        self.preprice(self.frozen_request(ETH, leverage='9'))
        self.freeze_offer(ETH, {'pricing_sha256': earlier['pricing_sha256']})
        self.assertEqual(self.stage(), earlier)

    def test_frozen_offer_blocks_new_pricing(self):
        cases = {
            'expired offer': dict(valid_until=at(0)),
            'unknown pricing': dict(custody={'pricing_sha256': '7' * 64}),
            'expired pricing': dict(expired=True, valid_until=at(40)),
            'changed pricing': dict(changed=True),
        }
        for name, case in cases.items():
            with self.subTest(case=name):
                self.setUp()
                earlier = self.frozen_request(ETH, **({'leverage': '9'} if case.get('changed') else {}))
                self.preprice(earlier)
                self.freeze_offer(ETH, case.get('custody', {'pricing_sha256': earlier['pricing_sha256']}),
                                  valid_until=case.get('valid_until'))
                if case.get('expired'):
                    self.clock = NOW + timedelta(seconds=20)
                self.assertIsNone(self.stage())
                self.assertEqual(len(self.stored()), 1)

    def test_offer_for_another_pair_does_not_block(self):
        self.plan['pairs'] = {ETH: delta('REDUCE', 7, '-1'), BTC: delta('REDUCE', 8, '-1')}
        self.freeze_offer(BTC, {'pricing_sha256': '7' * 64})
        self.assertEqual(self.stage()['pair'], ETH)

    def test_tampered_offer_is_refused(self):
        for tamper in ('pin', 'body', 'source'):
            with self.subTest(tamper=tamper):
                self.setUp()
                self.freeze_offer(ETH, {'pricing_sha256': '7' * 64}, tamper=tamper)
                with self.assertRaisesRegex(ContractError, 'live_net_offer_original_bytes_changed'):
                    self.stage()

    # -- the last gate check ---------------------------------------------------

    def test_gate_must_hold_the_same_control_revision_and_deadline(self):
        changes = {
            'control': lambda: setattr(self, 'protected', dict(self.control, new_entries_allowed=False)),
            'deadline': lambda: setattr(self, 'on_protected',
                                        lambda: setattr(self, 'clock', NOW + timedelta(seconds=30))),
            'revision': lambda: setattr(self, 'on_protected', lambda: self.gate_db.execute(
                'INSERT INTO live_rule_publications VALUES (?,?,?,?)', (SCOPE, RUN, 4, '9' * 64))),
            'retain crosses deadline': lambda: setattr(self, 'on_retain',
                                                       lambda: setattr(self, 'clock', NOW + timedelta(seconds=30))),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                with self.assertRaisesRegex(ContractError, 'live_net_pricing_original_changed'):
                    self.stage()
                self.assertEqual(self.stored(), [])
                self.account.require_decision_endorsed.assert_not_called()
        self.setUp()
        self.on_retain = lambda: setattr(self, 'clock', NOW + timedelta(seconds=29))
        self.assertEqual(self.stage()['pair'], ETH)

    def test_endorsement_failure_stores_nothing(self):
        self.account.require_decision_endorsed.side_effect = ContractError('live_rule_decision_unendorsed')
        with self.assertRaisesRegex(ContractError, 'live_rule_decision_unendorsed'):
            self.stage()
        self.assertEqual(self.stored(), [])


if __name__ == '__main__':
    unittest.main()
