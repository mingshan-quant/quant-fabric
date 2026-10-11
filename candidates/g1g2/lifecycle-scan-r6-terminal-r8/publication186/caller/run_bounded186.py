"""Main-only fixed phase runner; bounded stdout, hashed stderr, no retry."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import sys
import time

BASE=Path(__file__).resolve().parent
HUB = Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release186-terminal-r8/main-transport')
PYTHON=Path("/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python")
LIMIT=2*1024*1024
DEADLINE=180
sha=lambda raw:hashlib.sha256(raw).hexdigest()

def need(ok,code):
    if not ok:raise ValueError(code)

def command(phase,review_sha,intent_sha=None,floor=None,reconcile=False):
    need(re.fullmatch("[0-9a-f]{64}",review_sha) is not None,"review_sha_required")
    argv=[str(PYTHON),"-B"]
    if phase in ("dryrun","ingest"):
        need(intent_sha is None and floor is None and not reconcile,"caller_arguments")
        return argv+[str(BASE/"preflight186_once.py"),"--mode",phase,"--review-sha256",review_sha]
    need(phase=="capture" and isinstance(intent_sha,str) and
         re.fullmatch("[0-9a-f]{64}",intent_sha) and type(floor) is int and floor>=0,
         "capture_exact_intent_and_floor")
    return argv+[str(BASE/"collect_preflight186.py"),"--review-sha256",review_sha,
        "--intent-sha256",intent_sha,"--floor-exclusive",str(floor)]+(["--reconcile-unknown"] if reconcile else [])

class DigestStream:
    def __init__(self,limit=LIMIT):
        self.limit=limit;self.count=0;self.digest=hashlib.sha256();self.data=bytearray()
    def add(self,chunk,retain):
        self.count+=len(chunk);self.digest.update(chunk)
        need(self.count<=self.limit,"bounded_log_overflow")
        if retain:self.data.extend(chunk)
    def info(self):
        return {"observed_bytes":self.count,"observed_sha256":self.digest.hexdigest()}

def exclusive(path,value):
    raw=(json.dumps(value,sort_keys=True,indent=2,ensure_ascii=True)+"\n").encode()
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(path.parent,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)

def run(argv,destination,deadline=DEADLINE):
    need(deadline in (30,180),"fixed_phase_deadline")
    destination.mkdir(mode=0o700,parents=False,exist_ok=False)
    exclusive(destination/"LAUNCH_INTENT.json",{"argv":argv,"pid":os.getpid(),
        "state":"ONE_ATTEMPT_NO_RETRY","started_unix":time.time(),"deadline_seconds":deadline,
        "stdout_limit":LIMIT,"stderr_limit":LIMIT,"stderr_raw_exported":False})
    streams={"stdout":DigestStream(),"stderr":DigestStream()}
    process=None;failure=None;owned_exit=False;started=time.monotonic()
    try:
        process=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,start_new_session=True,env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"))
        with selectors.DefaultSelector() as selector:
            for label,pipe in (("stdout",process.stdout),("stderr",process.stderr)):
                os.set_blocking(pipe.fileno(),False);selector.register(pipe,selectors.EVENT_READ,label)
            while selector.get_map():
                need(time.monotonic()-started<deadline,"bounded_runner_deadline")
                for key,_ in selector.select(min(0.2,max(0,deadline-(time.monotonic()-started)))):
                    chunk=os.read(key.fileobj.fileno(),65536)
                    if chunk:streams[key.data].add(chunk,key.data=="stdout")
                    else:selector.unregister(key.fileobj);key.fileobj.close()
            process.wait(timeout=2);owned_exit=True
    except Exception as exc:
        failure=type(exc).__name__
        if process is not None:
            # Only this runner's new local subprocess session; never Host/Worker.
            try:os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=5);owned_exit=True
            except (OSError,subprocess.TimeoutExpired):owned_exit=False
    finally:
        if process is not None:
            for pipe in (process.stdout,process.stderr):
                if pipe is not None:pipe.close()
    stdout=bytes(streams["stdout"].data)
    fd=os.open(destination/"stdout",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:f.write(stdout);f.flush();os.fsync(f.fileno())
    record={"state":"CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION" if failure is None and process.returncode==0
            else "UNKNOWN_RECONCILE_NO_RETRY","returncode":None if process is None else process.returncode,
        "error_type":failure,"failure_code":None if failure is None else "LOCAL_RUNNER_BOUNDED_FAILURE",
        "owned_child_exit_proven":owned_exit,"stdout":streams["stdout"].info(),
        "stored_stdout_bytes":len(stdout),"stored_stdout_sha256":sha(stdout),
        "stderr":streams["stderr"].info(),"stderr_raw_exported":False,
        "elapsed_seconds":time.monotonic()-started,"automatic_retry":False}
    exclusive(destination/"RETURN.json",record)
    return record

def stable(path,limit):
    before=path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size<=limit,"plain_launch_material")
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),"rb") as stream:
        raw=stream.read(limit+1);after=os.fstat(stream.fileno())
    sig=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
    need(len(raw)==before.st_size and sig(before)==sig(after)==sig(path.lstat()),"launch_material_changed")
    return raw

def reviewed_launch(review_sha,base=BASE):
    raw=stable(base/"preflight/REVIEW.json",1024*1024)
    need(sha(raw)==review_sha,"exact_launch_review")
    review=json.loads(raw)
    need(review.get("verdict")=="QUALIFIED_EXACT_WORKER186_CLAIMED_DIAGNOSTIC_V7_ONCE"
         and review.get("reviewer_thread_id")=="01a12469-ab95-7950-b017-861ed7189976"
         and review.get("blocking_findings")==[],"actual_nonauthor_launch_review")
    for name in ("run_bounded186.py","preflight186_once.py","collect_preflight186.py"):
        need(review.get("files",{}).get(name)==sha(stable(base/name,128*1024)),"launch_script_pin:"+name)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("dryrun","ingest","capture"))
    parser.add_argument("--attempt",type=int,required=True)
    parser.add_argument("--review-sha256",required=True)
    parser.add_argument("--intent-sha256");parser.add_argument("--floor-exclusive",type=int)
    parser.add_argument("--reconcile-unknown",action="store_true")
    args=parser.parse_args()
    need(BASE==HUB and Path(sys.executable).resolve()==PYTHON.resolve(),"Main_fixed_Hub_runtime")
    need(os.environ.get("QF_ROOT") in (None,"","/opt/quant-fabric"),"root_override")
    need(1<=args.attempt<=20 and (args.phase not in ("dryrun","ingest") or args.attempt==1),"bounded_attempt_identity")
    argv=command(args.phase,args.review_sha256,args.intent_sha256,args.floor_exclusive,args.reconcile_unknown)
    reviewed_launch(args.review_sha256)
    logs=BASE/"runlogs";logs.mkdir(mode=0o700,exist_ok=True)
    need(not logs.is_symlink() and logs.resolve()==logs,"plain_fixed_runlogs")
    result=run(argv,logs/(args.phase+"-"+str(args.attempt)),30 if args.phase=="capture" else 180)
    print(json.dumps(result))
    return 0 if result["state"]=="CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION" else 2

if __name__=="__main__":raise SystemExit(main())
