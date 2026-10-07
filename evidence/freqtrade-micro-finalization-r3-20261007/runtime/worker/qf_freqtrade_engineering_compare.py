"""Typed, bounded synthetic micro-comparison. Never starts a bot or backtest CLI.

Caller owns the actual approved engineering task/resources and supplies runtime
audit records. This module does not grant them or implement a task dispatcher.
"""
import ast
from datetime import datetime, timedelta, timezone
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
from types import SimpleNamespace

SCHEMA='qf_freqtrade_engineering_comparison_v1'
PROFILE_SHA='8d35fad6de702418920e4c683d85816c92fbfca40c4170558d7f1497c93604ce'
MAX_RAW=65536
MAX_REPORT=131072
DEPENDENCIES={'2026.8':{'pandas':'3.0.5','numpy':'2.4.6','sqlalchemy':'2.0.52','psutil':'7.2.2'},
              '2026.9':{'pandas':'3.0.6','numpy':'2.4.6','sqlalchemy':'2.0.54','psutil':'7.2.2'}}


def need(ok, reason):
    if not ok: raise ValueError('engineering_compare:'+reason)


def sha_file(path):
    p=Path(path);need(p.is_file(),'missing_file')
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
    return h.hexdigest()


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def profiles():
    p=Path(__file__).with_name('qf_freqtrade_engineering_profiles.json')
    need(sha_file(p)==PROFILE_SHA,'profile_drift')
    return json.loads(p.read_text())


def within(path,root):
    try:Path(path).resolve().relative_to(Path(root).resolve());return True
    except ValueError:return False


def validate_runtime(record):
    need(type(record) is dict and set(record)=={'version','python','python_sha256','source_root','sys_prefix'},'runtime_fields')
    need(record['version'] in ('2026.8','2026.9'),'unsupported_version')
    for key in ('python','source_root','sys_prefix'):
        need(type(record[key]) is str and Path(record[key]).is_absolute(),'absolute_'+key)
    entry=Path(record['python'])
    need(entry.name.lower() in ('python','python3','python3.11','python.exe'),'python_entry_name')
    need(type(record['python_sha256']) is str and re.fullmatch('[0-9a-f]{64}',record['python_sha256']),'python_pin')
    need(sha_file(entry)==record['python_sha256'],'python_drift')
    # Keep the venv entry in argv; resolving its binary must not replace it.
    need(Path(record['sys_prefix']).is_dir(),'prefix_missing')
    root=Path(record['source_root']).resolve()
    for rel,sha in profiles()[record['version']]['pins'].items():
        source=root/rel
        need(within(source,root),'source_escape')
        need(sha_file(source)==sha,'source_drift:'+rel)
    return record


def fixture():
    start=datetime(2000,1,1,tzinfo=timezone.utc)
    rows=[]
    for i in range(96):
        close=100+(i%12-6)*0.5+(i//12)*0.25
        rows.append({'date':(start+timedelta(hours=i)).isoformat(),'open':close,'high':close+1,'low':close-1,'close':close,'volume':0 if i%17==0 else 1})
    return {'class':'SYNTHETIC_ENGINEERING_NOT_MARKET_DATA','rows':rows,
            'cost':{'fee_per_leg':'0.001','funding_once':['-0.25','0','0.25'],'amount_base':'1','leverage':[1,3]},
            'cache':'none','economic_evidence':False}


def decimal(value):
    need(type(value) in (int,float,str),'number_type')
    result=Decimal(str(value));need(result.is_finite(),'nonfinite')
    return result


def cost_diagnostic(short,closing,funding,native_profit,leverage):
    opening=Decimal(100);amount=Decimal(1);close=decimal(closing);fund=decimal(funding)
    fee_open=opening*amount*Decimal('0.001');fee_close=close*amount*Decimal('0.001')
    gross=(opening-close if short else close-opening)*amount
    expected=gross-fee_open-fee_close+fund
    delta=decimal(native_profit)-expected
    return {'amount_base':'1','leverage':leverage,'price_pnl':str(gross),'open_fee':str(fee_open),
            'close_fee':str(fee_close),'funding_added_once':str(fund),'expected_synthetic_net':str(expected),
            'native_minus_expected':str(delta),'consistent':abs(delta)<=Decimal('0.0000001'),
            'scope':'SYNTHETIC_PRICE_NOTIONAL_ARITHMETIC_NOT_REALIZED_RETURN'}


def funding_fragment(source):
    tree=ast.parse(source)
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LocalTrade')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='update_trade')
    node=next(n for n in method.body if isinstance(n,ast.If) and 'funding_fee_running' in ast.dump(n))
    before=SimpleNamespace(funding_fee_running=0.0)
    order=SimpleNamespace(ft_order_side='buy',funding_fee=0.25)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'fixed-funding-fragment','exec'),{'self':before,'order':order})
    return {'scope':'FIXED_INSTALLED_AST_FRAGMENT_NOT_FULL_UPDATE_TRADE','order_funding_before':0.25,
            'order_funding_after':order.funding_fee,'running_after':before.funding_fee_running,
            'full_trade_update_executed':False}


