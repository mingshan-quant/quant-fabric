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
    return _fixture[1].resolve()


@contextmanager
def _scientific_module_scope(source):
    """Isolate only the fixed project's module names and frozen path aliases."""
    source = Path(source).resolve()
    names = {p.stem for directory in (source/'core/producer', source/'producer')
             for p in directory.glob('*.py') if p.stem != '__init__'}
    def selected(name, value):
        if name in names or name == 'producer' or name.startswith('producer.'):
            return True
        filename = getattr(value, '__file__', None)
        return isinstance(filename, str) and Path(filename).resolve().is_relative_to(source)
    previous = {name: value for name, value in sys.modules.copy().items() if selected(name, value)}
    old_path = list(sys.path)
    try:
        for name in previous:
            sys.modules.pop(name, None)
        sys.path[:0] = [str(source/'core/producer'), str(source/'producer'), str(source)]
        yield
    finally:
        # Preserve stdlib/unrelated modules, but remove every scoped late
        # project import (including aliases) before restoring current objects.
        for name, value in sys.modules.copy().items():
            if selected(name, value):
                sys.modules.pop(name, None)
        sys.modules.update(previous)
        sys.path[:] = old_path


def modules():
    """Import only fixed fixture modules; restore all current project bindings."""
    global _modules
    if _modules is None:
        source = root()
        with _scientific_module_scope(source):
            _modules = {name: importlib.import_module(name) for name in NAMES}
    return dict(_modules)


@contextmanager
def scientific_import_scope():
    """Bind late project imports to the same fixture; restore entry identities."""
    frozen = modules()
    with _scientific_module_scope(root()):
        sys.modules.update(frozen)
        yield
