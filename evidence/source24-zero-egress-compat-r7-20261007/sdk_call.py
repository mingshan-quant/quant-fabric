"""Original-role SDK bridge; never invoked or Provider-imported at module import.

The role supplies already qualified installation/config/secret loading. This
module does not register permissions, unblock a card, or load credentials.
"""
import contextlib
import importlib
import os
from pathlib import Path
import sys
from controlled_once import TASK, TARGET_SHA, OWNER, RUN, need, sha, strict, encoded, decision_problem, charged_output_problem

RUN_AGENT_SHA='244da863d3c21591a3b5326dc14c2962d4e31131dda52df628502cd9fcbfea33'

def prepare_prompt(body,target,candidate,accepted_wrapper):
    """Bound complete materials, rather than asking a zero-tool model to fetch URLs."""
    from controlled_once import BODY_SHA
    need(len(body)==6279 and sha(body)==BODY_SHA,'original_card_body')
    need(sha(target)==TARGET_SHA,'target_material')
    need(len(candidate)==40229 and sha(candidate)=='fa115249b75138f82eafc6d19864c4c1bb6c60b296535d23a6afcef01f8ab72d','candidate_material')
    need(len(accepted_wrapper)==10410 and sha(accepted_wrapper)=='f65722a48ae71b72d3877adb2e7a15c2262ea57532f2ebbf2f176985af000cb9','accepted_original_wrapper')
    v=dict(native_task_id=TASK,owner_approval=OWNER,target_sha256=TARGET_SHA,
        original_card_body=body.decode(),target_manifest=target.decode(),
        complete_candidate_source=candidate.decode(),complete_accepted_wrapper=accepted_wrapper.decode(),
        instruction='Return one complete JSON object with target_sha256, classification (APPLICABLE_EXISTING_ACCEPTANCE / REQUIRES_NEW_ACCEPTANCE / REJECT), reasons (nonempty array of nonempty strings), missing_real_inputs (array of nonempty strings, may be empty), and resource_applicability (object with nonempty string status and nonempty array reasons). Do not issue grant, signature, research dispatch or002. Original accepted bytes do not accept changed hashes. Unprovided ledger/remaining resources remain UNKNOWN; no new financial permission is inferred. This is the existing registered task, not a new task.')
    raw=encoded(v).encode();need(len(raw)<=120000,'prompt_input_bound');return raw

def load_sdk_guarded(guard,installation):
    """Fresh actual-role process only; the952 hook precedes SDK import."""
    need('run_agent' not in sys.modules,'unwitnessed_existing_sdk_import')
    guard.install()
    sys.path.insert(0,str(Path(installation).resolve()))
    module=importlib.import_module('run_agent')
    need(Path(module.__file__).resolve()==Path(installation).resolve()/'run_agent.py'
        and sha(Path(module.__file__).read_bytes())==RUN_AGENT_SHA,'loaded_run_agent')
    return module.AIAgent

