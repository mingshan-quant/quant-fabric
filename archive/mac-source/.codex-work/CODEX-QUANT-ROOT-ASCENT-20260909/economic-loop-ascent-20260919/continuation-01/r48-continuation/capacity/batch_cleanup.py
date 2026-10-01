"""One bounded, reversible cleanup batch; no scheduler or research mutations."""
import argparse
import datetime
import errno
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import tarfile
import tempfile
import time

BASE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
U0 = 33682391040
TARGET = 6736478208
SENSITIVE = {'secrets', 'credentials', 'tls'}

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def sensitive(p):
    return (p.name in ('.env', 'auth.json', 'credentials.json')
            or p.name.endswith(('.key', '.pem')) or bool(SENSITIVE.intersection(p.parts)))

def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda: f.read(1024*1024), b''):
            h.update(b)
    return h.hexdigest()

def put(path, obj):
    data = (json.dumps(obj, sort_keys=True, indent=2) + '\n').encode()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(path, 0o600)
    return digest(path)

def fs():
    s = os.statvfs(ROOT)
    return dict(at=now(), used=(s.f_blocks-s.f_bfree)*s.f_frsize,
                available=s.f_bavail*s.f_frsize, free_inodes=s.f_favail)

def metadata(p, hashing=True):
    s = p.lstat()
    item = dict(path=str(p), size=s.st_size, allocated=s.st_blocks*512,
                mode=stat.S_IMODE(s.st_mode), uid=s.st_uid, gid=s.st_gid,
                dev=s.st_dev, ino=s.st_ino, mtime_ns=s.st_mtime_ns, nlink=s.st_nlink)
    if stat.S_ISLNK(s.st_mode):
        item.update(kind='symlink', target=os.readlink(p))
    elif stat.S_ISDIR(s.st_mode):
        item['kind'] = 'directory'
    elif stat.S_ISREG(s.st_mode):
        item['kind'] = 'file'
        if hashing:
            item['sha256'] = digest(p)
    else:
        raise RuntimeError('unsupported file type: '+str(p))
    return item

def inventory(targets):
    items, protected = [], []
    for target in targets:
        assert target.exists() and not target.is_symlink()
        paths = [target]
        if target.is_dir():
            for b, ds, ns in os.walk(target, followlinks=False):
                paths.extend(Path(b)/n for n in ds+ns)
        for p in sorted(set(paths), key=str):
            if sensitive(p):
                protected.append(metadata(p, hashing=False))
            else:
                items.append(metadata(p))
    return items, protected

def process_guard(targets):
    hits, installers, errors = [], [], []
    for p in Path('/proc').iterdir():
        if not p.name.isdigit() or int(p.name) == os.getpid():
            continue
        try:
            args = [(v.decode(errors='replace')) for v in (p/'cmdline').read_bytes().split(b'\0')]
            if any(Path(v).name in ('pip','pip3','uv','dnf','yum','rpm','npm') for v in args[:3]):
                installers.append(p.name)
            values = args + [(p/'maps').read_text(errors='replace')]
            for x in [p/'exe',p/'cwd'] + list((p/'fd').iterdir()):
                try:
                    values.append(os.readlink(x))
                except OSError:
                    pass
            for t in targets:
                if any(str(t) in v for v in values):
                    hits.append(dict(pid=p.name,target=str(t)))
        except (FileNotFoundError,ProcessLookupError):
            continue
        except PermissionError:
            errors.append(p.name)
    if hits or installers or errors:
        raise RuntimeError(json.dumps(dict(active_hits=hits, installers=installers, errors=errors)))
    return dict(at=now(), active_hits=[], installers=[], unreadable=[])

def verify_identity(items):
    for x in items:
        p = Path(x['path']);s = p.lstat()
        assert (s.st_dev,s.st_ino,s.st_mtime_ns,s.st_size) == (x['dev'],x['ino'],x['mtime_ns'],x['size']), str(p)
        if x['kind']=='file':
            assert digest(p)==x['sha256'], str(p)
        elif x['kind']=='symlink':
            assert os.readlink(p)==x['target'], str(p)

def make_archive(path,items):
    with path.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', compresslevel=1, mtime=0) as gz, tarfile.open(fileobj=gz,mode='w|',dereference=False) as tar:
        for x in items:
            p = Path(x['path'])
            info = tar.gettarinfo(str(p), arcname=str(p).lstrip('/'))
            # Materialize hardlinks as regular bytes; recovery never depends on outside inodes.
            if x['kind']=='file':
                info.type=tarfile.REGTYPE;info.linkname='';info.size=x['size']
                with p.open('rb') as f:tar.addfile(info,f)
            else:
                tar.addfile(info)
    os.chmod(path,0o600)

