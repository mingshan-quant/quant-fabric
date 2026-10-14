"""Narrow original Hermes HOME/scripts once/no-agent finite issuer adapter.

One advance at E-300..E, then registration of its exact returned grant at E.
No signer implementation, resident scheduler, task dispatch or generic exec.
Any interrupted child/occupied attempt remains UNKNOWN; no automatic replay.
"""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import sys
import time

ROOT=Path('/opt/quant-fabric')
CONFIG='09_configs/deterministic_issuer_advance.json'
ACTIVATION='09_configs/deterministic_issuer_advance_activation.json'
READY_SHA='07bb6ca3520fab0d177f1e553bddd55e67ae014a5b71577a300add9b04022597'
MISSION='CODEX-QUANT-ROOT-ASCENT-20260909'
SHA=re.compile('[0-9a-f]{64}')

def need(ok,code):
    if not ok: raise ValueError('finite_epoch_native:'+code)

def sha(raw): return hashlib.sha256(raw).hexdigest()

def encoded(value): return (json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()

def decode(raw):
    def unique(pairs):
        result={}
        for key,value in pairs:
            need(key not in result,'duplicate_json_key');result[key]=value
        return result
    def finite(value):raise ValueError('finite_epoch_native:nonfinite_json')
    return json.loads(raw,object_pairs_hook=unique,parse_constant=finite)

def timestamp(value):
    result=datetime.fromisoformat(value.replace('Z','+00:00'))
    need(result.tzinfo is not None,'clock_timezone')
    return result

def protected(path,maximum=131072):
    path=Path(path)
    need(path.is_absolute() and path.resolve(strict=True)==path,'physical_file')
    for p in (path,*path.parents):
        st=p.lstat()
        need(not stat.S_ISLNK(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,'protected_owner')
    before=path.stat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=maximum,'bounded_regular')
    identity=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    fd=os.open(path,os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW)
    try:
        need(identity(os.fstat(fd))==identity(before),'opened_changed')
        with os.fdopen(fd,'rb',closefd=False) as f:raw=f.read(maximum+1)
        need(identity(os.fstat(fd))==identity(before),'read_changed')
    finally:os.close(fd)
    need(identity(path.stat())==identity(before) and len(raw)==before.st_size,'path_changed')
    return raw

def reference(root,value,maximum=131072):
    need(type(value) is dict and set(value)=={'path','sha256'} and
         type(value['path']) is str and type(value['sha256']) is str and SHA.fullmatch(value['sha256']),'reference')
    rel=Path(value['path'])
    need(not rel.is_absolute() and '..' not in rel.parts,'relative_reference')
    raw=protected(root/rel,maximum)
    need(sha(raw)==value['sha256'],'reference_drift')
    return root/rel,raw

def helper(home):
    path=home/'scripts/zero_model_intake_ready.py'
    raw=protected(path,524288);need(sha(raw)==READY_SHA,'original_READY_helper')
    spec=importlib.util.spec_from_file_location('_native_epoch_READY_identity',path)
    module=importlib.util.module_from_spec(spec)
    exec(compile(raw,str(path),'exec',dont_inherit=True),module.__dict__)
    return module

def configuration(root):
    raw=protected(root/CONFIG);cfg=decode(raw)
    fields={'schema_version','mission','home','script_sha256','python','bootstrap','profile',
            'owner_scope','issuer_entry','manifest','delegation','epoch','wait_seconds'}
    need(type(cfg) is dict and set(cfg)==fields and cfg['schema_version']=='hermes_native_finite_epoch_once_v1'
         and cfg['mission']==MISSION and type(cfg['epoch']) is int and 1<=cfg['epoch']<=32
         and type(cfg['wait_seconds']) is int and 1<=cfg['wait_seconds']<=3600,'config_fields')
    home=Path(cfg['home']);script=Path(__file__).absolute()
    need(home.is_absolute() and home.resolve(strict=True)==home and script==home/'scripts/finite_epoch_native_once.py'
         and sha(protected(script,524288))==cfg['script_sha256'],'HOME_script_identity')
    h=helper(home)
    python=h.executable_ref(root,cfg['python'])
    need(Path(sys.executable).resolve(strict=True)==python,'actual_script_interpreter')
    for key in ('bootstrap','profile','owner_scope','issuer_entry','manifest','delegation'):reference(root,cfg[key],1048576)
    profile=decode(reference(root,cfg['profile'])[1])
    directory=profile['source_directory']
    need(cfg['bootstrap']['path']==directory+'/research_run_bootstrap.py'
         and cfg['issuer_entry']['path']==directory+'/research_deterministic_grant.py'
         and profile['profiles']['control']['research_run_bootstrap.py']==cfg['bootstrap']['sha256']
         and profile['profiles']['control']['research_deterministic_grant.py']==cfg['issuer_entry']['sha256'],'RUN_entry_binding')
    manifest=decode(reference(root,cfg['manifest'])[1]);scope=manifest['deterministic_issuer_delegation']
    need(scope['schema_version']=='hermes_deterministic_RUN_role_delegation_v3'
         and scope['consumer_load_profile']==cfg['profile'] and scope['issuer_entry']==cfg['issuer_entry']
         and scope['issuer_python']==cfg['python'] and scope['issuer_uid']==os.geteuid(),'actual_scope_binding')
    pointer=decode(protected(root/'09_configs/deterministic_research_issuer.json'))
    need(pointer==cfg['delegation'],'actual_delegation_pointer')
    plan=decode(reference(root,scope['epoch_plan'])[1])
    need(plan['schema_version']=='deterministic_finite_epoch_plan_v2' and cfg['epoch']<=len(plan['epochs']),'finite_plan')
    row=plan['epochs'][cfg['epoch']-1]
    need(row['epoch']==cfg['epoch'] and timestamp(scope['not_before'])<=timestamp(row['not_before'])
         <timestamp(row['expires_at'])<=timestamp(scope['expires_at']),'separate_scope_epoch_windows')
    return cfg,sha(raw),h,scope,row

def frozen(path,value):
    raw=encoded(value);need(len(raw)<=16384,'receipt_bound')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o640)
    with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def command(root,cfg,operation,grant=None):
    need(operation in ('advance','register'),'operation_allowlist')
    need((operation=='register')==(grant is not None),'same_grant_argument')
    argv=[str(root/cfg['python']['path']),'-I','-B',str(root/cfg['bootstrap']['path']),
          '--root',str(root),'--profile',str(root/cfg['profile']['path']),
          '--profile-sha256',cfg['profile']['sha256'],'--owner-scope',str(root/cfg['owner_scope']['path']),
          '--owner-scope-sha256',cfg['owner_scope']['sha256'],'--entry',str(root/cfg['issuer_entry']['path']),
          '--entry-sha256',cfg['issuer_entry']['sha256'],'--','--root',str(root),'--operation',operation]
    if grant is not None:
        reference(root,grant,1048576)
        argv += ['--path',grant['path'],'--sha256',grant['sha256']]
    return argv

