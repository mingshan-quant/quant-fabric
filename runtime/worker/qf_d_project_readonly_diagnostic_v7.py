"""Unadopted original-dispatch all11 readonly directory-page observer.

Reuses original package/custody/scope extension and native pages. Directory
state is a bounded in-memory observation cache; no research checkpoint, node
configuration, lease, reservation or admission state is created or changed.
"""
from copy import deepcopy
import qf_d_readonly_alias_inventory_v1 as alias_stock
from datetime import datetime,timezone,timedelta
from pathlib import Path,PureWindowsPath
import hashlib,os,sys,time
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import Checkpoint,decode,plain
import qf_d_readonly_bootstrap as boot
import qf_d_paged_sampling as paged
import qf_d_native_pages as pages
import qf_d_scope_extension as extension_source
import qf_d_project_native_pages_diagnostic_v7 as actual_pages
import qf_d_project_observer as observer
import qf_d_resource_producer as resources
import qf_d_day_charge as day

MODE=observer.MODE
SCHEMA='original_unadopted_all11_readonly_observation_v1'
CACHE='_d_unadopted_readonly_observer'
PAGED_SHA='2c5d4fc1e311d41006a1cd70420c361d54d9e6a5937e1540be01bba9e4d01a30'
NATIVE_SHA=observer.project.PAGES_SHA
MEMBERS=('qf_d_project_readonly_diagnostic_v7.py','qf_d_project_observer.py','qf_d_project_allocation.py',
    'qf_d_resource_producer.py','qf_d_day_charge.py','qf_d_paged_sampling.py','qf_d_native_pages.py',
    'qf_d_project_native_pages_diagnostic_v7.py','qf_d_readonly_alias_inventory_v1.py',
    'qf_freqtrade_candidate_health.py','qf_process_scope.py')
ORIGINAL_MEMBERS=(*boot.READ_CLOSURE,boot.DESCRIPTOR_MEMBER,boot.POLICY_MEMBER,
    extension_source.MODULE,extension_source.MEMBER,extension_source.OWNER_MEMBER,extension_source.SOP_MEMBER)


def need(ok,reason):c.require(ok,'D_readonly_project:'+reason)


def package(worker,task):
    descriptor,policy,proof=boot.package_materials(worker,task)
    extension=proof.get('scope_extension')
    need(type(extension) is dict and extension.get('original_eight_roots_preserved') is True
        and len(extension['scope']['persistent_roots'])==11 and
        c.scope_identity(extension['scope'])==extension['scope_sha256'],
        'original_full_eleven_scope_extension_required')
    root=Path(proof['release_dir']);deadline=time.monotonic()+5
    manifest=boot.strict_json(boot.read(root/'worker_release_manifest.json',256*1024,deadline))
    need(boot.manifest_identity(manifest)==proof['manifest_identity_hash'],'manifest_changed')
    rows={r['path']:r for r in manifest['files']};pins={};budget=512*1024
    for name in MEMBERS:
        row=rows.get(name,{})
        need(type(row.get('size_bytes')) is int and 0<row['size_bytes']<=budget,'observer_member_missing_or_bound')
        budget-=row['size_bytes'];raw=boot.read(root/name,row['size_bytes'],deadline)
        need(len(raw)==row['size_bytes'] and hashlib.sha256(raw).hexdigest()==row.get('sha256'),
            'observer_member_changed')
        pins[name]=row['sha256']
    budget=3*1024*1024
    for name in ORIGINAL_MEMBERS:
        if name in pins:continue
        row=rows.get(name,{})
        need(type(row.get('size_bytes')) is int and 0<row['size_bytes']<=budget,'original_member_missing_or_bound')
        budget-=row['size_bytes'];raw=boot.read(root/name,row['size_bytes'],deadline)
        need(len(raw)==row['size_bytes'] and hashlib.sha256(raw).hexdigest()==row.get('sha256'),
            'original_member_changed')
        pins[name]=row['sha256']
    need(pins['local_worker_client.py']==worker._runtime_source_hash,'original_worker_source_changed')
    for module,name in ((sys.modules[__name__],'qf_d_project_readonly_diagnostic_v7.py'),
            (c,'qf_d_storage/consumer.py'),(boot,'qf_d_readonly_bootstrap.py'),
            (extension_source,'qf_d_scope_extension.py'),(paged,'qf_d_paged_sampling.py'),
            (pages,'qf_d_native_pages.py'),(actual_pages,'qf_d_project_native_pages_diagnostic_v7.py'),(alias_stock,'qf_d_readonly_alias_inventory_v1.py'),
            (observer,'qf_d_project_observer.py'),(observer.project,'qf_d_project_allocation.py'),
            (resources,'qf_d_resource_producer.py'),(day,'qf_d_day_charge.py')):
        need(Path(module.__file__).absolute()==root/name and
            hashlib.sha256(boot.read(root/name,2*1024*1024,deadline)).hexdigest()==pins[name],
            'imported_observer_source_mismatch')
    need(pins['qf_d_native_pages.py']==NATIVE_SHA and pins['qf_d_paged_sampling.py']==PAGED_SHA,
        'original_page_primitive_changed')
    temp=(policy['rules']['L01_roots'])['temp'];plain(Path(temp))
    need(PureWindowsPath(temp).drive.upper()=='D:' and Path(temp).is_dir(),'original_existing_D_temp_required')
    return {'scope':deepcopy(extension['scope']),'scope_sha256':extension['scope_sha256'],
        'base_scope':deepcopy(extension['base_scope']),'temp':temp,'package':proof,'pins':pins,
        'runtime_source_sha256':worker._runtime_source_hash,'generation':worker._runtime_instance_id}


