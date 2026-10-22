"""Explicit fixed-leaf execution branch on original Worker task/result custody."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path, PureWindowsPath
import sys
from . import contract, inputs, native, qualified, runner, transport

MARKER = 'owned_leaf_execution_v2'


def _dispatch_bound(worker, task):
    """Inserted before legacy RUNNING overwrite so old attempts cannot vanish."""
    from qf_active_state_results import read_state
    qualified.module(sys.modules[__name__])
    qualified.module(sys.modules[type(worker).__module__])
    contract.validate_task_data(task)
    state = read_state(worker)
    context = worker._claim_context_for_task(task['task_id'])
    contract.need(all(context.get(k) == task[k] for k in
        ('task_id','claim_id','worker_generation','lease_token')) and
        state.get('task',{}).get('task_id') == task['task_id'], 'ORIGINAL_CLAIM_BEFORE_EXECUTION')
    if state.get(MARKER) is not None:
        return dict(status='failed',summary='owned_leaf_prior_attempt_retained_no_recompute',
            details=dict(schema='owned_leaf_prior_attempt_reference_v2',
                state=deepcopy(state[MARKER]),automatic_retry=False,raw_error_exported=False),
            evidence_count=0)
    worker.config['current_task'] = task['task_id']
    worker._write_active_task_state(task,'RUNNING')
    worker._write_runtime_identity('task_running')
    try:
        return run(worker,task)
    except Exception as error:
        after = read_state(worker)
        return dict(status='failed',summary='owned_leaf_first_failure_retained',
            details=dict(schema='owned_leaf_first_failure_reference_v2',
                state=deepcopy(after.get(MARKER)),exception_class=type(error).__name__
                    if type(error).__name__ in ('ValueError','OSError','TimeoutError',
                        'TypeError','KeyError','AttributeError','RuntimeError') else 'OTHER',
                automatic_retry=False,raw_error_exported=False,
                financial_status='HELD_UNKNOWN_NOT_ZERO'),evidence_count=0)


def heartbeat_sample():
    from qf_d_storage import sampler
    qualified.module(native)
    qualified.module(sampler)
    return native.machine_resources()


def _state(worker, task, marker):
    contract.need(type(marker) is dict and len(contract.encoded(marker)) <= 8192,
                  'SMALL_CONTROL_STATE_ONLY')
    worker._write_active_task_state(task,'RUNNING_CHECKPOINT',**{MARKER:marker})


def _bound(worker, task, leaf):
    from qf_ft9_kernel_parent_r7 import qf_ft9_exact_r4_adapter_r2 as adapter
    from qf_d_storage import sampler
    for module in (sys.modules[__name__],contract,inputs,runner,transport,adapter,sampler):
        qualified.module(module)
    adapter.validate(task['params'])
    adapter.validate_actor_runtime(worker,task['params'])
    binding = runner.runtime_binding(leaf)
    contract.need(type(binding) is dict and binding['leaf_source_sha256'] ==
        leaf['sealed_source_sha256'] and type(binding.get('preparation')) is dict,
        'FIXED_RUNTIME_PREPARATION_SOURCE_MISSING')
    return binding


def _prepare(boundary, binding):
    """Only Source-selected static files, no task URL/command/config overlay."""
    for directory in binding['preparation']['directories']:
        boundary.mkdir(directory)
    for _, item, _ in boundary.inputs:
        with Path(item['path']).open('rb') as stream:
            raw = stream.read(item['bytes']+1)
        contract.need(len(raw) == item['bytes'] and
            hashlib.sha256(raw).hexdigest() == item['sha256'], 'STATIC_INPUT_COPY_IDENTITY')
        boundary.write_new('inputs\\futures\\'+PureWindowsPath(item['path']).name,raw)
    for row in binding['preparation']['static_source_files']:
        ref = row['source_ref']
        if boundary.leaf['source_revision']['schema'] == 'r25_owned_worker_daily_execution_contract_v1':
            from . import daily_catalog
            raw = daily_catalog.static_source_bytes(boundary.leaf, ref)
        else:
            raw = qualified._read(Path(__file__).absolute().parent/ref['path'],
                                  ref['bytes'],ref['sha256'])
        boundary.write_new(row['relative'],raw)
    boundary.write_config()
    return boundary.verify_retained()


def _request(task, leaf, binding, boundary, guard):
    from qf_deterministic_preengine import engine2_budget
    from qf_ft9_kernel_parent_r7 import model, original_verifier_model_r4
    qualified.module(model); qualified.module(original_verifier_model_r4)
    budget = engine2_budget(guard)
    route = deepcopy(binding['original_runtime_binding'])
    route['task_id'] = task['task_id']
    route['ready_sha256'] = leaf['profile_ref']['sha256']
    route['r19_cli_config_path'] = str(PureWindowsPath(boundary.namespace_path)/'native-cli-config.json')
    layout = deepcopy(binding['layout'])
    layout.update(user_data_path=boundary.namespace_path,
        data_path=str(PureWindowsPath(boundary.namespace_path)/'inputs'),
        strategies_path=str(PureWindowsPath(boundary.namespace_path)/'strategies'))
    route['layout'] = layout
    expected = original_verifier_model_r4.context(task,budget,route['ready_sha256'],
        contract.digest({'namespace':boundary.namespace_path,'leaf':leaf['sealed_source_sha256']}))
    config = json.loads(runner.fixed_config_bytes(leaf,boundary.namespace_path))
    config['runmode'] = 'backtest'  # Internal finite-plan input, absent in the public CLI file.
    spec = dict(mode=model.MODE,config=config,params=deepcopy(task['params']),
                runtime_binding=route,source_context=expected)
    return model.request(spec,task,expected)


def _document(host, leaf, raw, capture, process, identity, input_custody,
              range_qualification, output_custody, request_identity):
    import qf_ft9_received_cost_r1 as received
    # Original complete native trades, fees, slippage, signed funding and all
    # eight arithmetic checks. The parent is NOT a second owned verifier Job.
    qualified.module(received)
    params = host.task['params']
    structured,paired,bound,source = received.summary(raw,params,identity['context'],
        capture['execution_window_seconds'])
    receipt = dict(schema='owned_leaf_job_process_v2',
        **{k:host.task[k] for k in ('task_id','claim_id','worker_generation')},
        runtime_source_hash=host.worker._runtime_source_hash,
        params_sha256=contract.digest(params),request_sha256=request_identity['request_sha256'],
        stdout_bytes=len(process['stdout']),stdout_sha256=hashlib.sha256(process['stdout']).hexdigest(),
        stderr_bytes=process['stderr_bytes'],stderr_sha256=process['stderr_sha256'],
        raw_stderr_exported=False,input_fully_sent=True,pipe_threads_closed=True,
        returncode=process['returncode'],automatic_retry=False,refund=False,
        terminal_marker_committed=True,host_occupation=runner.host_claim_observation(host),
        job_exit=deepcopy(process['exit_receipt']),resource_policy=deepcopy(leaf['resource_policy']),
        actual_cpu_100ns=process['actual_cpu_100ns'],wall_ms=process['wall_ms'],
        cpu_rate=process['cpu_rate'],input_custody=input_custody,output_custody=output_custody,
        range_qualification=range_qualification,parent_projection_is_separate_verifier_job=False)
    return dict(schema='typed_FT9_received_result_v1',task_id=host.task['task_id'],
        node_id='local-01',status_ok=True,result_status='success',engine_started=True,
        research_only=True,external_fetch_allowed=False,timerange=params['timerange'],
        structured_backtest_result={k:v for k,v in structured.items() if k!='trade_cashflow_evidence'},
        D_FT9_kernel=dict(parent_execution_contract='owned-worker-job-fixed-leaf-v2',
            source_context=identity['context'],received_capsule=dict(bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest()),candidate_sha256=received.digest(paired),
            cashflow_sha256=received.digest(structured['trade_cashflow_evidence']),
            capture_identity={k:deepcopy(capture[k]) for k in ('stats_sha256','metadata_sha256',
                'runtime_identity','execution_window_seconds')},owned_leaf_process=receipt),
        formal_acceptance=False,economic_admission=False,execution_eligible=False,
        automatic_retry=False,refund=False,old_charge_released=False)


def _final_manifest(host, leaf, boundary, input_custody):
    """Complete last-cut inventory, bound by original canonical TaskResult.

    The manifest is a small control projection and never includes its own hash.
    Capsule and evidence have already been created and stored before this cut.
    """
    observed = boundary.verify_retained()
    columns = ['relative','directory','volume_serial','file_id','logical_bytes',
               'allocated_bytes','sha256']
    objects = []
    for row in observed['records']:
        contract.need(type(row) is dict and all(k in row for k in columns),
                      'FINAL_NAMESPACE_WHOLE_OBJECT_IDENTITY')
        objects.append([deepcopy(row[k]) for k in columns])
    value = dict(schema='owned_leaf_final_namespace_manifest_v2',
        **{k:host.task[k] for k in ('task_id','claim_id','worker_generation')},
        runtime_source_hash=host.worker._runtime_source_hash,
        params_sha256=contract.digest(host.task['params']),
        leaf_source_sha256=leaf['sealed_source_sha256'],
        namespace_path=boundary.namespace_path,observed_at=observed['observed_at'],
        files=observed['files'],directories=observed['directories'],
        logical_bytes=observed['logical_bytes'],allocated_bytes=observed['allocated_bytes'],
        input_custody_sha256=contract.digest(input_custody),
        cut='AFTER_BOTH_STORED_ACK_BEFORE_ORIGINAL_TASK_RESULT',
        object_columns=columns,objects=objects)
    contract.need(len(contract.encoded(value)) <= 4096,
                  'FINAL_NAMESPACE_CONTROL_BOUND_NO_TRUNCATION')
    return value


def _close_all(values, primary):
    """Attempt every original owner close; never replace the first failure."""
    first = primary
    for value in values:
        if value is None:
            continue
        try:
            value.close()
        except BaseException as failure:
            if first is None:
                first = failure
            else:
                first.add_note('OWNED_NATIVE_CLOSE_UNRESOLVED_PRIMARY_PRESERVED')
    if primary is None and first is not None:
        raise first


def run(worker, task):
    from qf_active_state_results import read_state
    from qf_deterministic_preengine import prepare_owned_leaf_v2_launch_guard
    from qf_ft9_kernel_parent_r7 import model
    leaf = contract.validate_task_data(task)
    binding = _bound(worker,task,leaf)
    state = read_state(worker)
    prior = state.get(MARKER)
    contract.need(prior is None, 'PRIOR_ATTEMPT_RETAINED_NO_AUTOMATIC_RECOMPUTE')
    guard = prepare_owned_leaf_v2_launch_guard(worker,task)
    host, boundary, process = None, None, None
    marker = dict(schema=MARKER,state='INTENT_OCCUPIED',attempt_id=leaf['attempt_id'],
        leaf_source_sha256=leaf['sealed_source_sha256'],namespace=None,
        capsule=None,result=None,automatic_retry=False,old_charge_released=False)
    _state(worker,task,marker)
    try:
        host = runner._HostOccupation(worker,task,leaf,guard)
        boundary = native.NativeBoundary(leaf,guard,host_occupation=host)
        held = boundary.hold_inputs()
        qualification = inputs.qualify(boundary)
        boundary.create_namespace()
        marker.update(state='STARTED',namespace=boundary.namespace_path)
        _state(worker,task,marker)
        _prepare(boundary,binding)
        request,request_identity = _request(task,leaf,binding,boundary,guard)
        process = runner.run_job(host,boundary,request)
        outcome = model.output(process['stdout'],process['returncode'],request_identity,
                               process['execution_window_seconds'])
        contract.need(outcome['state'] == 'CAPTURE_RETURNED', 'ACTUAL_FT9_CHILD_REFUSED')
        raw,capture = outcome['capsule'],outcome['capture']
        producer = runner._OwnedCapture(host,process['_producer_scope'],'capsule',raw,
                                        boundary.namespace_path,process['exit_receipt'])
        boundary._write_owned_result('capsule',raw,producer)
        marker.update(state='CAPTURE_RETURNED',capsule=dict(bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest()))
        _state(worker,task,marker)
        document = _document(host,leaf,raw,capture,process,request_identity,held,
            qualification,boundary.verify_retained(),request_identity)
        report = contract.encoded(document)
        contract.need(0 < len(report) <= 256*1024, 'RESULT_DOCUMENT_BOUND')
        producer = runner._OwnedCapture(host,process['_producer_scope'],'evidence',report,
                                        boundary.namespace_path,process['exit_receipt'])
        boundary._write_owned_result('evidence',report,producer)
        marker.update(state='COMMITTING',result=dict(bytes=len(report),
            sha256=hashlib.sha256(report).hexdigest()))
        _state(worker,task,marker)
        boundary.verify_retained()
        receipts = {'capsule':transport.upload(host,str(PureWindowsPath(boundary.namespace_path)/
                'capsule.evidence'),raw,transport.CAPSULE_TYPE),
            'result':transport.upload(host,str(PureWindowsPath(boundary.namespace_path)/
                'result.evidence'),report,'freqtrade_min_backtest')}
        marker['state'] = 'EVIDENCE_STORED_NOT_BUSINESS_COMMITTED'
        _state(worker,task,marker)
        final_manifest = _final_manifest(host,leaf,boundary,held)
        details = dict(schema='typed_FT9_evidence_reference_return_r1',
            task_id=task['task_id'],result_status='success',status_ok=True,
            engine_started=True,research_only=True,capsule=deepcopy(marker['capsule']),
            result_evidence=deepcopy(marker['result']),uploads=receipts,
            parent_execution_contract='owned-worker-job-fixed-leaf-v2',
            final_owned_manifest=final_manifest,
            bounded_failure=False,retained=True,queued=False,
            financial_status='OBSERVED_NOT_ECONOMIC_ACCEPTED',
            raw_error_exported=False,economic_outcome=False,execution_eligible=False,
            refund=False,automatic_retry=False,old_charge_released=False)
        contract.need(len(contract.encoded(details)) <= 7168,
                      'SMALL_ORIGINAL_RESULT_REFERENCE_NO_TRUNCATION')
        return dict(status='success',summary='FT2026.9_complete_cost_source_evidence_stored',
            details=details,evidence_count=2)
    except BaseException as primary:
        marker['state'] = 'HELD_FIRST_FAILURE_NO_RECOMPUTE'
        marker['engine_process_started'] = host is not None and host.engine_process_started
        marker['native_backtest_started'] = None
        try:
            _state(worker,task,marker)
        except BaseException:
            primary.add_note('OWNED_CONTROL_STATE_WRITE_UNCONFIRMED_ORIGINAL_ARTIFACTS_RETAINED')
        raise
    finally:
        _close_all((boundary,host),sys.exc_info()[1])


def dispatch(worker,task):
    from . import daily_catalog
    token=daily_catalog.enter_task(worker,task)
    try:
        return _dispatch_bound(worker,task)
    finally:
        daily_catalog.exit_task(token)
