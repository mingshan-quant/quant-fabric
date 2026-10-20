"""Native actor source for ONE held, source-owned maintenance interval.

This adds an actual producer, rather than asking Main to supply a writer-count
receipt. It covers the declared Freqtrade/Python/shell execution family, the
actual original Host chain and the four held Worker callbacks. Other binaries,
future intervals and complete global pending remain outside this observation.
No process is started, suspended, killed, renamed or granted permission.
"""
from copy import deepcopy
from datetime import datetime, timezone
import ctypes
from ctypes import wintypes as w
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sys
import time
from types import CodeType, FunctionType

import qf_d_config_origin as origin
import qf_d_finite_effect_worker_v2 as participant
import qf_d_finite_effect_protocol_v2 as p
import qf_d_current_owner_domain as source_reader

SCHEMA='original_finite_maintenance_actor_interval_v3'
SEAL=object()
ORIGIN_SHA='3d19280b6cfae26745a19a26dd29b1f656b0300577c527c150e47ae06e9fb3bd'
MAX_PIDS=1024
MAX_RELEVANT=128
MAX_COMMAND_BYTES=65536
MAX_SECONDS=8.0
TOTAL_SECONDS=p.WINDOW_SECONDS
CODES=frozenset(('REAL_WINDOWS_REQUIRED','ACTUAL_HELD_WINDOWS','ACTUAL_HOST_REQUIRED',
    'ORIGINAL_HOST_SOURCE_CHANGED','OWN_SOURCE_CHANGED','LOADED_BODY_CHANGED',
    'NATIVE_CENSUS_UNPROVEN','NATIVE_CENSUS_BOUND','NATIVE_CENSUS_CHANGED',
    'NATIVE_COMMAND_UNPROVEN','NATIVE_COMMAND_BOUND','NATIVE_ARGV_UNPROVEN',
    'NATIVE_ARGV_BOUND','NATIVE_ARGV_FREE_UNPROVEN','NATIVE_IDENTITY_CHANGED',
    'NATIVE_CLOSE_UNPROVEN','INTERVAL_BOUND','SOURCE_IDENTITY_CHANGED',
    'CURRENT_WORKER_UNOBSERVED','ACTOR_WINDOW_CLOSED','NATIVE_ABI_UNPROVEN',
    'NATIVE_PROCESS_UNAVAILABLE','NATIVE_IDENTITY_UNPROVEN',
    'STAGE_OCCUPIED_UNKNOWN','NO_AUTOMATIC_REPEAT_OBSERVATION'))


def need(value,code):
    if not value:raise ValueError('D_actor:'+code)


def family(name):
    return type(name) is str and (re.fullmatch(
        r'(?:python(?:w|[0-9.]*)?|pypy(?:3|w)?|freqtrade(?:-client)?)\.exe',name.casefold())
        is not None or name.casefold() in ('cmd.exe','powershell.exe','pwsh.exe'))


def pin(module):
    raw,_=source_reader.read(Path(module.__file__).absolute(),1048576)
    return hashlib.sha256(raw).hexdigest(),raw


def source():
    module=sys.modules[__name__]
    sha,raw=pin(module)
    origin_sha,origin_raw=pin(origin)
    need(origin_sha==ORIGIN_SHA,'ORIGINAL_HOST_SOURCE_CHANGED')
    original=compile(origin_raw,str(Path(origin.__file__).absolute()),'exec',dont_inherit=True)
    for klass,names in ((origin.NativeProcesses,('__init__','open','snapshot')),
        (origin.HostProcessChain,('recheck','evidence'))):
        classes=[c for c in original.co_consts if type(c) is CodeType and c.co_name==klass.__name__]
        need(len(classes)==1,'LOADED_BODY_CHANGED')
        for name in names:
            values=[c for c in classes[0].co_consts if type(c) is CodeType and c.co_name==name]
            fn=vars(klass)[name]
            need(len(values)==1 and type(fn) is FunctionType and fn.__globals__ is vars(origin)
                and fn.__code__==values[0],'LOADED_BODY_CHANGED')
    compiled=compile(raw,str(Path(__file__).absolute()),'exec',dont_inherit=True)
    def member(code,name):
        values=[c for c in code.co_consts if type(c) is CodeType and c.co_name==name]
        need(len(values)==1,'LOADED_BODY_CHANGED');return values[0]
    for name in ('need','family','pin','source','_census_digest','_census_rows','census_failure'):
        fn=globals()[name]
        need(type(fn) is FunctionType and fn.__globals__ is globals()
            and fn.__code__==member(compiled,name),'LOADED_BODY_CHANGED')
    for klass,names in ((CensusFailure,('__init__',)),
        (Native,('__init__','census','open','identity','command','close')),
        (ActorWindow,('__init__','bound','capture','check','observation','close','__enter__','__exit__'))):
        code=member(compiled,klass.__name__)
        for name in names:
            fn=vars(klass)[name]
            need(type(fn) is FunctionType and fn.__globals__ is globals()
                and fn.__code__==member(code,name),'LOADED_BODY_CHANGED')
    return sha