def invoke(argv,deadline):
    """One fixed subprocess, bounded pipes; never reissues after an unknown result."""
    limit=min(deadline,time.monotonic()+120)
    proc=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        cwd=str(ROOT),env={'PATH':'/usr/bin:/bin','PYTHONNOUSERSITE':'1','PYTHONDONTWRITEBYTECODE':'1'},start_new_session=True)
    buffers={proc.stdout:bytearray(),proc.stderr:bytearray()}
    first_error=None
    try:
        with selectors.DefaultSelector() as selected:
            for stream in buffers:os.set_blocking(stream.fileno(),False);selected.register(stream,selectors.EVENT_READ)
            while selected.get_map():
                need(time.monotonic()<limit,'child_deadline_UNKNOWN_no_retry')
                for key,_ in selected.select(min(.1,max(0,limit-time.monotonic()))):
                    chunk=os.read(key.fileobj.fileno(),4096)
                    if not chunk:selected.unregister(key.fileobj);continue
                    buffers[key.fileobj].extend(chunk)
                    need(len(buffers[key.fileobj])<=16384,'child_output_bound_UNKNOWN_no_retry')
        proc.wait(timeout=max(.001,limit-time.monotonic()))
        need(proc.returncode==0,'child_failed_UNKNOWN_no_retry')
        value=decode(buffers[proc.stdout])
        need(type(value) is dict,'child_receipt_shape')
        return value
    except BaseException as exc:
        first_error=exc
        raise
    finally:
        cleanup_errors=[]
        try:
            if proc.poll() is None:
                # Only our fixed child group. Grant/attempts remain uncertain.
                import signal
                os.killpg(proc.pid,signal.SIGKILL)
                proc.wait(timeout=5)
        except Exception as exc:cleanup_errors.append(exc)
        for stream in buffers:
            try:stream.close()
            except Exception as exc:cleanup_errors.append(exc)
        if cleanup_errors:
            if first_error is not None:
                first_error.add_note('native child cleanup UNKNOWN: '+','.join(type(e).__name__ for e in cleanup_errors))
            else:raise cleanup_errors[0]
        if first_error is None:
            need(time.monotonic()<limit,'child_terminal_deadline_UNKNOWN_no_retry')

