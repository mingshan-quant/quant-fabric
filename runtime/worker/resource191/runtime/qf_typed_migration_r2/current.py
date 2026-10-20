"""Actual current maintenance IO/live source checks; no forward constructor."""
import types
import contextlib
import ast
import builtins
from copy import deepcopy
import dis
import hashlib
import importlib
import json
from pathlib import Path
import sys
import qf_research_d_live as live
import qf_research_d_io as original_io
import qf_research_d_owner as owner
from qf_typed_engine_r1.source import need, read_source, nested, checked_method
LIVE_SHA='48d0b572411592ab80ce77052892401c4e15cfc2a16401343f04cf5dcfac7a0d'
IO_SHA='fc7156529ccd32cd8519ccdb4e1474b4245f8d6184f1a6da4af34c5258856337'
OWNER_SHA='d79c32b9541e49692b2ef9962f0451b2ebca859d542764ec006eca6a0754ccfa'

def sources():
    from . import loaded
    base_raw=read_source(original_io.__file__,IO_SHA)
    base_compiled=compile(base_raw,original_io.__file__,'exec',dont_inherit=True)
    base_class=next(n for n in ast.parse(base_raw).body if isinstance(n,ast.ClassDef) and n.name=='ResearchDIO')
    for declaration in (n for n in base_class.body if isinstance(n,ast.FunctionDef)):
        loaded.function(vars(original_io.ResearchDIO)[declaration.name],
                        nested(base_compiled,'ResearchDIO',declaration.name),declaration,
                        original_io,base_compiled,klass=original_io.ResearchDIO)
    raw=read_source(live.__file__,LIVE_SHA)
    compiled=compile(raw,live.__file__,'exec',dont_inherit=True)
    tree=ast.parse(raw)
    need(live.LiveResearchDIO.__bases__==(original_io.ResearchDIO,),'actual_live_IO_base')
    need(live.OnDemandStorageOwner.__bases__==(live.LocalStorageOwner,),'actual_live_owner_base')
    for name in ('LiveResearchDIO','OnDemandStorageOwner'):
        klass=getattr(live,name)
        node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name)
        for declaration in (n for n in node.body if isinstance(n,ast.FunctionDef)):
            loaded.function(vars(klass)[declaration.name],nested(compiled,name,declaration.name),
                            declaration,live,compiled,klass=klass)
    owner_raw=read_source(owner.__file__,OWNER_SHA)
    owner_code=compile(owner_raw,owner.__file__,'exec',dont_inherit=True)
    owner_class=next(n for n in ast.parse(owner_raw).body if isinstance(n,ast.ClassDef) and n.name=='LocalStorageOwner')
    need(live.LocalStorageOwner is owner.LocalStorageOwner,'actual_live_owner_module_changed')
    for key in ('_instance_owned','observation_guard'):
        declaration=next(n for n in owner_class.body if isinstance(n,ast.FunctionDef) and n.name==key)
        loaded.function(vars(owner.LocalStorageOwner)[key],nested(owner_code,'LocalStorageOwner',key),
                        declaration,owner,owner_code,klass=owner.LocalStorageOwner)

    return live

COMPAT_SHA='b857fee3b286b87ef7404f92c17ba3b0a8c85e13820ecc1a4ddf4cb21aa898b1'

def compatibility_references(module, raw):
    """Qualify helper dispatch from this caller, never through helper.need."""
    need(type(module) is types.ModuleType and module.__name__ == 'qf_resource_io_compat_r1' and
         module.__spec__ is not None and module.__spec__.origin == module.__file__,
         'compat_helper_namespace_changed')
    # Independent caller bindings are the roots; reading helper imports back
    # from the helper would let a replaced guard certify itself.
    expected = {'ast':ast, 'builtins':builtins, 'deepcopy':deepcopy,
        'contextlib':contextlib, 'dis':dis, 'hashlib':hashlib,
        'importlib':importlib, 'json':json, 'Path':Path, 'sys':sys,
        'types':types, 'need':need, 'read_source':read_source, 'nested':nested}
    tree = ast.parse(raw)
    declared = set()
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                name = alias.asname or alias.name.split('.')[0]
                need(name in expected and vars(module).get(name) is expected[name],
                     'compat_import_binding_changed')
                declared.add(name)
    need(declared == set(expected), 'compat_import_binding_changed')
    need(module.__builtins__ is vars(builtins), 'compat_dispatch_builtins_changed')
    expected['INDEX_PATH'] = Path(module.__file__).absolute().parents[1]/'RESOURCE_COMPAT_ORIGINAL_PINS.json'
    expected['ORIGINAL_INDEX_SHA'] = next(ast.literal_eval(n.value) for n in tree.body if
        isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'ORIGINAL_INDEX_SHA' for t in n.targets))
    need(type(module.INDEX_PATH) is type(expected['INDEX_PATH']) and module.INDEX_PATH == expected['INDEX_PATH'],
         'compat_dispatch_global_changed')
    compiled = compile(raw, module.__file__, 'exec', dont_inherit=True)
    pending = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            fn = vars(module).get(node.name)
            code = nested(compiled, node.name)
            need(type(fn) is types.FunctionType and fn.__globals__ is vars(module) and
                 fn.__builtins__ is vars(builtins) and fn.__code__ == code and not fn.__closure__,
                 'compat_dispatch_global_changed')
            expected[node.name] = fn
            pending.append(code)
    while pending:
        code = pending.pop()
        for instruction in dis.get_instructions(code):
            if instruction.opname != 'LOAD_GLOBAL':
                continue
            name = instruction.argval
            if name in expected:
                actual = vars(module).get(name)
                if name in ('INDEX_PATH', 'ORIGINAL_INDEX_SHA'):
                    need(type(actual) is type(expected[name]) and actual == expected[name],
                         'compat_dispatch_global_changed')
                else:
                    need(actual is expected[name], 'compat_dispatch_global_changed')
            else:
                need(name not in vars(module) and name in vars(builtins),
                     'compat_dispatch_global_changed')
        pending.extend(c for c in code.co_consts if type(c) is types.CodeType)

def compatible_source():
    import importlib
    from qf_typed_engine_r1.source import checked_function
    from . import loaded
    module=importlib.import_module('qf_resource_io_compat_r1')
    raw=read_source(module.__file__,COMPAT_SHA)
    compatibility_references(module,raw)
    loaded.module(module)
    for name in ('qualify_io','qualify_checkpoint','lineage','probe_existing_head'):
        checked_function(module,COMPAT_SHA,name)
    return module

def qualified_io(worker,io):
    return compatible_source().qualify_io(worker,io)

def qualified_checkpoint(worker,io):
    return compatible_source().qualify_checkpoint(worker,io)

def lineage(worker,io,state,head):
    result = compatible_source().lineage(worker,io,state,head)
    from . import namespace
    if namespace.selected(io): namespace.lineage(io,state,head)
    return result

def readonly_recovery_probe(worker):
    return compatible_source().probe_existing_head(worker)

def qualified_owner(io):
    """Exact original owner chosen by complete Source/CP/prior qualification."""
    kind=qualified_io(io.worker,io)
    need(kind in ('LiveResearchDIO','TypedResearchDIO','FirstResearchDIO','ForwardResearchDIO'),
         'actual_selected_original_owner_required')
    return io.owner.worker is io.worker and io.owner.io is io
