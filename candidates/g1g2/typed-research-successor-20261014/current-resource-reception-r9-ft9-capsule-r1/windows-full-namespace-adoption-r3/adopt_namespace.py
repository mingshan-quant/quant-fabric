"""Original WorkerHost pointer adoption, from fixed local source artifacts only.

No Worker/app imports, downloads, task dispatch, D writes or credential changes.
The CLI is Windows-only; pure verifier/transaction tests use explicit adapters.
"""
import argparse
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import time
import unicodedata
import uuid
import zipfile

HERE=Path(__file__).absolute().parent
PACKAGE='36ad1d28224bac49c25d92291c699000384d7a3c010896ae3da8144dd6402119'
RAW='424a493dea94cba3a0426885e702ea00deabaaaa2e816e30ebd62a7036f7ca89'
SEMANTIC='0a09dbe016e8972ba89acffa4824695ea1a77682ba36d8ceef3094c85766f7d8'
SOURCE='0204c4bd7626bb402a1bc8c4441d649187c3db8b360b26604a0043ae679d7f33'
HOST='58ef7f1c993365525c6d5c4e1851e6cb611c80ad4cbd90374b86ed14d78d6d32'
BACKEND_SHA='23e89510468f466e3b35a4c84d349e94457621a541a2d5c62542f85e4a4f28bd'
MAX_ZIP=16*1024**2
MAX_TOTAL=32*1024**2
MAX_META=256*1024


class Refusal(Exception):
    def __init__(self,code):self.code=code;super().__init__(code)


def need(ok,code):
    if not ok:raise Refusal(code)


def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()


def decode(raw):
    def pairs(rows):
        d={}
        for k,v in rows:
            need(k not in d,'JSON_DUPLICATE_KEY');d[k]=v
        return d
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(Refusal('JSON_NONFINITE')))


def plain(path,limit):
    path=Path(path)
    need(path.is_absolute(),'ABSOLUTE_PATH')
    if sys.platform=='win32':need(path.drive.upper()=='C:' and not str(path).startswith('\\\\'),'LOCAL_C_SOURCE_ONLY')
    for item in (path,*path.parents):
        s=item.lstat();need(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'PATH_ALIAS')
    shape=lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    before=path.lstat();need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size<=limit,'FILE_BOUND_OR_LINK')
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
    with os.fdopen(fd,'rb') as stream:
        need(shape(os.fstat(stream.fileno()))==shape(before),'FILE_OPEN_CHANGED')
        raw=stream.read(limit+1)
        need(shape(os.fstat(stream.fileno()))==shape(before),'FILE_READ_CHANGED')
    need(len(raw)==before.st_size and shape(path.lstat())==shape(before),'FILE_PATH_CHANGED')
    return raw


def safe(name):
    need(type(name) is str and 0<len(name)<=200 and unicodedata.normalize('NFC',name)==name,'MEMBER_NAME')
    p=PurePosixPath(name)
    need(p.parts and not p.is_absolute() and str(p)==name and '\\' not in name and ':' not in name,'MEMBER_PATH')
    reserved={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}
    for part in p.parts:
        need(part not in ('.','..') and part.rstrip(' .')==part and part.split('.')[0].upper() not in reserved and
             not any(ord(c)<32 or c in '<>"|?*' for c in part),'WINDOWS_MEMBER_ALIAS')
    return name


