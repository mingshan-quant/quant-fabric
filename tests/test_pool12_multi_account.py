"""Frozen synthetic account cases; no credentials, network or live orders."""
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

from executor.account_gate_v1 import AccountGate, POLICY, digest, encoded, stamp
from executor.account_native_client import WorkerPermit, atomic, h
from executor.account_native_root import NativeAccountRoot
from executor.execution_environment import unlimited_open_trades
from executor.freqtrade_consumer import config_for
from executor.intake_v1 import validate_contents
from producer.contract_v1 import AUTHORIZED_USDM_PAIRS, ContractError
from test_freqtrade_consumer import IntakeFixture

NOW = datetime(2026, 11, 11, 6, 0, tzinfo=timezone.utc)
ETH, SOL = 'ETH/USDT:USDT', 'SOL/USDT:USDT'


class MultiAccount(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.now = NOW
        self.db = self.root/'consumer.sqlite3'
        self.record = dict(run_id='dry-pool12', package_sha256='a'*64,
            strategy_class='Pool12', mode='DRYRUN', pairs=sorted(AUTHORIZED_USDM_PAIRS),
            expires_at='2026-12-01T00:00:00Z')
        with sqlite3.connect(self.db) as c:
            c.executescript('CREATE TABLE runs(digest TEXT,run_id TEXT,status TEXT,record TEXT);'
                'CREATE TABLE order_events(event_id TEXT,run_id TEXT,body TEXT);')
            c.execute('INSERT INTO runs VALUES(?,?,?,?)', ('a'*64,'dry-pool12','RUNNING',encoded(self.record)))
        self.db.chmod(0o600)
        self.gate = AccountGate(self.db, environment='TEST', exchange='binance',
            account_id='SYNTHETIC', policy=POLICY, clock=lambda: self.now)
        self.observation()

    def observation(self, margin='0', pairs=None):
        self.now += timedelta(seconds=1)
        obs = dict(environment='TEST', exchange='binance', account_id='SYNTHETIC',
            source_kind='SIMULATOR_ALL_RUNS', source_sha256=digest([margin,pairs]),
            observed_at=stamp(self.now), equity='500', position_margin=margin,
            pair_notionals=pairs or {}, unknown_orders=0, reconciled=True, execution_version='v1')
        self.gate.observe_account(obs)
        return obs

    def intent(self, name, pair=ETH, amount='20', fee='0.001'):
        return dict(intent_id=name, client_order_id='qf-'+name, signal_id='sig-'+name,
            signal_at=stamp(self.now), run_id='dry-pool12', package_sha256='a'*64,
            execution_version='v1', strategy_id='Pool12', pair=pair,
            notional=amount, leverage='1', fee_rate=fee)

    def entered(self, name='first', amount='20'):
        self.gate.reserve_intent(self.intent(name,amount=amount))
        self.assertTrue(self.gate.begin_submit(name)['submit_once'])
        self.gate.order_returned(name, 'dry_run_'+name)

    def accounted(self, name, remaining, obs):
        self.gate.observe_entry(name, dict(source='ORIGINAL_ENTRY_EXPOSURE',
            source_sha256=obs['source_sha256'], intent_id=name, order_id='dry_run_'+name,
            pair=ETH, observed_at=obs['observed_at'], unfilled_notional=remaining))

    def test_signed_subsets_and_official_unlimited_representation(self):
        store=IntakeFixture(self.root/'intake.sqlite3')
        fragment=dict(pairs=sorted(AUTHORIZED_USDM_PAIRS),timeframe='1h',
            trading_mode='futures',margin_mode='isolated',leverage_max=1)
        _,manifest,files=store.add(fragment=fragment)
        self.assertEqual(validate_contents(manifest,files)['config'],'PASS')
        self.assertEqual(config_for(fragment)['max_open_trades'],-1)
        self.assertEqual(config_for(fragment)['stake_amount'],20)
        self.assertTrue(unlimited_open_trades(-1))
        self.assertTrue(unlimited_open_trades(float('inf')))
        for value in (1,True,float('-inf'),float('nan'),'unlimited'):
            self.assertFalse(unlimited_open_trades(value))
        for subset in ([SOL],[ETH,SOL]):
            _,m,f=store.add(fragment=dict(fragment,pairs=subset))
            self.assertEqual(validate_contents(m,f)['config'],'PASS')
        _,m,f=store.add(fragment=dict(fragment,pairs=['ADA/USDT:USDT']))
        with self.assertRaisesRegex(ContractError,'config_pairs'):validate_contents(m,f)

    def test_open_first_coin_releases_submit_slot_without_double_counting(self):
        self.entered()
        others=[p for p in sorted(AUTHORIZED_USDM_PAIRS) if p not in (ETH,SOL)][:9]
        positions={ETH:'20',**{p:'50' for p in others}}
        obs=self.observation('470',positions)
        self.accounted('first','0',obs)
        self.assertEqual(self.gate.reserve_intent(self.intent('second',SOL))['state'],'RESERVED')
        self.assertEqual(self.gate.snapshot()['intent_counts'][0]['count'],1)

    def test_same_coin_cannot_stack_even_after_entry_is_known(self):
        self.entered()
        obs=self.observation('20',{ETH:'20'});self.accounted('first','0',obs)
        self.assertEqual(self.gate.reserve_intent(self.intent('stack'))['reason'],'SAME_PAIR_ALREADY_OWNED')

    def test_partial_cancel_releases_only_unfilled_and_reserves_fees(self):
        self.entered(amount='50')
        obs=self.observation('420',{ETH:'20'})
        self.accounted('first','30',obs)
        self.assertEqual(self.gate.reserve_intent(self.intent('insufficient',SOL,'50'))['reason'],'ACCOUNT_OR_PAIR_CAP')
        self.accounted('first','0',obs)
        self.assertEqual(self.gate.reserve_intent(self.intent('after_cancel',SOL,'50'))['state'],'RESERVED')
        # A fully invested account cannot spend the fee reserve as another stake.
        with self.gate.tx() as c:c.execute("UPDATE account_gate_intents SET state='REJECTED' WHERE intent_id='after_cancel'")
        obs=self.observation('450',{ETH:'20'});self.accounted('first','0',obs)
        self.assertEqual(self.gate.reserve_intent(self.intent('fees',SOL,'50'))['reason'],'ACCOUNT_OR_PAIR_CAP')

    def test_unknown_order_retains_same_identity_and_blocks_new_submission(self):
        value=self.intent('unknown');self.gate.reserve_intent(value)
        self.assertTrue(self.gate.begin_submit('unknown')['submit_once'])
        self.gate.unknown('unknown')
        self.assertFalse(self.gate.begin_submit('unknown')['submit_once'])
        self.assertEqual(self.gate.reserve_intent(self.intent('next',SOL))['reason'],'EXECUTION_SLOT_FULL')
        self.assertEqual(self.gate.reserve_intent(value)['state'],'UNKNOWN')
        self.assertTrue(self.gate.reducing_allowed())

    def test_same_exchange_order_number_on_two_coins_reconciles_separately(self):
        # LIVE semantics, isolated synthetic SQLite only; no exchange or keys.
        self.record.update(mode='LIVE', run_id='live-pool12')
        with sqlite3.connect(self.db) as c:
            c.execute('UPDATE runs SET run_id=?,record=?',
                (self.record['run_id'], encoded(self.record)))
        gate = AccountGate(self.db, environment='LIVE', exchange='binance',
            account_id='SYNTHETIC', policy=POLICY, clock=lambda: self.now)
        gate.set_live_enabled(True)
        observation = dict(environment='LIVE', exchange='binance', account_id='SYNTHETIC',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256='d'*64,
            observed_at=stamp(self.now), equity='500', position_margin='0',
            pair_notionals={}, unknown_orders=0, reconciled=True, execution_version='v1')
        local = {}
        for name, pair in (('eth', ETH), ('sol', SOL)):
            gate.observe_account(observation)
            body = dict(self.intent(name, pair), run_id=self.record['run_id'])
            gate.reserve_intent(body)
            self.assertTrue(gate.begin_submit(name)['submit_once'])
            gate.order_returned(name, pair.split('/')[0]+'USDT:123456')
            local[name] = (dict(body=body, phase='ORDER_RETURNED', order_id='123456'),
                           ('ORDINARY_BOUND', '123456'))
        root = NativeAccountRoot.__new__(NativeAccountRoot)
        root.record, root.gate, root.incident = self.record, gate, None
        root.clock = lambda: self.now
        root.worker_row = lambda item, client: local[client.removeprefix('qf-')]
        trades = [dict(id=i, pair=p, is_open=True, strategy='Pool12', is_short=False)
                  for i, p in enumerate((ETH, SOL), 1)]
        orders = [dict(order_id='123456', ft_pair=p, ft_trade_id=i,
                       ft_order_side='buy', ft_is_open=False, amount='1', filled='1')
                  for i, p in enumerate((ETH, SOL), 1)]
        item = dict(record=dict(account_gate_scope={'entry_mode': 'STRATEGY'}),
            snapshot=dict(snapshot_sha256='e'*64, trades=trades, orders=orders))
        root.reconcile({self.record['run_id']: item})
        with gate.tx() as c:
            self.assertEqual(set(c.execute('SELECT state,order_id FROM account_gate_intents WHERE scope=?',
                (gate.scope,))), {('ORDER_KNOWN','ETHUSDT:123456'), ('ORDER_KNOWN','SOLUSDT:123456')})

    def test_temporary_slot_and_source_wait_preserve_original_signal(self):
        first=self.intent('first');second=self.intent('second',SOL)
        self.gate.reserve_intent(first)
        self.assertTrue(self.gate.begin_submit('first')['submit_once'])
        waiting=self.gate.reserve_intent(second)
        self.assertEqual((waiting['state'],waiting['reason']),('WAIT','EXECUTION_SLOT_FULL'))
        with self.gate.tx() as c:self.assertIsNone(self.gate._row(c,'second'))
        self.gate.order_returned('first','dry_run_first')
        obs=self.observation('20',{ETH:'20'});self.accounted('first','0',obs)
        self.assertEqual(self.gate.reserve_intent(second)['state'],'RESERVED')
        # A source can briefly change after reserve and before submission.
        self.now+=timedelta(seconds=1)
        obs=dict(obs,reconciled=False,unknown_orders=1,observed_at=stamp(self.now),
                 source_sha256=digest([obs,'TEMPORARY_UNKNOWN']))
        self.gate.observe_account(obs)
        self.assertFalse(self.gate.begin_submit('second')['submit_once'])
        with self.gate.tx() as c:self.assertEqual(self.gate._row(c,'second')['state'],'RESERVED')
        self.observation('20',{ETH:'20'})
        self.assertTrue(self.gate.begin_submit('second')['submit_once'])
        self.assertFalse(self.gate.begin_submit('second')['submit_once'])

    def test_existing_rows_serialize_handoff_without_overwrite_or_position_slot(self):
        state=self.root/'state';state.mkdir();control=self.root/'control';control.mkdir()
        workerdb=state/'entry_attempts.sqlite3'
        with sqlite3.connect(workerdb) as c:
            c.executescript('CREATE TABLE signals(key TEXT,at TEXT);'
                'CREATE TABLE order_bindings(pair TEXT,signal_at TEXT,kind TEXT,order_id TEXT);')
        scope=dict(environment='TEST',exchange='binance',account_id='SYNTHETIC',
            run_id='dry-pool12',package_sha256='a'*64,source_commit='b'*40,
            adapter_status='TEST_NATIVE_SHARED_BRIDGE_V2',entry_mode='STRATEGY',
            signal_ttl_seconds=60,max_order_notional='50',leverage='1')
        binding=dict(self.record,account_gate_scope=scope)
        permit=WorkerPermit(binding,SimpleNamespace(db=workerdb,state=state,
            control=control/'entry_gate.json'),control_owner=os.getuid(),clock=lambda:NOW)
        with sqlite3.connect(workerdb) as c,c:
            self.assertFalse(permit.predispatch(c,client_id='qf-a',slot=stamp(NOW),pair=ETH))
            original=(state/'account_request.json').read_bytes()
            self.assertFalse(permit.predispatch(c,client_id='qf-b',slot=stamp(NOW),pair=SOL))
            self.assertEqual((state/'account_request.json').read_bytes(),original)
            c.execute("UPDATE account_native_requests SET phase='ORDER_RETURNED',order_id='dry_run_a' WHERE client_id='qf-a'")
            self.assertFalse(permit.predispatch(c,client_id='qf-b',slot=stamp(NOW),pair=SOL))
            self.assertEqual(json.loads((state/'account_request.json').read_bytes())['intent']['client_order_id'],'qf-b')
            body=permit.row(c,'qf-b')['body']
            value=dict(schema_version=1,scope=permit.scope,intent_sha256=h(body),
                intent_id='qf-b',run_id=body['run_id'],package_sha256=body['package_sha256'],
                execution_version=body['execution_version'],state='WAIT',
                reason='ACCOUNT_SOURCE_STALE_OR_UNKNOWN')
            atomic(permit.permit,value)
            self.assertFalse(permit.predispatch(c,client_id='qf-b',slot=stamp(NOW),pair=SOL))
            self.assertEqual(permit.row(c,'qf-b')['phase'],'REQUESTED')
            atomic(permit.permit,dict(value,state='AUTHORIZED',observed_at=stamp(NOW),
                valid_until=stamp(NOW+timedelta(seconds=15)),
                expires_at=stamp(NOW+timedelta(seconds=60)),risk_day=NOW.date().isoformat()))
            # This handoff-only fixture now also supplies the existing Root
            # control used by the final active-identity fence. No venue proof.
            from executor.freqtrade_supervisor import risk_control
            snapshot=dict(trades=[],orders=[],snapshot_sha256='e'*64)
            quotes={p:dict(mark='100',observed_at=stamp(NOW))for p in binding['pairs']}
            atomic(control/'entry_gate.json',risk_control(snapshot,quotes,binding,now=NOW),mode=0o444)
            self.assertTrue(permit.predispatch(c,client_id='qf-b',slot=stamp(NOW),pair=SOL))

    def test_reserved_source_wait_expires_without_holding_next_coin(self):
        first=self.intent('stale')
        self.assertEqual(self.gate.reserve_intent(first)['state'],'RESERVED')
        self.now+=timedelta(seconds=21)
        waiting=self.gate.begin_submit('stale')
        self.assertEqual((waiting['state'],waiting['reason']),
                         ('RESERVED','ACCOUNT_SOURCE_STALE_OR_UNKNOWN'))
        self.now+=timedelta(seconds=40)
        self.observation()
        self.assertEqual(self.gate.reserve_intent(self.intent('next',SOL))['state'],'RESERVED')
        with self.gate.tx() as c:
            row=self.gate._row(c,'stale')
            self.assertEqual((row['state'],row['reason']),('EXPIRED','SIGNAL_EXPIRED'))


if __name__=='__main__':unittest.main()
