"""Fixed, serial real Backtesting core engineering comparison; no live bot.

The controlled Worker handler owns admitted operation, trusted runtime records,
OS confinement and resources. This module registers no new task/execution type.
"""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

SCHEMA='qf_freqtrade_offline_core_comparison_v1'
PROFILE_SHA='199b9a17a74bcfe7d3997a58ec5e91a0b5d504754250f7206b26b9140d75e9ad'
HELPER_SHA='a4f250e4edc0fc14e245177aa685b94f27882e98a2adb1f008be22fb0840ac7f'
ADAPTER_SHA='58bdeb5fb9ea0dd1255474e35e6be2e816573985b70bdf29163fec0e514aa98b'
TIERS=(96,384,1536)
REPEATS=2
MAX_RAW=65536
MAX_REPORT=4*1024*1024
PAIR='BTC/USDT:USDT'


def need(ok,reason):
    if not ok:raise ValueError('offline_core:'+reason)
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha_file(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load_fixed(name,sha):
    path=Path(__file__).with_name(name+'.py');need(sha_file(path)==sha,'helper_drift:'+name)
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def profiles():
    p=Path(__file__).with_name('qf_freqtrade_backtesting_profiles.json');need(sha_file(p)==PROFILE_SHA,'profile_drift');return json.loads(p.read_text())
def validate_runtime(record):
    q=load_fixed('qf_freqtrade_engineering_compare',HELPER_SHA);q.validate_runtime(record)
    for rel,pin in profiles()[record['version']]['pins'].items():
        p=Path(record['source_root'])/rel;need(q.within(p,record['source_root']) and sha_file(p)==pin,'core_source_drift:'+rel)
    return record


def recipe(rows):
    need(type(rows) is int and rows in TIERS,'fixed_tier')
    start=datetime(2000,1,1,tzinfo=timezone.utc);candles=[];funding=[]
    for i in range(rows):
        close=100+(i%12-6)*.5+(i//12)*.25;date=(start+timedelta(hours=i)).isoformat()
        candles.append(dict(date=date,open=close,high=close+1,low=close-1,close=close,volume=0 if i%17==0 else 1))
        if i%8==0:funding.append({'date':date,'funding_rate':0.0001 if (i//8)%2==0 else -0.0001})
    return {'input_id':'synthetic-core-futures-hourly-v1','class':'SYNTHETIC_ENGINEERING_NOT_MARKET_DATA',
            'rows':candles,'funding':funding,'mark_open':'same fixed candle open','fee_per_leg':0.001,
            'stake':100.0,'wallet':10000.0,'leverage':1.0,'max_open_trades':1,'warmup':4,
            'timeframe':'1h','funding_timeframe':'8h','repeats':REPEATS,'cache':'none'}


def config(directory,enums):
    return dict(max_open_trades=1,stake_currency='USDT',stake_amount=100.0,dry_run=True,
        dry_run_wallet=10000.0,tradable_balance_ratio=0.99,timeframe='1h',fee=0.001,
        stoploss=-0.05,minimal_roi={'0':0.05},cancel_open_orders_on_exit=False,
        unfilledtimeout={'entry':10,'exit':30,'unit':'minutes'},
        entry_pricing={'price_side':'other','use_order_book':False,'price_last_balance':0.0},
        exit_pricing={'price_side':'other','use_order_book':False},
        exchange={'name':'binance','enable_ws':False,'pair_whitelist':[PAIR],'pair_blacklist':[]},
        pairlists=[{'method':'StaticPairList'}],datadir=directory/'data',user_data_dir=directory/'user_data',
        strategy_path=str(directory/'strategy'),strategy='SyntheticEngineeringStrategy',
        dataformat_ohlcv='feather',dataformat_trades='feather',db_url='sqlite://',
        logfile=str(directory/'logs'/'core.log'),
        runmode=enums.RunMode.BACKTEST,trading_mode=enums.TradingMode.FUTURES,
        margin_mode=enums.MarginMode.ISOLATED,candle_type_def=enums.CandleType.FUTURES,
        enable_protections=False,position_stacking=False,
        position_adjustment_enable=False,cache='none',export='none',verbosity=0,internals={})


def trade_diagnostic(trade):
    # Fixed single-entry/single-exit fixture only. Derivation never replaces
    # native values or declares real financial qualification.
    orders=trade.orders
    entry=[o for o in orders if o.ft_order_side==trade.entry_side and o.status=='closed' and not o.ft_is_open]
    exits=[o for o in orders if o.ft_order_side==trade.exit_side and o.status=='closed' and not o.ft_is_open]
    need(not trade.is_open and len(entry)==len(exits)==1,'single_closed_entry_exit_required')
    def d(v):
        need(type(v) in (int,float) and math.isfinite(v),'finite_native_number');return Decimal(str(v))
    e,x=entry[0],exits[0];eq=d(e.filled);xq=d(x.filled)
    need(eq>0 and abs(eq-xq)<=Decimal('0.00000001'),'filled_quantity_mismatch')
    opening=eq*d(e.safe_price);closing=xq*d(x.safe_price)
    gross=opening-closing if trade.is_short else closing-opening
    fee_open=opening*Decimal('0.001');fee_close=closing*Decimal('0.001')
    need(trade.funding_fees is not None,'unknown_funding')
    funding=d(trade.funding_fees);expected=gross-fee_open-fee_close+funding
    native=d(trade.close_profit_abs);delta=native-expected
    return {'trade_id':trade.id,'filled_entry_base':str(eq),'filled_exit_base':str(xq),
            'price_pnl':str(gross),'derived_price_notional_open_fee':str(fee_open),
            'derived_price_notional_close_fee':str(fee_close),'native_funding_added_once':str(funding),
            'expected_synthetic_net':str(expected),'native_profit_abs':str(native),'delta':str(delta),
            'consistent':abs(delta)<=Decimal('0.0000001'),
            'native_fee_open_cost':trade.fee_open_cost,'native_fee_close_cost':trade.fee_close_cost,
            'scope':'SYNTHETIC_FILLED_ORDER_DIAGNOSTIC_NOT_QUALIFIED_CASHFLOW'}


def prepare_child_scratch(directory,q):
    """Rebind this fresh child, including tempfile's cache, before imports."""
    import tempfile
    directory=Path(directory)
    need(directory.is_absolute() and directory.resolve()==directory,'scratch_identity')
    layout={'home':'home','temp':'tmp','cache':'cache','logs':'logs','appdata':'home/appdata','localappdata':'home/localappdata'}
    for rel in layout.values():
        p=directory/rel
        for part in (p,*p.parents):
            if part==directory.parent:break
            if os.path.lexists(part):
                need(not part.is_symlink() and not (getattr(part.lstat(),'st_file_attributes',0)&0x400),'scratch_link')
        p.mkdir(mode=0o700,parents=True,exist_ok=True)
        need(p.is_dir() and q.within(p,directory),'scratch_escape')
    bindings={'HOME':'home','USERPROFILE':'home','APPDATA':'home/appdata','LOCALAPPDATA':'home/localappdata','TEMP':'tmp','TMP':'tmp','TMPDIR':'tmp','XDG_CACHE_HOME':'cache'}
    for key,rel in bindings.items():os.environ[key]=str(directory/rel)
    tempfile.tempdir=str(directory/'tmp')
    need(Path(tempfile.gettempdir()).resolve()==directory/'tmp','tempfile_binding')
    return {'profile':'FRESH_CHILD_FIXED_SCRATCH_V1','layout':layout,'environment_roles':bindings,'tempfile_cache_rebound':True,'scope':'ONLY_THIS_CHILD; not a Windows filesystem sandbox'}


def _without_platform_shell_probe(system='',release='',version='',supported_platforms=('win32','win16','dos')):
    # CPython 3.11 win32_ver uses its native getwindowsversion fallback when
    # these defaults have no parseable version. No guessed OS version, shell,
    # NUL device permission or subprocess guard relaxation is introduced.
    return system,release,version


def install_platform_metadata_probe(q):
    if sys.platform!='win32':return None,{'profile':'NOT_WINDOWS','shell_probe_override':False}
    import platform
    from types import BuiltinFunctionType
    need(isinstance(getattr(sys,'getwindowsversion',None),BuiltinFunctionType),'native_windows_metadata_api')
    need(q.within(platform.__file__,sys.base_prefix),'platform_source_origin')
    winver=sys.getwindowsversion();version=getattr(winver,'platform_version',None) or tuple(winver[:3])
    need(len(version)==3 and all(type(x) is int and x>=0 for x in version),'native_windows_metadata_fields')
    original=platform._syscmd_ver
    platform._syscmd_ver=_without_platform_shell_probe
    def restore():platform._syscmd_ver=original
    return restore,{'profile':'CPYTHON_NATIVE_WINDOWS_METADATA_NO_SHELL_V1','platform_source_sha256':sha_file(platform.__file__),'native_platform_version':list(version),'shell_probe_override':True,'nested_process_permitted':False,'hostname_value_recorded':False}


def boundary_path_metadata(value,record,directory,q):
    """Relative roles for approved roots; no arbitrary outside path or secrets."""
    text=os.fsdecode(value)
    if text.startswith('<') and text.endswith('>'):
        safe=text if re.fullmatch(r'<frozen [A-Za-z0-9_.]+>',text) else '<redacted-virtual>'
        return {'role':'VIRTUAL_SOURCE','relative_path':safe[:96]}
    p=Path(text);secret=p.name.lower() in ('.env','config.yaml','config.yml','config.json','credentials','id_rsa','id_ed25519') or any(c.lower() in ('.ssh','.aws','.codex') for c in p.parts)
    if secret:return {'role':'PRIVATE_CONFIG','relative_path':'<redacted>'}
    roots=[('SCRATCH',directory),('SOURCE_ROOT',record['source_root']),('VENV',sys.prefix),('BASE_PREFIX',sys.base_prefix),('RUNTIME_CLOSURE',Path(__file__).parent)]
    if os.name=='nt' and os.environ.get('SystemRoot'):roots.append(('SYSTEM_ROOT',os.environ['SystemRoot']))
    digest=hashlib.sha256(os.path.normcase(text).encode('utf-8',errors='replace')).hexdigest()
    for role,root in roots:
        if q.within(p,root):
            rel=p.resolve().relative_to(Path(root).resolve()).as_posix()
            if role in ('SCRATCH','SYSTEM_ROOT'):rel='/'.join(rel.split('/')[:-1]+['<redacted-leaf>'])
            return {'role':role,'relative_path':rel[:160],'path_id':digest}
    return {'role':'OUTSIDE_BOUND_ROOTS','relative_path':'<redacted>','path_id':digest}


def boundary_event_metadata(event,args,record,directory,q):
    row={'event':event[:96],'operation':'LOCAL_METADATA' if event=='socket.gethostname' else 'SOCKET_OR_PROCESS'}
    if event=='open' and not isinstance(args[0],int):
        mode=args[1];flags=args[2]
        writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)))
        row.update(operation='WRITE' if writing else 'READ',path=boundary_path_metadata(args[0],record,directory,q))
    frame=sys._getframe(2);frames=[]
    for _ in range(6):
        if frame is None:break
        frames.append({'source':boundary_path_metadata(frame.f_code.co_filename,record,directory,q),'function':frame.f_code.co_name[:96],'line':frame.f_lineno});frame=frame.f_back
    row['callers']=frames
    return row


def observe_boundary(record,directory,q):
    observations=[]
    def audit(event,args):
        relevant=event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn')
        if event=='open' and not isinstance(args[0],int):
            mode=args[1];flags=args[2]
            writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)))
            relevant=writing and not q.within(args[0],directory)
        if relevant and len(observations)<32:observations.append(boundary_event_metadata(event,args,record,directory,q))
    sys.addaudithook(audit);return observations