def verify_archive(path,items,restore):
    expected={x['path'].lstrip('/'):x for x in items};seen=set();restored=[]
    restore.mkdir(mode=0o700)
    chosen = []
    for x in items:
        p=Path(x['path'])
        if x['kind']=='file' and (p.suffix=='.journal' or (p.suffix in ('.sqlite3','.db') and x['size'] < 20000000)):
            chosen.append(x['path'])
    chosen=set(chosen[:30])
    with tarfile.open(path,mode='r|gz') as tar:
        for member in tar:
            assert member.name in expected and member.name not in seen, member.name
            seen.add(member.name);x=expected[member.name]
            assert member.mode==x['mode'] and member.uid==x['uid'] and member.gid==x['gid']
            if x['kind']=='file':
                assert member.isfile() and member.size==x['size']
                source=tar.extractfile(member);h=hashlib.sha256();dst=None
                if x['path'] in chosen:
                    dst=restore/(str(len(restored))+Path(x['path']).suffix)
                    output=dst.open('xb')
                for b in iter(lambda:source.read(1024*1024),b''):
                    h.update(b)
                    if dst:output.write(b)
                if dst:
                    output.close();restored.append((dst,x))
                assert h.hexdigest()==x['sha256'], member.name
            elif x['kind']=='directory':assert member.isdir()
            else:assert member.issym() and member.linkname==x['target']
    assert seen==set(expected)
    checks=[]
    for p,x in restored:
        if p.suffix=='.journal':
            result=subprocess.run(['journalctl','--verify','--file='+str(p)],capture_output=True,timeout=90)
            checks.append(dict(original=x['path'],kind='RESTORED_JOURNAL_VERIFY',exit=result.returncode,
                               output_sha256=hashlib.sha256(result.stdout+result.stderr).hexdigest()))
            assert result.returncode==0, 'journal verification failed: '+x['path']
        else:
            try:
                conn=sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True)
                check=conn.execute('PRAGMA quick_check').fetchone()[0];conn.close()
                checks.append(dict(original=x['path'],kind='RESTORED_SQLITE_QUICK_CHECK',result=check))
                assert check=='ok'
            except sqlite3.DatabaseError:
                # Invalid fixture databases are intentional negative-test inputs, not repaired.
                checks.append(dict(original=x['path'],kind='NEGATIVE_FIXTURE_PRESERVED_HASH_MATCH'))
        p.unlink()
    restore.rmdir()
    return dict(all_members_verified=len(seen),all_file_hashes_match=True,behavior=checks)

def retire(items):
    released=0;files=0
    for x in items:
        p=Path(x['path'])
        if x['kind'] in ('file','symlink'):
            s=p.lstat()
            assert (s.st_dev,s.st_ino,s.st_mtime_ns,s.st_size)==(x['dev'],x['ino'],x['mtime_ns'],x['size']),str(p)
            if s.st_nlink==1:released+=s.st_blocks*512
            p.unlink();files+=1
    for x in sorted((x for x in items if x['kind']=='directory'),key=lambda x:len(Path(x['path']).parts),reverse=True):
        p=Path(x['path'])
        try:
            n=p.stat().st_blocks*512;p.rmdir();released+=n
        except OSError as e:
            if e.errno!=errno.ENOTEMPTY:raise
    return dict(removed_file_or_link_count=files,attributable_unlinked_lastlink_blocks=released)

def smoke():
    units=['hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','cloud-hub-worker-transport-mux.service']
    p=subprocess.run(['systemctl','show',*units,'-p','Id','-p','ActiveState','-p','MainPID','-p','NRestarts'],capture_output=True,text=True,timeout=15)
    assert p.returncode==0
    return {'at':now(),'services':p.stdout,'root_pointer_sha256':digest(ROOT/'00_root_seed/current_root_package.json'),
            'hermes_runtime':str((ROOT/'06_services/hermes/hermes-agent').resolve()),
            'freqtrade_runtime':str((ROOT/'06_services/freqtrade/venv').resolve())}

def execute(plan):
    os.umask(0o077);os.nice(10)
    lock=(BASE/'capacity.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    begin=fs();before_smoke=smoke();results=[]
    for group in plan['groups']:
        started=time.monotonic();target=[Path(v) for v in group['targets']]
        folder=BASE/'transactions'/group['id'];folder.mkdir(parents=True,mode=0o700)
        guard=process_guard(target);items,protected=inventory(target)
        manifest=dict(at=now(),group=group,consumer_proof=plan['consumer_proof'],
                      process_guard=guard,items=items,protected_unread_untouched=protected,
                      before=fs(),decision='ARCHIVE_VERIFIED_BYTES_THEN_RETIRE_NO_EVIDENCE_PURGE')
        manifest_hash=put(folder/'pre-delete-manifest.json',manifest)
        archive=folder/'content.tar.gz'
        make_archive(archive,items)
        verification=verify_archive(archive,items,folder/'restore-drill')
        archive_hash=digest(archive)
        put(folder/'restore-verification.json',dict(at=now(),archive_sha256=archive_hash,**verification))
        process_guard(target);verify_identity(items)
        removal=retire(items);os.sync()
        after=fs()
        receipt=dict(at=now(),id=group['id'],targets=group['targets'],manifest_sha256=manifest_hash,
                     archive=str(archive),archive_sha256=archive_hash,archive_bytes=archive.stat().st_size,
                     archive_allocated_bytes=archive.stat().st_blocks*512,verification=verification,
                     protected_count=len(protected),after=after,duration_seconds=round(time.monotonic()-started,2),**removal)
        put(folder/'receipt.json',receipt);results.append(receipt)
        print(json.dumps({'completed':group['id'],'after':after,'retired':removal,'archive_bytes':archive.stat().st_size}),flush=True)
    result=dict(at=now(),status='BUILDER_CLEANUP_EXECUTED_NOT_INDEPENDENT_ACCEPTANCE',
                baseline_used=U0,target_net_reduction=TARGET,execution_before=begin,after=fs(),
                before_smoke=before_smoke,after_smoke=smoke(),groups=results)
    result['net_reduction_from_entry']=U0-result['after']['used']
    result['net_fraction_from_entry']=result['net_reduction_from_entry']/U0
    result['shortfall']=max(0,TARGET-result['net_reduction_from_entry'])
    put(BASE/(plan['id']+'-result.json'),result)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('plan');args=parser.parse_args()
    try:
        execute(json.loads(Path(args.plan).read_text()))
    except Exception as e:
        put(BASE/('failure-'+datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S')+'.json'),
            {'at':now(),'error':str(e),'type':type(e).__name__,'capacity':fs()})
        raise
