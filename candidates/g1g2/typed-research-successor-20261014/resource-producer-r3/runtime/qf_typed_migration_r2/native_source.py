"""Qualify loaded read-only native bodies before construction and at return.

Read/compile only. This never executes a public module, constructor, sampler or
writer. Exact source plus the loaded function/class/dependency identity is
required; a matching disk hash alone cannot authorize a substituted Native.
"""
import ast
import copy
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone, timedelta
import hashlib
import json
import ntpath
import os
from pathlib import Path, PureWindowsPath
import re
import struct
import sys
import contextlib
import importlib
import operator
import types
import time
from zoneinfo import ZoneInfo
from qf_typed_engine_r1.source import need, read_source, nested

PINS = {
 'qf_d_native_pages':'f3d80b1f028eeaf7f38ba91452012c549da4f91919a7a6a37d0ad2ff5c3ae09c',
 'qf_d_project_native_pages_diagnostic_v7':'4657549fdd4c611a7418469a8580ef5859911ce52e7c0d5f919ce7974e6696aa',
 'qf_d_project_readonly_diagnostic_v7':'64033df225acfd4ec583584c8a07d4335d138b36a72685bbf1c8069db879702b',
 'qf_d_storage.sampler':'4da46949a21967e830396814dff0ecc6c3e68640554f15595b268576886a4865',
 'qf_d_readonly_alias_inventory_v1':'a1b80e997250f9f939d2c09f2edb36f355be039891b53fd1d77d5e2e52e7f03b',
 'qf_d_project_allocation':'cee8209ba98c1d096e8d70cf45a5233ee11f19ea11aecac2f2d11e33bc207ac1',
 'qf_d_paged_sampling':'2c5d4fc1e311d41006a1cd70420c361d54d9e6a5937e1540be01bba9e4d01a30',
 'qf_d_storage.consumer':'877769f2349dee4520ab1b78a20a2f798466aa13e656fabaebd3357bcabed1a9',
 'qf_d_storage.storage_v2':'c36e0c33a1f9c4f5aae2517a8210ad04089773e83ff5151fff18da355ae5d789',
 'qf_d_storage.shanghai_zone':'fc4c3ef3947661676a88342ff3a0c87a60f6fd9b3a14b414c58b96f444584866',
}
# Immutable compiled code is reused only after every fresh physical-source
# read/hash. Cache keys include exact filename and full source bytes.
_COMPILED = {}
_STANDARD = {'ast':ast,'contextmanager':contextlib.contextmanager,'ctypes':ctypes,'w':wintypes,
 'datetime':datetime,'timezone':timezone,'timedelta':timedelta,'hashlib':hashlib,'json':json,
 'ntpath':ntpath,'os':os,'Path':Path,'PureWindowsPath':PureWindowsPath,'re':re,
 'struct':struct,'sys':sys,'time':time,'deepcopy':copy.deepcopy,'ZoneInfo':ZoneInfo}

def compiled(module):
    raw = read_source(module.__file__, PINS[module.__name__])
    key = (module.__file__, raw)
    if key not in _COMPILED:
        need(len(_COMPILED) < 16, 'native_compiled_cache_bound')
        _COMPILED[key] = (compile(raw, module.__file__, 'exec', dont_inherit=True), ast.parse(raw))
    return _COMPILED[key]

def function(module, code, name):
    fn = vars(module).get(name)
    need(type(fn) is types.FunctionType and fn.__globals__ is vars(module) and
         fn.__code__ == nested(code, name) and not fn.__closure__, 'native_loaded_function_changed')
    tree = compiled(module)[1]
    declaration = next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
    defaults(fn,declaration,module,code)
    return fn

def klass(module, code, name, bases):
    cls = vars(module).get(name)
    need(type(cls) is type and cls.__bases__ == bases, 'native_loaded_class_changed')
    declared = nested(code, name)
    methods = {c.co_name:c for c in declared.co_consts if isinstance(c, types.CodeType)}
    expected = set(methods) | {'__module__','__doc__'}
    if bases == (object,): expected |= {'__dict__','__weakref__'}
    if '__classcell__' in declared.co_names: expected |= {'__classcell__'}
    # __classcell__ is consumed by type construction, never retained on class.
    expected.discard('__classcell__')
    need(set(vars(cls)) == expected, 'native_loaded_class_members_changed')
    for name, declared_fn in methods.items():
        fn = vars(cls)[name]
        wrapped = getattr(fn, '__wrapped__', None)
        if wrapped is not None:
            probe = contextlib.contextmanager(lambda:None)
            need(type(fn) is types.FunctionType and fn.__globals__ is vars(contextlib) and
                 fn.__code__ == probe.__code__ and fn.__closure__ and len(fn.__closure__)==1 and
                 fn.__closure__[0].cell_contents is wrapped, 'native_context_wrapper_changed')
            fn = wrapped
        need(type(fn) is types.FunctionType and fn.__globals__ is vars(module) and
             fn.__code__ == declared_fn and not fn.__closure__ and fn.__defaults__ is None and
             fn.__kwdefaults__ is None, 'native_loaded_method_changed')
    return cls

_OPS = {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
        ast.Pow:operator.pow,ast.BitOr:operator.or_,ast.LShift:operator.lshift}