"""Pure definitions inserted into the original Actor module; no standalone run."""
CENSUS_FIELD = '_d_actor_census_failure_v1'
CENSUS_ROW_LIMIT = 24
CENSUS_REPORT_BOUND = 16384


def _census_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
        ensure_ascii=True, allow_nan=False).encode('ascii')).hexdigest()


def _census_rows(rows):
    if not (type(rows) is dict and len(rows) <= MAX_PIDS):
        raise ValueError('census_projection_shape')
    result = {}
    for pid, row in rows.items():
        if not (type(pid) is int and 0 <= pid <= 0xffffffff
                and type(row) is dict and set(row) == {'pid', 'parent_pid', 'name'}
                and type(row['pid']) is int and row['pid'] == pid
                and type(row['parent_pid']) is int and 0 <= row['parent_pid'] <= 0xffffffff
                and type(row['name']) is str and 0 < len(row['name']) < 260):
            raise ValueError('census_projection_shape')
        result[pid] = {'pid': pid, 'ppid': row['parent_pid'],
            'name_sha256': hashlib.sha256(row['name'].encode('utf-8')).hexdigest()}
    return result


class CensusFailure:
    def __init__(self, error, window, later, initial, at):
        if not (type(error) is ValueError and error.args == ('D_actor:NATIVE_CENSUS_CHANGED',)
                and type(window) is ActorWindow and window.seal is SEAL
                and later != window.relevant and type(initial) is bool
                and type(CENSUS_ROW_LIMIT) is int and CENSUS_ROW_LIMIT == 24
                and type(CENSUS_REPORT_BOUND) is int and CENSUS_REPORT_BOUND == 16384):
            raise ValueError('census_failure_identity')
        before, after = _census_rows(window.relevant), _census_rows(later)
        added = [after[pid] for pid in sorted(after.keys() - before.keys())]
        removed = [before[pid] for pid in sorted(before.keys() - after.keys())]
        changed = [{'pid': pid, 'before': before[pid], 'after': after[pid]}
            for pid in sorted(before.keys() & after.keys()) if before[pid] != after[pid]]
        delta = {'added': added, 'removed': removed, 'changed': changed}
        value = {'schema': 'bounded_actor_census_failure_v1',
            'node_id': window.identity[0], 'worker_generation': window.identity[1],
            'runtime_source_sha256': window.identity[2], 'actor_source_sha256': window.source_sha,
            'task_id': window.received.task['task_id'], 'claim_id': window.received.task['claim_id'],
            'check_ordinal': window.census_check_ordinal,
            'check_phase': 'INITIAL_CAPTURE_RECHECK' if initial else 'INTERVAL_RECHECK',
            'baseline_completed_utc': window.census_baseline_utc,
            'failed_completed_utc': at,
            'baseline_count': len(before), 'failed_count': len(after),
            'baseline_sha256': _census_digest([before[pid] for pid in sorted(before)]),
            'failed_sha256': _census_digest([after[pid] for pid in sorted(after)]),
            'delta_sha256': _census_digest(delta),
            'added_count': len(added), 'removed_count': len(removed), 'changed_count': len(changed),
            'baseline_rows': [before[pid] for pid in sorted(before)] if len(before) <= CENSUS_ROW_LIMIT else None,
            'failed_rows': [after[pid] for pid in sorted(after)] if len(after) <= CENSUS_ROW_LIMIT else None,
            'delta_rows': delta if len(added) + len(removed) + len(changed) <= CENSUS_ROW_LIMIT else None,
            'row_limit': CENSUS_ROW_LIMIT, 'original_guard_rejected': True,
            'observation_only': True, 'new_authority': False}
        encoded = json.dumps(value, sort_keys=True, separators=(',', ':'),
            ensure_ascii=True, allow_nan=False).encode('ascii')
        if len(encoded) > CENSUS_REPORT_BOUND:
            raise ValueError('census_report_bound')
        self.seal, self.error, self.encoded = SEAL, error, encoded


