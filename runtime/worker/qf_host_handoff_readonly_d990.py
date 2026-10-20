"""Fixed d990 readonly archaeology; no control, registration, cleanup or retry."""
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time
import qf_host_handoff as h
import qf_system_executable_custody as system_executable

CONTRACT = 'worker_host_handoff_readonly_d990_v1'
NONCE = 'd9902ff3d0b4448294bc7956e601857f'
TASK = 'qf-host-handoff-' + NONCE + '-readonly-r1'
ADMIT_UNTIL = 1792436477
INTENT_SHA = 'de51e3fcaff599c362b461a8c125579eaa752bb4acb7dd0b25526d783493b976'
SOURCE = 'b35ee9495b1bd1ec81ffcdb8942f0268065b970090ac6baadb2c2edd1b4ec7c3'
PACKAGE_HASH = 'aad1ce491ddbf70f79024b31f7f33b851ef152b06664aa43d3f0650e35404927'
HELPER_SHA = '4736f3c23677766cb73545333afe87bd06421c5b19e190beb6303f060a3f1795'
GENERATION = 'f297febbe9d9497dad94550a37853127'
PREPARE_CLAIM = '2d803760165e499abe08befa1e79f0d5'
CANARY_CLAIM = '7aaf1a86f2a647a081a35d38777352d5'
EVENT_NAMES = ('prep_ack', 'prep_settled', 'canary_request', 'canary_ack', 'canary_settled')
# Admission expiry never becomes a new control deadline: this module only reads.
ERROR_CODES = frozenset(('D_required_canary_route_not_qualified', 'Host_exact_argv_required', 'Host_parent_required', 'Host_release_path_required', 'NATIVE_OR_STORAGE_ERROR', 'READY_helper_dead_or_PID_reused', 'READY_not_live', 'READY_or_admission_expired', 'READY_timeout_no_canary_authority', 'SYSTEM_control_access_required', 'SYSTEM_required', 'UNCLASSIFIED_FIXED_OPERATION_ERROR', 'active_identity', 'active_owner_changed', 'active_pointer_not_this_package', 'active_schema', 'actual_successor_package_not_relabelled177', 'another_or_replayed_intent', 'binding_changed_before_effect', 'canary_arm_aborted', 'canary_arm_timeout_no_exit', 'canary_expired', 'canary_expired_before_arm_return', 'canary_request_binding', 'canary_request_schema', 'canary_scope', 'clock_rollback', 'completed_cleanup_exact_claim_required', 'completed_cleanup_registration_not_absent', 'controls_not_restored', 'create_readback', 'custody_fixed_source', 'custody_fixed_source_or_executable', 'custody_loaded_class', 'custody_loaded_definition', 'custody_loaded_module_path', 'd990_active_shape', 'd990_bookend_changed', 'd990_canary_claim', 'd990_claim_changed', 'd990_diagnostic_bound', 'd990_event_identity', 'd990_first_failure_shape', 'd990_heartbeat_identity', 'd990_helper_shape', 'd990_intent_identity', 'd990_module_path', 'd990_module_source', 'd990_native_shape', 'd990_phase_chain', 'd990_phase_identity', 'd990_phase_type', 'd990_readonly_contract', 'd990_registration_shape', 'd990_time_bound', 'disable_admission_expired', 'disable_phase', 'disable_readback', 'duplicate_key', 'event_binding', 'event_claim', 'event_claim_changed', 'event_payload_hash', 'event_replay_changed', 'event_schema', 'event_status', 'existing_activation_requires_reconciliation', 'exit_binding_changed', 'exit_deadline_passed_during_checks', 'exit_intent_binding', 'exit_not_authorized', 'file_info_unproven', 'file_object_not_plain', 'fixed_PowerShell_operation_deadline', 'fixed_event', 'fixed_interpreter_path', 'fixed_maintenance_contract', 'fixed_native_local01', 'fixed_native_operation', 'fixed_reconciliation_contract', 'fixed_startup_dependency_hash', 'fixed_startup_dependency_manifest', 'fixed_startup_dependency_preloaded', 'fixed_startup_error_class_identity', 'fixed_startup_isolation_required', 'fixed_task_ids', 'foreign_marker_recovery_hold', 'helper_changed', 'helper_dead_before_exit', 'helper_not_live', 'helper_pid', 'helper_process_binding', 'helper_source_drift', 'immutable_conflict', 'immutable_publish_unknown', 'immutable_readback_flush', 'independent_READY_not_proven', 'installed_source_nonunique', 'intent_bound', 'intent_id', 'intent_required', 'intent_schema', 'intent_scope', 'interpreter_bound', 'interpreter_drift', 'interpreter_launcher_binding', 'interpreter_mapping_schema', 'job_status_unproven', 'journal_CAS', 'journal_binding', 'journal_bound', 'journal_chain', 'journal_gap', 'journal_intent_conflict', 'journal_sequence', 'launcher_bound', 'live_helper_source_changed', 'marker_admission_expired', 'marker_preexists', 'marker_publish_flush', 'marker_publish_unknown', 'mutex_create', 'native_READY_schema', 'native_Windows_required', 'native_binding', 'native_file_open', 'native_file_read', 'native_handle_close', 'native_process_owner', 'native_read_bound', 'native_read_drift', 'new_Host_object', 'new_Host_target', 'new_Worker_exact_argv', 'new_Worker_interpreter_mapping', 'new_runtime_identity', 'new_runtime_stale', 'new_runtime_stale_after_checks', 'new_task_binding', 'no_prepared_intent', 'old_Host', 'old_Host_source_not_qualified_same_body', 'one_canary_no_replay', 'one_recovery_instance_required', 'open_changed', 'origin_chain_image', 'original_ACK_required', 'original_Host_chain_unproven', 'original_Worker_exact_argv', 'original_canary_claim_not_current', 'original_claim_identity', 'original_claim_required', 'original_enabled_required', 'original_outbox_pending', 'original_task_contract', 'original_worker_owner', 'orphan_child_preserved_no_kill', 'owned_bytes_changed', 'owned_delete_readback', 'owned_delete_unknown', 'owned_object_changed', 'phase_journal_bound', 'phase_required_before_effect', 'physical_interpreter_mapping', 'physical_interpreter_paths_required', 'preexisting_marker', 'preparation_not_READY_and_settled', 'preparation_not_settled', 'preparation_outbox_pending', 'preparation_task_identity', 'private_control_ACL_required', 'process_argv_bound', 'process_argv_unknown', 'process_cycle', 'process_id', 'process_owner_unknown', 'publish_admission_expired', 'published_object_changed', 'read_bound', 'read_changed', 'readonly_diagnostic_claim_changed', 'readonly_diagnostic_package_identity', 'readonly_native_operation', 'reconciliation_attempt_bound', 'reconciliation_controls_untouched', 'reconciliation_no_new_deadline', 'reconciliation_original_package', 'reconciliation_pre_control_only', 'reconciliation_task_identity', 'recovery_activation_drift', 'recovery_bound', 'register_not_fresh', 'registration_instance_bound', 'registration_mutex_timeout', 'registration_observation_binding', 'registration_observation_inconsistent', 'registration_outcome_unknown', 'rename_ABI', 'reparse_path', 'replace_readback', 'replace_unknown', 'restore_phase', 'restore_readback', 'retire_phase', 'retirement_outcome_unknown', 'retirement_unconfirmed', 'scheduled_action_binary', 'scheduled_action_exact', 'scheduler_engine_not_ancestor', 'scheduler_lineage_schema', 'scheduler_lineage_unknown', 'settled_claim_changed', 'settlement_ack_mismatch', 'source_identity', 'staged_marker_conflict', 'start_binding_drift', 'start_deadline', 'start_phase', 'task_definition_drift', 'task_disabled', 'task_enabled_node', 'task_not_fenced', 'transaction_busy', 'uncommitted_bytes_incomplete', 'uncommitted_flush', 'unexpected_control_ACL', 'unexpected_control_deny', 'unknown_phase', 'unowned_disabled_task_preserved', 'unqualified_package_contract'))
PS = "\n$ErrorActionPreference='Stop'\n[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)\nif([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne 'S-1-5-18'){throw 'SYSTEM_required'}\nfunction Hash([string]$s){$h=[Security.Cryptography.SHA256]::Create();try{return ([BitConverter]::ToString($h.ComputeHash([Text.Encoding]::UTF8.GetBytes($s)))).Replace('-','').ToLowerInvariant()}finally{$h.Dispose()}}\n$service=New-Object -ComObject Schedule.Service\n$service.Connect();$folder=$service.GetFolder('\\');$task=$null\ntry{$task=$folder.GetTask('QuantFabric HostHandoff local-01 d9902ff3d0b4448294bc7956e601857f')}catch{\n $e=$_.Exception;while($e.InnerException){$e=$e.InnerException}\n if($e.HResult -ne -2147024894){throw 'registration_query_unknown'}\n}\n$reg=@{status='ABSENT';instance_count=0}\nif($null -ne $task){$xml=[string]$task.Xml;if([Text.Encoding]::UTF8.GetByteCount($xml) -gt 65536){throw 'task_xml_bound'}\n $n=@($task.GetInstances(0)).Count;if($n -gt 8){throw 'task_instance_bound'}\n $reg=@{status='PRESENT';instance_count=$n;enabled=[bool]$task.Enabled;state=[int]$task.State;definition_sha256=(Hash $xml)}\n}\n$p=$null;$number=[uint32]__HELPER_PID__\nif($number -gt 0){\n $r=@(Get-CimInstance Win32_Process -Filter ('ProcessId='+$number) -Property ProcessId,CreationDate,ExecutablePath -OperationTimeoutSec 3)\n if($r.Count -gt 1){throw 'helper_query_non_unique'}\n if($r.Count -eq 0){$p=@{status='MISSING';pid=$number}}else{\n  $owner=Invoke-CimMethod -InputObject $r[0] -MethodName GetOwnerSid -OperationTimeoutSec 3\n  if($owner.ReturnValue -ne 0){throw 'helper_owner_unknown'}\n  $p=@{status='PRESENT';pid=$number;created_100ns=[string]([datetime]$r[0].CreationDate).ToUniversalTime().ToFileTimeUtc();\n    owner_SYSTEM=($owner.Sid -eq 'S-1-5-18');image_path_sha256=(Hash ([string]$r[0].ExecutablePath))}\n }\n}\n@{registration=$reg;helper=$p}|ConvertTo-Json -Depth 4 -Compress\n"

