"""Exact008 reconciliation candidate. No operation occurs on import.

Main applies only after independent qualification. Original attempts are immutable.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent.parent / 'worker161-candidate'
COMMON_SHA = 'b45956ceb3a7ce84885887f699e34f39810350910a76f17786af9b0f81144d7d'
RUNNER_SHA = '68037486ccb062839954fa9d32701b7cb30571917c55732afa45b77a16ea2cee'
GATE_SHA = 'e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87'
ERROR = 'worker_pool_dispatch_deferred:desired_runtime_identity_mismatch'
sha = lambda b: hashlib.sha256(b).hexdigest()

def need(ok, why):
    if not ok:
        raise ValueError(why)

def load_pinned(name, path, expected):
    need(path.is_file() and not path.is_symlink(), 'module_not_plain')
    raw = path.read_bytes()
    need(sha(raw) == expected, 'module_pin:' + name)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module

def dependencies():
    c = load_pinned('maintenance008_common', ORIGINAL/'maintenance008_common.py', COMMON_SHA)
    original = load_pinned('original008', ORIGINAL/'run_maintenance008.py', RUNNER_SHA)
    return c, original

def old_failure(c, pins):
    raw = {name: c.pinned(ORIGINAL/name, digest) for name, digest in pins.items()}
    need(set(raw) == {'dryrun-008.intent.json', 'dryrun-008.result.json',
                     'dryrun-008.stdout', 'dryrun-008.stderr'}, 'four_originals_required')
    intent = json.loads(raw['dryrun-008.intent.json'])
    result = json.loads(raw['dryrun-008.result.json'])
    manifest = json.loads(raw['dryrun-008.stdout'])['manifest']
    need(intent['mode'] == result['mode'] == 'dryrun' and
         intent['task_id'] == result['task_id'] == c.TASK and intent['contract'] == c.CONTRACT,
         'old_attempt_identity')
    need(result['intent_sha256'] == sha(raw['dryrun-008.intent.json']) and
         result['stdout_sha256'] == sha(raw['dryrun-008.stdout']) and
         result['stderr_sha256'] == sha(raw['dryrun-008.stderr']), 'old_result_binding')
    need(result.get('returncode') == 2 and result.get('canonical_commit') is None and
         result.get('complete') is False and result.get('qualified') is False,
         'not_exact_returned_rejection')
    need(result.get('error') == 'nonzero_return_requires_reconciliation' and
         result.get('error_type') == 'ValueError', 'unknown_or_other_failure')
    need(manifest.get('event') == 'safe_task_ingestion' and manifest.get('dry_run') is True and
         manifest.get('ingested') == [] and manifest.get('skipped') == [] and
         'canonical_transaction' in manifest and manifest['canonical_transaction'] is None and
         manifest.get('post_write_confirmations') == [] and
         manifest.get('post_write_confirmation_errors') == [], 'business_effect_not_excluded')
    need(manifest.get('payload') == str(c.BASE/c.INPUT) and
         manifest.get('source') == 'codex-factory-maintenance-20261009', 'old_input_path')
    errors = manifest.get('errors')
    need(isinstance(errors, list) and len(errors) == 1 and errors[0].get('error') == ERROR,
         'not_unique_pool_identity_rejection')
    expected = {'input_sha256': c.INPUT_SHA, 'package_sha256': c.PACKAGE_SHA,
                'manifest_sha256': c.MANIFEST_SHA, 'source_sha256': c.SOURCE_SHA,
                'pins': c.PINS, 'runner_sha256': RUNNER_SHA, 'common_sha256': COMMON_SHA}
    need(intent.get('bindings') == result.get('bindings'), 'old_bindings_drift')
    for key, value in expected.items():
        need(intent['bindings'].get(key) == value, 'old_binding:' + key)
    return intent, result

def canonical_delta(db, c, first_floor):
    # This is incremental noncompetition evidence, not global task/result absence.
    floor = first_floor
    end = c.ceiling(db)
    need(type(floor) is int and type(end) is int and 0 <= floor <= end and
         end-floor <= 2000, 'canonical_range_bound')
    deadline = time.monotonic()+5
    db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    count = 0
    total = 0
    # Indexed commit interval; inspect lengths before fetching payload bytes.
    rows = db.execute('SELECT outbox_id,commit_seq,length(CAST(payload_json AS BLOB)) AS n '
                      'FROM outbox WHERE commit_seq>? AND commit_seq<=? ORDER BY commit_seq,ordinal',
                      (floor, end))
    for row in rows:
        count += 1
        size = row['n']
        need(count <= 8192 and type(size) is int and 0 <= size <= 2*1024*1024 and
             total+size <= 8*1024*1024, 'canonical_read_budget')
        total += size
        raw = db.execute('SELECT payload_json FROM outbox WHERE outbox_id=?',
                         (row['outbox_id'],)).fetchone()[0]
        need(c.TASK not in raw and c.TASK not in json.dumps(json.loads(raw), ensure_ascii=False),
             '008_reference_found_reconcile_no_dispatch')
    return {'first_floor': floor, 'ceiling': end, 'rows_checked': count,
            'bytes_checked': total, 'fixed008_reference_absent_only_in_delta': True,
            'historical_tasks_scanned': False, 'historical_results_scanned': False,
            'global_orphan_result_absence_proven': False,
            'historical_dedup_receiver': 'original_pinned_safe_task_ingestion'}

def pool_snapshot(c):
    gate = load_pinned('recovery008_poolgate', c.ROOT/'10_scripts/worker_dispatch_gate.py', GATE_SHA)
    paths = {'latest_node_state': c.ROOT/'14_ledgers/latest_node_state.json',
             'durable': c.ROOT/'14_ledgers/durable_worker_autonomy_state.json',
             'intervention': c.ROOT/'14_ledgers/worker_upgrade_intervention_state.json',
             'manifest': c.ROOT/'11_packages/local-worker-client_windows_v1_manifest.json',
             'topology': c.ROOT/'09_configs/quant_fabric_topology_v1.json'}
    snapshots = {}
    sources = {}
    for key, path in paths.items():
        raw = c.read(path)
        value = json.loads(raw)
        snapshots[key] = value
        sources[key] = {'path': str(path), 'sha256': sha(raw), 'bytes': len(raw),
                        'generated_at': value.get('generated_at'), 'updated_at': value.get('updated_at'),
                        'timestamp': value.get('timestamp')}
    node = snapshots['latest_node_state']['workers']['local-01']
    identity = c.fresh(node)
    decision = gate.evaluate_worker_dispatch('local-01', required_version='1.1.23.161',
        require_idle=True, root=c.ROOT, snapshots=snapshots,
        task_risk_class='OBSERVABILITY_READ_ONLY', task_type='worker_system_observability')
    need(decision.get('dispatch_eligible') is True and decision.get('blockers') == [],
         'current_pool_gate_refuses')
    return {'observed_utc': c.utc(), 'sources': sources, 'worker': identity, 'gate': decision}

def validate_post_pool(c, observed, failure):
    post = json.loads(observed)
    need(post['utc'] > failure['finished_utc'], 'no_later_pool_observation')
    durable = post['durable_worker_autonomy_state.json']['worker']
    node = post['latest_node_state.json']['worker']
    for value in (durable, node):
        need(value.get('worker_version') == '1.1.23.161' and
             value.get('package_hash') == c.PACKAGE_SHA and
             value.get('runtime_source_hash') == c.SOURCE_SHA and
             value.get('canonical_authoritative') is True, 'post_pool_identity_mismatch')
    need(durable.get('blockers') == [] and
         durable.get('runtime_instance_id') == node.get('runtime_instance_id') and
         bool(node.get('runtime_instance_id')), 'post_pool_not_converged')
    return post

def no_attempt(mode):
    for suffix in ('intent.json', 'result.json', 'stdout', 'stderr'):
        need(not (HERE/(mode+'-008-r2.'+suffix)).exists(), 'r2_already_attempted_no_retry')
    for name in ('ingest-008.intent.json', 'ingest-008.result.json', 'ingest-008.stdout', 'ingest-008.stderr'):
        need(not (ORIGINAL/name).exists(), 'original_ingest_exists_reconcile')

def run(mode, review_sha):
    c, original = dependencies()
    need(ORIGINAL == c.BASE and os.environ.get('QF_ROOT') in (None, '', str(c.ROOT)), 'fixed_hub_location')
    review = json.loads(c.pinned(HERE/'recovery-review.json', c.digest(review_sha)))
    need(review.get('verdict') == 'QUALIFIED_EXACT008_POOL_CONVERGENCE_R2' and
         review.get('reviewer_thread_id') and review['reviewer_thread_id'] != c.BUILDER and
         review.get('blocking_findings') == [] and review.get('research_authorized') is False and
         review.get('paid_authorized') is False, 'independent_recovery_review_required')
    need(mode in review.get('qualified_modes', []) and
         review.get('max_dryrun_attempts') == 1 and review.get('max_ingest_attempts') == 1,
         'single_scoped_attempt_only')
    need(review.get('runner_sha256') == sha(c.read(Path(__file__))) and
         review.get('collector_sha256') == sha(c.read(HERE/'collect008_recovery_r2.py')),
         'r2_code_binding')
    frozen = json.loads(c.read(HERE/'FIXED_INPUTS.json'))
    need(review.get('fixed_inputs_sha256') == sha(c.read(HERE/'FIXED_INPUTS.json')), 'fixed_inputs_binding')
    first, failed = old_failure(c, frozen['first_attempt'])
    c.payload_valid(json.loads(c.pinned(c.BASE/c.INPUT, c.INPUT_SHA)))
    old_bindings = first['bindings']
    old_review_raw = c.pinned(c.BASE/'review/maintenance-ingestion-161.json', old_bindings['review_sha256'])
    pkg_review_raw = c.pinned(c.BASE/'review/results.json', old_bindings['package_review_sha256'])
    c.validate_review(json.loads(old_review_raw), json.loads(pkg_review_raw), old_bindings['package_review_sha256'])
    for path, digest in ((c.SCOPE,c.PINS['scope']), (c.OWNER,c.PINS['owner']),
                         (c.BOOT,c.PINS['bootstrap']), (c.CLI,c.PINS['CLI']),
                         (c.ROOT/'11_packages/local-worker-client_windows_v1.zip',c.PACKAGE_SHA),
                         (c.ROOT/'11_packages/local-worker-client_windows_v1_manifest.json',c.MANIFEST_SHA)):
        c.pinned(path, digest)
    observed = c.pinned(ORIGINAL/'POOL_OBSERVATION_POST_DRYRUN.json', frozen['post_pool_sha256'])
    validate_post_pool(c, observed, failed)
    bindings = dict(old_bindings, recovery_review_sha256=review_sha,
                    recovery_runner_sha256=review['runner_sha256'],
                    recovery_collector_sha256=review['collector_sha256'],
                    fixed_inputs_sha256=review['fixed_inputs_sha256'],
                    attempt='pool-convergence-r2')
    fd = os.open(str(c.BASE/'invocation008.lock'), os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        no_attempt(mode)
        dryrun_link = None
        if mode == 'ingest':
            prior_raw = c.read(HERE/'dryrun-008-r2.result.json')
            prior = json.loads(prior_raw)
            prior_intent_raw = c.read(HERE/'dryrun-008-r2.intent.json')
            prior_intent = json.loads(prior_intent_raw)
            need(prior.get('complete') is True and prior.get('qualified') is True and
                 prior.get('mode') == 'dryrun' and prior.get('bindings') == bindings and
                 prior_intent.get('bindings') == bindings and
                 prior.get('intent_sha256') == sha(prior_intent_raw), 'successful_bound_r2_dryrun_required')
            dry_stdout = c.pinned(HERE/'dryrun-008-r2.stdout', prior['stdout_sha256'])
            c.pinned(HERE/'dryrun-008-r2.stderr', prior['stderr_sha256'])
            dry_parsed, _ = original.accepted(dry_stdout, 'dryrun')
            need(prior.get('returncode') == 0 and dry_parsed['manifest'] == prior.get('manifest') and
                 dry_parsed['manifest'].get('canonical_transaction') is None,
                 'r2_dryrun_wire_not_confirmed')
            dryrun_link = {'result_sha256': sha(prior_raw), 'intent_sha256': sha(prior_intent_raw)}
        db = c.database()
        try:
            delta = canonical_delta(db, c, first['pre_call_canonical_ceiling'])
        finally:
            db.close()
        pool = pool_snapshot(c)
        need(pool['worker']['generation'] == first['worker']['generation'], 'activation_generation_drift')
        if mode == 'ingest':
            need(pool['worker']['generation'] == prior_intent['worker']['generation'], 'r2_generation_drift')
        intent = {'schema': 'fixed008_pool_convergence_r2', 'mode': mode, 'task_id': c.TASK,
                  'contract': c.CONTRACT, 'bindings': bindings, 'started_utc': c.utc(),
                  'pre_call_canonical_ceiling': delta['ceiling'], 'worker': pool['worker'],
                  'canonical_delta': delta, 'pool_snapshot': pool, 'r2_dryrun': dryrun_link,
                  'first_failure_retained': frozen['first_attempt'],
                  'first_pool_raw_available': False,
                  'state': 'CALL_INTENT_PERSISTED_NO_RETRY_ON_UNKNOWN'}
        intent_raw = c.encode(intent)
        c.exclusive(HERE/(mode+'-008-r2.intent.json'), intent_raw)
        result = {'schema': 'fixed008_r2_invocation_result', 'mode': mode, 'task_id': c.TASK,
                  'bindings': bindings, 'intent_sha256': sha(intent_raw), 'complete': False,
                  'qualified': False, 'canonical_commit': None,
                  'state': 'OUTCOME_UNKNOWN_RECONCILE_CANONICAL_NO_REDISPATCH'}
        try:
            with os.fdopen(os.open(str(HERE/(mode+'-008-r2.stdout')), os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as out, \
                 os.fdopen(os.open(str(HERE/(mode+'-008-r2.stderr')), os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as err:
                response = subprocess.run(original.command(mode), stdout=out, stderr=err, timeout=120,
                    env=dict(os.environ,QF_ROOT=str(c.ROOT),PYTHONDONTWRITEBYTECODE='1'))
                out.flush(); os.fsync(out.fileno()); err.flush(); os.fsync(err.fileno())
            raw = c.read(HERE/(mode+'-008-r2.stdout'))
            result.update(returncode=response.returncode, stdout_sha256=sha(raw),
                          stderr_sha256=sha(c.read(HERE/(mode+'-008-r2.stderr'))))
            need(response.returncode == 0, 'r2_nonzero_reconcile_no_retry')
            parsed, commit = original.accepted(raw, mode)
            if mode == 'dryrun':
                need(parsed['manifest'].get('canonical_transaction') is None, 'dryrun_actual_commit')
            if commit is not None:
                need(commit > delta['ceiling'], 'commit_not_after_intent')
            result.update(complete=True, qualified=True, canonical_commit=commit,
                          state='RETURNED_CONFIRMED', manifest=parsed['manifest'])
        except Exception as exc:
            result.update(error_type=type(exc).__name__, error=str(exc)[:300])
        result['finished_utc'] = c.utc()
        c.exclusive(HERE/(mode+'-008-r2.result.json'), c.encode(result))
        print(json.dumps({'mode': mode, 'qualified': result['qualified'], 'state': result['state']}))
        return 0 if result['qualified'] else 2

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-sha256', required=True)
    parser.add_argument('--ingest', action='store_true')
    args = parser.parse_args()
    raise SystemExit(run('ingest' if args.ingest else 'dryrun', args.review_sha256))