def same_identity(worker,binding):
    lock=worker._instance_lock_handle
    need(lock is not None and not lock.closed and worker._runtime_source_hash==binding['runtime_source_sha256']
        and worker._runtime_instance_id==binding['generation'],'original_instance_or_runtime_changed')
    root=Path(binding['package']['release_dir']);deadline=time.monotonic()+5
    manifest=boot.strict_json(boot.read(root/'worker_release_manifest.json',256*1024,deadline))
    need(boot.manifest_identity(manifest)==binding['package']['manifest_identity_hash'],'manifest_changed')
    rows={r['path']:r for r in manifest['files']};budget=4*1024*1024
    need(binding['pins'].get('local_worker_client.py')==binding['runtime_source_sha256'],
        'original_worker_pin_missing')
    for name,sha in binding['pins'].items():
        row=rows.get(name,{})
        need(row.get('sha256')==sha and type(row.get('size_bytes')) is int and
            0<row['size_bytes']<=budget,'terminal_source_member_changed_or_bound')
        budget-=row['size_bytes']
        need(hashlib.sha256(boot.read(root/name,row['size_bytes'],deadline)).hexdigest()==sha,'observer_source_changed')
    need(time.monotonic()<deadline,'terminal_source_deadline')


def journal_to(native,before,target,nodes,queue,scope,*,deadline,clock=time.monotonic):
    cursor=before;events=0
    for _ in range(paged.MAX_PAGES):
        need(clock()<deadline,'journal_deadline');page=native.changes(cursor,target)
        need(clock()<deadline,'journal_completion_deadline')
        need(type(page) is dict and type(page.get('events')) is list,'journal_shape_unknown')
        events+=len(page['events']);need(events<=8192,'journal_event_bound')
        paged.invalidate(nodes,queue,page['events'],scope)
        # The original invalidator watches present objects. This readonly
        # baseline also watches their ancestry: an ancestor rename/move can
        # change root membership without touching a retained child ID.
        changed={event[key] for event in page['events'] for key in ('id','parent')}
        for path,node in nodes.items():
            if changed.intersection(node.get('ancestor_ids',())) and path not in queue:queue.append(path)
        need(len(queue)<=paged.MAX_DIRS,'ancestor_dirty_queue_bound')
        mark=page['watermark']
        need(mark['journal_id']==before['journal_id']==target['journal_id'] and
            mark['volume']['volume_id']==before['volume']['volume_id']==target['volume']['volume_id'] and
            cursor['next']<=mark['next']<=target['next'],'journal_identity_or_range')
        if page['complete'] is True:
            need(mark['next']==target['next'],'journal_incomplete_watermark');return target
        need(mark['next']>cursor['next'],'journal_no_progress');cursor=mark
    raise ValueError('D_readonly_project:journal_page_bound_UNKNOWN')