def powershell_projection(evidence):
    out = {key: evidence[key] for key in ('content_read', 'handles_closed') if type(evidence.get(key)) is bool}
    if evidence.get('signature') in ('NOT_VERIFIED', 'CACHED_AUTHENTICODE_VALID'):
        out['signature'] = evidence['signature']
    if evidence.get('acl_policy') == 'TRUSTED_SYSTEM_WRITERS_WITH_NATIVE_SELECTED_CATALOG_CRYPTSVC_V2':
        out['acl_policy'] = evidence['acl_policy']
    for key in ('sha256','acl_sha256'):
        value=evidence.get(key)
        if type(value) is str and re.fullmatch('[0-9a-f]{64}',value):out[key]=value
    identity=evidence.get('held_file_identity')
    if identity is None:
        acl=evidence.get('acl_failure') or evidence.get('acl_observation') or {}
        if acl.get('object_role')=='FIXED_EXECUTABLE':identity=acl.get('identity')
    if type(identity) in (list,tuple) and len(identity)==7 and all(type(identity[i]) is int for i in range(5)):
        out.update(volume_serial=format(identity[0],'08x'),file_index=format(identity[1],'08x')+format(identity[2],'08x'),
            bytes=identity[3],link_count=identity[4])
    acl=evidence.get('acl_failure') or evidence.get('acl_observation') or {}
    if acl.get('object_role') in ('FIXED_EXECUTABLE','EXECUTABLE_ANCESTOR','SHARED_ANCESTOR','CATALOG_FILE','CATALOG_ANCESTOR'):
        out['acl_object_role']=acl['object_role']
        if type(acl.get('owner_sid')) is str and re.fullmatch('S-[0-9-]{1,160}',acl['owner_sid']):out['owner_sid']=acl['owner_sid']
    out['qualification']='EXISTING_CUSTODY_OBSERVATION_ONLY_NOT_HANDOFF'
    return out

