"""Single-use guarded production transaction. Only the existing Hermes unit/link/home."""
import contextlib
from datetime import datetime,timezone
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import traceback

S=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade')
assert Path(__file__).resolve().parent==S
sys.path.insert(0,str(S))
import cutover_store as storage
from hermes_interlock import Interlock
H=Path('/opt/quant-fabric/09_configs/hermes')
OLD=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.0-20260902T003000+0800')
NEW=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.1-2237be355906-20260909')
LINK=OLD.parent/'hermes-agent'
UNIT='hermes-gateway-cloud-hub.service'
COMMIT='2237be355906fbe6065ce1815711eee52b2d646e'
RUN=S/'live-cutover-attempt4-20260909'
PRE=RUN/'preimage'
PROTECTED=(3628251,3840730,3840731,2959653)
GIB=1024**3
START=time.monotonic()
facts=[];phase='preflight';stopped=False;mutated=False;switched=False;candidate_started=False
markers={};locks=[];watchers={};baseline_files=None;protected={};exclusive=None;committed=False;old_pid=None
metrics=dict(min_disk_available=2**63,min_mem_available=2**63,peak_copy_logical=0,peak_copy_allocated=0,samples=0)
resource_error=None;done=threading.Event();last_resource_sample=0.0
interlock=None;run_created=False


def command(*args,timeout=20):
    return subprocess.check_output(args,text=True,stderr=subprocess.DEVNULL,timeout=timeout).strip()


def identity():
    data=dict(hostname=command('hostname'),region=command('curl','-fsS','--noproxy','*','--max-time','3','http://100.100.100.200/latest/meta-data/region-id'),
              instance_id=command('curl','-fsS','--noproxy','*','--max-time','3','http://100.100.100.200/latest/meta-data/instance-id'))
    assert data==dict(hostname='cloud-hub-01',region='cn-hongkong',instance_id='i-j6c5p1lit9c8w4oq4wlr')
    return data


def process(pid):
    p=Path('/proc')/str(pid)
    tail=(p/'stat').read_text().rsplit(')',1)[1].split()
    return dict(pid=pid,ppid=int(tail[1]),start_ticks=int(tail[19]),comm=(p/'comm').read_text().strip(),
                cwd=os.readlink(p/'cwd'),exe=os.readlink(p/'exe'))


def service():
    data=command('systemctl','show',UNIT,'-p','MainPID','-p','ActiveState','-p','SubState','-p','NRestarts','-p','KillMode')
    return dict(line.split('=',1) for line in data.splitlines())


def runtime():
    try:
        r=json.loads((H/'gateway_state.json').read_text())
        out={k:r.get(k) for k in ('pid','gateway_state','active_agents','updated_at','code_sha','code_version','session_store')}
        out['platforms']={k:{a:b for a,b in v.items() if a in ('state','writer_pid','needs_attention','error_code')}
                          for k,v in r.get('platforms',{}).items()}
        return out
    except (OSError,ValueError):return {}


def check_protected():
    for pid,before in protected.items():assert process(pid)==before,'PROTECTED_PROCESS_CHANGED'


def resources():
    global last_resource_sample
    fs=os.statvfs(H)
    mem=dict(x.split(':',1) for x in Path('/proc/meminfo').read_text().splitlines())
    disk=fs.f_bavail*fs.f_frsize;available=int(mem['MemAvailable'].split()[0])*1024
    logical=allocated=0
    # Historical failed snapshots still consume the same task budget.
    for root in [S/'realstate', *sorted(S.glob('live-cutover*'))]:
        if not root.is_dir():continue
        if not root.exists():continue
        for base,ds,files in os.walk(root):
            ds[:]=[d for d in ds if d!='source-ro']
            for name in files:
                with contextlib.suppress(FileNotFoundError):
                    st=(Path(base)/name).lstat();logical+=st.st_size;allocated+=st.st_blocks*512
    metrics['min_disk_available']=min(metrics['min_disk_available'],disk)
    metrics['min_mem_available']=min(metrics['min_mem_available'],available)
    metrics['peak_copy_logical']=max(metrics['peak_copy_logical'],logical)
    metrics['peak_copy_allocated']=max(metrics['peak_copy_allocated'],allocated)
    metrics['samples']+=1
    last_resource_sample=time.monotonic()
    if disk<6*GIB:return 'DISK_FLOOR'
    if available<GIB:return 'MEMORY_FLOOR'
    if logical>=2_450_000_000 or allocated>=3*GIB-50_000_000:return 'COPY_HEADROOM'
    return None


