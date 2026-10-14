"""Original restricted FT8 parent with private compatible helper/child graph.

No public aliases. The old public IO2bc and health/process/cost/core are untouched.
Original guards/body/limits/Job factory, READY/pins/physical export/CPday/ACK
remain. New child file selection is a source-fixed wrapper over the exact child
body, not an arbitrary bridge or a different CLI mode.
"""
import builtins
from pathlib import Path
import types
import sys
from qf_typed_engine_r1 import binding
from qf_typed_engine_r1.source import need,read_source
from . import ft8_private

SOURCE_SHA='e93cf96a5f6e70348146c73addca6875989423db1ca8414e6973fa1cb640199d'
SOURCE_PATH=Path(__file__).absolute().parents[2]/'upstream/ft8_original_continuation.py'
ENTRY_PATH=Path(__file__).absolute().with_name('ft8_child_entry.py')
ENTRY_SHA='99f5526fe6c7735c05ced7a72191528cfc1770bd75085bab21295b5d9931e17f'
_LOADED=None
_JOBS=None

def private_import(name,globals=None,locals=None,fromlist=(),level=0):
    if level==0 and name=='qf_process_scope':return _JOBS
    if level==0 and name=='qf_research_d_io':return ft8_private.io_view()
    if level==0 and name in ft8_private.SOURCES:
        value=ft8_private.load(name)
        return ChildEntry(value) if name=='qf_d_ft2026_8_child_restricted' else value
    return builtins.__import__(name,globals,locals,fromlist,level)

class ChildEntry:
    """Only executable pathname differs; original functions keep their namespace.

    The original source_pins continues to include the original child source.
    Original runtime_pins additionally includes this fixed wrapper source path.
    """
    def __init__(self,original):
        self.original=original;self.__file__=str(ENTRY_PATH)
    def __getattr__(self,name):return getattr(self.original,name)

def recheck(module,jobs):
    """Check original whole CodeTypes as well as the fixed Job/child wiring."""
    raw=read_source(SOURCE_PATH,SOURCE_SHA);read_source(ENTRY_PATH,ENTRY_SHA)
    from qf_typed_engine_r1.source import checked_class
    # The private source class extends the unchanged bounded pipe receiver.
    checked_class(module.channel,module.CHANNEL_SHA,'Receiver')
    child=ft8_private.load('qf_d_ft2026_8_child_restricted')
    need(module.jobs is jobs is _JOBS and type(module.child) is ChildEntry and
         vars(module.child)=={'original':child,'__file__':str(ENTRY_PATH)} and
         module.ResearchDIO is ft8_private.current.original_io.ResearchDIO and
         module.input_identity is ft8_private.current.original_io.input_identity,
         'FT8_private_cached_parent_dependency_changed')
    ft8_private.recheck('private_e93_continuation',module,
        fixed_source=(SOURCE_PATH,raw),importer=private_import)
    ft8_private.recheck_all()
    return module

def load(guard):
    global _LOADED,_JOBS
    from . import loaded
    loaded.module(sys.modules[__name__]);loaded.module(ft8_private)
    jobs=binding.jobs(guard)
    raw=read_source(SOURCE_PATH,SOURCE_SHA)
    read_source(ENTRY_PATH,ENTRY_SHA)
    if _LOADED is not None:
        return recheck(_LOADED,jobs)
    need(_JOBS is None or _JOBS is jobs,'FT8_private_Job_changed')
    _JOBS=jobs
    module=types.ModuleType(__package__+'._original_restricted_parent')
    module.__file__=str(SOURCE_PATH);module.__package__=__package__
    namespace=dict(vars(builtins));namespace['__import__']=private_import
    module.__dict__['__builtins__']=namespace
    exec(compile(raw,str(SOURCE_PATH),'exec',dont_inherit=True),vars(module))
    need(module.jobs is jobs and module.PROCESS_SHA==binding.PROCESS_SHA and
         module.ENGINE_SHA==binding.ENGINE_SHA and module.child.original is
         ft8_private.load('qf_d_ft2026_8_child_restricted'),'FT8_private_complete_graph_changed')
    original=module.audit_native_write
    key=('private_e93_continuation','audit_native_write')
    namespace=dict(vars(ft8_private));namespace.update(_counted_original=original,_counted_key=key)
    wrapper=types.FunctionType(ft8_private._counted_native_write.__code__,namespace,'audit_native_write')
    ft8_private._ACCOUNTED[key]=(original,wrapper);module.audit_native_write=wrapper
    recheck(module,jobs);module.runtime_pins();_LOADED=module
    return module

def run_process(worker,argv,*,layout,metadata_prepare,cwd,env,timeout,before_launch,**kwargs):
    task=getattr(getattr(worker,'_research_d_io',None),'_task',None)
    need(type(task) is dict and task.get('params',{}).get('D_ft_child_export')==
         'original_ft2026_8_child_parent_restricted_export_v3','FT8_private_selected_original_task')
    engine=binding.engine(before_launch)
    need(engine.engine2_budget(before_launch)['task_id']==task['task_id'],'FT8_private_same_claim')
    consumer=load(before_launch)
    read_source(ENTRY_PATH,ENTRY_SHA)
    recheck(consumer,consumer.jobs);consumer.runtime_pins()
    try:
        result=consumer.run_process(worker,argv,layout=layout,metadata_prepare=metadata_prepare,
            cwd=cwd,env=env,timeout=timeout,before_launch=before_launch,**kwargs)
        read_source(ENTRY_PATH,ENTRY_SHA)
        recheck(consumer,consumer.jobs);consumer.runtime_pins()
        return result
    except BaseException:
        # The actual original exception/unknown remains primary and is not a
        # permission to rerun the original native operation.
        raise
