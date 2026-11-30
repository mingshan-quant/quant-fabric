"""Reserved report delivery uses the installed service SDK, never a retired tree."""
_REPORT_NATIVE_BINDING = {
    'schema': 'report_native_service_sdk_binding_v2',
    'role': 'RESERVED_REPORT_QQ_SENDER_ONLY_NOT_AGENT_OR_UPGRADE',
    'sdk_root': '/opt/quant-fabric/06_services/hermes/hermes-v0.23.5-managed',
    'python': '/opt/quant-fabric/09_configs/hermes/tools/python-3.14.9+20261021-linux-x64/bin/python3.14',
    'hermes_home': '/opt/quant-fabric/09_configs/hermes',
    'job_id': 'fa3182fe5911',
}


def _native_binding():
    return _REPORT_NATIVE_BINDING


def _native_dependencies(root):
    binding = _native_binding()
    _native_need(Path(root).resolve() == Path('/opt/quant-fabric')
        and Path(sys.executable).resolve() == Path(binding['python']).resolve()
        and os.environ.get('HERMES_HOME') == binding['hermes_home'],
        'INTERPRETER', 'REPORT_RUNTIME_BINDING')
    sdk = Path(binding['sdk_root'])
    sys.path.insert(0, str(sdk))
    sys.dont_write_bytecode = True
    with _native_phase('SDK_IMPORT', 'SDK_MODULE_IMPORT_FAILED'):
        from pm.environments import activate_dependencies, running_from_selected_environment
        activate_dependencies(sdk)
        _native_need(running_from_selected_environment(sdk),
            'DEPENDENCY_ENVIRONMENT', 'SELECTED_NATIVE_DEPENDENCIES_UNBOUND')
    return binding, None


def _native_sender_symbols(binding, bodies=None):
    import importlib
    import importlib.util
    symbols = {}
    for module_name, names in (
        ('cron.scheduler_delivery', ('_resolve_delivery_targets',)),
        ('gateway.platforms.base', ('BasePlatformAdapter.extract_media',)),
        ('tools.send_message_tool', ('_platform_max_length', '_send_to_platform', '_send_chunks')),
        ('hermes_cli.send_cmd', ('cmd_send',))):
        with _native_phase('SDK_IMPORT', 'SDK_MODULE_IMPORT_FAILED'):
            target = module_name
            # Hermes 0.23.5 moved this module.  An existing module may raise
            # a self-named ModuleNotFoundError while initializing, so only
            # an absent spec permits fallback; import/lookup errors propagate.
            if (module_name == 'tools.send_message_tool'
                    and importlib.util.find_spec(module_name) is None):
                target = 'gateway.outbound.send'
            module = importlib.import_module(target)
            if module_name == 'tools.send_message_tool':
                symbols['sender_module'] = module
            for name in names:
                value = module
                for part in name.split('.'):
                    value = getattr(value, part)
                symbols[name] = value
    symbols['Platform'] = importlib.import_module('gateway.config').Platform
    return symbols
