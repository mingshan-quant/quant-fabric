"""Matching v4 issuer consumer for the original shared resource contract.

This module is a source candidate, not installed authority. The normal Root/RUN
adoption must select the mechanically assembled fresh_resource and these exact
helpers. It leaves all issuance/catalog/Registry/budget/old-spend code intact.
"""
import fcntl,hashlib,importlib,re,sys,time,os,stat,ast,io,threading,types
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from qf_typed_engine_r1.source import need,read_source,checked_function,nested
from qf_typed_migration_r2 import loaded
import qf_current_eligible_common_r8 as common
import qf_current_eligible_p_r8 as dispatch
import qf_current_dispatch_selector_r8_r2 as selector
import qf_current_reader_binding_r8_r2 as reader_binding

ISSUER_SHA='694d81726a2c980224946d999351b997194776140f94c29b804aea84fe1b9cd3'
SCHEMA='worker_deterministic_resources_v5'
FIELDS=frozenset(('schema_version','generation','observed_utc','business_day',
    'ram_total_bytes','ram_available_bytes','d_free_bytes','d_project_net_growth_bytes',
    'active_compute_processes','temporary_peak_bytes','outstanding_task_ids','source_identity',
    'd_retained_growth_reservation_bytes','current_dispatch_cut','current_dispatch_cut_sha256',
    'current_dispatch_reader_source_sha256'))
NUMERIC=('ram_total_bytes','ram_available_bytes','d_free_bytes','d_project_net_growth_bytes',
    'active_compute_processes','temporary_peak_bytes','d_retained_growth_reservation_bytes')
RETIREMENT_EVENTS=frozenset(('task_retired_l02_decommissioned','task_retired','task_retired_decommissioned'))
RETIREMENT_SOURCE_SHA='be0e651f7c146e4d4d7c6c5e63930d9939b9d6c2ef1a57b1af12327dcd0af9ca'


