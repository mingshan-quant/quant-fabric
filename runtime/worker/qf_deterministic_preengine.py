"""One original authenticated API readback before the existing Freqtrade call.
No issuer, claim allocator, retry, grant file, engine launcher or D admission.
The original Worker174 top-level D guard remains mandatory for this branch.
"""
from datetime import datetime,timezone
import hashlib,json
from pathlib import Path
from dataclasses import dataclass
from copy import deepcopy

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


class _OwnedLeafV2Custody:
    """Actual original readback/custody. No typed-DIO or self-issued budget."""
    def __init__(self, worker, task):
        from qf_r19_owned_cli_v2 import contract, qualified
        import sys
        qualified.module(sys.modules[__name__])
        self.worker, self.task = worker, deepcopy(task)
        self.leaf = contract.validate_task_data(task)
        self.last_readback = None
        self.last_readback_monotonic = None
        self.reply = None
        self.budget = None
        self.refresh()

    def current(self):
        from qf_active_state_results import read_state
        from qf_r19_owned_cli_v2.contract import need
        state = read_state(self.worker)
        actual = state.get('task') or {}
        task = self.task
        context = self.worker._claim_context_for_task(task['task_id'])
        need(state.get('phase') in {'CLAIMED','RUNNING','RUNNING_CHECKPOINT'} and
             self.worker.config.get('current_task') == task['task_id'] and
             self.worker.node_id == 'local-01' and
             actual.get('params') == task['params'] and
             all(actual.get(k) == task.get(k) == context.get(k) for k in
                 ('task_id','claim_id','worker_generation','lease_token')) and
             bool(context.get('lease_token')) and
             self.worker._runtime_instance_id == task['worker_generation'],
             'ACTUAL_ORIGINAL_ACTIVE_CUSTODY')
        return state, context

    def refresh(self):
        from qf_r19_owned_cli_v2 import contract, native, qualified
        import time
        self.current()
        task, worker = self.task, self.worker
        qualified.module(native)
        from qf_d_storage import sampler
        qualified.module(sampler)
        snapshot = native.machine_resources()
        request = {'node_id':worker.node_id,'current_task':task['task_id'],
            'current_claim_id':task['claim_id'],'lease_token':task['lease_token'],
            'worker_generation':worker._runtime_instance_id,
            'runtime_instance_id':worker._runtime_instance_id,
            'runtime_source_hash':worker._runtime_source_hash,
            'params_sha256':contract.digest(task['params']),
            'execution_contract_version':contract.SCHEMA,
            'leaf_source_sha256':self.leaf['sealed_source_sha256'],
            'owned_leaf_native_sample':snapshot}
        # Same authorized transport and endpoint. This call reads existing
        # canonical authority; it cannot create a grant, lease or reservation.
        from qf_r19_owned_cli_v2 import transport
        reply = transport.readback(worker,request)
        identity = {'runtime_source_hash':worker._runtime_source_hash,
                    'runtime_instance_id':worker._runtime_instance_id}
        contract.validate_readback_data(reply,task,identity,datetime.now(timezone.utc))
        budget = reply['engine_limits']
        fields = {'schema_version','task_id','claim_id','worker_generation',
            'runtime_source_hash','params_sha256','grant','checked_at','expires_at',
            'ram_peak_bytes','compute_slot_limit','job_compute_slots',
            'helper_process_limit','job_active_process_limit','memory_accounting',
            'leaf_source_sha256','resource_policy'}
        if self.leaf['resource_policy']['schema']==contract.RESOURCE:
            fields.add('canonical_runtime_pid')
            contract.need(type(budget.get('canonical_runtime_pid')) is int and
                budget['canonical_runtime_pid']==reply['canonical_runtime_pid'],
                'ACTUAL_SIGNED_RUNTIME_PID_BUDGET')
        contract.need(type(budget) is dict and set(budget)==fields and
            budget['schema_version']==contract.engine_schema(self.leaf['resource_policy']) and
            all(budget[k]==reply[k] for k in ('task_id','claim_id','worker_generation',
                'runtime_source_hash','params_sha256','grant','checked_at')) and
            budget['expires_at']==reply['lease_expires_at'] and
            budget['leaf_source_sha256']==self.leaf['sealed_source_sha256'] and
            contract.encoded(budget['resource_policy'])==contract.encoded(self.leaf['resource_policy']) and
            type(budget['ram_peak_bytes']) is int and
            budget['ram_peak_bytes']==self.leaf['resource_policy']['ram_peak_bytes'] and
            budget['compute_slot_limit']==2 and budget['job_compute_slots']==self.leaf['resource_policy']['job_active_process_limit'] and
            budget['helper_process_limit']==0 and budget['job_active_process_limit']==self.leaf['resource_policy']['job_active_process_limit'] and
            all(type(budget[k]) is int for k in ('compute_slot_limit','job_compute_slots',
                'helper_process_limit','job_active_process_limit')) and
            budget['memory_accounting']=='windows_job_committed_bytes','ACTUAL_V3_ENGINE_BUDGET')
        if self.budget is not None:
            ignored={'checked_at','expires_at'}
            contract.need({k:v for k,v in budget.items()if k not in ignored}==
                          {k:v for k,v in self.budget.items()if k not in ignored},
                          'ORIGINAL_V3_BUDGET_CHANGED')
        self.current()
        self.reply, self.budget = deepcopy(reply), deepcopy(budget)
        self.last_readback_monotonic = time.monotonic()

    def __call__(self):
        import time
        self.current()
        if self.last_readback_monotonic is None or time.monotonic()-self.last_readback_monotonic>=2:
            self.refresh()
        require(datetime.now(timezone.utc)<instant(self.reply['lease_expires_at']),
                'owned_leaf_actual_lease_expired')
        return True


def prepare_owned_leaf_v2_launch_guard(worker, task):
    """Only this actual-readback factory mints the existing sealed Job guard."""
    from copy import deepcopy
    from qf_r19_owned_cli_v2 import contract
    custody = _OwnedLeafV2Custody(worker,task)
    return _engine2_guard(custody,custody.budget)
