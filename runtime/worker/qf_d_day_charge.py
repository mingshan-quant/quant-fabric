"""Conservative owned-writer daily charges IN the original checkpoint.

This versioned source does not authorize execution or assert external coverage.
Original native owner/claim guards remain mandatory. This metadata-only source
reserves a claimed positive-allocation ceiling pending writer qualification.
The bound must cover transient writes and checkpoint metadata; deletion earns no
credit. Actual enforcement and full writer coverage remain absent. Unknown old bounds stop the affected operation. No invented day baseline.
"""
from copy import deepcopy
from datetime import datetime, timezone, timedelta, date
import os
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import decode, plain, MAX_RECORD

FIELD='owned_positive_allocation_day_charge_v1'
OP='owned-positive-allocation-charge-v1'
CAP=2_000_000_000
MAX_OPERATIONS=256


def day(now):
    c.require(now.tzinfo is not None,'day_charge_UTC_required')
    return (now.astimezone(timezone(timedelta(hours=8)))-timedelta(hours=6)).date().isoformat()


def prior_bounds(state):
    """Old reservations cannot disappear or be assigned a fabricated zero."""
    out={}
    for task,row in state['reservations'].items():
        req=row.get('request') or {}
        g,p=req.get('persistent_growth_bound_bytes'),req.get('peak_bound_bytes')
        c.require(type(g) is int and type(p) is int and 0<=g<=p,
                  'day_charge_old_reservation_unknown')
        # Peak is retained conservatively even for historical terminal rows;
        # first migration does not infer which writes belong to today's day.
        out[task]={'bound_bytes':p,'terminal':row.get('status')=='TERMINAL'}
    c.require(len(out)<=MAX_OPERATIONS,'day_charge_old_inventory_bound')
    return out


def original_control_bytes(state):
    """Absent records mean no recorded precharge, never zero external usage."""
    from qf_d_paged_sampling import FIELD as PAGE, CONTROL_FIELD as CONTROL
    counters=[]
    for field,key in ((PAGE,'control_write_bound_used'),(CONTROL,'used_bytes')):
        if field in state:
            value=state[field]
            c.require(type(value) is dict and type(value.get(key)) is int and value[key]>=0,
                      'day_charge_old_control_unknown')
            counters.append(value[key])
    return max(counters,default=0)


def valid_day(value):
    try:return type(value) is str and date.fromisoformat(value).isoformat()==value
    except ValueError:return False


def valid_boundary(value,scope_hash):
    return type(value) is dict and value.get('scope_sha256')==scope_hash and all(
        type(value.get(k)) is str and bool(value[k]) for k in ('source','task_id','claim_id','generation'))


def validate_field(value,scope_hash):
    c.require(type(value) is dict and set(value)=={'schema','scope_sha256','business_day',
        'operations','carry_bytes','used_bytes','external_coverage','admission_allowed'} and
        value['schema']==FIELD and value['scope_sha256']==scope_hash and
        valid_day(value['business_day']) and
        value['external_coverage']=='UNKNOWN' and value['admission_allowed'] is False,
        'day_charge_field_identity')
    rows=value['operations']
    c.require(type(rows) is dict and len(rows)<=MAX_OPERATIONS,'day_charge_row_bound')
    for name,row in rows.items():
        c.require(type(name) is str and 1<=len(name)<=128 and type(row) is dict and set(row)=={'input_sha256',
            'bound_bytes','terminal','boundary','charged_day'} and type(row['bound_bytes']) is int and
            row['bound_bytes']>0 and type(row['terminal']) is bool and
            type(row['input_sha256']) is str and len(row['input_sha256'])==64 and
            all(x in '0123456789abcdef' for x in row['input_sha256']) and
            valid_day(row['charged_day']) and row['charged_day']<=value['business_day'] and
            valid_boundary(row['boundary'],scope_hash),
            'day_charge_operation_identity')
    c.require(len({r['input_sha256'] for r in rows.values()})==len(rows),
              'day_charge_duplicate_identity')
    c.require(type(value['carry_bytes']) is int and value['carry_bytes']>=0 and
        type(value['used_bytes']) is int and
        value['carry_bytes']>=sum(r['bound_bytes'] for r in rows.values()
            if not r['terminal'] and r['charged_day']!=value['business_day']) and
        value['used_bytes']==value['carry_bytes']+sum(r['bound_bytes'] for r in rows.values()
            if r['charged_day']==value['business_day']) and
        0<=value['used_bytes']<=CAP,'day_charge_sum_or_cap')


