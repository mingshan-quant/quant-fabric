"""One source-fixed engineering Job canary. Never a research grant or shell."""
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import PureWindowsPath
import subprocess
import sys
import threading
import time
from . import contract,native,qualified,runner,transport

CASE='owned-D-interpreter-job-v1'
READBACK='deterministic_preengine_owned_interpreter_probe_readback_v1'
POLICY={'Main_scope_ref': {'bytes': 3317, 'path': 'MAIN_FIXED_D_INTERPRETER_JOB_CANARY_SOURCE_DECISION_R2.json', 'sha256': '33b3e4bd3f18892c19e965f67c819d581d4f6ed7482d83d62c415e5b926746a4'}, 'executable_bytes': 262144, 'executable_sha256': 'da39450b4e33ae80583f197b1654bb7e0d5298c7f29ffd2161ac1ad557c7f0c6', 'resource_policy': {'business_D_writes': False, 'cpu': {'max_cpu_100ns': 100000000, 'max_wall_ms': 20000, 'policy': 'WINDOWS_JOB_HARD_RATE_PLUS_MEASURED_USER_KERNEL_TIME', 'rate_permyriad': 1250, 'sampling_interval_ms': 20}, 'job_active_process_limit': 2, 'ram_peak_bytes': 2147483648, 'research_authority': False, 'schema': 'owned_interpreter_probe_resources_v2'}, 'schema': 'owned_D_interpreter_canary_Source_policy_v1', 'task_id': 'worker-startup-owned-D-interpreter-job-v1-20261020-r1', 'source_ref': {'path': '11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/owned_D_interpreter_canary_Source_policy_r2.json', 'bytes': 887, 'sha256': '653ccf59a185d04a04d6dbe4a1f7461d7c842d4554fa29eddbdf377ab63eee92'}}
MARKER='owned_interpreter_probe_execution_v1'
MAIN_SOURCE_REF={'path':'MAIN_FIXED_D_INTERPRETER_JOB_CANARY_SOURCE_DECISION_R2.json',
    'bytes':3317,'sha256':'33b3e4bd3f18892c19e965f67c819d581d4f6ed7482d83d62c415e5b926746a4'}
EXECUTABLE=r'D:\quant-fabric\freqtrade-candidates\2026.9-e31076b6e307a26c14a7-onsite-001\.venv\Scripts\python.exe'
PROGRAM="import json,os,sys,time;print(json.dumps({'schema':'owned_D_interpreter_canary_v1','pid':os.getpid(),'ppid':os.getppid(),'executable':sys.executable,'prefix':sys.prefix,'base_prefix':sys.base_prefix},sort_keys=True),flush=True);time.sleep(0.25)"


def _error_class(error):
    name=type(error).__name__
    return name if name in ('ValueError','OSError','TimeoutError','TypeError','KeyError',
        'AttributeError','RuntimeError','PermissionError','FileNotFoundError')else'OTHER'


def _error_code(error):
    # Only literal producer predicates may leave the process, never raw errors.
    value=str(error)
    allowed={'job_assignment_failed','primary_thread_resume_unconfirmed',
        'job_handle_unavailable','job_limit_configuration_failed',
        'engine2_launch_guard_changed','resource_usage_not_captured_before_close',
        'r19_owned_leaf_v2:CANARY_JOB_MEASUREMENT_UNKNOWN',
        'r19_owned_leaf_v2:CANARY_BUDGET_OR_PIPE_BOUND',
        'r19_owned_leaf_v2:JOB_CPU_HARD_RATE_SET',
        'r19_owned_leaf_v2:JOB_CPU_HARD_RATE_NATIVE_READBACK'}
    return value if value in allowed else'UNEXPORTED_FIRST_ERROR'


def selected_params(params):
    return type(params)is dict and params.get('qualification_case')==CASE


def selected(task):
    return type(task)is dict and task.get('task_type')=='worker_startup_governance_check'and selected_params(task.get('params'))


