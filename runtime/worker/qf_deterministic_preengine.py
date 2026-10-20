"""One original authenticated API readback before the existing Freqtrade call.
No issuer, claim allocator, retry, grant file, engine launcher or D admission.
The original Worker174 top-level D guard remains mandatory for this branch.
"""
from datetime import datetime,timezone
import hashlib,json
from pathlib import Path
from dataclasses import dataclass

ENGINE2_LIMITS = "deterministic_engine_limits_v2"
_ENGINE2_SEAL = object()


@dataclass(frozen=True, init=False)
class _Engine2LaunchGuard:
    """In-process provenance for one authenticated, fixed readback budget."""
    _budget_raw: bytes
    _callback: object
    _seal: object

    def __call__(self):
        require(self._seal is _ENGINE2_SEAL, "engine2_guard_provenance")
        return self._callback()


def is_engine2_launch_guard(guard):
    return type(guard) is _Engine2LaunchGuard and guard._seal is _ENGINE2_SEAL


def engine2_budget(guard):
    require(is_engine2_launch_guard(guard), "engine2_guard_provenance")
    return json.loads(guard._budget_raw)


def _engine2_guard(callback, budget):
    guard = object.__new__(_Engine2LaunchGuard)
    object.__setattr__(guard, "_callback", callback)
    object.__setattr__(guard, "_budget_raw", json.dumps(budget, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode())
    object.__setattr__(guard, "_seal", _ENGINE2_SEAL)
    return guard


def compose_launch_guard(original_guard, resource_callback):
    """Retain RAM provenance and make original custody/clock check terminal."""
    require(is_engine2_launch_guard(original_guard) and callable(resource_callback),
        "engine2_guard_composition")
    def composed():
        original_guard()
        resource_callback()
        original_guard()
    return _engine2_guard(composed, engine2_budget(original_guard))


def _bound_engine2_limits(reply, worker, task_id):
    budget = reply.get("engine_limits")
    fields = {"schema_version", "task_id", "claim_id", "worker_generation",
        "runtime_source_hash", "params_sha256", "grant", "checked_at", "expires_at",
        "ram_peak_bytes", "compute_slot_limit", "job_compute_slots",
        "helper_process_limit", "job_active_process_limit", "memory_accounting"}
    require(type(budget) is dict and set(budget) == fields
        and budget["schema_version"] == ENGINE2_LIMITS, "engine2_limits_required")
    require(all(budget[k] == reply[k] for k in ("task_id", "claim_id",
        "worker_generation", "params_sha256", "grant", "checked_at"))
        and budget["task_id"] == task_id
        and budget["runtime_source_hash"] == worker._runtime_source_hash
        and budget["expires_at"] == reply["lease_expires_at"], "engine2_limits_binding")
    require(type(budget["ram_peak_bytes"]) is int and 0 < budget["ram_peak_bytes"] <= 2**63-1
        and type(budget["compute_slot_limit"]) is int and 1 <= budget["compute_slot_limit"] <= 2
        and all(type(budget[k]) is int for k in ("job_compute_slots",
            "helper_process_limit", "job_active_process_limit"))
        and budget["job_compute_slots"] == 1 and budget["helper_process_limit"] == 7
        and budget["job_active_process_limit"] == 8
        and budget["memory_accounting"] == "windows_job_committed_bytes", "engine2_limits_fixed_caps")
    return budget


def require(ok,reason):
    if not ok:raise ValueError('deterministic_preengine:'+reason)

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=True,
        separators=(',',':'),allow_nan=False).encode()).hexdigest()

def instant(value):
    at=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    require(at.tzinfo is not None,'aware_time');return at.astimezone(timezone.utc)

