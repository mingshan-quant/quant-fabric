"""Claimed, unadopted source preflight using the original full paged observer.

No research/config/CP adoption and no new scheduler. Physical source predicates
are reported from real readers; missing external reservations/history and the
parent write window remain UNKNOWN. Runtime C paths are not whitelisted here:
this path needs package/custody, not the legacy runtime-byte diagnostic.
"""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import hashlib,json,time
import qf_d_project_readonly_diagnostic_v7 as readonly
import qf_d_resource_producer as resources
import qf_d_readonly_bootstrap as boot
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import plain
from types import CodeType,FunctionType
import sys
import qf_d_current_job_unavailable_v1 as compute
import qf_freqtrade_candidate_health as original_health
import qf_process_scope as original_process

MODE='original_ft2026_8_claimed_source_preflight_v7_shared180'
COMPUTE_SHA='ab9a565da53aee34a19eaf9d387f3f67e6dd1351071ea4e3d48e7a926dbe3248'
SHARED_PINS={'qf_freqtrade_candidate_health.py': '3d3d188505cb798fd65e8e4a8da1e15f6c23bd40dca0ad20293ee71a503ea07f', 'qf_process_scope.py': '25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326'}
CACHE='_d_claimed_source_preflight_shared180_v7'


def need(ok,why):c.require(ok,'D_FT_claimed_preflight:'+why)


def custody(worker,task):
    """Use expiry from the same actual active-state read, never saved params."""
    state=boot.strict_json(boot.read(worker._active_task_state_path));original=state.get('task') or {}
    context=worker._claim_context_for_task(task['task_id']);lock=worker._instance_lock_handle
    keys=('task_id','claim_id','worker_generation','lease_token')
    need(lock is not None and not lock.closed and worker.config.get('current_task')==task['task_id'] and
        all(original.get(k)==task.get(k) for k in keys) and
        all(context.get(k)==task.get(k) for k in ('claim_id','worker_generation','lease_token')) and
        bool(context.get('lease_token')) and original.get('task_type')==task.get('task_type') and
        original.get('params')==task.get('params') and
        state.get('phase') in ('CLAIMED','RUNNING','RUNNING_CHECKPOINT'),'actual_claim_body_or_custody_CHANGED')
    expiry=c.instant(original['lease_expires_at']);need(expiry>datetime.now(timezone.utc),'actual_original_lease_expired')
    return {'task_id':original['task_id'],'claim_id':original['claim_id'],
        'worker_generation':original['worker_generation'],'lease_expires_at':expiry.isoformat()}


def pin_members(binding):
    root=Path(binding['package']['release_dir']);deadline=time.monotonic()+5
    manifest=boot.strict_json(boot.read(root/'worker_release_manifest.json',256*1024,deadline))
    need(boot.manifest_identity(manifest)==binding['package']['manifest_identity_hash'],'original_manifest_CHANGED')
    rows={r['path']:r for r in manifest['files']}
    for module,expected in ((compute,COMPUTE_SHA),(readonly.alias_stock,None),(__import__(__name__),None)):
        name=Path(module.__file__).name;row=rows.get(name,{})
        need(Path(module.__file__).absolute()==(root/name).absolute() and
            type(row.get('size_bytes')) is int and 0<row['size_bytes']<=128*1024,'installed_preflight_member_required')
        raw=boot.read(root/name,row['size_bytes'],deadline);sha=hashlib.sha256(raw).hexdigest()
        need(len(raw)==row['size_bytes'] and sha==row.get('sha256') and
            (expected is None or sha==expected),'installed_preflight_source_CHANGED')
        binding['pins'][name]=sha
    module_source(compute,COMPUTE_SHA)
    module_source(readonly.alias_stock,binding['pins']['qf_d_readonly_alias_inventory_v1.py'])
    shared_sources(binding)


