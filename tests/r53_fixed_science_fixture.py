"""One explicit historical scientific fixture, never a runtime source chooser.

Successful old71 numeric/selector tests run only this fixed R51 contract.
Current-source loading, recovery and old-record refusals are tested separately.
No caller-supplied ref, production state, key or remote source is accepted.
"""
import atexit
from contextlib import contextmanager
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

COMMIT = '9a8a0d9e997aa746c4d4348830675e5ceb3a0f0e'
CURRENT_ROOT = Path(__file__).resolve().parents[1]
_fixture = None
_modules = None
NAMES = ('supply_core', 'historical_research_v1', 'throughput',
         'l0_vectorized_v1', 'l0_refinement_v1', 'l0_run_files_v1',
         'continuing_plan', 'continuing_l0', 'closed_jobs_v1', 'result_delivery',
         'contract_v1', 'l0_downstream_selector_v2', 'l0_pair_selector_v1',
         'input_versions', 'pair_context_v1', 'history_runtime')


def root():
    global _fixture
    if _fixture is None:
        temporary = tempfile.TemporaryDirectory(prefix='r53-fixed-r51-science-')
        target = Path(temporary.name) / 'source'
        subprocess.check_call(['git', '--no-replace-objects', '-C', str(CURRENT_ROOT),
                               'cat-file', '-e', COMMIT + '^{commit}'])
        subprocess.check_call(['git', 'clone', '-q', '--no-hardlinks', '--no-checkout',
                               str(CURRENT_ROOT), str(target)])
        subprocess.check_call(['git', '--no-replace-objects', '-C', str(target),
                               'checkout', '-q', '--detach', COMMIT])
        _fixture = temporary, target
        atexit.register(temporary.cleanup)
        print('FIXED_OLD_SCIENTIFIC_FIXTURE=' + json.dumps({'commit': COMMIT,
            'source': 'R51_HISTORY_ONLY_NOT_CURRENT_CORE_ACCEPTANCE'}))
    return _fixture[1]


def modules():
    """Import only the fixed fixture modules; restore caller import bindings.

    Returned module objects retain their explicitly frozen scientific globals.
    This does not replace any current-source test's module or worktree bytes.
    """
    global _modules
    if _modules is None:
        source = root()
        previous = {name: sys.modules.get(name) for name in NAMES}
        old_path = list(sys.path)
        try:
            for name in NAMES:
                sys.modules.pop(name, None)
            sys.path[:0] = [str(source / 'core/producer'), str(source / 'producer')]
            _modules = {name: importlib.import_module(name) for name in NAMES}
        finally:
            sys.path[:] = old_path
            for name, value in previous.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value
    return dict(_modules)


@contextmanager
def scientific_import_scope():
    """Bound late imports to the same fixed scientific fixture during a test."""
    frozen=modules();source=root();old_path=list(sys.path)
    previous={name:sys.modules.get(name)for name in NAMES}
    packages={name:value for name,value in sys.modules.items()
              if name=='producer' or name.startswith('producer.')}
    try:
        for name in packages:
            sys.modules.pop(name,None)
        sys.modules.update(frozen)
        sys.path[:0]=[str(source/'core/producer'),str(source/'producer'),str(source)]
        yield
    finally:
        sys.path[:]=old_path
        for name in list(sys.modules):
            if name=='producer' or name.startswith('producer.'):
                sys.modules.pop(name,None)
        sys.modules.update(packages)
        for name,value in previous.items():
            if value is None:sys.modules.pop(name,None)
            else:sys.modules[name]=value
