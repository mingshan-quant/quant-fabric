"""One fixed outer child; original core return/exception is authoritative.

Main owns admitted MaintenancePlan, bounded launch, complete archive/upload and
final consumption. This file is neither a dispatcher nor an OS sandbox.
"""
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import time

RUNTIME_PINS={
 'qf_freqtrade_backtesting_compare.py':'a4db4306e0fa1c26375f96e20ad876fe7ee878fe023a177088ef1448551def7b',
 'qf_freqtrade_backtesting_profiles.json':'199b9a17a74bcfe7d3997a58ec5e91a0b5d504754250f7206b26b9140d75e9ad',
 'qf_freqtrade_engineering_compare.py':'a4f250e4edc0fc14e245177aa685b94f27882e98a2adb1f008be22fb0840ac7f',
 'qf_freqtrade_engineering_profiles.json':'8d35fad6de702418920e4c683d85816c92fbfca40c4170558d7f1497c93604ce',
 'qf_freqtrade_engineering_strategy.py':'2b83cedec8dc11442c5e3588485bca7cae2a6773c163d202b26258d78779a0e9',
 'qf_freqtrade_offline_exchange.py':'58bdeb5fb9ea0dd1255474e35e6be2e816573985b70bdf29163fec0e514aa98b'}
BINDING_KEYS={'contract','task_id','claim_id','worker_generation','package_hash','source_hash','manifest_identity','ready_sha256'}
RUNTIME_KEYS={'version','python','python_sha256','source_root','sys_prefix'}
MAX_CAPSULE=64*1024
MAX_OUTCOME=4*1024*1024+64*1024

def need(ok,reason):
    if not ok:raise ValueError('core_outer:'+reason)
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
def sha(raw):return hashlib.sha256(raw).hexdigest()
def _hash(value):return type(value) is str and re.fullmatch('[a-f0-9]{64}',value) is not None
def _no_duplicates(items):
    out={}
    for k,v in items:
        need(k not in out,'duplicate_json_key');out[k]=v
    return out
def _bad_constant(value):raise ValueError('core_outer:nonfinite_json')
def _plain(path):
    s=path.lstat();need(not stat.S_ISLNK(s.st_mode) and not (getattr(s,'st_file_attributes',0)&0x400),'symlink_or_reparse')
    return s
def _path_identity(path):
    need(path.is_absolute() and path.resolve()==path,'path_identity')
    # Ancestors are inspected without reading their contents.
    for p in (path,*path.parents):_plain(p)
def _read(path,limit):
    _path_identity(path);s=_plain(path);need(stat.S_ISREG(s.st_mode) and s.st_size<=limit,'file_bound')
    with path.open('rb') as f:
        a=os.fstat(f.fileno());need((a.st_dev,a.st_ino)==(s.st_dev,s.st_ino),'opened_identity')
        raw=f.read(limit+1);b=os.fstat(f.fileno())
    c=_plain(path)
    need(len(raw)<=limit and len(raw)==a.st_size and (a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns)==(b.st_dev,b.st_ino,b.st_size,b.st_mtime_ns)==(c.st_dev,c.st_ino,c.st_size,c.st_mtime_ns),'file_drift')
    return raw
def load_capsule(path,pin):
    need(_hash(pin),'capsule_sha256');path=Path(path);raw=_read(path,MAX_CAPSULE);need(sha(raw)==pin,'capsule_drift')
    cap=json.loads(raw.decode('utf-8'),object_pairs_hook=_no_duplicates,parse_constant=_bad_constant)
    canonical(cap) # Also reject numeric overflow to inf, not just JSON constants.
    need(type(cap) is dict and set(cap)=={'schema','binding','request','runtime_records','workspace_root','delivery'},'capsule_fields')
    need(cap['schema']=='qf_core_outer_capsule_v1','capsule_schema')
    b=cap['binding'];need(type(b) is dict and set(b)==BINDING_KEYS,'binding_fields')
    need(b['contract']=='freqtrade-core-maintenance-20261008-r1','binding_contract')
    for k in ('task_id','claim_id'):
        need(type(b[k]) is str and 1<=len(b[k])<=128 and re.fullmatch('[A-Za-z0-9_.:-]+',b[k]),'binding_id')
    g=b['worker_generation'];need((type(g) is int and g>=0) or (type(g) is str and 1<=len(g)<=128 and re.fullmatch('[A-Za-z0-9_.:-]+',g)),'generation_type')
    need(all(_hash(b[k]) for k in ('package_hash','source_hash','manifest_identity','ready_sha256')),'binding_hash')
    request=cap['request'];need(type(request) is dict and set(request)=={'schema','input_id','run_name','timeout_seconds'},'request_fields')
    suffix=sha(canonical([b[k] for k in ('task_id','claim_id','worker_generation','package_hash','source_hash','manifest_identity')]))[:32]
    need(request['schema']=='qf_freqtrade_offline_core_request_v1' and request['input_id']=='synthetic-core-futures-hourly-v1','fixed_request')
    need(request['run_name']=='qf-ft-core-'+suffix and type(request['timeout_seconds']) is int and request['timeout_seconds']==120,'fixed_run_deadline')
    records=cap['runtime_records'];need(type(records) is list and len(records)==2,'runtime_count')
    for r,v in zip(records,('2026.8','2026.9')):
        need(type(r) is dict and set(r)==RUNTIME_KEYS and all(type(x) is str for x in r.values()),'runtime_fields')
        need(r['version']==v and _hash(r['python_sha256']),'runtime_order_or_pin')
        need(all(Path(r[k]).is_absolute() for k in ('python','source_root','sys_prefix')),'runtime_paths')
        if os.name=='nt':need(Path(r['python'])==Path(r['sys_prefix'])/'Scripts/python.exe','venv_entry')
    old=records[0]
    need(Path(sys.executable).resolve()==Path(old['python']).resolve() and Path(sys.prefix).resolve()==Path(old['sys_prefix']).resolve(),'outer_interpreter_identity')
    need(sha(_read(Path(sys.executable).resolve(),32*1024*1024))==old['python_sha256'],'outer_interpreter_sha256')
    need(type(cap['workspace_root']) is str,'workspace_type');root=Path(cap['workspace_root']);_path_identity(root);need(stat.S_ISDIR(_plain(root).st_mode),'workspace_directory')
    if os.name=='nt':need(root.drive.upper()=='D:','workspace_drive')
    attempt=root/(request['run_name']+'-outer');need(path==attempt/'capsule.json','capsule_attempt_identity')
    need(not os.path.lexists(root/request['run_name']),'existing_core_run')
    need(not os.path.lexists(attempt/'call-outcome.json') and not os.path.lexists(attempt/'call-outcome.partial.json'),'existing_outcome_no_retry')
    delivery=cap['delivery'];need(type(delivery) is dict and set(delivery)=={'runtime_pins'},'delivery_fields')
    need(type(delivery['runtime_pins']) is dict and delivery['runtime_pins']==RUNTIME_PINS,'fixed_runtime_pins')
    return cap,path.parent
