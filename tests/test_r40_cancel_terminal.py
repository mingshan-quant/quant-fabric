"""Private exact cancel hook/Root regressions; synthetic orders, real SQLite."""
from contextlib import closing
from datetime import timedelta
import copy,json,sqlite3,unittest,types
from unittest.mock import patch
from test_r40_ordinary_account_bridge import OrdinaryBridge,PAIR
from executor.account_native_client import MINI_PAPER_PROFILE,cancel_pair,install_cancel_terminal_hooks,h
from executor.account_native_root import NativeAccountRoot
from producer.contract_v1 import ContractError
from test_r40_cancel_terminal_counterexample import method,InvalidOrderException

class Cancel(OrdinaryBridge):
    def pending_entry(self):
        self.exchange.fill=0;self.exchange.pending=True;self.filled()
        return self.local()[0][2]
    def proof(self):
        with sqlite3.connect(self.guard.db) as c:return c.execute('SELECT body FROM account_native_cancel_terminal').fetchall()
    def remove_entry(self):
        with sqlite3.connect(self.db) as c:c.execute('DELETE FROM orders');c.execute('DELETE FROM trades')
    def cancel_delete(self):
        oid=self.pending_entry();before=copy.deepcopy(self.exchange.cache[oid])
        self.exchange.cancel_order(oid,PAIR);self.remove_entry();return oid,before
    def test_cancel_durable_before_delete_settles_and_repeat_preserves_receipt(self):
        oid=self.pending_entry();self.exchange.cancel_order(oid,PAIR)
        original=self.proof()[0][0];self.assertEqual(json.loads(original)['before']['status'],'open')
        self.assertEqual(len(self.trades()),1);self.poll();self.assertEqual(self.roots()[0][0],'ORDER_KNOWN')
        self.remove_entry();self.now+=timedelta(seconds=1);self.poll();self.assertEqual(self.roots()[0],('SETTLED',oid))
        with sqlite3.connect(self.consumer.db) as c:first=c.execute('SELECT receipt FROM account_gate_intents').fetchone()[0]
        self.now+=timedelta(seconds=1);self.poll()
        with sqlite3.connect(self.consumer.db) as c:self.assertEqual(first,c.execute('SELECT receipt FROM account_gate_intents').fetchone()[0])
        self.assertEqual(original,self.proof()[0][0]);self.assertEqual(len(self.exchange.calls),1)
        account=self.peer.gate.snapshot()['account'];self.assertEqual(account['day_start_equity'],'500');self.assertEqual(account['peak_equity'],'500')
    def test_frozen_paper_short_cancel_requires_the_original_entry_side(self):
        oid = self.pending_entry()
        worker = self.ordinary.account
        worker.retain_paper_permit = True
        self.record['execution_profile'] = {'scope': MINI_PAPER_PROFILE}
        worker.binding['execution_profile'] = self.record['execution_profile']
        with sqlite3.connect(self.guard.db) as conn:
            client, raw = conn.execute('SELECT client_id,body FROM account_native_requests').fetchone()
            body = json.loads(raw)
            body['position_plan'] = {'side': 'short'}
            conn.execute('UPDATE account_native_requests SET body=? WHERE client_id=?', (json.dumps(body),client))
        self.exchange.cache[oid]['side'] = 'sell'
        self.exchange.cancel_order(oid, PAIR)
        proofs = self.proof()
        self.assertEqual(len(proofs), 1)
        proof = json.loads(proofs[0][0])
        self.assertEqual(proof['side'], 'sell')
        item = {'state_path': self.state, 'record': self.record}
        local, native = self.peer.worker_row(item, client)
        self.assertEqual(self.peer.terminal_cancel(item, local, native), proof)
        # A sell receipt cannot release a reservation originally approved as a long.
        local['body']['position_plan']['side'] = 'long'
        with self.assertRaisesRegex(ContractError, 'original_binding'):
            self.peer.terminal_cancel(item, local, native)
        self.assertEqual(self.roots()[0][0], 'ORDER_KNOWN')

    def test_paper_unrelated_sell_cancel_survives_entry_ledger_lock(self):
        self.ordinary.account.retain_paper_permit = True
        oid = 'dry_run_unrelated_paper_exit'
        self.exchange.cache[oid] = dict(id=oid, symbol=PAIR, side='sell',
            amount='.01', filled=0, remaining='.01', status='open')
        with closing(sqlite3.connect(self.guard.db)) as writer:
            writer.execute('BEGIN EXCLUSIVE')
            try:
                self.assertEqual(self.exchange.cancel_order(oid, PAIR)['status'], 'canceled')
            finally:
                writer.rollback()
        self.assertEqual(self.proof(), [])

    def test_crash_after_proof_delete_root_restart_recovers_without_create(self):
        oid,_=self.cancel_delete();self.now+=timedelta(hours=1)
        self.peer=NativeAccountRoot(self.consumer,self.record,worker_uid=self.peer.uid,clock=lambda:self.now)
        self.poll();self.assertEqual(self.roots()[0],('SETTLED',oid));self.assertEqual(len(self.exchange.calls),1)
    def test_partial_pre_cancel_cannot_turn_reset_zero_into_proof(self):
        oid=self.pending_entry();self.exchange.cache[oid].update(filled='.005',remaining='.005')
        self.exchange.cancel_order(oid,PAIR);self.assertEqual(self.proof(),[]);self.remove_entry()
        with self.assertRaisesRegex(ContractError,'native_history_missing'):self.poll()
        self.assertEqual(self.roots()[0][0],'ORDER_KNOWN')
    def test_full_pre_cancel_cannot_turn_reset_zero_into_proof(self):
        oid=self.pending_entry();self.exchange.cache[oid].update(filled='.01',remaining='0',status='closed')
        self.exchange.cancel_order(oid,PAIR);self.assertEqual(self.proof(),[])
    def test_previously_canceled_preimage_never_backfills_proof(self):
        oid=self.pending_entry();self.exchange.cache[oid]['status']='canceled'
        self.exchange.cancel_order(oid,PAIR);self.assertEqual(self.proof(),[])
    def test_failed_proof_write_aborts_original_caller_before_delete(self):
        oid=self.pending_entry()
        with patch.object(self.ordinary.account,'cancel_return',side_effect=sqlite3.OperationalError('SYNTHETIC_DISK_FULL')):
            with self.assertRaises(sqlite3.OperationalError):self.exchange.cancel_order(oid,PAIR)
        self.assertEqual(len(self.trades()),1);self.assertEqual(self.proof(),[]);self.assertEqual(self.roots()[0][0],'ORDER_KNOWN')
    def test_exit_cancel_works_without_entry_permit_or_terminal_write(self):
        self.filled();oid='dry_run_exit_unrelated';self.exchange.cache[oid]=dict(id=oid,symbol=PAIR,side='sell',amount='.01',filled=0,remaining='.01',status='open')
        (self.control/'account_permit.json').unlink()
        with patch.object(self.ordinary.account,'cancel_return',side_effect=AssertionError('exit must not enter proof path')):
            self.assertEqual(self.exchange.cancel_order(oid,PAIR)['status'],'canceled')
        self.assertEqual(self.proof(),[])
    def test_changed_proof_identity_rejected(self):
        self.cancel_delete();raw=json.loads(self.proof()[0][0]);raw['package_sha256']='f'*64
        with sqlite3.connect(self.guard.db) as c:c.execute('UPDATE account_native_cancel_terminal SET body=?',(json.dumps(raw),))
        with self.assertRaisesRegex(ContractError,'original_binding'):self.poll()
        self.assertEqual(self.roots()[0][0],'ORDER_KNOWN')
    def test_changed_proof_raw_return_hash_rejected(self):
        self.cancel_delete();raw=json.loads(self.proof()[0][0]);raw['before']['filled']='.005'
        with sqlite3.connect(self.guard.db) as c:c.execute('UPDATE account_native_cancel_terminal SET body=?',(json.dumps(raw),))
        with self.assertRaisesRegex(ContractError,'zero_fill_original_required'):self.poll()
    def test_wrong_signal_order_binding_rejected(self):
        self.cancel_delete()
        with sqlite3.connect(self.guard.db) as c:c.execute("UPDATE order_bindings SET order_id='dry_run_other'")
        with self.assertRaisesRegex(ContractError,'original_binding'):self.poll()
    def test_historical_unrelated_missing_order_cannot_be_hidden_by_proof(self):
        self.cancel_delete()
        with sqlite3.connect(self.consumer.db) as c:
            row=json.loads(c.execute('SELECT body FROM order_events LIMIT 1').fetchone()[0]);row['order_id']='dry_run_lost_history'
            c.execute('INSERT INTO order_events VALUES(?,?,?)',('f'*64,self.record['run_id'],json.dumps(row)))
        with self.assertRaisesRegex(ContractError,'native_history_missing'):self.poll()
    def test_historical_closed_event_cannot_be_hidden_by_zero_cancel(self):
        self.cancel_delete()
        with sqlite3.connect(self.consumer.db) as c:
            row=json.loads(c.execute('SELECT body FROM order_events LIMIT 1').fetchone()[0]);row['status']='closed'
            c.execute('INSERT INTO order_events VALUES(?,?,?)',('f'*64,self.record['run_id'],json.dumps(row)))
        with self.assertRaisesRegex(ContractError,'native_history_missing'):self.poll()
    def test_future_fact_time_rejected(self):
        self.cancel_delete();raw=json.loads(self.proof()[0][0]);raw['observed_at']=(self.now+timedelta(hours=1)).isoformat().replace('+00:00','Z')
        with sqlite3.connect(self.guard.db) as c:c.execute('UPDATE account_native_cancel_terminal SET body=?',(json.dumps(raw),))
        with self.assertRaisesRegex(ContractError,'fact_time'):self.poll()
    def test_existing_uncovered_old_table_does_not_manufacture_proof(self):
        self.cancel_delete()
        with sqlite3.connect(self.guard.db) as c:c.execute('DROP TABLE account_native_cancel_terminal')
        with self.assertRaisesRegex(ContractError,'native_history_missing'):self.poll()
    def test_scope_other_open_position_holds_zero_cancel(self):
        oid,_=self.cancel_delete()
        with sqlite3.connect(self.db) as c:
            c.execute('INSERT INTO trades(id,strategy,pair,is_open,is_short,amount,open_rate,stake_amount,open_date) VALUES(9,?,?,1,0,?,?,?,?)',(self.record['strategy_class'],PAIR,'.01','2400','24',self.now.isoformat()))
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)',('dry_run_other',9,PAIR,'buy','.01','.01','closed',0,self.now.isoformat()))
        self.now+=timedelta(seconds=1);self.poll();self.assertEqual(self.roots()[0][0],'UNKNOWN');self.assertEqual(self.roots()[0][1],oid)

