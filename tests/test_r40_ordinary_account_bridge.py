"""Exercise original bootstrap hooks/SQLite/collector, synthetic FT/exchange only."""
from contextlib import closing
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import fcntl,gc,json,os,sqlite3,sys,tempfile,types,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from uuid import uuid4
from executor import freqtrade_bootstrap as boot
from executor.account_native_ordinary import OrdinaryAccount
from executor.account_native_root import NativeAccountRoot
from executor.account_native_client import atomic
from executor.account_gate_v1 import encoded,digest,GateError
from executor.freqtrade_supervisor import collect_native,risk_control
from executor.freqtrade_consumer import Consumer,_ClosingConnection
from producer.contract_v1 import ContractError

NOW=datetime(2026,10,24,tzinfo=timezone.utc);PAIR='ETH/USDT:USDT'

class OrdinaryBridge(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]);self.root=Path(self.tmp.name).resolve()
        self.base=self.root/('a'*64);self.state=self.base/'state';self.state.mkdir(parents=True,mode=0o700)
        self.control=self.base/'control';self.control.mkdir(mode=0o700)
        self.now=NOW;self.signal_at=NOW;self.last=None
        scope=dict(environment='TEST',exchange='binance',account_id='SYNTHETIC_SHARED',source_commit='b'*40,
            signal_ttl_seconds=60,legacy_run_ids=[],schema_version=1,run_id='dry-'+'a'*32,
            package_sha256='a'*64,max_order_notional='50',leverage='1',
            adapter_status='TEST_NATIVE_SHARED_BRIDGE_V2',entry_mode='STRATEGY',live_enabled=False)
        self.record=dict(run_id=scope['run_id'],package_sha256='a'*64,mode='DRYRUN',strategy_class='SyntheticShortTest',
            expires_at='2026-11-01T00:00:00Z',pairs=[PAIR],leverage_max=1,account_execution_role='ORIGINAL_STRATEGY',
            account_gate_scope=scope,account_gate_config_sha256=digest(scope))
        self.consumer=NS(directory=self.root,db=self.root/'consumer.sqlite3')
        self.consumer.connect=lambda:sqlite3.connect(self.consumer.db,factory=_ClosingConnection)
        self.consumer._authoritative=lambda record:record  # prepared-input fixture; not runtime/source proof
        with sqlite3.connect(self.consumer.db) as c:
            c.executescript('CREATE TABLE runs(digest TEXT PRIMARY KEY,run_id TEXT,status TEXT,prepared_at TEXT,record BLOB);CREATE TABLE order_events(event_id TEXT PRIMARY KEY,run_id TEXT,body BLOB);')
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',('a'*64,self.record['run_id'],'RUNNING',NOW.isoformat(),encoded(self.record).encode()))
        self.consumer.db.chmod(0o600)
        self.db=self.state/'trades.dryrun.sqlite'
        with sqlite3.connect(self.db) as c:
            c.executescript('''CREATE TABLE trades(id INTEGER PRIMARY KEY,strategy TEXT,pair TEXT,enter_tag TEXT,is_open INTEGER,is_short INTEGER,amount TEXT,open_rate TEXT,stake_amount TEXT,leverage TEXT DEFAULT '1',fee_open TEXT DEFAULT '0.0005',fee_close TEXT DEFAULT '0.0005',funding_fees TEXT DEFAULT '0',realized_profit TEXT DEFAULT '0',close_profit_abs TEXT DEFAULT '0',open_date TEXT,close_date TEXT);
            CREATE TABLE orders(order_id TEXT PRIMARY KEY,ft_trade_id INTEGER,ft_pair TEXT,ft_order_side TEXT,filled TEXT,amount TEXT,status TEXT,ft_is_open INTEGER,order_date TEXT);''')
        self.guard=boot.EntryGuard(self.record,self.control/'entry_gate.json',self.state)
        allow=self.guard.allow;self.guard.allow=lambda **kw:allow(now=self.now)
        self.lock=open(self.state/'worker.lock','a');fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        self.ordinary=OrdinaryAccount(self.record,self.guard,self.lock,control_owner=os.getuid(),clock=lambda:self.now)
        self.peer=NativeAccountRoot(self.consumer,self.record,worker_uid=os.getuid(),clock=lambda:self.now)
        owner=self
        class Exchange:
            def __init__(self):self._config={'dry_run':True};self.calls=[];self.fault=False;self.fill=1;self.pending=False;self.cache={}
            def amount_to_precision(self,pair,amount):return float(Decimal(str(amount)).quantize(Decimal('.001'),rounding='ROUND_DOWN'))
            def create_order(self,*,pair,ordertype,side,amount,rate,leverage,time_in_force='GTC',reduceOnly=False,initial_order=True):
                self.calls.append(dict(pair=pair,side=side,amount=amount,rate=rate,reduceOnly=reduceOnly))
                if self.fault and not reduceOnly:raise TimeoutError('SYNTHETIC_UNKNOWN_AFTER_ATTEMPT')
                out=dict(id='dry_run_'+str(uuid4()),symbol=pair,side=side,filled=str(Decimal(str(amount))*Decimal(str(self.fill))),amount=str(amount),remaining=str(Decimal(str(amount))*(1-Decimal(str(self.fill)))),status='open' if self.pending and not reduceOnly else 'closed')
                self.cache[out['id']]=out;return out
            def fetch_dry_run_order(self,order_id):return self.cache[order_id]
            def cancel_order(self,order_id,pair,params=None):
                out=self.fetch_dry_run_order(order_id);out.update(status='canceled',filled=0.0,remaining=out['amount']);return out
        class Bot:
            def __init__(self,config):pass
            def process(self):self.management_ticks+=1
            def get_valid_enter_price_and_stake(self,*args,**kwargs):return 2400,24,1
            def execute_entry(self,pair,stake_amount,price=None,**kw):
                if self.return_false:return False
                out=self.exchange.create_order(pair=pair,ordertype='market',side='buy',amount=stake_amount/price,rate=price,leverage=1)
                with sqlite3.connect(owner.db) as c:
                    tid=c.execute('SELECT COALESCE(MAX(id),0)+1 FROM trades').fetchone()[0]
                    c.execute('INSERT INTO trades(id,strategy,pair,enter_tag,is_open,is_short,amount,open_rate,stake_amount,open_date) VALUES(?,?,?,?,1,0,?,?,?,?)',
                        (tid,owner.record['strategy_class'],pair,kw.get('enter_tag'),out['filled'],str(price),str(stake_amount),owner.now.isoformat()))
                    c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)',(out['id'],tid,pair,'buy',out['filled'],out['amount'],out['status'],int(out['status']=='open'),owner.now.isoformat()))
                return True
            def execute_trade_exit(self,trade,limit,exit_check,**kw):
                out=self.exchange.create_order(pair=trade.pair,ordertype='market',side='sell',amount=float(trade.amount),rate=limit,leverage=1,reduceOnly=True,initial_order=False)
                remaining=Decimal(trade.amount)-Decimal(out['filled'])
                with sqlite3.connect(owner.db) as c:
                    c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)',(out['id'],trade.id,trade.pair,'sell',out['filled'],out['amount'],out['status'],0,owner.now.isoformat()))
                    c.execute('UPDATE trades SET amount=?,is_open=?,close_date=? WHERE id=?',(str(remaining),int(remaining>0),owner.now.isoformat(),trade.id))
                return True
        self.exchange=Exchange();self.bot=Bot({});self.bot.exchange=self.exchange;self.bot.return_false=False;self.bot.management_ticks=0
        self.bot.strategy=NS(timeframe='1m');self.bot.dataprovider=NS(get_analyzed_dataframe=lambda *_:(NS(empty=False,iloc=[{'date':NS(to_pydatetime=lambda:self.signal_at-timedelta(minutes=1))}]),None))
        modules={n:types.ModuleType(n) for n in ('freqtrade','freqtrade.freqtradebot','freqtrade.exchange','freqtrade.enums','freqtrade.exceptions','freqtrade.persistence')}
        modules['freqtrade'].__version__='2026.9';modules['freqtrade.freqtradebot'].FreqtradeBot=Bot
        modules['freqtrade.exchange'].Exchange=Exchange;modules['freqtrade.exchange'].timeframe_to_seconds=lambda _:60
        modules['freqtrade.enums'].State=NS(RUNNING='RUNNING',PAUSED='PAUSED')
        modules['freqtrade.exceptions'].DependencyException=type('DependencyException',(Exception,),{})
        modules['freqtrade.persistence'].Trade=NS(get_open_trades=lambda:self.trades(open_only=True))
        self.mods=patch.dict(sys.modules,modules);self.mods.start()
        native_atomic=boot.atomic
        self.atomic=patch.object(boot,'atomic',lambda path,v:native_atomic(self.state/Path(path).name,v));self.atomic.start()
        self.ticks=patch.object(boot,'process_start_ticks',return_value=123456);self.ticks.start()
        boot.install_hooks(self.record,self.guard,ordinary=self.ordinary)
        self.poll()
    def tearDown(self):self.ticks.stop();self.atomic.stop();self.mods.stop();self.lock.close();self.tmp.cleanup()

    @unittest.skipUnless(Path('/proc/self/fd').is_dir(), 'Linux descriptor readback')
    def test_frozen_request_closes_database_on_each_callback(self):
        timestamp = self.signal_at.isoformat()
        _, client = self.ordinary.entry_identity(PAIR, timestamp, 'long')
        body = self.ordinary.account.expected(client, timestamp, PAIR)
        with self.ordinary.tx() as db:
            db.execute("INSERT INTO account_native_requests VALUES(?,?,'REQUESTED',NULL,'WAIT_ROOT')",
                       (client, encoded(body)))

        def journal_descriptors():
            return sum(Path(os.readlink(fd)) == self.guard.db
                       for fd in Path('/proc/self/fd').iterdir() if fd.exists())

        restore_gc = gc.isenabled()
        gc.disable()
        try:
            before = journal_descriptors()
            for _ in range(100):
                row = self.ordinary.frozen_request(PAIR, timestamp, 'long')
                self.assertEqual((row['phase'], row['body']), ('REQUESTED', body))
            self.assertEqual(journal_descriptors(), before)
        finally:
            if restore_gc:
                gc.enable()
            gc.collect()

    def test_legacy_short_is_refused_before_request_or_order(self):
        with sqlite3.connect(self.guard.db) as c:
            before=c.execute('SELECT COUNT(*) FROM account_native_requests').fetchone()[0]
        allowed,reason,_=self.ordinary.begin_entry(PAIR,self.signal_at.isoformat(),'short')
        self.assertFalse(allowed);self.assertEqual(reason,'ordinary_direction_not_authorized')
        with sqlite3.connect(self.guard.db) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM account_native_requests').fetchone()[0],before)
        self.assertEqual(self.exchange.calls,[])
    def trades(self,open_only=False):
        with closing(sqlite3.connect(self.db)) as c:
            c.row_factory=sqlite3.Row
            # Synthetic ORM hydration, including the native order relationship.
            trades=[]
            for row in c.execute('SELECT * FROM trades'+(' WHERE is_open=1' if open_only else '')):
                trade=NS(**dict(row));self.assertIn(trade.is_open,(0,1));self.assertIn(trade.is_short,(0,1))
                trade.is_open=bool(trade.is_open);trade.is_short=bool(trade.is_short)
                trade.entry_side='sell' if trade.is_short else 'buy'
                trade.exit_side='buy' if trade.is_short else 'sell'
                trade.orders=[]
                for order_row in c.execute('SELECT * FROM orders WHERE ft_trade_id=?',(trade.id,)):
                    order=NS(**dict(order_row));self.assertIn(order.ft_is_open,(0,1))
                    order.ft_is_open=bool(order.ft_is_open);trade.orders.append(order)
                trades.append(trade)
            return trades
    def quotes(self,pairs):return {p:dict(mark='2400',observed_at=self.now.isoformat().replace('+00:00','Z'),raw_sha256='f'*64) for p in pairs}
    def poll(self):
        snapshot=collect_native(self.state,self.record);view=risk_control(snapshot,self.quotes([PAIR]),self.record,self.last,now=self.now);self.last=view
        for e in snapshot['events']:
            Consumer.bind_order(self.consumer,self.record,pair=e['pair'],order_id=e['order_id'],trade_id=e['trade_id'],
                status=e['status'],signal_at=e['signal_at'],order_at=e['order_at'].replace('+00:00','Z'),snapshot_sha256=e['snapshot_sha256'])
        account=self.peer.update(snapshot,view,self.quotes)
        atomic(self.control/'entry_gate.json',{**view,'account_gate':account},mode=0o444)
        return account
    def enter(self):return self.bot.execute_entry(PAIR,24,2400,enter_tag='FROZEN_STRATEGY_ORIGINAL_TAG')
    def filled(self):
        self.assertFalse(self.enter());self.poll();self.assertTrue(self.enter());self.now+=timedelta(seconds=1);self.poll()
    def local(self):
        with sqlite3.connect(self.guard.db) as c:return c.execute('SELECT client_id,phase,order_id FROM account_native_requests').fetchall()
    def roots(self):
        with sqlite3.connect(self.consumer.db) as c:return c.execute('SELECT state,order_id FROM account_gate_intents').fetchall()
    def test_wait_precedes_original_signal_reservation_and_tag_unchanged(self):
        self.assertFalse(self.enter())
        with sqlite3.connect(self.guard.db) as c:self.assertEqual(c.execute('SELECT count(*) FROM signals').fetchone()[0],0)
        self.assertEqual(self.exchange.calls,[]);self.poll();self.assertTrue(self.enter());self.now+=timedelta(seconds=1);self.poll()
        self.assertEqual(self.trades()[0].enter_tag,'FROZEN_STRATEGY_ORIGINAL_TAG')
        self.assertEqual(self.roots()[0][0],'ORDER_KNOWN');self.assertEqual(self.roots()[0][1],self.local()[0][2])
    def test_duplicate_signal_and_worker_restart_do_not_duplicate_create(self):
        self.filled();self.assertFalse(self.enter())
        self.ordinary.account=type(self.ordinary.account)(self.record,self.guard,control_owner=os.getuid(),clock=lambda:self.now)
        self.assertFalse(self.enter());self.assertEqual(len(self.exchange.calls),1)
    def test_unknown_create_keeps_reserve_after_TTL_and_blocks_daily_scope(self):
        self.assertFalse(self.enter());self.poll();self.exchange.fault=True
        with self.assertRaises(TimeoutError):self.enter()
        self.now+=timedelta(seconds=121);self.ordinary.expire_precreate();self.poll()
        self.assertEqual(self.local()[0][1],'UNKNOWN');self.assertEqual(self.roots()[0][0],'UNKNOWN')
        from executor.account_gate_v1 import AccountGate,POLICY
        other=dict(self.record,run_id='dry-'+'b'*32,package_sha256='b'*64,strategy_class='SyntheticDaily')
        with sqlite3.connect(self.consumer.db) as c:c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',('b'*64,other['run_id'],'RUNNING',self.now.isoformat(),encoded(other)))
        gate=AccountGate(self.consumer.db,environment='TEST',exchange='binance',account_id='SYNTHETIC_SHARED',policy=POLICY,clock=lambda:self.now)
        intent=self.ordinary.account.expected('qf-daily-other',self.now.isoformat().replace('+00:00','Z'),PAIR)
        intent.update(run_id=other['run_id'],package_sha256=other['package_sha256'],strategy_id=other['strategy_class'])
        self.assertEqual(gate.reserve_intent(intent)['reason'],'EXECUTION_SLOT_FULL');self.assertEqual(len(self.exchange.calls),1)
    def test_exit_runs_with_missing_permit_and_closed_new_entry_gate(self):
        self.filled();(self.control/'account_permit.json').unlink();gate=json.loads((self.control/'entry_gate.json').read_bytes());gate['new_entries_allowed']=False
        atomic(self.control/'entry_gate.json',gate,mode=0o444)
        self.now+=timedelta(seconds=121);self.bot.process();self.assertEqual(self.bot.state,'PAUSED');self.assertEqual(self.bot.management_ticks,1)
        self.bot.execute_trade_exit(self.trades()[0],2400,None);self.poll()
        self.assertEqual(self.roots()[0][0],'SETTLED');self.assertTrue(self.exchange.calls[-1]['reduceOnly'])
    def test_original_false_before_create_has_explicit_no_create_settlement(self):
        self.assertFalse(self.enter());self.poll();self.bot.return_false=True;self.assertFalse(self.enter());self.poll()
        self.assertEqual(self.local()[0][1],'ABORTED_BEFORE_CREATE');self.assertEqual(self.roots()[0][0],'NO_CREATE');self.assertEqual(self.exchange.calls,[])
    def test_changed_signal_cannot_refresh_old_TTL(self):
        self.assertFalse(self.enter());self.poll();old=self.local()[0][0];self.now+=timedelta(seconds=61)
        self.assertFalse(self.enter());self.poll();self.assertEqual(self.local()[0][0],old)
        self.assertEqual(self.roots()[0][0],'NO_CREATE');self.assertEqual(self.exchange.calls,[])
    def test_request_file_before_local_commit_waits_without_run_demotion(self):
        body=self.ordinary.account.expected('qf-notcommitted',NOW.isoformat().replace('+00:00','Z'),PAIR)
        atomic(self.state/'account_request.json',{'schema_version':1,'intent':body})
        self.assertEqual(self.poll()['permit_state'],'WAIT_LOCAL_COMMIT')
        self.assertEqual(self.roots(),[])
        with sqlite3.connect(self.consumer.db) as c:self.assertEqual(c.execute('SELECT status FROM runs').fetchone()[0],'RUNNING')
    def test_revoked_authoritative_run_refuses_pending_original_entry(self):
        self.assertFalse(self.enter())
        with sqlite3.connect(self.consumer.db) as c:c.execute("UPDATE runs SET status='STOPPED'")
        self.poll();self.assertFalse(self.enter());self.assertEqual(self.exchange.calls,[])
    def test_ordinary_mode_does_not_create_daily_control_tables(self):
        with sqlite3.connect(self.guard.db) as c:tables={r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        self.assertEqual(tables,{'signals','order_bindings','account_native_requests','account_native_cancel_terminal'})
        self.assertEqual(self.peer.entry_mode,'STRATEGY')
    def test_missing_original_entry_context_cannot_place_order(self):
        with self.assertRaises(Exception):self.exchange.create_order(pair=PAIR,ordertype='market',side='buy',amount=.01,rate=2400,leverage=1)
        self.assertEqual(self.exchange.calls,[])
    def test_partial_exit_keeps_original_reservation(self):
        self.filled();self.exchange.fill=.5;self.bot.execute_trade_exit(self.trades()[0],2400,None);self.now+=timedelta(seconds=1);self.poll()
        self.assertEqual(self.roots()[0][0],'ORDER_KNOWN');self.assertTrue(self.trades()[0].is_open)
    def test_lost_local_UUID_recovers_only_from_original_signal_binding_and_native_ledger(self):
        self.filled()
        original=self.roots()[0][1]
        with sqlite3.connect(self.guard.db) as c:c.execute("UPDATE account_native_requests SET phase='UNKNOWN',order_id=NULL")
        self.now+=timedelta(seconds=1);self.poll()
        self.assertEqual(self.roots()[0],('ORDER_KNOWN',original));self.assertFalse(self.enter());self.assertEqual(len(self.exchange.calls),1)
    def test_unknown_original_order_missing_from_trade_database_is_not_refunded(self):
        self.filled()
        with sqlite3.connect(self.db) as c:c.execute('DELETE FROM trades');c.execute('DELETE FROM orders')
        self.now+=timedelta(seconds=1)
        with self.assertRaisesRegex(ContractError,'native_history_missing'):self.poll()
        self.assertEqual(self.roots()[0][0],'ORDER_KNOWN');self.assertEqual(self.local()[0][1],'ORDER_RETURNED')
        self.now+=timedelta(hours=1);self.ordinary.expire_precreate();self.assertEqual(self.roots()[0][0],'ORDER_KNOWN')
    def test_crash_after_local_signal_reservation_before_original_create_never_replays(self):
        self.assertFalse(self.enter());self.poll()
        signal=NOW.isoformat().replace('+00:00','Z')
        ready,key,client=self.ordinary.begin_entry(PAIR,signal,'long');self.assertTrue(ready)
        self.ordinary=OrdinaryAccount(self.record,self.guard,self.lock,control_owner=os.getuid(),clock=lambda:self.now)
        self.assertFalse(self.ordinary.begin_entry(PAIR,signal,'long')[0]);self.assertEqual(self.exchange.calls,[])
        self.now+=timedelta(seconds=61);self.ordinary.expire_precreate();self.poll()
        self.assertEqual(self.roots()[0][0],'NO_CREATE');self.assertEqual(self.exchange.calls,[])
    def test_wrong_or_stale_permit_never_reserves_original_signal(self):
        self.assertFalse(self.enter());self.poll();p=self.control/'account_permit.json';value=json.loads(p.read_bytes())
        value['package_sha256']='f'*64;atomic(p,value,mode=0o444)
        self.assertFalse(self.enter())
        with sqlite3.connect(self.guard.db) as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM signals').fetchone()[0],0)
        self.assertEqual(self.exchange.calls,[])

if __name__=='__main__':unittest.main()
