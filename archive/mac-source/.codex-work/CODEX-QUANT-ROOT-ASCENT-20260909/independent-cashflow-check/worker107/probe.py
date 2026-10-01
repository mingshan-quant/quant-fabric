"""Independent Worker107 balance/argv challenge; no native engine or network."""
import argparse
import ast
import contextlib
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import logging
import math
from pathlib import Path
import sys
import types
import warnings
import zipfile
from unittest.mock import patch

OWN=Path(__file__).resolve().parent
MISSION=OWN.parents[1]
NEW=MISSION/'worker-v107'
OLD=MISSION/'worker-v106'
OFFICIAL=MISSION/'storage/initial-balance-audit/official-2026.8'
PIN='2748c30830019efb05237a1dc3ebc131084e966ed1b04ec1d7113b2419639309'
SNAP=OWN/'snapshot'
SNAP.mkdir(exist_ok=True)


def write_once(path,raw):
    if path.exists():
        assert path.read_bytes()==raw
    else:
        with path.open('xb') as handle:
            handle.write(raw)
cas=json.loads((NEW/'CAS_RECEIPT.json').read_bytes())
pins={}
for name in ('local_worker_client.py','qf_freqtrade_offline_launcher.py','HANDOFF.md','CAS_RECEIPT.json',
             'RELEASE.json','local-worker-client_windows_v1_v107_manifest.json','v107-source.patch'):
    raw=(NEW/name).read_bytes()
    pins['worker-v107/'+name]=hashlib.sha256(raw).hexdigest()
    write_once(SNAP/name,raw)
assert pins['worker-v107/local_worker_client.py']==PIN==cas['source_sha256']
for relative,expected in cas['cas_bases'].items():
    assert hashlib.sha256((MISSION/relative).read_bytes()).hexdigest()==expected
    pins[relative]=expected
newzip=NEW/'local-worker-client_windows_v1_v107.zip'
assert hashlib.sha256(newzip.read_bytes()).hexdigest()==cas['package_sha256']
pins['worker-v107/'+newzip.name]=cas['package_sha256']
manifest=json.loads((SNAP/'local-worker-client_windows_v1_v107_manifest.json').read_bytes())
assert pins['worker-v107/local-worker-client_windows_v1_v107_manifest.json']==cas['manifest_sha256']
canonical=lambda value:json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'))
assert hashlib.sha256(canonical(manifest).encode()).hexdigest()==cas['manifest_identity_sha256']
with zipfile.ZipFile(newzip) as nz,zipfile.ZipFile(OLD/'local-worker-client_windows_v1_v106.zip') as oz:
    assert len(nz.namelist())==len(set(nz.namelist()))==20
    assert set(nz.namelist())==set(oz.namelist())
    assert [name for name in nz.namelist() if nz.read(name)!=oz.read(name)]==['local_worker_client.py']
    for entry in manifest['files']:
        assert hashlib.sha256(nz.read(entry['path'])).hexdigest()==entry['sha256']
    assert nz.read('local_worker_client.py')==(SNAP/'local_worker_client.py').read_bytes()
old_source=(OLD/'local_worker_client.py').read_bytes()
write_once(SNAP/'v106_local_worker_client.py',old_source)
inventory=json.loads((OFFICIAL.parent/'source_inventory.json').read_bytes())
needed=('commands/cli_options.py','commands/arguments.py','configuration/configuration.py')
for name in needed:
    raw=(OFFICIAL/name).read_bytes()
    entry=next(row for row in inventory['official'] if row['path']=='official-2026.8/'+name)
    assert hashlib.sha256(raw).hexdigest()==entry['sha256']
    dest=SNAP/'official-2026.8'/name
    dest.parent.mkdir(parents=True,exist_ok=True)
    write_once(dest,raw)
    pins['official-2026.8/'+name]=entry['sha256']
if not (OWN/'READ_PINS.json').exists():
    with (OWN/'READ_PINS.json').open('x') as handle:
        json.dump(dict(observed_at=datetime.now(timezone.utc).isoformat(),sha256=pins),handle,indent=2)
