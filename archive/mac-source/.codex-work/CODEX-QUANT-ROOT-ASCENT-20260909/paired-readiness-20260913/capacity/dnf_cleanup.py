"""Single-use DNF solver cache plan; default prepare, never broad retention.

Adapted from the existing scoped DNF offline-regeneration precedent. Uses the
same native DNF locks and project mutation lock only for authorized apply.
"""
import argparse
import contextlib
import datetime
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import stat
import sys
import tempfile
import time
import urllib.request

BASE = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/paired-readiness-20260913/capacity')
CACHE = Path('/var/cache/dnf')
REPO = 'alinux3-updates'
LOCK = Path('/run/lock/quant-fabric-pre-mutation-consumer-proof.lock')
MAX_BYTES = 256 * 1024**2
MAX_TREE = 400 * 1024**2
REFERENCE_ROOTS = [Path('/opt/quant-fabric/10_scripts'), Path('/opt/quant-fabric/09_configs/hermes/scripts'),
    Path('/etc/systemd/system'), Path('/usr/lib/systemd/system'), Path('/etc/cron.d'),
    Path('/etc/cron.daily'), Path('/var/spool/cron'), Path('/etc/logrotate.d')]


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def canon(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(1024**2), b''):
            h.update(b)
    return h.hexdigest()


def real(path):
    require(path.is_absolute() and '..' not in path.parts and path.resolve() == path, 'UNSAFE_PATH')
    for p in [path] + list(path.parents):
        require(not p.is_symlink(), 'SYMLINK')


def snap(path):
    real(path)
    s = path.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1, 'NOT_SINGLE_REGULAR_FILE')
    require(s.st_size <= MAX_TREE, 'FILE_BOUND')
    value = dict(path=str(path), device=s.st_dev, inode=s.st_ino, size=s.st_size,
                 allocated=s.st_blocks*512, mtime_ns=s.st_mtime_ns, ctime_ns=s.st_ctime_ns,
                 mode=stat.S_IMODE(s.st_mode), uid=s.st_uid, gid=s.st_gid, sha256=sha(path))
    t = path.lstat()
    require((s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)==
            (t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns), 'READ_DRIFT')
    return value


def eligible(path, cache=CACHE):
    real(cache); real(path)
    require(path.parent == cache and path.suffix in ('.solv', '.solvx'), 'PROTECTED_OR_OUT_OF_SCOPE')
    require(re.fullmatch(r'[A-Za-z0-9_.:-]+\.(solv|solvx)', path.name) is not None, 'CACHE_NAME')


def persist(path, obj):
    real(path.parent)
    raw = canon(obj)
    with path.open('xb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    syncdir(path.parent)
    return hashlib.sha256(raw).hexdigest()


def syncdir(path):
    fd = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def objects(cache=CACHE):
    real(cache)
    rows = []
    for parent, dirs, files in os.walk(str(cache), followlinks=False):
        for name in dirs:
            real(Path(parent)/name)
        for name in sorted(files):
            if name.endswith('_lock.pid'):
                continue
            rows.append(snap(Path(parent)/name))
            require(len(rows) <= 120, 'CACHE_FILE_BOUND')
    require(sum(x['size'] for x in rows) <= MAX_TREE, 'CACHE_BYTES_BOUND')
    return sorted(rows, key=lambda r:r['path'])


def consumers(cache=CACHE, proc_root=Path('/proc')):
    hits, unknown, count = [], [], 0
    for proc in proc_root.glob('[0-9]*'):
        if proc.name == str(os.getpid()):
            continue
        count += 1
        try:
            comm = (proc/'comm').read_text().strip()
            cmd = (proc/'cmdline').read_bytes().split(b'\0')
            if comm in ('dnf','yum','rpm','packagekitd') or any(
                    x in (b'/usr/bin/dnf',b'/usr/bin/yum',b'/usr/bin/rpm') for x in cmd):
                hits.append({'pid':proc.name,'kind':'package_manager','comm':comm})
            if any(str(cache).encode() in x for x in cmd):
                hits.append({'pid':proc.name,'kind':'cache_command'})
            for fd in (proc/'fd').iterdir():
                try:
                    if os.readlink(fd).startswith(str(cache)+'/'):
                        hits.append({'pid':proc.name,'kind':'open_cache'})
                except FileNotFoundError:
                    pass
            if str(cache)+'/' in (proc/'maps').read_text():
                hits.append({'pid':proc.name,'kind':'mapped_cache'})
        except (FileNotFoundError, ProcessLookupError):
            pass
        except OSError as e:
            unknown.append({'pid':proc.name,'error':type(e).__name__})
    return {'process_count':count,'hits':hits,'unknown':unknown}


def references(cache=CACHE, roots=REFERENCE_ROOTS):
    checked, hits, unknown = [], [], []
    for root in roots:
        if not root.exists():
            continue
        for parent, dirs, files in os.walk(str(root), followlinks=False):
            dirs[:] = [d for d in dirs if d not in ('__pycache__','.git','node_modules','venv') and not (Path(parent)/d).is_symlink()]
            for name in sorted(files):
                p = Path(parent)/name
                if p.is_symlink() or not p.is_file() or p.suffix in ('.pem','.key','.env'):
                    continue
                if p.stat().st_size > 2*1024**2:
                    unknown.append(str(p)); continue
                raw = p.read_bytes()
                checked.append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest()})
                if str(cache).encode() in raw:
                    hits.append(str(p))
                require(len(checked) <= 14000, 'REFERENCE_COUNT_BOUND')
    return {'roots':[str(r) for r in roots], 'files_checked':len(checked),
            'coverage_sha256':hashlib.sha256(canon(sorted(checked,key=lambda r:r['path']))).hexdigest(),
            'hits':hits,'unknown':unknown,'scope':'Current scripts/startup; native DNF owns regenerate-on-demand, not application evidence'}


