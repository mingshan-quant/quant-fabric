"""Fixed169 D-only observation intake. Main runs on Hub after independent review.

No dispatch on import. Reuses pinned original bootstrap, owner/scope, CLI,
response validator and bounded canonical/evidence reader; no scheduler or SDK.
"""
import argparse
import ast
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import types

sys.dont_write_bytecode = True
ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/governance-receiving-20261009-r1/budget100-20261009/worker169-handoff-once'
OLD = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/worker163-candidate'
TASK = 'qf-freqtrade-adoption-20261010-handoff-observe-001'
SOURCE = 'codex-ft-adoption-handoff-20261010'
INPUT = 'INPUT.json'
VERSION = '1.1.23.169'
GENERATION = '73c28c6cd7554d05af21f3aeeae9b80a'
PACKAGE = '31c15eaa3bcea5e456aa60d1ba92b9fff7c59e2f4f78e9480391c1e157621af4'
WORKER_SOURCE = '49d2d1e6b7d9ba65e2251629c62bbd80d7be0191037fb34f11f9a26a51858e2a'
MANIFEST_RAW = '28d323c8d7d0d2d6c78b8f9a4b91e7257ad8b81377451778742e2bdec2482274'
MANIFEST_ID = '3c7102657037f399f885abfb520b58c1cd09ab5cc1a1f9572a2f62a4d41acc7e'
COMMON_SHA = '4749222939d3cb1382db254ae031d6bf7b272ac9607d5faf2732ff6a9bdcbfeb'
PROFILE_SHA = 'bccb0e53aa5b811ce91f1451492e90b76fdfb58d5ece92f90a7f4db8fffd1995'
COLLECTOR_SHA = '1688b66c96dcd40600a42f14cb0184ffca6943c7b58d3bf835593d5a52042549'
GATE_SHA = 'e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87'
SEED_SHA = 'f06882f7e1da8ff28f4546b87750a89503cfc74bfd06fc0ca6b03cc24909ee35'
BUILDER = '019e40ff-ce83-7791-9a83-5768cfa08586'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def require_generation():
    # Bind only from Main's real activation receipt, then independently review
    # the changed caller hash. No environment/CLI generation override exists.
    need(isinstance(GENERATION, str) and len(GENERATION) == 32
         and all(ch in '0123456789abcdef' for ch in GENERATION)
         and GENERATION not in {'11f7a7f66d294bc2bac50c486f589b2c', '99fd948a049b48cebb61a52ed9ddf344', '6394497aa9ea43a284bc9cf375392ead', 'ecc31737e15047e3b30515d6ea3a8657'},
         'NOT_READY_GENERATION')


def original_common():
    path = OLD / 'maintenance010_common.py'
    need(sha(path.read_bytes()) == COMMON_SHA, 'original_common_identity')
    spec = importlib.util.spec_from_file_location('d169_original_common', path)
    common = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(common)
    common.TASK = TASK  # Process-local reader selector, never edit original010.
    return common


def functions(raw, names, namespace, filename):
    tree = ast.parse(raw)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    need(len(nodes) == len(names), 'original_function_set')
    exec(compile(ast.Module(body=nodes, type_ignores=[]), filename, 'exec'), namespace)
    return namespace


def original_response(common):
    path = BASE / 'original_profile_once.py'
    raw = common.pinned(path, PROFILE_SHA)
    return functions(raw, ('command', 'accepted'), dict(globals()), str(path))


def exact_payload(raw, seed_raw):
    need(sha(seed_raw) == SEED_SHA, 'frozen_diagnostic_seed_identity')
    seed = json.loads(seed_raw)
    expected = {key: seed[key] for key in ('task_type', 'target_node', 'require_worker_version', 'params')}
    expected.update(task_id=TASK, priority=30)
    need(json.loads(raw) == expected, 'exact_frozen_params_required')
    return expected


