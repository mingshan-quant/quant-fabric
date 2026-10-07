"""Finite daily-report first migration, expected-byte CAS and old-slot recovery.

Only explicit five-module contracts. No scheduler, sender, provider or governance.
Cooperating publishers use this writer lock; original readers need no old business lock.
"""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time

NAMES = ('operating_report.py','reporting_snapshot.py','reporting_dimensions.py','reporting_evidence.py','reporting_front.py')
ENTRY = 'operating_report.py'


def raw_json(value):
    return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_spec(spec):
    if (set(spec) != {'schema','task_id','scope','old','new'} or
        spec['schema'] != 'quant-fabric/report-closure-first-migration/1' or
        spec['scope'] not in ('BOUNDED_DAILY_ENGINEERING_CANDIDATE','SYNTHETIC_OFFLINE_NO_ACCEPTANCE') or
        not re.fullmatch('[A-Za-z0-9_.-]{1,100}',spec['task_id'])):
        raise ValueError('SPEC_SHAPE')
    for side in ('old','new'):
        if set(spec[side]) != set(NAMES):
            raise ValueError('CLOSURE_MEMBERS')
        for name,pin in spec[side].items():
            if pin is None:
                if side != 'old' or name not in ('reporting_evidence.py','reporting_front.py'):
                    raise ValueError('ABSENT_PREIMAGE_SCOPE')
            elif (type(pin) is not dict or set(pin) != {'sha256','size_bytes'} or
                  not re.fullmatch('[a-f0-9]{64}',str(pin['sha256'])) or
                  type(pin['size_bytes']) is not int or not 0 < pin['size_bytes'] <= 1024*1024):
                raise ValueError('PIN_SHAPE')
    if any(spec['old'][name] is None for name in NAMES[:3]) or any(spec['new'][name] is None for name in NAMES):
        raise ValueError('FULL_CLOSURE_REQUIRED')
    return sha(raw_json(spec))


def read_pin(path,pin):
    if pin is None:
        if os.path.lexists(path):
            raise ValueError('ABSENT_PREIMAGE_CONFLICT:'+path.name)
        return None
    if (path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode)):
        raise ValueError('SOURCE_FILE_IDENTITY:'+path.name)
    with path.open('rb') as stream:
        raw=stream.read(1024*1024+1)
    if len(raw) != pin['size_bytes'] or sha(raw) != pin['sha256']:
        raise ValueError('EXPECTED_HASH_CONFLICT:'+path.name)
    return raw


def root_path(live):
    path=Path(live).absolute()
    if path.resolve(strict=True) != path or not path.is_dir():
        raise ValueError('LIVE_DIRECTORY_ALIAS')
    return path


def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)


def existing_bytes(path):
    if not os.path.lexists(path):
        return None
    if path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('MANAGED_FILE_IDENTITY:'+path.name)
    if path.stat().st_size > 1024*1024:
        raise ValueError('MANAGED_FILE_BOUND:'+path.name)
    with path.open('rb') as stream:
        raw=stream.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError('MANAGED_FILE_BOUND:'+path.name)
    return raw


def atomic(path,raw,*,expected=None,mode=0o644,guard=None):
    # All callers hold the same stable writer lock. No unconditional overwrite.
    if guard is not None:assert_target_lock(guard)
    current=existing_bytes(path)
    if current != expected:
        raise ValueError('CAS_CONFLICT:'+path.name)
    fd,temporary=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(raw);stream.flush();os.fchmod(stream.fileno(),mode);os.fsync(stream.fileno())
        # Recheck immediately before the rename. Unknown/out-of-protocol writers
        # are an explicit unsupported actor, never authority to overwrite drift.
        current=existing_bytes(path)
        if current != expected:raise ValueError('CAS_CONFLICT:'+path.name)
        if guard is not None:assert_target_lock(guard)
        os.replace(temporary,path);fsync_dir(path.parent)
    finally:
        if os.path.exists(temporary):os.unlink(temporary)


def pointer(spec_id,generation):
    return raw_json({'schema':'quant-fabric/report-closure-pointer/1','spec_id':spec_id,'generation':generation})


def control_path(live,spec_id):
    return live/'.qf-report-closure'/spec_id