def validate_task_data(task):
    contract.need(selected(task)and task.get('target_node')=='local-01'and
        type(POLICY)is dict,'EXPLICIT_CANARY_SOURCE_POLICY_MISSING')
    contract.need(set(POLICY)=={'schema','source_ref','Main_scope_ref','task_id',
        'executable_bytes','executable_sha256','resource_policy'}and
        POLICY['schema']=='owned_D_interpreter_canary_Source_policy_v1'and
        POLICY['Main_scope_ref']==MAIN_SOURCE_REF and task['task_id']==POLICY['task_id'],
        'CANARY_FIXED_SOURCE_AND_TASK')
    contract.source_ref(POLICY['source_ref'])
    contract.need(type(POLICY['executable_bytes'])is int and
        0<POLICY['executable_bytes']<=128*1024**2 and
        type(POLICY['executable_sha256'])is str and
        contract.SHA.fullmatch(POLICY['executable_sha256'])is not None,
        'CANARY_EXACT_EXECUTABLE_SOURCE_IDENTITY_MISSING')
    contract.need(set(task['params'])=={'qualification_case','owned_interpreter_probe_grant_receipt'},
        'CANARY_CLOSED_PARAMETERS_NO_ARGV_OR_RESEARCH_SCOPE')
    receipt=task['params'].get('owned_interpreter_probe_grant_receipt')
    contract.need(type(receipt)is dict and set(receipt)=={'path','sha256'}and
        type(receipt['path'])is str and 0<len(receipt['path'])<=512 and
        type(receipt['sha256'])is str and contract.SHA.fullmatch(receipt['sha256'])is not None,
        'EXPLICIT_ORIGINAL_SIGNED_ENGINEERING_GRANT_RECEIPT_REQUIRED')
    _limits(POLICY)
    return deepcopy(POLICY)


def _limits(policy):
    value=policy['resource_policy'];cpu=value.get('cpu')if type(value)is dict else None
    contract.need(type(value)is dict and set(value)=={'schema','ram_peak_bytes',
        'job_active_process_limit','business_D_writes','research_authority','cpu'}and
        value.get('schema')=='owned_interpreter_probe_resources_v2'
        and type(value.get('ram_peak_bytes'))is int and 0<value['ram_peak_bytes']<=2*1024**3
        and type(value.get('job_active_process_limit'))is int and value['job_active_process_limit']==2
        and value.get('business_D_writes')is False and value.get('research_authority')is False
        and type(cpu)is dict and set(cpu)=={'policy','rate_permyriad','max_cpu_100ns',
            'max_wall_ms','sampling_interval_ms'}and
        cpu.get('policy')=='WINDOWS_JOB_HARD_RATE_PLUS_MEASURED_USER_KERNEL_TIME'
        and all(type(cpu.get(k))is int for k in('rate_permyriad','max_cpu_100ns','max_wall_ms','sampling_interval_ms'))
        and 0<cpu['rate_permyriad']<=10000 and 0<cpu['max_cpu_100ns']<=100000000
        and 0<cpu['max_wall_ms']<=20000 and 1<=cpu['sampling_interval_ms']<=20,
        'CANARY_FINITE_ENGINEERING_LIMITS_ONLY')
    return value


