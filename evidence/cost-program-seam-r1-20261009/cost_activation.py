"""Finite fixed-path pointer CAS adapter; no CLI, signing or dispatch.

Main's original deployment authority and drained/protected writer qualification
must precede calling activate/rollback. A technical signature alone is not a
resource grant. Advisory locks are not an OS writer fence. Exchange preserves
unexpected displaced bytes, and every ambiguous boundary remains UNKNOWN.
"""
import ctypes
from contextlib import contextmanager
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile

ROOT=Path('/opt/quant-fabric')
DEST=ROOT/'04_reports/freqtrade-upgrade-capacity-20261007/cost-consumer-entry-r2'
PLAN_SHA='69d65b6895c684951ec108d9fc7a1d22c57f606009be30f8d1226aa9b786d57f'
ENTRY_SHA='a0dce500769c1de7c137a6b41a89b492332ec72d7185c93cac15f2cd342e0d6c'
POINTER='09_configs/research_programs_v1.json'
KEYS={'consumer_source_namespace','consumer_cost_entry'}
MAX_FILE=1048576


def need(ok,why):
    if not ok:raise ValueError('cost_activation:'+why)


def sha(raw):return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()


def decode(raw):
    def pairs(items):
        out={}
        for k,v in items:
            need(k not in out,'duplicate_json_key');out[k]=v
        return out
    def invalid(_):raise ValueError('cost_activation:nonfinite')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)


def identity(s):
    return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_uid,s.st_gid]


def read(path):
    path=Path(path);need(path.is_absolute() and path.resolve(strict=True)==path,'physical_path')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        before=os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size<=MAX_FILE
            and not before.st_mode&0o022,'protected_plain_file')
        with os.fdopen(fd,'rb',closefd=False) as stream:raw=stream.read(MAX_FILE+1)
        need(len(raw)<=MAX_FILE and identity(before)==identity(os.fstat(fd))==identity(path.stat()),'read_changed')
        return raw,identity(before)
    finally:os.close(fd)


def sync(parent):
    fd=os.open(parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)


def durable(path,raw,metadata=None):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        if metadata is not None:
            os.fchown(fd,metadata[6],metadata[7]);os.fchmod(fd,stat.S_IMODE(metadata[5]))
        with os.fdopen(fd,'wb',closefd=False) as stream:stream.write(raw);stream.flush();os.fsync(fd)
    finally:os.close(fd)
    sync(path.parent)


def parent_state(path):
    need(path.is_absolute() and path.resolve(strict=True)==path,'parent_physical')
    s=path.stat();need(stat.S_ISDIR(s.st_mode) and not s.st_mode&0o022,'parent_protected')
    return [s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid]


@contextmanager
def locked():
    # Reuse the observed admission and namespace custody locks; no new scheduler.
    paths=[ROOT/'14_ledgers/.research_program_admission.lock',DEST.parent/'.cost-source-namespace-r3.lock']
    fds=[];parents={p.parent:parent_state(p.parent) for p in paths}
    try:
        for path in paths:
            fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fds.append(fd)
            s=os.fstat(fd)
            need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==os.geteuid()
                 and not s.st_mode&0o077,'lock_identity')
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for parent,expected in parents.items():need(parent_state(parent)==expected,'lock_parent_changed')
        yield
    finally:
        for fd in reversed(fds):os.close(fd)


def exchange(a,b):
    fn=getattr(ctypes.CDLL(None,use_errno=True),'renameat2',None)
    need(fn is not None,'linux_exchange_unavailable')
    fn.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint];fn.restype=ctypes.c_int
    if fn(-100,os.fsencode(a),-100,os.fsencode(b),2):
        code=ctypes.get_errno();raise OSError(code,os.strerror(code))


def same_displaced(state,before):
    # renameat2 changes inode ctime. Compare every other byte/state identity,
    # including original dev/ino/mtime/owner/mode; do not silently accept a re-read.
    return all(state[i]==before[i] for i in (0,1,2,3,5,6,7)) and state[4]>=before[4]


