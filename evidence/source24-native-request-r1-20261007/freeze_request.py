"""Unsigned concrete request and complete source/target indices. No submission."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

R=Path(__file__).resolve().parent
B=Path('/workspace/source24-pr4-offline')
P='candidates/g1g2/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12'
C=B/P/'transport-qualified-r2/policy-reference-r1'
PAYLOAD='3de8b2fcacb2e008895768da3f9c45486c646ec8'
META='1a917ce00f1ee6c75b7a7a8745543df16bae5e97'

def sha(raw):return hashlib.sha256(raw).hexdigest()
def emit(name,value):(R/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n')
def ref(path):
    raw=path.read_bytes();return dict(path=str(path.relative_to(B)),size_bytes=len(raw),sha256=sha(raw))

def main():
    manifest=json.loads((C/'delivery-manifest.json').read_text())
    assert manifest['commit']==PAYLOAD
    assert sha((C/'delivery-manifest.json').read_bytes())=='871d61c1b017184166ea322c19640b00fd7db2191a349f0b09570d88d7b2c005'
    for row in manifest['files']:
        raw=(B/row['path']).read_bytes();assert len(raw)==row['size_bytes'] and sha(raw)==row['sha256']
    definition=json.loads((C/'qualification-migration-definition.json').read_text())
    scope=json.loads((C/'review/scope.json').read_text())
    old=json.loads((B/P/'transport-qualified-r1/review-v2/consumer_migration_scope.json').read_text())
    assert sha((B/P/'transport-qualified-r1/review-v2/consumer_migration_scope.json').read_bytes())=='f4e029c922dccd9ecda4c3bdf95d4ceef31d98ce07be7c77326fa9611f6b42d3'
    assert len(scope['replacement_source_pins'])==24
    changed=[n for n,h in scope['replacement_source_pins'].items() if old['replacement_source_pins'][n]!=h]
    assert changed==['research_supply_migration.py']
    closure=[]
    for name,pin in scope['replacement_source_pins'].items():
        choices=[C/'candidate'/name,B/P/'transport-qualified-r1/candidate'/name,
            B/P/'offline-loader-20261003/source60-code'/name,B/'runtime/hub'/name,
            Path('/workspace/quant-fabric/runtime/hub')/name]
        source=next(f for f in choices if f.is_file() and sha(f.read_bytes())==pin)
        repo_root=B if source.is_relative_to(B) else Path('/workspace/quant-fabric')
        source_commit=PAYLOAD if source==C/'candidate'/name else 'd5e08e5b955f826832a003f811de78d41965a128' if source.is_relative_to(B/P/'transport-qualified-r1') else '0f4bb4991c6fb7bdadae44a9f6baa8681ef70c06' if repo_root==B else 'd2c32a38ead77a7671b15984ce6178fd3017841a'
        # Local exact read is established. Sources at latest branch are references
        # for already exported history; do not falsely label fresh remote reads.
        closure.append(dict(installed_target='10_scripts/'+name,sha256=pin,size_bytes=source.stat().st_size,
            repo_path=str(source.relative_to(repo_root)),source_commit=source_commit,
            verification='EXACT_LOCAL_RETAINED_BYTES; historical Git identity referenced; not fresh installed read'))
    target=dict(schema='quant-fabric/source24-unsigned-review-target/1',
        status='UNSIGNED_FIXED_REVIEW_INPUT_NOT_RUNTIME_ACCEPTANCE',repository='aba415319ming/quant-fabric',repository_id=1400728485,
        original_payload_commit=PAYLOAD,original_metadata_commit=META,original_tree=manifest['tree'],
        original_engineering_manifest=ref(C/'delivery-manifest.json'),original_payload_members=manifest['files'],
        original_payload_total_bytes=manifest['total_bytes'],source24=closure,
        scope=ref(C/'review/scope.json'),descriptors=[ref(C/'review'/f) for f in ('consumer_version.json','proposal_interface.json','material_contract.json')],
        qualification_migration=ref(C/'qualification-migration-definition.json'),
        accepted_parent_wrapper=definition['parent_installed_migration'],accepted_parent_scope=definition['parent_scope'],
        accepted_parent_source_sha256='4732b76090c0abd08818ce9397d81905ba4cc1b004957e95d92ea1048cdd40eb',
        unique_loader_reuse=definition['unique_loader_reuse'],
        adoption_edges=definition['required_cas_edges'],stage_requirements=definition['required_real_inputs_by_stage'],
        future_signed_wrapper=None,future_registry_event=None,future_launcher_CAS_plan=None,
        launcher_CAS_plan='Required only for actual adoption; all four launchers and their exact preimages must be fixed by onsite integrator before write',
        production_replay='NOT_RUN_NO_ACCEPTED_V4_SCOPE',production_execution=False,
        complete_review_target='All ten frozen payload members, 24 sources, exact scope, three descriptors and qualification definition; final signed adoption artifacts are not invented')
    emit('target-manifest.unsigned.json',target)
    fee=dict(schema='quant-fabric/owner-single-governance-fee-source/1',status='DIRECT_OWNER_APPROVAL_FOR_SPECIFIC_PROPOSAL_FORWARDED_BY_ORIGINAL_COORDINATOR',
        original_coordinator_thread='01a0f1a4-492a-7010-a3dd-900d27fb90f7',
        proposal_message_id='Sentinel_2c7027180a348191aa7e850c7965be35',proposal_at='2026-10-06T17:59:15.032429Z',
        approval_message_id='Sentinel_0dd045ae9c8881918ef82bdeeb4eb9c2',approval_at='2026-10-06T19:47:52Z',
        approval_verbatim='收到。≤3元提案继续待答，批准，有别的批准的都授权',
        scoped_terms=dict(payer='Original Hub/Hermes existing DeepSeek account balance',provider='DeepSeek official',model='deepseek-flash',
            currency='CNY',maximum_total='3.00',maximum_physical_requests=1,retries=0,subscription=False,recharge=False,
            purpose='Source24 fixed target acceptance and finite research resource applicability governance only',
            expires_at='2026-10-07T04:00:00Z',wait_seconds=150,withdrawable_before_start=True),
        billing='Stopping waiting does not cancel remote billing; UNKNOWN intent/output/cost never reset or refunded',
        native_transcript_independently_fetched=False,hermes_decision=False,signature=False,
        no_trade_or_research_dispatch_permission=True,entry_cumulative_cap_qualification_required=True)
    emit('owner-fee-source.json',fee)
    key='source24-policy-reference-r1-fa115249-owner-0dd045ae9c8881918ef82bdeeb4eb9c2'
    request=dict(schema='quant-fabric/source24-governance-native-request/1',request_id=key,
        original_task_id='01a0fea2-92db-7268-a6ac-326d6661102f',mission='CODEX-QUANT-ROOT-ASCENT-20260909',batch='g1g2-ascent-20260926',
        action='Compare exact fa115249 policy-reference-r1 source and complete fixed target against accepted f65722 migration wrapper. Return APPLICABLE_EXISTING_ACCEPTANCE, REQUIRES_NEW_ACCEPTANCE, or REJECT with reasons and separate Source24 runtime/research conditions.',
        target_manifest=dict(path='target-manifest.unsigned.json',sha256=sha((R/'target-manifest.unsigned.json').read_bytes())),
        candidate_source=definition['candidate_source'],accepted_wrapper=definition['parent_installed_migration'],
        engineering_finding=dict(classification='REQUIRES_NEW_ACCEPTANCE_FOR_CHANGED_HASH_SCOPE',authority='UNSIGNED_BUILDER_ANALYSIS_NOT_HERMES_DECISION',
            evidence='Original accepted scope binds 4732b760; candidate binds fa115249 and changes all referencing descriptor hashes. Old accepted wrapper cannot be treated as accepting these new bytes.'),
        questions=['Can original authorized deterministic verification issue an applicable decision without a new model?',
            'Does any original signed acceptance apply to this exact new scope? If not, require the original independent Hermes acceptance, never reuse old signature.',
            'Which real remaining finite research resource records, current policy and runtime gates apply after acceptance? Policy validity is not remaining balance or002 release.'],
        fee_source=dict(path='owner-fee-source.json',sha256=sha((R/'owner-fee-source.json').read_bytes())),
        optional_model_contract=dict(physical_requests=1,retries=0,maximum_total_cny='3.00',expires_at='2026-10-07T04:00:00Z',wait_seconds=150,
            max_complete_request_body_bytes=131072,max_output_tokens=8192,input_context_tokens_ceiling=1000000,
            complete_final_body='Original BudgetGuard validates final HTTPX body, route, model, tools=[] and marker. Source collection occurs before send; no followup/summary/continuation allowed.',
            original_guard=dict(source_commit='3450ee1d7211e929a682fc96ac7281a8babc966f',repo_path='evidence/governance-migration-20261005-r1/outbound_budget.py',sha256='952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903'),
            guard_limit='Per-process sent counter is not global Owner-grant consumption. Original single exclusive durable intent/cap must be validated before start; UNKNOWN stays spent. No old research resource or two spent probes reused.',
            price_source='https://api-docs.deepseek.com/zh-cn/quick_start/pricing/',price_read_in_this_turn=True,price_receipt_recorded_utc=datetime.now(timezone.utc).isoformat(),
            conservative_peak_rates_cny_per_million=dict(input_cache_miss='2',output='8'),
            conditional_maximum='1,000,000*2/1,000,000 + 8192*8/1,000,000 = 2.065536 CNY only if official model context and max_tokens cover all charged input/output; qualify before send',
            output_cap_complete_provider_semantics='NOT_VERIFIED_IN_THIS_CLOUD; thinking-mode documentation fetch timed out; not silently inferred',
            actual_cash_cost=None),
        terminal_contract=dict(require_complete_decision_json=True,sdk_completed=True,sdk_failed=False,
            independent_provider_finish_reason='stop',actual_turn_reason=['text_response(finish_reason=stop)','completed','end_turn','stop'],
            reject=['length','max_iterations_reached','timeout','interrupted','incomplete','tool_call_or_missing_provider_stop'],
            signed_acceptance='Separate real original consumer, never generated by Builder'),
        start_state='REQUEST_PREPARED_NOT_SUBMITTED',dispatch_qualified=False,financial_amount_approved=True,
        execution_readiness='HELD_ORIGINAL_ENTRY_CUMULATIVE_CAP_AND_CHARGED_OUTPUT_SEMANTICS_NOT_VERIFIED',
        constructed_before_own_future_receipt=True,provider_worker_calls=0,production_execution=False,request002_released=False)
    emit('governance-request.json',request)
    body='Source24 specific governance request; original Mission continuation, not a new engineering task.\n\n'+json.dumps(request,ensure_ascii=False,sort_keys=True,indent=2)+'\n\nRead exact target-manifest.unsigned.json and all original fixed member references. Return an actual applicable governance result using original authority. Do not equate this kanban card, Owner fee approval, technical GO, or Builder finding with signed acceptance. Keep blocked until original authority handles it safely; no default chat worker or auto-unblock.\n'
    (R/'native-task-body.md').write_text(body)
    emit('native-entry-contract.json',dict(schema='quant-fabric/source24-existing-native-task-entry/1',
        native_repository='NousResearch/hermes-agent',native_commit='f97608f178d1ffeca59860195ab7da295f7c8e5f',
        source_index='native-source-index.json',native_mechanism='Existing Hermes Kanban card in original existing board; no new board, queue, scheduler, Worker or claim backend',
        argv_tail=['kanban','create','Source24 policy-reference-r1 applicability review','--initial-status','blocked','--workspace','scratch','--max-runtime','150s','--max-retries','1','--idempotency-key',key,'--body-file','<actual received native-task-body.md path>','--json'],
        actual_entry_and_home='Original Hub/Hermes current role entry and existing board selected by original coordinator; never guess path/profile or create missing board',
        invocation='Only original coordinator with current Hub write authority can execute after verifying installed exact source and original existing board. Cloud has no callable Hub/Hermes submit tool.',
        no_assignee_override=True,no_goal_judge=True,no_model_dispatch=True,
        guardrails=['Verify installed kanban CLI/db/graph/parser match exact sources before mutate',
            'Original existing board DB schema must already be present; default connect can migrate DB, so no unqualified CLI boot',
            'Check same idempotency key under original single-writer lease; upstream create key lookup is before transaction and is not globally race safe',
            'Persist original native task id/status/body/idempotency key and blocked event; then native show TASK_ID --json reads result/events/runs',
            'Expect BLOCKED, no run/no PID/no Provider. UNKNOWN create result: read same key, never blindly replay create.',
            'Do not unblock/promote/claim/default chat: those can start unbounded model work. Actual decision remains original Hermes/Registry consumer; task card alone is not governance acceptance.'],
        claims_and_results='Original claim_task ready->running CAS plus task_runs. Original task show returns task/events/runs/latest_summary; complete(goal-mode) may judge via model and is not selected.',
        required_bounded_onsite_check=['actual existing entry/home/current board DB path and schema identity, no secret values',
            'installed exact kanban.py/db.py/db_graph.py/parser.py identities plus current source-supported native path availability',
            'original role can perform held registration; actual receipt/status and original applicable decision consumer'],
        actual_submission='NOT_PERFORMED_NO_HUB_NATIVE_TOOL',actual_business_claim='NOT_PERFORMED',actual_hermes_result='NOT_RECEIVED',
        engineering_fixture_cases='native-mechanism-verification.json; selected original functions only, not installed native execution'))
    emit('mechanism-question.json',dict(schema='quant-fabric/source24-mechanism-candidate/1',status='UNACCEPTED_CANDIDATE_FOR_ORIGINAL_CONSUMER',
        contract=dict(path='execution-contract.json',sha256=sha((R/'execution-contract.json').read_bytes())),
        source_question='Can a closing derivatives/mark basis, confirmed by lagged futures-price reversal, distinguish converging imbalance from persistent relative-value dislocation?',
        mechanism='Long when prior futures/mark basis is negative but rising toward zero and prior futures return is positive; symmetric short for positive basis declining toward zero with negative futures return; enter only fresh conjunctions.',
        material_role='REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION',sample_class='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
        relation_to_parent='Same basis family; adds a causal compression/price-confirmation relation. It is not an independent mechanism, renamed window variant or evidence of edge.',
        old_parent_source_sha256='ce3fe7fda3092591baa1b704ab4c764e46f2d6996f3ece70f14545af05af45a6',
        old_parent_template_lineage='mechanism_c455219decb555dbfe27',actual_original_request_parent_trial=None,
        formal_followup_envelope='NOT_CONSTRUCTED: old context is parentless; original consumer must establish applicable parent/source relation before labeling MECHANISM_IMPROVEMENT. Do not substitute template label for canonical parent trial.',
        novelty_inventory='Full consumed history not supplied; no semantic novelty credit claimed',
        thresholds='Only zero polarity and inherited request skeleton risk -0.05/ROI0.05; no sample fitting or parameter search',
        falsifiers=['Nonfinite/zero mark must not create entries',
            'Current/future price changes must not change earlier/current lagged signals',
            'If compression-and-price confirmation does not improve a fixed exposed development comparison after both-side fees/slippage and actual funding, reject incremental economic value; full authorized evaluation NOT_RUN'],
        actual_consumption='Complete original strict validator, original feature-scope validator, conservative feasibility, renderer and six exact generated dataframe methods actually used',
        preview_limit='48+48 only. Raw five long/zero short triggers are diagnostic; startup240 leaves zero eligible rows in preview. No Worker, full9984 history, OOS, PnL or funding evaluation.',
        downstream='Original Source24 research consumer receives this candidate as unaccepted material after applicable version acceptance/resource/runtime gates, no request001 regeneration or002 release',
        production_execution=False,financial_admission='HELD',provider_worker_calls=0))
    print(json.dumps(dict(status='FIXED_UNSIGNED_REQUEST_READY',original_files_verified=len(manifest['files']),source24=len(closure),body_bytes=len(body.encode()),submission='NOT_PERFORMED')))

if __name__=='__main__':main()
