"""Use the exact source-owned restricted FT2026.8 consumer with a private Job.

No public sys.modules alias or function/class patch. All inherited D/STARTED,
lease, day, factory, physical-output and pipe checks remain in the original.
"""
import builtins
import importlib
from pathlib import Path
import types
from . import binding
from .source import read_source, need

CONSUMER_SHA = 'e93cf96a5f6e70348146c73addca6875989423db1ca8414e6973fa1cb640199d'
_LOADED = None

def _load(guard):
    global _LOADED
    jobs = binding.jobs(guard)
    path = Path(__file__).parent / 'original_continuation.py'
    raw = read_source(path, CONSUMER_SHA)
    if _LOADED is not None:
        need(_LOADED.jobs is jobs, 'private_job_binding_changed')
        return _LOADED
    module = types.ModuleType(__package__ + '._original_continuation')
    module.__file__ = str(path)
    module.__package__ = __package__
    original_import = builtins.__import__
    def scoped_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 0 and name == 'qf_process_scope':
            return jobs
        return original_import(name, globals, locals, fromlist, level)
    private_builtins = dict(vars(builtins))
    private_builtins['__import__'] = scoped_import
    module.__dict__['__builtins__'] = private_builtins
    exec(compile(raw, str(path), 'exec', dont_inherit=True), vars(module))
    need(module.jobs is jobs and module.PROCESS_SHA == binding.PROCESS_SHA and
         module.ENGINE_SHA == binding.ENGINE_SHA, 'original_consumer_private_graph')
    module.runtime_pins()
    _LOADED = module
    return module

def run_process(worker, argv, *, layout, metadata_prepare, cwd, env, timeout, before_launch, **kwargs):
    engine = binding.engine(before_launch)
    task = getattr(getattr(worker, '_research_d_io', None), '_task', None)
    need(type(task) is dict and type(task.get('params')) is dict and
         task['params'].get('D_ft_child_export') == 'original_ft2026_8_child_parent_restricted_export_v3',
         'explicit_ft2026_8_restricted_selector')
    need(engine.engine2_budget(before_launch)['task_id'] == task.get('task_id'),
         'continuation_claim_required')
    consumer = _load(before_launch)
    consumer.runtime_pins()
    return consumer.run_process(worker, argv, layout=layout, metadata_prepare=metadata_prepare,
        cwd=cwd, env=env, timeout=timeout, before_launch=before_launch, **kwargs)
