"""Existing-target Windows handle effects; no read-then-path replace/unlink.

A successful open denies concurrent WRITE and DELETE sharing, including rename
of this exact file. Other readers remain possible. CP head updates are equal-
length writes under this handle, NOT an atomic ReplaceFile claim. Pending-first
intent survives partial/torn head writes and original recovery must reject any
unknown branch. Physical metadata churn, hostile administrators and the whole
writer inventory are not qualified by this finite interface.
"""
import ctypes as C
import os
from pathlib import Path

MAX_BYTES=4*1024*1024
U32=C.c_uint32;U64=C.c_uint64;HANDLE=C.c_void_p
class FileTime(C.Structure):_fields_=[('low',U32),('high',U32)]
class FileInfo(C.Structure):
    _fields_=[('attributes',U32),('created',FileTime),('accessed',FileTime),('written',FileTime),
        ('volume',U32),('size_high',U32),('size_low',U32),('links',U32),('index_high',U32),('index_low',U32)]
def need(ok,code):
    if not ok:raise ValueError('D_FT_result_effect:'+code)
class Native:
    def __init__(self):
        need(os.name=='nt','Windows_existing_target_interface_UNSUPPORTED')
        self.k=C.WinDLL('kernel32',use_last_error=True)
        declarations={
            'CreateFileW':([C.c_wchar_p,U32,U32,C.c_void_p,U32,U32,HANDLE],HANDLE),
            'ReadFile':([HANDLE,C.c_void_p,U32,C.POINTER(U32),C.c_void_p],C.c_int),
            'WriteFile':([HANDLE,C.c_void_p,U32,C.POINTER(U32),C.c_void_p],C.c_int),
            'SetFilePointerEx':([HANDLE,C.c_int64,C.POINTER(C.c_int64),U32],C.c_int),
            'GetFileInformationByHandle':([HANDLE,C.POINTER(FileInfo)],C.c_int),
            'SetFileInformationByHandle':([HANDLE,C.c_int,C.c_void_p,U32],C.c_int),
            'FlushFileBuffers':([HANDLE],C.c_int),'CloseHandle':([HANDLE],C.c_int)}
        for key,(args,result) in declarations.items():
            fn=getattr(self.k,key);fn.argtypes=args;fn.restype=result
    def info(self,handle):
        info=FileInfo();need(self.k.GetFileInformationByHandle(handle,C.byref(info)),'native_identity_UNKNOWN')
        size=(info.size_high<<32)|info.size_low
        need(not info.attributes&(0x10|0x400) and info.links==1 and 0<size<=MAX_BYTES,'ordinary_existing_file_required')
        return (info.volume,info.index_high,info.index_low),size
    def read(self,handle,size):
        need(0<size<=MAX_BYTES,'bounded_preimage_size');position=C.c_int64();buffer=C.create_string_buffer(size+1);count=U32()
        need(self.k.SetFilePointerEx(handle,0,C.byref(position),0) and position.value==0,'preimage_position_UNKNOWN')
        need(self.k.ReadFile(handle,buffer,size+1,C.byref(count),None) and count.value==size,'exact_preimage_size_CHANGED')
        return buffer.raw[:size]