def install_core_boundary(record,directory,q):
    """Read-only import probes are exact files; socket/process guards stay closed."""
    roots=[Path(record['source_root']),Path(sys.prefix),Path(sys.base_prefix),Path(__file__).parent,directory]
    if os.name=='nt' and os.environ.get('SystemRoot'):roots.append(Path(os.environ['SystemRoot']))
    probes={'/usr/share/zoneinfo/UTC','/proc/stat'} if sys.platform=='linux' else set()
    denied=[];observed=[]
    def audit(event,args):
        reason=None
        if event=='socket.gethostname':
            if len(observed)<32:observed.append({'event':event,'operation':'LOCAL_METADATA','hostname_value_recorded':False})
        elif event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn'):
            reason='network_or_nested_process'
        if event=='open' and not isinstance(args[0],int):
            p=Path(os.fsdecode(args[0]));mode=args[1];flags=args[2]
            writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and bool(flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)))
            secret=p.name.lower() in ('.env','config.yaml','config.yml','config.json','credentials','id_rsa','id_ed25519') or any(c.lower() in ('.ssh','.aws','.codex') for c in p.parts)
            exact_probe=p.is_absolute() and str(p) in probes
            if secret:reason='private_config_forbidden'
            elif writing and not q.within(p,directory):reason='write_outside_scratch'
            elif not writing and not exact_probe and not any(q.within(p,r) for r in roots):reason='read_outside_bound_roots'
            elif not writing and exact_probe and len(observed)<32:observed.append({'event':'open','path':str(p),'mode':'READ_ONLY_IMPORT_SYSTEM_PROBE'})
        if reason:
            if len(denied)<20:
                row=boundary_event_metadata(event,args,record,directory,q);row['reason']=reason;denied.append(row)
            raise PermissionError('offline_core:'+reason)
    sys.addaudithook(audit);return denied,observed