def plan():
    raw,_=read(DEST/'activation_plan.json');need(sha(raw)==PLAN_SHA,'plan_pin')
    value=decode(raw)
    need(set(value)=={'schema','pointer_before_sha256','entry_contract','active_root','source_namespace',
        'changed_keys','deployment_authority','automatic_retry','recovery'}
        and value['schema']=='qf_cost_activation_plan_v1' and set(value['changed_keys'])==KEYS
        and value['automatic_retry'] is False,'plan_shape')
    for row in value['active_root']:
        body,_=read(ROOT/row['path']);need(sha(body)==row['sha256'] and len(body)==row['bytes'],'current_root_changed')
    return value


def load_entry():
    path=DEST/'cost_entry.py';raw,_=read(path);need(sha(raw)==ENTRY_SHA,'entry_pin')
    spec=importlib.util.spec_from_file_location('fixed_cost_activation_preflight',path)
    module=importlib.util.module_from_spec(spec)
    exec(compile(raw,str(path),'exec',dont_inherit=True),module.__dict__)
    return module


def mark_unknown(journal,error,attempted):
    try:durable(journal/'UNKNOWN.json',encode({'state':'UNKNOWN' if attempted else 'HELD',
        'exception_type':type(error).__name__,'publication_attempted':attempted,'automatic_retry':False}))
    except BaseException:pass  # Never destroy original target, displaced bytes or partial records.


def activate(wrapper_ref):
    """Call once, only after Main's real applicable deployment resource/fence.

    wrapper_ref is a selector, not authority: the pinned entry consumes both real
    signed scopes, current Root, original canonical acceptance and registry event.
    Missing or old history-only signature fails before publication.
    """
    definition=plan()
    with locked():
        before,state=read(ROOT/POINTER)
        need(sha(before)==definition['pointer_before_sha256'],'pointer_cas')
        proof=load_entry().preflight(wrapper_ref)
        need(proof['entry_contract']==definition['entry_contract'] and
            proof['pointer_before_sha256']==sha(before),'signed_preflight_binding')
        need(read(ROOT/POINTER)==(before,state),'validated_before_drift')
        current=decode(before);supply=current.get('development_supply')
        need(type(supply) is dict and 'consumer_cost_entry' not in supply,'cost_already_selected')
        journal=Path(tempfile.mkdtemp(prefix='.cost-entry-activation-',dir=DEST.parent))
        after=decode(before)
        after['development_supply']['consumer_source_namespace']=wrapper_ref
        after['development_supply']['consumer_cost_entry']={'contract':definition['entry_contract'],
            'activation_journal':str(journal.relative_to(ROOT))}
        # Exact semantic delta: no policy, program, allocation or old request edits.
        stripped=lambda obj:{k:v for k,v in obj['development_supply'].items() if k not in KEYS}
        need(stripped(after)==stripped(current) and {k:v for k,v in after.items() if k!='development_supply'}==
            {k:v for k,v in current.items() if k!='development_supply'},'pointer_delta')
        desired=encode(after);need(len(desired)<=MAX_FILE,'pointer_bound')
        durable(journal/'before.json',before)
        durable(journal/'INTENT.json',encode({'schema':'qf_cost_activation_intent_v1','root':str(ROOT),
            'pointer':POINTER,'before_sha256':sha(before),'before_state':state,'after_sha256':sha(desired),
            'wrapper':wrapper_ref,'entry_contract':definition['entry_contract'],'automatic_retry':False}))
        attempted=False
        try:
            durable(journal/'next-pointer.json',desired,state)
            need(read(ROOT/POINTER)==(before,state),'validated_before_drift')
            plan()  # Reclose current Root/plan after all fallible preparation.
            attempted=True  # BEFORE native exchange; async exceptions cannot lie about publication.
            exchange(journal/'next-pointer.json',ROOT/POINTER)
            sync((ROOT/POINTER).parent);sync(journal)
            displaced,displaced_state=read(journal/'next-pointer.json')
            need(displaced==before and same_displaced(displaced_state,state),'displaced_before_conflict')
            installed,after_state=read(ROOT/POINTER);need(installed==desired,'installed_pointer_drift')
            receipt={'state':'COMMITTED','journal':str(journal.relative_to(ROOT)),
                'before_sha256':sha(before),'before_state':state,'after_sha256':sha(desired),'after_state':after_state,
                'wrapper':wrapper_ref,'entry_contract':definition['entry_contract'],
                'automatic_retry':False,'economic_allocation':False,'research_dispatch':False}
            durable(journal/'COMMITTED.json',encode(receipt))
            need(read(ROOT/POINTER)==(desired,after_state),'after_receipt_pointer_drift')
            return receipt
        except BaseException as error:
            mark_unknown(journal,error,attempted);raise


