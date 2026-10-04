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

def read_config_bound(loader,expected,expected_sha):
    expected=Path(expected).resolve();observed=[];originals=(builtins.open,io.open)
    def wrap(original):
        def opened(file,*args,**kwargs):
            if isinstance(file,(str,bytes,os.PathLike)):
                p=Path(os.fsdecode(file)).resolve()
                if p.suffix in ('.yaml','.yml'):
                    check(p==expected,'actual_config_path');observed.append(str(p))
            return original(file,*args,**kwargs)
        return opened
    check(hashlib.sha256(expected.read_bytes()).hexdigest()==expected_sha,'config_pin')
    with patch.object(builtins,'open',wrap(originals[0])),patch.object(io,'open',wrap(originals[1])):
        result=loader()
    check(observed and hashlib.sha256(expected.read_bytes()).hexdigest()==expected_sha,'config_not_observed_or_drift')
    return result
