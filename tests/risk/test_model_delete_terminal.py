"""Synthetic bot/Trade path, actual EntryGuard/Root SQLite and original v1 hooks.

This does not replace the required pinned real-SDK R5-derived cold replay.
"""
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
import copy,json,sqlite3,unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
from test_r40_ordinary_account_bridge import OrdinaryBridge,PAIR
from executor.account_native_client import (install_model_delete_terminal_hooks,
    MODEL_DELETE_SDK_FILES,model_projection,unposted_model,cancel_pair)
from executor.account_native_root import NativeAccountRoot
from executor.account_gate_v1 import digest
from executor.daily_probe_ctl import Blocked
from producer.contract_v1 import ContractError


class ModelDelete(OrdinaryBridge):
    def setUp(self):
        super().setUp()
        self.record['account_gate_scope']['terminal_model_delete_v2']=True
        self.record['account_gate_config_sha256']=digest(self.record['account_gate_scope'])
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('UPDATE runs SET record=?',(json.dumps(self.record),))
        self.loaded={'run_id':self.record['run_id'],'package_sha256':self.record['package_sha256'],
            'account_gate_source_commit':self.record['account_gate_scope']['source_commit'],
            'model_delete_terminal_v2':{'sdk_sha256':MODEL_DELETE_SDK_FILES}}
        (self.state/'loaded_runtime.json').write_text(json.dumps(self.loaded));(self.state/'loaded_runtime.json').chmod(0o600)
        owner=self
        class Trade:
            def __init__(self,oid):
                with sqlite3.connect(owner.db) as c:
                    c.row_factory=sqlite3.Row
                    r=dict(c.execute('SELECT * FROM trades LIMIT 1').fetchone())
                    order=dict(c.execute('SELECT * FROM orders WHERE order_id=?',(oid,)).fetchone())
                self.__dict__.update(r);self.is_short=bool(self.is_short);self.is_open=bool(self.is_open)
                self.fee_open_cost=None;self.fee_close_cost=None;self.nr_of_successful_entries=0
                self.orders=[NS(**order)];self.deleted=False
            def delete(self):
                owner.proof_present_before_original_delete=bool(owner.proofs())
                if owner.delete_failure:raise RuntimeError('SYNTHETIC_DELETE_CRASH')
                with sqlite3.connect(owner.db) as c:c.execute('DELETE FROM orders');c.execute('DELETE FROM trades')
                self.deleted=True
        class Bot:
            def __init__(self):self.config={'dry_run':True};self.exchange=owner.exchange
            def handle_cancel_enter(self,trade,order,order_obj,reason,replacing=False):
                self.exchange.cancel_order(order_obj.order_id,trade.pair)
                if owner.fallback_full:return False
                trade.delete();return True
        self.Trade=Trade;self.ModelBot=Bot;self.modelbot=Bot()
        self.delete_failure=False;self.fallback_full=False;self.proof_present_before_original_delete=False
        with patch('executor.account_native_client.model_sdk_identity',return_value=MODEL_DELETE_SDK_FILES):
            install_model_delete_terminal_hooks(Bot,Trade,self.ordinary.account)
        self.now+=timedelta(seconds=1)

    def proofs(self):
        with sqlite3.connect(self.guard.db) as c:
            return [r[0] for r in c.execute('SELECT body FROM account_native_cancel_terminal')]

    def pending(self,inner_fill='.01'):
        self.exchange.fill=0;self.exchange.pending=True;self.filled();oid=self.local()[0][2]
        # This is the already proved R5 inner-fetch crossing, not a rewrite of
        # the economic ORM. The original v1 hook copies it before reset.
        self.exchange.cache[oid].update(filled=inner_fill,remaining=str(.01-float(inner_fill)),status='closed' if float(inner_fill)==.01 else 'open')
        trade=self.Trade(oid)
        return oid,trade,trade.orders[0]

    def cancel(self,trade,order):
        return self.modelbot.handle_cancel_enter(trade,{},order,'SYNTHETIC_TIMEOUT')

    def test_inner_raw_full_model_unposted_durable_then_delete_root_settle(self):
        oid,t,o=self.pending();self.assertFalse(cancel_pair(copy.deepcopy(self.exchange.cache[oid]),dict(self.exchange.cache[oid],filled=0,remaining='.01',status='canceled'),oid,PAIR))
        self.assertTrue(self.cancel(t,o));self.assertTrue(t.deleted);self.assertTrue(self.proof_present_before_original_delete)
        raw=self.proofs()[0];proof=json.loads(raw)
        self.assertEqual(proof['schema_version'],2);self.assertEqual(proof['before']['filled'],'.01')
        self.assertEqual(Decimal(proof['model_delete']['order_filled']),0);self.assertEqual(proof['model_delete']['fee_open_cost'],None)
        self.now+=timedelta(seconds=1);self.poll();self.assertEqual(self.roots()[0],('SETTLED',oid))
        with sqlite3.connect(self.consumer.db) as c:receipt=c.execute('SELECT receipt FROM account_gate_intents').fetchone()[0]
        self.now+=timedelta(seconds=1);self.poll()
        self.assertEqual(self.proofs(),[raw])
        with sqlite3.connect(self.consumer.db) as c:self.assertEqual(receipt,c.execute('SELECT receipt FROM account_gate_intents').fetchone()[0])
        self.assertEqual(len(self.exchange.calls),1)

    def test_after_delete_root_restart_recovers_existing_fact_without_create(self):
        oid,t,o=self.pending();self.cancel(t,o);raw=self.proofs()[0]
        self.peer=NativeAccountRoot(self.consumer,self.record,worker_uid=self.peer.uid,clock=lambda:self.now)
        self.now+=timedelta(minutes=1);self.poll();self.assertEqual(self.roots()[0],('SETTLED',oid))
        self.assertEqual(self.proofs(),[raw]);self.assertEqual(len(self.exchange.calls),1)

    def test_retained_v1_history_does_not_block_current_model_delete(self):
        with sqlite3.connect(self.guard.db) as c:
            c.executemany('INSERT INTO account_native_cancel_terminal VALUES(?,?,?)',
                [('retained-'+str(i),'qf-retained-'+str(i),json.dumps({'schema_version':1,
                  'source':'SYNTHETIC_RETAINED_UNRELATED_HISTORY'})) for i in range(130)])
        oid,trade,order=self.pending()
        self.assertTrue(self.cancel(trade,order))
        with sqlite3.connect(self.guard.db) as c:
            current=json.loads(c.execute('SELECT body FROM account_native_cancel_terminal WHERE order_id=?',
                                        (oid,)).fetchone()[0])
            self.assertEqual(c.execute('SELECT COUNT(*) FROM account_native_cancel_terminal').fetchone()[0],131)
        self.assertEqual(current['schema_version'],2)
        self.assertTrue(trade.deleted)

    def test_proof_written_but_delete_crash_does_not_release_reservation(self):
        oid,t,o=self.pending();self.delete_failure=True
        with self.assertRaisesRegex(RuntimeError,'DELETE_CRASH'):self.cancel(t,o)
        self.assertTrue(self.proofs());self.assertFalse(t.deleted)
        self.now+=timedelta(seconds=1);self.poll();self.assertNotEqual(self.roots()[0][0],'SETTLED')
        self.assertEqual(len(self.trades()),1)

    def test_failed_durable_write_prevents_original_delete(self):
        _,t,o=self.pending()
        with patch.object(self.ordinary.account,'model_delete_terminal',side_effect=sqlite3.OperationalError('SYNTHETIC_DISK_FULL')):
            with self.assertRaises(sqlite3.OperationalError):self.cancel(t,o)
        self.assertFalse(t.deleted);self.assertEqual(self.proofs(),[]);self.assertEqual(len(self.trades()),1)

    def test_booked_or_partial_model_never_gets_v2(self):
        for changed in ('amount','order_filled','fee_open_cost','successful_entries'):
            _,t,o=self.pending();model=model_projection(t,o)
            model[changed]='.001' if changed!='successful_entries' else 1
            self.assertFalse(unposted_model(model,o.order_id,PAIR))
            break  # one pending ledger; exact field negative matrix below
        model=model_projection(t,o)
        for k,v in [('amount','.001'),('order_filled','.001'),('fee_open_cost','0'),('successful_entries',1),('is_short',True),('order_id','dry_run_other')]:
            bad=copy.deepcopy(model);bad[k]=v;self.assertFalse(unposted_model(bad,o.order_id,PAIR))

    def test_live_cannot_enter_model_wrapper(self):
        _,t,o=self.pending();self.modelbot.config['dry_run']=False
        with self.assertRaisesRegex(Blocked,'live_forbidden'):self.cancel(t,o)
        self.assertFalse(t.deleted);self.assertEqual(self.proofs(),[])

    def test_root_rejects_wrong_sdk_or_loaded_generation(self):
        _,t,o=self.pending();self.cancel(t,o);p=json.loads(self.proofs()[0]);p['sdk_sha256']['freqtradebot.py']='0'*64
        with sqlite3.connect(self.guard.db) as c:c.execute('UPDATE account_native_cancel_terminal SET body=?',(json.dumps(p),))
        self.now+=timedelta(seconds=1)
        with self.assertRaisesRegex(ContractError,'model_delete_required'):self.poll()
        self.assertNotEqual(self.roots()[0][0],'SETTLED')

    def test_root_other_open_position_blocks_model_terminal(self):
        oid,t,o=self.pending();self.cancel(t,o)
        with sqlite3.connect(self.db) as c:
            c.execute('INSERT INTO trades(id,strategy,pair,is_open,is_short,amount,open_rate,stake_amount,open_date) VALUES(9,?,?,1,0,?,?,?,?)',(self.record['strategy_class'],PAIR,'.01','2400','24',self.now.isoformat()))
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)',('dry_run_other',9,PAIR,'buy','.01','.01','closed',0,self.now.isoformat()))
        self.now+=timedelta(seconds=1);self.poll();self.assertEqual(self.roots()[0],('UNKNOWN',oid))

    def test_model_ids_require_positive_int_not_string_bool_or_zero(self):
        _,t,o=self.pending();good=model_projection(t,o)
        for value in ('1',True,False,0,-1):
            bad=copy.deepcopy(good);bad['trade_id']=bad['order_trade_id']=value
            self.assertFalse(unposted_model(bad,o.order_id,PAIR))

    def test_closed_orphan_original_trade_id_still_present_blocks_v2(self):
        oid,t,o=self.pending();self.cancel(t,o)
        with sqlite3.connect(self.db) as c:
            c.execute('INSERT INTO trades(id,strategy,pair,is_open,is_short,amount,open_rate,stake_amount,open_date,close_date) VALUES(?,?,?,0,0,?,?,?, ?,?)',
                (t.id,self.record['strategy_class'],PAIR,'0','2400','0',self.now.isoformat(),self.now.isoformat()))
        self.now+=timedelta(seconds=1)
        with self.assertRaisesRegex(ContractError,'original_trade_still_present'):self.poll()
        self.assertNotEqual(self.roots()[0][0],'SETTLED')