def run_core_once(bt_class,cfg,exchange,frames,funding_frame,mark_frame,native_model):
    """Official test_backtest_one flow; no substitution of strategy/engine methods."""
    setup=time.perf_counter();bt=bt_class(cfg,exchange=exchange)
    bt._set_strategy(bt.strategylist[0])
    need(hashlib.sha256(bt.strategy.__source__.encode()).hexdigest()==profiles()['strategy_sha256'],'loaded_strategy_source')
    bt.funding_fee_timeframe_secs=8*3600
    bt.futures_data={pair:exchange.combine_funding_and_mark(funding_frame.copy(),mark_frame.copy()) for pair in frames}
    setup_seconds=time.perf_counter()-setup;stamp=time.perf_counter()
    processed=bt.strategy.advise_all_indicators(deepcopy(frames));indicator_seconds=time.perf_counter()-stamp
    start=min(df['date'].iloc[0] for df in processed.values());end=max(df['date'].iloc[-1] for df in processed.values())
    stamp=time.perf_counter()
    result=bt.backtest(processed=deepcopy(processed),start_date=start,end_date=end)
    elapsed=time.perf_counter()-stamp
    stamp=time.perf_counter();native_trades=[t.to_json(minified=False) for t in native_model.LocalTrade.bt_trades]
    diagnostics=[trade_diagnostic(t) for t in native_model.LocalTrade.bt_trades]
    rows=json.loads(result['results'].to_json(orient='records',date_format='iso',double_precision=15))
    need(len(native_trades)==len(rows)>0,'empty_or_mismatched_native_trades')
    counters={k:result[k] for k in ('rejected_signals','timedout_entry_orders','timedout_exit_orders',
              'canceled_trade_entries','canceled_entry_orders','replaced_entry_orders')}
    return {'native_trade_list':native_trades,'native_result_dataframe':rows,'native_counters':counters,
            'native_final_balance':result['final_balance'],'diagnostics':diagnostics,
            'funding_calls':exchange.funding_calls,'engine_seconds':elapsed,
            'setup_seconds':setup_seconds,'indicator_seconds':indicator_seconds,'export_diagnostic_seconds':time.perf_counter()-stamp,
            'complete_engine_path':True,'database_use':native_model.Trade.use_db}


