"""Actual registered finite component consumed BEFORE positive initialization.

Root's current component explicitly lacks full current P/project exclusion.
It is retained and rejected before the C reservation, D mkdir, CP or config
effects. Raw legacy receipts never fill that gap. Original task bytes stay
unchanged. A future authority profile needs its own source-qualified forward
consumer; current registration is neither admission nor a global-zero proof.
"""
from copy import deepcopy
from pathlib import Path
from types import FunctionType
import sys

import qf_d_finite_positive_config_adoption_actual186_v3 as config
import qf_d_finite_positive_bootstrap_actual186_v4 as positive
import qf_d_finite_effect_worker_v1 as producer

MODE = positive.MODE
FIELD = '_d_finite_positive_registered_init_actual186_v4'
SEAL = object()
# Draft source identities are exact candidates, never an installed/native GO.
# Root's final repair/freeze requires a new fixed literal, not a hash allowlist.
WORKER_SHA = '3af6b57908dfa2c17f0dd6227202ea61ec4fba75c4be9348dc28329e2fd5bfec'
PROTOCOL_SHA = 'e8b76453a8ebf46f73a93fb1e0ad5db2b5528ea2bc071502d88a71f2fba15dcc'
CONFIG_SHA = '2813b8a7ef1ce225a56f5aa11f2b27ee46a11ec3f2f3394244848dad3d630ca8'
CODES = frozenset(('actual_receiver_source_changed', 'actual_loaded_receiver_body_required',
    'actual_typed_maintenance_required', 'actual_component_capture_changed',
    'same_claim_component_capture_already_occupied', 'actual_registered_component_required',
    'component_task_or_scope_changed', 'component_field_shape_unknown',
    'registered_component_not_complete_current_P_or_project_writer_window',
    'complete_original_owner_context_NOT_PRODUCED', 'caller_context_may_not_replace_source_cut',
    'single_original_phase_hook_required'))


def need(value, code):
    positive.need(value, 'registered_actual186_v4:' + code)


def source_identity():
    need(producer is sys.modules.get('qf_d_finite_effect_worker_v1')
         and producer.p is sys.modules.get('qf_d_finite_effect_protocol_v1')
         and positive.pin(producer) == WORKER_SHA
         and positive.pin(producer.p) == PROTOCOL_SHA
         and positive.pin(config) == CONFIG_SHA, 'actual_receiver_source_changed')
    raw = positive.stage.b.read(Path(producer.__file__), 128 * 1024)
    compiled = compile(raw, str(Path(producer.__file__)), 'exec', dont_inherit=True)
    for klass, names in ((producer.Window, ('__init__', 'check', 'request',
            'register', 'readback', 'observation')),
            (producer.Cut, ('__init__', 'check'))):
        class_code = positive.methods.code_member(compiled, klass.__name__)
        for name in names:
            function = getattr(klass, name)
            need(function.__code__ == positive.methods.code_member(class_code, name)
                 and function.__globals__ is vars(producer),
                 'actual_loaded_receiver_body_required')
    need(producer.p.RESERVATION == positive.TOTAL_CHARGE
         and producer.p.BOOTSTRAP_MODE == MODE,
         'actual_receiver_source_changed')
    return positive.pin(sys.modules[__name__])


