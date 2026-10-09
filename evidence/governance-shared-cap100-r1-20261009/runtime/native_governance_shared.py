"""One source-bound governance session against a shared complete-task cap.

No inspect/business session mode. No automatic retry, refund or resource issuance.
Registration and native qualification records are supplied by Main, not generated.
"""
import argparse
from contextlib import redirect_stdout,redirect_stderr
import hashlib
import json
import os
from pathlib import Path
import sys

PINS = {'shared_peak_send.py': '6feb7c7c939f727c226aab8e36a7ed9dfc145fe4dc3d23df2aa761864f1a38ba', 'task_authority.py': '0f2b9d66dd33e9f8d334cb4842f23129e1454288919f20e10aac3340e55874bb', 'task_ledger.py': '386e35145203809be195fa03c2ebe7480f68b1a0a976bdb09caf39a28f70a865', 'sdk_once_policy.py': '87ae43e7a57fba9c48ea5117324dc1644974ca3545a39ca9b3f488284c459213', 'outbound_budget_20261005.py': '952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903'}


class PrivateText:
    """Bounded private import/SDK stdout/stderr, no public content/exception dump."""
    def __init__(self,path):
        self.count=0
        self.file=os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')
    def write(self,text):
        raw=str(text).encode('utf-8',errors='replace')
        if self.count+len(raw)>1048576:raise RuntimeError('native_once:private_output_bound')
        self.file.write(raw);self.file.flush();os.fsync(self.file.fileno());self.count+=len(raw)
        return len(text)
    def flush(self):self.file.flush()
    def close(self):self.file.close()