def prepared(root,cfg,row,value):
    need(set(value)=={'status','epoch','grant','new_grant','registered','task_write','provider_calls'}
         and value['status']=='FINITE_EPOCH_ISSUED_WAITING_START' and type(value['epoch']) is int and value['epoch']==cfg['epoch']
         and type(value['new_grant']) is bool and value['registered'] is False
         and value['task_write'] is False and type(value['provider_calls']) is int and value['provider_calls']==0,'prepared_receipt')
    grant=value['grant'];signed=decode(reference(root,grant,1048576)[1])
    need(signed['schema_version']=='hermes_deterministic_finite_grant_v1'
         and signed['issuer_delegation']==cfg['delegation'] and signed['policy']['epoch']==cfg['epoch']
         and all(signed['policy'][key]==row[key] for key in row),'prepared_same_epoch_grant')
    # Cryptographic signature, actual catalog/resource and Registry validation
    # remain in original issuer/register, not this adapter's JSON sanity check.
    return grant

def registered(root,cfg,row,grant,value):
    fields={'schema_version','status','policy','grant','model_calls','provider_calls',
            'reserved_executions','reserved_worker_seconds','actual_worker_seconds','acceptance'}
    need(type(value) is dict and set(value) in (fields,fields|{'replay','registry_mutated'}),
         'registration_receipt_fields')
    need(set(value)==fields or (value['replay'] is True and value['registry_mutated'] is False),
         'registration_replay_fields')
    need(value['schema_version']=='deterministic_research_allocation_v1'
         and value['status']=='REGISTERED_READ_BACK_NOT_ACCEPTANCE' and value['grant']==grant
         and type(value['model_calls']) is int and value['model_calls']==0
         and type(value['provider_calls']) is int and value['provider_calls']==0
         and value['acceptance'] is False and value['actual_worker_seconds'] is None
         and type(value['reserved_executions']) is int
         and value['reserved_executions']==row['limits']['max_executions']
         and type(value['reserved_worker_seconds']) is int
         and value['reserved_worker_seconds']==row['limits']['max_executions']*row['limits']['max_task_seconds'],
         'registration_receipt_binding')
    signed=decode(reference(root,grant,1048576)[1])
    need(signed['issuer_delegation']==cfg['delegation']
         and all(signed['policy'][key]==row[key] for key in row),'registered_grant_changed')
    policy_path=Path('11_packages/research_supply')/row['policy_id']/'policy.json'
    need(value['policy']['path']==str(policy_path),'registration_policy_path')
    policy=decode(reference(root,value['policy'],1048576)[1])
    need(policy==signed['policy'],'registration_policy_binding')
    public=decode(protected(root/policy_path.parent/'publication.json'))
    need(public=={key:value[key] for key in fields},'registration_publication_readback')
    return value

