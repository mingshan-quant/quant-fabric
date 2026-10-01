#!/usr/bin/env python3
"""Refresh exact Mac candidates. Missing root consumer coverage remains HOLD."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import cleanup_candidates as cache

HERE = Path(__file__).resolve().parent
m = json.loads((HERE/'mac-cleanup-manifest.json').read_text())
assert m['identity'] == cache.identity()
items, drift = [], []
tracked = set(subprocess.run(['git', '-C', str(cache.MAC_ROOT), 'ls-files'], check=True,
                             text=True, stdout=subprocess.PIPE).stdout.splitlines())
for old in m['items']:
    p = Path(old['path'])
    try:
        assert cache.allowed(p, False) and str(p.relative_to(cache.MAC_ROOT)) not in tracked
        row = cache.snapshot(p)
        assert all(row[k] == old[k] for k in row)
        source = Path(old['source']['path'])
        assert cache.digest(source) == old['source']['sha256']
        compile(source.read_bytes(), str(source), 'exec')
        row.update(source=old['source'], recovery='retained source compiles; original cache tag preserved in filename')
        items.append(row)
    except (AssertionError, OSError, SyntaxError) as e:
        drift.append({'path': str(p), 'reason': type(e).__name__})
sudo = subprocess.run(['sudo', '-n', 'true'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
argv = (['sudo', '-n'] if sudo.returncode == 0 else []) + ['lsof', '-nP', '-Fpn', '--'] + [i['path'] for i in items]
scan = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=40)
hits = [s[1:] for s in scan.stdout.splitlines() if s.startswith('n') and s[1:] in {i['path'] for i in items}]
s = os.statvfs(cache.MAC_ROOT)
statvfs = {'sample_unix': time.time(), 'total_bytes': s.f_blocks*s.f_frsize,
           'used_bytes': (s.f_blocks-s.f_bfree)*s.f_frsize, 'available_bytes': s.f_bavail*s.f_frsize,
           'total_inodes': s.f_files, 'free_inodes': s.f_favail}
result = {'status': 'HOLD_NOT_DELETED', 'identity': m['identity'], 'files_verified': len(items),
          'allocated_candidate_bytes': sum(i['allocated_bytes'] for i in items), 'items': items, 'drift': drift,
          'source_compile_python': sys.version.split()[0], 'open_target_hits': hits, 'lsof_exit': scan.returncode,
          'machine_wide_privileged_scan_available': sudo.returncode == 0,
          'unknowns': [] if sudo.returncode == 0 else ['root_process_open_files_not_observable_without_privilege'],
          'statvfs': statvfs, 'deleted_files': 0,
          'decision': 'No producer-quiescence attestation was invented from general cleanup authorization.'}
(HERE/'mac-pyc-fresh-preflight.json').write_text(json.dumps(result, indent=2, sort_keys=True)+'\n')
print(json.dumps({k:v for k,v in result.items() if k != 'items'}, indent=2, sort_keys=True))
