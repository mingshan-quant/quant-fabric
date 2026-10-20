"""Finite source-owned parent effects; unsupported child mode refuses precisely."""
from copy import deepcopy
import hashlib
from qf_typed_engine_r1.source import need
from . import contract

SEAL = object()
FIELD = '_typed_parent_effects_r2'

class ParentEffects:
    """Before-effect accounting and crash retention for one actual source plan.

    This object controls new adapter writers only. It does not silently cover
    unmodified vendor/Worker writers that never call it.
    """
    def __init__(self, worker, io, task, plan):
        need(plan == contract.parent_plan(task, io.scope_hash, plan['runtime_profile']), 'parent_source_plan')
        self.worker, self.io, self.task, self.plan = worker, io, deepcopy(task), deepcopy(plan)
        self.seal = SEAL; self.files = 0; self.directories = 0; self.payload_bytes = 0
        self.records = 0; self.first_error = None; self.closed = False
        self.effects = []

    def occupy(self, kind, path, payload_bytes=0):
        """Retain accounting before invoking the original exclusive writer.

        If the write fails the occupied slot stays used; this is no refund or
        retry authority. The original CP/day reservation must cover the plan.
        """
        if self.first_error is not None: raise self.first_error
        try:
            need(not self.closed and self.seal is SEAL and self.worker._research_d_io is self.io and
                 self.io._task == self.task, 'parent_effect_original_claim')
            contract.within(str(path), self.io.scope['persistent_roots'])
            need(kind in ('file','directory','metadata') and type(payload_bytes) is int and payload_bytes >= 0,
                 'parent_effect_kind_or_amount')
            need(payload_bytes <= self.plan['max_metadata_record_bytes'] if kind == 'metadata'
                 else payload_bytes <= self.plan['payload_limit_bytes'], 'parent_payload_bound')
            need(self.payload_bytes + payload_bytes <= self.plan['payload_limit_bytes'], 'parent_aggregate_payload_bound')
            next_files = self.files + (kind == 'file')
            next_dirs = self.directories + (kind == 'directory')
            next_records = self.records + (kind == 'metadata')
            need(next_files <= self.plan['max_created_files'] and next_dirs <= self.plan['max_created_directories'] and
                 next_records <= self.plan['max_metadata_records'], 'parent_creation_or_record_bound')
            self.files, self.directories, self.records = next_files, next_dirs, next_records
            self.payload_bytes += payload_bytes
            self.effects.append({'kind':kind,'path_sha256':hashlib.sha256(str(path).encode()).hexdigest(),
                                 'payload_bytes':payload_bytes})
        except BaseException as exc:
            self.first_error = exc
            raise

    def close_failure(self, error):
        if self.first_error is None: self.first_error = error
        self.closed = True
        return {'schema':'typed_parent_effects_failure_r2','occupied_files':self.files,
                'occupied_directories':self.directories,'occupied_payload_bytes':self.payload_bytes,
                'refund':False,'automatic_retry':False,'execution_eligible':False}

def qualify(worker, io, task, plan):
    """No claimed coverage string is a substitute for integrated effects.

    Native-cost currently launches original FT9 CLI, whose strategy/vendor file
    effects are not redirected through the finite parent export consumer. Its
    new typed IO route is source-implemented, but that CLI is still unsupported.
    The exact blocker is engineering, not Owner authority or missing receipt.
    """
    need(plan == contract.parent_plan(task, io.scope_hash, plan['runtime_profile']), 'parent_contract_changed')
    if task['params'].get('freqtrade_version') == '2026.9':
        from qf_r19_native_cli_r1.dispatch import validate_request
        validate_request(worker,io,task)
        return True
    value = getattr(worker, FIELD, None)
    need(type(value) is ParentEffects and value.seal is SEAL and value.io is io and
         value.task == task and value.plan == plan and not value.closed and value.first_error is None,
         'actual_source_owned_parent_effects_required')
    return value
