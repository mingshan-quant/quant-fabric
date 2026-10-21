"""Fixed original API units; one Root-reviewed backend per invocation.

Default operation is read-only preflight. No new service, port, auth switch,
credential or scheduler; no positive authentication claim from health/401.
"""
from pathlib import Path
import ast,datetime,gzip,hashlib,http.client,io,json,os,shlex,socket,ssl,stat,subprocess,sys,tarfile,time,urllib.request
ROOT=Path('/opt/quant-fabric')
ARCHIVE_SHA='c6f32fd8221b1fb6c0f10788496e4108be82b1ab93edb20a762abcacc62d09bf'
MAX_SOURCE=524288
MAX_ARCHIVE=65536
CA=ROOT/'09_configs/cloud-hub-api/tls/worker-ca.pem'
CA_SHA='a2505b71aac3eaf562e59c25b208ea0df7927f83286ec6257d8852f096803c11'
MAIN=ROOT/'06_services/cloud-hub-api/main.py'
MAIN_SHA='f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'
OWNER=ROOT/'11_packages/research_supply/api-finite-effect-20261014/owners/903ae078ed5dda579dfe251548bd89c7d8037b2f8bdd04a5efba8b6cf5ad20cd.json'
OWNER_SHA='903ae078ed5dda579dfe251548bd89c7d8037b2f8bdd04a5efba8b6cf5ad20cd'
UVICORN=ROOT/'06_services/cloud-hub-api/venv/bin/uvicorn'
UVICORN_SHA='27e58982f23346c854871e44fb55603fea8ba60d17db3ca8fc195a96850766b2'
MUX='cloud-hub-worker-transport-mux.service'
ROUTE='/api/task/D-current-dispatch-inventory-r8-r2'
def need(v,code):
 if not v:raise RuntimeError(code)
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(b):return hashlib.sha256(b).hexdigest()
def enc(v):return(json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def shape(s):return(s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def physical(p,missing=False):
 need(p.is_absolute()and p.resolve(strict=not missing)==p,'PHYSICAL_PATH_REQUIRED')
 for q in (p.parent,*p.parent.parents):
  a=q.lstat();need(stat.S_ISDIR(a.st_mode)and not q.is_symlink()and a.st_uid==0 and not a.st_mode&0o022,'PARENT_PROTECTION')
 need(not p.is_symlink(),'SYMLINK_REFUSED')
def read(p,pin=None,size=None,cap=MAX_SOURCE,mode=None):
 physical(p);a=p.lstat();need(stat.S_ISREG(a.st_mode)and a.st_nlink==1 and a.st_uid==0 and not a.st_mode&0o022 and 0<a.st_size<=cap,'FILE_PROTECTION_OR_BOUND')
 if size is not None:need(a.st_size==size,'FILE_LENGTH')
 if mode is not None:need(a.st_gid==0 and stat.S_IMODE(a.st_mode)==mode,'FILE_OWNER_MODE')
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 try:
  need(shape(os.fstat(fd))==shape(a),'OPEN_IDENTITY');parts=[];n=0
  while True:
   b=os.read(fd,min(65536,cap+1-n))
   if not b:break
   n+=len(b);need(n<=cap,'FULL_READ_BOUND');parts.append(b)
  b=b''.join(parts);need(len(b)==a.st_size and shape(os.fstat(fd))==shape(a)==shape(p.lstat()),'FULL_READ_IDENTITY')
 finally:os.close(fd)
 if pin is not None:need(sha(b)==pin,'WHOLE_PIN_MISMATCH')
 return b,shape(a)
def dirsync(p):
 fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:os.fsync(fd)
 finally:os.close(fd)
def frozen(p,b):
 physical(p,missing=True);need(not os.path.lexists(p),'ATTEMPT_FILE_EXISTS')
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,'wb')as f:f.write(b);f.flush();os.fsync(f.fileno())
 read(p,sha(b),len(b),mode=0o600);dirsync(p.parent)
def unit(name):
 p=subprocess.run(['/usr/bin/systemctl','show',name,'--property=ActiveState,SubState,MainPID,ExecStart,FragmentPath','--no-pager'],capture_output=True,text=True,timeout=8,check=True)
 d=dict(x.split('=',1)for x in p.stdout.splitlines()if'='in x)
 return {'name':name,'active':d.get('ActiveState')=='active'and d.get('SubState')=='running','pid':int(d.get('MainPID')or 0),'ExecStart_sha256':sha(d.get('ExecStart','').encode()),'ExecStart':d.get('ExecStart',''),'FragmentPath':d.get('FragmentPath')}
def public_unit(d):return {k:v for k,v in d.items()if k!='ExecStart'}
def unit_definition_identity(d):
 p=Path(d['FragmentPath']);need(str(p)=='/etc/systemd/system/'+d['name'],'ORIGINAL_UNIT_FRAGMENT_REQUIRED');physical(p)
 a=p.lstat();need(stat.S_ISREG(a.st_mode)and a.st_uid==0 and a.st_gid==0 and a.st_nlink==1 and not a.st_mode&0o022,'ORIGINAL_UNIT_FRAGMENT_PROTECTION')
 return (d['ExecStart_sha256'],d['FragmentPath'],shape(a))
def same_unit_before_restart(name,initial,definition):
 fresh=unit(name);need(fresh['active']and fresh['pid']==initial['pid']and unit_definition_identity(fresh)==definition,'TARGET_UNIT_DEFINITION_OR_PROCESS_CHANGED')
def expected_argv(raw):
 need(raw.decode().encode()==raw and raw.count(b'\nexec ')==1,'STARTUP_UTF8_EXEC')
 return shlex.split(raw.decode().split('\nexec ',1)[1].replace('\\\n',' '))
def process_matches(d,raw):
 need(d['active']and d['pid']>0,'BACKEND_NOT_ACTIVE')
 p=Path('/proc')/str(d['pid'])/'cmdline';b=p.read_bytes();need(0<len(b)<=16384,'PROC_ARGV_BOUND')
 need([x.decode()for x in b.rstrip(b'\0').split(b'\0')]==expected_argv(raw),'PROC_PUBLIC_ARGV_NOT_EXPECTED')
class LocalTLS(http.client.HTTPSConnection):
 def connect(self):
  plain=socket.create_connection(('127.0.0.1',self.port),timeout=self.timeout)
  self.sock=self._context.wrap_socket(plain,server_hostname='47.239.19.85')
def connection(port):
 if port==18081:return http.client.HTTPConnection('127.0.0.1',port,timeout=2)
 read(CA,CA_SHA,1549,cap=65536,mode=0o644)
 context=ssl.create_default_context(cafile=str(CA));need(context.verify_mode==ssl.CERT_REQUIRED and context.check_hostname,'TLS_VERIFICATION_REQUIRED')
 return LocalTLS('47.239.19.85',port,context=context,timeout=2)
def request(port,path,*,method='GET',body=None):
 c=connection(port)
 try:
  headers={'Connection':'close'}
  if body is not None:headers['Content-Type']='application/json'
  c.request(method,path,body=body,headers=headers);r=c.getresponse();b=r.read(1048577);need(len(b)<=1048576,'HTTP_RESPONSE_BOUND');return r.status,b
 finally:c.close()
def health(port):
 status,b=request(port,'/health');value=json.loads(b)
 need(status==200 and value.get('status')=='ok'and value.get('service')=='cloud-hub-api','HEALTH_NOT_OK')
 return {'port':port,'status':status,'service':value['service'],'version':value.get('version'),'checked_utc':now(),'positive_node_authentication':False}

# Process-local trace only; the receipt boundary is the first persistent write.
PRECHANGE_MUTATION_BOUNDARY_ENTERED=False
PRECHANGE_MUX_SAMPLES=[]
def prechange_error_class(error):
 name=type(error).__name__
 return name if name in {'TimeoutError','SSLError','SSLCertVerificationError','ConnectionRefusedError','ConnectionResetError','RemoteDisconnected','HTTPException','RuntimeError','OSError','ValueError','TypeError','AttributeError','FileNotFoundError','PermissionError','CalledProcessError','TimeoutExpired'}else'UNCLASSIFIED'
def prechange_mux_health():
 consecutive=0
 for ordinal in range(1,4):
  started=time.monotonic();sample={'ordinal':ordinal,'port':18080,'utc':now()}
  try:
   value=health(18080)
   need(type(value)is dict and set(value)=={'port','status','service','version','checked_utc','positive_node_authentication'}
        and type(value['port'])is int and value['port']==18080
        and type(value['status'])is int and value['status']==200
        and value['service']=='cloud-hub-api'and value['positive_node_authentication']is False
        and type(value['checked_utc'])is str and 0<len(value['checked_utc'])<=64,
        'MUX_ORIGINAL_HEALTH_RETURN_FIELDS_REQUIRED')
   stamp=datetime.datetime.fromisoformat(value['checked_utc'].replace('Z','+00:00'))
   need(stamp.tzinfo is not None and stamp.utcoffset()is not None,'MUX_ORIGINAL_HEALTH_UTC_REQUIRED')
  except Exception as error:
   if type(error)is TimeoutError:
    consecutive=0;sample.update(outcome='TIMEOUT',error_class=prechange_error_class(error),consecutive_successes=0)
   else:
    sample.update(outcome='REFUSED',error_class=prechange_error_class(error),consecutive_successes=consecutive)
    sample['elapsed_seconds']=round(time.monotonic()-started,6);PRECHANGE_MUX_SAMPLES.append(sample)
    raise
  else:
   consecutive+=1;sample.update(outcome='PASS',status=200,consecutive_successes=consecutive)
  sample['elapsed_seconds']=round(time.monotonic()-started,6);PRECHANGE_MUX_SAMPLES.append(sample)
  if consecutive==2:return value
  need(3-ordinal>=2-consecutive,'MUX_TWO_CONSECUTIVE_STRICT_HEALTH_NOT_OBSERVED_WITHIN3')
 raise RuntimeError('MUX_TWO_CONSECUTIVE_STRICT_HEALTH_NOT_OBSERVED_WITHIN3')
def prechange_failure(error):
 return {'schema':'qf.original-API-prechange-incomplete.v1','status':'PREFLIGHT_INCOMPLETE_NO_MUTATION',
         'utc':now(),'error_class':prechange_error_class(error),'prechange_mux_samples':list(PRECHANGE_MUX_SAMPLES),
         'persistent_mutation_attempted':False,'service_restart_attempted':False,'deployment_retry_attempted':False}

def negative_route(port):
 body=json.dumps({'node_id':'local-01','worker_generation':'unauthenticated-readonly-negative','runtime_source_hash':'0'*64,'retained_task_ids':[]}).encode()
 status,b=request(port,ROUTE,method='POST',body=body)
 need(status==401,'NEW_ROUTE_MUST_KEEP_ORIGINAL_AUTH_REQUIRED')
 return {'port':port,'path':ROUTE,'http_status':status,'body_sha256':sha(b),'no_credential_used':True,'positive_node_authentication':False}
def fixed_original_daemon_cut():
 raw=Path('/proc/6959/stat').read_bytes();need(0<len(raw)<=4096 and raw.startswith(b'6959 ('),'FIXED_DAEMON_PID_REQUIRED')
 fields=raw.rsplit(b')',1)[1].split();need(len(fields)>=20 and fields[0]not in (b'Z',b'X'),'FIXED_DAEMON_LIVE_STAT_REQUIRED')
 ticks=int(fields[19]);need(ticks>0,'FIXED_DAEMON_BIRTH_REQUIRED');return {'pid':6959,'start_ticks':ticks}
def verify_RUN(binding):
 base=ROOT/binding['run_base'];raw,_=read(base/'profile.json',binding['profile_sha256'],26398)
 p=json.loads(raw);need(p['source_directory']==binding['run_base']+'/runtime','PROFILE_PHYSICAL_BASE')
 groups=p['profiles'];need({k:len(v)for k,v in groups.items()}=={'control':35,'material':32,'result':34},'ORIGINAL_ROLE_CAPS')
 flat={n:h for g in groups.values()for n,h in g.items()};need(p['schema_version']=='deterministic_RUN_role_source_profile_v2_owned_leaf' and len(flat)==101 and sum(map(len,groups.values()))==101,'EXACT_NEW_PROFILE101_UNIQUE')
 content=sha(json.dumps({'profiles':groups,'dependencies':p['dependencies']},sort_keys=True,separators=(',',':'),allow_nan=False).encode())
 need(binding['run_base']=='11_packages/research_supply/run-source-'+content,'PROFILE_CONTENT_ADDRESS')
 total=0;raws={}
 for n,pin in flat.items():
  q=Path(n);need(not q.is_absolute()and'..'not in q.parts and q.as_posix()==n,'SOURCE_RELATIVE_NAME')
  b,_=read(base/'runtime'/n,pin);total+=len(b);need(total<=4194304,'ORIGINAL_RUN4MiB_CAP');raws[n]=b
 ir,_=read(base/'TYPED_IMPLEMENTATION_PINS.json',binding['implementation_index_sha256'],20683);index=json.loads(ir)
 need(len(index['members'])==100,'EXACT_IMPLEMENTATION_INDEX100')
 for n,pin in flat.items():
  if n=='qf_typed_migration_r2/loaded.py':continue
  need(index['members'][n[:-3].removesuffix('/__init__').replace('/','.')] == {'bytes':len(raws[n]),'path':'runtime/'+n,'sha256':pin},'IMPLEMENTATION_MEMBER_BINDING')
 tree=ast.parse(raws['qf_typed_migration_r2/loaded.py']);decl=next(n for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='INDEX_SHA'for t in n.targets));need(ast.literal_eval(decl.value)==sha(ir),'LOADED_INDEX_BINDING')
 owner_raw,_=read(OWNER,OWNER_SHA,2648);owner_obj=json.loads(owner_raw)
 need(set(owner_obj)=={'schema_version','entrypoints','import_modules'} and owner_obj['schema_version']=='research_consumer_owner_scope_v1','ORIGINAL_OWNER_FIELDS')
 for owner_path,owner_pin in owner_obj['entrypoints'].items():
  read(Path(owner_path),owner_pin,cap=524288)
 for owner_ref in owner_obj['import_modules'].values():
  read(Path(owner_ref['path']),owner_ref['sha256'],cap=524288)
 read(MAIN,MAIN_SHA,277265);read(UVICORN,UVICORN_SHA,cap=65536)
 need(flat['safe_task_ingestion.py']==binding['safe_task_ingestion_sha256'],'FINAL_SI_BINDING')
 need(flat['research_deterministic_grant.py']=='5cbf050471b06eefb41d420c1c590a5eb6b43af7e42b8507e34c8bb14f5017e6','API_NATIVE_SAME_G')
 return {'run_base':binding['run_base'],'profile_sha256':binding['profile_sha256'],'whole101_Source_read':True,'Source_bytes':total,'implementation_index_sha256':sha(ir),'main_owner_uvicorn_wholepins':True}
