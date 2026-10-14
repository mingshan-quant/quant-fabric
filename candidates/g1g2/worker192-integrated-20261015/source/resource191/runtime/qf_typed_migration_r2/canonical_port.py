"""Actual986 original-v1 port; accepted v4 never masquerades as v1."""
import importlib
from qf_typed_engine_r1.source import checked_function, read_source, need
PATH='/api/task/D-canonical-inventory'
SOURCE_SHA='fc973fea38572d6c65416b4617178524dc5358962f4f9aebb28ab9faa67f8719'
def join(reply,worker,io,state,recovery,*,at):
    need(type(reply) is dict and reply.get('schema_version')=='canonical_D_task_inventory_readback_v1',
         'canonical_actual986_v1_required')
    module=importlib.import_module('qf_d_canonical_inventory')
    for name in ('need','join'):checked_function(module,SOURCE_SHA,name)
    need(module.API_SCHEMA=='canonical_D_task_inventory_readback_v1' and
         module.c is importlib.import_module('qf_d_storage.consumer') and
         module.resources is importlib.import_module('qf_d_resource_producer') and
         module.day is importlib.import_module('qf_d_day_charge'), 'canonical_original_dependency_changed')
    value=module.join(reply,worker,io,state,recovery,at=at)
    for name in ('need','join'):checked_function(module,SOURCE_SHA,name)
    read_source(module.__file__,SOURCE_SHA)
    return value
