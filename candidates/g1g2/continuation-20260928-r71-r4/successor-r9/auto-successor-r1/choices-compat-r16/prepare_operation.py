"""Freeze the source21 choices delta without rewriting any old revision."""
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import operating_entry as E
import recovery_binding as B

ROOT=E.ROOT;BASE=E.BASE;HERE=E.HERE
STATE=ROOT/'09_configs/research_settlement_receiver_state'
CONFIG_PIN='309a317324bcd21ae84ea139f6e17f1eb8080fcc9bac14ca03bd45bdc70567bb'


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
    runner,_=E.bound()
    guard=E.module(HERE/'operating_resource.py',E.GUARD_PIN,'r16_prepare_guard')
    original=STATE/B.EVENT;prior=original/'repairs/intake-r15'
    bindings={key:ref(path) for key,path in dict(event=original/'event.json',
        received=original/'received.json',completion=original/'completion.json',
        prior_completion=prior/'completion.json',prior_received=prior/'received.json',
        prior_config=prior/'config.json',prior_intake=BASE/'typed-intake-recovery-r15'/B.EVENT/'intake/intake.json',
        prior_proof=BASE/'intake-identity-r15/pre-native-recovery.json',
        preflight=HERE/'pipeline-preflight-r2.json').items()}
    proof=dict(schema_version='pre_native_choices_recovery_v1',event_id=B.EVENT,
        bindings=bindings,old_records_preserved=True,paid_retry=False,economic_allocation=False,
        mode='ONE_EXPLICIT_ENGINEERING_RESUME_NOT_NEW_NATURAL_EVENT',
        first_governance_call_not_retry=True,existing_governance_calls=0)
    event=B.verify(proof,require_fresh=True)
    freeze(HERE/'pre-native-recovery.json',proof)
    freeze(HERE/'settlement-event.json',raw(original/'event.json'))
    for name in ('RECEIVED.txt','OPERATING_PROFILE_SOP-2.15.md'):
        freeze(HERE/name,raw(BASE/'resource-revision-r13'/name))
    parent=json.loads(raw(ROOT/guard.PARENT));history=list(parent['historical_debits'])
    captures=list((BASE/'independent-intake-review-r15/capture').glob('*/*/receipt.json'))
    if len(captures)!=1:raise ValueError('single_r15_terminal_capture_required')
    history.append(dict(intent=ref(STATE/guard.OLD_EVENT/'repairs/intake-r15-qual/native-attempts/acceptor/launch-intent.json'),
        receipt=ref(captures[0])))
    if len(history)!=15:raise ValueError('exact_fifteen_charged_intents')
    template=json.loads(raw(BASE/'intake-identity-r15/native-invocation.json'))
    template['purpose']='R16 independent choices/source21 qualification and FIRST original09 governance/acceptance only; no economic allocation'
    freeze(HERE/'native-invocation.json',template)
    candidate=json.loads(raw(active));candidate.pop('operating_resource_revision')
    candidate['runner']=ref(HERE/'operating_entry.py')
    candidate['reports']=str((BASE/'typed-choices-recovery-r16').relative_to(ROOT))
    for role in ('governance','acceptor'):candidate[role+'_invocation']=ref(HERE/'native-invocation.json')
    candidate['pinned_inputs'] += [ref(HERE/n) for n in
        ('operating_entry.py','operating_resource.py','choices_contract22.py','recovery_binding.py',
         'run_recovery.py','pre-native-recovery.json','native-invocation.json')]
    candidate['pinned_inputs']=list({v['path']:v for v in candidate['pinned_inputs']}.values())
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
    files=[ref(p) for p in sorted(HERE.iterdir()) if p.is_file() and p.suffix in {'.py','.json','.txt','.md'}]
    files+=list(bindings.values())+[ref(ROOT/guard.RUNNER)]
    files+=[row['terminal_reconciliation'] for row in history if 'terminal_reconciliation' in row]
    files=list({v['path']:v for v in files}.values())
    manifest=dict(schema_version='qf_scoped_builder_delivery_v1',
        manifest_id='CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/choices-compat-r16',
        registry_role='CURRENT_FROZEN_DELIVERY',status='CURRENT_FROZEN',
        task_id='CODEX-QUANT-ROOT-ASCENT-20260909',builder='OpenAI Codex',
        scope='R16 choices contract source21 binding and exact R15 pre-native failure recovery; helper/adapter/source21 unchanged',
        receiver_operating_resource=record,receiver_operating_config=candidate,
        original_calls_not_refunded=True,unused_r15_purposes_not_refunds=True,
        economic_allocation_granted=False,acceptance=False,production_adoption=False,files=files)
    freeze(HERE/'review-r16/manifest.json',manifest)
    revision=dict(schema_version='receiver_operating_resource_revision_v1',manifest=ref(HERE/'review-r16/manifest.json'),**record)
    freeze(ROOT/guard.REVISION,revision)
    candidate['operating_resource_revision']=ref(ROOT/guard.REVISION)
    freeze(HERE/'candidate-config.json',candidate)
    guard.validate(ROOT,candidate['operating_resource_revision'])
    print(json.dumps(dict(manifest=ref(HERE/'review-r16/manifest.json'),revision=ref(ROOT/guard.REVISION),
        candidate=ref(HERE/'candidate-config.json'),paid_calls=0)))


if __name__=='__main__':main()