def fixed_code(error):
    value = str(error) if type(error) is ValueError else ''
    return value if value in ERROR_CODES else 'FIXED_READ_OR_NATIVE_UNKNOWN'


def utc_epoch(value):
    h.require(type(value) is int and 0 <= value <= 4102444800, 'd990_time_bound')
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def params_valid(task_id, params):
    h.require(task_id == TASK and type(params) is dict
        and set(params) == {'worker_lifecycle_maintenance', 'read_only', 'no_model_call', 'live_forbidden', 'deploy_forbidden'}
        and params['worker_lifecycle_maintenance'] == CONTRACT
        and all(params[k] is True for k in ('read_only', 'no_model_call', 'live_forbidden', 'deploy_forbidden')),
        'd990_readonly_contract')


def intent_valid(value):
    h.core().validate_intent(value)
    h.require(value['intent_id'] == NONCE and value['admit_until'] == ADMIT_UNTIL
        and value['source_hash'] == SOURCE and value['package_hash'] == PACKAGE_HASH
        and value['generation'] == GENERATION and value['prepare_claim_id'] == PREPARE_CLAIM
        and value['binding'].get('helper_sha256') == HELPER_SHA
        and h.core().digest(value) == INTENT_SHA, 'd990_intent_identity')
    return value


def reason_projection(value):
    if value is None:
        return None
    if value in ('admission_expired_no_new_work', 'settled_canary_old_chain_gone'):
        return value
    if type(value) is str and value in tuple('controlled_error:' + kind for kind in
        ('Held', 'ValueError', 'OSError', 'PermissionError', 'FileNotFoundError', 'KeyError', 'TypeError', 'RuntimeError', 'TimeoutError')):
        return value
    return 'OTHER_NOT_EXPORTED'


