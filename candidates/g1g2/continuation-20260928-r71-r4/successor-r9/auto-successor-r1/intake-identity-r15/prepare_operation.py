"""Freeze the R15 identity delta and its bounded pre-native recovery only."""
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import operating_entry as E
import recovery_binding as B

ROOT=E.ROOT;BASE=E.BASE;HERE=E.HERE
STATE=ROOT/'09_configs/research_settlement_receiver_state'
CONFIG_PIN='7903fe8102ff2627ac6f16da21febf346144f79183f48a8447718b02888b3afe'


def raw(path):
    if path.resolve()!=path or not path.is_file() or path.stat().st_size>2097152:
        raise ValueError('bounded_physical_file:'+str(path))
    return path.read_bytes()


def encoded(value):
    return (json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode()


def ref(path):
    return dict(path=str(path.relative_to(ROOT)),sha256=hashlib.sha256(raw(path)).hexdigest())


def freeze(path,value):
    data=value if isinstance(value,bytes) else encoded(value)
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if raw(path)!=data:raise ValueError('immutable_conflict:'+str(path))
    else:
        with path.open('xb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())


def main():
    active=ROOT/'09_configs/research_settlement_receiver.json'
    if ref(active)['sha256']!=CONFIG_PIN:raise ValueError('current_config_drift')
    freeze(HERE/'config-before.json',raw(active))
    runner,_=E.retained();R=runner['R']
    guard=E.module(HERE/'operating_resource.py',E.GUARD_PIN,'r15_prepare_guard')
    adapter=runner['module'](ROOT,ref(HERE/'qualification_adapter22.py'),'r15_model_free_runtime_preflight')
    _,helper,_,_,_=adapter._runtime(ROOT)
    if helper.__file__!=str(HERE/'prepare_native_intake22.py'):
        raise ValueError('adapter_not_same_verified_helper')
    original=STATE/B.EVENT;partial=BASE/'events'/B.EVENT/'intake'
    bindings={key:ref(original/name) for key,name in
        (('event','event.json'),('received','received.json'),('completion','completion.json'),
         ('config','config.json'),('launch_intent','launch-intent.json'))}
    bindings['preflight']=ref(HERE/'live-preflight-r2.json')
    bindings.update({n:ref(partial/(n+'.json')) for n in
        ('proposal_interface','material_contract','consumer_version')})
    proof=dict(schema_version='pre_native_same_event_recovery_v1',event_id=B.EVENT,
        bindings=bindings,old_records_preserved=True,paid_retry=False,economic_allocation=False,
        mode='ONE_EXPLICIT_ENGINEERING_RESUME_NOT_NEW_NATURAL_EVENT',
        first_governance_call_not_retry=True,existing_native_calls=0)
    event=B.verify(proof,require_fresh=True)
    prior=json.loads(raw(HERE/'live-preflight.json'))
    archived=ref(HERE/'prepare_native_intake22-pre-skeleton.py')
    if archived['sha256']!=prior['new_helper']['sha256']:
        raise ValueError('prior_preflight_helper_custody')
    freeze(HERE/'helper-custody.json',dict(schema_version='pre_freeze_candidate_custody_v1',
        prior_record=ref(HERE/'live-preflight.json'),original_reference=prior['new_helper'],
        archived_reference=archived,original_record_not_rewritten=True))
    freeze(HERE/'pre-native-recovery.json',proof)
    freeze(HERE/'settlement-event.json',raw(original/'event.json'))
    freeze(HERE/'RECEIVED.txt',raw(BASE/'resource-revision-r13/RECEIVED.txt'))
    freeze(HERE/'OPERATING_PROFILE_SOP-2.15.md',raw(BASE/'resource-revision-r13/OPERATING_PROFILE_SOP-2.15.md'))
    parent=json.loads(raw(ROOT/guard.PARENT))
    history=list(parent['historical_debits'])
    captures=list((BASE/'independent-receiver-review-r14/capture').glob('*/*/receipt.json'))
    if len(captures)!=1:raise ValueError('single_r14_terminal_capture_required')
    history.append(dict(intent=ref(STATE/guard.OLD_EVENT/'repairs/receiver-r14/native-attempts/acceptor/launch-intent.json'),
        receipt=ref(captures[0])))
    if len(history)!=14:raise ValueError('exact_fourteen_charged_intents')
    template=json.loads(raw(BASE/'receiver-operation-r14/native-invocation.json'))
    template['purpose']='R15 independent identity/recovery qualification and first original09 governance/acceptance only; no economic allocation'
    freeze(HERE/'native-invocation.json',template)
    candidate=json.loads(raw(active));candidate.pop('operating_resource_revision')
    candidate['runner']=ref(HERE/'operating_entry.py')
    candidate['intake_helper']=ref(HERE/'prepare_native_intake22.py')
    candidate['qualification_adapter']=ref(HERE/'qualification_adapter22.py')
    candidate['reports']=str((BASE/'typed-intake-recovery-r15').relative_to(ROOT))
    for role in ('governance','acceptor'):candidate[role+'_invocation']=ref(HERE/'native-invocation.json')
    candidate['pinned_inputs'] += [ref(HERE/n) for n in
        ('operating_entry.py','operating_resource.py','prepare_native_intake22.py','qualification_adapter22.py','handoff22.py','recovery_binding.py',
         'run_recovery.py','pre-native-recovery.json','native-invocation.json')]
    freeze(HERE/'candidate-config-payload.json',candidate)
    at=datetime.now(timezone.utc)
    record=dict(at=at.isoformat(),expires_at=min(at+timedelta(hours=6),
        datetime.fromisoformat(candidate['expires_at'])).isoformat(),source=ref(HERE/'RECEIVED.txt'),
        source_references=[ref(BASE/'resource-revision-r13/RECEIVED.txt'),ref(ROOT/guard.PARENT),
            ref(HERE/'OPERATING_PROFILE_SOP-2.15.md')],original_config=ref(HERE/'config-before.json'),
        event=ref(HERE/'settlement-event.json'),historical_debits=history,limits=guard.LIMITS,
        purposes=guard.purpose_map(event),runtime_inputs=[ref(HERE/n) for n in
            ('operating_resource.py','operating_entry.py')]+[ref(ROOT/guard.RUNNER)],
        research_allocation=False,quantity_basis=guard.QUANTITY_BASIS)
    files=[ref(HERE/n) for n in ('operating_resource.py','operating_entry.py','prepare_native_intake22.py',
        'qualification_adapter22.py','handoff22.py','prepare_operation.py','run_qualification.py','recovery_binding.py','run_recovery.py',
        'bind_and_deploy.py','test_operating_resource.py','test_recovery.py','test_deployment.py','record_tests.py','test-results.json',
        'technical-test-review-r15.json','technical-review-r15-r2.json','request-qualification.txt','RECEIVED.txt',
        'OPERATING_PROFILE_SOP-2.15.md','config-before.json','settlement-event.json','pre-native-recovery.json',
        'candidate-config-payload.json','native-invocation.json','live-preflight-r2.json',
        'helper-custody.json','live-preflight.json','prepare_native_intake22-pre-skeleton.py')]
    files += list(bindings.values())+[ref(ROOT/guard.RUNNER)]
    files += [row['terminal_reconciliation'] for row in history if 'terminal_reconciliation' in row]
    files=list({v['path']:v for v in files}.values())
    manifest=dict(schema_version='qf_scoped_builder_delivery_v1',
        manifest_id='CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/intake-identity-r15',
        registry_role='CURRENT_FROZEN_DELIVERY',status='CURRENT_FROZEN',
        task_id='CODEX-QUANT-ROOT-ASCENT-20260909',builder='OpenAI Codex',
        scope='R15 unnamed candidate identity and exact same-event pre-native recovery; source21 unchanged',
        receiver_operating_resource=record,receiver_operating_config=candidate,
        original_calls_not_refunded=True,unused_r14_purposes_not_refunds=True,
        economic_allocation_granted=False,acceptance=False,production_adoption=False,files=files)
    freeze(HERE/'review-r15/manifest.json',manifest)
    revision=dict(schema_version='receiver_operating_resource_revision_v1',
        manifest=ref(HERE/'review-r15/manifest.json'),**record)
    freeze(ROOT/guard.REVISION,revision)
    candidate['operating_resource_revision']=ref(ROOT/guard.REVISION)
    freeze(HERE/'candidate-config.json',candidate)
    guard.validate(ROOT,candidate['operating_resource_revision'])
    print(json.dumps(dict(manifest=ref(HERE/'review-r15/manifest.json'),
        revision=ref(ROOT/guard.REVISION),candidate=ref(HERE/'candidate-config.json'),paid_calls=0)))


if __name__=='__main__':main()