def proposal(state,scope_hash,business_day,operation,identity,bound,boundary):
    c.require(type(operation) is str and 1<=len(operation)<=128 and
        type(identity) is str and len(identity)==64 and
        all(x in '0123456789abcdef' for x in identity) and
        type(bound) is int and 0<bound<=CAP and valid_day(business_day) and
        valid_boundary(boundary,scope_hash),'day_charge_request')
    old=state.get(FIELD)
    old_inventory=prior_bounds(state)
    c.require(operation not in old_inventory and not any(
        (r.get('request') or {}).get('input_sha256')==identity for r in state['reservations'].values()),
        'day_charge_old_operation_no_replay')
    recorded_carry=sum(x['bound_bytes'] for x in old_inventory.values())+original_control_bytes(state)
    if old is None:
        # Conservative migration: retain every actual old bound, plus the
        # already accumulated original maintenance precharge, never reset it.
        carry=recorded_carry
        value=dict(schema=FIELD,scope_sha256=scope_hash,business_day=business_day,
            operations={},carry_bytes=carry,used_bytes=carry,external_coverage='UNKNOWN',admission_allowed=False)
    else:
        validate_field(old,scope_hash)
        c.require(business_day>=old['business_day'],'day_charge_clock_rollback')
        c.require(operation not in old['operations'] and
            not any(x['input_sha256']==identity for x in old['operations'].values()),
            'day_charge_consumed_or_unknown')
        value=deepcopy(old)
        if business_day!=old['business_day']:
            # Keep full unresolved reservations, including absent/missing tasks.
            # Terminal same-day charges remain in old immutable state history.
            prior_unresolved=sum(x['bound_bytes'] for x in old['operations'].values()
                if not x['terminal'] and x['charged_day']!=old['business_day'])
            retained_original=max(recorded_carry,old['carry_bytes']-prior_unresolved)
            carry=retained_original+sum(x['bound_bytes'] for x in old['operations'].values() if not x['terminal'])
            value.update(business_day=business_day,carry_bytes=carry,used_bytes=carry)
        else:
            floor=recorded_carry+sum(x['bound_bytes'] for x in old['operations'].values()
                if not x['terminal'] and x['charged_day']!=business_day)
            extra=max(0,floor-value['carry_bytes'])
            value['carry_bytes']+=extra;value['used_bytes']+=extra
    c.require(len(value['operations'])<MAX_OPERATIONS,'day_charge_row_bound')
    value['operations'][operation]=dict(input_sha256=identity,bound_bytes=bound,
                                     terminal=False,boundary=deepcopy(boundary),charged_day=business_day)
    value['used_bytes']+=bound
    validate_field(value,scope_hash)
    return value


def check_research_validity(ref,scope_hash,operation,identity,boundary):
    """Optional restriction on a source-qualified research reserve, no authority.

    Accept only the pinned bounded versioned contract; never a caller callback.
    Ordinary reserves/recovery keep their original contract when ref is absent.
    """
    if ref is None:return
    c.require(type(ref) is dict and set(ref)=={'sha256','contract'} and
        type(ref['contract']) is dict and c.digest(ref['contract'])==ref['sha256'] and
        len(c.encoded(ref))<=32768,'day_charge_research_validity_pin')
    value=ref['contract']
    schema=value.get('schema')
    prefix={'original_research_positive_writer_budget_v1':'research-positive-v1:',
        'original_owned_file_budget_v2':'owned-file-v2:'}.get(schema)
    c.require(prefix is not None and
        value.get('scope_sha256')==scope_hash and value.get('input_sha256')==identity and
        value.get('task_id')==boundary['task_id'] and value.get('generation')==boundary['generation'] and
        operation==prefix+c.digest({'input_sha256':identity,'contract_sha256':ref['sha256']}),
        'day_charge_research_validity_identity')
    now=datetime.now(timezone.utc)
    c.require(value.get('business_day')==day(now) and type(value.get('expires_utc')) is str and
        c.instant(value['expires_utc'])>now,'day_charge_research_certificate_expired')


