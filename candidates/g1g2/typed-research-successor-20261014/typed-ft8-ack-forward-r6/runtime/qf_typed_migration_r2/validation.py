"""Exact forward basename/FT8 validation bodies over preserved actual IO.

Only the source-pinned pure validator and _validate_task body are instantiated.
No source module, constructor, first-adopt, guard or writer is executed here.
"""
import ast, hashlib, importlib, re, types
from pathlib import Path, PureWindowsPath
from qf_typed_engine_r1.source import read_source, nested, need

SOURCE_SHA='4626f1da89c31ddb860510a3901e4a0d9c2d809659f177d7d31065ba380c8ea2'
SOURCE_PATH=Path(__file__).absolute().parents[2]/'upstream/original_io_v3.py'

def functions():
    original=importlib.import_module('qf_research_d_io')
    raw=read_source(SOURCE_PATH,SOURCE_SHA)
    compiled=compile(raw,str(SOURCE_PATH),'exec',dont_inherit=True)
    namespace=dict(c=original.c,re=re,PureWindowsPath=PureWindowsPath,hashlib=hashlib,ast=ast,
                   TASK_TYPES=original.TASK_TYPES)
    validator=types.FunctionType(nested(compiled,'validate_derived_strategy_filename'),namespace,
                                  'validate_derived_strategy_filename')
    namespace['validate_derived_strategy_filename']=validator
    validate=types.FunctionType(nested(compiled,'ResearchDIO','_validate_task'),namespace,'_validate_task')
    return validator,validate

def filename(params):
    validator,_=functions();validator(params)
    read_source(SOURCE_PATH,SOURCE_SHA)

def ft8(io,task):
    _,validate=functions();validate(io,task)
    read_source(SOURCE_PATH,SOURCE_SHA)
