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
import approval_contract as authority

ROOT=Path('/opt/quant-fabric')
STATE=ROOT/'04_reports/governance-receiving-20261009-r1/offpeak-owner-0745'
OLD_SHA='952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903'
p=Path(__file__).with_name('outbound_budget_20261005.py')
if p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=OLD_SHA:raise RuntimeError('peak_once:old_guard_pin')
spec=importlib.util.spec_from_file_location('_original_send_guard',p)
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
MAX_SECONDS=420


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
    before=plain(path)
    with path.open('rb') as f:
        opened=os.fstat(f.fileno());raw=f.read(maximum+1)
    after=plain(path)
    key=lambda i:(i.st_dev,i.st_ino,i.st_size,i.st_mtime_ns)
    check(key(before)==key(opened)==key(after) and len(raw)==before.st_size and len(raw)<=maximum,'source_changed_or_bound')
    return raw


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
    check(now.tzinfo is not None and authority.START<=now<authority.EXPIRES,'original_authorization_interval')


def wire(raw,expected_user):
    check(type(raw) is bytes and len(raw)<=131072,'wire_bound')
    body=strict(raw)
    allowed={'model','messages','tools','tool_choice','max_tokens','stream','stream_options',
             'reasoning_effort','thinking','temperature','top_p','n','response_format'}
    check(isinstance(body,dict) and set(body)<=allowed and body.get('model')=='deepseek-flash','wire_model_fields')
    check(body.get('tools') in (None,[]) and body.get('tool_choice') in (None,'none'),'tools')
    check(type(body.get('max_tokens')) is int and 1<=body['max_tokens']<=8192,'output_cap')
    messages=body.get('messages')
    check(isinstance(messages,list) and len(messages)==2 and
        [m.get('role') if isinstance(m,dict) else None for m in messages]==['system','user'] and
        all(set(m)=={'role','content'} and type(m['content']) is str for m in messages),'fresh_text_messages')
    check(messages[1]['content']==expected_user,'exact_primary_not_auxiliary')
    check(type(body.get('n',1)) is int and body.get('n',1)==1,'one_output')
    check(body.get('reasoning_effort','high')=='high' and body.get('thinking',{'type':'enabled'})=={'type':'enabled'},'reasoning_profile')
    check(type(body.get('stream',False)) is bool,'stream_type')
    check('stream_options' not in body or body['stream'] is True and body['stream_options']=={'include_usage':True},'stream_options')
    for name,lo,hi in [('temperature',0,2),('top_p',0,1)]:
        if name in body:check(type(body[name]) in (int,float) and math.isfinite(body[name]) and lo<=body[name]<=hi,'sampling')
    check(body.get('response_format',{'type':'text'}) in ({'type':'text'},{'type':'json_object'}),'response_format')
    return body


