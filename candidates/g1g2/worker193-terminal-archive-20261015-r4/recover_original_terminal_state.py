"""One original terminal-state archive. Default is qualification-only.

Main-only execution after INDEPENDENT review. No restart, Hub call, state edit,
copy-delete, result POST, ticket/nonce, task replacement or ledger operation.
"""
import argparse
import ast
from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes as wt
import hashlib
import json
import ntpath
import os
from pathlib import Path
import stat
import time

WORK = r'C:\quant-fabric\workers\local-01\work'
STATE = WORK+r'\active_task_state.json'
LOCK = WORK+r'\local-01.worker.instance.lock'
CONFIG = r'C:\quant-fabric\workers\local-01\worker_config.local-01.json'
SIZE = 2215419
SHA = '2d172490b18deb08f71e68e41770b1e8abcd3e8a4765980366b7f44c13fc6a0b'
ARCHIVE = WORK+r'\active_task_state.archived.'+SHA+'.json'
PRESERVED = r'D:\quant-fabric\_handoff\freqtrade-adoption-20261010\active_task_state.preserved-20261015T0211Z.json'
TASK = 'observer-organ-v7_asset_data_covera-btc_usdt_usd-20261015-000537'
CLAIM = '8980f0b2441d4bccae21e296a6f5ae18'
GEN = '0c53a2e5330e4c018a336333e0361ae5'
RESULT = 'result:b23d3f3f8bc36081134487a3418aa8e4ab6cfb6b9504035b1e6f9f51c80e159f'
RETAINED = 'original_finite_positive_D_initialization_reservation_v1'
KEYS = frozenset(('schema_version','node_id','runtime_instance_id','task','task_id',
                  'task_type','phase','updated_at','result_status','result_record'))
CANONICAL_NAME = 'CANONICAL_7981_7984_7986_7988_TERMINAL_PROOF.json'
CANONICAL_SHA = '766aed9028db439121f58fe406f0a1a8a2f8ef735e24d6aadcf2ce11ef438397'
V2_NAME = 'receipt-worker-crashloop-counterexample-v2-20261015T0214Z.json'
V2_SHA = '171ecbcb571e8d681e3fccc01c8464866ef5181361607552cb0d49d991873eb5'
RELEASE_NAME = 'CANONICAL_ORIGINAL_ASSET_RELEASE_AND_DETAILS_HASH.json'
RELEASE_SHA = '2295cea2e2b505fd67441dfa60c1c2cd236f961354f707e9b5e03a365ef59488'
DETAILS_SHA = '38a5464fb4b3c3a8d17e5bccfc9ceaf49486ec652f3739e2d1b3423abd1bce81'
WORKER_SHA = '3e27502d734eb8daf7d9b11e1ab67f4812b304cd825c95fb0f2938a318a6e03f'
OUTBOX_MAX_ENTRIES = 4096
OUTBOX_MAX_BYTES = 32*1024*1024
OUTBOX_MAX_SECONDS = 10


class Hold(Exception):
    pass


def need(ok,code):
    if not ok: raise Hold(code)


def sha(raw): return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('utf-8')


def decode(raw):
    def unique(pairs):
        value = {}
        for key,item in pairs:
            need(key not in value,'DUPLICATE_JSON_KEY')
            value[key] = item
        return value
    def invalid(value): raise Hold('NONFINITE_JSON')
    try: return json.loads(raw,object_pairs_hook=unique,parse_constant=invalid)
    except (ValueError,UnicodeError,RecursionError): raise Hold('INVALID_JSON') from None


def qualify_state(raw):
    need(len(raw)==SIZE and sha(raw)==SHA,'ORIGINAL_STATE_PREIMAGE_MISMATCH')
    state = decode(raw)
    need(type(state) is dict and set(state)==KEYS,'EXACT_TEN_KEYS_REQUIRED_NO_RETAINED_OR_UNKNOWN')
    need(RETAINED not in state,'D_RESERVATION_RETAINED')
    need(state['phase']=='COMMITTING' and state['result_status']=='success','ORIGINAL_PHASE_OR_RESULT_CHANGED')
    need(state['task_id']==TASK and state['node_id']=='local-01' and state['runtime_instance_id']==GEN,'TOP_IDENTITY_CHANGED')
    task = state['task']
    need(type(task) is dict and (task.get('task_id'),task.get('claim_id'),task.get('worker_generation'))==(TASK,CLAIM,GEN),'CLAIM_GENERATION_CHANGED')
    need(type(state['result_record']) is dict and state['result_record'].get('status')=='success','LOCAL_RESULT_CHANGED')
    return state