def module_source(module,sha):
    # Keep the diagnostic independent of the admitted FT/CP writer graph.
    need(sys.modules.get(module.__name__) is module,'actual_source_module_required')
    raw=boot.read(module.__file__,128*1024);need(hashlib.sha256(raw).hexdigest()==sha,'source_module_CHANGED')
    def normalized(code):
        return code.replace(co_filename='',co_firstlineno=0,co_linetable=b'',co_consts=tuple(
            normalized(v) if isinstance(v,CodeType) else v for v in code.co_consts))
    top={v.co_name:v for v in compile(raw,module.__file__,'exec',dont_inherit=True).co_consts if isinstance(v,CodeType)}
    for node in __import__('ast').parse(raw).body:
        if isinstance(node,__import__('ast').FunctionDef):
            fn=vars(module).get(node.name)
            need(type(fn) is FunctionType and fn.__globals__ is vars(module) and not fn.__closure__ and
                normalized(fn.__code__)==normalized(top[node.name]),'loaded_diagnostic_source_CHANGED')


def shared_sources(binding):
    """Bind original shared producers by actual module, source and used class bodies."""
    root=Path(binding['package']['release_dir'])
    for module,name in ((original_health,'qf_freqtrade_candidate_health.py'),(original_process,'qf_process_scope.py')):
        need(Path(module.__file__).absolute()==(root/name).absolute() and
            binding['pins'].get(name)==SHARED_PINS[name],'original180_shared_path_or_pin_CHANGED')
        module_source(module,SHARED_PINS[name])
    need(original_health.ProcessScope is original_process.ProcessScope,'original180_process_class_alias_CHANGED')
    raw=boot.read(original_process.__file__,128*1024)
    top=compile(raw,original_process.__file__,'exec',dont_inherit=True)
    klass=next(v for v in top.co_consts if isinstance(v,CodeType) and v.co_name=='ProcessScope')
    def normalized(code):
        return code.replace(co_filename='',co_firstlineno=0,co_linetable=b'',co_consts=tuple(
            normalized(v) if isinstance(v,CodeType) else v for v in code.co_consts))
    methods={v.co_name:v for v in klass.co_consts if isinstance(v,CodeType)}
    for name,expected in methods.items():
        fn=vars(original_process.ProcessScope).get(name)
        need(type(fn) is FunctionType and fn.__globals__ is vars(original_process) and not fn.__closure__ and
            normalized(fn.__code__)==normalized(expected),'original180_process_class_body_CHANGED')


