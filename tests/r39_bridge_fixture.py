"""Real SQLite/original collector, synthetic bot/clock/order faults. NOT a native canary."""
from contextlib import closing
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from uuid import uuid4

from executor.daily_probe_ctl import Blocked,encoded
from executor.daily_native_bridge import (DailyNativeRuntime,WorkerLease,prepare_test_bridge,
    read_protected,validate_command,install_after_original_hooks)
from executor.daily_native_ctl import publish,command

HERE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('original_readonly',HERE/'executor/daily_native_readonly.py')
SUPPORT=importlib.util.module_from_spec(spec);spec.loader.exec_module(SUPPORT)
NOW=datetime(2026,10,24,tzinfo=timezone.utc)
PAIR='ETH/USDT:USDT';BNB='BNB/USDT:USDT'
FILTERS=[dict(filterType='LOT_SIZE',stepSize='.001',minQty='.001',maxQty='1000'),
         dict(filterType='MARKET_LOT_SIZE',stepSize='.001',minQty='.001',maxQty='1000'),
         dict(filterType='MIN_NOTIONAL',notional='20')]


class SyntheticExchange:
    def __init__(self):
        self._config={'dry_run':True};self.calls=[];self.available=500
        self.markets={p:dict(active=True,linear=True,contractSize=1,info={'filters':deepcopy(FILTERS)}) for p in (PAIR,BNB)}
        self.entry_fault=None;self.exit_fraction=1;self.entry_fraction=1;self.entry_open=False
    def get_rate(self,pair,**kw):return 2400 if pair==PAIR else 600
    def get_min_pair_stake_amount(self,pair,price,stoploss,leverage):return 21
    def amount_to_precision(self,pair,amount):return float(Decimal(str(amount)).quantize(Decimal('.001')))
    def create_order(self,*,pair,ordertype,side,amount,rate,leverage,time_in_force='GTC',reduceOnly=False,initial_order=True):
        self.calls.append(dict(pair=pair,side=side,amount=amount,reduceOnly=reduceOnly,rate=rate))
        order=dict(id='dry_run_'+str(uuid4()),filled=str(Decimal(str(amount))*Decimal(str(self.entry_fraction if side=='buy' else self.exit_fraction))),
                   amount=str(amount),status='open' if side=='buy' and self.entry_open else 'closed')
        if self.entry_fault and side=='buy':raise TimeoutError('SYNTHETIC_AFTER_CREATE_NO_RETURN')
        return order


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=HERE);self.root=Path(self.tmp.name)/'consumer'/('a'*64);self.root.mkdir(parents=True);self.root.chmod(0o700)
        self.state=self.root/'state';self.state.mkdir(mode=0o700)
        self.control=self.root/'control';self.control.mkdir(mode=0o700)
        self.db=self.state/'entry_attempts.sqlite3'
        with closing(sqlite3.connect(self.db)) as c,c:
            c.executescript('CREATE TABLE signals(key TEXT PRIMARY KEY,at TEXT);CREATE TABLE order_bindings(pair TEXT,order_id TEXT,signal_at TEXT,kind TEXT,at TEXT);')
        self.tradedb=self.state/'trades.dryrun.sqlite'
        with closing(sqlite3.connect(self.tradedb)) as c,c:
            c.executescript('''CREATE TABLE trades(id INTEGER PRIMARY KEY,strategy TEXT,pair TEXT,enter_tag TEXT,is_open INTEGER,is_short INTEGER,amount TEXT,open_rate TEXT,stake_amount TEXT);
            CREATE TABLE orders(order_id TEXT PRIMARY KEY,ft_trade_id INTEGER,ft_pair TEXT,ft_order_side TEXT,filled TEXT,amount TEXT,status TEXT,ft_is_open INTEGER,order_date TEXT);''')
        self.cfg=json.loads((HERE/'tests/fixtures/r40_native_daily.TEST.json').read_bytes())
        self.cfg.update(native_run_id='SYNTHETIC_NATIVE_R39',account_id='SYNTHETIC_TEST_ACCOUNT',writer_id='original-worker')
        self.binding=dict(daily_execution_role='OWNER_DAILY_DIAGNOSTIC',mode='DRYRUN',run_id=self.cfg['native_run_id'],package_sha256='a'*64,strategy_class='SyntheticDiag',pairs=[PAIR,BNB],
            daily_config_sha256=hashlib.sha256(encoded(self.cfg).encode()).hexdigest())
        self.now=NOW
        self.guard=NS(db=self.db,state=self.state,control=self.control/'entry_gate.json',allow=lambda **kw:(True,'PASS'))
        self.lock=open(self.state/'worker.lock','a');fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        self.exchange=SyntheticExchange();self.bot=self.make_bot()
        self.runtime=self.new_runtime();self.attach()
        self.gate()
    def tearDown(self):self.lock.close();self.tmp.cleanup()
    def new_runtime(self):return DailyNativeRuntime(self.cfg,self.binding,self.guard,self.lock,
        command_path=self.control/'daily_enable.json',control_owner=os.getuid(),clock=lambda:self.now)
    def collect(self,*a):return SUPPORT.collect_native(*a)
    def quotes(self,pairs):return {p:dict(mark=str(self.exchange.get_rate(p)),observed_at=self.now.isoformat(),raw_sha256='f'*64) for p in pairs}
    def gate(self):
        s=self.collect(self.state,self.binding)
        (self.control/'entry_gate.json').write_text(encoded(dict(equity='500',day_start_equity='500',peak_equity='500',
            risk_date=self.now.date().isoformat(),snapshot_sha256=s['snapshot_sha256'])))
    def attach(self):
        self.runtime.attach_bot(self.bot,collect=self.collect,quotes=self.quotes,
            trade_get=self.trade_get,commit=lambda:None,exit_check=lambda:'SYNTHETIC_FORCE_EXIT')
        self.create=self.runtime.journal.wrap_create_order(SyntheticExchange.create_order)
    def make_bot(self):
        self.exchange.get_fee=lambda **kwargs:.0005
        return NS(config=dict(dry_run=True,max_open_trades=-1,position_adjustment_enable=False),exchange=self.exchange,fee=.0005,
            strategy=NS(stoploss=-.004,order_types={'stoploss_on_exchange':False}),
            wallets=NS(get_available_stake_amount=lambda:self.exchange.available),_exit_lock=__import__('threading').Lock(),
            execute_entry=self.entry,execute_trade_exit=self.exit,handle_cancel_enter=self.cancel)
    def trade_get(self,tid):
        with closing(sqlite3.connect(self.tradedb)) as c:
            c.row_factory=sqlite3.Row;r=c.execute('SELECT * FROM trades WHERE id=?',(tid,)).fetchone()
            if r is None:return None
            trade=NS(**dict(r));trade.orders=[NS(order_id=x[0]) for x in c.execute('SELECT order_id FROM orders WHERE ft_trade_id=?',(tid,))]
            return trade
    def entry(self,pair,stake,price,**kw):
        amount=float(Decimal(str(stake))/Decimal(str(price)))
        o=self.create(self.exchange,pair=pair,ordertype=kw['ordertype'],side='buy',amount=amount,rate=price,leverage=kw['leverage_'])
        with closing(sqlite3.connect(self.tradedb)) as c,c:
            c.execute('INSERT INTO trades VALUES(1,?,?,?,?,?,?,?,?)',('SyntheticDiag',pair,kw['enter_tag'],1,0,o['filled'],str(price),str(stake)))
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)',(o['id'],1,pair,'buy',o['filled'],o['amount'],o['status'],int(o['status']=='open'),self.now.isoformat()))
        return True
    def exit(self,trade,limit,exit_check,**kw):
        o=self.create(self.exchange,pair=trade.pair,ordertype='market',side='sell',amount=float(trade.amount),rate=limit,leverage=1,reduceOnly=True)
        remaining=Decimal(str(trade.amount))-Decimal(o['filled'])
        with closing(sqlite3.connect(self.tradedb)) as c,c:
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)',(o['id'],trade.id,trade.pair,'sell',o['filled'],o['amount'],o['status'],0,self.now.isoformat()))
            c.execute('UPDATE trades SET amount=?,is_open=? WHERE id=?',(str(remaining),int(remaining>0),trade.id))
        return True
    def cancel(self,trade,raw,obj,reason,replacing=False):
        with closing(sqlite3.connect(self.tradedb)) as c,c:c.execute("UPDATE orders SET status='canceled',ft_is_open=0 WHERE order_id=?",(obj.order_id,))
        return False
    def enable(self):publish(self.cfg,self.control/'daily_enable.json',enabled=True,owner_confirm=True,now=NOW-timedelta(seconds=1))
    def disable(self):publish(self.cfg,self.control/'daily_enable.json',enabled=False,now=self.now)
    def step(self,seconds=0):
        self.now=NOW+timedelta(seconds=seconds);self.gate();return self.runtime.step()
    def bind(self):self.runtime.journal.attach_snapshot(self.collect(self.state,self.binding))
    def complete_entry(self):self.enable();self.step();self.bind()

    def test_default_off_has_no_order_and_no_second_bot(self):
        self.assertEqual(self.step()['status'],'TEST_DISABLED');self.assertEqual(self.exchange.calls,[])
        self.assertIs(self.runtime.writer.bot,self.bot)
    def test_full_cycle_calls_original_entry_exit_and_uses_returned_UUID(self):
        self.complete_entry();first=self.runtime.controller.status()['cycles'][0]
        result=self.step(121);self.assertEqual(result['status'],'EXIT_INTENT');self.bind()
        result=self.step(122);self.assertEqual(result['status'],'COMPLETE')
        self.assertEqual(len(self.exchange.calls),2);self.assertTrue(self.exchange.calls[-1]['reduceOnly'])
        self.assertTrue(result['entry_order_id'].startswith('dry_run_'));self.assertEqual(self.runtime.controller.status()['reservations'],[])
        self.assertLessEqual(Decimal(first['request']['notional']),50)
    def test_duplicate_trigger_and_restart_never_calls_original_entry_twice(self):
        self.complete_entry();self.step(1);self.runtime=self.new_runtime();self.attach();self.step(2)
        self.assertEqual(len(self.exchange.calls),1)
    def test_unknown_after_original_create_no_id_never_resubmits_after_restart(self):
        self.exchange.entry_fault=True;self.enable();self.step();self.runtime=self.new_runtime();self.attach()
        result=self.step(10);self.assertEqual(result['status'],'UNKNOWN_ENTRY_NO_RESUBMIT');self.assertEqual(len(self.exchange.calls),1)
        self.assertEqual(len(self.runtime.controller.status()['reservations']),1)
    def test_disconnect_observation_never_clears_reserve_or_posts(self):
        self.complete_entry();self.runtime.writer.collect=lambda *_:(_ for _ in ()).throw(ConnectionError('SYNTHETIC'))
        out=self.runtime.step();self.assertEqual(out['observation'],'UNKNOWN');self.assertEqual(len(self.exchange.calls),1)
        self.assertEqual(len(self.runtime.controller.status()['reservations']),1)
    def test_disable_filled_position_still_exits_then_reconciles(self):
        self.complete_entry();self.disable();self.step(1);self.bind();out=self.step(2)
        self.assertEqual(out['status'],'COMPLETE');self.assertFalse(self.runtime.controller.status()['state']['enabled'])
        self.assertTrue(self.exchange.calls[-1]['reduceOnly'])
    def test_partial_entry_cancel_uses_exact_native_order_and_exits_only_fill(self):
        self.exchange.entry_fraction=Decimal('0.5');self.exchange.entry_open=True;self.complete_entry()
        self.exchange.fetch_order=lambda oid,pair:dict(id=oid,status='open',filled='.0045')
        self.disable();out=self.step(1);self.assertEqual(out['status'],'CANCEL_PENDING_RECONCILIATION')
        out=self.step(2);self.assertEqual(out['status'],'EXIT_INTENT');self.bind();self.assertEqual(self.step(3)['status'],'COMPLETE')
        self.assertEqual(self.exchange.calls[-1]['amount'],.0045)
    def test_terminal_partial_exit_reconciles_then_exact_remaining_child(self):
        self.complete_entry();self.exchange.exit_fraction=Decimal('0.5');self.step(121);self.bind()
        self.exchange.exit_fraction=1;self.step(122);self.bind();out=self.step(123)
        self.assertEqual(out['status'],'COMPLETE');self.assertEqual(len(self.exchange.calls),3)
        self.assertEqual(self.exchange.calls[-1]['amount'],.0045)
        self.assertEqual(len(self.runtime.writer.last['orders'][out['exit_id']]['order_ids']),2)
    def test_unknown_exit_child_never_advances_sequence_or_resends(self):
        self.complete_entry();original=self.bot.execute_trade_exit
        self.bot.execute_trade_exit=lambda *a,**k:(_ for _ in ()).throw(TimeoutError('SYNTHETIC_BEFORE_RETURN'))
        self.step(121);self.bot.execute_trade_exit=original
        self.assertEqual(self.step(122)['status'],'EXIT_UNKNOWN_NO_RESUBMIT');self.assertEqual(len(self.exchange.calls),1)
    def test_disable_race_at_final_create_denies_before_original(self):
        self.enable();self.runtime.sync_command()
        original=self.bot.execute_entry
        def disable_then_create(*a,**k):self.disable();return original(*a,**k)
        self.bot.execute_entry=disable_then_create;result=self.step()
        self.assertEqual(self.exchange.calls,[])
        self.assertEqual(result['status'],'REJECTED');self.assertEqual(result['diagnostic_cycles'],0)
        self.assertEqual(self.runtime.controller.status()['reservations'],[])
        self.assertEqual(self.runtime.journal.lookup(result['entry_id'])['state'],'NO_CREATE')
    def test_disable_before_writer_authorization_has_absent_intent_and_next_day_can_run(self):
        self.enable();original=self.runtime.writer.enter_once
        def disable_then_enter(**kw):self.disable();return original(**kw)
        self.runtime.writer.enter_once=disable_then_enter
        result=self.step();self.assertEqual(result['status'],'REJECTED');self.assertEqual(self.exchange.calls,[])
        self.assertIsNone(self.runtime.journal.lookup(result['entry_id']))
        self.assertEqual(self.runtime.controller.status()['reservations'],[])
        self.runtime.writer.enter_once=original
        self.now=NOW+timedelta(days=1,seconds=-1)
        publish(self.cfg,self.control/'daily_enable.json',enabled=True,owner_confirm=True,now=self.now)
        result=self.step(86400);self.assertEqual(result['status'],'ENTRY_INTENT');self.assertEqual(len(self.exchange.calls),1)
    def test_busy_final_command_lock_is_confirmed_no_create_not_permanent_unknown(self):
        self.enable();original=self.bot.execute_entry
        def busy_then_create(*a,**kw):
            fd=os.open(self.control/'daily_enable.lock',os.O_RDONLY)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                return original(*a,**kw)
            finally:os.close(fd)
        self.bot.execute_entry=busy_then_create
        result=self.step();self.assertEqual(result['status'],'REJECTED');self.assertEqual(self.exchange.calls,[])
        self.assertIn('FINAL_COMMAND_LOCK_BUSY',result['reason'])
        self.assertEqual(self.runtime.controller.status()['reservations'],[])
    def test_create_attempted_unknown_cannot_be_turned_into_no_create_or_release(self):
        self.exchange.entry_fault=True;self.enable();result=self.step();request=result['entry_id']
        self.assertFalse(self.runtime.prove_no_create(request,'FINAL_ENTRY_GATE_BEFORE_CREATE'))
        self.assertEqual(self.runtime.journal.lookup(request)['state'],'CREATE_ATTEMPTED')
        self.assertEqual(len(self.runtime.controller.status()['reservations']),1)
    def test_natural_exposure_respects_daily_shared_reservation(self):
        self.complete_entry()
        with self.assertRaisesRegex(Blocked,'shared_reservation'):
            self.create(self.exchange,pair=PAIR,ordertype='market',side='buy',amount=.009,rate=2400,leverage=1)
    def test_no_false_DEFAULTS_Paper_or_live_backend_observation(self):
        self.complete_entry();view=self.runtime.writer.last
        self.assertEqual(view['execution_path'],'FREQTRADE_NATIVE')
        with closing(sqlite3.connect(self.db)) as c:
            self.assertNotIn('paper_state',{r[0] for r in c.execute('SELECT name FROM sqlite_schema')})
        altered=deepcopy(self.cfg);altered['mode']='LIVE'
        live_command=publish(altered,self.control/'live.json',enabled=True,owner_confirm=True,now=NOW)
        self.assertEqual(live_command['mode'],'LIVE');self.assertFalse(live_command['order_sent'])
    def test_enable_exact_slot_only_next_future_day_and_no_catchup(self):
        x=command(self.cfg,True,NOW);self.assertEqual(x['next_slot'],'2026-10-25T00:00:00Z')
        publish(self.cfg,self.control/'daily_enable.json',enabled=True,owner_confirm=True,now=NOW)
        self.assertEqual(self.step()['status'],'WAIT_NEXT_SLOT');self.assertEqual(self.exchange.calls,[])
    def test_expiry_denies_new_but_stock_exit_runs(self):
        self.complete_entry();self.now=datetime(2026,10,31,tzinfo=timezone.utc);self.gate()
        out=self.runtime.step();self.assertEqual(out['status'],'EXIT_INTENT');self.bind();self.gate()
        self.assertEqual(self.runtime.step()['status'],'COMPLETE')
    def test_ETH_known_incompatible_falls_back_only_if_BNB_signed(self):
        self.exchange.markets[PAIR]['contractSize']=10;self.enable();out=self.step()
        self.assertEqual(out['pair'],BNB);self.assertEqual(len(self.exchange.calls),1)
    def test_stale_ETH_quote_or_insufficient_funds_never_falls_back(self):
        self.runtime.writer.quotes=lambda pairs:{p:dict(mark=2400,observed_at=(NOW-timedelta(seconds=30)).isoformat(),raw_sha256='f'*64) for p in pairs}
        self.enable();self.step();self.assertEqual(self.exchange.calls,[])
        self.runtime.writer.quotes=self.quotes;self.exchange.available=0;out=self.step(1);self.assertEqual(self.exchange.calls,[])
        self.assertEqual(out['status'],'SKIPPED');self.assertEqual(out['reason'],'native_available_funds_insufficient')
    def test_missing_hash_or_wrong_mode_refuses_before_journal_write(self):
        before=self.db.read_bytes()
        with self.assertRaisesRegex(Blocked,'before_write'):
            DailyNativeRuntime(self.cfg,{**self.binding,'daily_config_sha256':'b'*64},self.guard,self.lock)
        self.assertEqual(self.db.read_bytes(),before)
    def test_no_opt_in_is_pure_noop(self):
        self.assertIsNone(prepare_test_bridge({},None,None))
    def test_explicit_role_is_required_before_control_tables_are_changed(self):
        before=self.db.read_bytes();binding=dict(self.binding);binding.pop('daily_execution_role')
        with self.assertRaisesRegex(Blocked,'explicit_daily_diagnostic_role'):
            DailyNativeRuntime(self.cfg,binding,self.guard,self.lock)
        self.assertEqual(self.db.read_bytes(),before)
    def test_bootstrap_noopt_preserves_native_signals_but_daily_role_runs_stock_management_only(self):
        from executor import freqtrade_bootstrap as boot
        from types import ModuleType
        for daily_enabled in (False,True):
            class Bot:
                def __init__(self,config):pass
                def process(self):
                    self.managed+=1
                    if self.state=='RUNNING':self.natural_entries+=1
                def execute_entry(self,*a,**k):return True
                def execute_trade_exit(self,*a,**k):return True
                def get_valid_enter_price_and_stake(self,*a,**k):return 2400,20,1
            class Exchange(SyntheticExchange):pass
            pkg=ModuleType('freqtrade');pkg.__version__='2026.9'
            botmod=ModuleType('freqtrade.freqtradebot');botmod.FreqtradeBot=Bot
            exchmod=ModuleType('freqtrade.exchange');exchmod.Exchange=Exchange;exchmod.timeframe_to_seconds=lambda _:60
            enums=ModuleType('freqtrade.enums');enums.State=NS(RUNNING='RUNNING',PAUSED='PAUSED')
            errors=ModuleType('freqtrade.exceptions');errors.DependencyException=RuntimeError
            daily=NS(step=lambda:dict(status='TEST_DISABLED'),journal=NS(config_sha256='d'*64)) if daily_enabled else None
            with patch.dict(sys.modules,{'freqtrade':pkg,'freqtrade.freqtradebot':botmod,'freqtrade.exchange':exchmod,
                                       'freqtrade.enums':enums,'freqtrade.exceptions':errors}),\
                 patch.object(boot,'atomic',lambda *a:None),patch.object(boot,'process_start_ticks',lambda:123):
                boot.install_hooks(self.binding,self.guard,daily=daily)
                bot=object.__new__(Bot);bot.state='RUNNING';bot.managed=0;bot.natural_entries=0
                bot.process()
                self.assertEqual(bot.managed,1)
                self.assertEqual(bot.natural_entries,0 if daily_enabled else 1)
    def test_unheld_original_lock_and_replaced_lock_refuse(self):
        fcntl.flock(self.lock,fcntl.LOCK_UN)
        with self.assertRaisesRegex(Blocked,'not_held'):self.runtime.lease.verify()
        fcntl.flock(self.lock,fcntl.LOCK_EX)
        (self.state/'worker.lock').rename(self.state/'old.lock');(self.state/'worker.lock').write_text('')
        with self.assertRaisesRegex(Blocked,'lock_path'):self.runtime.lease.verify()
    def test_control_no_overwrite_unknown_symlink_fifo_hardlink_and_umask(self):
        path=self.control/'daily_enable.json';path.write_text('{}');before=path.read_bytes()
        with self.assertRaises(Blocked):self.enable()
        self.assertEqual(path.read_bytes(),before);path.unlink()
        target=self.control/'target';target.write_text('OWNER ORIGINAL');path.symlink_to(target)
        with self.assertRaises(OSError):self.enable()
        self.assertEqual(target.read_text(),'OWNER ORIGINAL');path.unlink()
        os.mkfifo(path)
        with self.assertRaises(Blocked):self.enable()
        path.unlink();os.link(target,path)
        with self.assertRaises(Blocked):self.enable()
        self.assertEqual(target.read_text(),'OWNER ORIGINAL');path.unlink()
        previous=os.umask(0o077)
        try:self.enable()
        finally:os.umask(previous)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o444)
        self.assertEqual(stat.S_IMODE(path.with_suffix('.lock').stat().st_mode),0o444)
    def test_wrong_native_credential_field_is_rejected_without_reading_value(self):
        self.bot.exchange._config['exchange']={'key':'SYNTHETIC_NOT_A_REAL_KEY'}
        with self.assertRaisesRegex(Blocked,'single_environment_bound_bot'):self.attach()
    def test_repeated_enable_preserves_original_command_slot(self):
        self.enable()
        path=self.control/'daily_enable.json';first=read_protected(path,owner=os.getuid())
        publish(self.cfg,path,enabled=True,owner_confirm=True,now=NOW)
        self.assertEqual(read_protected(path,owner=os.getuid()),first)
    def test_native_automatic_exit_is_bound_before_original_and_does_not_deadlock_exit_lock(self):
        self.complete_entry();trade=self.trade_get(1)
        def original(bot,trade,limit,check,**kw):return self.exit(trade,limit,check,**kw)
        with self.bot._exit_lock:
            result=self.runtime.managed_exit(original,self.bot,trade,2400,'SYNTHETIC_NATIVE_STOPLOSS')
        self.assertTrue(result);self.bind();self.assertEqual(self.step(1)['status'],'COMPLETE')
        self.assertEqual(len(self.exchange.calls),2)
    def test_native_automatic_unknown_exit_is_not_called_again(self):
        self.complete_entry();trade=self.trade_get(1);calls=[]
        def unknown(*a,**k):calls.append('SYNTHETIC_NATIVE_EXIT');raise TimeoutError()
        self.assertFalse(self.runtime.managed_exit(unknown,self.bot,trade,2400,'SYNTHETIC'))
        self.assertFalse(self.runtime.managed_exit(unknown,self.bot,trade,2400,'SYNTHETIC'))
        self.assertEqual(len(calls),1)
    def test_minimum_within_rate_cap_but_above_native_worst_fill_cap_is_incompatible(self):
        self.exchange.get_min_pair_stake_amount=lambda *a:49
        self.enable();out=self.step()
        self.assertEqual(out['status'],'SKIPPED');self.assertEqual(self.exchange.calls,[])
    def test_unknown_open_native_exit_blocks_reconciled_completion_and_next_exposure(self):
        self.complete_entry();self.step(121);self.bind()
        with closing(sqlite3.connect(self.tradedb)) as c,c:
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)',('dry_run_UNKNOWN',1,PAIR,'sell','0','.001','open',1,self.now.isoformat()))
        out=self.step(122)
        self.assertNotEqual(out['status'],'COMPLETE');self.assertEqual(len(self.runtime.controller.status()['reservations']),1)
    def test_real_process_lock_excludes_disable_through_original_create_return(self):
        probe="""import fcntl,os,sys
f=os.open(sys.argv[1],os.O_RDONLY)
try:
 fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
except BlockingIOError:
 sys.exit(77)
finally:
 os.close(f)
"""
        observed=[]
        def original(exchange,**kwargs):
            r=subprocess.run([sys.executable,'-B','-c',probe,str(self.control/'daily_enable.lock')],capture_output=True,timeout=5)
            observed.append(r.returncode)
            return SyntheticExchange.create_order(exchange,**kwargs)
        self.create=self.runtime.journal.wrap_create_order(original)
        self.complete_entry();self.assertEqual(observed,[77])
        r=subprocess.run([sys.executable,'-B','-c',probe,str(self.control/'daily_enable.lock')],capture_output=True,timeout=5)
        self.assertEqual(r.returncode,0)
    def test_unknown_market_flags_and_units_never_fall_back(self):
        self.enable()
        for field in ('active','linear','contractSize'):
            original=self.exchange.markets[PAIR][field]
            self.exchange.markets[PAIR][field]=None
            result=self.step()
            self.assertEqual(result['observation'],'UNKNOWN');self.assertEqual(self.exchange.calls,[])
            self.exchange.markets[PAIR][field]=original
    def test_input_builder_explicit_low_UID_modes_under_umask0077_and_no_overwrite(self):
        from tools import build_input_support as builder
        src=self.root/'SYNTHETIC_SOURCE';src.mkdir()
        for relative,names in builder.SELECT.items():
            p=src/relative;p.parent.mkdir(parents=True,exist_ok=True)
            raw=''.join('def '+name+'(*a):\n    return None\n\n' for name in names).encode()
            p.write_bytes(raw)
        for name in ('__init__.py','daily_probe_ctl.py','daily_native_intents.py','daily_native_bridge.py',
                     'account_native_client.py','account_native_ordinary.py','execution_environment.py'):
            (src/'executor'/name).write_bytes((HERE/'executor'/name).read_bytes())
        out=self.root/'input_support';previous=os.umask(0o077)
        try:
            builder.build(src,out)
        finally:os.umask(previous)
        self.assertEqual(stat.S_IMODE(out.stat().st_mode),0o755)
        self.assertEqual(stat.S_IMODE((out/'executor').stat().st_mode),0o755)
        for p in out.rglob('*'):
            if p.is_file():self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o444)
        before={str(p):p.read_bytes() for p in out.rglob('*') if p.is_file()}
        with self.assertRaisesRegex(ValueError,'new_staging'):builder.build(src,out)
        self.assertEqual({str(p):p.read_bytes() for p in out.rglob('*') if p.is_file()},before)
    def test_real_collector_rejects_inconsistent_filled_position(self):
        self.complete_entry()
        with closing(sqlite3.connect(self.tradedb)) as c,c:c.execute("UPDATE trades SET amount='999'")
        with self.assertRaisesRegex(ValueError,'filled_position_mismatch'):self.collect(self.state,self.binding)


if __name__=='__main__':unittest.main(verbosity=2)