def census_failure(error):
    # Qualified loaded functions/classes + immutable same-error projection only.
    source()
    if not (type(error) is ValueError and error.args == ('D_actor:NATIVE_CENSUS_CHANGED',)
            and type(CENSUS_FIELD) is str and CENSUS_FIELD == '_d_actor_census_failure_v1'):
        return None
    proof = getattr(error, CENSUS_FIELD, None)
    if not (type(proof) is CensusFailure and proof.seal is SEAL and proof.error is error
            and type(CENSUS_ROW_LIMIT) is int and CENSUS_ROW_LIMIT == 24
            and type(CENSUS_REPORT_BOUND) is int and CENSUS_REPORT_BOUND == 16384
            and type(proof.encoded) is bytes and 0 < len(proof.encoded) <= CENSUS_REPORT_BOUND):
        return None
    try:
        v = json.loads(proof.encoded)
        fields = {'schema', 'node_id', 'worker_generation', 'runtime_source_sha256',
            'actor_source_sha256', 'task_id', 'claim_id', 'check_ordinal', 'check_phase',
            'baseline_completed_utc', 'failed_completed_utc', 'baseline_count', 'failed_count',
            'baseline_sha256', 'failed_sha256', 'delta_sha256', 'added_count', 'removed_count',
            'changed_count', 'baseline_rows', 'failed_rows', 'delta_rows', 'row_limit',
            'original_guard_rejected', 'observation_only', 'new_authority'}
        if not (type(v) is dict and set(v) == fields
                and v['schema'] == 'bounded_actor_census_failure_v1'
                and v['row_limit'] == CENSUS_ROW_LIMIT and type(v['row_limit']) is int
                and v['original_guard_rejected'] is True and v['observation_only'] is True
                and v['new_authority'] is False
                and type(v['check_ordinal']) is int and 1 <= v['check_ordinal'] <= 4096
                and v['check_phase'] in ('INITIAL_CAPTURE_RECHECK', 'INTERVAL_RECHECK')):
            return None
        for key in ('node_id', 'task_id', 'claim_id'):
            if type(v[key]) is not str or re.fullmatch('[A-Za-z0-9_.:-]{1,180}', v[key]) is None:
                return None
        for key in ('worker_generation', 'runtime_source_sha256', 'actor_source_sha256',
                    'baseline_sha256', 'failed_sha256', 'delta_sha256'):
            size = 32 if key == 'worker_generation' else 64
            if type(v[key]) is not str or re.fullmatch('[0-9a-f]{' + str(size) + '}', v[key]) is None:
                return None
        for key in ('baseline_completed_utc', 'failed_completed_utc'):
            if not (type(v[key]) is str and len(v[key]) <= 64
                    and datetime.fromisoformat(v[key]).utcoffset() == timezone.utc.utcoffset(None)):
                return None
        for key in ('baseline_count', 'failed_count', 'added_count', 'removed_count', 'changed_count'):
            if type(v[key]) is not int or not 0 <= v[key] <= MAX_PIDS:
                return None
        if v['baseline_count'] > MAX_RELEVANT:
            return None
        if not (v['failed_count'] == v['baseline_count'] + v['added_count'] - v['removed_count']
                and v['added_count'] <= v['failed_count']
                and v['removed_count'] <= v['baseline_count']
                and v['changed_count'] <= min(v['baseline_count'], v['failed_count'])):
            return None
        def row(value):
            return (type(value) is dict and set(value) == {'pid', 'ppid', 'name_sha256'}
                and all(type(value[k]) is int and 0 <= value[k] <= 0xffffffff for k in ('pid', 'ppid'))
                and type(value['name_sha256']) is str and re.fullmatch('[0-9a-f]{64}', value['name_sha256']) is not None)
        for key, count in (('baseline_rows', v['baseline_count']), ('failed_rows', v['failed_count'])):
            values = v[key]
            if (values is None) != (count > CENSUS_ROW_LIMIT):
                return None
            if values is not None and not (type(values) is list and len(values) == count
                    and all(row(x) for x in values) and len({x['pid'] for x in values}) == count
                    and _census_digest(values) == v['baseline_sha256' if key == 'baseline_rows' else 'failed_sha256']):
                return None
        total = v['added_count'] + v['removed_count'] + v['changed_count']
        d = v['delta_rows']
        if (d is None) != (total > CENSUS_ROW_LIMIT):
            return None
        if d is not None:
            if not (type(d) is dict and set(d) == {'added', 'removed', 'changed'}
                    and type(d['added']) is list and len(d['added']) == v['added_count']
                    and type(d['removed']) is list and len(d['removed']) == v['removed_count']):
                return None
            if not (all(row(x) for x in d['added'] + d['removed'])
                    and type(d['changed']) is list and len(d['changed']) == v['changed_count']
                    and all(type(x) is dict and set(x) == {'pid', 'before', 'after'}
                        and type(x['pid']) is int and row(x['before']) and row(x['after'])
                        and x['before']['pid'] == x['pid'] == x['after']['pid'] for x in d['changed'])
                    and _census_digest(d) == v['delta_sha256']):
                return None
        encoded = json.dumps(v, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
            allow_nan=False).encode('ascii')
        return v if encoded == proof.encoded else None
    except (ValueError, KeyError, TypeError, OverflowError):
        return None


