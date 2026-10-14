"""Actual current maintenance IO/live source checks; no forward constructor."""
import types
import contextlib
import qf_research_d_live as live
import qf_research_d_io as original_io
import qf_research_d_owner as owner
from qf_typed_engine_r1.source import need, read_source, nested, checked_method
LIVE_SHA='e82472aae0dcab528a52b1f6934091f45c5ed9f22a6aacd25cc4a91259a264ca'
IO_SHA='2bc3798c0b12d4fb7dbddb646efcd8acf6d7302333c98ec2ccb753f14e06c49e'
OWNER_SHA='0ca4b873be03ec624c1ed4c4e22e48da0746c81928f2c116a9f0733086e404d9'

def sources():
    base_raw=read_source(original_io.__file__, IO_SHA)
    base_code=nested(compile(base_raw,original_io.__file__,'exec',dont_inherit=True),'ResearchDIO')
    for declared in (c for c in base_code.co_consts if isinstance(c,types.CodeType)):
        actual=vars(original_io.ResearchDIO)[declared.co_name]
        wrapped=getattr(actual,'__wrapped__',None)
        if wrapped is not None:
            probe=contextlib.contextmanager(lambda:None)
            need(actual.__globals__ is vars(contextlib) and actual.__code__==probe.__code__ and
                 actual.__closure__ and len(actual.__closure__)==1 and
                 actual.__closure__[0].cell_contents is wrapped, 'actual_base_context_wrapper_changed')
            actual=wrapped
        need(type(actual) is types.FunctionType and actual.__globals__ is vars(original_io) and
             actual.__code__==declared and not actual.__closure__, 'actual_base_IO_method_changed')
    raw = read_source(live.__file__, LIVE_SHA)
    compiled = compile(raw, live.__file__, 'exec', dont_inherit=True)
    need(live.LiveResearchDIO.__bases__ == (original_io.ResearchDIO,), 'actual_live_IO_base')
    need(live.OnDemandStorageOwner.__bases__ == (live.LocalStorageOwner,), 'actual_live_owner_base')
    for name in ('LiveResearchDIO','OnDemandStorageOwner'):
        klass = getattr(live, name)
        code = nested(compiled, name)
        for declared in (c for c in code.co_consts if isinstance(c, types.CodeType)):
            fn = vars(klass)[declared.co_name]
            if hasattr(fn, '__wrapped__'):
                probe=contextlib.contextmanager(lambda:None)
                need(fn.__globals__ is vars(contextlib) and fn.__code__==probe.__code__ and
                     fn.__closure__ and len(fn.__closure__)==1 and
                     fn.__closure__[0].cell_contents is fn.__wrapped__, 'actual_live_context_wrapper_changed')
                fn = fn.__wrapped__
            need(type(fn) is types.FunctionType and fn.__globals__ is vars(live) and fn.__code__ == declared,
                 'actual_live_method_' + declared.co_name)
            need(not fn.__closure__ or fn.__code__.co_freevars == ('__class__',) and
                 fn.__closure__[0].cell_contents is klass, 'actual_live_method_closure')
    read_source(owner.__file__,OWNER_SHA)
    need(live.LocalStorageOwner is owner.LocalStorageOwner, 'actual_live_owner_module_changed')
    checked_method(owner,OWNER_SHA,'LocalStorageOwner','_instance_owned')
    guarded=owner.LocalStorageOwner.observation_guard
    probe=contextlib.contextmanager(lambda:None)
    need(type(guarded) is types.FunctionType and guarded.__globals__ is vars(contextlib) and
         guarded.__code__==probe.__code__ and guarded.__closure__ and len(guarded.__closure__)==1 and
         guarded.__closure__[0].cell_contents is guarded.__wrapped__, 'actual_idle_context_wrapper_changed')
    checked_method(owner,OWNER_SHA,'LocalStorageOwner','observation_guard',decorated=True)
    return live
