"""One detached bounded build, exclusively in the authorized nonactive paths."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import time
from target_guard import identity

B = Path(__file__).resolve().parent
NEW = Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.3-345cd2b057a45-20260919')
LIVE = NEW.parent / 'hermes-agent'
OLD = NEW.parent / 'hermes-agent-v0.21.2-939e45c91d75-20260912'
BASEPY = '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
UV = '/root/.local/bin/uv'
COMMIT = '345cd2b057a452236de401d3534b8502a7465e8d'
TAG = 'v2026.9.14'
START = time.monotonic()
CURRENT = None
ENV = {}
STEPS = []


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def save(name, data):
    p = B / name
    tmp = p.with_suffix(p.suffix + '.tmp')
    tmp.write_text(json.dumps(data, indent=2) + '\n')
    os.replace(tmp, p)


def managed_size():
    total = 0
    seen = set()
    for base in (B, NEW):
        for root, _, files in os.walk(base, followlinks=False):
            for name in files:
                try:
                    st = (Path(root) / name).lstat()
                except FileNotFoundError:
                    continue
                key = st.st_dev, st.st_ino
                if key not in seen:
                    seen.add(key)
                    total += st.st_blocks * 512
    return total


def limits():
    assert time.monotonic() - START < 1400, 'Total build deadline'
    fs = os.statvfs(B)
    assert fs.f_bavail * fs.f_frsize > 6 * 1024**3, 'Disk recovery floor'
    assert fs.f_favail > 100000, 'Inode recovery floor'
    mem = {k: int(v.split()[0]) for k, v in (s.split(':', 1) for s in Path('/proc/meminfo').read_text().splitlines())}
    assert mem['MemAvailable'] > 500000, 'Memory recovery floor'
    assert managed_size() < 1_450_000_000, 'Nonactive build and staging budget'
    assert LIVE.resolve() == OLD, 'Main changed active pointer; stop coordinated build'


def terminate_child():
    if CURRENT is not None and CURRENT.poll() is None:
        os.killpg(CURRENT.pid, signal.SIGTERM)
        try:
            CURRENT.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(CURRENT.pid, signal.SIGKILL)
            CURRENT.wait()


def interrupted(signum, frame):
    terminate_child()
    raise RuntimeError('Bounded build terminated by signal ' + str(signum))


def step(name, args, timeout, allowed=(0,)):
    global CURRENT
    limits()
    row = {'name': name, 'started_at': now(), 'command': args, 'timeout_seconds': timeout}
    STEPS.append(row)
    save('linux-build-state.json', {'phase': name, 'pid': os.getpid(), 'at': now(), 'steps': STEPS})
    start = time.monotonic()
    with (B / (name + '.log')).open('xb') as log:
        CURRENT = subprocess.Popen(args, cwd=B, env=ENV, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            while CURRENT.poll() is None:
                time.sleep(5)
                limits()
                assert time.monotonic() - start < timeout, 'Step deadline: ' + name
            row['rc'] = CURRENT.returncode
        except BaseException:
            terminate_child()
            raise
    row['seconds'] = round(time.monotonic() - start, 2)
    row['completed_at'] = now()
    assert row['rc'] in allowed, 'Step failed: ' + name + ' rc=' + str(row['rc'])
    return (B / (name + '.log')).read_text()


def main():
    global ENV
    os.umask(0o077)
    assert B == Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/hermes-upgrade')
    identity()
    assert not NEW.exists() and LIVE.resolve() == OLD
    lock = (B / 'nonactive-build.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    resource.setrlimit(resource.RLIMIT_AS, (1536 * 1024**2, 1536 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (900, 930))
    resource.setrlimit(resource.RLIMIT_NOFILE, (1024, 1024))
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, interrupted)
    for folder in ('build-home', 'build-hermes', 'build-tmp'):
        (B / folder).mkdir(mode=0o700)
    ENV = {'HOME': str(B / 'build-home'), 'HERMES_HOME': str(B / 'build-hermes'),
           'TMPDIR': str(B / 'build-tmp'), 'PATH': '/usr/local/bin:/usr/bin:/bin',
           'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONNOUSERSITE': '1', 'UV_NO_CONFIG': '1',
           'UV_NO_CACHE': '1', 'UV_CONCURRENT_DOWNLOADS': '1', 'UV_CONCURRENT_BUILDS': '1',
           'UV_CONCURRENT_INSTALLS': '1', 'UV_PYTHON_DOWNLOADS': 'never',
           'UV_HTTP_TIMEOUT': '45', 'UV_HTTP_RETRIES': '2', 'RAYON_NUM_THREADS': '1',
           'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1', 'MAKEFLAGS': '-j1',
           'CARGO_BUILD_JOBS': '1', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
           'GIT_TERMINAL_PROMPT': '0', 'GIT_LFS_SKIP_SMUDGE': '1',
           'HERMES_DISABLE_LAZY_INSTALLS': '1', 'AWS_EC2_METADATA_DISABLED': 'true',
           'QF_CANDIDATE_ROOT': str(NEW), 'LANG': 'C.UTF-8', 'TZ': 'UTC'}
    baseline = json.loads((B / 'linux-preflight.json').read_text())
    inputs = json.loads((B / 'staged-inputs.json').read_text())
    for name, expected in inputs['files'].items():
        assert hashlib.sha256((B / name).read_bytes()).hexdigest() == expected['sha256'], name
    try:
        step('01-clone', ['git', '-c', 'core.hooksPath=/dev/null', 'clone', '--depth', '1',
             '--single-branch', '--branch', TAG, 'https://github.com/NousResearch/hermes-agent.git', str(NEW)], 300)
        head = subprocess.check_output(['git', '-C', str(NEW), 'rev-parse', 'HEAD'], env=ENV, text=True).strip()
        assert head == COMMIT
        manifest = json.loads((B / 'provenance.json').read_text())
        for name, expected in (('HEAD', COMMIT), (TAG, manifest['tag_object']), ('HEAD^{tree}', manifest['tree'])):
            assert subprocess.check_output(['git', '-C', str(NEW), 'rev-parse', name], env=ENV, text=True).strip() == expected
        checked = {}
        for name in ('pyproject.toml', 'setup.py', 'hermes_state.py', 'hermes_cli/main.py',
                     'hermes_cli/oneshot.py', 'tools/delegate_tool.py', 'tools/delegate_tool_config.py',
                     'agent/reasoning_params.py', 'plugins/model-providers/deepseek/__init__.py'):
            value = hashlib.sha256((NEW / name).read_bytes()).hexdigest()
            assert value == manifest['source_files'][name]
            checked[name] = value
        save('linux-source-identity.json', {'at': now(), 'head': head, 'tree': manifest['tree'],
             'tag': TAG, 'tag_object': manifest['tag_object'], 'critical_file_hashes': checked})
        step('02-venv', [UV, 'venv', '--python', BASEPY, str(NEW / 'venv')], 60)
        py = str(NEW / 'venv/bin/python')
        step('03-binary-dependencies', [UV, 'pip', 'install', '--python', py, '--only-binary', ':all:',
             '-r', str(B / 'requirements-linux.txt')], 600)
        step('04-editable', [UV, 'pip', 'install', '--python', py, '--no-deps', '-e', str(NEW)], 180)
        step('05-pip-check', [UV, 'pip', 'check', '--python', py], 45)
        code = '''import importlib.metadata as m, json,os,platform,sqlite3,sys
import hermes_state,hermes_cli,hermes_constants
d=m.distribution("hermes-agent")
print(json.dumps({"python":sys.version,"executable":sys.executable,"base_executable":sys._base_executable,"sqlite":sqlite3.sqlite_version,"platform":platform.platform(),"glibc":platform.libc_ver(),"version":d.version,"direct_url":json.loads(d.read_text("direct_url.json")),"loaded_modules":{"hermes_state":hermes_state.__file__,"hermes_cli":hermes_cli.__file__,"hermes_constants":hermes_constants.__file__},"packages":{x.metadata["Name"].lower().replace("_","-"):x.version for x in m.distributions()},"home":os.environ["HERMES_HOME"]}))'''
        runtime = json.loads(step('06-runtime-identity', ['unshare', '--net', '--fork', py, '-I', '-B', '-c', code], 45))
        assert runtime['version'] == '0.21.3' and runtime['sqlite'] == '3.53.1'
        assert runtime['direct_url']['dir_info']['editable'] is True
        for name in runtime['loaded_modules'].values():
            assert Path(name).is_relative_to(NEW)
        for line in (B / 'requirements-linux.txt').read_text().splitlines():
            name, version = line.split('==')
            assert runtime['packages'][name.lower().replace('_', '-')] == version, name
        save('linux-runtime-identity.json', runtime)
        for name, mode in (('07-native-tests', []), ('08-integration-tests', ['integration'])):
            step(name, [py, '-B', str(B / 'run_tests.py'), name + '-results', *mode], 420, allowed=(0, 1))
        test_results = {}
        for name in ('07-native-tests', '08-integration-tests'):
            raw = json.loads((B / (name + '-results/results.json')).read_text())
            counts = {key: sum(row['counts'].get(key, 0) for row in raw['results'])
                      for key in ('tests', 'failures', 'errors', 'skipped')}
            test_results[name] = {'counts': counts, 'nonzero_files': [row['test'] for row in raw['results'] if row['rc']]}
            assert json.loads((B / (name + '-results/network-deny.json')).read_text())['verified']
        assert not subprocess.check_output(['git', '-C', str(NEW), 'status', '--porcelain=v1', '--untracked-files=no'], env=ENV)
        config = Path('/opt/quant-fabric/09_configs/hermes/config.yaml')
        assert hashlib.sha256(config.read_bytes()).hexdigest() == baseline['config_sha256']
        service = subprocess.check_output(['systemctl', 'show', 'hermes-gateway-cloud-hub.service',
                    '-p', 'MainPID', '-p', 'ActiveState', '-p', 'NRestarts'], text=True).strip()
        assert service == baseline['service'] and LIVE.resolve() == OLD
        passed = all(not row['nonzero_files'] for row in test_results.values())
        save('linux-build-result.json', {'at': now(), 'status': 'LINUX_CANDIDATE_READY' if passed else 'LINUX_TEST_FAILURE',
             'steps': STEPS, 'tests': test_results, 'managed_allocated_bytes': managed_size(),
             'active_target_unchanged': str(LIVE.resolve()), 'service_unchanged': service,
             'config_sha256_unchanged': baseline['config_sha256'], 'production_home_used': False,
             'model_calls': False, 'review_dispatched': False, 'not_deployed_or_accepted': True})
        save('linux-build-state.json', {'phase': 'COMPLETE' if passed else 'TEST_FAILURE', 'pid': os.getpid(), 'at': now()})
        return 0 if passed else 1
    except BaseException as exc:
        terminate_child()
        save('linux-build-state.json', {'phase': 'FAILED', 'pid': os.getpid(), 'at': now(),
             'error': str(exc), 'steps': STEPS, 'partial_candidate_retained': NEW.exists()})
        raise


if __name__ == '__main__':
    raise SystemExit(main())
