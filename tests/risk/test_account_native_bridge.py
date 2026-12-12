"""Original daily hooks + native readonly collector + actual SQLite/flock.
Bot/exchange/clock are synthetic, no Linux/native process or real orders.
"""
from contextlib import closing
from datetime import timedelta
from decimal import Decimal
import errno,hashlib,json,os,sqlite3,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import r39_bridge_fixture as prior
from executor.account_native_root import NativeAccountRoot
from executor.account_native_client import atomic, read_fixed_bytes
from executor.account_gate_v1 import encoded,digest
from executor.freqtrade_supervisor import risk_control
from executor.daily_probe_ctl import Blocked
from producer.contract_v1 import ContractError


class ProtectedReadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / 'entry_gate.json'
        self.path.write_bytes(b'old')
        self.next = self.root / 'next.json'
        self.next.write_bytes(b'new')
        self.fstat = os.fstat

    def read_across_replacement(self, replace):
        observed = []

        def fstat(fd):
            if not observed:
                replace()
            st = self.fstat(fd)
            observed.append(st.st_nlink)
            return st

        with patch('executor.account_native_client.os.fstat', side_effect=fstat):
            return read_fixed_bytes(self.path, os.getuid(), 64)

    def test_retry_reads_only_the_replacement(self):
        result = self.read_across_replacement(lambda: self.next.replace(self.path))
        self.assertEqual(result, b'new')

    def test_unlinked_path_is_still_rejected(self):
        with self.assertRaisesRegex(Blocked, 'account_protected_file'):
            self.read_across_replacement(self.path.unlink)

    def test_unsafe_replacement_remains_rejected(self):
        self.next.chmod(0o666)
        with self.assertRaisesRegex(Blocked, 'account_protected_file'):
            self.read_across_replacement(lambda: self.next.replace(self.path))

    def test_hard_link_does_not_trigger_retry(self):
        os.link(self.path, self.root / 'alias.json')
        with self.assertRaisesRegex(Blocked, 'account_protected_file'):
            read_fixed_bytes(self.path, os.getuid(), 64)

    def test_symlink_replacement_is_never_followed(self):
        target = self.root / 'link.json'
        target.symlink_to(self.next)
        with self.assertRaises(OSError) as error:
            self.read_across_replacement(lambda: target.replace(self.path))
        self.assertEqual(error.exception.errno, errno.ELOOP)


INHERITED={n for n in vars(prior.BridgeTests) if n.startswith('test_')}


