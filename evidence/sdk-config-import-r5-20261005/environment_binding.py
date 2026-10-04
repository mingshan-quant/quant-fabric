"""Exact static qualification bindings plus actual child environment backstop.
A hash-bound observation is compatibility metadata, never financial authority.
"""
import builtins
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import inspect
import weakref
from unittest.mock import patch

PROBE_SHA='bcfdfd3be0ad216efe6199a9357a07e853c9b19e998ddba17b1fe2b84b1b2bb4'
DEPENDENCIES={'httpx':'httpx','openai':'openai','dotenv':'python-dotenv','yaml':'PyYAML'}

def check(ok,why):
    if not ok:raise ValueError('sdk_environment:'+why)

def invocation(root,cfg):
    p=Path(cfg['python']);check(not p.is_absolute() and '..' not in p.parts and '.' not in p.parts,'invocation_relative')
    entry=root/p;check(entry.resolve().is_relative_to(root),'binary_location')
    return str(entry)  # Intentionally preserve venv invocation symlink semantics.

def validate(root,cfg,pinned):
    expected=invocation(root,cfg);env=cfg['python_environment']
    venv=(root/env['venv_root']).resolve();check(venv.is_relative_to(root),'venv_location')
    check((root/cfg['python']).parent.parent.resolve()==venv,'venv_entry_location')
    check((root/env['pyvenv_config']['path']).resolve()==venv/'pyvenv.cfg','pyvenv_config_binding');pinned(env['pyvenv_config'])
    report_bytes=pinned(env['qualification']).read_bytes();check(len(report_bytes)<=262144,'qualification_bound')
    report=json.loads(report_bytes)
    check(report['schema']=='quant-fabric/python-environment-observation/1' and report['probe_source_sha256']==PROBE_SHA,'probe_identity')
    check(report['invocation']==expected and Path(report['resolved_binary'])==(root/cfg['python']).resolve() and report['binary_sha256']==cfg['python_source']['sha256'],'qualified_invocation_binary')
    check(Path(report['prefix']).resolve()==venv and Path(report['base_prefix']).resolve()!=venv,'qualified_venv_prefix')
    check(set(env['dependencies'])==set(DEPENDENCIES) and set(report['dependencies'])==set(DEPENDENCIES),'dependency_set')
    for name,ref in env['dependencies'].items():
        p=pinned(ref);row=report['dependencies'][name]
        check(p.is_relative_to(venv) and row['found'] is True and Path(row['origin'])==p and row['sha256']==ref['sha256'] and type(row['version']) is str and row['version']==env['versions'][name],'qualified_dependency')
    check(env['versions']['httpx']=='0.28.1','httpx_version')
    return expected

def actual_child(root,cfg,pinned):
    expected=validate(root,cfg,pinned);env=cfg['python_environment'];venv=(root/env['venv_root']).resolve()
    check(Path(sys.executable).absolute()==Path(expected) and Path(sys.prefix).resolve()==venv and Path(sys.base_prefix).resolve()!=venv,'actual_venv_prefix')
    for name,distribution in DEPENDENCIES.items():
        spec=importlib.util.find_spec(name);ref=env['dependencies'][name];p=pinned(ref)
        check(spec is not None and spec.origin is not None and Path(spec.origin).resolve()==p,'actual_dependency_origin')
        check(importlib.metadata.version(distribution)==env['versions'][name],'actual_dependency_version')

def loaded_dependencies(root,cfg,pinned):
    # Actual loaded module origins AFTER final SDK sys.path and imports.
    env=cfg['python_environment']
    for name,distribution in DEPENDENCIES.items():
        module=sys.modules.get(name);ref=env['dependencies'][name];expected=pinned(ref)
        check(module is not None and getattr(module,'__file__',None) is not None and Path(module.__file__).resolve()==expected,'loaded_dependency_origin')
        check(importlib.metadata.version(distribution)==env['versions'][name],'loaded_dependency_version')

# Provenance is process-local and keyed by the actual source-bound module.
# Callers cannot pass a flag, cache digest or receipt to seed it.
_CONFIG_WITNESSES=weakref.WeakKeyDictionary()

