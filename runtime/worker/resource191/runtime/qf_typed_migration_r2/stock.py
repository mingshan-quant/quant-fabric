"""Reuse only exact original read-only classes; do not load maintenance writers.

Original StockCapture and ParentNative CodeTypes are retained. Their namespace
contains actual current owner/day/native resources plus the fixed source reader.
The profile's first-adopt/positive-writer/maintenance selector is never executed
or imported as a research admission. No public alias is installed.
"""
import builtins
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import importlib
from pathlib import Path
import sys
import time
import types
from qf_typed_engine_r1.source import need, read_source, nested

SOURCE_SHA='786f3c62df4438879724287d00bb4559b171ccbb58dab4943301bad266200473'
SOURCE_PATH=Path(__file__).absolute().parents[2]/'upstream/original_stock_profile_v6.py'
READONLY_SHA='64033df225acfd4ec583584c8a07d4335d138b36a72685bbf1c8069db879702b'
NATIVE_SHA='4657549fdd4c611a7418469a8580ef5859911ce52e7c0d5f919ce7974e6696aa'
ALIAS_SHA='a1b80e997250f9f939d2c09f2edb36f355be039891b53fd1d77d5e2e52e7f03b'
PINS={'qf_d_project_readonly_diagnostic_v7':READONLY_SHA,
      'qf_d_project_native_pages_diagnostic_v7':NATIVE_SHA,
      'qf_d_readonly_alias_inventory_v1':ALIAS_SHA}

def pin(module):
    expected=PINS.get(module.__name__)
    need(expected is not None,'stock_fixed_module_only')
    from .native_source import qualify
    qualify()
    return hashlib.sha256(read_source(module.__file__,expected)).hexdigest()

def load():
    raw=read_source(SOURCE_PATH,SOURCE_SHA)
    code=compile(raw,str(SOURCE_PATH),'exec',dont_inherit=True)
    module=types.ModuleType(__package__+'._original_readonly_stock')
    module.__file__=str(SOURCE_PATH)
    namespace=vars(module)
    namespace.update(c=importlib.import_module('qf_d_storage.consumer'),
        resources=importlib.import_module('qf_d_resource_producer'),
        live=importlib.import_module('qf_research_d_live'),day=importlib.import_module('qf_d_day_charge'),
        deepcopy=deepcopy,datetime=datetime,timezone=timezone,time=time,sys=sys,
        need=need,pin=pin,SEAL=object(),PARENT_MEMORY_UPPER=1024**3,
        STOCK_READONLY_SHA=READONLY_SHA,STOCK_NATIVE_SHA=NATIVE_SHA,STOCK_ALIAS_SHA=ALIAS_SHA)
    for name in ('ParentNative','StockCapture'):
        namespace[name]=builtins.__build_class__(types.FunctionType(nested(code,name),namespace),name)
    # Consumer code/source checks happen over the same original whole-module
    # compilation, while the unneeded maintenance imports were never executed.
    for cls,names in (('ParentNative',('__init__','call')),('StockCapture',('__init__','check'))):
        for name in names:
            fn=vars(namespace[cls])[name]
            need(fn.__globals__ is namespace and fn.__code__==nested(code,cls,name),
                 'stock_original_readonly_body_changed')
    return module
