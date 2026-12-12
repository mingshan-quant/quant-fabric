"""Real worker SQLite/permit and production hooks; synthetic SDK calculation.

The separate official test uses the actual verified amd64 SDK. These offline
cases do not claim an exchange, bot initialization or a process restart.
"""
import ast
from contextvars import ContextVar
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import hashlib,json,os,sqlite3,sys,tempfile,types,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from executor import freqtrade_bootstrap as B,position_policy as P
from executor.account_native_client import WorkerPermit,atomic,h
from executor.daily_native_bridge import NativeWriter
from executor.daily_probe_ctl import Controller,encoded,stamp,Blocked

PAIR='ETH/USDT:USDT';NOW=datetime(2026,10,24,tzinfo=timezone.utc)
ROOT=Path(__file__).resolve().parents[1]

def nested(name,scope):
    tree=ast.parse((ROOT/'executor/freqtrade_bootstrap.py').read_bytes())
    node=next(n for f in tree.body if isinstance(f,ast.FunctionDef)and f.name=='install_hooks'
              for n in f.body if isinstance(n,ast.FunctionDef)and n.name==name)
    if name == 'enter':
        scope.setdefault('observed_entry_rate', B.observed_entry_rate)
        scope.setdefault('entry_book_scope', ContextVar('entry_book_fixture', default=None))
    # TEST bindings never read live rules (install_hooks sets this False off LIVE).
    scope.setdefault('live_rule_reader', False)
    scope.setdefault('rule_evaluator', None)
    scope.setdefault('position_policy', P)
    scope.setdefault('botref', [None])
    if name == 'process':
        scope.setdefault('history_prefetch_status', B.history_prefetch_status)
    exec(compile(ast.Module(body=[node],type_ignores=[]),'<production-'+name+'>','exec'),scope)
    return scope[name]