def validate(value,limits,node,generation,now,tasks,proof,reader_sha,*,current_task=None,retained_reply_token=None,dispatch_view=None):
    """Deterministic gate under actual read/source wrapper; pure fixtures are not grants."""
    need(type(limits) is dict and all(type(limits.get(key)) is int and limits[key]>=0 for key in
         ('ram_peak_bytes','temporary_peak_bytes','max_output_bytes_per_execution','max_project_bytes_per_business_day')),
         'eligible_issuer_original_numeric_limits_required')
    need(type(value) is dict and value.get('canonical_authoritative') is True and
         value.get('credential_scope')=='node_bound' and value.get('runtime_instance_id')==generation and
         0<=(now-dispatch.instant(value['timestamp'])).total_seconds()<=90,
         'eligible_issuer_fresh_original_authenticated_node_required')
    resource=value.get('deterministic_resources')
    need(type(resource) is dict and set(resource)==FIELDS and resource['schema_version']==SCHEMA,
         'eligible_issuer_v4_complete_fields_required')
    day=(now.astimezone(timezone(timedelta(hours=8)))-timedelta(hours=6)).date().isoformat()
    need(resource['generation']==generation and resource['business_day']==day and
         0<=(now-dispatch.instant(resource['observed_utc'])).total_seconds()<=90 and
         resource['source_identity']==value.get('runtime_source_hash') and
         type(resource['source_identity']) is str and re.fullmatch('[0-9a-f]{64}',resource['source_identity']) is not None,
         'eligible_issuer_same_generation_source_day_fresh_required')
    need(all(type(resource[field]) is int and resource[field]>=0 for field in NUMERIC),
         'eligible_issuer_all_retained_numeric_fields_required')
    need(type(reader_sha) is str and re.fullmatch('[0-9a-f]{64}',reader_sha) is not None and
         resource['current_dispatch_reader_source_sha256']==reader_sha,
         'eligible_issuer_exact_current_reader_required')
    cut=resource['current_dispatch_cut']
    need(type(cut) is dict and common.digest(cut)==resource['current_dispatch_cut_sha256'] and
         cut.get('API_source_sha256')==dispatch.API_SHA and cut.get('dispatch_source_proof')==proof,
         'eligible_issuer_fixed_dispatch_source_cut_required')
    body=SimpleNamespace(node_id=node,worker_generation=generation,runtime_source_hash=resource['source_identity'],
                         retained_task_ids=cut['retained_task_ids'])
    # Recompute every current/retained field from the original complete issuer
    # read. Differing API/SQLite projection or a legacy omission cannot pass.
    reply=dispatch.project(tasks,value,body,proof,at=resource['observed_utc'],dispatch_view=dispatch_view)
    need(reply.get('complete') is True and reply.get('current_dispatch_cut')==cut and
         reply.get('current_dispatch_cut_sha256')==resource['current_dispatch_cut_sha256'],
         'eligible_issuer_current_canonical_cut_changed_or_incomplete')
    inventory=common.inventory(cut)
    need(inventory['current_unproven_task_ids']==[], 'eligible_issuer_current_dispatch_demand_UNKNOWN')
    need(type(resource['outstanding_task_ids']) is list and
         sorted(resource['outstanding_task_ids'])==inventory['current_delivered_task_ids'],
         'eligible_issuer_Worker_and_issuer_slot_set_differ')
    # A lease may expire after the observed cut. It still does not establish
    # child exit; canonical reconciliation and the actual Job join are needed.
    for row in cut['rows']:
        if row['original_dispatch_eligibility']!='ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS':
            need(selector.classification(row['original_dispatch_selector'],at=now.isoformat(),parse_instant=dispatch.instant)==row['original_dispatch_eligibility'],
                 'eligible_issuer_current_lease_domain_changed')
    if current_task is not None:
        claim=(dispatch_view.get('states',{}).get(current_task) or {})
        need(current_task in inventory['current_delivered_task_ids'] and
             claim.get('status') in {'claimed','running'} and claim.get('claimed_by')==node and
             claim.get('worker_generation')==generation and type(claim.get('claim_id')) is str and bool(claim['claim_id']) and
             now<dispatch.instant(claim.get('lease_expires_at')),
             'eligible_issuer_current_task_cannot_exempt_new_reservation')
    if retained_reply_token is not None:
        claim=(dispatch_view.get('states',{}).get(current_task) or {})
        need(claim.get('task_id')==current_task and current_task in inventory['current_delivered_task_ids'] and
             claim.get('status') in {'claimed','running'} and claim.get('claimed_by')==node and
             claim.get('worker_generation')==generation and type(claim.get('claim_id')) is str and bool(claim['claim_id']) and
             type(retained_reply_token) is str and len(retained_reply_token)==64 and
             hashlib.sha256(retained_reply_token.encode()).hexdigest()==claim.get('lease_token_sha256') and
             now<dispatch.instant(claim['lease_expires_at']), 'eligible_issuer_retained_reply_claim_identity')
    need(not [task for task in inventory['current_potential_task_ids'] if task!=current_task] and
         resource['active_compute_processes']<=(1 if current_task else 0),
         'eligible_issuer_conservative_single_current_compute_slot')
    # Historical numeric Hub output reservations are already in this v4
    # retained total. They are never silently subtracted by stale classification.
    need(resource['d_retained_growth_reservation_bytes']>=inventory['retained_numeric_Hub_output_reservation_bytes'],
         'eligible_issuer_retained_Hub_numeric_commitment_missing')
    need(resource['ram_total_bytes']>0 and resource['ram_available_bytes']-limits['ram_peak_bytes']>=
         (resource['ram_total_bytes']+3)//4,'eligible_issuer_RAM25_margin')
    peak=resource['temporary_peak_bytes']+limits['temporary_peak_bytes']
    need(resource['d_free_bytes']>=max(20*1024**3,2*peak),'eligible_issuer_D20GiB_two_peak_margin')
    additional=0 if current_task else limits['max_output_bytes_per_execution']
    need(limits['max_project_bytes_per_business_day']<=2_000_000_000 and
         resource['d_project_net_growth_bytes']+resource['d_retained_growth_reservation_bytes']+additional<=
         limits['max_project_bytes_per_business_day'], 'eligible_issuer_day_net_retained_and_new_cap')
    return value # original caller receives its unchanged authenticated node object



def bind_original_API_dependencies():
    """Use the existing protected API dependency tree in this native process.

    The physical issuer executable and -I/-B/-S contract stay unchanged. This
    fixed Source path does not process .pth/sitecustomize or caller paths and
    does not modify any file, service, interpreter or global environment.
    """
    need(sys.version_info[:2]==(3,11),'eligible_native_API_Python311_required')
    path=Path('/opt/quant-fabric/06_services/cloud-hub-api/venv/lib/python3.11/site-packages')
    need(path.resolve(strict=True)==path,'eligible_native_API_dependency_physical')
    before=[]
    for current in (path,*path.parents):
        info=current.lstat()
        need(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode) and
             info.st_uid==0 and info.st_mode & 0o022==0,
             'eligible_native_API_dependency_protection')
        before.append((current,(info.st_dev,info.st_ino,info.st_mode,info.st_uid,info.st_gid)))
    need(type(sys.path) is list,'eligible_native_API_dependency_path_container')
    if str(path) not in sys.path:
        sys.path.append(str(path))
    for current,expected in before:
        info=current.lstat()
        need((info.st_dev,info.st_ino,info.st_mode,info.st_uid,info.st_gid)==expected,
             'eligible_native_API_dependency_directory_changed')
    need(path.resolve(strict=True)==path,'eligible_native_API_dependency_physical')


