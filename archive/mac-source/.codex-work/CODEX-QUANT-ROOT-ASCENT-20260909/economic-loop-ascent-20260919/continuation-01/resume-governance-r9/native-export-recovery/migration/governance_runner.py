import datetime,hashlib,json,os,subprocess
from pathlib import Path
B=Path(__file__).resolve().parent;R=Path('/opt/quant-fabric');OUT=B/'governance-session'
H=R/'06_services/hermes/hermes-agent-v0.21.3-345cd2b057a45-20260919'
def record(name,value):
    with (OUT/name).open('x') as f:json.dump(value,f,indent=2)
def main():
    os.umask(0o077)
    if OUT.exists():raise ValueError('existing_decision_session')
    if subprocess.check_output(['git','-C',str(H),'rev-parse','HEAD'],text=True).strip()!='345cd2b057a452236de401d3534b8502a7465e8d':raise ValueError('runtime_identity')
    OUT.mkdir();env=dict(os.environ)
    for k in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):env.pop(k,None)
    env['HERMES_HOME']=str(R/'09_configs/hermes')
    cmd=['/usr/bin/timeout','--signal=TERM','--kill-after=30s','420s','/usr/bin/nice','-n','15',str(H/'venv/bin/hermes'),'chat','-Q','--provider','deepseek','--model','deepseek-flash','--reasoning','max','--toolsets','terminal,file','--max-turns','16','--run-budget','390','--query-file',str(B/'GOVERNANCE_REQUEST.md')]
    record('launch.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'command':cmd,'approval_override':False,'request_sha256':hashlib.sha256((B/'GOVERNANCE_REQUEST.md').read_bytes()).hexdigest()})
    log=OUT/'native-output.private.log'
    with log.open('xb') as f:
        p=subprocess.Popen(cmd,cwd=B,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT);record('process.json',{'pid':p.pid});rc=p.wait()
    record('exit.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':rc,'output_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),'exit_is_not_decision':True})
if __name__=='__main__':main()