def qualify_canonical(raw):
    need(sha(raw)==CANONICAL_SHA,'PINNED_CANONICAL_PROOF_REQUIRED')
    envelope = decode(raw)
    need(envelope.get('rc')==0,'CANONICAL_READ_FAILED')
    body = decode(envelope['stdout'])
    need(body.get('read_only') is True,'ORIGINAL_READ_ONLY_PROOF_REQUIRED')
    rows = body['exact_commits']
    results = [r for r in rows if r['seq']==7986 and r['projection'].get('event')=='task_result']
    need(len(results)==1,'RESULT_PROJECTION_REQUIRED')
    result = results[0]
    need(result['commit_sha256']=='14de08401a2bae1aea5d251046c3f78f625f304434e5ad163342493b9a4d6472','RESULT_COMMIT_CHANGED')
    need((result['projection'].get('task_id'),result['projection'].get('result_id'),
          result['projection'].get('status'),result['projection'].get('producer_attestation_status'))==(TASK,RESULT,'success','VERIFIED'),'RESULT_NOT_ORIGINAL_SUCCESS')
    for seq,commit in ((7986,result['commit_sha256']),(7988,'7eba87611dabd8ade59c80cd95238cd046eec79009b957f3f3ccbd5cb449000b')):
        selected = [r for r in rows if r['seq']==seq and r['projection'].get('event')=='task_lifecycle']
        need(len(selected)==1 and selected[0]['commit_sha256']==commit,'TERMINAL_COMMIT_CHANGED')
        p = selected[0]['projection']
        need((p.get('task_id'),p.get('claim_id'),p.get('worker_generation'),p.get('result_id'),p.get('status'),
              p.get('result_status'),p.get('producer_attestation_status'),p.get('result_fence_status'))==
             (TASK,CLAIM,GEN,RESULT,'completed','success','VERIFIED','lease_fence_match'),'CANONICAL_FENCE_NOT_CLOSED')
    pending = [r for r in rows if r['seq']==7981]
    need(len(pending)==1 and pending[0]['projection'].get('status')=='pending','ORIGINAL_7981_PIN_CHANGED')
    # payload_sha256 is pre-_v8 contract hash, NOT actual projection byte hash.


def qualify_release(raw):
    need(sha(raw)==RELEASE_SHA,'PINNED_RELEASE_DETAILS_PROOF_REQUIRED')
    envelope=decode(raw);need(envelope.get('rc')==0,'RELEASE_PROOF_READ_FAILED')
    rows=decode(envelope['stdout'])['rows']
    need(len(rows)==3,'EXACT_RELEASE_ROWS_REQUIRED')
    for row in rows:
        p=row['projection']
        need(p.get('task_id')==TASK and p.get('result_id')==RESULT,'RELEASE_RESULT_IDENTITY')
        need(p.get('details_hash',p.get('result_details_hash'))==DETAILS_SHA,'CANONICAL_DETAILS_HASH_CHANGED')
    p=next(row['projection'] for row in rows if row['seq']==7988)
    need((p.get('claim_id'),p.get('worker_generation'),p.get('current_task_cleanup_owner'),
          p.get('current_task_release_status'),p.get('current_task_release_id'),p.get('previous_status'),p.get('has_evidence'))==
         (CLAIM,GEN,'results_first_recovery_guard','current_task_released_result_evidence_truth','362ff121ffc3','completed',True),
         'ORIGINAL_RELEASE_NOT_CLOSED')


