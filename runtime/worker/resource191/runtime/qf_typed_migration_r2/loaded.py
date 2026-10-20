"""Fixed private implementation bodies and bound instance methods.

The index is part of this source closure, not a task field or hash allowlist.
Main must qualify this checker itself through the normal package identity.
Only already imported modules are inspected; no application initializer runs.
"""
import ast,abc,builtins,contextlib,dis,functools,json,types
from pathlib import Path
from qf_typed_engine_r1.source import need,read_source,nested
from .native_source import constants,defaults

INDEX_SHA='7a8d20d5f3ea2ad18746296322ce69f33813db5ccf8c78e1f8a86f27433dd3ef'
INDEX_PATH=Path(__file__).absolute().parents[2]/'TYPED_IMPLEMENTATION_PINS.json'
_MUTABLE_MODULE_STATE={
    'qf_typed_migration_r2.ft8_private':frozenset(('_LOADED','_LOADING','_ACCOUNTED')),
    'qf_typed_migration_r2.ft8_continuation':frozenset(('_LOADED','_JOBS')),
}

# Bind the installed standard-library implementation once. Every use also
# compares its original CodeType with the physical stdlib source; a probe made
# through a replaced contextmanager would otherwise certify the replacement.
_CONTEXTMANAGER=contextlib.contextmanager
_UPDATE_WRAPPER=functools.update_wrapper
_WRAPS=functools.wraps
_GENERATOR_CONTEXT_MANAGER=contextlib._GeneratorContextManager
_GENERATOR_CONTEXT_MANAGER_BASE=contextlib._GeneratorContextManagerBase
_ABSTRACT_CONTEXT_MANAGER=contextlib.AbstractContextManager
_CONTEXT_DECORATOR=contextlib.ContextDecorator
_ABSTRACT_BASE=abc.ABC
_STDLIB_GLOBAL_BINDINGS={
    'wraps':_WRAPS,'update_wrapper':_UPDATE_WRAPPER,'partial':functools.partial,
    '_GeneratorContextManager':_GENERATOR_CONTEXT_MANAGER,
    'AbstractContextManager':_ABSTRACT_CONTEXT_MANAGER,
    '_collections_abc':contextlib._collections_abc,
    'getattr':builtins.getattr,'setattr':builtins.setattr,'type':builtins.type,
    'next':builtins.next,'isinstance':builtins.isinstance,
    'StopIteration':builtins.StopIteration,'RuntimeError':builtins.RuntimeError,
    'BaseException':builtins.BaseException,'AttributeError':builtins.AttributeError,
    'NotImplemented':builtins.NotImplemented,
}


def contextmanager_source():
    path=Path(contextlib.__file__).absolute()
    raw=path.read_bytes()
    need(len(raw)<=128*1024,'stdlib_context_source_bound')
    code=compile(raw,str(path),'exec',dont_inherit=True)
    fn=contextlib.contextmanager
    need(fn is _CONTEXTMANAGER and type(fn) is types.FunctionType and
         fn.__globals__ is vars(contextlib) and fn.__code__==nested(code,'contextmanager') and
         not fn.__closure__ and fn.__defaults__ is None and fn.__kwdefaults__ is None and
         not hasattr(fn,'__wrapped__'),'stdlib_contextmanager_changed')
    need(contextlib.wraps is _WRAPS and functools.wraps is _WRAPS and
         contextlib._GeneratorContextManager is _GENERATOR_CONTEXT_MANAGER,
         'stdlib_contextmanager_dependency_changed')
    wraps_raw=Path(functools.__file__).read_bytes()
    wraps_code=compile(wraps_raw,functools.__file__,'exec',dont_inherit=True)
    need(type(_WRAPS) is types.FunctionType and _WRAPS.__globals__ is vars(functools) and
         _WRAPS.__code__==nested(wraps_code,'wraps') and not _WRAPS.__closure__ and
         functools.update_wrapper is _UPDATE_WRAPPER and type(_UPDATE_WRAPPER) is types.FunctionType and
         _UPDATE_WRAPPER.__globals__ is vars(functools) and
         _UPDATE_WRAPPER.__code__==nested(wraps_code,'update_wrapper') and not _UPDATE_WRAPPER.__closure__,
         'stdlib_wraps_body_changed')
    # Defaults are part of the wrapper implementation, including copied metadata.
    assigned=('__module__','__name__','__qualname__','__doc__','__annotations__')
    if '__type_params__' in functools.WRAPPER_ASSIGNMENTS:assigned+=('__type_params__',)
    need(functools.WRAPPER_ASSIGNMENTS==assigned and functools.WRAPPER_UPDATES==('__dict__',) and
         _WRAPS.__defaults__==(assigned,('__dict__',)) and _WRAPS.__kwdefaults__ is None and
         _UPDATE_WRAPPER.__defaults__==(assigned,('__dict__',)) and _UPDATE_WRAPPER.__kwdefaults__ is None,
         'stdlib_wraps_defaults_changed')
    stdlib_globals(fn)
    stdlib_globals(_WRAPS);stdlib_globals(_UPDATE_WRAPPER)
    contextmanager_classes(code,ast.parse(raw))
    return nested(code,'contextmanager','helper')