def promote_owned_head(cp,reference,*,before,head,pending_raw,boundary,prefix,charged_day=None,research_validity=None):
    """Prepare bounded persistence, then revalidate immediately before replace.

    The original promoter is immutable source evidence. This separate owned OP
    retains its one intent-bound temporary and performs final live custody,
    exact state/head/pending and (reserve only) day checks after preparation.
    """
    temporary=cp.path/('.head-forward-'+c.digest(reference)+'.tmp')
    plain(temporary)
    if temporary.exists():
        c.require(cp.read(temporary.name)==c.encoded(reference),
                  'day_charge_partial_head_requires_reconciliation')
        with temporary.open('rb') as stream:os.fsync(stream.fileno())
    else:
        with temporary.open('xb') as stream:
            stream.write(c.encoded(reference));stream.flush();os.fsync(stream.fileno())
    cp.fault(prefix+'_head_prepared')
    target=cp.path/'checkpoint.json';plain(target)
    # Load platform functions and argument conversion before the final checks.
    if os.name=='nt':
        import ctypes
        from ctypes import wintypes
        move=ctypes.WinDLL('kernel32',use_last_error=True).MoveFileExW
        move.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.DWORD]
        move.restype=wintypes.BOOL
        source_name,target_name=str(temporary),str(target)
        def replace():
            c.require(move(source_name,target_name,9)!=0,'day_charge_move_unknown')
    else:
        def replace():os.replace(temporary,target)
    with cp.guard() as final:
        c.require(valid_boundary(final,cp.scope_hash) and final==boundary,
                  'day_charge_final_custody_changed')
        current,current_head=cp.load()
        c.require(current_head==head and current==before and cp.read('pending.json')==pending_raw,
                  'day_charge_final_CAS')
        # CAS reads may themselves be slow. The original exclusion remains held
        # while custody is checked once more; no checkpoint I/O follows that
        # terminal check before replacement.
        with cp.guard() as terminal:
            c.require(valid_boundary(terminal,cp.scope_hash) and terminal==boundary,
                      'day_charge_final_custody_changed')
            if charged_day is not None:
                c.require(day(datetime.now(timezone.utc))==charged_day,'day_charge_crossed_boundary')
            if research_validity is not None:
                # The proposed row's identity is pinned by its deterministic OP;
                # pass the captured restriction, not an arbitrary authority hook.
                value=research_validity['contract']
                prefix={'original_research_positive_writer_budget_v1':'research-positive-v1:',
                    'original_owned_file_budget_v2':'owned-file-v2:'}[value['schema']]
                operation=prefix+c.digest({'input_sha256':value['input_sha256'],
                    'contract_sha256':research_validity['sha256']})
                check_research_validity(research_validity,cp.scope_hash,operation,value['input_sha256'],terminal)
            replace()
            cp.sync_directory()
    cp.fault(prefix+'_head_durable')


