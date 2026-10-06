import base64,ctypes,datetime,errno,hashlib,json,os,sqlite3,stat,sys,time,types
from pathlib import Path
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
sha=lambda b:hashlib.sha256(b).hexdigest()
incoming=json.loads(sys.stdin.buffer.read(32769))
binding=incoming['binding'];root=Path(binding['root']);folder=Path(binding['source_dir'])
sys.path.insert(0,str(folder))
import runtime_visibility as v
import canonical_headers
import readonly_sources as readers
import state_consumer as consumer
raw=base64.b64decode(incoming['reader_process_source']);assert sha(raw)==incoming['reader_process_sha256']
rproc=types.ModuleType('qualification_fixed_reader_process')
exec(compile(raw,'<fixed-r3-reader-process>','exec'),rproc.__dict__)
rproc.source_binding(binding)
out={'reader_pid':os.getpid(),'started_at_utc':now(),'python':sys.version,'sqlite':sqlite3.sqlite_version,
     'four_role_binding_before':True,'production_source_writes':0,
     'original_reader_process_run_executed':False,'gateway_executed':False,
     'qualification_extra_os_wrapper_present':True}
db=root/'14_ledgers/v8_canonical_core.sqlite3'
def dbmeta():
    rows=[]
    for suffix in ('','-wal','-shm'):
        p=Path(str(db)+suffix)
        if p.exists():
            s=p.stat();rows.append({'path':str(p),'present':True,'dev':s.st_dev,'ino':s.st_ino,'size':s.st_size,
                'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'mode':oct(stat.S_IMODE(s.st_mode)),
                'readable':os.access(p,os.R_OK),'writable':os.access(p,os.W_OK)})
        else:rows.append({'path':str(p),'present':False})
    return rows
out['db_before']=dbmeta()
with db.open('rb') as f:header=f.read(100)
out['db_header']={'sha256_first100':sha(header),'write_format':header[18],'read_format':header[19]}
out['actual_metadata_write_access']={'database':os.access(db,os.W_OK),'parent':os.access(db.parent,os.W_OK),
                                    'seccomp_changes_access_result':False}
assert os.uname().machine=='x86_64'
libc=ctypes.CDLL(None,use_errno=True);libc.prctl.restype=ctypes.c_int
class Filter(ctypes.Structure):_fields_=[('code',ctypes.c_ushort),('jt',ctypes.c_ubyte),('jf',ctypes.c_ubyte),('k',ctypes.c_uint)]
class Program(ctypes.Structure):_fields_=[('length',ctypes.c_ushort),('filters',ctypes.POINTER(Filter))]
ops=[]
def ins(code,k,jt=0,jf=0):ops.append(Filter(code,jt,jf,k))
ALLOW=0x7fff0000;DENY=0x00050000|errno.EACCES;KILL=0x80000000
ins(0x20,4);ins(0x15,0xc000003e,jt=1);ins(0x06,KILL);ins(0x20,0);ins(0x35,0x40000000,jf=1);ins(0x06,KILL)
# Native OS filter denies filesystem writes, mutation, alternate I/O and network/process dispatch.
for nr in [18,40,42,44,46,56,57,58,59,76,77,82,83,84,85,86,87,88,90,91,92,93,94,133,155,161,165,166,235,258,259,260,261,263,264,265,266,268,275,276,278,280,296,307,316,322,323,326,328,425,426,427,435,437]:
 ins(0x15,nr,jf=1);ins(0x06,DENY)
for nr,arg_offset in [(2,24),(257,32)]:
 ins(0x15,nr,jf=4);ins(0x20,arg_offset);ins(0x54,os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND);ins(0x15,0,jt=1);ins(0x06,DENY);ins(0x20,0)
# No shared mmap: actual WAL/SHM currently absent; WAL-present operation remains fail-closed/unqualified.
ins(0x15,9,jf=4);ins(0x20,40);ins(0x54,1);ins(0x15,0,jt=1);ins(0x06,DENY);ins(0x20,0)
for nr in (1,20):
 ins(0x15,nr,jf=6);ins(0x20,16);ins(0x15,1,jf=1);ins(0x06,ALLOW);ins(0x15,2,jf=1);ins(0x06,ALLOW);ins(0x06,DENY)
ins(0x06,ALLOW)
array=(Filter*len(ops))(*ops);program=Program(len(ops),array)
assert libc.prctl(38,1,0,0,0)==0
assert libc.prctl(22,2,ctypes.byref(program),0,0)==0
out['os_readonly_profile']={'type':'one-shot process seccomp BPF','instruction_count':len(ops),
 'filter_sha256':sha(bytes(array)),'status':[x for x in Path('/proc/self/status').read_text().splitlines() if x.startswith(('NoNewPrivs:','Seccomp:'))],
 'host_security_configuration_changed':False,'child_only_irreversible_until_exit':True,'wal_present_mode_qualified':False}
try:
 os.open('/tmp/qf-runtime-r4-os-deny-check-'+str(os.getpid()),os.O_CREAT|os.O_WRONLY,0o600)
except PermissionError as exc:assert exc.errno==errno.EACCES;out['os_readonly_profile']['temporary_create_denied']=True
else:raise AssertionError('OS_WRITE_BOUNDARY_NOT_ENFORCED')

service_data=incoming['services'];service_at=incoming['service_at']
pre=v.observation(service_data,source_version='original_observer_service_status',source_hash=v.digest(service_data),
    source_hash_kind='OBSERVATION',observed_at=service_at,collected_at=service_at,event_at=service_at)
request={'schema':v.REQUEST_SCHEMA,'operation':v.OPERATION,'mission':v.MISSION,
         'request_id':'onsite-runtime-state-r4-qualification-20261006','issued_at':out['started_at_utc'],
         'task_ids':['dot-hub-unattended-custody-20261006-r2']}
doc={'schema':consumer.QUERY_SCHEMA,'target':consumer.TARGET,'audience':consumer.AUDIENCE,'request':request}
out['qualification_query_only']=doc
response=consumer.consume(doc,root=str(root),service_observation=pre)
consumer.validate_response(doc,response,now())
rproc.source_binding(binding)
for name in rproc.ROLES:
    observed=response['reader_sources'][name]
    assert observed['sha256']==binding['modules'][name]
    assert observed['resolved_path_sha256']==v.digest(str(folder/name))
out['four_role_binding_after']=True;out['actually_loaded_four_role_pins_match']=True
out['typed_response_validated']=True;out['response']=response
assert response['status']=='OBSERVED_WITH_GAPS'
assert response['snapshot']['canonical']['status']=='UNKNOWN'
assert response['snapshot']['canonical']['active_header_count'] is None
assert any(x['validation_reason']=='STRICT_READONLY_PROFILE_NOT_PRESENT' for x in response['read_diagnostics'])
out['program_ids_preserved']=[x['program_id'] for x in response['snapshot']['research']['programs']['program_headers']]
assert out['program_ids_preserved'] and all(out['program_ids_preserved'])
out['db_after']=dbmeta();out['db_wal_shm_metadata_unchanged']=out['db_before']==out['db_after']
assert out['db_wal_shm_metadata_unchanged']
out['finished_at_utc']=now();print(json.dumps(out,ensure_ascii=False))