def monitor():
    global resource_error
    while not done.wait(.5):
        reason=resources()
        if reason:resource_error=reason


def guard():
    if interlock is not None:interlock.refresh()
    reason=resource_error
    if not reason and time.monotonic()-last_resource_sample>.5:reason=resources()
    if reason:raise RuntimeError('RESOURCE_'+reason)


def emit(event,**data):
    item=dict(event=event,utc=datetime.now(timezone.utc).isoformat(),elapsed=round(time.monotonic()-START,3),**data)
    facts.append(item);print(json.dumps(item),flush=True)
    if RUN.exists():(RUN/'receipt.json').write_text(json.dumps(dict(phase=phase,facts=facts,resources=metrics),indent=2)+'\n')


def holders():
    found=[]
    for p in Path('/proc').iterdir():
        if not p.name.isdigit() or int(p.name)==os.getpid():continue
        try:
            paths=[]
            for fd in (p/'fd').iterdir():
                try:
                    target=os.readlink(fd)
                    if target.startswith(str(H)+'/'):
                        rel=Path(target[len(str(H))+1:])
                        if rel.parts[0] not in storage.EXCLUDED_DIRS:paths.append(str(rel) if len(rel.parts)==1 else rel.parts[0]+'/*')
                except OSError:pass
            if paths:found.append(dict(pid=int(p.name),categories=sorted(set(paths))))
        except OSError:pass
    return found


def assert_quiescent():
    guard();check_protected()
    unit=service()
    assert unit['ActiveState'] in ('inactive','failed') and unit['MainPID']=='0','UNIT_NOT_STOPPED'
    assert not holders(),'FOREIGN_STATE_HOLDERS'


def assert_no_inflight_children():
    gateway_pid=old_pid or int(service()['MainPID'])
    rows={}
    for p in Path('/proc').iterdir():
        if p.name.isdigit():
            with contextlib.suppress(OSError,ValueError):rows[int(p.name)]=process(int(p.name))
    descendants={gateway_pid}
    while True:
        added={pid for pid,r in rows.items() if r['ppid'] in descendants}-descendants
        if not added:break
        descendants.update(added)
    wrapper='/opt/quant-fabric/10_scripts/hermes_gateway_cloud_hub_run.sh'
    def logger_helper(pid):
        r=rows[pid]
        argv=[os.fsdecode(x) for x in (Path('/proc')/str(pid)/'cmdline').read_bytes().split(b'\0') if x]
        if r['comm']=='tee':
            return (len(argv)==3 and Path(argv[0]).name=='tee' and argv[1]=='-a'
                    and argv[2] in ('/opt/quant-fabric/05_logs/hermes/gateway.log',
                                   '/opt/quant-fabric/05_logs/hermes/gateway.err')
                    and rows.get(r['ppid'],{}).get('comm')=='bash')
        if r['comm']=='bash':
            children=[p for p,v in rows.items() if v['ppid']==pid]
            return (r['ppid']==gateway_pid and len(argv)==2 and Path(argv[0]).name=='bash'
                    and argv[1]==wrapper and len(children)==1 and logger_helper(children[0])
                    and 0<=r['start_ticks']-rows[gateway_pid]['start_ticks']<=100)
        return False
    assert all(logger_helper(pid) for pid in descendants if pid!=gateway_pid),'INFLIGHT_GATEWAY_CHILD'
    c=sqlite3.connect((H/'cron/executions.db').as_uri()+'?mode=ro',uri=True)
    try:
        count=c.execute("SELECT COUNT(*) FROM executions WHERE status IN ('claimed','running')").fetchone()[0]
        assert count==0,'INFLIGHT_CRON_EXECUTION'
    finally:c.close()


