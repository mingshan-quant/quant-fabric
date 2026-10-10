"""Resumable allocation observations IN the original checkpoint, never a ledger.

Directory pages contain native allocated bytes, not content or logical length.
Continuous NTFS journal coverage invalidates changed directory pages. Initial
absence needs a pinned, enumerated parent; an old existing root disappearing is
not silently treated as cleanup. One call scans at most eight directories.
"""
from copy import deepcopy
import os
from pathlib import PureWindowsPath
import time
import uuid

from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import decode,plain,MAX_RECORD
from qf_d_storage.sampler import utc

FIELD='original_allocated_sampling_r2'
CONTROL_FIELD='original_allocated_sampling_control_r3'
MAX_DIRS=4096
MAX_OBJECTS=131072
MAX_INDEX_BYTES=32*1024*1024
MAX_PAGES=8
MAX_SECONDS=75


def control_used(state):
    return max((state.get(FIELD) or {}).get('control_write_bound_used',0),
               (state.get(CONTROL_FIELD) or {}).get('used_bytes',0))


def validate_charge(before,charge):
    c.require(charge['schema']==CONTROL_FIELD
        and type(charge['charged_bytes']) is int and charge['charged_bytes']>0
        and charge['used_bytes']==control_used(before)+charge['charged_bytes']
        and 0<charge['used_bytes']<=charge['allowance_bytes']<=256*1024*1024
        and charge['refund'] is False,'paged_charge_monotonic_bound')


def precharge(cp,state,head,boundary,extra,allowance):
    """First write is original pending intent containing the full reserved bound.

    Unlike a data-page commit, no loose immutable blob may precede this intent.
    A partial pending write is an unknown occupied transaction, never retried or
    refunded. Valid pending intents use the same explicit forward recovery.
    """
    from qf_d_scope_forward import promote_head
    c.require(cp.load()[1]==head,'checkpoint_cas_conflict')
    proposed=deepcopy(state)
    charge={'schema':CONTROL_FIELD,'used_bytes':control_used(state)+extra,
            'charged_bytes':extra,'allowance_bytes':allowance,'refund':False,
            'prior_state':decode(cp.read('checkpoint.json'))}
    validate_charge(state,charge)
    proposed[CONTROL_FIELD]=charge
    proposed.update(sequence=state['sequence']+1,previous_head_sha256=head,
                    last_boundary=boundary,last_operation='allocated-sampling-charge-r3')
    reference={'path':'state-'+c.digest(proposed)+'.json','sha256':c.digest(proposed)}
    intent={'schema':'storage_checkpoint_intent_v1','before_head':head,'after':reference,
            'operation':'allocated-sampling-charge-r3','boundary':boundary,'proposed_state':proposed}
    raw=c.encoded(intent)
    c.require(len(raw)<=MAX_RECORD,'paged_charge_intent_bound')
    pending=cp.path/'pending.json';plain(pending)
    with pending.open('xb') as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    cp.sync_directory();cp.fault('charge_intent_durable')
    cp.immutable('intent',intent)
    cp.immutable('state',proposed);cp.fault('charge_state_durable')
    c.require(cp.load()[1]==head and cp.read('pending.json')==raw,'paged_charge_CAS')
    promote_head(cp,reference,cp.fault,'charge')
    c.require(cp.load()[1]==c.digest(reference) and cp.read('pending.json')==raw,'paged_charge_readback')
    pending.unlink();cp.sync_directory()
    return cp.load()


def contained(path, root):
    p,r=PureWindowsPath(path),PureWindowsPath(root)
    return p==r or r in p.parents


def ref_read(cp, ref):
    value=decode(cp.read(ref['path']))
    c.require(c.digest(value)==ref['sha256'],'paged_index_hash_changed')
    return value


def read_index(cp, state):
    meta=state.get(FIELD)
    if meta is None:return None,{},[]
    c.require(meta['scope_sha256']==cp.scope_hash and len(meta['nodes'])<=32,
              'paged_index_scope_or_bound')
    nodes={};size=0
    for ref in meta['nodes']:
        rows=ref_read(cp,ref)
        c.require(type(rows) is list and len(rows)<=128,'paged_map_row_bound')
        for path,page_ref in rows:
            c.require(path not in nodes,'paged_duplicate_directory')
            page=ref_read(cp,page_ref);size+=len(c.encoded(page))
            c.require(size<=MAX_INDEX_BYTES and len(nodes)<MAX_DIRS,'paged_index_bound')
            c.require(page['path']==path,'paged_directory_identity')
            nodes[path]=page
    queue=ref_read(cp,meta['queue'])
    c.require(len(nodes)<=MAX_DIRS and len(queue)<=MAX_DIRS
              and size<=MAX_INDEX_BYTES,'paged_index_bound')
    return deepcopy(meta),nodes,queue


