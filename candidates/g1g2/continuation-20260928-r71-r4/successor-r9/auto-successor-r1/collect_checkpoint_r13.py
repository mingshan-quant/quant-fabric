"""Bounded read-only checkpoint; signatures and native states stay separate."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
OUT=BASE/'checkpoint-20260930-r13'


def raw(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>1048576:
        raise ValueError('physical_bounded_input:'+str(path))
    return path.read_bytes()


def ref(path):
    value=raw(path)
    return dict(path=str(path.relative_to(ROOT)),sha256=hashlib.sha256(value).hexdigest(),bytes=len(value))


def read(path):
    return json.loads(raw(path))


def optional(path):
    return dict(reference=ref(path),value=read(path)) if path.exists() else None


def main():
    now=datetime.now(timezone.utc)
    policy_dir=ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-09'
    requests=[]
    for directory in sorted((policy_dir/'requests').glob('*')):
        if not directory.is_dir():continue
        requests.append(dict(sequence=directory.name,request=optional(directory/'request.json'),
            decision=optional(directory/'decision.json'),publication=optional(directory/'publication.json')))
    captures=[]
    for version in ('r11','r12','r13'):
        folder=BASE/('independent-consumer-review-'+version)
        for path in folder.glob('capture/*/*/receipt.json'):
            value=read(path)
            results=path.with_name('result.jsonl')
            terminals=[json.loads(line) for line in raw(results).splitlines()
                if line.strip() and json.loads(line).get('type')=='result'] if results.exists() else []
            captures.append(dict(version=version,receipt=ref(path),session_id=value.get('session_id'),
                execution=value.get('execution'),result_available=value.get('result_available'),
                actual_usage=[dict(tokens=r.get('tokens'),duration_ms=r.get('duration_ms')) for r in terminals],
                invoice_cost='NOT_BILLING_VERIFIED'))
    services={}
    for unit in ('cloud-hub-api','cloud-hub-api-tls','quant-fabric-self-operating-daemon',
        'hermes-gateway-cloud-hub','qf-settlement-r13-resource-eligibility',
        'qf-native-consumer-migration-r13-qual','qf-r13-consumer-deploy',
        'qf-settlement-r13-resource-runtime','qf-native-consumer-migration-r13-runtime-qual'):
        result=subprocess.run(['systemctl','show',unit,'-p','ActiveState','-p','ExecMainStatus',
            '-p','MainPID'],check=True,capture_output=True,text=True,timeout=5)
        services[unit]=dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)
    migration=BASE/'finite-migration-r13/review-r13'
    pointer=read(ROOT/'09_configs/research_programs_v1.json')['development_supply']
    state=ROOT/'14_ledgers/research_development_supply_state.json'
    facts=dict(schema_version='r13_builder_actual_checkpoint_v1',at_utc=now.isoformat(),
        model=dict(model='gpt-6.1-sol',reasoning_effort='high',speed='UNVERIFIED',
            observed_turn_context_utc='2026-09-30T01:32:50.865Z',service_tier=None),
        frozen_manifest=ref(migration/'manifest.json'),
        original09_policy=optional(policy_dir/'policy.json'),requests=requests,
        active_pointer=pointer,supply_state=optional(state),
        resource=optional(ROOT/'09_configs/research_settlement_receiver_state/resource-revisions/r13-20260930/revision.json'),
        eligibility_binding=optional(BASE/'resource-revision-r13/eligibility-binding.json'),
        deployment=optional(migration/'deployment.json'),
        actual_runtime_probe=optional(migration/'actual-runtime-probe.json'),
        mandatory_previews=[optional(p) for p in sorted(migration.glob('mandatory-preview-*.json'))],
        rollbacks=[optional(p) for p in sorted(migration.glob('rollback-*.json'))],
        captures=captures,services=services,
        worker=optional(ROOT/'04_reports/worker_utilization_latest.json'),
        df_same_filesystem_bytes=subprocess.run(['df','-B1','--output=source,size,used,avail,pcent,target',str(ROOT)],
            check=True,capture_output=True,text=True,timeout=5).stdout,
        no_new_research_dispatched_by_collector=True,not_independent_acceptance=True,
        economic_result_count='DERIVE_FROM_BOUND_REQUEST_RESULT_NOT_NATIVE_ENGINEERING_CALLS')
    OUT.mkdir(parents=True,exist_ok=True)
    path=OUT/('facts-'+now.strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with path.open('xb') as stream:
        stream.write((json.dumps(facts,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode())
    print(json.dumps(dict(checkpoint=ref(path),services=services,
        active_migration_present='consumer_migration' in pointer,
        deployment_status=(facts['deployment'] or {}).get('value',{}).get('status'),
        request_sequences=[r['sequence'] for r in requests],
        df=facts['df_same_filesystem_bytes']),ensure_ascii=False))


if __name__=='__main__':main()
