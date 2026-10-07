"""Specific Owner-approved call on the existing stickyblocked native card.

Consumption primitive only: original role authenticates Owner/entry before use.
No admission issuer, default dispatch, new queue/schema, finance ledger or signer.
No Provider call at import. The original native task stays blocked throughout.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat

TASK='t_9174d027'
KEY='source24-policy-reference-r1-fa115249-owner-0dd045ae9c8881918ef82bdeeb4eb9c2'
OWNER='Sentinel_0dd045ae9c8881918ef82bdeeb4eb9c2'
BODY_SHA='7bec8a2c70dddd47fbffa9a16accc8212cce8d7b1be6a37c9081be856df27e7d'
TARGET_SHA='33db54277c81b9443e89a298f97ff1a58b2f4562b06c4dfba9dff412f70b3e92'
GUARD_SHA='952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903'
NATIVE_SHA='b51a4ea1d2fe614f9c69c79e8c9a5345e711b2f1171916840a4ada5edb106edf'
EXPIRES=datetime(2026,10,7,4,0,0,tzinfo=timezone.utc)
EVENT='source24_owner_call_v1'
CAPTURE_SHA='7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'
CONNECT_SHA='e275e08d03b8af82213452e33db4bd246f485f6cba4db52434c6cdc5944e319f'
RUN='source24-owner-0dd045ae9c8881918ef82bdeeb4eb9c2'

def need(ok,reason):
    if not ok:raise ValueError('source24_owner_once:'+reason)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def now():return datetime.now(timezone.utc)
def strict(raw):
    def pairs(items):
        out={}
        for k,v in items:
            need(k not in out,'duplicate_json_key');out[k]=v
        return out
    def constant(_):raise ValueError('source24_owner_once:nonfinite_json')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=constant)
def digest(x):return type(x) is str and len(x)==64 and all(c in '0123456789abcdef' for c in x)

def request_output_contract(raw):
    """Facts from the actual final body; never an authorization/qualification."""
    try:value=strict(raw)
    except (ValueError,RecursionError,UnicodeError):return None
    if type(value) is not dict:return None
    cap=value.get('max_tokens')
    if (value.get('thinking')!={'type':'disabled'} or value.get('reasoning_effort') not in (None,'none')
        or type(cap) is not int or not 1<=cap<=8192):return None
    return dict(thinking_type='disabled',reasoning_effort=value.get('reasoning_effort'),max_tokens=cap)

def charged_output_problem(observed,contract):
    """Same SDK/collect predicate: total observation differs from optional CoT.

