"""Carver R31 independent probe; one exact bounded Canonical DB read into RAM.
No writes/network/recovery/experiments. Mutations below are RAM negative tests,
NOT economic evidence. Run Hub Python -I -B; stdout is the sole output.
"""
import copy
import hashlib
import json
from pathlib import Path
import resource
import signal
import sys
import time
import types
from unittest.mock import patch

ROOT = Path('/opt/quant-fabric')
EXPR = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
ORIGINAL_SHA = '5e9b36b249921a035a105cd59f5691b041876cb1e26fd4eb65a98c490d5d663b'
CANDIDATE_SHA = '962cb5231e36e5e5d8033b6e69458e401ea3796b63e83946cd3e3992d0dfcedd'
PROGRAM_SHA = '3b90634eb12dbfd0a4f5ff6a3bbe3dd5f99bf3deeafa45cb3a5327b134d306f2'
DB_OPENS = 0
resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
signal.alarm(60)

def audit(event, args):
    global DB_OPENS
    if event == 'open' and args[2] & (1 | 2 | 64 | 512 | 1024):
        raise PermissionError('probe_no_file_writes')
    if event in {'socket.connect', 'subprocess.Popen', 'os.system'}:
        raise PermissionError('probe_no_network_or_processes')
    if event == 'sqlite3.connect':
        expected = (ROOT / '14_ledgers/v8_canonical_core.sqlite3').as_uri() + '?mode=ro'
        if str(args[0]) != expected or DB_OPENS:
            raise PermissionError('probe_only_one_exact_readonly_connection')
        DB_OPENS += 1

sys.addaudithook(audit)
sys.path.insert(0, str(ROOT / '10_scripts'))
import research_program_controller as original
import research_program_review as review

class RecoveryReached(Exception):
    pass

class PairedReached(Exception):
    pass

