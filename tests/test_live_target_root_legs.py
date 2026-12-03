from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import json
import os
import sqlite3
import tempfile
import unittest

from executor.account_gate_v1 import AccountGate, GateError, POLICY, digest, encoded, stamp
from executor.account_native_root import NativeAccountRoot
from executor.freqtrade_consumer import _json
from executor.live_account_v1 import LiveAccountRoot, save_source
from executor.live_venue_v1 import reconcile
from producer.contract_v1 import ContractError, sha256


PAIR = 'ETH/USDT:USDT'
RUN = 'live-' + 'a' * 32
PACKAGE = 'b' * 64
TRADE_ID = 7
NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)
SIGNAL = stamp(NOW)


class LiveTargetRootLegs(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name).resolve()
        self.worker = path / 'entry_attempts.sqlite3'
        with closing(sqlite3.connect(self.worker)) as c, c:
            c.executescript('''
                CREATE TABLE account_native_requests
                    (client_id TEXT PRIMARY KEY,body TEXT,phase TEXT,order_id TEXT);
                CREATE TABLE live_wire_v1
                    (client_id TEXT PRIMARY KEY,body TEXT,seed TEXT,state TEXT,returned TEXT);
                CREATE TABLE order_bindings
                    (pair TEXT,order_id TEXT,signal_at TEXT,kind TEXT,PRIMARY KEY(pair,order_id));
            ''')
        consumer = path / 'consumer.sqlite3'
        with closing(sqlite3.connect(consumer)) as c, c:
            c.executescript('CREATE TABLE runs(digest TEXT); CREATE TABLE order_events(event_id TEXT);')
        self.now=NOW
        self.gate = AccountGate(consumer, environment='LIVE', exchange='binance', account_id='fixture',
                                policy=POLICY, clock=lambda: self.now)
        self.gate.observe_account(dict(environment='LIVE', exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256='c' * 64, observed_at=SIGNAL,
            equity='500', position_margin='11', pair_notionals={PAIR: '11'}, unknown_orders=0,
            reconciled=True, execution_version='d' * 40))

        self.root = NativeAccountRoot.__new__(NativeAccountRoot)
        self.root.uid, self.root.clock, self.root.incident = os.getuid(), lambda: self.now, None
        self.root.gate = self.gate
        self.root.record = dict(mode='LIVE', run_id=RUN, package_sha256=PACKAGE,
                                account_gate_scope={'entry_mode': 'STRATEGY'})
        self.trade = dict(id=TRADE_ID, pair=PAIR, is_open=True, is_short=False, strategy='Fixture')
        self.snapshot = dict(snapshot_sha256='e' * 64, trades=[self.trade], orders=[])
        self.item = dict(record=self.root.record, state_path=path, snapshot=self.snapshot)

    def leg(self, client, oid, *, action, amount, filled, price, status, side='buy', trade_id=TRADE_ID):
        target = dict(action=action, client_order_id=client, pair=PAIR, side=side, reduce_only=False,
                      amount=amount, signal_at=SIGNAL, trade_id=trade_id if action=='ADD' else None)
        notional = str(Decimal(amount)*Decimal(price))
        body = dict(intent_id=client, client_order_id=client, signal_id='sig-'+client, signal_at=SIGNAL,
                    run_id=RUN, package_sha256=PACKAGE, execution_version='d'*40,
                    strategy_id='Fixture', pair=PAIR, notional=notional, leverage='1',
                    position_plan={'live_target_order': target})
        wire = dict(run_id=RUN, symbol=PAIR, side=side, amount=amount, params={'newClientOrderId':client})
        seed = dict(kind='ENTRY', pair=PAIR, signal_at=SIGNAL, live_target_order=target)
        if action=='ADD':
            seed['trade_id']=trade_id
        returned = dict(id=oid, clientOrderId=client, symbol=PAIR, side=side, amount=amount,
                        status=status, filled=filled)
        with closing(sqlite3.connect(self.worker)) as c, c:
            c.execute('INSERT INTO account_native_requests VALUES (?,?,?,?)',
                      (client,encoded(body),'ORDER_RETURNED',oid))
            c.execute('INSERT INTO live_wire_v1 VALUES (?,?,?,?,?)',
                      (client,encoded(wire),encoded(seed),'ADOPTED',encoded(returned)))
            c.execute('INSERT INTO order_bindings VALUES (?,?,?,?)',(PAIR,oid,SIGNAL,'ENTRY'))
        # An already submitted original intent. This fixture exercises recovery
        # and attribution before a new add is allowed through the entry gate.
        with self.gate.tx() as c:
            c.execute('INSERT INTO account_gate_intents VALUES (?,?,?,?,?,NULL,NULL,?,?,?)',
                      (self.gate.scope,client,encoded(body),'SUBMITTING','FIXTURE_ACCEPTED_BEFORE_READ',
                       client,body['strategy_id'],body['signal_id']))
        self.snapshot['orders'].append(dict(
            ft_trade_id=TRADE_ID,ft_pair=PAIR,order_id=oid,ft_order_side=side,
            amount=amount,filled=filled,ft_is_open=status=='open'))

    def fill_legs(self):
        self.leg('qf-open','101',action='OPEN',amount='.007',filled='.007',price='1000',status='closed')
        self.leg('qf-add','102',action='ADD',amount='.006',filled='.002',price='2000',status='open')

    def row(self, client):
        with self.gate.tx() as c:
            return self.gate._row(c,client)

    def test_same_slot_legs_each_keep_their_original_order_and_unfilled_reservation(self):
        self.fill_legs()
        for _ in range(2):
            self.root.reconcile({RUN:self.item})
            origin, addition = self.row('qf-open'), self.row('qf-add')
            self.assertEqual((origin['state'],origin['order_id'],origin['receipt']['unfilled_notional']),
                             ('ORDER_KNOWN','ETHUSDT:101','0'))
            self.assertEqual((addition['state'],addition['order_id'],addition['receipt']['unfilled_notional']),
                             ('ORDER_KNOWN','ETHUSDT:102','8.000'))
        self.trade['is_open']=False
        self.snapshot['orders'][-1]['ft_is_open']=False
        self.root.reconcile({RUN:self.item})
        self.assertEqual(self.row('qf-open')['state'],'SETTLED')
        self.assertEqual(self.row('qf-add')['state'],'SETTLED')
        self.assertEqual(self.row('qf-open')['order_id'],'ETHUSDT:101')
        self.assertEqual(self.row('qf-add')['order_id'],'ETHUSDT:102')

    def test_requested_add_does_not_claim_another_order_at_the_same_slot(self):
        self.fill_legs()
        with closing(sqlite3.connect(self.worker)) as c, c:
            c.execute("UPDATE account_native_requests SET phase='REQUESTED',order_id=NULL WHERE client_id='qf-add'")
            c.execute("DELETE FROM live_wire_v1 WHERE client_id='qf-add'")
            c.execute("DELETE FROM order_bindings WHERE order_id='102'")
        row,native = self.root.worker_row(self.item,'qf-add')
        self.assertEqual(row['phase'],'REQUESTED')
        self.assertIsNone(native)
        self.assertEqual(self.root.worker_row(self.item,'qf-open')[1],('ORDINARY_BOUND','101'))

    def test_add_return_bound_to_wrong_original_trade_blocks_the_entire_join(self):
        self.leg('qf-open','101',action='OPEN',amount='.007',filled='.007',price='1000',status='closed')
        self.leg('qf-add','102',action='ADD',amount='.006',filled='.002',price='2000',status='open',trade_id=70)
        with self.assertRaisesRegex(ContractError,'account_original_target_entry_leg_binding'):
            self.root.reconcile({RUN:self.item})
        self.assertIsNone(self.row('qf-open')['order_id'])
        self.assertIsNone(self.row('qf-add')['order_id'])

    def test_extra_native_leg_without_original_wire_fails_closed(self):
        self.fill_legs()
        with closing(sqlite3.connect(self.worker)) as c, c:
            c.execute("DELETE FROM live_wire_v1 WHERE client_id='qf-add'")
        with self.assertRaisesRegex(ContractError,'account_original_target_entry_leg_binding'):
            self.root.reconcile({RUN:self.item})
        self.assertEqual(self.row('qf-open')['state'],'SUBMITTING')
        self.assertEqual(self.row('qf-add')['state'],'SUBMITTING')

    def test_worker_add_without_original_root_intent_cannot_bind_existing_trade(self):
        self.fill_legs()
        with self.gate.tx() as c:
            c.execute("DELETE FROM account_gate_intents WHERE client_order_id='qf-add'")
        with self.assertRaisesRegex(ContractError,'account_original_target_entry_leg_binding'):
            self.root.reconcile({RUN:self.item})
        self.assertIsNone(self.row('qf-open')['order_id'])

    def test_add_misattached_to_separate_trade_cannot_pass_legacy_single_entry_path(self):
        self.fill_legs()
        second=self.trade.copy()
        second['id']=TRADE_ID+1
        self.snapshot['trades'].append(second)
        self.snapshot['orders'][-1]['ft_trade_id']=second['id']
        with self.assertRaisesRegex(ContractError,'account_original_target_entry_leg_binding'):
            self.root.reconcile({RUN:self.item})
        self.assertIsNone(self.row('qf-add')['order_id'])

    def test_single_legacy_leg_needs_no_target_wire(self):
        self.leg('qf-legacy','101',action='OPEN',amount='.007',filled='.007',price='1000',status='closed')
        body=self.row('qf-legacy')['body']
        body.pop('position_plan')
        with closing(sqlite3.connect(self.worker)) as c, c:
            c.execute("UPDATE account_native_requests SET body=? WHERE client_id='qf-legacy'",(encoded(body),))
            c.execute("DROP TABLE live_wire_v1")
        with self.gate.tx() as c:
            c.execute("UPDATE account_gate_intents SET body=? WHERE client_order_id='qf-legacy'",(encoded(body),))
        self.root.reconcile({RUN:self.item})
        self.assertEqual(self.row('qf-legacy')['order_id'],'ETHUSDT:101')

    def zero_add(self, *, short=False):
        side='sell' if short else 'buy'
        self.leg('qf-open','101',action='OPEN',amount='.007',filled='.007',price='1000',status='closed',side=side)
        self.leg('qf-add','102',action='ADD',amount='.006',filled='0',price='2000',status='expired',side=side)
        # Official execute_entry can return before creating a native Order here.
        self.snapshot['orders'].pop()
        self.snapshot['orders'][0]['id']=1
        self.trade.update(open_date=NOW.isoformat(),exchange='binance',leverage=1.0,is_short=short)
        identity=dict(id=TRADE_ID,pair=PAIR,is_short=short,open_date=NOW.isoformat(),entry_order_id='101',
                      strategy='Fixture',exchange='binance',leverage='1')
        with closing(sqlite3.connect(self.worker)) as c, c:
            raw=c.execute("SELECT seed FROM live_wire_v1 WHERE client_id='qf-add'").fetchone()[0]
            c.execute("UPDATE live_wire_v1 SET seed=? WHERE client_id='qf-add'",
                      (encoded(dict(json.loads(raw),target_trade=identity)),))
        live=LiveAccountRoot.__new__(LiveAccountRoot)
        live.__dict__.update(self.root.__dict__)
        self.root=live
        live.owner=os.getuid()
        live.consumer=SimpleNamespace(directory=self.worker.parent)
        (self.worker.parent/'live_sources').mkdir()
        live.no_order_proofs=[]
        live.venue_orders={(PAIR,'102'): dict(order=dict(orderId=102,symbol='ETHUSDT',clientOrderId='qf-add',
            origQty='.006',executedQty='0',status='EXPIRED',side=side.upper(),reduceOnly=False),fills=[],complete=True)}
        live.venue=dict(quantities={PAIR:'-.007' if short else '.007'},pair_notionals={PAIR:'11'},
                        modes_ok=True,observed_at=SIGNAL,open_orders=[])
        self.publish_zero_add_scope()

    def publish_zero_add_scope(self):
        self.now+=timedelta(seconds=1)
        observed_at=stamp(self.now)
        self.root.venue['observed_at']=observed_at
        snapshot=self.snapshot
        snapshot['snapshot_sha256']=sha256(_json({'trades':snapshot['trades'],'orders':snapshot['orders']}))
        checked=reconcile(snapshot,self.root.venue)
        source={'venue':self.root.venue,'reconciliation':checked}
        source_sha=digest(source)
        self.root.reconciled=checked['reconciled']
        self.root.venue_source_sha256=source_sha
        self.item['control']={'reconciliation':'PASS' if checked['reconciled'] else 'UNKNOWN_OR_FAILED',
            'snapshot_sha256':snapshot['snapshot_sha256'], 'live_venue':dict(source_sha256=source_sha,
                observed_at=observed_at,reconciliation=checked)}
        save_source(self.worker.parent/'live_sources'/'LATEST.json',source)
        observation=self.gate.snapshot()['account']['observation']
        self.gate.observe_account(dict(observation,source_sha256=source_sha,
            observed_at=observed_at,pair_notionals=self.root.venue['pair_notionals'],unknown_orders=checked['unknown_orders'],
            reconciled=checked['reconciled']))

    def test_signed_zero_fill_settles_only_the_add_and_retains_the_original_short_risk(self):
        self.zero_add(short=True)
        observation=self.gate.snapshot()['account']['observation']
        self.root.reconcile({RUN:self.item})
        original,addition=self.row('qf-open'),self.row('qf-add')
        self.assertEqual((original['state'],original['order_id']),('ORDER_KNOWN','ETHUSDT:101'))
        self.assertEqual((addition['state'],addition['reason'],addition['order_id']),
                         ('SETTLED','VENUE_TERMINAL_ZERO_FILL_ADD','ETHUSDT:102'))
        proof=addition['receipt']
        self.assertEqual((proof['held_quantity'],proof['fill_count'],proof['trade_id']),('-0.007',0,TRADE_ID))
        self.assertEqual(proof['venue_receipt_sha256'],digest(self.root.venue_orders[(PAIR,'102')]))
        retained=self.worker.parent/'live_sources'/(proof['source_sha256']+'.json')
        self.assertEqual(sha256(retained.read_bytes()),proof['source_sha256'])
        self.root.reconcile({RUN:self.item})
        self.assertEqual(self.gate.settle_zero_fill_target_add('qf-add',proof),addition)
        self.assertEqual(self.gate.snapshot()['account']['observation'],observation)

    def test_worker_no_order_receipt_does_not_release_an_add_with_original_position(self):
        self.zero_add()
        with closing(sqlite3.connect(self.worker)) as c, c:
            c.execute("UPDATE account_native_requests SET phase='REJECTED_NO_ORDER',order_id=NULL WHERE client_id='qf-add'")
            c.execute("UPDATE live_wire_v1 SET state='ADOPTED_NO_ORDER',returned=NULL WHERE client_id='qf-add'")
        self.root.reconcile({RUN:self.item})
        self.assertEqual((self.row('qf-add')['state'],self.row('qf-add')['order_id']),('UNKNOWN',None))
        self.assertEqual(self.row('qf-open')['order_id'],'ETHUSDT:101')

    def test_each_mismatched_terminal_venue_receipt_keeps_reservation_unknown(self):
        self.zero_add()
        valid=self.root.venue_orders[(PAIR,'102')]
        for invalid in (dict(valid,fills=[{'qty':'0.00000001'}]),dict(valid,complete=False),
                        dict(valid,order=dict(valid['order'],clientOrderId='qf-other')),
                        dict(valid,order=dict(valid['order'],origQty='.005')),
                        dict(valid,order=dict(valid['order'],executedQty='.001'))):
            with self.subTest(venue=invalid):
                self.root.venue_orders[(PAIR,'102')]=invalid
                self.root.reconcile({RUN:self.item})
                self.assertEqual(self.row('qf-add')['state'],'UNKNOWN')
        self.root.venue_orders[(PAIR,'102')]=valid
        self.root.reconcile({RUN:self.item})
        self.assertEqual(self.row('qf-add')['state'],'SETTLED')

    def test_original_trade_identity_must_match_the_frozen_add_seed(self):
        self.zero_add()
        self.trade['open_date']='2026-12-03T00:00:00+00:00'
        self.publish_zero_add_scope()
        self.root.reconcile({RUN:self.item})
        self.assertEqual(self.row('qf-add')['state'],'UNKNOWN')

    def test_closed_original_trade_does_not_use_the_generic_flat_settlement_for_missing_add(self):
        self.zero_add()
        self.trade['is_open']=False
        self.root.venue.update(quantities={},pair_notionals={})
        self.publish_zero_add_scope()
        self.root.reconcile({RUN:self.item})
        self.assertEqual(self.row('qf-open')['state'],'SETTLED')
        self.assertEqual(self.row('qf-add')['state'],'UNKNOWN')

    def test_gate_rechecks_current_account_source_before_releasing_the_add(self):
        self.zero_add()
        local,native=self.root.worker_row(self.item,'qf-add')
        proof=self.root.terminal_target_add(self.item,local,native)
        self.assertIsNotNone(proof)
        observation=self.gate.snapshot()['account']['observation']
        self.now+=timedelta(seconds=1)
        self.gate.observe_account(dict(observation,source_sha256='f'*64,observed_at=stamp(self.now)))
        with self.assertRaisesRegex(GateError,'zero_fill_add_current_held_exposure_required'):
            self.gate.settle_zero_fill_target_add('qf-add',proof)
        self.assertEqual(self.row('qf-add')['state'],'SUBMITTING')


if __name__=='__main__':
    unittest.main()
