"""One pre-native engineering recovery, never a paid retry or new event."""
import json
from pathlib import Path
import subprocess
import operating_entry as E

EVENT='3c2b5fd2e9c3e8feb733e1754f588b2fca579581fc3cab232b78ee6bb01c9ef1'
FAILURE='InterfaceDrift:consumer_migration:current_policy_identity'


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
    if (proof.get('schema_version')!='pre_native_same_event_recovery_v1'
            or proof.get('event_id')!=EVENT or proof.get('paid_retry') is not False
            or proof.get('economic_allocation') is not False
            or proof.get('old_records_preserved') is not True):
        raise ValueError('recovery:scope')
    expected={'event':original/'event.json','received':original/'received.json',
        'completion':original/'completion.json','config':original/'config.json',
        'launch_intent':original/'launch-intent.json',
        'preflight':E.HERE/'live-preflight-r2.json'}
    partial=E.BASE/'events'/EVENT/'intake'
    expected.update({n:partial/(n+'.json') for n in
        ('proposal_interface','material_contract','consumer_version')})
    if set(proof['bindings'])!=set(expected):raise ValueError('recovery:reference_fields')
    for key,path in expected.items():
        if reference(path)!=proof['bindings'][key]:raise ValueError('recovery:changed_original:'+key)
        R.checked(root,proof['bindings'][key])
    event=R.decode(R.raw(original/'event.json'))
    failure=R.decode(R.raw(original/'completion.json'))
    received=R.decode(R.raw(original/'received.json'))
    launch=R.decode(R.raw(original/'launch-intent.json'))
    preflight=R.decode(R.raw(E.HERE/'live-preflight-r2.json'))
    if (event['event_id']!=EVENT or received.get('trigger')!='NATURAL_OBSERVER'
            or received['event_id']!=EVENT or launch['event_id']!=EVENT
            or failure.get('status')!='FAILURE_PRESERVED_NO_MODEL_RETRY'
            or failure.get('error')!=FAILURE
            or preflight.get('paid_calls')!=0 or preflight.get('new_allocation_granted') is not False
            or preflight.get('live_new_identity_static_verification') is not True):
        raise ValueError('recovery:not_exact_pre_native_failure')
    if any((original/'native-attempts'/r/'launch-intent.json').exists() for r in ('governance','acceptor')):
        raise ValueError('recovery:original_native_already_debited')
    if (original/'registration-intent.json').exists() or (partial/'intake.json').exists():
        raise ValueError('recovery:unexpected_original_side_effect')
    if require_current and R.event(root)!=event:raise ValueError('recovery:settlement_changed')
    if require_fresh:
        attempt=original/'repairs/intake-r15'
        if attempt.exists():raise ValueError('recovery:attempt_already_started')
        quiet()
    return event