def advance(previous,scope,native,*,clock=time.monotonic,timestamp=lambda:datetime.now(timezone.utc).isoformat(),deadline=None):
    """Actual original directory-page/invalidation algorithms, without stage writes."""
    started=timestamp();tick=clock();local_deadline=tick+paged.MAX_SECONDS
    if deadline is not None:
        need(type(deadline) in (int,float) and tick<deadline<=local_deadline,'shared_page_deadline_invalid')
        local_deadline=deadline
    deadline=local_deadline;scope_sha=c.scope_identity(scope)
    need(len(scope['persistent_roots'])==11,'eleven_roots_required')
    before=native.head();need(clock()<deadline,'native_head_deadline')
    if previous is None:
        nodes={};queue=list(scope['persistent_roots']);first_started=started
    else:
        need(previous['scope_sha256']==scope_sha,'cache_scope_changed')
        nodes=deepcopy(previous['nodes']);queue=deepcopy(previous['queue']);first_started=previous['first_started_at']
        journal_to(native,previous['watermark'],before,nodes,queue,scope,deadline=deadline,clock=clock)
    scanned=0
    while queue and scanned<paged.MAX_PAGES:
        need(clock()<deadline,'native_page_deadline');path=queue.pop(0);old=nodes.get(path)
        page=native.directory(path);paged.page_validate(page,path,scope,old)
        need(type(page.get('allocated_upper_bound_bytes')) is int and
            page['allocated_upper_bound_bytes']>=page['allocated_bytes'] and
            ((not page.get('absent') and page.get('directory_streams_queried') is True) or
                (page.get('absent') is True and page.get('directory_streams_queried') is False and
                 page.get('absence_upper_from_original_parent_enumeration') is True and
                 page.get('absence_verified_by_parent_enumeration') is True and
                 page['allocated_upper_bound_bytes']==page['allocated_bytes']==0 and not page['ids'] and not page['children'])) and
            type(page.get('ancestor_ids')) is list and bool(page['ancestor_ids']),
            'native_directory_stream_upper_or_ancestry_UNKNOWN')
        # Only a real original native parent-enumeration absence proof is zero
        # for this currently absent object. Ancestor USN/root checks retain it;
        # this is not historical baseline/pending zero or omitted root scope.
        old_children=set(old['children']) if old else set();new_children=set(page['children'])
        for child in old_children-new_children:
            for stale in list(nodes):
                if paged.contained(stale,child):nodes.pop(stale)
            queue=[p for p in queue if not paged.contained(p,child)]
        nodes[path]=page
        for child in page['children']:
            if child not in nodes and child not in queue:queue.append(child)
        scanned+=1;need(len(set(nodes)|set(queue))<=paged.MAX_DIRS,'directory_bound')
        need(sum(len(p['ids']) for p in nodes.values())<=paged.MAX_OBJECTS and
            sum(len(p['stock_records']) for p in nodes.values())<=paged.MAX_OBJECTS,'object_bound')
        need(sum(len(c.encoded(p)) for p in nodes.values())<=paged.MAX_INDEX_BYTES,'index_byte_bound')
    # Complete native USN coverage after the scans catches concurrent changes.
    target=native.head();journal_to(native,before,target,nodes,queue,scope,deadline=deadline,clock=clock)
    complete=not queue
    if complete:
        need(all(root in nodes for root in scope['persistent_roots']),'root_coverage_incomplete')
        stock=alias_stock.summarize([record for page in nodes.values() for record in page['stock_records']])
        need(native.verify_roots(scope,nodes) is True,'native_root_anchor_UNKNOWN')
        final=native.head();journal_to(native,target,final,nodes,queue,scope,deadline=deadline,clock=clock)
        target=final;complete=not queue
    observed=timestamp();need(tick<=clock()<deadline and c.instant(observed)>=c.instant(started),
        'observation_deadline_or_rollback')
    sample={'schema':'original_readonly_directory_page_observation_v1','scope_sha256':scope_sha,
        'root_count':11,'status':'COMPLETE' if complete else 'PARTIAL','started_at':started,'observed_at':observed,
        'first_page_started_at':first_started,'volume':target['volume'],'directory_pages':len(nodes),
        'pending_directory_pages':len(queue),'scanned_this_call':scanned,'completeness_watermark':target,
        'allocated_lower_bound_bytes':stock['allocated_lower_bound_bytes'] if complete else None,
        'readonly_alias_stock_inventory':stock if complete else None,
        'allocated_upper_bound_bytes':sum(p['allocated_upper_bound_bytes'] for p in nodes.values()) if complete else None,
        'directory_DATA_stream_upper_bound_qualified':complete,
        'global_atomic_snapshot_qualified':False,'USN_covers_completed_page_interval':complete,
        'native_absent_root_count':sum(p.get('absent') is True for p in nodes.values()) if complete else None,
        'absence_basis':'ORIGINAL_NATIVE_PARENT_ENUMERATION_ANCESTORS_AND_USN_RECHECK',
        'full_business_day_journal_coverage':False,'measured_day_net_growth_bytes':None,
        'historical_usage':'UNKNOWN_NOT_RESET','execution_eligible':False,'checkpoint_written':False}
    return {'scope_sha256':scope_sha,'nodes':nodes,'queue':queue,'watermark':target,
        'first_started_at':first_started,'sample':sample}


