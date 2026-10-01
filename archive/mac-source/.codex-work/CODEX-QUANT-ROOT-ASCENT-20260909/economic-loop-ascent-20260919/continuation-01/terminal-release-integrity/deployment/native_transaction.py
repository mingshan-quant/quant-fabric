"""Main-owned Hub qualification/CAS transaction. Never imported API or canonical writers."""
import argparse
from datetime import datetime, timezone
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import ssl
import subprocess
import sys
import time
import urllib.request
import uuid

ROOT = Path('/opt/quant-fabric')
UNITS = ('cloud-hub-api.service', 'cloud-hub-api-tls.service')
API = '06_services/cloud-hub-api/main.py'
READER = '10_scripts/reporting_snapshot.py'
ROOT_POINTER = '00_root_seed/current_root_package.json'
PINNED_MANIFEST = '798fbbdf3f7c2964f94f19842783aa08146418ddb4d79a9d753ff215f3dbb133'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def safe_path(root, rel):
    path = Path(rel)
    if path.is_absolute() or '..' in path.parts:
        raise ValueError('UNSAFE_RELATIVE_PATH')
    path = root/path
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError('SYMLINK_PATH')
    path.resolve().relative_to(root.resolve())
    return path


def checked(root, ref):
    path = safe_path(root, ref['path'])
    if not path.is_file() or sha(path.read_bytes()) != ref['sha256']:
        raise ValueError('PIN_MISMATCH:' + ref['path'])
    return path