def assert_clear(proof):
    require(not proof['hits'] and not proof['unknown'], 'CONSUMER_OR_COVERAGE_GAP')


def package_set(cache, scratch):
    import dnf
    (scratch/'state').mkdir(exist_ok=True)
    (scratch/'logs').mkdir(exist_ok=True)
    with dnf.Base() as base:
        base.conf.cachedir = str(cache)
        base.conf.persistdir = str(scratch/'state')
        base.conf.logdir = str(scratch/'logs')
        base.conf.cacheonly = True
        base.conf.plugins = False
        base.read_all_repos()
        require(REPO in [r.id for r in base.repos.iter_enabled()], 'REPO_NOT_CURRENTLY_ENABLED')
        for repo in list(base.repos.iter_enabled()):
            if repo.id != REPO:
                repo.disable()
        repos = sorted(r.id for r in base.repos.iter_enabled())
        base.fill_sack(load_system_repo=False)
        rows = sorted((p.name,str(p.epoch),p.version,p.release,p.arch,p.reponame)
                      for p in base.sack.query().available())
        require(len(rows) > 0, 'EMPTY_REPO_RESULT')
        return {'enabled_repos':repos,'package_count':len(rows),
                'package_set_sha256':hashlib.sha256(canon(rows)).hexdigest(),
                'cacheonly':True,'system_rpmdb_loaded':False,'plugins':False}


def restore_gzip(archive, destination, expected):
    real(archive); real(destination.parent)
    count, h = 0, hashlib.sha256()
    try:
        with gzip.open(str(archive),'rb') as src, destination.open('xb') as dst:
            for b in iter(lambda:src.read(1024**2),b''):
                count += len(b)
                require(count <= expected['size'], 'RESTORE_OVERSIZE')
                dst.write(b); h.update(b)
            dst.flush(); os.fsync(dst.fileno())
        require(count == expected['size'] and h.hexdigest() == expected['sha256'], 'RESTORE_MISMATCH')
        syncdir(destination.parent)
    except Exception:
        # A failed private restore is never promoted to the cache path.
        raise