def run_native(g,guard,inspect_only=False):
    # ONE actual SDK/business session across inspect and execute, no ID-only
    # faux resume and no second constructor after an inspection or failure.
    if not guard.business_session_reserved:guard.reserve_business_session(inspect_only)
    g.exclusive(guard.directory,'sdk-start-r4.json',{'schema':'governance_single_sdk_start_v4',
        'receiver_task_id':g.authority.RECEIVER,'approval_sha256':guard.approval['source_sha256'],
        'mode':'INSPECT_ONLY' if inspect_only else 'EXECUTE','automatic_retry':False})
    # Guard installed before dotenv/SDK imports; never reach an unguarded startup.
    guard.install()
    from sdk_once_policy import sources,apply,validate,RequestTimeoutBinding
    installation=(g.ROOT/'06_services/hermes/hermes-agent').resolve()
    sources(installation)
    home=g.ROOT/'09_configs/hermes'
    agent=None;primary=None;private_outputs=[]
    local_closed=False;observation={}
    result={'status':'UNKNOWN','provider_requests_reserved':0,'grant_effective':False,'acceptance_signed':False}
    prefix='inspection' if inspect_only else 'execution'
    try:
        out=PrivateText(guard.directory/(prefix+'-stdout.private'));private_outputs.append(out)
        err=PrivateText(guard.directory/(prefix+'-stderr.private'));private_outputs.append(err)
        with redirect_stdout(out),redirect_stderr(err):
            os.environ['HERMES_HOME']=str(home);os.environ['HERMES_SESSION_SOURCE']='tool'
            sys.path.insert(0,str(installation))
            from dotenv import load_dotenv
            load_dotenv(home/'.env',override=False)
            from hermes_cli.config import load_config_readonly
            # Supported per-process controls must precede SDK construction.
            # A provider/model setting takes priority and must independently
            # satisfy420; never rewrite shared config or raise the final guard.
            timeout_binding=RequestTimeoutBinding(load_config_readonly)
            from run_agent import AIAgent
            config=load_config_readonly();model=config['model']
            if isinstance(model,dict):model=model.get('default') or model.get('model')
            g.check(model=='deepseek-flash','installed_model')
            agent=AIAgent(model=model,provider='deepseek',requested_provider='deepseek',
                api_key=os.environ.get('DEEPSEEK_API_KEY'),base_url='https://api.deepseek.com',
                enabled_toolsets=[],max_iterations=1,max_tokens=8192,run_budget_seconds=g.MAX_SECONDS,
                platform='cli',cwd=str(g.ROOT),reasoning_config={'effort':'high'},
                load_soul_identity=True,skip_background_review=True,quiet_mode=True)
            apply(agent)
            timeout_binding.narrow_client(agent)
            def current_policy():
                validate(agent)
                timeout_binding.validate(agent)
            guard.policy_check=current_policy
            current_policy()
            validate(agent)
            g.exclusive(guard.directory,prefix+'-native-identity.json',{
                'schema':'governance_native_identity_v4','installation':str(installation),
                'session_id':agent.session_id,'receiver_task_id':g.authority.RECEIVER,
                'request_sha256':hashlib.sha256(guard.request_bytes).hexdigest(),
                'hermes_total_attempts':1,'sdk_retries':0,'auto_recovery':0,
                'fallbacks':0,'tools':0,'economic_dispatch':False,
                'timeout_binding':timeout_binding.validate(agent),
                'supported_hermes_version':'0.21.5',
                'supported_hermes_commit':'f97608f178d1ffeca59860195ab7da295f7c8e5f'})
            value=agent.run_conversation(guard.expected_user,task_id=g.authority.RECEIVER)
            raw=(json.dumps(value,ensure_ascii=False,allow_nan=False)+'\n').encode()
            g.exclusive_bytes(guard.directory,prefix+'-native-result.private.json',raw,2097152)
            observation={}
            if not inspect_only:
                observation=g.strict(g.read_private(guard.directory/'provider-observation.json'))
            result.update(status='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE' if not inspect_only and
                g.terminal_qualified(value,observation) else 'HELD_INCOMPLETE_OR_UNOBSERVED_PROVIDER_RESULT',
                native_result_sha256=hashlib.sha256(raw).hexdigest(),native_result_bytes=len(raw))
    except g.old.BudgetInspectionComplete:
        result['status']='INSPECTED_FULL_FINAL_WIRE_NO_PROVIDER_SEND'
    except BaseException as exc:
        primary=exc;result.update(status='HELD_NATIVE_EXCEPTION_NO_RETRY',exception_type=type(exc).__name__)
    finally:
        try:
            if agent is not None:
                # Keep close/logging content within the same private sinks.
                with redirect_stdout(private_outputs[0]),redirect_stderr(private_outputs[1]):agent.close()
            local_closed=True
        except BaseException as exc:
            result['close_exception_type']=type(exc).__name__
            if primary is None:primary=exc
        for f in private_outputs:
            try:f.close()
            except BaseException as exc:
                result['output_close_exception_type']=type(exc).__name__
                if primary is None:primary=exc
        if primary is not None and result['status']=='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE':
            result['status']='HELD_NATIVE_CLEANUP_UNKNOWN'
        try:
            durable=sum(row['kind']=='PHYSICAL' for row in guard.ledger.rows())
        except BaseException:durable=None
        result.update(provider_requests_reserved=durable,local_guard_send_slots_used=guard.sent,actual_charge_micro_cny=None,
            charge_status='UNKNOWN_NOT_REFUNDABLE' if durable is None or durable else 'NO_PHYSICAL_RESERVATION_BY_THIS_INVOCATION',
            automatic_retry=False,grant_effective=False,acceptance_signed=False,
            response_capture_error_type=getattr(guard,'response_capture_error_type',None))
        # Only an independently observed completed Provider response clears
        # concurrency. A local timeout/SDK close does not cancel Provider billing.
        try:
            guard.ledger.terminal('governance',
                'COMPLETE' if result['status']=='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE' else
                'HELD' if not guard.sent or observation.get('complete_provider_stop') is True else 'UNKNOWN',
                local_sdk_closed=local_closed,
                provider_terminal_observed=observation.get('complete_provider_stop') is True)
        except BaseException as exc:
            result['ledger_terminal_exception_type']=type(exc).__name__
            result['concurrency_state']='HELD_OR_UNKNOWN_NO_RELEASE_NO_RETRY'
            if result['status']=='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE':
                result['status']='HELD_SHARED_LEDGER_TERMINAL_UNKNOWN'
        g.exclusive(guard.directory,prefix+'-terminal-cap100.json',result)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group(required=True)
    for flag in ('register-budget','preflight','execute','status','refresh-balance'):
        modes.add_argument('--'+flag,action='store_true')
    parser.add_argument('--directory',type=Path,required=True);args=parser.parse_args(argv)
    runtime=Path(__file__).resolve().parent
    for name,digest in PINS.items():
        path=runtime/name
        if path.is_symlink() or path.resolve()!=path or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise RuntimeError('native_once:adjacent_pin')
    sys.path.insert(0,str(runtime))
    import task_authority as a
    from task_ledger import Ledger
    a.need(args.directory==a.STATE,'same_fixed_state')
    exists=(args.directory/'task-budget-journal-v1.jsonl').exists()
    r=a.registration(args.directory,require_fresh=not exists);ledger=Ledger(args.directory,r)
    if args.register_budget:
        result=ledger.initialize()
    elif args.status:
        result=ledger.status()
    elif args.refresh_balance:
        available,sha=a.fresh_balance(args.directory,r)
        ledger.refresh_balance(available,sha);result=ledger.status()
    else:
        import shared_peak_send as g
        binding=g.read_private(args.directory/'qualification-cap100.json')
        request=g.read_private(args.directory/'HERMES_GOVERNANCE_REQUEST.md',65536)
        guard=g.BudgetGuard(args.directory,request,binding)
        status=guard.recheck();guard.ensure_business_unused()
        a.need(a.PER_SEND<=status['remaining_micro_cny'],'insufficient_remaining')
        if args.preflight:
            result={'status':'SOURCE_AND_FINANCIAL_PREFLIGHT_ONLY_NOT_NATIVE_ACCEPTANCE',
                'sdk_initialized':False,'actual_outbound_requests':0,'grant_effective':False,'budget':status}
        else:
            try:
                guard.start_execution()
                result=run_native(g,guard)
            except BaseException as exc:
                result={'status':'UNKNOWN_NATIVE_TERMINAL_SAVE_OR_STARTUP_FAILURE',
                    'exception_type':type(exc).__name__,'provider_requests_reserved':guard.sent,
                    'actual_charge_micro_cny':None,'automatic_retry':False,'grant_effective':False,
                    'acceptance_signed':False,'complete_task_id':a.COMPLETE_TASK}
                g.exclusive(args.directory,'native-unknown-cap100.json',result)
    print(json.dumps(result,allow_nan=False))
    if args.execute:return 0 if result['status']=='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE' else 2
    return 0


if __name__=='__main__':
    try:code=main()
    except BaseException as exc:
        # No exception message/SDK stack/config/env or governance body in public output.
        print(json.dumps({'status':'HELD_ENTRY_FAILURE','exception_type':type(exc).__name__,
            'provider_send_authorized_by_output':False,'automatic_retry':False}))
        code=2
    raise SystemExit(code)