class AccountBridge(prior.BridgeTests):
    def setUp(self):
        super().setUp()
        scope=dict(environment='TEST',exchange='binance',account_id=self.cfg['account_id'],source_commit='b'*40,
            signal_ttl_seconds=60,legacy_run_ids=[],schema_version=1,run_id=self.binding['run_id'],
            package_sha256=self.binding['package_sha256'],max_order_notional='50',leverage='1',
            adapter_status='TEST_DAILY_NATIVE_BRIDGE_V1',live_enabled=False)
        self.binding.update(account_gate_scope=scope,account_gate_config_sha256=digest(scope),expires_at='2026-10-31T00:00:00Z',leverage_max=1)
        self.consumer=SimpleNamespace(directory=self.root.parent,db=self.root.parent/'consumer.sqlite3')
        with sqlite3.connect(self.consumer.db) as c:
            c.executescript('CREATE TABLE runs(digest TEXT PRIMARY KEY,run_id TEXT UNIQUE,status TEXT,prepared_at TEXT,record BLOB);CREATE TABLE order_events(event_id TEXT PRIMARY KEY,run_id TEXT,body BLOB);')
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(self.binding['package_sha256'],self.binding['run_id'],'RUNNING',prior.NOW.isoformat(),encoded(self.binding)))
        self.consumer.db.chmod(0o600)
        with sqlite3.connect(self.tradedb) as c:
            for n,v in [('fee_open','0.0004'),('fee_close','0.0004'),('funding_fees','0'),('realized_profit','0'),('close_profit_abs','0'),('close_date','2026-10-24T00:00:00Z')]:
                c.execute(f"ALTER TABLE trades ADD COLUMN {n} TEXT DEFAULT '{v}'")
            # Freqtrade records each order's fill price; the collector prices a fill still
            # open from it and never from the trade's open rate.
            c.execute("ALTER TABLE orders ADD COLUMN average TEXT")
        self.runtime=self.new_runtime();self.attach()
        self.peer=NativeAccountRoot(self.consumer,self.binding,worker_uid=os.getuid(),clock=lambda:self.now)
        self.previous_run_control=None
    def entry(self,pair,stake,price,**kw):
        amount=float(Decimal(str(stake))/Decimal(str(price)))
        o=self.create(self.exchange,pair=pair,ordertype=kw['ordertype'],side='buy',amount=amount,rate=price,leverage=kw['leverage_'])
        with closing(sqlite3.connect(self.tradedb)) as c,c:
            c.execute('INSERT INTO trades(id,strategy,pair,enter_tag,is_open,is_short,amount,open_rate,stake_amount) VALUES(1,?,?,?,?,?,?,?,?)',('SyntheticDiag',pair,kw['enter_tag'],1,0,o['filled'],str(price),str(stake)))
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?)',(o['id'],1,pair,'buy',o['filled'],o['amount'],o['status'],int(o['status']=='open'),self.now.isoformat(),str(price)))
        return True
    def quotes(self,pairs):
        return {p:dict(mark=str(self.exchange.get_rate(p)),observed_at=self.now.isoformat().replace('+00:00','Z'),raw_sha256='f'*64) for p in pairs}
    def gate(self):
        if not hasattr(self,'peer'):return super().gate()
        return self.root_poll()
    def root_poll(self):
        snap=self.collect(self.state,self.binding);quotes=self.quotes([prior.PAIR,prior.BNB])
        view=risk_control(snap,quotes,self.binding,self.previous_run_control,now=self.now)
        self.previous_run_control=view
        account=self.peer.update(snap,view,self.quotes,collector=self.collect,quotes=quotes)
        atomic(self.control/'entry_gate.json',{**view,'account_gate':account},mode=0o444)
        return account
    # The inherited original-bridge cases were written for a writer without the Root
    # account permit: one step dispatches. Under this writer the first step only files
    # the request and waits; the Root poll grants it and the same instant dispatches.
    # Those cases keep their timing by taking that wait in the same step; the cases
    # written here assert the wait itself and see it unchanged.
    def step(self,seconds=0):
        result=super().step(seconds)
        if (self._testMethodName in INHERITED and result.get('status')=='PLANNED'
                and result.get('reason')=='WAIT_ROOT_ACCOUNT_PERMIT'):
            self.gate();result=self.runtime.step()
        return result
    def entry_ready(self):
        self.enable();a=self.step(0);b=self.step(1);self.bind();self.now=prior.NOW+timedelta(seconds=2);self.root_poll();return a,b
    # Two cases differ under the Root account gate on purpose, so they are restated here.
    def test_expiry_denies_new_but_stock_exit_runs(self):
        # The Root gate refuses a second, different account observation at the same
        # instant (conflicting_account_observation); a real poll is always later.
        self.complete_entry();self.now=prior.datetime(2026,10,31,tzinfo=prior.timezone.utc);self.gate()
        out=self.runtime.step();self.assertEqual(out['status'],'EXIT_INTENT');self.bind()
        self.now+=timedelta(seconds=1);self.gate()
        self.assertEqual(self.runtime.step()['status'],'COMPLETE')
    def test_natural_exposure_respects_daily_shared_reservation(self):
        # With the shared account gate, an order outside a daily request is refused
        # outright, before any reservation arithmetic.
        self.complete_entry()
        with self.assertRaisesRegex(Blocked,'shared_account_non_daily_entry_closed'):
            self.create(self.exchange,pair=prior.PAIR,ordertype='market',side='buy',amount=.009,rate=2400,leverage=1)
        self.assertEqual(len(self.exchange.calls),1)
    def gate_intents(self):
        with sqlite3.connect(self.consumer.db) as c:return c.execute('SELECT state,order_id,body FROM account_gate_intents').fetchall()
    def worker_intents(self):
        with sqlite3.connect(self.db) as c:return c.execute('SELECT phase,order_id FROM account_native_requests').fetchall()
    def legacy(self,profit='-30'):
        rid='dry-'+('c'*32);package='c'*64;base=self.consumer.directory/package
        state=base/'state';state.mkdir(parents=True);(base/'control').mkdir()
        for name,source in [('trades.dryrun.sqlite',self.tradedb),('entry_attempts.sqlite3',self.db)]:
            with sqlite3.connect(source) as src,sqlite3.connect(state/name) as dst:src.backup(dst)
        r={**self.binding,'run_id':rid,'package_sha256':package,'strategy_class':'LegacyDiag'}
        for k in ('account_gate_scope','account_gate_config_sha256'):r.pop(k)
        pair=prior.PAIR
        with sqlite3.connect(state/'trades.dryrun.sqlite') as c:
            c.execute("INSERT INTO trades(id,strategy,pair,enter_tag,is_open,is_short,amount,open_rate,stake_amount,close_profit_abs) VALUES(1,'LegacyDiag',?,'old',0,0,'.01','2400','24',?)",(pair,profit))
            for oid,side in [('dry_run_old_entry','buy'),('dry_run_old_exit','sell')]:
                c.execute('INSERT INTO orders(order_id,ft_trade_id,ft_pair,ft_order_side,filled,amount,status,ft_is_open,order_date) VALUES(?,?,?,?,?,?,?,?,?)',(oid,1,pair,side,'.01','.01','closed',0,self.now.isoformat()))
        snap=self.collect(state,r)
        view=risk_control(snap,self.quotes(r['pairs']),r,{'risk_date':self.now.date().isoformat(),'day_start_equity':'500','peak_equity':'500'},now=self.now)
        atomic(base/'control/entry_gate.json',view,mode=0o444)
        self.binding['account_gate_scope']['legacy_run_ids']=[rid]
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('UPDATE runs SET record=? WHERE run_id=?',(encoded(self.binding),self.binding['run_id']))
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(package,rid,'STOPPED',self.now.isoformat(),encoded(r)))
        return base
    def second_legacy(self,first):
        import shutil
        rid='dry-'+('d'*32);package='d'*64;second=self.consumer.directory/package
        shutil.copytree(first,second)
        with sqlite3.connect(self.consumer.db) as c:
            old=json.loads(c.execute('SELECT record FROM runs WHERE digest=?',('c'*64,)).fetchone()[0])
            old.update(run_id=rid,package_sha256=package)
            self.binding['account_gate_scope']['legacy_run_ids'].append(rid)
            c.execute('UPDATE runs SET record=? WHERE run_id=?',(encoded(self.binding),self.binding['run_id']))
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(package,rid,'STOPPED',self.now.isoformat(),encoded(old)))
        control=json.loads((second/'control/entry_gate.json').read_bytes())
        control.update(run_id=rid,package_sha256=package,peak_equity='600')
        atomic(second/'control/entry_gate.json',control,mode=0o444)
        return second
    def test_r40_cold_two_distinct_history_peaks_not_summed_as_actual(self):
        first=self.legacy('0');control=json.loads((first/'control/entry_gate.json').read_bytes())
        control['peak_equity']='600';atomic(first/'control/entry_gate.json',control,mode=0o444)
        self.second_legacy(first)
        with self.assertRaisesRegex(ContractError,'cold_multirun_peak_basis_unproven'):self.root_poll()
        self.assertIsNone(self.peer.gate.snapshot()['account']['observation'])
        self.assertEqual(self.exchange.calls,[])
    def test_r40_existing_scope_peak_not_reimported_or_added_after_next_run(self):
        first=self.legacy('0');control=json.loads((first/'control/entry_gate.json').read_bytes())
        control['peak_equity']='600';atomic(first/'control/entry_gate.json',control,mode=0o444)
        self.root_poll();self.assertEqual(Decimal(self.peer.gate.snapshot()['account']['peak_equity']),Decimal(600))
        self.second_legacy(first);self.now+=timedelta(seconds=1);self.root_poll();account=self.peer.gate.snapshot()['account']
        self.assertEqual(Decimal(account['observation']['equity']),Decimal(500))
        self.assertEqual(Decimal(account['peak_equity']),Decimal(600))
    def test_r40_retained_loss_is_not_reset_by_new_run_wallet(self):
        self.legacy('-30');self.enable();result=self.step(0)
        account=self.peer.gate.snapshot()['account']
        self.assertEqual(Decimal(account['observation']['equity']),Decimal(470))
        self.assertEqual(Decimal(account['day_start_equity']),Decimal(500));self.assertTrue(account['day_halt'])
        self.assertEqual(result['status'],'SKIPPED');self.assertEqual(self.exchange.calls,[])
    def test_r40_multiple_run_wallets_not_counted_as_multiple_capitals(self):
        self.legacy('100');self.root_poll();account=self.peer.gate.snapshot()['account']
        self.assertEqual(Decimal(account['observation']['equity']),Decimal(600))
        self.assertEqual(Decimal(account['peak_equity']),Decimal(600))
    def test_r40_retained_nonempty_ledger_missing_risk_basis_refused(self):
        base=self.legacy();(base/'control/entry_gate.json').unlink()
        with self.assertRaisesRegex(ContractError,'retained_risk_basis_unbound'):self.root_poll()
        self.assertEqual(self.exchange.calls,[])
    def test_r40_wait_has_no_daily_dispatch_then_same_intent_original_order(self):
        self.enable();first=self.step(0)
        self.assertEqual(first['reason'],'WAIT_ROOT_ACCOUNT_PERMIT');self.assertEqual(first['status'],'PLANNED')
        self.assertEqual(self.exchange.calls,[]);self.assertEqual(self.runtime.controller.status()['reservations'],[])
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM daily_native_intents').fetchone()[0],0)
        second=self.step(1);self.assertEqual(second['status'],'ENTRY_INTENT');self.assertEqual(len(self.exchange.calls),1)
        self.now=prior.NOW+timedelta(seconds=2);self.root_poll()
        rows=self.gate_intents();self.assertEqual(len(rows),1);self.assertEqual(rows[0][0],'ORDER_KNOWN')
        self.assertEqual(rows[0][1],self.worker_intents()[0][1]);self.assertTrue(rows[0][1].startswith('dry_run_'))
    def test_r40_default_off_no_request_no_order_same_bot(self):
        self.assertEqual(self.step(0)['status'],'TEST_DISABLED');self.assertEqual(self.exchange.calls,[])
        self.assertFalse((self.state/'account_request.json').exists());self.assertIs(self.runtime.writer.bot,self.bot)
    def test_r40_root_grant_republication_rechecks_revocation_not_only_journal(self):
        self.enable();self.step(0);self.root_poll()
        self.assertEqual(self.gate_intents()[0][0],'SUBMITTING')
        with sqlite3.connect(self.consumer.db) as c:c.execute("UPDATE runs SET status='STOPPED'")
        self.now=prior.NOW+timedelta(seconds=1);self.root_poll()
        permit=json.loads((self.control/'account_permit.json').read_text())
        self.assertEqual(permit['state'],'REJECTED');self.assertEqual(permit['reason'],'RUN_NOT_CURRENT_AUTHORITATIVE')
        self.assertEqual(self.gate_intents()[0][0],'SUBMITTING');self.assertEqual(self.exchange.calls,[])
    def test_r40_duplicate_slot_and_restart_single_entry(self):
        self.entry_ready();self.step(3);self.runtime=self.new_runtime();self.attach();self.step(4)
        self.assertEqual(len(self.exchange.calls),1);self.assertEqual(len(self.gate_intents()),1)
    def test_r40_unknown_original_call_keeps_root_and_worker_reservation(self):
        self.exchange.entry_fault=True;self.enable();self.step(0);self.step(1)
        self.now=prior.NOW+timedelta(seconds=2);self.root_poll()
        self.assertEqual(self.gate_intents()[0][0],'UNKNOWN');self.assertEqual(self.worker_intents()[0][0],'UNKNOWN')
        self.runtime=self.new_runtime();self.attach();self.step(65)
        self.assertEqual(len(self.exchange.calls),1);self.assertEqual(self.gate_intents()[0][0],'UNKNOWN')
        self.assertEqual(len(self.runtime.controller.status()['reservations']),1)
    def test_r40_root_crash_after_reserve_before_permit_safe_resume(self):
        self.enable();self.step(0);self.now=prior.NOW+timedelta(seconds=1)
        with patch('executor.account_native_root.atomic',side_effect=OSError('SYNTHETIC_BEFORE_PERMIT')):
            with self.assertRaises(OSError):self.root_poll()
        self.assertEqual(self.gate_intents()[0][0],'SUBMITTING');self.assertEqual(self.worker_intents()[0][0],'REQUESTED')
        self.step(2);self.assertEqual(len(self.exchange.calls),1);self.assertEqual(len(self.gate_intents()),1)
    def test_r40_crash_after_local_arm_before_native_dispatch_no_retry(self):
        self.enable();self.step(0)
        with patch.object(self.runtime.writer,'enter_once',side_effect=SystemExit('SYNTHETIC_AFTER_COMMIT')):
            with self.assertRaises(SystemExit):self.step(1)
        self.assertEqual(self.worker_intents()[0][0],'ARMED');self.assertEqual(self.exchange.calls,[])
        self.runtime=self.new_runtime();self.attach();result=self.step(2)
        self.assertEqual(result['status'],'UNKNOWN_ENTRY_NO_RESUBMIT');self.assertEqual(self.exchange.calls,[])
        self.assertEqual(self.gate_intents()[0][0],'SUBMITTING')
    def test_r40_expired_slot_signal_never_refreshed(self):
        self.enable();self.step(0);result=self.step(61)
        self.assertEqual(result['status'],'SKIPPED');self.assertEqual(self.exchange.calls,[])
        self.assertEqual(self.worker_intents()[0][0],'ABORTED_BEFORE_CREATE')
        with sqlite3.connect(self.db) as c:body=json.loads(c.execute('SELECT body FROM account_native_requests').fetchone()[0])
        self.assertEqual(body['signal_at'],'2026-10-24T00:00:00Z')
    def test_r40_expired_permit_does_not_block_existing_exit_or_settlement(self):
        self.entry_ready();result=self.step(121);self.bind();self.now=prior.NOW+timedelta(seconds=122);self.root_poll()
        self.assertEqual(len(self.exchange.calls),2);self.assertTrue(self.exchange.calls[-1]['reduceOnly'])
        self.assertEqual(self.gate_intents()[0][0],'SETTLED');self.assertEqual(self.step(123)['status'],'COMPLETE')
    def test_r40_disable_after_entry_keeps_original_exit(self):
        self.entry_ready();self.disable();self.step(3);self.bind();self.now=prior.NOW+timedelta(seconds=4);self.root_poll()
        self.assertTrue(self.exchange.calls[-1]['reduceOnly']);self.assertEqual(self.gate_intents()[0][0],'SETTLED')
    def test_r40_before_create_known_rejection_releases_only_after_original_proof(self):
        self.enable();self.step(0)
        with patch.object(self.runtime,'authorize_entry',side_effect=Blocked('SYNTHETIC_DISABLED_BEFORE_NATIVE')):
            result=self.step(1)
        self.assertEqual(self.exchange.calls,[]);self.assertEqual(result['status'],'REJECTED')
        self.now=prior.NOW+timedelta(seconds=2);self.root_poll()
        self.assertEqual(self.gate_intents()[0][0],'NO_CREATE')
    def test_r40_original_false_before_create_releases_without_guessing_unknown(self):
        self.enable();self.step(0)
        with patch.object(self.bot,'execute_entry',return_value=False):result=self.step(1)
        self.assertEqual(result['status'],'REJECTED');self.assertEqual(self.exchange.calls,[])
        self.now=prior.NOW+timedelta(seconds=2);self.root_poll()
        self.assertEqual(self.gate_intents()[0][0],'NO_CREATE')
    def test_r40_permit_tamper_denied_before_actual_create(self):
        self.enable();self.step(0);self.now=prior.NOW+timedelta(seconds=1);self.root_poll()
        p=self.control/'account_permit.json';v=json.loads(p.read_bytes());v['intent_sha256']='0'*64;atomic(p,v,mode=0o444)
        # Direct original Controller avoids a new Root poll repairing the fixture.
        result=self.runtime.step()
        self.assertEqual(result['reason'],'WAIT_ROOT_ACCOUNT_PERMIT');self.assertEqual(self.exchange.calls,[])
    def test_r40_unassigned_executed_run_refused(self):
        r={**self.binding,'run_id':'UNKNOWN_OLD','package_sha256':'c'*64};r.pop('account_gate_scope')
        with sqlite3.connect(self.consumer.db) as c:c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',('c'*64,r['run_id'],'STOPPED',prior.NOW.isoformat(),encoded(r)))
        with self.assertRaisesRegex(ContractError,'unassigned_executed_run'):self.root_poll()
        self.assertEqual(self.exchange.calls,[])
    def test_r40_actual_public_quote_Decimal_shape_supported(self):
        original=self.quotes
        def decimal_quotes(pairs):
            values=original(pairs)
            for q in values.values():q['mark']=Decimal(q['mark'])
            return values
        self.quotes=decimal_quotes
        self.enable();self.step(0);self.step(1)
        self.assertEqual(len(self.exchange.calls),1)
    def test_r40_live_profile_refused_without_keys(self):
        bad={**self.binding,'account_gate_scope':{**self.binding['account_gate_scope'],'environment':'LIVE'}}
        with self.assertRaisesRegex(ContractError,'TEST_daily_only'):NativeAccountRoot(self.consumer,bad,worker_uid=os.getuid())
    def test_r40_partial_exit_holds_shared_reservation(self):
        self.entry_ready();self.exchange.exit_fraction=Decimal('.5');self.step(121);self.bind()
        self.now=prior.NOW+timedelta(seconds=122);self.root_poll()
        self.assertEqual(self.gate_intents()[0][0],'ORDER_KNOWN');self.assertTrue(self.exchange.calls[-1]['reduceOnly'])


def load_tests(loader,tests,pattern):
    return unittest.TestSuite(AccountBridge(n) for n in loader.getTestCaseNames(AccountBridge) if n.startswith('test_r40_'))

if __name__=='__main__':unittest.main()