def child(capsule_path):
    q=load_fixed('qf_freqtrade_engineering_compare',HELPER_SHA)
    capsule_path=Path(capsule_path).resolve();directory=capsule_path.parent
    need(capsule_path.stat().st_size<16384,'capsule_size');cap=json.loads(capsule_path.read_text());record=validate_runtime(cap['runtime'])
    need(cap['module_sha256']==sha_file(__file__),'module_drift')
    need(Path(sys.prefix).resolve()==Path(record['sys_prefix']).resolve(),'venv_prefix')
    need(Path(sys.executable).resolve()==Path(record['python']).resolve(),'interpreter_binding')
    need(sha_file(Path(__file__).with_name('qf_freqtrade_offline_exchange.py'))==ADAPTER_SHA,'adapter_drift')
    strategy=Path(__file__).with_name('qf_freqtrade_engineering_strategy.py')
    need(sha_file(strategy)==profiles()['strategy_sha256'],'strategy_drift')
    for name in ('data','user_data','strategy','exports'):(directory/name).mkdir()
    (directory/'strategy'/strategy.name).write_bytes(strategy.read_bytes())
    partial={'schema':SCHEMA,'status':'PREPARED','complete':False,'runtime':record,'runs':[]}
    result_file=directory/'result.json';result_persistence_failure=None
    def save_partial():
        nonlocal result_persistence_failure
        if result_persistence_failure is not None:raise RuntimeError('offline_core:child_persistence_unconfirmed_no_retry')
        try:result_file.write_bytes(canonical(partial)+b'\n')
        except BaseException as exc:result_persistence_failure=type(exc).__name__;raise
    save_partial()
    ipv6_before=None;restore_platform=None
    try:
        partial['child_scratch']=prepare_child_scratch(directory,q)
        restore_platform,partial['platform_metadata']=install_platform_metadata_probe(q)
        partial['boundary_observations']=observe_boundary(record,directory,q)
        denied,system_probes=install_core_boundary(record,directory,q)
        partial['system_probes']=system_probes
        partial['audit_events']=denied
        # Own adapter loads by checked absolute file; no normal import can shadow it.
        sys.path.insert(0,record['source_root']);imports_start=time.perf_counter()
        # urllib3 probes IPv6 by constructing/binding a socket during import.
        # Offline execution has no IPv6 capability: declare it before that import;
        # keep the audit socket guard active and restore CPython's flag afterwards.
        import socket
        ipv6_before=socket.has_ipv6;socket.has_ipv6=False
        import freqtrade
        import freqtrade.enums as enums
        import freqtrade.optimize.backtesting as native_core
        import freqtrade.persistence as native_model
        import freqtrade.exchange.exchange as exchange_module
        from freqtrade.resolvers import ExchangeResolver
        import pandas as pd
        from unittest.mock import patch
        socket.has_ipv6=ipv6_before
        import urllib3.util.connection as connection
        need(connection.HAS_IPV6 is False,'offline_ipv6_probe_disabled')
        partial['offline_import_network_capability']={'urllib3_HAS_IPV6':False,'socket_creation_permitted':False,'cpython_flag_restored':socket.has_ipv6==ipv6_before}
        adapter=load_fixed('qf_freqtrade_offline_exchange',ADAPTER_SHA)
        need(freqtrade.__version__==record['version'],'loaded_version')
        imports_seconds=time.perf_counter()-imports_start
        def no_exchange(*args,**kwargs):raise PermissionError('offline_core:real_exchange_constructor_or_resolver_forbidden')
        start=time.perf_counter();cpu=time.process_time()
        with patch.object(ExchangeResolver,'load_exchange',side_effect=no_exchange),patch.object(exchange_module.Exchange,'__init__',side_effect=no_exchange):
            for rows in TIERS:
                fixed=recipe(rows);frame=pd.DataFrame(fixed['rows']);frame['date']=pd.to_datetime(frame['date'],utc=True)
                fund=pd.DataFrame(fixed['funding']);fund['date']=pd.to_datetime(fund['date'],utc=True)
                mark=frame[['date','open']].copy()
                for repeat in range(REPEATS):
                    cfg=config(directory,enums);ex=adapter.SyntheticOfflineExchange(cfg,exchange_module.Exchange,enums.TradingMode.FUTURES,enums.MarginMode.ISOLATED)
                    run=run_core_once(native_core.Backtesting,cfg,ex,{adapter.PAIR:frame.copy()},fund,mark,native_model)
                    run.update(rows=rows,repeat=repeat,input_sha256=hashlib.sha256(canonical(fixed)).hexdigest(),
                               strategy_sha256=profiles()['strategy_sha256'],cache='none',economic_evidence=False)
                    target=directory/'exports'/f'rows-{rows}-repeat-{repeat}.json';target.write_bytes(canonical(run)+b'\n')
                    partial['runs'].append({'path':target.relative_to(directory).as_posix(),'size_bytes':target.stat().st_size,'sha256':sha_file(target),
                                            'rows':rows,'repeat':repeat,'trades':len(run['native_trade_list']),'engine_seconds':run['engine_seconds'],
                                            'process_peak_so_far':q.peak_memory()})
                    save_partial() # Early preservation per complete native run.
                    need(run['database_use'] is False,'native_database_not_disabled')
                    need(all(d['consistent'] is True for d in run['diagnostics']),'synthetic_cost_diagnostic')
                    need(not denied,'audit_denials')
        peak=q.peak_memory();loaded={}
        for name,expected in q.DEPENDENCIES[record['version']].items():
            mod=sys.modules.get(name)
            if mod is None:
                if name=='psutil' and os.name=='posix':continue # resource peak sampler; no unused package import.
                raise ValueError('offline_core:dependency_not_loaded:'+name)
            need(str(mod.__version__)==expected and q.within(mod.__file__,sys.prefix),'final_dependency:'+name)
            loaded[name]={'origin':str(Path(mod.__file__).resolve()),'version':str(mod.__version__)}
        for name,rel in [('freqtrade.optimize.backtesting','freqtrade/optimize/backtesting.py'),('freqtrade.exchange.exchange','freqtrade/exchange/exchange.py'),('freqtrade.persistence.trade_model','freqtrade/persistence/trade_model.py')]:
            need(Path(sys.modules[name].__file__).resolve()==(Path(record['source_root'])/rel).resolve(),'loaded_core_origin:'+name)
        validate_runtime(record);need(not denied,'audit_denials_after_sampling')
        partial.update(status='COMPLETE_SYNTHETIC_CORE_ENGINEERING',complete=True,recipe_id='synthetic-core-futures-hourly-v1',
                       cache='none',economic_evidence=False,production_execution=False,full_core_backtest=True,
                       user_strategy_backtest=False,daily_capacity='NOT_MEASURED_DO_NOT_EXTRAPOLATE',
                       loaded_dependencies=loaded,peak_memory=peak,child_core_wall_seconds=time.perf_counter()-start,
                       child_core_cpu_seconds=time.process_time()-cpu,imports_seconds=imports_seconds,os_page_cache='UNKNOWN',
                       sampling_scope='process peak cumulative across serial tiers; not isolated tier peak')
        save_partial();need(result_file.stat().st_size<=MAX_REPORT,'report_limit')
    except BaseException as exc:
        # Preserve bounded audit/probe originals even when the first import
        # fails. Existing per-run exports remain untouched. No retry on a
        # failed/partial result write; stderr carries an UNKNOWN diagnostic.
        partial.update(status='HELD_CHILD_FAILURE',complete=False,failure_type=type(exc).__name__)
        if result_persistence_failure is not None:
            print('offline_core:child_failure_preservation_UNKNOWN:'+result_persistence_failure,file=sys.stderr)
        else:
            try:
                raw=canonical(partial)+b'\n';need(len(raw)<=MAX_REPORT,'failure_report_limit')
                save_partial()
            except BaseException as preservation_exc:
                print('offline_core:child_failure_preservation_UNKNOWN:'+type(preservation_exc).__name__,file=sys.stderr)
        raise
    finally:
        if ipv6_before is not None:socket.has_ipv6=ipv6_before
        if restore_platform is not None:restore_platform()


