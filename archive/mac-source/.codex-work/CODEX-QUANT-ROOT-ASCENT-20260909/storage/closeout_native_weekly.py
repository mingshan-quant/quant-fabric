#!/usr/bin/env python3
"""Read-only exact sidecar footprint and current cache/weekly pressure closeout."""
import hashlib
import json
import os
from pathlib import Path
import stat
import time
import dnf.cli.commands.clean as clean
import dnf.repo

ROOT = Path('/opt/quant-fabric')
OWN = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/storage'
items, hashed = [], 0
for directory, dirs, files in os.walk(str(OWN), followlinks=False):
    for name in sorted(dirs+files):
        p = Path(directory)/name
        s = p.lstat()
        row = {'path': str(p), 'size': s.st_size, 'allocated_bytes': s.st_blocks*512,
               'mode': s.st_mode, 'nlink': s.st_nlink}
        if stat.S_ISREG(s.st_mode):
            hashed += s.st_size
            assert s.st_size < 16*1024**2 and hashed < 64*1024**2
            row['sha256'] = hashlib.sha256(p.read_bytes()).hexdigest()
        items.append(row)
        assert len(items) < 10000
target = ROOT/'09_configs/hermes/scripts/maintenance_retention_v2.py'
s = os.statvfs(ROOT)
selected = list(clean._filter(clean._tree('/var/cache/dnf'), [dnf.repo.CACHE_FILES['dbcache']]))
jobs = json.loads((ROOT/'09_configs/hermes/cron/jobs.json').read_text())['jobs']
weekly = [{k:v for k,v in j.items() if k in ('id','enabled','schedule','script','name')}
          for j in jobs if Path(j.get('script') or '').name == target.name]
receipt = {'created_unix': time.time(), 'weekly_sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
           'weekly_jobs': weekly, 'dnf_dbcache_current_files': selected,
           'statvfs': {'used_bytes': (s.f_blocks-s.f_bfree)*s.f_frsize, 'available_bytes': s.f_bavail*s.f_frsize,
                       'free_inodes': s.f_favail, 'total_inodes': s.f_files},
           'owned_remote_inventory': items, 'owned_remote_allocated_bytes': sum(i['allocated_bytes'] for i in items),
           'owned_remote_hash_bytes': hashed,
           'retained_custody_restore_source': 'No Hermes stage/runtime/DB deletion performed.'}
print(json.dumps(receipt, indent=2, sort_keys=True))
