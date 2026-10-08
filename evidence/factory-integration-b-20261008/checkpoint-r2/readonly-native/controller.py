"""Bounded manager-owned verification; always reconcile unit and client cleanup."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess
import time

BASE=Path(__file__).resolve().parent
OUT=BASE/'factory-integration-20261008-b'
record=OUT/'READONLY_CONSUMER_DUE_R3_EXECUTION.json'
assert not record.exists(),'existing_execution_reconcile_do_not_repeat'
unit='qf-factory-b-ro-due-20261008-184719'
source=BASE/'verify_factory_readonly_consumer_due_r3.py'
raw=source.read_bytes()
boot='import hashlib;from pathlib import Path;p=Path('+repr(str(source))+');b=p.read_bytes();assert hashlib.sha256(b).hexdigest()=='+repr(hashlib.sha256(raw).hexdigest())+';g={"__name__":"__main__","__file__":str(p)};exec(compile(b,str(p),"exec"),g)'
argv=['/usr/bin/systemd-run','--system','--pipe','--wait','--collect','--quiet','--no-ask-password','--unit='+unit,'--service-type=simple','--property=ReadOnlyPaths=/opt/quant-fabric/14_ledgers','--property=Restart=no','--property=RemainAfterExit=no','--property=KillMode=control-group','--property=SendSIGKILL=yes','--property=RuntimeMaxSec=45s','--property=TimeoutStartSec=2s','--property=TimeoutStopSec=1s','--property=MemoryMax=256M','--setenv=PYTHONDONTWRITEBYTECODE=1','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python','-B','-c',boot]
show=lambda args:subprocess.run(['/usr/bin/systemctl']+args,text=True,capture_output=True,timeout=4)
prior=show(['show',unit,'--property=LoadState,ActiveState'])
assert 'LoadState=not-found' in prior.stdout,'owned_unit_already_exists'
data={'schema':'factory-readonly-consumer-r2/execution/1','started_utc':datetime.now(timezone.utc).isoformat(),'unit':unit,'helper_sha256':hashlib.sha256(raw).hexdigest(),'qualified_method_manifest':'38101561705cb1339d1eb70910aa475543beb7f4bb691de6a78d06e4e6f3c380','argv':argv,'natural_cycle':False,'cleanup_errors':[]}
proc=None
with (OUT/'READONLY_CONSUMER_DUE_R3_STDOUT.txt').open('xb') as stdout,(OUT/'READONLY_CONSUMER_DUE_R3_STDERR.txt').open('xb') as stderr:
    try:
        proc=subprocess.Popen(argv,stdout=stdout,stderr=stderr)
        for _ in range(12):
            initial=show(['show',unit,'--property=LoadState,ActiveState,MainPID,ControlGroup,InvocationID,ReadOnlyPaths,Type,RuntimeMaxUSec,KillMode,Restart'])
            values=dict(line.split('=',1) for line in initial.stdout.splitlines() if '=' in line)
            if values.get('MainPID','0')!='0' and values.get('ControlGroup'):
                data['initial']={'returncode':initial.returncode,'stdout':initial.stdout,'stderr':initial.stderr}
                data['owned_cgroup']=values['ControlGroup']
                break
            if proc.poll() is not None:break
            time.sleep(.05)
        try:data['returncode']=proc.wait(timeout=55)
        except subprocess.TimeoutExpired:data['failure']='CLIENT_TIMEOUT'
    finally:
        try:
            stop=show(['stop',unit]);data['stop']={'returncode':stop.returncode,'stdout':stop.stdout,'stderr':stop.stderr}
        except Exception as e:data['cleanup_errors'].append('unit_stop:'+type(e).__name__)
        if proc is not None:
            try:
                if proc.poll() is None:proc.kill()
                data['client_returncode']=proc.wait(timeout=4)
            except Exception as e:data['cleanup_errors'].append('client_reap:'+type(e).__name__)
        try:
            after=show(['show',unit,'--property=LoadState,ActiveState,SubState,MainPID,ControlGroup,Result,ExecMainCode,ExecMainStatus'])
            data['after']={'returncode':after.returncode,'stdout':after.stdout,'stderr':after.stderr}
            values=dict(line.split('=',1) for line in after.stdout.splitlines() if '=' in line)
            cg=data.get('owned_cgroup') or values.get('ControlGroup','')
            if cg:
                p=Path('/sys/fs/cgroup')/cg.lstrip('/')/'cgroup.procs'
                data['cgroup_after']=p.read_text() if p.exists() else 'MISSING'
            else:data['cgroup_after']='NO_CONTROL_GROUP_REPORTED'
            data['cleanup_verified']=bool(cg) and values.get('MainPID','0')=='0' and values.get('ActiveState') in ('inactive','failed') and data['cgroup_after'] in ('MISSING','')
        except Exception as e:data['cleanup_errors'].append('unit_postcheck:'+type(e).__name__)
data['finished_utc']=datetime.now(timezone.utc).isoformat()
data['evidence_success']=data.get('returncode')==0 and data.get('cleanup_verified') is True and not data['cleanup_errors']
record.write_text(json.dumps(data,indent=2)+'\n')
print(json.dumps(data))
