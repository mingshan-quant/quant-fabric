"""CAS code-only deployment and rollback; never rewind live research history."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX_FABRIC_EVIDENCE_ASCENT_20260909'
EXPECTED = {
    'research_supply_starvation_detector.py': 'cb643c07963b1f15f5e7d42819e3a51f021461ffbd794ee1e978b92601ecc724',
    'autonomy_sleep_wake.py': '4eeebfe7e15ce720c993060f4812249e615a96eb58d3502b7026d71bef82b53e',
    'research_opportunity_compiler.py': '7231339f6914ac131ef1eabaa8b5d0478fdc0961948c15bd7ad3eefb7c082c83',
    'v81_information_gain_controller.py': 'b11a31ca14531b8bb32386828ee8c90c6567732212a8aa4fa55fe44ee32e5e40',
}
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def emit(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
def replace(source, target, mode, uid, gid):
    fd, temporary = tempfile.mkstemp(prefix='.' + target.name, dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(source.read_bytes())
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.chown(temporary, uid, gid)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

def isolated_restore_check(preimage):
    # Restore real old bytes into an isolated executable/import surface.
    with tempfile.TemporaryDirectory(prefix='qf-ascent-restore-') as directory:
        dest = Path(directory)
        for name in EXPECTED:
            shutil.copy2(preimage / name, dest / name)
            assert sha(dest / name) == EXPECTED[name]
            compile((dest / name).read_bytes(), name, 'exec')
        spec = importlib.util.spec_from_file_location('restored_controller', dest / 'v81_information_gain_controller.py')
        module = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(ROOT / '10_scripts'))
        spec.loader.exec_module(module)
        ready, proof = module.worker_ready()
        # The restored baseline must retain its known exact-version fence.
        assert ready is False and proof.get('version') != '1.1.23.81'
        return {'files_restored_and_rehashed': len(EXPECTED),
                'restored_controller_worker_ready': ready,
                'actual_worker_version': proof.get('version'),
                'behavior': 'preimage exact-version fence reproduced; no dispatch or history write',
                'scope': 'isolated functional code restore, not an OS reboot or live rollback'}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'deploy', 'rollback'))
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    preimage = BASE / 'preimage'
    index = BASE / 'deployment_plan.json'
    with open('/run/lock/quant-fabric-research-observer.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.mode == 'prepare':
            if index.exists():
                raise SystemExit('preimage exists: use its exact plan, do not overwrite')
            entries = []
            for name, expected in EXPECTED.items():
                active, candidate = ROOT / '10_scripts' / name, BASE / 'candidate' / name
                assert not active.is_symlink() and sha(active) == expected, name + ': preimage identity drift'
                compile(candidate.read_bytes(), name, 'exec')
                stat = active.stat()
                entries.append({'name': name, 'path': str(active), 'before_sha256': expected,
                                'after_sha256': sha(candidate), 'mode': stat.st_mode & 0o777,
                                'uid': stat.st_uid, 'gid': stat.st_gid})
            preimage.mkdir(exist_ok=False)
            for row in entries:
                shutil.copy2(row['path'], preimage / row['name'])
            root = json.loads((ROOT / '00_root_seed/current_root_package.json').read_text())
            assert root['sha256'] == '30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619'
            plan = {'created_at': stamp, 'entries': entries, 'root_sha256': root['sha256'],
                    'state_rollback': 'FORBIDDEN: task/result/evidence/canonical history always retained',
                    'services_to_restart': [], 'observer': '/etc/cron.d/quant-fabric-research-observer'}
            emit(index, plan)
            emit(BASE / 'rollback_restore_test.json', isolated_restore_check(preimage))
            print(json.dumps({'status': 'PREPARED', 'plan_sha256': sha(index)}))
            return
        plan = json.loads(index.read_text())
        rows = plan['entries']
        before_key, source_dir = ('before_sha256', BASE / 'candidate') if args.mode == 'deploy' else ('after_sha256', preimage)
        expected_source = 'after_sha256' if args.mode == 'deploy' else 'before_sha256'
        for row in rows:
            assert sha(Path(row['path'])) == row[before_key], row['name'] + ': active changed; refuse overwrite'
            assert sha(source_dir / row['name']) == row[expected_source], row['name'] + ': artifact changed'
        changed = []
        try:
            for row in rows:
                replace(source_dir / row['name'], Path(row['path']), row['mode'], row['uid'], row['gid'])
                changed.append(row)
            for row in rows:
                assert sha(Path(row['path'])) == row[expected_source]
            receipt = {'mode': args.mode, 'created_at': stamp, 'plan_sha256': sha(index),
                       'files': [{**row, 'live_sha256': sha(Path(row['path']))} for row in rows],
                       'mutable_research_state_modified': False, 'root_modified': False}
            path = BASE / (args.mode + '_receipt_' + stamp + '.json')
            emit(path, receipt)
            print(json.dumps({'status': args.mode.upper() + '_COMPLETE', 'receipt': str(path), 'sha256': sha(path)}))
        except BaseException:
            restore_dir = preimage if args.mode == 'deploy' else BASE / 'candidate'
            for row in reversed(changed):
                replace(restore_dir / row['name'], Path(row['path']), row['mode'], row['uid'], row['gid'])
            raise

if __name__ == '__main__':
    main()
