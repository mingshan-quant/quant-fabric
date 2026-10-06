"""Exact received 147-op child-only filter. Never install on receiver parent.
Fixed trusted-source partial profile; not a general untrusted-code sandbox.
"""
import ctypes
import errno
import hashlib
import os
from pathlib import Path
import struct
import sys
FILTER_SHA='2d54aeca439d5e534b9de08adead5270e7c26cc7f6ed12fb54737def82c14734'
OPS=((32, 0, 0, 4), (21, 1, 0, 3221225534), (6, 0, 0, 2147483648), (32, 0, 0, 0), (53, 0, 1, 1073741824), (6, 0, 0, 2147483648), (21, 0, 1, 18), (6, 0, 0, 327693), (21, 0, 1, 40), (6, 0, 0, 327693), (21, 0, 1, 42), (6, 0, 0, 327693), (21, 0, 1, 44), (6, 0, 0, 327693), (21, 0, 1, 46), (6, 0, 0, 327693), (21, 0, 1, 56), (6, 0, 0, 327693), (21, 0, 1, 57), (6, 0, 0, 327693), (21, 0, 1, 58), (6, 0, 0, 327693), (21, 0, 1, 59), (6, 0, 0, 327693), (21, 0, 1, 76), (6, 0, 0, 327693), (21, 0, 1, 77), (6, 0, 0, 327693), (21, 0, 1, 82), (6, 0, 0, 327693), (21, 0, 1, 83), (6, 0, 0, 327693), (21, 0, 1, 84), (6, 0, 0, 327693), (21, 0, 1, 85), (6, 0, 0, 327693), (21, 0, 1, 86), (6, 0, 0, 327693), (21, 0, 1, 87), (6, 0, 0, 327693), (21, 0, 1, 88), (6, 0, 0, 327693), (21, 0, 1, 90), (6, 0, 0, 327693), (21, 0, 1, 91), (6, 0, 0, 327693), (21, 0, 1, 92), (6, 0, 0, 327693), (21, 0, 1, 93), (6, 0, 0, 327693), (21, 0, 1, 94), (6, 0, 0, 327693), (21, 0, 1, 133), (6, 0, 0, 327693), (21, 0, 1, 155), (6, 0, 0, 327693), (21, 0, 1, 161), (6, 0, 0, 327693), (21, 0, 1, 165), (6, 0, 0, 327693), (21, 0, 1, 166), (6, 0, 0, 327693), (21, 0, 1, 235), (6, 0, 0, 327693), (21, 0, 1, 258), (6, 0, 0, 327693), (21, 0, 1, 259), (6, 0, 0, 327693), (21, 0, 1, 260), (6, 0, 0, 327693), (21, 0, 1, 261), (6, 0, 0, 327693), (21, 0, 1, 263), (6, 0, 0, 327693), (21, 0, 1, 264), (6, 0, 0, 327693), (21, 0, 1, 265), (6, 0, 0, 327693), (21, 0, 1, 266), (6, 0, 0, 327693), (21, 0, 1, 268), (6, 0, 0, 327693), (21, 0, 1, 275), (6, 0, 0, 327693), (21, 0, 1, 276), (6, 0, 0, 327693), (21, 0, 1, 278), (6, 0, 0, 327693), (21, 0, 1, 280), (6, 0, 0, 327693), (21, 0, 1, 296), (6, 0, 0, 327693), (21, 0, 1, 307), (6, 0, 0, 327693), (21, 0, 1, 316), (6, 0, 0, 327693), (21, 0, 1, 322), (6, 0, 0, 327693), (21, 0, 1, 323), (6, 0, 0, 327693), (21, 0, 1, 326), (6, 0, 0, 327693), (21, 0, 1, 328), (6, 0, 0, 327693), (21, 0, 1, 425), (6, 0, 0, 327693), (21, 0, 1, 426), (6, 0, 0, 327693), (21, 0, 1, 427), (6, 0, 0, 327693), (21, 0, 1, 435), (6, 0, 0, 327693), (21, 0, 1, 437), (6, 0, 0, 327693), (21, 0, 4, 2), (32, 0, 0, 24), (84, 0, 0, 1603), (21, 1, 0, 0), (6, 0, 0, 327693), (32, 0, 0, 0), (21, 0, 4, 257), (32, 0, 0, 32), (84, 0, 0, 1603), (21, 1, 0, 0), (6, 0, 0, 327693), (32, 0, 0, 0), (21, 0, 4, 9), (32, 0, 0, 40), (84, 0, 0, 1), (21, 1, 0, 0), (6, 0, 0, 327693), (32, 0, 0, 0), (21, 0, 6, 1), (32, 0, 0, 16), (21, 0, 1, 1), (6, 0, 0, 2147418112), (21, 0, 1, 2), (6, 0, 0, 2147418112), (6, 0, 0, 327693), (21, 0, 6, 20), (32, 0, 0, 16), (21, 0, 1, 1), (6, 0, 0, 2147418112), (21, 0, 1, 2), (6, 0, 0, 2147418112), (6, 0, 0, 327693), (6, 0, 0, 2147418112))

def encoded_filter():
    raw=b''.join(struct.pack('<HBBI',*op) for op in OPS)
    if len(OPS)!=147 or hashlib.sha256(raw).hexdigest()!=FILTER_SHA:raise ValueError('readonly_filter:FIXED_BYTES_DRIFT')
    return raw

def install():
    if sys.platform!='linux' or os.uname().machine!='x86_64' or sys.byteorder!='little':
        raise ValueError('readonly_filter:UNQUALIFIED_ABI')
    raw=encoded_filter()
    class Filter(ctypes.Structure):
        _fields_=[('code',ctypes.c_ushort),('jt',ctypes.c_ubyte),('jf',ctypes.c_ubyte),('k',ctypes.c_uint)]
    class Program(ctypes.Structure):
        _fields_=[('length',ctypes.c_ushort),('filters',ctypes.POINTER(Filter))]
    array=(Filter*len(OPS))(*(Filter(*op) for op in OPS))
    if ctypes.sizeof(Filter)!=8 or bytes(array)!=raw:raise ValueError('readonly_filter:ACTUAL_ENCODING_DRIFT')
    program=Program(len(OPS),array);libc=ctypes.CDLL(None,use_errno=True);libc.prctl.restype=ctypes.c_int
    if libc.prctl(38,1,0,0,0)!=0 or libc.prctl(22,2,ctypes.byref(program),0,0)!=0:
        raise OSError(ctypes.get_errno(),'readonly_filter:INSTALL_FAILED')
    observed={}
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith(('NoNewPrivs:','Seccomp:')):
            key,value=line.split(':',1);observed[key]=int(value.strip())
    if observed!={'NoNewPrivs':1,'Seccomp':2}:raise ValueError('readonly_filter:ACTUAL_PROFILE_MISSING')
    return {'schema':'quant-fabric/readonly-child-protection/1','filter_sha256':FILTER_SHA,'instruction_count':147,
        'status':observed,'scope':'FIXED_SOURCE_PARTIAL_READONLY_CHILD','wal_present_qualified':False,
        'host_security_configuration_changed':False,'child_only_irreversible_until_exit':True}
