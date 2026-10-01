"""Bounded receipts, never dispatch, signature or economic classification."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE=BASE/'receiver-operation-r14'
STATE=ROOT/'09_configs/research_settlement_receiver_state'
EVENT='3c2b5fd2e9c3e8feb733e1754f588b2fca579581fc3cab232b78ee6bb01c9ef1'


def raw(path):
    if path.resolve()!=path or not path.is_file() or path.stat().st_size>2097152:
        raise ValueError('bounded_physical_source:'+str(path))
    return path.read_bytes()


def ref(path):
    data=raw(path)
    return dict(path=str(path.relative_to(ROOT)),sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))


def optional(path):
    return dict(reference=ref(path),value=json.loads(raw(path))) if path.exists() else None


def main():
    now=datetime.now(timezone.utc)
    current=STATE/EVENT
    captures=[]
    for folder in [BASE/'independent-receiver-review-r14',BASE/'events'/EVENT]:
        for path in folder.rglob('receipt.json') if folder.exists() else []:
            receipt=json.loads(raw(path))
            if receipt.get('schema')!='native-run/v1':continue
            rows=[]
            result=path.with_name('result.jsonl')
            if result.exists():
                for line in raw(result).splitlines():
                    row=json.loads(line)
                    if row.get('type')=='result':
                        rows.append({k:row.get(k) for k in ('tokens','duration_ms','status')})
            captures.append(dict(reference=ref(path),binding=receipt.get('binding'),
                execution=receipt.get('execution'),usage=rows,billing_verified=False))
    services={}
    for name in ('cloud-hub-api','cloud-hub-api-tls','quant-fabric-self-operating-daemon',
                 'hermes-gateway-cloud-hub','qf-settlement-receiver-r14-qual',
                 'qf-native-consumer-receiver-r14-qual','qf-settlement-'+EVENT[:24],
                 'qf-native-'+EVENT[:20]+'-gov','qf-native-'+EVENT[:20]+'-qual'):
        result=subprocess.run(['systemctl','show',name,'-p','ActiveState','-p','ExecMainStatus',
            '-p','MainPID','-p','Result'],check=True,capture_output=True,text=True,timeout=5)
        services[name]=dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)
    policy=ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-09'
    original09=[dict(sequence=p.name,request=optional(p/'request.json'),decision=optional(p/'decision.json'),
        publication=optional(p/'publication.json')) for p in sorted((policy/'requests').glob('*')) if p.is_dir()]
    state_files=[optional(current/n) for n in ('event.json','received.json','config.json','completion.json')]
    receiver_reports=[dict(path=str(p.relative_to(ROOT)),files=[ref(f) for f in sorted(p.glob('*.json'))])
        for p in sorted((BASE/'events'/EVENT).glob('*')) if p.is_dir()]
    value=dict(schema_version='receiver_r14_actual_checkpoint_v1',at_utc=now.isoformat(),
        receiver_config=optional(ROOT/'09_configs/research_settlement_receiver.json'),
        operating_revision=optional(STATE/'resource-revisions/receiver-operation-r14/revision.json'),
        frozen_manifest=optional(HERE/'review-r14/manifest.json'),
        actor_receipt=optional(HERE/'review-r14/actor-receipt.json'),
        deployment=optional(HERE/'review-r14/deployment.json'),event_files=state_files,
        receiver_reports=receiver_reports,captures=captures,services=services,original09=original09,
        active_development_supply=json.loads(raw(ROOT/'09_configs/research_programs_v1.json'))['development_supply'],
        current_supply_state=optional(ROOT/'14_ledgers/research_development_supply_state.json'),
        worker=optional(ROOT/'04_reports/worker_utilization_latest.json'),
        filesystem=subprocess.run(['df','-B1','--output=source,size,used,avail,pcent,target',str(ROOT)],
            check=True,capture_output=True,text=True,timeout=5).stdout,
        not_acceptance=True,collector_dispatched=False,collector_paid_model_calls=0,
        independent_economic_evidence='NOT_DERIVED_FROM_ENGINEERING_OR_FORMAT_FAILURE')
    out=BASE/'checkpoint-20260930-r14'
    out.mkdir(exist_ok=True)
    path=out/('facts-'+now.strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with path.open('xb') as stream:
        stream.write((json.dumps(value,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode())
    print(json.dumps(dict(checkpoint=ref(path),services=services,
        event_received=current.exists(),completion=(optional(current/'completion.json') or {}).get('value'),
        captures=[dict(binding=r['binding'],execution=r['execution']) for r in captures],
        filesystem=value['filesystem']),ensure_ascii=False))


if __name__=='__main__':main()
