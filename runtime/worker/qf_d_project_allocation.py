"""Finite source-backed all11 current allocation upper bound, no future fence.

Retains original deny-write/delete handles through namespace/allocation checks
and a complete original USN V2 interval. Directory DATA streams are added
conservatively, never guessed absent. Unsupported/native/large/busy is UNKNOWN.
The current total bounds net increase because a real unknown baseline is >=0;
that inequality is not a measured baseline0. No writer/RAM/engine authority.
"""
from datetime import datetime,timezone
import ctypes,hashlib,json,os,struct,time
from pathlib import Path,PureWindowsPath
if __package__ in (None,''):
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from qf_d_storage import consumer as c

SCHEMA='original_all11_current_allocation_upper_bound_v1'
SAMPLER_SHA='4da46949a21967e830396814dff0ecc6c3e68640554f15595b268576886a4865'
PAGES_SHA='f3d80b1f028eeaf7f38ba91452012c549da4f91919a7a6a37d0ad2ff5c3ae09c'
MAX_OBJECTS=8192
MAX_DEPTH=32
MAX_JOURNAL_PAGES=16
MAX_JOURNAL_EVENTS=8192


def need(ok,reason):c.require(ok,'D_project_allocation:'+reason)


def directory_stream_upper_bound(raw):
    """Parse actual FILE_STREAM_INFO allocation sizes, not logical lengths.

An absent/unsupported response is unknown. DATA allocation is added to the
directory's native unnamed allocation; any duplicate counting is conservative.
Other stream types are unsupported, not silently stripped.
"""
    need(type(raw) is bytes and 24<=len(raw)<=65536,'directory_stream_output_UNKNOWN')
    offset=0;seen=set();total=0
    while True:
        need(offset+24<=len(raw),'directory_stream_truncated')
        nxt,length,logical,allocation=struct.unpack_from('<IIqq',raw,offset)
        need(0<length<=512 and length%2==0 and offset+24+length<=len(raw)
            and 0<=logical<2**63 and 0<=allocation<2**63,'directory_stream_shape_UNKNOWN')
        name=raw[offset+24:offset+24+length].decode('utf-16-le')
        native_index=name in ('::$INDEX_ALLOCATION',':$I30:$INDEX_ALLOCATION',
            '::$BITMAP',':$I30:$BITMAP','::$INDEX_ROOT',':$I30:$INDEX_ROOT')
        need(name.startswith(':') and (name.endswith(':$DATA') or native_index) and
            name.casefold() not in seen,'directory_stream_type_or_duplicate_UNKNOWN')
        seen.add(name.casefold());need(len(seen)<=64,'directory_stream_count_bound')
        total+=allocation;need(total<2**63,'directory_stream_allocation_bound')
        if not nxt:return total
        need(nxt%8==0 and nxt>=24+length and offset+nxt<len(raw),'directory_stream_offset')
        offset+=nxt


def source_pins():
    from qf_d_storage import sampler
    import qf_d_native_pages as pages
    from qf_d_storage.checkpoint import plain
    pins={}
    for name,path,expected in (('sampler',Path(sampler.__file__),SAMPLER_SHA),
            ('pages',Path(pages.__file__),PAGES_SHA),('producer',Path(__file__),None)):
        plain(path);before=path.stat();started=time.monotonic()
        key=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
        need(0<before.st_size<=65536,'source_bound')
        with path.open('rb') as stream:
            need(key(os.fstat(stream.fileno()))==key(before),'source_open_changed')
            raw=stream.read(65537)
            need(key(os.fstat(stream.fileno()))==key(before),'source_read_changed')
        plain(path);sha=hashlib.sha256(raw).hexdigest()
        need(key(path.stat())==key(before) and len(raw)==before.st_size and
            0<=time.monotonic()-started<=1 and (expected is None or sha==expected),'source_changed_or_stale')
        pins[name]=sha
    return pins


