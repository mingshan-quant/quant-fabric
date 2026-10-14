"""Single fixed current-Hermes final wire; all originals private, no grant issuance."""
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import stat
import ssl
import time
from datetime import datetime,timezone
import task_authority as authority
from task_ledger import Ledger

ROOT=Path('/opt/quant-fabric')
STATE=authority.STATE
OLD_SHA='952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903'
p=Path(__file__).with_name('outbound_budget_20261005.py')
if p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=OLD_SHA:raise RuntimeError('peak_once:old_guard_pin')
spec=importlib.util.spec_from_file_location('_original_send_guard',p)
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
MAX_SECONDS=420
from decoded_protocol import decode, safe_headers, RAW_LIMIT


def check(ok,why):
    if not ok:raise RuntimeError('peak_once:'+why)


def strict(raw):
    def pairs(items):
        result={}
        for k,v in items:
            check(k not in result,'duplicate_key');result[k]=v
        return result
    def invalid(value):raise ValueError('peak_once:nonfinite')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)


def plain(path,directory=False):
    check(path.is_absolute() and path.resolve()==path,'physical_path')
    for part in list(reversed(path.parents))+[path]:check(not stat.S_ISLNK(part.lstat().st_mode),'symlink')
    info=path.lstat()
    check(info.st_uid==os.getuid() and not info.st_mode&0o077,'private_owner_mode')
    check(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink==1,'type_links')
    return info


def read_private(path,maximum=131072):
    return authority.read(path,maximum)


def exclusive_bytes(directory,name,raw,maximum=131072):
    plain(directory,True)
    check(type(raw) is bytes and len(raw)<=maximum and '/' not in name and name not in ('.','..'),'artifact_bound')
    fd=os.open(directory/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)


def exclusive(directory,name,value):
    exclusive_bytes(directory,name,(json.dumps(value,sort_keys=True,allow_nan=False)+'\n').encode())


def clock(now):
    check(now.tzinfo is not None,'aware_clock')



def wire(raw,expected_user,output_cap=8192,wire_limit=131072,reasoning_profile=None,final_contract=None):
    check(type(raw) is bytes and len(raw)<=wire_limit,'wire_bound')
    body=strict(raw)
    allowed={'model','messages','tools','tool_choice','max_tokens','stream','stream_options',
             'reasoning_effort','thinking','temperature','top_p','n','response_format'}
    check(isinstance(body,dict) and set(body)<=allowed and body.get('model')=='deepseek-flash','wire_model_fields')
    check(body.get('tools') in (None,[]) and body.get('tool_choice') in (None,'none'),'tools')
    check(type(body.get('max_tokens')) is int and 1<=body['max_tokens']<=output_cap,'output_cap')
    messages=body.get('messages')
    check(isinstance(messages,list) and len(messages)==2 and
        [m.get('role') if isinstance(m,dict) else None for m in messages]==['system','user'] and
        all(set(m)=={'role','content'} and type(m['content']) is str for m in messages),'fresh_text_messages')
    check(messages[1]['content']==expected_user,'exact_primary_not_auxiliary')
    check(type(body.get('n',1)) is int and body.get('n',1)==1,'one_output')
    if reasoning_profile is None:
        check(body.get('reasoning_effort','high')=='high' and body.get('thinking',{'type':'enabled'})=={'type':'enabled'},'reasoning_profile')
    elif reasoning_profile=='THINKING_LOW_V1':
        check(body.get('thinking')=={'type':'enabled'} and body.get('reasoning_effort')=='low','reasoning_profile')
    elif reasoning_profile=='THINKING_DISABLED_V1':
        check(body.get('thinking')=={'type':'disabled'} and 'reasoning_effort' not in body,'reasoning_profile')
    else:check(False,'reasoning_profile')
    check(type(body.get('stream',False)) is bool,'stream_type')
    check('stream_options' not in body or body['stream'] is True and body['stream_options']=={'include_usage':True},'stream_options')
    for name,lo,hi in [('temperature',0,2),('top_p',0,1)]:
        if name in body:check(type(body[name]) in (int,float) and math.isfinite(body[name]) and lo<=body[name]<=hi,'sampling')
    check(body.get('response_format',{'type':'text'}) in ({'type':'text'},{'type':'json_object'}),'response_format')
    check(final_contract in (None,'NO_TOOLS_JSON_OBJECT_V1'),'final_contract')
    if final_contract is not None:
        check(body.get('response_format')=={'type':'json_object'} and body.get('tool_choice')=='none','review_json_wire')
        from cost_review_scope import JSON_REVIEW_SYSTEM
        check(JSON_REVIEW_SYSTEM in messages[0]['content'],'review_json_system_wire')
    return body