Missing optional detail is UNKNOWN, not observed0. It is compatible only with
the recorded explicit nonthinking request. Malformed/present contradictory
detail/content is not treated as absent or converted to a pass.
    """
    if (type(contract) is not dict or set(contract)!={'thinking_type','reasoning_effort','max_tokens'}
        or contract.get('thinking_type')!='disabled' or contract.get('reasoning_effort') not in (None,'none')
        or type(contract.get('max_tokens')) is not int or not 1<=contract['max_tokens']<=8192):
        return 'unbound_nonthinking_request'
    total=observed.get('charged_output_tokens')
    if (observed.get('completion_total_state')!='OBSERVED'
        or observed.get('complete_charged_output_observed') is not True
        or type(total) is not int or not 0<=total<=contract['max_tokens']):return 'completion_total_invalid'
    if observed.get('reasoning_content_state') not in ('ABSENT','NULL','EMPTY_STRING'):
        return 'reasoning_content_contradicts_nonthinking_or_invalid'
    state=observed.get('reasoning_tokens_state');value=observed.get('reasoning_tokens')
    if state in ('ABSENT_DETAILS','ABSENT_REASONING'):
        if value is not None or observed.get('reasoning_tokens_status')!='UNKNOWN':return 'missing_breakdown_misrepresented'
        return None
    if state!='OBSERVED' or type(value) is not int:return 'reasoning_breakdown_invalid'
    if value!=0:return 'reasoning_breakdown_contradicts_nonthinking'
    if observed.get('reasoning_tokens_status')!='OBSERVED':return 'reasoning_breakdown_status'
    return None

def decision_problem(value):
    """Complete candidate decision shape; never a signature/resource issuer."""
    if type(value) is not dict:return 'decision_object_missing'
    required={'target_sha256','classification','reasons','missing_real_inputs','resource_applicability'}
    missing=required-set(value)
    if missing:return 'decision_missing_fields:'+','.join(sorted(missing))
    if value['target_sha256']!=TARGET_SHA:return 'decision_target_mismatch'
    if value['classification'] not in ('APPLICABLE_EXISTING_ACCEPTANCE','REQUIRES_NEW_ACCEPTANCE','REJECT'):
        return 'decision_classification'
    def strings(v,nonempty=False):
        return type(v) is list and (not nonempty or bool(v)) and all(type(s) is str and bool(s.strip()) for s in v)
    if not strings(value['reasons'],True):return 'decision_reasons'
    if not strings(value['missing_real_inputs']):return 'decision_missing_real_inputs'
    resource=value['resource_applicability']
    if type(resource) is not dict:return 'decision_resource_object'
    if type(resource.get('status')) is not str or not resource['status'].strip():return 'decision_resource_status'
    if not strings(resource.get('reasons'),True):return 'decision_resource_reasons'
    return None

@contextmanager
def exact_dispatch_lock(db_path):
    """Same original lock name, strict existing-file Linux flock, no fail-open.

    Original _dispatch_tick_lock can yield True after open failure; this bounded
    use refuses that behavior. It never creates directories or another lock.
    """
    p=Path(db_path);need(p.is_absolute() and p.resolve(strict=True)==p,'db_path')
    lock=p.with_name(p.name+'.dispatch.lock')
    fd=os.open(lock,os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        original=os.fstat(fd);need(stat.S_ISREG(original.st_mode) and original.st_nlink==1,'lock_links')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        live=lock.stat();need((live.st_dev,live.st_ino)==(original.st_dev,original.st_ino),'lock_identity')
        yield fd
    finally:
        os.close(fd)

class NativeOnce:
    """Use existing native write_txn/_append_event and task_events only.

    A controlled call claim is deliberately a named event on the blocked task,
    not ready->running ordinary dispatcher claim. Ordinary run/retry APIs could
    revive it; keeping stickyblocked makes their automatic path inapplicable.
    """
    def __init__(self,native,conn,body,target,binding,lock_fd,clock=now):
        need(sha(Path(native.__file__).read_bytes())==NATIVE_SHA,'native_source_pin')
        need(callable(native.write_txn) and callable(native._append_event),'native_api')
        need(sha(body)==BODY_SHA and len(body)==6279,'original_body')
        need(sha(target)==TARGET_SHA,'original_target')
        required={'role_receipt_sha256','installation_binding_sha256','prompt_sha256','system_messages_sha256','db_path'}
        need(type(binding) is dict and set(binding)==required,'binding_shape')
        need(all(digest(binding[k]) for k in required-{'db_path'}),'binding_digests')
        db=Path(binding['db_path']);need(db.is_absolute() and db.resolve(strict=True)==db,'db_binding_path')
        lock=db.with_name(db.name+'.dispatch.lock');st=os.fstat(lock_fd);live=lock.stat()
        need(stat.S_ISREG(st.st_mode) and st.st_nlink==1
            and (st.st_dev,st.st_ino)==(live.st_dev,live.st_ino),'original_lock_fd')
        fcntl.flock(lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        self.lock_fd=lock_fd
        need([r[2] for r in conn.execute('PRAGMA database_list') if r[1]=='main']==[str(db)],'actual_connection_file')
        self.binding=strict(encoded(binding))
        self.native,self.conn,self.clock=native,conn,clock
        self.body,self.target=body,target
        # Caller uses original authorized existing board connection. Connection
        # scoped FULL durability, not schema migration or global setting change.
        need(not conn.in_transaction,'open_transaction')
        need(conn.execute('PRAGMA journal_mode').fetchone()[0].lower()=='wal','existing_wal_required')
        conn.execute('PRAGMA synchronous=FULL')
        need(conn.execute('PRAGMA synchronous').fetchone()[0]==2,'full_durability')

    def events(self):
        rows=self.conn.execute('SELECT id,task_id,payload FROM task_events WHERE kind=? ORDER BY id LIMIT 4097',(EVENT,)).fetchall()
        need(len(rows)<=4096,'event_scan_bound')
        out=[]
        for row in rows:
            v=strict(row['payload']);need(type(v) is dict,'event_object')
            if v.get('owner_approval')==OWNER:
                need(row['task_id']==TASK and v.get('body_sha256')==BODY_SHA and v.get('target_sha256')==TARGET_SHA,'owner_scope_conflict')
                out.append(v)
        return out

    def task(self):
        rows=self.conn.execute('SELECT * FROM tasks WHERE idempotency_key=?',(KEY,)).fetchall()
        need(len(rows)==1 and rows[0]['id']==TASK,'same_key_all_states')
        r=rows[0];need(r['status']=='blocked' and sha(r['body'].encode())==BODY_SHA,'held_body_state')
        need(r['claim_lock'] is None and r['current_run_id'] is None and r['worker_pid'] is None,'ordinary_dispatch_conflict')
        need(self.conn.execute('SELECT COUNT(*) FROM task_runs WHERE task_id=?',(TASK,)).fetchone()[0]==0,'ordinary_run_history')
        original=self.conn.execute('SELECT kind,payload FROM task_events WHERE task_id=? ORDER BY id',(TASK,)).fetchall()
        need(len(original)>=2 and original[0]['kind']=='created' and original[1]['kind']=='blocked'
            and strict(original[1]['payload']).get('reason')=='initial_status','original_sticky_block')
        return r

    def emit(self,phase,claim,**extra):
        record=dict(phase=phase,claim=claim,owner_approval=OWNER,native_task_id=TASK,
            body_sha256=BODY_SHA,target_sha256=TARGET_SHA,recorded_at=self.clock().isoformat(),
            binding=self.binding,actual_cost=None,actual_cost_status='UNKNOWN',**extra)
        self.native._append_event(self.conn,TASK,EVENT,record)
        return record

    def reserve_request(self,raw):
        """Native controlled claim AND irreversible wire CAS in one transaction.

        Invoked only at final952 transport boundary. Ambiguous COMMIT prevents
        current send; read-only recovery never returns another send permission.
        Original role authenticates actual approval/applicability before SDK;
        this adapter cannot issue permissions or infer them from Builder fields.
        """
        need(self.clock()<EXPIRES,'expired')
        os.fstat(self.lock_fd)  # Closed holder never returns a send permission.
        claim=RUN  # Existing capture ABI can bind this before child startup.
        with self.native.write_txn(self.conn):
            self.task();need(not self.events(),'owner_used_no_retry')
            need(self.clock()<EXPIRES,'expired')
            self.emit('CONTROLLED_CLAIMED',claim,maximum_total_cny='3.00',
                maximum_physical_requests=1,maximum_complete_output_tokens=8192,
                expiry=EXPIRES.isoformat(),dispatcher_card_remains='blocked')
            reserved=self.emit('WIRE_RESERVED',claim,request_body_sha256=sha(raw),
                request_body_bytes=len(raw),physical_request_reservation=1,
                no_refund=True,cost_ceiling_cny='2.07',cash_fee_observed=False,
                request_output_contract=request_output_contract(raw))
        # Commit can cross the approved deadline. The durable events remain
        # SPENT, but there is no permission to send after that boundary.
        need(self.clock()<EXPIRES,'expired_after_commit_spent')
        return reserved

    def reserve_on_transport_thread(self,raw):
        """Fresh original tracked connection IN the final SDK send thread.