class NativeBackend:
    """Uses the exact original handle and existing USN primitives, read only."""
    def __init__(self):
        from qf_d_storage.sampler import WindowsHandles
        from qf_d_native_pages import Native
        source_pins();self.fs=WindowsHandles()
        self.journal=Native.__new__(Native);self.journal.fs=self.fs
        self.journal.end=time.monotonic()+4
    def __getattr__(self,name):return getattr(self.fs,name)
    def scope_info(self,handle):
        value=self.fs.info(handle)
        if value['directory']:
            buffer=ctypes.create_string_buffer(65536)
            need(self.fs.k.GetFileInformationByHandleEx(handle,7,buffer,len(buffer))!=0,
                 'directory_stream_query_UNSUPPORTED')
            value['directory_stream_allocated_upper_bound_bytes']=directory_stream_upper_bound(buffer.raw)
        return value
    def head(self):return self.journal.head()
    def changes(self,before,target):return self.journal.changes(before,target)


def collect(scope,backend,*,seconds=4,clock=time.monotonic,boundary_utc=None):
    """Bounded interval proof; any uncertain coverage raises, never emits0."""
    identity=c.scope_identity(scope)
    need(len(scope['persistent_roots'])==11,'complete_eleven_roots_required')
    need(type(seconds) in (int,float) and 0<seconds<=4,'deadline_bound')
    started=datetime.now(timezone.utc);tick=clock();handles=[];by_path={};rows={};dirs={}
    edge=c.instant(boundary_utc) if boundary_utc is not None else None
    need(edge is None or 0<(edge-started).total_seconds()<=2,'boundary_alignment_window')
    seen=set();controlled=set();ancestors=set();total=0;lower=0;failure=None;result=None
    def bounded():need(0<=clock()-tick<seconds,'deadline_or_rollback')
    def hold(handle):
        handles.append(handle);need(len(handles)<=MAX_OBJECTS,'handle_bound');return handle
    def checked(handle,scoped=False):
        bounded();value=backend.scope_info(handle) if scoped else backend.info(handle)
        fid=value['file_id']
        need(type(fid) is str and len(fid)==32 and all(x in '0123456789abcdef' for x in fid)
            and fid[16:]=='0'*16,'USN_V2_file_identity_UNSUPPORTED')
        need(value['volume_id']==volume['volume_id'] and value['reparse'] is False
            and not value.get('delete_pending',False) and
            (value['directory'] or value['links']==1),'object_identity_reparse_or_alias')
        need(type(value['allocated_bytes']) is int and 0<=value['allocated_bytes']<2**63,
             'object_allocation_UNKNOWN')
        if scoped and value['directory']:
            amount=value.get('directory_stream_allocated_upper_bound_bytes')
            need(type(amount) is int and 0<=amount<2**63,'directory_stream_allocation_UNKNOWN')
        return value
    def names(handle):
        values=[]
        for name in backend.entries(handle):
            bounded();need(type(name) is str and name not in ('','.','..') and len(name)<=255
                and not any(x in name for x in '\\/:\0'),'directory_name')
            values.append(name);need(len(values)<=MAX_OBJECTS,'directory_count_bound')
        need(len({x.casefold() for x in values})==len(values),'directory_duplicate')
        return sorted(values)
    try:
        before=backend.head();interval_started=datetime.now(timezone.utc);bounded()
        anchor=hold(backend.open_volume('D:'));volume=backend.volume(anchor)
        need(volume['filesystem']=='NTFS' and volume['drive_type']==3 and
            before['volume']['volume_id']==volume['volume_id'],'fixed_NTFS_volume_identity')
        unit=before['volume'].get('allocation_unit_bytes')
        need(type(unit) is int and 512<=unit<=2*1024*1024 and unit&(unit-1)==0,
             'native_allocation_unit_UNKNOWN')
        volume['allocation_unit_bytes']=unit
        queue=[]
        for root in scope['persistent_roots']:
            handle=anchor;path='D:\\'
            for component in PureWindowsPath(root).parts[1:]:
                path=str(PureWindowsPath(path)/component).casefold()
                if path not in by_path:by_path[path]=hold(backend.open_child(handle,component))
                handle=by_path[path];value=checked(handle)
                need(value['directory'],'root_ancestor_not_directory');ancestors.add(value['file_id'])
            queue.append((handle,0))
        while queue:
            handle,depth=queue.pop();value=checked(handle,True);fid=value['file_id']
            need(fid not in seen and depth<=MAX_DEPTH,'object_alias_or_depth_bound')
            seen.add(fid);rows[handle]=value;total+=value['allocated_bytes'];lower+=value['allocated_bytes']
            if value['directory']:
                total+=value['directory_stream_allocated_upper_bound_bytes'];controlled.add(fid)
                listing=names(handle);dirs[handle]=listing
                for name in listing:queue.append((hold(backend.open_child(handle,name)),depth+1))
            need(total<2**63,'total_allocation_bound')
        for handle,listing in dirs.items():need(names(handle)==listing,'namespace_changed')
        for handle in handles:bounded();backend.verify_unchanged(handle)
        for handle,value in rows.items():need(checked(handle,True)==value,'final_allocation_or_stream_changed')
        # Keep the original deny-write/delete handles while crossing the real
        # boundary. A late ordinary scan cannot backdate an observation.
        if edge is not None:
            need(interval_started<edge,'boundary_scan_started_late')
            while datetime.now(timezone.utc)<=edge:
                bounded();need(datetime.now(timezone.utc)>=started,'boundary_clock_rollback')
                time.sleep(.01)
        interval_finished=datetime.now(timezone.utc);target=backend.head();bounded();cursor=before;event_count=0;complete=False
        # Completed V2 coverage includes create/rename/delete/data/stream events.
        # Unrelated QQ objects are not a whole-volume fence requirement.
        for _ in range(MAX_JOURNAL_PAGES):
            page=backend.changes(cursor,target);bounded()
            need(type(page) is dict and type(page.get('events')) is list,'USN_page_UNKNOWN')
            for event in page['events']:
                event_count+=1;need(event_count<=MAX_JOURNAL_EVENTS,'USN_event_bound')
                need(type(event) is dict and all(type(event.get(k)) is str and len(event[k])==32
                    and all(x in '0123456789abcdef' for x in event[k]) for k in ('id','parent')),
                    'USN_event_identity_UNKNOWN')
                need(event['id'] not in seen|ancestors and event['parent'] not in controlled,
                     'project_changed_during_interval')
            mark=page.get('watermark');need(type(mark) is dict and
                mark['journal_id']==before['journal_id']==target['journal_id'] and
                mark['volume']['volume_id']==volume['volume_id'] and
                before['next']<=mark['next']<=target['next'],'USN_watermark_UNKNOWN')
            if page.get('complete') is True:
                need(mark['next']==target['next'],'USN_complete_watermark_mismatch');complete=True;break
            need(mark['next']>cursor['next'],'USN_no_progress');cursor=mark
        need(complete,'USN_coverage_bound_UNKNOWN');bounded()
        result={'schema':SCHEMA,'scope_sha256':identity,'root_count':11,'object_count':len(seen),
            'directory_count':len(dirs),'started_at':started.isoformat(),
            'observed_at':datetime.now(timezone.utc).isoformat(),'volume':volume,
            'current_allocation_upper_bound_bytes':total,'measured_baseline_bytes':None,
            'current_allocation_lower_bound_bytes':lower,
            'coherent_interval_started_at':interval_started.isoformat(),
            'coherent_interval_finished_at':interval_finished.isoformat(),
            'measured_day_net_growth_bytes':None,'daily_net_growth_upper_bound_bytes':total,
            'upper_bound_derivation':'actual_unknown_nonnegative_baseline_implies_net_le_current_all11_upper_bound',
            'retained_handles_through_final_checks':True,'directory_DATA_streams_in_upper_bound':True,
            'USN_interval_complete':True,'USN_interval_sha256':c.digest({'before':before,'target':target}),
            'USN_watermark':target,'protected_file_ids':sorted(seen|ancestors),
            'controlled_directory_ids':sorted(controlled),
            'unrelated_volume_events_observed':event_count,'all_project_writers_fenced':False,
            'future_writer_coverage':'UNKNOWN','global_atomic_snapshot_qualified':False,
            'native_adoption_qualified':False,'admission_allowed':False,'execution_eligible':False,
            'checkpoint_written':False,'status':'SOURCE_INTERVAL_UPPER_BOUND_CANDIDATE'}
    except BaseException as error:failure=error
    finally:
        close_failure=None
        for handle in reversed(handles):
            try:backend.close(handle)
            except BaseException as error:
                if close_failure is None:close_failure=error
        if failure is not None:raise failure
        if close_failure is not None:raise close_failure
    return result