def verify(blob,raw,semantic,*,pins=None):
    """Check COMPLETE exact manifest and ZIP before any member is written."""
    pins=pins or {'package':PACKAGE,'raw':RAW,'semantic':SEMANTIC,'source':SOURCE,'members':305}
    need(type(blob) is bytes and 0<len(blob)<=MAX_ZIP and len(raw)<=MAX_META and len(semantic)<=MAX_META,'ARTIFACT_BOUND')
    need(sha(blob)==pins['package'] and sha(raw)==pins['raw'] and sha(semantic)==pins['semantic'],'ARTIFACT_IDENTITY')
    meta=decode(raw)
    need(encoded(meta)==semantic,'SEMANTIC_IDENTITY')
    need(meta['package_hash']==meta['zip_sha256']==pins['package'] and meta['source_hash']==pins['source'] and
         meta['package_size_bytes']==len(blob),'MANIFEST_PACKAGE_IDENTITY')
    rows=meta['files'];need(type(rows) is list and len(rows)==pins['members']<=512,'MEMBER_COUNT')
    expected={};folded=set()
    for row in rows:
        need(type(row) is dict and set(row)=={'path','size_bytes','sha256'},'MEMBER_FIELDS')
        name=safe(row['path']);fold=name.casefold()
        need(fold not in folded,'CASEFOLD_COLLISION');folded.add(fold)
        need(type(row['size_bytes']) is int and 0<=row['size_bytes']<=4*1024**2 and
             type(row['sha256']) is str and re.fullmatch('[0-9a-f]{64}',row['sha256']),'MEMBER_SHAPE')
        need(not re.match(r'(?i)^worker_config\..*(?<!\.example)\.json$',name) and
             name.split('/')[0].casefold() not in ('work','logs','outbox','evidence') and
             name!='worker_release_manifest.json','MUTABLE_OR_CREDENTIAL_MEMBER')
        expected[name]=row
    need(sum(x['size_bytes'] for x in rows)<=MAX_TOTAL,'EXPANDED_BOUND')
    for name in expected:
        need(not any(str(p).casefold() in folded for p in PurePosixPath(name).parents if str(p)!='.'),'FILE_DIRECTORY_COLLISION')
    result={}
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        infos=archive.infolist();need(not archive.comment and len(infos)==len(expected) and
            {i.filename for i in infos}==set(expected),'ZIP_EXACT_INVENTORY')
        for info in infos:
            name=safe(info.filename);row=expected[name]
            need(name not in result and not info.is_dir() and info.create_system==3 and
                 stat.S_ISREG(info.external_attr>>16) and not info.flag_bits&1 and
                 info.compress_type==zipfile.ZIP_DEFLATED and not info.extra and not info.comment,'ZIP_MEMBER_KIND')
            need(info.file_size==row['size_bytes'],'ZIP_MEMBER_SIZE')
            with archive.open(info) as stream:data=stream.read(row['size_bytes']+1)
            need(len(data)==row['size_bytes'] and sha(data)==row['sha256'],'ZIP_MEMBER_BYTES')
            result[name]=data
    need(sha(result['local_worker_client.py'])==pins['source'],'WORKER_SOURCE_IDENTITY')
    return meta,result


def present(path):
    try:Path(path).lstat();return True
    except FileNotFoundError:return False


