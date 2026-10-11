"""One exact zero-model profile task through the existing qualified Hub entry."""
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

sys.dont_write_bytecode = True
ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/governance-receiving-20261009-r1/budget100-20261009/profile163-once'
OLD = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/worker163-candidate'
TASK = 'qf-material-profile163-readonly-20261009-001'
SOURCE = 'codex-material-profile163-readonly-20261009'
PAYLOAD = {'task_id': TASK, 'task_type': 'deepseek_harness_attestation',
           'target_node': 'local-01', 'priority': 30, 'require_worker_version': '1.1.23.163',
           'params': {'attestation_scope': 'research_profile_v1',
                      'expected_worker_version': '1.1.23.163', 'read_only': True,
                      'no_model_call': True, 'research_only': True,
                      'trading_forbidden': True, 'live_forbidden': True,
                      'deploy_forbidden': True}}
INPUT = 'INPUT.json'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()

def need(ok, reason):
    if not ok:
        raise ValueError(reason)

def original_modules():
    path = OLD / 'maintenance010_common.py'
    raw = path.read_bytes()
    need(sha(raw) == '4749222939d3cb1382db254ae031d6bf7b272ac9607d5faf2732ff6a9bdcbfeb', 'common_identity')
    spec = importlib.util.spec_from_file_location('maintenance010_common', path)
    common = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(common)
    sys.modules['maintenance010_common'] = common
    pool_path = OLD / 'pool010.py'
    pool_raw = common.read(pool_path)
    pins = json.loads((BASE / 'DEPENDENCIES.json').read_bytes())
    need(sha(pool_raw) == pins['pool010_sha256'], 'pool_identity')
    spec = importlib.util.spec_from_file_location('profile163_original_pool', pool_path)
    pool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pool)
    return common, pool

def command(common, dry):
    result = [str(common.PYTHON), '-B', str(common.BOOT), '--root', str(ROOT),
              '--scope', str(common.SCOPE), '--scope-sha256', common.PINS['scope'],
              '--owner-scope', str(common.OWNER), '--owner-scope-sha256', common.PINS['owner'],
              '--entry', str(common.CLI), '--', '--payload', str(BASE / INPUT), '--source', SOURCE]
    return result + (['--dry-run'] if dry else [])

