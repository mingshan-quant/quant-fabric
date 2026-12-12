"""Linux x86_64 read-only/no-network syscall boundary for the snapshot helper.

Applied after stdlib imports and before SQLite opens a database. The trusted
helper has only stdin/stdout/stderr; it cannot create sidecars or write shared
SQLite mappings. Unsupported OS/kernel fails closed, never silently falls back.
"""
import ctypes
import os
import resource
import sys

def install():
    if sys.platform != 'linux' or os.uname().machine != 'x86_64':
        raise ValueError('snapshot_linux_x86_64_required')
    resource.setrlimit(resource.RLIMIT_AS,(268435456,268435456))
    resource.setrlimit(resource.RLIMIT_CPU,(2,2))
    lib=ctypes.CDLL(None,use_errno=True)
    class Filter(ctypes.Structure):
        _fields_=[('code',ctypes.c_ushort),('jt',ctypes.c_ubyte),('jf',ctypes.c_ubyte),('k',ctypes.c_uint32)]
    class Program(ctypes.Structure):
        _fields_=[('len',ctypes.c_ushort),('filter',ctypes.POINTER(Filter))]
    # Return EACCES, which lets SQLite use its legitimate readonly-SHM fallback.
    deny=(0x06,0,0,0x0005000d);allow=(0x06,0,0,0x7fff0000)
    rows=[(0x20,0,0,4),(0x15,1,0,0xc000003e),(0x06,0,0,0x80000000),(0x20,0,0,0)]
    rows.extend([(0x35,0,1,0x40000000),deny]) # reject x32 syscall namespace
    def scoped(n,block):
        rows.append((0x15,0,len(block),n));rows.extend(block);rows.append((0x20,0,0,0))
    writing=os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND|(os.O_TMPFILE & ~os.O_DIRECTORY)
    for n,offset in ((2,24),(257,32)):
        scoped(n,[(0x20,0,0,offset),(0x45,0,1,writing),deny])
    for n in (1,20):
        scoped(n,[(0x20,0,0,16),(0x15,2,0,1),(0x15,1,0,2),deny])
    # mmap(PROT_WRITE, MAP_SHARED) can write a sidecar without write(2).
    scoped(9,[(0x20,0,0,40),(0x45,0,3,1),(0x20,0,0,32),(0x45,0,1,2),deny])
    denied=(10,18,26,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,
            76,77,82,83,84,85,86,87,88,90,91,92,93,94,132,133,155,165,166,
            329,101,303,304,310,311,321,323,425,426,427,235,258,259,260,261,263,264,265,266,268,280,288,296,299,307,316,322,328,435,437,452)
    for n in denied:rows.extend([(0x15,0,1,n),deny])
    rows.append(allow)
    array=(Filter*len(rows))(*(Filter(*r) for r in rows));program=Program(len(rows),array)
    if lib.prctl(38,1,0,0,0) != 0 or lib.prctl(22,2,ctypes.byref(program),0,0) != 0:
        raise OSError(ctypes.get_errno(),'snapshot_seccomp_required')
    return 'LINUX_X86_64_SECCOMP_READONLY_NETWORK_DENIED_V1'
