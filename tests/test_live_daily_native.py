"""Offline original ORM/wire recovery and native diagnostic hook composition."""
from contextlib import closing, nullcontext
from contextvars import ContextVar
import hashlib
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import ModuleType, SimpleNamespace as NS
import unittest
from datetime import datetime as RealDatetime
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from executor import freqtrade_bootstrap as boot
from executor.daily_native_intents import DailyNativeIntents
from executor.daily_probe_ctl import Blocked, encoded, utc
from executor.live_orders_v1 import WireJournal
from producer.contract_v1 import canonical
import test_live_execution as live_fixture
from test_live_execution import FakeApi, PAIR, NOW
import test_native_supervisor as supervisor_fixture


class DailyStartup(unittest.TestCase):
    setUp = supervisor_fixture.Fixture.setUp
    tearDown = supervisor_fixture.Fixture.tearDown

    def test_initial_enable_is_future_only_and_restart_preserves_owner_disable(self):
        from executor import freqtrade_native_supervisor as native
        from executor.daily_native_ctl import publish
        config = json.loads((Path(__file__).parent/'fixtures/r40_native_daily.TEST.json').read_bytes())
        config['mode'] = 'LIVE'
        config['native_run_id'] = self.record['run_id']
        self.record.update(mode='LIVE', freqtrade_version_required='2026.10',
                           daily_config_sha256=hashlib.sha256(encoded(config).encode()).hexdigest())
        (self.base/'input/daily_config.json').write_bytes(canonical(config))
        class Clock(RealDatetime):
            @classmethod
            def now(cls, tz=None): return utc('2026-10-24T00:00:00Z')
        class AfterCommand(Exception): pass
        path = self.base/'control/daily_enable.json'
        original_read = native._read
        with patch.object(self.supervisor, 'plan', return_value={}), \
             patch.object(self.supervisor, '_preflight'), \
             patch.object(self.supervisor, '_quota', side_effect=AfterCommand), \
             patch.object(native, '_read', side_effect=lambda p: original_read(p, owner=os.getuid())), \
             patch.object(native, 'datetime', Clock):
            with self.assertRaises(AfterCommand):
                self.supervisor.start_or_resume(self.record, local_preflight={})
            self.assertEqual(json.loads(path.read_bytes())['next_slot'], '2026-10-25T00:00:00Z')
            publish(config, path, enabled=False, now=Clock.now())
            disabled = path.read_bytes()
            with self.assertRaises(AfterCommand):
                self.supervisor.start_or_resume(self.record, local_preflight={})
            self.assertEqual(path.read_bytes(), disabled)


