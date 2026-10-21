"""Fixed Main API/plain startup group; no generic path or command interface.

Default preflight writes nothing. apply protects all three original Source
preimages and CASes API/plain together before the separately reviewed TLS cut.
recover is explicit, refuses a healthy new TLS, preserves ledgers/credentials.
"""
from pathlib import Path
import datetime,hashlib,http.client,json,os,stat,subprocess,sys,time,urllib.request
ROOT=Path('/opt/quant-fabric');PUBLIC=ROOT/'04_reports/r19-owned-v2-lifecycle-r6-Source-20261021-r7'
GROUP=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/takeover-20261016/mandate-r19-20261020-r1/Root101-owned-v2-Source-startup-group-lifecycle-r6-r7'
TLS_RECEIPT=GROUP.parent/'Root101-owned-v2-original-TLS-only-canary-lifecycle-r6-r7-tls'
OPERATOR_SHA='7427ba645c5198f6e41c7cd7ed6075b880dcc7a1ca0886be809f8fa41f003676'
OLD={'API':('06_services/cloud-hub-api/main.py',235954,'57e4be7f844a98661708aa3bd7411c5ec3e07670adbe376e05c963656275b413',0o644),
 'plain':('06_services/cloud-hub-api/run.sh',1446,'1688592657f20879814753168c7234ba48e9f04588a40e1d073aa88998723dc5',0o755),
 'TLS':('06_services/cloud-hub-api/run-tls.sh',1552,'80e1d95377915805db67f162f1e2de7e5b9420569952a6c6b74a149ed384c781',0o755)}
NEW={'API':('candidate-api-main.py',277265,'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'),
 'plain':('run-plain-next-start.sh',1446,'d7bb440e9a31fe2b49741d17991c9b4d5560c520764117f7e21a95c01b4fa868'),
 'TLS':('run-tls-next-start.sh',1552,'a2e80dc189b97768eff43dd0458cec481cc7e2b47b5333054e74cbeda37d73df')}
def need(v,k):
 if not v:raise RuntimeError('fixed_Source_group:'+k)
def sha(b):return hashlib.sha256(b).hexdigest()
def enc(v):return (json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def operator():
 p=PUBLIC/'root_original_TLS_only_rollout.Source.py';need(p.resolve(strict=True)==p,'OPERATOR_ALIAS')
 s=p.lstat();need(stat.S_ISREG(s.st_mode)and s.st_uid==0 and not s.st_mode&0o022 and s.st_nlink==1 and s.st_size==21855,'OPERATOR_PROTECTION')
 raw=p.read_bytes();need(len(raw)==21855 and sha(raw)==OPERATOR_SHA,'OPERATOR_WHOLE')
 ns={'__name__':'_fixed_original_TLS_operator','__file__':str(p)};exec(compile(raw,str(p),'exec',dont_inherit=True),ns)
 ns['read'](p,OPERATOR_SHA,21855);return ns
def current_units(h,old_TLS=True):
 rows={name:h['unit'](unit)for name,unit in [('plain','cloud-hub-api.service'),('TLS','cloud-hub-api-tls.service'),('mux','cloud-hub-worker-transport-mux.service')]}
 for name,pid in [('plain',1794531),('mux',982)]+([('TLS',1893227)]if old_TLS else []):
  need(rows[name]['active']and rows[name]['pid']==pid,'PRESERVED_PROCESS_CHANGED:'+name)
 return rows,h['fixed_original_daemon_cut']()
def source_CAS(h,path,raw,oldpin,oldsize,mode,label):
 _,identity=h['read'](path,oldpin,oldsize,mode=mode)
 temp=path.with_name('.'+path.name+'.r19-owned-v2-fixed-group-'+label+'.tmp')
 h['physical'](temp,missing=True);need(not os.path.lexists(temp),'TEMP_EXISTS')
 fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,'wb')as f:f.write(raw);f.flush();os.fchown(f.fileno(),0,0);os.fchmod(f.fileno(),mode);os.fsync(f.fileno())
 h['read'](temp,sha(raw),len(raw),mode=mode)
 _,fresh=h['read'](path,oldpin,oldsize,mode=mode);need(fresh==identity,'CAS_TARGET_CHANGED')
 os.replace(temp,path);h['dirsync'](path.parent);h['read'](path,sha(raw),len(raw),mode=mode)
def preserve(h,before,originals):
 h['physical'](GROUP,missing=True);need(not os.path.lexists(GROUP),'GROUP_ALREADY_ATTEMPTED_NO_RETRY')
 GROUP.mkdir(mode=0o700);h['frozen'](GROUP/'INTENT.json',enc(before))
 for key,raw in originals.items():h['frozen'](GROUP/('before-'+key),raw)
