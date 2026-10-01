"""Small actual checkpoint; never dispatch, sign or classify economics."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE=BASE/'choices-compat-r16'
STATE=ROOT/'09_configs/research_settlement_receiver_state'
EVENT='3c2b5fd2e9c3e8feb733e1754f588b2fca579581fc3cab232b78ee6bb01c9ef1'


def raw(path):
    if path.resolve()!=path or not path.is_file() or path.stat().st_size>2097152:
        raise ValueError('bounded_physical_input:'+str(path))
    return path.read_bytes()


def ref(path):
    value=raw(path)
    return dict(path=str(path.relative_to(ROOT)),sha256=hashlib.sha256(value).hexdigest(),bytes=len(value))


def optional(path):
    return dict(reference=ref(path),value=json.loads(raw(path))) if path.exists() else None


def main():
    now=datetime.now(timezone.utc)
    control=STATE/EVENT/'repairs/choices-r16'
    current=ROOT/'09_configs/research_settlement_receiver.json'
    policy=json.loads(raw(ROOT/'09_configs/research_programs_v1.json'))['development_supply']
    policy_dir=(ROOT/policy['path']).parent
    manifests={str(BASE/n/('review-'+r)/'manifest.json') for n,r in
        (('finite-migration-r13','r13'),('receiver-operation-r14','r14'),('intake-identity-r15','r15'),('choices-compat-r16','r16'))}
    rows=json.loads(raw(ROOT/'14_ledgers/canonical_delivery_registry_state.json'))['deliveries']
    captures=[]
    folders=[BASE/'independent-receiver-review-r14',BASE/'independent-intake-review-r16',BASE/'typed-choices-recovery-r16'/EVENT]
    for folder in folders:
        for path in folder.rglob('receipt.json') if folder.exists() else []:
            receipt=json.loads(raw(path))
            if receipt.get('schema')!='native-run/v1':continue
            usage=[];result=path.with_name('result.jsonl')
            if result.exists():
                for line in raw(result).splitlines():
                    item=json.loads(line)
                    if item.get('type')=='result':usage.append({k:item.get(k) for k in ('tokens','duration_ms','status')})
            captures.append(dict(reference=ref(path),binding=receipt['binding'],execution=receipt['execution'],
                actual_usage=usage,billing_verified=False))
    services={}
    for name in ('cloud-hub-api','cloud-hub-api-tls','quant-fabric-self-operating-daemon',
        'hermes-gateway-cloud-hub','qf-settlement-choices-r16-qual','qf-native-consumer-choices-r16-qual',
        'qf-settlement-intake-r15','qf-native-'+EVENT[:20]+'-gov','qf-native-'+EVENT[:20]+'-qual'):
        result=subprocess.run(['systemctl','show',name,'-p','ActiveState','-p','MainPID','-p','ExecMainStatus','-p','Result'],
            capture_output=True,text=True,check=True,timeout=5)
        services[name]=dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)
    value=dict(schema_version='receiver_choices_r16_actual_checkpoint_v1',at_utc=now.isoformat(),
        active_config=optional(current),candidate_config=optional(HERE/'candidate-config.json'),
        frozen_manifest=ref(HERE/'review-r16/manifest.json'),
        actor=optional(HERE/'review-r16/actor-receipt.json'),deployment=optional(HERE/'review-r16/deployment.json'),
        original_natural_received=optional(STATE/EVENT/'received.json'),
        original_failure=optional(STATE/EVENT/'completion.json'),
        recovery_files={n:optional(control/n) for n in ('received.json','config.json','completion.json','registration-result.json')},
        active_policy=policy,policy_body=optional(policy_dir/'policy.json'),
        requests=[{n:optional(p/n) for n in ('request.json','decision.json','publication.json')}
            for p in sorted((policy_dir/'requests').glob('*')) if p.is_dir()],
        supply=optional(ROOT/'14_ledgers/research_development_supply_state.json'),
        registry=[row for row in rows if row.get('manifest_path') in manifests],captures=captures,
        worker=optional(ROOT/'04_reports/worker_utilization_latest.json'),services=services,
        filesystem=subprocess.run(['df','-B1','--output=source,size,used,avail,pcent,target',str(ROOT)],
            capture_output=True,text=True,check=True,timeout=5).stdout,
        collector_paid_calls=0,collector_dispatched=False,not_independent_acceptance=True,
        economic_result_delta='NOT_INFERRED_FROM_ENGINEERING_OR_PROPOSAL_FORMAT_FAILURE')
    out=BASE/'checkpoint-20260930-r16';out.mkdir(exist_ok=True)
    path=out/('facts-'+now.strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with path.open('xb') as stream:stream.write((json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode())
    print(json.dumps(dict(checkpoint=ref(path),active_policy=policy,services=services,
        recovery=(value['recovery_files']['completion.json'] or {}).get('value'),captures=captures,
        filesystem=value['filesystem']),ensure_ascii=False))


if __name__=='__main__':main()
