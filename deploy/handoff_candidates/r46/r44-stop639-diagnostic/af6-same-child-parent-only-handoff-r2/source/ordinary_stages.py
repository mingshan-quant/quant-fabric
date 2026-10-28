"""Main-only fixed AF6 stages. Inert import. No incident authority construction.
All future pins are supplied only by a frozen Main seal; missing facts refuse.
"""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import hashlib,json,os,stat,subprocess,time
PROOFS=frozenset(('network_effective','namespace_filesystem','quota_mount','runtime_physical_paths','uid_permissions','cgroup_limits'))
PROOF_NAMES=frozenset(('RESULT.json','PROBE_QUIESCENCE.json','NEW_NATIVE_CONFIG.json'))|frozenset('proof.'+n+'.json'for n in PROOFS)
SDK_FACT_PIN={'bytes': 1471, 'sha256': '9eb60886f3de7825babc65c6aae83d3e293e7b5322ee83037e4cc187ccb5e851'}
SDK_MEMBERS=('configuration/configuration.py', 'enums/runmode.py', 'exchange/binance.py', 'exchange/exchange.py', 'freqtradebot.py', 'main.py', 'persistence/trade_model.py', 'persistence/wallet_history.py', 'rpc/rpc_manager.py', 'strategy/interface.py', 'wallets.py', 'worker.py')
WRAPPER=Path('/opt/quant-fabric/10_scripts/r44_af6_exec62_fixed_controller_parent_once.py')
PYTHON='/opt/quant-fabric/06_services/freqtrade/venv/bin/python'
def need(ok,why):
 if not ok:raise ValueError(why)
def pin(raw):return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def finite_pin(p):return type(p)is dict and set(p)=={'bytes','sha256'}and type(p['bytes'])is int and 0<p['bytes']<=2000000 and type(p['sha256'])is str and len(p['sha256'])==64 and set(p['sha256'])<=set('0123456789abcdef')
def tail(P,started,at,seconds=20):
 need(0<=time.monotonic()-started<=seconds and 0<=(P.now()-at).total_seconds()<=seconds,'REAL_SAMPLE_EXPIRED_NO_RESTAMP')
def syncdir(path):
 fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:os.fsync(fd)
 finally:os.close(fd)
def receipt(P,name,value):
 if name.endswith(('.intent.json','.receipt.json','.SUBMITTED.json')):value=dict(value,source_identity=P.source_identity())
 P.exclusive(P.ADOPTION/name,P.encoded(value))
def receipt_read(P,name,key):
 want=P.SEAL[key];need(finite_pin(want),'ACTUAL_'+key.upper()+'_REQUIRED');value=P.parse(P.read(P.ADOPTION/name,expected=want))
 need(value.get('source_identity')==P.source_identity(),'RECEIPT_DUAL_SOURCE_IDENTITY')
 return value
def history(P,x,r,stage):
 ref=P.reference(x,r)
 with x.P.readonly_db(P.DB,0)as c:x.A._isolated_history_guard(P.consumer(x),r,c,ref,stage=stage,uid=65532)
 return ref

