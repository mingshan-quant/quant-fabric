"""Quiesced-state/code transaction. Main integrator owns drain, service and release.

Never starts/stops a service or changes shared config. Production requires a loaded
main-owned start interlock and zero state holders. No rollback over later writes.
"""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import time
import retained_cutover_store as store
from inspect_hub import identity
from paths import FINAL, allocated_bytes

B=Path(__file__).resolve().parent
UNIT='hermes-gateway-cloud-hub.service'
LIVE=Path('/opt/quant-fabric/06_services/hermes/hermes-agent')
OLD=LIVE.parent/'hermes-agent-v0.21.1-2237be355906-20260909'
COMMIT='939e45c91d751fadd94dcd1b873ac3cb44846213'
_LAST_BUDGET_CHECK=0.0

def cmd(*a):return subprocess.check_output(a,text=True,stderr=subprocess.DEVNULL,timeout=20).strip()
def atomic(path,data):
    tmp=path.with_name(path.name+'.tmp-'+str(os.getpid()))
    with tmp.open('x') as f:f.write(json.dumps(data,indent=2)+'\n');f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def switch(link,target,expected):
    assert link.is_symlink() and link.resolve()==expected, 'Code pointer CAS mismatch'
    tmp=link.with_name(link.name+'.sidecar-next')
    assert not tmp.exists() and not tmp.is_symlink()
    tmp.symlink_to(target);os.replace(tmp,link)
    fd=os.open(link.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def guard_budget():
    global _LAST_BUDGET_CHECK
    if time.monotonic()-_LAST_BUDGET_CHECK<.75:return
    _LAST_BUDGET_CHECK=time.monotonic()
    fs=os.statvfs(B)
    assert fs.f_bavail*fs.f_frsize>6*1024**3,'Recovery disk floor'
    size=allocated_bytes()
    assert size<1_450_000_000,'Sidecar staging/preimage disk budget'

def production_gate(home,marker):
    identity()
    assert home==Path('/opt/quant-fabric/09_configs/hermes')
    assert marker and marker.is_file() and marker.is_relative_to(B)
    unit=dict(x.split('=',1) for x in cmd('systemctl','show',UNIT,'-p','MainPID','-p','ActiveState','-p','NeedDaemonReload').splitlines())
    assert unit['MainPID']=='0' and unit['ActiveState'] in ('inactive','failed') and unit['NeedDaemonReload']=='no'
    obj=shlex.split(cmd('busctl','call','org.freedesktop.systemd1','/org/freedesktop/systemd1','org.freedesktop.systemd1.Manager','GetUnit','s',UNIT))[1]
    fields=shlex.split(cmd('busctl','get-property','org.freedesktop.systemd1',obj,'org.freedesktop.systemd1.Unit','Conditions'))
    rows=[fields[i:i+5] for i in range(2,len(fields),5)]
    assert fields[0]=='a(sbbsi)' and any(r[:4]==['ConditionPathExists','false','true',str(marker)] for r in rows),'No loaded start interlock'
    assert (home/'ESTOP').exists() and (home/'.drain_request.json').exists()
    assert not any(p.is_file() for p in (home/'pending_messages').rglob('*')), 'Unconsumed messages require main reconciliation'
    for name in ('.update_pending.json','.update_pending.claimed.json','.restart_pending.json','.planned_restart.json'):
        assert not (home/name).exists(), 'Pending control transition requires main reconciliation'
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or int(proc.name)==os.getpid():continue
        with contextlib.suppress(FileNotFoundError,PermissionError):
            for fd in (proc/'fd').iterdir():
                with contextlib.suppress(FileNotFoundError,PermissionError):
                    assert not os.readlink(fd).startswith(str(home)+'/'),'Foreign state holder'

def main():
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=['prepare','rollback'])
    p.add_argument('--home',type=Path,required=True)
    p.add_argument('--link',type=Path,required=True)
    p.add_argument('--run',type=Path,required=True)
    p.add_argument('--main-integrator-authorized',action='store_true')
    p.add_argument('--start-block-marker',type=Path)
    a=p.parse_args()
    assert __debug__ and a.run.is_relative_to(B) and a.home.is_absolute() and a.link.is_absolute()
    production=a.home==Path('/opt/quant-fabric/09_configs/hermes')
    if production:
        assert a.main_integrator_authorized and a.link==LIVE
        check=lambda:production_gate(a.home,a.start_block_marker)
    else:
        assert a.home.is_relative_to(B) and a.link.is_relative_to(B)
        check=lambda:None
    check(); os.umask(0o077)
    lock=(B/('exclusive.lock' if production else 'fixture-transaction.lock')).open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    tick=a.home/'cron/.tick.lock';tick.parent.mkdir(parents=True,exist_ok=True)
    with tick.open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        target=FINAL;old=OLD
        if a.mode=='prepare':
            assert not a.run.exists() and a.link.resolve()==old
            assert cmd('git','-C',str(target),'rev-parse','HEAD')==COMMIT
            assert not cmd('git','-C',str(target),'status','--porcelain=v1','--untracked-files=no')
            a.run.mkdir(mode=0o700)
            before=store.inventory(a.home);time.sleep(.1);assert store.inventory(a.home)==before
            manifest=store.snapshot(a.home,a.run/'preimage',guard_budget,quiesced=True)
            assert store.inventory(a.home)==before
            atomic(a.run/'state.json',dict(phase='SNAPSHOT_COMPLETE',home=str(a.home),link=str(a.link),old=str(old),new=str(target),preimage_sha256=store.digest(a.run/'preimage/manifest.private.json')))
            check()
            try:
                code="import sys;sys.path.insert(0,sys.argv[1]);from pathlib import Path;from hermes_state import SessionDB;d=SessionDB(db_path=Path(sys.argv[2])/'state.db');d.close()"
                env=dict(HOME=str(B/'migration-home'),HERMES_HOME=str(a.home),PATH='/usr/bin:/bin',PYTHONDONTWRITEBYTECODE='1',HERMES_DISABLE_LAZY_INSTALLS='1',AWS_EC2_METADATA_DISABLED='true')
                subprocess.run(['unshare','--net','--fork',str(target/'venv/bin/python'),'-I','-B','-c',code,str(target),str(a.home)],env=env,check=True,timeout=120,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                after=store.inventory(a.home);check()
                atomic(a.run/'post-migration.json',after)
                switch(a.link,target,old)
                atomic(a.run/'state.json',dict(phase='CODE_SWITCHED_HELD_NOT_RELEASED',home=str(a.home),link=str(a.link),old=str(old),new=str(target),preimage_sha256=store.digest(a.run/'preimage/manifest.private.json')))
            except Exception:
                check()
                store.restore(a.home,a.run/'preimage',a.run/'failed-native-migration',guard_budget)
                if a.link.resolve()==target:switch(a.link,old,target)
                atomic(a.run/'state.json',dict(phase='ROLLED_BACK_BEFORE_RELEASE',home=str(a.home),link=str(a.link)))
                raise
        else:
            state=json.loads((a.run/'state.json').read_text())
            assert state['phase']=='CODE_SWITCHED_HELD_NOT_RELEASED'
            assert state['home']==str(a.home) and state['link']==str(a.link)
            assert store.digest(a.run/'preimage/manifest.private.json')==state['preimage_sha256']
            assert store.inventory(a.home)==json.loads((a.run/'post-migration.json').read_text()),'Later writes: rollback forbidden; main must reconcile'
            check()
            store.restore(a.home,a.run/'preimage',a.run/'failed-generation',guard_budget)
            switch(a.link,old,target)
            atomic(a.run/'state.json',dict(phase='ROLLED_BACK_BEFORE_RELEASE',home=str(a.home),link=str(a.link)))
    print(json.dumps(dict(mode=a.mode,phase=json.loads((a.run/'state.json').read_text())['phase'],service_changed=False,acceptance='NOT_PERFORMED')))
if __name__=='__main__':main()