class Capture:
    """One attempted original register/readback, first failure retained."""
    def __init__(self, worker, task, owner, claim_window, C_window):
        params = task.get('params')
        need(task.get('task_type') in positive.TASK_TYPES and type(params) is dict
             and set(params) <= positive.PARAM_KEYS and params.get('D_first_adopt') == MODE
             and params.get('action') == 'adopt' and params.get('read_only') is False
             and all(params.get(key) is True for key in
                     ('no_model_call', 'live_forbidden', 'deploy_forbidden')),
             'actual_typed_maintenance_required')
        previous = getattr(worker, FIELD, None)
        if type(previous) is Capture and previous.task.get('task_id') == task.get('task_id'):
            if previous.first_error is not None: raise previous.first_error
            need(False, 'same_claim_component_capture_already_occupied')
        self.seal = SEAL; self.worker = worker; self.task = deepcopy(task)
        self.owner = owner; self.claim_window = claim_window; self.C_window = C_window
        self.identity = (worker.node_id, worker._runtime_instance_id, worker._runtime_source_hash)
        self.input_sha256 = positive.live.input_identity(self.task)
        self.first_error = None; self.window = self.cut = self.observed = None
        self.own_sha = None
        # Occupy before source/native/transport preparation. UNKNOWN cannot be
        # refreshed into a second request on the same claimed task.
        setattr(worker, FIELD, self)
        try: self.own_sha = source_identity()
        except BaseException as error:
            self.first_error = error
            raise

    def check(self):
        if self.first_error is not None: raise self.first_error
        need(self.seal is SEAL and getattr(self.worker, FIELD, None) is self
             and self.identity == (self.worker.node_id, self.worker._runtime_instance_id,
                                   self.worker._runtime_source_hash)
             and positive.live.input_identity(self.task) == self.input_sha256,
             'actual_component_capture_changed')
        need(source_identity() == self.own_sha, 'actual_receiver_source_changed')
        need(type(self.cut) is producer.Cut and self.cut.seal is producer.SEAL
             and type(self.window) is producer.Window and self.cut.window is self.window,
             'actual_registered_component_required')
        view = self.cut.check(self.worker, self.task, self.owner, self.claim_window, self.C_window)
        need(type(view) is dict and view.get('schema') == producer.p.SCHEMA
             and view.get('worker_generation') == self.identity[1]
             and view.get('runtime_source_sha256') == self.identity[2]
             and view.get('claim_id') == self.task['claim_id']
             and view.get('scope_sha256') == self.owner.scope_hash
             and view.get('volume_id') == self.C_window.D_volume,
             'component_task_or_scope_changed')
        component = view.get('registered_pending_component')
        record = producer.p.validate_record(view.get('registered_effect'))
        need(type(component) is dict and component.get('registered_records_complete') is True
             and component.get('excluding_effect_id') == record['effect_id']
             and all(type(component.get(key)) is int and component[key] >= 0 for key in
                 ('registered_effect_count', 'registered_project_growth_bytes',
                  'registered_shared_volume_peak_bytes'))
             and type(view.get('full_external_pending_coverage')) is bool
             and type(view.get('all_writer_fence_proven')) is bool,
             'component_field_shape_unknown')
        self.observed = deepcopy(view)
        return deepcopy(view)

    def collect(self):
        if self.first_error is not None: raise self.first_error
        try:
            need(self.window is None and self.cut is None,
                 'same_claim_component_capture_already_occupied')
            self.window = producer.Window(self.worker, self.task, self.owner,
                                          self.claim_window, self.C_window)
            self.window.register()
            self.window.readback()
            self.cut = producer.Cut(self.window)
            return self.check()
        except BaseException as error:
            if self.first_error is None: self.first_error = error
            raise self.first_error

    def require_context(self):
        """Only actual source Cut may ever provide a complete original view.

        Current Root source publishes neither completeness nor this context.
        The conditional fails on its real facts, not an invented P0 or literal
        process-wide UNSUPPORTED switch. No legacy task receipt fallback.
        """
        try:
            view = self.check()
            need(view['full_external_pending_coverage'] is True
                 and view['all_writer_fence_proven'] is True,
                 'registered_component_not_complete_current_P_or_project_writer_window')
            context = view.get('complete_original_owner_context')
            need(type(context) is dict, 'complete_original_owner_context_NOT_PRODUCED')
            # Original R3 raw-context equality is deliberately still required.
            # It cannot be waived until a new real authority profile publishes
            # and source-binds this context. Never mutate task/input to fit it.
            need(context == self.task['params'].get('D_storage_context'),
                 'caller_context_may_not_replace_source_cut')
            return deepcopy(context)
        except BaseException as error:
            if self.first_error is None: self.first_error = error
            raise self.first_error


def _typed_positive_phase(claim_window, C_window, host, binding, legacy_context,
                          config_before, config_after):
    # legacy_context is never consumed as P/exclusion authority; a valid forged
    # receipt has no bearing on the actual registered component's incomplete P.
    capture = Capture(claim_window.worker, claim_window.task, claim_window.owner,
                      claim_window, C_window)
    capture.collect()
    source_context = capture.require_context()
    return positive.PositivePhase(claim_window, C_window, host, binding,
                                  source_context, config_before, config_after)


def _entry_body():
    source_identity()
    # The actual fixed config entry provides the original R3 source/Host/custody
    # body and its exact initialization->C-CAS hook. Replace only the phase
    # factory, before its constructor writes the first C numeric reservation.
    body = config._entry_body()
    need(body.__globals__['PositivePhase'] is positive.PositivePhase,
         'single_original_phase_hook_required')
    namespace = dict(body.__globals__)
    namespace['PositivePhase'] = _typed_positive_phase
    return FunctionType(body.__code__, namespace, '_run')


def run(worker, task):
    try:
        entry = _entry_body()
        namespace = dict(vars(positive)); namespace['_run'] = entry
        return FunctionType(positive.run.__code__, namespace, 'run')(worker, task)
    except BaseException as error:
        actual = getattr(worker, FIELD, None)
        if type(actual) is Capture and actual.task.get('task_id') == task.get('task_id'):
            if actual.first_error is None: actual.first_error = error
            raise actual.first_error
        raise


def held_result(error):
    result = config.held_result(error)
    raw = error.args[0] if type(error) is ValueError and len(error.args) == 1 else None
    prefix = 'D_positive_bootstrap:registered_actual186_v4:'
    code = raw[len(prefix):] if type(raw) is str and raw.startswith(prefix) else None
    if code in CODES:
        result['details']['predicate'] = code
    result['summary'] = 'finite_registered_component_initialization_held'
    result['details'].update(registered_component_is_not_global_P=True,
        canonical_occupied_promise_released=False, caller_receipt_used_as_completion=False,
        D_initialization_started=False, research_admission_issued=False)
    return result