def validate_selected(value,limits,node,generation,now,tasks,proof,reader_sha,*,current_task=None,retained_reply_token=None,dispatch_view=None,namespace_binding=None):
    if type(namespace_binding) is dict and namespace_binding.get('schema') == 'original_signed_catalog_owned_leaf_binding_v2':
        import qf_owned_leaf_resource_v2 as owned
        loaded.module(owned)
        return owned.validate(value,limits,node,generation,now,tasks,proof,reader_sha,
            namespace_binding,current_task=current_task,retained_reply_token=retained_reply_token,
            dispatch_view=dispatch_view,dispatch=dispatch,selector=selector)
    if namespace_binding is None:
        return validate(value,limits,node,generation,now,tasks,proof,reader_sha,
            current_task=current_task,retained_reply_token=retained_reply_token,dispatch_view=dispatch_view)
    import qf_finite_namespace_issuer_r19 as namespace
    loaded.module(namespace)
    return namespace.validate(value,limits,node,generation,now,tasks,proof,reader_sha,
        namespace_binding,current_task=current_task,retained_reply_token=retained_reply_token,
        dispatch_view=dispatch_view,dispatch=dispatch,selector=selector)


def read_resources(root,limits,node,generation,now,tasks,*,current_task=None,retained_reply_token=None,namespace_binding=None):
    """Actual original reads, fixed issuer/helper/API/reader, terminal re-read.

    API/reader binding is an explicitly unfilled source dependency while Main's
    exact internal readback is pending; no unproven pathname or old d588 reader
    is imported as a fallback. No application initializer is imported here.
    """
    start=time.monotonic();started=datetime.now(timezone.utc)
    for module in (sys.modules[__name__],dispatch,common):loaded.module(module)
    need(ISSUER_SHA is not None and dispatch.API_SOURCE_PATH is not None and dispatch.READER_SHA is not None and
         dispatch.READER_INCLUDE_LEGACY=='SOURCE_BOUND_CURRENT_API_BOOL',
         'eligible_issuer_actual_source_binding_not_fixed')
    issuer=sys.modules.get('research_deterministic_grant')
    need(issuer is not None,'eligible_issuer_original_loaded_consumer_required')
    for name in ('raw_file','physical','decode','latest_tasks'):
        checked_function(issuer,ISSUER_SHA,name)
    read_source(issuer.__file__,ISSUER_SHA)
    # Explicit native entry adoption: qualify the physical fixed original API
    # before its normal import. This is a real per-process import, not a forged
    # sys.modules view or a claim to reuse the separate service process object.
    # Main's qualified RUN owner/profile must bind main and its import closure.
    # FastAPI lifecycle startup is not invoked by this original module import.
    dispatch.read_API_source(dispatch.API_SOURCE_PATH)
    bind_original_API_dependencies()
    importlib.import_module('main')
    api=selector.loaded_api(dispatch.API_SOURCE_PATH)
    need(api.PROJECT_ROOT==root,'eligible_selector_loaded_API_same_root_required')
    proof,api_checker=dispatch.prove_api_and_checker(api)
    path=issuer.physical(root,'14_ledgers/latest_node_state.json')
    reader=reader_binding.load()
    owned_v2=(type(namespace_binding)is dict and
              namespace_binding.get('schema')=='original_signed_catalog_owned_leaf_binding_v2')
    def inventory():
        if not owned_v2:
            return reader_binding.inventory(root,include_legacy=api.READ_LEGACY_TASKS)
        selected_reader=reader_binding.load()
        need(selected_reader is reader and type(reader.MAX_LEDGER_SCAN_SECONDS)is float
             and reader.MAX_LEDGER_SCAN_SECONDS==2.0,'owned_v2_original_two_second_reader_required')
        original_seconds=reader.MAX_LEDGER_SCAN_SECONDS
        try:
            reader.MAX_LEDGER_SCAN_SECONDS=10.0
            result=reader.inventory_current_dispatch_snapshot_evidence(root,include_legacy=api.READ_LEGACY_TASKS)
        finally:
            reader.MAX_LEDGER_SCAN_SECONDS=original_seconds
        reader_binding.qualification(reader)
        states,evidence=result
        need(type(states)is dict and type(evidence)is dict
             and evidence.get('accepted_projection_complete_eof')is True
             and evidence.get('original_last_record_selection')is True
             and evidence.get('dispatch_fields_backfilled')is False,
             'owned_v2_complete_EOF_and_original_dispatch_required')
        return states,evidence
    # Reuse the exact API snapshot consumer under its original shared claim
    # lock. The original issuer last-row-only view may end in a legal retirement
    # control, so it cannot replace this complete command/history fold.
    with _original_claim_resource_lock(root):
        states,evidence=inventory()
        initial=issuer.decode(issuer.raw_file(path,16777216));nodes=initial.get('workers',initial)
        need(type(nodes) is dict and type(nodes.get(node)) is dict and
             reader.node_snapshot(root,node)==nodes[node], 'eligible_issuer_original_node_missing_or_changed')
        canonical_compatible(tasks,states)
        dispatch_view=selector.validate_reader_view(api,states,evidence,dispatch.read_API_source(dispatch.API_SOURCE_PATH),api_checker)
        result=validate_selected(nodes[node],limits,node,generation,now,states,proof,dispatch.READER_SHA,
                        current_task=current_task,retained_reply_token=retained_reply_token,dispatch_view=dispatch_view,namespace_binding=namespace_binding)
        terminal_states,terminal_evidence=inventory()
        need(terminal_states==states and terminal_evidence==evidence,
             'eligible_selector_terminal_last_record_changed')
        terminal_tasks=issuer.latest_tasks(root)
        canonical_compatible(terminal_tasks,states)
        need(terminal_states==states and
             reader.node_snapshot(root,node)==nodes[node] and
             issuer.decode(issuer.raw_file(path,16777216))==initial,
             'eligible_issuer_complete_current_double_read_changed')
        finished=datetime.now(timezone.utc)
        need(started<=finished and 0<=time.monotonic()-start<=10,'eligible_issuer_complete_read_time_or_clock_bound')
        validate_selected(nodes[node],limits,node,generation,finished,states,proof,dispatch.READER_SHA,
                 current_task=current_task,retained_reply_token=retained_reply_token,dispatch_view=dispatch_view,namespace_binding=namespace_binding)
        reader_binding.qualification(reader)
    for name in ('raw_file','physical','decode','latest_tasks'):
        checked_function(issuer,ISSUER_SHA,name)
    need(dispatch.source_proof_for_api(api,dispatch.read_API_source(dispatch.API_SOURCE_PATH))==proof,
         'eligible_issuer_dispatch_source_changed_during_read')
    for module in (sys.modules[__name__],dispatch,common):loaded.module(module)
    return result


