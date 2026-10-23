"""Main finite correction: same signed package/run, no orders, no live keys."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib,json,os,sqlite3,stat,subprocess,sys
ROOT=Path('/opt/quant-fabric')
SELECTED='293bc2ac226f632d1848b12a508a780d56cf00d3622caa61a11b1b7559e8c379'
RUN='dry-833f91e9ef15da4a9e9c42b986d58e8a'
SOURCE='cffb66facfe3328167f5e9c5562b4d6a24fa35a6'
OLD='af7940323ec46fd24524a1d0ee73c8d5a7092224e52ce2fc36d964dea53f15bf'
NEW='aba4d8da4650cde040723bac4b2e34ed0d744550e0722e9ac267176c9707ae88'
CFG_PIN='fd0b0d7c7835d2d1c32a28975d8678a44cce5e918f9d51c5da34a8a0f888c9f8'
EVENT=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1')
release=ROOT/'06_services/research-executor-v1/releases'/SOURCE
sys.path.insert(0,str(release))
from producer.contract_v1 import canonical
from executor.freqtrade_native_supervisor import NativeLimits,NativeSupervisor,_PreparedReadOnly
from freqtrade.configuration import config_validation
import jsonschema

def digest(raw):return hashlib.sha256(raw).hexdigest()
def stamp():return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
def need(ok,why):
 if not ok:raise RuntimeError(why)
def command(args):
 q=subprocess.run(args,capture_output=True,text=True,timeout=20);need(q.returncode==0,'COMMAND_FAILED_'+Path(args[0]).name);return q.stdout

def put(path,raw,mode=0o600):
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
 with os.fdopen(fd,'wb')as f:os.fchmod(f.fileno(),mode);f.write(raw);f.flush();os.fsync(f.fileno())
def replace(path,raw,label):
 temporary=path.with_name(path.name+'.'+label+'.tmp');put(temporary,raw,0o444);os.replace(temporary,path)
 fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
 try:os.fsync(fd)
 finally:os.close(fd)
def save(path,obj):put(path,canonical(obj)+b'\n')

def commit_state(conn, oldraw, newraw, prepared_at, selected):
 row=conn.execute('SELECT record,status,prepared_at FROM runs WHERE digest=?',(selected,)).fetchone()
 if row==(oldraw,'UNVERIFIED',prepared_at):return 'OLD'
 if row==(newraw,'UNVERIFIED',prepared_at):return 'NEW'
 return 'UNKNOWN'

need(os.geteuid()==0 and release.resolve(strict=True)==release,'ROOT_PHYSICAL_RELEASE')
cfgpath=ROOT/'09_configs/research_executor_v1/native_runtime.json'
need(digest(cfgpath.read_bytes())==CFG_PIN,'CURRENT_RUNTIME_CONFIG_CHANGED')
cfg=json.loads(cfgpath.read_bytes());need(cfg['limits']['release_root']==str(release),'SOURCE_MISMATCH')
consumer=_PreparedReadOnly();base=consumer.directory/SELECTED
config,binding=base/'input/config.json',base/'input/binding.json'
for p in (config,binding):
 s=p.lstat();need(p.resolve(strict=True)==p and stat.S_ISREG(s.st_mode)and s.st_uid==0 and s.st_nlink==1,'INPUT_PHYSICAL_ROOT_SINGLE_INODE')
oldconfig,oldbinding=config.read_bytes(),binding.read_bytes();need(digest(oldconfig)==OLD,'EXACT_OLD_CONFIG')
with consumer.connect()as c:
 row=c.execute('SELECT run_id,status,prepared_at,record FROM runs WHERE digest=?',(SELECTED,)).fetchone()
 need(row is not None and row[0]==RUN and row[1]=='UNVERIFIED','EXACT_UNVERIFIED_RUN')
 need(c.execute('SELECT count(*) FROM order_events WHERE run_id=?',(RUN,)).fetchone()[0]==0,'HAS_ORDERS')
oldrecordraw=bytes(row[3]);oldrecord=json.loads(oldrecordraw)
need(json.loads(oldbinding)==oldrecord and oldrecord['config_sha256']==OLD,'OLD_THREE_PART_BINDING')
consumer._authoritative(oldrecord)
need(not (base/'state/loaded_runtime.json').exists()and not(base/'state/guardian_heartbeat.json').exists(),'ALREADY_LOADED')
unit='qf-native-'+RUN+'.service';parent='qf-native-supervisor.service'
oldunits={u:command(['/usr/bin/systemctl','show',u,'--property=LoadState,ActiveState,MainPID,ExecStart','--no-pager'])for u in(parent,unit)}
need('ActiveState=active'in oldunits[parent]and SOURCE in oldunits[parent],'KNOWN_OWN_PARENT')
need('MainPID=0'in oldunits[unit]and ('ActiveState=inactive'in oldunits[unit]or'ActiveState=failed'in oldunits[unit]),'CHILD_NOT_QUIESCENT')
newconf=json.loads(oldconfig)
for key in ('telegram','api_server'):
 need(newconf.pop(key)=={'enabled':False},'ONLY_DISABLED_OPTIONAL_SECTIONS')
newconfig=canonical(newconf);need(digest(newconfig)==NEW,'EXACT_SCHEMA_VALIDATED_NEW_CONFIG')
errors=list(jsonschema.validators.validator_for(config_validation.CONF_SCHEMA)(config_validation.CONF_SCHEMA).iter_errors(newconf))
need(not errors,'INSTALLED_FT_SCHEMA_STILL_REJECTS')
newrecord=dict(oldrecord,config_sha256=NEW,config_revision=2,config_previous_sha256=OLD,
 config_revised_at=stamp(),config_revision_reason='FT2026.9_disabled_optional_sections_schema',config_issuer='Main')
newrecordraw=canonical(newrecord)
evidence=EVENT/('r36-ft9-derived-config-revision2-'+RUN);evidence.mkdir(mode=0o700)
put(evidence/'config.original.json',oldconfig);put(evidence/'binding.original.json',oldbinding);put(evidence/'record.original.json',oldrecordraw)
intent={'at':stamp(),'selected':SELECTED,'run_id':RUN,'old_config_sha256':OLD,'new_config_sha256':NEW,'source':SOURCE,
 'reason':'remove only two disabled optional communication sections rejected by actual FT2026.9 schema',
 'signed_package_strategy_params_expiry_prepared_at_unchanged':True,'orders_before':0,'original_units':oldunits,'live':False}
save(evidence/'INTENT.json',intent)
command(['/usr/bin/systemctl','stop',parent])
for u in (parent,unit):
 observed=command(['/usr/bin/systemctl','show',u,'--property=LoadState,ActiveState,MainPID','--no-pager'])
 need('MainPID=0'in observed,'STILL_LIVE_PROCESS')
 if 'LoadState=not-found'not in observed:
  command(['/usr/bin/systemctl','reset-failed',u])
  need('LoadState=not-found'in command(['/usr/bin/systemctl','show',u,'--property=LoadState','--no-pager']),'OWN_UNIT_NOT_RELEASED')
need('65532'not in command(['/usr/bin/ps','-eo','uid=']).split(),'DEDICATED_UID_STILL_ACTIVE')
need(not(base/'state/loaded_runtime.json').exists()and not(base/'state/guardian_heartbeat.json').exists(),'LOADED_DURING_QUIESCENCE')
# Never clear a native database, even when it has not produced the loaded receipt.
native=base/'state/trades.dryrun.sqlite'
if native.exists():
 need(native.resolve(strict=True)==native and native.is_file(),'NATIVE_DB_PATH')
 nc=sqlite3.connect(native.as_uri()+'?mode=ro',uri=True,timeout=.25)
 try:
  nc.execute('PRAGMA query_only=ON');nc.execute('PRAGMA trusted_schema=OFF')
  tables={x[0]for x in nc.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  for name in ('trades','orders'):
   if name in tables:need(nc.execute('SELECT count(*) FROM '+name).fetchone()[0]==0,'NATIVE_HAS_TRADES_OR_ORDERS')
 finally:nc.close()
conn=sqlite3.connect(consumer.directory/'consumer.sqlite3',timeout=1);committed=False
try:
 conn.execute('BEGIN IMMEDIATE')
 current=conn.execute('SELECT record,status FROM runs WHERE digest=?',(SELECTED,)).fetchone()
 need(current==(oldrecordraw,'UNVERIFIED'),'RUN_CHANGED')
 need(conn.execute('SELECT count(*) FROM order_events WHERE run_id=?',(RUN,)).fetchone()[0]==0,'ORDERS_CHANGED')
 need(config.read_bytes()==oldconfig and binding.read_bytes()==oldbinding,'INPUT_CHANGED')
 replace(config,newconfig,'rev2');replace(binding,newrecordraw,'rev2')
 changed=conn.execute("UPDATE runs SET record=? WHERE digest=? AND run_id=? AND status='UNVERIFIED' AND record=?",
 (newrecordraw,SELECTED,RUN,oldrecordraw)).rowcount;need(changed==1,'CONDITIONAL_RECORD_UPDATE')
 conn.commit();committed=True
except BaseException:
 conn.rollback()
 # A commit can succeed before returning an error. Observe durable DB state;
 # an uncertain/foreign value must never cause files to be overwritten.
 actual_state=commit_state(conn,oldrecordraw,newrecordraw,row[2],SELECTED)
 if actual_state=='OLD':
  need(config.read_bytes()in(oldconfig,newconfig)and binding.read_bytes()in(oldbinding,newrecordraw),'FOREIGN_CHANGE_DURING_ROLLBACK')
  if config.read_bytes()!=oldconfig:replace(config,oldconfig,'rev2_rollback')
  if binding.read_bytes()!=oldbinding:replace(binding,oldbinding,'rev2_rollback')
 elif actual_state=='NEW':
  need(config.read_bytes()==newconfig and binding.read_bytes()==newrecordraw,'COMMITTED_THREE_PART_RECONCILE_REQUIRED')
 else:
  raise RuntimeError('UNKNOWN_DB_COMMIT_STATE_NO_FILE_OVERWRITE')
 raise
finally:conn.close()
with consumer.connect()as c:
 actual=c.execute('SELECT record,status,prepared_at FROM runs WHERE digest=?',(SELECTED,)).fetchone()
need(actual==(newrecordraw,'UNVERIFIED',row[2]),'DB_READBACK_MISMATCH')
need(digest(config.read_bytes())==NEW and json.loads(binding.read_bytes())==newrecord,'FINAL_THREE_PART_BINDING')
consumer._authoritative(newrecord)
# Release only the precise policy owned by the now stopped failed attempt.
supervisor=NativeSupervisor(consumer,NativeLimits(**cfg['limits']));supervisor._firewall();restored=[]
for binary,chain in(('/usr/sbin/iptables','QF_R36_PAPER_4'),('/usr/sbin/ip6tables','QF_R36_PAPER_6')):
 for args in(('-D','OUTPUT','-m','owner','--uid-owner','65532','-j',chain),('-F',chain),('-X',chain)):
  command([binary,'-w','5',*args])
 current=command([binary,'-w','5','-S','OUTPUT']).encode()
 before=EVENT/'r36-native-plan-preflight-r4-833f91e9ef15da4a9e9c42b986d58e8a'/(Path(binary).name+'.OUTPUT.before')
 restored.append({'chain':chain,'original_output_exact_restored':current==before.read_bytes()})
receipt=dict(intent,completed_at=stamp(),revision=2,status='UNVERIFIED',three_part_readback=True,
 config_bytes=len(newconfig),binding_sha256=digest(newrecordraw),schema_errors=0,own_policy_cleanup=restored,
 strategy_started=False,old_accounting_not_rewritten=True,next='fresh same-package preflight then native resume')
save(evidence/'FINAL_RECEIPT.json',receipt)
print(json.dumps({'evidence':str(evidence),**receipt},sort_keys=True))