def accepted(raw, dry):
    value = json.loads(raw)
    record = value['manifest']
    need(record.get('event') == 'safe_task_ingestion' and record.get('dry_run') is dry, 'response_phase')
    need(record.get('payload') == str(BASE / INPUT) and record.get('source') == SOURCE, 'response_input')
    need(record.get('errors') == [] and record.get('post_write_confirmation_errors') == [], 'entry_errors')
    rows = record.get('ingested')
    need(isinstance(rows, list) and len(rows) == 1 and rows[0].get('task_id') == TASK
         and record.get('skipped') == [], 'unexpected_task_or_existing_requires_reconciliation')
    txn = record.get('canonical_transaction')
    if dry:
        need(txn is None and 'canonical_transaction' in record
             and record.get('post_write_confirmations') == [], 'dryrun_write')
        return value, None
    confirmations = record.get('post_write_confirmations')
    need(isinstance(confirmations, list) and len(confirmations) == 1
         and confirmations[0].get('task_id') == TASK
         and confirmations[0].get('ok') is True and confirmations[0].get('canonical_found') is True,
         'missing_canonical_confirmation')
    need(isinstance(txn, dict) and type(txn.get('commit_seq')) is int and txn['commit_seq'] > 0
         and txn.get('command_type') == 'task_ingestion' and not txn.get('projection', {}).get('errors'),
         'invalid_transaction')
    digest = txn.get('commit_sha256')
    need(isinstance(digest, str) and len(digest) == 64 and all(ch in '0123456789abcdef' for ch in digest), 'invalid_commit_digest')
    return value, txn['commit_seq']

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-sha256', required=True)
    parser.add_argument('--ingest', action='store_true')
    args = parser.parse_args()
    need(Path(__file__).resolve().parent == BASE, 'fixed_location_required')
    need(os.environ.get('QF_ROOT') in (None, '', str(ROOT)), 'root_override')
    common, pool = original_modules()
    review = json.loads(common.pinned(BASE / 'REVIEW.json', args.review_sha256))
    need(review.get('verdict') == 'QUALIFIED_EXACT_ZERO_MODEL_PROFILE163_CALLER', 'independent_qualification')
    need(review.get('reviewer_thread_id') not in (None, '', '019e40ff-ce83-7791-9a83-5768cfa08586'), 'independent_reviewer')
    need(review.get('blocking_findings') == [] and review.get('task_id') == TASK
         and review.get('Provider_authorized') is False and review.get('research_grant') is False,
         'review_scope')
    for name in ('profile_once.py', INPUT, 'DEPENDENCIES.json'):
        need(review.get('files', {}).get(name) == sha(common.read(BASE / name)), 'review_file_identity:' + name)
    need(json.loads(common.read(BASE / INPUT)) == PAYLOAD, 'exact_payload')
    for path, digest in ((common.SCOPE, common.PINS['scope']), (common.OWNER, common.PINS['owner']),
                         (common.BOOT, common.PINS['bootstrap']), (common.CLI, common.PINS['CLI']),
                         (ROOT / '11_packages/local-worker-client_windows_v1.zip', common.PACKAGE_SHA),
                         (ROOT / '11_packages/local-worker-client_windows_v1_manifest.json', common.MANIFEST_SHA)):
        common.pinned(path, digest)
    mode = 'ingest' if args.ingest else 'dryrun'
    lockfd = os.open(str(BASE / 'invocation.lock'), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lockfd, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        need(not (BASE / (mode + '.intent.json')).exists() and not (BASE / (mode + '.result.json')).exists(), 'prior_attempt_reconcile_no_retry')
        generation = None
        if args.ingest:
            prior = json.loads(common.read(BASE / 'dryrun.result.json'))
            intent = json.loads(common.pinned(BASE / 'dryrun.intent.json', prior['intent_sha256']))
            need(prior.get('state') == 'RETURNED_CONFIRMED' and prior.get('returncode') == 0
                 and prior.get('review_sha256') == args.review_sha256 and intent.get('review_sha256') == args.review_sha256
                 and intent.get('task_id') == TASK and prior.get('commit_seq') is None, 'successful_same_review_dryrun')
            accepted(common.pinned(BASE / 'dryrun.stdout', prior['stdout_sha256']), True)
            common.pinned(BASE / 'dryrun.stderr', prior['stderr_sha256'])
            generation = intent['worker']['generation']
        sample = pool.snapshot(generation)
        db = common.database()
        try:
            floor = common.ceiling(db)
            existing = db.execute('SELECT commit_seq,payload_json FROM outbox WHERE payload_json LIKE ? LIMIT 100', ('%' + TASK + '%',)).fetchall()
            need(not any(json.loads(row['payload_json']).get('task_id') == TASK for row in existing), 'existing_task_reconcile_no_retry')
        finally:
            db.close()
        intent = {'task_id': TASK, 'mode': mode, 'started_utc': common.utc(), 'worker': sample['worker'],
                  'pool': sample, 'pre_call_canonical_ceiling': floor, 'review_sha256': args.review_sha256,
                  'state': 'SINGLE_INTENT_NO_RETRY_ON_UNKNOWN', 'ephemeral_default_TEMP_and_light_evidence_IO': True,
                  'Provider_calls_authorized': 0, 'D_only_claim': False}
        intent_raw = encode(intent)
        common.exclusive(BASE / (mode + '.intent.json'), intent_raw)
        result = {'task_id': TASK, 'mode': mode, 'review_sha256': args.review_sha256,
                  'intent_sha256': sha(intent_raw), 'state': 'UNKNOWN_RECONCILE_NO_RETRY', 'commit_seq': None}
        try:
            with (BASE / (mode + '.stdout')).open('xb') as stdout, (BASE / (mode + '.stderr')).open('xb') as stderr:
                response = subprocess.run(command(common, not args.ingest), stdout=stdout, stderr=stderr, timeout=120,
                                          env=dict(os.environ, QF_ROOT=str(ROOT), PYTHONDONTWRITEBYTECODE='1'))
                stdout.flush(); os.fsync(stdout.fileno())
                stderr.flush(); os.fsync(stderr.fileno())
            raw = common.read(BASE / (mode + '.stdout'))
            result.update(returncode=response.returncode, stdout_sha256=sha(raw), stderr_sha256=sha(common.read(BASE / (mode + '.stderr'))))
            need(response.returncode == 0, 'nonzero_entry_reconcile')
            _, commit = accepted(raw, not args.ingest)
            need(commit is None or commit > floor, 'stale_commit')
            result.update(state='RETURNED_CONFIRMED', commit_seq=commit)
        except Exception as exc:
            result.update(error_type=type(exc).__name__, error=str(exc)[:300])
        result['finished_utc'] = common.utc()
        common.exclusive(BASE / (mode + '.result.json'), encode(result))
        print(json.dumps(result))
        return 0 if result['state'] == 'RETURNED_CONFIRMED' else 2

if __name__ == '__main__':
    raise SystemExit(main())
