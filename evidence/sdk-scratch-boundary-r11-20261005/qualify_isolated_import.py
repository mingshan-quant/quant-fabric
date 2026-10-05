"""One-shot import qualification with synthetic recent-maintenance empty scratch.

No cold-prune/history/process-maintenance qualification, AIAgent or run.

Invoke in the original bound venv under externally verified PrivateNetwork=yes
and ProtectSystem=strict; only a new owned report/sandbox directory is writable.
Never invoke this in a long-lived process. It installs irreversible audit guards.
"""
import argparse
import contextlib
import hashlib
import importlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
import time
import warnings
from isolation_boundary import Boundary, BoundedOutput, BoundaryViolation, preserve_output
from editable_observation import observe_editable

FIXED_BINARY_SHA = 'c0b74b270ea823c760917e64fbde1945e67ba739d97fa716a48a5b69e6505d62'
DEPENDENCIES = {
    'httpx': ('httpx', '0.28.1', '0ac6997bac998f4ac783adf6d8058a587193315afdb718047c3e4fdff46bcfad'),
    'openai': ('openai', '2.24.0', '7fcfeb79b49b8b9604bc0d2337e8a313a9158e89103feebe488b2bfeb0286bb2'),
    'dotenv': ('python-dotenv', '1.2.2', '6e163e88aeb0c0765a996208e9e482b820165d435d9f64d016610eb97494ed23'),
    'yaml': ('PyYAML', '6.0.3', 'b19dfcc333d6a75dfd73073901164507252f271b41d3b5f7d85510033a0547a7'),
}
PIN_FILE_SHA = '71e3b6bea4e463dc714a6d7190b2cefdde2ae4a027b7d63abbc7445e3924178c'
# run_agent.__init__ imports agent_init, which imports process_bootstrap.
# No constructor is invoked here. Every source remains statically pinned;
# if this module is loaded incidentally it must pass the same path/hash checks.
CONSTRUCTION_STAGE = frozenset(('agent/process_bootstrap.py',))

QUALIFICATION_ROOTS = (
    Path('/tmp'),
    # Exact existing writable area in efce0336 R5_RUNTIME_RECEIPT, not guessed.
    Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/'
         'g1g2-ascent-20260926/r72-research-continuation-20261002/'
         'workflow-integration-20261003-r1/governance-migration-20261005-r1'),
)

def require(ok, message):
    if not ok:
        raise ValueError('isolated_qualification:' + message)

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

class WarningEvidence(logging.Handler):
    def __init__(self, limit=262144):
        super().__init__(logging.WARNING)
        self.rows = []
        self.count = 0
        self.output = BoundedOutput(limit)
        self.setFormatter(logging.Formatter('%(levelname)s:%(name)s:%(message)s'))
    def emit(self, record):
        self.count += 1
        offset = len(self.output.raw)
        if len(self.rows) < 256:
            self.rows.append({'logger': record.name, 'level': record.levelname,
                             'message_sha256': hashlib.sha256(record.getMessage().encode()).hexdigest(),
                             'artifact': 'logging-warnings.log', 'byte_offset': offset})
        try:
            self.output.write(self.format(record) + '\n')
        except BoundaryViolation:
            # Keep the byte prefix and latched overflow; never treat it as silence.
            pass

def check_loaded_sources(installation, pins, observations):
    for relative, expected in pins.items():
        source = (installation / relative).resolve(strict=True)
        row = {'source': relative, 'expected_sha256': expected,
               'status': 'STATIC_PIN_UNVERIFIED',
               'stage': 'CONSTRUCTION' if relative in CONSTRUCTION_STAGE else 'IMPORT_RECOVERY'}
        observations.append(row)
        require(source.is_relative_to(installation) and sha(source) == expected,
                'installed_source_after_import:' + relative)
        module = sys.modules.get(relative[:-3].replace('/', '.'))
        if module is None:
            row['status'] = ('STATIC_PINNED_NOT_LOADED_AT_IMPORT' if relative in CONSTRUCTION_STAGE
                             else 'MISSING_REQUIRED_IMPORT_SOURCE')
            require(relative in CONSTRUCTION_STAGE, 'required_source_not_loaded:' + relative)
            continue
        origin = getattr(module, '__file__', None)
        row.update(status='LOADED_UNVERIFIED', actual_path=str(origin))
        require(origin is not None and Path(origin).resolve() == source, 'loaded_source_path:' + relative)
        row['actual_sha256'] = sha(origin)
        require(row['actual_sha256'] == expected, 'loaded_source_pin:' + relative)
        row['status'] = 'LOADED_PATH_AND_PIN_VERIFIED'

