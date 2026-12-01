"""Offline ARM64 Freqtrade: public market fixtures, genuine strategy and dry-run persistence."""
from contextlib import closing
import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import platform
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from tests import test_forward_paper_prepare as original
from tests import test_freqai_frozen_strategy as numerical

P = original.P


@unittest.skipUnless(platform.system() == 'Linux' and platform.machine() in ('aarch64', 'arm64'),
                     'fixed Mini ARM64 Freqtrade 2026.10')
class PaperProcess(unittest.TestCase):
    entry_side = 'long'
    peer_signal = False
    forward_engine = '2026.10'

    def setUp(self):
        self.reference_fees = self._testMethodName.startswith('test_reference_fee_native_')
        self.selected_index = int(self._testMethodName.endswith('_sol'))
        if self._testMethodName == 'test_native_arm_worker_short_and_closed_round' or self.selected_index:
            self.entry_side = 'short'
        self.now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        anchor = self.now - timedelta(minutes=14)
        stamp = lambda minute: (anchor + timedelta(minutes=minute)).isoformat()
        def models():
            exported = numerical.exports()
            for i, model in enumerate(exported.values()):
                model['trained_timestamp'] = int((self.now - timedelta(minutes=75)).timestamp())
                model['model_version'] = 'synthetic_' + str(model['trained_timestamp'])
                # Synthetic fitted fixtures; all predictions still come from rendered inference.
                idx = model['targets'].index('&-return_60m')
                model['coefficients'][idx] = [0.] * len(model['coefficients'][idx])
                forecast = {'long': .004, 'short': -.004}[self.entry_side] if self.peer_signal or i == self.selected_index else 0.
                model['intercept'][idx] = model['label_scaler']['min'][idx] + forecast * model['label_scaler']['scale'][idx]
            return exported
        f = self.f = original.ForwardPrepare()
        self.addCleanup(f.doCleanups)
        with patch.object(original.fixture, 'stamp', stamp), patch.object(original, 'stamp', stamp), \
                patch.object(original, 'exports', models):
            f.setUp()
            fee, _ = f.current_commission(stamp(12), stamp(75))
            packet = json.loads(fee.read_bytes())
            packet.update(schema_version=1, producer_id='research-01', account_scope=['LIVE','binance','SYNTHETIC'],
                          reader_source_commit='5'*40, valid_until=stamp(75).replace('+00:00','Z'))
            for ref in packet['original_sources']:
                ref['received_at'] = stamp(12).replace('+00:00','Z')
            fee.write_bytes(P.S.canonical(packet))
            observations = P.execution_commission_projection(fee.read_bytes(), f.costs, producer='research-01',
                account_scope=packet['account_scope'], reader_source_commit=packet['reader_source_commit'], at=stamp(14))
            runtime_commission = self.reference_fees or self._testMethodName == 'test_current_commission_bridge_required'
            current_costs = dict(execution_commission_path=str(fee), commission_observations=observations,
                                 runtime_commission=runtime_commission)
            with patch.object(P.S, 'now', return_value=stamp(14)):
                if self.forward_engine == '2026.11':
                    self.forward_config = dict(f.ft11_config(stamp), **current_costs)
                    prepared = P.prepare(f.root, **self.forward_config)
                else:
                    prepared = f.prepare(**current_costs)
        self.assertEqual(prepared['state'], 'PREPARED_UNSIGNED', prepared)
        kw = prepared['publish_kwargs']
        meta = kw['outbox_metadata']
        self.prepared = (f.root / meta['deployment_ref']['path']).parent / 'PREPARED.json'
        self.files = kw['files']
        self.pairs = json.loads(kw['files']['config_fragment.json'])['pairs']
        self.unsigned = P.S.canonical(dict(schema_version=1, producer_id=kw['producer_id'],
            package_version=kw['package_version'], strategy_class=kw['strategy_class'], test=True,
            generated_at=self.now.strftime('%Y-%m-%dT%H:%M:%SZ'),
            expires_at=P.E._time(kw['not_after']).strftime('%Y-%m-%dT%H:%M:%SZ'), files={
                name:dict(sha256=P.S.digest(raw),bytes=len(raw)) for name, raw in kw['files'].items()}))
        self.digest = P.S.digest(self.unsigned)
        self.state_root = f.f.root / 'paper'
        self.state_root.mkdir(mode=0o700)
        self.run_id = 'paper-' + self.digest[:32]
        self.strategy_class = kw['strategy_class']
        self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('NETWORK_FORBIDDEN')))
        if self.reference_fees:
            self.fee_publish = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['QF_TEST_FEE_PUBLISH'])))
            self.fee_spec = dict(directory=str(Path(os.environ['QF_TEST_FEE_READONLY'])/self.fee_publish.name),
                                 owner_uid=os.getuid())
            self.fee_doc = packet
            self.entry_fee_sha = self.publish_fees(('.00015','.00035'),('.00022','.00047'))

    def publish_fees(self, eth, sol):
        for ref, rates in zip(self.fee_doc['original_sources'], (eth,sol), strict=True):
            item = json.loads(base64.b64decode(ref['body_base64']))
            item.update(makerCommissionRate=rates[0], takerCommissionRate=rates[1])
            data = P.S.canonical(item)
            ref.update(body_base64=base64.b64encode(data).decode(), sha256=P.S.digest(data), bytes=len(data))
        raw = P.S.canonical(self.fee_doc)
        (self.fee_publish/'CURRENT.json').write_bytes(raw)
        return P.S.digest(raw)

    @staticmethod
    def position_policy():
        from executor.position_policy import dynamic_policy
        return dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60)

    def stage(self, *, account_policy=None, **opening):
        from producer.nr_paper_process import stage
        return stage(self.prepared, P.S.file_hash(self.prepared), self.unsigned, self.digest,
                     pairs=self.pairs, state_root=self.state_root, run_id=self.run_id,
                     account_policy=self.position_policy() if account_policy is None else account_policy, **opening)

    def make_bot(self, receipt):
        from freqtrade.configuration import Configuration
        from freqtrade.enums import RunMode
        from freqtrade.exchange.binance import Binance
        from freqtrade.freqtradebot import FreqtradeBot
        from producer.nr_paper_process import config_for_worker

        markets = {}
        for pair in self.pairs:
            base = pair.split('/')[0]
            markets[pair] = dict(id=base+'USDT', symbol=pair, base=base, quote='USDT', settle='USDT',
                active=True, type='swap', spot=False, swap=True, future=False, contract=True, linear=True,
                inverse=False, contractSize=1., maker=.0008, taker=.0008,
                precision={'amount':.001,'price':.01}, limits={'amount': {'min':.001,'max':10000},
                'cost': {'min':5,'max':1000000}}, info={'filters':[
                    {'filterType':'LOT_SIZE','minQty':'.001','maxQty':'10000','stepSize':'.001'},
                    {'filterType':'MIN_NOTIONAL','notional':'5'}]})
        def reload(exchange, *args, **kwargs):
            for client in (exchange._api, exchange._api_async):
                client.set_markets(markets)
            exchange._markets = markets
            exchange._api.options['timeDifference'] = 0
            exchange._api.fetch_time = lambda *a, **kw: int(self.now.timestamp()*1000)
        def tiers(exchange, *args, **kwargs):
            exchange._leverage_tiers = {p:[dict(minNotional=0,maxNotional=1000000,maintenanceMarginRate=.004,
                                               maxLeverage=1,maintAmt=0)] for p in markets}
        self.policy = self.position_policy()
        account = self.state_root / self.digest / 'state'
        account.mkdir(parents=True, exist_ok=True)
        userdata = account / 'user_data'
        userdata.mkdir(exist_ok=True)
        self.db = account / 'trades.dryrun.sqlite'
        config_for_worker(receipt, account_policy=self.policy, simulation_wallet=500,
                          paper_commission=(json.loads((Path(receipt['input_dir'])/'binding.json').read_bytes()).get('paper_commission')
                            if (Path(receipt['input_dir'])/'binding.json').is_file() else getattr(self,'fee_spec',None)))
        cfg_path = account / 'nr_worker_config.json'
        raw = Configuration({'config':[str(cfg_path)]}, RunMode.DRY_RUN).get_config()
        with patch.object(Binance, 'reload_markets', reload), patch.object(Binance, 'fill_leverage_tiers', tiers):
            bot = FreqtradeBot(raw)
        self.addCleanup(bot.cleanup)
        self.assertEqual(Path(bot.strategy.__file__).read_bytes(), self.files['strategy.py'])
        self.assertIs(bot.strategy.wallets, bot.wallets)
        self.rates = {p:100. for p in self.pairs}
        self.enterContext(patch.object(bot.exchange, 'get_rate', side_effect=lambda pair, **_:self.rates[pair]))
        self.enterContext(patch.object(bot.exchange, 'fetch_l2_order_book', side_effect=lambda pair, limit:{
            'bids':[[self.rates[pair],1000.]], 'asks':[[self.rates[pair],1000.]]}))
        self.enterContext(patch.object(bot.exchange, 'get_funding_fees', return_value=0.))
        self.enterContext(patch.object(bot.dataprovider, 'funding_rate', side_effect=lambda pair:{
            'fundingTimestamp':int((self.now+timedelta(hours=4)).timestamp()*1000)}))
        return bot

    def analyze(self, bot, *, age_minutes=0):
        import pandas as pd
        fixture = numerical.FrozenStrategy()
        fixture.setUp()
        bars = fixture.bars.copy()
        closed_at = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=age_minutes)
        bars['date'] = pd.date_range(end=closed_at-timedelta(minutes=1), periods=len(bars), freq='1min')
        frames = {}
        for pair in self.pairs:
            frame = bot.strategy.advise_indicators(bars.copy(), {'pair':pair})
            frames[pair] = bot.strategy.advise_entry(frame, {'pair':pair})
        for flag, side in (('enter_long', 'long'), ('enter_short', 'short')):
            selected = getattr(self, 'selected_index', 0)
            self.assertEqual(int(frames[self.pairs[selected]].iloc[-1][flag]), int(self.entry_side == side))
            self.assertEqual(int(frames[self.pairs[1-selected]].iloc[-1][flag]),
                             int(self.peer_signal and self.entry_side == side))
        for frame in frames.values():
            self.assertEqual(int(frame.iloc[-1]['do_predict']), 1)
        self.enterContext(patch.object(bot.dataprovider, 'get_analyzed_dataframe',
            side_effect=lambda pair, timeframe:(frames[pair],self.now)))
        return frames

    def gate(self, receipt, *, register):
        from executor.account_gate_v1 import AccountGate
        from executor.account_native_client import WorkerPermit
        from executor.freqtrade_bootstrap import EntryGuard
        from executor.freqtrade_consumer import Consumer
        from producer.node_runtime_v1 import LOCAL_ENGINE, LOCAL_IMAGE

        consumer = Consumer(None, self.state_root)
        account_id = 'SYNTHETIC_NR_' + self.digest[:16]
        gate = AccountGate(consumer.db, environment='TEST', exchange='binance',
                           account_id=account_id, policy=self.policy)
        if register:
            # Fixture-owned enrollment occurs only after the real bot loaded the resolver source.
            profile = dict(scope='ISOLATED_ARM64_DRYRUN_COMPONENT_FIXTURE', engine=dict(LOCAL_ENGINE, image=LOCAL_IMAGE))
            scope = dict(environment='TEST', exchange='binance', account_id=account_id,
                         run_id=self.run_id, package_sha256=self.digest, live_enabled=False, legacy_run_ids=[],
                         execution_profile_sha256=P.S.digest(profile), account_policy=self.policy,
                         signal_ttl_seconds=self.policy['signal_ttl_seconds'], simulation_wallet='500',
                         adapter_status='TEST_NATIVE_SHARED_BRIDGE_V2', entry_mode='ORDINARY')
            binding = dict(run_id=self.run_id, package_sha256=self.digest, pairs=self.pairs,
                           strategy_class=receipt['strategy_class'], strategy_sha256=P.S.digest(self.files['strategy.py']),
                           mode='DRYRUN', freqtrade_version_required='2026.10', execution_profile=profile,
                           execution_profile_sha256=P.S.digest(profile), account_gate_scope=scope,
                           account_gate_config_sha256=P.S.digest(scope))
            state = self.db.parent
            WorkerPermit(binding, EntryGuard(binding, state/'control.json', state), control_owner=os.getuid())
            with consumer.connect() as db:
                db.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                           (self.digest, self.run_id, 'RUNNING', self.now.isoformat(), json.dumps(binding)))
        with closing(sqlite3.connect(gate.path.as_uri()+'?mode=ro', uri=True)) as db:
            raw, = db.execute('SELECT record FROM runs WHERE run_id=?', (self.run_id,)).fetchone()
        self.registered_binding = json.loads(raw)
        return gate

    def open_fixture(self, receipt):
        from freqtrade.persistence import Trade
        from producer.nr_paper_process import load_staged, plan_before_entry

        resolver = load_staged(receipt)
        self.assertEqual(type(resolver).__name__, receipt['strategy_class'])
        bot = self.make_bot(receipt)
        self.analyze(bot, age_minutes=1)
        self.gate(receipt, register=True)
        pair = self.pairs[0]
        plan = lambda: plan_before_entry(bot, self.registered_binding, receipt, pair, self.rates[pair], 'long')
        with self.assertRaisesRegex(ValueError, 'nr_paper_signal_ttl'):
            plan()
        frames = self.analyze(bot)
        with patch.dict(bot.config, fee=.001):
            with self.assertRaisesRegex(ValueError, 'sdk_commission_rate'):
                plan()
        model = bot.strategy.model_exports[pair]
        with patch.dict(model, intercept=[x + .001 for x in model['intercept']]):
            with self.assertRaisesRegex(ValueError, 'loaded_weights'):
                plan()
        self.assertFalse((self.db.parent/'paper_entry_plans').exists())
        order, position = plan()
        path, = (self.db.parent/'paper_entry_plans').glob('*.json')
        raw = path.read_bytes()
        self.assertEqual(P.S.digest(raw), path.stem)
        original_plan = json.loads(raw)
        self.assertEqual((original_plan['order_plan'], original_plan['position_plan']), (order, position))
        for symbol, frame in frames.items():
            self.assertEqual(original_plan['opportunities'][symbol], frame.iloc[-1]['qf_frozen_signal_context'])
        wallet = json.loads((self.db.parent/'paper_wallet_before_entry'/(position['source_sha256']+'.json')).read_bytes())
        self.assertEqual(original_plan['account_source_sha256'], wallet['source_sha256'])
        self.assertEqual(wallet['account_scope'][0], 'TEST')
        self.assertEqual(wallet['closed_trade_count'], 0)
        self.assertEqual(position['observed_at'], wallet['observed_at'])
        # The fixture dispatches this plan explicitly; no autonomous reservation is being exercised.
        tag = frames[pair].iloc[-1]['enter_tag']
        self.assertTrue(bot.execute_entry(pair, float(position['margin']), float(order['price']), enter_tag=tag))
        Trade.commit()
        trade, = Trade.get_open_trades()
        entry, = trade.orders
        self.assertEqual(trade.amount, float(order['amount']))
        self.assertEqual(entry.status, 'closed')
        self.assertEqual(entry.order_type, order['ordertype'])
        return dict(open_pid=os.getpid(), trade_id=trade.id, entry_id=entry.order_id,
                    plan_sha256=path.stem, wallet_sha256=wallet['source_sha256'],
                    predictions={symbol:float(frame.iloc[-1]['&-return_60m']) for symbol,frame in frames.items()})

    def test_plan_entry_restart_and_close(self):
        import subprocess
        import sys
        from freqtrade.enums import ExitCheckTuple, ExitType
        from freqtrade.persistence import Trade
        from producer.nr_paper_process import plan_before_entry
        from producer.paper_account_snapshot import flat_wallet_before_entry

        receipt = self.stage()
        self.assertEqual(receipt['state'], 'STAGED_UNSIGNED')
        self.assertFalse((self.state_root/'consumer.sqlite3').exists())
        command = subprocess.run([sys.executable, '-m', __name__.replace('__main__','tests.test_nr_paper_process'),
                                  'open-fixture'], input=json.dumps([self.now.isoformat(), receipt]),
                                 text=True, stdout=subprocess.PIPE, timeout=60, check=True)
        opened = json.loads(command.stdout.strip().splitlines()[-1])
        self.assertNotEqual(opened['open_pid'], os.getpid())
        self.assertEqual(self.stage(), receipt)
        bot = self.make_bot(receipt)
        self.analyze(bot)
        gate = self.gate(receipt, register=False)
        pair = self.pairs[0]
        with self.assertRaisesRegex(ValueError, 'paper_wallet_position_or_order_open'):
            plan_before_entry(bot, self.registered_binding, receipt, pair, self.rates[pair], 'long')
        trade, = Trade.get_open_trades()
        self.assertEqual((trade.id,trade.orders[0].order_id), (opened['trade_id'],opened['entry_id']))
        self.rates[pair] = 103.
        # The test advances only the strategy decision clock to its 60m horizon.
        reason = bot.strategy.custom_exit(pair, trade, trade.open_date_utc+timedelta(minutes=60), self.rates[pair], 0.)
        self.assertEqual(reason, 'freqai_horizon_due')
        self.assertTrue(bot.execute_trade_exit(trade, self.rates[pair], ExitCheckTuple(ExitType.CUSTOM_EXIT, reason)))
        Trade.commit()
        with closing(sqlite3.connect(self.db.as_uri()+'?mode=ro', uri=True)) as db:
            db.row_factory = sqlite3.Row
            orders = [dict(x) for x in db.execute('SELECT order_id, ft_order_side, status, average, filled FROM orders ORDER BY id')]
            closed, = [dict(x) for x in db.execute('SELECT id,is_open,exit_reason,close_profit_abs,fee_open_cost,fee_open_currency,fee_close_cost,fee_close_currency,funding_fees FROM trades')]
        self.assertEqual([(o['ft_order_side'],o['status']) for o in orders], [('buy','closed'),('sell','closed')])
        self.assertEqual((orders[0]['order_id'],orders[1]['average']), (opened['entry_id'],103.))
        self.assertNotEqual(orders[0]['order_id'], orders[1]['order_id'])
        self.assertEqual((closed['id'],closed['is_open'],closed['exit_reason']), (opened['trade_id'],0,reason))
        after = flat_wallet_before_entry(bot.wallets, registry=gate.path, binding=self.registered_binding)
        self.assertEqual(after['closed_trade_count'], 1)
        print('NR_PAPER_FIXTURE '+json.dumps(dict(opened, reopen_pid=os.getpid(), stage=receipt,
            wallet_after=after, closed=closed, orders=orders,
            wallet_before=json.loads((self.db.parent/'paper_wallet_before_entry'/(opened['wallet_sha256']+'.json')).read_bytes()),
            plan=json.loads((self.db.parent/'paper_entry_plans'/(opened['plan_sha256']+'.json')).read_bytes())), sort_keys=True), flush=True)

    def test_current_commission_bridge_required(self):
        from producer.nr_paper_process import load_staged, plan_before_entry

        receipt = self.stage()
        load_staged(receipt)
        bot = self.make_bot(receipt)
        self.gate(receipt, register=True)
        with self.assertRaisesRegex(ValueError, 'current_commission_bridge_required'):
            plan_before_entry(bot, self.registered_binding, receipt, self.pairs[0], 100., 'long')
        self.assertFalse((self.db.parent/'paper_entry_plans').exists())
        with closing(sqlite3.connect(self.db.as_uri()+'?mode=ro', uri=True)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM orders').fetchone(), (0,))

    def test_registered_policy_matches_frozen_config_wallet_and_native_plan(self):
        from producer.nr_paper_process import load_staged, plan_before_entry
        receipt = self.stage()
        public_raw = (Path(receipt['input_dir'])/'public_config.json').read_bytes()
        self.assertEqual(P.S.digest(public_raw), receipt['public_config_sha256'])
        policy_sha = json.loads(public_raw)['position_policy_sha256']
        self.assertEqual(policy_sha, P.S.digest(self.position_policy()))
        load_staged(receipt)
        bot = self.make_bot(receipt)
        self.analyze(bot)
        gate = self.gate(receipt, register=True)
        with closing(sqlite3.connect(gate.path.as_uri()+'?mode=ro', uri=True)) as db:
            stored, = db.execute('SELECT record FROM runs WHERE digest=? AND run_id=?', (self.digest,self.run_id)).fetchone()
        self.assertEqual(policy_sha, P.S.digest(json.loads(stored)['account_gate_scope']['account_policy']))
        _, position = plan_before_entry(bot, self.registered_binding, receipt, self.pairs[0], 100., 'long')
        file, = (self.db.parent/'paper_entry_plans').glob('*.json')
        plan = json.loads(file.read_bytes())
        self.assertEqual(file.stem, P.S.digest(plan))
        self.assertEqual(plan['position_plan'], position)
        wallet = json.loads((self.db.parent/'paper_wallet_before_entry'/(position['source_sha256']+'.json')).read_bytes())
        self.assertEqual((P.S.digest(plan['position_plan']['policy']), wallet['account_policy_sha256']), (policy_sha,policy_sha))
        print('NR_PAPER_POLICY', json.dumps(dict(position_policy_sha256=policy_sha, plan_sha256=file.stem,
              wallet_sha256=wallet['source_sha256'], public_config_sha256=receipt['public_config_sha256'])), flush=True)

    def test_changed_policy_refused_at_worker_and_registered_run(self):
        from producer.nr_paper_process import config_for_worker, load_staged, plan_before_entry
        receipt = self.stage()
        changed = dict(self.position_policy(), drawdown_fraction='0.19')
        with self.assertRaisesRegex(ValueError, 'exclusive_output_conflict:public_config.json'):
            self.stage(account_policy=changed)
        self.assertEqual(self.stage(), receipt)
        with self.assertRaisesRegex(ValueError, 'nr_paper_worker_position_policy'):
            config_for_worker(receipt, account_policy=changed, simulation_wallet=500)
        self.assertFalse((self.state_root/self.digest/'state/nr_worker_config.json').exists())
        load_staged(receipt)
        bot = self.make_bot(receipt)
        self.analyze(bot)
        self.policy = changed
        self.gate(receipt, register=True)
        with self.assertRaisesRegex(ValueError, 'nr_paper_registered_position_policy'):
            plan_before_entry(bot, self.registered_binding, receipt, self.pairs[0], 100., 'long')
        self.assertFalse((self.db.parent/'paper_entry_plans').exists())
        with closing(sqlite3.connect(self.db.as_uri()+'?mode=ro', uri=True)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM orders').fetchone(), (0,))

    def test_wrong_unsigned_pair_scope_and_changed_source(self):
        from producer.nr_paper_process import load_staged, stage
        args = (self.prepared, P.S.file_hash(self.prepared), self.unsigned, self.digest)
        with self.assertRaisesRegex(ValueError, 'nr_paper_unsigned_manifest'):
            stage(*args[:3], '0'*64, pairs=self.pairs, state_root=self.state_root, run_id=self.run_id,
                  account_policy=self.position_policy())
        with self.assertRaisesRegex(ValueError, 'nr_paper_pair_or_config'):
            stage(*args, pairs=self.pairs[::-1], state_root=self.state_root, run_id=self.run_id,
                  account_policy=self.position_policy())
        self.assertFalse((self.state_root/self.digest).exists())
        receipt = self.stage()
        source = Path(receipt['input_dir'])/'strategies/strategy.py'
        source.write_bytes(source.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError, 'nr_paper_stage_file'):
            load_staged(receipt)
        self.assertFalse((self.state_root/'consumer.sqlite3').exists())


    def test_native_arm_worker_permit_and_closed_round(self):
        self.native_arm_round()

    def test_native_arm_worker_short_and_closed_round(self):
        self.native_arm_round()

    @unittest.skipUnless(os.environ.get('QF_TEST_FEE_READONLY'), 'requires a read-only fee publication mount')
    def test_reference_fee_native_eth(self):
        self.native_arm_round()

    @unittest.skipUnless(os.environ.get('QF_TEST_FEE_READONLY'), 'requires a read-only fee publication mount')
    def test_reference_fee_native_sol(self):
        self.native_arm_round()

    def native_arm_round(self):
        import fcntl
        from contextlib import ExitStack

        from executor import freqtrade_bootstrap as boot
        from executor.account_native_client import MINI_PAPER_PROFILE, MINI_TEST_FT10_ENGINE, atomic, h
        from executor.account_native_ordinary import OrdinaryAccount
        from executor.account_native_root import NativeAccountRoot
        from executor.daily_probe_ctl import Blocked, stamp
        from executor.feedback_v1 import retain_entry_request_originals, rounds
        from executor.freqtrade_consumer import Consumer, _json
        from executor.freqtrade_supervisor import collect_native, risk_control
        from freqtrade.enums import ExitCheckTuple, ExitType
        from freqtrade.exchange import Exchange
        from freqtrade.freqtradebot import FreqtradeBot
        from freqtrade.persistence import Trade
        from producer.nr_paper_outcome import read_closed_round
        from producer.nr_paper_process import config_for_worker

        receipt = self.stage()
        input_root = Path(receipt['input_dir'])
        run_root = input_root.parent
        state = run_root / 'state'
        control = run_root / 'control'
        state.mkdir()
        control.mkdir()
        policy = self.position_policy()
        config_for_worker(receipt, account_policy=policy, simulation_wallet=500, paper_commission=getattr(self,'fee_spec',None))
        config_path = input_root / 'config.json'
        config_path.write_bytes((state / 'nr_worker_config.json').read_bytes())

        profile = dict(scope=MINI_PAPER_PROFILE, engine=MINI_TEST_FT10_ENGINE)
        account_scope = dict(
            environment='TEST', exchange='binance', account_id='MINI_PAPER_' + self.digest[:16],
            run_id=self.run_id, package_sha256=self.digest, live_enabled=False, legacy_run_ids=[],
            execution_profile_sha256=h(profile), account_policy=policy,
            signal_ttl_seconds=policy['signal_ttl_seconds'], simulation_wallet='500',
            adapter_status='TEST_NATIVE_SHARED_BRIDGE_V2', entry_mode='STRATEGY', source_commit='5' * 40,
        )
        record = dict(
            run_id=self.run_id, package_sha256=self.digest, pairs=self.pairs,
            strategy_class=receipt['strategy_class'], strategy_sha256=P.S.digest(self.files['strategy.py']),
            mode='DRYRUN', freqtrade_version_required='2026.10', execution_profile=profile,
            execution_profile_sha256=h(profile), expires_at=receipt['expires_at'],
            native_profile_sha256=h(profile), params_mode='DEFAULTS',
            params_sha256=P.S.digest(self.files['params.json']), config_sha256=P.S.file_hash(config_path),
            account_execution_role='ORIGINAL_STRATEGY', account_gate_scope=account_scope,
            account_gate_config_sha256=h(account_scope), daily_support_sha256={}, paper_stage_sha256=h(receipt),
        )
        if self.reference_fees:
            record['paper_commission'] = self.fee_spec
        (input_root / 'binding.json').write_bytes(_json(record))
        consumer = Consumer(None, self.state_root)
        guard = boot.EntryGuard(record, control / 'entry_gate.json', state)
        lock = self.enterContext((state / 'worker.lock').open('a'))
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        ordinary = OrdinaryAccount(record, guard, lock, control_owner=os.getuid())
        root = NativeAccountRoot(consumer, record, worker_uid=os.getuid())

        live_scope = dict(account_scope, environment='LIVE', live_enabled=True)
        with self.assertRaisesRegex(Blocked, 'account_fixed_engine_profile_required'):
            boot.verify_engine_runtime(dict(record, mode='LIVE', account_gate_scope=live_scope), mini_paper=True)
        with self.assertRaisesRegex(RuntimeError, 'official_2026_10_native_TEST_runtime_required'):
            boot.install_hooks(record, guard, ordinary=ordinary)
        with self.assertRaisesRegex(RuntimeError, 'mini_paper_stage_binding'):
            boot.install_hooks(record, guard, ordinary=ordinary, paper_stage=dict(receipt, input_dir=str(state)))

        saved = self.enterContext(ExitStack())
        for cls, methods in (
            (FreqtradeBot, ('__init__', 'process', 'execute_entry', 'get_valid_enter_price_and_stake', 'execute_trade_exit')),
            (Exchange, ('create_order', 'fetch_dry_run_order', 'cancel_order')),
        ):
            for method in methods:
                saved.enter_context(patch.object(cls, method, getattr(cls, method)))
        boot.install_hooks(record, guard, ordinary=ordinary, paper_stage=receipt)
        raw_config = json.loads(config_path.read_bytes())
        with self.assertRaisesRegex(RuntimeError, 'mini_paper_keyless_private_database_required'):
            FreqtradeBot(dict(raw_config, db_url='sqlite:////shared/other.sqlite'))
        with self.assertRaisesRegex(RuntimeError, 'mini_paper_keyless_private_database_required'):
            FreqtradeBot(dict(raw_config, exchange=dict(raw_config['exchange'], ccxt_config={'apiKey':'FIXTURE'})))
        bot = self.make_bot(receipt)
        loaded = json.loads((state / 'loaded_runtime.json').read_bytes())
        self.assertEqual((loaded['engine_platform'], loaded['dry_run'], loaded['exchange_credentials_present']),
                         ('linux/arm64', True, False))
        self.assertEqual(loaded['run_id'], self.run_id)
        with consumer.connect() as conn:
            conn.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                         (self.digest, self.run_id, 'RUNNING', loaded['started_at'], json.dumps(record)))

        frames = self.analyze(bot)
        pair = self.pairs[self.selected_index]
        tag = frames[pair].iloc[-1]['enter_tag']
        is_short = self.entry_side == 'short'
        previous = None

        def poll():
            nonlocal previous
            now = datetime.now(timezone.utc)
            snapshot = collect_native(state, record)
            quotes = {p: dict(mark=str(self.rates[p]), observed_at=stamp(now)) for p in self.pairs}
            view = risk_control(snapshot, quotes, record, previous, now=now)
            previous = view
            account = root.update(snapshot, view, lambda pairs: {p: quotes[p] for p in pairs}, quotes=quotes)
            atomic(control / 'entry_gate.json', dict(view, account_gate=account), mode=0o444)
            return snapshot, view, account

        poll()
        self.assertFalse(bot.execute_entry(pair, 20., 100., enter_tag=tag, is_short=is_short))
        with closing(sqlite3.connect(guard.db.as_uri() + '?mode=ro', uri=True)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM account_native_paper_permits').fetchone(), (0,))
        _, _, authorized = poll()
        self.assertEqual(authorized['permit_state'], 'AUTHORIZED',
                         json.loads((control / 'account_permit.json').read_bytes()))
        with (control / 'account_permit.json').open('rb') as f:
            permit_original = f.read()
        if self.reference_fees:
            original = (self.fee_publish/'CURRENT.json').read_bytes()
            self.publish_fees(('.00015','.00036'),('.00022','.00048'))
            self.assertFalse(bot.execute_entry(pair, 20., 100., enter_tag=tag, is_short=is_short))
            self.assertEqual(len(Trade.get_open_trades()), 0)
            (self.fee_publish/'CURRENT.json').write_bytes(original)
        self.assertTrue(bot.execute_entry(pair, 20., 100., enter_tag=tag, is_short=is_short))
        Trade.commit()
        trade, = Trade.get_open_trades()
        self.assertEqual(trade.is_short, is_short)
        entry_id = trade.orders[0].order_id
        self.assertFalse(bot.execute_entry(pair, 20., 100., enter_tag=tag, is_short=is_short))
        _, _, returned = poll()
        self.assertEqual(returned['last_intent_id'], authorized['last_intent_id'])

        exit_rate = 97. if is_short else 103.
        if self.reference_fees:
            exit_fee_sha = self.publish_fees(('.00014','.00033'),('.00021','.00043'))
        self.rates[pair] = exit_rate
        reason = bot.strategy.custom_exit(pair, trade, trade.open_date_utc + timedelta(hours=1), exit_rate, 0.)
        self.assertEqual(reason, 'freqai_horizon_due')
        self.assertTrue(bot.execute_trade_exit(trade, exit_rate, ExitCheckTuple(ExitType.CUSTOM_EXIT, reason)))
        Trade.commit()

        snapshot, view, final_account = poll()
        snapshot = retain_entry_request_originals(state, record, snapshot)
        self.assertEqual(snapshot['entry_request_evidence_status'], 'AVAILABLE', snapshot)
        request, = snapshot['entry_request_originals']
        self.assertEqual(request['order_id'], entry_id)
        _, closed = rounds(record, snapshot, view)
        closed_round, = closed
        self.assertEqual((closed_round['entry_order_id'], closed_round['reconcile']), (entry_id, 'PASS'))
        self.assertEqual(closed_round['mode'], 'DRYRUN')
        self.assertEqual(snapshot['completed_rounds'], 1)
        with closing(sqlite3.connect(guard.db.as_uri() + '?mode=ro', uri=True)) as conn:
            original_row, = conn.execute('SELECT phase,order_id FROM account_native_requests')
            client, permit_sha, permit_raw, consumed_at = conn.execute(
                'SELECT client_id,permit_sha256,permit_body,consumed_at FROM account_native_paper_permits'
            ).fetchone()
            self.assertEqual(conn.execute('SELECT count(*) FROM account_native_paper_permits').fetchone(), (1,))
        self.assertEqual(original_row, ('ORDER_RETURNED', entry_id))
        self.assertEqual((client, permit_sha, permit_raw), (request['client_id'], P.S.digest(permit_original), permit_original))
        self.assertNotEqual((control / 'account_permit.json').read_bytes(), permit_raw)
        checked = json.loads(permit_raw)
        self.assertLessEqual(boot.parsed(checked['observed_at']), boot.parsed(consumed_at))
        self.assertLess(boot.parsed(consumed_at), boot.parsed(checked['valid_until']))
        plan, = (state / 'paper_entry_plans').glob('*.json')
        outcome = read_closed_round(self.state_root, run_id=self.run_id, package_sha256=self.digest,
                                    public_config_sha256=receipt['public_config_sha256'], plan_sha256=plan.stem,
                                    control_sha256=P.S.file_hash(guard.control))
        self.assertEqual((outcome['state'], outcome['permit_sha256'], outcome['event']['entry_order_id']),
                         ('CLOSED', permit_sha, entry_id))
        self.assertEqual(outcome['round_execution']['direction'], self.entry_side.upper())
        if self.reference_fees:
            from producer.nr_paper_fees import read_paper_fill_fee, read_paper_plan_fees
            original = json.loads(plan.read_bytes())
            original_decisions = read_paper_plan_fees(self.state_root, record, plan_sha256=plan.stem)
            decisions = original_decisions['decisions']
            actual_request = json.loads(request['body'])
            self.assertEqual(P.S.digest(decisions), actual_request['position_plan']['paper_fee_decisions_sha256'])
            self.assertEqual(P.S.digest(original_decisions['source_raw'].encode()), self.entry_fee_sha)
            self.assertEqual((original_decisions['order_id'],original_decisions['request_sha256']),
                             (entry_id,request['body_sha256']))
            self.assertEqual(set(decisions),set(self.pairs))
            self.assertEqual(decisions[self.pairs[1-self.selected_index]]['flags'], [0,0])
            self.assertEqual(decisions[pair]['flags'], [0,1] if is_short else [1,0])
            self.assertEqual(original['position_plan']['paper_fee_source_sha256'], self.entry_fee_sha)
            self.assertEqual(original['order_plan']['fee_rate'], ('0.00035','0.00047')[self.selected_index])
            self.assertEqual(set(original['opportunities']), set(self.pairs))
            self.assertNotIn('commission_quote', json.loads(request['body']))
            fills = []
            for leg, sha, rate in (('entry',self.entry_fee_sha,(.00035,.00047)[self.selected_index]),
                                   ('exit',exit_fee_sha,(.00033,.00043)[self.selected_index])):
                oid = closed_round[leg+'_order_id']
                item = read_paper_fill_fee(self.state_root, record, pair=pair, order_id=oid)
                fill = item['fill']
                self.assertEqual(P.S.digest(item['source_raw'].encode()), sha)
                self.assertEqual((fill['role'],fill['source_sha256'],fill['order']['fee']['rate']), ('taker',sha,rate))
                self.assertEqual(fill['order']['fee']['cost'], fill['order']['cost']*rate)
                fills.append(fill)
            print('SYNTHETIC_TEST_REFERENCE_ROUND '+json.dumps(dict(pair=pair, fills=fills,
                  account=account_scope['environment'], permit_sha256=permit_sha, plan_sha256=plan.stem,
                  source_scope=self.fee_doc['account_scope'], plan_fee=original['order_plan']['fee_rate'], decisions=decisions,
                  engine_fees=outcome['round_execution']['fees']), sort_keys=True),flush=True)
        print('NR_PAPER_NATIVE_BRIDGE ' + json.dumps(dict(
            loaded=loaded, permit_sha256=permit_sha, consumed_at=consumed_at, request_sha256=request['body_sha256'],
            request_id=request['client_id'], round=closed_round, control_sha256=P.S.file_hash(guard.control),
            direction=self.entry_side, native_order_count=len(snapshot['orders']), final_account=final_account,
            paper_plan_sha256=plan.stem, outcome_source_sha256=outcome['source_sha256'],
            net_profit=outcome['round_execution']['net_profit'], network='NONE',
            scope='ISOLATED_OFFICIAL_ARM64_TEST_WITH_FIXTURE_MARKET_DATA'), sort_keys=True), flush=True)

if __name__ == '__main__':
    import sys
    if sys.argv[1:] == ['open-fixture']:
        when, receipt = json.load(sys.stdin)
        case = PaperProcess()
        case.now = datetime.fromisoformat(when)
        case.pairs, case.digest, case.run_id = receipt['pairs'], receipt['package_sha256'], receipt['run_id']
        folder = Path(receipt['input_dir'])
        case.state_root = folder.parent.parent
        case.files = {name:(folder / ('strategies' if name=='strategy.py' else '') / name).read_bytes()
                      for name in ('strategy.py','config_fragment.json')}
        case.enterContext(patch('socket.socket.connect', side_effect=AssertionError('NETWORK_FORBIDDEN')))
        try:
            result = case.open_fixture(receipt)
        finally:
            case.doCleanups()
        print(json.dumps(result), flush=True)
    else:
        unittest.main()
