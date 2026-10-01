"""Bounded archive integrity, live consumer and recovery-reference probe."""
import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import signal
import socket
import stat
import subprocess
import time
import urllib.request

signal.alarm(55)
resource.setrlimit(resource.RLIMIT_AS, (384*1024**2, 384*1024**2))
resource.setrlimit(resource.RLIMIT_CPU, (35,35))
os.nice(15)
R=Path('/opt/quant-fabric'); D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
identity={'hostname':socket.gethostname()}
for k in ('instance-id','region-id','eipv4'):
    identity[k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip()
assert identity=={'hostname':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'identity':identity}
names=['canonical_delivery_registry.log','research_observer.log','fast_fail_precheck.log']
def snap(p):
    s=p.lstat()
    return {'path':str(p),'size':s.st_size,'allocated':s.st_blocks*512,'dev':s.st_dev,'inode':s.st_ino,'nlink':s.st_nlink,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'mode':stat.S_IMODE(s.st_mode)}
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024**2),b''):h.update(b)
    return h.hexdigest()
def timestamps(b):
    return [x.decode() for x in re.findall(rb'20\d{2}-\d{2}-\d{2}[T ][0-9:.+Z-]+',b)[:15]]
out['archives']=[]
for name in names:
    p=R/'13_cold_archives/log_archive_20260912'/(name+'.gz')
    row=snap(p);row['sha256']=digest(p)
    h=hashlib.sha256();n=0;lines=0;head=b'';tail=b''
    with gzip.open(p,'rb') as f:
        for b in iter(lambda:f.read(1024**2),b''):
            if not head:head=b[:8192]
            h.update(b);n+=len(b);lines+=b.count(b'\n');tail=(tail+b)[-8192:]
            assert n<1024**3
    row.update({'uncompressed_sha256':h.hexdigest(),'uncompressed_bytes':n,'newline_count':lines,'ends_newline':tail.endswith(b'\n'),'head_times':timestamps(head),'tail_times':timestamps(tail),'tail_8192_sha256':hashlib.sha256(tail).hexdigest(),'gzip_crc_and_eof_verified':True,'stable':snap(p)=={k:v for k,v in row.items() if k in snap(p)}})
    out['archives'].append(row)
out['logs']=[]
for name in names:
    p=R/'05_logs/cron'/name;row=snap(p)
    with p.open('rb') as f:
        head=f.read(8192);f.seek(max(0,row['size']-8192));tail=f.read(8192)
    row.update({'head_times':timestamps(head),'tail_times':timestamps(tail),'head_8192_sha256':hashlib.sha256(head).hexdigest(),'tail_8192_sha256':hashlib.sha256(tail).hexdigest(),'ends_newline':tail.endswith(b'\n')})
    out['logs'].append(row)
roots=[R/'10_scripts',R/'09_configs/hermes/scripts',Path('/etc/systemd/system'),Path('/usr/lib/systemd/system'),Path('/etc/cron.d'),Path('/etc/cron.daily'),Path('/etc/cron.hourly'),Path('/var/spool/cron')]
needles=names+['05_logs/cron','log_archive_20260912','venv-2026.7','venv-2026.8','06_services/freqtrade','cold-store-tests1','UV_CACHE_DIR','uv cache','disk_monitor','capacity_guard']
hits=[];skipped=[];count=0;read_bytes=0
for root in roots:
    for parent,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=[d for d in dirs if d not in ('__pycache__','.git','node_modules','venv') and not (Path(parent)/d).is_symlink()]
        for name in files:
            p=Path(parent)/name
            if p.is_symlink() or not p.is_file():continue
            size=p.stat().st_size
            if size>2*1024**2:skipped.append(str(p));continue
            count+=1;read_bytes+=size
            assert count<14000 and read_bytes<160*1024**2
            raw=p.read_bytes()
            lines=raw.decode(errors='replace').splitlines()
            found=[{'line':i+1,'text':l[:800]} for i,l in enumerate(lines) if any(n in l for n in needles)]
            if found:hits.append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'hits':found[:40]})
out['references']={'roots':list(map(str,roots)),'files_checked':count,'bytes_read':read_bytes,'hits':hits,'skipped':skipped}
procs=[];deleted={};unknown=[]
for proc in Path('/proc').glob('[0-9]*'):
    if proc.name==str(os.getpid()):continue
    try:
        comm=(proc/'comm').read_text().strip();exe=os.readlink(proc/'exe');cwd=os.readlink(proc/'cwd')
        targets=[]
        for fd in (proc/'fd').iterdir():
            try:
                target=os.readlink(fd)
                if target.endswith(' (deleted)'):
                    s=fd.stat()
                    if stat.S_ISREG(s.st_mode) and s.st_dev==R.stat().st_dev:deleted[(s.st_dev,s.st_ino)]={'allocated':s.st_blocks*512,'pid':proc.name,'comm':comm,'path':target}
                if any(n in target for n in names) or '/.cache/' in target or '/freqtrade/' in target:
                    targets.append({'fd':fd.name,'target':target,'fdinfo':(proc/'fdinfo'/fd.name).read_text()})
            except FileNotFoundError:pass
        maps=(proc/'maps').read_text()
        map_hits=sorted(set(l.split()[-1] for l in maps.splitlines() if '/freqtrade/' in l or '/.cache/' in l))
        if targets or map_hits or '/opt/quant-fabric/' in cwd or '/opt/quant-fabric/' in exe or comm in ('uv','pip','pip3','logrotate'):
            procs.append({'pid':proc.name,'comm':comm,'exe':exe,'cwd':cwd,'targets':targets,'maps':map_hits})
    except (FileNotFoundError,ProcessLookupError):pass
    except (PermissionError,OSError) as e:unknown.append({'pid':proc.name,'error':str(e)})
out['processes']=procs;out['process_unknown']=unknown;out['open_deleted_files']=list(deleted.values())
out['selected_paths']={}
for directory in [R/'06_services/freqtrade',D/'integrated-20260912/hermes-upgrade',D/'hermes-upgrade',R/'09_configs/freqtrade']:
    if directory.is_dir():out['selected_paths'][str(directory)]=[dict(snap(p),link=os.readlink(p) if p.is_symlink() else None) for p in directory.iterdir()]
for p in [Path('/etc/anacrontab'),Path('/etc/cron.hourly/0anacron'),Path('/var/spool/anacron/cron.daily'),R/'10_scripts/disk_monitor.sh']:
    if p.is_file():out.setdefault('scheduler_files',{})[str(p)]={'sha256':digest(p),'text':p.read_text()}
out['logrotate_version']=subprocess.run(['/usr/sbin/logrotate','--version'],capture_output=True,text=True,timeout=5).stdout
out['fs']=dict(zip(['total','free','available'],[(getattr(os.statvfs(R),x)*os.statvfs(R).f_frsize) for x in ('f_blocks','f_bfree','f_bavail')]))
print(json.dumps(out,ensure_ascii=False))