def pin(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('source_or_program_pin:' + str(path))
    return raw

pin(ROOT / '10_scripts/research_program_controller.py', ORIGINAL_SHA)
source = globals().get('CANDIDATE_SOURCE_BYTES')
source_mode = 'exact_local_source_streamed_to_Hub_RAM' if source is not None else 'Hub_candidate_file'
if source is None:
    source = pin(EXPR / 'reviewed-terminal-r31-controller.py', CANDIDATE_SHA)
if hashlib.sha256(source).hexdigest() != CANDIDATE_SHA:
    raise ValueError('streamed_candidate_pin_mismatch')
program = json.loads(pin(ROOT / '11_packages/research_programs/economic-loop-c01-finite-governed-successor-10-run-02/active-program.json', PROGRAM_SHA))
candidate = types.ModuleType('carver_r31_candidate')
exec(compile(source, str(EXPR / 'reviewed-terminal-r31-controller.py'), 'exec'), candidate.__dict__)
started = time.monotonic()
tasks, evidence = original.canonical_program_rows(program, ROOT, deadline_monotonic=time.monotonic() + 12)
canonical_seconds = time.monotonic() - started
base_review = review.disposition_summary(ROOT, program)
if base_review is None:
    raise ValueError('actual_disposition_not_present')
actual_gate = review.reviewed_termination(ROOT, program, tasks, {}, received_evidence=evidence)
if actual_gate is None:
    raise ValueError('actual_original_full_gate_failed')
real_freq = [r for r in evidence if r.get('evidence_type') == 'freqtrade_min_backtest']
if len(real_freq) != 1:
    raise ValueError('actual_one_freqrow_not_present')
TASK_ID = real_freq[0]['task_id']
gate = review.reviewed_termination
records = {}

def probe(name, mutate=None, expect='no_shortcut', evidence_only=False, compat=False):
    p, ts, es = copy.deepcopy(program), copy.deepcopy(tasks), copy.deepcopy(evidence)
    disposition = copy.deepcopy(base_review)
    if mutate:
        changed = mutate(p, ts, es, disposition)
        if changed is not None:
            disposition = changed
    if p != program:
        for t in ts:
            if t['params'].get('research_program_id') == p['program_id']:
                t['params']['research_program_sha256'] = candidate.digest(p)
    calls = []
    def gate_spy(*args, **kwargs):
        result = gate(*args, **kwargs)
        calls.append({'gate_pass': result is not None, 'outcomes_empty': args[3] == {}})
        return result
    def no_recovery(*args, **kwargs):
        raise RecoveryReached('recovery_spied_not_executed')
    recovery = types.ModuleType('normal_run_recovered_consumer')
    recovery.eligible = no_recovery
    recovery.recovered_outcome = no_recovery
    paired = types.ModuleType('paired_program_runtime')
    def no_paired(*args, **kwargs):
        raise PairedReached('paired_separate_route')
    paired.runtime = no_paired
    began = time.monotonic()
    with patch.dict(sys.modules, {'normal_run_recovered_consumer': recovery, 'paired_program_runtime': paired}), patch.object(candidate, 'canonical_program_rows', return_value=(ts, es)), patch.object(review, 'disposition_summary', return_value=disposition), patch.object(review, 'reviewed_termination', side_effect=gate_spy), patch.object(candidate, 'compatibility_parent', return_value=p if compat else None):
        try:
            selection, refs = candidate._program_runtime(p, ROOT, deadline_monotonic=time.monotonic() + 12, evidence_only=evidence_only)
            observed = 'shortcircuit' if selection and selection.get('status') == 'BUDGET_COMPLETE' else 'returned_other'
            detail = {'selection': selection, 'evidence_refs': refs}
        except (RecoveryReached, PairedReached, ValueError, KeyError) as exc:
            observed = 'no_shortcut'
            detail = {'exception': type(exc).__name__, 'reason': str(exc)}
    records[name] = {'status': 'PASS' if observed == expect else 'FAIL', 'expected': expect, 'observed': observed, 'gate_calls': calls, 'elapsed_seconds': time.monotonic() - began, **detail}

def task_param(ts, key, value):
    for t in ts:
        if t['task_id'] == TASK_ID:
            t['params'][key] = value

def change_review(p, ts, es, d, field, value):
    d[0]['covered_trials'][0][field] = value

def two_tasks(p, ts, es, d):
    t = copy.deepcopy(next(t for t in reversed(ts) if t['task_id'] == TASK_ID))
    t['task_id'] += '-RAM-negative-extra'
    ts.append(t)

def wrong_identity(p, ts, es, d, field):
    next(r for r in es if r['evidence_type'] == 'freqtrade_min_backtest')['producer_attestation']['runtime_identity'][field] = 'RAM-negative-wrong'

def change_contract(p, ts, es, d, key, value):
    for t in ts:
        if t['task_id'] == TASK_ID:
            t['params']['cashflow_evidence_contract'][key] = value

probe('actual_current_snapshot', expect='shortcircuit')
candidate = types.ModuleType('carver_r31_candidate_restarted')
exec(compile(source, str(EXPR / 'reviewed-terminal-r31-controller.py'), 'exec'), candidate.__dict__)
probe('restart_reloaded_source_same_snapshot', expect='shortcircuit')
probe('replay_same_snapshot', expect='shortcircuit')
probe('not_reviewed', lambda p,t,e,d: (None, None))
probe('incomplete_coverage', lambda p,t,e,d: d[0].update(covered_trials=[]))
probe('inflight', lambda p,t,e,d: next(x for x in reversed(t) if x['task_id']==TASK_ID).update(status='running'))
probe('two_results', lambda p,t,e,d: e.append(copy.deepcopy(real_freq[0])))
probe('two_tasks', two_tasks)
probe('wrong_disposition_claim', lambda p,t,e,d: change_review(p,t,e,d,'claim_id','RAM-wrong'))
probe('wrong_attestation_claim', lambda p,t,e,d: next(r for r in e if r['evidence_type']=='freqtrade_min_backtest')['producer_attestation']['lineage'].update(claim_id='RAM-wrong'))
for field in ('package_hash', 'source_hash', 'manifest_identity_hash'):
    probe('wrong_worker_' + field, lambda p,t,e,d,f=field: wrong_identity(p,t,e,d,f))
probe('wrong_cap', lambda p,t,e,d: change_contract(p,t,e,d,'max_trades',10000))
probe('wrong_fee_contract', lambda p,t,e,d: change_contract(p,t,e,d,'fee_rate_per_leg','0.001'))
probe('effective_task_fee_changed', lambda p,t,e,d: task_param(t,'fee',0.001))
probe('effective_task_slippage_changed', lambda p,t,e,d: task_param(t,'slippage_assumption',0.001))
probe('multi_trial', lambda p,t,e,d: p['trials'].append(dict(p['trials'][0],trial_id='RAM-extra')))
probe('evidence_only', evidence_only=True)
probe('compat_route', compat=True)
probe('paired_route', lambda p,t,e,d: p.update(execution_task_type='research_paired_calibration'))
probe('predecessor_route', lambda p,t,e,d: p.update(engineering_predecessors=[{'task_id':'RAM-unused'}]))
print(json.dumps({'author':'Carver independent review context', 'candidate_source_mode':source_mode, 'candidate_sha256':CANDIDATE_SHA, 'original_sha256':ORIGINAL_SHA, 'canonical_db_connections':DB_OPENS, 'canonical_seconds':canonical_seconds, 'canonical_task_rows':len(tasks), 'canonical_evidence_rows':len(evidence), 'actual_original_gate_pass':True, 'status':'PASS' if all(r['status']=='PASS' for r in records.values()) else 'FAIL', 'tests':records, 'limits':['Exactly one original Canonical read; subsequent negatives are copies in RAM.', 'No recovery function executed; fallback is a fail-closed spy.', 'Restart reload/exec and replay use the same actual snapshot, not an OS/service restart.', 'No production writes, signing, network/model or economic outcomes.']},sort_keys=True,indent=2))
raise SystemExit(0 if all(r['status']=='PASS' for r in records.values()) else 1)
