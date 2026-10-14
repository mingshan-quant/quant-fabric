"""Private exact FT8 helper graph for current IO2bc without public replacement.

Only the fixed helper names below can be loaded. Original bodies, vendor pins,
export limits and READY/input checks are retained. Their IO import is a private
four-symbol view: actual current ResearchDIO plus the exact forward basename
validator. There is no public module alias, arbitrary plugin or grant bridge.
"""
import builtins
import ast
import contextlib
from io import BytesIO, StringIO
import importlib
from pathlib import Path
import types
from qf_typed_engine_r1.source import need, read_source, nested, checked_function
from . import current, validation
from .native_source import defaults,constants

ROOT=Path(__file__).absolute().parents[2]/'upstream'
SOURCES={
 'qf_d_ft2026_8_storage':'b816ee84231c1c0ff307a9c99973dc8365481290332a5e7b7fbdda1bac05f8b3',
 'qf_d_ft2026_8_parent_preparation':'78770621e799571092c6c0c2709c7a8fe3164a215d5c084cf49525678c7d6fab',
 'qf_d_ft2026_8_parent_preparation_cached':'0e620f669a86ad587784588911d748f8a678bada8add34f36967feabe6874a30',
 'qf_d_ft2026_8_cached_artifact':'39f795d3755b876efd2a240d81527a1775a07c61970950758abf1bef8cc54330',
 'qf_d_ft2026_8_child_restricted':'4dadc7d8269b1e21c24e96febfcb0f8a0babead92fee3fd0a449b78d63fe1962',
 'qf_d_ft_metadata_audit_capture':'cd78d9b2bd2ea0a7675d5c01fec1033816ceffe0bdbcb7573404c9ebbfe732c5',
 'qf_d_ft_metadata_audit_continuation':'6409c42366d0f244a49becb29efa85135105d562a27bfa56c702e47102e7c1aa',
}
_LOADED={}
_LOADING=set()
_ACCOUNTED={}
_ACCOUNT_NAMES={'qf_d_ft2026_8_storage':('export_native_write',),
 'qf_d_ft2026_8_parent_preparation_cached':('preparation_native_write',)}

def io_view():
    current.sources()
    actual=current.original_io
    checked_function(actual,current.IO_SHA,'input_identity')
    # The validator reads/qualifies the exact retained original function on
    # every call. Its acceptance does not authorize a runtime/grant or write.
    view=types.ModuleType(__package__+'._current_IO_view')
    view.__file__=actual.__file__
    view.ResearchDIO=actual.ResearchDIO
    view.input_identity=actual.input_identity
    view.TASK_TYPES=actual.TASK_TYPES
    view.validate_derived_strategy_filename=validation.filename
    return view

def source(name):
    need(name in SOURCES,'FT8_private_fixed_helper_only')
    path=ROOT/('ft8_'+name+'.py')
    return path,read_source(path,SOURCES[name])