def prepare(out, cache=CACHE, query=package_set, process_probe=consumers, ref_probe=references):
    real(out); require(out.is_dir(), 'OUTPUT_NOT_DIRECTORY')
    require(not (out/'purge-plan.json').exists(), 'PLAN_EXISTS_NO_REPREPARE')
    initial = objects(cache)
    selected = [r for r in initial if Path(r['path']).parent == cache and
                Path(r['path']).name in (REPO+'.solv',REPO+'-filenames.solvx',REPO+'-updateinfo.solvx')]
    require(0 < len(selected) <= 30 and sum(r['size'] for r in selected) <= MAX_BYTES, 'SELECTION_BOUND')
    for row in selected:
        eligible(Path(row['path']), cache)
    cp, rp = process_probe(cache), ref_probe(cache)
    assert_clear(cp); assert_clear(rp)
    fs = os.statvfs(out)
    require(fs.f_bavail*fs.f_frsize > 4*1024**3 + 3*sum(r['size'] for r in initial), 'RECOVERY_HEADROOM')
    backups = out/'recovery'; backups.mkdir(mode=0o700,exist_ok=True)
    real(backups)
    require(not any(backups.iterdir()), 'PARTIAL_RECOVERY_RECONCILE_FIRST')
    archives = []
    with tempfile.TemporaryDirectory(prefix='isolated-recovery-',dir=str(out)) as temp:
        trial = Path(temp); trial_cache = trial/'cache'; trial_cache.mkdir()
        for row in initial:
            p = Path(row['path']); target = trial_cache/p.relative_to(cache)
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(str(p),str(target))
            require(sha(target)==row['sha256'], 'COPY_DRIFT')
        baseline = query(trial_cache,trial)
        # Only isolated copies are removed during prepare.
        for p in trial_cache.iterdir():
            if p.suffix in ('.solv','.solvx'):
                p.unlink()
        recovered = query(trial_cache,trial)
        require(baseline == recovered, 'OFFLINE_BEHAVIOR_CHANGED')
        names = {p.name for p in trial_cache.iterdir() if p.suffix in ('.solv','.solvx')}
        accepted = [r for r in selected if Path(r['path']).name in names]
        require(accepted, 'NO_REGENERATED_CANDIDATES')
        for row in accepted:
            p = Path(row['path']); archive = backups/(row['sha256']+'.gz')
            if not archive.exists():
                with p.open('rb') as src, archive.open('xb') as dst:
                    with gzip.GzipFile(fileobj=dst,mode='wb',mtime=0,filename='') as gz:
                        shutil.copyfileobj(src,gz,1024**2)
                    dst.flush(); os.fsync(dst.fileno())
                os.chmod(archive,0o600)
            restored = trial/(p.name+'.exact-restore')
            restore_gzip(archive,restored,row)
            archives.append({'source':row,'archive':snap(archive),'exact_restored_sha256':sha(restored)})
        require(objects(cache) == initial, 'LIVE_CACHE_CHANGED_DURING_PREPARE')
    cp2, rp2 = process_probe(cache), ref_probe(cache)
    assert_clear(cp2); assert_clear(rp2)
    require(rp == rp2, 'CONTROL_REFERENCE_DRIFT')
    plan = {'schema':'qf_dnf_solver_purge_plan_v1','at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'class':'REGENERABLE_DNF_SOLVER_CACHE','cache':str(cache),'items':archives,
            'selected_repo':REPO,'scope_reason':'Single existing enabled update repo to bound native resolver memory; all other cache kept',
            'retained':[r for r in initial if r not in accepted], 'consumer_proof':cp2,'reference_proof':rp2,
            'baseline':baseline,'offline_regeneration':recovered,'exact_archive_restore':True,
            'not_regenerated_keep':[r for r in selected if r not in accepted],
            'candidate_logical_bytes':sum(r['size'] for r in accepted),
            'candidate_allocated_bytes':sum(r['allocated'] for r in accepted),
            'compressed_recovery_allocated_bytes':sum(a['archive']['allocated'] for a in archives),
            'production_purged_files':0,'apply_authorized':False,'formal_acceptance':False,
            'exclusions':['all /opt/quant-fabric runtime, root, canonical, evidence, frozen deliveries, research, backups, archives',
                          'all repository raw metadata, installed packages, package-manager config and unknown objects'],
            'recurrence':'Existing dnf-makecache.timer can regenerate these files; temporary reclaim, not permanent growth reduction',
            'recheck':'Exact live identities + retained sources + current references/processes under existing mutation and DNF locks before apply'}
    digest = persist(out/'purge-plan.json',plan)
    return {'status':'DRY_RUN_AND_ISOLATED_RECOVERY_PASS','plan_sha256':digest,
            'candidates':len(archives),'allocated_bytes':plan['candidate_allocated_bytes'],
            'production_purged_files':0,'unregenerated_count':len(plan['not_regenerated_keep'])}


def validate_plan(plan, out, cache=CACHE):
    require(plan['schema']=='qf_dnf_solver_purge_plan_v1' and plan['cache']==str(cache), 'PLAN_SCOPE')
    require(plan['selected_repo']==REPO, 'REPO_SCOPE')
    require(0 < len(plan['items']) <= 30, 'ITEM_COUNT')
    paths = [a['source']['path'] for a in plan['items']]
    require(len(paths)==len(set(paths)), 'DUPLICATE_ITEM')
    require(sum(a['source']['size'] for a in plan['items']) <= MAX_BYTES, 'ITEM_BYTES')
    for item in plan['items']:
        eligible(Path(item['source']['path']),cache)
        require(Path(item['source']['path']).name in (REPO+'.solv',REPO+'-filenames.solvx',REPO+'-updateinfo.solvx'), 'REPO_SCOPE')
        archive = Path(item['archive']['path'])
        require(archive.parent==out/'recovery' and archive.name==item['source']['sha256']+'.gz', 'ARCHIVE_SCOPE')
        require(snap(archive)==item['archive'], 'ARCHIVE_DRIFT')
    for row in plan['retained']:
        require(str(Path(row['path'])).startswith(str(cache)+'/'), 'RETAINED_SCOPE')
        require(snap(Path(row['path']))==row, 'RETAINED_SOURCE_DRIFT')


