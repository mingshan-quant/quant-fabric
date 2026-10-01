"""Independent synthetic-only probes. No builder fixture or real raw export."""
import ast
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
from unittest.mock import patch

OWN = Path(__file__).resolve().parent
SNAP = OWN / sys.argv[1]
RUN = OWN / sys.argv[2]
RUN.mkdir(exist_ok=False)
NOW = datetime(2026, 9, 9, 12, tzinfo=timezone.utc)
TID = 'independent-maintenance-old'
RESULTS = []


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


m = load('independent_close', SNAP / 'maintenance_stage_failure_close.py')
k = load('independent_kernel', SNAP / 'v8_canonical_kernel.py')
oldk = load('independent_old_kernel', SNAP / 'base/v8_canonical_kernel.py')


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def when(seconds):
    return (NOW + timedelta(seconds=seconds)).isoformat()


def identities(generation):
    return dict(worker_version='1.1.23.105', package_hash='a' * 64,
                runtime_source_hash='b' * 64, manifest_identity_hash='c' * 64,
                runtime_instance_id=generation)


def history(root):
    with k._connect(root) as conn:
        return m.transaction_history(conn, root, TID)


def submit(root, command, ledger, row):
    return k.submit_command(command, 'independent_fixture',
                            [(root / '14_ledgers' / ledger, row)], root=root)


def fixture(root, change_task=None, change_doc=None, change_att=None):
    original = identities('synthetic-old-generation')
    replacement = identities('synthetic-restarted-generation')
    target = dict(target_worker_version='1.1.23.106', package_hash='d' * 64,
                  source_hash='e' * 64, manifest_identity_hash='f' * 64)
    params = dict(target, bootstrap_self_update_staging=True,
                  handler_schema='worker_self_update_stage_v1', no_trading=True,
                  research_only=True, live_forbidden=True, forward_forbidden=True,
                  dry_run_forbidden=True, deploy_forbidden=True)
    task = dict(task_id=TID, task_type='worker_self_update', status='running',
                task_risk_class='RECOVERY_SAFE', target_node='local-01',
                claimed_by='local-01', claim_id='synthetic-old-claim',
                worker_generation=original['runtime_instance_id'],
                lease_fencing_required=True, lease_expires_at=when(-5),
                claimed_at=when(-300), timestamp=when(-300), params=params)
    if change_task:
        change_task(task)
    submit(root, 'seed-initial-task', 'tasks.jsonl', task)
    # Real kernel behavior: a copied lifecycle retains previous _v8_* tags in
    # the command record; the next projected row overwrites only reserved tags.
    copied = copy.deepcopy(history(root)[-1]['row'])
    copied['timestamp'] = when(-290)
    submit(root, 'seed-copied-lifecycle', 'tasks.jsonl', copied)
    doc = dict(schema_version='worker_self_update_evidence_v2',
               task_type='worker_self_update', task_id=TID, node_id='local-01',
               current_runtime_instance_id=original['runtime_instance_id'],
               current_runtime_source_hash=original['runtime_source_hash'],
               current_version=original['worker_version'], status_ok=False,
               update_state='STAGE_FAILED', activation_pending=False,
               restart_after_result=False, error='The read operation timed out',
               started_at=when(-250), finished_at=when(-220))
    if change_doc:
        change_doc(doc)
    raw = canonical(doc).encode()
    sha = hashlib.sha256(raw).hexdigest()
    att = dict(attestation_status='VERIFIED', authenticated_scope='node_bound',
               conflicts=[], runtime_identity_match=True,
               lineage=dict(task_id=TID, claim_id=task['claim_id']),
               runtime_identity=original,
               artifact_binding=dict(hub_computed=True, bound=True, artifact_sha256=sha))
    if change_att:
        change_att(att)
    index = dict(task_id=TID, evidence_id='synthetic-evidence',
                 evidence_type='worker_self_update', node_id='local-01',
                 content_sha256=sha, timestamp=when(-210), producer_attestation=att)
    submit(root, 'seed-evidence', 'evidence_index.jsonl', index)
    rows = history(root)
    task_item = [r for r in rows if r['ledger'] == 'tasks.jsonl'][-1]
    item = rows[-1]
    runtime = dict(replacement, node_id='local-01', canonical_authoritative=True,
                   credential_scope='node_bound', identity_conflict=False,
                   startup_owner='task_scheduler_worker_host', current_task=TID,
                   current_claim_id=task['claim_id'], process_started_at=when(-180),
                   timestamp=when(-10))
    auth = dict(schema_version='maintenance_stage_failure_close_authorization_v1',
                authorization_id='SYNTHETIC-ONLY-NOT-AUTHORIZATION',
                approved_by='independent-local-fixture', status='APPROVED',
                action='supersede_failed_update_attempt_then_retry_once',
                task_id=TID, node_id='local-01', claim_id=task['claim_id'],
                worker_generation=original['runtime_instance_id'],
                task_commit_seq=task_item['commit_seq'],
                task_payload_sha256=task_item['payload_sha256'],
                task_projection_sha256=task_item['projection_sha256'],
                evidence_id=index['evidence_id'], evidence_commit_seq=item['commit_seq'],
                evidence_payload_sha256=item['payload_sha256'], evidence_sha256=sha,
                evidence_projection_sha256=item['projection_sha256'],
                original_runtime_identity=original, replacement_runtime_identity=replacement,
                target_identity=target, issued_at=when(0), expires_at=when(600),
                retry_task_id='independent-maintenance-retry')
    return rows, raw, auth, runtime