def recheck(name,module,*,fixed_source=None,importer=None):
    path,raw=source(name) if fixed_source is None else fixed_source
    compiled=compile(raw,str(path),'exec',dont_inherit=True)
    tree=ast.parse(raw);declared_nodes={n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
    constants(module,tree)
    need(module.__file__==str(path) and module.__dict__['__builtins__']['__import__'] is
         (scoped_import if importer is None else importer),
         'FT8_private_namespace_changed')
    # Exact top-level function CodeTypes, including all source-owned guards.
    # No source predicate is discarded to make the current IO import succeed.
    for declared in (c for c in compiled.co_consts if isinstance(c,types.CodeType) and c.co_name in declared_nodes):
        obj=vars(module).get(declared.co_name)
        counted=_ACCOUNTED.get((name,declared.co_name))
        if counted is not None:
            original,wrapper=counted
            need(obj is wrapper and wrapper.__code__==_counted_native_write.__code__ and
                 wrapper.__globals__.get('_counted_original') is original and
                 wrapper.__globals__.get('_counted_key')==(name,declared.co_name) and not wrapper.__closure__,
                 'FT8_private_effect_accounting_wrapper_changed')
            obj=original
        if type(obj) is types.FunctionType:
            need(obj.__globals__ is vars(module) and obj.__code__==declared and not obj.__closure__,
                 'FT8_private_function_changed')
            from . import loaded
            loaded.function(obj,declared,declared_nodes[declared.co_name],module,compiled)
        elif type(obj) is type:
            class_node=declared_nodes[declared.co_name]
            bases=[]
            for base in class_node.bases:
                if isinstance(base,ast.Name):bases.append({'BytesIO':BytesIO,'StringIO':StringIO}[base.id])
                elif (name=='private_e93_continuation' and isinstance(base,ast.Attribute) and
                      isinstance(base.value,ast.Name) and base.value.id=='channel' and base.attr=='Receiver'):
                    bases.append(module.channel.Receiver)
                else:need(False,'FT8_private_class_base_unlisted')
            bases=tuple(bases) or (object,)
            need(obj.__bases__==bases,'FT8_private_class_base_changed')
            members={n.name for n in class_node.body if isinstance(n,ast.FunctionDef)}
            expected=members|{'__module__','__doc__'}
            if bases==(object,):expected|={'__dict__','__weakref__'}
            need(set(vars(obj))==expected,'FT8_private_class_members_changed')
            for method in (c for c in declared.co_consts if isinstance(c,types.CodeType)):
                value=vars(obj).get(method.co_name)
                if type(value) is property:
                    need(value.fset is None and value.fdel is None,'FT8_private_property_changed')
                    value=value.fget
                if isinstance(value,(staticmethod,classmethod)):value=value.__func__
                declaration=next(n for n in class_node.body if isinstance(n,ast.FunctionDef) and n.name==method.co_name)
                from . import loaded
                loaded.function(value,method,declaration,module,compiled,klass=obj,
                                other_decorators=('property','staticmethod','classmethod'))

        else:
            need(False,'FT8_private_source_member_missing')
    return module

def scoped_import(name,globals=None,locals=None,fromlist=(),level=0):
    if level==0 and name=='qf_research_d_io':return io_view()
    if level==0 and name in SOURCES:return load(name)
    return builtins.__import__(name,globals,locals,fromlist,level)

def load(name):
    path,raw=source(name)
    if name in _LOADED:return recheck(name,_LOADED[name])
    need(name not in _LOADING,'FT8_private_import_cycle')
    _LOADING.add(name)
    try:
        module=types.ModuleType(__package__+'._fixed_'+name)
        module.__file__=str(path);module.__package__=__package__
        namespace=dict(vars(builtins));namespace['__import__']=scoped_import
        module.__dict__['__builtins__']=namespace
        # Explicit application source loading only at the selected FT entry.
        # __name__ is private, so the original child main guard is not executed.
        exec(compile(raw,str(path),'exec',dont_inherit=True),vars(module))
        recheck(name,module)
        for function in _ACCOUNT_NAMES.get(name,()):
            original=vars(module)[function];namespace=dict(globals())
            namespace.update(_counted_original=original,_counted_key=(name,function))
            wrapper=types.FunctionType(_counted_native_write.__code__,namespace,function)
            _ACCOUNTED[(name,function)]=(original,wrapper);vars(module)[function]=wrapper
        recheck(name,module);_LOADED[name]=module
        return module
    finally:_LOADING.remove(name)

def _counted_native_write(native,target,payload,bound,terminal):
    from . import finite_execution,loaded
    Window=finite_execution.Window
    io=terminal.io;window=getattr(io,'_typed_window',None)
    need(type(window) is Window and window.io is io and not window.closed,
         'FT8_private_source_owned_parent_window_required')
    loaded.instance(window,finite_execution,'Window')
    original,wrapper=_ACCOUNTED[_counted_key]
    need(original is _counted_original and wrapper.__code__==_counted_native_write.__code__,
         'FT8_private_original_export_body_binding_changed')
    need(type(payload) is bytes and type(bound) is int and len(payload)<=bound<=
         window.plan['payload_limit_bytes'],'FT8_private_export_allocation_bound_required')
    # Preallocation may exceed encoded bytes. Count the original source-derived
    # native allocation ceiling before CreateFile, not only len(payload).
    window.occupy('file',target,bound)
    window.budget_check()
    # Original terminal phase, native exclusive-create/preallocation/flush /
    # allocation readback and first-error preservation still execute unchanged.
    value=original(native,target,payload,bound,terminal)
    window.check()
    return value

def recheck_all():
    current.sources()
    for name,module in tuple(_LOADED.items()):recheck(name,module)
    return True
