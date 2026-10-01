"""One native governance decision, with no approval override or automatic retry."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess

B=Path(__file__).resolve().parent
R=Path('/opt/quant-fabric')
OUT=B/'governance-session'
H=R/'06_services/hermes/hermes-agent-v0.21.3-345cd2b057a45-20260919'


def record(name,value):
    with (OUT/name).open('xb') as stream:
        stream.write((json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode())
        stream.flush();os.fsync(stream.fileno())


def main():
    os.umask(0o077)
    assert str(B).endswith('/continuation-01/resume-governance-r9')
    assert not OUT.exists(),'reconcile_existing_session'
    assert subprocess.check_output(['git','-C',str(H),'rev-parse','HEAD'],text=True).strip()=='345cd2b057a452236de401d3534b8502a7465e8d'
    OUT.mkdir(mode=0o700)
    env=dict(os.environ)
    for key in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):env.pop(key,None)
    env['HERMES_HOME']=str(R/'09_configs/hermes')
    request=B/'GOVERNANCE_REQUEST.md'
    command=['/usr/bin/timeout','--signal=TERM','--kill-after=30s','540s',
        '/usr/bin/nice','-n','15',str(H/'venv/bin/hermes'),'chat','-Q',
        '--provider','deepseek','--model','deepseek-flash','--reasoning','max',
        '--toolsets','terminal,file','--max-turns','16','--run-budget','480','--query-file',str(request)]
    record('launch.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'command':command,'pid':os.getpid(),'request_sha256':hashlib.sha256(request.read_bytes()).hexdigest(),
        'role':'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR','approval_override':False,'automatic_retry':False})
    log=OUT/'native-output.private.log'
    with log.open('xb') as stream:
        process=subprocess.Popen(command,cwd=H,env=env,stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT)
        record('process.json',{'pid':process.pid})
        code=process.wait()
    record('exit.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':code,
        'bytes':log.stat().st_size,'output_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),
        'exit_is_not_decision_or_execution':True})


if __name__=='__main__':main()