def canonical_compatible(canonical,states):
    """Last canonical state must agree with every field it actually supplies.

    Legal retirement controls are preserved in the original canonical/history
    consumer and do not manufacture a task command or release old storage.
    The source-qualified complete snapshot folds them under original semantics;
    retained CP IDs still have to appear in its cut or full resource refuses.
    """
    need(type(canonical) is dict and type(states) is dict and len(canonical)<=1_000_000 and len(states)<=65536,
         'eligible_issuer_original_canonical_and_snapshot_bounds')
    relevant=('task_id','task_type','status','target_node','claimed_by','claim_id','worker_generation','lease_expires_at','params')
    for task_id,row in canonical.items():
        need(type(row) is dict and row.get('task_id')==task_id,'eligible_issuer_canonical_row_identity')
        if row.get('event') in RETIREMENT_EVENTS:
            need('status' not in row,'eligible_issuer_retirement_control_not_a_status_rewrite')
            continue # future dispatcher cannot claim/renew a no-status control
        snapshot=states.get(task_id)
        need(type(snapshot) is dict and all(((snapshot.get('params_object') is True and snapshot.get('params_sha256')==dispatch.sha(row[key])
              if type(row[key]) is dict else snapshot.get('params_object') is False and snapshot.get('params_sha256') is None)
             if key=='params' and snapshot.get('representation')=='fixed_Hub_D_lifecycle_commitment_fields_v2'
             else snapshot.get(key)==row[key]) for key in relevant if key in row),
             'eligible_issuer_canonical_projection_not_converged')


