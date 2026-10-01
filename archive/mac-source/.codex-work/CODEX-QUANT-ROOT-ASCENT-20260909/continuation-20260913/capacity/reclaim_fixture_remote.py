"""One exact synthetic scratch file; retained on-Hub archive is verified first."""
import datetime
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import sqlite3
import stat
import urllib.request

signal.alarm(50)
os.nice(15)
R=Path('/opt/quant-fabric')
D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
B=D/'continuation-20260913/capacity'
F=D/'integrated-20260912/hermes-upgrade/cold-store-tests1'
SOURCE=F/'stream-home/large.db'
ARCHIVE=F/'stream-snapshot/files/large.db.gz'
EXPECTED='e728de05afdae53db3fe6be2e49deea9f9ca5731cc07d1593f138292cd672f76'
ARCHIVE_SHA='4ea049639e6fdc754a46d4203b219afd7de8fbec286e7b6713cb8b3b677bdb4b'
identity={'hostname':socket.gethostname()}
for k in ('instance-id','region-id','eipv4'):
    identity[k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip()
assert identity=={'hostname':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
assert B.is_dir() and B.resolve()==B and not (B/'reclaim-result.json').exists()
assert SOURCE.resolve()==SOURCE and ARCHIVE.resolve()==ARCHIVE

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024**2),b''):h.update(b)
    return h.hexdigest()

def snap(p):
    s=p.lstat()
    assert stat.S_ISREG(s.st_mode) and s.st_nlink==1
    return {'path':str(p),'dev':s.st_dev,'inode':s.st_ino,'size':s.st_size,'allocated':s.st_blocks*512,'mode':stat.S_IMODE(s.st_mode),'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'sha256':digest(p)}

def consumers(p):
    target=p.stat();hits=[];unknown=[];count=0
    for proc in Path('/proc').glob('[0-9]*'):
        count+=1
        try:
            for fd in (proc/'fd').iterdir():
                try:s=fd.stat()
                except FileNotFoundError:continue
                if (s.st_dev,s.st_ino)==(target.st_dev,target.st_ino):hits.append({'pid':proc.name,'kind':'fd','fd':fd.name})
            if str(p) in (proc/'maps').read_text():hits.append({'pid':proc.name,'kind':'maps'})
            command=(proc/'cmdline').read_bytes()
            if str(p.parent).encode() in command or b'cold_store_tests.py' in command:hits.append({'pid':proc.name,'kind':'fixture_command'})
        except (FileNotFoundError,ProcessLookupError):continue
        except OSError as e:unknown.append({'pid':proc.name,'error':type(e).__name__})
    return {'process_count':count,'hits':hits,'unknown':unknown}

def fs():
    s=os.statvfs(R)
    return {'available':s.f_bavail*s.f_frsize,'free':s.f_bfree*s.f_frsize,'total':s.f_blocks*s.f_frsize}

def save(name,value):
    with (B/name).open('x') as f:json.dump(value,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())

lockpath=Path('/run/lock/quant-fabric-pre-mutation-consumer-proof.lock')
assert lockpath.is_file() and not lockpath.is_symlink()
with lockpath.open('r+') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    before=snap(SOURCE);archive=snap(ARCHIVE)
    assert before['sha256']==EXPECTED and before['size']==100769792
    assert before['allocated']==100773888 and before['dev']==R.stat().st_dev
    assert archive['sha256']==ARCHIVE_SHA and archive['size']==514420
    proof=consumers(SOURCE)
    assert not proof['hits'] and not proof['unknown'],proof
    hits=[];count=0
    roots=[R/'10_scripts',R/'09_configs/hermes/scripts',Path('/etc/cron.d'),Path('/etc/systemd/system')]
    for root in roots:
        for parent,dirs,files in os.walk(root,followlinks=False):
            dirs[:]=[d for d in dirs if d not in ('__pycache__','.git','node_modules') and not (Path(parent)/d).is_symlink()]
            for name in files:
                p=Path(parent)/name
                if p.is_symlink() or not p.is_file():continue
                assert p.stat().st_size<2*1024**2
                count+=1;assert count<14000
                raw=p.read_bytes()
                if b'cold-store-tests1' in raw:hits.append(str(p))
    assert not hits,hits
    manifest=F/'stream-snapshot/manifest.private.json'
    manifest_data=json.loads(manifest.read_text())
    assert manifest_data['rows'][0]['sha256']==EXPECTED
    assert manifest_data['rows'][0]['archive_sha256']==ARCHIVE_SHA
    trial=B/'fixture-restore-test.db'
    assert fs()['available']>4*1024**3+2*before['size']
    with gzip.open(ARCHIVE,'rb') as fin,trial.open('xb') as fout:
        for b in iter(lambda:fin.read(1024**2),b''):fout.write(b)
        fout.flush();os.fsync(fout.fileno())
    os.chmod(trial,0o600)
    assert digest(trial)==EXPECTED
    c=sqlite3.connect(trial.as_uri()+'?mode=ro&immutable=1',uri=True,timeout=2)
    quick=c.execute('PRAGMA quick_check').fetchall()
    tables=c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    shape=c.execute('SELECT count(*),min(length(value)),max(length(value)) FROM payload').fetchone()
    c.close()
    assert quick==[('ok',)] and tables==[('payload',)] and shape==(1,96*1024**2,96*1024**2)
    trial.unlink()
    preimage={'identity':identity,'classification':'SYNTHETIC_ZEROBLOB_TEST_WORKING_FILE','source':before,'retained_archive':archive,'retained_manifest_sha256':digest(manifest),'consumer_proof':proof,'reference_files_checked':count,'reference_hits':hits,'lock':str(lockpath),'restore':{'sha256':EXPECTED,'quick_check':quick,'tables':tables,'shape':shape,'test_removed_before_measurement':not trial.exists()},'excludes':'All production databases, secret preimages, canonical JSONL and frozen receipts'}
    save('reclaim-preimage.json',preimage)
    proof2=consumers(SOURCE);assert not proof2['hits'] and not proof2['unknown']
    assert snap(SOURCE)==before and snap(ARCHIVE)==archive
    fs_before=fs()
    save('reclaim-intent.json',{'source':str(SOURCE),'sha256':EXPECTED,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'fs_before':fs_before})
    SOURCE.unlink()
    parentfd=os.open(str(SOURCE.parent),os.O_DIRECTORY);os.fsync(parentfd);os.close(parentfd)
    fs_after=fs()
    assert not SOURCE.exists() and snap(ARCHIVE)==archive
    result={'status':'ONE_SYNTHETIC_WORKFILE_RECLAIMED_ARCHIVE_RESTORE_VERIFIED','identity':identity,'source':str(SOURCE),'source_sha256':EXPECTED,'retained_archive':str(ARCHIVE),'archive_sha256':ARCHIVE_SHA,'deleted_allocated_bytes':before['allocated'],'deleted_apparent_bytes':before['size'],'before':fs_before,'after':fs_after,'available_delta_bytes':fs_after['available']-fs_before['available'],'independent_acceptance':False,'production_state_touched':False,'restore_hash':EXPECTED,'restore_quick_check':'ok','consumer_proof_rechecked':proof2,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
    save('reclaim-result.json',result)
print(json.dumps(result))
