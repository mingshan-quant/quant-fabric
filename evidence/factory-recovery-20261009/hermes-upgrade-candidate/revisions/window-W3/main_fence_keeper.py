#!/usr/bin/env python3
"""Main-only bounded fence owner; never changes cron/services or authorizes review."""
import argparse,json,os,signal,time
from pathlib import Path
import maintenance_window as w
def main():
    p=argparse.ArgumentParser();p.add_argument('--seconds',type=int,default=1200);a=p.parse_args()
    if '/04_reports/' not in str(w.B) or os.geteuid()!=0 or not 60<=a.seconds<=1800:raise RuntimeError('OWN_HUB_BOUNDED_MAIN_ONLY')
    cron=w.readcmd(['crontab','-l'])
    if w.cron_active(cron,'qq_soul_healthcheck.py') or w.cron_active(cron,'daily_report.sh'):raise RuntimeError('PERSISTENT_CRON_FREEZE_FIRST')
    fd=os.open(w.FENCE,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    try:os.write(fd,str(os.getpid()).encode());os.fsync(fd);identity=os.fstat(fd)
    finally:os.close(fd)
    stop=[False]
    def finish(signum,frame):stop[0]=True
    signal.signal(signal.SIGTERM,finish);signal.signal(signal.SIGINT,finish)
    print(json.dumps({'maintenance_pid':os.getpid(),'expires_epoch':time.time()+a.seconds,'scope':'fence only; not Owner approval'}),flush=True)
    deadline=time.monotonic()+a.seconds
    try:
        while not stop[0] and time.monotonic()<deadline:
            s=w.FENCE.lstat()
            if (s.st_dev,s.st_ino)!=(identity.st_dev,identity.st_ino) or w.FENCE.read_text()!=str(os.getpid()):raise RuntimeError('FENCE_REPLACED')
            os.utime(w.FENCE,None);time.sleep(3)
    finally:
        try:
            s=w.FENCE.lstat()
            if (s.st_dev,s.st_ino)==(identity.st_dev,identity.st_ino):w.FENCE.unlink()
        except FileNotFoundError:pass
if __name__=='__main__':main()