def peak_memory():
    if os.name=='posix':
        import resource
        value=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return {'bytes':int(value if sys.platform=='darwin' else value*1024),'method':'OS_RUSAGE_SELF_PEAK','scope':'whole_child_including_imports'}
    import psutil
    info=psutil.Process(os.getpid()).memory_info()
    value=getattr(info,'peak_wset',None)
    return {'bytes':value,'method':'OS_PEAK_WORKING_SET' if value is not None else 'UNKNOWN','scope':'whole_child_including_imports'}


def install_boundary(record,directory):
    roots=[Path(record['source_root']),Path(sys.prefix),Path(sys.base_prefix),Path(__file__).parent,directory]
    # Windows native libraries may live under SystemRoot; no project/private
    # config root is added. The caller's OS isolation remains independently required.
    if os.name=='nt' and os.environ.get('SystemRoot'):roots.append(Path(os.environ['SystemRoot']))
    denied=[]
    def audit(event,args):
        reason=None
        if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn'):
            reason='network_or_nested_process'
        if event=='open' and not isinstance(args[0],int):
            p=Path(os.fsdecode(args[0]));mode=args[1];flags=args[2]
            writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and bool(flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)))
            secret=p.name.lower() in ('.env','config.yaml','config.yml','config.json','credentials','id_rsa','id_ed25519') or any(c in ('.ssh','.aws','.codex') for c in p.parts)
            if secret:reason='private_config_forbidden'
            elif writing and not within(p,directory):reason='write_outside_scratch'
            elif not writing and not any(within(p,r) for r in roots):reason='read_outside_bound_roots'
        if reason:
            if len(denied)<20:denied.append({'event':event,'reason':reason})
            raise PermissionError('engineering_compare:'+reason)
    sys.addaudithook(audit)
    return denied