def plan(inputs):
    rows, raw, auth, runtime = inputs
    return m.prepare_close(rows, raw, auth, digest(auth), runtime, NOW)


def refused(call):
    try:
        call()
    except (m.Refused, ValueError) as exc:
        return str(exc)
    raise AssertionError('unexpected acceptance')


def run(name, function):
    try:
        with tempfile.TemporaryDirectory(prefix=name + '-', dir=RUN) as directory:
            detail = function(Path(directory))
        RESULTS.append(dict(name=name, met=True, detail=detail))
    except Exception as exc:
        RESULTS.append(dict(name=name, met=False, error=type(exc).__name__ + ':' + str(exc)))
    print(json.dumps(RESULTS[-1]), flush=True)


def close(root, inputs, before=None):
    proposal = plan(inputs)
    _, raw, auth, runtime = inputs
    def check(conn):
        assert conn.in_transaction
        if before:
            before(conn)
        fresh = m.transaction_history(conn, root, TID)
        assert m.prepare_close(fresh, raw, auth, digest(auth), runtime, NOW) == proposal
    return k.submit_command(proposal['command_id'], proposal['command_type'],
                            [(root / '14_ledgers/tasks.jsonl', proposal['record'])],
                            root=root, metadata=proposal['metadata'], precommit_check=check)


def positive(root):
    inputs = fixture(root)
    initial = copy.deepcopy(inputs)
    row = plan(inputs)['record']
    assert initial == inputs
    for key in ('params', 'claim_id', 'worker_generation', 'lease_expires_at'):
        assert row[key] == inputs[0][-2]['row'][key]
    assert row['status'] == 'superseded' and not any(n.startswith('result_') for n in row)
    bare = {a:b for a,b in inputs[0][-2]['row'].items() if not a.startswith('_v8_')}
    assert digest(bare) != inputs[0][-2]['payload_sha256']
    before = [(r['commit_seq'], r['projection_json']) for r in inputs[0]]
    first = close(root, inputs)
    second = close(root, inputs, before=lambda _: (_ for _ in ()).throw(AssertionError('replay callback')))
    assert second['idempotent'] and first['commit_seq'] == second['commit_seq']
    after = history(root)
    assert before == [(r['commit_seq'], r['projection_json']) for r in after[:-1]]
    assert all(r['ledger'] != 'results.jsonl' for r in after)
    return dict(copied_prior_v8_tags_valid=True, append_only=True, no_worker_result=True,
                idempotent_same_commit=True, callbacks_skipped_only_for_existing_command=True)


run('positive_copy_tags_no_fake_result', positive)

for name, kind, mutation in [
    ('unexpired_lease', 'task', lambda x:x.update(lease_expires_at=when(1))),
    ('protected_task', 'task', lambda x:x.update(protected=True)),
    ('research_task', 'task', lambda x:x.update(task_type='backtest')),
    ('economic_permission', 'task', lambda x:x['params'].update(live_forbidden=False)),
    ('cross_claim_attestation', 'att', lambda x:x['lineage'].update(claim_id='other-claim')),
    ('old_runtime_source_conflict', 'doc', lambda x:x.update(current_runtime_source_hash='0'*64)),
    ('old_runtime_version_conflict', 'doc', lambda x:x.update(current_version='1.1.23.106')),
    ('old_runtime_generation_conflict', 'doc', lambda x:x.update(current_runtime_instance_id='other-generation')),
    ('activation_pending', 'doc', lambda x:x.update(activation_pending=True)),
    ('restart_pending', 'doc', lambda x:x.update(restart_after_result=True)),
    ('non_transport_failure', 'doc', lambda x:x.update(error='sha256 mismatch')),
]:
    def probe(root, kind=kind, mutation=mutation):
        kwargs = {'change_' + kind:mutation}
        return refused(lambda:plan(fixture(root, **kwargs)))
    run(name, probe)


