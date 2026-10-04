"""Installed config/loaded dependency qualification; no AIAgent run or grant."""
import importlib
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone

from verify_r4_onsite import HERE, ROOT, load, ref, save, sha

R5 = HERE / 'sdk-config-import-r5-20261005'


def main():
    cfg = json.loads((HERE / 'ACTUAL_BINDING_R4.json').read_bytes())
    sdk = load('qualified_r5', R5 / 'sdk_executor.py',
               'b3c05af9b16cbcc5a19d9aeb63088ed94d1adfa30305a63812facf4475c1f3db')
    sdk.fixed_installation_pins(cfg)
    sdk.bind_installation_sources(cfg)
    env = sdk.environment()
    installation = (ROOT / cfg['installation']).resolve()
    home = (ROOT / cfg['home']).resolve()
    os.environ['HERMES_HOME'] = str(home)
    os.environ['HERMES_SESSION_SOURCE'] = 'tool'
    sys.path.insert(0, str(installation))
    env.actual_child(ROOT, cfg, sdk.pinned)

    def initialize():
        for name in ('agent', 'hermes_cli', 'agent.process_bootstrap',
                     'hermes_cli.config', 'run_agent'):
            importlib.import_module(name)
            sdk.check_loaded(name, cfg)
        for name in env.DEPENDENCIES:
            importlib.import_module(name)
        env.loaded_dependencies(ROOT, cfg, sdk.pinned)
        module = sys.modules['hermes_cli.config']
        return module, module.load_config_readonly, None

    config, _ = env.import_and_read_config(
        initialize, home / 'config.yaml', cfg['config']['sha256'],
        installation / 'hermes_cli/config.py', sdk.CONFIG_SOURCE_SHA)
    assert type(config) is dict, 'failed/default fallback is not qualified'
    module = sys.modules['hermes_cli.config']
    hot, _ = env.import_and_read_config(
        lambda: (module, module.load_config_readonly, None),
        home / 'config.yaml', cfg['config']['sha256'],
        installation / 'hermes_cli/config.py', sdk.CONFIG_SOURCE_SHA)
    assert hot == config
    replay = []
    for case in ('STOP', 'LENGTH'):
        source = HERE / ('SDK_ZERO_NETWORK_' + case + '.json')
        original = json.loads(source.read_bytes())
        event = original['normalized_native_event']
        after, code = sdk.result_event(event, original['observations'], event['session_id'])
        assert code == (0 if case == 'STOP' else 2) and after == event
        replay.append({'original_source': ref(source), 'session_id': event['session_id'],
                       'original_exit_code': original['normalized_exit_code'],
                       'r5_exit_code': code, 'original_unchanged': True})
    result = {'schema': 'quant-fabric/installed-r5-qualification/1',
              'observed_at_utc': datetime.now(timezone.utc).isoformat(),
              'verifier_source': ref(Path(__file__)), 'candidate_source': ref(R5 / 'sdk_executor.py'),
              'environment_source': ref(R5 / 'environment_binding.py'),
              'actual_binding': ref(HERE / 'ACTUAL_BINDING_R4.json'),
              'cold_import_observed_and_correct_getter': True,
              'same_process_witnessed_hot_cache': True,
              'final_loaded_dependency_origins_versions': True,
              'installed_agent_module_imported': True, 'AIAgent_run_executed': False,
              'original_event_replay': replay, 'provider_calls': 0,
              'explicit_credential_dotenv_loaded': False, 'config_values_exported': False,
              'finance_held': True, 'production_adoption': False,
              'canonical_signature_or_effect': False}
    save('ONSITE_R5_QUALIFICATION.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