class _Custody:
    def __init__(self,worker,task):
        self.worker,self.task,self.policy=worker,deepcopy(task),validate_task_data(task)
        self.budget,self.monotonic_expiry,self.checked=None,None,None
        self.refresh()

    def current(self):
        from qf_active_state_results import read_state
        state=read_state(self.worker);actual=state.get('task')or{}
        context=self.worker._claim_context_for_task(self.task['task_id'])
        contract.need(state.get('phase')in('CLAIMED','RUNNING','RUNNING_CHECKPOINT')and
            self.worker.config.get('current_task')==self.task['task_id']and
            actual==self.task and all(context.get(k)==self.task[k]for k in
            ('task_id','claim_id','worker_generation','lease_token'))and
            self.worker._runtime_instance_id==self.task['worker_generation']and
            self.worker._instance_lock_handle is not None and not self.worker._instance_lock_handle.closed,
            'CANARY_ACTUAL_ORIGINAL_CLAIM_CUSTODY')

    def refresh(self):
        self.current();worker,task=self.worker,self.task
        from qf_d_storage import sampler
        for module in(native,sampler,sys.modules[__name__]):qualified.module(module)
        sample=native.machine_resources()
        payload=dict(node_id=worker.node_id,current_task=task['task_id'],
            current_claim_id=task['claim_id'],lease_token=task['lease_token'],
            worker_generation=worker._runtime_instance_id,runtime_instance_id=worker._runtime_instance_id,
            runtime_source_hash=worker._runtime_source_hash,params_sha256=contract.digest(task['params']),
            execution_contract_version=CASE,leaf_source_sha256=self.policy['source_ref']['sha256'],
            owned_leaf_native_sample=sample)
        reply=transport.readback(worker,payload)
        fields={'schema','allowed','new_lease','new_grant','canonical_write','task_id','claim_id',
            'worker_generation','runtime_source_hash','params_sha256','grant','checked_at',
            'lease_expires_at','API_loaded_source_sha256','resource_reader_source_sha256',
            'Main_scope_ref','leaf_source_sha256','resource_policy','input_custody_required',
            'namespace_custody_required','legacy_obligations_ref','engine_limits','canonical_claim_lease_expires_at'}
        fields.add('canonical_runtime_pid')
        contract.need(type(reply)is dict and set(reply)==fields and reply['schema']==READBACK
            and reply['allowed']is True and all(reply[k]is False for k in
                ('new_lease','new_grant','canonical_write'))and
            all(reply[k]==task[k]for k in('task_id','claim_id','worker_generation'))and
            reply['runtime_source_hash']==worker._runtime_source_hash and
            reply['params_sha256']==contract.digest(task['params'])and
            reply['grant']==task['params'].get('owned_interpreter_probe_grant_receipt')and
            reply['API_loaded_source_sha256']==contract.ROOT_V2_API_SOURCE_SHA256 and
            reply['resource_reader_source_sha256']==contract.ROOT_V2_RESOURCE_READER_SOURCE_SHA256 and
            reply['Main_scope_ref']==MAIN_SOURCE_REF and
            reply['leaf_source_sha256']==self.policy['source_ref']['sha256']and
            contract.encoded(reply['resource_policy'])==contract.encoded(_limits(self.policy))and
            reply['input_custody_required']is True and reply['namespace_custody_required']is False,
            'CANARY_ROOT_EXPLICIT_ENGINEERING_READBACK')
        contract.need(type(reply['canonical_runtime_pid']) is int and
            reply['canonical_runtime_pid']==os.getpid(),'CANARY_SIGNED_CANONICAL_RUNTIME_PID')
        contract.source_ref(reply['legacy_obligations_ref'])
        now=datetime.now(timezone.utc);parse=lambda value:datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)
        checked,expiry=parse(reply['checked_at']),parse(reply['lease_expires_at'])
        contract.need(0<=(now-checked).total_seconds()<=5 and expiry>now and
            expiry==parse(reply['canonical_claim_lease_expires_at']), 'CANARY_FRESH_CANONICAL_LEASE')
        budget=reply['engine_limits']
        required={'schema_version','task_id','claim_id','worker_generation','runtime_source_hash',
            'params_sha256','grant','checked_at','expires_at','ram_peak_bytes','compute_slot_limit',
            'job_compute_slots','helper_process_limit','job_active_process_limit','memory_accounting',
            'leaf_source_sha256','resource_policy'}
        required.add('canonical_runtime_pid')
        contract.need(type(budget.get('canonical_runtime_pid')) is int and
            budget['canonical_runtime_pid']==reply['canonical_runtime_pid'],
            'CANARY_SIGNED_RUNTIME_PID_BUDGET')
        contract.need(type(budget)is dict and set(budget)==required and budget['schema_version']==
            'deterministic_engine_limits_v4_owned_leaf'and all(budget[k]==reply[k]for k in
            ('task_id','claim_id','worker_generation','runtime_source_hash','params_sha256','grant','checked_at',
             'leaf_source_sha256'))and contract.encoded(budget['resource_policy'])==contract.encoded(reply['resource_policy'])and budget['expires_at']==reply['lease_expires_at']and
            all(type(budget[k])is int for k in('ram_peak_bytes','compute_slot_limit','job_compute_slots',
                'helper_process_limit','job_active_process_limit'))and budget['ram_peak_bytes']==
            self.policy['resource_policy']['ram_peak_bytes']and budget['compute_slot_limit']==2 and
            budget['job_compute_slots']==2 and budget['helper_process_limit']==0 and
            budget['job_active_process_limit']==2 and budget['memory_accounting']=='windows_job_committed_bytes',
            'CANARY_SEALED_V3_ENGINEERING_BUDGET')
        if self.budget is not None:
            for key in required-{'checked_at','expires_at'}:
                contract.need(contract.encoded(self.budget[key])==contract.encoded(budget[key]),
                              'CANARY_BUDGET_NOT_REPLACED')
        self.budget=deepcopy(budget);self.checked=time.monotonic()
        self.monotonic_expiry=time.monotonic()+(expiry-now).total_seconds()

    def __call__(self):
        self.current()
        if time.monotonic()-self.checked>=2:self.refresh()
        contract.need(time.monotonic()<self.monotonic_expiry,'CANARY_ACTUAL_LEASE_EXPIRED')
        return True


