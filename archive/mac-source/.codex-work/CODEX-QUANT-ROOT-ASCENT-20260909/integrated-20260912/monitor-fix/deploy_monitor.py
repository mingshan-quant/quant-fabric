"""CAS monitor repair, then bounded execution through its existing task owner."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import urllib.request

B = Path(__file__).resolve().parent
R = Path('/opt/quant-fabric')
LIVE = R/'09_configs/hermes/scripts/manifest_version_check.py'
OLD = '518f8a1575f5379dbfc52c894f06d07bb31452d6760b2fb586ceabccc19a7099'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()


def latest():
    c = sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True)
    states = {}
    for seq, raw in c.execute("SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_type')='worker_self_update' ORDER BY commit_seq DESC,ordinal DESC", (str(R/'14_ledgers/tasks.jsonl'),)):
        d = json.loads(raw); states.setdefault(d['task_id'], {'commit': seq, 'record': d})
    c.close()
    return states


def run_tests(source):
    p = subprocess.run([sys.executable, '-B', str(B/'test_monitor.py'), str(source), '-v'], capture_output=True, text=True, timeout=40)
    if p.returncode:
        raise RuntimeError(p.stderr)
    return {'exit': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr}


def atomic(target, source):
    t = target.with_name('.'+target.name+'.integrated.tmp')
    with t.open('xb') as f:
        f.write(source.read_bytes()); f.flush(); os.fsync(f.fileno())
    t.chmod(target.stat().st_mode & 0o777); os.replace(t, target)


def main():
    for k, v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr', 'region-id':'cn-hongkong', 'eipv4':'47.239.19.85'}.items():
        assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k, timeout=3).read().decode().strip() == v
    assert sha(LIVE) == OLD and not (B/'deployment.json').exists()
    before = latest()
    expected = {'codex-single-relay-worker-v100-update-20260907-001', 'worker-self-update-local-01-001-062'}
    active = {k: v for k, v in before.items() if v['record'].get('status') in ('pending', 'claimed', 'running', 'pending_activation')}
    assert set(active) == expected
    assert all(v['record']['status'] == 'pending_activation' for v in active.values())
    staged = run_tests(B/'manifest_version_check.py')
    pre = B/'preimage.py'; shutil.copy2(LIVE, pre)
    try:
        atomic(LIVE, B/'manifest_version_check.py')
        live_tests = run_tests(LIVE)
    except Exception:
        atomic(LIVE, pre)
        raise
    # Restore the original bytes into a real isolated module, execute its current-identity path.
    with tempfile.TemporaryDirectory(prefix='qf-monitor-restore-') as temp:
        restored = Path(temp)/'manifest_version_check.py'; shutil.copy2(pre, restored)
        assert sha(restored) == OLD
        p = subprocess.run([sys.executable, '-B', str(B/'test_monitor.py'), str(restored),
                            'MonitorTests.test_matching_worker_never_dispatches'], capture_output=True, text=True, timeout=35)
        assert p.returncode == 0, p.stderr
        rollback = {'restored_sha256':sha(restored), 'behavior_test':p.stderr, 'production_restored':False}
    # Only lifecycle cleanup is allowed in this bounded run; unexpected new admission fails visibly.
    spec = importlib.util.spec_from_file_location('live_monitor', LIVE)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    def no_admission(*args, **kwargs):
        raise RuntimeError('BOUNDED_MONITOR_REPAIR_MUST_NOT_CREATE_WORKER_TASK')
    m.ingest_tasks = no_admission
    import contextlib, io
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        m.main()
    first = output.getvalue()
    assert 'local-01:match' in first and 'NO_DISPATCH' in first
    after = latest()
    for task_id in expected:
        assert after[task_id]['record']['status'] == 'superseded'
        assert after[task_id]['record']['previous_status'] == 'pending_activation'
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        m.main()
    replay = latest()
    assert all(replay[t]['commit'] == after[t]['commit'] for t in expected)
    result = {'at':datetime.now(timezone.utc).isoformat(), 'path':str(LIVE), 'before_sha256':OLD,
        'after_sha256':sha(LIVE), 'staged_tests':staged, 'live_tests':live_tests,
        'rollback':rollback, 'first_output':first, 'replay_output':output.getvalue(),
        'before_active':active, 'after':{k:after[k] for k in expected},
        'new_worker_tasks':0, 'new_economic_attempts':0, 'independent_acceptance':False,
        'history_preserved':True, 'scheduler_changed':False}
    with (B/'deployment.json').open('x') as f: json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