def literal(node):
    if isinstance(node, ast.Constant): return node.value
    if isinstance(node, (ast.Tuple,ast.List,ast.Set)):
        values = [literal(x) for x in node.elts]
        return tuple(values) if isinstance(node,ast.Tuple) else set(values) if isinstance(node,ast.Set) else values
    if isinstance(node, ast.Dict): return {literal(k):literal(v) for k,v in zip(node.keys,node.values)}
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](literal(node.left),literal(node.right))
    if isinstance(node, ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='frozenset' and len(node.args)==1:
        return frozenset(literal(node.args[0]))
    raise ValueError('not_a_fixed_literal')

def default_matches(actual, declaration, module, code):
    if isinstance(declaration,ast.Attribute) and isinstance(declaration.value,ast.Name) and declaration.value.id=='time' and declaration.attr=='monotonic':
        return actual is time.monotonic
    if isinstance(declaration,ast.Lambda):
        candidates=[c for c in code.co_consts if isinstance(c,types.CodeType) and c.co_name=='<lambda>' and c.co_firstlineno==declaration.lineno]
        return len(candidates)==1 and type(actual) is types.FunctionType and actual.__globals__ is vars(module) and actual.__code__==candidates[0] and not actual.__closure__
    expected=literal(declaration)
    return type(actual) is type(expected) and actual==expected

def defaults(fn,declaration,module,code):
    expected=declaration.args.defaults;actual=fn.__defaults__ or ()
    need(len(actual)==len(expected) and all(default_matches(a,d,module,code) for a,d in zip(actual,expected)),
         'native_loaded_defaults_changed')
    expected={a.arg:d for a,d in zip(declaration.args.kwonlyargs,declaration.args.kw_defaults) if d is not None}
    actual=fn.__kwdefaults__ or {}
    need(set(actual)==set(expected) and all(default_matches(actual[k],d,module,code) for k,d in expected.items()),
         'native_loaded_defaults_changed')

def constants(module, tree):
    for node in tree.body:
        if not isinstance(node,ast.Assign) or len(node.targets)!=1 or not isinstance(node.targets[0],ast.Name):continue
        name = node.targets[0].id
        if not name.isupper():continue
        try: expected = literal(node.value)
        except (ValueError,TypeError):continue
        actual = vars(module).get(name)
        need(type(actual) is type(expected) and actual==expected, 'native_loaded_constant_changed')

def qualify():
    modules = {name:importlib.import_module(name) for name in PINS}
    codes = {}
    for name,module in modules.items():
        code,tree = compiled(module);codes[name]=code;constants(module,tree)
        for node in tree.body:
            if isinstance(node,ast.Import):
                bindings=[a.asname or a.name.split('.')[0] for a in node.names]
            elif isinstance(node,ast.ImportFrom):
                bindings=[a.asname or a.name for a in node.names]
            else:continue
            for binding in bindings:
                if binding in _STANDARD:
                    need(vars(module).get(binding) is _STANDARD[binding], 'native_loaded_standard_binding_changed')
    base = modules['qf_d_native_pages'];native = modules['qf_d_project_native_pages_diagnostic_v7']
    sampler = modules['qf_d_storage.sampler'];alias = modules['qf_d_readonly_alias_inventory_v1']
    alloc = modules['qf_d_project_allocation'];paged = modules['qf_d_paged_sampling']
    readonly = modules['qf_d_project_readonly_diagnostic_v7'];consumer=modules['qf_d_storage.consumer']
    v2=modules['qf_d_storage.storage_v2'];zone=modules['qf_d_storage.shanghai_zone']
    base_cls=klass(base,codes[base.__name__],'Native',(object,))
    klass(native,codes[native.__name__],'Native',(base_cls,))
    handle_cls=klass(sampler,codes[sampler.__name__],'WindowsHandles',(object,))
    for module,names in (
        (base,('parse_journal',)),(sampler,('reject_named_streams',)),
        (native,('directory_stream_query',)),(alloc,('need','directory_stream_upper_bound')),
        (alias,('need','record','summarize')),(paged,('contained','invalidate','page_validate')),
        (readonly,('need','advance','journal_to')),
        (consumer,('require','encoded','digest','instant','scope_identity')),
        (v2,('_need','_text','_time','_project_binding','_project_scope','business_window')),
        (zone,('require','load_shanghai','bundled_shanghai'))):
        for name in names:function(module,codes[module.__name__],name)
    need(base.WindowsHandles is handle_cls and native.OriginalNative is base_cls and
         native.directory_stream_upper_bound is alloc.directory_stream_upper_bound and
         native.alias_stock is alias and readonly.actual_pages is native and readonly.pages is base and
         readonly.alias_stock is alias and readonly.paged is paged, 'native_loaded_dependency_changed')
    need(all(getattr(m,'c',None) is consumer for m in (base,native,alloc,paged,readonly)) and
         all(getattr(sampler,n,None) is getattr(consumer,n) for n in ('require','encoded','digest','scope_identity')),
         'native_loaded_consumer_changed')
    need(consumer.v2 is v2 and v2.load_shanghai is zone.load_shanghai and
         type(v2.SHANGHAI) is ZoneInfo and v2.SHANGHAI.key=='Asia/Shanghai',
         'native_loaded_business_day_dependency_changed')
    return native