def invalidate(nodes, queue, events, scope):
    # Unknown outside-volume events do not imply project writes. Creation or
    # movement INTO a known parent invalidates that parent and discovers the
    # new subtree. Old IDs catch deletion and movement OUT of the namespace.
    watchers={}
    for path,page in nodes.items():
        for fid in page['ids']:
            watchers.setdefault(fid,set()).add(path)
        if page.get('absent'):
            for fid in page.get('ancestor_ids',[]):
                watchers.setdefault(fid,set()).add(path)
    touched=set()
    for event in events:
        c.require(not (event.get('reason',0)&0x2000 and event['id'] in watchers
                       and event['parent'] not in watchers),
                  'paged_move_outside_known_project_requires_reconciliation')
        touched.update(watchers.get(event['id'],()))
        touched.update(watchers.get(event['parent'],()))
    # Root anchors are rechecked on every sealed observation by native code.
    for path in sorted(touched):
        if path not in queue:queue.append(path)
    c.require(len(queue)<=MAX_DIRS,'paged_dirty_queue_bound')


def page_validate(page, path, scope, old=None):
    c.require(page['path']==path and any(contained(path,r) for r in scope['persistent_roots']),
              'paged_path_outside_scope')
    c.require(type(page['allocated_bytes']) is int and page['allocated_bytes']>=0
              and type(page['ids']) is list and len(page['ids'])<=16385
              and type(page['children']) is list and len(page['children'])<=MAX_DIRS,
              'paged_native_shape')
    c.require(len(page['ids'])==len(set(page['ids'])),'paged_aliased_object')
    for fid in page['ids']:
        c.require(isinstance(fid,str) and len(fid)==32 and all(x in '0123456789abcdef' for x in fid),
                  'paged_native_file_identity')
    for child in page['children']:
        c.require(str(PureWindowsPath(child).parent)==path,'paged_child_escape')
    if page.get('absent'):
        c.require(page['allocated_bytes']==0 and not page['children'] and not page['ids']
                  and page.get('ancestor_ids') and page.get('absence_verified_by_parent_enumeration'),
                  'paged_missing_is_not_zero')
        if old and not old.get('absent') and path in scope['persistent_roots']:
            raise ValueError('paged_existing_root_disappeared_requires_reconciliation')
    else:
        c.require(page['ids'] and page.get('directory_id') in page['ids'],
                  'paged_existing_directory_identity')
        if old and not old.get('absent') and path in scope['persistent_roots']:
            c.require(page['directory_id']==old['directory_id'],'paged_root_replaced')


