"""Bounded native unreachable-cache collection; no force or network."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
CACHE = Path('/root/.cache/uv')

def snapshot():
    s = os.statvfs(ROOT)
    result = subprocess.run(['du', '-s', '-B1', str(CACHE)], capture_output=True, text=True, timeout=30, check=True)
    return dict(at=datetime.now(timezone.utc).isoformat(), filesystem_device=ROOT.stat().st_dev,
                total_bytes=s.f_blocks*s.f_frsize, used_bytes=(s.f_blocks-s.f_bfree)*s.f_frsize,
                available_bytes=s.f_bavail*s.f_frsize, free_bytes=s.f_bfree*s.f_frsize,
                free_inodes=s.f_favail, cache_allocated_bytes=int(result.stdout.split()[0]))

def main():
    process = subprocess.run(['ps', '-eo', 'comm='], capture_output=True, text=True, timeout=10, check=True)
    if any(p.strip() in ('uv', 'pip', 'pip3') for p in process.stdout.splitlines()):
        raise ValueError('package_manager_already_running')
    for env in (ROOT/'06_services/cloud-hub-api/venv', ROOT/'06_services/hermes-agent-staged-v0.21.5/venv'):
        if env.exists():
            for file in env.glob('lib/python*/site-packages/*.pth'):
                if str(CACHE) in file.read_text(errors='replace'):
                    raise ValueError('active_pth_cache_dependency')
    before = snapshot()
    args = ['/root/.local/bin/uv', 'cache', 'prune', '--offline', '--no-config',
            '--cache-dir', str(CACHE), '--no-python-downloads', '--color', 'never']
    started = time.monotonic()
    result = subprocess.run(args, capture_output=True, text=True, timeout=90)
    after = snapshot()
    value = dict(status='NATIVE_CACHE_PRUNE_COMPLETED' if result.returncode == 0 else 'NATIVE_CACHE_PRUNE_FAILED',
        command=args, exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr,
        elapsed_seconds=time.monotonic()-started, before=before, after=after,
        filesystem_net_reclaimed_bytes=before['used_bytes']-after['used_bytes'],
        cache_allocated_reduction_bytes=before['cache_allocated_bytes']-after['cache_allocated_bytes'],
        network=False, force=False, economic_data_touched=False,
        note='Filesystem net includes concurrent growth; cache reduction is separately measured allocated bytes.')
    folder = HERE/'capacity-prune'
    folder.mkdir(exist_ok=True)
    body = (json.dumps(value, indent=2, sort_keys=True)+'\n').encode()
    path = folder/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    with path.open('xb') as f:
        f.write(body)
    print(json.dumps({'path':str(path), 'sha256':hashlib.sha256(body).hexdigest(), **value}))
    if result.returncode:
        raise SystemExit(result.returncode)

if __name__ == '__main__':
    main()
