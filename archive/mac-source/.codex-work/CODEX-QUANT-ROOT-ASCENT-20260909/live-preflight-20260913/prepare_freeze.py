"""Freeze exact tested/runtime receipts through the existing registry, not acceptance."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, run, save, stage_files


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    runtime = sorted((B/'verification').glob('runtime-*.json'))[-1]
    state = json.loads(runtime.read_bytes())
    proof = json.loads((B/'runtime-proof/verified-live-chain.json').read_bytes())
    assert proof['real_authenticated117_same_handler'] and proof['frozen73_quality_complete']
    assert proof['economic_execution_attempts'] == proof['economic_result_increment'] == 0
    assert state['canonical_program_reader']['validated_engineering_probe_excluded']
    smoke_path = sorted((B/'report').glob('live-smoke-*.json'))[-1]
    smoke = json.loads(smoke_path.read_bytes())
    assert smoke['status'] == 'PASS_SCOPED_READ_ONLY', 'Reconcile the bounded report probe before freeze'
    assert state['worker']['worker_version'] == '1.1.23.117'
    assert json.loads((B/'hub-diagnostic/r2/recovery/recovery-receipt.json').read_bytes())['pass']
    assert (B/'worker/post-activation-recovery117/RECOVERY_MANIFEST.json').is_file()
    patterns = [
        'OWNER_SCOPE.md', 'intake-receipt.json', 'verification/runtime-*.json',
        'runtime-proof/verified-live-chain.json', 'runtime-proof/task.json',
        'runtime-proof/admission-*.json', 'runtime-proof/canonical-*.json',
        'runtime-proof/worker-original-evidence.json',
        'hub-deployment/*.json', 'hub-integration/r3/manifest.json',
        'hub-integration/r3/retained*.json', 'hub-integration/r3/isolated-restore.json',
        'hub-integration/r3/live-transition-transport.json', 'review/BUILDER-REVIEW.md',
        'hub-diagnostic/r2/manifest.json', 'hub-diagnostic/r2/test-receipt.json',
        'hub-diagnostic/r2/allowlist-provenance.json', 'hub-diagnostic/r2/live-transition-transport.json',
        'hub-diagnostic/r2/recovery/recovery-receipt.json', 'hub-diagnostic/r2/recovery/manifest.json',
        'worker/delivery-v1/manifest.json', 'worker/release117-verification/*.json',
        'worker/post-activation-recovery117/RECOVERY_MANIFEST.json',
        'worker/post-activation-recovery117/VERIFICATION*.json',
        'publication117/build-receipt.json', 'publication117/test-receipt.json',
        'publication117/live-publication-transport.json', 'publication117/bytecode-custody.json',
        'publication117/worker-v117/CAS_RECEIPT.json',
        'report/integration-manifest.json', 'report/fresh-*.json',
        'report/verification/*/result.json', 'report/deployment/live-transition.json',
        'report/deployment/inverse-plan.json', 'report/deployment/inverse-tests.json',
        'report/live-smoke-*.json', 'report/*r4*.json', 'report/*correction*.json',
        'report/r4-freeze/*/*.json',
        'report/final-smoke-summary.json',
        'governance/governance-review.json', 'governance/acceptance-entrypoint-refresh.json',
        'knowledge-adapter/DELIVERY.json',
    ]
    selected = sorted({p for pattern in patterns for p in B.glob(pattern)
                       if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts})
    evidence = [{'relative_path':str(p.relative_to(B)), 'sha256':sha(p),
                 'bytes':p.stat().st_size, 'role':'BUILDER_EVIDENCE_NOT_INDEPENDENT_ACCEPTANCE'} for p in selected]
    facts = {
        'schema':'qf_paired_live_preflight_delivery_v1', 'task_id':B.parent.name,
        'defect_id':'QF-DEFECT-PAIRED-LIVE-PREFLIGHT-20260913',
        'recorded_at':datetime.now(timezone.utc).isoformat(), 'fact_cutoff':state['at'],
        'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
        'engineering_status':'LIVE_PREFLIGHT_PROVEN_READY_FOR_GOVERNANCE',
        'whole_mission_complete':False, 'independent_acceptance':False,
        'runtime_receipt':str(runtime.relative_to(B)), 'actual_worker':state['worker'],
        'fresh_root_cause':'Fresh and replay HTTP claim serializers dropped canonical required_capabilities/require_worker_version; actual116 receiver reproduced governed_program_required then version-contract rejection. Full canonical offline validation was not HTTP proof.',
        'root_cause_confidence':'SOURCE_DERIVED_ACTUAL_ENDPOINT_AND_RECEIVER_REPRODUCTION_PLUS_REAL117_CHAIN',
        'rateType_claim':'NOT_SUPPORTED_AS_THIS_FAILURE_ROOT',
        'architecture':'Existing canonical claim/wire/Worker handler and controller; explicit non-economic same-handler preflight, bounded safe diagnostics, same snapshot/deadline history filtering; no second task writer or scheduler.',
        'live_proof':proof,
        'live_proof_runtime_scope':{'API_at_success':'af377c63a29911738dc043ce5a43ed83c21250407382b41aecf5a8dcd0aa70d9',
           'final_diagnostic_API':'afb7456b5688db8177680ef0aa0b3cb553d3a37fd3df69e0a5da19a819934b43',
           'link':'Successful wire/claim AST unchanged; failure branch separately tested and deployed; no repeated live probe'},
        'frozen73_preserved':True, 'engine_unchanged':True,
        'economic_result_increment':0, 'independent_positive_increment':0,
        'independent_negative_increment':0, 'new_economic_attempts':0,
        'research_runtime_model_calls':0, 'research_external_paid_calls':0, 'real_funds_used':False,
        'builder_model_usage':'Main and authorized subagents used; cost not metered in this runtime receipt, not claimed zero',
        'original_grant':state['original_grant'],
        'tests':{'final_hub_retained':59,'history_and_wire':25,'final_API_diagnostics':12,
           'actual117_new_boundary':25,'actual117_legacy':7,'publication':33,
           'post_activation_recovery':25,'report':19,'report_inverse_CAS':4,'knowledge_adapter':43},
        'test_semantics':'Separate overlapping Builder suites, not independent Acceptance or economic executions. Raw legacy test names retain historical version labels; tested target hashes decide scope.',
        'report':{'scoped_smoke':str(smoke_path.relative_to(B)), 'scoped_smoke_status':smoke['status'],
           'canonical_source':smoke.get('source'), 'scope_exclusions':smoke.get('excluded_branches'),
           'old_probe_failures_preserved':True, 'old_sealed_report_unchanged':True,
           'all_seven_same_snapshot':smoke['checks']['same_snapshot'],
           'natural_cycle':'2026-09-14 06:00 seal / 06:05 delivery Asia/Shanghai; NOT_YET_OBSERVED',
           'consumer':'Existing daily_report.sh, native no-agent fa3182fe5911 and evolution a0d694f41de7',
           'QQ_test_sends':0, 'schedule_changed':False,
           'remaining_unknowns':['global research-blocker receipt join','engineering net change receipt join','autonomy/Owner counts without joined receipts'],
           'no_zero_fill_for_unknown':True},
        'resources':state['resources'],
        'utilization':'Hub remains light; real Worker executed one bounded engineering probe. Idle after completion pending legitimate acceptance/governance is not fabricated utilization.',
        'cleanup':{'purged_files':0,'reclaimed_bytes':0,'quarantined_generated_pyc_files':5,
           'receipt':'publication117/bytecode-custody.json','not_a_capacity_cleanup_claim':True},
        'side_effects':['Three recorded short API/TLS transitions with no observed active claims; interrupted-request count UNKNOWN',
           'Worker changed to117 via existing native package path; no direct Windows access',
           'Report bundle replaced under cooperative existing locks, not atomic filesystem directory swap',
           'Scoped smoke permits bounded SQLite SHM coordination cache; no logical database/WAL writes, no protected outcome read, no report seal/send'],
        'rollback':'Retained exact preimages; isolated behavior recovery for Hub/API/report; actual native117-to116 update/replay in isolation. No production downgrade or ledger restore; old defect restored is not healthy execution.',
        'acceptance':{'qualified_review_claimed':False,'canonical_consumed':False,
           'existing_registry_discovery_is_not_agent_receive':True,
           'ingress_gap':'No already-authorized Codex-callable native Hermes successor ingress proved. Existing QQ native route historically real; no fake Owner event, signer invocation or stopped session restart.'},
        'remaining':['Qualified Hermes target-bound independent verdict and canonical consumption',
           'After that verdict: original allocation exact expiry/consumption/runtime-repair carryforward governance check',
           'Next natural report seal/delivery receipt',
           'Hub unattended Google long-term auth absent at fresh preflight; session upload and Mac mirror independently evidenced after freeze'],
        'known_unrepaired_critical_in_scoped_build':[],
        'open_high':['End-to-end economic continuation remains gated by qualified review and lawful grant carryforward; not a newly proven execution defect'],
        'artifact_custody_mapping':{'local_prefix':str(B),'Hub_prefix':REMOTE,
           'semantics':'Byte-preserving mapping; embedded local paths in historical receipts are custody references, not Hub execution commands.'},
        'evidence':evidence,
    }
    p=save('delivery-facts.json',facts)
    assert p.stat().st_size < 52000, 'Keep the existing knowledge consumer bounded'
    # Stage finite scope only. Preserve original histories and do not traverse symlinked fixtures.
    exclusions={'__pycache__','knowledge-preimage','knowledge-adapter','cloud-delivery','frozen'}
    stages=[p for p in B.rglob('*') if p.is_file() and not p.is_symlink()
            and not (set(p.relative_to(B).parts)&exclusions)]
    stages += [B/'knowledge-adapter/DELIVERY.json']
    save('verification/freeze-input-stage.json',stage_files(stages))
    result=run("import json,subprocess,sys\np=subprocess.run([sys.executable,'-B',"+repr(REMOTE+'/freeze_delivery.py')+"],capture_output=True,text=True,timeout=100)\nprint(json.dumps({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}))",120)
    save('freeze-transport.json',result)
    assert result['returncode']==0,result
    receipt=json.loads(result['stdout']);save('frozen-receipt.json',receipt)
    data=run("from pathlib import Path\nimport json\nB=Path("+repr(REMOTE)+")\nprint(json.dumps({n:(B/'frozen'/n).read_text() for n in ('delivery-manifest.json','delivery-facts.json','DELIVERY.md','ACCEPTANCE-DELTA.md')}))",45)
    for name,text in data.items():
        target=B/'frozen'/name;target.parent.mkdir(exist_ok=True)
        if target.exists():assert target.read_text()==text
        else:
            with target.open('x') as out:out.write(text)
    assert sha(B/'frozen/delivery-manifest.json')==receipt['manifest']['sha256']
    assert sha(B/'frozen/delivery-facts.json')==receipt['delivery']['sha256']==sha(p)
    print(json.dumps(receipt,ensure_ascii=False))


if __name__=='__main__':
    main()
