"""Exact R8-r3 stdlib contextmanager dispatch qualification, reused privately."""
import ast,abc,builtins,contextlib,dis,functools,types
from pathlib import Path

def need(value,code):
 if not value:raise ValueError('finite_successor_stdlib:'+code)

def nested(code,*names):
 for name in names:
  found=[v for v in code.co_consts if isinstance(v,types.CodeType) and v.co_name==name]
  need(len(found)==1,'source_member_'+name);code=found[0]
 return code

def defaults(fn,declaration,module,code):
 expected=tuple(ast.literal_eval(v) for v in declaration.args.defaults)
 kw={a.arg:ast.literal_eval(v) for a,v in zip(declaration.args.kwonlyargs,declaration.args.kw_defaults) if v is not None}
 need((fn.__defaults__ or ())==expected and (fn.__kwdefaults__ or {})==kw,'stdlib_defaults_changed')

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
        if bases==(object,) or name=='AbstractContextManager':members|={'__dict__','__weakref__'}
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


