"""Join actual private Job member births/images to current native actor census.

Only the observed FT/Python/shell family and current held Host are covered.
No permanent foreign-P or unrelated-binary writer absence is asserted.
"""
from datetime import datetime, timezone
from pathlib import PureWindowsPath
import importlib
import os
import time
from qf_typed_engine_r1 import process_scope as jobs, binding
from qf_typed_engine_r1.source import need, read_source, checked_function, checked_class, checked_method, nested

ACTOR_SHA = '36ba51f48dcbd8f98f8eca374d8fe8546423bb8220bcd93cb45251280722f931'
ORIGIN_SHA = '4266723bf9cdb0c27e3608ec14353e8a6ee31bc266a25448877f5e8ba4ea8480'

def same_identity(native, job):
    return (native.get('pid') == job.get('pid') and
        native.get('created_100ns') == job.get('birth_100ns') and
        PureWindowsPath(native.get('image','')) == PureWindowsPath(job.get('image_path','')))

def classify(rows, identities, host_rows, snapshot):
    """Pure finite identity join; a name or PID by itself cannot clear a slot."""
    need(snapshot.get('status') == 'MATCH' and type(snapshot.get('jobs')) is list and
         type(snapshot.get('active_compute_slot_upper_bound')) is int and
         0 <= snapshot['active_compute_slot_upper_bound'] <= 1, 'compute_owned_registry_UNKNOWN')
    trusted = {row['pid']:row for row in host_rows}
    members = {}
    for job in snapshot['jobs']:
        need(job.get('status') == 'MATCH' and type(job.get('member_identities')) is list,
             'compute_native_Job_members_UNKNOWN')
        for member in job['member_identities']:
            need(member['pid'] not in members, 'compute_duplicate_Job_member')
            members[member['pid']] = member
    for pid,row in rows.items():
        actual = identities[pid]
        need(actual['pid'] == pid and actual['parent_pid'] == row['parent_pid'] and
             PureWindowsPath(actual['image']).name.casefold() == row['name'].casefold(),
             'compute_actor_identity_changed')
        if pid in trusted:
            need(actual == trusted[pid], 'compute_Host_identity_changed')
        elif pid in members:
            need(same_identity(actual,members[pid]), 'compute_Job_birth_or_image_changed')
        else:
            raise ValueError('typed_engine_r1:compute_UNPROVEN_relevant_actor')
    need(set(members) <= set(rows), 'compute_Job_member_not_in_census')
    return snapshot['active_compute_slot_upper_bound']

def observe(worker):
    actor = importlib.import_module('qf_d_finite_effect_actor_window_v3')
    origin = importlib.import_module('qf_d_config_origin')
    read_source(actor.__file__, ACTOR_SHA); read_source(origin.__file__, ORIGIN_SHA)
    checked_function(actor,ACTOR_SHA,'family'); checked_class(actor,ACTOR_SHA,'Native')
    # The original class has a property. Treat its getter as code, preserving
    # that descriptor instead of rejecting a legitimate source class.
    for name in ('__enter__','recheck','evidence','close','__exit__'):
        checked_method(origin,ORIGIN_SHA,'HostProcessChain',name)
    raw=read_source(origin.__file__,ORIGIN_SHA)
    getter=vars(origin.HostProcessChain).get('host_pid')
    need(type(getter) is property and getter.fget.__globals__ is vars(origin) and
         getter.fget.__code__==nested(compile(raw,origin.__file__,'exec',dont_inherit=True),
                                     'HostProcessChain','host_pid'), 'compute_Host_property_changed')
    read_source(jobs.__file__,binding.PROCESS_SHA)
    checked_function(jobs,binding.PROCESS_SHA,'read_live_job_snapshot')
    started=time.monotonic();handles={};first=None;result=None
    with origin.HostProcessChain() as host:
        need(host.pid == os.getpid(), 'compute_current_Host_required')
        native=actor.Native()
        try:
            snapshot=jobs.read_live_job_snapshot(worker_generation=worker._runtime_instance_id,
                worker_source_sha256=worker._runtime_source_hash)
            job_pids={member['pid'] for job in snapshot.get('jobs',[])
                      for member in job.get('member_identities',[]) or []}
            census=native.census()
            rows={pid:row for pid,row in census.items() if actor.family(row['name']) or
                  pid in job_pids or pid in {row['pid'] for row in host.rows}}
            need(len(rows)<=128 and host.pid in rows, 'compute_census_bound_or_worker_absent')
            identities={}
            for pid,row in rows.items():
                need(0<=time.monotonic()-started<=8,'compute_interval_bound')
                handle=native.open(pid);handles[pid]=handle
                identities[pid]=native.identity(handle,pid)
            count=classify(rows,identities,host.rows,snapshot)
            later=native.census()
            relevant={pid:row for pid,row in later.items() if actor.family(row['name']) or
                      pid in job_pids or pid in {row['pid'] for row in host.rows}}
            need(relevant==rows,'compute_census_changed')
            for pid,identity in identities.items():
                need(native.identity(handles[pid],pid)==identity,'compute_actor_birth_changed')
            host.recheck()
            final=jobs.read_live_job_snapshot(worker_generation=worker._runtime_instance_id,
                worker_source_sha256=worker._runtime_source_hash)
            need(final['jobs']==snapshot['jobs'] and final['current_worker']==snapshot['current_worker'] and
                 final['active_compute_slot_upper_bound']==count,'compute_Job_changed')
            result={**snapshot,'relevant_compute_inventory_complete':True,
                'native_actor_scope':'CURRENT_DECLARED_FT_PYTHON_SHELL_FAMILY_AND_HELD_HOST',
                'global_compute_inventory_complete':False,'foreign_process_coverage':'OTHER_BINARIES_UNKNOWN',
                'observed_utc':datetime.now(timezone.utc).isoformat()}
        except BaseException as exc:first=exc
        finally:
            for handle in handles.values():
                try:native.close(handle)
                except BaseException as exc:
                    if first is None:first=exc
        if first is not None:raise first
        read_source(actor.__file__,ACTOR_SHA);read_source(origin.__file__,ORIGIN_SHA)
        host.recheck();need(0<=time.monotonic()-started<=8,'compute_terminal_interval_bound')
    return result