class LiveDailyPreparation(unittest.TestCase):
    setUp = live_fixture.LivePreparation.setUp
    tearDown = live_fixture.LivePreparation.tearDown
    add = live_fixture.LivePreparation.add
    make_profile = live_fixture.LivePreparation.make_profile

    def test_live_daily_shares_the_original_account_and_freezes_valid_dates(self):
        from executor.native_prepare_profile import require_runtime_adapter
        from test_freqtrade_consumer import NOW as prepared_at
        original = self.store.add
        fragment = dict(pairs=[PAIR], timeframe='1m', trading_mode='futures',
                        margin_mode='isolated', leverage_max=3)
        def package():
            digest, manifest, files = original(fragment=fragment)
            manifest['expires_at'] = '2026-11-01T00:00:00Z'
            return digest, manifest, files
        with patch.object(self.store, 'add', side_effect=package):
            digest = self.add('2026.10')
        path = self.make_profile()
        config = json.loads(path.read_bytes())
        config['daily_diagnostic'] = True
        path.write_bytes(canonical(config))
        record = live_fixture.prepare_legacy_live(self.c, digest, now=prepared_at, profile=path)
        require_runtime_adapter(record)
        self.assertEqual(record['account_execution_role'], 'ORIGINAL_STRATEGY')
        self.assertEqual(record['account_gate_scope']['entry_mode'], 'STRATEGY')
        daily = json.loads((self.c.directory/digest/'input/daily_config.json').read_bytes())
        self.assertEqual(daily['mode'], 'LIVE')
        self.assertEqual(daily['native_run_id'], record['run_id'])
        self.assertLessEqual(utc(daily['window']['valid_until']), utc(record['expires_at']))

    def test_short_package_validity_keeps_strategy_and_reports_no_diagnostic_slot(self):
        from executor.native_prepare_profile import require_runtime_adapter
        from test_freqtrade_consumer import NOW as prepared_at
        original = self.store.add
        fragment = dict(pairs=[PAIR], timeframe='1m', trading_mode='futures',
                        margin_mode='isolated', leverage_max=3)
        with patch.object(self.store, 'add', side_effect=lambda: original(fragment=fragment)):
            digest = self.add('2026.10')
        path = self.make_profile()
        config = json.loads(path.read_bytes())
        config['daily_diagnostic'] = True
        path.write_bytes(canonical(config))
        record = live_fixture.prepare_legacy_live(self.c, digest, now=prepared_at, profile=path)
        require_runtime_adapter(record)
        self.assertEqual(record['account_execution_role'], 'ORIGINAL_STRATEGY')
        self.assertEqual(record['daily_diagnostic_status'], 'NO_NEXT_SLOT_IN_SIGNED_VALIDITY')
        self.assertNotIn('daily_config_sha256', record)

    def test_other_signed_pair_keeps_strategy_without_enlarging_the_pair_scope(self):
        from executor.native_prepare_profile import require_runtime_adapter
        from test_freqtrade_consumer import NOW as prepared_at
        digest = self.add('2026.10')
        path = self.make_profile()
        config = json.loads(path.read_bytes())
        config['daily_diagnostic'] = True
        path.write_bytes(canonical(config))
        record = live_fixture.prepare_legacy_live(self.c, digest, now=prepared_at, profile=path)
        require_runtime_adapter(record)
        self.assertEqual(record['account_execution_role'], 'ORIGINAL_STRATEGY')
        self.assertEqual(record['daily_diagnostic_status'], 'NO_DIAGNOSTIC_PAIR_IN_SIGNED_PACKAGE')
        self.assertNotIn('daily_config_sha256', record)
        self.assertNotIn(PAIR, record['pairs'])


