#!/usr/bin/env python3
"""Bounded live code/consumer capture; stdout only, never writes on Hub."""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import urllib.request

ROOT = Path('/opt/quant-fabric')
identity = {'host': socket.gethostname()}
for key in ('instance-id', 'region-id', 'eipv4'):
    with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+key, timeout=3) as r:
        identity[key] = r.read(256).decode().strip()
assert identity == {'host': 'cloud-hub-01', 'region-id': 'cn-hongkong',
                    'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'eipv4': '47.239.19.85'}
paths = [ROOT/'10_scripts'/name for name in (
    'self_operating_daemon.py', 'research_supply_starvation_detector.py',
    'hub_cognitive_observer.py', 'observer_candidate_bridge.py', 'capacity_guard.py',
    'research_program_controller.py', 'disk_monitor.sh')]
paths += [ROOT/'09_configs/hermes/scripts/maintenance_retention_v2.py',
          Path('/etc/cron.d/quant-fabric-research-observer')]
sources = []
for p in paths:
    if not p.is_file():
        sources.append({'path': str(p), 'exists': False})
        continue
    s = p.stat()
    assert s.st_size <= 1024**2 and not p.is_symlink()
    raw = p.read_bytes()
    assert p.stat().st_mtime_ns == s.st_mtime_ns
    sources.append({'path': str(p), 'exists': True, 'sha256': hashlib.sha256(raw).hexdigest(),
                    'size': len(raw), 'mode': s.st_mode, 'source': raw.decode()})
hits, total = [], 0
for p in (ROOT/'10_scripts').glob('*.py'):
    if p.is_symlink() or p.stat().st_size > 1024**2:
        continue
    raw = p.read_bytes()
    total += len(raw)
    assert total < 24*1024**2
    lines = [i+1 for i, line in enumerate(raw.decode('utf-8', 'replace').splitlines())
             if re.search(r'disk_usage|statvfs|capacity_guard|disk_percent|disk_pct|disk_used', line)]
    if lines:
        hits.append({'path': str(p), 'lines': lines, 'sha256': hashlib.sha256(raw).hexdigest()})
units = subprocess.run(['systemctl', 'list-units', '--all', '--no-legend', '--plain'],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=10)
unit_rows = [line.split()[:4] for line in units.stdout.splitlines()
             if re.search('self.operating|cognitive|research.observer|quant.fabric.daemon', line)]
jobs = json.loads((ROOT/'09_configs/hermes/cron/jobs.json').read_text())['jobs']
job_rows = [{k:v for k,v in j.items() if k in ('id','name','script','enabled','schedule')}
            for j in jobs if any(x in str(j.get('script') or '') for x in ('observer','supply','capacity','maintenance'))]
s = os.statvfs(ROOT)
result = {'created_unix': time.time(), 'identity': identity, 'sources': sources,
          'capacity_call_sites': hits, 'shallow_code_bytes_scanned': total, 'units': unit_rows,
          'jobs': job_rows, 'statvfs': {'device': ROOT.stat().st_dev, 'total_bytes': s.f_blocks*s.f_frsize,
          'used_bytes': (s.f_blocks-s.f_bfree)*s.f_frsize, 'available_bytes': s.f_bavail*s.f_frsize,
          'free_inodes': s.f_favail, 'total_inodes': s.f_files}, 'remote_writes': False}
print(json.dumps(result, indent=2, sort_keys=True))
