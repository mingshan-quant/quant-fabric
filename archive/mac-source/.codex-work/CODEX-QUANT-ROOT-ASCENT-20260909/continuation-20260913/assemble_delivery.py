"""Build a scoped evidence index from actual receipts; never grants acceptance."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
R=Path('/opt/quant-fabric')
D=R/'04_reports'/B.parent.name
C=D/B.name
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
read=lambda n:json.loads((B/n).read_bytes())

def save(name,data):
    raw=(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode()
    with (B/name).open('xb') as f:f.write(raw)

def main():
    runtime=read('runtime-final.json')
    inputs=read('research/preparation-successor/PREPARED-INPUT.json')
    interfaces=read('interfaces.json')
    events=read('Hermes-model-events.json')
    at=runtime['at']
    facts={
      'mission':B.parent.name,'continuation':'QF-20260913-INTEGRATED-R1-VERIFICATION-CAPACITY-CONTINUATION',
      'at':at,'assembled_at':datetime.now(timezone.utc).isoformat(),
      'status':'SCOPED_BUILDER_DELIVERY_WITH_UNFINISHED_OBLIGATIONS',
      'whole_mission_complete':False,'independent_acceptance':False,'canonical_acceptance':False,
      'authority':{'root_pointer_sha256':runtime['root_pointer_sha256'],
                   'root':'V9-R1','trading_capital_credentials_promotions_changed':False,
                   'signing_key_accessed':False,'new_native_approval_started':False},
      'intake_reconciliation':{'original_manifest_preserved':runtime['original_frozen_manifest_sha256'],
        'hermes_report':'/opt/quant-fabric/04_reports/integrated_ascent_accept_capacity_20260912_R1.json',
        'supported':'Actual intake and runtime observations retained',
        'not_supported':'Full independent behavior re-execution, signed scope decision and canonical acceptance receipt',
        'old_003_failure':'2026-09-12T06:29:06Z pre-model failure predates evening repair; not post-repair recurrence'},
      'sign_runtime_sha256':'c8983a54529fbf65b70ff7f5c97f73cc062350f72367c115da578158b631d7b0',
      'changes':[
        'Per-operator direction and escrow v2 identity; preserve sealed v1 behavior and terminal lineage',
        'Worker response type validation rejects malformed horizon/count/requirements before consumer use',
        'Read-only SYSTEM routing inspection using official non-booting composition and home resolver',
        'Scoped logrotate include/guard via existing daily scheduler; one proven synthetic-data reclamation',
        'Post-activation package reverse procedure reusing existing publisher, gate, CAS and updater'],
      'builder_evidence':{
        'producer_history_sign_schema_cases':94,'serialized_full_handler_cases':{'before':{'pass':7,'total':10},'after':{'pass':10,'total':10},'model_and_output_sinks':'inert'},
        'worker113_cases':52,'publication113_cases':33,
        'restored_hub_preimage_behavior_cases':11,'post_activation_recovery_isolated_cases':36,
        'rotation_cases':11,'natural_log_continuation_consumers':3,
        'actual_hub_recovery_gate':read('live-recovery-dry-run.json')['result']['status'],
        'production_windows_rollback':'NOT_RUN','independent_tests':'PENDING_QUALIFIED_ACCEPTOR',
        'test_counts_not_additive':'Suites overlap; not economic evidence or independent acceptance'},
      'runtime_continuity':{'API':runtime['API_health'],'Hermes_service':runtime['Hermes_service'],
        'jobs':runtime['jobs'],'natural_producer_readback':'operational-readback.json',
        'economic_lineage_not_reopened':True,'no_new_scheduler':True,'no_new_canonical':True},
      'hub_model_and_runtime':{'installed_loaded':'Hermes Agent 0.21.2',
        'official_tag':'v2026.9.11','official_commit':'939e45c91d751fadd94dcd1b873ac3cb44846213',
        'version_action':'KEEP_CURRENT_NO_REINSTALL','model':'deepseek-flash','provider':'deepseek',
        'actual_prior_request_events':len(events['events']),'last_observed_request':events['events'][-1],
        'new_builder_model_calls':0,'evidence':'Hermes-model-events.json',
        'scope':'provider/request observation, not model weights attestation; not Windows routing proof'},
      'worker_observation':{'runtime':runtime['worker'],'version':runtime['worker']['worker_version'],
        'path':'formal Hub package/task/claim/result/evidence; no direct Windows access',
        'SYSTEM':'S-1-5-18 verified by actual 113 diagnostic',
        'effective_model':'UNKNOWN','loaded_model':'NOT_BOOTED_BY_DIAGNOSTIC',
        'new_request':'NONE','returned_model':'NONE',
        'routing_probe':'failed before resolution at MATCHING_NODE_AND_DSH_PACKAGE_REQUIRED',
        'evidence':'routing-repair-first.json','failure_not_dsh_absence':True},
      'research_preparation':{
        'status':inputs['status'],'entry':str(C/'research/preparation-successor/PREPARED-INPUT.json'),
        'entry_sha256':sha(B/'research/preparation-successor/PREPARED-INPUT.json'),
        'fixed_events':inputs['fixed_event_count'],'components':len(inputs['components']),
        'window':inputs['window'],'source_and_costs_unchanged':True,
        'data_ready':True,'exact_executor_ready':False,'admitted':False,'dispatched':False,
        'budget':'NOT_GRANTED; no global no-budget assertion',
        'necessary_remaining_engineering':inputs['remaining_engineering'],
        'necessary_remaining_governance':inputs['remaining_governance'],
        'scope':'Evaluator calibration, not a new independent mechanism',
        'actual_source_requests':inputs['source_custody'],
        'not_only_budget_missing':True},
      'economics':{'new_development_results':0,'new_independent_positive':0,'new_independent_negative':0,
        'new_boundary_results':0,'new_economic_executions':0,'new_model_requests':0,
        'historical_14_trade_replay_counted_as_new':False,'economic_gate_changed':False,
        'paid_external_services_added':False,'execution_budget_granted':False},
      'capacity':{'gross_removed_allocated_bytes':100773888,
        'scoped_net_allocated_bytes':98332672,'conservative_scoped_net_bytes':98328576,
        'scope':'capacity branch, including its outputs/config/log growth; not full Mission or whole-mount net',
        'whole_mount_available_bytes_at_cutoff':runtime['filesystem']['available_bytes'],
        'historical_617_7_MiB':'not credited again; gzip content verified, concurrent tail-loss and precise old net UNKNOWN',
        'hardlink_doublecount_explained_bytes':622206976,
        'retention':'3 diagnostic cron logs, daily rotate14/maxsize16MiB/delaycompress; existing scheduler; size checked only when scheduled',
        'natural_daily_expiry':'NOT_ELAPSED','remaining_environments':'retained for current recomputation/rollback consumers',
        'ledger_truncation':False,'production_db_rewind':False,'remote_independent_backup_claimed':False,
        'manifest':str(C/'capacity/capacity-manifest.json')},
      'publication':{'source_received':True,'source_Google_full_readback':True,
        'source_Google_id':'1TlhgONo-fsZk7xAs_N8fNC02BmFmH1-Q',
        'new_package_and_summary':'separate final-publication-receipt.json after freeze',
        'unattended_Google':interfaces['Google_preflight'],'Mac':'separate actual target readback after current Hub projection'},
      'open_obligations':[
        {'id':'QUALIFIED_ACCEPTANCE','receiver':'existing Hermes acceptance intake','state':'not claimed/signed/consumed at cutoff; no signer credentials acquired'},
        {'id':'WINDOWS_EFFECTIVE_ROUTING','receiver':'same-Mission Builder via formal Worker diagnostics','state':'SYSTEM proven, launcher/node/package matching unresolved; no model inferred'},
        {'id':'EXACT_PAIRED_EXECUTOR','receiver':'same-Mission engineering and Hermes research governance','state':'prepared inputs complete; exact execution/binding/metering integration remains'},
        {'id':'REOPEN_AND_ALLOCATION','receiver':'legitimate research governance / Owner','state':'not granted, not dispatch-ready; do not ask approval as if budget is the only missing prerequisite'},
        {'id':'GOOGLE_LONG_LIVED_ACCOUNT','receiver':'Owner Google account consent then existing native publisher','state':'Desktop client and offline grant absent at selected publisher; connector session works separately'},
        {'id':'NATURAL_WINDOWS_RECOVERY_AND_RETENTION','receiver':'existing worker/maintenance observers and qualified Acceptor','state':'isolated behavior and natural continuation proven; actual reverse activation/multi-day retention not run'}],
      'builder_errors_preserved':[
        'Initial 113 publisher/test templates retained 111 paths; failed before mutation; corrected 33-test rerun passed',
        'Initial nine public GETs omitted canonical guard; diagnostic history retained, subsequent nine guarded responses match',
        '112 and 113 routing probe failures preserved without attributing them to absent/broken model runtime'],
      'next_receiver':'Existing registry/Hermes; registry notification is not qualified reviewer execution',
      'owner_action':'No terminal or duplicate file relay requested. Specific account/approval/allocation obligations remain explicit, not NONE.',
    }
    save('delivery-facts.json',facts)
    names=['owner-continuation.txt','receipt.json','initial-p0.json','interfaces.json','Hermes-model-events.json',
      'google-source-readback.json','operational-readback.json','runtime-final.json',
      'sign-deployment.json','sign-restore-result.json','sign-restore-execution.json',
      'combined-runtime-receipt.json','combined-runtime/behavior-current/RESULTS.json',
      'integration/test-sign-results.json','integration/test_sign.py',
      'publication-tests.json','worker-publish.json','worker113-publish.json',
      'publication113-tests.json','publication113-tests-r2.json','worker113-dry-run.json','worker113-dry-run-r2.json','publication113-correction.json',
      'worker-repair/manifest.json','worker-repair/test-results.json',
      'routing-raw-evidence.json','routing-repair-first.json','routing-attestation-admission.json','routing-repaired-admission.json','worker-installation-gap.json',
      'capacity/capacity-manifest.json','capacity/CAPACITY_DELIVERY.md','capacity/accounting-receipt.json',
      'recovery/RECOVERY_MANIFEST.json','recovery/VERIFICATION.json','recovery/PROCEDURE.md','live-recovery-dry-run.json',
      'research/branch-manifest.json','research/budget-readiness.json','research/research-spec.json',
      'research/preparation-successor/PREPARED-INPUT.json','research/preparation-successor/successor-manifest.json',
      'research/preparation-successor/hub-readback.json','research/preparation-successor/guarded-public-fetch-receipt.json',
      'research/preparation-successor/public-fetch-receipt.json']
    refs=[{'path':str(C/n),'sha256':sha(B/n),'role':'BUILDER_EVIDENCE_NOT_INDEPENDENT_ACCEPTANCE'} for n in names]
    initial=read('initial-p0.json')
    original=str(R/'04_reports/integrated_ascent_accept_capacity_20260912_R1.json')
    refs.append({'path':original,'sha256':initial['files'][original]['sha256'],'role':'ORIGINAL_HERMES_INTAKE_NOT_SIGNED_ACCEPTANCE'})
    save('freeze-inputs.json',refs)
    print(json.dumps({'files':len(refs),'facts_sha256':sha(B/'delivery-facts.json')}))

if __name__=='__main__':main()