class LockedFile:
    """Caller retains phase/source/custody authority; this owns exact handles."""
    def __init__(self,native,path,expected,phase,*,rewrite=False):
        need(type(native) is Native and type(expected) is bytes and 0<len(expected)<=MAX_BYTES,'finite_native_existing_target')
        self.native=native;self.path=Path(path);self.expected=expected;self.phase=phase;self.closed=False;self.deleted=False
        # DELETE access is required for exact-handle disposition. READ sharing
        # permits compatible native readers, but CRT rb opens omit SHARE_DELETE.
        # The retained handle therefore also supplies this target's phase read.
        access=0x80000000|(0x40000000 if rewrite else 0x10000);text=str(self.path)
        phase.check();self.handle=native.k.CreateFileW(text,access,1,None,3,0x00200000,None)
        need(self.handle not in (None,C.c_void_p(-1).value),'exclusive_existing_open_UNKNOWN')
        try:self.identity,_=native.info(self.handle);self.verify()
        except BaseException as first:
            try:self.close()
            except BaseException as cleanup:
                first.existing_handle_cleanup_errors=[type(cleanup).__name__]
            raise
    def verify(self):
        native=self.native;identity,size=native.info(self.handle)
        need(identity==self.identity and size==len(self.expected) and native.read(self.handle,size)==self.expected,
            'locked_existing_preimage_CHANGED')
        # A handle can outlive a name. A second read-only native open must still
        # name this retained file ID; the held deny-DELETE sharing prevents swap.
        probe=native.k.CreateFileW(str(self.path),0x80000000,7,None,3,0x00200000,None)
        need(probe not in (None,C.c_void_p(-1).value),'locked_original_path_UNKNOWN')
        first=None
        try:need(native.info(probe)==(self.identity,len(self.expected)),'locked_path_identity_CHANGED')
        except BaseException as exc:first=exc
        finally:
            try:need(native.k.CloseHandle(probe),'probe_close_UNKNOWN')
            except BaseException as exc:
                if first is None:first=exc
        if first is not None:raise first
    def read_exact(self):
        """Bounded preimage + native pathname/file-ID checks on this live handle.

        This is a read adapter for the one held cleanup target, not a cached
        byte substitution or a relaxation of Windows sharing.
        """
        need(not self.closed and not self.deleted,'held_read_not_live')
        self.verify()
        return self.native.read(self.handle,len(self.expected))
    def rewrite(self,raw,after_write):
        need(type(raw) is bytes and len(raw)==len(self.expected),'equal_length_head_rewrite_required')
        payload=C.create_string_buffer(raw);count=U32();position=C.c_int64()
        self.phase.check();self.verify()
        need(self.native.k.SetFilePointerEx(self.handle,0,C.byref(position),0) and position.value==0,'rewrite_position_UNKNOWN')
        self.phase.check();self.phase.clock(self.phase.boundary)
        need(self.native.k.WriteFile(self.handle,payload,len(raw),C.byref(count),None) and count.value==len(raw),'locked_head_short_write_UNKNOWN')
        self.expected=raw;after_write()
        self.phase.check();self.verify();self.phase.check();self.phase.clock(self.phase.boundary)
        need(self.native.k.FlushFileBuffers(self.handle),'locked_head_flush_UNKNOWN')
    def delete(self):
        flag=C.c_int(1);ptr=C.byref(flag);size=C.sizeof(flag)
        self.phase.check();self.verify();self.phase.check();self.phase.clock(self.phase.boundary)
        need(self.native.k.SetFileInformationByHandle(self.handle,4,ptr,size),'exact_handle_disposition_UNKNOWN')
        self.deleted=True
    def close(self):
        if not self.closed:
            need(self.native.k.CloseHandle(self.handle),'existing_handle_close_UNKNOWN');self.closed=True

def rewrite_head(native,path,before,after,phase):
    locked=LockedFile(native,path,before,phase,rewrite=True);first=None
    try:locked.rewrite(after,lambda:setattr(phase,'head_promoted',True))
    except BaseException as exc:first=exc
    finally:
        try:locked.close()
        except BaseException as exc:
            if first is None:first=exc
    if first is not None:raise first
    phase.check()
def delete_exact(native,path,expected,phase,field):
    need(field in ('marker_removed','result_removed'),'exact_owned_cleanup_field')
    need(getattr(phase,'locked_cleanup',None) is None,'cleanup_handle_already_owned')
    locked=LockedFile(native,path,expected,phase);first=None
    phase.locked_cleanup=locked
    try:locked.delete()
    except BaseException as exc:first=exc
    finally:
        try:locked.close()
        except BaseException as exc:
            if first is None:first=exc
    phase.locked_cleanup=None
    if first is not None:raise first
    setattr(phase,field,True);phase.check()
