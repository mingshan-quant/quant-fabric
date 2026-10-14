"""Private exact held-terminal metadata owner, preserves public e824 guard.

STARTED and old TERMINAL still delegate to the complete original guard. Only
this source's immutable ACK/custody-bound held-terminal status gets a forward
metadata-only boundary using the same real original Worker instance owner.
This is neither a live lease nor new execution nor a fallback for unknown rows.
"""
from contextlib import contextmanager
import sys,types
from qf_typed_engine_r1.source import need
from . import current,loaded,pending_checkpoint


def source(io):
    loaded.module(sys.modules[__name__]);loaded.module(pending_checkpoint)
    current.sources()
    owner=io.owner
    need(type(owner) is current.live.OnDemandStorageOwner and owner.io is io and
         io.worker._research_d_io is io and owner.worker is io.worker and
         owner.scope_hash==io.scope_hash,
         'typed_metadata_custody_original_IO_owner_instance_required')
    bound=owner._instance_owned
    need(type(bound) is types.MethodType and bound.__self__ is owner and
         bound.__func__ is current.owner.LocalStorageOwner._instance_owned,
         'typed_metadata_custody_original_instance_owner_changed')
    guard=owner.metadata_guard
    need(type(guard) is types.MethodType and guard.__self__ is owner and
         guard.__func__ is current.live.OnDemandStorageOwner.metadata_guard,
         'typed_metadata_custody_original_metadata_guard_changed')
    return owner

@contextmanager
def guard(io,task_id):
    owner=source(io)
    state,_=io.checkpoint.load();record=state['reservations'][task_id]
    if record['status']!=pending_checkpoint.STATUS:
        # Same original refusal for unknown/RESERVED/abandoned/arbitrary states.
        with owner.metadata_guard(task_id) as boundary:yield boundary
        return
    identity=(io.worker.node_id,io.worker._runtime_instance_id,io.worker._runtime_source_hash,
              io.scope_hash,record['claim_id'],record['generation'])
    owner._instance_owned()
    handle=io.worker._instance_lock_handle
    pending_checkpoint.terminal_identity(io,task_id,record)
    # Same immutable plan/request, not an unchecked new status allowlist.
    pending_checkpoint.plan(io,task_id,record)
    need(getattr(io,'_typed_first_failure',None) is None and io._task is None and io.active is None,
         'typed_metadata_custody_failed_or_active_task_refused')
    yield dict(schema='typed_ACK_held_terminal_metadata_owner_r7',scope_sha256=io.scope_hash,
        task_id=task_id,claim_id=record['claim_id'],generation=record['generation'],
        consumer_node_id=io.worker.node_id,consumer_generation=io.worker._runtime_instance_id,
        source='original_instance_owned_and_exact_typed_ACK_terminal_custody',
        metadata_only=True,new_execution_permission=False,live_lease_issued=False,
        original_numeric_reservation_retained=True)
    source(io);owner._instance_owned()
    after,_=io.checkpoint.load()
    need(after['reservations'][task_id]==record and io.worker._instance_lock_handle is handle and
         io._task is None and io.active is None and getattr(io,'_typed_first_failure',None) is None and
         identity==(io.worker.node_id,io.worker._runtime_instance_id,io.worker._runtime_source_hash,
            io.scope_hash,record['claim_id'],record['generation']),
         'typed_metadata_custody_record_or_worker_changed')