def _claim_context_standard_bindings():
    need(importlib is sys.modules.get('importlib') and
         Path is importlib.import_module('pathlib').Path and
         open is importlib.import_module('builtins').open and
         all(value is importlib.import_module(name) for name,value in
             (('os',os),('sys',sys),('io',io),('fcntl',fcntl),('stat',stat),
              ('threading',threading),('ast',ast))), 'claim_capability_stdlib_bindings')


def _claim_context_frame_binding():
    _claim_context_standard_bindings()
    need(types is importlib.import_module('types') and
         type(sys._getframe) is types.BuiltinFunctionType and
         sys._getframe.__name__=='_getframe' and sys._getframe.__self__ is sys and
         sys._getframe.__module__=='sys', 'claim_capability_native_frame_binding')


def _original_claim_fd_check(root, capability):
    """Verify the still-held original Linux flock; never acquire or convert it."""
    _claim_context_standard_bindings()
    need(type(capability) is tuple and len(capability)==6, 'claim_capability_shape')
    held, selected_root, pid, thread, device, inode = capability
    need(Path(root)==selected_root and selected_root.is_absolute() and
         selected_root.resolve(strict=True)==selected_root and
         all(type(v) is int for v in (pid,thread,device,inode)) and
         pid==os.getpid() and thread==threading.get_ident(), 'claim_capability_process_thread_root')
    need(type(held) in (io.BufferedRandom,io.BufferedReader,io.FileIO) and not held.closed,
         'claim_capability_original_file_object')
    fd=held.fileno()
    need(type(fd) is int and fd>=0, 'claim_capability_fd')
    path=selected_root/'14_ledgers/task_claim.lock'
    for item in (path,*path.parents):
        info=item.lstat()
        need(not stat.S_ISLNK(info.st_mode) and info.st_uid==0 and not info.st_mode&0o022,
             'claim_capability_path_protection')
    before=os.fstat(fd);physical=path.stat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_uid==0 and
         (before.st_dev,before.st_ino)==(physical.st_dev,physical.st_ino)==(device,inode),
         'claim_capability_inode')
    with open('/proc/self/fdinfo/'+str(fd),'rb') as stream:
        raw=stream.read(8193)
    need(len(raw)<=8192,'claim_capability_fdinfo_bound')
    lines=[line.split(b':',1)[1].strip().split() for line in raw.splitlines() if line.startswith(b'lock:')]
    need(len(lines)==1 and len(lines[0])==8,'claim_capability_live_flock')
    row=lines[0]
    need(row[1:4]==[b'FLOCK',b'ADVISORY',b'WRITE'] and row[4]==str(pid).encode() and
         row[6:]==[b'0',b'EOF'],'claim_capability_live_exclusive_owner')
    parts=row[5].split(b':')
    need(len(parts)==3 and (int(parts[0],16),int(parts[1],16),int(parts[2]))==
         (os.major(device),os.minor(device),inode),'claim_capability_fdinfo_inode')
    after=os.fstat(fd)
    need((after.st_dev,after.st_ino)==(device,inode) and held.fileno()==fd and not held.closed and
         (path.stat().st_dev,path.stat().st_ino)==(device,inode),'claim_capability_terminal_identity')
    return True