def stdlib_globals(fn):
    need(fn.__builtins__ is vars(builtins),'stdlib_dispatch_builtins_changed')
    for instruction in dis.get_instructions(fn.__code__):
        if instruction.opname!='LOAD_GLOBAL':continue
        name=instruction.argval
        need(name in _STDLIB_GLOBAL_BINDINGS,'stdlib_dispatch_global_not_qualified')
        expected=_STDLIB_GLOBAL_BINDINGS[name]
        actual=fn.__globals__.get(name,fn.__builtins__.get(name))
        need(actual is expected,'stdlib_dispatch_global_binding_changed')
    # The wrapped helper lives in the contextmanager's compiled constants.
    # Qualify its sole actual global lookup without executing its generator.
    if fn is _CONTEXTMANAGER:
        need(vars(contextlib).get('_GeneratorContextManager') is _GENERATOR_CONTEXT_MANAGER,
             'stdlib_dispatch_global_binding_changed')


def contextmanager_classes(code,tree):
    expected={
        '_GeneratorContextManager':(_GENERATOR_CONTEXT_MANAGER,(_GENERATOR_CONTEXT_MANAGER_BASE,
            _ABSTRACT_CONTEXT_MANAGER,_CONTEXT_DECORATOR)),
        '_GeneratorContextManagerBase':(_GENERATOR_CONTEXT_MANAGER_BASE,(object,)),
        'AbstractContextManager':(_ABSTRACT_CONTEXT_MANAGER,(_ABSTRACT_BASE,)),
        'ContextDecorator':(_CONTEXT_DECORATOR,(object,)),
    }
    for name,(klass,bases) in expected.items():
        node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name)
        need(vars(contextlib).get(name) is klass and type(klass) in (type,abc.ABCMeta) and
             klass.__bases__==bases,'stdlib_context_class_pointer_or_bases_changed')
        methods={n.name:n for n in node.body if isinstance(n,ast.FunctionDef)}
        members=set(methods)|{'__module__','__doc__'}
        if bases==(object,) or name=='AbstractContextManager':
            slots=[n for n in node.body if isinstance(n,ast.Assign) and any(
                isinstance(t,ast.Name) and t.id=='__slots__' for t in n.targets)]
            need(len(slots)<=1,'stdlib_context_slots_declaration_changed')
            if not slots:members|={'__dict__','__weakref__'}
            else:
                declared_slots=ast.literal_eval(slots[0].value)
                need(type(declared_slots) is tuple and declared_slots==() and
                     type(vars(klass).get('__slots__')) is tuple and klass.__slots__==declared_slots,
                     'stdlib_context_slots_changed')
                members.add('__slots__')
        if name in {'AbstractContextManager','_GeneratorContextManager'}:
            members|={'__abstractmethods__','_abc_impl'}
            need(klass.__abstractmethods__==(frozenset({'__exit__'}) if name=='AbstractContextManager'
                 else frozenset()),'stdlib_context_abstract_dispatch_changed')
        if name=='AbstractContextManager':
            members.add('__class_getitem__')
            generic=vars(klass).get('__class_getitem__')
            need(type(generic) is classmethod and generic.__func__ is types.GenericAlias,
                 'stdlib_context_generic_dependency_changed')
        # Python 3.13+ compiler metadata is inert, source-correlated and typed.
        if '__firstlineno__' in vars(klass):
            members.add('__firstlineno__');need(klass.__firstlineno__==node.lineno,
                'stdlib_context_compiler_metadata_changed')
        if '__static_attributes__' in vars(klass):
            members.add('__static_attributes__');need(type(klass.__static_attributes__) is tuple and
                all(type(x) is str for x in klass.__static_attributes__),
                'stdlib_context_compiler_metadata_changed')
        need(set(vars(klass))==members,'stdlib_context_class_members_changed')
        for key,declaration in methods.items():
            fn=vars(klass)[key]
            if key=='__subclasshook__':
                need(type(fn) is classmethod,'stdlib_context_classmethod_changed');fn=fn.__func__
            need(type(fn) is types.FunctionType and fn.__globals__ is vars(contextlib) and
                 fn.__code__==nested(code,name,key) and not hasattr(fn,'__wrapped__') and
                 (not fn.__closure__ or fn.__code__.co_freevars==('__class__',) and
                  fn.__closure__[0].cell_contents is klass),'stdlib_context_class_body_changed')
            defaults(fn,declaration,contextlib,code)
            stdlib_globals(fn)


