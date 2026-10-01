"""Preserve both exact pre-native failures; never debit a paid retry."""
import json
from pathlib import Path
import subprocess
import operating_entry as E

EVENT='3c2b5fd2e9c3e8feb733e1754f588b2fca579581fc3cab232b78ee6bb01c9ef1'
FAILURE='ValueError:choices_contract:original_F_pin'


def reference(path):
    runner,_=E.retained()
    return runner['reference'](E.ROOT,path)


def quiet():
    units=subprocess.run(['systemctl','list-units','qf-native-*','qf-settlement-*',
        '--state=active,activating,deactivating','--no-legend','--plain','--no-pager'],
        check=True,capture_output=True,text=True,timeout=5).stdout
    jobs=subprocess.run(['systemctl','list-jobs','--no-legend','--plain','--no-pager'],
        check=True,capture_output=True,text=True,timeout=5).stdout
    if units.strip() or any('qf-native-' in r or 'qf-settlement-' in r for r in jobs.splitlines()):
        raise ValueError('recovery:active_or_queued_receiver')


def verify(proof, *, require_fresh=False, require_current=True):
    runner,_=E.retained();R=runner['R'];root=E.ROOT
    original=root/R.STATE/EVENT
    prior=original/'repairs/intake-r15'
    expected={'event':original/'event.json','received':original/'received.json',
        'completion':original/'completion.json','prior_completion':prior/'completion.json',
        'prior_received':prior/'received.json','prior_config':prior/'config.json',
        'prior_intake':E.BASE/'typed-intake-recovery-r15'/EVENT/'intake/intake.json',
        'prior_proof':E.BASE/'intake-identity-r15/pre-native-recovery.json',
        'preflight':E.HERE/'pipeline-preflight-r2.json'}
    if (proof.get('schema_version')!='pre_native_choices_recovery_v1'
            or proof.get('event_id')!=EVENT or proof.get('paid_retry') is not False
            or proof.get('economic_allocation') is not False
            or proof.get('old_records_preserved') is not True
            or set(proof.get('bindings',{}))!=set(expected)):
        raise ValueError('recovery:scope')
    for key,path in expected.items():
        if reference(path)!=proof['bindings'][key]:raise ValueError('recovery:changed_reference:'+key)
        R.checked(root,proof['bindings'][key])
    old=E.module(E.BASE/'intake-identity-r15/recovery_binding.py',
        '23ebe91502ccbec2e4fbeffa5388628f61e8fda62b31107247278bdc2f398f0a','prior_pre_native_binding')
    # The frozen verifier's import must retain its original physical context.
    old.E=E.module(E.BASE/'intake-identity-r15/operating_entry.py',
        'd88cd57147f6630935955c593568500e8481833ddebeda6f894d603f1fdfff02','prior_r15_entry_context')
    event=old.verify(R.decode(R.raw(expected['prior_proof'])),require_current=require_current)
    failure=R.decode(R.raw(prior/'completion.json'))
    received=R.decode(R.raw(prior/'received.json'))
    preflight=R.decode(R.raw(expected['preflight']))
    if (failure.get('status')!='FAILURE_PRESERVED_NO_MODEL_RETRY'
            or failure.get('error')!=FAILURE or received.get('event_id')!=EVENT
            or received.get('trigger')!='ENGINEERING_REPAIR_RESUME_ONCE_NOT_NEW_NATURAL_EVENT'
            or preflight.get('paid_calls')!=0 or preflight.get('new_allocation_granted') is not False
            or preflight.get('full_prepaid_pipeline_verified') is not True
            or preflight.get('choices_contract')!=reference(E.HERE/'choices_contract22.py')):
        raise ValueError('recovery:not_exact_pre_native_choices_failure')
    if any((prior/'native-attempts'/r/'launch-intent.json').exists() for r in ('governance','acceptor')):
        raise ValueError('recovery:prior_paid_intent_exists')
    if (prior/'registration-intent.json').exists():raise ValueError('recovery:prior_registration_exists')
    if require_fresh:
        if (original/'repairs/choices-r16').exists():raise ValueError('recovery:attempt_already_started')
        quiet()
    return event