def details_match(state,worker_raw):
    need(sha(worker_raw)==WORKER_SHA,'FROZEN_193_AUTONOMY_SOURCE_REQUIRED')
    tree=ast.parse(worker_raw)
    klass=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker')
    names={'_five_dimension_score','_autonomy_fields','_ensure_autonomy_result_fields'}
    nodes=[n for n in klass.body if isinstance(n,ast.FunctionDef) and n.name in names]
    need({n.name for n in nodes}==names,'ORIGINAL_AUTONOMY_BODIES_REQUIRED')
    ns={};exec(compile(ast.Module(body=nodes,type_ignores=[]),'<pinned193-pure-result-fields>','exec'),ns)
    obj=type('PinnedOriginalAutonomy',(object,),{n:ns[n] for n in names})()
    record=state['result_record'];details=record.get('details') or {}
    details=obj._ensure_autonomy_result_fields(TASK,record.get('status','failed'),record.get('summary',''),details)
    actual=sha(json.dumps(details or {},ensure_ascii=False,sort_keys=True).encode('utf-8'))
    need(actual==DETAILS_SHA,'ORIGINAL_RESULT_DETAILS_HASH_MISMATCH')
    need('result:'+sha(('local-01|'+TASK+'|success|'+actual).encode())==RESULT,'ORIGINAL_RESULT_ID_HASH_MISMATCH')


class Native:
    def __init__(self):
        need(os.name=='nt','NATIVE_WINDOWS_REQUIRED')
        self.k = ctypes.WinDLL('kernel32',use_last_error=True)
        def api(name,result,args):
            fn = getattr(self.k,name); fn.restype=result; fn.argtypes=args; return fn
        self.create = api('CreateFileW',wt.HANDLE,[wt.LPCWSTR,wt.DWORD,wt.DWORD,wt.LPVOID,wt.DWORD,wt.DWORD,wt.HANDLE])
        self.close = api('CloseHandle',wt.BOOL,[wt.HANDLE])
        self.info = api('GetFileInformationByHandleEx',wt.BOOL,[wt.HANDLE,ctypes.c_int,wt.LPVOID,wt.DWORD])
        self.setinfo = api('SetFileInformationByHandle',wt.BOOL,[wt.HANDLE,ctypes.c_int,wt.LPVOID,wt.DWORD])
        self.readfile = api('ReadFile',wt.BOOL,[wt.HANDLE,wt.LPVOID,wt.DWORD,ctypes.POINTER(wt.DWORD),wt.LPVOID])
        self.seek = api('SetFilePointerEx',wt.BOOL,[wt.HANDLE,ctypes.c_int64,ctypes.POINTER(ctypes.c_int64),wt.DWORD])
        self.final = api('GetFinalPathNameByHandleW',wt.DWORD,[wt.HANDLE,wt.LPWSTR,wt.DWORD,wt.DWORD])
        self.flush = api('FlushFileBuffers',wt.BOOL,[wt.HANDLE])

    @contextmanager
    def handle(self,path,mutation=False,directory=False):
        access = (0x80 if directory else 0x80000000) | (0x40000000|0x10000 if mutation else 0)
        flags = 0x00200000 | (0x02000000 if directory else 0)
        h = self.create(path,access,3 if directory else 1,None,3,flags,None)
        need(h!=ctypes.c_void_p(-1).value,'NATIVE_EXCLUSIVE_FILE_OPEN_'+str(ctypes.get_last_error()))
        try: yield h
        finally: need(self.close(h),'HANDLE_CLOSE_UNKNOWN')

    def facts(self,h,directory=False):
        class Id(ctypes.Structure):
            _fields_=[('volume',ctypes.c_uint64),('file_id',ctypes.c_ubyte*16)]
        class Standard(ctypes.Structure):
            _fields_=[('allocation',ctypes.c_int64),('size',ctypes.c_int64),('links',wt.DWORD),('deleted',ctypes.c_ubyte),('directory',ctypes.c_ubyte)]
        class Basic(ctypes.Structure):
            _fields_=[('created',ctypes.c_int64),('accessed',ctypes.c_int64),('written',ctypes.c_int64),('changed',ctypes.c_int64),('attributes',wt.DWORD)]
        fid,std,basic=Id(),Standard(),Basic()
        for number,value in ((18,fid),(1,std),(0,basic)):
            need(self.info(h,number,ctypes.byref(value),ctypes.sizeof(value)),'NATIVE_FILE_INFO_UNPROVEN')
        need(not basic.attributes&0x400 and not std.deleted and bool(std.directory)==directory,'REPARSE_TYPE_OR_DELETE_PENDING')
        need(directory or std.links==1,'HARDLINK_REJECTED')
        return dict(volume=fid.volume,file_id=bytes(fid.file_id).hex(),size=std.size,created=basic.created,
                    written=basic.written,changed=basic.changed)

    def final_path(self,h):
        buffer=ctypes.create_unicode_buffer(32768)
        n=self.final(h,buffer,len(buffer),0)
        need(0<n<len(buffer),'FINAL_PATH_UNPROVEN')
        value=buffer.value
        return value[4:] if value.startswith('\\\\?\\') else value

    def bytes(self,h,size):
        need(self.seek(h,0,None,0),'NATIVE_SEEK')
        raw=bytearray(); deadline=time.monotonic()+5
        while len(raw)<=size:
            need(time.monotonic()<deadline,'NATIVE_READ_DEADLINE')
            length=min(65536,size+1-len(raw)); buffer=ctypes.create_string_buffer(length); got=wt.DWORD()
            need(self.readfile(h,buffer,length,ctypes.byref(got),None),'NATIVE_READ')
            if got.value==0: break
            raw.extend(buffer.raw[:got.value])
        need(len(raw)==size,'NATIVE_EXACT_LENGTH')
        return bytes(raw)

    def rename_no_replace(self,h):
        class Rename(ctypes.Structure):
            _fields_=[('replace',wt.BOOL),('root',wt.HANDLE),('length',wt.DWORD),('name',ctypes.c_wchar*1)]
        name=ARCHIVE.encode('utf-16-le'); raw=ctypes.create_string_buffer(Rename.name.offset+len(name)+2)
        value=ctypes.cast(raw,ctypes.POINTER(Rename)).contents
        value.replace=False;value.root=None;value.length=len(name)
        ctypes.memmove(ctypes.addressof(raw)+Rename.name.offset,name,len(name))
        need(self.setinfo(h,3,raw,len(raw)),'NATIVE_RENAME_OUTCOME_UNKNOWN_'+str(ctypes.get_last_error()))