def checkpoint_observation(binding):
    # One source-nominated original path, not a disk-wide absence claim or a
    # brand new Checkpoint.load() sequence0/empty-reservations projection.
    path=Path(str(PureWindowsPath(binding['temp'])/'research-d-io'));plain(path);head=path/'checkpoint.json';plain(head)
    unknown={'status':'UNKNOWN_NOT_EMPTY','head_sha256':None,'occupied_task_ids':None,
        'checkpoint_growth_reservation_bytes':None,'checkpoint_peak_reservation_bytes':None,
        'external_pending_complete':False,'other_checkpoint_coverage':'UNKNOWN','checkpoint_written':False}
    if not head.is_file():return dict(unknown,reason='SOURCE_NOMINATED_HEAD_ABSENT_NOT_ZERO')
    def forbidden():raise ValueError('readonly_checkpoint_write_forbidden')
    def reader(scope):
        # Original __init__ performs mkdir even for an existing directory.
        # Reuse only its bounded read/load/recovery methods without any create.
        value=Checkpoint.__new__(Checkpoint);value.path=path.absolute();value.scope=scope
        value.scope_hash=c.scope_identity(scope);value.guard=forbidden;value.fault=lambda phase:None
        return value
    cp=reader(binding['scope'])
    reference=decode(cp.read('checkpoint.json'));state=decode(cp.read(reference['path']))
    scopes={c.scope_identity(binding['scope']):binding['scope'],c.scope_identity(binding['base_scope']):binding['base_scope']}
    need(state['scope_sha256'] in scopes,'existing_checkpoint_scope_unknown')
    cp=reader(scopes[state['scope_sha256']])
    before=cp.load();need(before[1] is not None,'existing_head_disappeared_UNKNOWN_not_zero')
    recovery=cp.recovery();summary=resources.checkpoint_inventory(recovery)
    charge=day.recovery_observation(cp)
    # Consume any actual complete original page index; no stage/init/recover.
    original_sample=None;index_status='NO_PAGE_FIELD_NOT_ZERO'
    if paged.FIELD in state:
        _,nodes,queue=paged.read_index(cp,state)
        original_sample=paged.current_sample(cp) if not queue else None
        index_status='READ_COMPLETE_ORIGINAL_INDEX' if original_sample is not None else 'PARTIAL_ORIGINAL_INDEX'
    need(cp.load()==before and cp.recovery()==recovery,'original_checkpoint_changed')
    return {**summary,'status':'READBACK_ONLY','scope_sha256':cp.scope_hash,
        'retained_positive_charge':charge,'original_complete_page_sample':original_sample,
        'original_page_index_status':index_status,'other_checkpoint_coverage':'UNKNOWN','checkpoint_written':False}