def _run(worker,task,diagnostic):
    diagnostic.advance('ENTRY_CONTRACT')
    p=task.get('params') or {}
    need(type(p.get('D_source_preflight')) is str and p['D_source_preflight']==MODE and
        str(task.get('task_type','')).lower().replace('-','_') in ('system_observability','worker_system_observability') and
        p.get('D_storage_readonly')=='worker_D_local_facts_r2' and p.get('D_project_observer')==readonly.MODE and
        all(p.get(k) is True for k in ('read_only','no_model_call','live_forbidden','deploy_forbidden')) and
        not any(k in p for k in ('D_first_adopt','D_forward_maintenance','D_owned_control','D_owned_control_writer')),
        'explicit_readonly_preflight_contract_required')
    need(getattr(worker,'_research_d_io',None) is None,'unadopted_only_no_admission_change')
    action=p.get('D_project_observer_action','advance');need(type(action) is str and action in ('advance','restart_pages'),'page_action_unknown')
    saved=deepcopy(task);identity=(worker._runtime_instance_id,worker._runtime_source_hash,worker.node_id)
    diagnostic.advance('CUSTODY')
    started=datetime.now(timezone.utc);tick=time.monotonic();initial=custody(worker,saved)
    diagnostic.advance('PACKAGE')
    binding=readonly.package(worker,saved)
    diagnostic.advance('SOURCE_PINS');pin_members(binding)
    diagnostic.advance('STATE_LOCK')
    lock=worker._research_d_state_lock;need(lock.acquire(blocking=False),'original_state_busy')
    try:
        prior=getattr(worker,CACHE,None)
        if action=='restart_pages':prior=None
        if prior is not None:need(prior['binding']==binding,'retained_page_binding_CHANGED')
        # One original maintenance invocation can advance the initial eleven
        # roots. Each original page call keeps its eight-page bound; all rounds
        # share one original 75s budget, rather than resetting that deadline.
        pages=None if prior is None else prior['pages'];page_started=time.monotonic()
        page_deadline=min(page_started+readonly.paged.MAX_SECONDS,tick+90)
        diagnostic.advance('NATIVE_PAGES')
        native_pages=readonly.actual_pages.NativePages(binding['temp'], binding['scope']['persistent_roots']);rounds=0
        for _ in range(readonly.paged.MAX_PAGES):
            need(time.monotonic()<page_deadline,'shared_native_page_deadline')
            pages=readonly.advance(pages,binding['scope'],native_pages,deadline=page_deadline)
            rounds+=1
            if pages['sample']['status']=='COMPLETE':break
        diagnostic.advance('CHECKPOINT')
        cp=readonly.checkpoint_observation(binding)
        # Native failures remain specific UNKNOWN predicates, not zeros. No
        # engine process or legacy runtime_paths reader is started. Directory
        # pages use the original bounded read-only native helper children.
        def observed(call):
            begin=datetime.now(timezone.utc)
            try:
                value=call();return {'status':'OBSERVED','value':value,'exception_class':None,
                    'started_at':begin.isoformat(),'finished_at':datetime.now(timezone.utc).isoformat()}
            except (OSError,ValueError,KeyError,TypeError) as error:
                return {'status':'UNKNOWN','value':None,'exception_class':type(error).__name__,
                    'started_at':begin.isoformat(),'finished_at':datetime.now(timezone.utc).isoformat()}
        diagnostic.advance('RESOURCE_OBSERVATION')
        memory=observed(resources.native_memory_and_D)
        diagnostic.advance('COMPUTE_OBSERVATION');current=observed(lambda:compute.collect(worker))
        diagnostic.advance('RESOURCE_PROJECTION')
        sample=pages['sample'];native=memory['value'];stock=sample.get('allocated_upper_bound_bytes')
        sink_fields=('_active_task_state_path','_runtime_identity_path','log_dir','result_outbox_dir','evidence_outbox_dir')
        sinks=[]
        from pathlib import PureWindowsPath
        for field in sink_fields:
            value=getattr(worker,field,None)
            if value is None:
                sinks.append({'field':field,'path':None,'status':'SOURCE_ATTRIBUTE_ABSENT_UNKNOWN','outside_D_project':None});continue
            path=Path(value);plain(path)
            exists=path.exists();s=path.stat() if exists else None
            drive=PureWindowsPath(str(value)).drive.upper()
            sinks.append({'field':field,'path':str(value),'status':'ACTUAL_PATH_OBSERVED' if exists else 'ACTUAL_PATH_ABSENT_NOT_ZERO',
                'device':None if s is None else s.st_dev,'inode':None if s is None else s.st_ino,
                'drive':drive,'outside_D_project':True if exists and drive=='C:' else None})
        physical=(type(native) is dict and all(type(native.get(k)) is int and native[k]>=0 for k in
            ('ram_total_bytes','ram_available_bytes','d_capacity_bytes','d_free_bytes')) and
            native['ram_total_bytes']>0 and native['ram_available_bytes']<=native['ram_total_bytes'] and
            native['d_capacity_bytes']==sample['volume']['capacity_bytes'])
        facts={'schema':'original_claimed_D_source_qualification_preflight_v1',**initial,
            'generation':identity[0],'runtime_source_sha256':identity[1],'scope_sha256':binding['scope_sha256'],
            'all11_page_observation':sample,'original_checkpoint':cp,'physical_native_resources':memory,
            'page_rounds_this_invocation':rounds,'shared_page_budget_seconds':readonly.paged.MAX_SECONDS,
            'pages_per_original_round_max':readonly.paged.MAX_PAGES,
            'current_relevant_compute':current,'actual_parent_lifecycle_paths':sinks,'source_pins':deepcopy(binding['pins']),
            'source_predicates':{'all11_directory_page_interval_complete':sample['status']=='COMPLETE',
                'native_current_RAM_and_same_D_volume_observed':physical,
                'current_all11_allocated_upper_bytes':stock,
                'sufficient_stock_below_day_cap_before_pending_and_request':None if stock is None else stock<=2_000_000_000,
                'current_original_checkpoint_known':cp['status']=='READBACK_ONLY',
                'external_pending_complete':False,'external_input_replay_complete':False,
                'parent_physical_writer_window_complete':False},
            'remaining_source_cuts':['CURRENT_SHARED_D_OUTSTANDING_OUTSIDE_THIS_OWNER_NOT_PRODUCED',
                'CONTROLLED_D_INPUT_DOMAIN_HISTORY_OR_REAL_REPLAY_SOURCE_REQUIRED',
                'PARENT_HEARTBEAT_LOG_RENEWAL_PHYSICAL_GROWTH_WINDOW_NOT_MEDIATED'],
            'C_runtime_byte_diagnostic_required':False,'new_CP_or_config_created':False,
            'first_adoption_performed':False,'research_required_set':False,'admission_issued':False,
            'historical_usage':'UNKNOWN_NOT_RESET','engine_started':False,'execution_eligible':False}
        result={'status':'success','summary':'claimed_unadopted_source_preflight_not_research_admission','details':facts,'evidence_count':0}
        need(boot.result_fits_submission(worker,saved,result),'original_submission_bound')
        # Builder/serialization can perform fallible I/O. All actual custody,
        # CP, installed source and loaded compute checks occur after them.
        diagnostic.advance('TERMINAL')
        cp_final=readonly.checkpoint_observation(binding);need(cp_final==cp,'original_checkpoint_CHANGED')
        final=custody(worker,saved);need({k:final[k] for k in ('task_id','claim_id','worker_generation')}==
            {k:initial[k] for k in ('task_id','claim_id','worker_generation')} and
            c.instant(final['lease_expires_at'])>=c.instant(initial['lease_expires_at']),'actual_custody_CHANGED')
        readonly.same_identity(worker,binding);module_source(compute,COMPUTE_SHA);shared_sources(binding)
        module_source(readonly.alias_stock,binding['pins']['qf_d_readonly_alias_inventory_v1.py'])
        now=datetime.now(timezone.utc);end=time.monotonic()
        need((worker._runtime_instance_id,worker._runtime_source_hash,worker.node_id)==identity and
            getattr(worker,'_research_d_io',None) is None and started<=now<c.instant(final['lease_expires_at']) and
            tick<=end and end-tick<=90 and
            0<=(now-c.instant(sample['observed_at'])).total_seconds()<=300,'terminal_actual_clock_identity_or_lease')
        setattr(worker,CACHE,{'binding':binding,'pages':pages,'checkpoint':cp})
        return result
    finally:lock.release()