class DailyWireRecovery(unittest.TestCase):
    setUp = live_fixture.Wire.setUp
    tearDown = live_fixture.Wire.tearDown

    def prepare(self, api=None):
        from freqtrade.persistence import init_db
        init_db('sqlite:///'+str(self.root/'trades.live.sqlite'))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE signals(key TEXT PRIMARY KEY,at TEXT)')
        self.config = json.loads((Path(__file__).parent/'fixtures/r40_native_daily.TEST.json').read_bytes())
        self.config.update(mode='LIVE', slot_jst='18:00', native_run_id='live-'+'a'*32)
        self.config['window'].update(first_date_jst='2026-11-06', last_date_jst='2026-11-08',
            slot_jst='18:00', slot_utc='09:00', valid_from='2026-11-06T09:00:00Z',
            valid_until='2026-11-09T09:00:00Z')
        binding = dict(mode='LIVE', run_id=self.config['native_run_id'], package_sha256='a'*64,
            pairs=[PAIR], strategy_class='SyntheticOnly',
            account_gate_scope={'environment':'LIVE', 'live_enabled':True},
            daily_config_sha256=hashlib.sha256(encoded(self.config).encode()).hexdigest())
        self.daily = DailyNativeIntents(self.db, self.config, binding, clock=lambda: NOW)
        if api is not None:
            self.api = api
            self.j = WireJournal(self.db, binding, api)
            self.j.install()
            self.j.entry_allowed = lambda: True
        self.request = 'qf-dp-recovery'
        self.seed.update(daily_request_id=self.request)
        self.seed['trade'] = dict(pair=PAIR, base_currency='ETH', stake_currency='USDT', stake_amount=20.,
            amount=0., amount_requested=.01, is_open=True, fee_open=.0005, fee_close=.0005,
            open_rate=2000., open_rate_requested=2000., open_date='2026-11-06T09:00:00Z',
            exchange='binance', strategy='SyntheticOnly', enter_tag=self.request, timeframe=60,
            leverage=1., is_short=False, trading_mode='futures', funding_fees=0.,
            amount_precision=3, price_precision=2, precision_mode=4, precision_mode_price=4, contract_size=1.)
        self.callbacks = 0
        self.addCleanup(self.remove_session)

    def remove_session(self):
        from freqtrade.persistence import Trade
        Trade.session.remove()

    def shared_runtime(self):
        from executor.daily_native_bridge import DailyNativeRuntime
        from executor.account_native_ordinary import OrdinaryAccount
        self.prepare()
        binding = dict(self.daily.binding)
        binding.update(account_execution_role='ORIGINAL_STRATEGY', daily_execution_role='OWNER_DAILY_DIAGNOSTIC')
        binding['account_gate_scope'].update(exchange='binance', account_id=self.config['account_id'],
            run_id=binding['run_id'], package_sha256=binding['package_sha256'], source_commit='b'*40,
            adapter_status='LIVE_NATIVE_SHARED_BRIDGE_V1', leverage='1', max_order_notional='50',
            order_notional='50', signal_ttl_seconds=60, entry_mode='STRATEGY')
        control = self.root/'control'; control.mkdir()
        (control/'entry_gate.json').write_text('{"account_gate":{}}')
        guard = NS(db=self.db, state=self.root, control=control/'entry_gate.json',
            allow=lambda **kw: (True,'PASS'), context=ContextVar('shared_entry', default=None))
        lock = open(self.root/'worker.lock','a')
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB); self.addCleanup(lock.close)
        runtime = DailyNativeRuntime(self.config,binding,guard,lock,clock=lambda:NOW,control_owner=os.getuid(),
            command_path=control/'daily_enable.json')
        ordinary = OrdinaryAccount(binding,guard,lock,clock=lambda:NOW,control_owner=os.getuid())
        return runtime, ordinary

    def test_real_association_accepts_ordinary_long_short_without_a_second_permit(self):
        runtime, ordinary = self.shared_runtime()
        exchange = NS(_config={'dry_run':False})
        create = runtime.journal.wrap_create_order(lambda exchange,**kw: {'id':str(800+len(calls))})
        calls = []
        with patch.object(ordinary.account,'_permit',return_value={'state':'AUTHORIZED'}):
            for index,side in enumerate(('buy','sell')):
                client='qf-ordinary-'+str(index)
                with closing(sqlite3.connect(self.db)) as c,c:
                    self.assertTrue(ordinary.account.predispatch(c,client_id=client,slot=NOW.isoformat(),pair=PAIR))
                kwargs=dict(pair=PAIR,side=side,amount='.01',rate='2000',leverage=1,ordertype='market',reduceOnly=False)
                token=ordinary.guard.context.set({'kind':'ENTRY','client_id':client})
                try:
                    self.assertTrue(runtime.ordinary_entry_allowed())
                    ordinary.before_create(kwargs)
                    result=create(exchange,**kwargs);calls.append(result)
                    ordinary.returned(client,result)
                finally:ordinary.guard.context.reset(token)
        self.assertEqual(len(calls),2)
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM account_native_requests WHERE phase='UNKNOWN'").fetchone()[0],0)

    def test_shared_pending_request_does_not_overwrite_the_original_request(self):
        runtime, ordinary = self.shared_runtime()
        with patch.object(ordinary.account,'_permit',side_effect=FileNotFoundError):
            with closing(sqlite3.connect(self.db)) as c,c:
                self.assertFalse(ordinary.account.predispatch(c,client_id='qf-first',slot=NOW.isoformat(),pair=PAIR))
        original=ordinary.account.request.read_bytes()
        with closing(sqlite3.connect(self.db)) as c,c:
            self.assertFalse(runtime.account.predispatch(c,client_id='qf-second',slot=NOW.isoformat(),pair=PAIR))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM account_native_requests').fetchone()[0],2)
        self.assertEqual(ordinary.account.request.read_bytes(),original)

    def test_daily_minimum_changes_before_account_create(self):
        from executor.position_policy import dynamic_policy
        from test_dynamic_position_policy import native_fixture, PAIR as fixture_pair
        import time

        runtime, _ = self.shared_runtime()
        runtime.binding['account_gate_scope'].update(entry_sizing='VENUE_MINIMUM', account_policy=dynamic_policy())
        bot, _, _ = native_fixture()
        filters = [{'filterType': kind, 'minQty': '.01', 'maxQty': '10', 'stepSize': '.01'}
                   for kind in ('LOT_SIZE', 'MARKET_LOT_SIZE')]
        bot.exchange.markets[fixture_pair]['info'] = {'filters': filters + [{'filterType':'MIN_NOTIONAL','notional':'5'}]}
        bot.exchange.fetch_funding_rate = Mock(return_value={'symbol': fixture_pair,
            'timestamp': int(time.time()*1000), 'info': {'markPrice': '83.34'}})
        runtime.writer = NS(bot=bot)
        cycle = dict(cycle='original-cycle', entry_id=self.request, status='ENTRY_INTENT',
                     entry_dispatched=True, config_sha256=runtime.journal.config_sha256)
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute('INSERT INTO daily_probe_cycles VALUES(?,?)',(cycle['cycle'],encoded(cycle)))
            c.execute("INSERT INTO daily_native_intents VALUES(?,?, 'ENTRY', '{}', 'DISPATCHED', NULL)",
                      (self.request, cycle['cycle']))
            c.execute("INSERT INTO account_native_requests VALUES(?, '{}', 'ARMED', NULL, 'AUTHORIZED')",(self.request,))
        runtime.journal.context.set(self.request)
        with patch.object(runtime,'authorize_entry'), patch.object(runtime.account,'before_create') as submit:
            with self.assertRaisesRegex(ValueError, '^dynamic_minimum_entry_quantity_changed$'):
                runtime.before_create(dict(pair=fixture_pair, amount=.07, rate=100., leverage=1., ordertype='market'))
            submit.assert_not_called()
        self.assertEqual(runtime.journal.lookup(self.request)['state'], 'NO_CREATE')
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute('SELECT phase,order_id FROM account_native_requests WHERE client_id=?',
                                       (self.request,)).fetchone(), ('ABORTED_BEFORE_CREATE',None))

    def test_recovery_gate_blocks_daily_and_terminal_no_fill_unblocks_ordinary(self):
        from executor.daily_probe_ctl import Blocked
        runtime, ordinary = self.shared_runtime()
        runtime.command=lambda: {'enabled':True,'command_id':'frozen'};runtime.command_id='frozen'
        runtime.entry_block_reason='live_order_recovery_pending'
        with self.assertRaisesRegex(Blocked,'guard_closed'):runtime.authorize_entry()
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute("INSERT INTO daily_native_intents VALUES('qf-test','LIVE:cycle','ENTRY','{}','CREATE_ATTEMPTED',NULL)")
        self.assertFalse(runtime.ordinary_entry_allowed())
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute("UPDATE daily_native_intents SET state='NO_FILL'")
        self.assertTrue(runtime.ordinary_entry_allowed())

    def test_live_attachment_uses_loaded_client_after_official_credential_redaction(self):
        from freqtrade.freqtradebot import FreqtradeBot
        from executor.daily_probe_ctl import Blocked
        runtime, ordinary = self.shared_runtime()
        config=dict(dry_run=False,max_open_trades=float('inf'),position_adjustment_enable=False,
                    exchange={'key':'SYNTHETIC_KEY_ONLY','secret':'SYNTHETIC_SECRET_ONLY'})
        FreqtradeBot.__init__.__globals__['remove_exchange_credentials'](config['exchange'],True)
        self.assertFalse(config['exchange'].get('key'))
        api=NS(apiKey=object(),secret=object())
        bot=NS(config=config,exchange=NS(_config=config,_api=api),
               strategy=NS(order_types={'stoploss_on_exchange':False}))
        args=dict(collect=lambda *a:None,quotes=lambda *a:None,trade_get=lambda *a:None,
                  commit=lambda:None,exit_check=lambda:None)
        runtime.attach_bot(bot,**args)
        self.assertIs(runtime.writer.bot,bot)
        api.apiKey=None
        with self.assertRaisesRegex(Blocked,'single_environment_bound_bot'):
            runtime.attach_bot(bot,**args)

    def dispatch(self):
        def original():
            self.callbacks += 1
            kw = dict(pair=PAIR, ordertype='market', side='buy', amount='.01', rate='2000',
                      leverage=1, initial_order=True, reduceOnly=False)
            self.daily.before_create(kw)
            with self.j.operation(self.request, self.seed):
                result = self.api.create_order(PAIR, 'market', 'buy', .01, 2000, {})
            self.daily.capture_returned_order(kw, result)
        return self.daily.dispatch_once(request_id=self.request, cycle_id='LIVE:'+self.config['account_id']+':2026-11-06:1',
            kind='ENTRY', pair=PAIR, params={'amount':'.01', 'max_notional':'20'},
            call_native=original, entry_authorized=True)

    def recover(self):
        from freqtrade.persistence import Trade, Order
        from sqlalchemy import select
        account = NS(returned=lambda *a, **kw: None, rejected=lambda *a: None)
        self.assertEqual(self.j.recover(NS(), NS(db=self.db), account), [])
        trades = list(Trade.session.scalars(select(Trade)))
        orders = list(Trade.session.scalars(select(Order)))
        snapshot = dict(source='native_freqtrade_sqlite_readonly', snapshot_sha256='f'*64,
            trades=[dict(id=t.id, pair=t.pair, strategy=t.strategy, enter_tag=t.enter_tag) for t in trades],
            orders=[dict(order_id=o.order_id, ft_pair=o.ft_pair, ft_trade_id=o.ft_trade_id) for o in orders])
        return self.daily.attach_snapshot(snapshot)

    def test_ambiguous_send_recovers_original_order_and_daily_binding_once(self):
        self.prepare()
        self.api.timeout = self.api.missing = True
        self.assertEqual(self.dispatch()['state'], 'CREATE_ATTEMPTED')
        self.api.missing = False
        rows = self.recover()
        self.assertEqual(len(rows), 1)
        self.assertEqual(self.daily.lookup(self.request)['state'], 'BOUND')
        self.dispatch()
        self.recover()
        self.assertEqual((self.api.calls, self.callbacks), (1, 1))

    def test_proven_no_order_retains_terminal_proof_and_never_resends(self):
        self.prepare()
        self.j.entry_allowed = lambda: False
        self.dispatch()
        self.recover()
        self.assertEqual(self.daily.lookup(self.request)['state'], 'NO_CREATE')
        self.dispatch()
        self.assertEqual((self.api.calls, self.callbacks), (0, 1))

    def test_venue_zero_fill_keeps_real_order_id_without_a_synthetic_trade(self):
        class ZeroFillApi(FakeApi):
            def create_order(self, *args, **kwargs):
                order = super().create_order(*args, **kwargs)
                order.update(status='canceled', filled=0)
                return order
        self.prepare(ZeroFillApi())
        self.dispatch()
        self.assertEqual(self.recover(), [])
        row = self.daily.lookup(self.request)
        self.assertEqual((row['state'], row['original_order_id']), ('NO_FILL', '1'))
        self.dispatch()
        self.assertEqual((self.api.calls, self.callbacks), (1, 1))


