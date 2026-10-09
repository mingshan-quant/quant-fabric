#!/usr/bin/env python3
"""Bounded R4 phase entry. Main owns persistent ingress freeze and service control.

check is read-only except an own report. Other phases NEVER stop/start services,
edit cron, send messages, call models, or release Main's persistent ingress gate.
"""
import argparse,fcntl,hashlib,json,os,signal,stat,subprocess,sys,time,tempfile
from pathlib import Path

ASSET_DIR=Path(__file__).resolve().parent
B=ASSET_DIR.parents[1] if ASSET_DIR.name in ('window-W1','window-W2','window-W3') else ASSET_DIR
H=Path('/opt/quant-fabric/09_configs/hermes')
ROOT=Path('/opt/quant-fabric')
UNITS=('hermes-gateway-cloud-hub.service','hermes-dashboard-cloud-hub.service','quant-fabric-google-oauth-receiver.service')
FENCE=Path('/tmp/quant_fabric_qq_soul_healthcheck.lock')
PY='/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
LOCKS=(Path('/run/lock/quant-fabric-daily-report-v6.lock'),ROOT/'14_ledgers/.canonical_delivery_notification_dispatch.lock',ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/native-publication/publication-writer.lock')
CONSUMERS=(ROOT/'10_scripts/qq_soul_healthcheck.py',ROOT/'10_scripts/hermes_qq_patch_guard.py',ROOT/'10_scripts/hermes_gateway_cloud_hub_run.sh',ROOT/'10_scripts/canonical_delivery_notification_dispatch.py',ROOT/'10_scripts/qf_knowledge_publication/consumer.py',ROOT/'10_scripts/qf_knowledge_publication/native_backend.py',Path('/etc/systemd/system/hermes-dashboard-cloud-hub.service'))
KNOWN_ALIAS={str(ROOT/'10_scripts/canonical_delivery_notification_dispatch.py'):{
    'link_text':'../09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py',
    'physical_target':str(H/'scripts/canonical_delivery_notification_dispatch.py')}}

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def durable_receipt(path,out,event):
    out.setdefault('events',[]).append({'event':event,'epoch':time.time()})
    out['stage']=event
    fd,tmp=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:json.dump(out,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def confirm_driver_phase(phase,journal):
    expected={'snapshot':'SNAPSHOT_READY','cutover':'COMMITTED_SERVICE_STILL_STOPPED','restore':'RESTORED_SERVICE_STILL_STOPPED'}
    if journal.get('phase')!=expected[phase]:raise RuntimeError('DRIVER_EXIT_WITHOUT_EXPECTED_DURABLE_PHASE')
def readcmd(args):return subprocess.check_output(args,text=True,timeout=15).strip()
def error_record(stage,exc):
    return {'stage':stage,'type':type(exc).__name__,'message':str(exc)}
def cleanup_child(proc,pidfd,term_seconds=2.0,kill_seconds=2.0):
    """Signal only our pidfd-bound child; never a recycled PID or process group."""
    result={'pid':proc.pid,'signal_scope':'OWNED_PIDFD_LEADER_ONLY','signals':[],
            'errors':[],'reaped':False,'held':False,'descendants_proven_absent':False}
    if proc.returncode is not None:
        result.update(reaped=True,returncode=proc.returncode,status='OWN_CHILD_ALREADY_REAPED_KEEP_MAIN_FENCE')
        return result
    deadline=time.monotonic()+term_seconds+kill_seconds
    for signum,seconds in ((signal.SIGTERM,term_seconds),(signal.SIGKILL,kill_seconds)):
        if pidfd is None:
            result['errors'].append({'stage':'signal','type':'NoOwnedPidfd','message':'NO_SIGNAL_WITHOUT_BOUND_CHILD_HANDLE'})
        else:
            try:
                signal.pidfd_send_signal(pidfd,signum)
                result['signals'].append({'signal':int(signum),'status':'SENT'})
            except BaseException as exc:
                result['errors'].append(error_record('signal_'+str(int(signum)),exc))
        remaining=min(seconds,max(0.0,deadline-time.monotonic()))
        if remaining<=0:break
        try:
            result['returncode']=proc.wait(timeout=remaining)
            result['reaped']=True
            break
        except BaseException as exc:
            result['errors'].append(error_record('wait_'+str(int(signum)),exc))
    result['held']=not result['reaped']
    result['status']='HELD_NATIVE_CHILD_NOT_REAPED' if result['held'] else 'OWN_CHILD_REAPED_KEEP_MAIN_FENCE'
    return result
def preserve_receipt(path,out,event,primary):
    try:durable_receipt(path,out,event)
    except BaseException as exc:
        out.setdefault('cleanup_errors',[]).append(error_record('receipt_'+event,exc))
        if primary is None:raise
def fail_window(path,out,primary,proc,pidfd):
    # Persist the primary failure before cleanup can itself fail or be interrupted.
    out.update(phase_sequence_passed=False,error=str(primary),primary_error=error_record('window',primary))
    out.setdefault('cleanup_errors',[])
    preserve_receipt(path,out,'FAILED_KEEP_STOPPED',primary)
    if proc is not None:
        try:
            result=cleanup_child(proc,pidfd)
        except BaseException as exc:
            result={'pid':proc.pid,'reaped':False,'held':True,'status':'HELD_CLEANUP_INTERRUPTED',
                    'errors':[error_record('cleanup_child',exc)]}
        out['native_cleanup']=result
        out['cleanup_errors'].extend(result['errors'])
        out['held_native_child']=result['held']
    event='HELD_NATIVE_CHILD_NOT_REAPED' if out.get('held_native_child') else 'FAILED_CLEANUP_RECORDED_KEEP_STOPPED'
    preserve_receipt(path,out,event,primary)
def cron_active(text,needle):
    return [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#') and needle in line]
def stat_identity(s):
    return (s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def verify_alias(name,expected,binding):
    known=KNOWN_ALIAS.get(name)
    if not known or any(binding.get(k)!=v for k,v in known.items()):raise RuntimeError('ALIAS_BINDING_NOT_ALLOWED:'+name)
    if binding.get('sha256')!=expected:raise RuntimeError('ALIAS_HASH_BINDING_MISMATCH:'+name)
    p=Path(name);target=Path(known['physical_target'])
    # Neither lexical parent may be redirected outside the exact reviewed tree.
    if p.parent.resolve(strict=True)!=p.parent or target.parent.resolve(strict=True)!=target.parent:
        raise RuntimeError('ALIAS_DIRECTORY_ESCAPE:'+name)
    link_stat=p.lstat()
    if not stat.S_ISLNK(link_stat.st_mode) or os.readlink(p)!=known['link_text'] or p.resolve(strict=True)!=target:
        raise RuntimeError('ALIAS_LINK_DRIFT:'+name)
    fd=os.open(target,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        before=os.fstat(fd)
        identity={'kind':'regular-file','mode':stat.S_IMODE(before.st_mode),'uid':before.st_uid,'gid':before.st_gid,'nlink':before.st_nlink}
        if not stat.S_ISREG(before.st_mode) or binding.get('target_identity')!=identity:
            raise RuntimeError('ALIAS_TARGET_IDENTITY_DRIFT:'+name)
        h=hashlib.sha256()
        while True:
            chunk=os.read(fd,65536)
            if not chunk:break
            h.update(chunk)
        if h.hexdigest()!=expected or stat_identity(os.fstat(fd))!=stat_identity(before) or stat_identity(target.lstat())!=stat_identity(before):
            raise RuntimeError('ALIAS_TARGET_HASH_OR_GENERATION_DRIFT:'+name)
        if stat_identity(p.lstat())!=stat_identity(link_stat) or os.readlink(p)!=known['link_text'] or p.parent.resolve(strict=True)!=p.parent or target.parent.resolve(strict=True)!=target.parent:
            raise RuntimeError('ALIAS_CHANGED_DURING_VERIFICATION:'+name)
    finally:os.close(fd)
def verify_files(rows,aliases=None):
    if not rows:raise RuntimeError('EMPTY_IDENTITY_SET')
    aliases=aliases or {}
    if not set(aliases).issubset(rows) or not set(aliases).issubset(KNOWN_ALIAS):raise RuntimeError('UNKNOWN_ALIAS_BINDING')
    for name,expected in rows.items():
        if name in KNOWN_ALIAS and name not in aliases:raise RuntimeError('ALIAS_BINDING_REQUIRED:'+name)
        if name in aliases:
            verify_alias(name,expected,aliases[name]);continue
        p=Path(name)
        if not p.is_absolute() or p.is_symlink() or p.parent.resolve(strict=True)!=p.parent or not p.is_file() or digest(p)!=expected:
            raise RuntimeError('IDENTITY_DRIFT:'+name)
def holders():
    result=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or int(proc.name)==os.getpid():continue
        try:
            for fd in (proc/'fd').iterdir():
                try:target=os.readlink(fd)
                except FileNotFoundError:continue
                if target==str(H) or target.startswith(str(H)+'/'):
                    result.append({'pid':int(proc.name),'fd':fd.name,'path':target})
        except FileNotFoundError:continue
        except PermissionError:raise RuntimeError('UNINSPECTABLE_PROCESS:'+proc.name)
    return result
def processes_to_drain():
    # Fixed consumer names, not a transitive search or credential-bearing argv export.
    needles=('qq_soul_healthcheck.py','google_oauth_loopback_receiver.py','google_api.py','gws_bridge.py','oauth_prepare_google_drive.py','land_google_client_secret.py','cron_registry_purifier.py','model_actual_usage_reconciler.py')
    result=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or int(proc.name)==os.getpid():continue
        try:data=(proc/'cmdline').read_bytes()
        except FileNotFoundError:continue
        except PermissionError:raise RuntimeError('UNINSPECTABLE_PROCESS:'+proc.name)
        found=[n for n in needles if n.encode() in data]
        if found:result.append({'pid':int(proc.name),'consumers':found})
    return result
def audit():
    services={u:dict(line.split('=',1) for line in readcmd(['systemctl','show',u,'-p','ActiveState','-p','MainPID','-p','ControlGroup']).splitlines()) for u in UNITS}
    cron=readcmd(['crontab','-l'])
    return {'services':services,'active_health_cron':bool(cron_active(cron,'qq_soul_healthcheck.py')),'active_daily_cron':bool(cron_active(cron,'daily_report.sh')),'holders':holders(),'inflight_consumers':processes_to_drain(),'production_pointer':str((ROOT/'06_services/hermes/hermes-agent').resolve())}
def require_quiet(state):
    if state['active_health_cron']:raise RuntimeError('PERSISTENT_HEALTH_CRON_FREEZE_REQUIRED')
    if state['active_daily_cron']:raise RuntimeError('PERSISTENT_DAILY_CRON_FREEZE_REQUIRED')
    if state['holders'] or state['inflight_consumers']:raise RuntimeError('INFLIGHT_HOME_CONSUMER')
    for unit,row in state['services'].items():
        if row['MainPID']!='0' or row['ActiveState'] not in ('inactive','failed'):raise RuntimeError('SERVICE_NOT_STOPPED:'+unit)
        cg=row.get('ControlGroup') or '/system.slice/'+unit
        if cg:
            for base in ('/sys/fs/cgroup','/sys/fs/cgroup/systemd'):
                p=Path(base+cg)/'cgroup.procs'
                if p.exists() and p.read_text().strip():raise RuntimeError('SURVIVING_CGROUP:'+unit)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('phase',choices=['check','snapshot','cutover','restore','snapshot-cutover','snapshot-cutover-restore']);ap.add_argument('--review',type=Path);ap.add_argument('--window',type=Path);ap.add_argument('--seconds',type=int,default=600);ap.add_argument('--execute',action='store_true');a=ap.parse_args()
    if '/04_reports/' not in str(B) or B.name!='hermes-upgrade-candidate' or os.geteuid()!=0:raise RuntimeError('EXACT_OWN_HUB_ROOT_REQUIRED')
    if not 30<=a.seconds<=900:raise RuntimeError('BOUND_REQUIRED_30_TO_900_SECONDS')
    fixed=json.loads((B/'revisions/R4/FIXED_IDENTITY.json').read_text())
    verify_files({str(B/'revisions/R4'/n):v['sha256'] for n,v in fixed['files'].items()})
    state=audit()
    if a.phase=='check':print(json.dumps(state,indent=2));return
    if not a.execute or not a.review or not a.window:raise RuntimeError('EXPLICIT_MAIN_WINDOW_FILES_REQUIRED')
    permit=json.loads(a.window.read_text());review=json.loads(a.review.read_text())
    if permit.get('scope')!='MAIN_COORDINATED_HERMES_R4_PHASE' or not permit.get('main_identity') or not permit.get('evidence'):raise RuntimeError('MAIN_WINDOW_SCOPE_REQUIRED')
    if permit.get('entry_sha256')!=digest(Path(__file__)) or permit.get('driver_manifest_sha256')!=digest(B/'revisions/R4/FIXED_IDENTITY.json'):raise RuntimeError('WINDOW_CODE_IDENTITY_DRIFT')
    if permit.get('review_sha256')!=digest(a.review) or time.time()>permit.get('expires_epoch',0):raise RuntimeError('WINDOW_REVIEW_EXPIRED_OR_CHANGED')
    named={'google_api.py','gws_bridge.py','oauth_prepare_google_drive.py','land_google_client_secret.py','cron_registry_purifier.py','canonical_delivery_notification_dispatch.py','qf_knowledge_publication.consumer.tick','model_actual_usage_reconciler.py'}
    if not named.issubset(permit.get('named_manual_entrypoints_paused',[])):raise RuntimeError('NAMED_MANUAL_ENTRYPOINTS_NOT_PAUSED')
    verify_files(permit['consumer_sha256'],permit.get('consumer_aliases'))
    if not {str(p) for p in CONSUMERS}.issubset(permit['consumer_sha256']):raise RuntimeError('INCOMPLETE_CONSUMER_IDENTITY_SET')
    if 'cutover' in a.phase and permit.get('consumer_handoff')!='DUAL_GENERATION_BINDINGS_VERIFIED':raise RuntimeError('CONSUMER_HANDOFF_NOT_VERIFIED')
    require_quiet(state)
    if FENCE.is_symlink() or not FENCE.is_file() or time.time()-FENCE.stat().st_mtime>60:raise RuntimeError('MAIN_FENCE_NOT_FRESH')
    pid=int(FENCE.read_text().strip())
    if pid!=review.get('maintenance_pid') or not Path('/proc',str(pid)).is_dir():raise RuntimeError('MAIN_FENCE_OWNER_NOT_ALIVE')
    if pid==os.getpid():raise RuntimeError('MAIN_MUST_OWN_PERSISTENT_FENCE')
    logs=B/'window-runs';logs.mkdir(exist_ok=True);stamp=str(time.time_ns());receipt=logs/(stamp+'.json')
    def interrupted(signum,frame):raise RuntimeError('WINDOW_INTERRUPTED_KEEP_STOPPED')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    fds=[];proc=None;pidfd=None;primary=None;t=time.monotonic();out={'phase':a.phase,'services_controlled':False,'services_started_observed':False,'whole_upgrade_accepted':False,'paid_gate_required':False,'state_before':state,'entry_pid':os.getpid(),'entry_sha256':digest(Path(__file__))}
    durable_receipt(receipt,out,'PREPARED')
    try:
        facts=json.loads((B/'final-install.json').read_text());selection=Path(facts['selection_file']).parent
        for path in (*LOCKS,selection/'.install.lock'):
            fd=os.open(path,os.O_RDWR|os.O_NOFOLLOW);fds.append(fd);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (selection/'publication.json').exists():raise RuntimeError('PENDING_PM_PUBLICATION')
        require_quiet(audit());verify_files(permit['consumer_sha256'],permit.get('consumer_aliases'))
        out['maintenance_pid']=pid;out['held_lock_paths']=[str(p) for p in (*LOCKS,selection/'.install.lock')]
        durable_receipt(receipt,out,'ACTUAL_FENCE_VERIFIED')
        out['completed_phases']=[]
        for phase in a.phase.split('-'):
            if time.monotonic()-t>a.seconds:raise RuntimeError('PHASE_DEADLINE_KEEP_STOPPED')
            durable_receipt(receipt,out,phase.upper()+'_RUNNING')
            with (logs/(stamp+'-'+phase+'.log')).open('xb') as log:
                proc=subprocess.Popen([PY,'-B',str(B/'revisions/R4/main_transaction.py'),phase,'--execute','--review',str(a.review)],stdout=log,stderr=log,start_new_session=True)
                out['native_child']={'pid':proc.pid,'pgid':proc.pid,'phase':phase,'started_epoch':time.time(),
                    'pidfd_bound':False,'signal_scope':'OWNED_PIDFD_LEADER_ONLY'}
                try:out['native_child']['starttime_ticks']=int(Path('/proc',str(proc.pid),'stat').read_text().rsplit(')',1)[1].split()[19])
                except (OSError,ValueError,IndexError):out['native_child']['starttime_ticks']=None
                with (logs/(stamp+'-'+phase+'.pid.json')).open('x') as pidfile:
                    json.dump(out['native_child'],pidfile);pidfile.flush();os.fsync(pidfile.fileno())
                # Popen's child is not polled/reaped before binding its kernel handle.
                pidfd=os.pidfd_open(proc.pid,0)
                out['native_child']['pidfd_bound']=True
                durable_receipt(receipt,out,phase.upper()+'_CHILD_PIDFD_BOUND')
                while proc.poll() is None:
                    if time.monotonic()-t>a.seconds:raise RuntimeError('PHASE_DEADLINE_KEEP_STOPPED')
                    if not Path('/proc',str(pid)).is_dir() or not FENCE.is_file() or FENCE.is_symlink() or FENCE.read_text().strip()!=str(pid) or time.time()-FENCE.stat().st_mtime>60:raise RuntimeError('MAIN_FENCE_LOST_KEEP_STOPPED')
                    # The child and its shadow hold files legitimately; R4 checks others.
                    cron=readcmd(['crontab','-l'])
                    if cron_active(cron,'qq_soul_healthcheck.py') or cron_active(cron,'daily_report.sh'):raise RuntimeError('FROZEN_CRON_SOURCE_REENABLED')
                    time.sleep(2)
                out['returncode']=proc.returncode
                os.close(pidfd);pidfd=None
                if proc.returncode:raise RuntimeError('DRIVER_PHASE_FAILED_KEEP_STOPPED')
                journal_path=B/'production-transaction-R2/journal.json'
                journal=json.loads(journal_path.read_text());confirm_driver_phase(phase,journal)
                out['driver_journal']={'path':str(journal_path),'sha256':digest(journal_path),'phase':journal['phase'],'transaction_id':journal['id']}
                out['completed_phases'].append(phase)
                durable_receipt(receipt,out,phase.upper()+'_CONFIRMED_SERVICE_STILL_STOPPED')
        out['phase_sequence_passed']=True
    except BaseException as exc:
        primary=exc
        try:fail_window(receipt,out,exc,proc,pidfd)
        except BaseException as cleanup_exc:
            out.update(phase_sequence_passed=False,error=str(exc),primary_error=error_record('window',exc),held_native_child=proc is not None)
            out.setdefault('cleanup_errors',[]).append(error_record('failure_boundary',cleanup_exc))
            preserve_receipt(receipt,out,'FAILED_CLEANUP_INTERRUPTED_KEEP_STOPPED',exc)
        raise
    finally:
        out['seconds']=time.monotonic()-t
        out['next']='KEEP_MAIN_INGRESS_FROZEN_AND_SERVICES_STOPPED; inspect native .pid.json, receipt native_child/native_cleanup and actual R4 journal; reconcile child/descendants before any next phase; NO_DIRECT_RERUN'
        for fd in ([pidfd] if pidfd is not None else [])+list(reversed(fds)):
            try:os.close(fd)
            except BaseException as exc:
                out.setdefault('cleanup_errors',[]).append(error_record('close_fd',exc))
        event='WINDOW_EXIT_HELD_NATIVE_CHILD_NOT_REAPED' if out.get('held_native_child') else 'WINDOW_EXIT_SERVICE_START_NOT_PERFORMED'
        preserve_receipt(receipt,out,event,primary)
        try:print(str(receipt))
        except BaseException:
            if primary is None:raise
if __name__=='__main__':main()