def bounded_native(scope,temp_directory,*,boundary_utc=None):
    """Uses existing owned-Job child wrapper; caller retains original guard."""
    import base64,sys
    from qf_d_readonly_bootstrap import read
    from qf_d_storage.checkpoint import plain
    need(os.name=='nt','native_Windows_required');c.scope_identity(scope)
    from qf_freqtrade_candidate_health import bounded_process
    temp=Path(temp_directory);plain(temp)
    need(PureWindowsPath(str(temp)).drive.upper()=='D:' and temp.is_dir(),'existing_D_temp_required')
    pins=source_pins();raw=c.encoded(scope);need(len(raw)<=32768,'scope_input_bound')
    source=Path(__file__).resolve();env={'SystemRoot':os.environ['SystemRoot'],'TEMP':str(temp),
        'TMP':str(temp),'TMPDIR':str(temp)}
    edge=c.instant(boundary_utc).isoformat() if boundary_utc is not None else '-'
    reply=bounded_process([sys.executable,'-I','-B',str(source),'--native-project-allocation',
        pins['producer'],base64.b64encode(raw).decode('ascii'),edge],cwd=str(source.parent),env=env,
        timeout=6,capture_full=True,require_tree_exit=True)
    need(reply['returncode']==0 and reply.get('tree_exit_confirmed') is True and
        reply.get('timeout') is False,'native_child_not_confirmed')
    raw=reply.get('_stdout_full');need(type(raw) is str and len(raw.encode())<=1024*1024,'native_output_bound')
    result=json.loads(raw);need(source_pins()==pins and result.get('source_sha256')==pins and
        result.get('schema')==SCHEMA and result.get('scope_sha256')==c.scope_identity(scope)
        and result.get('execution_eligible') is False and result.get('checkpoint_written') is False,
        'native_source_or_output_changed')
    return result


