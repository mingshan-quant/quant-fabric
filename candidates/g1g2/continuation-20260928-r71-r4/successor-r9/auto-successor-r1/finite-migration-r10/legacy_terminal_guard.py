"""Decode one hash-bound historical wrapper without weakening quiescence."""
import ast
import copy
import hashlib
import json
from pathlib import Path

RELATIVE = ('09_configs/research_settlement_receiver_state/'
    '65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d/'
    'repairs/repair-r1/launch-intent.json')
UNIT = 'qf-settlement-65f4a0b583cee82017219e4d-repair-r1'
PINS = {
    'launch-intent.json': '3a7e9d9344a197e1a5a559a541c39cc6f5350b09add2293ae3994eb3bd4b189c',
    'completion.json': 'dbd3e8bdf9b4983da705a3ed517bda696666758c101afdd7fb860f2e0b13abaf',
    'instruction.json': 'd00c002ebd1cbf6c4c3b9825ee3c5bdaf8b93caee004993909c252038fb7f2b4',
}


def decode_unit(root, intent, value, read):
    if 'unit' in value:
        return str(value['unit'])
    if intent != root / RELATIVE:
        raise ValueError('unrecognized_legacy_intent_identity')
    bodies = {}
    for name, expected in PINS.items():
        data = read(intent.parent / name)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError('historical_wrapper_mutation:' + name)
        bodies[name] = json.loads(data)
    if value != bodies['launch-intent.json']:
        raise ValueError('historical_wrapper_read_race')
    argv = value.get('argv')
    if (not isinstance(argv, list) or not argv or argv[0] != 'systemd-run'
        or any(not isinstance(part, str) for part in argv)):
        raise ValueError('historical_wrapper_argv')
    declared = [part for part in argv if part.startswith('--unit')]
    if declared != ['--unit=' + UNIT]:
        raise ValueError('historical_wrapper_unit_conflict')
    completion = bodies['completion.json']
    if completion.get('status') != 'REGISTERED_AWAITING_ORIGINAL_OBSERVER':
        raise ValueError('historical_wrapper_not_terminal')
    return UNIT


def install(original_code, module):
    """Preserve the original guard AST except its single unit decoding expression."""
    tree = ast.parse(original_code)
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
        and node.name == 'require_receiver_quiescence']
    if len(functions) != 1:
        raise ValueError('original_quiescence_function_shape')
    function = copy.deepcopy(functions[0])
    expected = ast.parse("unit=str(value.get('unit',''))").body[0]
    matches = [node for node in ast.walk(function) if isinstance(node, ast.Assign)
        and ast.dump(node, include_attributes=False) == ast.dump(expected, include_attributes=False)]
    if len(matches) != 1:
        raise ValueError('original_unit_decoding_shape')
    replacement = ast.parse('decode_legacy_wrapper_unit(intent,value)', mode='eval').body
    matches[0].value = replacement
    fragment = ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[]))
    namespace = dict(module.__dict__)
    namespace['decode_legacy_wrapper_unit'] = lambda intent, value: decode_unit(
        module.ROOT, intent, value, module.raw)
    exec(compile(fragment, '<hash-bound-legacy-quiescence-v2>', 'exec'), namespace)
    module.require_receiver_quiescence = namespace['require_receiver_quiescence']
    return {'schema_version': 'historical_wrapper_unit_decoder_v2',
        'legacy_intent': RELATIVE, 'legacy_unit': UNIT, 'pins': PINS,
        'changed_ast_expression': "str(value.get('unit','')) -> decode_legacy_wrapper_unit(intent,value)",
        'other_original_guard_ast_unchanged': True}
