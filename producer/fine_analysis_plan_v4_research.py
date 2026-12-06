"""Build an isolated, versioned proposal without changing v3 reservations.

This plan is not registered and cannot be used by the existing worker until a
version-aware writer and loader verify its binding in the same attempt.
"""
import hashlib
import json
import importlib
import types
from pathlib import Path
from producer import fine_analysis_plan_v1 as Legacy, expression_preheat_research_v1 as Preheat


def prepare(root, experiment_id, input_version, *, source_root, manifest_path, manifest_sha256, minimum_trades=1):
    root = Path(root).resolve()
    source_root = Path(source_root).resolve()
    manifest_path = Path(manifest_path)
    if (not manifest_path.is_absolute() or manifest_path.is_symlink() or not manifest_path.is_file()
            or hashlib.sha256(manifest_path.read_bytes()).hexdigest() != manifest_sha256):
        raise ValueError('v4_manifest_changed')
    manifest = json.loads(manifest_path.read_bytes())
    helper_names = ('producer/expression_preheat_research_v1.py', 'producer/expression_startup_identity_research_v1.py', 'producer/expression_closed_comparison_research_v1.py', 'producer/fine_analysis_plan_v4_research.py', 'tools/alpha_factory.py', 'tools/vec_panel_screen.py')
    helpers = {}
    for name in helper_names:
        path = source_root/name
        if path.is_symlink() or not path.is_file() or path.resolve() != path: raise ValueError('v4_helper_missing')
        data = path.read_bytes(); digest = hashlib.sha256(data).hexdigest(); pin = manifest.get('files',{}).get(name)
        if type(pin) is not dict or pin.get('sha256') != digest or pin.get('bytes') != len(data):
            raise ValueError('v4_helper_manifest_changed')
        helpers[name] = digest
    loaded = {__name__:'producer/fine_analysis_plan_v4_research.py',
              Legacy.__name__:'producer/fine_analysis_plan_v1.py',
              Preheat.__name__:'producer/expression_preheat_research_v1.py',
              'alpha_factory':'tools/alpha_factory.py', 'vec_panel_screen':'tools/vec_panel_screen.py'}
    for module_name, relative in loaded.items():
        module = importlib.import_module(module_name)
        if Path(module.__file__).resolve() != source_root/relative: raise ValueError('v4_loaded_module_changed')
        if relative not in helpers:
            data=(source_root/relative).read_bytes();pin=manifest.get('files',{}).get(relative)
            if type(pin)is not dict or pin.get('sha256')!=hashlib.sha256(data).hexdigest() or pin.get('bytes')!=len(data):
                raise ValueError('v4_loaded_manifest_changed')
    function_names = ((Legacy, 'prepare'), (Preheat, 'required'),
                      (Preheat, 'recursive_startups_research'),
                      (importlib.import_module('alpha_factory'), 'parse'),
                      (importlib.import_module('alpha_factory'), 'lookback'))
    for module, function_name in function_names:
        function = getattr(module, function_name, None)
        if not isinstance(function, types.FunctionType) or function.__globals__ is not module.__dict__:
            raise ValueError('v4_loaded_function_changed')
        source_path = Path(module.__file__).resolve()
        code = compile(source_path.read_bytes(), str(source_path), 'exec', dont_inherit=True)
        declared = [c for c in code.co_consts if isinstance(c, types.CodeType) and c.co_name == function_name]
        if len(declared) != 1 or function.__code__ != declared[0] or function.__closure__ is not None:
            raise ValueError('v4_loaded_function_changed')
    legacy = Legacy.prepare(root, experiment_id, input_version, minimum_trades=minimum_trades)
    identity = legacy['identity']
    if identity.get('schema') != 'qf.fine-analysis-plan.v3':
        raise ValueError('v4_generic_legacy_required')
    packet_hash = identity['packet_sha256']
    packet_path = root/'freeze'/'coarse-books'/packet_hash/'PACKET.json'
    if packet_path.is_symlink() or not packet_path.is_file(): raise ValueError('v4_packet_missing')
    raw = packet_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != packet_hash: raise ValueError('v4_packet_changed')
    packet = json.loads(raw)
    source = legacy['strategy_source'].encode()
    if hashlib.sha256(source).hexdigest() != identity['strategy_sha256']:
        raise ValueError('v4_strategy_changed')
    proof = Preheat.required({'expression': packet['expression']})
    expected_startup = max(24, proof['lookback_hours'])
    startup = Preheat.recursive_startups_research({'expression': packet['expression']}, strategy_startup=expected_startup)
    new_identity = {'schema':'qf.fine-analysis-plan.v4-research', 'legacy_plan_id':legacy['plan_id'],
        'request_id':identity['request_id'], 'terminal_record_id':identity['terminal_record_id'],
        'packet_sha256':packet_hash, 'strategy_sha256':identity['strategy_sha256'],
        'input_version':input_version, 'source_manifest_sha256':manifest_sha256, 'helpers':helpers, 'startup_proposal':startup,
        'actual_loaded_startup':'REQUIRED_AT_RUNTIME'}
    return {'plan_id':Legacy.Bridge.F.digest(new_identity), 'identity':new_identity,
        'legacy_identity':identity, 'strategy_source':legacy['strategy_source'],
        'state':'ISOLATED_UNREGISTERED', 'qualification':'NOT_GRANTED', 'writer':'NOT_CONNECTED'}
