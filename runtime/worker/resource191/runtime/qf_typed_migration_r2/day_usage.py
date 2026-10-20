"""Finite native current-day allocation upper, not a whole-volume future proof.

Reuse all11/alias-safe StockCapture. A qualified06 lower anchor takes precedence.
Otherwise bound current-day growth by current allocations in pages touched in a
complete retained native journal interval spanning06; deletion earns no credit.
Timestamp layout is USN_RECORD_V2 (Microsoft winioctl.h); unsupported records,
retention/clock/identity gaps or a changing final stock return UNKNOWN.
"""
from datetime import datetime, timezone, timedelta
import importlib
import struct
import time
from qf_typed_engine_r1.source import need, read_source, checked_method, checked_class, checked_function

PROFILE_SHA='786f3c62df4438879724287d00bb4559b171ccbb58dab4943301bad266200473'
BASELINE_SHA='89d530288535b3444ec9416bbccc6cc04c63b23055b0c6db3904093534798456'
READONLY_SHA='64033df225acfd4ec583584c8a07d4335d138b36a72685bbf1c8069db879702b'
NATIVE_BASE_SHA='f3d80b1f028eeaf7f38ba91452012c549da4f91919a7a6a37d0ad2ff5c3ae09c'
MAX_RAW=8*1024**2
MAX_EVENTS=65536
MAX_PAGES=256
DOCUMENTATION='https://learn.microsoft.com/en-us/windows/win32/api/winioctl/ns-winioctl-usn_record_v2'

def parse(raw,target):
    need(type(raw) is bytes and 8<=len(raw)<=65536,'day_USN_output_bound')
    nxt=struct.unpack_from('<q',raw)[0];offset=8;events=[]
    while offset<len(raw):
        need(offset+60<=len(raw),'day_USN_truncated')
        size,major,minor=struct.unpack_from('<IHH',raw,offset)
        need(major==2 and minor==0 and size>=60 and size%8==0 and offset+size<=len(raw),
             'day_USN_version_or_length')
        fid,parent,usn,stamp=struct.unpack_from('<QQqq',raw,offset+8)
        reason=struct.unpack_from('<I',raw,offset+40)[0]
        nlen,noff=struct.unpack_from('<HH',raw,offset+56)
        need(nlen%2==0 and noff>=60 and noff+nlen<=size and stamp>0,'day_USN_name_or_timestamp')
        if usn<target:
            events.append({'id':fid.to_bytes(8,'little').hex()+'0'*16,
                'parent':parent.to_bytes(8,'little').hex()+'0'*16,'usn':usn,'stamp':stamp,'reason':reason})
        offset+=size
    need(len(events)<=1024,'day_USN_page_event_bound')
    return nxt,events

def filetime(dt):
    delta=dt-datetime(1601,1,1,tzinfo=timezone.utc)
    return (delta.days*86400+delta.seconds)*10_000_000+delta.microseconds*10

def touched_upper(nodes,events,boundary,now):
    need(type(nodes) is dict and type(events) is list and events and len(events)<=MAX_EVENTS,
         'day_retained_journal_coverage_UNKNOWN')
    previous_usn=-1;previous_time=-1
    for event in events:
        need(type(event['usn']) is int and event['usn']>previous_usn and
             type(event['stamp']) is int and previous_time<=event['stamp']<=filetime(now),
             'day_USN_order_or_clock_UNKNOWN')
        previous_usn=event['usn'];previous_time=event['stamp']
    need(events[0]['stamp']<=filetime(boundary),'day_journal_retention_does_not_cover06')
    touched=set(); moved=set()
    for event in events:
        if event['stamp']>=filetime(boundary):
            touched.update((event['id'],event['parent']))
            if event['reason'] & (0x00000100|0x00001000|0x00002000):moved.add(event['id'])
    total=0
    for page in nodes.values():
        need(type(page.get('allocated_upper_bound_bytes')) is int and page['allocated_upper_bound_bytes']>=0,
             'day_native_page_allocation_UNKNOWN')
        # Charge individual current namespace occurrences. A directory rename/
        # creation can bring an old subtree into scope: charge all descendant
        # records in that case. Ordinary parent-directory metadata changes do
        # not falsely charge every unchanged child allocation as new growth.
        subtree_moved=bool((set(page.get('ancestor_ids',[])) | {page.get('directory_id')}) & moved)
        for record in page.get('stock_records',[]):
            need(type(record.get('allocated_bytes')) is int and record['allocated_bytes']>=0,
                 'day_native_record_allocation_UNKNOWN')
            if subtree_moved or record['file_id'] in touched:total+=record['allocated_bytes']
        if subtree_moved or page.get('directory_id') in touched:
            extra=page.get('directory_stream_allocation_upper_bound_bytes',0)
            need(type(extra) is int and extra>=0,'day_directory_stream_upper_UNKNOWN')
            total+=extra
    return total

