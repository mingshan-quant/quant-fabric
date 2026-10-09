"""Cold multi-file store with explicit companions and resumable restoration."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import time
import tempfile
import uuid
from contextlib import closing

EXCLUDED_DIRS={'logs','image_cache','audio_cache','cache','sandboxes','lsp','backups',
    'state-snapshots','.curator_backups','terminal-sessions','pending_messages'}
CONTROL={'ESTOP','.drain_request.json','gateway.pid','gateway_state.json','gateway.sock',
    'dashboard.pid','gateway-starts.log','ticker_heartbeat','ticker_last_success','ticker_error',
    'ticker_last_error','.update_pending.json','.update_pending.claimed.json','.update_output.txt',
    '.restart_pending.json','.planned_restart.json'}
EXCLUDED_PATHS=set()

def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def publish_json(path,value):
    temp=path.with_name(path.name+'.write-'+uuid.uuid4().hex)
    with temp.open('xb') as f:
        f.write((json.dumps(value,sort_keys=True,indent=2)+'\n').encode());f.flush();os.fsync(f.fileno())
    temp.chmod(0o600);temp.replace(path);fsync_dir(path.parent)

def digest(path,guard=lambda:None):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):guard();h.update(chunk)
    return h.hexdigest()

def identity(path,guard=lambda:None):
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode): raise RuntimeError('NON_REGULAR_MANAGED_FILE')
    return {'sha256':digest(path,guard),'bytes':s.st_size,'mode':stat.S_IMODE(s.st_mode),'uid':s.st_uid,'gid':s.st_gid}

def managed(home):
    home=Path(home)
    files=[]
    for root,dirs,names in os.walk(home,followlinks=False):
        root=Path(root)
        dirs[:]=[d for d in dirs if str(root/d) not in EXCLUDED_PATHS and not (root==home and d in EXCLUDED_DIRS)]
        for d in dirs:
            if (root/d).is_symlink(): raise RuntimeError('MANAGED_DIRECTORY_SYMLINK')
        for name in names:
            p=root/name
            if str(p) in EXCLUDED_PATHS or name in CONTROL or name.endswith('.lock'):continue
            if str(p.relative_to(home)) in ('state/gateway.heartbeat','state/gateway.lifecycle.json'):continue
            if p.is_symlink():raise RuntimeError('MANAGED_FILE_SYMLINK')
            if p.is_file():files.append(p)
    return sorted(files)

def inventory(home,guard=lambda:None):
    # Includes orphan WAL/SHM/journal even when their main DB is missing.
    return {str(p.relative_to(home)):identity(p,guard) for p in managed(home)}

def safe_child(root,relative):
    rel=Path(relative)
    p=root/rel
    if rel.is_absolute() or '..' in rel.parts or p.resolve()!=p.absolute():
        raise RuntimeError('UNSAFE_ARCHIVE_PATH')
    return p

def snapshot(home,destination,guard=lambda:None,*,quiesced=False):
    if not quiesced or destination.exists():raise RuntimeError('STOPPED_NEW_SNAPSHOT_REQUIRED')
    before=inventory(home,guard)
    destination.mkdir(mode=0o700)
    rows=[]
    for rel,entry in before.items():
        guard();p=home/rel
        archive=destination/'files'/Path(rel+'.gz');archive.parent.mkdir(parents=True,exist_ok=True)
        with p.open('rb') as src,archive.open('xb') as raw:
            with gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0,compresslevel=1) as dst:
                for chunk in iter(lambda:src.read(1024*1024),b''):guard();dst.write(chunk)
            raw.flush();os.fsync(raw.fileno())
        archive.chmod(0o400)
        rows.append(dict(path=rel,stored_path=str(archive.relative_to(destination)),
            archive_sha256=digest(archive,guard),**entry))
    if inventory(home,guard)!=before:raise RuntimeError('SNAPSHOT_GENERATION_CHANGED')
    manifest={'home':str(home),'rows':rows,'excluded_paths':sorted(EXCLUDED_PATHS)}
    publish_json(destination/'manifest.private.json',manifest)
    validate(home,destination,guard)
    check_database_copies(destination,manifest,guard)
    if inventory(home,guard)!=before:raise RuntimeError('SNAPSHOT_GENERATION_CHANGED')
    return manifest

def check_database_copies(preimage,manifest,guard=lambda:None):
    # Even mode=ro may create/change WAL companions. Observe only an archived
    # private family, retaining existing WAL commits and all original bytes.
    rows={r['path']:r for r in manifest['rows']}
    for rel,row in rows.items():
        if Path(rel).suffix not in ('.db','.sqlite','.sqlite3'):continue
        with tempfile.TemporaryDirectory(prefix='sqlite-check-',dir=preimage) as directory:
            target=Path(directory)/'database'
            for suffix in ('','-wal','-shm','-journal'):
                member=rows.get(rel+suffix)
                if member is None:continue
                with gzip.open(safe_child(preimage,member['stored_path']),'rb') as src,Path(str(target)+suffix).open('xb') as dst:
                    for chunk in iter(lambda:src.read(1024*1024),b''):guard();dst.write(chunk)
            with closing(sqlite3.connect(target.as_uri()+'?mode=ro',uri=True,timeout=1)) as c:
                deadline=time.monotonic()+120
                c.set_progress_handler(lambda:(guard() or int(time.monotonic()>deadline)),10000)
                if c.execute('PRAGMA quick_check(1)').fetchone()!=('ok',):raise RuntimeError('PREIMAGE_DB_CHECK_FAILED')

def validate(home,preimage,guard=lambda:None):
    manifest_path=preimage/'manifest.private.json'
    manifest=json.loads(manifest_path.read_text())
    if manifest['home']!=str(home):raise RuntimeError('WRONG_HOME_PREIMAGE')
    seen=set()
    for row in manifest['rows']:
        if row['path'] in seen or 'archive_reference' in row:raise RuntimeError('UNSAFE_MANIFEST')
        seen.add(row['path']);safe_child(home,row['path'])
        source=safe_child(preimage,row['stored_path'])
        if digest(source,guard)!=row['archive_sha256']:raise RuntimeError('CORRUPT_ARCHIVE')
        h=hashlib.sha256();size=0
        with gzip.open(source,'rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''):
                guard();size+=len(chunk)
                if size>row['bytes']:raise RuntimeError('DECODE_BUDGET_EXCEEDED')
                h.update(chunk)
        if h.hexdigest()!=row['sha256'] or size!=row['bytes']:raise RuntimeError('CORRUPT_DECODE')
    expected={r['path']:{k:r[k] for k in ('sha256','bytes','mode','uid','gid')} for r in manifest['rows']}
    return manifest,expected,digest(manifest_path)

def restore(home,preimage,quarantine,guard=lambda:None,*,expected_current=None):
    manifest,expected,manifest_hash=validate(home,preimage,guard)
    current=inventory(home,guard)
    plan_path=quarantine/'restore-plan.json'
    if quarantine.exists():
        if not plan_path.is_file():raise RuntimeError('UNKNOWN_QUARANTINE')
        plan=json.loads(plan_path.read_text())
        if plan['home']!=str(home) or plan['manifest_sha256']!=manifest_hash:
            raise RuntimeError('QUARANTINE_IDENTITY_DRIFT')
        if expected_current is not None and plan['original']!=expected_current:
            raise RuntimeError('QUARANTINE_GENERATION_DRIFT')
        if plan.get('complete') is True:
            if current!=expected:raise RuntimeError('LATER_WRITES_AFTER_COMPLETED_RESTORE')
            return
    else:
        if expected_current is not None and current!=expected_current:
            raise RuntimeError('LATER_WRITES_REFUSE_REWIND')
        quarantine.mkdir(mode=0o700)
        plan={'home':str(home),'manifest_sha256':manifest_hash,'original':current,'complete':False}
        publish_json(plan_path,plan)
    original=plan['original']
    # A mixed interrupted restore is admitted only when every present byte is
    # from the recorded original or target generation; unknown writes stop it.
    for rel,entry in current.items():
        if entry not in (original.get(rel),expected.get(rel)):
            raise RuntimeError('LATER_WRITES_DURING_RESTORE')
    for rel,entry in original.items():
        guard();source=safe_child(home,rel);saved=safe_child(quarantine/'original',rel)
        if source.exists() and identity(source,guard)==expected.get(rel):continue
        if saved.exists():
            if identity(saved,guard)!=entry:raise RuntimeError('QUARANTINE_BYTES_DRIFT')
            if source.exists():raise RuntimeError('DUPLICATE_UNEXPECTED_CURRENT_FILE')
        elif source.exists() and identity(source,guard)==entry:
            saved.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            guard()
            if identity(source,guard)!=entry:raise RuntimeError('LATER_WRITES_BEFORE_FILE_MOVE')
            os.replace(source,saved);fsync_dir(source.parent);fsync_dir(saved.parent)
            if identity(saved,guard)!=entry:
                if not source.exists():os.replace(saved,source);fsync_dir(source.parent)
                raise RuntimeError('LATER_WRITES_AT_FILE_MOVE')
        else:raise RuntimeError('ORIGINAL_BYTES_UNACCOUNTED')
    for row in manifest['rows']:
        guard();target=safe_child(home,row['path'])
        if target.exists():
            if identity(target,guard)!=expected[row['path']]:raise RuntimeError('RESTORE_TARGET_DRIFT')
            continue
        stage=quarantine/('rebuildable-'+hashlib.sha256(row['path'].encode()).hexdigest()+'.partial')
        if stage.is_symlink():raise RuntimeError('UNKNOWN_RESTORE_STAGE')
        if stage.exists():stage.unlink()
        with gzip.open(preimage/row['stored_path'],'rb') as src,stage.open('xb') as dst:
            for chunk in iter(lambda:src.read(1024*1024),b''):guard();dst.write(chunk)
            dst.flush();os.fsync(dst.fileno())
        os.chmod(stage,row['mode']);os.chown(stage,row['uid'],row['gid'])
        if identity(stage,guard)!=expected[row['path']]:raise RuntimeError('RESTORE_STAGE_MISMATCH')
        target.parent.mkdir(parents=True,exist_ok=True)
        stage.replace(target);fsync_dir(target.parent)
    if inventory(home,guard)!=expected:raise RuntimeError('RESTORE_FINAL_IDENTITY_MISMATCH')
    plan['complete']=True;publish_json(plan_path,plan)