def validate_report(report,record,directory):
    need(report.get('schema')==SCHEMA and report.get('status')=='COMPLETE_SYNTHETIC_CORE_ENGINEERING' and report.get('complete') is True,'child_terminal')
    need(report.get('runtime')==record and report.get('recipe_id')=='synthetic-core-futures-hourly-v1','runtime_or_recipe')
    need(report.get('cache')=='none' and report.get('economic_evidence') is False and report.get('production_execution') is False and report.get('full_core_backtest') is True,'scope')
    runs=report.get('runs');need(type(runs) is list and len(runs)==len(TIERS)*REPEATS,'run_count')
    decoded=[]
    for entry,(rows,repeat) in zip(runs,[(r,n) for r in TIERS for n in range(REPEATS)]):
        rel=f'exports/rows-{rows}-repeat-{repeat}.json';need(entry.get('path')==rel,'export_path')
        p=directory/rel;need(not p.is_symlink() and p.is_file() and p.stat().st_size<=MAX_REPORT,'export_bound')
        need(p.stat().st_size==entry.get('size_bytes') and sha_file(p)==entry.get('sha256'),'export_pin')
        run=json.loads(p.read_text());need(type(run.get('rows')) is int and run['rows']==rows and type(run.get('repeat')) is int and run['repeat']==repeat,'run_identity')
        need(run.get('input_sha256')==hashlib.sha256(canonical(recipe(rows))).hexdigest() and run.get('strategy_sha256')==profiles()['strategy_sha256'],'fixed_run_binding')
        need(run.get('complete_engine_path') is True and run.get('database_use') is False and run.get('economic_evidence') is False and run.get('cache')=='none','run_scope')
        trades=run.get('native_trade_list');results=run.get('native_result_dataframe');diags=run.get('diagnostics')
        need(type(trades) is list and type(results) is list and type(diags) is list and 0<len(trades)==len(results)==len(diags)<=rows,'native_count')
        need(all(t.get('is_open') is False and type(t.get('orders')) is list and len(t['orders'])==2 for t in trades),'native_closed_orders')
        need(all(d.get('consistent') is True for d in diags),'cost_diagnostic')
        need(type(run.get('engine_seconds')) in (int,float) and math.isfinite(run['engine_seconds']) and run['engine_seconds']>0,'engine_measurement')
        decoded.append(run)
    return decoded