def load_core():
    root=Path(__file__).resolve().parent
    for name,pin in RUNTIME_PINS.items():need(sha(_read(root/name,128*1024))==pin,'runtime_pin:'+name)
    path=root/'qf_freqtrade_backtesting_compare.py';spec=importlib.util.spec_from_file_location('bound_core_outer_comparison',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    need(Path(module.__file__).resolve()==path,'loaded_core_identity');return module
def publish_outcome(attempt,outcome):
    raw=canonical(outcome)+b'\n';need(len(raw)<=MAX_OUTCOME,'outcome_bound')
    temporary=attempt/'call-outcome.partial.json';target=attempt/'call-outcome.json'
    # link is an atomic, exclusive publish on the same NTFS/filesystem; unlike
    # POSIX rename it cannot silently replace an already existing outcome.
    # Any failure keeps its partial file and is never retried here.
    with temporary.open('xb') as f:
        need(f.write(raw)==len(raw),'outcome_short_write');f.flush();os.fsync(f.fileno())
    os.link(temporary,target)
    temporary.unlink() # Only this successful new temporary; never core originals.
def execute(path,pin):
    cap,attempt=load_capsule(path,pin);core=load_core();started=time.monotonic()
    out={'schema':'qf_core_outer_outcome_v1','capsule_sha256':pin,'kind':'UNKNOWN','final_return':None,'exception_type':None,'call_seconds':0.0}
    try:
        returned=core.run_comparison_request(cap['request'],cap['runtime_records'],Path(cap['workspace_root']))
    except BaseException as exc:out.update(kind='EXCEPTION',final_return=None,exception_type=type(exc).__name__)
    else:
        if type(returned) is dict:out.update(kind='RETURN',final_return=returned)
        else:print('core_outer:RETURN_OBJECT_UNKNOWN',file=sys.stderr)
    seconds=time.monotonic()-started;need(type(seconds) in (int,float) and math.isfinite(seconds) and seconds>=0,'call_duration');out['call_seconds']=seconds
    # Strict serialization is checked before touching either output file.
    try:need(len(canonical(out))+1<=MAX_OUTCOME,'outcome_bound')
    except BaseException as exc:
        print('core_outer:SERIALIZATION_UNKNOWN:'+type(exc).__name__,file=sys.stderr)
        out.update(kind='UNKNOWN',final_return=None,exception_type=None)
    publish_outcome(attempt,out)
    return out
def main():
    if not (len(sys.argv)==4 and sys.argv[1]=='--fixed-core-child'):
        print('core_outer:fixed_cli_only',file=sys.stderr);return 2
    # argv: script, flag, absolute capsule, capsule SHA; there is no extra mode.
    try:out=execute(sys.argv[2],sys.argv[3])
    except BaseException as exc:
        # Only class, never messages/stacks/environment. Missing/partial durable
        # outcome is UNKNOWN, including a killed outer or failed fsync/publish.
        print('core_outer:PRESERVATION_OR_PREFLIGHT_UNKNOWN:'+type(exc).__name__,file=sys.stderr);return 3
    return 0 if out['kind']=='RETURN' else 2 if out['kind']=='EXCEPTION' else 3
if __name__=='__main__':sys.exit(main())
