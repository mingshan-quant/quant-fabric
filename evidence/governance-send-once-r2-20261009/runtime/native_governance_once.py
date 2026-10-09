"""Original native startup adapted for current qualification; execute is HELD.

No Provider call is permitted by this version. --inspect-request installs the
pinned send-blocking guard before SDK/.env import. No background execution.
"""
import argparse
import hashlib
import os
from pathlib import Path
import sys


def main(argv=None):
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--execute', action='store_true')
    mode.add_argument('--inspect-request', action='store_true')
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args(argv)
    runtime = Path(__file__).resolve().parent
    pins = {
        'offpeak_send_once.py':'b59330f1b40283b9cdf0be5c9b17ec290e8e952d22c3fb4c088934d30f031038',
        'byte_bpe_bound.py':'496fb324c2b53dc487946f83854ae88e22f99d26b5c77cb882c9ff13f987d314',
        'sdk_once_policy.py':'0957ce60e1b9d14bd3e2b03750f92e7f85c96f41d689e7156de6279dc9b182bd'}
    for name, digest in pins.items():
        path = runtime / name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError('native_once:adjacent_pin:' + name)
    sys.path.insert(0, str(runtime))
    import offpeak_send_once as guard_module
    g = guard_module
    g.check(args.directory == g.STATE, 'fixed_state_directory')
    g.plain(args.directory, True)
    # Exclusive durable terminal BEFORE SDK, configuration, credentials or call.
    if args.execute:
        g.exclusive(args.directory, 'execution-held.json', {
            'schema': 'current_governance_execution_preflight_v1',
            'qualification': g.cost_qualification(), 'actual_outbound_requests': 0,
            'sdk_initialized': False, 'grant_effective': False,
            'acceptance_signed': False, 'automatic_retry': False,
            'actual_charge_micro_cny': None, 'charge_status': 'NOT_INCURRED_BY_THIS_ENTRY'})
        return 2
    binding = g.strict(g.read_private(args.directory / 'qualification.json', 131072))
    request = g.read_private(args.directory / 'HERMES_GOVERNANCE_REQUEST.md', 65536)
    marker = 'GOVERNANCE_REQUEST_SHA256:' + hashlib.sha256(request).hexdigest()
    guard = g.BudgetGuard(args.directory, marker, binding, inspect_only=True)
    g.exclusive(args.directory, 'inspection-start.json', {
        'schema': 'current_governance_inspection_start_v1', 'request_sha256': hashlib.sha256(request).hexdigest(),
        'cost_qualification': g.cost_qualification(), 'provider_send_permitted': False})
    guard.install()
    root = g.ROOT
    home = root / '09_configs/hermes'
    installation = (root / '06_services/hermes/hermes-agent').resolve()
    from sdk_once_policy import sources, apply
    sources(installation)
    agent = None
    result = {'status': 'UNKNOWN', 'provider_sent': False}
    primary = None
    try:
        os.environ['HERMES_HOME'] = str(home)
        os.environ['HERMES_SESSION_SOURCE'] = 'tool'
        sys.path.insert(0, str(installation))
        from dotenv import load_dotenv
        load_dotenv(home / '.env', override=False)
        from hermes_cli.config import load_config_readonly
        from run_agent import AIAgent
        config = load_config_readonly()
        model = config['model']
        if isinstance(model, dict):
            model = model.get('default') or model.get('model')
        g.check(model == 'deepseek-flash', 'installed_model')
        agent = AIAgent(model=model, provider='deepseek', requested_provider='deepseek',
            api_key=os.environ.get('DEEPSEEK_API_KEY'), base_url='https://api.deepseek.com',
            enabled_toolsets=[], max_iterations=1, max_tokens=8192,
            run_budget_seconds=420, platform='cli', cwd=str(root),
            reasoning_config={'effort': 'high'}, load_soul_identity=True,
            skip_background_review=True, quiet_mode=True)
        g.check(not agent.tools, 'native_tools')
        sdk_policy = apply(agent)
        # Inspection remains no-send even if the SDK's retry configuration is
        # not qualified. Never infer zero retries from old <=3 checks.
        g.exclusive(args.directory, 'native-inspection-identity.json', {
            'model': model, 'tool_count': len(agent.tools),
            'observed_sdk_retry_limit': getattr(agent, '_api_max_retries', None),
            'sdk_retry_zero_qualified': sdk_policy['openai_sdk_retries'] == 0, 'actual_outbound_requests': 0,
            'installation': str(installation), 'session_id': agent.session_id})
        native = agent.run_conversation(request.decode('utf-8') + '\n' + marker,
            task_id='current-governance-receiving-20261009-r1')
        result = {'status': 'SDK_RETURNED_WITHOUT_QUALIFIED_PROVIDER_CALL',
            'completed': isinstance(native, dict) and native.get('completed') is True,
            'provider_sent': False, 'grant_effective': False}
    except g.old.BudgetInspectionComplete:
        result = {'status': 'INSPECTED_FINAL_WIRE_NO_PROVIDER_SEND', 'provider_sent': False}
    except BaseException as error:
        primary = error
        result = {'status': 'HELD_INSPECTION_FAILURE', 'exception_type': type(error).__name__, 'provider_sent': False}
    finally:
        try:
            if agent is not None:
                agent.close()
        except BaseException as error:
            result['close_exception_type'] = type(error).__name__
            if primary is None:
                primary = error
        g.exclusive(args.directory, 'inspection-terminal.json', result)
    if primary is not None:
        raise primary
    return 0 if result['status'] == 'INSPECTED_FINAL_WIRE_NO_PROVIDER_SEND' else 2


if __name__ == '__main__':
    raise SystemExit(main())
