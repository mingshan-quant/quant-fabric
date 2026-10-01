"""Bounded custody index: export references, never databases or secrets."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE=BASE/'expression-r17'
paths=[
 'evidence/RECEIVED.txt','evidence/actual-model-receiving.json',
 'review/manifest.json','acceptance/actor-receipt.json',
 'rollout-r18/review/manifest.json','rollout-r18/review/deployment.json',
 'rollout-r18/runtime-review/manifest.json','rollout-r18/acceptance-qualification/actor-receipt.json',
 'rollout-r18/acceptance-runtime/actor-receipt.json','rollout-r18/material-v5/reopen.json',
 'rollout-r18/activation/receipt.json','rollout-r18/activation/held-probe.json',
 'rollout-r18/activation/registry-before.json','report-live-render/receipt.json',
 'jev-engineering/actual-result.json','jev-engineering/comparison-correction.json',
 'runtime-completion-r19/resource.json','runtime-completion-r19/outcome.json',
 'runtime-commit-r20/resource.json','runtime-commit-r20/outcome.json',
 'activate_runtime_r18.py','test_activate_runtime_r18.py','MONTH_QUARTER_INCREMENT_REVIEW.md',
 'proposal_layout_candidate.py','test_proposal_layout_candidate.py','probe_actual_layout.py',
 'layout-actual-candidate/probe.json','layout-actual-candidate/derived-contract.json']
paths+=sorted(str(p.relative_to(HERE))for directory in ('rollout-r18/native','runtime-completion-r19/native','runtime-commit-r20/native')
    for p in (HERE/directory).glob('**/receipt.json'))
paths+=sorted(str(p.relative_to(HERE))for p in (HERE/'rollout-r18/observations').glob('runtime-*.json'))[-2:]
paths+=sorted(str(p.relative_to(HERE))for p in (HERE/'research-chain').glob('readback-*.json'))[-1:]
records=[]
def ref(p):
    if p.resolve()!=p or not p.is_file() or p.stat().st_size>2097152:raise ValueError('bounded_physical_original')
    data=p.read_bytes()
    return dict(path=str(p.relative_to(ROOT)),sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))
for rel in paths:
    p=HERE/rel
    records.append(dict(**ref(p),custody='HUB_ORIGINAL_MAC_INDEX_NOT_FULL_COPY')if p.exists()else dict(path=str(p.relative_to(ROOT)),status='MISSING'))
for rel in ('acceptance/actor-receipt.json','rollout-r18/acceptance-qualification/actor-receipt.json','rollout-r18/acceptance-runtime/actor-receipt.json'):
    p=HERE/rel
    if p.exists():
        record=json.loads(p.read_bytes())
        for key in ('signature','registry_readback'):records.append(dict(**ref(ROOT/record[key]['path']),role=key))
program=ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-10'
requests=[]
for p in sorted((program/'requests').glob('*/request.json')):
    request=json.loads(p.read_bytes());row=dict(sequence=request['sequence'],task_id=request['task']['task_id'],request=ref(p))
    decision=p.with_name('decision.json')
    if decision.exists():
        d=json.loads(decision.read_bytes());row.update(decision=ref(decision),status=d.get('status'),
            resolved_at=d.get('resolved_at'),source_reference={k:d.get('source_reference',{}).get(k)for k in ('task_id','claim_id','commit_seq','sha256','path')},
            reopen_if=d.get('reopen_if'))
    requests.append(row)
out=dict(schema_version='bounded_existing_mission_custody_index_v1',mission='CODEX-QUANT-ROOT-ASCENT-20260909',
    generated_at=datetime.now(timezone.utc).isoformat(),business_timezone='Asia/Shanghai',
    actual_model=dict(model='gpt-6.1-sol',reasoning_effort='high',speed='NOT_VERIFIED'),
    references=records,requests=requests,raw_databases_exported=False,secrets_exported=False,
    scope='R17/R18 expression, genuine engineering acceptance, actual activation, next natural request',
    economic_promotion=False,independent_economic_evidence_delta='NOT_PROVEN_FROM_ENGINEERING_INDEX',
    Google_readback='SEPARATE_RECEIPT_REQUIRED',Obsidian='SUMMARY_MIRROR_NOT_FULL_CUSTODY')
target=HERE/'delivery-current/SOURCE_INDEX.json';target.parent.mkdir(parents=True,exist_ok=True)
target.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(dict(index=ref(target),requests=[dict(sequence=r['sequence'],status=r.get('status'),task_id=r['task_id'])for r in requests])))
