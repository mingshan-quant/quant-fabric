"""One sequential worker, with a lightweight resource-only supervisor."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import time

STAGE = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade')
GIB = 1024 ** 3
COPY_LIMIT = 2_500_000_000


def resources(copy_dir):
    fs = os.statvfs(STAGE)
    mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
    logical = allocated = 0
    if copy_dir.exists():
        for root, dirs, files in os.walk(copy_dir):
            # This is a read-only view of the live inode, never a database copy.
            dirs[:] = [d for d in dirs if d != 'source-ro']
            for name in files:
                try:
                    s = (Path(root) / name).lstat()
                    logical += s.st_size
                    allocated += s.st_blocks * 512
                except FileNotFoundError:
                    pass
    return dict(disk_available=fs.f_bavail * fs.f_frsize,
                mem_available=int(mem['MemAvailable'].split()[0]) * 1024,
                copy_logical=logical, copy_allocated=allocated)


def breach(r):
    if r['disk_available'] < 6 * GIB:
        return 'DISK_AVAILABLE_BELOW_6_GIB'
    if r['mem_available'] < GIB:
        return 'MEM_AVAILABLE_BELOW_1_GIB'
    # Reserve 50 MB for writes in flight during termination.
    if r['copy_logical'] >= COPY_LIMIT - 50_000_000:
        return 'COPY_BUDGET_HEADROOM_REACHED'
    if r['copy_allocated'] >= 3 * GIB - 50_000_000:
        return 'ALLOCATED_COPY_BUDGET_HEADROOM_REACHED'
    return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--receipt', required=True, type=Path)
    p.add_argument('--copies', required=True, type=Path)
    p.add_argument('--seconds', type=int, default=900)
    p.add_argument('command', nargs=argparse.REMAINDER)
    a = p.parse_args()
    assert a.receipt.resolve().is_relative_to(STAGE)
    assert a.copies.resolve().is_relative_to(STAGE)
    command = a.command[1:] if a.command[0] == '--' else a.command
    samples = [resources(a.copies)]
    reason = breach(samples[0])
    started = time.monotonic()
    child = None
    code = 125
    if not reason:
        child = subprocess.Popen(command, start_new_session=True)
        while child.poll() is None:
            r = resources(a.copies)
            samples.append(r)
            reason = breach(r)
            if time.monotonic() - started > a.seconds:
                reason = 'BOUNDED_WORKER_TIMEOUT'
            if reason:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
                break
            time.sleep(0.2)
        code = child.returncode
    samples.append(resources(a.copies))
    receipt = dict(result='PASS' if code == 0 and not reason else 'STOPPED',
                   exit_code=code, stop_reason=reason, sample_count=len(samples),
                   elapsed_seconds=round(time.monotonic() - started, 3),
                   min_disk_available=min(x['disk_available'] for x in samples),
                   min_mem_available=min(x['mem_available'] for x in samples),
                   peak_copy_logical=max(x['copy_logical'] for x in samples),
                   peak_copy_allocated=max(x['copy_allocated'] for x in samples),
                   limits=dict(disk_floor=6*GIB, memory_floor=GIB,
                               copy_logical=COPY_LIMIT, copy_allocated=3*GIB),
                   poll_seconds=0.2)
    a.receipt.write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps(receipt), flush=True)
    return 0 if receipt['result'] == 'PASS' else 125


if __name__ == '__main__':
    raise SystemExit(main())