def capture(worker,io):
    from .stock import load
    from .native_source import qualify
    p=load()
    read_source(p.__file__,PROFILE_SHA)
    for cls,names in [('StockCapture',('__init__','check')),('ParentNative',('__init__','call'))]:
        for name in names:checked_method(p,PROFILE_SHA,cls,name)
    started=datetime.now(timezone.utc)
    stock=p.StockCapture(io.owner,io.binding)
    sample=stock.check();now=datetime.now(timezone.utc)
    need(sample['status']=='COMPLETE' and sample['root_count']==11 and
         sample['scope_sha256']==io.scope_hash,'day_complete_all11_required')
    lower=sample.get('allocated_lower_bound_bytes')
    need(type(lower) is int and 0<=lower<=sample['allocated_upper_bound_bytes'],
         'day_actual_physical_lower_UNKNOWN')
    stock_lower=lower
    module=importlib.import_module('qf_d_finite_positive_operational_day_evidence_v2')
    read_source(module.__file__,BASELINE_SHA)
    checked_class(module,BASELINE_SHA,'Baseline')
    baseline=getattr(worker,module.BASELINE_FIELD,None)
    boundary=p.c.instant(p.c.v2.business_window(now.isoformat())['start'])
    if baseline is not None and type(baseline) is module.Baseline and baseline.value['boundary_utc']==boundary.isoformat():
        lower=baseline.lower_for(worker,io.binding,sample,now)
        upper=max(0,sample['allocated_upper_bound_bytes']-lower)
        kind='ORIGINAL_NATIVE06_LOWER_ANCHOR'
    else:
        # Read original raw native journal pages without changing its public
        # parser. No subprocess/helper allocation or elevation is introduced.
        need(p.pin(stock.native.module)==p.STOCK_NATIVE_SHA,'day_actual_native_source_changed')
        base=importlib.import_module('qf_d_native_pages')
        read_source(base.__file__,NATIVE_BASE_SHA)
        for method in ('__init__','head','ioctl'):
            checked_method(base,NATIVE_BASE_SHA,'Native',method)
        checked_method(base,NATIVE_BASE_SHA,'Native','journal',decorated=True)
        need(stock.native.module.Native.__bases__==(base.Native,), 'day_native_base_changed')
        checked_method(stock.native.module,p.STOCK_NATIVE_SHA,'Native','directory')
        need(qualify() is stock.native.module,'day_native_loaded_module_changed')
        backend=stock.native.module.Native();before=backend.head();target=dict(before)
        cursor=max(before['first'],before['lowest_valid']);events=[];total_raw=0
        deadline=min(stock.deadline,backend.end,time.monotonic()+6)
        for _ in range(MAX_PAGES):
            need(time.monotonic()<deadline,'day_journal_read_time_bound')
            memory=p.resources.native_memory_and_D()
            need(memory['ram_available_bytes']-(p.PARENT_MEMORY_UPPER+64*1024**2)>=
                 (memory['ram_total_bytes']+3)//4,'day_replay_parent_RAM25_margin')
            if cursor>=target['next']:break
            payload=struct.pack('<qIIQQQ',cursor,0xffffffff,0,0,0,target['journal_id'])
            with backend.journal() as handle:raw=backend.ioctl(handle,0x000900bb,payload,65536)
            read_source(base.__file__,NATIVE_BASE_SHA)
            need(p.pin(stock.native.module)==p.STOCK_NATIVE_SHA,'day_native_source_changed_during_read')
            total_raw+=len(raw);need(total_raw<=MAX_RAW,'day_journal_read_byte_bound')
            nxt,page=parse(raw,target['next']);need(nxt>cursor,'day_USN_no_progress')
            events.extend(page);need(len(events)<=MAX_EVENTS,'day_journal_event_bound')
            cursor=min(nxt,target['next'])
        need(cursor>=target['next'],'day_journal_page_bound')
        final=backend.head()
        need(final['journal_id']==target['journal_id'] and final['volume']['volume_id']==sample['volume']['volume_id'] and
             max(final['first'],final['lowest_valid'])<=max(before['first'],before['lowest_valid']),
             'day_USN_retention_or_volume_changed')
        # Original journal walker requeues every touched governed page. A final
        # pending page means the allocation sample is stale, never an assumed0.
        readonly=importlib.import_module('qf_d_project_readonly_diagnostic_v7')
        checked_function(readonly,READONLY_SHA,'journal_to')
        queue=[]
        readonly.journal_to(stock.native,stock.pages['watermark'],final,stock.pages['nodes'],queue,
                            io.scope,deadline=stock.deadline)
        need(not queue,'day_stock_changed_during_replay')
        now=datetime.now(timezone.utc)
        upper=touched_upper(stock.pages['nodes'],events,boundary,now)
        kind='COMPLETE_NATIVE_RETAINED_USN06_TOUCHED_CURRENT_PAGE_UPPER'
    qualify()
    read_source(p.__file__,PROFILE_SHA)
    need(started<=now<=datetime.now(timezone.utc) and p.day.day(started)==p.day.day(now) and
         time.monotonic()<stock.deadline,
         'day_terminal_capture_bound')
    return {'schema':'typed_actual_day_usage_upper_r2','business_day':p.day.day(now),
        'scope_sha256':io.scope_hash,'volume_id':sample['volume']['volume_id'],
        'volume':dict(sample['volume']),
        'daily_net_growth_upper_bytes':upper,'current_stock_upper_bytes':sample['allocated_upper_bound_bytes'],
        'current_stock_lower_bytes':stock_lower,
        'observed_at':now.isoformat(),'source_sample_sha256':p.c.digest(sample),'derivation':kind,
        'old_charge_released':False,'negative_growth_credit':False,'global_writer_absence':False}