class BudgetGuard(old.BudgetGuard):
    def __init__(self,directory,request_bytes,binding_raw,inspect_only=False):
        check(Path(directory)==STATE,'same_fixed_state')
        plain(STATE,True)
        self.request_bytes=request_bytes
        self.marker='GOVERNANCE_REQUEST_SHA256:'+hashlib.sha256(request_bytes).hexdigest()
        self.expected_user=request_bytes.decode('utf-8')+'\n'+self.marker
        super().__init__(directory,self.marker,maximum=1,inspect_only=inspect_only)
        self.binding_raw=binding_raw;self.binding=strict(binding_raw)
        self.wall=lambda:datetime.now(timezone.utc);self.monotonic_deadline=None
        self.policy_check=None
        self.business_session_reserved=False
        b=self.binding
        check(b.get('schema')=='main_governance_qualification_20261009_v2' and
            b.get('authorization_scope')=='CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY' and
            b.get('receiver_task_id')==authority.RECEIVER,'qualified_scope_receiver')
        check(b.get('currency')=='CNY' and b.get('provider')=='deepseek' and b.get('model')=='deepseek-flash','account_route')
        check(b.get('main_verdict')=='VERIFIED_APPLICABLE_EXISTING_OWNER_APPROVAL_CNY_ACCOUNT_RUNTIME' and
            b.get('automatic_retry') is False and b.get('auto_recovery')==0 and
            type(b.get('concurrency')) is int and b['concurrency']==1,'native_qualification_required')
        check(b.get('request_sha256')==hashlib.sha256(request_bytes).hexdigest(),'request_pin')
        self.refs=[];sources={}
        for key in ('authorization','cny_account','runtime','resource_binding'):
            ref=b[key];check(set(ref)=={'path','sha256'} and type(ref['sha256']) is str and
                len(ref['sha256'])==64 and all(c in '0123456789abcdef' for c in ref['sha256']),'source_ref')
            path=Path(ref['path']);check(path.is_relative_to(ROOT),'source_root')
            raw=read_private(path);check(hashlib.sha256(raw).hexdigest()==ref['sha256'],'source_pin')
            self.refs.append((path,ref['sha256']));sources[key]=raw
        self.approval=authority.approval(sources['authorization'],strict)
        self.account=authority.balance(sources['cny_account'],strict)
        self.financial=authority.qualification(self.approval,self.account,hashlib.sha256(binding_raw).hexdigest())

    def recheck(self):
        clock(self.wall())
        for path,digest in self.refs:check(hashlib.sha256(read_private(path)).hexdigest()==digest,'qualification_drift')
        check(read_private(self.directory/'qualification-r4.json')==self.binding_raw,'binding_drift')
        check(read_private(self.directory/'HERMES_GOVERNANCE_REQUEST.md',65536)==self.request_bytes,'request_drift')

    def start_execution(self):
        self.recheck()
        check(self.financial['provider_send_permitted'],self.financial['status'])
        self.ensure_business_unused()
        check(not (self.directory/'physical-send-reservation.json').exists() and
            not (self.directory/'outbound.jsonl').exists(),'old_consumption_present')
        # Before SDK/session creation: startup failures/cancellation do not refill.
        exclusive(self.directory,'execution-start.json',{'schema':'governance_execution_start_v4',
            'receiver_task_id':authority.RECEIVER,'approval_sha256':self.approval['source_sha256'],
            'binding_sha256':hashlib.sha256(self.binding_raw).hexdigest(),'request_sha256':hashlib.sha256(self.request_bytes).hexdigest(),
            'maximum_physical_requests':1,'native_sessions':1,'automatic_retry':False,'created_utc':self.wall().isoformat()})
        self.reserve_business_session(False)

    def ensure_business_unused(self):
        # A real inspect constructor is a business session, not a free reusable
        # preflight. Old startup/identity records are conservative UNKNOWN.
        prior=('business-session-reservation.json','inspection-start.json','inspection-start-r4.json','native-start.json',
            'native-inspection-identity.json','inspection-native-identity.json','execution-native-identity.json')
        check(not any((self.directory/name).exists() for name in prior),'business_session_consumed_or_unknown')

    def reserve_business_session(self,inspect_only):
        self.recheck();self.ensure_business_unused()
        exclusive(self.directory,'business-session-reservation.json',{
            'schema':'governance_single_business_session_v4',
            'consumption_identity_sha256':authority.CURRENT_OWNER_SHA256,
            'approval_sha256':self.approval['source_sha256'],
            'receiver_task_id':authority.RECEIVER,'mode':'INSPECT_ONLY' if inspect_only else 'EXECUTE',
            'request_sha256':hashlib.sha256(self.request_bytes).hexdigest(),
            'sdk_session_id':None,'sdk_start_state':'CREATING_OR_UNKNOWN',
            'maximum_sdk_initializations':1,'refund':False,'automatic_retry':False})
        self.business_session_reserved=True

    def reserve(self,request):
        self.recheck()
        check(request.method=='POST' and request.url.scheme=='https' and request.url.host=='api.deepseek.com' and
            request.url.port in (None,443) and request.url.path in ('/chat/completions','/v1/chat/completions') and
            not request.url.query and not request.url.username and not request.url.password,'final_route')
        raw=request.read();check(len(raw)<=131072,'wire_bound')
        if self.inspect_only:
            exclusive_bytes(self.directory,'final-wire.raw.json',raw)
            exclusive(self.directory,'final-wire-identity.json',{'schema':'governance_final_wire_private_v4',
                'body_sha256':hashlib.sha256(raw).hexdigest(),'body_bytes':len(raw),
                'approval_sha256':self.approval['source_sha256'],'binding_sha256':hashlib.sha256(self.binding_raw).hexdigest(),
                'physical_send_count':0,'private_body_exported':False,'financial':self.financial})
            # Inspection can reveal an unsupported actual SDK shape; never sends.
            raise old.BudgetInspectionComplete()
        wire(raw,self.expected_user)
        check(callable(self.policy_check),'native_retry_policy_not_bound')
        self.policy_check()
        expected=self.binding.get('final_wire_sha256')
        check('final_wire_sha256' in self.binding and (expected is None or
            expected==hashlib.sha256(raw).hexdigest()),'final_wire_identity')
        # Null explicitly selects reviewed final-boundary profile validation;
        # it is never evidence that a fixture/old inspection equals this wire.
        timeout=request.extensions.get('timeout',{})
        check(set(timeout)=={'connect','read','write','pool'} and all(type(v) in (int,float) and
            math.isfinite(v) and 0<v<=MAX_SECONDS for v in timeout.values()),'timeout')
        check(self.financial['provider_send_permitted'],self.financial['status'])
        check((self.directory/'execution-start.json').exists(),'native_session_not_reserved')
        check(self.business_session_reserved and (self.directory/'business-session-reservation.json').exists(),
            'business_session_not_bound_to_invocation')
        with self.lock:
            check(self.sent==0,'second_send')
            self.recheck()
            exclusive_bytes(self.directory,'execution-wire.raw.json',raw)
            exclusive(self.directory,'physical-send-reservation.json',{'schema':'governance_physical_send_v4',
                'sequence':1,'receiver_task_id':authority.RECEIVER,'authorization_sha256':self.approval['source_sha256'],
                'binding_sha256':hashlib.sha256(self.binding_raw).hexdigest(),'body_sha256':hashlib.sha256(raw).hexdigest(),
                'reserved_micro_cny':authority.RESERVED_MICRO_CNY,'owner_cap_micro_cny':self.approval['owner_cap_micro_cny'],
                'actual_charge_micro_cny':None,'charge_status':'UNKNOWN_NOT_REFUNDABLE','refund':False,
                'automatic_retry':False,'created_utc':self.wall().isoformat()})
            self.sent=1;self.monotonic_deadline=time.monotonic()+MAX_SECONDS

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
            response.stream=WireStream(response.stream,guard)
            return response
        httpx.Client._send_single_request=send;httpx.Client._qf_peak_once_installed=True


