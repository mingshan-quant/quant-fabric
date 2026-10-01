"""Resume verification only after the package-name normalization checker error."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import signal
import subprocess
import nonactive_build as build


def canonical(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def main():
    build.identity()
    B = build.B
    state = json.loads((B / 'linux-build-state.json').read_text())
    assert state['phase'] == 'FAILED' and state['error'] in ("'ruamel-yaml'", "'ruamel-yaml-clib'")
    assert not Path('/proc', str(state['pid'])).exists(), 'Original builder must be finished'
    assert build.NEW.is_dir() and build.LIVE.resolve() == build.OLD
    lock = (B / 'nonactive-build.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_AS, (1536 * 1024**2, 1536 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (600, 630))
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, build.interrupted)
    build.ENV = {'HOME': str(B / 'build-home'), 'HERMES_HOME': str(B / 'build-hermes'),
                 'TMPDIR': str(B / 'build-tmp'), 'PATH': '/usr/bin:/bin',
                 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONNOUSERSITE': '1',
                 'HERMES_DISABLE_LAZY_INSTALLS': '1', 'AWS_EC2_METADATA_DISABLED': 'true',
                 'QF_CANDIDATE_ROOT': str(build.NEW), 'LANG': 'C.UTF-8', 'TZ': 'UTC',
                 'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1'}
    build.save('linux-build-first-state.json', state)
    build.STEPS.extend(state['steps'])
    try:
        runtime = json.loads((B / '06-runtime-identity.log').read_text())
        packages = {canonical(name): version for name, version in runtime['packages'].items()}
        for line in (B / 'requirements-linux.txt').read_text().splitlines():
            name, version = line.split('==')
            assert packages[canonical(name)] == version, name
        runtime['canonical_packages'] = packages
        runtime['package_name_normalization'] = 'PEP 503: case fold and collapse [-_.] runs'
        assert runtime['version'] == '0.21.3' and runtime['sqlite'] == '3.53.1'
        assert runtime['direct_url']['dir_info']['editable'] is True
        assert runtime['direct_url']['url'] == build.NEW.as_uri()
        for path in runtime['loaded_modules'].values():
            assert Path(path).is_relative_to(build.NEW)
        build.save('linux-runtime-identity.json', runtime)
        py = str(build.NEW / 'venv/bin/python')
        for name, mode in (('07-native-tests', []), ('08-integration-tests', ['integration'])):
            build.step(name, [py, '-B', str(B / 'run_tests.py'), name + '-results', *mode], 420, allowed=(0, 1))
        tests = {}
        for name, expected_files in (('07-native-tests', 16), ('08-integration-tests', 6)):
            raw = json.loads((B / (name + '-results/results.json')).read_text())
            assert len(raw['results']) == expected_files
            counts = {key: sum(row['counts'].get(key, 0) for row in raw['results'])
                      for key in ('tests', 'failures', 'errors', 'skipped')}
            tests[name] = {'counts': counts, 'nonzero_files': [row['test'] for row in raw['results'] if row['rc']]}
            assert json.loads((B / (name + '-results/network-deny.json')).read_text())['verified']
        assert subprocess.check_output(['git', '-C', str(build.NEW), 'rev-parse', 'HEAD'], text=True).strip() == build.COMMIT
        assert not subprocess.check_output(['git', '-C', str(build.NEW), 'status', '--porcelain=v1', '--untracked-files=no'])
        baseline = json.loads((B / 'linux-preflight.json').read_text())
        assert hashlib.sha256(Path('/opt/quant-fabric/09_configs/hermes/config.yaml').read_bytes()).hexdigest() == baseline['config_sha256']
        service = subprocess.check_output(['systemctl', 'show', 'hermes-gateway-cloud-hub.service',
                    '-p', 'MainPID', '-p', 'ActiveState', '-p', 'NRestarts'], text=True).strip()
        assert service == baseline['service'] and build.LIVE.resolve() == build.OLD
        passed = all(not row['nonzero_files'] for row in tests.values())
        fs = os.statvfs(B)
        build.save('linux-build-result.json', {'at': build.now(), 'status': 'LINUX_CANDIDATE_READY' if passed else 'LINUX_TEST_FAILURE',
             'steps': build.STEPS, 'tests': tests, 'managed_allocated_bytes': build.managed_size(),
             'free_bytes_after': fs.f_bavail * fs.f_frsize,
             'active_target_unchanged': str(build.LIVE.resolve()), 'service_unchanged': service,
             'config_sha256_unchanged': baseline['config_sha256'], 'production_home_used': False,
             'checker_fix': 'Normalized ruamel.yaml package metadata per PEP 503; no package/source change or rebuild',
             'model_calls': False, 'review_dispatched': False, 'not_deployed_or_accepted': True})
        build.save('linux-build-state.json', {'phase': 'COMPLETE' if passed else 'TEST_FAILURE', 'pid': os.getpid(), 'at': build.now()})
        return 0 if passed else 1
    except BaseException as exc:
        build.terminate_child()
        build.save('linux-build-state.json', {'phase': 'FAILED', 'pid': os.getpid(), 'at': build.now(),
                   'error': str(exc), 'steps': build.STEPS, 'partial_candidate_retained': True})
        raise


if __name__ == '__main__':
    raise SystemExit(main())
