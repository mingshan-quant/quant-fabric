"""New checked entrypoint; unchanged original receiver logic and resource gates."""
from pathlib import Path
import os
import sys
import types
import hashlib

REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r12/receiver-compat')
IDENTITY_SHA = 'cdcb2154528dc449cdbd309f7ffbd8232e67bdc0244ce6fc230e0b6e2012600e'
RUNNER = Path('10_scripts/research_settlement_runner_r1.py')
RUNNER_SHA = '6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f'

def identity(root):
    path = root / REL / 'receiver_identity21.py'
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('receiver_entry21:physical_identity')
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != IDENTITY_SHA:
        raise ValueError('receiver_entry21:identity_pin')
    helper = types.ModuleType('receiver_entry_identity21')
    helper.__file__ = str(path)
    exec(compile(source, str(path), 'exec', dont_inherit=True), helper.__dict__)
    return helper

def execute(root):
    helper = identity(root)
    source = helper.raw(root / RUNNER, RUNNER_SHA, 1048576)
    helper.installed(root, root / helper.RELEASE, helper.RELEASE_SHA)
    # All project imports in the retained entry run only AFTER identity/acceptance.
    os.environ['QF_ROOT'] = str(root)
    sys.path.insert(0, str(root / '10_scripts'))
    namespace = dict(__name__='__main__', __file__=str(root / RUNNER),
                     __package__=None, __spec__=None, __cached__=None)
    exec(compile(source, str(root / RUNNER), 'exec', dont_inherit=True), namespace)

if __name__ == '__main__':
    root = Path(__file__)
    for _ in (REL / 'receiver_runner21.py').parts:
        root = root.parent
    if root / REL / 'receiver_runner21.py' != Path(__file__) or root.resolve() != root:
        raise ValueError('receiver_entry21:physical_versioned_entry')
    execute(root)
