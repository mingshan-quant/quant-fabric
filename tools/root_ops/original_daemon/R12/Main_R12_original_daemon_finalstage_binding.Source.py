'''Finite Main preparation/transport for reviewed original daemon operator3be5.

Default plan has no SSH. Only Main --execute-root invokes existing fixed transport.
No signer/issue or generic command/path surface. Each output/Root input create-only.
'''
from pathlib import Path
import argparse,datetime,hashlib,json,os,runpy
R=Path(__file__).resolve().parents[2]
ORIGINAL=R/'r19-update-handoff-race-independent-r1/daemon-R12-reviewed-running-Source-fixed-case-Source-r1/Root_R12_running_Source_adoption.Source.py'
OP_SHA='70244bc61bd4ad14e4509a2ab123c0f82aac2a68507cbe2af3b14345f6af0c35'
PUB='04_reports/r19-original-daemon-forward-r12-r1'
ROOT_OP='/opt/quant-fabric/'+PUB+'/Root_R12_running_Source_adoption.Source.py'
RUN='11_packages/research_supply/run-source-341b36e4f95b64cd95fc8a971c63151d5b9cb221b9a4248526b47f2403b93ae7'
PROFILE=dict(bytes=26442,sha256='1e8e9b06006927019b6868fc92b2d2fa7f9e0350f9ad185018259cde45b2fea6')
INDEX=dict(bytes=20684,sha256='4d20ac795311da601c793e70110b5ee72b6ab0ce48f3432316075c9dbf18d2c9')
MAIN_SHA='f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'
UNITS=('quant-fabric-self-operating-daemon.service','cloud-hub-api-tls.service','cloud-hub-api.service','cloud-hub-worker-transport-mux.service')
def sha(b):return hashlib.sha256(b).hexdigest()
def enc(x):return(json.dumps(x,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def info(p):
 b=p.read_bytes();return dict(bytes=len(b),sha256=sha(b))
def create(p,b):
 with p.open('xb')as f:f.write(b)
def original():
 assert info(ORIGINAL)==dict(bytes=31169,sha256=OP_SHA),'ORIGINAL_OPERATOR_WHOLE'
 raw=ORIGINAL.read_bytes();assert len(raw)==31169 and sha(raw)==OP_SHA
 ns={'__file__':str(ORIGINAL),'__name__':'original_definitions_only_local_no_main'};exec(compile(raw,str(ORIGINAL),'exec',dont_inherit=True),ns);return ns
def prepare_sources(out,hook,hook_sha,review):
 assert hook is not None and review is not None and type(hook_sha)is str and len(hook_sha)==64,'FINAL_REVIEWED_HOOK_REQUIRED'
 raw=hook.read_bytes();assert 0<len(raw)<=524288 and sha(raw)==hook_sha,'FINAL_HOOK_WHOLE'
 p1=json.loads(review.read_bytes());assert p1.get('status')=='PASS' or str(p1.get('decision','')).startswith(('LIMITED_SOURCE','SOURCE_PASS','PASS')),'INDEPENDENT_REVIEW_REQUIRED'
 # Independent review may use its existing schema; require actual whole in public proof.
 assert hook_sha in review.read_text(),'REVIEW_MUST_BIND_FINAL_HOOK_SHA'
 compile(raw,'<reviewed final fixed daemon>','exec',dont_inherit=True)
 out.mkdir(exist_ok=False);create(out/'self_operating_daemon.py',raw)
 owner=dict(schema_version='research_consumer_owner_scope_v1',entrypoints={'/opt/quant-fabric/'+PUB+'/self_operating_daemon.py':hook_sha},import_modules={'main':dict(path='/opt/quant-fabric/06_services/cloud-hub-api/main.py',sha256=MAIN_SHA)})
 create(out/'daemon-owner.json',enc(owner))
 rows=[dict(Root_relative_path=PUB+'/'+n,local_source_path=str(out/n),**info(out/n))for n in('self_operating_daemon.py','daemon-owner.json')]
 create(out/'SOURCE_PLACEMENT.json',enc(dict(rows=rows,independent_review=dict(path=str(review),**info(review)),Source_stage_is_not_adoption=True)))
 return rows
def bind(out,sources,fresh,approve):
 assert approve is True,'NEW_MAIN_RUNNING_SOURCE_ADOPTION_DECISION_REQUIRED'
 assert sources is not None and fresh is not None,'ACTUAL_SOURCE_AND_FRESH_BASELINE_REQUIRED'
 spec=json.loads((sources/'SOURCE_PLACEMENT.json').read_bytes());assert len(spec['rows'])==2
 for row in spec['rows']:
  p=Path(row['local_source_path']);assert info(p)=={k:row[k]for k in('bytes','sha256')},'SOURCE_CHANGED'
 f=json.loads(fresh.read_bytes());assert f['schema']=='actual_original_daemon_four_service_baseline_v1' and f['status']=='FRESH_FOUR_SERVICE_CUT_SAME_NO_ATTEMPT','ACTUAL_FRESH_BASELINE_REQUIRED'
 assert f['services']==f['services_after'] and set(f['services'])==set(UNITS),'ACTUAL_SAME_CUT_REQUIRED'
 assert f['services'][UNITS[0]]['pid']==2020156 and f['services'][UNITS[0]]['start_ticks']==124801366,'ONLY_ORIGINAL_DAEMON_PREDECESSOR'
 assert f['dropin_sha256']=='8615c7bb1a2f1a44ad18e6cd90bc4ea7927f60128fdef82346bb951ea527650b'and f['old_running_case_verified']is True and f['old_restart_record_present']is True,'FIXED_UNSTARTED_PREIMAGE'
 b=dict(schema='fixed_original_daemon_RUN_adoption_binding_v1',observed_at=f['observed_at'],valid_until=f['valid_until'],run_base=RUN,profile=PROFILE,index=INDEX,daemon=info(sources/'self_operating_daemon.py'),owner=info(sources/'daemon-owner.json'),services=f['services'])
 op=original();op['binding_contract'](b);op['in_window'](b)
 decision=json.loads((ORIGINAL.parent/'Main-adopt-reviewed-running-Source.TEMPLATE.json').read_bytes());decision.update(observed_at=b['observed_at'],valid_until=b['valid_until'],new_daemon_sha256=b['daemon']['sha256'],new_owner_sha256=b['owner']['sha256'],services=b['services'])
 op['adoption_contract'](decision,b)
 out.mkdir(exist_ok=False);create(out/'ADOPTION_BINDING.json',enc(b));create(out/'Main-adopt-reviewed-running-Source.json',enc(decision))
 create(out/'BINDING_PLACEMENT.json',enc(dict(rows=[dict(Root_relative_path=PUB+'/'+n,local_source_path=str(out/n),**info(out/n))for n in('ADOPTION_BINDING.json','Main-adopt-reviewed-running-Source.json')],actual_fresh_ref=dict(path=str(fresh),**info(fresh)),raw_read_baseline_is_not_permission=True)))
 return info(out/'ADOPTION_BINDING.json')
# All remote operations below use the already reviewed operator, never --once.
PRE="\nimport time,subprocess,types\nROOT=pathlib.Path('/opt/quant-fabric')\nop=pathlib.Path('/opt/quant-fabric/04_reports/r19-original-daemon-forward-r12-r1/Root_R12_running_Source_adoption.Source.py')\nfor q in(op.parent,*op.parent.parents):\n a=q.lstat();assert stat.S_ISDIR(a.st_mode)and not q.is_symlink()and a.st_uid==0 and not a.st_mode&0o022\nst=op.lstat();assert stat.S_ISREG(st.st_mode)and st.st_nlink==1 and st.st_uid==0 and not st.st_mode&0o022 and st.st_size==31169\nfd=os.open(op,os.O_RDONLY|os.O_NOFOLLOW)\ntry:\n raw=os.read(fd,31170);assert len(raw)==31169 and hashlib.sha256(raw).hexdigest()=='70244bc61bd4ad14e4509a2ab123c0f82aac2a68507cbe2af3b14345f6af0c35' and os.read(fd,1)==b''\n assert tuple(getattr(os.fstat(fd),k)for k in('st_dev','st_ino','st_mode','st_uid','st_gid','st_size','st_mtime_ns','st_ctime_ns'))==tuple(getattr(op.lstat(),k)for k in('st_dev','st_ino','st_mode','st_uid','st_gid','st_size','st_mtime_ns','st_ctime_ns'))\nfinally:os.close(fd)\nm={'__file__':str(op),'__name__':'fixed_original_operator_definitions_only'}\nexec(compile(raw,str(op),'exec',dont_inherit=True),m)\n"
FRESH=PRE+"\nfresh=original_identity_and_budget()\nassert(fresh['RAM']['MemAvailable']-928*1024**2)*4>=fresh['RAM']['MemTotal'],'FULL_TREE_RAM25_REQUIRED'\nresource.setrlimit(resource.RLIMIT_AS,(672*1024**2,672*1024**2));resource.setrlimit(resource.RLIMIT_CPU,(20,20))\nassert m['event_status']()['status']=='NO_ATTEMPT','EXISTING_ATTEMPT_STATUSFIRST_NO_REPLAY'\nold,baseline=m['old_running_case']()\nm['read'](m['FRAGMENT'],m['FRAGMENT_SHA'],556,cap=65536);before,shape=m['read'](m['DROPIN'],m['DROPIN_SHA'],861,cap=65536)\ndef get():\n out={}\n for name in(m['UNIT'],*m['OTHERS']):\n  u=m['unit'](name);value,argv=m['process'](u);m['same_static_unit'](u,baseline[name]['unit'])\n  assert all(value[k]==old['services'][name][k]for k in m['PROCESS_FIELDS']),'OLD_PROCESS_CHANGED'\n  if name==m['UNIT']:\n   m['fixed_unit_policy'](u);expected=m['expected_argv'](old);expected[10]=str(m['OLD_PUBLIC']/'daemon-owner.json');expected[14]=str(m['OLD_PUBLIC']/'self_operating_daemon.py')\n   assert m['static_exec'](u['ExecStart'])=={'path':str(m['PYTHON']),'argv':expected,'ignore_errors':'no'}\n  else:assert m['static_exec'](u['ExecStart'])==m['static_exec'](baseline[name]['unit']['ExecStart'])\n  out[name]=value\n return out\nstart=datetime.datetime.now(datetime.timezone.utc);one=get();two=get()\nassert one==two,'SERVICE_BASELINE_CHANGED_DURING_SAMPLE'\nassert one[m['UNIT']]['pid']==2020156 and one[m['UNIT']]['start_ticks']==124801366,'ORIGINAL_DAEMON_CHANGED'\nassert m['read'](m['DROPIN'],m['DROPIN_SHA'],861,cap=65536)==(before,shape)\nm['old_running_case']()\nend=start+datetime.timedelta(seconds=120)\nprint(json.dumps(dict(schema='actual_original_daemon_four_service_baseline_v1',status='FRESH_FOUR_SERVICE_CUT_SAME_NO_ATTEMPT',observed_at=start.isoformat().replace('+00:00','Z'),valid_until=end.isoformat().replace('+00:00','Z'),services=one,services_after=two,dropin_sha256=hashlib.sha256(before).hexdigest(),old_running_case_verified=True,old_restart_record_present=True,no_mutation=True),sort_keys=True))\n"
CUSTODY='def _r9_need(ok, code):\n    if not ok:\n        raise ValueError(\'fixed_r9_tick:\' + code)\n\ndef _r9_bounded_child(proc, deadline):\n    """Bound both pipes of this newly owned, unreaped Popen/session only.\n\n    Never poll/reap while pipes are open: the leader PID remains allocated,\n    including as a zombie, so its verified session/group cannot be a reused PID.\n    An overflow probe retains at most cap bytes and reads at most one extra byte.\n    """\n    import selectors, signal\n    _r9_need(signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,\'DEFAULT_CHILD_REAPER_REQUIRED\')\n    pid=proc.pid\n    _r9_need(type(pid) is int and pid>0 and proc.returncode is None and\n             os.getpgid(pid)==pid and os.getsid(pid)==pid,\'NEW_CHILD_SESSION_REQUIRED\')\n    owned_session=(pid,pid)\n    selector=selectors.DefaultSelector();buffers={\'stdout\':bytearray(),\'stderr\':bytearray()}\n    caps={\'stdout\':32768,\'stderr\':16384};reason=None;killed=False\n    try:\n        for name in (\'stdout\',\'stderr\'):\n            stream=getattr(proc,name)\n            _r9_need(stream is not None,\'NEW_CHILD_PIPE_REQUIRED\')\n            os.set_blocking(stream.fileno(),False)\n            selector.register(stream,selectors.EVENT_READ,name)\n        while selector.get_map():\n            remaining=deadline-time.monotonic()\n            if remaining<=0:\n                reason=\'CHILD_WALL_LIMIT\';break\n            for entry,_ in selector.select(min(.25,remaining)):\n                name=entry.data;left=caps[name]-len(buffers[name])\n                try:chunk=os.read(entry.fd,min(4096,left+1))\n                except BlockingIOError:continue\n                if not chunk:\n                    selector.unregister(entry.fileobj);entry.fileobj.close();continue\n                buffers[name].extend(chunk[:left])\n                if len(chunk)>left:\n                    reason=\'CHILD_\'+name.upper()+\'_LIMIT\';break\n            if reason is not None:break\n        if reason is None:\n            while proc.returncode is None:\n                remaining=deadline-time.monotonic()\n                if remaining<=0:\n                    reason=\'CHILD_WALL_LIMIT\';break\n                try:proc.wait(timeout=min(.1,remaining))\n                except subprocess.TimeoutExpired:pass\n        if reason is not None:\n            # No caller supplied PID, no service or old process lookup. Only this\n            # function\'s un-reaped session leader may identify the kill group.\n            _r9_need(proc.pid==pid and proc.returncode is None,\'OWN_CHILD_SESSION_CHANGED\')\n            try:current_session=(os.getpgid(pid),os.getsid(pid))\n            except ProcessLookupError:\n                # Some Unix kernels hide a zombie leader from getpgid/getsid.\n                # We have never reaped it while its pipes remain open; this\n                # Popen still owns the allocated PID and initially verified group.\n                current_session=owned_session\n            _r9_need(current_session==owned_session,\'OWN_CHILD_SESSION_CHANGED\')\n            try:os.killpg(pid,signal.SIGKILL);killed=True\n            except ProcessLookupError:pass  # The owned group already ended.\n            try:proc.wait(timeout=2)\n            except subprocess.TimeoutExpired:reason=\'CHILD_KILL_NOT_REAPED_UNKNOWN\'\n        return dict(stdout=bytes(buffers[\'stdout\']),stderr=bytes(buffers[\'stderr\']),\n                    returncode=proc.returncode,status=reason or \'CHILD_RETURNED\',\n                    terminated_own_session=killed,owned_pid=pid)\n    except Exception:\n        reason=\'CHILD_CAPTURE_EXCEPTION_UNKNOWN\'\n        try:\n            _r9_need(proc.pid==pid and proc.returncode is None,\'OWN_CHILD_SESSION_CHANGED\')\n            try:current_session=(os.getpgid(pid),os.getsid(pid))\n            except ProcessLookupError:current_session=owned_session\n            _r9_need(current_session==owned_session,\'OWN_CHILD_SESSION_CHANGED\')\n            try:os.killpg(pid,signal.SIGKILL);killed=True\n            except ProcessLookupError:pass\n            try:proc.wait(timeout=2)\n            except subprocess.TimeoutExpired:reason=\'CHILD_KILL_NOT_REAPED_UNKNOWN\'\n        except Exception:reason=\'CHILD_IDENTITY_OR_KILL_UNKNOWN\'\n        return dict(stdout=bytes(buffers[\'stdout\']),stderr=bytes(buffers[\'stderr\']),\n                    returncode=proc.returncode,status=reason,\n                    terminated_own_session=killed,owned_pid=pid)\n    finally:\n        for entry in list(selector.get_map().values()):\n            selector.unregister(entry.fileobj);entry.fileobj.close()\n        selector.close()\n\ndef _r9_spawn_bounded(args, limits):\n    """Custody from successful new Popen through every local exception/cleanup.\n\n    The original durable intent is written before calling this function. There\n    is no persistence or other fallible callback between spawn and this guard.\n    """\n    import signal\n    _r9_need(signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,\'DEFAULT_CHILD_REAPER_REQUIRED\')\n    proc=None;owned_pid=None;deadline=time.monotonic()+90\n    captured=dict(stdout=b\'\',stderr=b\'\',returncode=None,\n                  status=\'CHILD_CUSTODY_EXCEPTION_UNKNOWN\',terminated_own_session=False,owned_pid=None)\n    try:\n        proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,\n                              stderr=subprocess.PIPE,preexec_fn=limits,start_new_session=True,\n                              cwd=ROOT,env={\'PATH\':\'/usr/bin:/bin\',\'PYTHONNOUSERSITE\':\'1\'})\n        owned_pid=proc.pid;captured[\'owned_pid\']=owned_pid\n        captured=_r9_bounded_child(proc,deadline)\n    except Exception:\n        captured=dict(stdout=b\'\',stderr=b\'\',returncode=None,\n                      status=\'CHILD_CUSTODY_EXCEPTION_UNKNOWN\',terminated_own_session=False,\n                      owned_pid=owned_pid)\n    finally:\n        if proc is not None:\n            if proc.returncode is None and not (captured or {}).get(\'terminated_own_session\'):\n                try:\n                    _r9_need(proc.pid==owned_pid and type(owned_pid) is int and owned_pid>0 and\n                             signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,\'OWN_CHILD_SESSION_CHANGED\')\n                    try:session=(os.getpgid(owned_pid),os.getsid(owned_pid))\n                    except ProcessLookupError:session=(owned_pid,owned_pid)\n                    _r9_need(session==(owned_pid,owned_pid),\'OWN_CHILD_SESSION_CHANGED\')\n                    try:os.killpg(owned_pid,signal.SIGKILL);captured[\'terminated_own_session\']=True\n                    except ProcessLookupError:pass\n                    try:proc.wait(timeout=2)\n                    except subprocess.TimeoutExpired:captured[\'status\']=\'CHILD_KILL_NOT_REAPED_UNKNOWN\'\n                    captured[\'returncode\']=proc.returncode\n                except Exception:captured[\'status\']=\'CHILD_IDENTITY_OR_KILL_UNKNOWN\'\n            for stream in (proc.stdout,proc.stderr):\n                if stream is not None and not stream.closed:stream.close()\n    return captured\n'
def execute_transport(operation,out,sources,binding):
 api=runpy.run_path(str(R/'MAIN_ROOT_MODULEFACTS_ONLY_FORWARD_R2.Source.py'),run_name='original_Main_transport_definitions')
 out.mkdir(exist_ok=False)
 if operation=='fresh':return api['run_remote'](out,'01-four-service-fresh-RO',FRESH,timeout=35)
 if operation in('stage-sources','stage-binding'):
  p=sources/'SOURCE_PLACEMENT.json'if operation=='stage-sources'else binding/'BINDING_PLACEMENT.json';spec=json.loads(p.read_bytes());rows=spec['rows'];assert len(rows)==(2 if operation=='stage-sources'else 2)
  results=[]
  for i,row in enumerate(rows):
   name=Path(row['Root_relative_path']).name;assert row['Root_relative_path']==PUB+'/'+name and name in({'self_operating_daemon.py','daemon-owner.json'}if operation=='stage-sources'else{'ADOPTION_BINDING.json','Main-adopt-reviewed-running-Source.json'}),'FIXED_STAGE_MEMBER_ONLY'
   raw=Path(row['local_source_path']).read_bytes();assert len(raw)==row['bytes']and sha(raw)==row['sha256']
   body=PRE+'\nrow='+repr(row)+'\n'+r'''
original_identity_and_budget();assert m['event_status']()['status']=='NO_ATTEMPT','STATUSFIRST_NO_REPLAY'
p=pathlib.Path('/opt/quant-fabric')/row['Root_relative_path'];assert p.parent==m['PUBLIC'];m['physical'](p,missing=True)
raw=sys.stdin.buffer.read(row['bytes']+1);assert len(raw)==row['bytes']and hashlib.sha256(raw).hexdigest()==row['sha256']
m['frozen'](p,raw)
print(json.dumps(dict(status='PROTECTED_INPUT_CREATED_NOT_ADOPTED',path=row['Root_relative_path'],bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),service_action=False)))
'''
   results.append(api['run_remote'](out,str(i+1).zfill(2)+'-protected-stage',body,raw,timeout=35))
  return results
 assert operation in('status','preflight','apply')
 pin=None;decision_pin=None
 if operation!='status':
  p=binding/'ADOPTION_BINDING.json';b=json.loads(p.read_bytes());op=original();op['binding_contract'](b);op['in_window'](b);pin=sha(p.read_bytes());dp=binding/'Main-adopt-reviewed-running-Source.json';op['adoption_contract'](json.loads(dp.read_bytes()),b);decision_pin=sha(dp.read_bytes())

 body=PRE+CUSTODY+'\noperation='+repr(operation)+'\npin='+repr(pin)+'\ndecision_pin='+repr(decision_pin)+'\n'+r'''
fresh=original_identity_and_budget()
assert(fresh['RAM']['MemAvailable']-928*1024**2)*4>=fresh['RAM']['MemTotal'],'FULL_TREE_RAM25_REQUIRED'
assert fresh['FS_available']>=64*1024**2,'ROOT_DISK64MiB'
def limits():
 resource.setrlimit(resource.RLIMIT_AS,(672*1024**2,672*1024**2));resource.setrlimit(resource.RLIMIT_CPU,(60,60))
 if hasattr(os,'sched_getaffinity'):os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})
# Execute exactly the checked protected Source bytes, through its actual main/CLI.
child_code="import os,sys,hashlib,pathlib,stat; p=pathlib.Path("+repr(str(op))+"); r=p.read_bytes(); assert len(r)==31169 and hashlib.sha256(r).hexdigest()=="+repr(OP_SHA_INNER)+"; n={'__file__':str(p),'__name__':'__main__'};exec(compile(r,str(p),'exec',dont_inherit=True),n)"
args=[PY,'-I','-B','-S','-c',child_code,'--operation',operation]
if operation!='status':args+=['--binding-sha256',pin,'--adoption-decision-sha256',decision_pin]
parent_checked()  # Refuse before any CLI action if its private log parent is absent/unsafe.
captured=_r9_spawn_bounded(args,limits)
parent_checked();private_prefix='R12-cli-'+hashlib.sha256((operation+'|'+now()+'|'+str(captured['owned_pid'])).encode()).hexdigest();private_refs={}
for stream,cap in(('stdout',32768),('stderr',16384)):
 data=captured[stream];assert type(data)is bytes and len(data)<=cap,'BOUNDED_PRIVATE_STREAM_REQUIRED'
 name=private_prefix+'.'+stream;create(name,data);private_refs[stream]=dict(path=str(event/name),bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
public={k:v for k,v in captured.items()if k not in('stdout','stderr')}
public.update(private_stream_refs=private_refs,stdout_bytes=len(captured['stdout']),stderr_bytes=len(captured['stderr']),stdout_sha256=hashlib.sha256(captured['stdout']).hexdigest(),stderr_sha256=hashlib.sha256(captured['stderr']).hexdigest())
assert captured['status']=='CHILD_RETURNED'and captured['returncode']==0,('BOUNDED_OPERATOR_CHILD_HOLD',public)
assert not captured['stderr'],'OPERATOR_STDERR_HOLD'
value=json.loads(captured['stdout']);assert type(value)is dict
print(json.dumps(dict(schema='actual_bounded_R12_original_operator_CLI_v1',operation=operation,child=public,operator_result=value,Root_budget_passed=True,wall90_enforced=True,IO32k16k_enforced=True),sort_keys=True))
'''
 body=body.replace('OP_SHA_INNER',repr(OP_SHA))
 return api['run_remote'](out,'01-original-operator-'+operation,body,timeout=100)

def main():
 p=argparse.ArgumentParser();p.add_argument('--operation',choices=('plan','prepare-sources','bind','fresh','stage-sources','stage-binding','preflight','apply','status'),default='plan');p.add_argument('--output',type=Path);p.add_argument('--hook',type=Path,default=None);p.add_argument('--hook-sha256',default=None);p.add_argument('--independent-review',type=Path,default=None);p.add_argument('--sources',type=Path,default=None);p.add_argument('--fresh-baseline',type=Path,default=None);p.add_argument('--binding',type=Path,default=None);p.add_argument('--execute-root',action='store_true');p.add_argument('--Main-approve-running-Source-adoption',action='store_true');a=p.parse_args()
 original()
 if a.operation=='plan':print(json.dumps(dict(status='LOCAL_UNBOUND_PLAN_NO_SSH',final_hook=None,actual_Native_receipt=None,fresh_four_service=None,operator_sha256=OP_SHA,root_mutation=False)));return
 assert a.output is not None,'CREATE_ONLY_LOCAL_OUTPUT_REQUIRED'
 if a.operation=='prepare-sources':result=prepare_sources(a.output,a.hook,a.hook_sha256,a.independent_review)
 elif a.operation=='bind':result=bind(a.output,a.sources,a.fresh_baseline,a.Main_approve_running_Source_adoption)
 elif not a.execute_root:result=dict(status='LOCAL_TRANSPORT_PLAN_NO_SSH',operation=a.operation,required_explicit_Main_execution=True)
 else:result=execute_transport(a.operation,a.output,a.sources,a.binding)
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