def child(capsule_path):
    started=time.perf_counter();cpu=time.process_time()
    capsule_path=Path(capsule_path).resolve();directory=capsule_path.parent
    need(capsule_path.stat().st_size<16384,'capsule_size')
    capsule=json.loads(capsule_path.read_text());record=validate_runtime(capsule['runtime'])
    need(capsule['module_sha256']==sha_file(__file__),'module_drift')
    need(Path(sys.prefix).resolve()==Path(record['sys_prefix']).resolve(),'venv_prefix_mismatch')
    need(Path(sys.executable).resolve()==Path(record['python']).resolve(),'interpreter_mismatch')
    denied=install_boundary(record,directory)
    sys.path.insert(0,record['source_root'])
    import freqtrade
    import freqtrade.persistence.trade_model as model
    import freqtrade.strategy.interface as interface
    from freqtrade.enums import TradingMode
    import pandas as pd
    imports={}
    for name,expected in DEPENDENCIES[record['version']].items():
        mod=__import__(name)
        need(str(mod.__version__)==expected,'dependency_version:'+name)
        need(within(mod.__file__,sys.prefix),'dependency_origin:'+name)
        imports[name]={'version':str(mod.__version__),'origin':str(Path(mod.__file__).resolve())}
    need(str(freqtrade.__version__)==record['version'],'loaded_version')
    for mod,rel in [(freqtrade,'freqtrade/__init__.py'),(model,'freqtrade/persistence/trade_model.py'),(interface,'freqtrade/strategy/interface.py')]:
        need(Path(mod.__file__).resolve()==(Path(record['source_root'])/rel).resolve(),'loaded_source:'+rel)
    strategy_path=Path(__file__).with_name('qf_freqtrade_engineering_strategy.py')
    need(sha_file(strategy_path)==profiles()['strategy_sha256'],'strategy_drift')
    spec=importlib.util.spec_from_file_location('fixed_engineering_strategy',strategy_path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    data=fixture();frame=pd.DataFrame(data['rows']);frame['date']=pd.to_datetime(frame['date'],utc=True)
    strategy=module.SyntheticEngineeringStrategy({'freqai':{'enabled':False}})
    stamp=time.perf_counter()
    for name in ('populate_indicators','populate_entry_trend','populate_exit_trend'):
        frame=getattr(strategy,name)(frame,{'pair':'BTC/USDT:USDT'})
    vector_seconds=time.perf_counter()-stamp
    vectors={k:[int(x) for x in frame[k].tolist()] for k in ('enter_long','enter_short','exit_long','exit_short')}
    cases=[]
    stamp=time.perf_counter()
    for short in (False,True):
        closing=90 if short else 110
        for leverage in data['cost']['leverage']:
            for funding in data['cost']['funding_once']:
                trade=model.LocalTrade(pair='BTC/USDT:USDT',amount=1.0,open_rate=100.0,
                    stake_amount=100.0/leverage,max_stake_amount=100.0/leverage,leverage=float(leverage),
                    fee_open=0.001,fee_close=0.001,funding_fees=float(funding),is_short=short,
                    trading_mode=TradingMode.FUTURES,open_date=datetime(2000,1,1,tzinfo=timezone.utc),realized_profit=0.0)
                value=trade.calculate_profit(float(closing))
                diagnostic=cost_diagnostic(short,closing,funding,value.profit_abs,leverage)
                cases.append({'short':short,'leverage':leverage,'funding':funding,'native_profit_abs':value.profit_abs,
                              'native_profit_ratio':value.profit_ratio,'diagnostic':diagnostic})
    calculator_seconds=time.perf_counter()-stamp
    validate_runtime(record)  # Post-import/post-computation source and binary binding.
    report={'schema':SCHEMA,'status':'ENGINEERING_SYNTHETIC_ONLY','complete':True,'runtime':record,
            'loaded_dependencies':imports,'cache':'none','os_page_cache':'UNKNOWN',
            'input_sha256':hashlib.sha256(canonical(data)).hexdigest(),
            'cost_sha256':hashlib.sha256(canonical(data['cost'])).hexdigest(),
            'strategy_sha256':profiles()['strategy_sha256'],'rows':len(frame),'vectors':vectors,'cases':cases,
            'funding_reprocessing_fragment':funding_fragment((Path(record['source_root'])/'freqtrade/persistence/trade_model.py').read_text()),
            'measurements':{'child_elapsed_seconds':time.perf_counter()-started,'child_cpu_seconds':time.process_time()-cpu,
                            'strategy_seconds':vector_seconds,'calculator_seconds':calculator_seconds,'peak_memory':peak_memory()},
            'full_backtest':False,'economic_evidence':False,'daily_capacity':'NOT_MEASURED_DO_NOT_EXTRAPOLATE'}
    need(not denied,'denied_events_present')
    target=directory/'result.json';target.write_bytes(canonical(report)+b'\n')
    need(target.stat().st_size<=MAX_REPORT,'report_oversize')


def validate_report(r,record):
    need(type(r) is dict and r.get('runtime')==record,'runtime_response_binding')
    need(r.get('schema')==SCHEMA and r.get('status')=='ENGINEERING_SYNTHETIC_ONLY' and r.get('complete') is True,'child_terminal')
    need(r.get('cache')=='none' and r.get('economic_evidence') is False and r.get('full_backtest') is False,'scope')
    data=fixture()
    need(r.get('input_sha256')==hashlib.sha256(canonical(data)).hexdigest(),'fixed_input')
    need(r.get('cost_sha256')==hashlib.sha256(canonical(data['cost'])).hexdigest(),'fixed_cost')
    need(r.get('strategy_sha256')==profiles()['strategy_sha256'],'fixed_strategy')
    need(type(r.get('rows')) is int and r['rows']==96,'fixed_rows')
    need(type(r.get('vectors')) is dict and set(r['vectors'])=={'enter_long','enter_short','exit_long','exit_short'},'vectors')
    need(all(type(v) is list and len(v)==96 and all(type(x) is int and x in (0,1) for x in v) for v in r['vectors'].values()),'vector_shape')
    cases=r.get('cases');need(type(cases) is list and len(cases)==12,'case_count')
    expected=[(s,l,f) for s in (False,True) for l in (1,3) for f in ('-0.25','0','0.25')]
    for c,key in zip(cases,expected):
        need(type(c.get('short')) is bool and type(c.get('leverage')) is int and (c['short'],c['leverage'],c.get('funding'))==key,'case_identity')
        closing=90 if c['short'] else 110
        need(c.get('diagnostic')==cost_diagnostic(c['short'],closing,c['funding'],c['native_profit_abs'],c['leverage']),'cost_diagnostic_binding')
        need(c['diagnostic']['consistent'] is True,'cost_diagnostic')
        decimal(c['native_profit_ratio'])
    m=r.get('measurements');need(type(m) is dict,'measurements')
    for key in ('child_elapsed_seconds','child_cpu_seconds','strategy_seconds','calculator_seconds'):
        need(type(m.get(key)) in (int,float) and math.isfinite(m[key]) and m[key]>=0,'measurement:'+key)
    peak=m.get('peak_memory');need(type(peak) is dict,'peak_memory')
    need((peak.get('bytes') is None and peak.get('method')=='UNKNOWN') or
         (type(peak.get('bytes')) is int and peak['bytes']>0 and peak.get('method') in ('OS_RUSAGE_SELF_PEAK','OS_PEAK_WORKING_SET')),'peak_measurement')


def compare_reports(reports):
    need(len(reports)==2 and {r['runtime']['version'] for r in reports}=={'2026.8','2026.9'},'both_versions_required')
    for r in reports:validate_report(r,r['runtime'])
    a,b=sorted(reports,key=lambda r:r['runtime']['version'])
    for key in ('input_sha256','cost_sha256','strategy_sha256','rows'):
        need(a[key]==b[key],'same_fixed_'+key)
    return {'vectors_equal':a['vectors']==b['vectors'],'synthetic_cases_equal':a['cases']==b['cases'],
            'funding_reprocessing_fragments':[r['funding_reprocessing_fragment'] for r in (a,b)],
            'classification':'ENGINEERING_COMPARISON_NOT_RUNTIME_OR_FINANCIAL_ACCEPTANCE',
            'daily_capacity':'NOT_MEASURED_DO_NOT_EXTRAPOLATE'}


def confirm_child_exit(proc,state):
    """Bounded cleanup on every post-spawn path; no new child or release.

    Only an integer returned by poll/wait confirms exit. Failed signal delivery
    does not prove it. Retain errors and attempt wait/kill within finite bounds.
    """
    errors=[];code=None
    try:code=proc.poll()
    except Exception as exc:errors.append('poll:'+type(exc).__name__)
    if type(code) is not int:
        try:proc.terminate()
        except Exception as exc:errors.append('terminate:'+type(exc).__name__)
        try:code=proc.wait(timeout=1)
        except Exception as exc:errors.append('wait:'+type(exc).__name__)
        if type(code) is not int:
            try:proc.kill()
            except Exception as exc:errors.append('kill:'+type(exc).__name__)
            try:code=proc.wait(timeout=2)
            except Exception as exc:errors.append('final_wait:'+type(exc).__name__)
    state['exit_confirmed']=type(code) is int
    state['cleanup_errors']=errors
    if state['exit_confirmed']:
        state['exit_code']=code
        if state.get('status')=='RUNNING':state['status']='EXIT_CONFIRMED'
    else:state['status']='UNKNOWN_PROCESS_EXIT'
    return state['exit_confirmed']


def run_comparison(runtime_records,workspace_root,*,run_name,timeout_seconds=90):
    """Existing approved Worker handler calls this typed API, never arbitrary argv.

    runtime_records are two existing bound installation audit records with the
    exact five fields validated above. No keys/config/task tokens are accepted.
    Returns a persisted limited engineering receipt; does not retry or clean up.
    """
    need(type(run_name) is str and re.fullmatch('qf-ft-engineering-[A-Za-z0-9_-]{1,64}',run_name),'run_name')
    need(type(timeout_seconds) is int and 1<=timeout_seconds<=120,'deadline')
    root=Path(workspace_root);need(root.is_absolute() and root.is_dir(),'workspace')
    directory=root/run_name;need(not directory.exists(),'existing_run_not_overwritten');directory.mkdir(mode=0o700)
    receipt={'schema':SCHEMA,'status':'PRECHECK','economic_evidence':False,'production_execution':False,
             'daily_capacity':'NOT_MEASURED_DO_NOT_EXTRAPOLATE','slots':[]}
    target=directory/'receipt.json'
    persistence_failure=None
    def save():
        nonlocal persistence_failure
        if persistence_failure is not None:raise RuntimeError('engineering_compare:persistence_unconfirmed_no_retry')
        try:target.write_bytes(canonical(receipt)+b'\n')
        except Exception as exc:
            persistence_failure=type(exc).__name__
            raise
    save();start=time.monotonic();reports=[]
    try:
        need(type(runtime_records) is list and len(runtime_records)==2,'two_audit_records')
        need({r.get('version') for r in runtime_records}=={'2026.8','2026.9'},'version_pair')
        for record in sorted(runtime_records,key=lambda r:r['version']):
            validate_runtime(record)
            slot=directory/record['version'];slot.mkdir();home=slot/'home';home.mkdir()
            capsule=slot/'capsule.json';capsule.write_bytes(canonical({'runtime':record,'module_sha256':sha_file(__file__)})+b'\n')
            env={k:os.environ[k] for k in ('SystemRoot','WINDIR') if k in os.environ}
            env.update(HOME=str(home),USERPROFILE=str(home),APPDATA=str(home),LOCALAPPDATA=str(home),TMP=str(home),TEMP=str(home),PYTHONDONTWRITEBYTECODE='1',PATH=os.defpath)
            args=[record['python'],'-B','-I',str(Path(__file__).resolve()),'--child',str(capsule)]
            state={'version':record['version'],'status':'PREPARED','argv_kind':'FIXED_CHILD_ABI','cache':'none'}
            receipt['slots'].append(state);save()
            need(time.monotonic()-start<timeout_seconds,'deadline_before_launch')
            with (slot/'stdout.txt').open('wb') as out,(slot/'stderr.txt').open('wb') as err:
                proc=None
                try:
                    proc=subprocess.Popen(args,cwd=slot,env=env,stdout=out,stderr=err,shell=False)
                    state.update(spawned=True,pid=proc.pid,status='RUNNING');save();stamp=time.monotonic()
                    while proc.poll() is None:
                        oversize=(slot/'stdout.txt').stat().st_size>MAX_RAW or (slot/'stderr.txt').stat().st_size>MAX_RAW
                        if oversize or time.monotonic()-start>timeout_seconds:
                            state['status']='OUTPUT_LIMIT' if oversize else 'TIMEOUT'
                            raise ValueError('engineering_compare:'+state['status'])
                        time.sleep(0.02)
                finally:
                    if proc is not None:confirm_child_exit(proc,state)
                need(state.get('exit_confirmed') is True,'UNKNOWN_PROCESS_EXIT')
            state.update(exit_code=proc.returncode,elapsed_seconds=time.monotonic()-stamp,status='COLLECTED');save()
            need((slot/'stdout.txt').stat().st_size<=MAX_RAW and (slot/'stderr.txt').stat().st_size<=MAX_RAW,'raw_output_limit')
            need(time.monotonic()-start<=timeout_seconds,'deadline_at_collect')
            need(proc.returncode==0,'child_nonzero')
            result=slot/'result.json';need(not result.is_symlink() and result.is_file() and result.stat().st_size<=MAX_REPORT,'result_missing_or_oversize')
            report=json.loads(result.read_text());validate_report(report,record)
            state.update(result_sha256=sha_file(result),result_size_bytes=result.stat().st_size,measurements=report['measurements']);save()
            reports.append(report);validate_runtime(record)
        receipt['comparison']=compare_reports(reports);receipt['status']='COMPLETE_ENGINEERING_ONLY'
    except Exception as exc:
        receipt.update(status='UNKNOWN' if persistence_failure is not None or any(s.get('spawned') and s.get('exit_confirmed') is not True for s in receipt['slots']) else 'HELD',failure_type=type(exc).__name__,failure=str(exc)[:256])
    receipt['elapsed_seconds']=time.monotonic()-start
    receipt['storage_scope']='NEW_RUN_DIRECTORY_ONLY_NOT_ENVIRONMENT_SIZE_OR_DAILY_GROWTH'
    if persistence_failure is None:
        try:
            # Never publish COMPLETE before fallible directory postconditions.
            entries=list(directory.rglob('*'));files=[f for f in entries if not f.is_symlink() and f.is_file()]
            receipt['storage_bytes_before_final_receipt']=sum(f.stat().st_size for f in files)
            receipt['storage_files_before_final_receipt']=len(files)
            if any(f.is_symlink() for f in entries) or len(files)>64 or receipt['storage_bytes_before_final_receipt']>8*1024*1024:
                receipt.update(status='UNKNOWN' if receipt['status']=='UNKNOWN' else 'HELD',failure='engineering_compare:storage_or_symlink_bound')
        except Exception as exc:
            receipt.update(status='UNKNOWN' if persistence_failure is not None or receipt['status']=='UNKNOWN' else 'HELD',finalization_failure=type(exc).__name__)
        # Persist the postcondition outcome, including HELD after scan/stat
        # failure. A failed/partial write remains UNKNOWN without retry.
        try:save()
        except Exception as exc:
            receipt.update(status='UNKNOWN',finalization_failure=type(exc).__name__)
    if persistence_failure is not None:
        receipt.update(status='UNKNOWN',persistence='FAILED_OR_PARTIAL_NO_RETRY',persistence_failure=persistence_failure)
    return receipt


def run_comparison_request(request,runtime_records,workspace_root):
    """Adapter ABI: only fixed recipe, name and bounded deadline are task inputs.

    Existing handler supplies its trusted installation records/workspace. This
    function does not register an operation or bypass task admission.
    """
    need(type(request) is dict and set(request)=={'schema','input_id','run_name','timeout_seconds'},'request_fields')
    need(request['schema']=='qf_freqtrade_engineering_micro_request_v1','request_schema')
    need(request['input_id']=='synthetic-hourly-96-cost-v1','fixed_recipe')
    return run_comparison(runtime_records,workspace_root,run_name=request['run_name'],timeout_seconds=request['timeout_seconds'])


if __name__=='__main__':
    need(len(sys.argv)==3 and sys.argv[1]=='--child','only_fixed_child_cli')
    try:child(sys.argv[2])
    except Exception as exc:
        # Retain the original traceback in bounded stderr; never convert exit0
        # or incomplete output into a completed result.
        import traceback
        traceback.print_exc();sys.exit(2)
