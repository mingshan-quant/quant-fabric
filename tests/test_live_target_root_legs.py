from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from executor.account_gate_v1 import AccountGate, GateError, POLICY, digest, encoded, stamp
from executor.account_native_root import NativeAccountRoot, native_target_trade_identity
from executor.freqtrade_consumer import _ClosingConnection, _json
from executor.live_account_v1 import LiveAccountRoot, save_source
from executor.live_venue_v1 import ReadError, reconcile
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
                CREATE TABLE live_wire_no_orders_v1 (client_id TEXT PRIMARY KEY,proof TEXT);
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
        self.trade = dict(id=TRADE_ID, pair=PAIR, is_open=True, is_short=False, strategy='Fixture',
                          open_date=NOW.isoformat(),exchange='binance',leverage=1.0)
        self.snapshot = dict(snapshot_sha256='e' * 64, trades=[self.trade], orders=[])
        self.item = dict(record=self.root.record, state_path=path, snapshot=self.snapshot)

    def leg(self, client, oid, *, action, amount, filled, price, status, side='buy', trade_id=TRADE_ID):
        target = dict(action=action, client_order_id=client, pair=PAIR, side=side, reduce_only=False,
                      amount=amount, signal_at=SIGNAL, trade_id=trade_id if action=='ADD' else None,
                      order_type='market',limit_price=None)
        notional = str(Decimal(amount)*Decimal(price))
        body = dict(intent_id=client, client_order_id=client, signal_id='sig-'+client, signal_at=SIGNAL,
                    run_id=RUN, package_sha256=PACKAGE, execution_version='d'*40,
                    strategy_id='Fixture', pair=PAIR, notional=notional, leverage='1',
                    position_plan={'live_target_order': target})
        wire = dict(run_id=RUN, symbol=PAIR, side=side, amount=amount, type='market',price=None,
                    params={'newClientOrderId':client,'timestamp':int(NOW.timestamp()*1000),'recvWindow':5000})
        seed = dict(kind='ENTRY', pair=PAIR, signal_at=SIGNAL, live_target_order=target)
        if action=='ADD':
            seed['trade_id']=trade_id
            seed['target_trade']=native_target_trade_identity(self.trade,self.snapshot['orders'][0])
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
            id=len(self.snapshot['orders'])+1,ft_trade_id=TRADE_ID,ft_pair=PAIR,order_id=oid,ft_order_side=side,
            amount=amount,filled=filled,ft_is_open=status=='open'))

    def fill_legs(self):
        self.leg('qf-open','101',action='OPEN',amount='.007',filled='.007',price='1000',status='closed')
        self.leg('qf-add','102',action='ADD',amount='.006',filled='.002',price='2000',status='open')

    def row(self, client):
        with self.gate.tx() as c:
            return self.gate._row(c,client)

    def test_short_reduction_reuses_original_offer_when_empty_rule_has_no_history(self):
        from executor.account_native_client import atomic
        from test_live_net_quantity import LiveNetQuantity

        LiveNetQuantity.setUpClass()
        exchange = LiveNetQuantity.CachedExchange(.001, '.001', '.001', None)
        self.trade['is_short'] = True
        self.leg('qf-open', '101', action='OPEN', amount='0.012', filled='0.012',
                 price='1000', status='closed', side='sell')
        root = LiveAccountRoot.__new__(LiveAccountRoot)
        root.gate, root.record, root.uid = self.gate, self.root.record, self.root.uid
        root.base, root.clock, root.owner = self.worker.parent, self.root.clock, os.getuid()
        root.consumer = SimpleNamespace(directory=root.base)
        root.venue = dict(quantities={PAIR:'-0.012'}, open_orders=[], modes_ok=True)
        root.venue_source_sha256 = sha256(b'{}')
        for directory in ('state', 'control', 'live_sources'):
            (root.base/directory).mkdir()
        self.worker.rename(root.base/'state'/self.worker.name)
        (root.base/'live_sources'/'LATEST.json').write_bytes(b'{}')
        revision, decision = '8' * 64, '9' * 64
        missing, retained = '3' * 64, '4' * 64
        targets = dict(run_id=RUN, revision=1, boundary=SIGNAL, decision_sha256=decision,
                       contributions={missing:{}, retained:{PAIR:'-0.006'}}, targets={PAIR:'-0.006'},
                       unavailable_rules={missing:[PAIR]})
        targets['targets_sha256'] = digest(targets)
        until = stamp(self.now + timedelta(seconds=15))
        loaded = {'live_rule_timed_exit_v1': True}
        control = dict(run_id=RUN, package_sha256=PACKAGE, observed_at=SIGNAL, valid_until=until,
                       reconciliation='PASS', new_entries_allowed=False, live_rule_revision_sha256=revision,
                       snapshot_sha256=self.snapshot['snapshot_sha256'],
                       live_venue={'source_sha256':root.venue_source_sha256})
        atomic(root.base/'control'/'entry_gate.json', control)
        with self.gate.tx() as db:
            db.execute("UPDATE account_gate_intents SET state='SETTLED'")
            db.execute('CREATE TABLE live_rule_publications(scope,run_id,revision,revision_sha256)')
            db.execute('INSERT INTO live_rule_publications VALUES (?,?,1,?)',(self.gate.scope,RUN,revision))
            db.execute('CREATE TABLE live_rule_net_targets(scope,run_id,revision,boundary,targets_sha256,body)')
            db.execute('INSERT INTO live_rule_net_targets VALUES (?,?,1,?,?,?)',
                       (self.gate.scope,RUN,SIGNAL,targets['targets_sha256'],encoded(targets)))
            rows, _, _ = root._reconcile_rule_decision(
                db, targets, self.snapshot, {TRADE_ID}, set(), self.now, loaded, retain=True)
        self.assertEqual(rows[PAIR]['state'], 'REDUCE')
        plan = dict(run_id=RUN, writer_package_sha256=PACKAGE, boundary=SIGNAL, valid_until=until,
                    revision_sha256=revision, decision_sha256=decision, targets_sha256=targets['targets_sha256'],
                    native_snapshot_sha256=self.snapshot['snapshot_sha256'],
                    venue_source_sha256=root.venue_source_sha256, pairs=rows)
        plan['net_plan_sha256'] = digest(plan)
        quote = dict(pair=PAIR, side='buy', order_type='limit', rate='2000', source_sha256='6'*64,
                     observed_at=SIGNAL, valid_until=until)
        args = dict(exchange=exchange, quote=quote, leverage='1', stoploss='-.1', timed_loaded=loaded)
        original = root.retain_rule_net_order(self.snapshot, control, plan, PAIR, **args)
        order = original['order']
        self.assertEqual((original['state'], order['trade_id'], order['side'], order['reduce_only'],
                          order['amount'], order['target_quantity']),
                         ('READY', TRADE_ID, 'buy', True, '0.006', '-0.006'))
        self.assertEqual(root.retain_rule_net_order(self.snapshot, control, plan, PAIR, **args), original)
        with closing(sqlite3.connect(root.base/'state'/self.worker.name)) as db, db:
            db.execute("INSERT INTO account_native_requests VALUES ('qf-unknown',?,'UNKNOWN',NULL)",
                       (encoded({'pair':PAIR}),))
        with self.assertRaisesRegex(ContractError, 'live_net_offer_original_request_pending'):
            root.retain_rule_net_order(self.snapshot, control, plan, PAIR, **args)

    def test_net_add_terminal_fill_is_attributed_once_to_the_new_rule_shares(self):
        self.leg('qf-open', '101', action='OPEN', amount='0.006', filled='0.006', price='1000', status='closed')
        self.leg('qf-add', '102', action='ADD', amount='0.008', filled='0.004', price='1000', status='canceled')
        old, first, second = '1'*64, '2'*64, '3'*64
        before = dict(revision=3, boundary=stamp(NOW-timedelta(hours=1)), contributions={old: {PAIR: '0.006'}})
        before['targets_sha256'] = digest(before)
        current = dict(revision=3, boundary=SIGNAL, contributions={
            old: {PAIR: '0.006'}, first: {PAIR: '0.004'}, second: {PAIR: '0.004'}},
            entry_boundaries={first: {PAIR: SIGNAL}, second: {PAIR: SIGNAL}},targets={PAIR:'0.014'})
        current['targets_sha256'] = digest(current)
        revision = dict(writer_run_id=RUN, rules=[{'package_sha256':old},
                                                  {'package_sha256':first, 'holding_duration_hours':96},
                                                  {'package_sha256':second}])
        revision_pin = digest(revision)
        native = self.snapshot['orders'][-1]
        native['order_date'] = (NOW+timedelta(seconds=1)).replace(tzinfo=None).isoformat()
        root = LiveAccountRoot.__new__(LiveAccountRoot)
        root.gate, root.record, root.uid = self.gate, self.root.record, self.root.uid
        root.base = self.worker.parent
        root.consumer = SimpleNamespace(connect=lambda: sqlite3.connect(self.gate.path, factory=_ClosingConnection))
        with closing(sqlite3.connect(self.worker)) as worker, worker:
            raw, = worker.execute("SELECT body FROM account_native_requests WHERE client_id='qf-add'").fetchone()
            request = json.loads(raw)
            offer = request['position_plan']['live_target_order']
            offer.update(run_id=RUN, writer_package_sha256=PACKAGE, position_quantity='0.006', target_quantity='0.014',
                         targets_sha256=current['targets_sha256'], revision_sha256=revision_pin)
            raw, = worker.execute("SELECT seed FROM live_wire_v1 WHERE client_id='qf-add'").fetchone()
            seed = dict(json.loads(raw), live_target_order=offer)
            worker.execute("UPDATE live_wire_v1 SET seed=? WHERE client_id='qf-add'", (encoded(seed),))
            worker.execute("UPDATE account_native_requests SET body=? WHERE client_id='qf-add'", (encoded(request),))
        state = root.base/'state'
        state.mkdir()
        self.worker.rename(state/self.worker.name)
        with self.gate.tx() as db:
            db.execute("UPDATE account_gate_intents SET body=? WHERE client_order_id='qf-add'", (encoded(request),))
            db.execute('''CREATE TABLE live_rule_net_targets(
                scope TEXT, run_id TEXT, revision INTEGER, boundary TEXT, targets_sha256 TEXT, body TEXT)''')
            for target in (before, current):
                db.execute('INSERT INTO live_rule_net_targets VALUES (?,?,?,?,?,?)', (self.gate.scope, RUN,
                    target['revision'], target['boundary'], target['targets_sha256'], encoded(target)))
            basis = root._entry_attribution_basis(db, offer, current)
            self.assertEqual(basis['shares'], {first: [1, 2], second: [1, 2]})
            db.execute('''CREATE TABLE live_rule_net_order_offers(
                scope TEXT, client_id TEXT, order_sha256 TEXT, body TEXT, source TEXT)''')
            db.execute('INSERT INTO live_rule_net_order_offers VALUES (?,?,?,?,?)', (self.gate.scope, 'qf-add',
                       digest(offer), encoded(offer), encoded({'entry_attribution_basis': basis})))
        common = dict(orderId=102, symbol='ETHUSDT', side='BUY')
        order = dict(common, clientOrderId='qf-add', status='CANCELED', reduceOnly=False,
                     origQty='0.008', executedQty='0.004')
        fills = [dict(common, id=11, qty='0.001', commissionAsset='BNB', commission='0.01'),
                 dict(common, id=12, qty='0.003', commissionAsset='USDT', commission='0.04')]
        receipt = dict(order=order, fills=fills, complete=True)
        self.assertEqual(root._pending_entry_attributions(), {'qf-add'})
        proof = root._retain_entry_attribution(native, self.trade, receipt)
        owned = {'quantity': [1, 500], 'commissions': {'BNB': [1, 200], 'USDT': [1, 50]}}
        self.assertEqual(proof['rules'], {first: owned, second: owned})
        self.assertEqual(proof['order_created_at'], stamp(NOW+timedelta(seconds=1)))
        self.assertEqual(root._pending_entry_attributions(), set())
        with patch.object(root, '_target_entry_leg', side_effect=AssertionError('sealed order must not reopen')):
            self.assertEqual(root._retain_entry_attribution(native, self.trade, receipt), proof)
        for edited in (dict(receipt, fills=[fills[0], dict(fills[1], id=11)]),
                       dict(receipt, fills=[fills[0], dict(fills[1], symbol='BTCUSDT')]),
                       dict(receipt, fills=[fills[0], dict(fills[1], commission='0.05')]),
                       dict(receipt, order=dict(order, status='PARTIALLY_FILLED')),
                       dict(receipt, order=dict(order, origQty='0.004'))):
            self.assertIsNone(root._retain_entry_attribution(native, self.trade, edited))
        with self.gate.tx() as db:
            self.assertEqual(db.execute('SELECT proof_sha256,body FROM live_rule_entry_fills').fetchall(),
                             [(digest(proof), encoded(proof))])

        root.record['pairs'] = [PAIR]
        root.clock = lambda: self.now
        root.reconciled = True
        root.venue_source_sha256 = 'a'*64
        root.venue_orders = {}
        root.venue = dict(quantities={PAIR:'0.010'},open_orders=[],modes_ok=True)
        with self.gate.tx() as db:
            db.execute('ALTER TABLE runs ADD COLUMN status TEXT')
            db.execute('ALTER TABLE runs ADD COLUMN run_id TEXT')
            db.execute("INSERT INTO runs VALUES (?,'RUNNING',?)",(PACKAGE,RUN))
            db.execute('CREATE TABLE live_rule_revisions(scope TEXT,revision_sha256 TEXT,body TEXT)')
            db.execute('INSERT INTO live_rule_revisions VALUES (?,?,?)',(self.gate.scope,revision_pin,encoded(revision)))
            db.execute('CREATE TABLE live_rule_publications(scope TEXT,run_id TEXT,revision INT,revision_sha256 TEXT)')
            db.execute('INSERT INTO live_rule_publications VALUES (?,?,3,?)',(self.gate.scope,RUN,revision_pin))
            db.execute("UPDATE account_gate_intents SET state='SETTLED'")
        with closing(sqlite3.connect(state/self.worker.name)) as db, db:
            db.execute('CREATE TABLE live_rule_cursor(run_id TEXT,revision_sha256 TEXT)')
            db.execute('INSERT INTO live_rule_cursor VALUES (?,?)',(RUN,revision_pin))
        self.now = NOW+timedelta(hours=96)
        def live_gate():
            return dict(run_id=RUN,package_sha256=PACKAGE,observed_at=stamp(self.now),
                        valid_until=stamp(self.now+timedelta(seconds=15)),reconciliation='PASS',
                        live_rule_execution='SIGNED_NET_TARGET_V1',live_rule_revision_sha256=revision_pin,
                        snapshot_sha256=self.snapshot['snapshot_sha256'],live_venue={
                            'source_sha256':root.venue_source_sha256,'observed_at':stamp(self.now)})
        loaded = dict(run_id=RUN,live_rule_timed_exit_v1=True)
        with root.consumer.connect() as db:
            self.assertIsNone(root._timed_rule_plan(db,self.snapshot,live_gate(),loaded))
            self.now += timedelta(seconds=1)
            native['order_update_date'] = self.now.isoformat()
            native['ft_is_open'] = 0
            plan = root._timed_rule_plan(db,self.snapshot,live_gate(),loaded)
            self.assertEqual(plan['timed_exit']['quantity'],'0.002')
            self.assertEqual(Decimal(plan['timed_exit']['target_quantity']),Decimal('0.008'))
            native['filled'] = '0.003'
            self.assertIsNone(root._timed_rule_plan(db,self.snapshot,live_gate(),loaded))
            native['filled'] = '0.004'
            revised,limits,unproved = root._timed_target_inputs(db,current,self.snapshot,self.now)
            self.assertEqual(limits,{PAIR:{first:'0.002'}})
            self.assertFalse(unproved)
            self.assertEqual(Decimal(revised['targets'][PAIR]),Decimal('0.012'))
        if find_spec('freqtrade') is not None:
            self._check_timed_offer_through_native_pricing(root, live_gate, loaded, revision_pin)
        from executor.live_timed_exit import ordinary_sale_lots

        def original_sale(client, oid, filled, requested, lots):
            sale = dict(run_id=RUN,writer_package_sha256=PACKAGE,client_order_id=client,pair=PAIR,
                        trade_id=TRADE_ID,side='sell',action='REDUCE',reduce_only=True,amount=requested)
            basis = dict(order_sha256=digest(sale),lots_sha256=digest(lots),lots=lots)
            with self.gate.tx() as db:
                db.execute('INSERT INTO live_rule_net_order_offers VALUES (?,?,?,?,?)',
                           (self.gate.scope,client,digest(sale),encoded(sale),encoded({'exit_attribution_basis':basis})))
            root.venue_orders[(PAIR,oid)] = dict(complete=True,order=dict(orderId=int(oid),symbol='ETHUSDT',
                clientOrderId=client,side='SELL',reduceOnly=True,origQty=requested,executedQty=filled),fills=[{'qty':filled}])
            return dict(native,id=int(oid)-100,order_id=oid,ft_order_side='sell',filled=filled)

        with root.consumer.connect() as db:
            records = root._rule_entry_records(db,self.snapshot,{PAIR})
            stock = root._owned_rule_lots(db,self.snapshot,PAIR,TRADE_ID,records)
            initial = root._timed_rule_plan(db,self.snapshot,live_gate(),loaded)
        from executor.live_net_targets import reconcile_rule_targets

        earlier_timed = original_sale('qf-timed-first','105','0.002','0.002',initial['exit_lots'])
        later_regular = dict(current,contributions={old:{PAIR:'0.006'},first:{PAIR:'0.002'}},targets={PAIR:'0.008'})
        earlier = dict(self.snapshot,orders=[*self.snapshot['orders'],earlier_timed])
        root.venue['quantities'][PAIR] = '0.008'
        with root.consumer.connect() as db:
            kwargs = dict(target_trade_ids={TRADE_ID},unknown_pairs=set())
            self.assertEqual(reconcile_rule_targets(later_regular,earlier,root.venue,**kwargs)[PAIR]['state'],'AT_TARGET')
            effective,limits,_ = root._timed_target_inputs(db,later_regular,earlier,self.now)
            result = reconcile_rule_targets(effective,earlier,root.venue,timed_limits=limits,**kwargs)
            self.assertEqual((result[PAIR]['state'],result[PAIR]['residual_quantity']),('REDUCE','-0.002'))
            stock_after = root._owned_rule_lots(db,earlier,PAIR,TRADE_ID,records)
            planned = ordinary_sale_lots(stock_after,{old:'0.006',first:'0'},
                dict(side='sell',target_quantity='0.006',position_quantity='0.008',amount='0.002'))
            self.assertEqual({stock_after[pin]['package'] for pin in planned},{second})
        self._check_replacement_trade(root,earlier,offer,proof,first,second)
        root.venue['quantities'][PAIR] = '0.010'
        ordinary = ordinary_sale_lots(stock,{old:'0.006',first:'0.002'},
            dict(side='sell',target_quantity='0.008',position_quantity='0.010',amount='0.002'))
        self.assertEqual({stock[pin]['package'] for pin in ordinary},{second})
        ordinary_exit = original_sale('qf-ordinary','103','0.002','0.002',ordinary)
        self.snapshot['orders'].append(ordinary_exit)
        root.venue['quantities'][PAIR] = '0.008'
        with root.consumer.connect() as db:
            previous = root._timed_rule_plan(db,self.snapshot,live_gate(),loaded)
            self.assertEqual(previous['timed_exit']['quantity'],'0.002')
            self.assertEqual(Decimal(previous['timed_exit']['target_quantity']),Decimal('0.006'))
            original = root.venue_orders[(PAIR,'103')]
            root.venue_orders[(PAIR,'103')] = dict(original, complete=False)
            self.assertIsNone(root._timed_rule_plan(db,self.snapshot,live_gate(),loaded))
            root.venue_orders[(PAIR,'103')] = original

        new_exit = original_sale('qf-timed-partial','104','0.001','0.002',previous['exit_lots'])
        self.snapshot['orders'].append(new_exit)
        root.venue['quantities'][PAIR] = '0.007'
        with root.consumer.connect() as db:
            plan = root._timed_rule_plan(db,self.snapshot,live_gate(),loaded)
            self.assertEqual(plan['timed_exit']['quantity'],'0.001')
            self.assertEqual(Decimal(plan['timed_exit']['target_quantity']),Decimal('0.006'))
        # Model the initial unexpired lot with its independently sealed entry.
        birth = self.snapshot['orders'][0]
        birth['order_date'] = NOW.replace(tzinfo=None).isoformat()
        birth_offer = dict(offer,client_order_id='qf-open',action='OPEN',trade_id=None,amount='0.006')
        birth_fill = dict(proof,order_id='101',client_order_id='qf-open',native_order_sha256=digest(birth),order_created_at=SIGNAL,
                          rules={old:{'quantity':[3,500]}})
        with self.gate.tx() as db:
            db.execute('INSERT INTO live_rule_net_order_offers VALUES (?,?,?,?,?)',
                       (self.gate.scope,'qf-open',digest(birth_offer),encoded(birth_offer),'{}'))
            db.execute('INSERT INTO live_rule_entry_fills VALUES (?,?,?,?,?,?,?)',
                       (self.gate.scope,RUN,PAIR,'101','qf-open',digest(birth_fill),encoded(birth_fill)))
        self.now += timedelta(seconds=1)
        new_signal = stamp(self.now)
        renewed = dict(revision=3,boundary=new_signal,contributions={old:{PAIR:'0.006'},first:{PAIR:'0.003'}},
                       entry_boundaries={first:{PAIR:new_signal}})
        renewed['targets_sha256'] = digest(renewed)
        refill = dict(offer,trade_id=TRADE_ID,position_quantity='0.007',target_quantity='0.009',amount='0.002',
                      signal_at=new_signal,targets_sha256=renewed['targets_sha256'])
        with root.consumer.connect() as db:
            self.assertIsNone(root._entry_attribution_basis(db,refill,renewed))
            inventory = root._entry_inventory(db,self.snapshot,refill,{})
            self.assertEqual(inventory['shares'],{old:[3,500],first:[1,1000]})
            new_basis = root._entry_attribution_basis(db,refill,renewed,inventory=inventory)
            self.assertEqual(new_basis['shares'],{first:[1,1]})
            opened = dict(refill,action='OPEN',trade_id=None,position_quantity='0',target_quantity='0.003',amount='0.003')
            fresh = dict(renewed,contributions={first:{PAIR:'0.003'}})
            inventory = root._entry_inventory(db,dict(self.snapshot,trades=[]),opened,{})
            self.assertEqual(inventory['shares'],{})
            self.assertEqual(root._entry_attribution_basis(db,opened,fresh,inventory=inventory)['shares'],{first:[1,1]})
            self.assertNotEqual(root._entry_attribution_basis(db,opened,fresh,inventory=inventory)['inventory_sha256'],
                                new_basis['inventory_sha256'])

    def _check_replacement_trade(self, root, old_snapshot, prior_offer, prior_proof, timed_rule, other_rule):
        from executor.live_net_targets import reconcile_rule_targets

        replacement = 21
        birth = stamp(self.now)
        earlier = dict(self.trade,is_open=False,exit_reason='exit_signal')
        new_trade = dict(self.trade,id=replacement,open_date=self.now.isoformat())
        native = dict(id=21,ft_trade_id=replacement,ft_pair=PAIR,order_id='201',ft_order_side='buy',
                      amount='0.002',filled='0.002',ft_is_open=0,order_date=self.now.isoformat())
        snapshot = dict(old_snapshot,trades=[earlier,new_trade],orders=[*old_snapshot['orders'],native])
        offer = dict(prior_offer,client_order_id='qf-other-replacement',action='OPEN',trade_id=None,
                     amount='0.002',signal_at=birth)
        proof = dict(prior_proof,order_id='201',trade_id=replacement,client_order_id=offer['client_order_id'],
                     order_created_at=birth,native_order_sha256=digest(native),rules={other_rule:{'quantity':[1,500]}})
        with self.gate.tx() as db:
            db.execute('INSERT INTO live_rule_net_order_offers VALUES (?,?,?,?,?)',
                       (self.gate.scope,offer['client_order_id'],digest(offer),encoded(offer),'{}'))
            db.execute('INSERT INTO live_rule_entry_fills VALUES (?,?,?,?,?,?,?)',
                       (self.gate.scope,RUN,PAIR,'201',offer['client_order_id'],digest(proof),encoded(proof)))
        root.venue['quantities'][PAIR] = '0.002'
        raw = dict(contributions={timed_rule:{PAIR:'0.002'},other_rule:{PAIR:'0.002'}},targets={PAIR:'0.004'},
                   entry_boundaries={timed_rule:{PAIR:SIGNAL},other_rule:{PAIR:birth}})
        kwargs = dict(target_trade_ids={replacement},unknown_pairs=set())
        with root.consumer.connect() as db:
            self.assertEqual(reconcile_rule_targets(raw,snapshot,root.venue,**kwargs)[PAIR]['state'],'ADD')
            effective,limits,_ = root._timed_target_inputs(db,raw,snapshot,self.now)
            self.assertEqual(limits,{PAIR:{timed_rule:'0'}})
            unchanged = reconcile_rule_targets(effective,snapshot,root.venue,timed_limits=limits,**kwargs)[PAIR]
            self.assertEqual((unchanged['state'],unchanged['residual_quantity']),('AT_TARGET','0'))
            saved_date = native['order_date']
            native['order_date'] = (self.now-timedelta(seconds=1)).isoformat()
            effective,limits,unproved = root._timed_target_inputs(db,raw,snapshot,self.now)
            self.assertEqual(unproved,{PAIR})
            other = 'SOL/USDT:USDT'
            also = dict(effective,targets=dict(effective['targets'],**{other:'1'}))
            rows = reconcile_rule_targets(also,snapshot,root.venue,unproved_timed_stock=unproved,**kwargs)
            self.assertEqual((rows[PAIR]['state'],rows[other]['state']),('WAIT_ORIGINAL_TIMED_STOCK','OPEN'))
            smaller = dict(effective,targets={PAIR:'0.001'})
            rows = reconcile_rule_targets(smaller,snapshot,root.venue,unproved_timed_stock=unproved,**kwargs)
            self.assertEqual(rows[PAIR]['state'],'REDUCE')
            native['order_date'] = saved_date
            shorter = dict(snapshot,trades=[earlier,dict(new_trade,is_short=True)],
                           orders=[*old_snapshot['orders'],dict(native,ft_order_side='sell')])
            opposite = dict(raw,contributions={timed_rule:{PAIR:'0.002'},other_rule:{PAIR:'-0.002'}},targets={PAIR:'0'})
            root.venue['quantities'][PAIR] = '-0.002'
            effective,limits,unproved = root._timed_target_inputs(db,opposite,shorter,self.now)
            self.assertEqual(limits,{PAIR:{timed_rule:'0'}})
            rows = reconcile_rule_targets(effective,shorter,root.venue,timed_limits=limits,unproved_timed_stock=unproved,**kwargs)
            self.assertEqual(rows[PAIR]['state'],'AT_TARGET')
            offset = dict(opposite,contributions={timed_rule:{PAIR:'0.002'},other_rule:{PAIR:'-0.004'}},targets={PAIR:'-0.002'})
            effective,limits,unproved = root._timed_target_inputs(db,offset,shorter,self.now)
            self.assertEqual(Decimal(effective['targets'][PAIR]),Decimal('-0.002'))
            capped = dict(offset,contributions={timed_rule:{PAIR:'0.002'},other_rule:{PAIR:'-0.006'}},targets={PAIR:'-0.004'})
            effective,limits,unproved = root._timed_target_inputs(db,capped,shorter,self.now)
            projection = dict(pair=PAIR,trade_id=replacement,latest_trade_id=replacement,holding='-0.002',
                              target_quantity='-0.002',entry_filled='0.002',exit_filled='0',carried={})
            rows = reconcile_rule_targets(effective,shorter,root.venue,timed_limits=limits,unproved_timed_stock=unproved,
                                          expiry_projections={PAIR:projection},**kwargs)
            self.assertEqual((rows[PAIR]['state'],rows[PAIR]['effective_target_quantity']),('AT_TARGET','-0.002'))
            reduction = dict(projection,target_quantity='-0.001')
            rows = reconcile_rule_targets(effective,shorter,root.venue,timed_limits=limits,unproved_timed_stock=unproved,
                                          expiry_projections={PAIR:reduction},**kwargs)
            self.assertEqual((rows[PAIR]['state'],rows[PAIR]['residual_quantity']),('REDUCE','0.001'))
            root.venue['quantities'].pop(PAIR)
            flat = dict(old_snapshot,trades=[earlier])
            effective,limits,unproved = root._timed_target_inputs(db,opposite,flat,self.now)
            rows = reconcile_rule_targets(effective,flat,root.venue,timed_limits=limits,unproved_timed_stock=unproved,**kwargs)
            self.assertEqual(rows[PAIR]['state'],'AT_TARGET')
            root.venue['quantities'][PAIR] = '0.002'
            later = self.now+timedelta(hours=1)
            fresh = dict(raw,entry_boundaries=dict(raw['entry_boundaries'],**{timed_rule:{PAIR:stamp(later)}}))
            effective,limits,_ = root._timed_target_inputs(db,fresh,snapshot,later)
            genuine = reconcile_rule_targets(effective,snapshot,root.venue,timed_limits=limits,**kwargs)[PAIR]
            self.assertEqual((genuine['state'],genuine['residual_quantity']),('ADD','0.002'))
            tracked = root._rule_entry_records(db,snapshot,{PAIR})
            older = next(lot for lots in tracked[(PAIR,TRADE_ID)].values() for lot in lots
                         if lot['package']==timed_rule)
            independent = stamp(NOW+timedelta(hours=24))
            tracked[(PAIR,replacement)][21].append(dict(older,signal_at=independent,due_at=stamp(later)))
            already_bought = dict(raw,entry_boundaries=dict(raw['entry_boundaries'],**{timed_rule:{PAIR:independent}}))
            self.assertEqual(root._expired_entry_packages(already_bought,{PAIR:replacement},tracked,self.now),{})

    def _check_timed_offer_through_native_pricing(self, root, live_gate, loaded, revision_pin):
        from executor.account_native_client import atomic
        from executor.account_native_ordinary import LiveRuleEvaluator
        from test_live_net_quantity import LiveNetQuantity

        LiveNetQuantity.setUpClass()
        exchange = LiveNetQuantity.CachedExchange(.001,'.001','.001',None)
        bot = SimpleNamespace(exchange=exchange,strategy=SimpleNamespace(stoploss=-.1))
        root.owner = os.getuid()
        root.consumer.directory = root.base
        archive = root.base/'live_sources'
        archive.mkdir()
        raw_account = b'{}'
        root.venue_source_sha256 = sha256(raw_account)
        (archive/'LATEST.json').write_bytes(raw_account)
        controls = root.base/'control'
        controls.mkdir()
        gate_path = controls/'entry_gate.json'
        loaded = dict(loaded,live_rule_native_validation_v1=True,process_start_ticks=43)
        market = dict(symbol=PAIR,amount_step='0.001',minimum_quantity='0.001',maximum_quantity='99',
                      minimum_notional='5',maximum_notional=None,price_tick='0.1')
        state = root.base/'state'
        account = SimpleNamespace(guard=SimpleNamespace(control=gate_path,state=state),owner=root.owner,
                                  binding=root.record,clock=root.clock)
        worker = LiveRuleEvaluator(SimpleNamespace(account=account),None,process_ticks=lambda:43)

        def price(rate):
            gate = dict(live_gate(),new_entries_allowed=False)
            atomic(gate_path,gate,mode=0o444)
            originals = tuple(dict(raw=raw,raw_sha256=sha256(raw))
                              for raw in (encoded({'askPrice':rate}).encode(),b'{"symbols":[]}'))
            quote = dict(pair=PAIR,side='sell',order_type='limit',rate=rate,observed_at=stamp(self.now),
                         valid_until=gate['valid_until'],market=market,source_sha256=originals[0]['raw_sha256'],
                         metadata_sha256=originals[1]['raw_sha256'])
            with patch.object(root,'_rule_limit_quote',return_value=(quote,originals)):
                request = root.stage_rule_net_pricing(self.snapshot,gate,loaded)
            atomic(controls/'live_rule_pricing.json',dict(request=request,result=None),mode=0o444)
            priced = worker._price_net_target(bot,None,timed_revision=revision_pin)
            heartbeat = dict(loaded,at=stamp(self.now),live_rule_inputs=dict(state='VERIFIED_INPUTS',
                             revision_sha256=revision_pin,native_timed_target_pricing=priced),
                             history_prefetch={'state':'UNKNOWN_PENDING','pair':PAIR,
                                               'boundary':216*3600000,'request_id':'a'*32})
            atomic(state/'guardian_heartbeat.json',heartbeat,mode=0o444)
            return gate,request,root.verify_rule_net_pricing(gate,loaded,request)

        gate,request,rejected = price('100')
        self.assertEqual(rejected['state'],'NATIVE_REMAINING_BELOW_MINIMUM')
        other, other_id = 'SOL/USDT:USDT', 19
        other_trade = dict(self.trade,pair=other,id=other_id)
        other_order = dict(self.snapshot['orders'][-1],ft_pair=other,ft_trade_id=other_id,id=50)
        two_pairs = dict(self.snapshot,trades=[*self.snapshot['trades'],other_trade],
                         orders=[*self.snapshot['orders'],other_order])
        with root.consumer.connect() as db:
            entries = root._rule_entry_records(db,self.snapshot,{PAIR})
        later_lots = [dict(lot,source_sha256=digest([other,lot['source_sha256']]))
                      for lots in entries[(PAIR,TRADE_ID)].values() for lot in lots]
        entries[(other,other_id)] = {50:later_lots}
        root.record['pairs'].append(other)
        root.venue['quantities'][other] = '0.010'
        exchange._markets[other] = exchange._markets[PAIR]
        try:
            later_quote = dict(request['quote'],pair=other,rate='2000',market=dict(market,symbol=other))
            with (patch.object(root,'_rule_entry_records',return_value=entries),
                  patch.object(root,'_target_owned_trades',return_value=({TRADE_ID,other_id},set())),
                  patch.object(root,'_rule_limit_quote',return_value=(later_quote,()))):
                later = root.stage_rule_net_pricing(two_pairs,gate,loaded)
                self.assertEqual((later['pair'],later['delta']['trade_id']),(other,other_id))
                atomic(controls/'live_rule_pricing.json',dict(request=later,result=None),mode=0o444)
                self.assertEqual(worker._price_net_target(bot,None,timed_revision=revision_pin)['state'],'READY')
                with root.consumer.connect() as db:
                    replay = root._timed_rule_plan(db,two_pairs,gate,loaded,pair_name=other)
                    self.assertEqual(replay['decision_sha256'],later['decision_sha256'])
        finally:
            root.record['pairs'].remove(other)
            root.venue['quantities'].pop(other)
            exchange._markets.pop(other)
        regular = dict(run_id=RUN,decision_sha256='d'*64,revision_sha256=revision_pin,pairs={})
        with patch.object(root,'prepare_rule_net_targets',return_value=regular) as fallback:
            self.assertIsNone(root.stage_rule_net_pricing(self.snapshot,gate,loaded))
            fallback.assert_called_once()
        self.now += timedelta(minutes=1)
        gate,request,result = price('2000')
        self.assertEqual(result['state'],'SDK_QUANTITY_VERIFIED')
        proposal = root.offer_priced_rule_net_order(self.snapshot,gate,loaded,request,result)
        self.assertEqual(proposal['state'],'READY')
        order = proposal['order']
        self.assertEqual((order['action'],order['amount'],order['target_quantity'],order['reduce_only']),
                         ('REDUCE','0.002','0.008',True))
        published = root.project_rule_net_order(self.snapshot,gate,{'live_target_order':order})
        self.assertEqual(published['live_target_order'],order)
        self.assertNotIn('live_target_entry',published)
        root.venue['open_orders'] = [{'symbol': 'ETHUSDT'}]
        try:
            held = root.project_rule_net_order(self.snapshot,gate,{'live_target_order':order})
            self.assertNotIn('live_target_order',held)
        finally:
            root.venue['open_orders'] = []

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

    def test_net_planner_only_claims_a_proven_original_open(self):
        self.fill_legs()
        self.root.reconcile({RUN:self.item})
        planner = LiveAccountRoot.__new__(LiveAccountRoot)
        planner.gate,planner.record = self.gate,self.root.record
        legacy_pair = 'SOL/USDT:USDT'
        legacy = dict(self.trade,id=8,pair=legacy_pair)
        snapshot = dict(trades=[self.trade,legacy],orders=[
            *self.snapshot['orders'],
            dict(self.snapshot['orders'][0],id=3,ft_trade_id=8,ft_pair=legacy_pair)])
        with self.gate.tx() as root, closing(sqlite3.connect(self.worker)) as worker:
            self.assertEqual(planner._target_owned_trades(snapshot,root,worker),({TRADE_ID},set()))
            worker.execute("DELETE FROM account_native_requests WHERE client_id='qf-open'")
            self.assertEqual(planner._target_owned_trades(snapshot,root,worker),(set(),{PAIR}))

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

    def test_positive_add_rejects_the_same_trade_id_with_a_different_frozen_birth(self):
        self.fill_legs()
        with closing(sqlite3.connect(self.worker)) as c, c:
            raw=c.execute("SELECT seed FROM live_wire_v1 WHERE client_id='qf-add'").fetchone()[0]
            seed=json.loads(raw)
            seed['target_trade']['entry_order_id']='900'
            c.execute("UPDATE live_wire_v1 SET seed=? WHERE client_id='qf-add'",(encoded(seed),))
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
        self.trade['is_short']=short
        self.leg('qf-open','101',action='OPEN',amount='.007',filled='.007',price='1000',status='closed',side=side)
        self.leg('qf-add','102',action='ADD',amount='.006',filled='0',price='2000',status='expired',side=side)
        # Official execute_entry can return before creating a native Order here.
        self.snapshot['orders'].pop()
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

    def reader_fixture(self):
        live=self.root
        live.base=self.worker.parent
        live.manage_only=True
        directory=live.base/'state'
        directory.mkdir()
        self.worker=self.worker.rename(directory/self.worker.name)
        consumer=live.base/'consumer.sqlite3'
        live.consumer.connect=lambda: sqlite3.connect(consumer,factory=_ClosingConnection)
        with live.consumer.connect() as c:
            c.execute('CREATE TABLE live_venue_orders_v1 (pair TEXT,order_id TEXT,body TEXT,PRIMARY KEY(pair,order_id))')
        live.cfg=dict(credentials_file='fixture',credentials_identity='fixture',exchange='binance',
                      account_id='fixture',source_commit='d'*40)
        self.orders={'101':dict(orderId=101,symbol='ETHUSDT',clientOrderId='qf-open',origQty='.007',
            executedQty='.007',status='FILLED',side='SELL' if self.trade['is_short'] else 'BUY',reduceOnly=False),
            '102':live.venue_orders[(PAIR,'102')]['order']}
        fills={'101':[dict(id=1001,orderId=101,symbol='ETHUSDT',qty='.007')],'102':[]}
        live.venue_orders={}
        venue=dict(live.venue,equity='500',position_margin='11',available_balance='489',
                   positions=[{'symbol':'ETHUSDT'}])
        self.calls=[]
        self.lookup_code=None

        class SignedReaderFixture:
            def __init__(self,*args,**kwargs):
                self.sources=[]
            def snapshot(reader,*,combined_account_modes):
                self.assertTrue(combined_account_modes)
                reader.sources.append({'endpoint':'/fapi/v3/account','received_at':stamp(self.now)})
                return dict(venue,observed_at=stamp(self.now),sources=reader.sources.copy())
            def permissions(reader):
                reader.sources.append({'endpoint':'/sapi/v1/account/apiRestrictions'})
                return {'withdrawals_disabled':True,'ip_restricted':True,'futures_enabled':True,'reading_enabled':True}
            def read(reader,endpoint,params):
                if endpoint=='/fapi/v1/income' and 'symbol' not in params:return []  # no transfers
                self.assertEqual(params['symbol'],'ETHUSDT')
                self.calls.append((endpoint,params))
                source={'endpoint':endpoint,'received_at':stamp(self.now)}
                if 'origClientOrderId' in params and self.lookup_code is not None:
                    source.update(http_status=400,body={'code':self.lookup_code})
                    reader.sources.append(source)
                    raise ReadError('live_read_http_400',venue_code=self.lookup_code)
                reader.sources.append(source)
                oid=params.get('orderId','102')
                return self.orders[oid] if endpoint=='/fapi/v1/order' else fills[oid]
        live.reader_factory=SignedReaderFixture

    def reconcile_with_reader(self,root=None,seconds=1):
        root=root or self.root
        self.now+=timedelta(seconds=seconds)
        observation,_,bundle=root.full_scope(self.snapshot,{'snapshot_sha256':self.snapshot['snapshot_sha256']},
                                             None,collector=None)
        self.assertTrue(observation['reconciled'])
        root.reconcile(bundle)
        return observation

    def test_held_add_requires_exact_independent_minus_2013_then_restarts_without_requery(self):
        self.zero_add(short=True)
        self.reader_fixture()
        worker_proof=dict(kind='VENUE_DEFINITE_REJECTION',terminal=True,recvWindow=5000,
                          request_timestamp=int(NOW.timestamp()*1000),observations_ms=[],venue_error_code=-2019)
        body=self.row('qf-add')['body']
        with closing(sqlite3.connect(self.worker)) as c, c:
            c.execute("UPDATE account_native_requests SET phase='REJECTED_NO_ORDER',order_id=NULL WHERE client_id='qf-add'")
            c.execute("UPDATE live_wire_v1 SET state='ADOPTED_NO_ORDER',returned=NULL WHERE client_id='qf-add'")
            c.execute("DELETE FROM order_bindings WHERE order_id='102'")
            c.execute('INSERT INTO live_wire_no_orders_v1 VALUES (?,?)',('qf-add',encoded(worker_proof)))
        self.lookup_code=-2013
        self.reconcile_with_reader()
        lookup=('/fapi/v1/order',{'symbol':'ETHUSDT','origClientOrderId':'qf-add'})
        self.assertNotIn(lookup,self.calls)
        self.assertEqual(self.row('qf-add')['state'],'UNKNOWN')
        self.lookup_code=-1021
        self.reconcile_with_reader(seconds=10)
        self.assertIn(lookup,self.calls)
        self.assertEqual(self.row('qf-add')['state'],'UNKNOWN')
        self.lookup_code=None
        self.reconcile_with_reader()
        self.assertEqual(self.row('qf-add')['state'],'UNKNOWN')
        self.lookup_code=-2013
        observation=self.reconcile_with_reader()
        settled=self.row('qf-add')
        self.assertEqual((settled['state'],settled['order_id']),('NO_CREATE',None))
        proof=settled['receipt']
        self.assertEqual((proof['pair_flat'],proof['held_quantity'],proof['trade_id']), (False,'-0.007',TRADE_ID))
        source=self.root.base/'live_sources'/(observation['source_sha256']+'.json')
        evidence=json.loads(source.read_bytes())['no_order_queries'][-1]
        self.assertEqual(proof['venue_query_sha256'],digest(dict(params=lookup[1],response=evidence)))
        self.assertEqual(self.row('qf-open')['state'],'ORDER_KNOWN')
        self.assertEqual(self.gate.settle_venue_no_order(body['intent_id'],proof),settled)
        restart=LiveAccountRoot.__new__(LiveAccountRoot)
        restart.__dict__.update(self.root.__dict__)
        restart.venue_orders={}
        call_count=len(self.calls)
        self.assertEqual(self.reconcile_with_reader(restart)['pair_notionals'],{PAIR:'11'})
        self.assertEqual(self.row('qf-add'),settled)
        self.assertEqual(len(self.calls),call_count)

    def test_cached_incomplete_order_missing_from_native_is_refreshed_until_zero_fill(self):
        self.zero_add()
        self.reader_fixture()
        self.orders['102']['status']='NEW'
        self.reconcile_with_reader()
        self.assertFalse(self.root.venue_orders[(PAIR,'102')]['complete'])
        self.assertEqual(self.row('qf-add')['state'],'UNKNOWN')
        self.orders['102']['status']='CANCELED'
        self.reconcile_with_reader()
        self.assertTrue(self.root.venue_orders[(PAIR,'102')]['complete'])
        self.assertEqual(self.row('qf-add')['state'],'SETTLED')
        lookup=('/fapi/v1/order',{'symbol':'ETHUSDT','orderId':'102'})
        self.assertEqual(self.calls.count(lookup),2)
        self.reconcile_with_reader()
        self.assertEqual(self.calls.count(lookup),2)


if __name__=='__main__':
    unittest.main()