def run(worker,task):
    """Selected by the actual Worker.execute_task bootstrap branch, unadopted."""
    params=task.get('params') or {}
    need(type(params.get('D_project_observer')) is str and params['D_project_observer']==MODE,
        'explicit_selector_unknown')
    action=params.get('D_project_observer_action','advance')
    need(type(action) is str and action in ('advance','restart_pages'),'explicit_page_action_unknown')
    need(str(task.get('task_type','')).lower().replace('-','_') in ('system_observability','worker_system_observability')
        and 'D_first_adopt' not in params and 'D_forward_maintenance' not in params
        and params.get('D_storage_readonly')=='worker_D_local_facts_r2' and
        all(params.get(k) is True for k in ('read_only','no_model_call','live_forbidden','deploy_forbidden')),
        'original_readonly_no_model_contract_required')
    saved=deepcopy(task);custody=boot.original_custody(worker,saved);binding=package(worker,saved)
    lock=worker._research_d_state_lock
    need(lock.acquire(blocking=False),'original_state_busy')
    try:
        previous=getattr(worker,CACHE,None)
        if action=='restart_pages':previous=None # observation cache only; original checkpoint remains untouched
        if previous is not None:
            need(previous['binding']==binding,'prior_cache_binding_changed_UNKNOWN')
            previous=previous['pages']
        need(boot.original_custody(worker,saved)==custody,'custody_changed_before_native')
        staged=advance(previous,binding['scope'],actual_pages.NativePages(binding['temp']))
        checkpoint=checkpoint_observation(binding);same_identity(worker,binding)
        need(boot.original_custody(worker,saved)==custody,'custody_changed_after_native')
        now=datetime.now(timezone.utc);sample=staged['sample']
        need(0<=(now-c.instant(sample['observed_at'])).total_seconds()<=300,'page_observation_stale')
        report={'schema':SCHEMA,**custody,'generation':binding['generation'],
            'runtime_source_sha256':binding['runtime_source_sha256'],'scope_sha256':binding['scope_sha256'],
            'installed_material_binding':binding['package'],'source_pins':binding['pins'],
            'all11_page_observation':sample,'original_checkpoint':checkpoint,'external_pending_bytes':None,
            'external_pending_complete':False,'external_input_index_complete':False,'all_writer_coverage':'UNKNOWN',
            'historical_usage':'UNKNOWN_NOT_RESET','execution_eligible':False,'engine_started':False,
            'admission_issued':False,'first_adoption_performed':False,'config_written':False,
            'research_required_set':False,'checkpoint_written':False,'new_ledger':False,'refund':False}
        result={'status':'success','summary':'unadopted_readonly_all11_pages_not_D_qualification',
            'details':report,'evidence_count':0}
        need(boot.result_fits_submission(worker,saved,result),'original_complete_submission_bound')
        setattr(worker,CACHE,{'binding':binding,'pages':staged,'checkpoint':checkpoint})
        return result
    finally:lock.release()