def stage(cp, native, fence, *, control_allowance, pages=MAX_PAGES, clock=time.monotonic,
          rebaseline=False):
    """Called under the real claimed maintenance task. No caller backend on wire.

control_allowance is the source-bound Main maintenance allocation already in the
packaged intent. The cumulative conservative metadata write charge is retained
in this same checkpoint; it is NOT deducted from or substituted for net growth.
"""
    c.require(type(pages) is int and 1<=pages<=MAX_PAGES,'paged_call_page_bound')
    c.require(type(rebaseline) is bool,'paged_explicit_rebaseline_required')
    c.require(type(control_allowance) is int and 0<control_allowance<=256*1024*1024,
              'original_maintenance_control_allocation_required')
    start=clock();started=utc()
    c.require(fence and fence.get('writers_closed_or_usn_flushed') is True
              and c.fence_covers(fence,cp.scope,started,started),
              'paged_original_writer_fence_required')
    with cp.owned() as owner:
        state,head=cp.load();prior_reservations=deepcopy(state['reservations'])
        meta,nodes,queue=read_index(cp,state)
        target=native.head()
        unit=target['volume'].get('allocation_unit_bytes')
        c.require(type(unit) is int and 512<=unit<=2*1024*1024 and unit&(unit-1)==0,
                  'paged_native_allocation_unit_required')
        allocated=lambda n:((n+unit-1)//unit)*unit
        retained_charge=control_used(state)
        if rebaseline:
            meta=None;nodes={};queue=[]
        if meta is None:
            meta={'schema':FIELD,'scope_sha256':cp.scope_hash,'watermark':target,
                  'control_write_bound_used':retained_charge,'baseline_started_at':started,
                  'explicit_sampling_rebaseline':rebaseline}
            queue=list(cp.scope['persistent_roots'])
        else:
            changes=native.changes(meta['watermark'],target)
            # Overflow is resumable journal paging, but no directory total is
            # qualified until every event up to the fixed watermark was read.
            invalidate(nodes,queue,changes['events'],cp.scope)
            meta['watermark']=changes['watermark']
            if not changes['complete']:pages=0
        scanned=0
        while queue and scanned<pages:
            c.require(clock()-start<MAX_SECONDS,'paged_call_deadline')
            path=queue.pop(0);old=nodes.get(path)
            page=native.directory(path)
            page_validate(page,path,cp.scope,old)
            old_children=set(old['children']) if old else set()
            new_children=set(page['children'])
            for child in old_children-new_children:
                for stale in list(nodes):
                    if contained(stale,child):nodes.pop(stale)
                queue=[p for p in queue if not contained(p,child)]
            nodes[path]=page
            for child in page['children']:
                if child not in nodes and child not in queue:queue.append(child)
            scanned+=1
            c.require(len(set(nodes)|set(queue))<=MAX_DIRS,'paged_directory_count_bound')
        c.require(sum(len(p['ids']) for p in nodes.values())<=MAX_OBJECTS,
                  'paged_object_count_bound')
        observed=utc()
        c.require(clock()-start<MAX_SECONDS and
                  c.fence_covers(fence,cp.scope,started,observed),'paged_fence_expired')
        complete=not queue and meta['watermark']==target
        if complete:
            c.require(all(root in nodes for root in cp.scope['persistent_roots']),
                      'paged_root_coverage_incomplete')
            # Re-open all root chains. Missing roots require fresh parent proof;
            # cached root IDs are not sufficient after rename/reparse changes.
            native.verify_roots(cp.scope,nodes)
            observed=utc()
            c.require(c.fence_covers(fence,cp.scope,started,observed),'paged_fence_expired')
        sample={'schema':'controlled_D_allocated_sample_candidate_v1',
            'sample_id':uuid.uuid4().hex,'scope_sha256':cp.scope_hash,
            'started_at':started,'observed_at':observed,'volume':target['volume'],
            'status':'COMPLETE' if complete else 'PARTIAL',
            'allocated_bytes':sum(p['allocated_bytes'] for p in nodes.values()) if complete else None,
            'basis':'native_handle_allocation_directory_pages_continuous_USN',
            'consistency':'requires_original_all_project_writer_fence',
            'records':[],'gaps':[] if complete else [{'reason':'BASELINE_OR_DELTA_PAGES_PENDING'}],
            'directory_pages':len(nodes),'pending_directory_pages':len(queue),
            'scanned_this_call':scanned,'completeness_watermark':meta['watermark'],
            'generated_bytes':None,'write_bytes':None,'cleanup_bytes':None,'temp_peak_bytes':None,
            'volume_delta_is_project_growth':False,'business_boundary_synthesized':False,
            'absence_proofs':[p for p in nodes.values() if p.get('absent')]}
        # Content-addressed directory pages and map shards reuse original
        # immutable storage. All writes are counted conservatively before any.
        blobs={}
        def ref(kind,value):
            raw=c.encoded(value);c.require(len(raw)<=512*1024,'paged_record_bound')
            name=kind+'-'+c.digest(value)+'.json'
            blobs[name]=(kind,value)
            return {'path':name,'sha256':c.digest(value)}
        rows=[]
        for path,page in sorted(nodes.items()):
            # Large flat directories are split as metadata only, then restored
            # for readback. Native limits remain independent of JSON limits.
            c.require(len(c.encoded(page))<=512*1024,'paged_flat_directory_record_bound')
            rows.append([path,ref('allocation-directory',page)])
        maps=[ref('allocation-map',rows[i:i+128]) for i in range(0,len(rows),128)]
        meta.update(nodes=maps,queue=ref('allocation-queue',queue),
                    prior_state=decode(cp.read('checkpoint.json')),sample_fence=deepcopy(fence))
        if complete:meta['watermark']=target
        # Include intent, state, pending, head and sample metadata overhead.
        extra=sum(allocated(len(c.encoded(v))) for _,v in blobs.values())
        # Never discount retained/unknown files. Reserve both transactions,
        # including their own intents/states/pending/head and bounded wrappers.
        preview=deepcopy(state);preview[FIELD]=dict(meta,control_write_bound_used=control_allowance)
        extra+=8*allocated(len(c.encoded(preview))+8192)
        extra+=allocated(len(c.encoded(sample))+4096)+8*unit
        used=retained_charge+extra
        c.require(used<=control_allowance,'paged_maintenance_control_allocation_exhausted')
        state,head=precharge(cp,state,head,owner,extra,control_allowance)
        c.require(control_used(state)==used,'paged_precharge_readback')
        meta['control_write_bound_used']=used
        meta['prior_state']=decode(cp.read('checkpoint.json'))
        for kind,value in blobs.values():cp.immutable(kind,value)
        meta['last_sample']=cp.immutable('allocation-sample',sample)
        state[FIELD]=meta
        c.require(state['reservations']==prior_reservations,'paged_reservations_changed')
        cp.commit(state,head,owner,'allocated-sampling-page')
        return sample


def current_sample(cp):
    state,_=cp.load();meta=state.get(FIELD)
    c.require(meta and meta.get('last_sample'),'paged_baseline_not_started')
    sample=ref_read(cp,meta['last_sample'])
    c.require(sample['status']=='COMPLETE','paged_baseline_or_delta_incomplete')
    return sample