def fresh(node, now=None, require_manifest=True):
    require_generation()
    now = now or datetime.now(timezone.utc)
    stamp = node.get('timestamp') or node.get('last_seen')
    when = datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))
    need(when.tzinfo is not None and 0 <= (now-when).total_seconds() < 120, 'worker_not_fresh')
    need(node.get('worker_version') == VERSION and node.get('package_hash') == PACKAGE
         and node.get('runtime_source_hash') == WORKER_SOURCE, 'worker169_identity')
    if require_manifest:
        need(node.get('manifest_identity_hash') == MANIFEST_ID, 'worker_manifest_identity')
    need(node.get('runtime_instance_id') == GENERATION
         and node.get('worker_generation', GENERATION) == GENERATION, 'fixed_generation_required')
    need(node.get('canonical_authoritative') is True, 'canonical_worker_required')
    need(not node.get('current_task') and not node.get('current_claim_id'), 'worker_busy_no_intent')
    return {'generation': GENERATION, 'timestamp': stamp, 'version': VERSION,
            'package_hash': PACKAGE, 'source_hash': WORKER_SOURCE, 'manifest_identity_hash': MANIFEST_ID}


def snapshot(common):
    require_generation()
    paths = {'latest_node_state': ROOT/'14_ledgers/latest_node_state.json',
             'durable': ROOT/'14_ledgers/durable_worker_autonomy_state.json',
             'intervention': ROOT/'14_ledgers/worker_upgrade_intervention_state.json',
             'manifest': ROOT/'11_packages/local-worker-client_windows_v1_manifest.json',
             'topology': ROOT/'09_configs/quant_fabric_topology_v1.json'}
    raw = {key: common.read(path) for key, path in paths.items()}
    values = {key: json.loads(value) for key, value in raw.items()}
    need(sha(raw['manifest']) == MANIFEST_RAW, 'published_manifest_drift')
    node = values['latest_node_state']['workers']['local-01']
    identity = fresh(node)
    need(node.get('startup_owner') == 'task_scheduler_worker_host', 'startup_owner')
    durable = values['durable']['workers']['local-01']
    # The original durable view can omit heartbeat timestamps/manifest identity.
    for key, expected in (('worker_version', VERSION), ('package_hash', PACKAGE),
                          ('runtime_source_hash', WORKER_SOURCE), ('runtime_instance_id', GENERATION)):
        need(durable.get(key) == expected, 'durable_identity:' + key)
    need(durable.get('canonical_authoritative') is True
         and durable.get('worker_generation', GENERATION) == GENERATION
         and not durable.get('current_task') and not durable.get('current_claim_id')
         and durable.get('blockers') == [], 'durable_not_converged_idle')
    when = datetime.fromisoformat(str(values['durable'].get('generated_at')).replace('Z', '+00:00'))
    need(when.tzinfo is not None and 0 <= (datetime.now(timezone.utc)-when).total_seconds() < 300,
         'durable_not_fresh')
    gate_path = ROOT/'10_scripts/worker_dispatch_gate.py'
    gate = types.ModuleType('original_worker169_gate')
    gate.__file__ = str(gate_path)
    exec(compile(common.pinned(gate_path, GATE_SHA), str(gate_path), 'exec'), gate.__dict__)
    decision = gate.evaluate_worker_dispatch('local-01', required_version=VERSION,
        require_idle=True, root=ROOT, snapshots=values,
        task_risk_class='OBSERVABILITY_READ_ONLY', task_type='worker_system_observability')
    need(decision.get('dispatch_eligible') is True and decision.get('blockers') == [], 'original_pool_refuses')
    for key, path in paths.items():
        need(sha(common.read(path)) == sha(raw[key]), 'sampling_changed')
    return {'observed_utc': common.utc(), 'worker': identity, 'gate': decision,
            'sources': {key: {'path': str(paths[key]), 'sha256': sha(value)} for key, value in raw.items()}}


def no_prior(base, mode):
    for name in (mode+'.intent.json', mode+'.result.json', mode+'.stdout', mode+'.stderr'):
        need(not os.path.lexists(base/name), 'prior_attempt_reconcile_no_retry')
    if mode == 'dryrun':
        need(not os.path.lexists(base/'ingest.intent.json'), 'ingest_already_attempted')


