"""Prepare exact original-consumer failure facts; never publish a disposition."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '10_scripts'))
import research_program_controller as controller

def read(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2097152:
        raise ValueError('bounded_original')
    raw = path.read_bytes()
    return json.loads(raw), dict(path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(raw).hexdigest())

program, program_ref = read(ROOT / '11_packages/research_programs/economic-loop-c01-finite-governed-successor-10-run-02/active-program.json')
tasks, evidence_rows = controller.canonical_program_rows(program, ROOT)
task_id = 'economic-loop-c01-finite-governed-successor-10-run-02-trial-001'
history = [v for v in tasks if v['task_id'] == task_id]
latest = history[-1]
claims = [v for v in history if v.get('claim_id')]
claim = claims[-1]
params = latest['params']
refs = [v for v in evidence_rows if v.get('task_id') == task_id and v.get('evidence_type') == 'freqtrade_min_backtest']
if len(refs) != 1 or latest['status'] != 'partial':
    raise ValueError('exact_original_partial_and_one_result')
ev, evref = read(ROOT / '03_evidence/inbox' / refs[0]['stored_as'])
cash = ev['structured_backtest_result']['trade_cashflow_evidence']
if evref['sha256'] != refs[0]['content_sha256'] or cash['errors'] != [dict(code='trade_limit_exceeded', field='trades')]:
    raise ValueError('exact_authenticated_limit_failure')
audit, audit_ref = read(HERE / 'existing-execution-cashflow-recovery/receipt.json')
if audit['task_id'] != task_id or audit['original_worker_evidence']['sha256'] != evref['sha256']:
    raise ValueError('arithmetic_original_binding')
draft = dict(schema_version='research_program_review_disposition_v1',
    program_id=program['program_id'], program_sha256=controller.digest(program),
    program_ref=program_ref, verdict='SETTLE_EVIDENCE_CONTRACT_UNSATISFIABLE',
    reviewer='DRAFT_FOR_INDEPENDENT_HERMES_NOT_A_DECISION',
    review_role='OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR:DRAFT',
    basis=['Original engine completed 4240 trades but frozen processing cap 1000 rejected the complete witness.',
           'Original INVALID, task/claim, fees, consumed economic slot and model costs remain unchanged.',
           'Post-execution full arithmetic is development information only, not original frozen conformance or independent OOS.',
           'Retained research_program_review may settle this exact authenticated failure family without refund or economic rerun.'],
    boundaries=dict(economic_rerun=False, charges_unchanged=True, no_refund=True,
                    contract_cap_unchanged=True, evidence_unmodified=True),
    covered_trials=[dict(trial_id=params['research_program_trial_id'], task_id=task_id,
        task_status=latest['status'], claim_id=claim['claim_id'],
        task_commit_seq_range=[min(int(v['_v8_commit_seq']) for v in history), max(int(v['_v8_commit_seq']) for v in history)],
        evidence=evref, consumed=False, raw_separate_from_formal=True,
        classification='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
        reason_code='trade_limit_exceeded',
        contract=dict(max_trades=params['cashflow_evidence_contract']['max_trades'], observed_trades=cash['count']['observed']),
        raw_outcome=dict(trades=cash['count']['observed'],
            native_profit_abs=audit['processing_result']['totals']['native_profit_abs'],
            post_execution_arithmetic=audit_ref,
            net_after_slippage=audit['processing_result']['totals']['net_after_slippage'],
            stress_net=audit['processing_result']['totals']['stress_net'],
            formal_economic_acceptance=False))],
    prepared_at=datetime.now(timezone.utc).isoformat(), draft_only=True)
out = HERE / 'existing-execution-governance-review'
out.mkdir(exist_ok=False)
raw = (json.dumps(draft, sort_keys=True, indent=2) + '\n').encode()
with (out / 'DRAFT_DISPOSITION.json').open('xb') as stream:
    stream.write(raw)
print(json.dumps(dict(draft=str(out / 'DRAFT_DISPOSITION.json'), sha256=hashlib.sha256(raw).hexdigest(),
                     committed=False, original_consumer='research_program_review.reviewed_termination',
                     task_seq_range=draft['covered_trials'][0]['task_commit_seq_range'])))