def phase_projection(state):
    h.require(type(state) is dict and state.get('intent_sha256') == INTENT_SHA
        and type(state.get('seq')) is int and 1 <= state['seq'] <= 48
        and state.get('phase') in h.core().TERMINAL | h.core().CLAIM_BLOCKING | {'PREPARED', 'READY', 'WAIT_CANARY'},
        'd990_phase_identity')
    for key in ('scheduler_owned', 'start_attempted'):
        h.require(type(state.get(key)) is bool, 'd990_phase_type')
    h.require(state.get('canary_claim') in (None, CANARY_CLAIM), 'd990_canary_claim')
    recovery = state.get('recovery_started_at')
    return {'phase': state['phase'], 'seq': state['seq'], 'terminal': state['phase'] in h.core().TERMINAL,
        'reason': reason_projection(state.get('reason')), 'scheduler_owned': state['scheduler_owned'],
        'start_attempted': state['start_attempted'], 'canary_claim_matches': state.get('canary_claim') == CANARY_CLAIM,
        'recovery_started_utc': None if recovery is None else utc_epoch(recovery)}


def native_projection(value, helper_pid, helper_created):
    h.require(type(value) is dict and set(value) == {'registration', 'helper'}, 'd990_native_shape')
    reg = value['registration']
    h.require(type(reg) is dict and reg.get('status') in ('ABSENT', 'PRESENT')
        and type(reg.get('instance_count')) is int and 0 <= reg['instance_count'] <= 8, 'd990_registration_shape')
    h.require((reg['status'] == 'ABSENT' and set(reg) == {'status', 'instance_count'} and reg['instance_count'] == 0)
        or (reg['status'] == 'PRESENT' and set(reg) == {'status', 'instance_count', 'enabled', 'state', 'definition_sha256'}
        and type(reg['enabled']) is bool and type(reg['state']) is int and 0 <= reg['state'] <= 4
        and type(reg['definition_sha256']) is str and re.fullmatch('[0-9a-f]{64}', reg['definition_sha256'])), 'd990_registration_shape')
    peer = value['helper']
    if peer is None:
        projected = {'status': 'NO_BOUND_PID_NOT_PROCESS_ABSENCE_PROOF'}
    else:
        h.require(type(peer) is dict and peer.get('pid') == helper_pid and type(peer['pid']) is int
            and 0 < helper_pid <= 0xffffffff and peer.get('status') in ('MISSING', 'PRESENT'), 'd990_helper_shape')
        h.require((peer['status'] == 'MISSING' and set(peer) == {'status', 'pid'})
            or (peer['status'] == 'PRESENT' and set(peer) == {'status', 'pid', 'created_100ns', 'owner_SYSTEM', 'image_path_sha256'}
            and type(peer['created_100ns']) is str and re.fullmatch('[0-9]{1,20}', peer['created_100ns'])
            and type(peer['owner_SYSTEM']) is bool and type(peer['image_path_sha256']) is str
            and re.fullmatch('[0-9a-f]{64}', peer['image_path_sha256'])), 'd990_helper_shape')
        projected = dict(peer)
        projected['creation_matches_pinned_heartbeat'] = peer.get('created_100ns') == helper_created
    return dict(reg), projected


