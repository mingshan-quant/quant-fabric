"""Staged participant: actual original owner/windows, no D initialization.

Deploy this entry and the Hub receiver before asking for a producer receipt.
The stage registers a conservative occupied initialization promise and reads
the registered component. It does not execute its planned D effects, adopt a
checkpoint/config, start an engine, release the promise, or sign complete P.
"""
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sys

import qf_d_finite_effect_protocol_v1 as p
import qf_d_finite_effect_worker_v1 as producer
import qf_d_positive_control_stage_actual186_v4 as original
import qf_d_claimed_owner_parent_window_actual186_v2 as claimed
import qf_d_ft2026_8_parent_control_window_actual186_v2 as parent_C
import qf_research_d_live as live

KEYS = frozenset(('D_effect_participant', 'D_effect_scope', 'D_readonly_bundle_ref',
    'intent', 'intent_sha256', 'read_only', 'no_model_call', 'live_forbidden', 'deploy_forbidden'))


def installed(worker, task):
    plan, host_sha = original.package(worker, task)
    root = Path(original.__file__).absolute().parent
    manifest = original.b.strict_json(original.b.read(root/'worker_release_manifest.json', 262144))
    rows = {r['path']:r for r in manifest['files']}
    for module in (p, producer, sys.modules[__name__]):
        name = Path(module.__file__).name
        row = rows.get(name)
        p.need(type(row) is dict and Path(module.__file__).absolute() == root/name,
               'INSTALLED_PARTICIPANT_REQUIRED')
        raw = original.b.read(root/name, 131072)
        p.need(len(raw) == row['size_bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256'],
               'INSTALLED_PARTICIPANT_CHANGED')
    return plan, host_sha


def run(worker, task):
    stage = 'ENTRY'
    try:
        params = task.get('params')
        p.need(type(params) is dict and set(params) <= KEYS
            and params.get('D_effect_participant') == p.MODE
            and task.get('task_type') in ('system_observability', 'worker_system_observability')
            and all(params.get(k) is True for k in ('read_only', 'no_model_call', 'live_forbidden', 'deploy_forbidden')),
            'SOURCE_FIXED_STAGE_TASK')
        p.need(getattr(worker, '_research_d_io', None) is None, 'UNADOPTED_ONLY')
        saved = deepcopy(task)
        with ExitStack() as stack:
            with worker._research_d_state_lock:
                stage = 'ORIGINAL_CUSTODY'
                original.b.original_custody(worker, saved)
                plan, host_sha = installed(worker, saved)
                intent = params['intent']
                p.need(p.digest(intent) == params['intent_sha256'], 'ORIGINAL_INTENT_SHA')
                binding = original.validate_intent(intent, plan)
                raw, disk, metadata = original.origin.config_snapshot(worker)
                p.need(metadata['binding_keys_equal']
                    and disk.get('research_d_io_binding_ref') is None
                    and worker.config.get('research_d_io_binding_ref') is None
                    and original.origin.digest(raw) == intent['expected_config']['sha256'],
                    'ORIGINAL_CONFIG_PREIMAGE')
                stage = 'HOST_AND_PHYSICAL_C_WINDOW'
                host = stack.enter_context(original.origin.HostProcessChain())
                original.origin.verify_host(original.origin.host_metadata(worker, host),
                                           str(worker.config_path), host_sha)
                owner = live.OnDemandStorageOwner(worker, binding, original.WindowsFilesystem())
                p.need(owner.verify_runtime(binding['runtime']), 'ORIGINAL_FT2026_8_RUNTIME')
                claim_window = stack.enter_context(claimed.Window(worker, saved, binding, owner))
                C_window = stack.enter_context(parent_C.Window(worker))
                p.need(params['D_effect_scope'] == dict(scope_sha256=owner.scope_hash,
                    volume_id=C_window.D_volume, project_id=owner.scope['project_id']),
                    'ACTUAL_PHYSICAL_SCOPE_CHANGED')
                window = producer.Window(worker, saved, owner, claim_window, C_window)
                stage = 'REGISTER_BEFORE_ANY_D_EFFECT'
                window.register()
                stage = 'READBACK_REGISTERED_COMPONENT'
                details = window.readback()
                details.update(D_effects_executed=False, D_first_adoption_performed=False,
                    checkpoint_created=False, config_changed=False, engine_started=False,
                    promise_release=False, scope='finite_registered_component_not_global_pending')
                result = dict(status='success', summary='D_effect_participant_registered_not_admitted',
                              details=details, evidence_count=0)
                p.need(original.b.result_fits_submission(worker, saved, result), 'ORIGINAL_RESULT_BOUND')
        # Original windows close and source/claim custody recheck before return.
        original.b.original_custody(worker, saved)
        p.need(producer.sources() == window.source_pins, 'TERMINAL_PARTICIPANT_CHANGED')
        p.need(getattr(worker, '_research_d_io', None) is None, 'UNADOPTED_ONLY')
        window.clock()
        return result
    except Exception as error:
        code = error.args[0] if type(error) is ValueError and len(error.args) == 1 else None
        return dict(status='failed', summary='D_effect_participant_held', evidence_count=0,
            details=dict(schema=p.SCHEMA, stage=stage, predicate=p.safe_code(code),
                first_failure_preserved=True, raw_error_exported=False,
                automatic_retry=False, execution_eligible=False, engine_started=False,
                admission_issued=False, old_charge_released=False,
                full_external_pending_coverage=False,
                canonical_promise='UNKNOWN_OR_RETAINED' if stage in
                    ('REGISTER_BEFORE_ANY_D_EFFECT','READBACK_REGISTERED_COMPONENT') else 'NOT_ATTEMPTED'))