def original_api_claim_capability(root):
    """Only an actual Source-qualified original API frame may supply its lock."""
    _claim_context_frame_binding()
    frame=sys._getframe(1)
    selected=None
    for _ in range(8):
        if frame is None:break
        need(type(frame) is types.FrameType,'claim_capability_real_frame')
        if frame.f_globals.get('__file__')==str(dispatch.API_SOURCE_PATH) and frame.f_code.co_name in {
                'claim_task_atomically','replay_active_claim_reply','renew_worker_task_lease'}:
            need(selected is None,'claim_capability_ambiguous_API_frame');selected=frame
        frame=frame.f_back
    if selected is None:return None
    api=selector.loaded_api(dispatch.API_SOURCE_PATH)
    raw=dispatch.read_API_source(dispatch.API_SOURCE_PATH)
    checker=dispatch.api_function_factory(api,raw)
    fn=checker(api,raw,selected.f_code.co_name)
    need(selected.f_globals is vars(api) and selected.f_code is fn.__code__ and
         Path(root)==api.PROJECT_ROOT==Path('/opt/quant-fabric') and
         api.TASK_CLAIM_LOCK==Path(root)/'14_ledgers/task_claim.lock',
         'claim_capability_original_API_Code_and_root')
    name='lifecycle_lock' if selected.f_code.co_name=='renew_worker_task_lease' else 'lock'
    held=selected.f_locals.get(name)
    need(type(held) in (io.BufferedRandom,io.BufferedReader,io.FileIO) and not held.closed,
         'claim_capability_API_local_lock')
    info=os.fstat(held.fileno())
    capability=(held,Path(root),os.getpid(),threading.get_ident(),info.st_dev,info.st_ino)
    _original_claim_fd_check(root,capability)
    return capability


def validate_original_claim_capability(root, capability):
    if capability is None:return False
    return _original_claim_fd_check(root,capability)


def _original_claim_recheck_capability(root):
    """Dynamic state stays in the original g recheck closure, never module IO."""
    _claim_context_frame_binding()
    issuer=sys.modules.get('research_deterministic_grant')
    if issuer is None:return None
    frame=sys._getframe(1);selected=None
    for _ in range(8):
        if frame is None:break
        need(type(frame) is types.FrameType,'claim_capability_real_frame')
        if frame.f_globals is vars(issuer) and frame.f_code.co_name=='recheck':
            need(selected is None,'claim_capability_ambiguous_recheck_frame');selected=frame
        frame=frame.f_back
    if selected is None:return None
    raw=read_source(issuer.__file__,ISSUER_SHA)
    compiled=compile(raw,issuer.__file__,'exec',dont_inherit=True)
    declaration=next(n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef) and n.name=='claim_guard')
    loaded.function(issuer.claim_guard,nested(compiled,'claim_guard'),declaration,issuer,compiled)
    need(selected.f_code==nested(compiled,'claim_guard','recheck'), 'claim_capability_original_recheck_Code')
    capability=selected.f_locals.get('claim_capability')
    validate_original_claim_capability(root,capability)
    return capability


@contextmanager
def _original_claim_resource_lock(root):
    capability=_original_claim_recheck_capability(root)
    if capability is None:
        issuer=sys.modules['research_deterministic_grant']
        with issuer.physical(root,'14_ledgers/task_claim.lock').open('rb') as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
            yield
    else:
        _original_claim_fd_check(root,capability)
        try:yield
        finally:_original_claim_fd_check(root,capability)


@contextmanager
def original_resource_writer_claim_guard(root):
    """Original issuer writers use claim SH before supply/admission EX_NB."""
    issuer=sys.modules['research_deterministic_grant']
    with issuer.physical(root,'14_ledgers/task_claim.lock').open('rb') as lock:
        before=os.fstat(lock.fileno());path=Path(root)/'14_ledgers/task_claim.lock'
        need((before.st_dev,before.st_ino)==(path.stat().st_dev,path.stat().st_ino),'writer_claim_inode')
        fcntl.flock(lock.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
        try:yield
        finally:
            after=os.fstat(lock.fileno())
            need((before.st_dev,before.st_ino)==(after.st_dev,after.st_ino)==
                 (path.stat().st_dev,path.stat().st_ino),'writer_claim_terminal_inode')