def existing_task(db):
    """Complete canonical snapshot; bounded metadata pages then exact-key payload reads."""
    import time

    # The original common.database BEGIN and preceding ceiling read own this snapshot.
    need(db.in_transaction, 'task_history_snapshot_required')
    page_size, max_pages = 128, 128
    total_end = time.monotonic() + 30.0
    index = 'sqlite_autoindex_outbox_2'
    ledger = str(ROOT / '14_ledgers/tasks.jsonl')

    def query(sql, parameters=()):
        end = min(total_end, time.monotonic() + 5.0)
        need(time.monotonic() < end, 'task_history_total_deadline')
        db.set_progress_handler(lambda: int(time.monotonic() >= end), 10000)
        rows = db.execute(sql, parameters).fetchall()
        # SQLite's VM callback alone cannot bound a slow I/O wait or a short query.
        need(time.monotonic() < end, 'task_history_read_deadline')
        return rows

    try:
        columns = query("PRAGMA index_info('sqlite_autoindex_outbox_2')")
        need([row[2] for row in columns] == ['commit_seq', 'ordinal'], 'task_history_index_contract')
        last = None
        for _ in range(max_pages):
            sql = 'SELECT commit_seq, ordinal, ledger_path FROM outbox INDEXED BY ' + index
            parameters = ()
            if last is not None:
                sql += ' WHERE (commit_seq, ordinal) > (?, ?)'
                parameters = last
            sql += ' ORDER BY commit_seq, ordinal LIMIT ?'
            rows = query(sql, (*parameters, page_size))
            keys = []
            for seq, ordinal, path in rows:
                need(type(seq) is int and type(ordinal) is int and isinstance(path, str),
                     'task_history_invalid_metadata')
                key = (seq, ordinal)
                need(last is None or key > last, 'task_history_key_order')
                last = key
                if path == ledger:
                    keys.append(key)
            if keys:
                # CROSS JOIN fixes wanted keys as the outer loop; unique-key SEARCH is
                # independent of large unrelated payloads. Never filter status/projection.
                values = ','.join('(?, ?)' for _ in keys)
                sql = ('WITH wanted(commit_seq, ordinal) AS (VALUES ' + values + ') '
                    'SELECT 1 FROM wanted CROSS JOIN outbox AS o INDEXED BY ' + index + ' '
                    'WHERE o.commit_seq = wanted.commit_seq AND o.ordinal = wanted.ordinal '
                    "AND CASE WHEN o.ledger_path = ? THEN json_extract(o.payload_json, '$.task_id') END = ?")
                parameters = tuple(value for key in keys for value in key) + (ledger, TASK)
                if query(sql, parameters):
                    return True
            if len(rows) < page_size:
                return False
        # A full last page is not evidence that no more history exists.
        raise ValueError('task_history_page_budget_exhausted')
    finally:
        # invoke() closes this connection next. Do not leave an extended watchdog behind.
        db.set_progress_handler(lambda: 1, 1)


