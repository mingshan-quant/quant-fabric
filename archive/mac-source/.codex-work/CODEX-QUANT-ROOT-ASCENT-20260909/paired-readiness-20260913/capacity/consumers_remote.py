"""Focused current-consumer and retention proof; redact content, retain hashes."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time

signal.alarm(65)
os.nice(15)
R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
started = time.time()
out = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
needles = ['venv-2026.7', 'venv-2026.8', '/var/cache/dnf', 'hermes-agent-v0.20.6',
           'hermes-agent-v0.21.0', 'hermes-agent-v0.21.1', 'hermes-agent-v0.21.2',
           'rotation_guard.py', 'capacity_guard.py', 'maintenance_retention_v2',
           '/root/.cache/uv', 'UV_CACHE_DIR']
roots = [R/'10_scripts', R/'09_configs/hermes/scripts', Path('/etc/systemd/system'),
         Path('/usr/lib/systemd/system'), Path('/etc/cron.d'), Path('/etc/cron.daily'),
         Path('/var/spool/cron'), Path('/etc/logrotate.d')]
hits, scanned, unknown = [], [], []
for root in roots:
    if not root.exists():
        continue
    for parent, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [n for n in dirs if n not in ('__pycache__','.git','node_modules','venv') and not (Path(parent)/n).is_symlink()]
        for name in files:
            p = Path(parent)/name
            if p.is_symlink() or not p.is_file():
                continue
            if p.suffix in ('.pem', '.key', '.env'):
                continue
            if p.stat().st_size > 2*1024**2:
                unknown.append({'path':str(p),'reason':'READ_BOUND'}); continue
            raw = p.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            scanned.append({'path': str(p), 'sha256':digest})
            assert len(scanned) <= 14000
            matched = [n for n in needles if n.encode() in raw]
            if matched:
                hits.append({'path':str(p),'sha256':digest,'matches':matched})
out['references'] = {'roots':[str(x) for x in roots], 'files':scanned, 'hits':hits,'unknown':unknown,
    'scope':'current source/startup/cron/logrotate only; frozen reports and economic evidence preserved without content scans'}
paths = [R/'10_scripts/pre_mutation_consumer_proof.py', R/'10_scripts/capacity_guard.py',
         R/'09_configs/hermes/scripts/maintenance_retention_v2.py',
         D/'integrated-20260912/knowledge-capacity/remote_capacity.py',
         Path('/usr/lib/python3.6/site-packages/dnf/repo.py'), Path('/usr/lib/python3.6/site-packages/dnf/lock.py'),
         Path('/etc/logrotate.d/quant-fabric-integrated-diagnostics'), Path('/etc/cron.daily/logrotate')]
out['sources'] = []
for p in paths:
    if p.is_file():
        raw = p.read_bytes(); assert len(raw) <= 600000
        out['sources'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()})
out['cache_objects'] = []
for p in sorted(Path('/var/cache/dnf').rglob('*')):
    if p.is_file() and not p.is_symlink():
        s = p.stat()
        out['cache_objects'].append({'path':str(p),'bytes':s.st_size,'allocated':s.st_blocks*512,'nlink':s.st_nlink,'inode':s.st_ino})
out['tools'] = {}
for binary in ['/usr/bin/python3','/usr/libexec/platform-python']:
    if Path(binary).exists():
        code = 'import json,sys,dnf,dnf.repo,dnf.lock;print(json.dumps({"python":sys.version,"exe":sys.executable,"dnf":dnf.__file__,"cache_files":dnf.repo.CACHE_FILES}))'
        p = subprocess.run([binary,'-B','-c',code],text=True,capture_output=True,timeout=8)
        out['tools'][binary] = {'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr[-500:]}
out['open_dependencies'] = []
for proc in Path('/proc').glob('[0-9]*'):
    try:
        comm = (proc/'comm').read_text().strip()
        cmd = (proc/'cmdline').read_bytes()
        selected = [n for n in needles if n.encode() in cmd]
        selected += [n for n in ('dnf','yum','rpm','packagekitd','pip','uv') if comm == n]
        if selected:
            out['open_dependencies'].append({'pid':proc.name,'comm':comm,'matches':selected,'kind':'command'})
        for fd in (proc/'fd').iterdir():
            try:
                target = os.readlink(fd)
                if '/var/cache/dnf/' in target or 'venv-2026.7' in target or target.endswith(' (deleted)'):
                    s = fd.stat()
                    out['open_dependencies'].append({'pid':proc.name,'comm':comm,'kind':'fd','path':target,'allocated':s.st_blocks*512})
            except FileNotFoundError:
                pass
    except (FileNotFoundError, ProcessLookupError):
        pass
    except OSError as e:
        out['open_dependencies'].append({'pid':proc.name,'error':type(e).__name__})
out['elapsed_seconds'] = time.time()-started
print(json.dumps(out,ensure_ascii=False))