def run_comparison_request(request,runtime_records,workspace_root):
    """Return execution status plus explicit comparison results.

    COMPLETE means the fixed runs were collected, not that they agree. A
    comparison consumer must require every six-field exact_native_equal map
    to contain only literal True for all six (rows, repeat) groups. Missing
    fields, HELD, UNKNOWN or a raised exception cannot qualify a comparison.
    The final returned status/exception must also be consumed: a failed final
    write can leave an older or parseable file and is never retried here.
    """
    need(type(request) is dict and set(request)=={'schema','input_id','run_name','timeout_seconds'},'request_fields')
    need(request['schema']=='qf_freqtrade_offline_core_request_v1' and request['input_id']=='synthetic-core-futures-hourly-v1','fixed_request')
    name=request['run_name'];deadline=request['timeout_seconds']
    need(type(name) is str and re.fullmatch('qf-ft-core-[A-Za-z0-9_-]{1,64}',name),'run_name')
    need(type(deadline) is int and 1<=deadline<=120,'deadline')
    root=Path(workspace_root);need(root.is_absolute() and root.is_dir(),'workspace')
    directory=root/name;need(not directory.exists(),'existing_run');directory.mkdir(mode=0o700)
    q=load_fixed('qf_freqtrade_engineering_compare',HELPER_SHA)
    receipt={'schema':SCHEMA,'status':'PRECHECK','slots':[],'economic_evidence':False,'production_execution':False,'daily_capacity':'NOT_MEASURED_DO_NOT_EXTRAPOLATE'}
    target=directory/'receipt.json';persistence_failure=None;pending_cancel=None
    def remember_failure(exc,phase):
        nonlocal pending_cancel
        if pending_cancel is not None and exc is not pending_cancel:
            try:message=str(exc)[:256]
            except BaseException:message='<UNPRINTABLE>'
            receipt.setdefault('secondary_failures',[]).append({'phase':phase,'type':type(exc).__name__,'message':message})
        if not isinstance(exc,Exception) and pending_cancel is None:pending_cancel=exc
    def save():
        nonlocal persistence_failure
        if persistence_failure is not None:raise RuntimeError('offline_core:persistence_unconfirmed_no_retry')
        try:target.write_bytes(canonical(receipt)+b'\n')
        except BaseException as exc:persistence_failure=type(exc).__name__;raise
    save();start=time.monotonic();all_runs=[]
    try:
        need(type(runtime_records) is list and len(runtime_records)==2 and {r.get('version') for r in runtime_records}=={'2026.8','2026.9'},'both_trusted_runtimes')
        for record in sorted(runtime_records,key=lambda r:r['version']):
            validate_runtime(record);need(time.monotonic()-start<deadline,'deadline_before_launch')
            slot=directory/record['version'];slot.mkdir();home=slot/'home';home.mkdir()
            capsule=slot/'capsule.json';capsule.write_bytes(canonical({'runtime':record,'module_sha256':sha_file(__file__)})+b'\n')
            state={'version':record['version'],'status':'PREPARED'};receipt['slots'].append(state);save()
            env={k:os.environ[k] for k in ('SystemRoot','WINDIR') if k in os.environ}
            env.update(HOME=str(home),USERPROFILE=str(home),APPDATA=str(home),LOCALAPPDATA=str(home),TMP=str(home),TEMP=str(home),PATH=os.defpath,PYTHONDONTWRITEBYTECODE='1')
            argv=[record['python'],'-B','-I',str(Path(__file__).resolve()),'--child',str(capsule)]
            with (slot/'stdout.txt').open('wb') as out,(slot/'stderr.txt').open('wb') as err:
                proc=None
                try:
                    proc=subprocess.Popen(argv,cwd=slot,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=err,shell=False)
                    state.update(spawned=True,pid=proc.pid,status='RUNNING');save()
                    while proc.poll() is None:
                        need((slot/'stdout.txt').stat().st_size<=MAX_RAW and (slot/'stderr.txt').stat().st_size<=MAX_RAW,'raw_limit')
                        need(time.monotonic()-start<=deadline,'timeout')
                        time.sleep(.02)
                except BaseException as exc:
                    # Remember the first cancellation before fallible cleanup.
                    remember_failure(exc,'child_execution')
                    raise
                finally:
                    if proc is not None:
                        try:q.confirm_child_exit(proc,state)
                        except BaseException as exc:
                            remember_failure(exc,'child_cleanup')
                            if pending_cancel is not None:raise pending_cancel
                            raise
            need(state.get('exit_confirmed') is True,'UNKNOWN_PROCESS_EXIT');need(state['exit_code']==0,'child_nonzero')
            need(time.monotonic()-start<=deadline,'deadline_at_collect')
            need((slot/'stdout.txt').stat().st_size<=MAX_RAW and (slot/'stderr.txt').stat().st_size<=MAX_RAW,'raw_limit')
            result=slot/'result.json';need(not result.is_symlink() and result.is_file() and result.stat().st_size<=MAX_REPORT,'result_limit')
            report=json.loads(result.read_text());runs=validate_report(report,record,slot);all_runs.append(runs)
            state.update(status='COLLECTED',result_sha256=sha_file(result),measurements={k:report[k] for k in ('peak_memory','child_core_wall_seconds','child_core_cpu_seconds')});save();validate_runtime(record)
        comparisons=[]
        for a,b in zip(*all_runs):
            need((a['rows'],a['repeat'],a['input_sha256'])==(b['rows'],b['repeat'],b['input_sha256']),'same_fixed_inputs')
            keys=('native_trade_list','native_result_dataframe','native_counters','native_final_balance','diagnostics','funding_calls')
            comparisons.append({'rows':a['rows'],'repeat':a['repeat'],'exact_native_equal':{k:a[k]==b[k] for k in keys},
                                'engine_seconds_2026_8':a['engine_seconds'],'engine_seconds_2026_9':b['engine_seconds']})
        receipt.update(status='COMPLETE_SYNTHETIC_CORE_ENGINEERING',comparisons=comparisons)
    except BaseException as exc:
        remember_failure(exc,'comparison')
        unknown=persistence_failure is not None or any(s.get('spawned') and s.get('exit_confirmed') is not True for s in receipt['slots'])
        receipt.update(status='UNKNOWN' if unknown else 'HELD',failure_type=type(exc).__name__,failure=str(exc)[:256])
    receipt['wall_seconds']=time.monotonic()-start
    if persistence_failure is None:
        try:
            entries=list(directory.rglob('*'));need(not any(p.is_symlink() for p in entries),'output_symlink')
            files=[p for p in entries if p.is_file()];total=sum(p.stat().st_size for p in files)
            need(len(files)<=64 and total<=16*1024*1024,'run_storage_bound')
            receipt.update(storage_bytes_before_final_receipt=total,storage_files_before_final_receipt=len(files),storage_scope='NEW_RUN_DIRECTORY_ONLY')
        except BaseException as exc:
            remember_failure(exc,'finalization_postconditions')
            receipt.update(status='UNKNOWN' if persistence_failure is not None or receipt['status']=='UNKNOWN' else 'HELD',finalization_failure=type(exc).__name__)
        # Save the postcondition outcome, including scan/stat/symlink/storage
        # rejection. No fallible scan/stat follows the terminal save.
        try:save()
        except BaseException as exc:
            remember_failure(exc,'final_receipt_save')
            receipt.update(status='UNKNOWN',finalization_failure=type(exc).__name__)
    if persistence_failure is not None:receipt.update(status='UNKNOWN',persistence='FAILED_OR_PARTIAL_NO_RETRY',persistence_failure=persistence_failure)
    if pending_cancel is not None:
        # Preserve object identity. The bound outer child can serialize the
        # actual in-memory terminal even if the final file write was partial.
        try:pending_cancel.qf_core_terminal_receipt_v1=deepcopy(receipt)
        except BaseException as exc:remember_failure(exc,'cancel_terminal_annotation')
        raise pending_cancel
    return receipt


if __name__=='__main__':
    need(len(sys.argv)==3 and sys.argv[1]=='--child','fixed_child_cli_only')
    try:child(sys.argv[2])
    except Exception:
        import traceback;traceback.print_exc();sys.exit(2)