def journal_path(name):
    need(type(name) is str and Path(name).name==name and name.startswith('.cost-entry-activation-'), 'journal_name')
    path=DEST.parent/name;parent_state(path);return path


def inspect(name):
    journal=journal_path(name)
    with locked():
        try:
            # Unknown always dominates even if a terminal receipt was written.
            if os.path.lexists(journal/'UNKNOWN.json'):
                value=decode(read(journal/'UNKNOWN.json')[0])
                need(value.get('state') in {'HELD','UNKNOWN'},'unknown_shape')
                return {'state':value['state'],'automatic_retry':False}
            if os.path.lexists(journal/'ROLLBACK_INTENT.json'):
                if not os.path.lexists(journal/'ROLLBACK_COMMITTED.json'):return {'state':'UNKNOWN','automatic_retry':False}
                value=decode(read(journal/'ROLLBACK_COMMITTED.json')[0]);raw,state=read(ROOT/POINTER)
                need(value.get('state')=='ROLLED_BACK' and value['restored_sha256']==sha(raw)
                    and value['restored_state']==state,'rollback_readback')
                return {'state':'ROLLED_BACK','automatic_retry':False}
            if not os.path.lexists(journal/'COMMITTED.json'):return {'state':'UNKNOWN','automatic_retry':False}
            value=decode(read(journal/'COMMITTED.json')[0]);raw,state=read(ROOT/POINTER)
            need(value.get('state')=='COMMITTED' and value['after_sha256']==sha(raw)
                and value['after_state']==state,'committed_readback')
            return {'state':'COMMITTED','automatic_retry':False}
        except (ValueError,KeyError,TypeError,FileNotFoundError):return {'state':'HELD','automatic_retry':False}


def rollback(name):
    """Explicit Main recovery only; no delete, automatic repair or blind retry."""
    definition=plan();journal=journal_path(name)
    with locked():
        need(not os.path.lexists(journal/'UNKNOWN.json') and not os.path.lexists(journal/'ROLLBACK_INTENT.json'),
            'uncertain_no_rollback')
        receipt=decode(read(journal/'COMMITTED.json')[0]);current,state=read(ROOT/POINTER)
        need(receipt['state']=='COMMITTED' and sha(current)==receipt['after_sha256']
            and state==receipt['after_state'],'rollback_current_cas')
        before,_=read(journal/'before.json')
        need(sha(before)==receipt['before_sha256']==definition['pointer_before_sha256'],'rollback_original')
        durable(journal/'ROLLBACK_INTENT.json',encode({'after_sha256':sha(current),'after_state':state,
            'restored_sha256':sha(before),'automatic_retry':False}))
        attempted=False
        try:
            durable(journal/'restore-pointer.json',before,state)
            need(read(ROOT/POINTER)==(current,state),'rollback_current_cas');plan()
            attempted=True;exchange(journal/'restore-pointer.json',ROOT/POINTER)
            sync((ROOT/POINTER).parent);sync(journal)
            displaced,moved=read(journal/'restore-pointer.json')
            need(displaced==current and same_displaced(moved,state),'rollback_displaced_conflict')
            raw,restored=read(ROOT/POINTER);need(raw==before,'rollback_readback')
            result={'state':'ROLLED_BACK','restored_sha256':sha(raw),'restored_state':restored,'automatic_retry':False}
            durable(journal/'ROLLBACK_COMMITTED.json',encode(result))
            need(read(ROOT/POINTER)==(raw,restored),'rollback_final_drift');return result
        except BaseException as error:
            mark_unknown(journal,error,attempted);raise