def main():
 global PRECHANGE_MUTATION_BOUNDARY_ENTERED
 need(os.geteuid()==0 and sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment and sys.dont_write_bytecode,'ROOT_ISOLATED')
 need(len(sys.argv)==3 and sys.argv[1]in {'preflight','apply'}and sys.argv[2]in {'tls'},'FIXED_OPERATION_BACKEND')
 operation,backend=sys.argv[1:];os.umask(0o077)
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}));u='http://100.100.100.200/latest/meta-data/'
 host={k:op.open(u+k,timeout=3).read(256).decode().strip()for k in('instance-id','region-id','eipv4')};host['hostname']=socket.gethostname()
 need(host=={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85','hostname':'cloud-hub-01'},'WRONG_HOST')
 archive=sys.stdin.buffer.read(MAX_ARCHIVE+1);need(0<len(archive)<=MAX_ARCHIVE and sha(archive)==ARCHIVE_SHA,'FIXED_PAYLOAD_ARCHIVE')
 files={}
 with tarfile.open(fileobj=io.BytesIO(gzip.decompress(archive)),mode='r:')as tar:
  members=tar.getmembers();need([m.name for m in members]==['binding.json','run-tls.sh','run.sh','run.sh.before'],'FIXED_THREE_MEMBERS')
  for m in members:
   need(m.isfile()and not m.linkname and 0<m.size<=16384,'PAYLOAD_MEMBER_BOUND');b=tar.extractfile(m).read(16385);need(len(b)==m.size and b.decode().encode()==b,'PAYLOAD_FULL_UTF8');files[m.name]=b
 binding=json.loads(files['binding.json']);run=verify_RUN(binding);rows=binding['backends']
 daemon_cut=fixed_original_daemon_cut()
 preserved={'cloud-hub-api.service':1794531,'cloud-hub-worker-transport-mux.service':982}
 for name,pid in preserved.items():
  observed=unit(name);need(observed['active']and observed['pid']==pid,'FIXED_PRESERVED_SERVICE_CHANGED:'+name)
 need(set(rows)=={'plain','tls'},'FIXED_TWO_ORIGINAL_BACKENDS')
 for name,script,service,port,oldpin,oldsize in [('tls','run-tls.sh','cloud-hub-api-tls.service',18443,'80e1d95377915805db67f162f1e2de7e5b9420569952a6c6b74a149ed384c781',1552),('plain','run.sh','cloud-hub-api.service',18081,'1688592657f20879814753168c7234ba48e9f04588a40e1d073aa88998723dc5',1446)]:
  r=rows[name];need((r['script'],r['unit'],r['path'],r['port'],r['old_sha256'],r['old_bytes'])==(script,service,'06_services/cloud-hub-api/'+script,port,oldpin,oldsize),'FIXED_BACKEND_BINDING')
 row=rows[backend];other=rows['plain'if backend=='tls'else'tls']
 for name,v in rows.items():need(sha(files[v['script']])==v['new_sha256'],'NEW_STARTUP_PAYLOAD_PIN')
 mux=unit(MUX);need(mux['active'],'ORIGINAL_MUX_NOT_ACTIVE')
 other_unit=unit(other['unit']);need(other_unit['active'],'OTHER_BACKEND_NOT_ACTIVE');other_raw,_=read(ROOT/other['path'],mode=0o755,cap=65536)
 need(sha(other_raw)in {other['old_sha256'],other['new_sha256']},'OTHER_STARTUP_UNKNOWN');need(sha(files['run.sh.before'])==other['old_sha256'],'ORIGINAL_PLAIN_RUNNING_STARTUP_PIN');process_matches(other_unit,files['run.sh.before']);other_health=health(other['port'])
 if operation=='apply':need(sha(other_raw)==other['new_sha256'],'PLAIN_NEXT_START_COMPAT_MUST_BE_APPLIED_FIRST')
 mux_health=prechange_mux_health()
 if backend=='plain':need(sha(other_raw)==other['new_sha256'],'TLS_FINAL_RUN_REQUIRED_BEFORE_PLAIN')
 target=ROOT/row['path'];old,identity=read(target,row['old_sha256'],row['old_bytes'],mode=0o755,cap=65536)
 target_unit=unit(row['unit']);need(row['path']in target_unit['ExecStart'],'ORIGINAL_FIXED_EXECSTART_REQUIRED');need(target_unit['pid']==1893227,'FIXED_OLD_TLS_PID_CHANGED');target_definition=unit_definition_identity(target_unit);process_matches(target_unit,old);target_health=health(row['port'])
 before={'schema':'qf.original-API-one-backend-controlled-Source-roll.v1','utc':now(),'operation':operation,'backend':backend,'host':host,'RUN':run,'preserved_daemon_cut':daemon_cut,'plain_physical_startup_sha256':sha(other_raw),'plain_running_startup_sha256':other['old_sha256'],'plain_compatible_on_disk':sha(other_raw)==other['new_sha256'],'plain_current_process_new_Source_loaded':False,'target_before':public_unit(target_unit),'other_before':public_unit(other_unit),'mux_before':public_unit(mux),'public_health':[target_health,other_health,mux_health],'prechange_mux_samples':list(PRECHANGE_MUX_SAMPLES),'old_script_sha256':sha(old),'new_script_sha256':row['new_sha256'],'secret_env_or_privatekey_read':False,'auth_switch_or_registry_write':False,'positive_node_bound_authentication':'UNKNOWN_PENDING_ORIGINAL_WORKER_PROOF'}
 if operation=='preflight':print(json.dumps(dict(before,status='READONLY_PREFLIGHT_COMPLETE_NOT_ADOPTED'),sort_keys=True));return 0
 receipt=ROOT/('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/takeover-20261016/mandate-r19-20261020-r1/Root101-owned-v2-original-TLS-only-canary-lifecycle-r6-r7-'+backend)
 physical(receipt,missing=True);need(not os.path.lexists(receipt),'ATTEMPT_EXISTS_READ_ONLY_NO_RETRY');PRECHANGE_MUTATION_BOUNDARY_ENTERED=True;receipt.mkdir(mode=0o700)
 frozen(receipt/'INTENT.json',enc(before));frozen(receipt/('before-'+row['script']),old);frozen(receipt/('candidate-'+row['script']),files[row['script']]);applied=False;replace_attempted=False;restart_attempted=False;restart_requested=False;restart_submission_status='NOT_ATTEMPTED';error=None;after=None
 try:
  read(receipt/('before-'+row['script']),row['old_sha256'],row['old_bytes'],mode=0o600)
  _,live=read(target,row['old_sha256'],row['old_bytes'],mode=0o755,cap=65536);need(live==identity,'CAS_PREIMAGE_IDENTITY_CHANGED')
  need(unit(other['unit'])['pid']==other_unit['pid']and unit(other['unit'])['active']and unit(MUX)['active'],'OTHER_BACKEND_CHANGED_BEFORE_CAS');health(other['port'])
  temp=target.with_name('.'+target.name+'.qf-run101-owned-v2-r19-TLS-only-lifecycle-r6-r7.tmp');physical(temp,missing=True);need(not os.path.lexists(temp),'CAS_TEMP_EXISTS');new=files[row['script']]
  fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
  with os.fdopen(fd,'wb')as f:f.write(new);f.flush();os.fchown(f.fileno(),0,0);os.fchmod(f.fileno(),0o755);os.fsync(f.fileno())
  read(temp,row['new_sha256'],len(new),mode=0o755,cap=65536);_,live=read(target,row['old_sha256'],row['old_bytes'],mode=0o755,cap=65536);need(live==identity,'CAS_CHANGED_BEFORE_REPLACE')
  same_unit_before_restart(row['unit'],target_unit,target_definition);replace_attempted=True;os.replace(temp,target);applied=True;dirsync(target.parent);read(target,row['new_sha256'],len(new),mode=0o755,cap=65536);frozen(receipt/'SOURCE_APPLIED.json',enc({'utc':now(),'path':row['path'],'sha256':row['new_sha256']}))
  need(unit(other['unit'])['active']and unit(MUX)['active'],'OTHER_OR_MUX_NOT_HEALTHY_BEFORE_SINGLE_RESTART');health(other['port'])
  same_unit_before_restart(row['unit'],target_unit,target_definition)
  frozen(receipt/'RESTART_ATTEMPT_INTENT.json',enc({'utc':now(),'unit':row['unit'],'submission_confirmed':False}))
  restart_attempted=True;restart_requested=None;restart_submission_status='UNKNOWN_ATTEMPTED_RECONCILE_REQUIRED'
  result=subprocess.run(['/usr/bin/systemctl','restart','--no-block',row['unit']],capture_output=True,timeout=8)
  if result.returncode!=0:restart_submission_status='NONZERO_RECONCILE_REQUIRED'
  need(result.returncode==0,'SINGLE_UNIT_RESTART_REQUEST_NONZERO_RECONCILE_REQUIRED');restart_requested=True;restart_submission_status='CONFIRMED_SUBMITTED';frozen(receipt/'RESTART_REQUESTED.json',enc({'utc':now(),'unit':row['unit'],'submission_confirmed':True}))
  deadline=time.monotonic()+30
  while True:
   need(unit(other['unit'])['active']and unit(other['unit'])['pid']==other_unit['pid']and unit(MUX)['active'],'OTHER_BACKEND_OR_MUX_CHANGED_DURING_RELOAD');health(other['port'])
   fresh=unit(row['unit'])
   try:
    need(fresh['active']and fresh['pid']!=target_unit['pid'],'NEW_BACKEND_PROCESS_NOT_READY');process_matches(fresh,new);h=health(row['port']);n=negative_route(row['port']);m=health(18080)
    for name,pid in preserved.items():
     observed=unit(name);need(observed['active']and observed['pid']==pid,'PRESERVED_SERVICE_CHANGED_DURING_TLS:'+name)
    need(fixed_original_daemon_cut()==daemon_cut,'FIXED_DAEMON_CHANGED_DURING_TLS')
    after={'target':public_unit(fresh),'other':public_unit(unit(other['unit'])),'public_health':[h,m],'unauthenticated_new_route':n,'positive_node_bound_authentication':'UNKNOWN_PENDING_EXISTING_WORKER_RECEIPT'};break
   except (RuntimeError,OSError,ValueError,http.client.HTTPException):
    if time.monotonic()>=deadline:raise RuntimeError('NEW_BACKEND_NOT_READY_WITHIN_BOUND')
    time.sleep(1)
 except Exception as exc:error={'type':type(exc).__name__,'code':str(exc)[:160]}
 status='ONE_BACKEND_FINAL_RUN_HEALTHY_WAIT_REAL_WORKER_PROOF'if error is None else'ROLLOUT_HOLD_RECONCILE_THIS_ATTEMPT_NO_AUTO_RETRY_OR_ROLLBACK'
 out=dict(before,completed_utc=now(),status=status,source_replaced=(True if applied else None if replace_attempted else False),source_replacement_attempted=replace_attempted,source_replacement_status=('CONFIRMED_REPLACED'if applied else'UNKNOWN_ATTEMPTED_RECONCILE_REQUIRED'if replace_attempted else'NOT_ATTEMPTED'),single_backend_restart_requested=restart_requested,single_backend_restart_attempted=restart_attempted,single_backend_restart_submission_status=restart_submission_status,after=after,error=error,other_backend_restart_requested=False,mux_restart_requested=False,job_or_timer_modified=False,resource_scope_or_grant_issued=False,actual_worker_route_proof_received=False)
 frozen(receipt/'RESULT.json',enc(out));print(json.dumps(out,sort_keys=True));return 0 if error is None else 2
if __name__=='__main__':
 try:raise SystemExit(main())
 except Exception as error:
  if PRECHANGE_MUTATION_BOUNDARY_ENTERED:raise
  print(json.dumps(prechange_failure(error),sort_keys=True));raise SystemExit(2)
