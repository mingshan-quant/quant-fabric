"""Return the original receiver to Main; no native resource budget is implemented."""
import ast
import hashlib
from pathlib import Path
import sys
import types

IDENTITY_SHA = '065f91517eb30cae9789442d870fdd196ed5a202ee3a119f0a586bd00930bbb1'
REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/receiver-expression-r17/candidate')


def identity(root):
    path = root / REL / 'receiver_identity17.py'
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('receiver_entry17:physical_identity')
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != IDENTITY_SHA:
        raise ValueError('receiver_entry17:identity_pin')
    i = types.ModuleType('receiver_entry_identity17')
    i.__file__ = str(path)
    exec(compile(source, str(path), 'exec', dont_inherit=True), i.__dict__)
    return i


def main_resource_required(*args, **kwargs):
    raise ValueError('receiver_entry17:Main_explicit_resource_runtime_binding_required')


def retained(root):
    root = Path(root)
    i = identity(root)
    old = i.retained(root)
    h, _ = old.original(root)
    config = h.decode(h.read(root / '09_configs/research_settlement_receiver.json'))
    ref = config['release']
    f, pins = i.installed(root, root / ref['path'], ref['sha256'])
    context = i.authenticate(root, root / ref['path'], ref['sha256'])
    artifacts = i.artifact_binding(old, h, root,
        h.decode(h.checked_ref(root, context['binding']['migration_manifest'])))
    i.require(config['runner'] == artifacts['receiver_entry17.py']
              and config['intake_helper'] == artifacts['prepare_native_intake17.py']
              and config['qualification_adapter'] == artifacts['qualification_adapter17.py']
              and config['engineering_manifest'] == context['binding']['migration_manifest'], 'explicit_receiver_config')
    rel = str(i.BASE / 'choices-compat-r16/operating_entry.py')
    e = i.load(root, dict(path=rel,sha256=i.RETAINED_SOURCE_PINS[rel]), 'retained_resource_entry16')
    i.require(e.ROOT == root, 'retained_entry_root')

    sys.path.insert(0, str(root / '10_scripts'))
    path = root / '10_scripts/research_settlement_runner_r1.py'
    source = old.raw(path, e.RUNNER_PIN, 1048576)
    tree = ast.parse(source, str(path))
    cli = tree.body[-1]
    i.require(isinstance(cli, ast.If) and ast.unparse(cli.test) == "__name__ == '__main__'",
              'original_cli_shape')
    runner = dict(__name__='retained_immutable_receiver', __file__=str(path))
    exec(compile(ast.Module(body=tree.body[:-1], type_ignores=[]), str(path), 'exec'), runner)
    choices = str(i.BASE / 'choices-compat-r16/choices_contract22.py')
    runner['C'] = i.load(root,dict(path=choices,sha256=i.RETAINED_SOURCE_PINS[choices]),
                         'retained_choices_with_accepted_expression_pin')
    # The original choice limits/date/ID checks remain; only its obsolete F pin
    # is rebound to the exact installed, independently accepted current closure.
    runner['C'].FINITE_SHA = pins['research_development_finite_allocation.py']
    i.require(f._LOADED_SOURCE_SHA == pins, 'finite_identity_changed')
    # Main's existing resource_runtime.py must install its own reservation/window
    # hooks. No E.bound(), new counter, debit, refill or native invocation here.
    runner['reserve_native'] = main_resource_required
    return runner, cli


if __name__ == '__main__':
    main_resource_required()