class SharedBootstrap(unittest.TestCase):
    def test_shared_daily_hook_keeps_strategy_processing_and_uses_daily_slot(self):
        events = []

        class Bot:
            def __init__(self, config): pass
            def execute_entry(self, *args, **kw):
                self.seen = dict(guard.context.get())
                return True
            def process(self):
                self.strategy_ticks += self.state == 'RUNNING'
                self.execute_trade_exit(NS(pair=PAIR, id=7), 2000, None)
            def execute_trade_exit(self, *args, **kw):
                events.append('original_exit')
                return True
            def get_valid_enter_price_and_stake(self, *args, **kw): return 2000, 20, 1
        class Exchange:
            def create_order(self, *, pair, ordertype, side, amount, rate, leverage,
                             time_in_force='GTC', reduceOnly=False, initial_order=True): pass
        modules = {}
        for name in ('freqtrade', 'freqtrade.freqtradebot', 'freqtrade.exchange',
                     'freqtrade.enums', 'freqtrade.exceptions'):
            modules[name] = ModuleType(name)
        modules['freqtrade.freqtradebot'].FreqtradeBot = Bot
        modules['freqtrade.exchange'].Exchange = Exchange
        modules['freqtrade.exchange'].timeframe_to_seconds = lambda tf: 3600
        modules['freqtrade.enums'].State = NS(RUNNING='RUNNING', PAUSED='PAUSED')
        modules['freqtrade.exceptions'].DependencyException = RuntimeError
        guard = NS(allow=lambda: (True, 'PASS'), context=ContextVar('ordinary_signal', default=None),
            reserve_signal=lambda *a: (True, 'daily-signal'))
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        guard.db = Path(temporary.name).resolve()/'entry_attempts.sqlite3'
        guard.control = guard.db.with_name('entry_gate.json')
        guard.control.write_bytes(canonical(dict(live_rule_revision_sha256='a'*64)))
        with closing(sqlite3.connect(guard.db)): pass
        connections = []
        def lookup(connection, client):
            self.assertEqual(client, 'qf-dp-fixture')
            connections.append(connection)
            self.addCleanup(connection.close)
            return {'body': {'order_plan': {'price': connection.execute('SELECT 2000').fetchone()[0]}}}
        def read_rule(_connection):
            events.append('rule_read')
            raise Blocked('live_rule_worker_source_changed')

        def daily_step():
            events.append('daily_step')
            return {'status':'WAIT_NEXT_SLOT'}

        account = NS(cfg={}, owner=os.getuid(), row=lookup, guard=guard,
                     iter_live_rule_payloads=read_rule)
        request = ContextVar('daily_request', default=None)
        daily = NS(account=account, journal=NS(context=request, config_sha256='f'*64),
            writer=NS(_cycle=lambda key: {'slot':'2026-11-06T09:00:00Z'}), step=daily_step,
            ordinary_entry_allowed=lambda:False)
        ordinary = NS(account=account, expire_precreate=lambda: None,
                      tx=lambda: nullcontext(None),
                      net_only=lambda:False,
                      begin_entry=lambda *a: self.fail('daily entry must retain its existing account permit'))
        with patch.dict(sys.modules, modules), patch.object(boot, 'verify_engine_runtime', return_value={}), \
             patch.object(boot, 'atomic'), patch.object(boot, 'analysis_cursor', return_value={}), \
             patch('executor.account_native_ordinary.reduce_published_target', return_value=None), \
             patch('executor.account_native_ordinary.enter_published_target', return_value=None), \
             patch('executor.account_native_client.install_cancel_terminal_hooks', return_value={}):
            boot.install_hooks({'mode':'LIVE', 'run_id':'live-fixture', 'pairs':[PAIR]}, guard, daily=daily, ordinary=ordinary)
            bot = object.__new__(Bot)
            bot.strategy_ticks = 0
            bot.strategy = NS(timeframe='1h')
            bot.dataprovider = NS(get_analyzed_dataframe=lambda *_: (None, None))
            bot.exchange = Exchange()
            bot._qf_live_wire = NS(recover=lambda *a: [])
            bot._qf_closed_history_prefetch = NS(status=lambda:{'state':'UNKNOWN_PENDING',
                'pair':PAIR,'boundary':216*3600000,'request_id':'a'*32})
            bot.process()
            self.assertEqual(bot.strategy_ticks, 1)
            self.assertEqual(events, ['original_exit', 'daily_step', 'rule_read'])
            self.assertEqual(boot.atomic.call_args.args[1]['live_rule_inputs'], {
                'state':'INPUTS_UNAVAILABLE', 'revision_sha256':'a'*64, 'reason':'live_rule_worker_source_changed',
            })
            self.assertEqual(boot.atomic.call_args.args[1]['history_prefetch']['state'], 'UNKNOWN_PENDING')
            token = request.set('qf-dp-fixture')
            try: bot.execute_entry(PAIR, 20, 2000, enter_tag='qf-dp-fixture')
            finally: request.reset(token)
            self.assertEqual(bot.seen['client_id'], 'qf-dp-fixture')
            self.assertEqual(bot.seen['order_plan'], {'price': 2000})
            self.assertEqual(len(connections), 1)
            with self.assertRaises(sqlite3.ProgrammingError):
                connections[0].execute('SELECT 1')
            self.assertEqual(bot.seen['signal_at'], '2026-11-06T09:00:00Z')
            ordinary.begin_entry=Mock()
            self.assertFalse(bot.execute_entry(PAIR,20,2000))
            ordinary.begin_entry.assert_not_called()
