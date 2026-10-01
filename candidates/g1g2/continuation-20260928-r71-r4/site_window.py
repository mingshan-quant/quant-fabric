#!/usr/bin/env python3
"""One bounded, attended material-code window; no budget or economic writes."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from types import SimpleNamespace

ROOT = Path('/opt/quant-fabric')
HB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
SITE = HB / 'material-site-r4'
PYTHON = str(ROOT / '06_services/cloud-hub-api/venv/bin/python')
UNITS = ['crond.service', 'quant-fabric-self-operating-daemon.service',
         'cloud-hub-api.service', 'cloud-hub-api-tls.service']
LOCKS = [Path('/run/lock/quant-fabric-research-observer.lock'),
         ROOT / '14_ledgers/.durable_worker_autonomy_orchestrator.lock']
TASK_READBACK = {}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return {'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest()}


def systemctl(*args, timeout=45):
    return subprocess.run(['systemctl', *args], capture_output=True,
                          text=True, timeout=timeout, check=True).stdout


def services():
    result = {}
    for unit in UNITS:
        text = systemctl('show', unit, '-p', 'ActiveState', '-p', 'SubState',
                         '-p', 'MainPID', '-p', 'ExecMainStartTimestamp')
        result[unit] = dict(line.split('=', 1) for line in text.splitlines() if '=' in line)
    return result


def active_tasks():
    # Preserve exact latest identity without copying the ledger or outcome payloads.
    latest = {}
    index = ROOT / '14_ledgers/tasks_quarantine_index.json'
    document = json.loads(index.read_bytes()) if index.exists() else {'quarantined_lines': []}
    quarantined = {row['line_sha256'] for row in document['quarantined_lines']}
    require(all(isinstance(value, str) and len(value) == 64 for value in quarantined),
            'invalid_existing_quarantine_identity')
    skipped = []
    with (ROOT / '14_ledgers/tasks.jsonl').open() as stream:
        for number, line in enumerate(stream, 1):
            line = line.strip()
            if not line:
                continue
            digest = hashlib.sha256(line.encode('utf-8')).hexdigest()
            if digest in quarantined:
                skipped.append({'line': number, 'sha256': digest})
                continue
            row = json.loads(line)
            if isinstance(row, str):
                row = json.loads(row)
            require(isinstance(row, dict), 'unquarantined_nonobject_task_row')
            if row.get('task_id'):
                latest[row['task_id']] = {k: row.get(k) for k in
                                         ('task_id', 'status', 'task_type', 'assigned_to')}
    TASK_READBACK.update(quarantine_path=str(index),
        quarantine_sha256=sha(index) if index.exists() else None,
        excluded_existing_quarantine=skipped, latest_task_count=len(latest))
    return [row for row in latest.values() if row['status'] in ('pending', 'claimed', 'running')]


def consumers(names):
    result = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            argv = (proc / 'cmdline').read_bytes().split(b'\0')
        except FileNotFoundError:
            continue
        matched = [n for n in names if any(arg.endswith(('/' + n + '.py').encode()) for arg in argv)]
        if matched:
            result.append({'pid': int(proc.name), 'modules': matched})
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tools', required=True)
    ap.add_argument('--output', required=True)
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    require(socket.gethostname() == 'cloud-hub-01', 'wrong_host')
    tools = Path(args.tools).resolve(strict=True)
    sys.path.insert(0, str(tools))
    import deploy_material as D
    import rollback_material as R
    trace_path = SITE / 'consumer-source-trace.json'
    trace = json.loads(trace_path.read_bytes())
    require(not trace['parse_errors'], 'source_trace_errors')
    for row in trace['records'].values():
        require(sha(Path(row['path'])) == row['sha256'], 'consumer_source_changed:' + row['path'])
    require(trace['api_main_reaches_material'], 'expected_api_dependency_missing')
    before = services()
    require(all(v['ActiveState'] == 'active' for v in before.values()), 'unexpected_service_baseline')
    for unit in ('cloud-hub-api.service', 'cloud-hub-api-tls.service'):
        env = (Path('/proc') / before[unit]['MainPID'] / 'environ').read_bytes().split(b'\0')
        require(b'CLOUD_HUB_READ_LEGACY_TASKS=1' not in env, 'legacy_task_domain_requires_separate_drain')
    require(not active_tasks(), 'active_work_requires_separate_drain')
    for name, value in (D.BASE | D.DEPS).items():
        D.read(ROOT / '10_scripts' / name, value)
    if not args.apply:
        print(json.dumps({'status': 'READ_ONLY_PRECHECK', 'services': before,
                          'active_tasks': [], 'consumer_trace': sha(trace_path)}))
        return
    output = Path(args.output)
    require(output.parent.resolve() == SITE and not output.exists(), 'new_local_receipt_directory_required')
    transaction_names = {name: output.name + '-' + name for name in ('recovery-drill', 'production')}
    require(all(not os.path.lexists(tools / name) for name in transaction_names.values()),
            'existing_transaction_requires_owned_recovery')
    output.mkdir(mode=0o700)
    save(output / 'before.json', {'utc_ns': time.time_ns(), 'services': before,
                                 'trace_sha256': sha(trace_path), 'active_tasks': []})
    held = []
    paused = False
    releasable = False
    mutation_started = False
    old_pids = [int(v['MainPID']) for v in before.values() if int(v['MainPID']) > 1]
    steps = []
    counter = 0

    def proof():
        nonlocal counter
        counter += 1
        state = services()
        require(all(v['ActiveState'] == 'inactive' and v['MainPID'] == '0' for v in state.values()),
                'service_not_drained')
        running = consumers(trace['records'])
        require(not running, 'old_code_consumer_still_running:' + repr(running))
        active = active_tasks()
        require(not active, 'work_appeared_during_pause')
        paused_ref = save(output / f'paused-{counter}.json', {'services': state, 'processes': running,
                          'held_locks': [str(p) for p in LOCKS], 'utc_ns': time.time_ns()})
        task_ref = save(output / f'inflight-{counter}.json', {'active_latest_task_identities': active,
                        'reader': dict(TASK_READBACK),
                        'basis': 'exact latest tasks; API, daemon and cron admission stopped'})
        p = ROOT / D.LOCK
        st = p.stat()
        now = time.time_ns()
        receipt = dict(schema_version='g1g2_material_drain_receipt_v1', root=str(ROOT),
            maintenance_id=output.name, observed_at_ns=now, valid_until_ns=now + 120_000_000_000,
            lock={'path': str(p), 'dev': st.st_dev, 'ino': st.st_ino},
            source_paths={n: str(ROOT / '10_scripts' / n) for n in D.BASE | D.DEPS},
            source_hashes={n: sha(ROOT / '10_scripts' / n) for n in D.BASE | D.DEPS},
            consumer_scope=UNITS + [str(p) for p in LOCKS], entrypoints_paused=True,
            cached_consumers_drained=True, pause_release='EXPLICIT_MAIN_ONLY_INCLUDING_FAILURE',
            inflight=[], exited_pids=old_pids,
            evidence={'consumer_source_trace': {'path': str(trace_path), 'sha256': sha(trace_path)},
                      'paused_consumer_readback': paused_ref, 'inflight_readback': task_ref})
        return save(output / f'drain-{counter}.json', receipt)

    def options(txn):
        ref = proof()
        return SimpleNamespace(root=str(ROOT), transaction_dir=str(tools / txn),
            maintenance_id=output.name, quiescence_proof=ref['path'], proof_sha256=ref['sha256'],
            bundle_root=str(SITE / 'bundle/g1g2-ascent-20260926'),
            candidate_dir=str(HB / 'material-candidate-r3'),
            review_report=str(HB / 'material-candidate-r3/research-review-successor-02.md'),
            governance_decision=str(HB / 'governance/decision.json'))

    def probe(expect, label):
        command = [PYTHON, '-I', '-B', str(tools / 'probe_material.py'), '--bundle-root',
                   str(SITE / 'bundle/g1g2-ascent-20260926'), '--scripts-dir',
                   str(ROOT / '10_scripts'), '--expect', expect]
        result = subprocess.run(command, capture_output=True, timeout=45)
        (output / (label + '.stdout')).write_bytes(result.stdout)
        (output / (label + '.stderr')).write_bytes(result.stderr)
        save(output / (label + '.execution.json'), {'argv': command, 'returncode': result.returncode,
             'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(),
             'stderr_sha256': hashlib.sha256(result.stderr).hexdigest()})
        require(result.returncode == 0, 'behavior_probe_failed:' + label)
        report = json.loads(result.stdout)
        require(report['status'] == 'FROZEN_FIXTURE_BEHAVIOR_OK', 'behavior_not_passed')
        steps.append({'probe': label, 'tests': report['tests'], 'status': report['status']})

    try:
        for path in LOCKS:
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held.append(fd)
        # Stop the existing launch owners so process death cannot reopen mixed code.
        # This is a bounded maintenance interruption, not a new scheduler or gate.
        paused = True
        systemctl('stop', *UNITS, timeout=90)
        proof()
        probe('baseline', 'baseline')
        a = options(transaction_names['recovery-drill'])
        mutation_started = True
        save(output / 'install-drill.json', D.deploy(a))
        probe('candidate', 'candidate-drill')
        save(output / 'rollback-drill.json', R.rollback(options(transaction_names['recovery-drill'])))
        probe('baseline', 'restored-baseline')
        save(output / 'install-final.json', D.deploy(options(transaction_names['production'])))
        probe('candidate', 'candidate-final')
        releasable = True
        save(output / 'code-qualification.json', {'status': 'BUILDER_CODE_BEHAVIOR_QUALIFIED',
             'steps': steps, 'canonical_acceptance': False, 'economic_executions': 0})
    except BaseException as exc:
        releasable = False
        save(output / 'failure.json', {'type': type(exc).__name__, 'error': str(exc),
                                      'steps': steps, 'paused': paused,
                                      'mutation_started': mutation_started,
                                      'transaction_names': transaction_names})
        # Byte equality after a failed mutation does not establish durability.
        # Keep that fence for attended, ownership-checked transaction recovery.
        if paused and not mutation_started and all(sha(ROOT / '10_scripts' / n) == h for n, h in D.BASE.items()):
            probe('baseline', 'failure-baseline')
            releasable = True
        raise
    finally:
        if paused and releasable:
            systemctl('start', *reversed(UNITS), timeout=90)
            after = services()
            save(output / 'resumed.json', {'utc_ns': time.time_ns(), 'services': after,
                 'old_pids': old_pids, 'new_pids': [int(x['MainPID']) for x in after.values()],
                 'cron_pause_is_reported_maintenance': True})
            require(all(v['ActiveState'] == 'active' for v in after.values()), 'service_resume_failed')
        for fd in held:
            os.close(fd)
    print(json.dumps({'status': 'DEPLOYED_BUILDER_QUALIFIED_NOT_ACCEPTED', 'receipt': str(output),
                      'economic_result': 0, 'allocation_registered': False}))


if __name__ == '__main__':
    main()
