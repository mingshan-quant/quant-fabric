"""Move only the authorized nonactive source; recreate venv at its final path."""
import json
import os
import subprocess
from pathlib import Path
from inspect_hub import identity
from paths import BASE as B, FINAL, OLD, COMMIT, allocated_bytes


def run(*args, **kwargs):
    return subprocess.check_output(args, text=True, timeout=300, **kwargs).strip()


identity()
os.umask(0o077)
live = FINAL.parent/'hermes-agent'
assert live.is_symlink() and live.resolve() == OLD
source = B/'candidate'
saved = B/'staging-venv'
assert source.is_dir() and not source.is_symlink()
assert not FINAL.exists() and not saved.exists()
assert run('git', '-C', str(source), 'rev-parse', 'HEAD') == COMMIT
assert not run('git', '-C', str(source), 'status', '--porcelain=v1', '--untracked-files=no')
inventory = 'import importlib.metadata as m,json;print(json.dumps({d.metadata["Name"].lower().replace("_","-"):d.version for d in m.distributions()},sort_keys=True))'
before = json.loads(run(str(source/'venv/bin/python'), '-I', '-c', inventory))
(B/'final-stage-preimage.json').write_text(json.dumps(dict(source=str(source), final=str(FINAL), prior_venv=str(saved), packages=before), indent=2)+'\n')
source.rename(FINAL)
(FINAL/'venv').rename(saved)
env = dict(os.environ, HOME=str(B/'build-home'), TMPDIR=str(B/'tmp'), UV_CACHE_DIR=str(B/'cache'),
           UV_CONCURRENT_BUILDS='1', UV_CONCURRENT_INSTALLS='1', UV_CONCURRENT_DOWNLOADS='1',
           UV_LINK_MODE='hardlink', PYTHONDONTWRITEBYTECODE='1', HERMES_DISABLE_LAZY_INSTALLS='1')
uv = '/root/.local/bin/uv'
run(uv, 'venv', '--no-python-downloads', '--python', str(OLD/'venv/bin/python'), str(FINAL/'venv'), env=env)
run(uv, 'pip', 'install', '--offline', '--python', str(FINAL/'venv/bin/python'), '--strict', '--only-binary', ':all:', '--no-binary', 'hermes-agent', '-e', str(FINAL), '-r', str(B/'requirements.txt'), env=env)
run(uv, 'pip', 'check', '--python', str(FINAL/'venv/bin/python'), env=env)
after = json.loads(run(str(FINAL/'venv/bin/python'), '-I', '-c', inventory))
assert before == after, 'Final environment dependency versions drifted'
direct = json.loads((FINAL/'venv/lib/python3.11/site-packages/hermes_agent-0.21.2.dist-info/direct_url.json').read_text())
assert direct['url'] == FINAL.as_uri() and direct['dir_info']['editable']
entry = (FINAL/'venv/bin/hermes').read_text().splitlines()[0]
assert str(FINAL/'venv/bin/python') in entry
assert live.resolve() == OLD
assert not run('git', '-C', str(FINAL), 'status', '--porcelain=v1', '--untracked-files=no')
data = dict(status='FINAL_PATH_ENVIRONMENT_BUILT_NOT_ACTIVATED', final=str(FINAL), commit=COMMIT,
            packages=after, dependency_versions_unchanged=True, editable=direct, shebang=entry,
            old_staging_venv_retained_until_tests=str(saved), allocated_bytes=allocated_bytes())
(B/'final-stage.json').write_text(json.dumps(data, indent=2)+'\n')
print(json.dumps({k:v for k,v in data.items() if k!='packages'}))