def mkdir_plain(path):
    path=Path(path)
    if present(path):
        for item in (path,*path.parents):
            info=item.lstat();need(stat.S_ISDIR(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400 and not item.is_symlink(),'DIRECTORY_ALIAS')
        return
    mkdir_plain(path.parent);path.mkdir()


def new(path,raw):
    path=Path(path);mkdir_plain(path.parent)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
    need(plain(path,len(raw))==raw,'NEW_FILE_READBACK')


def compare(path,expected):
    if expected is None:need(not present(path),'CAS_EXPECTED_ABSENT')
    else:need(plain(path,MAX_META)==expected,'CAS_PREIMAGE_CHANGED')


def replace(path,expected,new_raw,nonce):
    """CAS under original Host+Worker locks, never a claim about unlocked CAS."""
    path=Path(path);compare(path,expected)
    scratch=path.with_name(path.name+'.fullns-'+nonce)
    if new_raw is None:
        # Only an own pointer may be removed, restoring an originally absent one.
        path.unlink();need(not present(path),'CAS_ABSENCE_UNCONFIRMED');return
    new(scratch,new_raw);compare(path,expected);os.replace(scratch,path)
    need(plain(path,MAX_META)==new_raw,'CAS_READBACK')


def stage(work,meta,members,raw,nonce):
    release=work/'worker_releases'/('V1.1.23.195-fullns-'+nonce)
    need(not present(release),'STAGE_COLLISION')
    mkdir_plain(release)
    for name,data in sorted(members.items()):new(release/Path(name),data)
    new(release/'worker_release_manifest.json',raw)
    actual={str(p.relative_to(release)).replace('\\','/') for p in release.rglob('*') if p.is_file()}
    need(actual==set(members)|{'worker_release_manifest.json'},'STAGED_NAMESPACE')
    for name,data in members.items():need(plain(release/name,len(data))==data,'STAGED_MEMBER_IDENTITY')
    return release


def validate_binding(v):
    need(type(v) is dict and set(v)=={'schema','transaction','config_sha256','old_pointer_sha256','task_xml_sha256','previous_generation','maintenance_authority_ref_sha256','stop_policy'},'BINDING_FIELDS')
    need(v['schema']=='original_WorkerHost_full_namespace_adoption_binding_r1' and
         re.fullmatch('[0-9a-f]{32}',v['transaction']) and re.fullmatch('[0-9a-f]{32}',v['previous_generation']),'BINDING_IDENTITY')
    for key in ('config_sha256','task_xml_sha256','maintenance_authority_ref_sha256'):
        need(type(v[key]) is str and re.fullmatch('[0-9a-f]{64}',v[key]),'BINDING_HASH')
    need(v['old_pointer_sha256'] is None or re.fullmatch('[0-9a-f]{64}',v['old_pointer_sha256']),'BINDING_POINTER')
    need(v['stop_policy'] in ('host_exit_only','exact_owned_task_stop_preserve_UNKNOWN'),'STOP_POLICY')
    return v


class Transaction:
    """Fixed source transaction; adapters own actual OS/Task/native boundaries."""
    def __init__(self,base,binding,backend):
        self.base=Path(base);self.work=self.base/'work';self.v=validate_binding(binding);self.b=backend
        self.n=binding['transaction'];self.control=self.work/'worker_updates'/('fullns-'+self.n)
        self.pointer=self.work/'active_worker_release.json';self.marker=self.work/'worker_host_stop_requested.json'
        self.config=self.base/'worker_config.local-01.json';self.changed=False;self.started=False
        self.marker_raw=encoded({'schema':'original_worker_host_stop_marker_fullns_r1','transaction':self.n})
        self.journal=self.control/'journal.jsonl';self.lines=0

    def log(self,phase,**fields):
        self.lines+=1;need(self.lines<=64,'JOURNAL_BOUND')
        raw=encoded(dict(schema='full_namespace_maintenance_phase_r1',phase=phase,transaction=self.n,**fields))+b'\n'
        need(len(raw)<=4096,'JOURNAL_RECORD_BOUND')
        with self.journal.open('ab') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())

    def safe_log(self,phase,**fields):
        try:self.log(phase,**fields);return True
        except Exception:return False

    def stop(self):
        self.b.disable()
        if not present(self.marker):new(self.marker,self.marker_raw)
        need(plain(self.marker,4096)==self.marker_raw,'STOP_MARKER_CHANGED')
        try:self.b.wait_quiescent(10)
        except Refusal as error:
            if error.code!='QUIESCENCE_TIMEOUT_NO_FORCE_KILL' or self.v['stop_policy']!='exact_owned_task_stop_preserve_UNKNOWN':raise
            self.safe_log('EXACT_TASK_STOP_INTENT',inflight_effects_remain_UNKNOWN=True)
            self.b.stop_exact_task()
            # Task stop is NOT proof that its Worker or orphan children exited.
            self.b.wait_quiescent(90)

    def remove_marker(self):
        need(plain(self.marker,4096)==self.marker_raw,'STOP_MARKER_CHANGED');self.marker.unlink()

    def run(self,meta,members,raw):
        with self.b.maintenance_lock():
            self.b.preflight(self.v)
            need(not present(self.control) and not present(self.marker),'EXISTING_TRANSACTION_OR_STOP')
            mkdir_plain(self.control);new(self.control/'binding.json',encoded(self.v))
            new(self.control/'supervisor_identity.json',encoded({'task_fingerprint':self.b.fingerprint}))
            new(self.journal,b'');self.log('PREPARED',package_sha256=meta['package_hash'])
            old=plain(self.pointer,MAX_META) if present(self.pointer) else None
            need((sha(old) if old is not None else None)==self.v['old_pointer_sha256'],'POINTER_BINDING')
            if old is not None:new(self.control/'old_pointer.bin',old)
            new(self.control/'old_pointer_state.json',encoded({'present':old is not None,'sha256':None if old is None else sha(old)}))
            release=stage(self.work,meta,members,raw,self.n)
            pointer=encoded({'schema_version':'worker_active_release_pointer_v1','status':'RECOVERY_ACTIVATING',
                'release_dir':str(release),'worker_version':meta['worker_version'],'package_hash':meta['package_hash'],
                'source_hash':meta['source_hash'],'manifest_identity_hash':sha(encoded(meta)),
                'activation_nonce':self.n,'maintenance_transaction':self.n})
            new(self.control/'new_pointer.bin',pointer)
            self.log('STAGED',members=len(members),nested_members=sum('/' in p for p in members))
            try:
                self.stop();self.log('QUIESCENT')
                with self.b.original_locks():
                    self.b.assert_quiescent();compare(self.pointer,old)
                    need(sha(plain(self.config,1024**2))==self.v['config_sha256'],'CONFIG_CHANGED_BEFORE_CAS')
                    replace(self.pointer,old,pointer,self.n);self.changed=True;self.log('POINTER_CAS')
                    self.remove_marker()
                # Original Host uses CreatedNew, so EVERY guard mutex handle is
                # disposed BEFORE starting it, not merely released/unowned.
                self.log('START_INTENT',candidate_may_have_run=True);self.started=True
                self.b.enable_start();observation=self.b.observe(self.n,meta,self.v['previous_generation'])
                self.log('LOCAL_ACTIVATION_OBSERVED',**observation)
                return {'schema':'full_namespace_adoption_result_r1','status':'LOCAL_ACTIVATION_OBSERVED_NOT_HUB_ACCEPTED',
                    'transaction':self.n,'package_sha256':meta['package_hash'],'members':len(members),
                    'observation':observation,'resource_or_grant':False,'economic_acceptance':False,
                    'claim_outbox_or_unknown_rewritten':False}
            except Exception as error:
                code=error.code if isinstance(error,Refusal) else 'ORIGINAL_OS_BOUNDARY_UNPROVEN'
                diagnostic_saved=self.safe_log('FIRST_FAILURE',predicate=code,candidate_may_have_run=self.started)
                rollback=self.rollback(old,pointer)
                return {'schema':'full_namespace_adoption_result_r1','status':'HELD','transaction':self.n,
                    'first_failure_preserved':True,'predicate':code,'rollback':rollback,
                    'candidate_may_have_run':self.started,'diagnostic_persistence_confirmed':diagnostic_saved,
                    'containment_predicate':self.containment_predicate,'rollback_restart_requested':False,
                    'raw_error_exported':False,'refund':False,'automatic_retry':False}

    def rollback(self,old,pointer,*,recovery_fingerprint=None):
        """Contain only: restoring code never qualifies its current-state reader.

        No restart capability exists in this revision. A later source-qualified
        state-compatible namespace needs its own accepted restart transaction;
        same-binding recover here can only re-establish bounded containment.
        """
        self.containment_predicate='STATE_COMPATIBLE_RESTART_UNPROVEN'
        try:
            self.stop()
            with self.b.original_locks():
                self.b.assert_quiescent()
                if recovery_fingerprint is not None:
                    self.b.recovery_preflight(self.v,recovery_fingerprint)
                current=plain(self.pointer,MAX_META) if present(self.pointer) else None
                need(current in (pointer,old),'ROLLBACK_POINTER_CONFLICT')
                try:config_raw=plain(self.config,1024**2)
                except OSError:raise Refusal('RECOVERY_CONFIG_READ_UNPROVEN') from None
                need(sha(config_raw)==self.v['config_sha256'],'RECOVERY_CONFIG_BINDING_CHANGED')
                if current==pointer:replace(self.pointer,pointer,old,self.n+'r')
                self.safe_log('OLD_CODE_POINTER_RESTORED',effects_reverted=False)
                need(plain(self.marker,4096)==self.marker_raw,'STOP_MARKER_CHANGED')
            self.safe_log('CONTAINED_RESTART_HELD',predicate=self.containment_predicate,
                          effects_reverted=False,restart_requested=False)
            return 'HELD_STATE_COMPATIBLE_RESTART_UNPROVEN'
        except Exception as error:
            # Original payloads, pointer preimages, staged code and stop/disabled
            # state remain for explicit same-transaction guarded recovery.
            self.containment_predicate=error.code if isinstance(error,Refusal) else 'RECOVERY_OS_BOUNDARY_UNPROVEN'
            self.safe_log('ROLLBACK_HELD',predicate=self.containment_predicate,effects_reverted=False,restart_requested=False)
            return 'HELD_NO_FORCED_RESTART_OR_OVERWRITE'

    def recover(self):
        with self.b.maintenance_lock():
            need(decode(plain(self.control/'binding.json',MAX_META))==self.v,'RECOVERY_BINDING_CHANGED')
            state=decode(plain(self.control/'old_pointer_state.json',4096))
            old=plain(self.control/'old_pointer.bin',MAX_META) if state['present'] else None
            need((None if old is None else sha(old))==state['sha256']==self.v['old_pointer_sha256'],'RECOVERY_PREIMAGE_CHANGED')
            pointer=plain(self.control/'new_pointer.bin',MAX_META)
            obj=decode(pointer)
            expected={'schema_version':'worker_active_release_pointer_v1','status':'RECOVERY_ACTIVATING',
                'release_dir':str(self.work/'worker_releases'/('V1.1.23.195-fullns-'+self.n)),
                'worker_version':'V1.1.23.195','package_hash':PACKAGE,'source_hash':SOURCE,
                'manifest_identity_hash':SEMANTIC,'activation_nonce':self.n,'maintenance_transaction':self.n}
            need(obj==expected,'RECOVERY_POINTER_IDENTITY')
            # Preserve previous journal, forbid unbounded retry growth.
            prior=plain(self.journal,64*4096);self.lines=prior.count(b'\n')
            phase_rows=[decode(line) for line in prior.splitlines() if line]
            need(phase_rows and phase_rows[-1]['phase'] in {'STAGED','QUIESCENT','POINTER_CAS','START_INTENT','EXACT_TASK_STOP_INTENT','FIRST_FAILURE','ROLLBACK_HELD','OLD_CODE_POINTER_RESTORED','CONTAINED_RESTART_HELD'} and self.lines<=56,'RECOVERY_NOT_AN_UNFINISHED_TRANSACTION')
            original=decode(plain(self.control/'supervisor_identity.json',4096))
            first=next((r.get('predicate') for r in phase_rows if r.get('phase')=='FIRST_FAILURE'),None)
            # The real backend must pin its expected Task before Disable, but
            # config refusal must occur AFTER stop/marker/closure/locks.
            self.b.fingerprint=original['task_fingerprint']
            result=self.rollback(old,pointer,recovery_fingerprint=original['task_fingerprint'])
            return {'schema':'full_namespace_adoption_recovery_r1','transaction':self.n,'status':result,
                    'containment_predicate':self.containment_predicate,'first_failure_predicate':first,
                    'first_failure_preserved':first is not None,'restart_requested':False,
                    'effects_reverted':False,'grant_or_refund':False,'new_adoption_attempted':False}


