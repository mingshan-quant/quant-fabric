"""Run the unchanged process on a signed, same-event pre-native repair attempt."""
import argparse
import json
import time
import operating_entry as E
import recovery_binding as B


def main():
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--observe',action='store_true')
    modes.add_argument('--continue-bound-next-phase',action='store_true')
    args=parser.parse_args()
    runner,_=E.bound();R=runner['R'];root=E.ROOT
    guard=E.module(E.HERE/'operating_resource.py',E.GUARD_PIN,'guard_r15_recovery')
    revision_ref=runner['reference'](root,root/guard.REVISION)
    context=guard.validate(root,revision_ref,observe=args.observe)
    guard.actor(root,context['revision'],context['trust'])
    proof=R.decode(R.raw(E.HERE/'pre-native-recovery.json'))
    event=B.verify(proof,require_current=not args.observe)
    control=root/context['revision']['purposes']['governance']['control']
    if args.observe:
        original_native=runner['native']
        def collect_only(root,folder,template,request,authorization,run_id,**kwargs):
            role='governance' if run_id.endswith('-gov') else 'acceptor' if run_id.endswith('-qual') else None
            directory=kwargs.get('control_dir')
            if role is None or directory!=control or not (control/'native-attempts'/role/'launch-intent.json').exists():
                raise runner['RecoveryPending']('NEXT_NATIVE_PHASE_PENDING_EXPLICIT_CONTINUATION',
                    'observe_collects_existing_attempts_only')
            return original_native(root,folder,template,request,authorization,run_id,**kwargs)
        runner['native']=collect_only
    original=root/R.STATE/B.EVENT
    with R.locked(original/'.runner.lock'):
        if (control/'completion.json').exists():
            print(R.raw(control/'completion.json').decode());return
        if control.exists()!=(args.observe or args.continue_bound_next_phase):
            raise ValueError('recovery:existing_attempt_observe_only')
        if args.continue_bound_next_phase and not (control/'native-attempts/governance/launch-intent.json').exists():
            raise ValueError('recovery:next_phase_requires_existing_governance')
        candidate=R.raw(E.HERE/'candidate-config.json')
        if not args.observe and R.raw(root/'09_configs/research_settlement_receiver.json')!=candidate:
            raise ValueError('recovery:production_config_not_qualified_candidate')
        if not args.observe and not args.continue_bound_next_phase:
            B.verify(proof,require_fresh=True)
            runner['protected'](root,control)
            R.freeze(control/'event.json',R.raw(original/'event.json'))
            R.freeze(control/'config.json',candidate)
            R.freeze(control/'received.json',dict(event_id=B.EVENT,config_sha256=R.sha(candidate),
                trigger='ENGINEERING_REPAIR_RESUME_ONCE_NOT_NEW_NATURAL_EVENT',
                original_natural_received=proof['bindings']['received'],
                recovery_proof=runner['reference'](root,E.HERE/'pre-native-recovery.json'),paid_retry=False))
        if R.decode(R.raw(control/'event.json'))!=event or R.raw(control/'config.json')!=candidate:
            raise ValueError('recovery:protected_attempt_changed')
        if args.observe and not any((control/'native-attempts'/role/'launch-intent.json').exists()
                for role in ('governance','acceptor')) and not (control/'registration-intent.json').exists():
            value=dict(status='PRE_NATIVE_RECOVERY_NOT_STARTED_NO_OBSERVE_DISPATCH',
                no_paid_retry=True,requires_explicit_engineering_resume=True)
            R.freeze(control/('observation-'+str(time.time_ns())+'.json'),value)
            print(json.dumps(value));return
        try:
            value=runner['process'](root,control/'event.json',R.decode(candidate))
        except Exception as exc:
            uncollected=any((control/'native-attempts'/role/'launch-intent.json').exists()
                and not (control/'native-attempts'/role/'capture-binding.json').exists()
                for role in ('governance','acceptor'))
            if isinstance(exc,(runner['RecoveryPending'],OSError)) or (control/'registration-intent.json').exists() or uncollected:
                status=exc.status if isinstance(exc,runner['RecoveryPending']) else (
                    'REGISTRATION_OUTCOME_UNKNOWN' if (control/'registration-intent.json').exists()
                    else 'EXISTING_NATIVE_CUSTODY_PENDING' if uncollected else 'CUSTODY_IO_PENDING')
                value=dict(status=status,error=type(exc).__name__+':'+str(exc)[:1200],no_paid_retry=True)
                R.freeze(control/('observation-'+str(time.time_ns())+'.json'),value)
                print(json.dumps(value));return
            value=dict(status='FAILURE_PRESERVED_NO_MODEL_RETRY',at=R.now(),
                error=type(exc).__name__+':'+str(exc)[:1200],outcome='NOT_ESTABLISHED')
        value=dict(value,original_event=proof['bindings']['event'],
            original_failure=proof['bindings']['completion'],
            recovery_proof=runner['reference'](root,E.HERE/'pre-native-recovery.json'),
            engineering_resume_not_new_natural_trigger=True)
        R.freeze(control/'completion.json',value)
        print(json.dumps(value,ensure_ascii=False),flush=True)


if __name__=='__main__':main()

