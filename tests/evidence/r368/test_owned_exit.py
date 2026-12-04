"""Derived SDK integration test; all data and Root keys are temporary."""
from test_live_execution import *
from test_r187_exact_helper_integration import ExactHelperIntegration
from executor.live_account_v1 import LiveAccountRoot
from datetime import datetime,timedelta,timezone

class TestOwnedExit(OfficialOrmRecovery):
    def setUp(self):
        super().setUp()
        self.root_fixture=ExactHelperIntegration('runTest');self.root_fixture.setUp()
        self.addCleanup(self.root_fixture.doCleanups)
        f=self.root_fixture
        f.consumer.prepare(f.digest,native_profile=f.release/'live-profile.json',execution_mode='LIVE')
        with f.consumer.connect() as db:db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(f.old,))
        self.root_now=datetime.now(timezone.utc)
        self.root_account=LiveAccountRoot(f.consumer,f.oldrec,clock=lambda:self.root_now)
        (self.root_account.base/'control').mkdir()
        self.root_first=self.root_account.stage_rule_revision([f.old],expected_previous=None)
        self.root_account.publish_rule_inputs(self.root_gate(),self.root_first)
    def root_gate(self):
        now=self.root_now
        return dict(run_id=self.root_fixture.oldrec['run_id'],package_sha256=self.root_fixture.old,
                    observed_at=now.isoformat().replace('+00:00','Z'),
                    valid_until=(now+timedelta(seconds=15)).isoformat().replace('+00:00','Z'))

    def test_owned_reduce_after_root_publication_advances(self):
        from contextvars import ContextVar
        from threading import Lock
        from executor.account_gate_v1 import stamp
        from executor.account_native_ordinary import reduce_published_target
        from executor.freqtrade_bootstrap import EntryGuard, execute_native_exit
        from executor.live_orders_v1 import seed_for, target_trade_identity
        from freqtrade.enums import TradingMode
        from freqtrade.freqtradebot import FreqtradeBot
        from freqtrade.persistence import Order, Trade, init_db
        from sqlalchemy import select

        init_db('sqlite:///'+str(self.root/'trades.live.sqlite'))
        self.addCleanup(Trade.session.remove)
        self.seed['trade'] = dict(self.original_trade_values(), amount_precision=.001, price_precision=.01)
        now = datetime.now(timezone.utc)
        self.j.binding = dict(self.j.binding, run_id=self.root_fixture.oldrec['run_id'])
        run = self.j.binding['run_id']
        pin = self.root_first['revision_sha256']
        note = dict(revision_sha256=pin, decision_sha256='9' * 64, client_order_id='qf-target-open',
                    action='OPEN', trade_id=None, pair=PAIR, side='buy', amount='0.01',
                    order_type='limit', limit_price='2000', reduce_only=False, position_quantity='0',
                    target_quantity='0.01', in_flight_quantity='0', signal_at=stamp(now),
                    valid_until=stamp(now + timedelta(seconds=15)))
        self.j.binding = dict(self.j.binding, package_sha256=self.root_fixture.old,
                              expires_at=stamp(now-timedelta(seconds=1)),
                              account_gate_scope=dict(self.j.binding['account_gate_scope'], source_commit='b' * 40))
        self.j.control_path = self.root / 'entry_gate.json'
        control = dict(run_id=run, package_sha256=self.j.binding['package_sha256'],
                       observed_at=note['signal_at'], valid_until=note['valid_until'],
                       reconciliation='PASS', new_entries_allowed=True, live_rule_revision_sha256=pin,
                       live_rule_execution='SIGNED_NET_TARGET_V1', live_rule_entry_until=note['valid_until'])
        atomic(self.root / 'live_rule_net_activation.json', dict(schema_version=1,run_id=run,
               package_sha256=self.j.binding['package_sha256'],source_commit='b' * 40))
        atomic(self.root / 'owner_live_switch.json', dict(enabled=True, run_id=run, source_commit='b' * 40))
        atomic(self.j.control_path, dict(control, live_target_order=note))
        with self.j.tx() as db:
            db.execute('CREATE TABLE live_rule_cursor (run_id TEXT PRIMARY KEY,revision INTEGER,revision_sha256 TEXT)')
            db.execute('INSERT INTO live_rule_cursor VALUES (?,?,?)', (run, 1, pin))
        self.submit(note['client_order_id'], dict(self.seed, signal_at=note['signal_at'], live_target_order=note))
        received = []
        account = NS(returned=lambda client, order, **kw: received.append((client, order['id'])))
        self.assertEqual(self.j.recover(NS(), NS(db=self.db), account), [])
        trade = Trade.session.scalars(select(Trade)).one()
        self.assertTrue(self.j.owns_target_trade(trade))
        add = dict(note, client_order_id='qf-target-add', action='ADD', trade_id=trade.id,
                   target_trade=target_trade_identity(trade), position_quantity='0.01', target_quantity='0.02')
        atomic(self.j.control_path, dict(control, live_target_order=add))
        kw = dict(pair=PAIR, rate=2000, side='buy', amount=.01, reduceOnly=False)
        client, seed = seed_for(NS(_qf_live_wire=self.j), kw,
                               dict(live_target_order=add, signal_at=add['signal_at'],
                                    client_id=add['client_order_id'], trade=trade))
        self.api.timeout = self.api.missing = True
        with self.assertRaisesRegex(WireError, 'unknown_no_resubmit'):
            self.submit(client, seed)
        self.assertEqual(self.api.calls, 2)
        self.assertEqual([row.order_id for row in trade.orders], ['1'])
        self.api.missing = False
        restarted = WireJournal(self.db, self.j.binding, NS(
            options={}, create_order=Mock(side_effect=AssertionError('NO SECOND CREATE')),
            fetch_order=self.api.fetch_order), control_path=self.j.control_path)
        self.assertEqual(restarted.recover(NS(), NS(db=self.db), account), [])
        self.assertEqual(restarted.recover(NS(), NS(db=self.db), account), [])
        orders = list(Trade.session.scalars(select(Order).order_by(Order.id)))
        self.assertEqual([(order.order_id, order.ft_trade_id) for order in orders],
                         [('1', trade.id), ('2', trade.id)])
        self.assertEqual(Trade.session.scalars(select(Trade)).one().amount, .02)
        self.assertEqual(received, [('qf-target-open', '1'), ('qf-target-add', '2')])
        restarted.api.create_order.assert_not_called()

        second = self.root_account.stage_rule_revision([self.root_fixture.digest,self.root_fixture.old], expected_previous=pin)
        published = self.root_account.publish_rule_inputs(self.root_gate(),second)
        self.assertEqual(published['live_rule_revision_sha256'],second['revision_sha256'])
        self.assertNotEqual(second['revision_sha256'],pin)
        reduction = dict(add, client_order_id='qf-target-reduce', action='REDUCE',
                         position_quantity='0.02', target_quantity='0.01', side='sell',
                         rate='2000', leverage='1', reduce_only=True)
        atomic(self.j.control_path, dict(control, live_target_order=reduction, new_entries_allowed=False))
        guard = NS(control=self.j.control_path, context=ContextVar('fixture_exit', default=None),
                   binding=dict(self.j.binding, strategy_class='SyntheticOnly', pairs=[PAIR]))
        exchange = NS(get_funding_fees=lambda **kw: 0)
        bot = NS(exchange=exchange, _qf_live_wire=self.j, _qf_binding=self.j.binding, _exit_lock=Lock(),
                 trading_mode=TradingMode.FUTURES, _exit_reason_cache={},
                 strategy=NS(order_types={'exit': 'limit'}, order_time_in_force={'exit': 'GTC'}))
        bot.get_valid_price = lambda price, rate: price
        bot.cancel_stoploss_on_exchange = lambda original, **kw: original
        bot._safe_exit_amount = lambda original, pair, quantity: quantity
        bot._notify_exit = lambda *args, **kw: None
        bot.update_trade_state = lambda original, oid, order: original.update_trade(
            original.select_order_by_order_id(oid))
        original_exit = FreqtradeBot.execute_trade_exit
        bot.execute_trade_exit = lambda original, price, reason, **kw: execute_native_exit(
            bot, original, price, reason, guard, None, original_exit, **kw)

        def create_order(**kw):
            self.assertEqual(EntryGuard.validate_exit_order(guard, kw, exchange), (True, 'REDUCING_ORDER'))
            with self.j.operation(*seed_for(bot, kw, guard.context.get())):
                return self.api.create_order(kw['pair'], kw['ordertype'], kw['side'],
                                             kw['amount'], kw['rate'], {'reduceOnly': True})

        self.api.timeout = False
        exchange.create_order = create_order
        ordinary = NS(lease=NS(verify=lambda: None), account=NS(owner=os.geteuid()))
        inputs = dict(revision_sha256=pin, decision=dict(state='SIGNALS_EVALUATED',
                       decision_sha256=reduction['decision_sha256'], boundary=reduction['signal_at']))
        wrong_birth = dict(reduction, target_trade=dict(reduction['target_trade'], entry_order_id='99'))
        atomic(self.j.control_path, dict(control, live_target_order=wrong_birth, new_entries_allowed=False))
        self.assertEqual(reduce_published_target(bot, guard, ordinary, inputs)['state'], 'TARGET_REDUCTION_TRADE_UNAVAILABLE')
        self.assertEqual(self.api.calls, 2)
        atomic(self.j.control_path, dict(control, live_target_order=reduction, new_entries_allowed=False))
        self.assertEqual(reduce_published_target(bot, guard, ordinary, inputs),
                         dict(state='TARGET_REDUCTION_NATIVE_RETURNED', accepted=True,
                              client_order_id='qf-target-reduce'))
        self.assertEqual(trade.amount, .01)
        self.assertEqual(self.api.calls, 3)
        self.assertEqual(reduce_published_target(bot, guard, ordinary, inputs)['state'],
                         'TARGET_REDUCTION_ORIGINAL_WIRE_EXISTS')
        self.assertEqual(self.api.calls, 3)

        # Simulate the supervisor replacing the stale projected offer after the
        # first fake reduction; do not submit any new order.
        atomic(self.j.control_path, dict(control, live_rule_revision_sha256=second['revision_sha256'],
                                       live_target_order=None, new_entries_allowed=False))
        self.assertIsNone(reduce_published_target(bot, guard, ordinary, inputs))
        self.assertEqual(self.api.calls,3)
        print('R368 owned_reduce_root_newer=FAKE_CALL_1 refreshed_no_offer=NO_NEW_CALL')