def plain(path):
    for part in [*reversed(Path(path).parents),Path(path)]:
        info=part.lstat()
        need(not stat.S_ISLNK(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400,'REPARSE_PATH')
        need(not stat.S_ISREG(info.st_mode) or info.st_nlink==1,'HARDLINK_PATH')


def pinned_read(path,maximum,expected=None):
    plain(path); before=Path(path).stat()
    need(stat.S_ISREG(before.st_mode) and before.st_size<=maximum,'PROOF_SIZE_TYPE')
    with open(path,'rb') as stream:
        opened=os.fstat(stream.fileno()); raw=stream.read(maximum+1)
    after=Path(path).stat()
    key=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    plain(path)
    need(key(before)==key(opened)==key(after) and len(raw)==before.st_size,'PROOF_CHANGED')
    need(expected is None or sha(raw)==expected,'PROOF_HASH_MISMATCH')
    return raw


def outboxes_empty_for_original(roots):
    count=0;used=0;deadline=time.monotonic()+OUTBOX_MAX_SECONDS
    def tick():
        nonlocal count
        count+=1
        need(count<=OUTBOX_MAX_ENTRIES,'OUTBOX_ENTRY_BOUND')
        need(time.monotonic()<deadline,'OUTBOX_SCAN_DEADLINE')
    def metadata(path,maximum):
        nonlocal used
        need(time.monotonic()<deadline,'OUTBOX_SCAN_DEADLINE')
        raw=pinned_read(path,min(maximum,OUTBOX_MAX_BYTES-used))
        used+=len(raw)
        need(used<=OUTBOX_MAX_BYTES and time.monotonic()<deadline,'OUTBOX_METADATA_BYTE_OR_TIME_BOUND')
        return decode(raw)
    def same_task(value):
        if not isinstance(value,dict):return False
        # Empty/conflicting payloads cannot hide the original top-level task.
        payload=value.get('payload');identity=value.get('identity')
        return (value.get('task_id')==TASK
                or isinstance(payload,dict) and payload.get('task_id')==TASK
                or isinstance(identity,dict) and identity.get('task_id')==TASK)
    for root in roots:
        plain(root); need(Path(root).is_dir(),'ORIGINAL_OUTBOX_ROOT_MISSING')
        for path in Path(root).iterdir():
            tick()
            plain(path)
            if path.is_dir():
                if path.name=='result_conflicts':
                    for child in path.iterdir():
                        tick();plain(child)
                        # The original hold writer persists original.json BEFORE
                        # hold.json; a same-task partial is still an obligation.
                        if child.is_dir():
                            for leaf,maximum in (('hold.json',65536),('original.json',16*1024*1024)):
                                candidate=child/leaf
                                if candidate.exists():
                                    tick()
                                    need(not same_task(metadata(candidate,maximum)),
                                         'SAME_TASK_PARTIAL_OR_CONFLICT_ORIGINAL_RETAINED')
                continue
            need(TASK not in path.name,'SAME_TASK_OUTBOX_FILENAME_RETAINED')
            if path.suffix!='.json':
                continue
            need(not same_task(metadata(path,16*1024*1024)),'ORIGINAL_TASK_OUTBOX_STILL_PENDING')


@contextmanager
def instance_lock():
    import msvcrt
    plain(LOCK)
    with open(LOCK,'r+b',buffering=0) as stream:
        plain(LOCK)
        need(os.fstat(stream.fileno()).st_size>=1,'ORIGINAL_LOCK_BYTE_MISSING')
        stream.seek(0)
        try: msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
        except OSError: raise Hold('ORIGINAL_WORKER_INSTANCE_LOCK_BUSY') from None
        try: yield
        finally:
            stream.seek(0);msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)


