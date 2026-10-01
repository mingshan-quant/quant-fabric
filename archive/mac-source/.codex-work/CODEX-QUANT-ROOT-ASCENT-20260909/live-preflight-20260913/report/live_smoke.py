"""Main-only, post-CAS read-only smoke. Preparing/importing this file makes no SSH call.

Run: python3 -B report/live_smoke.py --execute-after-cas
Transport: N/context.run identity guard, then the actual daily producer interpreter.
Only the local report/live-smoke-<UTC>.json receipt is written. No remote staging,
generate, seal, delivery, model, approval, task or paired-outcome recomputation.

The two optional body-reading branches are explicitly UNKNOWN in memory:
read_paired_receipts and read_delivery_health. The deployed canonical reader,
collector, event projection and seven-dimension report builder otherwise execute.
This is NOT full paired, Owner delivery, sealed-report or economic acceptance.

The process/lock observations are not a mutex or an atomic-deployment proof.
Main must hold existing bundle locks and exclude uncoordinated consumers while
installing. This smoke rejects a busy observation or mixed/drifting source hashes.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

B = Path(__file__).resolve().parent
N = B.parent
NAMES = ("reporting_snapshot", "reporting_dimensions", "operating_report")

# This code is passed through guarded stdin, never installed on the Hub.
REMOTE_CODE = r'''
import hashlib, json, os, resource, signal, sqlite3, sys, time, types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

R = Path('/opt/quant-fabric')
resource.setrlimit(resource.RLIMIT_CPU, (25, 25))
resource.setrlimit(resource.RLIMIT_AS, (256*1024*1024, 256*1024*1024))
resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
def expired(*args):
    raise TimeoutError('SMOKE_WALL_LIMIT')
signal.signal(signal.SIGALRM, expired)
signal.alarm(35)
started = time.monotonic()
result = {'schema': 'report_readonly_post_cas_smoke_v1', 'status': 'FAIL',
    'scope': 'CURRENT_AUTHORIZED_DEVELOPMENT_CANONICAL_AND_CACHED_METADATA_ONLY',
    'production_writes': False, 'protected_outcome_reads': False,
    'generated_or_sealed': False, 'sent': False, 'model_calls': 0,
    'independent_acceptance': False, 'full_production_collector_scope': False,
    'excluded_branches': ['reporting_snapshot.read_paired_receipts',
                          'reporting_snapshot.read_delivery_health'],
    'budget': {'cpu_seconds': 25, 'wall_seconds': 35, 'address_space_bytes': 268435456,
               'file_size_bytes': 0, 'file_descriptors': 128, 'concurrent_readers': 1},
    'interpreter': sys.executable, 'sqlite_version': sqlite3.sqlite_version}

def readiness():
    now = datetime.now(timezone.utc).astimezone(ZoneInfo('Asia/Shanghai'))
    today = now.replace(hour=6, minute=0, second=0, microsecond=0)
    locks = [Path('/run/lock/quant-fabric-daily-report-v6.lock'),
        Path('/run/lock/quant-fabric-canonical-control-cycle.lock'),
        R/'14_ledgers/.owner_attention_delivery.lock']
    for end in (today, today-timedelta(days=1)):
        folder = R/'04_reports/operating_daily'/('qf-daily-'+end.strftime('%Y%m%d')+'-bj0600')
        locks += [folder/'generation.lock', folder/'delivery.lock']
    native = Path('/proc/locks').read_text().splitlines()
    held = []
    entries = []
    for path in locks:
        row = {'path': str(path), 'exists': path.exists()}
        if row['exists']:
            st = path.stat()
            key = (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
            for line in native:
                fields = line.replace('-> ', '').split()
                if len(fields) < 6:
                    continue
                try:
                    dev = fields[5].split(':')
                    found = (int(dev[0],16), int(dev[1],16), int(dev[2]))
                except (ValueError, IndexError):
                    continue
                if found == key:
                    held.append({'path': str(path), 'pid': fields[4], 'kind': fields[1]})
            row['symlink'] = path.is_symlink()
        entries.append(row)
    names = {'daily_report.sh', 'daily_report_v6.py', 'daily_report_deliver_existing.sh',
        'operating_report.py', 'evolution_sentinel.sh', 'evolution_sentinel.py',
        'hub_cognitive_observer.py', 'third_eye_breathing_cycle.py', 'canonical_control_cycle.sh'}
    busy, unreadable = [], []
    pids = [p for p in Path('/proc').iterdir() if p.name.isdigit()]
    if len(pids) > 4096:
        raise RuntimeError('PROCESS_BOUND_EXCEEDED')
    for p in pids:
        try:
            with (p/'cmdline').open('rb') as handle:
                raw = handle.read(8193)
        except FileNotFoundError:
            continue
        except PermissionError:
            unreadable.append(int(p.name)); continue
        argv = [a.decode('utf-8', 'replace') for a in raw.split(b'\0') if a]
        matches = sorted({Path(a).name for a in argv if Path(a).name in names})
        if matches:
            busy.append({'pid': int(p.name), 'entrypoints': matches})
        if len(raw) > 8192:
            unreadable.append(int(p.name))
    return {'locks': entries, 'held': held, 'busy': busy, 'uninspectable_pids': unreadable,
        'quiet_observed': not held and not busy and not unreadable,
        'atomicity_claim': False}

allowed = {R/'00_root_seed/current_root_package.json', R/'14_ledgers/research_program_state.json',
    R/'14_ledgers/latest_node_state.json', R/'14_ledgers/capacity_history_v1.json',
    R/'14_ledgers/canonical_delivery_registry.jsonl', R/'04_reports/model_actual_usage_reconcile_latest.json'}
allowed.update(Path(p) for p in EXPECTED)
denied = []
def audit(event, args):
    reject = False
    if event == 'open':
        path, mode, flags = args
        reject = bool((flags or 0) & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        if isinstance(path, (str, bytes)):
            p = Path(os.fsdecode(path)).absolute()
            if p == R or R in p.parents:
                reject = reject or p not in allowed or p.is_symlink()
    elif event == 'sqlite3.connect':
        reject = str(args[0]) != (R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro'
    elif event in {'subprocess.Popen', 'os.system', 'os.exec', 'os.fork', 'socket.connect',
                   'socket.bind', 'os.mkdir', 'os.remove', 'os.rename', 'os.rmdir',
                   'os.link', 'os.symlink', 'os.chmod', 'os.chown', 'os.truncate'}:
        reject = True
    if reject:
        denied.append(event)
        raise PermissionError('SMOKE_SCOPE_DENIED')

stage = 'READINESS_BEFORE'
try:
    result['readiness_before'] = readiness()
    if not result['readiness_before']['quiet_observed']:
        raise RuntimeError('BUSY_OR_UNINSPECTABLE')
    stage = 'BUNDLE_CAS_BEFORE_IMPORT'
    raw_sources = {p: Path(p).read_bytes() for p in EXPECTED}
    before = {p: hashlib.sha256(raw).hexdigest() for p, raw in raw_sources.items()}
    result['hashes_before'] = before
    if before != EXPECTED or any(Path(p).is_symlink() for p in EXPECTED):
        raise RuntimeError('DEPLOYED_BUNDLE_CAS_MISMATCH')
    sys.addaudithook(audit)
    stage = 'LOAD_EXACT_DEPLOYED_SOURCE_BYTES'
    modules = {}
    for name in ('reporting_snapshot', 'reporting_dimensions', 'operating_report'):
        path = str(R/'10_scripts'/(name+'.py'))
        module = types.ModuleType(name); module.__file__ = path
        sys.modules[name] = module
        exec(compile(raw_sources[path], path, 'exec'), module.__dict__)
        modules[name] = module
    s, d, r = (modules[k] for k in ('reporting_snapshot','reporting_dimensions','operating_report'))
    calls = {'read_canonical': 0, 'build_dimensions': 0}
    actual_read, actual_build = s.read_canonical, d.build_dimensions
    def counted_read(*args, **kwargs):
        calls['read_canonical'] += 1
        return actual_read(*args, **kwargs)
    def counted_build(snapshot, **kwargs):
        calls['build_dimensions'] += 1
        return actual_build(snapshot, **kwargs)
    s.read_canonical, d.build_dimensions = counted_read, counted_build
    def excluded_source(root, observed):
        return {'status': 'UNKNOWN', 'reason': 'EXCLUDED_BY_METADATA_ONLY_SMOKE_SCOPE',
                'source_observed_at': s.iso(observed)}
    s.read_paired_receipts = lambda root, observed: ([], excluded_source(root, observed))
    s.read_delivery_health = lambda root, observed: (
        {'status': 'UNKNOWN', 'counts': None, 'counts_complete': False, 'records': [],
         'reason': 'EXCLUDED_BODY_HASH_READER_BY_METADATA_ONLY_SMOKE_SCOPE'}, excluded_source(root, observed))
    stage = 'ACTUAL_COLLECT_AND_BUILD'
    observed = datetime.now(timezone.utc)
    window = s.window_for(observed)
    snapshot = s.collect_snapshot(R, window_end=window['end'], observed_at=observed)
    report = r.project_report(snapshot, as_of=window['end'], generated_at=datetime.now(timezone.utc))
    source = snapshot['source_watermarks']['canonical']
    dims = report.get('seven_dimensions', {}).get('dimensions', [])
    identity = snapshot['source_identity']
    checks = {'canonical_read': source.get('status') == 'READ',
        'one_canonical_read_one_build': calls == {'read_canonical': 1, 'build_dimensions': 1},
        'authorized_ids_only': set(source.get('authorized_task_ids', [])) <= set(s.DEVELOPMENT_TASKS),
        'seven_names': [item['name'] for item in dims] == list(d.NAMES),
        'same_snapshot': report['source_identity'] == identity and all(item['source_identity'] == identity for item in dims),
        'same_window': all(item['window'] == window for item in dims),
        'same_cutoff': all(item['as_of'] == s.iso(window['end']) for item in dims),
        'exact_24_hours': (s.stamp(window['end'])-s.stamp(window['start'])).total_seconds() == 86400,
        'unknowns_explained': all(m.get('reason') for item in dims for m in item['metrics'].values() if m['value'] is None),
        'canonical_alert_absent': report['reporting_health']['first_blocker'] != 'REPORT_CANONICAL_SOURCE_UNAVAILABLE',
        'no_denied_operation_attempts': not denied}
    result.update(checks=checks, calls=calls, source_identity=identity, window=window,
        observed_at=s.iso(observed), source={k: source.get(k) for k in (
            'path','status','reason','failure_stage','failure_reason','error_class','sqlite_errorname',
            'watermark','first_commit_at','row_count','authorized_task_ids','selection_sha256',
            'projection_mode','read_budget','read_elapsed_ms')},
        dimensions=[{'name': item['name'], 'source_identity': item['source_identity'],
                     'window': item['window'], 'as_of': item['as_of'], 'coverage': item['coverage']}
                    for item in dims],
        reporting_health=report['reporting_health'])
    stage = 'BUNDLE_CAS_AND_READINESS_AFTER'
    after = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in EXPECTED}
    result['hashes_after'] = after
    result['readiness_after'] = readiness()
    checks['bundle_unchanged'] = before == after == EXPECTED
    checks['quiet_after'] = result['readiness_after']['quiet_observed']
    checks['no_denied_operation_attempts'] = not denied
    result['status'] = 'PASS_SCOPED_READ_ONLY' if all(checks.values()) else 'FAIL'
except Exception as error:
    result.update(failure_stage=stage, error_class=type(error).__name__)
finally:
    result['denied_operation_types'] = sorted(set(denied))
    result['elapsed_seconds'] = round(time.monotonic()-started, 6)
    result['peak_rss_bytes'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    signal.alarm(0)
print(json.dumps(result, ensure_ascii=False))
'''


def expected_hashes():
    manifest = json.loads((B / 'integration-manifest.json').read_bytes())
    expected = {row['production_path']: row['after_sha256'] for row in manifest['files']}
    assert set(expected) == {'/opt/quant-fabric/10_scripts/'+name+'.py' for name in NAMES}
    for row in manifest['files']:
        assert hashlib.sha256((B/row['candidate']).read_bytes()).hexdigest() == row['after_sha256']
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute-after-cas', action='store_true')
    args = parser.parse_args()
    if not args.execute_after_cas:
        parser.error('Preparation only unless Main explicitly supplies --execute-after-cas')
    expected = expected_hashes()
    sys.path.insert(0, str(N))
    from context import run
    code = 'EXPECTED = '+repr(expected)+'\n'+REMOTE_CODE
    outer = ('\nimport subprocess,json\n'
        'p=subprocess.run(["/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python","-B","-"],'
        'input='+repr(code)+',text=True,capture_output=True,timeout=40)\n'
        'if p.returncode: print(json.dumps({"status":"FAIL","failure_stage":"PRODUCER_SUBPROCESS",'
        '"returncode":p.returncode,"raw_stderr_withheld":True}))\n'
        'else: print(json.dumps(json.loads(p.stdout)))\n')
    try:
        receipt = run(outer, limit=55)
    except Exception as error:
        receipt = {'status': 'FAIL', 'failure_stage': 'GUARDED_TRANSPORT', 'error_class': type(error).__name__}
    receipt['expected_bundle'] = expected
    receipt['smoke_source_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    path = B / ('live-smoke-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with path.open('x') as handle:
        json.dump(receipt, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    print(json.dumps({'status': receipt['status'], 'receipt': str(path)}))
    return 0 if receipt['status'] == 'PASS_SCOPED_READ_ONLY' else 1


if __name__ == '__main__':
    raise SystemExit(main())