def _hold_executable(policy,guard):
    backend=native._NativeHandles();handles=[]
    try:
        handle=backend.open_volume('D:');handles.append(handle);volume=backend.volume(handle)
        for index,part in enumerate(PureWindowsPath(EXECUTABLE).parts[1:]):
            guard();handle=backend.open_child(handle,part);handles.append(handle)
            info=native._checked(backend,handle,volume,
                directory=index<len(PureWindowsPath(EXECUTABLE).parts)-2)
        contract.need(info['logical_bytes']==policy['executable_bytes']and
            backend.file_hash(handle,info['logical_bytes'])==policy['executable_sha256'],
            'CANARY_HELD_EXECUTABLE_WHOLE_IDENTITY')
        return backend,handles,info
    except BaseException as primary:
        unresolved=[]
        for handle in reversed(handles):
            try:backend.close(handle)
            except BaseException:
                unresolved.append(handle)
                primary.add_note('CANARY_EXE_CLOSE_UNRESOLVED_PRIMARY_PRESERVED')
        if unresolved:primary._qf_unresolved_executable_cleanup=(backend,tuple(unresolved))
        raise


def _public_native_chain(public,snapshots):
    """At most two actually observed Job members; no assumed launcher role."""
    for index,snapshot in enumerate(snapshots):
        members=snapshot['members'];by_pid={m['pid']:m for m in members}
        if public['pid'] not in by_pid:continue
        first=by_pid[public['pid']]
        if first['parent_pid']!=public['ppid']:continue
        chain=[];current=first
        for _ in range(2):
            if current['pid']in[m['pid']for m in chain]:break
            chain.append(deepcopy(current))
            if current['pid']==snapshot['root_pid']:
                return dict(schema='owned_interpreter_observed_same_Job_native_chain_v2',
                    snapshot_index=index,root_pid=snapshot['root_pid'],
                    payload_pid=public['pid'],members=chain,
                    membership_query='ProcessScope._read_registered_job:IsProcessInJob',
                    ancestry_query='NtQueryInformationProcess:ProcessBasicInformation',
                    maximum_observed_chain_members=2,role_of_second_process_assumed=False)
            current=by_pid.get(current['parent_pid'])
            if current is None:break
    contract.need(False,'CANARY_NATIVE_MEMBER_BOUNDED_ANCESTRY_REQUIRED')


def dispatch(worker,task):
    """One original claim, at most one local attempt, no automatic rerun."""
    from qf_active_state_results import read_state
    validate_task_data(task)
    qualified.module(sys.modules[__name__])
    qualified.module(sys.modules[type(worker).__module__])
    before=read_state(worker);context=worker._claim_context_for_task(task['task_id'])
    contract.need(before.get('task')==task and all(context.get(k)==task[k]for k in
        ('task_id','claim_id','worker_generation','lease_token')),'CANARY_ORIGINAL_CLAIM_BEFORE_EXECUTION')
    if before.get(MARKER)is not None:
        prior=before[MARKER]
        contract.need(type(prior)is dict and prior.get('task_id')==task['task_id']and
            prior.get('claim_id')==task['claim_id']and prior.get('worker_generation')==task['worker_generation']and
            prior.get('params_sha256')==contract.digest(task['params']),
            'CANARY_PRIOR_ATTEMPT_SAME_CLAIM')
        if prior.get('phase')=='COMMITTING'and type(prior.get('result'))is dict:
            contract.need(contract.digest(prior['result'])==prior.get('result_sha256')and
                len(contract.encoded(prior))<=8192,'CANARY_DURABLE_SMALL_RESULT_IDENTITY')
            return deepcopy(prior['result'])
        return dict(status='failed',summary='fixed_D_interpreter_prior_attempt_retained',
            details=dict(schema='owned_interpreter_probe_prior_attempt_v1',
                attempt=deepcopy(before[MARKER]),automatic_retry=False,
                research_run=False,old_charge_released=False),evidence_count=0)
    marker=dict(schema='owned_interpreter_probe_attempt_v1',phase='STARTED',
        task_id=task['task_id'],claim_id=task['claim_id'],worker_generation=task['worker_generation'],
        params_sha256=contract.digest(task['params']),automatic_retry=False)
    worker.config['current_task']=task['task_id']
    worker._write_active_task_state(task,'RUNNING_CHECKPOINT',**{MARKER:marker})
    try:
        result=_run(worker,task)
    except Exception as error:
        worker._owned_probe_primary_failure=error
        if hasattr(error,'_qf_unresolved_executable_cleanup'):
            worker._owned_probe_unresolved=error._qf_unresolved_executable_cleanup
        result=dict(status='failed',summary='fixed_D_interpreter_first_failure_retained',
            details=dict(schema='owned_interpreter_probe_first_failure_v1',
                first_failure_class=_error_class(error),first_failure_code=_error_code(error),automatic_retry=False,
                research_run=False,old_charge_released=False),evidence_count=0)
    marker.update(phase='COMMITTING',result_sha256=contract.digest(result),result=deepcopy(result))
    contract.need(len(contract.encoded(marker))<=8192,'CANARY_COMPLETE_SMALL_MARKER_NO_TRUNCATION')
    worker._write_active_task_state(task,'COMMITTING',**{MARKER:marker})
    return result


