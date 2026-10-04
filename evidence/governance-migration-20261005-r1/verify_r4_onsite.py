"""Read-only installed binding qualification and replay; no SDK/provider/grant."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone


HERE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric').resolve()
R4 = HERE / 'sdk-install-binding-r4-20261005'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(name, path, expected):
    assert sha(path) == expected, name
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def save(name, value):
    data = json.dumps(value, ensure_ascii=False, indent=2).encode() + b'\n'
    assert len(data) <= 262144
    with (HERE / name).open('xb') as handle:
        handle.write(data)


def ref(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': sha(path)}


def main():
    probe = load('binding_probe', R4 / 'environment_probe.py',
                 'bcfdfd3be0ad216efe6199a9357a07e853c9b19e998ddba17b1fe2b84b1b2bb4')
    observed = probe.collect()
    save('ACTUAL_ENVIRONMENT_R4.json', observed)
    installation = ROOT / '06_services/hermes/hermes-agent'
    home = ROOT / '09_configs/hermes'
    cfg = {'python': str(Path(sys.executable).relative_to(ROOT)),
           'installation': str(installation.relative_to(ROOT)),
           'home': str(home.relative_to(ROOT)),
           'config': ref(home / 'config.yaml'),
           'python_source': ref(Path(sys.executable)),
           'installation_sources': [ref(installation / name) for name in
               ('run_agent.py', 'agent/__init__.py', 'agent/process_bootstrap.py',
                'hermes_cli/__init__.py', 'hermes_cli/config.py')] + [ref(home / 'config.yaml')],
           'python_environment': {
               'venv_root': str((installation / 'venv').relative_to(ROOT)),
               'pyvenv_config': ref(installation / 'venv/pyvenv.cfg'),
               'qualification': ref(HERE / 'ACTUAL_ENVIRONMENT_R4.json'),
               'dependencies': {name: ref(Path(row['origin']))
                                for name, row in observed['dependencies'].items()},
               'versions': {name: row['version'] for name, row in observed['dependencies'].items()}}}
    save('ACTUAL_BINDING_R4.json', cfg)
    sdk = load('onsite_r4', R4 / 'sdk_executor.py',
               'cd6d7f93c1a9180ab4d091248a685dc5cfd68da2682bd1cea3bb77bbbbeefaa9')
    sdk.fixed_installation_pins(cfg)
    sdk.bind_installation_sources(cfg)
    sdk.environment().actual_child(ROOT, cfg, sdk.pinned)
    os.environ['HERMES_HOME'] = str(home)
    sys.path.insert(0, str(installation))
    from hermes_cli.config import load_config_readonly
    sdk.check_loaded('hermes_cli.config', cfg)
    config = sdk.environment().read_config_bound(load_config_readonly,
                                                home / 'config.yaml', cfg['config']['sha256'])
    assert isinstance(config, dict)
    replay = []
    for case in ('STOP', 'LENGTH'):
        source = HERE / ('SDK_ZERO_NETWORK_' + case + '.json')
        original = json.loads(source.read_bytes())
        event = original['normalized_native_event']
        new_event, code = sdk.result_event(event, original['observations'], event['session_id'])
        assert code == (0 if case == 'STOP' else 2)
        assert new_event == event
        replay.append({'source': str(source.relative_to(ROOT)), 'source_sha256': sha(source),
                       'old_exit_code': original['normalized_exit_code'], 'r4_exit_code': code,
                       'session_id': event['session_id'], 'original_unchanged': True})
    result = {'schema': 'quant-fabric/onsite-r4-qualification/1',
              'observed_at_utc': datetime.now(timezone.utc).isoformat(),
              'verifier_sha256': sha(Path(__file__)), 'binding': ref(HERE / 'ACTUAL_BINDING_R4.json'),
              'installed_source_and_loaded_getter_binding': True,
              'actual_venv_binding': True, 'cold_config_read_observed': True,
              'original_sdk_evidence_replay': replay, 'provider_calls': 0,
              'new_sdk_execution': False, 'financial_authority': False,
              'production_adoption': False, 'canonical_signature_or_effect': False}
    save('ONSITE_R4_QUALIFICATION.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