def immutable_receipt(path,value):
    raw=encode(value)
    need(len(raw)<=65536,'RECEIPT_BOUND')
    if Path(path).exists():
        need(pinned_read(path,65536)==raw,'RECOVERY_RECEIPT_CONFLICT')
        return
    with open(path,'xb') as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    need(pinned_read(path,65536)==raw,'RECOVERY_RECEIPT_READBACK')


def terminal_archive_outbox_scope(config):
    need('outbox_dir' not in config,'TERMINAL_ARCHIVE_SCOPE_REQUIRES_MISSING_ORIGINAL_OUTBOX_KEY')
    # These are observed candidate roots, never a guessed original cwd/outbox.
    candidates=[ntpath.dirname(WORK)+r'\outbox',WORK+r'\outbox']
    observed=[]
    for root in candidates:
        for leaf in ('results','evidence'):
            path=root+'\\'+leaf
            try:
                Path(path).lstat()
            except FileNotFoundError:
                continue
            outboxes_empty_for_original([path])
            observed.append(path)
    return dict(original_outbox_roots=[],outbox_status='UNLOCATED_UNSETTLED_PRESERVED',
                observed_candidate_roots_checked=observed,terminal_archive_only=True,
                ordinary_release_completed=False,outbox_settlement_authorized=False,
                runtime_admission_authorized=False,restart_authorized=False,
                claim_authorized=False,send_authorized=False)


