"""Bounded one-pass metadata inventory. No production content reads or mutation."""
import collections
import datetime
import hashlib
import heapq
import json
import os
from pathlib import Path
import resource
import signal
import stat
import subprocess
import time

signal.alarm(85)
resource.setrlimit(resource.RLIMIT_CPU, (40, 40))
resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
os.nice(15)
R = Path('/opt/quant-fabric')
started = time.time()


def fs():
    s = os.statvfs(R)
    return dict(at=time.time(), total=s.f_blocks*s.f_frsize, free=s.f_bfree*s.f_frsize,
                available=s.f_bavail*s.f_frsize, inodes=s.f_files, free_inodes=s.f_favail)


out = {'schema': 'qf_capacity_inventory_v1', 'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
       'guard': 'successor context.run verified hostname, ECS instance, region and public IP', 'before': fs()}
seen, edges = {}, collections.Counter()
buckets = collections.defaultdict(lambda: dict(entries=0, apparent=0, allocated=0, unique_allocated=0))
largest, errors, symlinks = [], [], []
roots = [R, Path('/root/.cache'), Path('/var/cache')]
count = 0
dev = R.stat().st_dev
for root in roots:
    if not root.exists():
        continue
    stack = [str(root)]
    while stack:
        path = stack.pop()
        try:
            s = os.lstat(path)
            if s.st_dev != dev:
                continue
            count += 1
            if count > 600000:
                raise RuntimeError('ENTRY_BOUND')
            rel = path[len(str(root))+1:].split('/') if path != str(root) else []
            depth = min(4, len(rel) if stat.S_ISDIR(s.st_mode) else max(0, len(rel)-1))
            groups = [str(root)] + [str(root)+'/'+'/'.join(rel[:n]) for n in range(1, depth+1)]
            multi = stat.S_ISREG(s.st_mode) and s.st_nlink > 1
            first = not multi or s.st_ino not in seen
            if first and multi:
                seen[s.st_ino] = path
            elif not first:
                a, b = '/'.join(seen[s.st_ino].split('/')[:6]), '/'.join(path.split('/')[:6])
                if a != b:
                    edges[tuple(sorted((a, b)))] += s.st_blocks*512
            for group in groups:
                row = buckets[group]
                row['entries'] += 1
                row['apparent'] += s.st_size
                row['allocated'] += s.st_blocks*512
                if first:
                    row['unique_allocated'] += s.st_blocks*512
            if stat.S_ISDIR(s.st_mode):
                with os.scandir(path) as entries:
                    stack.extend(sorted((e.path for e in entries), reverse=True))
            elif stat.S_ISREG(s.st_mode):
                item = (s.st_blocks*512, path, s.st_size, s.st_nlink, s.st_mtime_ns)
                if len(largest) < 100:
                    heapq.heappush(largest, item)
                elif item > largest[0]:
                    heapq.heapreplace(largest, item)
            elif stat.S_ISLNK(s.st_mode) and len(symlinks) < 2000:
                if not any(x in path for x in ('site-packages', 'node_modules', '/.git/')):
                    symlinks.append({'path': path, 'target': os.readlink(path)})
        except (FileNotFoundError, PermissionError) as e:
            errors.append({'path': path, 'error': type(e).__name__})
out.update(entries=count, roots=[str(x) for x in roots], device=dev, buckets=dict(buckets),
           largest=sorted(largest, reverse=True), symlinks=symlinks, errors=errors,
           hardlink_edges=[{'a': k[0], 'b': k[1], 'allocated_shared': v} for k, v in edges.most_common(30)],
           accounting='lstat, same-device, no symlink traversal; unique charge is first-owner, not independently additive subtrees; concurrent non-atomic snapshot')
out['system'] = {'cpus': os.cpu_count(), 'loadavg': os.getloadavg(), 'meminfo': Path('/proc/meminfo').read_text()}
out['processes'] = []
for proc in Path('/proc').glob('[0-9]*'):
    try:
        row = {'pid': int(proc.name), 'comm': (proc/'comm').read_text().strip()}
        for name in ('exe', 'cwd'):
            try:
                row[name] = os.readlink(proc/name)
            except FileNotFoundError:
                pass
        out['processes'].append(row)
    except (FileNotFoundError, ProcessLookupError):
        pass
out['services'] = subprocess.run(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','crond.service','dnf-makecache.timer','logrotate.timer','-p','Id','-p','ActiveState','-p','MainPID','-p','FragmentPath','-p','UnitFileState','-p','LastTriggerUSec'],capture_output=True,text=True,timeout=6).stdout
out['retention_metadata'] = []
for parent in [Path('/etc/logrotate.d'), R/'09_configs/hermes/scripts', R/'10_scripts']:
    for p in sorted(parent.iterdir()):
        if p.is_file() and not p.is_symlink() and any(t in p.name for t in ('retention', 'capacity', 'rotation', 'consumer_proof', 'integrated-diagnostics')):
            raw = p.read_bytes()
            out['retention_metadata'].append({'path': str(p), 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)})
jobs = json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())
out['maintenance_jobs'] = [{k:j.get(k) for k in ('id','name','enabled','script','schedule','last_run_at','last_status')} for j in jobs['jobs'] if any(x in str(j.get('name',''))+str(j.get('script','')) for x in ('retention','capacity','maintenance'))]
out['capacity_state'] = []
for p in (R/'14_ledgers').glob('*capacity*.json'):
    if p.is_file() and p.stat().st_size < 100000:
        raw = p.read_bytes()
        out['capacity_state'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'content':json.loads(raw)})
out['after'] = fs()
out['elapsed_seconds'] = time.time()-started
out['cpu_seconds'] = resource.getrusage(resource.RUSAGE_SELF).ru_utime + resource.getrusage(resource.RUSAGE_SELF).ru_stime
out['max_rss_kib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps(out, ensure_ascii=False))
