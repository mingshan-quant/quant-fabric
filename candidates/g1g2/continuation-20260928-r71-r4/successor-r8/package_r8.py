"""Bounded code/test package only; no DB, keys, production or acceptance writes."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
DEST = HERE / sys.argv[1]
DEST.mkdir()
candidate = DEST / 'candidate'
candidate.mkdir()
for sub, names in {'interface': ['research_proposal_interface.py', 'research_development_supply.py'],
                   'adapter': ['research_development_operational_allocation.py', 'research_development_successor07.py']}.items():
    for name in names:
        shutil.copyfile(HERE / sub / name, candidate / name)
for name in ['probe_r8.py', 'window.py', 'control_r8.py']:
    shutil.copyfile(HERE / name, DEST / name)
result = subprocess.run([sys.executable, '-B', str(HERE / 'interface/test_interface.py')],
                        capture_output=True, text=True, timeout=90)
(DEST / 'interface-tests.stdout').write_text(result.stdout)
(DEST / 'interface-tests.stderr').write_text(result.stderr)
assert result.returncode == 0
for folder in ('adapter', 'independent'):
    for path in (HERE / folder).rglob('*'):
        if not path.is_file() or any(x.startswith('.') or x == '__pycache__' for x in path.relative_to(HERE).parts):
            continue
        if path.stat().st_size > 1_000_000:
            continue
        target = DEST / path.relative_to(HERE)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
files = [{'path': str(p.relative_to(DEST)), 'bytes': p.stat().st_size,
          'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
         for p in sorted(DEST.rglob('*')) if p.is_file()]
(DEST / 'transport-manifest.json').write_text(json.dumps({'role': 'CANDIDATE_NOT_ACCEPTED',
    'files': files, 'interface_tests_exit': result.returncode}, indent=2) + '\n')
archive = HERE / (DEST.name + '.tar.gz')
with tarfile.open(archive, 'w:gz') as tar:
    tar.add(DEST, arcname=DEST.name)
print(json.dumps({'archive': str(archive), 'bytes': archive.stat().st_size,
    'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(), 'members': len(files)}))
