"""Read-only, one-pass metadata accounting; no protected contents or writes."""
import collections
import datetime
import hashlib
import heapq
import json
import os
from pathlib import Path
import resource
import signal
import socket
import stat
import subprocess
import time
import urllib.request

signal.alarm(55)
resource.setrlimit(resource.RLIMIT_AS, (384 * 1024**2, 384 * 1024**2))
resource.setrlimit(resource.RLIMIT_CPU, (35, 35))
os.nice(15)
R = Path('/opt/quant-fabric')
D = R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
started = time.time()
out = {'started_at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
identity = {'hostname': socket.gethostname()}
for key in ('instance-id', 'region-id', 'eipv4'):
    identity[key] = urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3).read(256).decode().strip()
assert identity == {'hostname': 'cloud-hub-01', 'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}
out['identity'] = identity

def fs():
    s = os.statvfs(R)
    return {'total': s.f_blocks*s.f_frsize, 'free': s.f_bfree*s.f_frsize,
            'available': s.f_bavail*s.f_frsize, 'inodes_available': s.f_favail}

def read(p):
    b = p.read_bytes()
    assert len(b) < 2*1024**2
    return {'path': str(p), 'sha256': hashlib.sha256(b).hexdigest(), 'bytes': len(b), 'text': b.decode()}

out['hermes_report'] = read(R / '04_reports/integrated_ascent_accept_capacity_20260912_R1.json')
out['contracts'] = {}
for p in [D/'MISSION.md', D/'integrated-20260912/frozen/ACCEPTANCE.md', D/'integrated-20260912/frozen/DELIVERY.md', D/'integrated-20260912/frozen/delivery.json', D/'integrated-20260912/frozen/budget-candidate.json', D/'integrated-20260912/frozen/registry-discovery-receipt.json']:
    if p.is_file(): out['contracts'][p.name] = read(p)
out['fs_before'] = fs()
out['mount'] = subprocess.run(['findmnt', '-J', '-T', str(R)], text=True, capture_output=True, timeout=5).stdout
seen = {}
buckets = collections.defaultdict(lambda: {'allocated_unique_first_owner': 0, 'apparent_entries': 0, 'allocated_entries': 0, 'entries': 0})
edges = collections.Counter()
largest = []
errors = []
count = 0
unique_count = 0
unique_allocated = 0
dev = R.stat().st_dev
roots = [R, Path('/root/.cache'), Path('/var/cache')]
for root in roots:
    if not root.exists(): continue
    stack = [str(root)]
    while stack:
        path = stack.pop()
        try:
            s = os.lstat(path)
            if s.st_dev != dev: continue
            count += 1
            if count > 550000: raise RuntimeError('ENTRY_BOUND')
            rel = path[len(str(root))+1:].split('/') if path != str(root) else []
            depth = min(3, len(rel) if stat.S_ISDIR(s.st_mode) else max(0, len(rel)-1))
            groups = [str(root)] + [str(root)+'/'+'/'.join(rel[:n]) for n in range(1, depth+1)]
            key = s.st_ino
            multi = stat.S_ISREG(s.st_mode) and s.st_nlink > 1
            first = not multi or key not in seen
            if first and multi: seen[key] = (path, s.st_blocks*512, s.st_nlink)
            elif not first and stat.S_ISREG(s.st_mode):
                original = seen[key][0]
                a = '/'.join(original.split('/')[:7])
                b = '/'.join(path.split('/')[:7])
                if a != b: edges[tuple(sorted((a,b)))] += s.st_blocks*512
            if first:
                unique_count += 1
                unique_allocated += s.st_blocks*512
            for group in groups:
                row = buckets[group]
                row['entries'] += 1
                row['apparent_entries'] += s.st_size
                row['allocated_entries'] += s.st_blocks*512
                if first: row['allocated_unique_first_owner'] += s.st_blocks*512
            if stat.S_ISDIR(s.st_mode):
                with os.scandir(path) as entries:
                    stack.extend(sorted((x.path for x in entries), reverse=True))
            elif stat.S_ISREG(s.st_mode) and s.st_size > 1024**2:
                item = (s.st_blocks*512, path, s.st_size, s.st_nlink)
                if len(largest) < 65: heapq.heappush(largest, item)
                elif item > largest[0]: heapq.heapreplace(largest, item)
        except (FileNotFoundError, PermissionError) as e:
            errors.append({'path': path, 'error': type(e).__name__})
out['resource_graph'] = {'roots': [str(x) for x in roots], 'device': dev,
    'entries': count, 'unique_inodes': unique_count, 'multilink_inodes_tracked': len(seen), 'allocated_unique': unique_allocated,
    'buckets': dict(buckets), 'cross_bucket_hardlink_edges': [{'a': k[0], 'b': k[1], 'allocated_shared': v} for k,v in edges.most_common(40)],
    'largest': sorted(largest, reverse=True), 'errors': errors,
    'semantics': 'lstat once per directory entry; no symlink traversal; same st_dev only; unique allocation charged to first path; parent/children additive only under identical traversal; not atomic filesystem snapshot'}
out['fs_after'] = fs()
out['system'] = {'loadavg': os.getloadavg(), 'meminfo': Path('/proc/meminfo').read_text(), 'cpus': os.cpu_count()}
out['scheduler'] = {}
for p in [Path('/etc/logrotate.conf'), Path('/etc/cron.daily/logrotate')]:
    if p.is_file(): out['scheduler'][str(p)] = read(p)
for p in Path('/etc/logrotate.d').glob('*'):
    if p.is_file(): out['scheduler'][str(p)] = read(p)
out['timer'] = subprocess.run(['systemctl','show','logrotate.timer','logrotate.service','crond.service','--property=Id,ActiveState,SubState,UnitFileState,NextElapseUSecRealtime,LastTriggerUSec,ExecMainStatus'],text=True,capture_output=True,timeout=5).stdout
out['duration_seconds'] = time.time()-started
out['process_usage'] = list(resource.getrusage(resource.RUSAGE_SELF))
print(json.dumps(out, ensure_ascii=False))
