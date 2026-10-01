"""Recompute governance identities only, never research cashflows or authority."""
import copy
import hashlib
import json
from datetime import datetime
from pathlib import Path

B=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
canonical=lambda o:json.dumps(o,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode()
digest=lambda o:sha(canonical(o))
load=lambda n:json.loads((B/n).read_bytes())
p0=load('fresh-authority-receipts.json')
follow=load('followed-receipts.json')
native=load('native-metadata.json')
intake=load('native-intake-refs.json')
owner=load('owner-intake-originals.json')
files={r['path']:r for x in [p0,follow] for r in x['files']}
root='/opt/quant-fabric'
program_base=root+'/11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w116/'
doc=lambda n:json.loads(files[program_base+n]['text'])
program,task,allocation,reopen=[doc(n) for n in ['program.json','task-template.json','allocation.json','reopen.json']]
checks=[]
def check(name,condition):
    if not condition:raise AssertionError(name)
    checks.append({'check':name,'result':'PASS'})
for path,row in files.items():
    check('captured_bytes:'+path,sha(row['text'].encode())==row['sha256'] and len(row['text'].encode())==row['bytes'])
for name in ['paired_economic_execution_20260913_R1.json','defect_package_paired_preflight_20260913_R1.json','funnel_economic_evidence_velocity_20260913_R1.json']:
    check('incident_original:'+name,sha((B.parent/'originals'/name).read_bytes())==files[root+'/04_reports/'+name]['sha256'])
check('program_preimage_matches_fresh',sha((B.parent/'preimage'/Path(program_base).relative_to(root)/'program.json').read_bytes())==files[program_base+'program.json']['sha256'])
check('task_template_pin',files[program_base+'task-template.json']['sha256']==program['trials'][0]['task_payload_sha256'])
check('owner_grant_chain',files[program_base+'OWNER_GRANT.txt']['sha256']==program['owner_allocation']['sha256']==allocation['owner_grant_sha256'])
for name in ['allocation','reopen']:
    check(name+'_program_pin',files[program_base+name+'.json']['sha256']==program['paired_governance'][name]['sha256'])
    check(name+'_task_pin',files[program_base+name+'.json']['sha256']==task['params']['paired_execution_contract'][name+'_sha256'])
check('reopen_source_pin',files[reopen['source_receipt']['path']]['sha256']==reopen['source_receipt']['sha256'])
p=task['params'];c=p['paired_execution_contract']
intent={'program_id':program['program_id'],'task_id':task['task_id'],'task_type':task['task_type'],
        'target_node':task['target_node'],'input':p['paired_input'],
        'research_semantic_sha256':p['research_semantic_sha256'],
        'execution':{k:v for k,v in c.items() if k not in {'allocation_sha256','reopen_sha256'}},
        'worker_identity':p['require_cashflow_worker_identity']}
check('exact_execution_intent',digest(intent)==allocation['execution_intent_sha256']==reopen['execution_intent_sha256'])
check('semantic_identity',digest(program['trials'][0]['research_identity'])==p['research_semantic_sha256']==reopen['research_semantic_sha256'])
counterfactual=copy.deepcopy(intent);counterfactual['worker_identity']['version']='1.1.23.117'
check('runtime_version_alone_changes_bound_intent',digest(counterfactual)!=digest(intent))
observed=datetime.fromisoformat(follow['ended_at'])
check('allocation_current_at_canonical_read',datetime.fromisoformat(allocation['granted_at'])<=observed<datetime.fromisoformat(allocation['expires_at']))
check('reopen_current_at_canonical_read',datetime.fromisoformat(reopen['decided_at'])<=observed<datetime.fromisoformat(reopen['expires_at']))
check('all_limits_unchanged',allocation['allocation']==1 and allocation['automatic_retries']==0 and allocation['max_task_seconds']==1800 and allocation['worker_concurrency']==1 and allocation['model_calls']==0 and allocation['new_external_paid_spend']==0 and allocation['real_funds'] is False)
tasks=[r['record'] for r in follow['all_history_scoped_tasks']]
ours=[t for t in tasks if t.get('params',{}).get('research_program_id')==program['program_id']]
claims={t['claim_id'] for t in ours if t.get('claim_id')}
check('single_original_task',len({t['task_id'] for t in ours})==1)
check('single_original_claim',len(claims)==1)
check('terminal_failure_preserved',ours[-1]['status']=='failed' and ours[-1]['_v8_commit_seq']==3333)
check('program_params_immutable',all(t['params']==ours[0]['params'] for t in ours))
check('task_program_semantic_hash',all(t['params']['research_program_sha256']==digest(program) for t in ours))
results=[r for r in follow['exact_results_evidence'] if r['ledger']=='results.jsonl']
evidence=[r for r in follow['exact_results_evidence'] if r['ledger']=='evidence_index.jsonl']
check('two_distinct_nonexecution_results',len(results)==2 and all(r['record']['details']['engine_started'] is False for r in results))
check('authenticated_result_binding',all(r['record']['producer_attestation']['authenticated_scope']=='node_bound' and r['record']['producer_attestation']['runtime_identity_match'] is True and not r['record']['producer_attestation']['conflicts'] for r in results))
check('no_indexed_paired_economic_receipt',len(evidence)==0)
check('no_projected_settlement',json.loads(files[root+'/14_ledgers/research_program_state.json']['text'])['programs'][0]['evidence']=={})
registry=p0['registry']['rows'];accepted=next(r for r in registry if r.get('canonical_accepted') is True)
acceptance=json.loads(files[accepted['acceptance_evidence_path']]['text'])
check('prior_acceptance_hash',files[accepted['acceptance_evidence_path']]['sha256']==accepted['acceptance_evidence_sha256'])
check('prior_acceptance_scope_identity',all(acceptance[k]==accepted[k] for k in ['delivery_id','delivery_identity','manifest_sha256','active_root_sha256']))
check('prior_acceptance_refs_match',all(r['match'] for r in native['snapshot_checks']))
check('prior_acceptance_consumed',follow['registry_ledger']['matching_rows'][-1]['record']['event_id']==accepted['event_id'])
check('rejected_acceptance_preserved',any(r['record'].get('event_type')=='ACCEPTANCE_CONTRACT_REJECTED' for r in follow['registry_ledger']['matching_rows']))
check('native_qq_receiver_exists',intake['receiver_session']['source']=='qqbot')
ids={r['id']:r for r in intake['messages']}
check('same_owner_request_not_two_grants',ids[92626]['sha256']==ids[92726]['sha256'] and ids[92626]['platform_message_id_sha256']==ids[92726]['platform_message_id_sha256'])
check('owner_original_request_hash',owner['records'][1]['sha256']==ids[92626]['sha256'])
check('new_successor_intake_not_observed',not any('live-preflight-20260913' in r['matching_identities'] or 'QF-DEFECT-PAIRED-LIVE-PREFLIGHT-20260913' in r['matching_identities'] for r in native['user_intake_matches']))

review={
 'schema':'bounded_governance_review_v1','mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
 'continuation':'live-preflight-20260913','status':'READ_ONLY_GOVERNANCE_FINDINGS_READY_FOR_MAIN',
 'fact_cutoffs':{'authority_capture':p0['ended_at'],'canonical_head':follow['canonical_head'],'canonical_read':follow['ended_at'],'native_metadata':intake['at'],'owner_request_read':owner['at']},
 'authority':{'owner_grant_sha256':allocation['owner_grant_sha256'],'owner_native_request':{'database':owner['database'],'message_ids':[92626,92726],'same_request_sha256':ids[92626]['sha256'],'same_platform_message':True},
  'allocation':allocation,'reopen':reopen,'program_sha256':files[program_base+'program.json']['sha256'],
  'program_expires_at':program['expires_at'],'effective_expiry':min(allocation['expires_at'],reopen['expires_at'],program['expires_at']),
  'effective_expiry_bjt':'2026-09-14T17:33:19.772324+08:00',
  'raw_owner_grant_preserved':True,'revocation_or_new_allocation_performed':False},
 'identity':{'bound_intent':intent,'recomputed_intent_sha256':digest(intent),'runtime_only_example_intent_sha256':digest(counterfactual),
  'counterfactual_is_valid_worker117_task':False,'note':'Changing only version is a local hash-sensitivity check, not an allocation, payload, valid runtime identity or authorization.',
  'binds_exact_worker116':True,'binds_exact_task_id':True,'binds_program_id':True,'binds_engine_and_input_and_cost_schedule_lineage':True},
 'nonconsumption':{'economic_engine_runs_observed':0,'source':'Authenticated Worker results commits 3333 and 3337 both report engine_started=false; 3337 is maintenance-only.',
  'canonical_execution_claims':1,'canonical_economic_settlement_receipts':0,'canonical_evidence_index_rows':0,
  'current_projection':'RESULT_RECOVERY_EXHAUSTED','raw_grant_units':1,'automatically_runnable_units':0,
  'legally_remaining_units_after_governance':None,'reason':'No economic result or settlement exists, but current one-shot controller locks a claimed terminal slot and requires a qualified governed disposition before another execution. Absence of settlement does not grant retry authority.',
  'metering_limits':'Original generic result has no complete execution_attempts/computing-marker receipt. Do not inflate authenticated engine_started=false into independently observed local filesystem proof. Main live-preflight work owns this stronger check.',
  'not_economic_reject_or_zero_trade':True,'no_new_economic_attempts_by_sidecar':True},
 'existing_continuation_capability':{'exact116_task':'Terminal original; same task cannot be silently reused.',
  'runtime_only_worker117':'Existing authorize() binds Worker identity into intent; changing it breaks allocation/reopen intent hashes.',
  'same_allocation_new_program':'Current paired_program_runtime returns ALLOCATION_ALREADY_USED if canonical tasks use allocation under another program.',
  'in_place_program_edit':'select_existing rejects program_mutation_after_admission; original_context also binds original parameters.',
  'automatic_transport_retry':'Explicitly disallowed by paired authorize: no transport_retry_policy or engineering_predecessors; ordinary non-paired retry helpers cannot be borrowed implicitly.',
  'available_existing_route':'Qualified Hermes governance -> controlled program registration -> existing observer_candidate_bridge -> atomic safe_task_ingestion -> claim-time checks; no new scheduler/canonical.',
  'existing_runtime_migration_API_proven':False,
  'continuation_candidate_only':['After independent acceptance of the exact repaired frozen target, qualified Hermes determines whether the authenticated pre-engine failure left this original ONE execution unexpended under the original grant.',
   'If applicable, record append-only runtime-repair continuation bound to original Owner request/allocation, old task/claim/failure, old and accepted new runtime/intent, unchanged input/engine/economic semantics and original expiry/limits. Preserve original grant and failure; no second budget.',
   'The existing governed registration/admission must explicitly understand and enforce such a continuation and prevent dual old/new execution or evidence counting. Current pinned implementation does not; Main must not merely edit allocation hashes or bypass ALLOCATION_ALREADY_USED.',
   'This is a conditional legal-governance candidate, not a minted migration receipt, instruction to change Authority, or unconditional claim no further Owner decision can be necessary.'],
  'stop_conditions':['No qualified acceptance bound to new frozen deployment','Unknown or contradictory economic start/custody, an unsettled original execution or another claim in flight','Original allocation/REOPEN expired, revoked, spent, or out of scope','Input/spec/schedule/cost/engine/research semantics changed, beyond runtime-only repair','No authorized governance disposition or supported admission path for same-allocation continuation','No exact native receiver/approval for the protected action required']},
 'prior_acceptance':{'artifact':accepted['acceptance_evidence_path'],'sha256':accepted['acceptance_evidence_sha256'],'delivery_identity':accepted['delivery_identity'],'manifest_sha256':accepted['manifest_sha256'],'registry_event':accepted['event_id'],'registry_recorded_at':accepted['recorded_at'],'decision':'ACCEPTED','scope':'Historical paired-readiness engineering target only; explicitly no economic allocation/execution/REOPEN.',
  'p0_p1_p2_manifest_hashes_checked':True,'signature_verification_by_this_sidecar':False,'reason':'Read existing signed artifact and consumed registry record; no signing key read or signer/verifier invocation.',
  'not_acceptance_of_live_preflight_worker117':True,'stale_report_caveat':'The 13:31 paired_execution_dispatch report says dry-run failed, but later canonical 3330/3332/3333 proves real admission/claim/failure. The earlier NOT_GRANTED report is superseded for current authority by the 13:30 native Owner request and 13:33 allocation.'},
 'native_receiver':{'actual_receiver':intake['receiver_session'],'prior_request_message':92582,'prior_request_sha256':ids[92582]['sha256'],'observed_receive_and_prior_verdict':True,
  'fresh_successor_delivery_received':False,'claim':'NOT_ESTABLISHED_IN_BOUNDED_OBSERVATION','codex_callable_native_ingress':'NOT_ESTABLISHED; existing authorized QQ inbound is real, but outbound hermes send/observer is not an agent request.',
  'approval_config':p0['approval_stanza'],'current_request_scoped_approval':'UNKNOWN; no live successor request/approval ID established; old approval not inherited.',
  'gateway_state_timestamp':p0['gateway']['state']['updated_at'],'gateway_state_caveat':'Read at capture time, self-report timestamp older. active_agents=0 is not fresh approval or universal historical absence proof.',
  'old_cli_sessions':'Ended/stopped; no resume, retry, marker deletion or native approval attempted.',
  'notification_job':'d786d873fc34: enabled no_agent; outbound notification plus registry ACK only.',
  'next_receiver':'Main integrates findings; exact accepted successor package to legitimate native Hermes receiver, with actual intake/claim recorded by that route. No speculative send performed.'},
 'raw_references':[{'path':p,'sha256':r['sha256'],'bytes':r['bytes'],'capture_container':'fresh-authority-receipts.json or followed-receipts.json'} for p,r in sorted(files.items())],
 'boundaries':{'production_writes':0,'allocation_writes':0,'revocations':0,'dispatches':0,'signature_operations':0,'model_calls':0,'native_approvals':0,'windows_access':0,'economic_calculations':0},
 'checks':{'passed':len(checks),'failed':0,'scope':'Deterministic accounting/identity/reference checks only, not independent acceptance or live Worker behavior'},
 'gaps':['No codepath currently proves authorized runtime-only carry-forward for a claimed terminal paired slot. Original grant remains intact; do not conflate this gap with a mandate to buy new budget.',
  'No current successor native intake/claim or request-specific approval; no Codex-callable authenticated native submit proved.',
  'No new local computing-marker evidence; no protected key or outcome read; no historical signature cryptography rerun.',
  'Observations have separate cutoff times; later Main deployment or governance changes require exact receipt refresh, not a whole-system audit.']}

def write_once(name,obj):
    raw=(json.dumps(obj,indent=2,ensure_ascii=False)+'\n').encode()
    p=B/name
    if p.exists():assert p.read_bytes()==raw,p
    else:
        with p.open('xb') as f:f.write(raw)
write_once('checks.json',{'scope':'local deterministic governance analysis; no production execution','checks':checks})
write_once('governance-review.json',review)
print(json.dumps({'checks':len(checks),'review_sha256':sha((B/'governance-review.json').read_bytes()),'effective_expiry':review['authority']['effective_expiry'],'intent':digest(intent),'canonical_head':follow['canonical_head']}))
