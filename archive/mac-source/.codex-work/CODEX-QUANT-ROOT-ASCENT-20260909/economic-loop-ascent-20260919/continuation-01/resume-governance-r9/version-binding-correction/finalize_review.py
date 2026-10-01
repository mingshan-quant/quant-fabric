"""New bounded native review context, reusing earlier independent checks."""
import datetime,hashlib,json,os,subprocess
from pathlib import Path
N=Path(__file__).resolve().parent;R=Path('/opt/quant-fabric')
OUT=N/'independent-finalization'
J=R/'06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912'
def record(name,value):
    with (OUT/name).open('x') as f:json.dump(value,f,indent=2)
def main():
    os.umask(0o077)
    if OUT.exists():raise ValueError('reconcile_existing_finalization')
    expected='5ff057eece2adddb42b950122bc0bd84e3c1fde5a47514f14d5da0e17661023f'
    if hashlib.sha256((N/'frozen/delivery-manifest.json').read_bytes()).hexdigest()!=expected:raise ValueError('frozen_target_changed')
    if subprocess.check_output(['git','-C',str(J),'rev-parse','HEAD'],text=True).strip()!='939e45c91d751fadd94dcd1b873ac3cb44846213':raise ValueError('judge_changed')
    OUT.mkdir();env=dict(os.environ)
    for k in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):env.pop(k,None)
    env['HERMES_HOME']=str(R/'09_configs/hermes')
    cmd=['/usr/bin/timeout','--signal=TERM','--kill-after=30s','480s','/usr/bin/nice','-n','15',str(J/'venv/bin/hermes'),'chat','-Q','--provider','deepseek','--model','deepseek-flash','--reasoning','max','--toolsets','terminal,file','--max-turns','24','--run-budget','450','--query-file',str(N/'FINALIZE_REVIEW.md')]
    record('launch.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'command':cmd,'approval_override':False,'request_sha256':hashlib.sha256((N/'FINALIZE_REVIEW.md').read_bytes()).hexdigest()})
    log=OUT/'native-output.private.log'
    with log.open('xb') as f:
        p=subprocess.Popen(cmd,cwd=N,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
        record('process.json',{'pid':p.pid});rc=p.wait()
    record('exit.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':rc,'sha256':hashlib.sha256(log.read_bytes()).hexdigest(),'exit_is_not_acceptance':True})
if __name__=='__main__':main()