def invoke(common, response, mode, review_sha):
    require_generation()
    no_prior(BASE, mode)
    if mode == 'ingest':
        prior = json.loads(common.read(BASE/'dryrun.result.json'))
        intent = json.loads(common.pinned(BASE/'dryrun.intent.json', prior['intent_sha256']))
        need(prior.get('state') == 'RETURNED_CONFIRMED' and prior.get('returncode') == 0
             and prior.get('review_sha256') == review_sha and intent.get('review_sha256') == review_sha
             and intent.get('task_id') == TASK and intent['worker']['generation'] == GENERATION
             and prior.get('commit_seq') is None, 'same_review_dryrun_required')
        response['accepted'](common.pinned(BASE/'dryrun.stdout', prior['stdout_sha256']), True)
        common.pinned(BASE/'dryrun.stderr', prior['stderr_sha256'])
    sample = snapshot(common)
    db = common.database()
    try:
        floor = common.ceiling(db)
        need(not existing_task(db), 'existing_task_reconcile_no_retry')
    finally:
        db.close()
    intent = {'task_id': TASK, 'mode': mode, 'started_utc': common.utc(),
              'worker': sample['worker'], 'pool': sample, 'pre_call_canonical_ceiling': floor,
              'review_sha256': review_sha, 'input_sha256': sha(common.read(BASE/INPUT)),
              'state': 'SINGLE_INTENT_NO_RETRY_ON_UNKNOWN', 'Provider_calls_authorized': 0,
              'heavy_write_or_2GB_window_qualification': False}
    intent_raw = encode(intent)
    common.exclusive(BASE/(mode+'.intent.json'), intent_raw)
    result = {'task_id': TASK, 'mode': mode, 'review_sha256': review_sha,
              'intent_sha256': sha(intent_raw), 'state': 'UNKNOWN_RECONCILE_NO_RETRY', 'commit_seq': None}
    try:
        snapshot(common)  # No automatic governance interruption after intent.
        with (BASE/(mode+'.stdout')).open('xb') as out, (BASE/(mode+'.stderr')).open('xb') as err:
            run = subprocess.run(response['command'](common, mode == 'dryrun'), stdout=out, stderr=err,
                timeout=120, env=dict(os.environ, QF_ROOT=str(ROOT), PYTHONDONTWRITEBYTECODE='1'))
            out.flush(); os.fsync(out.fileno())
            err.flush(); os.fsync(err.fileno())
        raw = common.read(BASE/(mode+'.stdout'))
        result.update(returncode=run.returncode, stdout_sha256=sha(raw),
                      stderr_sha256=sha(common.read(BASE/(mode+'.stderr'))))
        need(run.returncode == 0, 'entry_nonzero_reconcile')
        _, commit = response['accepted'](raw, mode == 'dryrun')
        need(commit is None or commit > floor, 'stale_commit')
        result.update(state='RETURNED_CONFIRMED', commit_seq=commit)
    except Exception as exc:
        result.update(error_type=type(exc).__name__, error_code='CALL_OR_OBSERVATION_UNKNOWN_NO_RETRY')
    result['finished_utc'] = common.utc()
    common.exclusive(BASE/(mode+'.result.json'), encode(result))
    return result


def validate_material(common, review_sha):
    require_generation()
    review = json.loads(common.pinned(BASE/'REVIEW.json', review_sha))
    need(review.get('verdict') == 'QUALIFIED_EXACT_WORKER169_HANDOFF_ONCE'
         and review.get('task_id') == TASK and review.get('blocking_findings') == [], 'independent_review_required')
    need(isinstance(review.get('reviewer_thread_id'), str)
         and review['reviewer_thread_id'] not in ('', BUILDER), 'independent_reviewer_required')
    for key in ('Provider_authorized', 'research_grant', 'Hermes_signature', 'resource_grant'):
        need(review.get(key) is False, 'technical_scope_only:' + key)
    for name in ('d_once.py', 'collect.py', INPUT, 'DEPENDENCIES.json',
                 'DIAGNOSTIC_TASK.NOT_ISSUED.json', 'original_profile_once.py'):
        need(review.get('files', {}).get(name) == sha(common.read(BASE/name)), 'review_file_identity:' + name)
    exact_payload(common.read(BASE/INPUT), common.read(BASE/'DIAGNOSTIC_TASK.NOT_ISSUED.json'))
    dependencies = json.loads(common.read(BASE/'DEPENDENCIES.json'))
    need(dependencies.get('fixed_generation') == GENERATION, 'dependency_generation_binding')
    need(dependencies['original_entry_pins'] == common.PINS, 'original_entry_pins')
    for path, digest in ((common.SCOPE, common.PINS['scope']), (common.OWNER, common.PINS['owner']),
                         (common.BOOT, common.PINS['bootstrap']), (common.CLI, common.PINS['CLI']),
                         (ROOT/'11_packages/local-worker-client_windows_v1.zip', PACKAGE),
                         (ROOT/'11_packages/local-worker-client_windows_v1_manifest.json', MANIFEST_RAW)):
        common.pinned(path, digest)


def main():
    require_generation()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('dryrun', 'ingest'), required=True)
    parser.add_argument('--review-sha256', required=True)
    args = parser.parse_args()
    need(Path(__file__).resolve().parent == BASE, 'fixed_hub_location_required')
    need(os.environ.get('QF_ROOT') in (None, '', str(ROOT)), 'root_override')
    common = original_common()
    validate_material(common, args.review_sha256)
    response = original_response(common)
    fd = os.open(BASE/'invocation.lock', os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        result = invoke(common, response, args.mode, args.review_sha256)
    print(json.dumps(result))
    return 0 if result['state'] == 'RETURNED_CONFIRMED' else 2


if __name__ == '__main__':
    raise SystemExit(main())