def acquire_lock(stream,operation,*,timeout=10.0):
    deadline=time.monotonic()+timeout
    while True:
        try:
            fcntl.flock(stream,operation|fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic()>=deadline:raise ValueError('PUBLISH_LOCK_TIMEOUT')
            time.sleep(.02)


def target_lock_path(control):
    # Spec only identifies archived code/data. The mutex belongs to the one
    # canonical live directory entry shared by every first-migration spec.
    return control.parent/'entry.lock'


def assert_target_lock(guard):
    stream,lock,live_identity=guard
    opened=os.fstat(stream.fileno())
    named=lock.lstat()
    live=lock.parent.parent
    current=live.stat()
    if (lock.resolve(strict=True)!=lock or not stat.S_ISREG(named.st_mode) or
        (opened.st_dev,opened.st_ino)!=(named.st_dev,named.st_ino) or
        opened.st_nlink!=1 or (current.st_dev,current.st_ino)!=live_identity):
        raise ValueError('TARGET_LOCK_OR_DIRECTORY_CHANGED')


def target_lock_identity(guard):
    assert_target_lock(guard)
    stream,lock,live_identity=guard
    opened=os.fstat(stream.fileno())
    return {'entry':ENTRY,'live_directory_device':live_identity[0],
            'live_directory_inode':live_identity[1],
            'lock_device':opened.st_dev,'lock_inode':opened.st_ino}


@contextlib.contextmanager
def writer(control):
    for path in (control.parent,control):
        if os.path.lexists(path) and (path.resolve(strict=True) != path or not path.is_dir()):
            raise ValueError('CONTROL_ALIAS')
    for path in (control.parent,control):
        if not path.exists():
            try:path.mkdir(mode=0o755)
            except FileExistsError:
                if path.resolve(strict=True)!=path or not path.is_dir():raise ValueError('CONTROL_ALIAS')
            else:path.chmod(0o755)
    lock=target_lock_path(control)
    if os.path.lexists(lock) and (lock.is_symlink() or not lock.is_file()):
        raise ValueError('WRITER_LOCK_IDENTITY')
    live=control.parent.parent
    live_stat=live.stat()
    new_lock=not lock.exists()
    descriptor=os.open(lock,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o644)
    with os.fdopen(descriptor,'a+b') as stream:
        if new_lock:os.fchmod(stream.fileno(),0o644)
        guard=(stream,lock,(live_stat.st_dev,live_stat.st_ino))
        assert_target_lock(guard)
        acquire_lock(stream,fcntl.LOCK_EX)
        assert_target_lock(guard)
        yield guard



def event(control,phase,**fields):
    path=control/'events.jsonl'
    if path.is_symlink() or (path.exists() and path.stat().st_size > 128*1024):
        raise ValueError('EVENT_LOG_BOUND')
    row={'phase':phase,'pid':os.getpid(),**fields}
    with path.open('ab') as stream:
        stream.write(json.dumps(row,sort_keys=True).encode()+b'\n');stream.flush();os.fsync(stream.fileno())
    fsync_dir(control)
    return row


def bridge_source(spec,spec_id):
    template=Path(__file__).with_name('bridge_template.py').read_bytes()
    return ('_SPEC_ID = '+repr(spec_id)+'\n_SPEC = '+repr(json.loads(raw_json(spec)))+'\n').encode()+template


def check_legacy_dependencies(live,spec):
    for name in NAMES:
        if name != ENTRY:read_pin(live/name,spec['old'][name])


def publish(live,candidate,spec,*,checkpoint=None):
    live=root_path(live);candidate=root_path(candidate);spec_id=validate_spec(spec)
    control=control_path(live,spec_id);bridge=bridge_source(spec,spec_id)
    # A conflict found at admission creates no managed namespace or source writes.
    originals={name:read_pin(live/name,pin) for name,pin in spec['old'].items()}
    targets={name:read_pin(candidate/name,pin) for name,pin in spec['new'].items()}
    entry_mode=stat.S_IMODE((live/ENTRY).stat().st_mode)
    if ((live/ENTRY).stat().st_uid != os.geteuid() or
        (live/ENTRY).stat().st_gid != os.getegid()):raise ValueError('ENTRY_OWNER_OR_GROUP_MISMATCH')
    with writer(control) as guard:
        if (control/'descriptor.json').exists():raise ValueError('EXISTING_TRANSACTION_RECOVER_OR_INSPECT')
        originals={name:read_pin(live/name,pin) for name,pin in spec['old'].items()}
        event(control,'PREPARING',spec_id=spec_id)
        temporary=Path(tempfile.mkdtemp(prefix='.staging-',dir=control))
        copied=0
        for slot,bodies in [('old',originals),('new',targets)]:
            directory=temporary/slot;directory.mkdir()
            for name,raw in bodies.items():
                if raw is not None:
                    atomic(directory/name,raw,expected=None,mode=0o444)
                    copied+=1
                    if copied==1 and checkpoint:checkpoint('after_first_stage_file')
            directory.chmod(0o555)
            fsync_dir(directory)
        temporary.chmod(0o555)
        fsync_dir(temporary)
        generations=control/'generations'
        if os.path.lexists(generations):raise ValueError('EXISTING_GENERATIONS_HELD')
        os.rename(temporary,generations);fsync_dir(control)
        descriptor={'schema':'quant-fabric/report-closure-descriptor/1','spec_id':spec_id,
                    'spec':spec,'bridge_sha256':sha(bridge),'original_entry_mode':entry_mode,
                    'target_lock_identity':target_lock_identity(guard)}
        atomic(control/'descriptor.json',raw_json(descriptor),expected=None)
        atomic(control/'active.json',pointer(spec_id,'old'),expected=None)
        event(control,'PREPARED_OLD',descriptor_sha256=sha(raw_json(descriptor)))
        if checkpoint:checkpoint('after_prepared')
        # First migration commits only this entry. Old dependencies and both
        # absent top-level preimages remain unchanged for already-open old code.
        for name,pin in spec['old'].items():read_pin(live/name,pin)
        atomic(live/ENTRY,bridge,expected=originals[ENTRY],mode=entry_mode,guard=guard)
        if checkpoint:checkpoint('after_entry_replace')
        event(control,'BRIDGE_INSTALLED_OLD',entry_sha256=sha(bridge))
        if checkpoint:checkpoint('after_bridge')
        check_legacy_dependencies(live,spec)
        if sha((live/ENTRY).read_bytes()) != sha(bridge):raise ValueError('ENTRY_CAS_CONFLICT')
        for name,pin in spec['new'].items():read_pin(generations/'new'/name,pin)
        atomic(control/'active.json',pointer(spec_id,'new'),expected=pointer(spec_id,'old'),guard=guard)
        if checkpoint:checkpoint('after_pointer_replace')
        event(control,'ACTIVE_NEW',entry_sha256=sha(bridge),pointer_sha256=sha(pointer(spec_id,'new')))
        if checkpoint:checkpoint('after_pointer')
        return {'status':'ACTIVE_NEW','spec_id':spec_id,'bridge_sha256':sha(bridge),'code_closure':spec['new'],
                'production_acceptance':'NOT_CREATED_BY_THIS_PROTOCOL',
                'target_lock_identity':target_lock_identity(guard)}


def recover(live,spec):
    live=root_path(live);spec_id=validate_spec(spec);control=control_path(live,spec_id)
    if not control.exists():raise ValueError('NO_TRANSACTION')
    with writer(control) as guard:
        # Do not replace an unknown entry, pointer, directory or changed old dependency.
        check_legacy_dependencies(live,spec)
        entry_raw=existing_bytes(live/ENTRY)
        original=read_pin(live/ENTRY,spec['old'][ENTRY]) if entry_raw is not None and sha(entry_raw) == spec['old'][ENTRY]['sha256'] else None
        if original is not None:
            return event(control,'RECOVERED_ORIGINAL_OLD',status='RECOVERED_ORIGINAL_OLD',spec_id=spec_id)
        bridge=bridge_source(spec,spec_id)
        if entry_raw != bridge:raise ValueError('UNKNOWN_ENTRY_DO_NOT_REPAIR')
        descriptor=json.loads(existing_bytes(control/'descriptor.json'))
        if descriptor.get('target_lock_identity') != target_lock_identity(guard):raise ValueError('RECOVERY_TARGET_LOCK_BINDING_CONFLICT')
        if descriptor.get('spec') != spec or descriptor.get('bridge_sha256') != sha(bridge):raise ValueError('RECOVERY_DESCRIPTOR_CONFLICT')
        for name,pin in spec['old'].items():
            if pin is not None:read_pin(control/'generations'/'old'/name,pin)
        path=control/'active.json'
        raw=existing_bytes(path)
        if raw not in (pointer(spec_id,'old'),pointer(spec_id,'new')):raise ValueError('UNKNOWN_POINTER_DO_NOT_REPAIR')
        if raw != pointer(spec_id,'old'):atomic(path,pointer(spec_id,'old'),expected=raw,guard=guard)
        return event(control,'RECOVERED_OLD_CLOSURE',status='RECOVERED_OLD_CLOSURE',spec_id=spec_id,
            pointer_sha256=sha(pointer(spec_id,'old')),inflight_new='RETAINS_CAPTURED_COMPLETE_NEW_CLOSURE_NOT_REVOKED')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['publish','recover'])
    parser.add_argument('--live',required=True)
    parser.add_argument('--spec',required=True)
    parser.add_argument('--candidate')
    args=parser.parse_args();spec=json.loads(Path(args.spec).read_bytes())
    if args.action == 'publish':
        if not args.candidate:parser.error('publish requires --candidate')
        result=publish(args.live,args.candidate,spec)
    else:result=recover(args.live,spec)
    print(json.dumps(result,sort_keys=True))

if __name__=='__main__':main()
