"""Narrow native-cost adapter. FT2026.8 legacy cashflows keep their old consumer.

Only an original prepare_producer-accepted candidate/native-cost plan reaches
this entry. It preserves provider/READY/source pins and original process.json
persistence, and uses a private Job instead of overwriting shared180.
"""
import ast
import functools
from . import binding, health
from .source import need, read_source
from .phase import RunningPhase

_SEAL = object()

class PreparedCost:
    """Source-created preparation, occupied after failure; not a signed grant."""
    __slots__ = ('worker', 'plan', 'phase', 'seal', 'used', 'command')
    def __init__(self, worker, plan, phase, seal):
        need(seal is _SEAL, 'cost_preparation_provenance')
        self.worker, self.plan, self.phase, self.seal, self.used = worker, plan, phase, seal, False
        self.command = None

def prepare_producer(worker, task_id, params, *, before_launch):
    """Original preparation with source-owned phase before and after D effects.

    This inherits the original request/profile/provider restrictions. The original
    D STARTED admission must already cover preparation names/payloads/control.
    Source review does not assert that such a live admission exists.
    """
    phase = RunningPhase(worker, before_launch)
    need(task_id == phase.task['task_id'] and params == phase.task['params'], 'cost_preparation_task')
    original = binding.public_cost()
    phase.check()
    plan = original.prepare_producer(worker, task_id, params)
    phase.check()
    need(plan.get('params') == params and plan.get('request_raw') == original.canonical(params),
         'cost_original_request_changed')
    return PreparedCost(worker, plan, phase, _SEAL)

def producer_command(prepared, metadata_prepare, arguments):
    need(type(prepared) is PreparedCost and prepared.seal is _SEAL and not prepared.used and
         prepared.command is None, 'single_cost_command_preparation')
    original = binding.public_cost()
    prepared.phase.check()
    command = original.producer_command(prepared.plan, metadata_prepare, arguments)
    need(type(command) is list and 0 < len(command) <= 128 and
         all(type(arg) is str and len(arg) <= 32768 for arg in command) and
         sum(map(len, command)) <= 32768, 'original_cost_command_bound')
    prepared.phase.check()
    prepared.command = tuple(command)
    return list(command)

def run_producer(worker, prepared, command, environment, *, before_launch):
    """Connect the original cost body to private typed bounded_process.

    running_check is an adopted source-owned parent resource/lease phase, not
    permission supplied by the task. This adapter does not produce that phase,
    reserve D space, refund a failed cost run, or issue a research grant.
    """
    engine = binding.engine(before_launch)
    budget = engine.engine2_budget(before_launch)
    need(type(prepared) is PreparedCost and prepared.seal is _SEAL and prepared.worker is worker and
         not prepared.used and type(prepared.phase) is RunningPhase, 'source_prepared_cost_required')
    plan = prepared.plan
    need(type(command) is list and prepared.command is not None and tuple(command) == prepared.command,
         'source_prepared_cost_command_required')
    need(type(plan) is dict and budget['task_id'] == plan.get('task_id') and
         budget['claim_id'] == plan.get('context', [None])[0] and plan.get('params') == prepared.phase.task['params'] and
         budget['worker_generation'] == worker._runtime_instance_id and
         budget['runtime_source_hash'] == worker._runtime_source_hash,
         'cost_task_runtime_binding')
    running_check = prepared.phase
    need(budget['params_sha256'] == running_check.budget['params_sha256'] and
         budget['grant'] == running_check.budget['grant'] and
         budget['ram_peak_bytes'] == running_check.budget['ram_peak_bytes'], 'cost_fresh_guard_budget_changed')
    # Set before the actual call. A source/runtime/pipe/lease failure never permits
    # the same prepared attempt to create a second native root.
    prepared.used = True
    original = binding.public_cost()
    raw = read_source(original.__file__, binding.PUBLIC_COST_SHA)
    tree = ast.parse(raw)
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run_producer')
    selected = [n for n in function.body if isinstance(n, ast.ImportFrom) and
                n.module == 'qf_freqtrade_candidate_health']
    need(len(selected) == 1 and len(selected[0].names) == 1 and
         selected[0].names[0].name == 'bounded_process' and selected[0].names[0].asname is None,
         'original_cost_health_callsite')
    # One finite source-declared callsite change; no shared module mutation.
    function.body.remove(selected[0])
    unit = ast.Module(body=[function], type_ignores=[])
    ast.fix_missing_locations(unit)
    namespace = dict(vars(original))
    namespace['bounded_process'] = functools.partial(health.bounded_process,
        before_launch=before_launch, running_check=running_check)
    persist = original.persist_original
    def guarded_persist(*args, **kwargs):
        running_check()
        binding.public_cost()
        result = persist(*args, **kwargs)
        running_check()
        return result
    namespace['persist_original'] = guarded_persist
    exec(compile(unit, original.__file__, 'exec', dont_inherit=True), namespace)
    running_check()
    result = namespace['run_producer'](worker, plan, command, environment)
    binding.public_cost()
    running_check()
    return result