def execute(native,proof,release_proof,apply=False,terminal_archive_only=False):
    qualify_canonical(proof)
    qualify_release(release_proof)
    with instance_lock(),ExitStack() as parents:
        for path in [*reversed(Path(WORK).parents),Path(WORK)]:
            h=parents.enter_context(native.handle(str(path),directory=True))
            native.facts(h,directory=True)
            need(ntpath.normcase(native.final_path(h))==ntpath.normcase(str(path)),'PARENT_FINAL_PATH_CHANGED')
        need(not Path(ARCHIVE).exists(),'ARCHIVE_ALREADY_EXISTS_NO_OVERWRITE')
        with native.handle(STATE,mutation=True) as h:
            before=native.facts(h)
            need(before['size']==SIZE and ntpath.normcase(native.final_path(h))==ntpath.normcase(STATE),'SOURCE_FINAL_PATH_OR_SIZE')
            raw=native.bytes(h,SIZE);state=qualify_state(raw)
            need(native.facts(h)==before,'SOURCE_CHANGED_DURING_READ')
            pinned_read(PRESERVED,SIZE,SHA)
            config_raw=pinned_read(CONFIG,256*1024)
            config=decode(config_raw)
            need(config.get('node_id')=='local-01' and config.get('current_task','') in ('',TASK),'CONFIG_OTHER_CURRENT_TASK')
            need(type(config.get('work_dir')) is str and ntpath.normcase(ntpath.normpath(config['work_dir']))==ntpath.normcase(WORK),'ORIGINAL_CONFIG_WORK_DIR_REQUIRED_NO_CWD_GUESS')
            pointer_path=WORK+r'\active_worker_release.json'
            pointer_raw=pinned_read(pointer_path,65536)
            pointer=decode(pointer_raw)
            release=pointer.get('release_dir')
            need(type(release) is str and ntpath.isabs(release) and ntpath.normpath(release)==release
                 and ntpath.normcase(release).startswith('c:\\quant-fabric\\')
                 and ntpath.basename(release).lower()=='v1.1.23.193'
                 and pointer.get('source_hash')==WORKER_SHA,'FROZEN_193_RELEASE_POINTER_REQUIRED')
            details_match(state,pinned_read(release+r'\local_worker_client.py',1048576,WORKER_SHA))
            if terminal_archive_only:
                outbox_scope=terminal_archive_outbox_scope(config)
            else:
                outbox=config.get('outbox_dir')
                need(type(outbox) is str and ntpath.isabs(outbox) and ntpath.normpath(outbox)==outbox
                     and not outbox.startswith('\\\\') and ntpath.splitdrive(outbox)[0].upper() in ('C:','D:'),
                     'ORIGINAL_CONFIG_OUTBOX_DIR_REQUIRED_NO_CWD_GUESS')
                roots=[outbox+r'\results',outbox+r'\evidence']
                outboxes_empty_for_original(roots)
                outbox_scope=dict(original_outbox_roots=roots)
            pinned_read(CONFIG,256*1024,sha(config_raw))
            pinned_read(pointer_path,65536,sha(pointer_raw))
            need(native.facts(h)==before and sha(native.bytes(h,SIZE))==SHA,'LAST_SOURCE_CAS')
            receipt=dict(schema='original_terminal_state_archive_v1',task_id=TASK,claim_id=CLAIM,
                         worker_generation=GEN,source_sha256=SHA,size_bytes=SIZE,source_object=before,
                         canonical_proof_sha256=CANONICAL_SHA,release_proof_sha256=RELEASE_SHA,details_sha256=DETAILS_SHA,
                         config_sha256=sha(config_raw),pointer_sha256=sha(pointer_raw),archive=ARCHIVE,**outbox_scope)
            if not apply:
                status='QUALIFIED_EXACT_TERMINAL_ARCHIVE_ONLY_NO_MUTATION' if terminal_archive_only else 'QUALIFIED_NO_MUTATION'
                return dict(status=status,**receipt)
            immutable_receipt(ARCHIVE+'.prepared.json',receipt)
            need(native.flush(h),'SOURCE_FLUSH_UNPROVEN')
            native.rename_no_replace(h)
            need(native.flush(h),'ARCHIVE_FLUSH_OUTCOME_UNKNOWN')
            after=native.facts(h)
            need(all(before[k]==after[k] for k in ('volume','file_id','size','created')),'ARCHIVED_FILE_IDENTITY_UNKNOWN')
            need(ntpath.normcase(native.final_path(h))==ntpath.normcase(ARCHIVE)
                 and sha(native.bytes(h,SIZE))==SHA and not Path(STATE).exists(),'ARCHIVE_READBACK_UNKNOWN')
            immutable_receipt(ARCHIVE+'.committed.json',receipt)
            status='EXACT_TERMINAL_ORIGINAL_ARCHIVE_ONLY_OUTBOX_UNRESOLVED' if terminal_archive_only else 'ARCHIVED_ORIGINAL_MAIN_ONLY_NO_RESTART'
            return dict(status=status,**receipt)


def main():
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--archive-original',action='store_true')
    mode.add_argument('--qualify-terminal-original',action='store_true')
    mode.add_argument('--archive-terminal-original',action='store_true')
    args=parser.parse_args()
    home=Path(__file__).absolute().parent
    rename_attempted=False
    try:
        native=Native()
        proof=pinned_read(home/CANONICAL_NAME,65536,CANONICAL_SHA)
        pinned_read(home/V2_NAME,16384,V2_SHA)
        release_proof=pinned_read(home/RELEASE_NAME,16384,RELEASE_SHA)
        rename_attempted=args.archive_original or args.archive_terminal_original
        terminal_only=args.qualify_terminal_original or args.archive_terminal_original
        print(json.dumps(execute(native,proof,release_proof,rename_attempted,terminal_only),sort_keys=True))
    except Exception as exc:
        code=str(exc) if isinstance(exc,Hold) else type(exc).__name__
        print(json.dumps(dict(status='HOLD',predicate=code,rename_requested=rename_attempted,
                              mutation_outcome='VERIFY_FIXED_SOURCE_AND_ARCHIVE_IF_REQUESTED',restart_performed=False)))
        return 2
    return 0


if __name__=='__main__': raise SystemExit(main())
