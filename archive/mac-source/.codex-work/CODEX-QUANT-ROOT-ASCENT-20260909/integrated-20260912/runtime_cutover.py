"""Single-use Hermes-only integration; no model calls or economic task writes."""
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
import traceback

B=Path(__file__).resolve().parent
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
S=B/'hermes-upgrade';HOME=R/'09_configs/hermes';LINK=R/'06_services/hermes/hermes-agent'
OLD=LINK.parent/'hermes-agent-v0.21.1-2237be355906-20260909'
NEW=LINK.parent/'hermes-agent-v0.21.2-939e45c91d75-20260912'
SHA='939e45c91d751fadd94dcd1b873ac3cb44846213'
OLD_SHA='2237be355906fbe6065ce1815711eee52b2d646e'
UNIT='hermes-gateway-cloud-hub.service'
RUN=S/'main-cutover-attempt1';TX=S/'main-upgrade-attempt1'
FLASH=B/'flash-migration/main-model-attempt1'
sys.path.insert(0,str(D/'hermes-upgrade'))
from hermes_interlock import Interlock
sys.path.insert(0,str(B/'flash-migration'))
import flash_migration as flash
sys.path.insert(0,str(S))
from inspect_hub import identity
from transaction import production_gate

events=[];phase='preflight';markers={};tick=None;interlock=None
stopped=False;switched=False;candidate_started=False;released=False;flash_applied=False
started=time.monotonic();stop_refresh=threading.Event();refresh_error=[]
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def command(*a,timeout=30):
    return subprocess.check_output(a,text=True,stderr=subprocess.DEVNULL,timeout=timeout).strip()

def emit(event,**values):
    item={'event':event,'at':datetime.now(timezone.utc).isoformat(),'elapsed':round(time.monotonic()-started,3),**values}
    events.append(item);print(json.dumps(item),flush=True)
    if RUN.exists():
        flash.atomic(RUN/'receipt.json',json.dumps({'phase':phase,'events':events},indent=2).encode(),0o600)

def service():
    return dict(v.split('=',1) for v in command('systemctl','show',UNIT,'-p','MainPID','-p','ActiveState','-p','NRestarts','-p','KillMode').splitlines())

def runtime():
    data=json.loads((HOME/'gateway_state.json').read_text())
    return {k:data.get(k) for k in ('pid','code_sha','code_version','active_agents','gateway_state','session_store','platforms')}

def guard():
    assert not refresh_error,'INTERLOCK_REFRESH_FAILED'
    st=os.statvfs(HOME);assert st.f_bavail*st.f_frsize>6*1024**3,'RECOVERY_SPACE_FLOOR'
    if interlock is not None:interlock.refresh()

def refresh():
    while not stop_refresh.wait(2):
        try:
            path=Path('/tmp/quant_fabric_qq_soul_healthcheck.lock')
            pin=interlock.owned.get(path)
            if pin and path.exists():
                assert digest(path)==pin
                os.utime(path,None)
        except Exception as e:refresh_error.append(type(e).__name__);return

def own_marker(name,data):
    path=HOME/name;raw=json.dumps(data).encode()
    with path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    markers[name]=digest(path)

def clear_markers():
    for name,pin in reversed(list(markers.items())):
        path=HOME/name;assert digest(path)==pin,'MAINTENANCE_OWNERSHIP_CHANGED';path.unlink()
    markers.clear()

def lock_tick():
    global tick
    assert tick is None
    tick=(HOME/'cron/.tick.lock').open('a')
    deadline=time.monotonic()+30
    while True:
        try:fcntl.flock(tick,fcntl.LOCK_EX|fcntl.LOCK_NB);return
        except BlockingIOError:
            guard();assert time.monotonic()<deadline,'CRON_IN_FLIGHT';time.sleep(.5)

def unlock_tick():
    global tick
    if tick is not None:fcntl.flock(tick,fcntl.LOCK_UN);tick.close();tick=None

def idle_children(pid):
    records={}
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():continue
        with contextlib.suppress(FileNotFoundError,PermissionError):
            a=[x.decode() for x in (p/'cmdline').read_bytes().split(b'\0') if x]
            records[int(p.name)]=(int((p/'stat').read_text().rsplit(')',1)[1].split()[1]),a)
    descendants={pid}
    while True:
        more={n for n,(parent,_) in records.items() if parent in descendants}-descendants
        if not more:break
        descendants|=more
    for n in descendants-{pid}:
        parent,a=records[n]
        tee=(len(a)==3 and Path(a[0]).name=='tee' and a[1]=='-a' and a[2] in (str(R/'05_logs/hermes/gateway.log'),str(R/'05_logs/hermes/gateway.err')))
        wrapper=(len(a)==2 and Path(a[0]).name=='bash' and a[1]==str(R/'10_scripts/hermes_gateway_cloud_hub_run.sh') and parent==pid)
        assert tee or wrapper,'ACTIVE_HERMES_CHILD'
    c=sqlite3.connect((HOME/'cron/executions.db').as_uri()+'?mode=ro',uri=True,timeout=2)
    try:assert c.execute("SELECT count(*) FROM executions WHERE status IN ('claimed','running')").fetchone()[0]==0,'ACTIVE_CRON_EXECUTION'
    finally:c.close()

