"""Actual current maintenance IO/live source checks; no forward constructor."""
import types
import ast
import contextlib
import qf_research_d_live as live
import qf_research_d_io as original_io
import qf_research_d_owner as owner
from qf_typed_engine_r1.source import need, read_source, nested, checked_method
LIVE_SHA='e82472aae0dcab528a52b1f6934091f45c5ed9f22a6aacd25cc4a91259a264ca'
IO_SHA='2bc3798c0b12d4fb7dbddb646efcd8acf6d7302333c98ec2ccb753f14e06c49e'
OWNER_SHA='0ca4b873be03ec624c1ed4c4e22e48da0746c81928f2c116a9f0733086e404d9'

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
