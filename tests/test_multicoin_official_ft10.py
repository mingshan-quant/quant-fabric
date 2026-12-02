"""Official FT10 entry/DRYRUN/Wallets/ORM and a separate amd64 real-init test.

amd64 uses the verified production hooks. ARM exercises the same official
entry components with explicit account-method handoff and reports that gap.
Only public market data, clocks and RPC are substituted. All ledgers are temp.
The init test needs the Main-provided private, writable /input and /state.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import fcntl
import hashlib
import inspect
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import freqtrade
from freqtrade.enums import MarginMode, RunMode, TradingMode
from freqtrade.configuration import Configuration
from freqtrade.exchange import Exchange
from freqtrade.exchange.binance import Binance
from freqtrade.freqtradebot import FreqtradeBot
from freqtrade.persistence import Trade, init_db
from freqtrade.strategy import IStrategy
from freqtrade.wallets import Wallets
from executor import freqtrade_bootstrap as boot
from executor.account_native_client import atomic, h, hub_engine_for
from executor.account_native_ordinary import OrdinaryAccount
from executor.account_native_root import NativeAccountRoot
from executor.daily_probe_ctl import minimum_order, stamp
from executor.freqtrade_consumer import Consumer
from executor.freqtrade_supervisor import collect_native, risk_control
from executor.native_prepare_profile import execution_run_id

ETH, SOL, BNB = 'ETH/USDT:USDT', 'SOL/USDT:USDT', 'BNB/USDT:USDT'
OFFICIAL_AMD64_IMAGES = {
    '2026.10': 'freqtradeorg/freqtrade@sha256:956c03780934eeb93734a1f352e7e150b73becdafa3767a947a25ad2422fba2e',
    '2026.11': 'freqtradeorg/freqtrade@sha256:342adf39b52d753acd04a696c2c8f908c1457ef847457da9582bfe1f2c9e7365',
}


class EntryStrategy(IStrategy):
    timeframe = '1m'
    minimal_roi = {'0': .1}
    stoploss = -.035
    can_short = True
    order_types = {'entry': 'market', 'exit': 'market', 'stoploss': 'market',
                   'stoploss_on_exchange': False}
    order_time_in_force = {'entry': 'GTC', 'exit': 'GTC'}

    def populate_indicators(self, dataframe, metadata):
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe[['enter_long', 'enter_short']] = 0
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe[['exit_long', 'exit_short']] = 0
        return dataframe


class OfficialMultiCoin(unittest.TestCase):
    engine_version = '2026.10'

    def setUp(self):
        self.assertEqual(freqtrade.__version__, self.engine_version)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.signal_at = self.now
        owner = self
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return owner.now if tz else owner.now.replace(tzinfo=None)
        for target in ('executor.freqtrade_bootstrap.datetime', 'freqtrade.freqtradebot.datetime'):
            self.enterContext(patch(target, Clock))
        for target in ('freqtrade.exchange.exchange.dt_now', 'freqtrade.wallets.dt_now'):
            self.enterContext(patch(target, lambda: self.now))
        self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('NETWORK_FORBIDDEN')))
        self.consumer = Consumer(None, self.root)
        digest = 'a'*64
        engine = hub_engine_for(self.engine_version)
        mounts = [(p, p) for p in ('/usr/local', '/usr/lib', '/freqtrade', '/usr/share')]
        mounts[2:2] = [('/usr/lib', '/lib'), ('/usr/lib/x86_64-linux-gnu', '/lib64')]
        profile = dict(schema_version=1, engine=engine, readonly_runtime_mounts=[
            [str(Path(engine['rootfs'])/src.lstrip('/')), dst] for src, dst in mounts])
        profile['readonly_runtime_mounts'].append([str(Path(engine['rootfs']).parent/'official-site'), '/qf-official-site'])
        scope = dict(schema_version=1, environment='TEST', exchange='binance', account_id='OFFLINE_FT10',
            source_commit='b'*40, signal_ttl_seconds=120, legacy_run_ids=[], package_sha256=digest,
            run_id=execution_run_id(digest, self.engine_version), max_order_notional='50', leverage='1',
            target_order_notional='20', adapter_status='TEST_NATIVE_SHARED_BRIDGE_V2', entry_mode='STRATEGY',
            live_enabled=False, execution_profile_sha256=h(profile))
        self.record = dict(run_id=scope['run_id'], package_sha256=digest, mode='DRYRUN',
            strategy_class='EntryStrategy', pairs=[ETH, SOL, BNB], leverage_max=1,
            expires_at=stamp(self.now+timedelta(hours=1)), account_execution_role='ORIGINAL_STRATEGY',
            account_gate_scope=scope, account_gate_config_sha256=h(scope), freqtrade_version_required=self.engine_version,
            native_profile_sha256='c'*64, native_account_adapter_status=scope['adapter_status'],
            execution_profile=profile, execution_profile_sha256=h(profile))
        with self.consumer.connect() as c:
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                (digest, scope['run_id'], 'RUNNING', stamp(self.now), json.dumps(self.record)))
        self.state = self.root/digest/'state'
        self.control = self.root/digest/'control'
        self.state.mkdir(parents=True)
        self.control.mkdir()
        init_db('sqlite:///'+str(self.state/'trades.dryrun.sqlite'))
        self.addCleanup(Trade.session.remove)
        self.guard = boot.EntryGuard(self.record, self.control/'entry_gate.json', self.state)
        self.lock = self.enterContext(open(self.state/'worker.lock', 'a'))
        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.ordinary = OrdinaryAccount(self.record, self.guard, self.lock,
            control_owner=os.getuid(), clock=lambda: self.now)
        self.order_evidence = []
        original_before_create = self.ordinary.before_create
        def observed_before_create(kwargs):
            event = dict(kwargs=dict(kwargs), context=self.guard.context.get())
            with sqlite3.connect(self.guard.db) as c:
                event['requests'] = [dict(client_id=k, phase=p, body=json.loads(b)) for k, p, b in
                    c.execute('SELECT client_id,phase,body FROM account_native_requests')]
            self.order_evidence.append(event)
            try:
                return original_before_create(kwargs)
            except Exception as error:
                event['error'] = dict(type=type(error).__name__, reason=str(error))
                print(json.dumps({'before_create_error': event}, sort_keys=True), flush=True)
                raise
        self.ordinary.before_create = observed_before_create
        self.peer = NativeAccountRoot(self.consumer, self.record, worker_uid=os.getuid(), clock=lambda: self.now)
        self.rates = {ETH: 2400., SOL: 100., BNB: 400.}
        config = dict(dry_run=True, dry_run_wallet=500, available_capital=60, stake_currency='USDT',
            stake_amount=20, max_open_trades=float('inf'), timeframe='1m', fee=.0005,
            trading_mode=TradingMode.FUTURES, margin_mode=MarginMode.ISOLATED,
            tradable_balance_ratio=1., runmode=RunMode.DRY_RUN, user_data_dir=self.root,
            exchange={'name': 'binance', 'pair_whitelist': [ETH, SOL, BNB], 'enable_ws': False})
        self.exchange = Binance(config, validate=False, load_leverage_tiers=False)
        self.addCleanup(self.exchange.close)
        markets = {}
        for pair, price in self.rates.items():
            base = pair.split('/')[0]
            markets[pair] = dict(id=base+'USDT', symbol=pair, base=base, quote='USDT', settle='USDT',
                active=True, type='swap', spot=False, swap=True, future=False, contract=True, linear=True,
                inverse=False, contractSize=1., maker=.0005, taker=.0005,
                precision={'amount': .001, 'price': .01},
                limits={'amount': {'min': .001, 'max': 10000}, 'cost': {'min': 5, 'max': 1000000}},
                info={'filters': [{'filterType': 'LOT_SIZE', 'minQty': '.001', 'maxQty': '10000',
                                  'stepSize': '.001'}, {'filterType': 'MIN_NOTIONAL', 'notional': '5'}]})
        self.exchange._api.set_markets(markets)
        self.exchange._markets = markets
        self.exchange._leverage_tiers = {p: [dict(minNotional=0, maxNotional=1000000,
            maintenanceMarginRate=.004, maxLeverage=1, maintAmt=0)] for p in markets}
        self.exchange.fetch_l2_order_book = lambda pair, limit: {
            'bids': [[self.rates[pair], 1000.]], 'asks': [[self.rates[pair], 1000.]]}
        self.exchange.get_rate = lambda pair, **kw: self.rates[pair]
        self.exchange.get_funding_fees = lambda **kw: 0.
        self.bot = FreqtradeBot.__new__(FreqtradeBot)
        self.bot.config, self.bot.exchange = config, self.exchange
        self.bot.trading_mode, self.bot.margin_mode = TradingMode.FUTURES, MarginMode.ISOLATED
        self.bot.strategy = EntryStrategy(config)
        self.bot.wallets = Wallets(config, self.exchange)
        self.bot.strategy.wallets = self.bot.wallets
        self.bot.rpc = Mock(spec=['send_msg'])
        self.bot.dataprovider = SimpleNamespace(get_analyzed_dataframe=lambda *_: (
            __import__('pandas').DataFrame({'date': [self.signal_at-timedelta(minutes=1)]}), self.now))
        self.bot.strategy.dp = self.bot.dataprovider
        self.last = None
        self.hooks = platform.machine() in ('x86_64', 'amd64')
        self.bot_init = False
        self.init_receipt = None
        self.allocated_capital = 60
        self.official_hooks = []
        if self.hooks:
            for cls, names in ((FreqtradeBot, ('__init__', 'process', 'execute_entry',
                'get_valid_enter_price_and_stake', 'execute_trade_exit')),
                (Exchange, ('create_order', 'fetch_dry_run_order', 'cancel_order'))):
                for name in names:
                    self.official_hooks.append((cls, name, getattr(cls, name)))
                    self.addCleanup(setattr, cls, name, getattr(cls, name))
            # Real atomic writes, redirected only from the fixed /state test paths.
            original_atomic = boot.atomic
            self.enterContext(patch.object(boot, 'atomic', lambda p, v: original_atomic(
                self.state/Path(p).name, v)))
            boot.install_hooks(self.record, self.guard, ordinary=self.ordinary)
        else:
            label = self.engine_version.replace('.', '_')
            with self.assertRaisesRegex(RuntimeError, f'official_{label}_native_TEST_runtime_required'):
                boot.verify_engine_runtime(self.record)
        print(json.dumps(dict(phase='verified-hooks' if self.hooks else 'ARM-components-only',
            bot_init=False, official_version=freqtrade.__version__, allocated_capital=60)))
        self.writer_check = 'NOT_REACHED'
        self.addCleanup(self.report_evidence)
        self.poll()

    def report_evidence(self):
        with self.consumer.connect() as c:
            root_states = [dict(zip(('intent_id', 'state', 'reason', 'order_id'), row)) for row in
                c.execute('SELECT intent_id,state,reason,order_id FROM account_gate_intents')]
        with sqlite3.connect(self.guard.db) as c:
            worker_states = [dict(zip(('client_id', 'phase', 'reason', 'order_id'), row)) for row in
                c.execute('SELECT client_id,phase,reason,order_id FROM account_native_requests')]
        trades = [dict(trade_id=t.id, pair=t.pair, open=t.is_open, amount=str(t.amount),
            stake=str(t.stake_amount), rate=str(t.open_rate), orders=[dict(order_id=o.order_id,
                status=o.status, amount=str(o.amount), filled=str(o.filled)) for o in t.orders])
            for t in Trade.get_open_trades()]
        evidence = dict(environment='TEST', dry_run=self.bot.config['dry_run'],
            engine=freqtrade.__version__, phase='verified-hooks' if self.hooks else 'ARM-components-only',
            bot_init=self.bot_init, initialization_receipt=self.init_receipt,
            market_data='MOCK_PUBLIC_DATA', simulator_wallet=500, allocated_capital=self.allocated_capital,
            available=self.bot.wallets.get_available_stake_amount(), trades=trades,
            root_gate_states=root_states, worker_states=worker_states, before_create=self.order_evidence,
            writer=dict(pid=os.getpid(), lease_thread=self.ordinary.lease.thread, check=self.writer_check))
        self.save_evidence('case.json', evidence)
        print(json.dumps(evidence, sort_keys=True), flush=True)

    def save_evidence(self, name, value):
        directory = os.environ.get('QF_FT10_EVIDENCE_DIR')
        if directory:
            out = Path(directory).resolve()/self._testMethodName
            out.mkdir(parents=True, exist_ok=True, mode=0o700)
            (out/name).write_bytes(value if isinstance(value, bytes) else
                (json.dumps(value, sort_keys=True, default=str, indent=2)+'\n').encode())

    def quotes(self, pairs):
        return {p: dict(mark=str(self.rates[p]), observed_at=stamp(self.now), raw_sha256='f'*64) for p in pairs}

    def poll(self):
        self.now += timedelta(seconds=1)
        snap = collect_native(self.state, self.record)
        view = risk_control(snap, self.quotes(self.record['pairs']), self.record, self.last, now=self.now)
        self.last = view
        account = self.peer.update(snap, view, self.quotes)
        atomic(self.control/'entry_gate.json', {**view, 'account_gate': account}, mode=0o444)

    def rebind_official_hooks(self):
        for cls, name, original in self.official_hooks:
            setattr(cls, name, original)
        boot.install_hooks(self.record, self.guard, ordinary=self.ordinary)

    def enter(self, pair):
        if self.hooks:
            return self.bot.execute_entry(pair, 20, self.rates[pair], enter_tag='OFFICIAL_FT10')
        minimum = self.exchange.get_min_pair_stake_amount(pair, self.rates[pair], -.035, 1.)
        plan = minimum_order(self.rates[pair], self.exchange.markets[pair]['info']['filters']+
            [{'filterType': 'MIN_NOTIONAL', 'notional': str(minimum)}], 500, 1,
            self.bot.wallets.get_available_stake_amount(), target_notional='20')
        fee = max(self.exchange.get_fee(symbol=pair, taker_or_maker=k) for k in ('maker', 'taker'))
        allowed, key, client = self.ordinary.begin_entry(pair, stamp(self.signal_at), 'long',
            notional=plan['notional'], fee_rate=str(fee))
        if not allowed:
            return False
        kwargs = dict(pair=pair, ordertype='market', side='buy',
            amount=self.exchange.amount_to_precision(pair, float(plan['notional'])/self.rates[pair]),
            rate=self.rates[pair], leverage=1., reduceOnly=False, initial_order=True)
        token = self.guard.context.set(dict(kind='ENTRY', signal_at=stamp(self.signal_at), client_id=client))
        try:
            self.ordinary.before_create(kwargs)
            result = self.bot.execute_entry(pair, float(plan['notional']), self.rates[pair], enter_tag='OFFICIAL_FT10')
            order = list(self.exchange._dry_run_open_orders.values())[-1]
            self.guard.note_order(kwargs, order)
            self.ordinary.returned(client, order)
            return result
        finally:
            self.ordinary.finish_entry(client)
            self.guard.context.reset(token)

    def test_eth_open_then_sol_and_no_duplicate_stack_or_overspend(self):
        self.assertFalse(self.enter(ETH))
        self.poll()
        self.assertTrue(self.enter(ETH))
        self.poll()
        first_ids = set(self.exchange._dry_run_open_orders)
        self.assertEqual(len(first_ids), 1)
        self.assertGreaterEqual(self.bot.wallets.get_available_stake_amount(), 20)
        self.assertFalse(self.enter(ETH))  # Same signal while funds remain available.
        self.assertEqual(set(self.exchange._dry_run_open_orders), first_ids)
        self.now += timedelta(minutes=1)
        self.signal_at += timedelta(minutes=1)
        self.poll()
        self.assertFalse(self.enter(ETH))
        self.poll()
        self.assertFalse(self.enter(ETH))  # New signal, same owned coin.
        with self.consumer.connect() as c:
            self.assertIn('SAME_PAIR_ALREADY_OWNED', {
                r[0] for r in c.execute('SELECT reason FROM account_gate_intents')})
        self.assertFalse(self.enter(SOL))
        self.poll()
        self.assertTrue(self.enter(SOL))
        self.poll()
        trades = Trade.get_open_trades()
        self.assertEqual({t.pair for t in trades}, {ETH, SOL})
        self.assertTrue(all(t.is_open and t.nr_of_successful_entries == 1 for t in trades))
        ids = {o.order_id for t in trades for o in t.orders}
        self.assertEqual(len(ids), 2)
        self.assertTrue(first_ids <= ids)
        with self.consumer.connect() as c:
            posted = [json.loads(r[0]) for r in c.execute(
                'SELECT body FROM account_gate_intents WHERE order_id IS NOT NULL')]
        self.assertEqual(len(posted), 2)
        self.assertTrue(all(20 <= float(r['notional']) <= 50 for r in posted))
        self.assertEqual({r['fee_rate'] for r in posted}, {
            str(self.exchange.get_fee(symbol=ETH, taker_or_maker='taker'))})
        eth_notional = Decimal(next(r['notional'] for r in posted if r['pair'] == ETH))
        unrounded = Decimal(str(float(eth_notional)/self.rates[ETH]))
        self.assertGreater(unrounded*Decimal(str(self.rates[ETH])), eth_notional)
        checked = next(e['kwargs'] for e in self.order_evidence if e['kwargs']['pair'] == ETH)
        self.assertEqual(Decimal(str(checked['amount']))*Decimal(str(checked['rate'])), eth_notional)
        self.assertLess(self.bot.wallets.get_available_stake_amount(), 20)
        from executor.daily_probe_ctl import Blocked
        if self.hooks:
            self.assertFalse(self.enter(BNB))
        else:
            with self.assertRaises(Blocked):
                self.enter(BNB)
        self.assertEqual({o.order_id for t in Trade.get_open_trades() for o in t.orders}, ids)
        self.assertEqual(len(self.exchange._dry_run_open_orders), 2)
        with open(self.state/'worker.lock', 'a') as second:
            with self.assertRaises(BlockingIOError):
                fcntl.flock(second, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.writer_check = 'SECOND_FLOCK_BLOCKED'

    @unittest.skipUnless(platform.machine() in ('x86_64', 'amd64'), 'Requires verified native hooks.')
    def test_frozen_limit_plan_survives_point_one_percent_price_rise(self):
        self.bot.strategy.order_types = {**self.bot.strategy.order_types, 'entry': 'limit'}
        self.assertFalse(self.enter(ETH))
        with sqlite3.connect(self.guard.db) as c:
            before=c.execute('SELECT body FROM account_native_requests').fetchone()[0]
        plan=json.loads(before)['order_plan']
        self.rates[ETH] *= 1.001
        self.poll()
        self.assertTrue(self.enter(ETH))
        order=next(iter(self.exchange._dry_run_open_orders.values()))
        self.assertEqual(Decimal(str(order['price'])),Decimal(plan['price']))
        self.assertEqual(Decimal(str(order['amount'])),Decimal(plan['amount']))
        with sqlite3.connect(self.guard.db) as c:
            self.assertEqual(c.execute('SELECT body,phase FROM account_native_requests').fetchone(),(before,'ORDER_RETURNED'))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM signals').fetchone()[0],1)
        self.assertEqual(Decimal(plan['notional']),Decimal('21.6'))
        self.save_evidence('frozen_limit_plan.json',dict(environment='TEST',network='FORBIDDEN',market_data='MOCK_PUBLIC_DATA',plan=plan,order=order))

    @unittest.skipUnless(platform.machine() in ('x86_64', 'amd64'), 'Requires verified native hooks.')
    def test_frozen_market_plan_waits_without_consuming_signal_then_expires(self):
        self.assertFalse(self.enter(ETH))
        with sqlite3.connect(self.guard.db) as c:
            before=c.execute('SELECT body FROM account_native_requests').fetchone()[0]
        self.rates[ETH] *= 1.001
        self.poll()
        self.assertFalse(self.enter(ETH))
        with sqlite3.connect(self.guard.db) as c:
            self.assertEqual(c.execute('SELECT body,phase FROM account_native_requests').fetchone(),(before,'REQUESTED'))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM signals').fetchone()[0],0)
        self.assertEqual(self.exchange._dry_run_open_orders,{})
        self.now+=timedelta(seconds=121)
        self.assertFalse(self.enter(ETH))
        with sqlite3.connect(self.guard.db) as c:
            self.assertEqual(c.execute('SELECT body,phase FROM account_native_requests').fetchone(),(before,'ABORTED_BEFORE_CREATE'))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM signals').fetchone()[0],0)
        self.poll()  # Root reads the original ABORTED/no-order journals; TTL alone is no release proof.
        with self.consumer.connect() as c:
            root_state,root_order,root_receipt=c.execute('SELECT state,order_id,receipt FROM account_gate_intents').fetchone()
            held=c.execute("SELECT COUNT(*) FROM account_gate_intents WHERE state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')").fetchone()[0]
        self.assertEqual((root_state,root_order,held),('NO_CREATE',None,0))
        self.assertEqual(json.loads(root_receipt)['source'],'ORIGINAL_NATIVE_CONFIRMED_NO_CREATE')
        self.save_evidence('frozen_market_wait.json',dict(environment='TEST',network='FORBIDDEN',market_data='MOCK_PUBLIC_DATA',plan=json.loads(before)['order_plan'],order_created=False,expired=True,root_state=root_state,held=held,release_proof=json.loads(root_receipt)))

    @unittest.skipUnless(platform.machine() in ('x86_64', 'amd64'), 'Requires verified official SDK/hooks.')
    def test_frozen_market_waits_below_official_minimum_then_uses_same_plan(self):
        self.bot.strategy.stoploss = -.20
        self.bot.config['amount_reserve_percent'] = .05
        self.exchange._config['amount_reserve_percent'] = .05
        market = self.exchange.markets[ETH]
        market['limits']['cost']['min'] = 20
        next(f for f in market['info']['filters'] if f['filterType']=='MIN_NOTIONAL')['notional'] = '20'
        self.exchange._api.set_markets(self.exchange.markets)  # Public metadata only, not a min-stake stub.
        minimum = Decimal(str(self.exchange.get_min_pair_stake_amount(ETH, self.rates[ETH], -.20, 1.0)))
        self.assertGreater(minimum, 20)
        self.assertFalse(self.enter(ETH))
        with sqlite3.connect(self.guard.db) as c:
            before = c.execute('SELECT body FROM account_native_requests').fetchone()[0]
        plan = json.loads(before)['order_plan']
        amount = Decimal(plan['amount'])
        low = (minimum/amount).quantize(Decimal('.01'), rounding='ROUND_DOWN')-Decimal('.01')
        self.rates[ETH] = float(low)
        current = amount*Decimal(str(self.rates[ETH]))
        low_min = Decimal(str(self.exchange.get_min_pair_stake_amount(ETH, self.rates[ETH], -.20, 1.0)))
        self.assertGreaterEqual(current, 20)  # Old target20/upper-budget check alone would allow this.
        self.assertLess(current, low_min)
        self.assertLessEqual(current, Decimal(plan['notional']))
        self.poll()
        self.assertFalse(self.enter(ETH))
        with sqlite3.connect(self.guard.db) as c:
            self.assertEqual(c.execute('SELECT body,phase FROM account_native_requests').fetchone(), (before,'REQUESTED'))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM signals').fetchone()[0], 0)
        self.assertEqual(self.exchange._dry_run_open_orders, {})
        self.rates[ETH] = 2400.
        self.poll()
        self.assertTrue(self.enter(ETH))
        order = next(iter(self.exchange._dry_run_open_orders.values()))
        self.assertEqual(Decimal(str(order['amount'])), amount)
        with sqlite3.connect(self.guard.db) as c:
            self.assertEqual(c.execute('SELECT body,phase FROM account_native_requests').fetchone(), (before,'ORDER_RETURNED'))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM signals').fetchone()[0], 1)
        self.save_evidence('frozen_market_native_min.json', dict(environment='TEST',network='FORBIDDEN',
            market_data='MOCK_PUBLIC_DATA',stoploss=-.20,amount_reserve_percent=.05,metadata_min_cost=20,
            official_minimum=str(minimum),low_price=str(low),low_minimum=str(low_min),low_notional=str(current),
            frozen_plan=plan,order=order,min_stake_method='REAL_OFFICIAL_NOT_STUBBED'))

    def test_partial_native_order_keeps_original_writer_after_reopen(self):
        from executor.feedback_v1 import retain_entry_request_originals
        self.bot.strategy.order_types = {**self.bot.strategy.order_types, 'entry': 'limit'}
        self.exchange.fetch_l2_order_book = lambda pair, limit: {
            'bids': [[self.rates[pair]*.99, 1000.]], 'asks': [[self.rates[pair]*1.05, 1000.]]}
        self.assertFalse(self.enter(ETH))
        self.poll()
        self.assertTrue(self.enter(ETH))
        trade, = Trade.get_open_trades()
        order_id = trade.orders[0].order_id
        order = self.exchange.fetch_dry_run_order(order_id)
        self.assertEqual(order['status'], 'open')
        # Official dry-run fills limit orders all at once. Supply the partial
        # exchange event; let the SDK book it and reopen the real SQLite DB.
        fill = .004
        order.update(filled=fill, remaining=order['amount']-fill, cost=fill*order['price'])
        self.exchange.add_dry_order_fee(ETH, order, 'maker')
        self.bot.update_trade_state(trade, order_id, action_order=dict(order), send_msg=False)
        trade_id = trade.id

        def retained():
            snapshot = collect_native(self.state, self.record)
            evidence = retain_entry_request_originals(self.state, self.record, snapshot)
            self.assertEqual(evidence['entry_request_evidence_status'], 'AVAILABLE')
            self.assertEqual([(r['pair'],r['order_id']) for r in evidence['entry_request_originals']],
                             [(ETH, order_id)])
            self.assertEqual(snapshot['filled_positions'][str(trade_id)]['amount'], '0.004')
            return snapshot['snapshot_sha256'], evidence['entry_request_originals'][0]['body_sha256']
        original = retained()
        with self.assertRaisesRegex(ValueError, 'native_state_writer_binding'):
            collect_native(self.state, dict(self.record, package_sha256='f'*64))
        Trade.session.remove()
        init_db('sqlite:///'+str(self.state/'trades.dryrun.sqlite'))
        self.exchange._dry_run_open_orders.clear()
        self.assertEqual(self.exchange.fetch_dry_run_order(order_id)['filled'], fill)
        self.assertEqual(retained(), original)

    @unittest.skipUnless(platform.machine() in ('x86_64', 'amd64'), 'Requires verified native hooks.')
    def test_partial_cancel_recovers_original_id_without_zero_fill_release(self):
        self.bot.strategy.order_types = {**self.bot.strategy.order_types, 'entry': 'limit'}
        self.exchange.fetch_l2_order_book = lambda pair, limit: {
            'bids': [[self.rates[pair]*.99, 1000.]], 'asks': [[self.rates[pair]*1.05, 1000.]]}
        self.assertFalse(self.enter(ETH))
        self.poll()
        self.assertTrue(self.enter(ETH))
        trade = Trade.get_open_trades()[0]
        oid = trade.orders[0].order_id
        order = self.exchange.fetch_dry_run_order(oid)
        self.assertEqual(order['status'], 'open')
        # Official dry limit fills are all-or-none. Inject one explicitly synthetic fill event;
        # create/fetch/cancel, fee calculation, ORM update and recovery remain the real SDK.
        order.update(filled=.004, remaining=order['amount']-.004, cost=.004*order['price'])
        self.exchange.add_dry_order_fee(ETH, order, 'maker')
        before = dict(order)
        self.bot.update_trade_state(trade, oid, action_order=dict(order), send_msg=False)
        self.assertEqual(trade.orders[0].filled, .004)
        self.poll()
        canceled = dict(self.exchange.cancel_order(oid, ETH))
        self.assertEqual(canceled['status'], 'canceled')
        self.assertEqual(canceled['filled'], 0)  # Actual official dry-run information loss.
        with sqlite3.connect(self.guard.db) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM account_native_cancel_terminal').fetchone()[0], 0)
        self.exchange._dry_run_open_orders.clear()  # Simulate losing only the in-memory SDK cache.
        recovered = dict(self.exchange.fetch_dry_run_order(oid))
        self.assertEqual(recovered['id'], oid)
        self.assertEqual(recovered['filled'], .004)
        self.peer = NativeAccountRoot(self.consumer, self.record, worker_uid=os.getuid(), clock=lambda: self.now)
        self.poll()
        with self.consumer.connect() as c:
            states = c.execute('SELECT state,order_id FROM account_gate_intents').fetchall()
        self.assertTrue(states)
        self.assertTrue(all(state != 'SETTLED' and order_id == oid for state, order_id in states))
        self.assertFalse(self.enter(ETH))
        self.assertEqual({o.order_id for t in Trade.get_open_trades() for o in t.orders}, {oid})
        evidence = dict(environment='TEST', network='FORBIDDEN', market_data='MOCK_PUBLIC_DATA',
            partial_fill='SYNTHETIC_EVENT_IN_REAL_DRY_CACHE', before=before, canceled=canceled,
            recovered_from='REAL_ORM_AFTER_CACHE_CLEAR', recovered=recovered, root_states=states,
            full_process_restart=False, zero_fill_release=False)
        self.save_evidence('partial_cancel_recovery.json', evidence)
        print(json.dumps(evidence, sort_keys=True), flush=True)

    @unittest.skipUnless(platform.machine() in ('x86_64', 'amd64'), 'Requires verified native hooks.')
    def test_diagnostic_avoids_ordinary_pair_and_unknown_intent_blocks_new_entry(self):
        from executor.daily_native_bridge import DailyNativeRuntime
        from executor.daily_probe_ctl import business_day, encoded
        self.assertFalse(self.enter(ETH))
        self.poll()
        self.assertTrue(self.enter(ETH))
        self.poll()
        ids = {o.order_id for t in Trade.get_open_trades() for o in t.orders}
        config = json.loads((ROOT/'tests/fixtures/r40_native_daily.TEST.json').read_bytes())
        slot = self.now.replace(second=0, microsecond=0)
        day = (slot+timedelta(hours=9)).date().isoformat()
        config.update(account_id=self.record['account_gate_scope']['account_id'], native_run_id=self.record['run_id'],
            slot_jst=(slot+timedelta(hours=9)).strftime('%H:%M'))
        config['window'].update(first_date_jst=day, last_date_jst=day, slot_jst=config['slot_jst'],
            slot_utc=slot.strftime('%H:%M'), valid_from=stamp(slot), valid_until=stamp(slot+timedelta(days=1)))
        self.record.update(daily_execution_role='OWNER_DAILY_DIAGNOSTIC',
            daily_config_sha256=hashlib.sha256(encoded(config).encode()).hexdigest())
        self.state.chmod(0o700)
        daily = DailyNativeRuntime(config, self.record, self.guard, self.lock,
            clock=lambda: self.now, control_owner=os.getuid())
        self.bot.config['position_adjustment_enable'] = False
        daily.attach_bot(self.bot, collect=collect_native, quotes=self.quotes,
            trade_get=lambda tid: Trade.session.get(Trade, tid), commit=Trade.commit, exit_check=lambda: None)
        observed = daily.writer.observe(pair='AUTO', client_ids=['qf-dp-test', 'qf-dx-test'])
        self.assertEqual(observed['pair'], BNB)
        self.assertTrue(observed['reconciled'])  # Same bot's ordinary ETH is not a foreign position.
        self.assertTrue(daily.ordinary_entry_allowed())
        plan = daily.writer.minimum_order(observed)
        def unknown_callback():
            raise RuntimeError('TEST_CALLBACK_UNKNOWN_BEFORE_ANY_DIAGNOSTIC_SDK_CREATE')
        intent = daily.journal.dispatch_once(request_id='qf-dp-test',
            cycle_id='TEST:'+config['account_id']+':'+business_day(self.now)+':1', kind='ENTRY', pair=BNB,
            params={'amount': plan['amount'], 'max_notional': plan['notional']},
            call_native=unknown_callback, entry_authorized=True)
        self.assertEqual(intent['native_callback'], 'UNKNOWN_NO_RESUBMIT')
        self.assertFalse(daily.ordinary_entry_allowed())
        for cls, name, original in self.official_hooks:
            setattr(cls, name, original)
        boot.install_hooks(self.record, self.guard, daily=daily, ordinary=self.ordinary)
        self.assertFalse(self.enter(SOL))  # Real boot hook refuses before an ordinary signal/order write.
        self.assertEqual({o.order_id for t in Trade.get_open_trades() for o in t.orders}, ids)
        evidence = dict(environment='TEST', network='FORBIDDEN', market_data='MOCK_PUBLIC_DATA',
            ordinary_open=ETH, diagnostic_selected=observed['pair'], ordinary_coexists=observed['reconciled'],
            diagnostic_dispatch=intent, new_ordinary_blocked=True, diagnostic_order_created=False)
        self.save_evidence('diagnostic_arbitration.json', evidence)
        print(json.dumps(evidence, sort_keys=True), flush=True)

    @unittest.skipUnless(platform.machine() in ('x86_64', 'amd64'),
        'Real init requires the verified official amd64 interpreter; ARM components are separate.')
    def test_verified_full_init_loads_config_strategy_and_sidecar(self):
        from tools.build_input_support import build
        input_root, state_root = Path('/input'), Path('/state')
        self.assertTrue(input_root.is_dir() and state_root.is_dir(),
            'Main must provide private writable /input and /state in the offline namespace')
        strategy_dir = input_root/'strategies'
        config_path, receipt_path = input_root/'config.json', state_root/'loaded_runtime.json'
        support = input_root/'qf_daily_support'
        for path in (strategy_dir, config_path, support, receipt_path):
            self.assertFalse(path.exists(), 'Refuse to replace existing fixture: '+str(path))
        strategy_dir.mkdir()
        self.addCleanup(shutil.rmtree, strategy_dir)
        source_path, params_path = strategy_dir/'strategy.py', strategy_dir/'strategy.json'
        source_path.write_text('from freqtrade.strategy import IStrategy\n\n'+inspect.getsource(EntryStrategy))
        sidecar = dict(strategy_name='EntryStrategy', params=dict(roi={'0': .07},
            stoploss={'stoploss': -.031}, max_open_trades={'max_open_trades': -1}),
            ft_stratparam_v=1, export_time=stamp(self.now))
        params_path.write_text(json.dumps(sidecar, sort_keys=True))
        raw = dict(self.bot.config)
        raw.pop('runmode')
        raw.update(user_data_dir=str(self.root), strategy='EntryStrategy',
            strategy_path=str(strategy_dir), max_open_trades=-1,
            db_url='sqlite:///'+str(self.state/'trades.dryrun.sqlite'),
            pairlists=[{'method': 'StaticPairList'}],
            entry_pricing=dict(price_side='other', use_order_book=True, order_book_top=1),
            exit_pricing=dict(price_side='other', use_order_book=True, order_book_top=1),
            unfilledtimeout=dict(entry=1, exit=1, unit='minutes'), initial_state='running',
            bot_name='R141_OFFLINE_OFFICIAL_TEST', cancel_open_orders_on_exit=False,
            internals={'process_throttle_secs': 5})
        config_path.write_text(json.dumps(raw, sort_keys=True))
        self.addCleanup(config_path.unlink, missing_ok=True)
        manifest = build(ROOT, support)
        self.addCleanup(shutil.rmtree, support)
        self.record.update(config_sha256=hashlib.sha256(config_path.read_bytes()).hexdigest(),
            strategy_sha256=hashlib.sha256(source_path.read_bytes()).hexdigest(),
            params_sha256=hashlib.sha256(params_path.read_bytes()).hexdigest(),
            params_mode='OFFICIAL_SIDECAR', daily_support_sha256=manifest)
        with self.consumer.connect() as c:
            c.execute('UPDATE runs SET record=? WHERE run_id=?',
                (json.dumps(self.record), self.record['run_id']))
        self.run_verified_init(config_path, source_path, params_path, sidecar)

    def run_verified_init(self, config_path, source_path, params_path, sidecar, *, loader_options=None):
        receipt_path = Path('/state/loaded_runtime.json')
        self.assertFalse(receipt_path.exists())
        config = Configuration({'config': [str(config_path)], **(loader_options or {})},
            RunMode.DRY_RUN).get_config()
        markets, tiers = self.exchange.markets, self.exchange._leverage_tiers
        def public_markets(exchange, *args, **kwargs):
            exchange._api.set_markets(markets)
            exchange._api_async.set_markets(markets)
            if exchange._ws_async is not None:
                exchange._ws_async.set_markets(markets)
            exchange._markets = markets
            exchange._api.options['timeDifference'] = 0
            exchange._api.fetch_time = lambda *a, **kw: int(self.now.timestamp()*1000)
        def public_tiers(exchange, *args, **kwargs):
            exchange._leverage_tiers = tiers
        self.enterContext(patch.object(Binance, 'reload_markets', public_markets))
        self.enterContext(patch.object(Binance, 'fill_leverage_tiers', public_tiers))
        self.enterContext(patch('freqtrade.freqtradebot.RPCManager', return_value=Mock()))
        # Restore the real fixed path writer for this init test; no source/runtime check is patched.
        self.enterContext(patch.object(boot, 'atomic', atomic))
        self.addCleanup(receipt_path.unlink, missing_ok=True)
        try:
            bot = FreqtradeBot(config)  # Real boot wrapper -> original official __init__.
        except Exception as error:
            print(json.dumps(dict(phase='verified-full-init-error', bot_init=False,
                type=type(error).__name__, reason=str(error))), flush=True)
            raise
        self.bot, self.exchange, self.bot_init = bot, bot.exchange, True
        self.addCleanup(bot.cleanup)
        receipt = self.init_receipt = json.loads(receipt_path.read_bytes())
        self.save_evidence('loaded_runtime.json', receipt)
        self.assertIsInstance(bot.exchange, Binance)
        self.assertIs(bot._qf_binding, self.record)
        self.assertEqual(bot.strategy.__file__, str(source_path))
        self.assertEqual(bot.strategy._ft_params_from_file, sidecar['params'])
        self.assertEqual(bot.strategy.minimal_roi, {0: .07})
        self.assertEqual(bot.strategy.stoploss, -.031)
        self.assertIs(bot.strategy.dp, bot.dataprovider)
        self.assertIs(bot.strategy.wallets, bot.wallets)
        self.assertEqual(bot.active_pair_whitelist, self.record['pairs'])
        self.assertEqual(bot.config['max_open_trades'], float('inf'))
        if 'max_open_trades' in sidecar['params']:
            self.assertEqual(bot.strategy.max_open_trades, float('inf'))
        self.assertEqual(bot.config['stake_amount'], 20)
        self.assertEqual(receipt['engine_image'], OFFICIAL_AMD64_IMAGES[self.engine_version])
        self.assertEqual(receipt['package_sha256'], self.record['package_sha256'])
        self.assertEqual(receipt['run_id'], self.record['run_id'])
        for name in ('config_sha256', 'strategy_sha256', 'params_sha256'):
            # config is checked by the hook; its receipt pins the prepared strategy and params.
            path = {'config_sha256': config_path, 'strategy_sha256': source_path,
                    'params_sha256': params_path}[name]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), self.record[name])
        self.assertEqual(receipt['strategy_sha256'], self.record['strategy_sha256'])
        self.assertEqual(receipt['params_sha256'], self.record['params_sha256'])
        self.assertEqual(receipt['params_mode'], 'OFFICIAL_SIDECAR')
        self.assertEqual(Decimal(receipt['capital_usdt']), Decimal(self.allocated_capital))
        self.assertTrue(receipt['dry_run'])
        self.assertFalse(receipt['exchange_credentials_present'])
        print(json.dumps(dict(phase='verified-full-init', bot_init=True, config_files=config['config_files'],
            strategy_file=bot.strategy.__file__, sidecar_loaded=bot.strategy._ft_params_from_file,
            initialization_receipt=receipt), sort_keys=True, default=str), flush=True)

    def prepare_signed_two_coin(self, source, sidecar):
        import cryptography
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        from executor.freqtrade_consumer import config_for
        from executor.intake_v1 import Intake, unpack
        from producer.contract_v1 import canonical, sha256
        from producer.package_v1 import build as build_package
        from tools.build_input_support import build as build_support
        print(json.dumps(dict(phase='TEST-crypto-ready', version=cryptography.__version__)), flush=True)
        fragment = dict(pairs=[ETH, SOL], timeframe='1m', trading_mode='futures',
            margin_mode='isolated', leverage_max=1)
        evidence = dict(data_interval='SYNTHETIC_TEST_ONLY', data_sha256='0'*64,
            freqtrade_version=self.engine_version, fee_basis='MOCK_PUBLIC_METADATA', funding_basis='MOCK_PUBLIC_DATA',
            trade_count='UNKNOWN', profit=0, max_drawdown=0, walk_forward='UNKNOWN', double_cost='UNKNOWN',
            lookahead='UNKNOWN', recursive='UNKNOWN', decision='TEST', generated_at=stamp(self.now))
        files = {'strategy.py': source, 'params.json': json.dumps(sidecar, sort_keys=True).encode(),
            'config_fragment.json': canonical(fragment), 'evidence.json': canonical(evidence)}
        src = self.root/'signed-source'
        src.mkdir()
        for name, raw in files.items():
            (src/name).write_bytes(raw)
        key = Ed25519PrivateKey.generate()  # Ephemeral TEST key; never serialized or printed.
        raw = build_package(src, dict(schema_version=1, producer_id='R141-synthetic-TEST-only',
            package_version='two-coin-1', test=True, strategy_class='EntryStrategy',
            generated_at=stamp(self.now), expires_at=stamp(self.now+timedelta(hours=1))), key)
        manifest, received_files = unpack(raw)
        self.assertEqual(received_files, files)
        intake = Intake(self.root/'signed-intake')
        public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.save_evidence('package.zip', raw)
        self.save_evidence('public_key.hex', (public+'\n').encode())
        self.save_evidence('signed_manifest.json', manifest)
        intake.register(manifest['producer_id'], public, manifest,
            trusted_receipt_sha256=sha256(b'R141 isolated synthetic TEST registration'), receiver='Main')
        first, retransmit = intake.package(raw), intake.package(raw)
        self.save_evidence('intake_first.json', first)
        self.save_evidence('intake_retransmit.json', retransmit)
        self.assertEqual(first['status'], 'VERIFIED')
        self.assertFalse(first['duplicate'])
        self.assertTrue(retransmit['duplicate'])
        self.assertEqual(first['receipt_id'], retransmit['receipt_id'])
        support = self.root/'signed-support'
        support_hashes = build_support(ROOT, support)
        profile = self.root/'signed-native-profile.json'
        profile.write_bytes(canonical(dict(schema_version=1, environment='TEST', exchange='binance',
            account_id='OFFLINE_FT10_SIGNED', source_commit='b'*40, signal_ttl_seconds=120,
            daily_diagnostic=False, legacy_run_ids=[], support_directory=str(support),
            support_sha256=support_hashes, execution_profile=self.record['execution_profile'])))
        profile.chmod(0o444)
        consumer = Consumer(intake, self.root/'signed-consumer')
        prepared = consumer.prepare(first['manifest_sha256'], now=self.now, native_profile=profile)
        run = consumer.directory/prepared['package_sha256']
        inp = run/'input'
        for prepared_name, signed_name in (('strategies/strategy.py', 'strategy.py'),
                ('strategies/strategy.json', 'params.json')):
            self.assertEqual((inp/prepared_name).read_bytes(), files[signed_name])
        self.assertEqual(json.loads((inp/'config.json').read_bytes()), config_for(fragment))
        self.assertEqual(prepared['pairs'], fragment['pairs'])
        self.assertEqual(prepared['package_sha256'], first['manifest_sha256'])
        self.assertEqual(prepared['config_sha256'], sha256((inp/'config.json').read_bytes()))
        resumed = consumer.prepare(first['manifest_sha256'], now=self.now, native_profile=profile)
        self.assertTrue(resumed['resumed'])
        self.assertEqual(resumed['run_id'], prepared['run_id'])
        with intake.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM packages').fetchone()[0], 1)
        with consumer.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM runs').fetchone()[0], 1)
        record = json.loads((inp/'binding.json').read_bytes())
        self.save_evidence('prepared_binding.json', record)
        self.save_evidence('prepared_config.json', (inp/'config.json').read_bytes())
        self.save_evidence('prepare_resume.json', resumed)
        print(json.dumps(dict(phase='TEST-signed-two-coin-prepared', receipt=first,
            retransmit_receipt=retransmit['receipt_id'], signed_pairs=fragment['pairs'],
            prepared_binding=record, prepare_resumed=resumed['resumed'],
            market_data='MOCK_PUBLIC_DATA', profitability='UNPROVEN')), flush=True)
        return consumer, record, inp, run/'state'

    @unittest.skipUnless(platform.machine() in ('x86_64', 'amd64'),
        'Signed-package real init requires the verified official amd64 runtime.')
    def test_signed_two_coin_package_prepares_then_loads_same_input(self):
        sidecar = dict(strategy_name='EntryStrategy', params=dict(roi={'0': .07},
            stoploss={'stoploss': -.031}), ft_stratparam_v=1, export_time=stamp(self.now))
        source = ('from freqtrade.strategy import IStrategy\n\n'+inspect.getsource(EntryStrategy)).encode()
        consumer, record, prepared_input, state = self.prepare_signed_two_coin(source, sidecar)
        self.assertTrue(Path('/input').is_dir() and Path('/state').is_dir())
        for path in prepared_input.iterdir():
            dest = Path('/input')/path.name
            self.assertFalse(dest.exists(), 'Refuse to replace existing fixture: '+str(dest))
            if path.is_dir():
                self.addCleanup(shutil.rmtree, dest)
                shutil.copytree(path, dest)
            else:
                self.addCleanup(dest.unlink, missing_ok=True)
                shutil.copy2(path, dest)
        self.consumer, self.record, self.state = consumer, record, state
        self.control = state.parent/'control'
        self.control.mkdir()
        self.guard = boot.EntryGuard(record, self.control/'entry_gate.json', state)
        self.lock = self.enterContext(open(state/'worker.lock', 'a'))
        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.ordinary = OrdinaryAccount(record, self.guard, self.lock,
            control_owner=os.getuid(), clock=lambda: self.now)
        self.peer = NativeAccountRoot(consumer, record, worker_uid=os.getuid(), clock=lambda: self.now)
        self.allocated_capital = 500  # Exact config_for budget; distinct from the 60-USDT entry test.
        self.rebind_official_hooks()
        self.run_verified_init(Path('/input/config.json'), Path('/input/strategies/strategy.py'),
            Path('/input/strategies/strategy.json'), sidecar, loader_options=dict(
                strategy=record['strategy_class'], strategy_path='/input/strategies',
                user_data_dir=str(self.root), db_url='sqlite:///'+str(state/'trades.dryrun.sqlite')))


if __name__ == '__main__':
    unittest.main()