class ProtectedModelProfile(unittest.TestCase):
    def test_only_protected_profile_optional_bool_reaches_scope_and_hash(self):
        from test_r40_prepare_native_bridge import PrepareBridge
        from producer.contract_v1 import canonical,sha256
        for flag in ('absent',False,True):
            f=PrepareBridge();f.setUp()
            try:
                if flag!='absent':f.cfg['terminal_model_delete_v2']=flag;f.save()
                r=f.prepare();scope=r['account_gate_scope']
                if flag=='absent':self.assertNotIn('terminal_model_delete_v2',scope)
                else:self.assertIs(scope['terminal_model_delete_v2'],flag)
                self.assertEqual(r['account_gate_config_sha256'],sha256(canonical(scope)))
                inp=f.consumer.directory/f.digest/'input/account_gate_config.json'
                self.assertEqual(json.loads(inp.read_bytes()),scope)
            finally:f.tearDown()

    def test_profile_non_bool_and_unknown_fields_rejected(self):
        from test_r40_prepare_native_bridge import PrepareBridge
        for value in (1,'true'):
            f=PrepareBridge();f.setUp()
            try:
                f.cfg['terminal_model_delete_v2']=value;f.save()
                with self.assertRaisesRegex(ContractError,'model_delete_bool'):f.prepare()
            finally:f.tearDown()


def load_tests(loader,tests,pattern):
    return unittest.TestSuite(cls(n) for cls in (ModelDelete,ProtectedModelProfile)
                             for n in cls.__dict__ if n.startswith('test_'))