class Requested(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name).resolve()
        self.state,self.control=self.root/'state',self.root/'control';self.state.mkdir(mode=0o700);self.control.mkdir(mode=0o700)
        self.db=self.state/'entry_attempts.sqlite3'
        with sqlite3.connect(self.db)as c:c.executescript('CREATE TABLE signals(key TEXT PRIMARY KEY,at TEXT);CREATE TABLE order_bindings(pair TEXT,order_id TEXT,signal_at TEXT,kind TEXT,at TEXT);')
        scope=dict(environment='TEST',exchange='binance',account_id='DYNAMIC_REQUESTED',source_commit='b'*40,
            signal_ttl_seconds=60,legacy_run_ids=[],schema_version=1,run_id='dry-'+'a'*32,package_sha256='a'*64,
            adapter_status='TEST_NATIVE_SHARED_BRIDGE_V2',entry_mode='STRATEGY',live_enabled=False,account_policy=P.dynamic_policy())
        self.binding=dict(mode='DRYRUN',run_id=scope['run_id'],package_sha256='a'*64,strategy_class='Synthetic',pairs=[PAIR],account_gate_scope=scope)
        self.guard=NS(db=self.db,state=self.state,control=self.control/'entry_gate.json',context=ContextVar('entry',default=None),
            validate_order=lambda *a,**k:(True,'PASS'),note_order=lambda *a:None,commission_quote_for=lambda *a:None)
        self.account=WorkerPermit(self.binding,self.guard,control_owner=os.getuid(),clock=lambda:NOW)
        self.plan=dict(amount='.714',price='2400',notional='1713.600',fee_rate='.0005',ordertype='market')
        self.position=dict(amount='.714',price='2400',notional='1713.600',margin='214.200',leverage='8',policy=P.dynamic_policy())
    def row(self,client):
        with sqlite3.connect(self.db)as c:return c.execute('SELECT body,phase,order_id FROM account_native_requests WHERE client_id=?',(client,)).fetchone()
    def seed(self,client):
        with sqlite3.connect(self.db)as c:
            self.assertFalse(self.account.predispatch(c,client_id=client,slot=stamp(NOW),pair=PAIR,
                notional=self.plan['notional'],fee_rate=self.plan['fee_rate'],order_plan=self.plan,position_plan=self.position))
        return self.row(client)[0]
    def grant(self,client):
        body=json.loads(self.row(client)[0]);atomic(self.account.permit,dict(schema_version=1,state='AUTHORIZED',scope=self.account.scope,
            intent_sha256=h(body),intent_id=client,run_id=self.binding['run_id'],package_sha256=self.binding['package_sha256'],
            execution_version='b'*40,observed_at=stamp(NOW),valid_until=stamp(NOW+timedelta(seconds=10)),
            expires_at=stamp(NOW+timedelta(seconds=60)),risk_day=NOW.date().isoformat()))
    def test_ordinary_waits_up_then_same_quantity_same_id_executes_down(self):
        client='qf-same-request';raw=self.seed(client);self.grant(client);called=[];logs=[]
        def begin(pair,signal,direction,**kw):
            with sqlite3.connect(self.db)as c:
                allowed=self.account.predispatch(c,client_id=client,slot=signal,pair=pair,
                    notional=kw['notional'],fee_rate=kw['fee_rate'],order_plan=kw['order_plan'],position_plan=kw['position_plan'])
            return allowed,'same-signal',client
        ordinary=NS(frozen_request=lambda *a:dict(body=json.loads(self.row(client)[0]),phase=self.row(client)[1]),
            begin_entry=Mock(side_effect=begin),finish_entry=lambda *a:None,
            before_create=lambda kw:(self.account.before_create(client,kw)or client),
            returned=lambda key,out:self.account.returned(key,out))
        exchange=NS(_config={'dry_run':True},amount_to_precision=lambda pair,value:float(Decimal(str(value)).quantize(Decimal('.001'))))
        def original_order(exchange,**kw):called.append(kw);return {'id':'dry_run_original'}
        scope=dict(binding=self.binding,daily=None,ordinary=ordinary,guard=self.guard,Decimal=Decimal,DependencyException=RuntimeError,
            is_dynamic=P.is_dynamic,exchange_mode_matches=lambda *a:True,original_order=original_order)
        send=nested('order',scope)
        # This is SDK's published arithmetic, not an official bot substitute.
        def original_entry(bot,pair,stake,price,**kw):
            stake=P.frozen_stake(self.guard.context,stake)
            return send(exchange,pair=pair,ordertype='market',side='buy',amount=(stake/price)*kw['leverage_'],
                rate=price,leverage=kw['leverage_'],reduceOnly=False,initial_order=True)
        scope.update(original_entry=original_entry,native_plan=Mock(side_effect=AssertionError('no replan')),
            read_json=Mock(side_effect=AssertionError('no replan')),stamp=lambda:stamp(NOW),
            atomic=lambda path,value:logs.append(value),timeframe_to_seconds=lambda _:60,timedelta=timedelta,
            state_root=self.state,mini_paper=False,pending_observations=ContextVar('attempts',default=None))
        enter=nested('enter',scope)
        frame=NS(empty=False,iloc=[{'date':NS(to_pydatetime=lambda:NOW-timedelta(minutes=1))}])
        bot=NS(exchange=exchange,strategy=NS(timeframe='1m',order_types={'entry':'market'}),
            dataprovider=NS(get_analyzed_dataframe=lambda *a:(frame,None)))
        persistence=types.ModuleType('freqtrade.persistence');persistence.Trade=NS(get_open_trades=lambda:[])
        with patch.dict(sys.modules,{'freqtrade.persistence':persistence}):
            self.assertFalse(enter(bot,PAIR,0.0001,2410,ordertype='market'))
            self.assertEqual(ordinary.begin_entry.call_count,0);self.assertEqual(self.row(client),(raw,'REQUESTED',None))
            self.assertEqual(logs[-1]['state'],'WAIT_FROZEN_PLAN');self.assertEqual(called,[])
            self.assertTrue(enter(bot,PAIR,0.0001,2390,ordertype='market'))
        self.assertEqual(len(called),1);self.assertEqual(Decimal(str(called[0]['amount'])),Decimal('.714'))
        self.assertEqual(called[0]['leverage'],8);self.assertLess(Decimal(str(called[0]['amount']))*Decimal(str(called[0]['rate'])),Decimal(self.plan['notional']))
        self.assertEqual(self.row(client),(raw,'ORDER_RETURNED','dry_run_original'))
        self.assertFalse(enter(bot,PAIR,0.0001,2390,ordertype='market'));self.assertEqual(len(called),1)
    def test_worker_rejects_quantity_or_leverage_change_before_create(self):
        for field,value in [('amount','.713'),('leverage','7')]:
            client='qf-'+field;raw=self.seed(client);self.grant(client)
            with sqlite3.connect(self.db)as c:
                self.assertTrue(self.account.predispatch(c,client_id=client,slot=stamp(NOW),pair=PAIR,
                    notional=self.plan['notional'],fee_rate=self.plan['fee_rate'],order_plan=self.plan,position_plan=self.position))
            kw=dict(pair=PAIR,side='buy',amount='.714',rate='2390',leverage='8',ordertype='market',initial_order=True)
            kw[field]=value
            with self.assertRaises(Blocked):self.account.before_create(client,kw)
            self.assertEqual(self.row(client),(raw,'ARMED',None))
            with sqlite3.connect(self.db)as c:self.account.abort(c,client,'test terminal cleanup')
    def test_planning_refusal_keeps_its_code_without_entering_or_logging_arbitrary_details(self):
        logs=[]; observations=[]
        ordinary=NS(frozen_request=lambda *a:None,begin_entry=Mock())
        original=Mock()
        scope=dict(binding=self.binding,daily=None,ordinary=ordinary,guard=self.guard,
            Decimal=Decimal,is_dynamic=P.is_dynamic,read_json=lambda _: {},re=B.re,
            original_entry=original,stamp=lambda:stamp(NOW),atomic=lambda path,value:logs.append(value),
            timeframe_to_seconds=lambda _:60,timedelta=timedelta,
            state_root=self.state,mini_paper=False,
            pending_observations=ContextVar('attempts',default=observations),
            entry_observation_reason=B.entry_observation_reason,liquidation_refusal_type=P.LiquidationStopRefusal)
        frame=NS(empty=False,iloc=[{'date':NS(to_pydatetime=lambda:NOW-timedelta(minutes=1))}])
        bot=NS(exchange=NS(),strategy=NS(timeframe='1m',order_types={'entry':'market'}),
            dataprovider=NS(get_analyzed_dataframe=lambda *a:(frame,None)))
        account={'source_sha256':'a'*64,'observed_at':stamp(NOW)}
        exact=P.LiquidationStopRefusal('73.83','0.49','1','146.92','146.88','0.0005',account)
        oversized=P.LiquidationStopRefusal('x'*65,'0.49','1','146.92',None,'0.0005',account)
        for failure,reason in [(ValueError('dynamic_no_available_balance'),'dynamic_no_available_balance'),
                (ValueError('dynamic_liquidation_not_outside_stop'),'dynamic_liquidation_not_outside_stop'),
                (exact,str(exact)),(oversized,str(oversized)),
                (ValueError('dynamic_private detail=secret'),'ValueError'),(RuntimeError('private detail'),'RuntimeError')]:
            with self.subTest(reason=reason):
                scope['native_plan']=Mock(side_effect=failure)
                self.assertFalse(nested('enter',scope)(bot,PAIR,0.0001,2400,ordertype='market'))
                self.assertEqual(logs[-1]['state'],'SKIPPED');self.assertEqual(logs[-1]['reason'],reason)
                self.assertEqual(logs[-1]['pair'],PAIR)
                self.assertEqual(set(logs[-1]),{'run_id','pair','signal_at','at','state','reason'})
                self.assertEqual(observations[-1]['outcome'],'SKIPPED')
                self.assertEqual(observations[-1]['entry_rate_book'], {'status':'EVIDENCE_GAP'})
                self.assertEqual(observations[-1].get('liquidation_refusal'),exact.observation if failure is exact else None)
                if failure is exact:
                    self.assertEqual(observations[-1]['reason'],reason)
                self.assertNotIn('private detail',json.dumps(observations[-1]))
        self.assertTrue(all(row['error_kind']=='ValueError' for row in observations[:-1]))
        ordinary.begin_entry.assert_not_called();original.assert_not_called()
    def test_daily_liquidation_refusal_keeps_prior_fault_and_original_processing(self):
        account = {'source_sha256': 'a'*64, 'observed_at': stamp(NOW)}
        refusal = P.LiquidationStopRefusal('73.83', '0.49', '1', '146.92', '146.88', '0.0005', account)
        for failure, reason in [(ValueError(str(refusal)), 'ValueError'), (refusal, 'ValueError'),
                                (RuntimeError('unrelated'), 'RuntimeError')]:
            with self.subTest(failure=type(failure).__name__):
                daily = NS(step=Mock(side_effect=failure), controller=NS(disable=Mock()))
                bot = NS()
                processed = object()
                original = Mock(return_value=processed)
                writes = {}
                process = nested('process', dict(
                    guard=NS(allow=lambda: (True, 'PASS')), binding=self.binding, daily=daily, ordinary=None,
                    State=NS(RUNNING='RUNNING', PAUSED='PAUSED'), observe_entries=False,
                    pending_observations=ContextVar('observations', default=None), forecast_column=None,
                    original_process=original, analysis_cursor=lambda *a, **k: {'state': 'CACHED_AFTER_PROCESS'},
                    atomic=writes.__setitem__, stamp=lambda: stamp(NOW), process_start_ticks=lambda: '1', os=os,
                    liquidation_refusal_type=P.LiquidationStopRefusal, state_root=self.state,
                ))
                self.assertIs(process(bot), processed)
                original.assert_called_once_with(bot)
                daily.controller.disable.assert_called_once_with()
                self.assertEqual(writes[self.state/'daily_runtime.json'], dict(
                    at=stamp(NOW), run_id=self.binding['run_id'], status='UNKNOWN_NO_RESUBMIT',
                    reason=reason, live=False))
                self.assertIn(self.state/'guardian_heartbeat.json', writes)

    def test_diagnostic_up_quote_waits_then_down_quote_keeps_original_body(self):
        config=json.loads((ROOT/'tests/fixtures/r40_native_daily.TEST.json').read_bytes())
        config.update(account_id='DYNAMIC_REQUESTED',native_run_id=self.binding['run_id'],capital_usdt='ACCOUNT',leverage='DYNAMIC',account_policy=P.dynamic_policy())
        controller=Controller(self.db,config,execution_path='FREQTRADE_NATIVE')
        controller.enable(owner_confirm=True,now=NOW-timedelta(seconds=1),readiness=dict(mode='TEST',execution_path='freqtrade_native',
            config_sha256=controller.fingerprint,native_run_id=self.binding['run_id'],receipt_id='SYNTHETIC_UNIT_ONLY',valid_until=stamp(NOW+timedelta(minutes=5))))
        key='TEST:'+config['account_id']+':2026-10-24:1';client='qf-dp-'+hashlib.sha256(key.encode()).hexdigest()[:24]
        raw=self.seed(client);self.grant(client)
        runtime=NS(account=self.account,binding=self.binding,guard=self.guard)
        bot=NS(exchange=NS(get_fee=lambda **k:.0005),wallets=NS(get_available_stake_amount=lambda:653))
        writer=NativeWriter(runtime,bot,collect=None,quotes=None,trade_get=None,commit=None,exit_check=None)
        writer.entry_client_id=client;writer.abort_account=Mock();writer.enter_once=Mock()
        def snapshot(rate):
            value=dict(execution_path='FREQTRADE_NATIVE',mode='TEST',pair=PAIR,run_id=self.binding['run_id'],writer_id=config['writer_id'],
                account_id=config['account_id'],observed_at=stamp(NOW),orders={},position_amount='0',pending_entry=False,reconciled=True,
                market_ready=True,kill_switch=False,equity='653',day_start_equity='653',peak_equity='653',risk_day_utc=NOW.date().isoformat(),
                ask=str(rate),quote_at=stamp(NOW),available_usdt='653')
            writer.last=value;writer.observe=lambda **k:value;return value
        snapshot(2410);up=controller.tick(writer,now=NOW)
        self.assertEqual(up['status'],'PLANNED');self.assertEqual(up['reason'],'WAIT_ROOT_ACCOUNT_PERMIT')
        self.assertEqual(self.row(client),(raw,'REQUESTED',None));writer.abort_account.assert_not_called();writer.enter_once.assert_not_called()
        snapshot(2390);down=controller.tick(writer,now=NOW)
        self.assertEqual(down['status'],'ENTRY_INTENT');self.assertEqual(self.row(client),(raw,'ARMED',None))
        sent=writer.enter_once.call_args.kwargs
        self.assertEqual(Decimal(sent['amount']),Decimal('.714'));self.assertEqual(Decimal(sent['leverage']),Decimal(8))
        self.assertEqual(Decimal(sent['max_notional']),Decimal('.714')*2390)

if __name__=='__main__':unittest.main()
