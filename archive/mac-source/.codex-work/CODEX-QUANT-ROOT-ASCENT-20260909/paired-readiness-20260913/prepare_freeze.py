"""Assemble exact builder references after tests have finished."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, run, save, stage_files


def main():
    recovery = B / 'worker/post-activation-recovery/README.md'
    assert recovery.is_file(), 'Wait for finalized recovery package'
    runtime = B / 'verification/final-runtime-2026-09-13T105330829625+0000.json'
    state = json.loads(runtime.read_bytes())
    patterns = [
        'OWNER_CONTINUATION.txt*', 'OPERATING_PROFILE.received.md*', 'intake-receipt.json',
        'claim-revalidation.json', 'frozen-funding-fresh-proof.json', 'verify_frozen_input.py',
        'verification/*.json', 'runtime-proof/*.json', 'capture_worker_proof.py',
        'hub-deployment/*.json', 'hub/integration-manifest.json', 'hub/DELIVERY.md',
        'hub/hermes-handoff-discovery.json', 'hub/verification/**/*.json', 'hub/verification/**/*.log',
        'hub/proposal/revisions/20260913T104018177139Z/*',
        'worker/test-run-final.json', 'worker/update097-diagnostic-final.json',
        'worker/DELIVERY.md', 'worker/post-activation-recovery/*',
        'publication116/*.json', 'publication116/worker-v116/CAS_RECEIPT.json',
        'capacity/final-main-accounting.json', 'capacity/main-*.json',
        'capacity/DELIVERY.md', 'capacity/*test*.json', 'capacity/*test*.txt',
    ]
    selected = sorted({p for pattern in patterns for p in B.glob(pattern) if p.is_file() and '__pycache__' not in p.parts})
    evidence = [{'relative_path':str(p.relative_to(B)), 'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
                 'bytes':p.stat().st_size, 'role':'RAW_BUILDER_EVIDENCE_NOT_INDEPENDENT_ACCEPTANCE'} for p in selected]
    terminal = [row for row in state['recovery_records'] if row['ledger'].endswith('/results.jsonl')][-1]
    assert terminal['record']['status'] == 'success'
    facts = {'schema':'qf_paired_readiness_builder_delivery_v1', 'task_id':B.parent.name,
        'continuation':'QF-20260913-PAIRED-ENGINE-READINESS-CLOSURE-R1',
        'recorded_at':datetime.now(timezone.utc).isoformat(), 'runtime_cutoff':state['at'],
        'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE', 'engineering_status':'READY_FOR_GOVERNANCE',
        'independent_acceptance':False, 'whole_mission_complete':False,
        'rateType_claim':'REFUTED_ON_FROZEN_AND_DEPLOYED_CODE',
        'real_economic_attempt_increment':0,'economic_evidence_increment':0,'real73_outcome_exposed':False,
        'authority_created':False,'model_calls':0,'paid_calls':0,
        'runtime_receipt':str(runtime.relative_to(B)), 'actual_worker':state['worker'],
        'engineering_task':'root-ascent-20260909-paired-readiness-116-001',
        'engineering_commits':[3291,3300,3301,3302],
        'recovery_task':'root-ascent-20260909-paired-readiness-recovery-116-001',
        'recovery_result_commit':terminal['commit'], 'recovery_result':terminal['record'].get('result_id'),
        'recovery_behavior':state['stored_original_cross_claim_recovery'],
        'builder_suites':{'worker':33,'hub':59,'routing':7,'publication':33,'capacity':22,'proposal':8},
        'test_count_semantics':'Separate suites, overlapping helpers, not independent Acceptance. Recovery suite has its own final receipt.',
        'remaining':['Qualified Hermes delivery-bound claim, independent scope verdict and canonical receipt',
                     'Applicable one-attempt paired allocation and lawful REOPEN; disabled proposal is not an authority grant',
                     'Hub unattended Google OAuth grant remains separate; session publication and Mac mirror have separate receipts'],
        'artifact_custody_mapping':{'local_prefix':str(B),'Hub_prefix':REMOTE,
            'semantics':'Prefix mapping preserves bytes/hash; embedded historical local paths are source custody, not a Hub executable path. Native Hub receipts and frozen runtime snapshots remain authoritative.'},
        'evidence':evidence}
    p = save('delivery-facts.json',facts)
    stage_receipt = stage_files(selected + [p,B/'DELIVERY.md',B/'ACCEPTANCE-DELTA.md',B/'freeze_delivery.py'])
    save('verification/freeze-input-stage.json',stage_receipt)
    result = run("import json,subprocess,sys\np=subprocess.run([sys.executable,'-B'," + repr(REMOTE+'/freeze_delivery.py') + "],capture_output=True,text=True,timeout=90)\nprint(json.dumps({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}))",120)
    save('freeze-transport.json',result)
    assert result['returncode'] == 0, result
    receipt = json.loads(result['stdout'])
    save('frozen-receipt.json',receipt)
    data = run("from pathlib import Path\nimport json\nB=Path("+repr(REMOTE)+")\nprint(json.dumps({'content':(B/'frozen/delivery-manifest.json').read_text()}))",30)
    out=B/'frozen';out.mkdir(exist_ok=True)
    with (out/'delivery-manifest.json').open('x') as handle:handle.write(data['content'])
    assert hashlib.sha256((out/'delivery-manifest.json').read_bytes()).hexdigest()==receipt['manifest']['sha256']
    print(json.dumps(receipt,ensure_ascii=False))


if __name__ == '__main__':
    main()
