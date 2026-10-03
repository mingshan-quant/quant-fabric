"""Owner-qualified observer derivation; original verified supply module is never edited."""
import ast
import copy
from pathlib import Path

SUPPLY_SHA256 = '382eb1fd906d0faba5c98d838fafb65cedd7b567e1e88a229d0f2fa92248f884'
BOOTSTRAP_SHA256 = '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b'


def derive_observer(supply):
    from research_consumer_bootstrap import checked
    root = Path(supply.ROOT)
    source = root / '10_scripts/research_development_supply.py'
    if (Path(supply.__file__) != source
            or getattr(supply, '_QF_VERIFIED_SOURCE_SHA', None) != SUPPLY_SHA256
            or supply.observer_candidate.__code__.co_filename != str(source)):
        raise ValueError('pending_adapter:original_verified_module_identity')
    raw = checked(source, SUPPLY_SHA256, 524288)
    tree = ast.parse(raw, filename=str(source))
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                 and n.name == 'observer_candidate']
    if len(functions) != 1:
        raise ValueError('pending_adapter:original_observer_count')
    original = functions[0]
    derived = copy.deepcopy(original)
    assignments = [n for n in ast.walk(derived) if isinstance(n, ast.Assign)
                   and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                   and n.targets[0].id == 'format_negative']
    expected = ast.parse(
        "bool(planning) and planning[-1]['decision'].get('status')=="
        "'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION'", mode='eval').body
    corrected = ast.parse(
        "bool(planning) and planning[-1].get('decision',{}).get('status')=="
        "'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION'", mode='eval').body
    if len(assignments) != 1 or ast.dump(assignments[0].value) != ast.dump(expected):
        raise ValueError('pending_adapter:exact_original_predicate')
    # Only this expression and the owned function name differ from the pinned source.
    assignments[0].value = ast.copy_location(corrected, assignments[0].value)
    derived.name = 'pending_decision_candidate'
    derived = ast.fix_missing_locations(derived)
    namespace = {k: v for k, v in vars(supply).items()
                 if not k.startswith('__') and not k.startswith('_QF_')}
    namespace.update(__name__=__name__ + '.derived',
                     __file__=str(Path(__file__).resolve()), __package__=None)
    exec(compile(ast.Module(body=[derived], type_ignores=[]),
                 namespace['__file__'], 'exec', dont_inherit=True), namespace)
    return namespace['pending_decision_candidate']


def observe():
    # Both original modules must have been loaded by the unchanged verified finder.
    import research_consumer_bootstrap as bootstrap
    import research_development_supply as supply
    expected = Path(supply.ROOT) / '10_scripts/research_consumer_bootstrap.py'
    if (Path(bootstrap.__file__) != expected
            or getattr(bootstrap, '_QF_VERIFIED_SOURCE_SHA', None) != BOOTSTRAP_SHA256):
        raise ValueError('pending_adapter:original_bootstrap_identity')
    return derive_observer(supply)()
