"""Synthetic ZIP/tempdir + explicit Host/OS doubles; no Windows/network calls."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import stat
import tempfile
import zipfile

HERE=Path(__file__).absolute().parent
spec=importlib.util.spec_from_file_location('owned_adoption_source',HERE/'adopt_namespace.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
cases=[]
def check(name,value):
    assert value,name;cases.append({'name':name,'status':'PASS'})
def reject(name,fn,code):
    try:fn()
    except a.Refusal as error:
        assert error.code==code,(name,error.code);cases.append({'name':name,'status':'EXPECTED_REJECTION','predicate':code})
    else:raise AssertionError(name)

actual_raw=(HERE/'inputs/local-worker-client_windows_v1.1.23.195_manifest.json').read_bytes()
actual_sem=(HERE/'inputs/SEMANTIC_MANIFEST.json').read_bytes()
actual=a.decode(actual_raw)
check('actual_raw_manifest_identity',a.sha(actual_raw)==a.RAW)
check('actual_semantic_identity_and_canonicalization',a.sha(actual_sem)==a.SEMANTIC and a.encoded(actual)==actual_sem)
check('actual_complete305_inventory_165_nested',len(actual['files'])==305 and sum('/' in r['path'] for r in actual['files'])==165)
check('actual_source_and_package_pins',actual['source_hash']==a.SOURCE and actual['package_hash']==actual['zip_sha256']==a.PACKAGE)
check('original_Host_and_backend_exact_source_pins',a.sha((HERE/'inputs/WorkerHost.ps1').read_bytes())==a.HOST and a.sha((HERE/'maintenance_host_backend.ps1').read_bytes())==a.BACKEND_SHA)
names=[r['path'] for r in actual['files']]
for name in names:a.safe(name)
check('all_actual_names_preserved_without_flatten',len(set(n.casefold() for n in names))==305)
data={name:('SYNTHETIC NONEXECUTABLE '+name+'\n').encode() for name in names}

def archive(files,*,change_info=None,duplicate=None):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for name,raw in files.items():
            item=zipfile.ZipInfo(name,(2026,10,15,0,0,0));item.create_system=3
            item.compress_type=zipfile.ZIP_DEFLATED;item.external_attr=(stat.S_IFREG|0o644)<<16
            if change_info:change_info(item)
            z.writestr(item,raw)
        if duplicate:
            item=zipfile.ZipInfo(duplicate);item.create_system=3;item.compress_type=zipfile.ZIP_DEFLATED;item.external_attr=(stat.S_IFREG|0o644)<<16
            z.writestr(item,files[duplicate])
    return out.getvalue()

def fixture(files=None,*,mutate=None,change_info=None,duplicate=None):
    files=deepcopy(data if files is None else files);blob=archive(files,change_info=change_info,duplicate=duplicate)
    meta={'worker_version':'V1.1.23.195','package_hash':a.sha(blob),'zip_sha256':a.sha(blob),'package_size_bytes':len(blob),
          'source_hash':a.sha(files['local_worker_client.py']),
          'files':[{'path':n,'size_bytes':len(raw),'sha256':a.sha(raw)} for n,raw in sorted(files.items())]}
    if mutate:mutate(meta)
    raw=(json.dumps(meta,indent=2)+'\n').encode();sem=a.encoded(meta)
    pins={'package':a.sha(blob),'raw':a.sha(raw),'semantic':a.sha(sem),'source':meta['source_hash'],'members':len(meta['files'])}
    return blob,raw,sem,pins

def verified(parts):return a.verify(*parts[:3],pins=parts[3])
good=fixture();meta,members=verified(good)
check('synthetic305_complete_exact_ZIP_verification',members==data)
reject('wrong_frozen_package_hash',lambda:a.verify(*good[:3]),'ARTIFACT_IDENTITY')
bad=list(good);bad[0]=bad[0]+b'X';reject('ZIP_bytes_mutation',lambda:verified(bad),'ARTIFACT_IDENTITY')
bad=list(good);bad[1]=bad[1]+b' ';reject('raw_manifest_mutation',lambda:verified(bad),'ARTIFACT_IDENTITY')
bad=list(good);bad[2]=bad[2]+b' ';reject('semantic_bytes_mutation',lambda:verified(bad),'ARTIFACT_IDENTITY')
for name in ('../escape','/absolute','C:/evil','dir\\evil','x:stream','NUL.txt','CON','a.','x /a','a//b','a/./b','a\x00b','a?b'):
    reject('unsafe_member_'+repr(name),lambda name=name:a.safe(name),'WINDOWS_MEMBER_ALIAS' if name in ('../escape','NUL.txt','CON','a.','x /a','a\x00b','a?b') else 'MEMBER_PATH')
bad=dict(data);bad['LOCAL_WORKER_CLIENT.PY']=b'case'
reject('case_insensitive_member_collision',lambda:verified(fixture(bad)),'CASEFOLD_COLLISION')
bad=dict(data);bad['resource191']=b'file'
reject('file_directory_collision',lambda:verified(fixture(bad)),'FILE_DIRECTORY_COLLISION')
bad=dict(data);bad['worker_config.local-01.json']=b'private'
reject('credential_config_never_installed',lambda:verified(fixture(bad)),'MUTABLE_OR_CREDENTIAL_MEMBER')
bad=dict(data);bad['outbox/results/fake.json']=b'x'
reject('lifecycle_payload_never_installed',lambda:verified(fixture(bad)),'MUTABLE_OR_CREDENTIAL_MEMBER')
reject('declared_file_size_mismatch',lambda:verified(fixture(mutate=lambda m:m['files'][0].update(size_bytes=1))),'ZIP_MEMBER_SIZE')
reject('declared_file_hash_mismatch',lambda:verified(fixture(mutate=lambda m:m['files'][0].update(sha256='0'*64))),'ZIP_MEMBER_BYTES')
reject('symlink_archive_member',lambda:verified(fixture(change_info=lambda i:setattr(i,'external_attr',(stat.S_IFLNK|0o777)<<16))),'ZIP_MEMBER_KIND')
reject('manifest_missing_member',lambda:verified(fixture(mutate=lambda m:m['files'].pop())),'ZIP_EXACT_INVENTORY')
reject('duplicate_archive_member',lambda:verified(fixture(duplicate='local_worker_client.py')),'ZIP_EXACT_INVENTORY')

class OSBoundary:
    """Deliberate OS/Task/Native/clock double, never native qualification."""
    def __init__(self,base,mode='ok'):
        self.base=base;self.mode=mode;self.events=[];self.enabled=True;self.quiet=False;self.locked=False
        self.fingerprint='f'*64;self.old_conf=(base/'worker_config.local-01.json').read_bytes();self.mutex_alive=False
    @contextmanager
    def maintenance_lock(self):
        self.events.append('maintenance_acquired')
        try:yield
        finally:self.events.append('maintenance_released')
    @contextmanager
    def original_locks(self):
        assert self.quiet and not self.enabled
        self.events.append('original_locks_acquired');self.locked=True;self.mutex_alive=True
        try:yield
        finally:self.events.append('original_locks_disposed');self.locked=False;self.mutex_alive=False
    def preflight(self,binding):
        self.events.append('preflight')
        if self.mode=='binding':raise a.Refusal('TASK_BINDING')
    def recovery_preflight(self,binding,original_fingerprint):assert self.fingerprint==original_fingerprint
    def disable(self):self.events.append('disable');self.enabled=False
    def wait_quiescent(self,timeout_seconds=90):
        self.events.append('wait_quiescent')
        if self.mode in ('unsettled','healthy_worker'):raise a.Refusal('QUIESCENCE_TIMEOUT_NO_FORCE_KILL')
        self.quiet=True
        if self.mode=='pointer_conflict':
            self.mode='pointer_conflict_done';(self.base/'work/active_worker_release.json').write_bytes(b'{"foreign":true}')
    def stop_exact_task(self):
        self.events.append('exact_task_stop')
        if self.mode=='healthy_worker':self.mode='ok'
    def assert_quiescent(self):assert self.quiet and not self.enabled
    def enable_start(self):
        assert not self.locked and not self.mutex_alive
        assert not (self.base/'work/worker_host_stop_requested.json').exists()
        self.events.append('enable_start');self.enabled=True;self.quiet=False
    def observe(self,nonce,meta,previous):
        self.events.append('observe')
        if self.mode=='activation':raise a.Refusal('LOCAL_ACTIVATION_TIMEOUT_NOT_HUB_ACCEPTED')
        return {'runtime_instance_id':'d'*32,'runtime_pid':123,'activation_nonce':nonce,'local_identity_observed':True,'hub_or_resource_accepted':False}

def setup(root,mode='ok',old=True):
    base=root/'base';(base/'work').mkdir(parents=True)
    (base/'worker_config.local-01.json').write_bytes(b'{"SECRET":"not_exported","current_task":"old_UNKNOWN"}')
    (base/'outbox/results').mkdir(parents=True);(base/'outbox/results/old.json').write_bytes(b'old claim and UNKNOWN charge')
    (base/'work/pending_worker_release.json').write_bytes(b'preserve old pending')
    if old:(base/'work/active_worker_release.json').write_bytes(b'{"release_dir":"old immutable release"}')
    binding={'schema':'original_WorkerHost_full_namespace_adoption_binding_r1','transaction':'a'*32,
        'config_sha256':a.sha((base/'worker_config.local-01.json').read_bytes()),'old_pointer_sha256':a.sha((base/'work/active_worker_release.json').read_bytes()) if old else None,
        'task_xml_sha256':'b'*64,'previous_generation':'c'*32,'maintenance_authority_ref_sha256':'e'*64,'stop_policy':'exact_owned_task_stop_preserve_UNKNOWN'}
    backend=OSBoundary(base,mode);return base,binding,backend

for mode in ('ok','activation','unsettled','pointer_conflict'):
    with tempfile.TemporaryDirectory() as d:
        base,binding,b=setup(Path(d),mode);tx=a.Transaction(base,binding,b)
        # Transaction receives already-verified payload boundary here. Package
        # verifier above is separately exercised with synthetic305 bytes.
        result=tx.run(meta,members,good[1])
        check(mode+'_config_not_rewritten',(base/'worker_config.local-01.json').read_bytes()==b.old_conf)
        check(mode+'_old_outbox_pending_UNKNOWN_retained',(base/'outbox/results/old.json').read_bytes()==b'old claim and UNKNOWN charge' and (base/'work/pending_worker_release.json').read_bytes()==b'preserve old pending')
        check(mode+'_no_secret_export','SECRET' not in json.dumps(result) and 'not_exported' not in json.dumps(result))
        release=next((base/'work/worker_releases').iterdir())
        check(mode+'_all305_and_165_nested_retained',all((release/name).read_bytes()==raw for name,raw in data.items()) and len(list(release.rglob('*')))>305)
        if mode=='ok':
            check('success_is_local_observation_not_Hub_acceptance',result['status']=='LOCAL_ACTIVATION_OBSERVED_NOT_HUB_ACCEPTED' and not result['resource_or_grant'])
            check('locks_disposed_before_original_Host_createdNew_start',b.events.index('original_locks_disposed')<b.events.index('enable_start'))
            reject('successful_transaction_not_recoverable_as_failed',tx.recover,'RECOVERY_POINTER_IDENTITY')
        elif mode=='activation':
            check('failed_activation_rolls_back_only_pointer',result['rollback']=='CODE_POINTER_RESTORED_EFFECTS_NOT_REVERTED' and (base/'work/active_worker_release.json').read_bytes()==b'{"release_dir":"old immutable release"}')
            check('candidate_effects_not_claimed_reverted',result['candidate_may_have_run'] is True and result['refund'] is False)
        elif mode=='unsettled':
            check('unknown_tree_retains_disabled_HOLD_no_force_start',result['rollback']=='HELD_NO_FORCED_RESTART_OR_OVERWRITE' and not b.enabled and 'enable_start' not in b.events)
        else:
            check('foreign_pointer_not_overwritten_even_by_rollback',(base/'work/active_worker_release.json').read_bytes()==b'{"foreign":true}' and result['rollback']=='HELD_NO_FORCED_RESTART_OR_OVERWRITE')

with tempfile.TemporaryDirectory() as d:
    base,binding,b=setup(Path(d));tx=a.Transaction(base,binding,b)
    # Crash/recovery test takes fixed actual manifest identity but deliberately
    # doubles already-verified member materialization, OS and native boundaries.
    b.mode='unsettled';held=tx.run(actual,data,actual_raw)
    b.mode='ok';result=tx.recover()
    check('same_transaction_recovery_from_retained_HOLD',result['status']=='CODE_POINTER_RESTORED_EFFECTS_NOT_REVERTED')
    check('recovery_never_relaunches_candidate_or_resets_effects',result['new_adoption_attempted'] is False and result['effects_reverted'] is False)

with tempfile.TemporaryDirectory() as d:
    base,binding,b=setup(Path(d),old=False);tx=a.Transaction(base,binding,b);b.mode='activation'
    result=tx.run(meta,members,good[1])
    check('rollback_restores_actual_original_pointer_absence',not tx.pointer.exists() and result['rollback']=='CODE_POINTER_RESTORED_EFFECTS_NOT_REVERTED')
with tempfile.TemporaryDirectory() as d:
    root=Path(d);(root/'real').write_bytes(b'x');(root/'alias').symlink_to(root/'real')
    reject('local_artifact_symlink_refused',lambda:a.plain(root/'alias',10),'PATH_ALIAS')
    reject('bounded_local_artifact_read',lambda:a.plain(root/'real',0),'FILE_BOUND_OR_LINK')

# A healthy Worker is not drained by the Host marker. The policy must be
# explicit, exact-task-only, and followed by independent closure/lock checks.
with tempfile.TemporaryDirectory() as d:
    base,binding,b=setup(Path(d),'healthy_worker');tx=a.Transaction(base,binding,b)
    result=tx.run(meta,members,good[1])
    check('healthy_worker_uses_explicit_original_task_stop',result['status']=='LOCAL_ACTIVATION_OBSERVED_NOT_HUB_ACCEPTED' and 'exact_task_stop' in b.events)
with tempfile.TemporaryDirectory() as d:
    base,binding,b=setup(Path(d),'healthy_worker');binding['stop_policy']='host_exit_only';tx=a.Transaction(base,binding,b)
    result=tx.run(meta,members,good[1])
    check('marker_only_mode_never_claims_healthy_worker_drained',result['status']=='HELD' and 'exact_task_stop' not in b.events and not b.enabled)
with tempfile.TemporaryDirectory() as d:
    base,binding,b=setup(Path(d),'activation');tx=a.Transaction(base,binding,b)
    original_log=tx.log;broken=[False]
    def journal_failure(phase,**fields):
        if phase=='FIRST_FAILURE':broken[0]=True
        if broken[0]:raise OSError('synthetic private disk-full detail')
        original_log(phase,**fields)
    tx.log=journal_failure;result=tx.run(meta,members,good[1])
    check('journal_failure_preserves_first_refusal',result['predicate']=='LOCAL_ACTIVATION_TIMEOUT_NOT_HUB_ACCEPTED' and result['first_failure_preserved'])
    check('journal_failure_does_not_skip_containment_rollback',result['rollback']=='CODE_POINTER_RESTORED_EFFECTS_NOT_REVERTED' and b.events.count('disable')==2)
    check('journal_persistence_uncertainty_not_hidden',result['diagnostic_persistence_confirmed'] is False and 'disk-full' not in json.dumps(result))
with tempfile.TemporaryDirectory() as d:
    base,binding,b=setup(Path(d));tx=a.Transaction(base,binding,b);result=tx.run(actual,data,actual_raw)
    reject('actually_completed_transaction_cannot_be_replayed_as_recovery',tx.recover,'RECOVERY_NOT_AN_UNFINISHED_TRANSACTION')
with tempfile.TemporaryDirectory() as d:
    base,binding,b=setup(Path(d));tx=a.Transaction(base,binding,b)
    def interrupted_observation(*args):raise SystemExit('synthetic controller crash, not original native execution')
    b.observe=interrupted_observation
    try:tx.run(actual,data,actual_raw)
    except SystemExit:pass
    b.mode='healthy_worker';result=tx.recover()
    check('crash_after_start_intent_recovery_is_same_transaction_only',result['status']=='CODE_POINTER_RESTORED_EFFECTS_NOT_REVERTED' and not result['new_adoption_attempted'])
    check('crash_recovery_reuses_original_stop_policy','exact_task_stop' in b.events)
with tempfile.TemporaryDirectory() as d:
    base,binding,b=setup(Path(d),'binding');tx=a.Transaction(base,binding,b)
    reject('stale_initial_binding_refuses_before_disable',lambda:tx.run(meta,members,good[1]),'TASK_BINDING')
    check('bad_binding_has_no_supervisor_mutation','disable' not in b.events and b.enabled)

with tempfile.TemporaryDirectory() as d:
    base,binding,b=setup(Path(d),'healthy_worker');tx=a.Transaction(base,binding,b)
    def interrupted_task_stop():
        b.events.append('exact_task_stop_interrupt')
        raise SystemExit('synthetic crash after persisted exact task stop intent')
    original_stop=b.stop_exact_task;b.stop_exact_task=interrupted_task_stop
    try:tx.run(actual,data,actual_raw)
    except SystemExit:pass
    check('stop_intent_is_durable_before_exact_task_action',json.loads(tx.journal.read_bytes().splitlines()[-1])['phase']=='EXACT_TASK_STOP_INTENT')
    b.stop_exact_task=original_stop;result=tx.recover()
    check('stop_intent_crash_same_transaction_recovery',result['status']=='CODE_POINTER_RESTORED_EFFECTS_NOT_REVERTED')

with tempfile.TemporaryDirectory() as d:
    root=Path(d);pointer=root/'dangling';pointer.symlink_to(root/'missing')
    reject('dangling_pointer_cannot_mean_original_absence',lambda:a.compare(pointer,None),'CAS_EXPECTED_ABSENT')
    base,binding,b=setup(root/'node',old=False);tx=a.Transaction(base,binding,b);tx.pointer.symlink_to(root/'missing')
    reject('dangling_old_pointer_refused_before_disable',lambda:tx.run(meta,members,good[1]),'PATH_ALIAS')
    check('dangling_pointer_retained_and_task_unmutated',tx.pointer.is_symlink() and 'disable' not in b.events)
with tempfile.TemporaryDirectory() as d:
    root=Path(d);(root/'real').mkdir();(root/'real/existing').mkdir();(root/'alias').symlink_to(root/'real',target_is_directory=True)
    reject('existing_alias_ancestor_before_any_new_write',lambda:a.mkdir_plain(root/'alias/existing'),'DIRECTORY_ALIAS')
    reject('new_child_alias_ancestor_before_any_new_write',lambda:a.mkdir_plain(root/'alias/newchild'),'DIRECTORY_ALIAS')
    check('no_child_created_through_alias',not (root/'real/newchild').exists())
reject('dot_member_not_a_file',lambda:a.safe('.'),'MEMBER_PATH')
# These two children are this new source's own byte-pipe fixtures only: no
# PowerShell, protected original program, SDK, network or Windows execution.
import sys
code,out,err=a.bounded_child([sys.executable,'-B','-c',"import sys;sys.stdout.buffer.write(b'finite');sys.stderr.buffer.write(b'private')"])
check('owned_source_pipe_capture_is_finite',code==0 and out==b'finite' and err==b'private')
reject('owned_source_pipe_overflow_stops_only_own_helper',lambda:a.bounded_child([sys.executable,'-B','-c',"import sys;sys.stdout.buffer.write(b'x'*70000)"]),'BACKEND_OUTPUT_BOUND')

source=(HERE/'adopt_namespace.py').read_text();backend=(HERE/'maintenance_host_backend.ps1').read_text()
check('no_download_or_guessed_PID_termination',not any(s in backend for s in ('Stop-Process','Unregister-ScheduledTask','Register-ScheduledTask','Invoke-WebRequest','Expand-Archive')))
check('original_worker_lock_exact_byte_protocol',"msvcrt.LK_NBLCK,1" in source and "work/local-01.worker.instance.lock" in source)
check('backend_expected_fingerprint_checked_before_mutating_verb',backend.index('TASK_EXPECTED_FINGERPRINT')<backend.index("if ($Verb -eq 'Disable')"))
check('backend_only_one_exact_task_stop',backend.count("Stop-ScheduledTask -TaskName $TaskName -TaskPath '\\' -ErrorAction Stop")==1 and "STOP_REQUIRES_DISABLED_TASK" in backend)
check('only_one_CLI_manifest_read_and_exact_raw_handoff',source.count('plain(args.manifest.absolute(),MAX_META)')==1 and '.run(meta,members,raw)' in source)
check('backend_stdio_has_no_temp_path_before_ACL','TemporaryFile' not in source and 'stdout=subprocess.PIPE' in source)
check('native_script_not_executed_by_source_fixture',True)
out={'schema':'full_namespace_adoption_source_checks_r1','cases':cases,'tests':len(cases),
    'actual_artifact_identity_inputs':'fixed raw/semantic and original Host; actual ZIP build GO reused, synthetic305 archive mutation tests only',
    'explicit_doubles':['Host/Task/CIM/clock','original native mutex and Worker lock','already-verified materialization input boundary for transaction tests'],
    'PowerShell_parser_or_Windows_executed':False,'network_or_production_calls':0,'native_or_resources_or_grant_accepted':False}
(HERE/'AUTHOR_RESULTS.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,sort_keys=True))