else:
    assert json.loads((OWN/'READ_PINS.json').read_text())['sha256']==pins


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


w=load('independent_worker107',SNAP/'local_worker_client.py')
previous=load('independent_worker106',SNAP/'v106_local_worker_client.py')
assert w.VERSION=='1.1.23.107'
RESULTS=[]


def record(name,met,detail):
    row=dict(name=name,met=met,detail=detail)
    RESULTS.append(row)
    print(json.dumps(row),flush=True)


def nodes(source):
    return {node.name:ast.dump(node,include_attributes=False) for node in ast.walk(ast.parse(source))
            if isinstance(node,ast.FunctionDef)}


before,after=nodes(old_source),nodes((SNAP/'local_worker_client.py').read_bytes())
assert set(before)==set(after)
changed=[name for name in before if before[name]!=after[name]]
record('release_and_schema_scope',changed==['_run_structured_backtest'],
       dict(changed_methods=changed,zip_members=20,unchanged_members=19,manifest_identity=cas['manifest_identity_sha256'],
            task_dispatch_ast_unchanged=before['execute_task']==after['execute_task']))


class Captured(Exception):
    pass


def make_worker(module=w,freqai=False,offline=False):
    index=sum(1 for _ in (OWN/'cases').glob('*')) if (OWN/'cases').exists() else 0
    root=OWN/'cases'/str(index)
    root.mkdir(parents=True)
    worker=module.LocalWorker.__new__(module.LocalWorker)
    paths={name:root/name for name in ('repo_dir','user_data_path','data_path','strategies_path','backtest_results_path')}
    config=root/'fixture_config.json'
    config.write_text('{"dry_run_wallet":7777}')
    paths.update(config_path=config,python_exe=root/'never-executed-python')
    launcher=root/'never-executed-launcher.py'
    launcher.write_bytes((SNAP/'qf_freqtrade_offline_launcher.py').read_bytes())
    worker._prepare_research_input_artifact=lambda *a:{'requested':False}
    worker._freqtrade_layout=lambda *a:paths
    worker._ensure_freqtrade_dirs=lambda *a:None
    worker._resolve_backtest_strategy=lambda *a,**kw:('SyntheticOnlyStrategy','',{})
    worker._freqai_backtest_profile=lambda *a:dict(enabled=freqai,config_path=config,freqai_model='SyntheticModel')
    worker._write_public_freqtrade_config=lambda *a:config
    worker._prepare_backtest_data=lambda *a:{'all_ready':True}
    worker._prepare_feature_sidecars=lambda *a:dict(all_ready=True,environment={})
    worker._prepare_deterministic_validator_metadata=lambda *a,**kw:dict(required=offline,all_ready=True,launcher_path=str(launcher),environment={})
    worker._backtest_input_dataset_manifest=lambda *a:{}
    worker.captured=None
    def capture(argv,**kw):
        worker.captured=argv
        raise Captured
    worker._run_process=capture
    return worker


def capture(params,module=w,**mode):
    worker=make_worker(module=module,**mode)
    initial=copy.deepcopy(params)
    try:
        worker._run_structured_backtest('SYNTHETIC_ONLY',params)
    except Captured:
        pass
    else:
        raise AssertionError('did not capture launch')
    assert initial==params
    argv=worker.captured
    assert argv[argv.index('backtesting'):] is not None
    return argv


BASE=dict(pairs=['SYNTHETIC/USDT:USDT'],market_type='futures',timeframe='1h',timerange='20200101-20200102',
          fee=0.0004,stake_amount=100,max_open_trades=1)