def reserve(cp,operation,identity,positive_allocation_bound_bytes,allocation_unit_bytes,*,research_validity=None):
    """Pending is first write; no process/output creation occurs here.

    bound must later be enforced by the real writer, not supplied by a model.
    Metadata ceiling covers two copies of maximal intent/state/head persistence,
    including an interrupted recovery. Source qualification is separate.
    """
    restriction=deepcopy(research_validity)
    unit=allocation_unit_bytes
    c.require(type(unit) is int and 512<=unit<=2*1024*1024 and unit&(unit-1)==0,
              'day_charge_allocation_unit')
    metadata=12*((MAX_RECORD+8192+unit-1)//unit)*unit+16*unit
    c.require(type(positive_allocation_bound_bytes) is int and positive_allocation_bound_bytes>0,
              'day_charge_positive_bound')
    bound=positive_allocation_bound_bytes+metadata
    with cp.owned() as boundary:
        state,head=cp.load()
        c.require(head is not None,'day_charge_existing_checkpoint_required')
        prior_reference=decode(cp.read('checkpoint.json'))
        c.require(c.digest(prior_reference)==head,'day_charge_prior_head_changed')
        value=proposal(state,cp.scope_hash,day(datetime.now(timezone.utc)),operation,identity,bound,boundary)
        proposed=deepcopy(state);proposed[FIELD]=value
        proposed.update(sequence=state['sequence']+1,previous_head_sha256=head,
                        last_boundary=boundary,last_operation=OP)
        reference=dict(path='state-'+c.digest(proposed)+'.json',sha256=c.digest(proposed))
        intent=dict(schema='storage_checkpoint_intent_v1',before_head=head,after=reference,
                    operation=OP,boundary=boundary,proposed_state=proposed,prior_state=prior_reference)
        raw=c.encoded(intent);c.require(len(raw)<=MAX_RECORD,'day_charge_record_bound')
        pending=cp.path/'pending.json';plain(pending)
        # Reads/proposal/encoding/path checks can consume the initial lease/day.
        # No checkpoint I/O follows this ready check before exclusive creation.
        with cp.guard() as ready:
            c.require(valid_boundary(ready,cp.scope_hash) and ready==boundary,
                      'day_charge_initial_custody_changed')
            c.require(day(datetime.now(timezone.utc))==value['business_day'],
                      'day_charge_crossed_boundary')
            check_research_validity(restriction,cp.scope_hash,operation,identity,ready)
            with pending.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
            cp.sync_directory()
        cp.fault('day_charge_pending_durable')
        cp.immutable('intent',intent);cp.immutable('state',proposed)
        c.require(cp.load()[1]==head and cp.read('pending.json')==raw,'day_charge_CAS')
        promote_owned_head(cp,reference,before=state,head=head,pending_raw=raw,
            boundary=boundary,prefix='day_charge',charged_day=value['business_day'],research_validity=restriction)
        c.require(cp.load()[1]==c.digest(reference) and cp.read('pending.json')==raw,
                  'day_charge_readback')
        pending.unlink();cp.sync_directory()
        return dict(owned_day_reserved_bytes=value['used_bytes'],metadata_bound_bytes=metadata,
            checkpoint_head_sha256=cp.load()[1],operation=operation,refund=False,
            external_coverage='UNKNOWN',execution_eligible=False)


def reference_state(cp,reference):
    c.require(type(reference) is dict and set(reference)=={'path','sha256'} and
        type(reference['sha256']) is str and len(reference['sha256'])==64 and
        all(x in '0123456789abcdef' for x in reference['sha256']) and
        reference['path']=='state-'+reference['sha256']+'.json','day_charge_reference_identity')
    raw=cp.read(reference['path']);state=decode(raw)
    c.require(c.digest(state)==reference['sha256'] and c.encoded(state)==raw,
              'day_charge_reference_changed')
    return state


def pending_transition(cp,raw):
    """Prove the one added reservation and all unchanged original state bytes."""
    intent=decode(raw)
    c.require(type(intent) is dict and set(intent)=={'schema','before_head','after',
        'operation','boundary','proposed_state','prior_state'} and
        intent['schema']=='storage_checkpoint_intent_v1' and intent['operation']==OP and
        c.encoded(intent)==raw,'day_charge_not_our_intent')
    before=reference_state(cp,intent['prior_state']);proposed=intent['proposed_state']
    c.require(c.digest(intent['prior_state'])==intent['before_head'] and
        type(proposed) is dict and proposed.get('scope_sha256')==cp.scope_hash and
        before.get('scope_sha256')==cp.scope_hash and valid_boundary(intent['boundary'],cp.scope_hash),
        'day_charge_prior_state_changed')
    expected_reference={'path':'state-'+c.digest(proposed)+'.json','sha256':c.digest(proposed)}
    c.require(intent['after']==expected_reference,'day_charge_proposed_reference_changed')
    validate_field(proposed.get(FIELD),cp.scope_hash)
    old_rows=(before.get(FIELD) or {}).get('operations',{})
    rows=proposed[FIELD]['operations'];added=set(rows)-set(old_rows)
    c.require(len(added)==1,'day_charge_recovery_one_operation_required')
    operation=next(iter(added));row=rows[operation]
    expected=deepcopy(before)
    expected[FIELD]=proposal(before,cp.scope_hash,proposed[FIELD]['business_day'],operation,
                            row['input_sha256'],row['bound_bytes'],intent['boundary'])
    expected.update(sequence=before['sequence']+1,previous_head_sha256=intent['before_head'],
                    last_boundary=intent['boundary'],last_operation=OP)
    c.require(expected==proposed,'day_charge_recovery_state_changed')
    return intent,before,proposed


def recover(cp,*,finish_uncommitted=False):
    """Explicit, bounded metadata continuation of this OP in the original path.

    Mirrors original forward recovery: observation never promotes an old head;
    explicit finish validates prior state and the exact proposed transition.
    A later business day keeps the original charged day and unresolved bound.
    No research replay, refund, output creation or execution permission.
    """
    c.require(type(finish_uncommitted) is bool,'day_charge_finish_flag')
    with cp.guard() as boundary:
        c.require(valid_boundary(boundary,cp.scope_hash),'day_charge_recovery_original_owner_required')
        state,current_head=cp.load();pending=cp.path/'pending.json';plain(pending)
        if not pending.exists():
            validate_field(state.get(FIELD),cp.scope_hash)
            return dict(status='DAY_CHARGE_ALREADY_COMMITTED',refund=False,auto_retry=False,
                        execution_eligible=False,external_coverage='UNKNOWN')
        raw=cp.read('pending.json');intent,before,proposed=pending_transition(cp,raw)
        if current_head==intent['before_head']:
            c.require(state==before,'day_charge_recovery_old_head_conflict')
            if not finish_uncommitted:
                return dict(status='EXPLICIT_METADATA_FINISH_REQUIRED',refund=False,auto_retry=False,
                    owned_day_reserved_bytes=proposed[FIELD]['used_bytes'],execution_eligible=False,
                    business_day=proposed[FIELD]['business_day'],external_coverage='UNKNOWN')
            cp.immutable('intent',intent);cp.immutable('state',proposed)
            c.require(cp.load()[1]==current_head and cp.read('pending.json')==raw,
                      'day_charge_recovery_CAS')
            promote_owned_head(cp,intent['after'],before=before,head=current_head,
                pending_raw=raw,boundary=boundary,prefix='day_charge_recovery')
        else:
            c.require(current_head==c.digest(intent['after']) and state==proposed,
                      'day_charge_recovery_head_conflict')
            c.require(reference_state(cp,intent['after'])==proposed,'day_charge_recovery_state_changed')
        with cp.guard() as final:
            c.require(final==boundary,'day_charge_recovery_custody_changed')
            c.require(cp.load()[0]==proposed and cp.read('pending.json')==raw,
                      'day_charge_recovery_readback')
            pending.unlink();cp.sync_directory()
        return dict(status='DAY_CHARGE_METADATA_RECOVERED',reservations_unchanged=True,refund=False,
            auto_retry=False,owned_day_reserved_bytes=proposed[FIELD]['used_bytes'],
            business_day=proposed[FIELD]['business_day'],execution_eligible=False,external_coverage='UNKNOWN')


def recovery_observation(cp):
    """A bounded amount requires exact attribution to before or proposed head.

    A valid foreign pending intent must not hide an unrelated current state's
    occupancy. Malformed or unattributed state/pending stays UNKNOWN/null.
    """
    pending=cp.path/'pending.json';present=False;value=None;proposed=None;head=None;unknown=False
    try:
        plain(pending);present=pending.exists()
        state,head=cp.load();value=state.get(FIELD)
        if value is not None:validate_field(value,cp.scope_hash)
        if present:
            raw=cp.read('pending.json');intent,before,after=pending_transition(cp,raw)
            c.require((head==intent['before_head'] and state==before) or
                (head==c.digest(intent['after']) and state==after),
                'day_charge_observation_head_conflict')
            proposed=after[FIELD]
            c.require(cp.load()==(state,head) and cp.read('pending.json')==raw,
                      'day_charge_observation_changed')
        else:
            unknown=value is None
            c.require(cp.load()==(state,head) and not pending.exists(),
                      'day_charge_observation_changed')
    except (ValueError,OSError,KeyError,TypeError):unknown=True
    return dict(schema=FIELD,checkpoint_head_sha256=head,pending_intent_present=present,
        pending_charge_unknown=unknown,
        charge_status='UNKNOWN_OCCUPIED_NO_RETRY_OR_REFUND' if unknown else 'BOUNDED_METADATA_ONLY',
        owned_day_reserved_bytes=None if unknown else max(
            [v['used_bytes'] for v in (value,proposed) if v is not None],default=None),
        business_day=None if unknown else (proposed or value or {}).get('business_day'),
        refund=False,auto_retry=False,execution_eligible=False,external_coverage='UNKNOWN')