def observe(worker, task_id, params):
    try:
        params_valid(task_id, params)
        manifest, _ = h.package()
        path = Path(__file__)
        h.require(path == h.PACKAGE / 'qf_host_handoff_readonly_d990.py', 'd990_module_path')
        rows = [r for r in manifest['files'] if r.get('path') == path.name]
        raw = h.read(path, 131072)
        h.require(len(rows) == 1 and len(raw) == rows[0]['size_bytes'] and h.sha(raw) == rows[0]['sha256'], 'd990_module_source')
        dependency = h._custody_module_identity()
        h.require(system_executable is h.system_executable, 'custody_loaded_module_path')
        result = _observe(worker, task_id, params)
        result['custody_dependency'] = dependency
        return result
    except Exception as error:
        return {'schema': 'fixed_d990_readonly_observation_v1', 'status': 'PARTIAL_UNKNOWN',
            'phase': 'ENTRY_OR_FINAL_BOUND', 'code': fixed_code(error), 'intent_id': NONCE,
            'admit_until': ADMIT_UNTIL, 'read_only': True, 'control_mutations': 0, 'scheduler_mutations': 0,
            'cleanup_performed': False, 'new_prepare_authorized': False, 'automatic_retry': False}


def _observe(worker, task_id, params):
    params_valid(task_id, params)
    h.require(os.name == 'nt' and worker.node_id == 'local-01' and Path(worker.work_dir) == h.WORK,
        'fixed_native_local01')
    claim = dict(h.current_claim(worker, task_id))
    deadline = time.monotonic() + 30
    used = 0
    bookends = {}
    def read(path, maximum=65536):
        nonlocal used
        h.require(time.monotonic() < deadline, 'd990_diagnostic_bound')
        raw = h.read(path, maximum)
        used += len(raw)
        h.require(used <= 3 * 1048576 and time.monotonic() < deadline, 'd990_diagnostic_bound')
        return raw
    def fact(path):
        h.plain(path)
        try:
            info = path.lstat()
        except FileNotFoundError:
            bookends[path] = None
            return {'status': 'ABSENT_IN_FIXED_SCOPE'}
        h.require(stat.S_ISREG(info.st_mode), 'read_bound')
        raw = read(path)
        bookends[path] = raw
        return {'status': 'PRESENT_READ', 'sha256': h.sha(raw), 'bytes': len(raw), 'value': h.decode(raw)}
    def public_fact(row):
        return {k: row[k] for k in ('status', 'sha256', 'bytes') if k in row}
    report = {'schema': 'fixed_d990_readonly_observation_v1', 'intent_id': NONCE,
        'admit_until': ADMIT_UNTIL, 'intent_sha256': INTENT_SHA,
        'observed_utc': datetime.now(timezone.utc).isoformat(), 'control': {}, 'registration': {}, 'helper': {},
        'PowerShell': {}, 'read_only': True, 'control_mutations': 0, 'scheduler_mutations': 0,
        'cleanup_performed': False, 'automatic_retry': False, 'new_prepare_authorized': False,
        'Host_adoption_not_inferred_from_new_worker': True, 'OS_internal_audit_or_cache_effects': 'NOT_MEASURED'}
    root = h.CONTROL / NONCE
    helper_pid = 0
    helper_created = None
    try:
        active = fact(h.CONTROL / 'active.json')
        intent = fact(root / 'intent.json')
        report['control']['active'] = public_fact(active)
        report['control']['intent'] = public_fact(intent)
        value = intent_valid(intent.get('value'))
        report['control']['intent']['fixed_history_identity_matches'] = True
        if active.get('value') is not None:
            pointer = active['value']
            h.require(type(pointer) is dict and set(pointer) == {'intent_id', 'intent_sha256'}, 'd990_active_shape')
            report['control']['active']['matches_fixed_intent'] = pointer == {'intent_id': NONCE, 'intent_sha256': INTENT_SHA}
        previous = None
        state = None
        gap = False
        count = 0
        for n in range(1, 49):
            row = fact(root / ('phase-%02d.json' % n))
            if row['status'] == 'ABSENT_IN_FIXED_SCOPE':
                gap = True
                continue
            envelope = row['value']
            h.require(type(envelope) is dict and set(envelope) == {'previous_sha256', 'state'}
                and not gap and envelope['previous_sha256'] == previous, 'd990_phase_chain')
            state = envelope['state']
            h.require(type(state) is dict and state.get('seq') == n and type(state.get('seq')) is int, 'd990_phase_chain')
            phase_projection(state)
            previous = row['sha256']
            count += 1
        report['control']['phase'] = ({'status': 'NO_PHASE_RECORD'} if state is None else
            dict(phase_projection(state), status='SOURCE_CHAIN_CHECKED_NOT_CONTROL_AUTHORITY', rows=count, last_record_sha256=previous))
        beat = fact(root / 'heartbeat.json')
        report['control']['heartbeat'] = public_fact(beat)
        if beat.get('value') is not None:
            heartbeat = beat['value']
            h.require(type(heartbeat) is dict and set(heartbeat) == {'at', 'intent_sha256', 'phase', 'native'}
                and heartbeat['intent_sha256'] == INTENT_SHA, 'd990_heartbeat_identity')
            native = heartbeat['native']
            h.require(type(native) is dict and native.get('intent_sha256') == INTENT_SHA
                and native.get('helper_sha256') == HELPER_SHA
                and type(native.get('helper_pid')) is int and 0 < native['helper_pid'] <= 0xffffffff
                and type(native.get('helper_created')) is str and re.fullmatch('[0-9]{1,20}', native['helper_created']),
                'd990_heartbeat_identity')
            h.require(heartbeat['phase'] in h.core().TERMINAL | h.core().CLAIM_BLOCKING | {'PREPARED', 'READY', 'WAIT_CANARY'}, 'd990_heartbeat_identity')
            helper_pid, helper_created = native['helper_pid'], native['helper_created']
            report['control']['heartbeat'].update(at_utc=utc_epoch(heartbeat['at']), phase=heartbeat['phase'],
                helper_pid=helper_pid, helper_sha256=HELPER_SHA)
        for name in EVENT_NAMES:
            row = fact(root / (name + '.json'))
            projected = public_fact(row)
            if row.get('value') is not None:
                event = row['value']
                if name == 'canary_request':
                    h.require(type(event) is dict and set(event) == {'intent_sha256', 'task_id', 'claim_id', 'generation', 'node_id'}
                        and event['intent_sha256'] == INTENT_SHA and event['task_id'] == 'qf-host-handoff-' + NONCE + '-canary'
                        and event['claim_id'] == CANARY_CLAIM and event['generation'] == GENERATION and event['node_id'] == 'local-01',
                        'd990_event_identity')
                else:
                    h.core().valid_event(value, event, 'prep' if name.startswith('prep') else 'canary', CANARY_CLAIM)
                    projected['result_status'] = event['status']
                projected['fixed_claim_generation_matches'] = True
            report['control'][name] = projected
        failure = fact(root / 'first_failure.json')
        report['control']['first_failure'] = public_fact(failure)
        if failure.get('value') is not None:
            first = failure['value']
            h.require(type(first) is dict and set(first) == {'at', 'phase', 'code', 'exception_class', 'raw_error_exported'}
                and first['raw_error_exported'] is False, 'd990_first_failure_shape')
            report['control']['first_failure'].update(at_utc=utc_epoch(first['at']),
                phase=first['phase'] if first['phase'] in h.core().TERMINAL | h.core().CLAIM_BLOCKING | {'PREPARED', 'READY', 'WAIT_CANARY'} else 'UNKNOWN',
                code=first['code'] if type(first['code']) is str and first['code'] in ERROR_CODES else 'OTHER_NOT_EXPORTED',
                exception_class=first['exception_class'] if first['exception_class'] in
                    ('Held', 'ValueError', 'OSError', 'PermissionError', 'FileNotFoundError', 'KeyError', 'TypeError', 'RuntimeError', 'TimeoutError') else 'OTHER_NOT_EXPORTED')
        for name, path in (('marker', h.MARKER), ('marker_staged', root / 'marker.staged')):
            row = fact(path)
            projected = public_fact(row)
            if row.get('value') is not None:
                mark = row['value']
                projected['matches_fixed_intent'] = (type(mark) is dict and mark == {'contract': h.CONTRACT,
                    'intent_id': NONCE, 'intent_sha256': INTENT_SHA, 'admit_until': ADMIT_UNTIL})
            report['control'][name] = projected
        report['control']['status'] = 'FIXED_FILES_READ_NOT_GLOBAL_ABSENCE'
    except Exception as error:
        report['control']['status'] = 'UNKNOWN'
        report['control']['code'] = fixed_code(error)
    custody = None
    try:
        h._custody_module_identity()
        custody = system_executable.PowerShellCustody(system_executable.PATH, deadline)
        with custody:
            script = PS.replace('__HELPER_PID__', str(helper_pid))
            remaining = deadline - time.monotonic()
            h.require(remaining > 0, 'd990_diagnostic_bound')
            completed = subprocess.run([system_executable.PATH, '-NoProfile', '-NonInteractive', '-EncodedCommand',
                base64.b64encode(script.encode('utf-16le')).decode('ascii')], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=min(10, remaining), check=False,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            h._custody_module_identity()
            h.require(completed.returncode == 0 and len(completed.stdout) <= 8192, 'd990_diagnostic_bound')
            native = h.decode(completed.stdout.decode('utf-8-sig').encode())
            report['registration'], report['helper'] = native_projection(native, helper_pid, helper_created)
    except Exception as error:
        report['registration'] = {'status': 'UNKNOWN', 'code': fixed_code(error)}
        report['helper'] = {'status': 'UNKNOWN'}
    finally:
        report['PowerShell'] = powershell_projection(getattr(custody, 'evidence', {}))
    try:
        for path, raw in bookends.items():
            h.require(time.monotonic() < deadline, 'd990_diagnostic_bound')
            if raw is None:
                try:
                    path.lstat()
                except FileNotFoundError:
                    continue
                h.require(False, 'd990_bookend_changed')
            h.require(read(path) == raw, 'd990_bookend_changed')
        h.require(h.current_claim(worker, task_id) == claim, 'd990_claim_changed')
        report['control']['read_bookends'] = 'UNCHANGED_FOR_FIXED_PRESENT_AND_ABSENT_FILES_NOT_GLOBAL_LOCK'
    except Exception:
        report['control']['read_bookends'] = 'CHANGED_OR_UNKNOWN'
    report['status'] = ('OBSERVATION_COMPLETE_NOT_HANDOFF_QUALIFICATION'
        if report['control'].get('status') == 'FIXED_FILES_READ_NOT_GLOBAL_ABSENCE'
        and report['control'].get('read_bookends') == 'UNCHANGED_FOR_FIXED_PRESENT_AND_ABSENT_FILES_NOT_GLOBAL_LOCK'
        and report['registration'].get('status') in ('ABSENT', 'PRESENT')
        and report['PowerShell'].get('handles_closed') is True else 'PARTIAL_UNKNOWN')
    raw = h.enc(report)
    h.require(len(raw) <= 32768 and time.monotonic() < deadline, 'd990_diagnostic_bound')
    return report