def cached_heartbeat(worker):
    """Reuse the latest <=300s COMPLETE sample. Never start a directory scan."""
    unknown={'schema':SCHEMA,'status':'UNKNOWN','all11':None,'all11_page_observation':None,'original_checkpoint':None,
        'external_pending_bytes':None,'execution_eligible':False,'checkpoint_written':False,
        'config_written':False,'research_required_set':False,'boundary_candidate':None}
    lock=worker._research_d_state_lock
    if not lock.acquire(blocking=False):return dict(unknown,reason='ORIGINAL_STATE_LOCK_BUSY')
    try:
        initial_clock=datetime.now(timezone.utc)
        cache=getattr(worker,CACHE,None)
        if cache is None:return dict(unknown,reason='original_D_unbound_without_original_claimed_package')
        need(type(cache) is dict,'no_original_claimed_package_binding')
        binding=cache['binding'];staged=cache['pages'];sample=staged['sample']
        need(sample['status']=='COMPLETE','partial_pages_never_baseline')
        same_identity(worker,binding);checkpoint=checkpoint_observation(binding)
        now=datetime.now(timezone.utc)
        need(0<=(now-c.instant(sample['observed_at'])).total_seconds()<=300,'complete_sample_stale')
        # Journal-only revalidation; actual full pages retain their timestamps.
        native=actual_pages.NativePages(binding['temp'])
        need(native.verify_roots(binding['scope'],staged['nodes']) is True,'native_root_anchor_UNKNOWN')
        target=native.head();queue=[]
        journal_to(native,staged['watermark'],target,staged['nodes'],queue,binding['scope'],
            deadline=time.monotonic()+16)
        need(not queue,'cached_project_changed_UNKNOWN')
        edge=observer.next_boundary(now)
        boundary=deepcopy(cache.get('boundary_candidate'))
        if 0<(edge-now).total_seconds()<=2:
            alignment_tick=time.monotonic()
            while datetime.now(timezone.utc)<=edge:
                need(0<=(datetime.now(timezone.utc)-now).total_seconds()<=2.1 and
                    0<=time.monotonic()-alignment_tick<=2.1,
                    'boundary_clock_rollback_or_deadline')
                time.sleep(.01)
            need(0<=time.monotonic()-alignment_tick<=2.1,'boundary_alignment_monotonic_deadline')
            need(native.verify_roots(binding['scope'],staged['nodes']) is True,'native_root_anchor_UNKNOWN')
            final=native.head();journal_to(native,target,final,staged['nodes'],queue,binding['scope'],
                deadline=time.monotonic()+16)
            need(not queue,'boundary_project_changed_UNKNOWN')
            boundary={'boundary_utc':edge.isoformat(),'baseline_allocated_lower_bound_bytes':sample['allocated_lower_bound_bytes'],
                'upper_bound_bytes':None,'measurement':'actual_complete_pages_plus_continuous_USN_to_boundary',
                'directory_stream_upper_unknown':True,'daily_ledger_installed':False}
        same_identity(worker,binding);final_clock=datetime.now(timezone.utc)
        need(final_clock>=initial_clock and final_clock>=now and
            0<=(final_clock-c.instant(sample['observed_at'])).total_seconds()<=300 and
            (boundary is None or c.instant(boundary['boundary_utc'])<=final_clock),
            'terminal_complete_sample_stale_rollback_or_future_boundary')
        if boundary is not None:
            cache['boundary_candidate']=deepcopy(boundary)
        return {'schema':SCHEMA,'status':'COMPLETE_CACHED_READONLY_OBSERVATION','generation':binding['generation'],
            'runtime_source_sha256':binding['runtime_source_sha256'],'scope_sha256':binding['scope_sha256'],
            'sample_sha256':c.digest(sample),'all11_page_observation':deepcopy(sample),
            'original_checkpoint':checkpoint,'boundary_candidate':boundary,'external_pending_bytes':None,
            'execution_eligible':False,'checkpoint_written':False,'config_written':False,'research_required_set':False}
    except (ValueError,OSError,KeyError,TypeError):return dict(unknown,reason='CACHE_NATIVE_OR_CHECKPOINT_UNKNOWN')
    finally:lock.release()


def boundary_tick(worker):
    """Original heartbeat-thread entry before slow ordinary metrics/transport.

    Only an already COMPLETE in-memory unadopted observation is eligible for
    journal/root revalidation. No claim, adoption, directory scan or write.
    """
    cache=getattr(worker,CACHE,None)
    if getattr(worker,'_research_d_io',None) is not None or type(cache) is not dict:
        return None
    if cache.get('pages',{}).get('sample',{}).get('status')!='COMPLETE':return None
    return cached_heartbeat(worker)
