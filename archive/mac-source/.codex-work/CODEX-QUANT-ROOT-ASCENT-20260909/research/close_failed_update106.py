"""Owner-delegated, one-attempt maintenance closure; never a Worker result."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import sqlite3
import stat
import tempfile
import urllib.request

ROOT = Path('/opt/quant-fabric')
D = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
CANDIDATE = D/'research/maintenance-close-candidate'
TASK = 'root-ascent-20260909-worker-v106-update-001'
RETRY = 'root-ascent-20260909-worker-v106-update-002'
BASE = '6aec8e4d8321b8cdfe12491ccdb984ae2c2369e1793a8163a243b76835e7a75d'
NEW = '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97'
HELPER = 'c453360fb0ea54b1cfc2a2c0d960847383dd74450c532e4d049c99aff452d924'
KERNEL = ROOT/'10_scripts/v8_canonical_kernel.py'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path, maximum=1024*1024):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= maximum,
            'regular_bounded_file:'+str(path))
    return path.read_bytes()


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def durable(path, value):
    raw = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False)+'\n').encode()
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    sync_dir(path.parent)
    return sha(raw)


def install(raw, metadata):
    fd, temporary = tempfile.mkstemp(prefix='.maintenance-kernel-', dir=KERNEL.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fchmod(stream.fileno(), metadata['mode'])
            os.fchown(stream.fileno(), metadata['uid'], metadata['gid'])
            os.fsync(stream.fileno())
        for key, value in metadata['xattrs'].items():
            os.setxattr(temporary, key, bytes.fromhex(value))
        os.replace(temporary, KERNEL)
        sync_dir(KERNEL.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def connection():
    conn = sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',
                           uri=True, timeout=10)
    conn.execute('PRAGMA query_only=ON')
    return conn


def inputs(helper, conn=None):
    owned = conn is None
    conn = connection() if owned else conn
    try:
        history = helper.transaction_history(conn, ROOT, TASK)
    finally:
        if owned:
            conn.close()
    tasks = [row for row in history if row['ledger'] == 'tasks.jsonl']
    indexes = [row for row in history if row['ledger'] == 'evidence_index.jsonl']
    require(bool(tasks) and len(indexes) == 1, 'task_or_evidence_ambiguous')
    basename = indexes[0]['row']['stored_as']
    require(Path(basename).name == basename, 'evidence_basename')
    evidence = read(ROOT/'03_evidence/inbox'/basename)
    runtime = json.loads(read(ROOT/'14_ledgers/latest_node_state.json', 4*1024*1024))['workers']['local-01']
    return history, tasks[-1], indexes[0], evidence, runtime


def host_proof():
    proof = {}
    for field, expected in (('instance-id', 'i-j6c5p1lit9c8w4oq4wlr'),
                            ('region-id', 'cn-hongkong'), ('eipv4', '47.239.19.85')):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+field, timeout=3) as response:
            value = response.read(256).decode().strip()
        require(value == expected, 'target_identity:'+field)
        proof[field] = value
    proof['hostname'] = socket.gethostname()
    require(sha(read(ROOT/'00_root_seed/current_root_package.json')) ==
        'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d', 'root_pointer_changed')
    return proof


def restored_kernel_probe(preimage, operation):
    old = load_module('restored_maintenance_kernel', preimage)
    with tempfile.TemporaryDirectory(prefix='isolated-restore-', dir=operation) as temporary:
        root = Path(temporary)
        command = ('synthetic-restore-control', 'builder_restore_probe',
                   [(root/'14_ledgers/tasks.jsonl', {'event':'SYNTHETIC_ONLY','task_id':'CONTROL'})])
        first = old.submit_command(*command, root=root)
        second = old.submit_command(*command, root=root)
        require(second['idempotent'] and first['commit_sha256'] == second['commit_sha256'],
                'restored_kernel_dedup_failed')
        require(len((root/'14_ledgers/tasks.jsonl').read_text().splitlines()) == 1,
                'restored_kernel_projection_failed')
    return {'status':'PASS', 'scope':'isolated_original_kernel_commit_projection_and_replay',
            'production_evidence':False}


def apply():
    target = host_proof()
    old_raw = read(KERNEL)
    new_raw = read(CANDIDATE/'v8_canonical_kernel.py')
    require(sha(old_raw) == BASE and sha(new_raw) == NEW, 'kernel_source_cas')
    require(sha(read(CANDIDATE/'maintenance_stage_failure_close.py')) == HELPER, 'helper_pin')
    helper = load_module('maintenance_close_planner', CANDIDATE/'maintenance_stage_failure_close.py')
    history, task, index, raw, runtime = inputs(helper)
    now = datetime.now(timezone.utc)
    name = 'maintenance-close106-'+now.strftime('%Y%m%dT%H%M%SZ')
    auth = dict(schema_version='maintenance_stage_failure_close_authorization_v1',
        authorization_id=name, approved_by='OpenAI Codex under CODEX-QUANT-ROOT-ASCENT-20260909 Owner-delegated engineering authority',
        status='APPROVED', action=helper.ACTION, task_id=TASK, node_id='local-01',
        claim_id=task['row']['claim_id'], worker_generation=task['row']['worker_generation'],
        task_commit_seq=task['commit_seq'], task_payload_sha256=task['payload_sha256'],
        task_projection_sha256=task['projection_sha256'],
        evidence_id=index['row']['evidence_id'], evidence_commit_seq=index['commit_seq'],
        evidence_payload_sha256=index['payload_sha256'], evidence_projection_sha256=index['projection_sha256'],
        evidence_sha256=index['row']['content_sha256'],
        original_runtime_identity=helper.identity(index['row']['producer_attestation']['runtime_identity']),
        replacement_runtime_identity=helper.identity(runtime),
        target_identity={key:task['row']['params'][key] for key in helper.TARGET_KEYS},
        issued_at=now.isoformat(), expires_at=(now+timedelta(minutes=15)).isoformat(), retry_task_id=RETRY)
    auth_sha = helper.digest(auth)
    plan = helper.prepare_close(history, raw, auth, auth_sha, runtime, now)
    operation = D/'research'/name
    operation.mkdir(mode=0o700)
    st = KERNEL.stat()
    metadata = dict(mode=stat.S_IMODE(st.st_mode), uid=st.st_uid, gid=st.st_gid,
        xattrs={key:os.getxattr(KERNEL,key).hex() for key in os.listxattr(KERNEL)})
    with (operation/'kernel.preimage.py').open('xb') as stream:
        stream.write(old_raw)
        stream.flush()
        os.fsync(stream.fileno())
    durable(operation/'PREIMAGE.json', {'base_sha256':BASE, 'candidate_sha256':NEW,
        'helper_sha256':HELPER,'metadata':metadata,'target_identity':target,
        'root_and_economic_gates_unchanged':True})
    durable(operation/'AUTHORIZATION.json', auth)
    durable(operation/'PLAN.json', plan)
    restore = restored_kernel_probe(operation/'kernel.preimage.py', operation)
    receipt = dict(operation=str(operation), authorization_sha256=auth_sha,
        kernel_before=BASE, kernel_after=NEW, restore_probe=restore, formal_acceptance=False,
        no_worker_result_created=True, no_economic_execution=True,
        live_api_processes_restarted=False, current_api_cached_kernel_behavior_unchanged=True)
    try:
        require(sha(read(KERNEL)) == BASE, 'kernel_changed_before_install')
        install(new_raw, metadata)
        kernel = load_module('maintenance_conditional_kernel', KERNEL)
        def precommit(conn):
            current, _, _, evidence, node = inputs(helper, conn)
            fresh = helper.prepare_close(current, evidence, auth, auth_sha, node, datetime.now(timezone.utc))
            require(fresh == plan, 'approved_plan_changed')
        committed = kernel.submit_command(plan['command_id'], plan['command_type'],
            [(ROOT/'14_ledgers/tasks.jsonl', plan['record'])], root=ROOT,
            metadata=plan['metadata'], precommit_check=precommit)
        receipt.update(status='MAINTENANCE_LIFECYCLE_COMMITTED_WAITING_REAL_RELEASE', command=committed,
                       completed_at=datetime.now(timezone.utc).isoformat())
        durable(operation/'RECEIPT.json', receipt)
    except Exception as exc:
        committed_after_error, status_error = 'UNKNOWN', None
        conn = None
        try:
            conn = connection()
            committed_after_error = conn.execute(
                'SELECT commit_seq,commit_sha256 FROM commits WHERE command_id=?',
                (plan['command_id'],)).fetchone()
        except Exception as status_exc:
            status_error = type(status_exc).__name__
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception as close_exc:
                    status_error = type(close_exc).__name__
        restored, rollback_probe, restore_error = False, None, None
        try:
            current_sha = sha(read(KERNEL))
            if current_sha == NEW:
                install(old_raw, metadata)
                restored = sha(read(KERNEL)) == BASE
            elif current_sha == BASE:
                restored = True
            if restored:
                rollback_probe = restored_kernel_probe(KERNEL, operation)
        except Exception as restore_exc:
            restore_error = type(restore_exc).__name__
        receipt.update(status='APPLY_FAILED', error_class=type(exc).__name__,
            code_restored=restored, restored_behavior=rollback_probe,
            canonical_command_after_failure=committed_after_error,
            canonical_status_error_class=status_error, restore_error_class=restore_error,
            rollback_does_not_undo_canonical_history=True)
        try:
            durable(operation/'FAILURE.json', receipt)
        except Exception as receipt_exc:
            receipt['failure_receipt_error_class'] = type(receipt_exc).__name__
            print(json.dumps(receipt, sort_keys=True))
        raise
    print(json.dumps(receipt, sort_keys=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true', required=True)
    parser.parse_args()
    apply()