def wait_state(expected,code,after=0,seconds=120):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        guard();s=service();r=runtime();q=(r.get('platforms') or {}).get('qqbot',{})
        if (s['ActiveState']=='active' and r.get('pid')==int(s['MainPID']) and r.get('code_sha')==code and r.get('gateway_state')==expected and r.get('active_agents')==0 and (r.get('session_store') or {}).get('status')=='ok' and q.get('state')=='connected' and q.get('writer_pid')==int(s['MainPID'])):
            if not after or (HOME/'cron/ticker_heartbeat').stat().st_mtime>after:return r
        time.sleep(1)
    raise TimeoutError('HELD_GATEWAY_READINESS')

def transaction(mode):
    # Child owns the native tick lock; the main parent must not hold a competing fd.
    assert tick is None
    args=[str(OLD/'venv/bin/python'),'-B',str(S/'transaction.py'),mode,'--home',str(HOME),'--link',str(LINK),'--run',str(TX),'--start-block-marker',str(interlock.marker),'--main-integrator-authorized']
    child=subprocess.Popen(args,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    (RUN/'transaction-child.json').write_text(json.dumps({'pid':child.pid,'mode':mode}))
    # Never kill a state transaction merely because the SSH caller waited too long.
    stdout,stderr=child.communicate(timeout=600)
    if child.returncode:
        (RUN/('transaction-'+mode+'.private.log')).write_text(stdout+stderr)
        raise RuntimeError('CODE_STATE_TRANSACTION_FAILED')
    return json.loads(stdout)

def main():
    global phase,interlock,stopped,switched,candidate_started,released,flash_applied
    identity();assert B==D/'integrated-20260912'
    assert digest(S/'candidate-manifest.json')=='4fd40112e2f395e08a6b4f7e054647873d85eaa8f2b55dc8d4c18d91efe5c391'
    assert digest(S/'transaction.py')=='2fa54d4e9a30b4e4902606105617975c4ec3e3b750fc1760cc6d08db0ec4b896'
    assert LINK.resolve()==OLD and not RUN.exists() and not TX.exists() and not FLASH.exists()
    assert command('git','-C',str(NEW),'rev-parse','HEAD')==SHA
    assert not command('git','-C',str(NEW),'status','--porcelain=v1','--untracked-files=no')
    assert runtime()['code_sha']==OLD_SHA and runtime()['active_agents']==0
    assert not any((HOME/n).exists() for n in ['ESTOP','.drain_request.json','.update_pending.json','.restart_pending.json','.planned_restart.json'])
    assert not any(p.is_file() for p in (HOME/'pending_messages').rglob('*'))
    assert not any(p.is_file() for p in (HOME/'hooks').rglob('*'))
    routes=json.loads((HOME/'sessions/sessions.json').read_text())
    assert not any(v.get('resume_pending') or v.get('restart_interrupted') for v in routes.values() if isinstance(v,dict))
    old_pid=int(service()['MainPID']);idle_children(old_pid)
    pinned=[R/'00_root_seed/current_root_package.json',R/'10_scripts/hermes_gateway_cloud_hub_run.sh',Path('/etc/systemd/system')/UNIT]
    pins={str(p):digest(p) for p in pinned}
    RUN.mkdir(mode=0o700);guard();emit('PREFLIGHT_OK',old_pid=old_pid,pins=pins)
    interlock=Interlock(RUN,command);emit('INTERLOCK',proof=interlock.install())
    threading.Thread(target=refresh,daemon=True).start()
    phase='drain'
    own_marker('ESTOP',{'reason':'bounded authorized Hermes/Flash integration','at':datetime.now(timezone.utc).isoformat()})
    epoch=Path('/proc/sys/kernel/random/boot_id').read_text().strip()+':'+Path('/proc/1/stat').read_text().rsplit(')',1)[1].split()[19]
    own_marker('.drain_request.json',{'action':'drain','requested_at':datetime.now(timezone.utc).isoformat(),'principal':'CODEX-QUANT-ROOT-ASCENT-20260909','epoch':epoch,'suppress_notification':True})
    lock_tick();wait_state('draining',OLD_SHA);idle_children(old_pid)
    command('systemctl','stop',UNIT,timeout=245);stopped=True
    emit('STOPPED',proof=interlock.prove_blocked_start())
    unlock_tick();production_gate(HOME,interlock.marker)
    phase='model_patch';lock_tick()
    plan,_=flash.build_plan(HOME)
    (RUN/'model-plan.json').write_text(json.dumps(plan,indent=2))
    journal=flash.commit(HOME,FLASH,plan['plan_sha256']);flash_applied=True
    emit('MODEL_PATCH_APPLIED',plan_sha256=plan['plan_sha256'],files=[i['name'] for i in journal['files']])
    jobs_pin=digest(HOME/'cron/jobs.json');unlock_tick()
    phase='code_state';emit('CODE_STATE_TRANSACTION',proof=transaction('prepare'));switched=True
    phase='held_start';lock_tick();interlock.allow_start();wall=time.time()
    command('systemctl','start',UNIT,timeout=35);stopped=False;candidate_started=True
    state=wait_state('draining',SHA,after=wall)
    pid=int(service()['MainPID']);assert (Path('/proc')/str(pid)/'cwd').resolve()==NEW
    assert digest(HOME/'cron/jobs.json')==jobs_pin
    assert all(digest(Path(p))==pin for p,pin in pins.items())
    route={k:v for x in (Path('/proc')/str(pid)/'environ').read_bytes().split(b'\0') if b'=' in x for k,v in [x.decode(errors='replace').split('=',1)] if k in ('HERMES_MODEL','HERMES_INFERENCE_MODEL','HERMES_INFERENCE_PROVIDER','OPENAI_BASE_URL')}
    assert route.get('HERMES_MODEL')=='deepseek-flash' and route.get('HERMES_INFERENCE_MODEL')=='deepseek-flash'
    emit('HELD_RUNTIME_SMOKE',service=service(),runtime=state,cwd=str(NEW),routing=route,jobs_held_unchanged=True)
    interlock.restore_runtime_gate();phase='release';clear_markers();unlock_tick();released=True
    state=wait_state('running',SHA,after=wall)
    interlock.release_watchdog();phase='complete'
    emit('CUTOVER_COMPLETE',runtime=state,service=service(),independent_acceptance=False,economic_attempts=0)

def recover():
    global phase,stopped
    if released:
        emit('POST_RELEASE_OBSERVATION_GAP',preserve_state=True);return
    if candidate_started:
        interlock.block_start();command('systemctl','stop',UNIT,timeout=245);stopped=True
    unlock_tick()
    child_path=RUN/'transaction-child.json'
    if child_path.exists():
        child=json.loads(child_path.read_text())
        assert not (Path('/proc')/str(child['pid'])).exists(),'TRANSACTION_STILL_RUNNING_NO_REWIND'
    state_path=TX/'state.json'
    tx_state=json.loads(state_path.read_text()).get('phase') if state_path.exists() else None
    pointer=LINK.resolve()
    assert pointer in (OLD,NEW),'UNRECOGNIZED_CODE_POINTER'
    if pointer==NEW:
        assert tx_state=='CODE_SWITCHED_HELD_NOT_RELEASED','UNKNOWN_SWITCH_OUTCOME'
        # Transaction refuses rewind after later writes. Do not force it.
        emit('PRE_RELEASE_ROLLBACK',proof=transaction('rollback'))
    elif tx_state not in (None,'ROLLED_BACK_BEFORE_RELEASE'):
        raise RuntimeError('UNKNOWN_STATE_TRANSITION_NO_REWIND')
    if FLASH.exists() and (FLASH/'journal.json').exists():
        lock_tick();emit('MODEL_RESTORE',proof=flash.rollback(HOME,FLASH));unlock_tick()
    if interlock is not None:interlock.restore_runtime_gate()
    clear_markers()
    if stopped:command('systemctl','start',UNIT,timeout=35)
    if interlock is not None:interlock.release_watchdog()
    phase='restored_original';emit('ORIGINAL_RUNTIME_RESTORED',service=service(),link=str(LINK.resolve()))

if __name__=='__main__':
    os.umask(0o077);rc=1
    try:main();rc=0
    except Exception as e:
        emit('FAILURE',error_type=type(e).__name__,frames=[{'function':x.name,'line':x.lineno,'file':Path(x.filename).name} for x in traceback.extract_tb(e.__traceback__)])
        if RUN.exists():
            try:recover()
            except Exception as exc:phase='recovery_requires_reconciliation';emit('NO_UNSAFE_REWIND',error_type=type(exc).__name__,link=str(LINK.resolve()),service=service())
    finally:
        stop_refresh.set();unlock_tick()
        if RUN.exists():(RUN/'exit').write_text(str(rc)+'\n')
    raise SystemExit(rc)
