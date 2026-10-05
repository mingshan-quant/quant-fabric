"""Observe the registered virtual path; never execute or allow a relative open."""
import hashlib
from pathlib import Path
import sys

PLACEHOLDER = '__editable__.hermes_agent-0.21.5.finder.__path_hook__'
MODULE = '__editable___hermes_agent_0_21_5_finder'

def observe_editable(installation, venv):
    if PLACEHOLDER not in sys.path:
        return {'status': 'NOT_REGISTERED', 'allowed_virtual_paths': []}
    installation, venv = Path(installation).resolve(), Path(venv).resolve()
    module = sys.modules.get(MODULE)
    origin = Path(getattr(module, '__file__', '')).resolve()
    finder = getattr(module, '_EditableNamespaceFinder', None)
    method = getattr(finder, '_path_hook', None)
    function = getattr(method, '__func__', None)
    code = getattr(function, '__code__', None)
    mapping = getattr(module, 'MAPPING', {})
    registered = any(getattr(hook, '__self__', None) is finder and
                     getattr(hook, '__func__', None) is function for hook in sys.path_hooks)
    valid = (module is not None and origin.is_file() and origin.is_relative_to(venv)
             and origin.name == MODULE + '.py'
             and getattr(module, 'PATH_PLACEHOLDER', None) == PLACEHOLDER
             and getattr(finder, '__module__', None) == MODULE
             and function is not None and getattr(function, '__globals__', None) is module.__dict__
             and code is not None and Path(code.co_filename).resolve() == origin
             and registered and isinstance(mapping, dict)
             and all(isinstance(mapping.get(name), str) and
                     Path(mapping[name]).resolve() == installation / name
                     for name in ('agent', 'hermes_cli', 'tools')))
    if not valid:
        raise ValueError('isolated_qualification:editable_registration_binding')
    return {'status': 'OBSERVED_REGISTERED_VIRTUAL_PATH', 'module': MODULE,
            'source_path': str(origin), 'source_sha256': hashlib.sha256(origin.read_bytes()).hexdigest(),
            'installation_anchors': {name: mapping[name] for name in ('agent', 'hermes_cli', 'tools')},
            'allowed_virtual_paths': [PLACEHOLDER],
            'meaning': 'Only deterministic ENOENT for virtual file lookup; no filesystem read or finder call',
            'source_identity_kind': 'ACTUAL_LOADED_SOURCE_OBSERVATION_NOT_NEW_FIXED_SDK_PIN'}