class Native:
    def __init__(self):
        need(os.name=='nt','REAL_WINDOWS_REQUIRED')
        need(ctypes.sizeof(ctypes.c_void_p)==8 and ctypes.sizeof(w.DWORD)==4
            and ctypes.sizeof(w.LONG)==4 and ctypes.sizeof(w.WCHAR)==2,'NATIVE_ABI_UNPROVEN')
        # Reuse current186's native live identity reader. Do not import or
        # replace the old shared ProcessScope to invent a live Job registry.
        self.identity_reader=origin.NativeProcesses()
        self.k=ctypes.WinDLL('kernel32',use_last_error=True)
        self.s=ctypes.WinDLL('shell32',use_last_error=True)
        self.k.CreateToolhelp32Snapshot.argtypes=[w.DWORD,w.DWORD]
        self.k.CreateToolhelp32Snapshot.restype=w.HANDLE
        self.k.CloseHandle.argtypes=[w.HANDLE];self.k.CloseHandle.restype=w.BOOL
        self.s.CommandLineToArgvW.argtypes=[w.LPCWSTR,ctypes.POINTER(ctypes.c_int)]
        self.s.CommandLineToArgvW.restype=ctypes.POINTER(w.LPWSTR)
        self.k.LocalFree.argtypes=[ctypes.c_void_p];self.k.LocalFree.restype=ctypes.c_void_p

    def census(self):
        class Entry(ctypes.Structure):
            _fields_=[('size',w.DWORD),('usage',w.DWORD),('pid',w.DWORD),
                ('heap',ctypes.c_size_t),('module',w.DWORD),('threads',w.DWORD),
                ('parent',w.DWORD),('priority',w.LONG),('flags',w.DWORD),('exe',w.WCHAR*260)]
        need(ctypes.sizeof(Entry)==568 and Entry.exe.offset==44,'NATIVE_ABI_UNPROVEN')
        for name in ('Process32FirstW','Process32NextW'):
            fn=getattr(self.k,name);fn.argtypes=[w.HANDLE,ctypes.POINTER(Entry)];fn.restype=w.BOOL
        handle=self.k.CreateToolhelp32Snapshot(2,0)
        need(handle not in (None,0,ctypes.c_void_p(-1).value),'NATIVE_CENSUS_UNPROVEN')
        rows={};started=time.monotonic()
        try:
            entry=Entry();entry.size=ctypes.sizeof(entry);ctypes.set_last_error(0)
            present=self.k.Process32FirstW(handle,ctypes.byref(entry))
            while present:
                need(len(rows)<MAX_PIDS and 0<=time.monotonic()-started<=1,'NATIVE_CENSUS_BOUND')
                pid=int(entry.pid);name=str(entry.exe)
                need(pid not in rows and 0<len(name)<260,'NATIVE_CENSUS_UNPROVEN')
                rows[pid]=dict(pid=pid,parent_pid=int(entry.parent),name=name)
                entry.size=ctypes.sizeof(entry);ctypes.set_last_error(0)
                present=self.k.Process32NextW(handle,ctypes.byref(entry))
            need(ctypes.get_last_error()==18,'NATIVE_CENSUS_UNPROVEN')
        finally:need(bool(self.k.CloseHandle(handle)),'NATIVE_CLOSE_UNPROVEN')
        need(0<=time.monotonic()-started<=1,'NATIVE_CENSUS_BOUND')
        return rows

    def open(self,pid):
        try:return self.identity_reader.open(pid)
        except (ValueError,OSError,AttributeError):
            raise ValueError('D_actor:NATIVE_PROCESS_UNAVAILABLE') from None

    def identity(self,handle,pid):
        try:return self.identity_reader.snapshot(handle,pid)
        except (ValueError,OSError,AttributeError):
            raise ValueError('D_actor:NATIVE_IDENTITY_UNPROVEN') from None

    def command(self,handle):
        class Unicode(ctypes.Structure):
            _fields_=[('length',ctypes.c_uint16),('maximum',ctypes.c_uint16),('buffer',ctypes.c_void_p)]
        need(ctypes.sizeof(Unicode)==16 and Unicode.buffer.offset==8,'NATIVE_ABI_UNPROVEN')
        raw=ctypes.create_string_buffer(MAX_COMMAND_BYTES);returned=ctypes.c_uint32()
        status=self.identity_reader.basic(handle,60,raw,len(raw),ctypes.byref(returned))
        need(status==0 and ctypes.sizeof(Unicode)<=returned.value<=len(raw),'NATIVE_COMMAND_UNPROVEN')
        value=Unicode.from_buffer(raw);base=ctypes.addressof(raw);pointer=value.buffer or 0
        need(0<value.length<=value.maximum<=MAX_COMMAND_BYTES and value.length%2==0
            and base+ctypes.sizeof(Unicode)<=pointer and pointer+value.length<=base+returned.value,
            'NATIVE_COMMAND_BOUND')
        text=ctypes.string_at(pointer,value.length).decode('utf-16-le',errors='strict')
        need('\x00' not in text and 0<len(text)<=32768,'NATIVE_COMMAND_BOUND')
        count=ctypes.c_int();argv=self.s.CommandLineToArgvW(text,ctypes.byref(count))
        need(bool(argv),'NATIVE_ARGV_UNPROVEN')
        try:
            need(1<=count.value<=256,'NATIVE_ARGV_BOUND')
            values=tuple(argv[i] for i in range(count.value))
        finally:need(self.k.LocalFree(argv) is None,'NATIVE_ARGV_FREE_UNPROVEN')
        return values,hashlib.sha256(text.encode()).hexdigest()

    def close(self,handle):
        need(bool(self.identity_reader.close_handle(handle)),'NATIVE_CLOSE_UNPROVEN')