class ExactHook(unittest.TestCase):
    def exchange(self,filled=0):
        pair=PAIR;oid='dry_run_fixed';receipts=[]
        class Exchange:
            _config={'dry_run':True}
            def __init__(self):self.fetches=0;self.cache=dict(id=oid,symbol=pair,side='buy',amount=.008,filled=filled,remaining=.008-filled,status='open' if not filled else 'closed')
            def fetch_dry_run_order(self,order_id):
                self.fetches+=1
                if getattr(self,'fetch_failure',False):raise InvalidOrderException('SYNTHETIC_MISSING')
                return self.cache
            def is_cancel_order_result_suitable(self,result):return bool(result)
        Exchange.cancel_order=method('cancel_order',{})
        Exchange.cancel_order_with_result=method('cancel_order_with_result',{'logger':types.SimpleNamespace(warning=lambda *a:None)})
        account=types.SimpleNamespace(binding={'mode':'DRYRUN'},cancel_return=lambda *args:receipts.append(args))
        install_cancel_terminal_hooks(Exchange,account)
        return Exchange(),receipts
    def test_real_original_cancel_same_fetch_captured_before_mutation(self):
        ex,rows=self.exchange();result=ex.cancel_order('dry_run_fixed',PAIR)
        self.assertEqual(ex.fetches,1);self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][2]['status'],'open');self.assertEqual(rows[0][3]['status'],'canceled')
        self.assertEqual(result,ex.cache);self.assertTrue(cancel_pair(*rows[0][2:],'dry_run_fixed',PAIR))
    def test_real_original_full_fill_reset_is_rejected_by_pair_validator(self):
        ex,rows=self.exchange(.008);ex.cancel_order('dry_run_fixed',PAIR)
        self.assertEqual(ex.fetches,1);self.assertEqual(rows[0][2]['filled'],.008)
        self.assertEqual(rows[0][3]['filled'],0);self.assertFalse(cancel_pair(*rows[0][2:],'dry_run_fixed',PAIR))
    def test_original_synthetic_fallback_never_has_cancel_proof(self):
        ex,rows=self.exchange();ex.fetch_failure=True
        def missing(*args):raise InvalidOrderException('SYNTHETIC_MISSING')
        ex.fetch_order=missing
        result=ex.cancel_order_with_result('dry_run_fixed',PAIR,.008)
        self.assertEqual(result['status'],'canceled');self.assertEqual(result['filled'],0)
        self.assertEqual(rows,[]);self.assertEqual(ex.fetches,1)
    def test_missing_or_nonfinite_or_partial_returns_rejected(self):
        ex,rows=self.exchange();ex.cancel_order('dry_run_fixed',PAIR);before,after=rows[0][2:]
        for which,key,value in [('before','filled',None),('before','filled','NaN'),('after','filled','.001'),('after','id','dry_run_wrong'),('before','symbol','BTC/USDT:USDT'),('after','side','sell')]:
            with self.subTest(which=which,key=key,value=value):
                a,b=copy.deepcopy(before),copy.deepcopy(after);target=a if which=='before' else b
                if value is None:target.pop(key)
                else:target[key]=value
                self.assertFalse(cancel_pair(a,b,'dry_run_fixed',PAIR))

# Only newly declared methods; original base is separately rerun once.
def load_tests(loader,tests,pattern):
    out=unittest.TestSuite()
    for cls in (Cancel,ExactHook):
        for name in cls.__dict__:
            if name.startswith('test_'):out.addTest(cls(name))
    return out
