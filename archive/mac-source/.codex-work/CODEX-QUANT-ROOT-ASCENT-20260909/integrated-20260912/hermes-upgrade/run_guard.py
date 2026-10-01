"""One install/test process group, with bounded elapsed time, disk and memory."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import time
from inspect_hub import identity
from paths import allocated_bytes

BASE = Path(__file__).resolve().parent
EXPECTED = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912/hermes-upgrade')

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--name',required=True)
    p.add_argument('--seconds',type=int,default=900)
    p.add_argument('command',nargs=argparse.REMAINDER)
    a=p.parse_args()
    assert BASE == EXPECTED and a.name.replace('-','').isalnum()
    identity()
    os.umask(0o077)
    lock=(BASE/'exclusive.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    log=BASE/(a.name+'.log')
    report=BASE/(a.name+'.json')
    assert not log.exists() and not report.exists(), 'Attempt identity already exists'
    start=time.monotonic(); child=None; reason=None; peak=0; free_min=2**63; mem_min=2**63
    try:
        with log.open('xb') as out:
            child=subprocess.Popen(a.command,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
            while True:
                # Installers rename their temporary cache entries concurrently.
                # A disappearing temp entry is not a failed resource boundary.
                size=allocated_bytes()
                fs=os.statvfs(BASE); free=fs.f_bavail*fs.f_frsize
                mem={l.split(':',1)[0]:l.split(':',1)[1] for l in Path('/proc/meminfo').read_text().splitlines()}
                available=int(mem['MemAvailable'].split()[0])*1024
                peak=max(peak,size); free_min=min(free_min,free); mem_min=min(mem_min,available)
                if size>=1_450_000_000: reason='STAGE_DISK_BUDGET'
                if free<6*1024**3: reason='FILESYSTEM_RECOVERY_FLOOR'
                if available<800*1024**2: reason='HUB_MEMORY_FLOOR'
                if time.monotonic()-start>a.seconds: reason='TIME_BUDGET'
                if reason or child.poll() is not None: break
                time.sleep(1)
    finally:
        if child is not None and child.poll() is None:
            os.killpg(child.pid,signal.SIGTERM)
            try: child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid,signal.SIGKILL); child.wait(timeout=5)
        rc=child.returncode if child is not None else None
        data=dict(exit_code=rc,stop_reason=reason,elapsed_seconds=round(time.monotonic()-start,3),
                  peak_allocated_bytes=peak,min_available_bytes=free_min,min_mem_available_bytes=mem_min,
                  budget_bytes=1_500_000_000,concurrency=1,log=str(log))
        report.write_text(json.dumps(data,indent=2)+'\n')
        print(json.dumps(data))
    raise SystemExit(0 if rc==0 and reason is None else 1)

if __name__=='__main__':main()