def recheck_interval(sample,backend,*,seconds=1,clock=time.monotonic):
    """A terminal bounded journal check, not a second scan or future fence.

    This proves only absence of observed scope changes since the real scan.
    It grants no all-writer capability and cannot cover a subsequent unmediated
    writer. Journal replacement/wrap/gap and incomplete pages always refuse.
    """
    need(sample.get('schema')==SCHEMA and sample.get('root_count')==11
        and sample.get('USN_interval_complete') is True,'terminal_sample_UNKNOWN')
    protected=sample.get('protected_file_ids');directories=sample.get('controlled_directory_ids')
    need(type(protected) is list and type(directories) is list and
        0<len(protected)<=MAX_OBJECTS+MAX_DEPTH*11 and len(directories)<=MAX_OBJECTS,
        'terminal_scope_identity_UNKNOWN')
    protected=set(protected);directories=set(directories);cursor=sample['USN_watermark']
    tick=clock();target=backend.head();count=0
    for _ in range(MAX_JOURNAL_PAGES):
        need(0<=clock()-tick<seconds,'terminal_deadline_or_rollback')
        page=backend.changes(cursor,target)
        need(type(page) is dict and type(page.get('events')) is list,'terminal_USN_UNKNOWN')
        for event in page['events']:
            count+=1;need(count<=MAX_JOURNAL_EVENTS,'terminal_USN_event_bound')
            need(type(event) is dict and all(type(event.get(k)) is str and len(event[k])==32
                and all(ch in '0123456789abcdef' for ch in event[k]) for k in ('id','parent')),
                'terminal_USN_identity_UNKNOWN')
            need(event['id'] not in protected and event['parent'] not in directories,
                'terminal_project_changed')
        mark=page.get('watermark')
        need(type(mark) is dict and mark['journal_id']==sample['USN_watermark']['journal_id']==target['journal_id']
            and mark['volume']['volume_id']==sample['volume']['volume_id']==target['volume']['volume_id']
            and cursor['next']<=mark['next']<=target['next'],'terminal_USN_watermark_UNKNOWN')
        if page.get('complete') is True:
            need(mark['next']==target['next'] and 0<=clock()-tick<seconds,'terminal_USN_incomplete_or_stale')
            return target
        need(mark['next']>cursor['next'],'terminal_USN_no_progress');cursor=mark
    raise ValueError('D_project_allocation:terminal_USN_coverage_bound_UNKNOWN')


