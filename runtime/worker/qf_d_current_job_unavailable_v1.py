"""Original180 Job-registry absence, never a computation-zero observation."""
import hashlib
from pathlib import Path
import sys
import time
from qf_d_readonly_bootstrap import read
import qf_process_scope as jobs
JOBS_SHA='25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326'

def collect(worker):
    generation,source=worker._runtime_instance_id,worker._runtime_source_hash
    deadline=time.monotonic()+2
    raw=read(jobs.__file__,12097,deadline)
    if len(raw)!=12097 or hashlib.sha256(raw).hexdigest()!=JOBS_SHA or sys.modules.get('qf_process_scope') is not jobs:
        raise ValueError('original180_shared_process_source_changed')
    if hasattr(jobs,'read_live_job_snapshot'):
        raise ValueError('original180_registry_contract_changed')
    result={'schema':'original180_current_owned_Job_registry_unavailable_v1',
        'status':'UNKNOWN','worker_generation':generation,'runtime_source_sha256':source,
        'process_scope_source_sha256':JOBS_SHA,'source_sha256':hashlib.sha256(read(__file__,16384,deadline)).hexdigest(),
        'current_owned_prepared_slots':None,'active_compute_processes':None,
        'relevant_PID_interval_complete':False,'full_D_writer_coverage':False,
        'current_owned_registry_complete':False,'reason':'ORIGINAL180_HAS_NO_LIVE_JOB_REGISTRY',
        'Windows_qualification':False,'execution_eligible':False,'refund':False}
    if worker._runtime_instance_id!=generation or worker._runtime_source_hash!=source or hashlib.sha256(read(jobs.__file__,12097,deadline)).hexdigest()!=JOBS_SHA:
        raise ValueError('terminal_original180_identity_changed')
    return result