@contextmanager
def mutex(name):
    import ctypes
    from ctypes import wintypes
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR];k.CreateMutexW.restype=wintypes.HANDLE
    k.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];k.WaitForSingleObject.restype=wintypes.DWORD
    k.ReleaseMutex.argtypes=[wintypes.HANDLE];k.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=k.CreateMutexW(None,False,name);need(bool(handle),'MUTEX_CREATE')
    owned=False;primary=None
    try:
        value=k.WaitForSingleObject(handle,0);need(value in (0,0x80),'MUTEX_OCCUPIED');owned=True;yield
    except BaseException as error:primary=error;raise
    finally:
        released=(not owned) or bool(k.ReleaseMutex(handle))
        closed=bool(k.CloseHandle(handle))
        if not (released and closed) and primary is None:raise Refusal('MUTEX_RELEASE_OR_CLOSE_UNPROVEN')


def bounded_child(command,*,flags=0):
    """Private fixed-backend reader; owned process cleanup on EVERY exit."""
    import threading
    process=None;threads=[];started=[];primary=None
    values=[bytearray(),bytearray()];overflow=threading.Event();failed=threading.Event()
    def drain(pipe,index):
        try:
            while True:
                data=pipe.read(4096)
                if not data:break
                if len(values[index])+len(data)>65536:overflow.set();break
                values[index].extend(data)
        except Exception:failed.set()
        finally:pipe.close()
    try:
        process=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=flags)
        threads=[threading.Thread(target=drain,args=(process.stdout,0),daemon=True),threading.Thread(target=drain,args=(process.stderr,1),daemon=True)]
        for thread in threads:
            try:thread.start()
            except Exception:raise Refusal('BACKEND_READER_START_UNPROVEN')
            started.append(thread)
        end=time.monotonic()+20;reason=None
        while process.poll() is None:
            if overflow.is_set() or failed.is_set() or time.monotonic()>=end:
                reason='BACKEND_OUTPUT_BOUND' if overflow.is_set() else 'BACKEND_PIPE_UNPROVEN' if failed.is_set() else 'OWNED_BACKEND_TIMEOUT'
                break
            time.sleep(.01)
        if reason is not None:raise Refusal(reason)
        process.wait(timeout=3)
        for thread in started:thread.join(timeout=2)
        need(not any(thread.is_alive() for thread in started),'BACKEND_PIPE_NOT_CLOSED')
        need(not failed.is_set(),'BACKEND_PIPE_UNPROVEN')
        need(not overflow.is_set(),'BACKEND_OUTPUT_BOUND')
        return process.returncode,bytes(values[0]),bytes(values[1])
    except BaseException as error:primary=error;raise
    finally:
        cleanup_failed=False
        if process is not None:
            try:
                if process.poll() is None:process.kill()  # exact owned helper only
                process.wait(timeout=3)
            except BaseException:cleanup_failed=True
            for thread in started:
                try:thread.join(timeout=2)
                except BaseException:cleanup_failed=True
            for index,pipe in enumerate((process.stdout,process.stderr)):
                # Never block on a buffered pipe currently owned by a live
                # reader; that bounded reader is daemonized and result is HELD.
                if index<len(threads) and threads[index] in started and threads[index].is_alive():
                    cleanup_failed=True;continue
                try:pipe.close()
                except BaseException:cleanup_failed=True
        if cleanup_failed and primary is None:raise Refusal('OWNED_BACKEND_CLEANUP_UNPROVEN')