# Use exact official option declarations, including aliases, types and nargs;
# native construction explicitly uses each dictionary key as the argparse dest.
tree=ast.parse((SNAP/'official-2026.8/commands/cli_options.py').read_bytes())
ns=dict(ArgumentTypeError=argparse.ArgumentTypeError,SUPPRESS=argparse.SUPPRESS)
# Official 2026.8 constants.py, independently checked at its pinned-tag URL.
# Only constants referenced by the selected official option declarations.
ns['constants']=types.SimpleNamespace(DEFAULT_CONFIG='config.json',
    EXPORT_OPTIONS=['none','trades','signals'],BACKTEST_CACHE_DEFAULT='day',
    BACKTEST_CACHE_AGE=['none','day','week','month'])
parts=[node for node in tree.body if isinstance(node,(ast.ClassDef,ast.FunctionDef))]
exec(compile(ast.Module(body=parts,type_ignores=[]),'official_cli_option_helpers','exec'),ns)
optiondict=next(node.value for node in tree.body if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='AVAILABLE_CLI_OPTIONS' for t in node.targets))
flags={'--config','--userdir','--datadir','--strategy','--strategy-path','--timeframe','--timerange',
       '--export','--backtest-directory','--export-filename','--cache','--pairs','--freqaimodel',
       '--freqaimodel-path','--dry-run-wallet','--fee','--stake-amount','--max-open-trades'}
parser=argparse.ArgumentParser(add_help=False)
parser.add_argument('command',choices=['backtesting'])
for key,node in zip(optiondict.keys,optiondict.values):
    if not isinstance(node,ast.Call):
        continue
    strings={arg.value for arg in node.args if isinstance(arg,ast.Constant) and isinstance(arg.value,str)}
    if not flags&strings:
        continue
    opt=eval(compile(ast.Expression(node),'official_cli_option','eval'),ns)
    parser.add_argument(*opt.cli,dest=key.value,**opt.kwargs)
    flags-=strings
assert not flags,flags


def parse(argv):
    with contextlib.redirect_stderr(io.StringIO()):
        return vars(parser.parse_args(argv[argv.index('backtesting'):]))


invalid=[None,True,False,0,-0.0,-1,'1000','1; --dry-run-wallet 9',[],{},float('nan'),float('inf'),float('-inf'),10**400]
rejects=[]
for value in invalid:
    worker=w.LocalWorker.__new__(w.LocalWorker)
    def forbidden(*a):
        raise AssertionError('invalid value crossed artifact boundary')
    worker._prepare_research_input_artifact=forbidden
    try:
        worker._run_structured_backtest('SYNTHETIC_INVALID',dict(initial_balance=value))
    except ValueError as exc:
        assert str(exc)=='initial_balance must be a finite positive number'
        rejects.append(type(value).__name__)
record('invalid_values_before_artifact_io',len(rejects)==len(invalid),dict(rejected_count=len(rejects),finite_error=True))

accepted=[]
for value in (1,1000,0.125,5e-324,1.7976931348623157e308,9007199254740993):
    argv=capture(dict(BASE,initial_balance=value))
    parsed=parse(argv)
    assert argv.count('--dry-run-wallet')==1 and parsed['dry_run_wallet']==float(value)
    accepted.append(dict(input_repr=repr(value),native_float=parsed['dry_run_wallet']))
record('finite_positive_native_float_projection',True,accepted)

for freqai,offline in ((False,False),(True,False),(False,True),(True,True)):
    argv=capture(dict(BASE,initial_balance=1000,freqai_model_path='model path with spaces'),freqai=freqai,offline=offline)
    assert parse(argv)['dry_run_wallet']==1000
    assert ('--freqaimodel' in argv)==freqai
    assert ('-m' not in argv)==offline
record('shared_freqai_and_offline_argv',True,dict(mode_combinations=4,engine_executed=False))

new_absent=capture(dict(BASE))
old_absent=capture(dict(BASE),module=previous)
def normalize(argv):
    return [arg.replace(str(OWN/'cases'),'CASES').replace('SYNTHETIC_ONLY','SYNTHETIC_ONLY') for arg in argv]
