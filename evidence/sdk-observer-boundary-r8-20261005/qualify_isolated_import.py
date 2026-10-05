"""Explicit one-shot, import/recovery-only qualification. No AIAgent or run.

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
import sys
import tempfile
import warnings
from isolation_boundary import Boundary, BoundedOutput

FIXED_BINARY_SHA = 'c0b74b270ea823c760917e64fbde1945e67ba739d97fa716a48a5b69e6505d62'
DEPENDENCIES = {
    'httpx': ('httpx', '0.28.1', '0ac6997bac998f4ac783adf6d8058a587193315afdb718047c3e4fdff46bcfad'),
    'openai': ('openai', '2.24.0', '7fcfeb79b49b8b9604bc0d2337e8a313a9158e89103feebe488b2bfeb0286bb2'),
    'dotenv': ('python-dotenv', '1.2.2', '6e163e88aeb0c0765a996208e9e482b820165d435d9f64d016610eb97494ed23'),
    'yaml': ('PyYAML', '6.0.3', 'b19dfcc333d6a75dfd73073901164507252f271b41d3b5f7d85510033a0547a7'),
}
PIN_FILE_SHA = '71e3b6bea4e463dc714a6d7190b2cefdde2ae4a027b7d63abbc7445e3924178c'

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
    def __init__(self):
        super().__init__(logging.WARNING)
        self.rows = []
    def emit(self, record):
        self.rows.append({'logger': record.name, 'level': record.levelname,
                         'message_sha256': hashlib.sha256(record.getMessage().encode()).hexdigest()})

def fresh_environment(home):
    # Preserve HOME's actual value; native HERMES_HOME controls this new state root.
    allowed = ('PATH', 'HOME', 'LANG', 'LC_ALL', 'TZ', 'SYSTEMROOT')
    values = {name: os.environ[name] for name in allowed if name in os.environ}
    values.update(HERMES_HOME=str(home), HERMES_SESSION_SOURCE='tool',
                  PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
    os.environ.clear()
    os.environ.update(values)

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

    # New private home, deliberately no copied credentials/config/database/history.
    home = Path(tempfile.mkdtemp(prefix='sdk-import-recovery-', dir=parent))
    os.chmod(home, 0o700)
    config = b'model: deepseek-flash\n'
    (home / 'config.yaml').write_bytes(config)
    fresh_environment(home)
    sys.dont_write_bytecode = True
    os.chdir(home)
    sys.path.insert(0, str(installation))
    boundary = Boundary(home, (installation, Path(sys.prefix), Path(sys.base_prefix),
                               Path(__file__).resolve().parent))
    boundary.install()
    stdout, stderr = BoundedOutput(), BoundedOutput()
    warning_log = WarningEvidence()
    logging.getLogger().addHandler(warning_log)
    result = {'schema': 'quant-fabric/isolated-sdk-import-recovery/1',
              'isolation_home': str(home), 'config_kind': 'GENERATED_SYNTHETIC_NO_SECRET',
              'config_sha256': hashlib.sha256(config).hexdigest(),
              'official_commit': 'f97608f178d1ffeca59860195ab7da295f7c8e5f',
              'installed_source_pins': pins, 'financial_admission': 'HELD',
              'AIAgent_constructed': False, 'AIAgent_run_executed': False,
              'production_config_qualification': False, 'production_adoption': False,
              'os_containment': 'REQUIRES_INDEPENDENT_SYSTEMD_RECEIPT',
              'full_sdk_startup_recovery_qualification': 'NOT_GRANTED'}
    error = None
    with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        warnings.simplefilter('always')
        try:
            runtime = importlib.import_module('run_agent')
            for relative, expected in pins.items():
                name = relative[:-3].replace('/', '.')
                module = sys.modules.get(name)
                require(module is not None and Path(module.__file__).resolve() == installation / relative,
                        'loaded_source_path:' + relative)
                require(sha(module.__file__) == expected, 'loaded_source_pin:' + relative)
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
            require(sha(home / 'config.yaml') == hashlib.sha256(config).hexdigest(), 'fixture_config_drift')
        except Exception as exc:
            error = type(exc).__name__ + ':' + str(exc)
    result.update(stdout_identity=stdout.identity(), stderr_identity=stderr.identity(),
                  warnings=warning_log.rows, python_warning_count=len(caught),
                  denied_events=list(boundary.denied), sqlite_paths=list(boundary.sqlite_paths),
                  error=error)
    passed = error is None and not boundary.denied and not warning_log.rows and not caught and stderr.used == 0 and not stdout.exceeded and not stderr.exceeded and stdout.used <= stdout.limit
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