DIAGNOSTIC_FIELD = '_d_claimed_source_preflight_diagnostic_v7'
DIAGNOSTIC_SEAL = object()
DIAGNOSTIC_STAGES = frozenset(('ENTRY', 'ENTRY_CONTRACT', 'CUSTODY', 'PACKAGE',
    'SOURCE_PINS', 'STATE_LOCK', 'NATIVE_PAGES', 'CHECKPOINT',
    'RESOURCE_OBSERVATION', 'COMPUTE_OBSERVATION', 'RESOURCE_PROJECTION', 'TERMINAL'))
LOCAL_PREDICATES = frozenset(('actual_claim_body_or_custody_CHANGED', 'actual_custody_CHANGED', 'actual_original_lease_expired', 'actual_source_module_required', 'explicit_readonly_preflight_contract_required', 'installed_preflight_member_required', 'installed_preflight_source_CHANGED', 'loaded_diagnostic_source_CHANGED', 'original180_process_class_alias_CHANGED', 'original180_process_class_body_CHANGED', 'original180_shared_path_or_pin_CHANGED', 'original_checkpoint_CHANGED', 'original_manifest_CHANGED', 'original_state_busy', 'original_submission_bound', 'page_action_unknown', 'retained_page_binding_CHANGED', 'shared_native_page_deadline', 'source_module_CHANGED', 'terminal_actual_clock_identity_or_lease', 'unadopted_only_no_admission_change'))
PROJECTED_PREDICATES = LOCAL_PREDICATES | boot.FAILURE_CODES
SAFE_EXCEPTION_CLASSES = frozenset(('ValueError', 'OSError', 'FileNotFoundError',
    'PermissionError', 'TimeoutError', 'KeyError', 'TypeError', 'RuntimeError',
    'AttributeError', 'OverflowError'))