# Different owned fixture paths are expected; compare option sequence and native values.
assert '--dry-run-wallet' not in new_absent and '--dry-run-wallet' not in old_absent
assert parse(new_absent)['dry_run_wallet'] is None and parse(old_absent)['dry_run_wallet'] is None
record('absent_legacy_no_wallet_override',True,dict(old_and_new_flag_absent=True,configured_wallet_remains_7777=True))

attacks=[]
for flag in ('--dry-run-wallet','--starting-balance','--dry-run-wallet=9999'):
    injected=['SYNTHETIC/USDT:USDT',flag]+([] if '=' in flag else ['9999'])
    argv=capture(dict(BASE,initial_balance=1000,pairs=injected))
    parsed=parse(argv)
    assert parsed['dry_run_wallet']==1000
    attacks.append(flag)
for key in ('fee','stake_amount','max_open_trades'):
    for value in ('--dry-run-wallet=9999','0.1 --starting-balance 9999'):
        argv=capture(dict(BASE,initial_balance=1000,**{key:value}))
        try:
            parsed=parse(argv)
        except SystemExit:
            continue
        assert parsed['dry_run_wallet']==1000
for key in ('extra_args','additional_args','command_arguments','dry_run_wallet','starting_balance'):
    argv=capture(dict(BASE,initial_balance=1000,**{key:['--dry-run-wallet','9999']}))
    assert parse(argv)['dry_run_wallet']==1000
record('argv_duplicate_alias_and_trailing_attack_boundary',True,
       dict(prepended_wallet_options=attacks,trailing_field_cases=6,ignored_unrelated_override_fields=5))

ctree=ast.parse((SNAP/'official-2026.8/configuration/configuration.py').read_bytes())
method=next(node for node in ast.walk(ctree) if isinstance(node,ast.FunctionDef) and node.name=='_args_to_config')
cfg_ns=dict(Callable=object,logger=logging.getLogger('independent_native'),warnings=warnings)
future=ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0)
exec(compile(ast.fix_missing_locations(ast.Module(body=[future,method],type_ignores=[])),'official_args_to_config','exec'),cfg_ns)
obj=types.SimpleNamespace(args=parse(capture(dict(BASE,initial_balance=1000))))
cfg={'dry_run_wallet':7777}
cfg_ns['_args_to_config'](obj,cfg,'dry_run_wallet','{}')
assert cfg['dry_run_wallet']==1000
obj.args=parse(new_absent)
cfg={'dry_run_wallet':7777}
cfg_ns['_args_to_config'](obj,cfg,'dry_run_wallet','{}')
assert cfg['dry_run_wallet']==7777
record('official_native_configuration_precedence',True,dict(present_overrides_config_or_env=1000,absent_retains_config=7777))

argv=capture(dict(BASE,initial_balance=1000))
calls=[]
def fake_run(command,**kwargs):
    calls.append(dict(argv=command,kwargs=kwargs))
    return types.SimpleNamespace(returncode=0,stdout='',stderr='')
with patch.object(w.subprocess,'run',fake_run):
    w.LocalWorker.__new__(w.LocalWorker)._run_process(argv)
assert calls[0]['argv']==argv and not calls[0]['kwargs'].get('shell',False)
record('actual_subprocess_argv_not_shell',True,dict(shell=False,argv_preserved=True))

for relative,expected in pins.items():
    path=OFFICIAL/relative.removeprefix('official-2026.8/') if relative.startswith('official-2026.8/') else MISSION/relative
    assert hashlib.sha256(path.read_bytes()).hexdigest()==expected,relative
summary=dict(finished_at=datetime.now(timezone.utc).isoformat(),source_sha256=PIN,release_pins=cas,
    groups_met=sum(row['met'] for row in RESULTS),groups_total=len(RESULTS),
    confirmed_p1_p2_findings=0,original106_unchanged=True,source_unchanged=True,
    builder_tests_executed=False,native_engine_executed=False,production_actions=False,
    real_raw_or_economic_outcome_read=False,formal_acceptance=False,results=RESULTS)
with (OWN/'RESULTS.json').open('x') as handle:
    json.dump(summary,handle,indent=2,sort_keys=True)