def raw_binding(root):
    inputs = list(fixture(root))
    inputs[1] += b' '
    return refused(lambda:plan(inputs))


run('raw_byte_hash_change', raw_binding)


def authorization_and_runtime(root):
    inputs = fixture(root)
    rows, raw, auth, runtime = inputs
    outcomes = {}
    outcomes['wrong_auth_hash'] = refused(lambda:m.prepare_close(rows,raw,auth,'0'*64,runtime,NOW))
    for name, changes in [('stale', {'timestamp':when(-181)}),
                          ('old_generation', identities('synthetic-old-generation')),
                          ('cross_claim', {'current_claim_id':'other'}),
                          ('unauthenticated', {'canonical_authoritative':False})]:
        changed = dict(runtime, **changes)
        outcomes[name] = refused(lambda:m.prepare_close(rows,raw,auth,digest(auth),changed,NOW))
    expired = dict(auth, expires_at=when(0))
    outcomes['expired_auth'] = refused(lambda:m.prepare_close(rows,raw,expired,digest(expired),runtime,NOW))
    return outcomes


run('authorization_and_runtime_boundaries', authorization_and_runtime)


def precommit_race(root, mode):
    inputs = fixture(root)
    before_count = len(inputs[0])
    if mode == 'result':
        submit(root, 'late-result', 'results.jsonl', dict(task_id=TID,status='failed',claim_id='synthetic-old-claim'))
    else:
        renewal = copy.deepcopy(inputs[0][-2]['row'])
        renewal['lease_expires_at'] = when(300)
        submit(root, 'lease-renewal', 'tasks.jsonl', renewal)
    reason = refused(lambda:close(root, inputs))
    rows = history(root)
    assert len(rows) == before_count + 1
    assert not any(r['row'].get('maintenance_closure') for r in rows)
    return reason


run('result_committed_before_callback', lambda root:precommit_race(root, 'result'))
run('renewal_committed_before_callback', lambda root:precommit_race(root, 'renewal'))


def concurrent_result(root):
    inputs = fixture(root)
    started = threading.Event()
    busy = threading.Event()
    committed = threading.Event()
    errors = []
    def writer():
        conn = k._connect(root)
        try:
            conn.execute('PRAGMA busy_timeout=40')
            started.set()
            try:
                conn.execute('BEGIN IMMEDIATE')
            except sqlite3.OperationalError as exc:
                assert 'locked' in str(exc)
                busy.set()
            else:
                conn.execute('ROLLBACK')
                raise AssertionError('writer entered during close transaction')
            conn.close()
            late_task = copy.deepcopy(inputs[0][-2]['row'])
            late_task.update(status='failed',result_status='failed')
            k.submit_command('genuine-late-result', 'task_result',
                [(root/'14_ledgers/results.jsonl',dict(task_id=TID,status='failed',claim_id='synthetic-old-claim')),
                 (root/'14_ledgers/tasks.jsonl',late_task)], root=root)
            committed.set()
        except Exception as exc:
            errors.append(str(exc))
        finally:
            conn.close()
    thread = threading.Thread(target=writer)
    def inside(conn):
        thread.start()
        assert started.wait(2) and busy.wait(2)
        assert not committed.is_set()
    close(root, inputs, inside)
    thread.join(5)
    assert not thread.is_alive() and not errors and committed.is_set(), errors
    rows = history(root)
    assert len([r for r in rows if r['ledger']=='results.jsonl']) == 1
    assert len([r for r in rows if r['row'].get('maintenance_closure')]) == 1
    latest = [r for r in rows if r['ledger']=='tasks.jsonl'][-1]['row']
    assert latest['status'] == 'failed'
    _, _, auth, runtime = inputs
    rejection = refused(lambda:m.prepare_retry(latest,auth,digest(auth),runtime,{},NOW,lambda _:False))
    return dict(writer_blocked_inside_callback=True,genuine_result_preserved_after_close=True,
                latest_failed_lifecycle_refuses_retry=rejection,
                limitation='CAS does not prohibit a genuine result committing after close')


run('actual_shared_sqlite_concurrent_result', concurrent_result)


