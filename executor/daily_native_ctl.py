"""Owner's nonsecret TEST control file; never starts an engine or reads keys."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import uuid

from executor.daily_probe_ctl import Blocked, WINDOW, encoded, next_slot, stamp, utc, validate_config
from executor.daily_native_bridge import need, read_protected, validate_command


def command(config, enabled, now):
    validate_config(config)
    need(config['mode'] == 'TEST','LIVE_original_account_writer_NOT_ESTABLISHED')
    now = utc(now)
    slot = max(next_slot(now,config['slot_jst']),utc(config['window']['valid_from'])) if enabled else None
    if enabled: need(slot < utc(config['window']['valid_until']),'frozen_window_expired')
    return dict(schema_version=1,command_id=uuid.uuid4().hex,
        config_sha256=hashlib.sha256(encoded(config).encode()).hexdigest(),mode='TEST',
        account_id=config['account_id'],writer_id=config['writer_id'],native_run_id=config['native_run_id'],
        enabled=enabled,issued_at=stamp(now),next_slot=stamp(slot) if slot else None)


def publish(config, path, *, enabled, owner_confirm=False, now=None):
    need(type(enabled) is bool and (not enabled or owner_confirm is True),'explicit_Owner_enable_required')
    value = command(config,enabled,now or datetime.now(timezone.utc))
    path = Path(path)
    parent = path.parent
    need(path.is_absolute() and parent.resolve() == parent and parent.is_dir(),'existing_absolute_control_directory')
    st = parent.stat()
    need(st.st_uid == os.getuid() and not st.st_mode & 0o022,'owner_control_directory_required')
    fd = os.open(path.with_suffix('.lock'),os.O_RDONLY|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o444)
    tmp = None
    try:
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid()
             and not st.st_mode & 0o022,'owner_command_lock_required')
        os.fchmod(fd,0o444)  # explicit despite parent umask0077
        fcntl.flock(fd,fcntl.LOCK_EX)
        try:
            old = read_protected(path,owner=os.getuid())
        except FileNotFoundError:
            old = None
        if old is not None:
            validate_command(old,config,utc(now or datetime.now(timezone.utc)))
            if enabled and old['enabled'] is True:
                value = old  # idempotent enable cannot reset the frozen first slot
        tmp = parent/('.'+path.name+'.'+uuid.uuid4().hex)
        tf = os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o444)
        try:
            os.fchmod(tf,0o444)
            raw = (encoded(value)+'\n').encode()
            with os.fdopen(tf,'wb',closefd=False) as f:
                f.write(raw);f.flush();os.fsync(tf)
        finally: os.close(tf)
        os.replace(tmp,path); tmp = None
        dfd = os.open(parent,os.O_RDONLY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
        need(read_protected(path,owner=os.getuid()) == value,'command_readback_mismatch')
    finally:
        if tmp is not None: tmp.unlink(missing_ok=True)
        os.close(fd)
    return {**value,'order_sent':False,'native_activation':'NOT_PROVEN_BY_COMMAND',
            'existing_position_management':'CONTINUE','deployment_eligible':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=('config-dryrun','status','enable','disable'))
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--control',type=Path)
    p.add_argument('--owner-confirm',action='store_true')
    a=p.parse_args()
    try:
        cfg=read_protected(a.config,owner=os.getuid());validate_config(cfg)
        if a.action=='config-dryrun':
            out={'config_sha256':hashlib.sha256(encoded(cfg).encode()).hexdigest(),'mode':cfg['mode'],
                 'default_enabled':False,'window':cfg['window'],'live_executed':False,
                 'native_activation':'NOT_PROVEN','deployment_eligible':False}
        elif a.action=='status':
            need(a.control is not None,'absolute_control_path_required')
            try: out=validate_command(read_protected(a.control,owner=os.getuid()),cfg,datetime.now(timezone.utc))
            except FileNotFoundError: out={'enabled':False,'reason':'NO_COMMAND_DEFAULT_OFF'}
            out={**out,'order_sent':False,'engine_state':'NOT_OBSERVED_BY_COMMAND'}
        else:
            need(a.control is not None,'absolute_control_path_required')
            out=publish(cfg,a.control,enabled=a.action=='enable',owner_confirm=a.owner_confirm)
        print(json.dumps(out,sort_keys=True))
    except Exception as e:
        print(json.dumps({'status':'BLOCKED','reason':str(e) if isinstance(e,Blocked) else type(e).__name__,
                          'order_sent':False,'live_executed':False}));raise SystemExit(1)


if __name__=='__main__':main()