def own_marker(name,body):
    path=H/name
    data=(json.dumps(body)+'\n').encode()
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
    markers[name]=hashlib.sha256(data).hexdigest()


def clear_markers():
    for name,sha in reversed(list(markers.items())):
        path=H/name
        assert path.exists() and storage.digest(path)==sha,'MAINTENANCE_MARKER_CHANGED'
        path.unlink()
    markers.clear()


def atomic_link(target):
    next_path=LINK.with_name(LINK.name+'.next-CODEX-QUANT-ROOT-ASCENT-20260909')
    assert LINK.is_symlink() and not next_path.exists() and not next_path.is_symlink()
    next_path.symlink_to(target);os.replace(next_path,LINK)
    fd=os.open(LINK.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
    assert LINK.resolve()==target


def wait_runtime(state,code,seconds=90,require_ticker=False):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        guard();check_protected();r=runtime();u=service();pid=int(u['MainPID'])
        if (u['ActiveState']=='active' and r.get('pid')==pid and r.get('gateway_state')==state
                and r.get('code_sha')==code and r.get('active_agents')==0
                and r.get('session_store',{}).get('status')=='ok'):
            platform=r.get('platforms',{}).get('qqbot',{})
            if platform.get('state')=='connected' and platform.get('writer_pid')==pid:
                heartbeat=H/'cron/ticker_heartbeat'
                if not require_ticker or (heartbeat.exists() and heartbeat.stat().st_mtime>candidate_wall):
                    return r
        time.sleep(1)
    raise TimeoutError('GATEWAY_READINESS_TIMEOUT')


def start_watchers():
    for row in json.loads((PRE/'manifest.private.json').read_text())['rows']:
        if row['kind']=='sqlite-backup-gzip':
            c=sqlite3.connect((H/row['path']).as_uri()+'?mode=ro',uri=True)
            watchers[row['path']]=(c,c.execute('PRAGMA data_version').fetchone()[0])


def close_watchers():
    for c,_ in watchers.values():c.close()
    watchers.clear()


def business_unchanged():
    if baseline_files is None:return False
    if any(c.execute('PRAGMA data_version').fetchone()[0]!=v for c,v in watchers.values()):return False
    current=storage.inventory(H,guard)
    return current==baseline_files


def main():
    global phase,stopped,mutated,switched,candidate_started,protected,baseline_files,exclusive,candidate_wall,committed,old_pid,interlock,run_created
    identity_data=identity()
    assert not RUN.exists(),'SINGLE_USE_TRANSACTION_ALREADY_EXISTS'
    assert LINK.resolve()==OLD
    assert command('git','-C',str(NEW),'rev-parse','HEAD')==COMMIT
    assert not command('git','-C',str(NEW),'status','--porcelain=v1')
    assert not command('git','-C',str(OLD),'status','--porcelain=v1')
    assert json.loads((S/'final-runtime-smoke.json').read_text())['candidate']==str(NEW)
    for version in ('old','new'):
        assert json.loads((S/('cutover-contract-'+version+'.json')).read_text())['result']=='NATIVE_MAINTENANCE_CONTRACTS_PASS'
    old_pid=int(service()['MainPID'])
    assert old_pid>0 and service()['KillMode']=='process'
    assert process(old_pid)['cwd']==str(OLD) and process(old_pid)['comm']=='hermes'
    assert runtime().get('pid')==old_pid and runtime().get('code_sha')=='29112bef099274229cadff79cdff7bf7b99c4b77'
    protected={pid:process(pid) for pid in PROTECTED}
    assert all(r['pid']==old_pid for r in holders()),'EXTERNAL_HERMES_WRITER'
    assert not (H/'ESTOP').exists() and not (H/'.drain_request.json').exists()
    assert not Path('/root/.hermes/ESTOP').exists()
    assert not any((H/n).exists() for n in ('.update_pending.json','.update_pending.claimed.json','.restart_pending.json','.planned_restart.json'))
    assert not any(p.is_file() for p in (H/'pending_messages').rglob('*'))
    assert not any(p.is_file() for p in (H/'hooks').rglob('*'))
    routes=json.loads((H/'sessions/sessions.json').read_text())
    assert not any(v.get('resume_pending') or v.get('restart_interrupted') for v in routes.values() if isinstance(v,dict))
    exclusive=(S/'live-cutover.exclusive.lock').open('a+')
    fcntl.flock(exclusive,fcntl.LOCK_EX|fcntl.LOCK_NB)
    RUN.mkdir(mode=0o700)
    run_created=True
    guard();threading.Thread(target=monitor,daemon=True).start()
    emit('PREFLIGHT_PASS',identity=identity_data,service=service(),runtime=runtime(),protected_processes=protected)
    interlock=Interlock(RUN,command)
    interlock_receipt=interlock.install()
    check_protected()
    emit('HERMES_ONLY_RUNTIME_START_INTERLOCK_INSTALLED',**interlock_receipt)
    # The successful restored rehearsal is byte-identical to its retained verified archive.
    # Retire ONLY this redundant generated working DB before taking the fresh preimage.
    working=S/'realstate/working/state.db'
    expected='feb9470f0e2c9d6267c4a89b88e80aad7ceab0eed9f9ace1198718f95c9c8df1'
    if working.exists():assert storage.digest(working,guard)==expected
    h=hashlib.sha256()
    with gzip.open(S/'realstate/preimage-schema26.db.gz','rb') as f:
        while chunk:=f.read(1024*1024):guard();h.update(chunk)
    assert h.hexdigest()==expected
    wal=Path(str(working)+'-wal')
    assert not wal.exists() or wal.stat().st_size==0
    working.unlink(missing_ok=True)
    for suffix in ('-wal','-shm'):
        p=Path(str(working)+suffix)
        if p.exists():p.unlink()
    emit('REDUNDANT_REHEARSAL_WORKING_COPY_RETIRED',archive_verified=True,archives_preserved=2)
    phase='drain'
    own_marker('ESTOP',dict(reason='CODEX-QUANT-ROOT-ASCENT-20260909 bounded Hermes upgrade',engaged_at=datetime.now(timezone.utc).isoformat()))
    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    epoch=boot+':'+Path('/proc/1/stat').read_text().rsplit(')',1)[1].split()[19]
    own_marker('.drain_request.json',dict(action='drain',requested_at=datetime.now(timezone.utc).isoformat(),
                                       principal='CODEX-QUANT-ROOT-ASCENT-20260909',epoch=epoch,suppress_notification=True))
    tick=(H/'cron/.tick.lock').open('a+')
    deadline=time.monotonic()+30
    while True:
        try:fcntl.flock(tick,fcntl.LOCK_EX|fcntl.LOCK_NB);break
        except BlockingIOError:
            guard();assert time.monotonic()<deadline;time.sleep(.5)
    locks.append(tick)
    wait_runtime('draining','29112bef099274229cadff79cdff7bf7b99c4b77',120)
    for _ in range(3):
        assert runtime().get('active_agents')==0;check_protected();time.sleep(1)
    assert_no_inflight_children()
    emit('NATIVE_DRAIN_AND_CRON_LOCK_HELD',active_agents=0)
    phase='stop_old'
    command('systemctl','stop',UNIT,timeout=245);stopped=True
    blocked_proof=interlock.prove_blocked_start()
    assert_quiescent()
    emit('OLD_UNIT_STOPPED',service=service(),all_state_holders_gone=True,start_interlock_proof=blocked_proof)
    before=storage.inventory(H,guard);time.sleep(2);assert storage.inventory(H,guard)==before,'STATE_NOT_QUIESCENT'
    emit('ALL_WRITERS_QUIESCED',foreign_state_holders=0)
    phase='fresh_preimage'
    manifest=storage.snapshot(H,PRE,guard,reusable_archives=(S/'realstate/preimage-schema26.db.gz',),
                              reusable_file_preimage=S/'live-cutover-attempt3-20260909/preimage')
    assert_quiescent();assert storage.inventory(H,guard)==before,'PREIMAGE_CONCURRENT_WRITE'
    # Preserve unit/wrapper preimages privately, without changing either.
    configs=[Path('/etc/systemd/system/hermes-gateway-cloud-hub.service'),
             Path('/etc/systemd/system/hermes-gateway-cloud-hub.service.d/10-killmode-process.conf'),
             Path('/opt/quant-fabric/10_scripts/hermes_gateway_cloud_hub_run.sh')]
    unit_hashes={str(p):storage.digest(p,guard) for p in configs}
    for i,p in enumerate(configs):storage.copy_file(p,RUN/'unit-preimage'/str(i),guard)
    (RUN/'unit-hashes.json').write_text(json.dumps(unit_hashes,indent=2)+'\n')
    emit('FRESH_PRIVATE_MULTISTORE_PREIMAGE_PASS',files=len(manifest['rows']),
         sqlite_stores=sum(r['kind']=='sqlite-backup-gzip' for r in manifest['rows']),
         protected_config_auth_memory_sessions=True,manifest_sha256=storage.digest(PRE/'manifest.private.json',guard))
    # Reserve the largest possible fresh-restore DB plus a failed-generation archive.
    # Current historical archives and compressed ordinary-file preimages are included.
    resources()
    state_row=next(r for r in manifest['rows'] if r['path']=='state.db')
    assert metrics['peak_copy_logical'] < 2_450_000_000
    current_copies=sum(p.stat().st_size for root in [S/'realstate',*S.glob('live-cutover*')]
                       if root.is_dir() for p in root.rglob('*') if p.is_file() and 'source-ro' not in p.parts)
    assert current_copies + state_row['bytes'] + 450_000_000 < 2_450_000_000, 'ROLLBACK_SPACE_NOT_RESERVED'
    phase='native_migrate';mutated=True
    env=dict(HOME=str(S/'build-home'),HERMES_HOME=str(H),PATH='/usr/bin:/bin',PYTHONDONTWRITEBYTECODE='1',HERMES_DISABLE_LAZY_INSTALLS='1',AWS_EC2_METADATA_DISABLED='true')
    child=subprocess.Popen(['unshare','--net','--fork',str(NEW/'venv/bin/python'),'-I','-B',str(S/'cutover_state_init.py')],env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,start_new_session=True)
    deadline=time.monotonic()+180
    while child.poll() is None:
        try:guard();assert time.monotonic()<deadline
        except Exception:
            os.killpg(child.pid,signal.SIGTERM);child.wait(timeout=10);raise
        time.sleep(.25)
    out=child.communicate()[0];result=json.loads(out)
    assert child.returncode==0 and result['result']=='NATIVE_LIVE_STATE_INIT_PASS'
    assert_quiescent();emit('NATIVE_MIGRATION_PASS',**result)
    baseline_files=storage.inventory(H,guard)
    start_watchers()
    phase='switch'
    assert LINK.resolve()==OLD
    atomic_link(NEW);switched=True
    interlock.allow_start()
    candidate_wall=time.time()
    command('systemctl','start',UNIT,timeout=30);stopped=False;candidate_started=True
    phase='held_smoke'
    r=wait_runtime('draining',COMMIT,120,require_ticker=True)
    pid=int(service()['MainPID']);assert process(pid)['cwd']==str(NEW)
    assert service()['NRestarts']=='0'
    assert storage.digest(H/'cron/jobs.json',guard)==before['cron/jobs.json'],'JOB_DEFINITIONS_CHANGED_WHILE_HELD'
    assert all(storage.digest(Path(p),guard)==h for p,h in unit_hashes.items())
    for c,_ in watchers.values():assert c.execute('PRAGMA quick_check').fetchone()==('ok',)
    emit('REAL_HELD_GATEWAY_PLATFORM_CRON_STATE_SMOKE_PASS',service=service(),runtime=r,
         cron_tick_lock_held=True,cron_heartbeat_fresh=True,jobs_bytes_unchanged=True,unit_wrapper_unchanged=True)
    interlock.restore_runtime_gate()
    emit('RUNTIME_UNIT_INTERLOCK_PREIMAGE_RESTORED',temporary_dropin_removed=True,original_conditions_restored=True)
    phase='release'
    clear_markers()
    for lock in locks:fcntl.flock(lock,fcntl.LOCK_UN);lock.close()
    locks.clear()
    committed=True
    close_watchers()
    r=wait_runtime('running',COMMIT,30,require_ticker=True)
    interlock.release_watchdog()
    check_protected();assert LINK.resolve()==NEW
    phase='complete'
    emit('CUTOVER_COMPLETE_NOT_ECONOMIC_ACCEPTANCE',service=service(),runtime=r,live_link=str(NEW),
         protected_processes_unchanged=True,cron_dispatch_released=True,
         temporary_start_interlock_restored=True,watchdog_maintenance_lock_released=True,
         no_manual_cron_tick=True,no_jobs_criteria_edits=True,pending_gaps=['No synthetic live platform message or model call','Natural cron/economic consumer acceptance remains independent'])


def recover(error):
    global phase,stopped,switched
    frames=[dict(file=Path(f.filename).name,line=f.lineno,function=f.name)
            for f in traceback.extract_tb(error.__traceback__)]
    reason=error.args[0] if error.args and isinstance(error.args[0],str) else ''
    safe_reason=reason if reason.replace('_','').isupper() and reason.replace('_','').isalpha() else None
    emit('TRANSITION_EXCEPTION',error_type=type(error).__name__,failed_phase=phase,
         controlled_reason=safe_reason,traceback_metadata_only=frames)
    if phase=='release':
        phase='post_release_verification_pending'
        emit('NO_AUTOROLLBACK_ACROSS_RELEASE_BOUNDARY',live_link=str(LINK.resolve()),service=service(),preserve_new_state=True)
        return
    if committed:
        phase='post_release_verification_pending'
        emit('NO_ROLLBACK_AFTER_BUSINESS_RELEASE',live_link=str(LINK.resolve()),service=service(),
             preserve_new_state=True)
        return
    if candidate_started:
        # Native ESTOP permits control commands and internal recovery. Therefore
        # neither the marker nor a zero active count proves no business writes.
        assert business_unchanged(),'POST_SWITCH_WRITES_UNKNOWN_AUTOROLLBACK_FORBIDDEN'
        interlock.block_start()
        command('systemctl','stop',UNIT,timeout=245);stopped=True
        assert business_unchanged(),'POST_SWITCH_WRITES_DURING_STOP_AUTOROLLBACK_FORBIDDEN'
    close_watchers()
    if mutated:
        assert_quiescent();phase='rollback'
        storage.restore(H,PRE,RUN/'failed-generation',guard)
        emit('FRESH_PREIMAGE_RESTORED',post_switch_business_writes=False)
    if switched:atomic_link(OLD);switched=False
    if interlock is not None:interlock.restore_runtime_gate()
    if stopped or (not candidate_started and service()['MainPID']=='0'):
        command('systemctl','start',UNIT,timeout=30);stopped=False
    if markers:clear_markers()
    for lock in locks:fcntl.flock(lock,fcntl.LOCK_UN);lock.close()
    locks.clear();check_protected()
    if interlock is not None:interlock.release_watchdog()
    phase='rolled_back'
    emit('ORIGINAL_RUNTIME_RESTORED',live_link=str(LINK.resolve()),service=service())


if __name__=='__main__':
    os.umask(0o077)
    code=1
    try:
        main();code=0
    except Exception as error:
        try:
            if run_created:recover(error)
            else:print(json.dumps(dict(result='PREFLIGHT_STOP',error_type=type(error).__name__)),flush=True)
        except Exception as rollback_error:
            phase='stopped_unsafe_transition'
            emit('AUTOMATIC_ROLLBACK_WITHHELD_OR_FAILED',error_type=type(rollback_error).__name__,
                 live_link=str(LINK.resolve()),service=service(),preserve_all_state=True,
                 instruction='Do not rewind state or clear maintenance without reviewing retained receipts')
    finally:
        done.set();close_watchers()
        if run_created:
            resources()
            (RUN/'receipt.json').write_text(json.dumps(dict(result=phase,exit_code=code,facts=facts,resources=metrics,
                                                          elapsed_seconds=round(time.monotonic()-START,3)),indent=2)+'\n')
            (RUN/'exit').write_text(str(code)+'\n')
    raise SystemExit(code)