def proof_bundle(P,x,statuses):
 """Read nine original outputs and all six object digests; never renew proof."""
 pins=P.SEAL['proof_pins'];need(type(pins)is dict and set(pins)==PROOF_NAMES and all(finite_pin(v)for v in pins.values()),'ACTUAL_NINE_PROOF_PINS_REQUIRED')
 raw={n:P.read(P.PROBE/n,expected=pins[n])for n in PROOF_NAMES};cfg=P.parse(raw['NEW_NATIVE_CONFIG.json']);result=P.parse(raw['RESULT.json'])
 need(set(cfg)=={'selected_package_sha256','limits','preflight'}and cfg['selected_package_sha256']==P.PACKAGE,'AF6_NATIVE_CONFIG')
 need(result['phase']=='REAL_COLD_SIX_PROOFS_ONLY_NOT_CONFIGURED_OR_STARTED'and result['package_sha256']==P.PACKAGE
   and result['run_id']==P.RUN and result['activation']is result['LIVE']is False,'ACTUAL_SUCCESSFUL_COLD_RESULT')
 need(cfg['limits']['release_root']==str(P.RELEASE)and cfg['limits']['uid']==65532 and cfg['limits']['memory_bytes']==768*1024**2,'ORIGINAL_CHILD_IDENTITY_AND_CAP')
 need(set(cfg['preflight']['proofs'])==PROOFS,'SIX_REAL_OBJECTS')
 for name in PROOFS:need(pin(x.K.canonical(P.parse(raw['proof.'+name+'.json'])))['sha256']==cfg['preflight']['proofs'][name],'PROOF_OBJECT_CANONICAL_BINDING')
 physical=P.parse(raw['proof.runtime_physical_paths.json'])
 need(physical['source']==P.HEAD and physical['release_manifest']==P.MANIFEST_PIN and physical['actual_custody']==P.CUSTODY_PIN,'ACTUAL62_PHYSICAL_PROOF')
 quiet=P.parse(raw['PROBE_QUIESCENCE.json'])
 need(quiet.get('LoadState')=='not-found'or(quiet.get('ActiveState')in('inactive','failed')and quiet.get('MainPID')=='0'and quiet.get('ControlPID','0')=='0'),'REAL_PROBE_QUIESCENCE')
 probe='qf-r44-cold-'+P.RUN[4:]+'.service'
 q=subprocess.run(['/usr/bin/systemctl','show',probe,'--property=LoadState,ActiveState,MainPID,ControlPID','--no-pager'],capture_output=True,timeout=5,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
 need(q.returncode==0 and not q.stderr and len(q.stdout)<10000,'PROBE_STATUS_UNKNOWN')
 u=dict(line.split('=',1)for line in q.stdout.decode().splitlines()if'='in line)
 need((u.get('LoadState')=='not-found'or(u.get('ActiveState')in('inactive','failed')and u.get('MainPID')=='0'and u.get('ControlPID','0')=='0'))and not x.P._cgroup_members(probe),'PROBE_NOT_QUIET')
 row,r=P.record_row(x,statuses);native=x.N.NativeSupervisor(P.consumer(x),x.N.NativeLimits(**cfg['limits']))
 plan=native.plan(r);native._preflight(r,plan,cfg['preflight'])
 need(plan['plan_sha256']==result['plan_sha256']==cfg['preflight']['plan_sha256']and result['proof_sha256']==cfg['limits']['local_preflight_sha256'],'COLD_PLAN_BINDING')
 native._quota(P.BASE/P.PACKAGE/'state');native._firewall()
 return row,r,cfg,raw['NEW_NATIVE_CONFIG.json'],native,plan

def installed(P,new):
 old=receipt_read(P,'INSTALL.receipt.json','install_pin')
 need(old['kind']=='AF6_NATIVE_CONFIG_ONLY_INSTALLED'and old['new_config']==pin(new)and old['old_config']==P.CFG_PIN
   and old['source_commit']==P.HEAD and old['run_id']==P.RUN,'ORIGINAL_INSTALL_RECEIPT')
 need(P.read(P.CONFIG)==new,'INSTALLED_CONFIG_CHANGED')
 need(P.authority_pins()==old['old_authority'],'OLD_FIVE_AUTHORITY_CHANGED')
 return old

def install(P,x):
 with P.locked():
  need(not os.path.lexists(P.ADOPTION),'INSTALL_STATUS_ONLY_EXISTING_WORK')
  P.checks(x,P.identity);row,r,cfg,new,native,plan=proof_bundle(P,x,('PREPARED',))
  old=P.read(P.CONFIG,expected=P.CFG_PIN);authority=P.authority_pins();health=P.healthy(x)
  P.ADOPTION.mkdir(mode=0o700);syncdir(P.ADOPTION.parent);receipt(P,'OLD_NATIVE_CONFIG.json',P.parse(old))
  # Preserve exact bytes too; JSON formatting is not substituted for the old pin.
  P.exclusive(P.ADOPTION/'OLD_NATIVE_CONFIG.raw',old)
  for name in authority:P.exclusive(P.ADOPTION/('OLD_'+name),P.read(P.OLD_CONTROL/name,expected=authority[name]))
  receipt(P,'INSTALL.intent.json',{'at':P.stamp(),'package_sha256':P.PACKAGE,'run_id':P.RUN,'old_config':pin(old),'new_config':pin(new),'old_authority':authority})
  temp=P.CONFIG.with_name('native_runtime.r44-af6-r2-once.tmp');P.exclusive(temp,new)
  begun=time.monotonic();at=P.now();history(P,x,r,'native_slot')
  need(P.read(P.CONFIG,expected=P.CFG_PIN)==old and P.read(temp)==new,'EXACT_CONFIG_CAS')
  P.unit_absent(x,P.PARENT);P.unit_absent(x,P.CHILD);native._preflight(r,plan,cfg['preflight']);tail(P,begun,at)
  os.replace(temp,P.CONFIG);syncdir(P.CONFIG.parent)
  need(P.read(P.CONFIG)==new and P.authority_pins()==authority and P.healthy(x)==health,'POST_INSTALL_STATUS_ONLY')
  result={'kind':'AF6_NATIVE_CONFIG_ONLY_INSTALLED','at':P.stamp(),'run_id':P.RUN,'source_commit':P.HEAD,'new_config':pin(new),'old_config':pin(old),'old_authority':authority,'child_started':False,'LIVE':False}
  receipt(P,'INSTALL.receipt.json',result);return result

class _OnceNativeStart:
 """One original launch, followed only by bounded observation of its PID.

 Read-only calls use the existing Provider allowlist and return original output.
 The caller's original durable START/native attempt files prevent later replay.
 """
 def __init__(self,source,plan,limits,preflight):
  self.source,self.plan,self.limits,self.preflight=source,plan,limits,preflight
  self.launch=list(plan['argv']);self.sent=False;self.anchor=None
  need(self.launch[0]=='/usr/bin/systemd-run'and self.launch[2]=='--unit='+plan['unit'],'EXACT_NATIVE_PLAN_LAUNCH')
  names=('LoadState','ActiveState','SubState','MainPID','ControlGroup','User','Group','MemoryMax','MemoryLimit','MemorySwapMax','TasksMax','CPUQuotaPerSecUSec','Restart','NoNewPrivileges')
  self.show=['/usr/bin/systemctl','show',plan['unit'],'--property='+','.join(names),'--no-pager']
  self.reads=[self.show]+[[binary,'-w','3','-S',chain]for binary,chain in
    (('/usr/sbin/iptables','OUTPUT'),('/usr/sbin/iptables',limits.ipv4_chain),('/usr/sbin/ip6tables','OUTPUT'),('/usr/sbin/ip6tables',limits.ipv6_chain))]
  self.expected_group='/system.slice/'+plan['unit']
  self.commands=[self.launch[self.launch.index('--')+1:],self.launch[-5:],list(plan['bwrap_argv'])]
 def _row(self,result):
  need(result.returncode==0 and not result.stderr and len(result.stdout)<=250000,'START_UNIT_QUERY_UNKNOWN')
  lines=[line.split('=',1)for line in result.stdout.decode('ascii').splitlines()]
  need(all(len(line)==2 for line in lines)and len({k for k,v in lines})==len(lines),'START_UNIT_QUERY_SHAPE')
  return dict(lines)
 def _same(self,row):
  pid=int(row.get('MainPID','0'))
  need(self.anchor is not None and pid==self.anchor[0]and self.source._birth(pid)==self.anchor[1],
    'START_PID_OR_BIRTH_CHANGED_QUERY_ONLY')
 def __call__(self,argv,**kwargs):
  need(type(argv)is list,'EXACT_NATIVE_ARGV_LIST')
  if argv!=self.launch:
   need(argv in self.reads,'NATIVE_START_RUNNER_READ_ALLOWLIST')
   result=self.source._native_read_command(argv,**kwargs)
   if argv==self.show and self.sent and self.anchor is not None:self._same(self._row(result))
   return result
  need(not self.sent,'NATIVE_START_ALREADY_SUBMITTED_QUERY_ONLY');self.sent=True
  result=subprocess.run(argv,**kwargs)
  # Preserve the actual result and exception behavior; never resend on unknown.
  if result.returncode!=0:return result
  need(len(result.stdout)<=250000 and len(result.stderr)<=50000,'START_COMMAND_OUTPUT_BOUND')
  self._await_drop(kwargs)
  return result
 def _await_drop(self,kwargs):
  deadline=time.monotonic()+5.0
  while True:
   remaining=deadline-time.monotonic();need(remaining>0,'START_UID_DEADLINE_QUERY_ONLY')
   options=dict(kwargs,timeout=min(1.0,remaining))
   row=self._row(self.source._native_read_command(self.show,**options))
   need(time.monotonic()<=deadline,'START_UID_DEADLINE_QUERY_ONLY')
   need(row.get('LoadState')=='loaded'and(row.get('ActiveState'),row.get('SubState'))in(('active','running'),('activating','start')),
     'START_UNIT_DISAPPEARED_OR_FAILED_QUERY_ONLY')
   pid=int(row.get('MainPID','0'))
   if self.anchor is not None:self._same(row)
   if pid>0:
    birth=self.source._birth(pid)
    if self.anchor is None:self.anchor=(pid,birth)
    need((pid,birth)==self.anchor and row.get('ControlGroup')==self.expected_group,'START_PID_OR_CGROUP_CHANGED_QUERY_ONLY')
    root=Path('/proc')/str(pid)
    fields=dict(line.split(':',1)for line in self.source._proc_read(root/'status').decode().splitlines()if':'in line)
    command=self.source._proc_read(root/'cmdline').rstrip(b'\0').split(b'\0')
    command=[part.decode()for part in command]
    self._same(row)
    uid=[int(v)for v in fields['Uid'].split()]
    need(uid in([0]*4,[self.limits.uid]*4)and command in self.commands,'START_UNEXPECTED_TRANSITION_QUERY_ONLY')
    ready=(uid==[self.limits.uid]*4 and int(fields['CapEff'],16)==int(fields['CapPrm'],16)==0
      and fields['NoNewPrivs'].strip()=='1'and command==self.plan['bwrap_argv']
      and row.get('ActiveState')=='active'and row.get('SubState')=='running')
    if ready:
     remaining=deadline-time.monotonic();need(remaining>0,'START_UID_DEADLINE_QUERY_ONLY')
     last=self._row(self.source._native_read_command(self.show,**dict(kwargs,timeout=min(1.0,remaining))))
     self._same(last)
     need(last.get('LoadState')=='loaded'and last.get('ActiveState')=='active'and last.get('SubState')=='running'
       and last.get('ControlGroup')==self.expected_group,'START_UNIT_TAIL_CHANGED_QUERY_ONLY')
     self.preflight()  # Original object/hash/expiry check; no proof regeneration.
     self._same(last);need(time.monotonic()<=deadline,'START_UID_DEADLINE_QUERY_ONLY')
     return
   remaining=deadline-time.monotonic();need(remaining>0,'START_UID_DEADLINE_QUERY_ONLY')
   time.sleep(min(.1,remaining))


def start(P,x):
 row,r,cfg,new,native,plan=proof_bundle(P,x,('PREPARED',));installed(P,new)
 # Only the original start method receives a write-capable Consumer connection.
 runner=_OnceNativeStart(x.P,plan,native.limits,lambda:native._preflight(r,plan,cfg['preflight']))
 native=x.N.NativeSupervisor(P.consumer(x,writable=True),native.limits,runner=runner)
 need(not os.path.lexists(P.ADOPTION/'START.intent.json'),'START_STATUS_ONLY_NO_RETRY')
 P.unit_absent(x,P.PARENT);P.unit_absent(x,P.CHILD);history(P,x,r,'native_slot')
 P.guard(P.identity,reserve_image=False);native._preflight(r,plan,cfg['preflight'])
 receipt(P,'START.intent.json',{'at':P.stamp(),'run_id':P.RUN,'package_sha256':P.PACKAGE,'source_commit':P.HEAD,'plan_sha256':plan['plan_sha256'],'proof_sha256':cfg['limits']['local_preflight_sha256']})
 # Original 62c method owns the single lock, two fresh proof checks, durable
 # isolated attempt, actual launch and STARTING CAS. No outer lock or retry.
 result=native.start_or_resume(r,local_preflight=cfg['preflight'])
 value={'kind':'ORIGINAL_AF6_START_RETURNED','at':P.stamp(),'run_id':P.RUN,'source_commit':P.HEAD,'original_start_result':result,'loaded_verified':False,'LIVE':False}
 receipt(P,'START.receipt.json',value);return value

def sdk(P,sdk_facts):
 need(pin((json.dumps(sdk_facts,sort_keys=True,separators=(',',':'))+'\n').encode())==SDK_FACT_PIN and set(sdk_facts['sdk_files'])==set(SDK_MEMBERS),'EXACT523_SDK_FACT_BYTES')
 need(sdk_facts['sdk_root']=='/opt/quant-fabric/06_services/freqtrade/freqtrade-2026.9-20261007-candidate/freqtrade'and len(sdk_facts['sdk_files'])==12,'FIXED523_SDK12')
 for name,want in sdk_facts['sdk_files'].items():P.read(Path(sdk_facts['sdk_root'])/name,2000000,expected=want)

def zero_target(P,x,r):
 state=P.BASE/P.PACKAGE/'state';out={}
 for path in(state/'account_request.json',state/'last_entry_attempt.json',P.BASE/P.PACKAGE/'control/account_permit.json'):
  need(not os.path.lexists(path),'PENDING_TARGET_REQUEST_OR_PERMIT')
 expected={'entry_attempts.sqlite3':{'signals','order_bindings','account_native_requests','account_native_cancel_terminal'},
  'trades.dryrun.sqlite':{'trades','orders','pairlocks','trade_custom_data','wallet_history','KeyValueStore'}}
 for name,names in expected.items():
  with x.P.readonly_db(state/name,65532)as c:value=x.P.dump_connection(c)
  need(set(value['tables'])==names,'EXACT_TARGET_TABLES')
  need(all(not rows for table,rows in value['tables'].items()if table!='KeyValueStore'),'TARGET_NOT_ZERO_STATUS_ONLY')
  if name=='trades.dryrun.sqlite':need(len(value['tables']['KeyValueStore'])==4,'ORIGINAL_SDK_KV_COUNT')
  out[name]=pin(x.P.post_bytes(value))
 with x.P.readonly_db(P.DB,0)as c:
  need(c.execute('SELECT count(*) FROM order_events WHERE run_id=?',(P.RUN,)).fetchone()[0]==0,'ROOT_TARGET_ORDERS_EXIST')
  for (body,)in c.execute('SELECT body FROM account_gate_intents'):
   need(x.P._json_sql(body).get('run_id')!=P.RUN,'ROOT_TARGET_INTENT_EXISTS')
  scope=x.A.encoded([r['account_gate_scope'][k]for k in('environment','exchange','account_id')])
  need(c.execute('SELECT count(*) FROM account_gate_scope WHERE scope=?',(scope,)).fetchone()[0]==0,'TARGET_SCOPE_ALREADY_INITIALIZED')
 return out

def loaded_sample(P,x,sdk_facts):
 begun=time.monotonic();at=P.now();row,r,cfg,new,native,plan=proof_bundle(P,x,('STARTING',));installed(P,new)
 sr=receipt_read(P,'START.receipt.json','start_pin')
 need(sr['kind']=='ORIGINAL_AF6_START_RETURNED'and sr['run_id']==P.RUN and sr['source_commit']==P.HEAD,'ORIGINAL_START_RECEIPT')
 P.unit_absent(x,P.PARENT);sdk(P,sdk_facts);ref=P.reference(x,r)
 # Reuse the actual original target-runtime verifier. Its authority callback
 # is the ORIGINAL ordinary isolated-history guard, not incident authorization.
 with x.P.readonly_db(P.DB,0)as c:
  def authority(conn,record):
   need(record==r,'EXACT_AF6_RUNTIME_RECORD');x.C.Consumer._check_prepared(SimpleNamespace(directory=P.BASE,db=P.DB),record)
   x.A._isolated_history_guard(P.consumer(x),record,conn,ref,stage='view',uid=65532);return record
  def inventory(members):need(set(members)==x.A._isolated_kernel(ref,r,'view',65532),'EXACT_CHILD_INVENTORY')
  proxy=SimpleNamespace(warm=False,record=r,authority=authority,doc={'effective_source_commit':P.HEAD},
   d={'native_config':pin(new),'target':{'plan_sha256':plan['plan_sha256']}},N=x.N,clock=P.now,inventory_processes=inventory)
  runtime=x.P.RootProvider.target_runtime(proxy,c,'view')
 gate=P.parse(P.read(P.BASE/P.PACKAGE/'control/entry_gate.json'))
 hb=P.parse(P.read(P.BASE/P.PACKAGE/'state/guardian_heartbeat.json',50000,owner=65532))
 need(gate.get('new_entries_allowed')is False and hb.get('new_entries_allowed')is False
   and all(gate.get(k)==r[k]for k in('run_id','package_sha256')),'ACTUAL_CLOSED_GATE')
 ledgers=zero_target(P,x,r)
 # Pure collector + original public quote/risk validation. No AccountGate or
 # NativeAccountRoot constructor/full_scope, checkpoint or DB writer is called.
 snapshot=x.S.collect_native(P.BASE/P.PACKAGE/'state',r);quotes=x.S.public_quotes(r['pairs']);view=x.S.risk_control(snapshot,quotes,r,gate)
 need(view.get('reconciliation')=='PASS'and view.get('run_id')==P.RUN and view.get('snapshot_sha256')==snapshot['snapshot_sha256'],'ORIGINAL_PURE_RISK_NOT_ACCEPTED')
 need(zero_target(P,x,r)==ledgers,'TARGET_CHANGED_DURING_SAMPLE')
 history(P,x,r,'view');native._verify_unit(native._inspect(plan['unit']),plan)
 need(x.P._birth(runtime['identity']['pid'])==runtime['identity']['birth'],'CHILD_BIRTH_CHANGED')
 native._preflight(r,plan,cfg['preflight']);tail(P,begun,at)
 return {'kind':'AF6_ORDINARY_LOADED_READONLY_NOT_ENTRY_AUTHORITY','at':P.stamp(),'sample_started_at':at.isoformat(),
  'run_id':P.RUN,'source_commit':P.HEAD,'identity':runtime['identity'],'target_ledgers':ledgers,'config':pin(new),'closed':True,'LIVE':False},(r,cfg,new,native,plan)

def wrapper_bytes(P):
 controller=P.controller_release();P.source_identity()
 # This physical file contains code; the launcher argv never contains the
 # supervisor module token, so original whole-process inventory is preserved.
 return ("from pathlib import Path\nimport hashlib,json,os,stat\nr=Path("+repr(str(controller))+")\n"
  "def read(p):\n s=p.lstat();assert p.resolve(strict=True)==p and stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and not s.st_mode&0o022\n b=p.read_bytes();assert len(b)==s.st_size;return b\n"
  "m=read(r/'SOURCE_MANIFEST.json');assert len(m)=="+str(P.CONTROLLER_MANIFEST_PIN['bytes'])+" and hashlib.sha256(m).hexdigest()=="+repr(P.CONTROLLER_MANIFEST_PIN['sha256'])+"\n"
  "c=read(r/'SOURCE_CUSTODY_RECEIPT.json');assert len(c)=="+str(P.CONTROLLER_CUSTODY_PIN['bytes'])+" and hashlib.sha256(c).hexdigest()=="+repr(P.CONTROLLER_CUSTODY_PIN['sha256'])+"\n"
  "e=Path("+repr(str(P.RELEASE))+");em=read(e/'SOURCE_MANIFEST.json');assert len(em)=="+str(P.MANIFEST_PIN['bytes'])+" and hashlib.sha256(em).hexdigest()=="+repr(P.MANIFEST_PIN['sha256'])+"\n"
  "ec=read(e/'SOURCE_CUSTODY_RECEIPT.json');assert len(ec)=="+str(P.CUSTODY_PIN['bytes'])+" and hashlib.sha256(ec).hexdigest()=="+repr(P.CUSTODY_PIN['sha256'])+"\n"
  "ef=json.loads(em)['files'];assert len(ef)==27\nfor n,p in ef.items():\n b=read(e/n);assert len(b)==p['bytes'] and hashlib.sha256(b).hexdigest()==p['sha256']\n"
  "files=json.loads(m)['files'];assert len(files)==27\nfor n,p in files.items():\n b=read(r/n);assert len(b)==p['bytes'] and hashlib.sha256(b).hexdigest()==p['sha256']\n"
  "os.execve("+repr(PYTHON)+",["+repr(PYTHON)+",'-B','-m','executor.freqtrade_native_supervisor','--supervise-fixed'],{'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':str(r)})\n").encode()

def parent_argv(P):
 # Preserve the original parent properties; extend its one exact bind list only.
 argv=P.parent_argv(P.controller_release())
 prefix='--property=BindReadOnlyPaths='
 old=str(P.E/'R44_PREPARE_TEST_ONCE_e1a8e484876a0c35147989d41d267f6c1ba29eb913fdd42ff210cd3dc5e86c14/NATIVE_PROFILE.json')
 evidence=str(P.E/'R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE')
 need([v for v in argv if v.startswith(prefix)]==[prefix+old]
   and argv.count('--property=ProtectHome=tmpfs')==1,'EXACT_ORIGINAL_PARENT_NAMESPACE')
 argv[argv.index(prefix+old)]=prefix+old+' '+evidence
 return argv

def parent(P,x,sdk_facts):
 need(not os.path.lexists(P.ADOPTION/'PARENT.intent.json'),'PARENT_STATUS_ONLY_NO_RETRY')
 old=receipt_read(P,'LOADED.receipt.json','loaded_pin');need(old['kind']=='AF6_ORDINARY_LOADED_READONLY_NOT_ENTRY_AUTHORITY'and old['run_id']==P.RUN,'ORIGINAL_LOADED_RECEIPT')
 P.protected_directory(WRAPPER.parent);raw=wrapper_bytes(P)
 if os.path.lexists(WRAPPER):need(P.read(WRAPPER)==raw,'FIXED_WRAPPER_CHANGED')
 else:P.exclusive(WRAPPER,raw,0o500)
 with P.locked():
  begun=time.monotonic();at=P.now()
  loaded,items=loaded_sample(P,x,sdk_facts);r,cfg,new,native,plan=items
  need(loaded['identity']==old['identity'],'SAME_LOADED_CHILD_REQUIRED')
  fresh=P.guard(P.identity,reserve_image=False);need(fresh['RAM']['MemAvailable']-134217728>=fresh['RAM']['MemTotal']//4,'PARENT_RESERVE25')
  argv=parent_argv(P);cut=argv.index('--');argv=argv[:cut+1]+['/usr/bin/env','-i','PATH=/usr/bin:/bin','LANG=C.UTF-8','PYTHONDONTWRITEBYTECODE=1',PYTHON,'-I','-B',str(WRAPPER)]
  receipt(P,'PARENT.intent.json',{'at':P.stamp(),'run_id':P.RUN,'source_commit':P.HEAD,'argv':argv,'wrapper':pin(raw),'loaded':loaded})
  P.unit_absent(x,P.PARENT);need(P.read(P.CONFIG)==new and P.read(WRAPPER)==raw,'PARENT_PRE_SEND_CONFIG')
  native._verify_unit(native._inspect(plan['unit']),plan);native._preflight(r,plan,cfg['preflight'])
  need(x.P._birth(loaded['identity']['pid'])==loaded['identity']['birth'],'PARENT_PRE_SEND_CHILD_CHANGED')
  tail(P,begun,at)
  q=subprocess.run(argv,capture_output=True,timeout=20,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
  P.exclusive(P.ADOPTION/'PARENT.stdout',q.stdout);P.exclusive(P.ADOPTION/'PARENT.stderr',q.stderr)
  need(q.returncode==0,'PARENT_SUBMITTED_UNKNOWN_STATUS_ONLY')
 # After submission no retries, stop or rollback. Main independently samples
 # actual original supervise_fixed's own memsw bootstrap and ordinary serve.
 value={'kind':'AF6_PARENT_SUBMITTED_NOT_HEALTH_OR_RUNNING','at':P.stamp(),'run_id':P.RUN,'source_commit':P.HEAD,
  'same_child_before_submit':loaded['identity'],'RUNNING_claimed':False,'completed_rounds_claimed':0,'LIVE':False}
 receipt(P,'PARENT.SUBMITTED.json',value);return value

def run(mode,P,x,sdk_facts):
 need(mode in('install','start','loaded','parent'),'EXPLICIT_FIXED_PHASE_REQUIRED')
 P.guard(P.identity,reserve_image=False);P.sources(x)
 if mode=='install':return install(P,x)
 if mode=='start':return start(P,x)
 if mode=='parent':return parent(P,x,sdk_facts)
 with P.locked():
  need(not os.path.lexists(P.ADOPTION/'LOADED.receipt.json'),'LOADED_ALREADY_RECORDED_STATUS_ONLY')
  result,_=loaded_sample(P,x,sdk_facts);receipt(P,'LOADED.receipt.json',result);return result
