#!/usr/bin/env python3
"""R2: shadow migration, fixed target generation, CAS promotion and recovery.

Main owns maintenance and service control. This program never starts/stops a
service and never promotes a freshly observed, previously unknown generation.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
import shutil

ASSETS=Path(__file__).resolve().parent
sys.path.insert(0,str(ASSETS))
import store_r2 as store
B=ASSETS.parents[1]
EXPECTED=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate')
HOME=Path('/opt/quant-fabric/09_configs/hermes')
POINTER=Path('/opt/quant-fabric/06_services/hermes/hermes-agent')
OLD=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.5-f97608f178d1-20260927-staged')
WRAPPER=Path('/opt/quant-fabric/10_scripts/hermes_gateway_cloud_hub_run.sh')
FENCE=Path('/tmp/quant_fabric_qq_soul_healthcheck.lock')
TX=B/'production-transaction-R2'
SERVICE='hermes-gateway-cloud-hub.service'

def command(args):
    return subprocess.run(args,check=True,text=True,capture_output=True,timeout=20).stdout.strip()

def atomic_bytes(path,data,mode):
    temp=path.with_name(path.name+'.r2-'+uuid.uuid4().hex)
    with temp.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
    temp.chmod(mode);temp.replace(path);store.fsync_dir(path.parent)

def atomic_link(path,target,transaction_id):
    temp=path.with_name(path.name+'.r2-'+transaction_id)
    if temp.exists() or temp.is_symlink():
        if not temp.is_symlink() or os.readlink(temp)!=str(target):
            raise RuntimeError('UNKNOWN_POINTER_TEMP_REFUSE')
    else:temp.symlink_to(target,target_is_directory=True)
    temp.replace(path);store.fsync_dir(path.parent)

def reject_ambient():
    for key in ('HERMES_RUNTIME_DIR','HERMES_INSTALL_ROOT','PYTHONHOME','PYTHONPATH','VIRTUAL_ENV'):
        if os.environ.get(key):raise RuntimeError('AMBIENT_RUNTIME_OVERRIDE_'+key)

def tree_identity(root,*,source=False):
    root=Path(root)
    if root.resolve()!=root.absolute() or not root.is_dir():raise RuntimeError('NONCANONICAL_CLOSURE_ROOT')
    entries={}
    for directory,dirs,names in os.walk(root,followlinks=False):
        directory=Path(directory)
        dirs[:]=[x for x in dirs if x not in ('.git','__pycache__') and not (source and x=='.hermes')]
        for name in list(dirs):
            link=directory/name
            if link.is_symlink():
                target=link.resolve(strict=True)
                if not target.is_relative_to(root) or any(x in ('.git','__pycache__') for x in target.relative_to(root).parts):
                    raise RuntimeError('EXTERNAL_OR_EXCLUDED_CLOSURE_DIRECTORY_SYMLINK')
                if source and '.hermes' in target.relative_to(root).parts:
                    raise RuntimeError('EXCLUDED_SOURCE_DIRECTORY_SYMLINK')
                entries[str(link.relative_to(root))]={'directory_symlink':os.readlink(link),'target':str(target)}
                dirs.remove(name)
        for name in names:
            path=directory/name
            rel=str(path.relative_to(root))
            if source and not (name.endswith('.py') or rel in ('pyproject.toml','uv.lock','pm/lock.json')):continue
            if path.is_symlink():
                target=path.resolve(strict=True)
                entries[rel]={'symlink':os.readlink(path),'target':str(target),'sha256':store.digest(target)}
            else:entries[rel]=store.identity(path)
    return hashlib.sha256(json.dumps(entries,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def inspect_candidate():
    reject_ambient()
    facts=json.loads((B/'final-install.json').read_text())
    source=Path(facts['source']);selection=Path(facts['selection_file']).parent
    python=Path(facts['store_python']);venv=Path(facts['selected_venv'])
    for path in (source,selection,python,venv):
        if not path.is_absolute() or not path.resolve().is_relative_to(B/'final'):
            raise RuntimeError('CANDIDATE_OUTSIDE_FIXED_PHYSICAL_ROOT')
    if not venv.is_relative_to(selection/'environments'):raise RuntimeError('SELECTION_ENVIRONMENT_MISMATCH')
    selected=json.loads((selection/'facts.json').read_text())['packages']['venv']['environment']
    if selected!=str(venv):raise RuntimeError('SELECTION_FACTS_ENVIRONMENT_DRIFT')
    identity={'source':str(source),'selection':str(selection),'python':str(python),
        'python_resolved':str(python.resolve()),'venv':str(venv),'binding':str(HOME/'installs'/selection.name),
        'launcher':store.identity(source/'.hermes/bin/hermes'),'stamp':store.identity(source/'install-stamp.json'),
        'selection_facts':store.identity(selection/'facts.json'),'python_binary':store.identity(python.resolve()),
        'tool_facts':store.identity(B/'final/tools/facts.json'),'source_closure':tree_identity(source,source=True),
        'runtime_closure':tree_identity(python.resolve().parent.parent),
        'dependency_closure':tree_identity(venv),'driver':store.identity(Path(__file__)),
        'store':store.identity(Path(store.__file__))}
    return facts,identity

def live_baseline():
    if not POINTER.is_symlink():raise RuntimeError('POINTER_NOT_SYMLINK')
    return {'pointer':os.readlink(POINTER),'wrapper':store.identity(WRAPPER),'config':store.identity(HOME/'config.yaml')}

def make_guard(review):
    last=[0.0]
    def guard():
        if os.geteuid()!=0:raise RuntimeError('ROOT_NEEDED_TO_VERIFY_ALL_WRITERS')
        now=time.monotonic()
        if now-last[0]<.5:return
        if command(['systemctl','show',SERVICE,'-p','MainPID','--value'])!='0':raise RuntimeError('ACTIVE_GATEWAY')
        if command(['systemctl','show',SERVICE,'-p','ActiveState','--value']) not in ('inactive','failed'):
            raise RuntimeError('SERVICE_NOT_QUIESCENT')
        if not FENCE.is_file() or FENCE.is_symlink() or time.time()-FENCE.stat().st_mtime>60:
            raise RuntimeError('FENCE_MISSING_OR_STALE')
        pid=FENCE.read_text().strip()
        if pid!=str(review['maintenance_pid']) or not Path('/proc',pid).is_dir():raise RuntimeError('FENCE_OWNER_DRIFT')
        for proc in Path('/proc').iterdir():
            if not proc.name.isdigit() or int(proc.name)==os.getpid():continue
            try:
                for fd in (proc/'fd').iterdir():
                    try:target=os.readlink(fd)
                    except OSError:continue
                    if target==str(HOME) or target.startswith(str(HOME)+'/'):raise RuntimeError('HOME_HOLDER_'+proc.name)
            except FileNotFoundError:continue
            except PermissionError:raise RuntimeError('CANNOT_INSPECT_WRITER_FENCE')
        last[0]=now
    return guard

def run_migration(facts,shadow,guard):
    # No ambient import, PM fallback, live HOME or network. This is the same
    # explicit interpreter/source/site contract as retained-data qualification.
    reject_ambient()
    python=Path(facts['store_python'])
    version=command([str(python),'-I','-S','-c','import sys;print(".".join(map(str,sys.version_info[:2])))'])
    if version!='3.14':raise RuntimeError('WRONG_INTERPRETER_SERIES')
    source=Path(facts['source']);site=Path(facts['selected_venv'])/'lib/python3.14/site-packages'
    code=('import sys;from pathlib import Path;sys.path[:0]=[%r,%r];'
          'from hermes_state import SessionDB;d=SessionDB(db_path=Path(%r));d.close()') % (str(source),str(site),str(shadow/'state.db'))
    args=['bwrap','--die-with-parent','--unshare-net','--unshare-pid','--unshare-ipc',
        '--ro-bind','/usr','/usr','--ro-bind','/bin','/bin','--ro-bind','/lib','/lib','--ro-bind','/lib64','/lib64',
        '--ro-bind',str(B/'final'),str(B/'final'),'--bind',str(shadow),str(shadow),
        '--proc','/proc','--dev','/dev','--tmpfs','/tmp','--chdir',str(shadow),str(python),'-I','-S','-B','-c',code]
    with (TX/'migration.private.log').open('ab') as log:
        proc=subprocess.Popen(args,env={'PATH':'/usr/bin:/bin','HOME':str(shadow),'HERMES_HOME':str(shadow),
            'PYTHONDONTWRITEBYTECODE':'1','HERMES_DISABLE_LAZY_INSTALLS':'1'},stdout=log,stderr=log)
        deadline=time.monotonic()+300
        try:
            while proc.poll() is None:
                guard()
                if time.monotonic()>deadline:raise RuntimeError('MIGRATION_TIMEOUT')
                time.sleep(.25)
            guard()
            if proc.returncode:raise RuntimeError('MIGRATION_FAILED_'+str(proc.returncode))
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()

def main():
    if not __debug__ or B!=EXPECTED:raise SystemExit('EXACT_HUB_ROOT_AND_NON_OPTIMIZED_PYTHON_REQUIRED')
    parser=argparse.ArgumentParser()
    parser.add_argument('phase',choices=['preflight','snapshot','cutover','restore','repair-empty-restore-init'])
    parser.add_argument('--execute',action='store_true');parser.add_argument('--review',type=Path)
    args=parser.parse_args()
    facts,candidate=inspect_candidate()
    if args.phase=='preflight':print(json.dumps({'candidate':candidate,'baseline':live_baseline()},indent=2));return
    if not args.execute or not args.review:raise RuntimeError('SEPARATE_MAIN_REVIEW_REQUIRED')
    review=json.loads(args.review.read_text())
    required=('independent_review_approved','representative_migration_accepted','affected_consumers_reviewed','recovery_accepted','qq_guard_disposition_accepted')
    if any(review.get(k) is not True for k in required) or not review.get('reviewer') or not review.get('evidence'):
        raise RuntimeError('MAIN_QUALIFICATION_GATES_NOT_MET')
    if abs(time.time()-float(review['approved_epoch']))>3600:raise RuntimeError('REVIEW_EXPIRED')
    if review['candidate']!=candidate:raise RuntimeError('CANDIDATE_CLOSURE_OR_PHYSICAL_IDENTITY_DRIFT')
    guard=make_guard(review);guard()
    os.umask(0o077);TX.mkdir(exist_ok=True)
    lock=(TX/'transaction.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    journal_path=TX/'journal.json'
    journal=json.loads(journal_path.read_text()) if journal_path.exists() else {}
    binding=Path(candidate['binding']);selection=Path(candidate['selection'])
    store.EXCLUDED_PATHS={str(binding)}
    def save(phase):journal.update(phase=phase);store.publish_json(journal_path,journal)
    def unchanged_candidate():
        if inspect_candidate()[1]!=journal['candidate']:raise RuntimeError('CANDIDATE_CLOSURE_OR_PHYSICAL_IDENTITY_DRIFT')
    def backup_ok():
        if store.identity(TX/'wrapper.before')!=journal['baseline']['wrapper']:raise RuntimeError('WRAPPER_BACKUP_DRIFT')
    def binding_ok(allow_absent):
        if not binding.exists() and not binding.is_symlink():
            if allow_absent:return
            raise RuntimeError('PM_BINDING_MISSING')
        if not binding.is_symlink() or os.readlink(binding)!=str(selection):raise RuntimeError('PM_BINDING_DRIFT')
        if binding.lstat().st_uid!=journal['binding_uid']:raise RuntimeError('PM_BINDING_OWNER_DRIFT')
    def controls_ok():
        if not POINTER.is_symlink() or POINTER.resolve() not in (OLD,Path(candidate['source'])):raise RuntimeError('POINTER_DRIFT')
        if store.identity(WRAPPER) not in (journal['baseline']['wrapper'],journal['wrapper_after']):raise RuntimeError('WRAPPER_DRIFT')
        binding_ok(True)
    if args.phase=='snapshot':
        if journal:raise RuntimeError('EXISTING_TRANSACTION')
        if live_baseline()!=review['baseline'] or POINTER.resolve()!=OLD:raise RuntimeError('BASELINE_CAS_FAILED')
        if binding.exists() or binding.is_symlink():raise RuntimeError('PREEXISTING_PM_BINDING')
        wrapper=WRAPPER.read_bytes();needle=b'HERMES="$INSTALL_DIR/venv/bin/hermes"'
        if wrapper.count(needle)!=1:raise RuntimeError('WRAPPER_CONTRACT')
        atomic_bytes(TX/'wrapper.before',wrapper,WRAPPER.stat().st_mode&0o777)
        os.chown(TX/'wrapper.before',WRAPPER.stat().st_uid,WRAPPER.stat().st_gid)
        updated=wrapper.replace(needle,b'HERMES="$INSTALL_DIR/.hermes/bin/hermes"')
        after=dict(review['baseline']['wrapper'],sha256=hashlib.sha256(updated).hexdigest(),bytes=len(updated))
        journal.update(id=uuid.uuid4().hex,candidate=candidate,baseline=review['baseline'],
            wrapper_after=after,binding_uid=os.geteuid(),before=store.inventory(HOME,guard))
        required_bytes=sum(x['bytes'] for x in journal['before'].values())*5+1024**3
        if shutil.disk_usage(TX).free<required_bytes:raise RuntimeError('RESTORE_SHADOW_CAPACITY_RESERVE_NOT_MET')
        save('SNAPSHOT_IN_PROGRESS')
        store.snapshot(HOME,TX/'preimage',guard,quiesced=True)
        journal['preimage_manifest']=store.digest(TX/'preimage/manifest.private.json');save('SNAPSHOT_READY')
        return
    if not journal or journal['candidate']!=candidate:raise RuntimeError('TRANSACTION_IDENTITY_DRIFT')
    backup_ok();unchanged_candidate()
    if store.digest(TX/'preimage/manifest.private.json')!=journal['preimage_manifest']:raise RuntimeError('PREIMAGE_DRIFT')
    store.validate(HOME,TX/'preimage',guard)
    if args.phase=='repair-empty-restore-init':
        controls_ok();guard()
        empty=TX/'restore-original'
        if journal['phase']!='RESTORING_DATA' or not journal.get('target'):
            raise RuntimeError('NOT_INTERRUPTED_RESTORE_INITIALIZATION')
        if store.inventory(HOME,guard)!=journal['target']:raise RuntimeError('LATER_GENERATION_REFUSE_INIT_REPAIR')
        if empty.is_symlink() or not empty.is_dir():raise RuntimeError('UNKNOWN_RESTORE_INITIALIZATION_DIRECTORY')
        metadata=empty.lstat()
        if metadata.st_uid!=os.geteuid() or metadata.st_gid!=os.getegid() or metadata.st_mode&0o777!=0o700:
            raise RuntimeError('RESTORE_INITIALIZATION_OWNERSHIP_DRIFT')
        if list(empty.iterdir()):raise RuntimeError('NONEMPTY_RESTORE_INITIALIZATION_REFUSE')
        guard()
        if empty.lstat()!=metadata:raise RuntimeError('RESTORE_INITIALIZATION_IDENTITY_DRIFT')
        empty.rmdir();store.fsync_dir(TX)
        store.publish_json(TX/('empty-init-repair-'+uuid.uuid4().hex+'.json'),
            {'transaction_id':journal['id'],'path':str(empty),'removed_empty_inode':metadata.st_ino,
             'business_data_changed':False,'next_phase':'restore','epoch':time.time()})
        print('EMPTY_RESTORE_INIT_REPAIRED_RETRY_RESTORE');return
    if args.phase=='restore' and journal['phase']=='RESTORED_SERVICE_STILL_STOPPED':
        if store.inventory(HOME,guard)!=journal['before'] or live_baseline()!=journal['baseline']:
            raise RuntimeError('LATER_GENERATION_AFTER_COMPLETED_RESTORE')
        if binding.exists() or binding.is_symlink():raise RuntimeError('LATER_PM_BINDING_AFTER_COMPLETED_RESTORE')
        print('RESTORED_SERVICE_STILL_STOPPED_UNCHANGED_NO_WRITE');return
    if args.phase=='cutover':
        if journal['phase']!='SNAPSHOT_READY':raise RuntimeError('SINGLE_CUTOVER_ONLY_USE_RESTORE_AFTER_INTERRUPTION')
        if live_baseline()!=journal['baseline'] or store.inventory(HOME,guard)!=journal['before']:
            raise RuntimeError('LATER_WRITES_BEFORE_MIGRATION')
        binding_ok(True)
        if binding.exists() or binding.is_symlink():raise RuntimeError('UNEXPECTED_PRE_CUTOVER_BINDING')
        shadow=TX/'shadow';shadow.mkdir()
        manifest=json.loads((TX/'preimage/manifest.private.json').read_text())
        # Derivative manifest explicitly binds a disposable shadow, never edits
        # the original recovery manifest or claims another HOME is that owner.
        shadow_preimage=TX/'shadow-preimage';shutil.copytree(TX/'preimage',shadow_preimage,copy_function=os.link)
        (shadow_preimage/'manifest.private.json').unlink()
        manifest['home']=str(shadow);store.publish_json(shadow_preimage/'manifest.private.json',manifest)
        save('SHADOW_MIGRATION')
        store.restore(shadow,shadow_preimage,TX/'shadow-materialization',guard,expected_current={})
        run_migration(facts,shadow,guard)
        guard();unchanged_candidate();backup_ok()
        binding_ok(True)
        if binding.exists() or binding.is_symlink():raise RuntimeError('UNEXPECTED_BINDING_DURING_MIGRATION')
        if live_baseline()!=journal['baseline'] or store.inventory(HOME,guard)!=journal['before']:
            raise RuntimeError('LATER_WRITES_DURING_SHADOW_MIGRATION')
        target=store.inventory(shadow,guard)
        mutable={'state.db','state.db-wal','state.db-shm','state.db-journal'}
        if {k:v for k,v in target.items() if k not in mutable}!={k:v for k,v in journal['before'].items() if k not in mutable}:
            raise RuntimeError('UNREVIEWED_MIGRATION_OUTPUT')
        post=TX/'postimage';store.snapshot(shadow,post,guard,quiesced=True)
        manifest=json.loads((post/'manifest.private.json').read_text());manifest['home']=str(HOME)
        store.publish_json(post/'manifest.private.json',manifest)
        journal['target']=target;journal['postimage_manifest']=store.digest(post/'manifest.private.json')
        save('PROMOTING_KNOWN_GENERATION')
        store.restore(HOME,post,TX/'promotion-original',guard,expected_current=journal['before'])
        guard();backup_ok();unchanged_candidate()
        if store.inventory(HOME,guard)!=target:raise RuntimeError('LATER_WRITES_AFTER_PROMOTION')
        controls_ok()
        save('PUBLISHING_CONTROLS')
        binding.parent.mkdir(exist_ok=True);binding.symlink_to(selection,target_is_directory=True);store.fsync_dir(binding.parent)
        updated=(TX/'wrapper.before').read_bytes().replace(b'HERMES="$INSTALL_DIR/venv/bin/hermes"',b'HERMES="$INSTALL_DIR/.hermes/bin/hermes"')
        atomic_bytes(WRAPPER,updated,journal['wrapper_after']['mode'])
        atomic_link(POINTER,Path(candidate['source']),journal['id']+'-forward')
        controls_ok()
        if store.inventory(HOME,guard)!=target:raise RuntimeError('LATER_WRITES_AFTER_CONTROL_PUBLISH')
        save('COMMITTED_SERVICE_STILL_STOPPED')
    else:
        controls_ok();guard()
        current=store.inventory(HOME,guard)
        quarantine=TX/'restore-original'
        if quarantine.exists():
            save('RESTORING_DATA')
            store.restore(HOME,TX/'preimage',quarantine,guard,expected_current=journal.get('target',journal['before']))
        elif current==journal['before']:
            pass
        elif current==journal.get('target'):
            save('RESTORING_DATA')
            store.restore(HOME,TX/'preimage',quarantine,guard,expected_current=journal['target'])
        else:
            # If interrupted inside promotion, its verified original/target
            # plan can finish promotion without admitting any unknown writes.
            if journal['phase']!='PROMOTING_KNOWN_GENERATION':raise RuntimeError('LATER_WRITES_REFUSE_REWIND')
            if store.digest(TX/'postimage/manifest.private.json')!=journal['postimage_manifest']:raise RuntimeError('POSTIMAGE_DRIFT')
            store.restore(HOME,TX/'postimage',TX/'promotion-original',guard,expected_current=journal['before'])
            store.restore(HOME,TX/'preimage',quarantine,guard,expected_current=journal['target'])
        backup_ok();binding_ok(True);save('RESTORING_CONTROLS')
        atomic_bytes(WRAPPER,(TX/'wrapper.before').read_bytes(),journal['baseline']['wrapper']['mode'])
        atomic_link(POINTER,OLD,journal['id']+'-restore')
        if binding.is_symlink():binding.unlink();store.fsync_dir(binding.parent)
        if store.inventory(HOME,guard)!=journal['before'] or live_baseline()!=journal['baseline'] or binding.exists() or binding.is_symlink():
            raise RuntimeError('RESTORE_FINAL_CAS_FAILED')
        save('RESTORED_SERVICE_STILL_STOPPED')
    print(journal['phase'])

if __name__=='__main__':main()