def load_helper(bundle, plan):
    path = checked(bundle, plan['activation_helper'])
    spec = importlib.util.spec_from_file_location('_reviewed_activation_helpers', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_bundle(bundle, plan):
    if plan['schema'] != 'terminal_release_main_deployment_v1':
        raise ValueError('PLAN_SCHEMA')
    if plan['frozen_manifest']['sha256'] != PINNED_MANIFEST:
        raise ValueError('FROZEN_MANIFEST_IDENTITY')
    frozen = json.loads(checked(bundle, plan['frozen_manifest']).read_bytes())
    if len(frozen['artifacts']) != 18 or {r['path'] for r in frozen['changes']} != {API, READER}:
        raise ValueError('FROZEN_SCOPE')
    for ref in plan['files']:
        checked(bundle, ref)
    for ref in frozen['artifacts']:
        checked(bundle/'terminal-release-integrity', ref)
    if plan['changes'] != frozen['changes']:
        raise ValueError('CAS_BINDING')
    return frozen


def target_identity(root, plan):
    if root != ROOT or root.resolve() != ROOT or socket.gethostname() != 'cloud-hub-01':
        raise ValueError('TARGET_HOST_OR_ROOT')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    expected = {'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}
    for key, value in expected.items():
        with opener.open('http://100.100.100.200/latest/meta-data/'+key, timeout=3) as response:
            if response.read(512).decode().strip() != value:
                raise ValueError('TARGET_METADATA:' + key)
    checked(root, plan['root_pointer'])
    for ref in plan['runtime_pins']:
        checked(root, ref)
    for unit, ref in plan['unit_pins'].items():
        if unit not in UNITS or ref['path'] != '/etc/systemd/system/'+unit:
            raise ValueError('UNIT_SCOPE')
        p = Path(ref['path'])
        if p.is_symlink() or sha(p.read_bytes()) != ref['sha256']:
            raise ValueError('UNIT_PIN')
    return {'hostname': socket.gethostname(), 'root_pointer_sha256': plan['root_pointer']['sha256'], **expected}


def units():
    out = {}
    for unit in UNITS:
        p = subprocess.run(['systemctl', 'show', unit, '-p', 'ActiveState', '-p', 'SubState',
                            '-p', 'MainPID', '-p', 'FragmentPath', '-p', 'WorkingDirectory'],
                           capture_output=True, text=True, timeout=8, check=True)
        out[unit] = dict(line.split('=', 1) for line in p.stdout.splitlines() if '=' in line)
    return out


def active_units():
    value = units()
    if any(row.get('ActiveState') != 'active' or int(row.get('MainPID', '0')) <= 0
           or row.get('WorkingDirectory') != str(ROOT/'06_services/cloud-hub-api')
           or row.get('FragmentPath') != '/etc/systemd/system/'+name for name, row in value.items()):
        raise ValueError('BOTH_API_UNITS_MUST_ALREADY_BE_RUNNING')
    return value


def health(root, plan):
    result = {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://127.0.0.1:18081/health', timeout=3) as response:
        if response.status != 200:
            raise ValueError('HTTP_HEALTH_STATUS')
        result['http'] = json.loads(response.read(65537))
    ca = checked(root, plan['tls']['ca'])
    leaf = checked(root, plan['tls']['certificate'])
    context = ssl.create_default_context(cafile=str(ca))
    if context.check_hostname is not True or context.verify_mode != ssl.CERT_REQUIRED:
        raise ValueError('TLS_VERIFICATION_DISABLED')
    with socket.create_connection(('127.0.0.1', 18443), timeout=3) as raw:
        with context.wrap_socket(raw, server_hostname=plan['tls']['server_name']) as secured:
            expected_der = ssl.PEM_cert_to_DER_cert(leaf.read_text())
            peer_sha = sha(secured.getpeercert(binary_form=True))
            if peer_sha != sha(expected_der):
                raise ValueError('TLS_LOADED_LEAF_MISMATCH')
            secured.sendall(b'GET /health HTTP/1.1\r\nHost: cloud-hub-01\r\nConnection: close\r\n\r\n')
            response = http.client.HTTPResponse(secured)
            response.begin()
            if response.status != 200:
                raise ValueError('TLS_HEALTH_STATUS')
            result['tls'] = json.loads(response.read(65537))
            result['tls_peer_sha256'] = peer_sha
    for transport in ('http', 'tls'):
        body = result[transport]
        if body.get('status') != 'ok' or body.get('service') != 'cloud-hub-api' or body.get('version') != plan['api_version']:
            raise ValueError('HEALTH_SERVICE_IDENTITY')
    return result


def worker_idle(root):
    """Fresh authenticated runtime projection AND no canonical claimed/running task."""
    path = root/'14_ledgers/latest_node_state.json'
    raw = path.read_bytes()
    if len(raw) > 4*1024*1024:
        raise ValueError('WORKER_PROJECTION_SIZE')
    node = json.loads(raw)['workers']['local-01']
    observed = datetime.fromisoformat(node['timestamp'].replace('Z', '+00:00'))
    age = (datetime.now(timezone.utc)-observed).total_seconds()
    if (not 0 <= age <= 90 or node.get('canonical_authoritative') is not True
            or node.get('canonical_runtime_freshness_proven') is not True
            or node.get('latest_observation_authoritative') is not True
            or node.get('identity_conflict') is not False
            or node.get('current_task') or node.get('current_claim_id')):
        raise ValueError('WORKER_NOT_FRESH_AUTHENTICATED_IDLE')
    deadline = time.monotonic()+30
    conn = sqlite3.connect((root/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True, timeout=3)
    try:
        conn.execute('PRAGMA query_only=ON')
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        conn.execute('BEGIN')
        latest = {}
        query = ("SELECT json_extract(payload_json,'$.task_id','$.status','$.claimed_by','$.target_node')"
                 " FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal")
        for index, (payload,) in enumerate(conn.execute(query, (str(root/'14_ledgers/tasks.jsonl'),))):
            if index >= 100000:
                raise ValueError('TASK_METADATA_SCAN_LIMIT')
            tid, status, claimed, target = json.loads(payload)
            if not tid:
                raise ValueError('TASK_METADATA_IDENTITY')
            latest[tid] = (status, claimed, target)
        busy = [tid for tid, (status, claimed, target) in latest.items()
                if status in ('claimed', 'running') and 'local-01' in (claimed, target)]
        if busy:
            raise ValueError('CANONICAL_WORKER_INFLIGHT')
        return {'node': 'local-01', 'timestamp': node['timestamp'], 'age_seconds': age,
                'worker_version': node.get('worker_version'), 'worker_generation': node.get('worker_generation'),
                'projection_sha256': sha(raw), 'canonical_inflight': [], 'query_only': True}
    finally:
        conn.close()


def service(action):
    if action not in ('stop', 'start'):
        raise ValueError('SERVICE_ACTION')
    subprocess.run(['systemctl', action, *UNITS], capture_output=True, timeout=30, check=True)
    state = units()
    if action == 'stop' and any(row.get('ActiveState') != 'inactive' or row.get('MainPID') != '0' for row in state.values()):
        raise ValueError('API_STOP_NOT_CONFIRMED')
    return state


def wait_healthy(root, plan):
    deadline = time.monotonic()+35
    last = None
    while time.monotonic() < deadline:
        try:
            return {'units': active_units(), 'health': health(root, plan)}
        except Exception as exc:
            last = type(exc).__name__
            time.sleep(1)
    raise RuntimeError('API_HEALTH_TIMEOUT:' + str(last))


def qualification(bundle, plan, attempt, helper):
    sandbox = attempt/'native-fixtures'
    source = bundle/'terminal-release-integrity'
    shutil.copytree(source, sandbox)
    test = sandbox/'revision2/test_revision2.py'
    p = subprocess.run([sys.executable, '-B', str(test)], capture_output=True, timeout=75)
    helper.frozen(attempt/'native-tests.stdout', p.stdout)
    helper.frozen(attempt/'native-tests.stderr', p.stderr)
    output = sandbox/'revision2/test-results.json'
    if p.returncode or not output.is_file():
        raise ValueError('NATIVE_TEST_PROCESS_FAILED')
    result = json.loads(output.read_bytes())
    if result['tests'] != 36 or result['errors'] or result['failures']:
        raise ValueError('NATIVE_36_TESTS_FAILED')
    for row in plan['changes']:
        if result['source_hashes'][row['path']] != row['candidate_sha256']:
            raise ValueError('TEST_SOURCE_BINDING')
    helper.frozen(attempt/'native-36.json', output.read_bytes())
    verify_bundle(bundle, plan)
    return {'tests': 36, 'failures': 0, 'errors': 0, 'result_sha256': sha(output.read_bytes()),
            'scope': 'native filesystem and isolated SQLite; synthetic non-economic fixtures'}


def key_behavior(bundle, plan, attempt, helper, label):
    output = attempt/(label+'-key-behavior.json')
    p = subprocess.run([sys.executable, '-B', str(bundle/'native_behavior.py'),
                        '--bundle', str(bundle), '--root', str(ROOT), '--output', str(output)],
                       capture_output=True, timeout=30)
    helper.frozen(attempt/(label+'-behavior.stdout'), p.stdout)
    helper.frozen(attempt/(label+'-behavior.stderr'), p.stderr)
    if p.returncode or not output.is_file():
        raise ValueError('KEY_BEHAVIOR_FAILED:' + label)
    value = json.loads(output.read_bytes())
    if value['tests'] != 4 or value['failures'] or value['errors']:
        raise ValueError('KEY_BEHAVIOR_RESULT:' + label)
    return value


def assert_sources(root, plan, role):
    return {row['path']: sha(checked(root, {'path': row['path'], 'sha256': row[role+'_sha256']}).read_bytes())
            for row in plan['changes']}


def restore(root, bundle, plan, attempt, helper):
    # Preserve any foreign edit; never revert a concurrent Main change.
    for row in plan['changes']:
        live = safe_path(root, row['path']).read_bytes()
        if sha(live) not in (row['preimage_sha256'], row['candidate_sha256']):
            raise ValueError('ROLLBACK_FOREIGN_BYTES_PRESERVED:' + row['path'])
    service('stop')
    for row in reversed(plan['changes']):
        path = safe_path(root, row['path'])
        before = safe_path(bundle/'terminal-release-integrity/revision2/preimage', row['path']).read_bytes()
        after = safe_path(bundle/'terminal-release-integrity/revision2/candidate', row['path']).read_bytes()
        if path.read_bytes() != before:
            helper.replace_checked(path, after, before)
    assert_sources(root, plan, 'preimage')
    service('start')
    live = wait_healthy(root, plan)
    behavior = key_behavior(bundle, plan, attempt, helper, 'restored')
    return {'status': 'RESTORED_PREIMAGE_HEALTH_AND_KEY_BEHAVIOR', 'live': live, 'behavior': behavior,
            'full_business_chain_rollback_proven': False}


def transact(bundle, plan, action):
    helper = load_helper(bundle, plan)
    verify_bundle(bundle, plan)
    identity = target_identity(ROOT, plan)
    plan_sha = sha(helper.encoded(plan))
    directory = bundle.parent/'transactions'/plan_sha[:20]
    directory.mkdir(parents=True, exist_ok=True)
    with helper.lock(directory/'transaction.lock'):
        attempt = directory/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8])
        attempt.mkdir()
        receipt = {'schema': 'terminal_release_deployment_transaction_v1', 'action': action,
                   'at': datetime.now(timezone.utc).isoformat(), 'plan_sha256': plan_sha,
                   'target': identity, 'attempt_path': str(attempt), 'canonical_mutation_by_script': False,
                   'independent_acceptance': False, 'full_live_rollback_exercised': False}
        def done(status):
            receipt['status'] = status
            receipt['finished_at'] = datetime.now(timezone.utc).isoformat()
            helper.frozen(attempt/'outcome.json', helper.encoded(receipt))
            return receipt
        try:
            if action == 'apply' and (directory/'committed.json').exists():
                receipt['previous_commit_sha256'] = sha((directory/'committed.json').read_bytes())
                receipt['current_sources'] = assert_sources(ROOT, plan, 'candidate')
                receipt['health'] = health(ROOT, plan)
                return done('ALREADY_COMMITTED_NO_RESTART')
            if action == 'rollback':
                intent = json.loads((directory/'intent.json').read_bytes())
                if intent['plan_sha256'] != plan_sha:
                    raise ValueError('ROLLBACK_INTENT_IDENTITY')
                if (directory/'restored.json').exists():
                    receipt['current_sources'] = assert_sources(ROOT, plan, 'preimage')
                    receipt['health'] = health(ROOT, plan)
                    return done('ALREADY_RESTORED_NO_RESTART')
                with helper.lock(ROOT/'14_ledgers/task_claim.lock'):
                    # On a live system still require idle. After an interrupted stop,
                    # the durable idle proof plus two stopped APIs permits restoration.
                    state = units()
                    if any(v.get('ActiveState') != 'inactive' for v in state.values()):
                        receipt['idle'] = worker_idle(ROOT)
                    receipt['rollback'] = restore(ROOT, bundle, plan, attempt, helper)
                helper.frozen(directory/'restored.json', helper.encoded(receipt['rollback']))
                return done('ROLLED_BACK_KEY_BEHAVIOR_VERIFIED')
            if action == 'apply' and (directory/'intent.json').exists():
                raise ValueError('PRIOR_INTENT_NO_REPLAY_USE_EXPLICIT_ROLLBACK')
            receipt['current_sources'] = assert_sources(ROOT, plan, 'preimage')
            receipt['native_tests'] = qualification(bundle, plan, attempt, helper)
            receipt['before'] = {'units': active_units(), 'health': health(ROOT, plan)}
            receipt['original_behavior'] = key_behavior(bundle, plan, attempt, helper, 'original')
            if action == 'qualify':
                return done('QUALIFIED_NOT_DEPLOYED')
            if (directory/'intent.json').exists():
                raise ValueError('PRIOR_INTENT_NO_REPLAY_USE_EXPLICIT_ROLLBACK')
            with helper.lock(ROOT/'14_ledgers/task_claim.lock'):
                receipt['idle'] = worker_idle(ROOT)
                target_identity(ROOT, plan)
                assert_sources(ROOT, plan, 'preimage')
                helper.frozen(directory/'intent.json', helper.encoded({
                    'plan_sha256': plan_sha, 'idle': receipt['idle'], 'before': receipt['before'],
                    'at': datetime.now(timezone.utc).isoformat(), 'preimages': plan['changes']}))
                try:
                    service('stop')
                    # Claim lock remains held until candidate health or restoration.
                    for row in plan['changes']:
                        before = safe_path(bundle/'terminal-release-integrity/revision2/preimage', row['path']).read_bytes()
                        after = safe_path(bundle/'terminal-release-integrity/revision2/candidate', row['path']).read_bytes()
                        helper.replace_checked(safe_path(ROOT, row['path']), before, after)
                    assert_sources(ROOT, plan, 'candidate')
                    service('start')
                    receipt['after'] = wait_healthy(ROOT, plan)
                    if any(receipt['after']['units'][u]['MainPID'] == receipt['before']['units'][u]['MainPID'] for u in UNITS):
                        raise ValueError('RESTART_PID_IDENTITY')
                    receipt['candidate_behavior'] = key_behavior(bundle, plan, attempt, helper, 'candidate')
                    helper.frozen(directory/'committed.json', helper.encoded(dict(
                        receipt, status='DEPLOYED_HEALTH_AND_KEY_BEHAVIOR_VERIFIED')))
                except BaseException as exc:
                    receipt['transition_error_class'] = type(exc).__name__
                    try:
                        receipt['rollback'] = restore(ROOT, bundle, plan, attempt, helper)
                        helper.frozen(directory/'restored.json', helper.encoded(receipt['rollback']))
                    except BaseException as rollback_exc:
                        receipt['rollback'] = {'status': 'ROLLBACK_INCOMPLETE',
                                               'error_class': type(rollback_exc).__name__, 'reason': str(rollback_exc)[:200]}
                    return done('TRANSITION_FAILED_' + receipt['rollback']['status'])
            return done('DEPLOYED_HEALTH_AND_KEY_BEHAVIOR_VERIFIED')
        except Exception as exc:
            receipt['error_class'] = type(exc).__name__
            receipt['reason'] = str(exc)[:240]
            return done('BLOCKED_NO_TRANSITION')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--action', choices=('qualify', 'apply', 'rollback'), required=True)
    args = parser.parse_args()
    bundle = args.bundle.resolve()
    expected_parent = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/terminal-release-integrity/deployment'
    if bundle != expected_parent/'bundle' or bundle.is_symlink():
        raise ValueError('STAGING_SCOPE')
    plan = json.loads((bundle/'deployment-plan.json').read_bytes())
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(InterruptedError('SIGTERM')))
    print(json.dumps(transact(bundle, plan, args.action), ensure_ascii=True))


if __name__ == '__main__':
    main()