def restore_group(h,*,label):
 for key,(rel,size,pin,mode)in OLD.items():
  raw,_=h['read'](ROOT/rel,mode=mode);actual=sha(raw)
  need(actual in {pin,NEW[key][2]},'UNOWNED_CHANGE_NO_RESTORE:'+key)
 for key in ('API','plain','TLS'):
  rel,size,pin,mode=OLD[key];before,_=h['read'](GROUP/('before-'+key),pin,size,mode=0o600)
  raw,_=h['read'](ROOT/rel,mode=mode)
  if sha(raw)!=pin:source_CAS(h,ROOT/rel,before,NEW[key][2],NEW[key][1],mode,label+'-'+key)
def main():
 need(os.geteuid()==0 and sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment and sys.dont_write_bytecode,'ROOT_ISOLATED')
 need(len(sys.argv)==2 and sys.argv[1]in {'preflight','apply','recover'},'FIXED_OPERATION')
 action=sys.argv[1];os.umask(0o077);h=operator()
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}));u='http://100.100.100.200/latest/meta-data/'
 host={k:op.open(u+k,timeout=3).read(256).decode().strip()for k in ('instance-id','region-id','eipv4')}
 need(host=={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'},'WRONG_ECS')
 if action=='recover':
  intent=json.loads(h['read'](GROUP/'INTENT.json',mode=0o600)[0]);need(intent['schema']=='fixed_API_plain_Source_group_intent_v1','GROUP_INTENT')
  units,daemon=current_units(h,old_TLS=False);need(daemon==intent['daemon_cut'],'DAEMON_CHANGED')
  need(all(enc(h['unit_definition_identity'](v))==enc(intent['unit_definitions'][k])for k,v in units.items()),'ORIGINAL_UNIT_DEFINITION_CHANGED')
  need(not (GROUP/'RECOVERY_INTENT.json').exists(),'RECOVERY_ALREADY_ATTEMPTED')
  # A new healthy process must never be rolled back from a stale failure file.
  tls=units['TLS'];old_live=tls['active']and tls['pid']==1893227
  expected=(GROUP/'before-TLS')if old_live else PUBLIC/NEW['TLS'][0]
  if tls['active']:h['process_matches'](tls,h['read'](expected)[0])
  health_ok=False
  try:h['health'](18443);health_ok=True
  except (OSError,ValueError,RuntimeError,http.client.HTTPException):pass
  if not health_ok:
   time.sleep(0.2)
   try:h['health'](18443);health_ok=True
   except (OSError,ValueError,RuntimeError,http.client.HTTPException):pass
  need(not (tls['active']and not old_live and health_ok),'HEALTHY_NEW_TLS_REFUSES_ROLLBACK')
  if not old_live:
   result=json.loads(h['read'](TLS_RECEIPT/'RESULT.json',mode=0o600)[0])
   need(result.get('status')=='ROLLOUT_HOLD_RECONCILE_THIS_ATTEMPT_NO_AUTO_RETRY_OR_ROLLBACK'and result.get('error')is not None,'ACTUAL_TLS_FAILURE_RECEIPT_REQUIRED')
   need(not health_ok,'TLS_HEALTH_UNKNOWN_OR_POSITIVE_REFUSES_RECOVERY')
  h['frozen'](GROUP/'RECOVERY_INTENT.json',enc(dict(utc=now(),actual_TLS=h['public_unit'](tls),old_live=old_live,host=host)))
  stopped=False
  if not (old_live and health_ok):
   # Stop only the actual failed, known original TLS unit. A manual stop
   # prevents automatic-restart races while restoring its three Source files.
   fresh=h['unit']('cloud-hub-api-tls.service');need(fresh['pid']==tls['pid']and fresh['active']==tls['active'],'TLS_CHANGED_BEFORE_RECOVERY_STOP')
   r=subprocess.run(['/usr/bin/systemctl','stop','cloud-hub-api-tls.service'],capture_output=True,timeout=8)
   need(r.returncode==0,'RECOVERY_STOP_UNKNOWN_RECONCILE_NO_RETRY')
   fresh=h['unit']('cloud-hub-api-tls.service');need(not fresh['active']and fresh['pid']==0,'RECOVERY_STOP_INCOMPLETE')
   stopped=True
  restore_group(h,label='restore')
  restarted=False
  if not (old_live and health_ok):
   fresh=h['unit']('cloud-hub-api-tls.service');need(stopped and not fresh['active']and fresh['pid']==0,'TLS_CHANGED_BEFORE_RECOVERY_START')
   r=subprocess.run(['/usr/bin/systemctl','start','--no-block','cloud-hub-api-tls.service'],capture_output=True,timeout=8)
   need(r.returncode==0,'RECOVERY_RESTART_UNKNOWN_RECONCILE_NO_RETRY');restarted=True
   deadline=time.monotonic()+30
   while True:
    current_units(h,old_TLS=False)
    try:
     h['process_matches'](h['unit']('cloud-hub-api-tls.service'),h['read'](GROUP/'before-TLS')[0]);h['health'](18443);break
    except (OSError,ValueError,RuntimeError,http.client.HTTPException):
     need(time.monotonic()<deadline,'RECOVERY_HEALTH_INCOMPLETE');time.sleep(1)
  out=dict(status='ORIGINAL_THREE_CONFIG_PREIMAGE_RESTORED',at=now(),TLS_recovery_restart=restarted,ledger_or_credential_restored=False)
  h['frozen'](GROUP/'RECOVERY_RESULT.json',enc(out));print(json.dumps(out,sort_keys=True));return
 units,daemon=current_units(h);originals={}
 for key,(rel,size,pin,mode)in OLD.items():originals[key]=h['read'](ROOT/rel,pin,size,mode=mode)[0]
 for key in ('TLS','plain'):h['process_matches'](units[key],originals[key])
 candidates={key:h['read'](PUBLIC/name,pin,size)[0]for key,(name,size,pin)in NEW.items()}
 binding=json.loads(h['read'](PUBLIC/'TLS-binding.json')[0]);base=ROOT/binding['run_base']
 profile=json.loads(h['read'](base/'profile.json','8cdbfcadeab107494f8a044d48f8fd6892b8c9a3254758d06daca77bffa04790',26398)[0])
 need({k:len(v)for k,v in profile['profiles'].items()}=={'control':35,'material':32,'result':34},'FIXED101_ROLES')
 total=0
 for name,pin in {n:s for group in profile['profiles'].values()for n,s in group.items()}.items():
  total+=len(h['read'](base/'runtime'/name,pin)[0]);need(total<=4194304,'SOURCE4MiB')
 definitions={k:h['unit_definition_identity'](v)for k,v in units.items()}
 before=dict(schema='fixed_API_plain_Source_group_intent_v1',at=now(),host=host,daemon_cut=daemon,units={k:h['public_unit'](v)for k,v in units.items()},unit_definitions=definitions,
  preimages={k:dict(path=v[0],bytes=v[1],sha256=v[2],mode=v[3])for k,v in OLD.items()},physical_source_only=True,service_restart_requested=False)
 if action=='preflight':print(json.dumps(dict(before,status='READ_ONLY_GROUP_PREFLIGHT_NOT_APPLIED'),sort_keys=True));return
 preserve(h,before,originals);changed=[]
 try:
  for key in ('API','plain'):
   fresh,_=current_units(h);need(all(h['unit_definition_identity'](v)==definitions[k]for k,v in fresh.items()),'UNIT_DEFINITION_CHANGED_DURING_GROUP')
   rel,size,pin,mode=OLD[key];source_CAS(h,ROOT/rel,candidates[key],pin,size,mode,'apply-'+key);changed.append(key)
  need(current_units(h)[1]==daemon,'DAEMON_CHANGED_DURING_GROUP');h['verify_RUN'](binding)
 except Exception as error:
  outcome='GROUP_FAILED_UNKNOWN_HOLD_RECONCILE';restored=False
  try:
   need(current_units(h)[1]==daemon,'DAEMON_CHANGED_BEFORE_PRE_RESTART_RESTORE');restore_group(h,label='pre-restart-restore');restored=True;outcome='GROUP_FAILED_OLD_SOURCE_RESTORED_NO_RESTART'
  except Exception:pass
  result=dict(status=outcome,at=now(),error_class=type(error).__name__,Source_restored=restored,changed=changed,service_restart_requested=False)
  h['frozen'](GROUP/'RESULT.json',enc(result));print(json.dumps(result,sort_keys=True));raise SystemExit(2)
 out=dict(status='API_AND_PLAIN_NEXT_START_SOURCE_READY_TLS_CUT_PENDING',at=now(),new_API_physical=True,new_plain_physical=True,
  TLS_startup_unchanged=True,all_current_processes_old=True,service_restart_requested=False,no_grant_or_ledger_or_credential_write=True)
 h['frozen'](GROUP/'RESULT.json',enc(out));print(json.dumps(out,sort_keys=True))
if __name__=='__main__':main()