def rollback_and_restore(root):
    k.initialize(root)
    def reject(conn):
        assert conn.in_transaction
        raise m.Refused('independent_abort')
    refused(lambda:k.submit_command('aborted','probe',[(root/'14_ledgers/tasks.jsonl',{'task_id':'abort'})],root=root,precommit_check=reject))
    assert k.status(root)['counts']['commands'] == 0
    assert k.status(root)['counts']['outbox'] == 0
    with patch.object(k, '_append_projection', side_effect=OSError('synthetic disk failure')):
        try:
            k.submit_command('committed-before-projection-error','probe',
                [(root/'14_ledgers/tasks.jsonl',{'task_id':'restore-control','status':'superseded'})],root=root)
        except RuntimeError as exc:
            error = str(exc)
        else:
            raise AssertionError('projection failure not surfaced')
    assert 'v8_projection_failed' in error
    assert k.status(root)['counts']['commands'] == 1
    assert k.status(root)['counts']['pending_outbox'] == 1
    # Restore means loading the exact old source over the same owned database,
    # never restoring/deleting database history.
    oldk.project_pending(root=root)
    assert oldk.status(root)['counts']['pending_outbox'] == 0
    outcome = oldk.submit_command('committed-before-projection-error','probe',
        [(root/'14_ledgers/tasks.jsonl',{'task_id':'restore-control','status':'superseded'})],root=root)
    assert outcome['idempotent']
    assert len((root/'14_ledgers/tasks.jsonl').read_text().splitlines()) == 1
    return dict(callback_abort_atomic=True,old_kernel_replays_committed_new_kernel_outbox=True,
                old_signature_without_callback=True,no_history_restore_or_delete=True)


run('rollback_old_kernel_restore', rollback_and_restore)


def api_and_retry(root):
    inputs = fixture(root)
    row = plan(inputs)['record']
    names = {'result_from_task_lifecycle','task_completion_truth'}
    tree = ast.parse((SNAP/'base/hub_main.py').read_text())
    selected = [n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in selected} == names
    ns = {'STATE_STALE_TASK_STATUSES':{'superseded'},'latest_evidence_by_task':lambda:{TID:inputs[0][-1]['row']}}
    exec(compile(ast.Module(body=selected,type_ignores=[]),'pinned_hub_functions','exec'),ns)
    ns['task_latest_result'] = lambda tid,state:ns['result_from_task_lifecycle'](tid,state)
    assert ns['result_from_task_lifecycle'](TID,row) == {}
    truth = ns['task_completion_truth'](TID,row)
    assert truth['release_current_task'] and not truth['has_result']
    _,_,auth,runtime = inputs
    runtime = dict(runtime,current_task='',current_claim_id='',timestamp=when(1))
    release = dict(task_id=TID,node_id='local-01',current_task_terminal_released=True,timestamp=when(1))
    retry = m.prepare_retry(row,auth,digest(auth),runtime,release,NOW+timedelta(seconds=1),lambda _:False)
    assert retry['task_id'] != TID and retry['params'] == row['params']
    assert not {'claim_id','worker_generation','lease_token','lease_token_sha256'} & set(retry)
    exists = refused(lambda:m.prepare_retry(row,auth,digest(auth),runtime,release,NOW+timedelta(seconds=1),lambda _:True))
    return dict(hub_truth=truth,retry_id_fresh=True,retry_has_no_inherited_claim=True,duplicate_retry=exists)


run('actual_hub_no_fake_result_retry_boundary', api_and_retry)


def corrupt_projection(root):
    inputs = fixture(root)
    with k._connect(root) as conn:
        row = conn.execute('SELECT outbox_id,payload_json FROM outbox ORDER BY commit_seq DESC LIMIT 1').fetchone()
        changed = json.loads(row['payload_json'])
        changed['producer_attestation']['lineage']['claim_id'] = 'corrupt-db-projection'
        conn.execute('UPDATE outbox SET payload_json=? WHERE outbox_id=?',(canonical(changed),row['outbox_id']))
    fresh = history(root)
    m.physical_rows(fresh,TID)
    _,raw,auth,runtime = inputs
    reason = refused(lambda:m.prepare_close(fresh,raw,auth,digest(auth),runtime,NOW))
    assert reason == 'evidence_projection_cas'
    return dict(exact_approved_projection_change_rejected=reason,
                limitation='physical_rows alone is not an original command payload verifier')


run('changed_outbox_vs_approved_projection_pin', corrupt_projection)

summary = dict(snapshot=str(SNAP),sha256=json.loads((SNAP/'READ_PINS.json').read_text())['sha256'],
               synthetic_only=True,real_raw_read=False,production_writes=False,
               builder_tests_executed=False,formal_acceptance=False,
               passed=sum(r['met'] for r in RESULTS),total=len(RESULTS),results=RESULTS)
with (RUN/'RESULTS.json').open('x') as handle:
    json.dump(summary,handle,indent=2,sort_keys=True)
print(json.dumps({'passed':summary['passed'],'total':summary['total']}))
