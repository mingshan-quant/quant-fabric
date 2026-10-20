"""Exact maintenance-only source primitives, no typed research imports.

Functions are mechanically copied from the reviewed preparation/storage source.
This is not a new path/permission rule: original plain/source bounds remain.
"""
from pathlib import Path
from types import CodeType
import os,stat,time
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import plain

def need(ok,reason):c.require(ok,'D_FT_parent_prepare:'+reason)

def bounded_bytes(path,limit):
    path=Path(path);plain(path);before=path.stat();tick=time.monotonic()
    key=lambda v:(v.st_dev,v.st_ino,v.st_size,v.st_mtime_ns,v.st_ctime_ns)
    need(stat.S_ISREG(before.st_mode) and 0<before.st_size<=limit,'bounded_regular_source_required')
    with path.open('rb') as stream:
        fd=os.fstat(stream.fileno());raw=stream.read(limit+1);end=os.fstat(stream.fileno())
    plain(path);after=path.stat()
    need(key(before)==key(fd)==key(end)==key(after) and len(raw)==before.st_size and
        0<=time.monotonic()-tick<=1,'bounded_source_changed_or_stale')
    return raw

def _class_code(code):
    return next(v for v in code.co_consts if isinstance(v,CodeType) and v.co_name=='LocalWorker')

def code_identity(code):
    # Same interpreter compile; ignore filenames, line tables and annotations.
    return (code.co_code,code.co_names,code.co_varnames,code.co_argcount,code.co_kwonlyargcount,
        tuple(code_identity(v) if isinstance(v,type(code)) else v for v in code.co_consts))

