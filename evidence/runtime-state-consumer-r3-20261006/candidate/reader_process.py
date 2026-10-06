"""Pinned fixed stdlib reader launch; original parent supplies bounded runner.

No daemon, new unit, shell, credentials or request-selected code/argv. Original
OS readonly profile still must be bound onsite; absent DB/WAL readonly exposure
produces explicit canonical UNKNOWN rather than raising permissions.
"""
import hashlib
import os
from pathlib import Path

import runtime_visibility as v
import state_consumer as consumer
from readonly_sources import utc_now,parse_json

ROLES={'runtime_visibility.py','canonical_headers.py','readonly_sources.py','state_consumer.py'}

def source_binding(cfg):
    v.require(type(cfg) is dict and set(cfg)=={'schema','root','source_dir','python','python_sha256','modules'},'READER_BINDING_SHAPE')
    v.require(cfg['schema']=='quant-fabric/runtime-state-reader-binding/1','READER_BINDING_SCHEMA')
    root,source,python=map(Path,(cfg['root'],cfg['source_dir'],cfg['python']))
    v.require(all(p.is_absolute() and str(p)==os.path.normpath(str(p)) for p in (root,source,python)),'READER_ABSOLUTE_BINDINGS')
    v.require(root.resolve(strict=True)==root and source.resolve(strict=True)==source and source.is_relative_to(root), 'READER_SOURCE_ROOT_BINDING')
    v.require(type(cfg['modules']) is dict and set(cfg['modules'])==ROLES,'READER_ROLE_CLOSURE')
    v.require({p.name for p in source.iterdir()}==ROLES,'READER_SOURCE_DIRECTORY_NOT_CLOSED')
    for name in ROLES:
        p=source/name
        v.require(not p.is_symlink() and p.is_file() and v.pin(cfg['modules'][name]) and
                  hashlib.sha256(p.read_bytes()).hexdigest()==cfg['modules'][name],'READER_SOURCE_PIN')
    v.require(v.pin(cfg['python_sha256']) and hashlib.sha256(python.resolve(strict=True).read_bytes()).hexdigest()==cfg['python_sha256'],
              'READER_PYTHON_PIN')
    # Keep the actual configured venv ENTRY spelling; resolve is only hash binding.
    return root,source,python

def run(cfg,doc,*,bounded_runner,preobservations=None,clock=utc_now):
    consumer.validate_query(doc,clock());root,source,python=source_binding(cfg)
    pre={} if preobservations is None else preobservations
    v.require(type(pre) is dict and set(pre)<={'services','report_summary'},'READER_PREOBSERVATION_ROLES')
    incoming=v.encoded({'query':doc,'preobservations':pre});v.require(len(incoming)<=16384,'READER_INPUT_BOUND')
    # Isolated stdlib interpreter; no user/site imports, cached bytecode, inherited
    # PYTHONPATH or source_dir contents beyond the exact four fixed .py roles.
    bootstrap='import sys;sys.path.insert(0,'+repr(str(source))+');from state_consumer import main;raise SystemExit(main())'
    command=[str(python),'-B','-I','-S','-c',bootstrap,'--root',str(root)]
    code,raw=bounded_runner(command,{'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},15,65536,data=incoming)
    v.require(type(code) is int and code==0 and type(raw) is bytes and len(raw)<=65536,'READER_CHILD_TERMINAL')
    response=parse_json(raw);consumer.validate_response(doc,response,clock())
    source_binding(cfg)
    for name in ROLES:
        observed=response['reader_sources'][name]
        v.require(observed['sha256']==cfg['modules'][name] and observed['resolved_path_sha256']==v.digest(str(source/name)),
                  'ACTUALLY_LOADED_READER_SOURCE_CONFLICT')
    return response
