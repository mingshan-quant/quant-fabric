"""Bounded, read-only stage observation; never dispatch, sign or settle."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path('/opt/quant-fabric')
BASE = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'


def read(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('bounded_physical_input:' + str(path))
    raw = path.read_bytes()
    return json.loads(raw), dict(path=str(path.relative_to(ROOT)),
        sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))


def main():
    registry, registry_ref = read(ROOT/'09_configs/research_programs_v1.json')
    pointer = registry['development_supply']
    policy, policy_ref = read(ROOT/pointer['path'])
    if policy_ref['sha256'] != pointer['sha256']:
        raise ValueError('active_policy_hash')
    directory = (ROOT/pointer['path']).parent/'requests'
    requests = []
    for number in ('001','002'):
        path = directory/number/'request.json'
        if not path.exists():
            continue
        value, reference = read(path)
        row = dict(sequence=value['sequence'],reference=reference,
            task_id=value['task']['task_id'],created_at=value.get('created_at'))
        decision = path.with_name('decision.json')
        if decision.exists():
            d, ref = read(decision)
            row['decision'] = dict(reference=ref,status=d.get('status'),reason=d.get('reason'),
                resolved_at=d.get('resolved_at'),reopen_if=d.get('reopen_if'))
        disposition = path.with_name('planning-abstention-disposition.json')
        if disposition.exists():
            d, ref = read(disposition)
            row['planning_disposition'] = dict(reference=ref,value=d)
        requests.append(row)
    services = {}
    for service in ('quant-fabric-self-operating-daemon.service','cloud-hub-api.service',
                    'cloud-hub-api-tls.service','qf-settlement-r10-resource-eligibility.service',
                    'qf-native-consumer-migration-r10-qual.service',
                    'qf-settlement-r10-resource-runtime.service',
                    'qf-native-consumer-migration-r10-runtime-qual.service'):
        p = subprocess.run(['systemctl','show',service,'-p','ActiveState','-p','SubState',
            '-p','MainPID','-p','Result','-p','ExecMainStatus'],capture_output=True,text=True,timeout=5)
        services[service] = dict(exit_code=p.returncode,fields=dict(
            line.split('=',1) for line in p.stdout.splitlines() if '=' in line))
    worker, worker_ref = read(ROOT/'04_reports/worker_utilization_latest.json')
    fs = os.statvfs(ROOT)
    deployment = BASE/'finite-migration-r10/review-r10/deployment.json'
    receipt = dict(schema_version='bounded_r10_runtime_stage_observation_v1',
        at_utc=datetime.now(timezone.utc).isoformat(),registry=registry_ref,
        development_supply=pointer,policy=policy_ref,
        budget=policy['budget'],policy_expires_at=policy['expires_at'],requests=requests,
        services=services,worker_reference=worker_ref,worker=worker,
        filesystem=dict(total_bytes=fs.f_blocks*fs.f_frsize,
            used_bytes=(fs.f_blocks-fs.f_bfree)*fs.f_frsize,
            available_bytes=fs.f_bavail*fs.f_frsize,inodes_free=fs.f_favail),
        deployment=read(deployment)[1] if deployment.exists() else None,
        writer='OpenAI Codex Builder',independent_acceptance=False,
        dispatch_performed=False,new_economic_result_claim=False)
    out = BASE/'runtime-observations-r10'
    out.mkdir(exist_ok=True)
    path = out/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with path.open('xb') as stream:
        stream.write((json.dumps(receipt,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode())
    print(json.dumps(dict(observation=str(path),sha256=read(path)[1]['sha256'],
        requests=requests,services=services,deployment=receipt['deployment'],
        filesystem=receipt['filesystem'])))


if __name__ == '__main__':
    main()