def diagnostic_key(worker, task):
    return (task.get('task_id'), task.get('claim_id'), task.get('worker_generation'),
        worker.node_id, worker._runtime_instance_id, worker._runtime_source_hash)


class FailureReceipt:
    def __init__(self, worker, task):
        self.seal = DIAGNOSTIC_SEAL
        self.worker = worker
        self.key = diagnostic_key(worker, task)
        self.stage = 'ENTRY'
        self.predicate = 'UNMAPPED'
        self.first_error = None
        self.native_child = None

    def advance(self, stage):
        if stage not in DIAGNOSTIC_STAGES or self.first_error is not None:
            raise ValueError('D_preflight_diagnostic:stage_or_first_failure_changed')
        self.stage = stage

    def fail(self, error):
        if self.first_error is None:
            self.first_error = error
            self.native_child = readonly.actual_pages.native_failure_projection(error)
            # Reuse the original finite no-secret matcher. Bootstrap codes
            # come from its fixed source, never from caller-supplied allowlists.
            codes = boot.FAILURE_CODES | {'D_FT_claimed_preflight:' + token for token in LOCAL_PREDICATES}
            matched = boot.diagnostic_failure('UNCLASSIFIED', error,
                allowed_codes=codes, native_sample_attempted=self.stage == 'NATIVE_PAGES')['details']['failure_reason']
            if matched in boot.FAILURE_CODES:
                self.predicate = matched
            for token in LOCAL_PREDICATES:
                if matched == 'D_FT_claimed_preflight:' + token:
                    self.predicate = token
                    break


def failure_projection(worker, task, error):
    receipt = getattr(worker, DIAGNOSTIC_FIELD, None)
    valid = (type(receipt) is FailureReceipt and receipt.seal is DIAGNOSTIC_SEAL
        and receipt.worker is worker and receipt.key == diagnostic_key(worker, task)
        and receipt.first_error is error and receipt.stage in DIAGNOSTIC_STAGES
        and receipt.predicate in PROJECTED_PREDICATES | {'UNMAPPED'})
    name = type(error).__name__
    return dict(schema='bounded_claimed_preflight_first_failure_v4',
        stage=receipt.stage if valid else 'UNAVAILABLE',
        predicate=receipt.predicate if valid else 'UNMAPPED',
        exception_class=name if name in SAFE_EXCEPTION_CLASSES else 'OTHER',
        first_failure_preserved=bool(valid), raw_error_exported=False,
        admission_issued=False, engine_started=False,
        native_child=receipt.native_child if valid else None)


def run(worker, task):
    old = getattr(worker, DIAGNOSTIC_FIELD, None)
    if type(old) is FailureReceipt and old.seal is DIAGNOSTIC_SEAL and old.worker is worker:
        if old.key == diagnostic_key(worker, task):
            if old.first_error is not None:
                raise old.first_error
            raise ValueError('D_preflight_diagnostic:original_invocation_already_occupied_no_retry')
    receipt = FailureReceipt(worker, task)
    setattr(worker, DIAGNOSTIC_FIELD, receipt)
    try:
        return _run(worker, task, receipt)
    except Exception as error:
        receipt.fail(error)
        raise