class ObservedStream:
    def __init__(self,original,guard):self.original,self.guard,self.buf=original,guard,bytearray()
    def __iter__(self):
        primary=None
        try:
            for chunk in self.original:
                check(time.monotonic()<self.guard.monotonic_deadline,'local_response_deadline')
                clock(self.guard.wall());check(len(self.buf)+len(chunk)<=2097152,'response_bound')
                self.buf.extend(chunk);yield chunk
        except BaseException as exc:
            primary=exc
            raise
        finally:
            # Incomplete/exception originals are private and never refundable.
            raw=bytes(self.buf)
            try:
                exclusive_bytes(self.guard.directory,'provider-response.private',raw,2097152)
                exclusive(self.guard.directory,'provider-observation.json',provider_observation(raw))
            except BaseException as exc:
                self.guard.response_capture_error_type=type(exc).__name__
                if primary is None:raise
    def close(self):return self.original.close()


def provider_observation(raw):
    result={'schema':'governance_provider_terminal_v4','complete_provider_stop':False,
        'raw_sha256':hashlib.sha256(raw).hexdigest(),'raw_bytes':len(raw),'actual_charge_micro_cny':None,'charge_status':'UNKNOWN'}
    try:
        if raw.lstrip().startswith(b'{'):values=[strict(raw)]
        else:
            lines=[l[5:].strip() for l in raw.splitlines() if l.startswith(b'data:')]
            check(lines and lines[-1]==b'[DONE]','incomplete_sse')
            values=[strict(l) for l in lines[:-1]]
        reasons=[c.get('finish_reason') for v in values for c in v.get('choices',[]) if c.get('finish_reason') is not None]
        result['complete_provider_stop']=reasons==['stop']
    except (ValueError,RuntimeError,TypeError,AttributeError):pass
    return result


def terminal_qualified(value,observation):
    return (isinstance(value,dict) and value.get('completed') is True and value.get('failed') is False and
        value.get('turn_exit_reason') in ('completed','end_turn','stop','text_response(finish_reason=stop)') and
        observation.get('complete_provider_stop') is True)