def save(path,raw):
    need(len(raw)<=1048576,'sdk_evidence_bound')
    with Path(path).open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(Path(path).parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def provider_observation(raw):
    need(len(raw)<=1048576,'provider_observation_bound')
    v=strict(raw);need(type(v) is dict and type(v.get('choices')) is list
        and len(v['choices'])==1,'one_provider_choice')
    c=v['choices'][0];need(type(c) is dict,'provider_choice')
    message=c.get('message');need(type(message) is dict,'provider_message')
    usage=v.get('usage');count=usage.get('completion_tokens') if type(usage) is dict else None
    valid=type(count) is int and 0<=count<=8192
    # Presence and malformed types remain distinct. No falsey "or {}" coercion.
    reasoning=None;state='INVALID_DETAILS'
    if type(usage) is dict:
        if 'completion_tokens_details' not in usage:state='ABSENT_DETAILS'
        else:
            details=usage['completion_tokens_details']
            if type(details) is dict:
                if 'reasoning_tokens' not in details:state='ABSENT_REASONING'
                else:
                    reasoning=details['reasoning_tokens'];state='OBSERVED' if type(reasoning) is int else 'INVALID_REASONING_TYPE'
    if 'reasoning_content' not in message:content_state='ABSENT'
    elif message['reasoning_content'] is None:content_state='NULL'
    elif type(message['reasoning_content']) is not str:content_state='INVALID_TYPE'
    else:content_state='EMPTY_STRING' if message['reasoning_content']=='' else 'NONEMPTY'
    if message.get('tool_calls') or message.get('function_call'):content_state='TOOL_OUTPUT'
    decision=None
    if type(message.get('content')) is str:
        try:decision=strict(message['content'])
        except (ValueError,RecursionError):pass
    return dict(finish_reason=c.get('finish_reason'),charged_output_tokens=count,
        reasoning_tokens=reasoning,reasoning_tokens_state=state,
        reasoning_tokens_status='OBSERVED' if state=='OBSERVED' else 'UNKNOWN' if state in ('ABSENT_DETAILS','ABSENT_REASONING') else 'INVALID',
        reasoning_content_state=content_state,completion_total_state='OBSERVED' if valid else 'INVALID',
        complete_charged_output_observed=valid,
        decision=decision,response_body_sha256=sha(raw),response_body_bytes=len(raw),
        actual_cost=None,actual_cost_status='UNKNOWN')

def observe(httpx,directory):
    """Installed AFTER bridged952 guard; every response links to its reservation."""
    original=httpx.Client._send_single_request;observations=[]
    def send(client,request):
        response=original(client,request)
        chunks=[];count=0
        for chunk in response.iter_bytes():
            count+=len(chunk)
            if count>1048576:response.close();raise ValueError('source24_owner_once:response_bound')
            chunks.append(chunk)
        raw=b''.join(chunks);response._content=raw
        save(directory/'provider-response.raw',raw)
        o=provider_observation(raw);o['request_body_sha256']=sha(request.read())
        observations.append(o);save(directory/'provider-observation.json',encoded(o).encode())
        return response
    httpx.Client._send_single_request=send
    return observations

def final_event(result,observations,guard,session):
    need(type(result) is dict,'sdk_result_object')
    o=observations[0] if len(observations)==1 else {}
    r=guard.reservation or {}
    decision=o.get('decision')
    problem=decision_problem(decision)
    output_problem=charged_output_problem(o,r.get('request_output_contract'))
    event=dict(type='result',session_id=session,task_id=TASK,source_id=TARGET_SHA,
        owner_approval=OWNER,claim=r.get('claim'),
        role_receipt_sha256=r.get('binding',{}).get('role_receipt_sha256'),
        request_body_sha256=r.get('request_body_sha256'),
        completed=result.get('completed'),failed=result.get('failed'),
        turn_exit_reason=result.get('turn_exit_reason'),finish_reason=o.get('finish_reason'),
        charged_output_tokens=o.get('charged_output_tokens'),reasoning_tokens=o.get('reasoning_tokens'),
        reasoning_tokens_state=o.get('reasoning_tokens_state'),reasoning_tokens_status=o.get('reasoning_tokens_status'),
        reasoning_content_state=o.get('reasoning_content_state'),completion_total_state=o.get('completion_total_state'),
        complete_charged_output_observed=o.get('complete_charged_output_observed'),
        charged_output_complete=output_problem is None,charged_output_error=output_problem,
        decision=decision,decision_complete=problem is None,decision_error=problem,
        actual_cost=None,actual_cost_status='UNKNOWN',acceptance=False)
    ok=(event['completed'] is True and event['failed'] is False and event['finish_reason']=='stop'
        and event['turn_exit_reason'] in ('text_response(finish_reason=stop)','completed','end_turn','stop')
        and output_problem is None and r.get('claim')==RUN
        and o.get('request_body_sha256')==r.get('request_body_sha256')
        and problem is None)
    return event,0 if ok else 2

class BoundedLog:
    def __init__(self,f):self.f=f;self.count=0
    def write(self,s):
        self.count+=len(s.encode());need(self.count<=262144,'sdk_log_bound');return self.f.write(s)
    def flush(self):self.f.flush()

def run_sdk(AIAgent,guard,httpx,prompt,directory,root,installation,once,*,progress=None):
    """Only the authenticated original role calls this after zero-egress review.

Source matches actual loaded run_agent; installation path independently bound by
role receipt. No grant or acceptance is inferred from this invocation. Original
native_capture executes this role child once, with timeout=min(150,remaining).
"""
    need(guard.inspect_only is True and callable(progress),'inspection_progress_only')
    module=sys.modules.get(AIAgent.__module__)
    need(module is not None and Path(module.__file__).resolve()==Path(installation).resolve()/'run_agent.py'
        and sha(Path(module.__file__).read_bytes())==RUN_AGENT_SHA,'loaded_run_agent')
    remaining=(__import__('controlled_once').EXPIRES-once.clock()).total_seconds()
    need(remaining>0,'expired')
    need(guard._installed,'guard_before_sdk_import')
    observations=observe(httpx,directory)
    with ((directory/'sdk-output.log').open('x') as out,
          (directory/'sdk-errors.log').open('x') as err,
          contextlib.redirect_stdout(BoundedLog(out)),contextlib.redirect_stderr(BoundedLog(err))):
        progress('SDK_CONSTRUCTOR_ENTER')
        agent=AIAgent(model='deepseek-flash',provider='deepseek',requested_provider='deepseek',
            api_key=os.environ.get('DEEPSEEK_API_KEY'),base_url='https://api.deepseek.com',
            enabled_toolsets=[],max_iterations=1,max_tokens=8192,run_budget_seconds=min(150,remaining),
            reasoning_config={'enabled':False,'effort':'none'},
            request_overrides={'stream':False,'extra_body':{'thinking':{'type':'disabled'}}},
            platform='cli',cwd=str(root),load_soul_identity=True,skip_background_review=True,quiet_mode=True)
        try:
            progress('SDK_CONSTRUCTOR_RETURN')
            need(not agent.tools,'tool_free_agent')
            save(directory/'native-start.json',encoded(dict(task_id=TASK,target_sha256=TARGET_SHA,
                owner_approval=OWNER,binding=once.binding,session_id=agent.session_id,
                expires_at=__import__('controlled_once').EXPIRES.isoformat(),grant_effective=False)).encode())
            progress('SDK_CONVERSATION_ENTER')
            try:result=agent.run_conversation(prompt.decode()+'\n'+guard.marker,task_id=TASK)
            except guard.inspection_exception:
                progress('SDK_INSPECTION_STOP_OBSERVED')
                save(directory/'inspection-result.json',encoded(dict(status='INSPECTED_NO_PROVIDER_SEND',
                    native_task_id=TASK,owner_approval=OWNER,claim=False,provider_send=False)).encode())
                return None,0
            except Exception as exc:result=dict(completed=False,failed=True,turn_exit_reason='exception',error_type=type(exc).__name__)
            progress('SDK_CONVERSATION_RETURN')
            save(directory/'native-result.json',encoded(dict(result=result,session_id=agent.session_id,
                outbound_local_reservations=guard.sent,native_reservation=guard.reservation,
                grant_effective=False,actual_cost=None,actual_cost_status='UNKNOWN')).encode())
            event,code=final_event(result,observations,guard,agent.session_id)
        finally:
            try:progress('SDK_CLOSE_ENTER')
            finally:agent.close()
            progress('SDK_CLOSE_RETURN')
    # Original native capture parses this single factual event; independent stop
    # and SDK termination remain separate. Original governance consumer is later.
    print(encoded(event));return code