def check(worker,task_id,params):
    if 'deterministic_grant' not in params:return None
    # Read the original active task custody; never redefine intent using the
    # internal parameter mutations made during artifact preparation.
    from qf_research_d_owner import read_plain
    state=json.loads(read_plain(worker._active_task_state_path))
    task=state.get('task') or {};original=task.get('params') or {}
    context=worker._claim_context_for_task(task_id)
    io=getattr(worker,'_research_d_io',None)
    require(state.get('phase') in {'CLAIMED','RUNNING','RUNNING_CHECKPOINT'}
        and task.get('task_id')==task_id==worker.config.get('current_task')
        and original.get('deterministic_grant')==params['deterministic_grant']
        and original.get('deterministic_execution_inputs')==params.get('deterministic_execution_inputs')
        and task.get('worker_generation')==worker._runtime_instance_id==context.get('worker_generation')
        and task.get('claim_id')==context.get('claim_id')
        and task.get('lease_token')==context.get('lease_token') and bool(context.get('lease_token')),
        'original_task_claim_identity')
    require(io is not None and io.active is not None and io.active.get('task_id')==task_id
        and io.active.get('decision',{}).get('admission_allowed') is True,
        'original_D_admission_required')
    request={'node_id':worker.node_id,'current_task':task_id,
        'current_claim_id':context['claim_id'],'lease_token':context['lease_token'],
        'worker_generation':worker._runtime_instance_id,'runtime_instance_id':worker._runtime_instance_id,
        'runtime_source_hash':worker._runtime_source_hash,'params_sha256':digest(original)}
    # Unknown reply is an execution refusal. Keep the old claim and D reserve;
    # do not manufacture a replacement attempt or retry this call here.
    reply=worker.client.post('/api/task/deterministic-preengine',request)
    require(type(reply) is dict and reply.get('schema_version')=='deterministic_preengine_readback_v1'
        and reply.get('allowed') is True and reply.get('new_lease') is False
        and reply.get('new_grant') is False and reply.get('canonical_write') is False,
        'readback_denied_or_unknown')
    require(reply.get('task_id')==task_id and reply.get('claim_id')==context['claim_id']
        and reply.get('worker_generation')==worker._runtime_instance_id
        and reply.get('params_sha256')==digest(original)
        and reply.get('grant')==original['deterministic_grant'], 'readback_identity')
    # Fallible transport and original-state reads precede the final clock.
    again=json.loads(read_plain(worker._active_task_state_path))
    require(again.get('task')==task and worker._claim_context_for_task(task_id)==context
        and worker.config.get('current_task')==task_id,'claim_changed_during_readback')
    now=datetime.now(timezone.utc)
    require(0 <= (now-instant(reply['checked_at'])).total_seconds() <= 5
        and now < instant(reply['lease_expires_at']) <= instant(task['lease_expires_at']),
        'final_original_lease_interval')
    result = {k:reply[k] for k in ('schema_version','task_id','claim_id','worker_generation',
        'params_sha256','grant','lease_expires_at','checked_at')}
    if 'engine_limits' in reply:
        result['engine_limits'] = _bound_engine2_limits(reply, worker, task_id)
    return result


def prepare_launch_guard(worker, task_id, params):
    """One API readback, followed by local custody checks at actual launch.

    The callback is passed through the original cost consumer or Worker runner
    to bounded_process. It runs after environment/cwd preparation and owned Job
    construction. It makes no second HTTP request and grants no retry. This is
    a launch check, not a substitute for running lease renewal or D admission.
    """
    from copy import deepcopy
    from qf_research_d_owner import read_plain
    require('deterministic_grant' in params, 'typed_launch_required')
    source_identity, node_identity = worker._runtime_source_hash, worker.node_id
    reply = check(worker, task_id, params)
    budget = deepcopy(_bound_engine2_limits(reply, worker, task_id))
    require(worker._runtime_source_hash == source_identity and worker.node_id == node_identity,
        'launch_transport_runtime_changed')
    state = json.loads(read_plain(worker._active_task_state_path))
    task = deepcopy(state.get('task') or {})
    original = deepcopy(task.get('params') or {})
    context = deepcopy(worker._claim_context_for_task(task_id))
    io = getattr(worker, '_research_d_io', None)
    active = deepcopy(io.active) if io is not None else None
    require(task.get('task_id') == reply['task_id'] == task_id
        and task.get('claim_id') == reply['claim_id']
        and task.get('worker_generation') == reply['worker_generation']
        and digest(original) == reply['params_sha256']
        and original.get('deterministic_grant') == reply['grant'],
        'launch_readback_snapshot_changed')

    def before_launch():
        current = json.loads(read_plain(worker._active_task_state_path))
        require(current.get('phase') in {'CLAIMED', 'RUNNING', 'RUNNING_CHECKPOINT'}
            and current.get('task') == task
            and worker.config.get('current_task') == task_id
            and worker._runtime_instance_id == reply['worker_generation']
            and worker._runtime_source_hash == source_identity and worker.node_id == node_identity
            and worker._claim_context_for_task(task_id) == context
            and context.get('claim_id') == reply['claim_id']
            and context.get('worker_generation') == reply['worker_generation']
            and context.get('lease_token') == task.get('lease_token')
            and bool(context.get('lease_token')), 'launch_original_custody_changed')
        require(getattr(worker, '_research_d_io', None) is io and io is not None
            and io.active == active and type(active) is dict
            and active.get('task_id') == task_id
            and active.get('decision', {}).get('admission_allowed') is True,
            'launch_original_D_admission_changed')
        require(params.get('deterministic_grant') == original.get('deterministic_grant')
            and params.get('deterministic_execution_inputs') ==
                original.get('deterministic_execution_inputs'), 'launch_inputs_changed')
        # All fallible reads and comparisons precede this actual clock read.
        checked = instant(reply['checked_at'])
        lease = instant(reply['lease_expires_at'])
        original_lease = instant(task['lease_expires_at'])
        now = datetime.now(timezone.utc)
        require(0 <= (now - checked).total_seconds() <= 5
            and now < lease <= original_lease, 'launch_original_lease_interval')
        return None

    before_launch()
    return _engine2_guard(before_launch, budget)
