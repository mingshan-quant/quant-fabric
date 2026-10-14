"""Source-owned pre-storage readback, deliberately not an engine launch guard.

The unchanged public preengine still requires STARTED D admission at launch.
This earlier typed phase consumes the same existing authenticated API grant /
claim / signed task identity, solely for finite parent CP/day effects. No grant,
lease, resource fields or budget are invented, changed or issued here.
"""
from copy import deepcopy
from datetime import datetime,timezone
import importlib
import time
import sys
import types
from qf_typed_engine_r1 import binding
from qf_typed_engine_r1.source import need,checked_function
from . import current,contract

SEAL=object()
MAX_WINDOW_SECONDS=2400

class StorageAuthorization:
    def __init__(self,worker,io,task,reply,context,budget):
        self.worker,self.io=worker,io
        self.task=deepcopy(task);self.reply=deepcopy(reply);self.context=deepcopy(context)
        self.budget=deepcopy(budget);self.lease_reply=deepcopy(reply);self.renewal=None;self.first_failure=None
        self.custody_expiry=task['lease_expires_at']
        self.seal=SEAL;self.identity=(worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash)
        self.started=datetime.now(timezone.utc);self.tick=time.monotonic();self.last=self.tick
        self.closed=False
    def check(self):
        from . import loaded
        loaded.instance(self,sys.modules[__name__],'StorageAuthorization')
        need(self.seal is SEAL and not self.closed and self.worker._research_d_io is self.io and
             self.io._task==self.task and
             (self.worker.node_id,self.worker._runtime_instance_id,self.worker._runtime_source_hash)==self.identity,
             'finite_storage_authorization_binding_changed')
        need(self.first_failure is None,'finite_storage_first_failure_no_retry')
        actual=read_task(self.worker)
        need(self.worker._claim_context_for_task(self.task['task_id'])==self.context and
             self.worker.config.get('current_task')==self.task['task_id'], 'finite_storage_actual_custody_changed')
        original=deepcopy(actual['task']);original['lease_expires_at']=self.task['lease_expires_at']
        need(original==self.task,'finite_storage_original_body_changed')
        if actual['task']['lease_expires_at']!=self.custody_expiry:
            try:self.advance_received_lease(actual)
            except Exception as error:
                self.first_failure=error
                raise
        need(current.original_io.c.instant(actual['task']['lease_expires_at'])>=
             current.original_io.c.instant(self.lease_reply['lease_expires_at']),
             'finite_storage_actual_lease_decreased')
        now=datetime.now(timezone.utc);tick=time.monotonic()
        end=current.original_io.c.instant(self.lease_reply['lease_expires_at'])
        need(self.started<=now<end and self.last<=tick and 0<=tick-self.tick<=MAX_WINDOW_SECONDS,
             'finite_storage_authorization_clock_or_lease_changed')
        self.last=tick
        return True
    def advance_received_lease(self,actual):
        """Consume an original authenticated renewal, then re-read API authority.

        No local receipt alone extends this source-owned effects window. The
        endpoint must confirm the same existing grant, caps, and actual claim.
        Every failed transport or predicate is retained; no automatic retry.
        """
        current.sources()
        owned=self.io.owner
        method=getattr(owned,'note_original_lease_renewal',None)
        need(type(owned) is current.live.OnDemandStorageOwner and
             type(method) is types.MethodType and method.__self__ is owned and
             method.__func__ is current.live.OnDemandStorageOwner.note_original_lease_renewal,
             'finite_storage_original_renewal_consumer_required')
        receipt=deepcopy(owned.renewed_lease);now=datetime.now(timezone.utc)
        need(type(receipt) is dict and receipt==actual.get('lease_renewal_observation') and
             set(receipt)=={'task_id','claim_id','generation','lease_expires_at','received_at','source'} and
             receipt['source']=='original_authenticated_heartbeat_lease_renewal' and
             (receipt['task_id'],receipt['claim_id'],receipt['generation'])==
                (self.task['task_id'],self.context['claim_id'],self.context['worker_generation']) and
             receipt['lease_expires_at']==actual['task']['lease_expires_at'] and
             self.started<=current.original_io.c.instant(receipt['received_at'])<
                current.original_io.c.instant(self.lease_reply['lease_expires_at']) and
             current.original_io.c.instant(receipt['lease_expires_at'])>
                current.original_io.c.instant(self.lease_reply['lease_expires_at']) and
             0<=(now-current.original_io.c.instant(receipt['received_at'])).total_seconds()<=300,
             'finite_storage_original_received_renewal_required')
        reply,budget=read_authority(self.worker,self.task,self.context)
        need(budget['ram_peak_bytes']==self.budget['ram_peak_bytes'] and
             all(budget[k]==self.budget[k] for k in ('compute_slot_limit','job_compute_slots',
                 'helper_process_limit','job_active_process_limit','memory_accounting')),
             'finite_storage_renewal_resource_caps_changed')
        again=read_task(self.worker);now=datetime.now(timezone.utc)
        end=current.original_io.c.instant(reply['lease_expires_at'])
        need(again==actual and owned.renewed_lease==receipt and
             self.worker._claim_context_for_task(self.task['task_id'])==self.context and
             self.worker.config.get('current_task')==self.task['task_id'] and
             0<=(now-current.original_io.c.instant(reply['checked_at'])).total_seconds()<=5 and
             now<end<=current.original_io.c.instant(actual['task']['lease_expires_at']) and
             end>current.original_io.c.instant(self.lease_reply['lease_expires_at']),
             'finite_storage_renewal_readback_changed')
        self.lease_reply=deepcopy(reply);self.renewal=receipt;self.custody_expiry=actual['task']['lease_expires_at']
        return True

    def close(self):self.closed=True


