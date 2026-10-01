"""Finalize local audit evidence only; never contact Hub or execute a strategy."""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(name):
    return json.loads((HERE/name).read_bytes())


def save(name, value):
    (HERE/name).write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True)+'\n')


def main():
    receipts = []
    for script, args, log in (
        ('recompute.py', ['recompute.py'], 'recompute.stdout.txt'),
        ('test_recompute.py', ['-m', 'unittest', '-v', 'test_recompute.py'], 'tests.stdout.txt'),
    ):
        command = [sys.executable, '-B', *args]
        before = sha((HERE/script).read_bytes())
        started = datetime.now(timezone.utc).isoformat()
        proc = subprocess.run(command, cwd=HERE, capture_output=True, timeout=60)
        output = proc.stdout+proc.stderr
        (HERE/log).write_bytes(output)
        assert sha((HERE/script).read_bytes()) == before, 'implementation changed during verification'
        receipts.append({'command':command, 'cwd':str(HERE), 'started_at':started,
                         'completed_at':datetime.now(timezone.utc).isoformat(),
                         'exit_code':proc.returncode, 'implementation_sha256':before,
                         'output':log, 'output_sha256':sha(output)})
        save('verification_receipt.json', {'scope':'OFFLINE_AUDIT_NOT_EXPLORATION',
             'commands':receipts, 'python_version':sys.version, 'new_experiments':0,
             'formal_acceptance':False})
        if proc.returncode:
            raise SystemExit(output.decode())
    assert b'Ran 24 tests' in output and b'\nOK\n' in output

    hub, auth, raw = load('hub_snapshot.json'), load('hub_authority.json'), load('raw_recompute.json')
    latest = {}
    for event in hub['canonical_task_events']:
        program = event.get('params.research_program_id') or ''
        if program.startswith('carry-cashflow-development-20260909-'):
            latest[event['task_id']] = event
    assert len(latest) == 6 and not hub['canonical_query_truncated']
    programs = [{'path':p['path'], 'pin':hub['files']['/opt/quant-fabric/'+p['path']],
                 'program_id':p['document']['program_id'], 'budget':p['document']['budget'],
                 'continuation_lineage':p['document'].get('continuation_lineage')}
                for p in hub['programs']]
    save('authority_model.json', {
        'status':'PROPOSAL_ONLY_NOT_ADMITTED', 'scope':'bounded explicit Root/registry/program ancestry/canonical task references',
        'source_snapshots':['hub_snapshot.json', 'hub_authority.json'],
        'owner_continuation_sha256':'76ba494de1d01d9165853792d454bce5e1468c6203ea2479d5fe5425603cbf65',
        'program_state_generated_at':hub['program_state']['generated_at'],
        'root_authority_excerpts':auth['root_authority_excerpts'],
        'ancestor_programs':auth['parent_chain'], 'registered_programs':programs,
        'canonical_charged_attempts':sorted(latest.values(), key=lambda x:x['commit_seq']),
        'charge_semantics':{
            'carry_lineage_charged_attempts':6, 'carry_lineage_cap':6, 'v9_allocation':1,
            'carry_lineage_unallocated_slots':0,
            'audit_recomputations_charged_as_new_explorations':0,
            'refunds':0, 'mission_remaining_budget':None,
            'mission_remaining_budget_status':'UNKNOWN_NOT_ZERO',
            'quantified_parent_allocation_receipt_found':False,
            'absence_scope':'only the explicitly linked v9-v4 ancestry, Root, current registry/state and bounded mission task events; not a global scan',
            'failed_attempt_is_not_always_pre_execution':True,
            'unique_completed_v7_v9_runs':2,
            'development_trades_are_not_independent_discoveries':True,
            'controller_max_1_to_8_is_validation_not_allocation':True},
        'authority_model':[
            'Root assigns Hub/Hermes canonical task, decision and risk authority; it does not contain mutable numeric remaining budgets.',
            'Owner continuation delegates research continuation within actual existing authority and requires preserving all old charges; it does not specify a fresh numeric grant.',
            'An authorized governor must identify a parent grant/delegation with available quota, then bind a debit/allocation to the new frozen comparison and canonical admission.',
            'Do not infer global budget zero; do not infer numeric capacity from broad HOW discretion, parser bounds, a new program name or an acceptance receipt.',
            'If the governor cannot supply an existing quantified allocation source, request exactly one additional charged attempt with the stated scope and cap from Owner.',
            'Acceptance/review, allocation, admission, worker execution and result consumption require separate evidence; this sidecar performs none of them.'],
        'existing_consumer':{
            'named_reviewer':hub['program_state']['programs'][0]['next_consumer'],
            'canonical_producer':hub['program_state']['task_owner'],
            'execution_path':'research_program_controller -> observer_candidate_bridge -> canonical task admission -> local-01 Worker/Freqtrade -> evidence_index_bnb_min_backtest_absorber -> research_program_state',
            'controller_path':'/opt/quant-fabric/10_scripts/research_program_controller.py',
            'absorber_path':'/opt/quant-fabric/10_scripts/evidence_index_bnb_min_backtest_absorber.py',
            'main_reported_cli':'Existing native environment resolver with explicit DeepSeek, normal approvals unchanged; prior default OpenRouter 401 corrected. Separate Hermes review underway.',
            'cli_classification':'MAIN_REPORTED_NOT_INDEPENDENTLY_INVOKED_BY_THIS_AUDIT',
            'latest_main_report':'Hermes session20260910_131759_45f9ff has not formally accepted; its temporary trade probe had fee-string concatenation and inconsistent matching labels/conditions. No numerical conclusion from that probe is used here.',
            'exact_proposal_receipt':None, 'exact_allocation_receipt':None, 'canonical_admission_receipt':None,
            'status':'REVIEW_AND_EXECUTION_PATH_IDENTIFIED_NEW_PROPOSAL_NOT_RECEIVED_OR_ADMITTED_BY_THIS_AUDIT',
            'absent_staged_entries':{p:v for p,v in hub['files'].items() if v.get('exists') is False and not p.endswith('research_evidence_absorber.py')},
            'absence_does_not_prove_cli_unavailable':True},
        'no_dispatch':True, 'new_authority_created':False, 'root_changed':False,
    })

    save('external_priors.json', {
        'classification':'SUPPORTING_EXTERNAL_PRIOR_NOT_LOCAL_RUNTIME_PROOF',
        'checked_date_utc':'2026-09-10', 'local_runtime_proof':False,
        'sources':[
            {'url':'https://www.freqtrade.io/en/stable/backtesting/#assumptions-made-by-backtesting',
             'title':'Freqtrade Backtesting',
             'relevance':'The fee parameter applies on entry and exit; profit calculations include fees. Backtest price-fill assumptions are simulator assumptions, not exchange-fill proof.',
             'evidence_kind':'Official stable documentation, opened in this audit; also verified by Main.'},
            {'url':'https://www.freqtrade.io/en/stable/leverage/#unavailable-funding-rates',
             'title':'Freqtrade Short / Leverage',
             'relevance':'Missing funding history limits reliable backtesting; substituted funding assumptions can make results inaccurate. This does not show that retained literal zero rates are missing.',
             'evidence_kind':'Official stable documentation, opened in this audit; also verified by Main.'}],
        'runtime_evidence_instead':'raw_recompute.json binds the actual task cost contract, strategy/member hashes, native rows and exact development funding/mark data.',
        'historical_funding_provenance':'Prior bounded official-archive comparison reused with hashes in reused_proofs.json; no fresh exchange data fetch.'})

    schedule = [{k:r[k] for k in ('open_timestamp','open_utc','amount_base','open_rate')}
                for r in raw['versions']['v7']['rows']]
    save('next_comparison.json', {
        'status':'PROPOSAL_ONLY_NOT_ADMITTED', 'new_task_created':False,
        'question':'On the already exposed development window, how much of the v7-short versus v9-long aggregate difference changes when the long control is restricted to the frozen v7 entry calendar, retaining the same risk, sizing and cost rules?',
        'comparison_choice':'ONE_CALENDAR_LOCKED_LONG_CONTROL',
        'reason':'Highest near-term information per feasible existing-worker execution: the current unmatched windows can reverse the apparent direction conclusion. Same-family tuning adds little with seven exposed trades; a hedged funding mechanism or new information/asset requires input and execution support not established here.',
        'not_claimed':'Not blind, OOS, pure direction causality, fitted beta, general no-opportunity proof, live profit or a new positive discovery.',
        'controls':[
            {'arm':'reused_v7_short', 'result_sha256':'1d5ea8291c3248107a34900bc40219abf8b9b89435f468a6e8e03f7106a83b0c', 'new_execution_charge':0},
            {'arm':'reused_v9_long_unrestricted_calendar', 'result_sha256':'b4095b7cf605748d9155fddbbbde9e51752d81e660201d2388dcf1ac94bba7a5', 'new_execution_charge':0}],
        'proposed_arm':{
            'direction':'long', 'allowed_entry_schedule':schedule,
            'schedule_origin':'Frozen retained v7 actual entry timestamps; exposed outcome-derived schedule, not a deployable signal.',
            'sizing':'Keep original 100 USDT requested stake, leverage 1 and original amount precision; compare actual quantity against each pinned reference and fail comparability if it differs. Do not force a favorable fill.',
            'hold_hours':168, 'stoploss':-0.1, 'timeframe':'1h', 'max_open_trades':1,
            'entry_signal_timing':'Implement the allowlist at the appropriate previous candle signal timestamp so the target native next-open fill time is the frozen entry time. Validate timestamps, not row positions.',
            'after_early_stop':'Remain flat until the next allowed calendar slot; do not shift the calendar or remove a slot.',
            'missing_or_blocked_slot':'Report explicitly; a native no-fill is an outcome, not a silently deleted comparison. Missing inputs or contract mismatches invalidate comparability.',
            'window':'20260401-20260701, already exposed DEVELOPMENT only',
            'data':'Only the three already approved component hashes in raw_recompute.json; no protected OOS or new downloads.',
            'fees_per_actual_leg':'0.0005', 'base_slippage_per_actual_leg':'0.0005',
            'alternative_stress_slippage_per_actual_leg':'0.001', 'additional_stress_fee':'0', 'adverse_funding_once':'0'},
        'primary_estimand':'Net_after_base_slippage(new calendar-locked long) minus Net_after_base_slippage(retained v9 long); report the same difference under the alternative stress schedule.',
        'secondary_outputs':['new long versus retained v7 short, all scheduled slots', 'per-slot price/funding/fees/slippage and actual entry/exit identity', 'stopouts, no-fills, actual notional and duration; never only matched survivors'],
        'decision_rule':{
            'numerical_reconciliation_tolerance_usdt':'0.00000010',
            'materiality_usdt':'1.00',
            'calendar_effect_material':'If absolute primary delta >= 1 USDT and base/stress deltas agree in sign, treat calendar eligibility as materially affecting this exposed-sample comparison; stop using unrestricted aggregate spread for direction choice.',
            'calendar_effect_small':'If absolute delta < 1 USDT under both schedules, deprioritize calendar drift as the dominant explanation in this sample and stop further calendar variants.',
            'otherwise':'Record mixed or invalid comparison and stop; no extra trial to resolve it automatically.',
            'all_outcomes':'Stop after the one charged execution; no same-family tuning to positive. Any later mechanism/information experiment requires a separate governed decision. Positive net alone does not promote or authorize trading.'},
        'proposed_budget_only':{'max_new_charged_attempts':1, 'max_task_seconds':1800, 'worker_concurrency':1,
                                'automatic_retries':0, 'model_calls_for_execution':0, 'prior_charges_preserved':6,
                                'current_grant':None, 'authority_source':None},
        'before_admission':['real governor receipt of this comparison', 'existing parent debit/allocation with quantified capacity or explicit Owner grant', 'freeze strategy/task/manifest/cost/criteria and full calendar hashes', 'canonical cross-program budget check and single-writer admission'],
        'stop_conditions':['absent allocation/admission means no start', 'identity/hash/input scope mismatch', 'runtime/time cap or contract failure', 'one attempt spent regardless of whether positive or an engineering failure'],
        'minimum_owner_request_if_no_parent_quota':'Authorize exactly one additional charged DEVELOPMENT Freqtrade attempt, <=1800 seconds, concurrency 1, no retry, using only the already exposed three approved components, to isolate the entry-calendar contribution while preserving all prior six charges. No real funds, protected OOS, model change or capacity purchase.',
        'existing_receiver':'Hub/Hermes governance decision; observer_candidate_bridge/research_program_controller is the existing execution producer, not this file.',
        'consumer_receipt':None, 'allocation_receipt':None, 'canonical_admission_receipt':None,
        'no_seventh_execution':True})

    prior = {
        'research/v7-economic-recompute/recompute.py':'7370162cb0cad8d3ea8a473db7c90a71cfde2c5919ecc6d8a7fab5c594132020',
        'economic-audit/funding-provenance/REPORT.md':'c321a071980fefcd6639b95d7fc3fb1f61849515ca976c2c065dd606d9af51ad',
        'economic-audit/funding-provenance/comparison.json':'32ffad6c9d3024a1fd9f6614c6be12a74fd498fd25a2587e4c8fb93b36612240',
        'independent-cashflow-check/round2/REPORT.md':'e356c51dc72a2d41cf57779150592617e5dc7fffca7c9c63afaaaaf29a6a6b4c',
        'economic-audit/candidate/f2-f3/HANDOFF.md':'5578efd1e2413319ca065110cd7bb880e394765174e0871526f5091056665700',
    }
    for path, expected in prior.items():
        assert sha((BASE/path).read_bytes()) == expected, 'reused proof changed'
    save('reused_proofs.json', {
        'classification':'REUSED_ADEQUATE_PROOF_WITH_FRESH_LOCAL_HASH_CHECK_NOT_REEXECUTION',
        'files':{str(BASE/p):{'sha256':s} for p,s in prior.items()},
        'funding_provenance':'Prior official archive comparison: 324 scoped rates, 187 explicit zero rates, zero rate mismatches; 177 bounded timestamp alignments <=16ms under frozen 1000ms tolerance. Current three component hashes unchanged.',
        'F3':'Prior independent round2 challenged the actual absorber and helper. Fresh Hub file hashes match those fixed versions; process-loaded module identity was not inspected.',
        'fixed_helper_sha256':'1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6',
        'fixed_absorber_sha256':'e8daca45455d7000d212da2ddd8888bff6149b684e2b6796eb8aec401857815a',
        'new_economic_discoveries':0})

    pairs = raw['pairing']
    d = Decimal
    totals = {name:sum((d(x['net_spread_v7_minus_v9']) for x in pairs[name]), d(0))
              for name in ('exact_intervals','same_entry_different_exit')}
    totals['unmatched_v7_minus_v9'] = sum((d(x['net_after_slippage']) for x in pairs['v7_unmatched']),d(0))-sum((d(x['net_after_slippage']) for x in pairs['v9_unmatched']),d(0))
    totals['all_v7_minus_v9'] = d(raw['versions']['v7']['totals']['net_after_slippage'])-d(raw['versions']['v9']['totals']['net_after_slippage'])
    assert totals['all_v7_minus_v9'] == sum((v for k,v in totals.items() if k!='all_v7_minus_v9'),d(0))
    save('pairing_totals.json', {k:str(v) for k,v in totals.items()})
    names = ['hub_readonly.py','capture_hub.py','hub_snapshot.json','hub_receipt.json',
             'hub_authority.py','hub_authority.json','hub_authority_receipt.json',
             'recompute.py','test_recompute.py','finalize.py','raw_recompute.json',
             'recompute.stdout.txt','tests.stdout.txt','verification_receipt.json',
             'authority_model.json','external_priors.json','next_comparison.json',
             'reused_proofs.json','pairing_totals.json','FINDINGS.md']
    save('manifest.json', {'schema':'bounded_economic_sidecar_manifest_v1',
         'mission':'CODEX-QUANT-ROOT-ASCENT-20260909', 'formal_acceptance':False,
         'status':'COMPLETE_AUDIT_NEXT_COMPARISON_NOT_ADMITTED',
         'files':{name:{'sha256':sha((HERE/name).read_bytes()), 'bytes':(HERE/name).stat().st_size} for name in names}})
    print(json.dumps({'tests':'24 PASS','new_experiments':0,'pairing_totals':{k:str(v) for k,v in totals.items()},
                      'manifest_sha256':sha((HERE/'manifest.json').read_bytes())},indent=2))


if __name__ == '__main__':
    main()
