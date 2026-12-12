"""Private custody of already-issued leases, never a second authority ledger.

The caller holds the existing claim lock. Canonical state and the normal
identity/risk gates authorize every replay. No lease renewal or new claim is
performed here. Cache contents are secrets and must never enter reports.
"""
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile

MAX_ENTRIES=256

class ReplyUnavailable(RuntimeError):
    pass

def _directory(root):
    root=Path(root)
    root.mkdir(mode=0o700,parents=False,exist_ok=True)
    s=root.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.geteuid() or stat.S_IMODE(s.st_mode)!=0o700:
        raise ReplyUnavailable('claim_reply_directory_not_private')
    return root

def _key(task):
    raw=json.dumps([task['task_id'],task['claim_id'],task['claimed_by'],task['worker_generation']],separators=(',',':')).encode()
    return hashlib.sha256(raw).hexdigest()+'.json'

def _payload_digest(task):
    value={k:task.get(k) for k in ('task_id','task_type','params','target_node','created_at')}
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def retain(root,task,token):
    root=_directory(root)
    if not isinstance(token,str) or len(token)!=64 or hashlib.sha256(token.encode()).hexdigest()!=task['lease_token_sha256']:
        raise ReplyUnavailable('claim_reply_token_binding')
    # Bound growth without evicting an arbitrary active lease. Caller prunes
    # terminal/orphan entries against canonical state under the same lock.
    if sum(1 for _ in root.iterdir())>=MAX_ENTRIES:
        raise ReplyUnavailable('claim_reply_capacity')
    path=root/_key(task)
    value={k:task[k] for k in ('task_id','claim_id','claimed_by','worker_generation','lease_token_sha256')}
    value['lease_token']=token
    value['task_payload_sha256']=_payload_digest(task)
    raw=json.dumps(value,sort_keys=True).encode()
    fd,tmp=tempfile.mkstemp(prefix='.pending-',dir=root)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),0o600);f.write(raw);f.flush();os.fsync(f.fileno())
        if path.exists():raise ReplyUnavailable('claim_reply_collision')
        os.replace(tmp,path)
        dfd=os.open(root,os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def recover(root,task):
    root=_directory(root);path=root/_key(task)
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as f:
            s=os.fstat(f.fileno())
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_size>4096:
                raise ReplyUnavailable('claim_reply_file_not_private')
            obj=json.loads(f.read(4097))
        for k in ('task_id','claim_id','claimed_by','worker_generation','lease_token_sha256'):
            if obj.get(k)!=task[k]:raise ReplyUnavailable('claim_reply_identity_mismatch')
        if obj.get('task_payload_sha256')!=_payload_digest(task):
            raise ReplyUnavailable('claim_reply_contract_changed')
        token=obj.get('lease_token')
        if not isinstance(token,str) or hashlib.sha256(token.encode()).hexdigest()!=task['lease_token_sha256']:
            raise ReplyUnavailable('claim_reply_token_mismatch')
        return token
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise ReplyUnavailable('claim_reply_missing_or_invalid') from None

def prune(root,states):
    root=_directory(root)
    active={_key(t) for t in states.values() if t.get('status') in ('claimed','running')
            and all(t.get(k) for k in ('claim_id','claimed_by','worker_generation'))}
    for count,p in enumerate(root.iterdir()):
        if count>=MAX_ENTRIES:break
        if p.name in active:continue
        s=p.lstat()
        if stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and (
            p.name.startswith('.pending-') or (len(p.name)==69 and p.name.endswith('.json'))):
            p.unlink()