def read_task(worker):
    checked_function(current.owner,current.OWNER_SHA,'read_plain')
    import json
    value=json.loads(current.owner.read_plain(worker._active_task_state_path))
    need(value.get('phase') in {'CLAIMED','RUNNING','RUNNING_CHECKPOINT'} and type(value.get('task')) is dict,
         'finite_storage_original_active_record_required')
    return value


def prepare(worker,io,task,request):
    current.sources()
    saved=deepcopy(task);actual=read_task(worker);original=actual['task']
    p=original.get('params') or {};ctx=worker._claim_context_for_task(saved['task_id'])
    need(original==saved and io._task==saved and worker._research_d_io is io and
         worker.config.get('current_task')==saved['task_id'] and
         saved.get('worker_generation')==ctx.get('worker_generation')==worker._runtime_instance_id and
         saved.get('claim_id')==ctx.get('claim_id') and
         bool(ctx.get('lease_token')) and saved.get('lease_token')==ctx.get('lease_token'),
         'finite_storage_original_task_claim_required')
    need(type(p.get('deterministic_grant')) is dict and p['deterministic_grant'] and
         type(p.get('deterministic_execution_inputs')) is dict and p['deterministic_execution_inputs'],
         'finite_storage_existing_grant_required')
    # The admission endpoint checks this exact reservation against original
    # policy limits. Local D growth must fit the already registered reservation.
    reservation=p.get('deterministic_resource_reservation')
    need(type(reservation) is dict and set(reservation)=={'output_bytes','worker_seconds','model_calls'} and
         type(reservation['output_bytes']) is int and reservation['output_bytes']>0 and
         type(reservation['model_calls']) is int and reservation['model_calls']==0 and
         type(reservation['worker_seconds']) is int and reservation['worker_seconds']==p.get('timeout_seconds') and
         request['persistent_growth_bound_bytes']<=min(reservation['output_bytes'],contract.MAX_REQUEST_GROWTH),
         'finite_storage_signed_reservation_too_small')
    reply,budget=read_authority(worker,saved,ctx)
    engine=importlib.import_module('qf_deterministic_preengine')
    again=read_task(worker);now=datetime.now(timezone.utc)
    need(again==actual and worker._claim_context_for_task(saved['task_id'])==ctx and
         0<=(now-engine.instant(reply['checked_at'])).total_seconds()<=5 and
         now<engine.instant(reply['lease_expires_at'])<=engine.instant(saved['lease_expires_at']),
         'finite_storage_terminal_readback_or_lease_changed')
    value=StorageAuthorization(worker,io,saved,reply,ctx,budget);value.check()
    # No _Engine2LaunchGuard object is constructed or returned. Actual child
    # launch still obtains the original fresh public guard after STARTED/prep.
    return value


def read_authority(worker,task,ctx):
    engine=importlib.import_module('qf_deterministic_preengine')
    for name in ('digest','instant','_bound_engine2_limits'):
        checked_function(engine,binding.ENGINE_SHA,name)
    p=task['params']
    body=dict(node_id=worker.node_id,current_task=task['task_id'],current_claim_id=ctx['claim_id'],
        lease_token=ctx['lease_token'],worker_generation=worker._runtime_instance_id,
        runtime_instance_id=worker._runtime_instance_id,runtime_source_hash=worker._runtime_source_hash,
        params_sha256=engine.digest(task['params']))
    reply=worker.client.post('/api/task/deterministic-preengine',body)
    need(type(reply) is dict and reply.get('schema_version')=='deterministic_preengine_readback_v1' and
         reply.get('allowed') is True and all(reply.get(k) is False for k in ('new_lease','new_grant','canonical_write')),
         'finite_storage_original_API_readback_denied')
    need(reply.get('task_id')==task['task_id'] and reply.get('claim_id')==ctx['claim_id'] and
         reply.get('worker_generation')==worker._runtime_instance_id and
         reply.get('params_sha256')==engine.digest(p) and reply.get('grant')==task['params']['deterministic_grant'],
         'finite_storage_original_API_identity_changed')
    budget=engine._bound_engine2_limits(reply,worker,task['task_id'])
    need(budget['compute_slot_limit']==1 and type(budget['ram_peak_bytes']) is int and budget['ram_peak_bytes']>0,
         'finite_storage_original_single_slot_and_RAM_required')
    return reply,budget