class Windows:
    def __init__(self):
        need(sys.platform=='win32','WINDOWS_ONLY')
        self.base=Path(r'C:\quant-fabric\workers\local-01')
        self.backend=HERE/'maintenance_host_backend.ps1'
        need(sha(plain(self.backend,128*1024))==BACKEND_SHA,'BACKEND_SOURCE_IDENTITY')
        need(os.environ.get('SystemRoot','').casefold()==r'c:\windows','ORIGINAL_SYSTEMROOT_UNPROVEN')
        self.shell=Path(r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe')
        need(self.shell.is_file(),'ORIGINAL_POWERSHELL_MISSING')
        self.fingerprint=None

    def call(self,verb):
        need(sha(plain(self.backend,128*1024))==BACKEND_SHA,'BACKEND_SOURCE_IDENTITY')
        command=[str(self.shell),'-NoProfile','-NonInteractive','-File',str(self.backend),'-Verb',verb]
        if self.fingerprint is not None:command+=['-ExpectedFingerprint',self.fingerprint]
        code,reply,_=bounded_child(command,flags=0x08000000)
        need(bool(reply.strip()),'BACKEND_NO_STRUCTURED_RECEIPT')
        try:value=decode(reply.decode('utf-8-sig'))
        except (ValueError,UnicodeError):raise Refusal('BACKEND_RESPONSE_INVALID')
        need(code==0 and value.get('status')=='OK','BACKEND_'+str(value.get('predicate','UNPROVEN')))
        if self.fingerprint is not None:need(value['task_fingerprint']==self.fingerprint,'SUPERVISOR_CHANGED')
        return value

    def preflight(self,v):
        r=self.call('Probe');need(r['task_enabled'] is True and r['task_xml_sha256']==v['task_xml_sha256'],'TASK_BINDING')
        need(r['host_source_sha256']==HOST and r['config_sha256']==v['config_sha256'],'ORIGINAL_HOST_CONFIG_BINDING')
        need(r['free_bytes']>=MAX_TOTAL+8*1024**2,'C_SOURCE_RECOVERY_HEADROOM')
        self.fingerprint=r['task_fingerprint']

    def recovery_preflight(self,v,original_fingerprint):
        self.fingerprint=original_fingerprint
        r=self.call('Probe');need(r['host_source_sha256']==HOST and r['task_fingerprint']==original_fingerprint,'RECOVERY_HOST_OR_TASK_SOURCE')
        need(r['config_sha256']==v['config_sha256'],'RECOVERY_CONFIG_BINDING_CHANGED')
        self.fingerprint=r['task_fingerprint']

    def maintenance_lock(self):return mutex(r'Global\QuantFabric.FullNamespaceAdoption.local-01')

    @contextmanager
    def original_locks(self):
        import msvcrt
        with mutex(r'Global\QuantFabric.WorkerHost.local-01'),mutex(r'QuantFabric.WorkerHost.local-01'):
            path=self.base/'work/local-01.worker.instance.lock'
            before=plain(path,4096);need(len(before)>0,'ORIGINAL_INSTANCE_LOCK_MISSING')
            with path.open('r+b') as stream:
                need(stream.read()==before,'INSTANCE_LOCK_CHANGED');stream.seek(0)
                try:msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
                except OSError:raise Refusal('ORIGINAL_INSTANCE_LOCK_OCCUPIED')
                try:yield
                finally:stream.seek(0);msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)

    def disable(self):self.call('Disable')
    def assert_quiescent(self):
        r=self.call('ContainmentProbe');need(not r['task_enabled'] and r['task_state']!='Running' and
            not r['node_processes'] and not r['unreadable_candidate_processes'],'ORIGINAL_PROCESS_OR_TASK_UNSETTLED')

    def stop_exact_task(self):self.call('Stop')

    def wait_quiescent(self,timeout_seconds=90):
        end=time.monotonic()+timeout_seconds
        while time.monotonic()<end:
            try:self.assert_quiescent();return
            except Refusal as e:
                if e.code!='ORIGINAL_PROCESS_OR_TASK_UNSETTLED':raise
            time.sleep(1)
        raise Refusal('QUIESCENCE_TIMEOUT_NO_FORCE_KILL')

    def enable_start(self):self.call('Enable');self.call('Start')

    def observe(self,nonce,meta,previous):
        end=time.monotonic()+90
        while time.monotonic()<end:
            try:
                r=self.call('Probe');p=decode(plain(self.base/'work/worker_runtime_identity.json',MAX_META))
                generation=p.get('runtime_instance_id')
                if (type(generation) is str and re.fullmatch('[0-9a-f]{32}',generation) and generation!=previous and
                    p.get('worker_generation')==generation and p.get('runtime_state')=='running' and
                    p.get('activation_nonce')==nonce and p.get('startup_owner')=='task_scheduler_worker_host' and
                    p.get('package_hash')==meta['package_hash'] and p.get('runtime_source_hash')==meta['source_hash'] and
                    p.get('disk_source_hash')==p.get('manifest_source_hash')==meta['source_hash'] and
                    p.get('manifest_identity_hash')==sha(encoded(meta)) and
                    p.get('runtime_pid') in [x['pid'] for x in r['node_processes'] if x['kind']=='worker'] and
                    r['task_enabled'] and r['task_state']=='Running'):
                    return {'runtime_instance_id':generation,'runtime_pid':p['runtime_pid'],'activation_nonce':nonce,
                        'local_identity_observed':True,'hub_or_resource_accepted':False}
            except (OSError,ValueError,Refusal):pass
            time.sleep(1)
        raise Refusal('LOCAL_ACTIVATION_TIMEOUT_NOT_HUB_ACCEPTED')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('mode',choices=('verify','adopt','recover'))
    parser.add_argument('--package',type=Path);parser.add_argument('--manifest',type=Path);parser.add_argument('--semantic',type=Path)
    parser.add_argument('--binding',type=Path);args=parser.parse_args();phase='LOCAL_INPUT'
    try:
        need(args.mode=='recover' or all(x is not None for x in (args.package,args.manifest,args.semantic)),'CLI_LOCAL_ARTIFACTS_REQUIRED')
        need(args.mode=='verify' or args.binding is not None,'CLI_ACTUAL_BINDING_REQUIRED')
        if args.mode=='recover':
            phase='SAME_TRANSACTION_RECOVERY';b=Windows();result=Transaction(b.base,decode(plain(args.binding.absolute(),16384)),b).recover()
        else:
            phase='PACKAGE_VERIFICATION'
            blob=plain(args.package.absolute(),MAX_ZIP);raw=plain(args.manifest.absolute(),MAX_META);semantic=plain(args.semantic.absolute(),MAX_META)
            meta,members=verify(blob,raw,semantic)
            result={'schema':'full_namespace_source_package_readback_r1','status':'EXACT_PACKAGE_BYTES_ONLY','members':len(members),'native_acceptance':False}
            if args.mode=='adopt':
                phase='ORIGINAL_HOST_MAINTENANCE';b=Windows();result=Transaction(b.base,decode(plain(args.binding.absolute(),16384)),b).run(meta,members,raw)
        print(json.dumps(result,sort_keys=True));return 2 if result.get('status','').startswith('HELD') else 0
    except Exception as error:
        print(json.dumps({'schema':'full_namespace_first_failure_r1','status':'HELD','predicate':error.code if isinstance(error,Refusal) else 'SOURCE_OR_OS_INPUT_UNPROVEN',
                          'failure_stage':phase,'exception_class':type(error).__name__ if type(error).__name__ in ('Refusal','FileNotFoundError','PermissionError','BadZipFile','JSONDecodeError','OSError','ValueError','TypeError') else 'OTHER',
                          'first_failure_preserved':True,'raw_error_exported':False,'automatic_retry':False,'resource_or_grant':False}))
        return 2


if __name__=='__main__':raise SystemExit(main())