def function(value,code,node,module,compiled,*,klass=None,other_decorators=()):
    decorators=node.decorator_list
    contexts=[]
    for declaration in decorators:
        if isinstance(declaration,ast.Name) and declaration.id=='contextmanager':
            need(vars(module).get('contextmanager') is _CONTEXTMANAGER,
                 'typed_declared_contextmanager_binding_changed')
            contexts.append(declaration)
        elif isinstance(declaration,ast.Attribute) and isinstance(declaration.value,ast.Name) and \
             declaration.value.id=='contextlib' and declaration.attr=='contextmanager':
            need(vars(module).get('contextlib') is contextlib and contextlib.contextmanager is _CONTEXTMANAGER,
                 'typed_declared_contextmanager_binding_changed')
            contexts.append(declaration)
        else:
            need(isinstance(declaration,ast.Name) and declaration.id in other_decorators,
                 'typed_private_decorator_not_supported')
    need(len(contexts)<=1,'typed_private_context_declaration_changed')
    if contexts:
        helper=contextmanager_source()
        need(type(value) is types.FunctionType and hasattr(value,'__wrapped__'),
             'typed_private_declared_context_wrapper_missing')
        wrapped=value.__wrapped__
        need(type(wrapped) is types.FunctionType and not hasattr(wrapped,'__wrapped__') and
             value.__globals__ is vars(contextlib) and value.__code__==helper and
             value.__defaults__ is None and value.__kwdefaults__ is None and
             value.__closure__ and len(value.__closure__)==1 and
             value.__closure__[0].cell_contents is wrapped and
             vars(value)=={'__wrapped__':wrapped} and all(getattr(value,key)==getattr(wrapped,key)
                 for key in ('__module__','__name__','__qualname__','__doc__','__annotations__')),
             'typed_private_context_wrapper_changed')
        value=wrapped
    else:
        need(not hasattr(value,'__wrapped__'),'typed_private_undeclared_wrapper')
    need(type(value) is types.FunctionType and value.__globals__ is vars(module) and
         value.__code__==code and (not value.__closure__ or klass is not None and
         value.__code__.co_freevars==('__class__',) and value.__closure__[0].cell_contents is klass),
         'typed_private_loaded_body_changed')
    defaults(value,node,module,compiled)
    return value

def module(actual):
    index=json.loads(read_source(INDEX_PATH,INDEX_SHA));row=index['members'].get(actual.__name__)
    need(type(row) is dict,'typed_private_source_not_in_fixed_index')
    path=INDEX_PATH.parent/row['path']
    need(actual.__file__==str(path),'typed_private_source_path_changed')
    raw=read_source(path,row['sha256']);compiled=compile(raw,str(path),'exec',dont_inherit=True)
    tree=ast.parse(raw)
    mutable=_MUTABLE_MODULE_STATE.get(actual.__name__,frozenset())
    fixed=ast.Module(body=[n for n in tree.body if not (isinstance(n,ast.Assign) and
        len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id in mutable)],type_ignores=[])
    constants(actual,fixed)
    for node in tree.body:
        if isinstance(node,ast.FunctionDef):
            function(vars(actual).get(node.name),nested(compiled,node.name),node,actual,compiled)
        elif isinstance(node,ast.ClassDef):
            klass=vars(actual).get(node.name);need(type(klass) is type,'typed_private_class_changed')
            methods={n.name:n for n in node.body if isinstance(n,ast.FunctionDef)}
            members=set(methods)|{'__module__','__doc__'}
            if klass.__bases__==(object,):members|={'__dict__','__weakref__'}
            need(set(vars(klass))==members,'typed_private_class_members_changed')
            for name,declared in methods.items():
                function(vars(klass)[name],nested(compiled,node.name,name),declared,actual,compiled,klass=klass)
    return actual

def instance(value,actual,name):
    module(actual);klass=vars(actual)[name]
    need(type(value) is klass,'typed_private_instance_type_changed')
    # For every declared callable the dispatch must be the real bound method.
    # Same type/base/source is insufficient when an instance shadows a method.
    for key,fn in vars(klass).items():
        if type(fn) is types.FunctionType:
            bound=getattr(value,key,None)
            need(type(bound) is types.MethodType and bound.__self__ is value and bound.__func__ is fn,
                 'typed_private_instance_method_shadowed')
    return value