def native_recheck(sample):
    need(os.name=='nt','native_Windows_required')
    from qf_d_native_pages import Native
    native=Native.__new__(Native);native.end=time.monotonic()+1
    from qf_d_storage.sampler import WindowsHandles
    native.fs=WindowsHandles()
    return recheck_interval(sample,native)


def budget_candidate(io,sample,request,original_external_pending,original_external_index,*,at):
    """Uses original checkpoint inputs; never authenticates a caller dictionary.

Only observation arithmetic, not reserve or writer qualification. Even known
numbers leave full-D authority false. An old unknown/pending stays null.
"""
    state,head=io.checkpoint.load();recovery=io.checkpoint.recovery();blockers=[]
    import qf_d_day_charge as day
    import qf_d_resource_producer as resources
    inventory=resources.checkpoint_inventory(recovery)
    retained=day.recovery_observation(io.checkpoint)
    # Check all original records first; a late read cannot make the older
    # native observation fresh by reusing the caller's earlier timestamp.
    from qf_d_storage.checkpoint import plain
    same=io.checkpoint.load()==(state,head)
    plain(io.checkpoint.path/'pending.json')
    pending_now=(io.checkpoint.path/'pending.json').exists()
    final=datetime.now(timezone.utc)
    if not same:blockers.append('ORIGINAL_CHECKPOINT_CHANGED_DURING_BUDGET_READ')
    if final<c.instant(at):blockers.append('BUDGET_CLOCK_ROLLBACK')
    at=final.isoformat()
    age=(final-c.instant(sample['started_at'])).total_seconds()
    known=(sample.get('schema')==SCHEMA and sample.get('scope_sha256')==io.scope_hash and
        sample.get('root_count')==11 and sample.get('USN_interval_complete') is True and
        sample.get('directory_DATA_streams_in_upper_bound') is True and 0<=age<=5)
    if not known:blockers.append('ALL11_SOURCE_INTERVAL_UPPER_BOUND_UNKNOWN_OR_STALE')
    if day.day(c.instant(sample['started_at']))!=day.day(c.instant(at)):
        blockers.append('ALL11_READ_CROSSED_BUSINESS_DAY');known=False
    volume=sample.get('volume') or {}
    try:
        inputs=c.owner_inputs(state,io.scope,at=at,volume_id=volume.get('volume_id'),
            excluding_task=None,external_pending=original_external_pending,external_index=original_external_index)
    except (KeyError,TypeError,ValueError):
        # Keep the actual malformed historical inventory. It cannot be made an
        # empty ledger or a complete replay index merely to obtain arithmetic.
        blockers.append('ORIGINAL_OWNER_INPUT_INVENTORY_UNKNOWN')
        inputs={'pending':{'persistent_growth_bytes':None,'peak_bytes':None},
            'input_index':{'complete':False,'entries':None},'state_sha256':c.digest(state)}
    if recovery['pending'] is not None or pending_now:blockers.append('ORIGINAL_CHECKPOINT_PENDING_UNKNOWN_OCCUPIED')
    pending=inputs['pending'];growth=pending['persistent_growth_bytes'];peak=pending['peak_bytes']
    if inventory['unknown_task_ids']:
        blockers.append('ORIGINAL_STARTED_OR_UNKNOWN_RESERVATION_RETAINED');growth=peak=None
    if growth is None or peak is None:blockers.append('ORIGINAL_EXTERNAL_OR_CHECKPOINT_PENDING_UNKNOWN')
    if not inputs['input_index']['complete']:blockers.append('ORIGINAL_INPUT_INDEX_INCOMPLETE')
    rg,rp=request.get('persistent_growth_bound_bytes'),request.get('peak_bound_bytes')
    if not (type(rg) is int and type(rp) is int and 0<=rg<=rp):
        blockers.append('ORIGINAL_REQUEST_ALLOCATED_BOUNDS_UNKNOWN');rg=rp=None
    upper=sample.get('current_allocation_upper_bound_bytes') if known else None
    if type(upper) is not int or upper<0:upper=None;blockers.append('CURRENT_ALLOCATION_UPPER_BOUND_UNKNOWN')
    charge=retained['owned_day_reserved_bytes']
    if charge is None:blockers.append('ORIGINAL_OWNED_FORWARD_CHARGE_UNKNOWN')
    projected=None if upper is None or growth is None or rg is None or charge is None or recovery['pending'] is not None or pending_now or not same else upper+growth+rg+charge
    if projected is not None and projected>2_000_000_000:blockers.append('PROJECT_CURRENT_TOTAL_PLUS_PENDING_REQUEST_EXCEEDS_CAP')
    free=volume.get('free_bytes');capacity=volume.get('capacity_bytes')
    reserve=max(10_000_000_000,(capacity+9)//10) if type(capacity) is int and capacity>0 else None
    if reserve is None or type(free) is not int or peak is None or rp is None or free-peak-rp<reserve:
        blockers.append('SHARED_D_FREE_MINUS_PENDING_REQUEST_RESERVE_UNKNOWN_OR_INSUFFICIENT')
    return {'schema':'original_project_current_upper_bound_budget_candidate_v1','task_id':io._task['task_id'],
        'scope_sha256':io.scope_hash,'checkpoint_head_sha256':head,'sample_sha256':c.digest(sample),
        'assembled_at':at,
        'current_all11_upper_bound_bytes':upper,'measured_baseline_bytes':None,'measured_net_bytes':None,
        'daily_net_growth_upper_bound_bytes':upper,'original_pending':inputs,
        'original_retained_charge':retained,'original_checkpoint_inventory':inventory,
        'projected_daily_upper_bound_bytes':projected,'required_shared_D_reserve_bytes':reserve,
        'arithmetic_cap_candidate':not blockers,'blockers':list(dict.fromkeys(blockers)),
        'admission_allowed':False,'execution_eligible':False,'writer_qualification':'UNSUPPORTED',
        'RAM_budget_bytes':None,'physical_native_write_envelope_bytes':None,
        'baseline_created':False,'checkpoint_written':False,'refund':False,'automatic_retry':False}


if __name__=='__main__':
    import base64,sys
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    need(len(sys.argv)==5 and sys.argv[1]=='--native-project-allocation','fixed_child_interface')
    pins=source_pins();need(pins['producer']==sys.argv[2],'child_source_drift')
    raw=base64.b64decode(sys.argv[3],validate=True);need(len(raw)<=32768,'scope_input_bound')
    edge=None if sys.argv[4]=='-' else c.instant(sys.argv[4]).isoformat()
    result=collect(json.loads(raw),NativeBackend(),boundary_utc=edge);need(source_pins()==pins,'child_final_source_changed')
    result['source_sha256']=pins;print(json.dumps(result,sort_keys=True))
