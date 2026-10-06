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

PREFIX='10_scripts/github_delivery_state_r5'
FILTER_SHA='2d54aeca439d5e534b9de08adead5270e7c26cc7f6ed12fb54737def82c14734'

def launch_binding(cfg,launch):
    root,source,python=source_binding(cfg)
    v.require(source==root/PREFIX/'reader','FIXED_PHYSICAL_READER_MAPPING')
    v.require(type(launch) is dict and set(launch)=={'schema','child_entry_sha256','os_guard_sha256','filter_sha256'} and
              launch['schema']=='quant-fabric/protected-state-launch/1' and launch['filter_sha256']==FILTER_SHA,'PROTECTED_LAUNCH_CONTRACT')
    bodies={}
    for name,key in (('child_entry.py','child_entry_sha256'),('os_guard.py','os_guard_sha256')):
        path=root/PREFIX/name
        v.require(path.resolve(strict=True)==path and path.is_file() and path.stat().st_size<=65536,'FIXED_LAUNCH_SOURCE_PATH')
        raw=path.read_bytes();v.require(v.pin(launch[key]) and len(raw)<=65536 and hashlib.sha256(raw).hexdigest()==launch[key],'FIXED_LAUNCH_SOURCE_PIN')
        bodies[name]=raw
    return root,source,python,bodies

def run(cfg,doc,*,bounded_runner,preobservations=None,clock=utc_now,launch=None,budget=None,parent_guard=None):
    v.require(budget is not None and parent_guard is not None,'BOUND_PARENT_AND_ORIGINAL_BUDGET_REQUIRED')
    parent_guard.assert_intact();consumer.validate_query(doc,clock())
    root,source,python,bodies=launch_binding(cfg,launch)
    pre={} if preobservations is None else preobservations
    v.require(type(pre) is dict and set(pre)<={'services','report_summary'},'READER_PREOBSERVATION_ROLES')
    incoming=v.encoded({'binding':cfg,'query':doc,'preobservations':pre,'os_guard_sha256':launch['os_guard_sha256']})
    v.require(len(incoming)<=32768,'READER_INPUT_BOUND')
    entry=root/PREFIX/'child_entry.py'
    # No preexec_fn: received filter prohibits execve. Fresh -I/-S interpreter;
    # byte-bound launcher executes first, source-bound roles load, then filter.
    bootstrap=("import hashlib,sys;from pathlib import Path;p=Path("+repr(str(entry))+");"
        "assert p.resolve(strict=True)==p;raw=p.read_bytes();assert len(raw)<=65536;"
        "assert hashlib.sha256(raw).hexdigest()=="+repr(launch['child_entry_sha256'])+";"
        "g={'__name__':'__main__','__file__':str(p)};exec(compile(raw,str(p),'exec'),g)")
    code,raw=budget.run(bounded_runner,[str(python),'-B','-I','-S','-c',bootstrap],
        {'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},15,65536,data=incoming)
    v.require(type(code) is int and code==0 and type(raw) is bytes and len(raw)<=65536,'READER_CHILD_TERMINAL')
    result=parse_json(raw)
    v.require(type(result) is dict and set(result)=={'schema','response','protection','source_binding_after','production_source_writes'} and
        result['schema']=='quant-fabric/protected-state-reader-result/1' and result['source_binding_after'] is True and
        type(result['production_source_writes']) is int and result['production_source_writes']==0,'PROTECTED_CHILD_RESULT')
    protection=result['protection']
    v.require(type(protection) is dict and protection.get('schema')=='quant-fabric/readonly-child-protection/1' and
        protection.get('filter_sha256')==FILTER_SHA and protection.get('instruction_count')==147 and
        protection.get('status')=={'NoNewPrivs':1,'Seccomp':2} and protection.get('scope')=='FIXED_SOURCE_PARTIAL_READONLY_CHILD' and
        protection.get('wal_present_qualified') is False and protection.get('host_security_configuration_changed') is False and
        protection.get('child_only_irreversible_until_exit') is True,'ACTUAL_CHILD_PROTECTION_REQUIRED')
    response=result['response'];consumer.validate_response(doc,response,clock())
    launch_binding(cfg,launch);parent_guard.assert_intact();budget.before_publication()
    for name in ROLES:
        observed=response['reader_sources'][name]
        v.require(observed['sha256']==cfg['modules'][name] and observed['resolved_path_sha256']==v.digest(str(source/name)),
                  'ACTUALLY_LOADED_READER_SOURCE_CONFLICT')
    return response
