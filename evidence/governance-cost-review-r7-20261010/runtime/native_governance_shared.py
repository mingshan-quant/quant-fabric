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

PINS = {'task_authority.py': 'b7e5b489ae7623b5f57586f484cc45b3bc8c202a0b61180152bc0d831835f82a', 'task_ledger.py': '1a0869e624849df22f99033c97b13c727a5decf39bb7f5b70ce8f1c413c9fdf5', 'decoded_protocol.py': 'f19f083ba8ab394b0e46c71dbfd9f4164e91c6d1d2ce94bf81c313560cc1e4b8', 'shared_peak_send.py': '2c512a7286784660a9609f6a4533ba2b9e15c3bb2c91a2d1375a5820f0e8523d', 'outbound_budget_20261005.py': '952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903', 'repair_contract.py': 'b38bfdc53799a634f2299eebf3bd6ff126dba95cabdc2d9cb160c7a34495591f', 'sdk_once_policy.py': 'c8af2f12d892d3b79b25c0aba248fb32130a864584b76b25d216be822004e3e5', 'cost_review_scope.py': 'f0bcee5b0af84f6d326f88ad8c52c8d2ef101ae50b6cad13efa9a8cc80cd56d4', 'ledger_recovery.py': 'cd71b459fc44aa81f8e1be8e71eae419bb2e956b05c304f4831b1ff86f0d835f', 'consumer_capture.py': '5d546102b99423a14ae516ffdb761f803ae4b453ec00a1e98fb18c01b638c004'}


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
    agent=None;primary=None;private_outputs=[]
    constructor_started=False;local_closed=False;observation={}
    result={'status':'UNKNOWN','provider_requests_reserved':0,'grant_effective':False,'acceptance_signed':False}
    prefix='execution'
    try:
        out=PrivateText(guard.directory/(prefix+'-stdout.private'));private_outputs.append(out)
        err=PrivateText(guard.directory/(prefix+'-stderr.private'));private_outputs.append(err)
        with redirect_stdout(out),redirect_stderr(err):
            g.check(not inspect_only,'inspection_forbidden')
            if not guard.business_session_reserved:guard.reserve_business_session(False)
            g.exclusive(guard.directory,'sdk-start-r4.json',{'schema':'governance_single_sdk_start_v4',
                'receiver_task_id':g.authority.RECEIVER,'approval_sha256':guard.approval['source_sha256'],
                'mode':'EXECUTE','automatic_retry':False})
            # Startup sources/guard setup belong to the same captured boundary.
            guard.install()
            from sdk_once_policy import sources,apply,validate,RequestTimeoutBinding,apply_nonstream,validate_nonstream
            installation=(g.ROOT/'06_services/hermes/hermes-agent').resolve()
            sources(installation)
            home=g.ROOT/'09_configs/hermes'
            os.environ['HERMES_HOME']=str(home);os.environ['HERMES_SESSION_SOURCE']='tool'
            sys.path.insert(0,str(installation))
            from dotenv import load_dotenv
            load_dotenv(home/'.env',override=False)
            from hermes_cli.config import load_config_readonly
            # Supported per-process controls must precede SDK construction.
            # A provider/model setting takes priority and must independently
            # satisfy420; never rewrite shared config or raise the final guard.
            timeout_binding=RequestTimeoutBinding(load_config_readonly,ceiling=guard.max_seconds)
            from run_agent import AIAgent
            config=load_config_readonly();model=config['model']
            if isinstance(model,dict):model=model.get('default') or model.get('model')
            g.check(model=='deepseek-flash','installed_model')
            constructor_started=True
            agent=AIAgent(model=model,provider='deepseek',requested_provider='deepseek',
                api_key=os.environ.get('DEEPSEEK_API_KEY'),base_url='https://api.deepseek.com',
                enabled_toolsets=[],max_iterations=1,max_tokens=guard.output_cap,run_budget_seconds=guard.max_seconds,
                platform='cli',cwd=str(g.ROOT),reasoning_config=({'enabled':False,'effort':'none'} if guard.reasoning_profile=='THINKING_DISABLED_V1' else {'effort':'low'} if guard.reasoning_profile=='THINKING_LOW_V1' else {'effort':'high'}),
                load_soul_identity=True,skip_background_review=True,quiet_mode=True)
            apply(agent)
            apply_nonstream(agent)
            timeout_binding.narrow_client(agent)
            def current_policy():
                validate(agent)
                validate_nonstream(agent)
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
                'attempt_key':guard.attempt_key,'request_mode':'NONSTREAM','reasoning_profile':guard.reasoning_profile,
                'supported_hermes_version':'0.21.5',
                'supported_hermes_commit':'f97608f178d1ffeca59860195ab7da295f7c8e5f'})
            value=agent.run_conversation(guard.expected_user,task_id=g.authority.RECEIVER)
            raw=(json.dumps(value,ensure_ascii=False,allow_nan=False)+'\n').encode()
            g.exclusive_bytes(guard.directory,prefix+'-native-result.private.json',raw,2097152)
            observation={}
            if not inspect_only:
                observation=g.read_provider_observation(guard.directory)
            result.update(status='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE' if not inspect_only and
                g.terminal_qualified(value,observation) else 'HELD_INCOMPLETE_OR_UNOBSERVED_PROVIDER_RESULT',
                native_result_sha256=hashlib.sha256(raw).hexdigest(),native_result_bytes=len(raw))
    except BaseException as exc:
        primary=exc;result.update(status='HELD_NATIVE_EXCEPTION_NO_RETRY',exception_type=type(exc).__name__)
    finally:
        try:
            if agent is not None:
                # Keep close/logging content within the same private sinks.
                with redirect_stdout(private_outputs[0]),redirect_stderr(private_outputs[1]):agent.close()
                local_closed=True
            elif not constructor_started:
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
            durable=sum(row['kind']=='PHYSICAL' and row['stage']==guard.attempt_key for row in guard.ledger.rows())
        except BaseException:durable=None
        result.update(provider_requests_reserved=durable,local_guard_send_slots_used=guard.sent,actual_charge_micro_cny=None,
            charge_status='UNKNOWN_NOT_REFUNDABLE' if durable is None or durable else 'NO_PHYSICAL_RESERVATION_BY_THIS_INVOCATION',
            automatic_retry=False,grant_effective=False,acceptance_signed=False,
            response_capture_error_type=getattr(guard,'response_capture_error_type',None))
        # Read original Provider capture even when the SDK raises after a
        # terminal HTTP rejection/length. No observation means flight UNKNOWN.
        try:
            if (guard.directory/'provider-observation.json').exists():
                observation=g.read_provider_observation(guard.directory)
        except BaseException as exc:
            observation={};result['provider_observation_exception_type']=type(exc).__name__
        if result['status']=='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE' and not g.terminal_qualified(value,observation):
            result['status']='HELD_FINAL_PROVIDER_OBSERVATION_NOT_SUCCESS'
        result.update(local_sdk_closed=local_closed,sdk_constructor_started=constructor_started,
            provider_request_terminal=observation.get('provider_request_terminal') is True,
            provider_terminal_kind=observation.get('provider_terminal_kind','UNKNOWN'))
        try:
            guard.ledger.terminal(guard.attempt_key,
                'COMPLETE' if result['status']=='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE' else
                'HELD' if durable==0 or observation.get('provider_request_terminal') is True else 'UNKNOWN',
                local_sdk_closed=local_closed,
                provider_terminal_observed=observation.get('provider_request_terminal') is True)
            result['runtime_budget_state']=guard.ledger.status()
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
    for flag in ('register-budget','preflight','execute','status','refresh-balance','preflight-repair','repair-once','preflight-stage','execute-stage'):
        modes.add_argument('--'+flag,action='store_true')
    parser.add_argument('--directory',type=Path,required=True)
    parser.add_argument('--stage-record-file');parser.add_argument('--stage-record-sha256')
    args=parser.parse_args(argv)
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
    next_stage=args.preflight_stage or args.execute_stage
    a.need(next_stage or args.stage_record_file is None and args.stage_record_sha256 is None,'stage_args')
    if args.register_budget:
        result=ledger.initialize()
    elif args.status:
        result=ledger.status()
    elif args.refresh_balance:
        available,sha=a.fresh_balance(args.directory,r)
        ledger.refresh_balance(available,sha);result=ledger.status()
    else:
        import shared_peak_send as g
        repair=args.preflight_repair or args.repair_once
        ref=None
        if next_stage:
            ref={'file':args.stage_record_file,'sha256':args.stage_record_sha256}
            from ledger_recovery import continuation
            proof=continuation(args.directory,r,ledger.rows(),ref)
            binding=g.read_private(args.directory/(proof['stage']+'.qualification.json'))
            if a.is_review(proof['stage']):
                from cost_review_scope import prepared_request
                request=prepared_request(args.directory,proof['stage'])
            else:
                request=g.read_private(args.directory/(proof['stage']+'.request.md'),65536)
        else:
            binding=g.read_private(args.directory/('qualification-cap100-repair-02.json' if repair else 'qualification-cap100.json'))
            request=g.read_private(args.directory/('HERMES_GOVERNANCE_REPAIR_REQUEST.md' if repair else 'HERMES_GOVERNANCE_REQUEST.md'),65536)
        guard=g.BudgetGuard(args.directory,request,binding,repair=repair,continuation_ref=ref)
        status=guard.recheck();guard.ensure_business_unused()
        a.need(guard.financial['per_request_upper_micro_cny']<=status['remaining_micro_cny'],'insufficient_remaining')
        if args.preflight or args.preflight_repair or args.preflight_stage:
            if next_stage:ledger.reserve_next_stage(ref,preflight_only=True)
            result={'status':'SOURCE_AND_FINANCIAL_PREFLIGHT_ONLY_NOT_NATIVE_ACCEPTANCE',
                'attempt_key':guard.attempt_key,'request_mode':'NONSTREAM','reasoning_profile':guard.reasoning_profile,
                'sdk_initialized':False,'actual_outbound_requests':0,'grant_effective':False,'budget':status}
        else:
            native_call_started=False
            try:
                guard.start_execution()
                native_call_started=True
                result=run_native(g,guard)
            except BaseException as exc:
                result={'status':'UNKNOWN_NATIVE_TERMINAL_SAVE_OR_STARTUP_FAILURE',
                    'exception_type':type(exc).__name__,'provider_requests_reserved':guard.sent,
                    'actual_charge_micro_cny':None,'automatic_retry':False,'grant_effective':False,
                    'acceptance_signed':False,'complete_task_id':a.COMPLETE_TASK}
                if not native_call_started:
                    try:
                        rows=ledger.rows()
                        a.need(not any(row['kind']=='PHYSICAL' and row['stage']==guard.attempt_key for row in rows),'startup_physical_unknown')
                        if guard.attempt_key in ledger.status()['busy_stages']:
                            ledger.terminal(guard.attempt_key,'HELD',local_sdk_closed=True)
                        result['startup_before_sdk_closed_no_send']=True
                        result['status']='HELD_STARTUP_BEFORE_SDK_NO_SEND'
                    except BaseException as cleanup:
                        result['startup_terminal_exception_type']=type(cleanup).__name__
                # Preserve startup evidence even if attempt directory creation failed.
                output_dir=guard.directory if guard.directory.exists() else args.directory
                g.exclusive(output_dir,(guard.attempt_key+'-unknown-cap100.json') if next_stage else
                    'repair-unknown-cap100.json' if repair else 'native-unknown-cap100.json',result)
    print(json.dumps(result,allow_nan=False))
    if args.execute or args.repair_once or args.execute_stage:return 0 if result['status']=='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE' else 2
    return 0


if __name__=='__main__':
    try:code=main()
    except BaseException as exc:
        # No exception message/SDK stack/config/env or governance body in public output.
        print(json.dumps({'status':'HELD_ENTRY_FAILURE','exception_type':type(exc).__name__,
            'provider_send_authorized_by_output':False,'automatic_retry':False}))
        code=2
    raise SystemExit(code)