def _run(worker,task):
    from qf_deterministic_preengine import _engine2_guard
    from qf_typed_engine_r1 import process_scope
    policy=validate_task_data(task)
    for module in(sys.modules[__name__],runner,process_scope,sys.modules[type(worker).__module__]):qualified.module(module)
    contract.need(os.name=='nt','CANARY_WINDOWS_ONLY')
    custody=_Custody(worker,task);guard=_engine2_guard(custody,custody.budget)
    backend,handles,identity=_hold_executable(policy,guard)
    scope,threads,outputs,first,started=None,[],{},None,time.monotonic()
    code,rate,exit_receipt,snapshots,worker_identity,host_identity=None,None,None,[],None,None
    unresolved=[]
    try:
        scope=process_scope.ProcessScope(engine2_guard=guard)
        runner._system_sid(scope.kernel)
        worker_identity=runner._native_process(scope.kernel,os.getpid())
        host_identity=runner._native_process(scope.kernel,worker_identity['parent_pid'])
        sample=native.machine_resources()
        rate=runner._set_cpu(scope,policy['resource_policy']['cpu'],sample['active_logical_cores'])
        environment={k:os.environ[k]for k in('SystemRoot','WINDIR','PATH','PATHEXT','COMSPEC')if k in os.environ}
        environment['PYTHONDONTWRITEBYTECODE']='1'
        process=scope.launch([EXECUTABLE,'-I','-B','-S','-c',PROGRAM],cwd=str(PureWindowsPath(EXECUTABLE).parent),
            env=environment,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,before_launch=guard)
        for key,stream in(('stdout',process.stdout),('stderr',process.stderr)):
            thread=threading.Thread(target=runner._drain,args=(stream,4096,outputs,key),daemon=True)
            thread.start();threads.append(thread)
        while process.poll()is None:
            guard();usage=scope.sample_usage()
            contract.need(usage['status']=='MEASURED','CANARY_JOB_MEASUREMENT_UNKNOWN')
            contract.need(type(usage.get('total_processes'))is int and usage['total_processes']<=2,
                'CANARY_TOTAL_PROCESS_BUDGET_EXCEEDED')
            limits,members=scope._read_registered_job()
            native_members=[]
            for member in members:
                actual=runner._native_process(scope.kernel,member['pid'])
                contract.need(all(actual[k]==member[k]for k in('pid','birth_100ns','image_path')),
                    'CANARY_SAME_NATIVE_MEMBER_IDENTITY_CHANGED')
                native_members.append(actual)
            observation=dict(schema='owned_interpreter_native_Job_members_v2',
                root_pid=scope.proc.pid,active_process_limit=limits['active_process_limit'],
                total_processes=usage['total_processes'],active_processes=usage['active_processes'],
                members=native_members)
            if not snapshots or observation!=snapshots[-1]:
                contract.need(len(snapshots)<8,'CANARY_NATIVE_OBSERVATION_BOUND')
                snapshots.append(observation)
            contract.need(usage['total_cpu_100ns']<=policy['resource_policy']['cpu']['max_cpu_100ns']and
                (time.monotonic()-started)*1000<=policy['resource_policy']['cpu']['max_wall_ms']and
                not any(key.endswith('_error')for key in outputs),'CANARY_BUDGET_OR_PIPE_BOUND')
            time.sleep(.01)
        code=process.returncode
    except BaseException as error:
        first=error
    finally:
        if scope is not None:
            try:exit_receipt=scope.finish(include_usage=True)
            except BaseException as error:
                if type(getattr(scope,'exit_receipt',None))is dict:
                    exit_receipt=deepcopy(scope.exit_receipt)
                if first is None:first=error
                else:first.add_note('CANARY_JOB_CLOSE_UNRESOLVED')
        for thread in threads:thread.join(2)
        for handle in reversed(handles):
            try:backend.close(handle)
            except BaseException as error:
                unresolved.append(handle)
                if first is None:first=error
                else:first.add_note('CANARY_EXE_CLOSE_UNRESOLVED')
        if unresolved:worker._owned_probe_unresolved=(backend,tuple(unresolved))
    if first is not None and not isinstance(first,Exception):raise first
    if first is not None:worker._owned_probe_primary_failure=first
    usage=exit_receipt.get('resource_usage')if type(exit_receipt)is dict else None
    public_identity,native_chain=None,None
    if first is None:
        try:
            public_identity=json.loads(outputs.get('stdout',b''))
            contract.need(type(public_identity)is dict and set(public_identity)==
                {'schema','pid','ppid','executable','prefix','base_prefix'}and
                public_identity['schema']=='owned_D_interpreter_canary_v1'and
                type(public_identity['pid'])is int and public_identity['pid']>0 and
                type(public_identity['ppid'])is int and public_identity['ppid']>0 and
                type(public_identity['executable'])is str and
                PureWindowsPath(public_identity['executable'])==PureWindowsPath(EXECUTABLE)and
                all(type(public_identity[k])is str and 0<len(public_identity[k])<=1024
                    for k in ('prefix','base_prefix')),'CANARY_FIXED_PUBLIC_IDENTITY')
            native_chain=_public_native_chain(public_identity,snapshots)
        except Exception as error:
            first=error;worker._owned_probe_primary_failure=error
    ok=(first is None and code==0 and not any(t.is_alive()for t in threads)and
        not any(key.endswith('_error')for key in outputs)and
        type(usage)is dict and usage.get('status')=='MEASURED'and
        usage['peak_job_commit_bytes']<=policy['resource_policy']['ram_peak_bytes']and
        usage['total_cpu_100ns']<=policy['resource_policy']['cpu']['max_cpu_100ns']and
        usage['active_processes']==0 and type(usage['total_processes'])is int and 1<=usage['total_processes']<=2 and
        (time.monotonic()-started)*1000<=policy['resource_policy']['cpu']['max_wall_ms']and
        exit_receipt.get('tree_exit_confirmed')is True and exit_receipt.get('close_succeeded')is True)
    value=dict(schema='owned_D_interpreter_job_canary_receipt_v1',
        **{k:task[k]for k in('task_id','claim_id','worker_generation')},
        runtime_source_hash=worker._runtime_source_hash,params_sha256=contract.digest(task['params']),
        scope='ENGINEERING_CANARY_NO_RESEARCH_GRANT',status_ok=bool(ok),returncode=code,
        first_failure_class=None if first is None else _error_class(first),
        first_failure_code=None if first is None else _error_code(first),
        fixed_executable=EXECUTABLE,held_executable_identity=identity,
        original_SYSTEM_worker_identity=worker_identity,original_parent_identity=host_identity,
        native_job_snapshots=snapshots,public_to_root_native_chain=native_chain,
        job_exit=exit_receipt,cpu_rate=rate,
        wall_ms=round((time.monotonic()-started)*1000,3),
        stdout_bytes=len(outputs.get('stdout',b'')),stdout_sha256=hashlib.sha256(outputs.get('stdout',b'')).hexdigest(),
        stderr_bytes=len(outputs.get('stderr',b'')),stderr_sha256=hashlib.sha256(outputs.get('stderr',b'')).hexdigest(),
        raw_stderr_exported=False,research_run=False,automatic_retry=False,
        unresolved_executable_handle_count=len(unresolved),
        process_limit_increased=False,old_charge_released=False)
    if ok:value['public_interpreter_identity']=public_identity
    contract.need(len(contract.encoded(value))<=7168,'CANARY_CONTROL_BOUND_NO_TRUNCATION')
    return dict(status='success'if ok else'failed',summary='fixed_D_interpreter_Job_canary',
                details=value,evidence_count=0)