def _digest(value):
    data=json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
    check(len(data)<=262144,'config_result_bound');return hashlib.sha256(data).hexdigest()

class _ObservedRead:
    def __init__(self,stream,witness):self.stream=stream;self.witness=witness
    def _record(self,value):
        data=value.encode('utf-8') if isinstance(value,str) else value
        if isinstance(data,bytes):
            self.witness['bytes']+=len(data);check(self.witness['bytes']<=262144,'config_read_bound');self.witness['digest'].update(data)
        return value
    def read(self,*a,**kw):return self._record(self.stream.read(*a,**kw))
    def readline(self,*a,**kw):return self._record(self.stream.readline(*a,**kw))
    def readlines(self,*a,**kw):return [self._record(x) for x in self.stream.readlines(*a,**kw)]
    def __iter__(self):return self
    def __next__(self):return self._record(next(self.stream))
    def __enter__(self):self.stream.__enter__();return self
    def __exit__(self,*a):return self.stream.__exit__(*a)
    def __getattr__(self,name):return getattr(self.stream,name)

def import_and_read_config(initialize,expected,expected_sha,source_path,source_sha,module_name='hermes_cli.config'):
    """Observe actual import AND getter. Known same-source hot cache is valid;
    an already loaded unwitnessed cache is refused before initializer execution.
    initialize returns (actual_module, its actual_getter, caller_payload).
    """
    expected=Path(expected).resolve();source_path=Path(source_path).resolve()
    data=expected.read_bytes();check(len(data)<=262144 and hashlib.sha256(data).hexdigest()==expected_sha,'config_pin')
    check(hashlib.sha256(source_path.read_bytes()).hexdigest()==source_sha,'getter_source_pin')
    prior=sys.modules.get(module_name);known=_CONFIG_WITNESSES.get(prior) if prior is not None else None
    identity=(str(expected),expected_sha,str(source_path),source_sha)
    check(prior is None or known is not None and known['identity']==identity,'unwitnessed_hot_config')
    reads=[];originals=(builtins.open,io.open);phase={'getter':False}
    def source_on_stack():
        frame=inspect.currentframe()
        try:
            while frame is not None:
                if Path(frame.f_code.co_filename).resolve()==source_path:return True
                frame=frame.f_back
            return False
        finally:del frame
    def wrap(original):
        def opened(file,*args,**kwargs):
            path=Path(os.fsdecode(file)).resolve() if isinstance(file,(str,bytes,os.PathLike)) else None
            if path is not None and path.suffix in ('.yaml','.yml') and source_on_stack():
                if path!=expected:
                    check(not phase['getter'],'actual_config_path')
                    return original(file,*args,**kwargs) # Import plugin YAML never seeds config provenance.
                mode=args[0] if args else kwargs.get('mode','r')
                check(type(mode) is str and not any(x in mode for x in ('w','a','x','+')),'config_read_only')
                stream=original(file,*args,**kwargs);w={'bytes':0,'digest':hashlib.sha256()};reads.append(w);return _ObservedRead(stream,w)
            return original(file,*args,**kwargs)
        return opened
    with patch.object(builtins,'open',wrap(originals[0])),patch.object(io,'open',wrap(originals[1])):
        module,getter,payload=initialize()
        check(sys.modules.get(module_name) is module and (prior is None or module is prior),'config_module_identity')
        check(Path(module.__file__).resolve()==source_path and getter is module.load_config_readonly,'getter_module_binding')
        function=inspect.unwrap(getter);check(getattr(function,'__code__',None) is not None and Path(function.__code__.co_filename).resolve()==source_path,'getter_code_binding')
        phase['getter']=True
        result=getter()
    check(hashlib.sha256(expected.read_bytes()).hexdigest()==expected_sha and hashlib.sha256(source_path.read_bytes()).hexdigest()==source_sha,'config_or_getter_drift')
    full_read=any(w['bytes']==len(data) and w['digest'].hexdigest()==expected_sha for w in reads)
    digest=_digest(result)
    if known is None:check(full_read,'config_not_observed')
    else:check(digest==known['result_digest'],'cache_result_changed')
    _CONFIG_WITNESSES[module]={'identity':identity,'result_digest':digest}
    return result,payload