def apply_locked(plan, out, cache=CACHE, process_probe=consumers, ref_probe=references, before_delete=None):
    """Caller holds existing project and native DNF locks; no automatic retries."""
    validate_plan(plan,out,cache)
    receipt = out/'apply-receipt.json'
    require(not receipt.exists() and not (out/'delete-intent.json').exists(), 'ALREADY_STARTED_RECONCILE_ONLY')
    cp, rp = process_probe(cache), ref_probe(cache)
    assert_clear(cp); assert_clear(rp)
    require(rp==plan['reference_proof'], 'REFERENCE_DRIFT_REPLAN')
    for item in plan['items']:
        require(snap(Path(item['source']['path']))==item['source'], 'CANDIDATE_DRIFT')
    persist(out/'delete-intent.json',{'plan_sha256':sha(out/'purge-plan.json'),'consumer_proof':cp,
                                    'at':datetime.datetime.now(datetime.timezone.utc).isoformat()})
    # Journal precedes each unlink; interrupted or uncertain runs require reconciliation.
    with (out/'deletion.jsonl').open('x') as journal:
        for item in plan['items']:
            path = Path(item['source']['path'])
            if before_delete:
                before_delete(path)
            assert_clear(process_probe(cache))
            require(snap(path)==item['source'], 'PRE_UNLINK_DRIFT')
            journal.write(canon({'event':'PRE_DELETE','source':item['source']}).decode()); journal.flush(); os.fsync(journal.fileno())
            path.unlink(); syncdir(path.parent)
            journal.write(canon({'event':'DELETED','path':str(path)}).decode()); journal.flush(); os.fsync(journal.fileno())
    result = {'status':'APPLIED_REGENERABLE_CACHE_ONLY','files':len(plan['items']),
              'gross_allocated_unlinked':sum(i['source']['allocated'] for i in plan['items']),
              'formal_acceptance':False}
    persist(receipt,result)
    return result


def restore_locked(plan,out,cache=CACHE,process_probe=consumers):
    validate_plan(plan,out,cache); assert_clear(process_probe(cache))
    for item in plan['items']:
        p = Path(item['source']['path'])
        if p.exists():
            require(sha(p)==item['source']['sha256'], 'NEW_CACHE_CONFLICT_NO_OVERWRITE')
            continue
        temp = out/(p.name+'.restore')
        require(not temp.exists(), 'RESTORE_PARTIAL_RECONCILE')
        restore_gzip(Path(item['archive']['path']),temp,item['source'])
        os.chmod(temp,item['source']['mode'])
        os.chown(temp,item['source']['uid'],item['source']['gid'])
        # Exclusive destination creation via hardlink, never overwrite regenerated cache.
        os.link(str(temp),str(p)); syncdir(cache)
        temp.unlink(); syncdir(out)
    return {'status':'EXACT_CONTENT_RESTORED','files':len(plan['items']),
            'identity_scope':'bytes, owner and mode; inode/ctime necessarily new'}


@contextlib.contextmanager
def locks():
    import dnf.lock
    real(LOCK); require(LOCK.is_file(), 'EXISTING_PROJECT_LOCK_REQUIRED')
    with LOCK.open('r+') as handle, contextlib.ExitStack() as stack:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for lock in (dnf.lock.build_metadata_lock(str(CACHE),True),
                     dnf.lock.build_download_lock(str(CACHE),True),
                     dnf.lock.build_rpmdb_lock('/var/lib/dnf',True)):
            stack.enter_context(lock)
        yield


def host_guard():
    require(socket.gethostname()=='cloud-hub-01','HOST')
    for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
        require(urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip()==v,'HOST_'+k)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--mode',choices=['prepare','apply','restore'],default='prepare')
    p.add_argument('--plan-sha256')
    args=p.parse_args()
    host_guard(); signal.alarm(120); os.nice(15)
    real(BASE); require(BASE.is_dir(),'STAGED_REPORT_DIRECTORY_REQUIRED')
    if args.mode=='prepare':
        result=prepare(BASE)
    else:
        require(bool(args.plan_sha256) and sha(BASE/'purge-plan.json')==args.plan_sha256,'EXACT_PLAN_PIN_REQUIRED')
        plan=json.loads((BASE/'purge-plan.json').read_bytes())
        with locks():
            result=apply_locked(plan,BASE) if args.mode=='apply' else restore_locked(plan,BASE)
    print(json.dumps(result))


if __name__=='__main__':
    main()