def run(root=ROOT,runner=invoke,clock=time.monotonic,pause=time.sleep,now=lambda:datetime.now(timezone.utc)):
    need(not sys.argv[1:] and os.geteuid()==0,'fixed_no_arg_root_entry')
    cfg,cfgsha,h,scope,row=configuration(root)
    parent_pid=os.getppid();parent=h.process(parent_pid)
    need(parent['uid']==0,'native_parent')
    deadline=clock()+cfg['wait_seconds']
    directory=root/'11_packages/research_supply'/('native-epoch-once-'+cfgsha)
    h.protected_directory(directory.parent)
    directory.mkdir(mode=0o750) # Existing attempt refuses. Never an implicit recovery/retry.
    parent_fd=os.open(directory.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(parent_fd)
    finally:os.close(parent_fd)
    h.protected_directory(directory)
    ready={'schema_version':'hermes_native_epoch_READY_v1','config_sha256':cfgsha,'parent':parent,
        'script_pid':os.getpid(),'epoch':cfg['epoch'],'scope_not_before':scope['not_before'],
        'epoch_not_before':row['not_before'],'authority':False,'model_calls':0,'provider_calls':0}
    frozen(directory/'READY.json',ready)
    print(json.dumps(ready,sort_keys=True),flush=True)
    start,end=timestamp(row['not_before']),timestamp(row['expires_at'])
    def recheck():
        again,againsha,_,s,r=configuration(root)
        need(again==cfg and againsha==cfgsha and s==scope and r==row
             and os.getppid()==parent_pid and h.process(parent_pid)==parent,'native_custody_changed')
        active=decode(protected(root/ACTIVATION))
        need(set(active)=={'schema_version','mission','config_sha256','parent','epoch','not_before','expires_at'}
             and active['schema_version']=='hermes_native_epoch_activation_v1' and active['mission']==MISSION
             and active['config_sha256']==cfgsha and active['parent']==parent and active['epoch']==cfg['epoch'],
             'actual_parent_activation')
        n=now();a,z=timestamp(active['not_before']),timestamp(active['expires_at'])
        need(a<=n<z and 0<(z-a).total_seconds()<=3600 and clock()<deadline
             and timestamp(scope['not_before'])<=n<timestamp(scope['expires_at']),'active_clock_after_IO')
    try:
        # Wait for Main's exact physical-parent activation and the original <=300s preparation window.
        while clock()<deadline:
            if (root/ACTIVATION).exists() and (start-now()).total_seconds()<=300:break
            pause(min(.1,max(0,deadline-clock())))
        recheck()
        need(0<(start-now()).total_seconds()<=300,'prepare_must_precede_epoch')
        argv=command(root,cfg,'advance')
        frozen(directory/'prepare-attempt.json',{'epoch':cfg['epoch'],'config_sha256':cfgsha,'parent':parent,'retry':False})
        recheck();need(0<(start-now()).total_seconds()<=300,'last_prepare_clock')
        value=runner(argv,deadline)
        grant=prepared(root,cfg,row,value)
        frozen(directory/'PREPARED.json',{'config_sha256':cfgsha,'epoch':cfg['epoch'],'grant':grant,'receipt':value})
        while now()<start and clock()<deadline:pause(min(.1,max(0,deadline-clock())))
        reference(root,grant,1048576)
        argv=command(root,cfg,'register',grant)
        frozen(directory/'register-attempt.json',{'grant':grant,'config_sha256':cfgsha,'retry':False})
        recheck();need(start<=now()<end,'last_registration_clock')
        receipt=runner(argv,deadline)
        registered(root,cfg,row,grant,receipt)
        recheck();need(start<=now()<end,'registration_return_clock')
        frozen(directory/'REGISTERED.json',{'config_sha256':cfgsha,'epoch':cfg['epoch'],'grant':grant,'registration':receipt,
            'status':'EXACT_GRANT_REGISTRATION_RETURNED','economic_execution':False,
            'qualification':'HISTORICAL_CHILD_RETURN_NOT_FINAL_CUSTODY'})
        recheck();need(start<=now()<end,'terminal_record_clock_after_IO')
        print(json.dumps({'status':'EXACT_GRANT_REGISTRATION_RETURNED','epoch':cfg['epoch'],'grant':grant,
            'model_calls':0,'provider_calls':0,'economic_execution':False},sort_keys=True))
    except Exception as primary:
        try:
            frozen(directory/'HELD.json',{'status':'UNKNOWN_NATIVE_EPOCH_NO_AUTOMATIC_RETRY','epoch':cfg['epoch'],
                'config_sha256':cfgsha,'prepared_grant_retained':(directory/'PREPARED.json').exists(),
                'economic_execution':False,'primary_error_type':type(primary).__name__})
        except Exception as persistence:
            primary.add_note('HELD persistence UNKNOWN: '+type(persistence).__name__)
        raise

if __name__=='__main__':
    try:run()
    except Exception:
        print('{"status":"HELD_NATIVE_EPOCH_NO_RETRY"}',file=sys.stderr)
        raise SystemExit(2)