def software_passed(error, boundary, warning_log, caught, stdout, stderr):
    return (error is None and not boundary.denied and not boundary.diagnostics_truncated
            and not boundary.observation_details_truncated
            and warning_log.count == 0 and not caught and stderr.used == 0
            and not stdout.exceeded and not stderr.exceeded and not warning_log.output.exceeded
            and stdout.used <= stdout.limit)

def fresh_environment(home):
    # Preserve HOME's actual value; native HERMES_HOME controls this new state root.
    allowed = ('PATH', 'HOME', 'LANG', 'LC_ALL', 'TZ', 'SYSTEMROOT')
    values = {name: os.environ[name] for name in allowed if name in os.environ}
    values.update(HERMES_HOME=str(home), HERMES_SESSION_SOURCE='tool',
                  PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
    os.environ.clear()
    os.environ.update(values)

def prepare_empty_scratch_fixture(home):
    # Only our just-created home. An exclusive empty fixture selects the pinned
    # SDK's existing hourly-maintenance branch; it is not a prune receipt.
    home = Path(home)
    require(home.is_absolute() and not home.is_symlink(), 'scratch_fixture_home')
    cache = home / 'cache'
    scratch = cache / 'scratch'
    cache.mkdir(mode=0o700)
    scratch.mkdir(mode=0o700)
    stamp = scratch / '.last_prune'
    fd = os.open(stamp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.fsync(fd)
        identity = os.fstat(fd)
    finally:
        os.close(fd)
    fixture = {'kind': 'SYNTHETIC_EMPTY_SCRATCH_RECENT_MAINTENANCE_FIXTURE',
               'path': str(scratch), 'stamp_path': str(stamp),
               'stamp_device': identity.st_dev, 'stamp_inode': identity.st_ino,
               'stamp_mtime_ns': identity.st_mtime_ns, 'stamp_ctime_ns': identity.st_ctime_ns,
               'stamp_sha256': hashlib.sha256(b'').hexdigest(),
               'maximum_age_seconds': 3600, 'preexisting_entries': [],
               'cold_prune_executed': False, 'historical_recovery_qualified': False}
    verify_empty_scratch_fixture(home, fixture)
    return fixture

def verify_empty_scratch_fixture(home, fixture):
    home = Path(home)
    scratch = home / 'cache' / 'scratch'
    stamp = scratch / '.last_prune'
    require(str(scratch) == fixture['path'] and str(stamp) == fixture['stamp_path'],
            'scratch_fixture_path')
    for directory in (home, home / 'cache', scratch):
        info = directory.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and
                stat.S_IMODE(info.st_mode) == 0o700, 'scratch_fixture_directory')
    info = stamp.lstat()
    require(stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600 and
            info.st_uid == os.getuid() and info.st_nlink == 1 and info.st_size == 0 and
            (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns) ==
            (fixture['stamp_device'], fixture['stamp_inode'],
             fixture['stamp_mtime_ns'], fixture['stamp_ctime_ns']), 'scratch_fixture_stamp_drift')
    require(0 <= time.time() - info.st_mtime < 3600, 'scratch_fixture_stamp_age')
    require(sorted(path.name for path in scratch.iterdir()) == ['.last_prune'],
            'scratch_fixture_not_empty')

def qualify(installation, sandbox_parent):
    installation = Path(installation).resolve(strict=True)
    parent = Path(sandbox_parent).resolve(strict=True)
    require(any(parent.is_relative_to(root.resolve()) for root in QUALIFICATION_ROOTS),
            'sandbox_parent_outside_fixed_qualification_roots')
    require(not parent.is_relative_to(installation), 'sandbox_inside_installation')
    require(Path(sys.prefix).resolve() != Path(sys.base_prefix).resolve(), 'actual_venv_required')
    require(Path(sys.prefix).resolve() == (installation / 'venv').resolve(), 'actual_venv_binding')
    require(sha(Path(sys.executable).resolve()) == FIXED_BINARY_SHA, 'actual_binary_pin')
    cold_names = ('run_agent', 'hermes_constants', 'model_tools', 'tools.process_registry',
                  'tools.async_delegation', 'hermes_cli.config')
    require(not any(name in sys.modules for name in cold_names), 'cold_process_required')
    pins_path = Path(__file__).with_name('official-source-pins.json')
    require(sha(pins_path) == PIN_FILE_SHA, 'source_pin_file')
    pins = json.loads(pins_path.read_text())['sources']
    for relative, expected in pins.items():
        source = (installation / relative).resolve(strict=True)
        require(source.is_relative_to(installation) and sha(source) == expected, 'installed_source:' + relative)
    editable = observe_editable(installation, Path(sys.prefix))

    # New private home, deliberately no copied credentials/config/database/history.
    home = Path(tempfile.mkdtemp(prefix='sdk-import-recovery-', dir=parent))
    os.chmod(home, 0o700)
    config = b'model: deepseek-flash\n'
    (home / 'config.yaml').write_bytes(config)
    scratch_fixture = prepare_empty_scratch_fixture(home)
    fresh_environment(home)
    sys.dont_write_bytecode = True
    os.chdir(home)
    sys.path.insert(0, str(installation))
    boundary = Boundary(home, (installation, Path(sys.prefix), Path(sys.base_prefix),
                               Path(__file__).resolve().parent),
                        virtual_missing_paths=editable['allowed_virtual_paths'])
    boundary.install()
    stdout, stderr = BoundedOutput(), BoundedOutput()
    warning_log = WarningEvidence()
    logging.getLogger().addHandler(warning_log)
    result = {'schema': 'quant-fabric/isolated-sdk-import-recovery/1',
              'qualification_profile': 'FRESH_HOME_EMPTY_SCRATCH_RECENT_MAINTENANCE_FIXTURE',
              'isolation_home': str(home), 'config_kind': 'GENERATED_SYNTHETIC_NO_SECRET',
              'config_sha256': hashlib.sha256(config).hexdigest(),
              'official_commit': 'f97608f178d1ffeca59860195ab7da295f7c8e5f',
              'installed_source_pins': pins, 'financial_admission': 'HELD',
              'editable_installation_observation': editable,
              'editable_installation_final_rechecked': False,
              'scratch_fixture': scratch_fixture, 'scratch_fixture_final_verified': False,
              'AIAgent_constructed': False, 'AIAgent_run_executed': False,
              'production_config_qualification': False, 'production_adoption': False,
              'os_containment': 'REQUIRES_INDEPENDENT_SYSTEMD_RECEIPT',
              'full_sdk_startup_recovery_qualification': 'NOT_GRANTED'}
    error = None
    loaded_observations = []
    with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        warnings.simplefilter('always')
        try:
            verify_empty_scratch_fixture(home, scratch_fixture)
            runtime = importlib.import_module('run_agent')
            check_loaded_sources(installation, pins, loaded_observations)
            constants = sys.modules['hermes_constants']
            async_module = sys.modules['tools.async_delegation']
            registry = sys.modules['tools.process_registry'].process_registry
            require(constants.get_hermes_home().resolve() == home and
                    constants.get_process_hermes_home().resolve() == home and
                    async_module._db_path().resolve() == home / 'state.db', 'actual_native_state_root')
            require(hasattr(runtime, 'AIAgent') and registry.completion_queue.empty(), 'isolated_registry_shape')
            require((home / 'state.db').is_file() and str(home / 'state.db') in boundary.sqlite_paths,
                    'recovery_database_not_observed')
            with sqlite3.connect(home / 'state.db') as connection:
                require(connection.execute('SELECT COUNT(*) FROM async_delegations').fetchone() == (0,),
                        'fresh_isolated_state_not_empty')
            for name, (distribution, version, expected) in DEPENDENCIES.items():
                module = importlib.import_module(name)
                origin = Path(module.__file__).resolve()
                require(origin.is_relative_to(Path(sys.prefix).resolve()) and sha(origin) == expected and
                        importlib.metadata.version(distribution) == version, 'loaded_dependency:' + name)
            # Dependencies may trigger further imports: verify the final loaded set too.
            loaded_observations.clear()
            check_loaded_sources(installation, pins, loaded_observations)
            require(observe_editable(installation, Path(sys.prefix)) == editable,
                    'editable_registration_drift_after_import')
            result['editable_installation_final_rechecked'] = True
            require(sha(home / 'config.yaml') == hashlib.sha256(config).hexdigest(), 'fixture_config_drift')
            verify_empty_scratch_fixture(home, scratch_fixture)
            require(constants._SCRATCH_PRUNE_STAMP == '.last_prune' and
                    constants._SCRATCH_PRUNE_INTERVAL_SECONDS == 3600 and
                    constants._scratch_pruned_once is True, 'scratch_fixture_native_branch')
            require(constants.get_scratch_dir().resolve() == home / 'cache' / 'scratch',
                    'scratch_fixture_native_root')
            verify_empty_scratch_fixture(home, scratch_fixture)
            result['scratch_fixture_final_verified'] = True
        except Exception as exc:
            error = type(exc).__name__ + ':' + str(exc)
    logging.getLogger().removeHandler(warning_log)
    python_warnings = BoundedOutput()
    for warning in caught:
        try:
            # Do not reopen the warning's source file outside the observed phase.
            python_warnings.write(warnings.formatwarning(warning.message, warning.category,
                                                        warning.filename, warning.lineno, line=''))
        except BoundaryViolation:
            break
    artifacts = {}
    try:
        for name, output in (('sdk-import.stdout', stdout), ('sdk-import.stderr', stderr),
                             ('logging-warnings.log', warning_log.output),
                             ('python-warnings.log', python_warnings)):
            artifacts[name] = preserve_output(home, name, output)
    except Exception as exc:
        error = (error + ';' if error else '') + 'original_output_preservation:' + type(exc).__name__ + ':' + str(exc)
    result.update(stdout_identity=stdout.identity(), stderr_identity=stderr.identity(),
                  warnings=warning_log.rows, logging_warning_count=warning_log.count,
                  python_warning_count=len(caught), original_output_artifacts=artifacts,
                  raw_outputs_scope='NEW_ISOLATED_HOME_ONLY_NOT_AUTOMATICALLY_EXPORTED',
                  loaded_source_observations=loaded_observations,
                  denied_event_details=boundary.denial_details,
                  non_denied_observations=boundary.non_denied_observations,
                  observation_details_truncated=boundary.observation_details_truncated,
                  denial_diagnostics_truncated=boundary.diagnostics_truncated,
                  denied_events=list(boundary.denied), sqlite_paths=list(boundary.sqlite_paths),
                  error=error)
    passed = software_passed(error, boundary, warning_log, caught, stdout, stderr) and not python_warnings.exceeded
    result['status'] = 'SOFTWARE_OBSERVATIONS_PASSED_OS_QUALIFICATION_PENDING' if passed else 'HELD_IMPORT_RECOVERY_CHECK_FAILED'
    result['software_guard_is_complete_sandbox'] = False
    result['unobservable_operations'] = ['native/direct syscalls', 'raw writes through existing descriptors',
                                        'preexisting SQLite handles or subsequently replaced authorizers']
    result['provider_dispatch_permitted'] = False
    result['provider_execution_requested'] = False
    result['network_attempts_denied'] = sum(event.startswith('socket.') for event in boundary.denied)
    (home / 'qualification.json').write_text(json.dumps(result, indent=2) + '\n')
    return result, 0 if passed else 2

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installation', required=True)
    parser.add_argument('--sandbox-parent', required=True)
    args = parser.parse_args()
    try:
        result, code = qualify(args.installation, args.sandbox_parent)
    except Exception as exc:
        result, code = {'schema': 'quant-fabric/isolated-sdk-import-recovery/1',
                        'status': 'HELD_PREFLIGHT_FAILED',
                        'error': type(exc).__name__ + ':' + str(exc),
                        'financial_admission': 'HELD',
                        'full_sdk_startup_recovery_qualification': 'NOT_GRANTED'}, 2
    print(json.dumps(result, sort_keys=True))
    return code

if __name__ == '__main__':
    raise SystemExit(main())