Native default connections are thread-affine. _sqlite_connect does not invoke
connect's schema initializer or change the board. Source-bound helper only;
no check_same_thread=False sharing or ad-hoc live DB connection route.
        """
        txn=getattr(self.native.write_txn,'__wrapped__',None)
        need(txn is not None,'original_transaction_wrapper')
        factory=txn.__globals__.get('_sqlite_connect')
        need(callable(factory) and sha(Path(factory.__code__.co_filename).read_bytes())==CONNECT_SHA,'tracked_connect_source')
        conn=factory(Path(self.binding['db_path']))
        try:
            conn.row_factory=sqlite3.Row
            local=NativeOnce(self.native,conn,self.body,self.target,self.binding,self.lock_fd,self.clock)
            return local.reserve_request(raw)
        finally:conn.close()

    def collect_verified(self,capture,args,attempt):
        """Recompute original captured receipt; no SDK/reserve/send reachable.

        Complete result remains a candidate decision for the original consumer.
        Timeout/interrupted exit0, incomplete/missing observation stay failed.
        """
        need(sha(Path(capture.__file__).read_bytes())==CAPTURE_SHA,'capture_source_pin')
        need(args.mode=='collect' and args.task_id==TASK and args.source_id==TARGET_SHA
            and args.attempt_id==OWNER,'capture_invocation_binding')
        binding,key=capture.identity(args)
        receipt=capture.collect(attempt,binding,key,args)
        raw=(Path(attempt)/'receipt.json').read_bytes()
        need(strict(raw)==receipt,'capture_receipt_bytes')
        h=self.events();need(len(h)>=2 and h[1]['phase']=='WIRE_RESERVED','wire_missing')
        claim=h[0]['claim']
        need(args.run_id==claim and receipt['binding']['authorization_ref']==OWNER,'capture_claim')
        event={}
        if receipt['result_available'] is True:event=strict((Path(attempt)/'result.jsonl').read_bytes())
        e=receipt['execution']
        ok=(e.get('reason')=='exited' and type(e.get('native_exit_code')) is int and e['native_exit_code']==0
            and e.get('raw_complete') is True and event.get('completed') is True and event.get('failed') is False
            and event.get('finish_reason')=='stop'
            and event.get('turn_exit_reason') in ('text_response(finish_reason=stop)','completed','end_turn','stop')
            and event.get('task_id')==TASK and event.get('source_id')==TARGET_SHA
            and event.get('owner_approval')==OWNER and event.get('claim')==claim
            and event.get('role_receipt_sha256')==self.binding['role_receipt_sha256']
            and event.get('request_body_sha256')==h[1]['request_body_sha256']
            and charged_output_problem(event,h[1].get('request_output_contract')) is None
            and decision_problem(event.get('decision')) is None)
        ref={'path':str(Path(attempt)/'receipt.json'),'sha256':sha(raw)}
        phase='CAPTURED_AWAITING_ORIGINAL_CONSUMER' if ok else 'FAILED_OR_UNKNOWN_NO_RETRY'
        with self.native.write_txn(self.conn):
            self.task();fresh=self.events()
            need(fresh[:2]==h[:2] and fresh[0]['binding']==self.binding,'collect_binding_drift')
            if len(fresh)==3:
                need(fresh[2]['capture_ref']==ref and fresh[2]['phase']==phase,'collect_conflict');return fresh[2]
            need(len(fresh)==2,'unexpected_history')
            return self.emit(phase,claim,capture_ref=ref,physical_request_reservation=1,
                no_refund=True,acceptance=False,actual_hermes_decision_consumed=False)

def guard_class(original,once,prompt):
    """Extend exact952 guard, retaining native shared transport/socket policy.

    Candidate requires explicit non-thinking wire. Reasoning charged output is
    zero under official disabled mode; entire output <=8192. Enabled/implicit
    thinking fails before wire. This narrower mode must be zero-egress inspected
    in actual SDK before eligibility; no config mutation/unsupported override.
    """
    need(sha(Path(original.__file__).read_bytes())==GUARD_SHA,'guard_source_pin')
    need(sha(prompt)==once.binding['prompt_sha256'],'fixed_prompt')
    marker='GOVERNANCE_REQUEST_SHA256:'+sha(prompt)
    class TaskBoundGuard(original.BudgetGuard):
        def __init__(self,directory,inspect_only=False):
            super().__init__(directory,marker,maximum=1,inspect_only=inspect_only)
            self.reservation=None
            self._installed=False
            self.inspection_exception=original.BudgetInspectionComplete
        def install(self):
            if self._installed:return
            result=super().install();self._installed=True;return result
        def reserve(self,request):
            raw=request.read();need(len(raw)<=131072,'complete_input_bytes')
            value=strict(raw)
            need(type(value) is dict,'request_object')
            need(value.get('thinking')=={'type':'disabled'},'complete_output_cap_requires_explicit_thinking_disabled')
            need(value.get('reasoning_effort') in (None,'none'),'reasoning_override')
            need(type(value.get('max_tokens')) is int and 1<=value['max_tokens']<=8192,'output_bound')
            need(not any(k in value for k in ('max_completion_tokens','thinking_budget_tokens','reasoning','budget_tokens')),'ambiguous_output_cap')
            need(not any(k in value for k in ('best_of','service_tier','modalities','audio')),'unqualified_billing_extension')
            need(type(value.get('n',1)) is int and value.get('n',1)==1,'one_choice')
            need(value.get('stream',False) is False,'nonstream_capture_required')
            need(not value.get('tools') and not value.get('functions'),'tool_free')
            messages=value.get('messages');need(type(messages) is list and messages,'messages')
            need(all(type(m) is dict and set(m)=={'role','content'} and type(m['content']) is str
                for m in messages),'plain_text_messages')
            need(messages[-1]=={'role':'user','content':prompt.decode()+'\n'+marker}
                and all(m['role']=='system' for m in messages[:-1]),'fixed_complete_user_prompt')
            observed_system=sha(encoded(messages[:-1]).encode())
            if self.inspect_only:
                # Before first call the actual-role system hash is an observed
                # input, not a future decision/signature. Inspection never CASes.
                p=self.directory/'inspection-system-binding.json'
                with p.open('x') as h:
                    json.dump({'system_messages_sha256':observed_system,'prompt_sha256':sha(prompt),
                        'request_body_sha256':sha(raw),'provider_send':False,'claim':False},h)
                    h.flush();os.fsync(h.fileno())
            else:
                need(observed_system==once.binding['system_messages_sha256'],'original_role_system_binding')
            need(request.method=='POST' and request.url.scheme=='https' and request.url.host=='api.deepseek.com'
                and request.url.path in ('/chat/completions','/v1/chat/completions')
                and getattr(request.url,'port',None) in (None,443) and not getattr(request.url,'query',b'')
                and value.get('model')=='deepseek-flash','route_model')
            # Original validates endpoint/model/token/marker and reserves local
            # counter; no HTTP happens until durable original-board CAS returns.
            super().reserve(request)
            self.reservation=once.reserve_on_transport_thread(raw)
            # The tracked connection's close/finalizer can also consume time.
            # This is the final adapter check before original952 send resumes.
            need(once.clock()<EXPIRES,'expired_final_boundary_spent')
    return TaskBoundGuard