class ActorWindow:
    """Actual native observations; UNKNOWN actors never become a zero bound."""
    def __init__(self,received_window,host):
        need(type(received_window) is participant.Window and received_window.seal is participant.SEAL,
             'ACTUAL_HELD_WINDOWS')
        need(type(host) is origin.HostProcessChain and host.held and host.pid==os.getpid(),
             'ACTUAL_HOST_REQUIRED')
        received_window.check();host.recheck()
        self.seal=SEAL;self.received=received_window;self.host=host
        self.identity=received_window.identity;self.source_sha=source()
        self.started=datetime.now(timezone.utc);self.tick=time.monotonic()
        self.interval_tick=self.tick
        self.native=Native();self.handles={};self.rows=[];self.closed=False;self.first_failure=None;self.cleanup_complete=False
        try:self.capture()
        except BaseException as error:
            self.first_failure=error
            self.close()
            raise

    def bound(self):
        now=time.monotonic()
        need(0<=now-self.interval_tick<=MAX_SECONDS and 0<=now-self.tick<=TOTAL_SECONDS,
             'INTERVAL_BOUND')
        self.received.clock()

    def capture(self):
        before=self.native.census();baseline_at=datetime.now(timezone.utc).isoformat();self.bound()
        relevant={pid:row for pid,row in before.items() if family(row['name']) or pid in
            {row['pid'] for row in self.host.rows}}
        need(len(relevant)<=MAX_RELEVANT and self.host.pid in relevant,'CURRENT_WORKER_UNOBSERVED')
        trusted={row['pid']:row for row in self.host.rows}
        self.relevant=deepcopy(relevant)
        self.census_baseline_utc=baseline_at;self.census_check_ordinal=0
        for pid,row in sorted(relevant.items()):
            self.bound();handle=self.native.open(pid);self.handles[pid]=handle
            identity=self.native.identity(handle,pid)
            argv,command_sha=self.native.command(handle)
            need(identity['pid']==pid and identity['parent_pid']==row['parent_pid']
                and PureWindowsPath(identity['image']).name.casefold()==row['name'].casefold()
                and PureWindowsPath(argv[0]).name.casefold()==row['name'].casefold(),
                'NATIVE_IDENTITY_CHANGED')
            kind='UNPROVEN_FAMILY_ACTOR'
            if pid in trusted:
                need(identity==trusted[pid],'NATIVE_IDENTITY_CHANGED')
                kind='ORIGINAL_HELD_HOST_CHAIN_IDENTITY_ONLY'
            # Even version/help processes are retained as unproven: plugins,
            # shell aliases or a second interpreter cannot certify a D bound.
            self.rows.append(dict(pid=pid,identity=identity,command_sha256=command_sha,kind=kind))
        self.check(_keep_capture_interval=True)

    def check(self, *, _keep_capture_interval=False):
        need(not self.closed and self.seal is SEAL,'ACTOR_WINDOW_CLOSED')
        if not _keep_capture_interval:self.interval_tick=time.monotonic()
        self.received.check();self.host.recheck()
        later=self.native.census()
        self.census_check_ordinal+=1
        census_at=datetime.now(timezone.utc).isoformat()
        relevant={pid:row for pid,row in later.items() if family(row['name']) or pid in
            {row['pid'] for row in self.host.rows}}
        try:
            need(relevant==self.relevant,'NATIVE_CENSUS_CHANGED')
        except ValueError as error:
            if (type(error) is ValueError and error.args == ('D_actor:NATIVE_CENSUS_CHANGED',)
                    and not hasattr(error,CENSUS_FIELD)):
                try:
                    setattr(error,CENSUS_FIELD,CensusFailure(error,self,relevant,
                        _keep_capture_interval,census_at))
                except BaseException:
                    pass
            raise
        for row in self.rows:
            handle=self.handles[row['pid']]
            need(self.native.identity(handle,row['pid'])==row['identity'],
                'NATIVE_IDENTITY_CHANGED')
            need(self.native.command(handle)[1]==row['command_sha256'],'NATIVE_IDENTITY_CHANGED')
        need(source()==self.source_sha and self.identity==self.received.identity,'SOURCE_IDENTITY_CHANGED')
        self.bound()

    def observation(self):
        self.check()
        unknown=[row for row in self.rows if row['kind']!='ORIGINAL_HELD_HOST_CHAIN_IDENTITY_ONLY']
        value=dict(schema=SCHEMA,started_at=self.started.isoformat(),
            observed_at=datetime.now(timezone.utc).isoformat(),
            source_sha256=self.source_sha,node_id=self.identity[0],generation=self.identity[1],
            worker_source_sha256=self.identity[2],relevant_family_interval_complete=True,
            unproven_actor_count=len(unknown),no_other_declared_family_actor_observed=not unknown,
            rows=[dict(pid=row['pid'],birth_100ns=row['identity']['created_100ns'],
                image_sha256=hashlib.sha256(row['identity']['image'].encode()).hexdigest(),
                command_sha256=row['command_sha256'],kind=row['kind']) for row in self.rows],
            four_callback_window=self.received.claim_window.observation(),
            parent_C_window=self.received.C_window.observation(),
            full_external_pending_coverage=False,external_pending_growth_bytes=None,
            external_pending_peak_bytes=None,legacy_storage_obligations='UNKNOWN_RETAINED',
            other_binary_families_covered=False,future_interval_covered=False,
            Host_script_qualification_minted_by_actor=False,project_writer_fence_proven=False,
            current_compute_slots=None,prepared_job_slots=None,OS_sandbox_proven=False,
            execution_eligible=False,admission_issued=False,charge_released=False)
        p.encoded(value)
        self.bound()
        return value

    def close(self):
        if self.closed:return
        first=self.first_failure
        for pid,handle in reversed(list(self.handles.items())):
            try:
                self.native.close(handle)
                del self.handles[pid]  # Only a confirmed native CloseHandle removes custody.
            except BaseException as error:
                if first is None:first=error
        self.closed=True
        self.cleanup_complete=not self.handles
        if first is not None:raise first
        self.bound()

    def __enter__(self):return self

    def __exit__(self,kind,value,tb):
        if value is not None and self.first_failure is None:self.first_failure=value
        try:
            if value is None:self.check()
        except BaseException as error:
            if self.first_failure is None:self.first_failure=error
        finally:self.close()