class BudgetGuard(old.BudgetGuard):
    def __init__(self,directory,request_bytes,binding_raw,inspect_only=False,repair=False,continuation_ref=None):
        check(not inspect_only and Path(directory)==STATE,'fixed_state_no_business_inspection')
        plain(STATE,True)
        check(type(repair) is bool,'repair_mode')
        self.state_directory=Path(directory);self.repair=repair
        self.attempt_key='governance-repair-02' if repair else 'governance'
        self.request_name='HERMES_GOVERNANCE_REPAIR_REQUEST.md' if repair else 'HERMES_GOVERNANCE_REQUEST.md'
        self.output_cap=16384 if repair else 8192
        self.request_limit=65536;self.wire_limit=131072
        self.max_seconds=MAX_SECONDS
        self.qualification_name='qualification-cap100-repair-02.json' if repair else 'qualification-cap100.json'
        self.request_bytes=request_bytes
        self.marker='GOVERNANCE_REQUEST_SHA256:'+hashlib.sha256(request_bytes).hexdigest()
        self.expected_user=request_bytes.decode('utf-8')+'\n'+self.marker
        super().__init__(directory,self.marker,maximum=1,inspect_only=False)
        self.binding_raw=binding_raw;self.binding=strict(binding_raw)
        self.wall=lambda:datetime.now(timezone.utc);self.monotonic_deadline=None
        self.policy_check=None;self.business_session_reserved=False
        self.registration=authority.registration(directory, require_fresh=False)
        self.ledger=Ledger(directory,self.registration)
        self.continuation_ref=continuation_ref
        self.continuation_proof=None
        self.reasoning_profile=None;self.final_contract=None
        if continuation_ref is not None:
            check(not repair,'separate_stage_and_legacy_repair')
            from ledger_recovery import continuation
            self.continuation_proof=continuation(self.state_directory,self.registration,self.ledger.rows(),continuation_ref)
            self.attempt_key=self.continuation_proof['stage']
            if authority.is_review(self.attempt_key):
                self.output_cap=16384;self.request_limit=614400;self.wire_limit=1048576
                from cost_review_scope import prepared_request,scope_reasoning,scope_final_contract
                self.reasoning_profile=scope_reasoning(self.state_directory,self.attempt_key)
                self.final_contract=scope_final_contract(self.state_directory,self.attempt_key)
                check(prepared_request(self.state_directory,self.attempt_key)==request_bytes,'review_scope_request_binding')
            self.max_seconds=self.continuation_proof['timeout_seconds']
            self.request_name=self.attempt_key+'.request.md'
            if authority.is_review(self.attempt_key):
                from cost_review_scope import stage_names
                self.request_name=stage_names(self.attempt_key)[1]
            self.qualification_name=self.attempt_key+'.qualification.json'
            self.directory=self.state_directory/self.attempt_key
            check(hashlib.sha256(request_bytes).hexdigest()==self.continuation_proof['request_sha256'], 'stage_request')
            check(hashlib.sha256(binding_raw).hexdigest()==self.continuation_proof['qualification']['sha256'] and
                self.continuation_proof['qualification']['file']==self.qualification_name,'stage_qualification_file')
        b=self.binding
        check(type(b) is dict and set(b)=={'schema','authorization_scope','receiver_task_id','currency',
            'provider','model','main_verdict','automatic_retry','auto_recovery','concurrency','request_sha256',
            'registration_sha256','runtime','resource_binding','final_wire_sha256'},'qualified_schema')
        check(b['schema']=='main_governance_qualification_shared_cap100_v1' and
            b['authorization_scope']==('QUALIFIED_COMPLETE_TASK_NEXT_STAGE_ONLY' if continuation_ref is not None else
                'CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY') and
            b['receiver_task_id']==authority.RECEIVER,'qualified_scope_receiver')
        check(b['currency']=='CNY' and b['provider']=='deepseek' and b['model']=='deepseek-flash','account_route')
        check(b['main_verdict']=='VERIFIED_APPLICABLE_OWNER_SOURCE_CNY_RUNTIME_RESOURCE' and
            b['automatic_retry'] is False and type(b['auto_recovery']) is int and b['auto_recovery']==0 and
            type(b['concurrency']) is int and b['concurrency']==1,'native_qualification_required')
        check(b['request_sha256']==hashlib.sha256(request_bytes).hexdigest() and
            b['registration_sha256']==self.registration['raw_sha256'],'request_registration_pin')
        self.refs=[]
        for key in ('runtime','resource_binding'):
            ref=b[key];raw=authority.ref(directory,ref)
            self.refs.append((Path(directory)/ref['file'],ref['sha256']))
        if self.continuation_proof is not None:
            check(b['resource_binding']==self.continuation_proof['resource_binding'],'same_stage_resource_binding')
        self.approval={'source_sha256':authority.OWNER_SHA,'owner_cap_micro_cny':authority.CAP}
        if repair:
            import repair_contract
            self.repair_proof=repair_contract.load(self.state_directory,self.registration)
            self.directory=self.state_directory/repair_contract.ATTEMPT
        self.financial={'status':'REGISTERED_FINANCIAL_BOUND_ONLY','provider_send_permitted':False,
            'per_request_upper_micro_cny':self.repair_proof['reserved_upper_micro_cny'] if repair else
                authority.REVIEW_SEND if authority.is_review(self.attempt_key) else authority.PER_SEND,'complete_task_cap_micro_cny':authority.CAP,
            'actual_charge_micro_cny':None,'grant_effective':False}

    def recheck(self):
        now=self.wall();clock(now)
        current=authority.registration(self.state_directory,now,require_fresh=False)
        check(current['raw_sha256']==self.registration['raw_sha256'],'registration_drift')
        for path,digest in self.refs:check(hashlib.sha256(read_private(path)).hexdigest()==digest,'qualification_drift')
        check(read_private(self.state_directory/self.qualification_name)==self.binding_raw,'binding_drift')
        check(read_private(self.state_directory/self.request_name,self.request_limit)==self.request_bytes,'request_drift')
        if authority.is_review(self.attempt_key):
            from cost_review_scope import prepared_request,verify_live_root
            check(prepared_request(self.state_directory,self.attempt_key)==self.request_bytes,'review_scope_late_drift')
            verify_live_root(self.state_directory,self.attempt_key)
            from cost_review_scope import scope_reasoning,scope_final_contract
            check(scope_reasoning(self.state_directory,self.attempt_key)==self.reasoning_profile,'review_reasoning_drift')
            check(scope_final_contract(self.state_directory,self.attempt_key)==self.final_contract,'review_final_contract_drift')
        available,sha=authority.fresh_balance(self.state_directory,current,now)
        if self.continuation_ref is None:self.ledger.refresh_balance(available,sha)
        else:
            check(hashlib.sha256(authority.ref(self.state_directory,self.continuation_ref)).hexdigest()==
                self.continuation_proof['proof_sha256'],'stage_handoff_drift')
            check(self.ledger.status()['reserved_or_committed_risk_micro_cny']<=available,'stage_balance_risk')
        if self.repair:
            import repair_contract
            check(repair_contract.load(self.state_directory,current)==self.repair_proof,'repair_proof_drift')
        return self.ledger.status()

    def start_execution(self):
        self.recheck();self.ensure_business_unused()
        check(not (self.directory/'physical-send-reservation.json').exists() and
            not (self.directory/'outbound.jsonl').exists(),'old_consumption_present')
        # Journal risk and exclusive stage are durable BEFORE the one SDK constructor.
        if self.continuation_ref is not None:
            self.ledger.reserve_next_stage(self.continuation_ref)
            self.directory.mkdir(mode=0o700);plain(self.directory,True)
            fd=os.open(self.state_directory,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
        elif self.repair:
            self.ledger.reserve_repair(self.repair_proof)
            # Journal reservation precedes directory/constructor. A partial
            # create or crash stays consumed; never replace or reuse it.
            self.directory.mkdir(mode=0o700)
            plain(self.directory,True)
            fd=os.open(self.state_directory,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
        else:
            self.ledger.reserve_session('governance',hashlib.sha256(self.request_bytes).hexdigest(),'Main-Hermes-governance')
        self.business_session_reserved=True
        exclusive(self.directory,'execution-start.json',{'schema':'governance_execution_start_cap100_v1',
            'receiver_task_id':authority.RECEIVER,'owner_sha256':authority.OWNER_SHA,
            'registration_sha256':self.registration['raw_sha256'],'request_sha256':hashlib.sha256(self.request_bytes).hexdigest(),
            'maximum_physical_requests':1,'native_sessions':1,'automatic_retry':False,'created_utc':self.wall().isoformat()})

    def ensure_business_unused(self):
        prior=('execution-start.json','sdk-start-r4.json','business-session-reservation.json',
            'inspection-start.json','native-start.json','execution-native-identity.json')
        check(not any((self.directory/name).exists() for name in prior),'business_session_consumed_or_unknown')
        s=self.ledger.status()
        check(self.attempt_key not in s['consumed_stages'],'journal_stage_consumed')
        if self.repair or self.continuation_ref is not None:check(not self.directory.exists(),'attempt_directory_already_present')

    def reserve_business_session(self,inspect_only):
        check(not inspect_only and self.business_session_reserved,'session_not_reserved_or_inspection_forbidden')

    def reserve(self,request):
        self.recheck()
        check(request.method=='POST' and request.url.scheme=='https' and request.url.host=='api.deepseek.com' and
            request.url.port in (None,443) and request.url.path in ('/chat/completions','/v1/chat/completions') and
            not request.url.query and not request.url.username and not request.url.password,'final_route')
        raw=request.read();body=wire(raw,self.expected_user,self.output_cap,self.wire_limit,self.reasoning_profile,self.final_contract)
        check(body.get('stream',False) is False and 'stream_options' not in body,'nonstream_wire')
        check(callable(self.policy_check),'native_retry_policy_not_bound');self.policy_check()
        expected=self.binding['final_wire_sha256']
        check(expected is None or expected==hashlib.sha256(raw).hexdigest(),'final_wire_identity')
        timeout=request.extensions.get('timeout',{})
        check(set(timeout)=={'connect','read','write','pool'} and all(type(v) in (int,float) and
            math.isfinite(v) and 0<v<=self.max_seconds for v in timeout.values()),'timeout')
        check(self.business_session_reserved and (self.directory/'execution-start.json').exists(),'native_session_not_reserved')
        with self.lock:
            check(self.sent==0,'second_send');self.recheck()
            exclusive_bytes(self.directory,'execution-wire.raw.json',raw,self.wire_limit)
            # Crash here leaves the SESSION used/busy; no alternate directory or retry.
            self.ledger.physical(self.attempt_key,hashlib.sha256(raw).hexdigest())
            exclusive(self.directory,'physical-send-reservation.json',{'schema':'governance_physical_send_cap100_v1',
                'sequence':1,'receiver_task_id':authority.RECEIVER,'owner_sha256':authority.OWNER_SHA,
                'registration_sha256':self.registration['raw_sha256'],'body_sha256':hashlib.sha256(raw).hexdigest(),
                'reserved_micro_cny':self.financial['per_request_upper_micro_cny'],'actual_charge_micro_cny':None,
                'charge_status':'UNKNOWN_RESERVED_UPPER_NOT_REFUNDED','refund':False,'automatic_retry':False})
            self.sent=1;self.monotonic_deadline=time.monotonic()+self.max_seconds

    def install(self):
        import httpx
        check(not getattr(httpx.Client,'_qf_peak_once_installed',False),'second_guard_install')
        super().install()
        previous=httpx.Client._send_single_request;guard=self
        def send(client,request):
            import httpcore
            transport=client._transport_for_url(request.url);inner=getattr(transport,'_inner',transport)
            pool=getattr(inner,'_pool',None);context=getattr(pool,'_ssl_context',None)
            check(type(inner) is httpx.HTTPTransport and type(pool) is httpcore.ConnectionPool and
                getattr(pool,'_retries',None)==0 and isinstance(context,ssl.SSLContext) and
                context.verify_mode==ssl.CERT_REQUIRED and context.check_hostname,'transport_retry_proxy_or_tls')
            response=previous(client,request)
            class WireStream(ObservedStream,httpx.SyncByteStream):pass
            response.stream=WireStream(response.stream,guard,response.status_code,response.headers)
            return response
        httpx.Client._send_single_request=send;httpx.Client._qf_peak_once_installed=True


class ObservedStream:
    def __init__(self,original,guard,http_status=None,headers=None):
        self.original,self.guard,self.buf=original,guard,bytearray();self.http_status=http_status
        self.headers=safe_headers(headers or {})
    def __iter__(self):
        primary=None;http_complete=False
        try:
            for chunk in self.original:
                check(time.monotonic()<self.guard.monotonic_deadline,'local_response_deadline')
                clock(self.guard.wall());check(self.guard.wall()<authority.stamp(self.guard.registration['deadline_utc']),'task_deadline');check(len(self.buf)+len(chunk)<=RAW_LIMIT,'response_bound')
                self.buf.extend(chunk);yield chunk
            http_complete=True
        except BaseException as exc:
            primary=exc
            raise
        finally:
            # Incomplete/exception originals are private and never refundable.
            raw=bytes(self.buf)
            try:
                exclusive_bytes(self.guard.directory,'provider-response.private',raw,RAW_LIMIT)
                exclusive(self.guard.directory,'provider-response-metadata.json',{'schema':'qf_response_representation_v1',
                    'headers':self.headers,'http_status':self.http_status,'http_complete':http_complete,
                    'raw_sha256':hashlib.sha256(raw).hexdigest(),'raw_bytes':len(raw)})
                exclusive(self.guard.directory,'provider-observation.json',
                    provider_observation(raw,http_complete=http_complete,http_status=self.http_status,headers=self.headers))
            except BaseException as exc:
                self.guard.response_capture_error_type=type(exc).__name__
                if primary is None:raise
    def close(self):return self.original.close()


def provider_observation(raw, *, http_complete=False, http_status=None, headers=None, br_api=None):
    result={'schema':'governance_provider_terminal_v6','complete_provider_stop':False,
        'provider_request_terminal':False,'provider_terminal_kind':'UNKNOWN',
        'protocol_response_complete':False,
        'http_response_complete':http_complete is True,'http_status':http_status,
        'raw_sha256':hashlib.sha256(raw).hexdigest(),'raw_bytes':len(raw),'actual_charge_micro_cny':None,'charge_status':'UNKNOWN'}
    result['headers']=safe_headers(headers or {})
    result['representation_complete']=False
    try:
        body,metadata=decode(raw,result['headers'],br_api=br_api)
        result.update(metadata,representation_complete=True)
    except Exception as exc:
        result['decode_exception_type']=type(exc).__name__
        return result
    raw=body
    # A complete validation/auth/balance/rate rejection is a completed request,
    # while gateway/server/timeouts remain conservative UNKNOWN. All retain cost.
    if http_complete is True and type(http_status) is int and http_status in (400,401,402,403,404,422,429):
        result.update(provider_request_terminal=True,provider_terminal_kind='HTTP_REJECTION',protocol_response_complete=True)
        return result
    try:
        if raw.lstrip().startswith(b'{'):
            check(len(raw)<=2097152,'decoded_json_bound')
            values=[strict(raw)];protocol_complete=http_complete is True
        else:
            normalized=raw.replace(b'\r\n',b'\n')
            frames=normalized.split(b'\n\n')
            lines=[l[5:].strip() for l in normalized.splitlines() if l.startswith(b'data:')]
            check(lines and lines[-1]==b'[DONE]','incomplete_sse')
            # OpenAI stops consuming at the completed [DONE] event; it need
            # not ask the HTTP iterator for EOF. An unterminated frame is not
            # that protocol evidence. JSON still requires actual HTTP EOF.
            check(normalized.endswith(b'\n\n') and frames[-2].strip()==b'data: [DONE]' and
                all(sum(line.startswith(b'data:') for line in frame.splitlines())<=1 for frame in frames),
                'incomplete_done_frame')
            protocol_complete=True
            values=[strict(l) for l in lines[:-1]]
        check(all(type(v) is dict and v.get('model')=='deepseek-flash' and type(v.get('choices')) is list and
            len(v['choices'])<=1 and all(type(c) is dict and c.get('index',0)==0 for c in v['choices']) for v in values),
            'provider_model_choices')
        reasons=[c.get('finish_reason') for v in values for c in v.get('choices',[]) if c.get('finish_reason') is not None]
        finished=(protocol_complete and type(http_status) is int and http_status==200 and
            len(reasons)==1 and reasons[0] in ('stop','length','content_filter','tool_calls','function_call'))
        if finished:
            texts=[c.get('message',c.get('delta',{})).get('content') for v in values for c in v.get('choices',[])]
            check(all(t is None or type(t) is str for t in texts),'provider_content_type')
            content=''.join(t for t in texts if t is not None).encode('utf-8')
            result['final_content_sha256']=hashlib.sha256(content).hexdigest()
            result['final_content_bytes']=len(content)
            result['provider_terminal_kind']=reasons[0].upper()
        result['provider_request_terminal']=finished
        result['protocol_response_complete']=protocol_complete
        result['complete_provider_stop']=finished and reasons==['stop']
    except (ValueError,RuntimeError,TypeError,AttributeError):pass
    return result


def read_provider_observation(directory):
    """Re-derive from the captured original body; SDK flags alone never suffice."""
    value=strict(read_private(directory/'provider-observation.json'))
    raw=read_private(directory/'provider-response.private',2097152)
    metadata=strict(read_private(directory/'provider-response-metadata.json'))
    check(set(metadata)=={'schema','headers','http_status','http_complete','raw_sha256','raw_bytes'} and
        metadata['schema']=='qf_response_representation_v1' and metadata['raw_sha256']==hashlib.sha256(raw).hexdigest()
        and metadata['raw_bytes']==len(raw),'response_metadata_drift')
    expected=provider_observation(raw,http_complete=value.get('http_response_complete'),
        http_status=value.get('http_status'),headers=metadata['headers'])
    check(metadata['http_status']==value.get('http_status') and metadata['http_complete']==value.get('http_response_complete'),
        'response_framing_drift')
    check(value==expected,'provider_observation_or_original_drift')
    return value


def terminal_qualified(value,observation):
    return (isinstance(value,dict) and value.get('completed') is True and value.get('failed') is False and
        value.get('turn_exit_reason') in ('completed','end_turn','stop','text_response(finish_reason=stop)') and
        observation.get('complete_provider_stop') is True and type(value.get('final_response')) is str and
        hashlib.sha256(value['final_response'].encode('utf-8')).hexdigest()==observation.get('final_content_sha256'))
