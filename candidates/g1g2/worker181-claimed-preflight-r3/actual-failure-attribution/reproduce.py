"""Offline actual181 source/dispatch probes; no Windows/API/Provider invocation."""
import ast
import copy
import ctypes
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import traceback
from types import SimpleNamespace
import uuid
from unittest.mock import patch
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).absolute().parent
GRANT = HERE.parents[2]
WORK = GRANT.parent
RELEASE = WORK / 'windows-adoption/host177-handoff/release181-preflight-preparation-r3'
CALLER = RELEASE / 'main-transport/caller-final-r1'
ZIP = RELEASE / 'local-worker-client_windows_v1.1.23.181.zip'
MANIFEST = RELEASE / 'local-worker-client_windows_v1.1.23.181_manifest.json'
ZIP_SHA = 'b4a4af459252a17a7e77f0631370e9f4324ec431d4968e818b8d3d810b4d9b82'
RESULT_SHA = '108593e5ad653b41b31a68f6cf3106c3d873d659fae790ad2efea17284505c0d'
INPUT_SHA = 'cafdbad0bfb13a1c67ab9fa6c36ecaa850360799d014475c7aef7fa199e0be14'
MEMORY_TIME = datetime(2026, 10, 11, 14, 33, 7, tzinfo=timezone.utc)
REAL_PATH_IS_DIR = Path.is_dir
denials = []
scratch_root = None


def audit(event, args):
    if event.startswith('socket.') or event in {
        'subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn', 'os.fork',
        'sqlite3.connect', 'ctypes.dlopen',
    }:
        denials.append(event)
        raise RuntimeError('offline_effect_denied:' + event)
    if event == 'open':
        path, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if writing and not isinstance(path, int):
            p = Path(path).absolute()
            if scratch_root is None or not p.is_relative_to(scratch_root):
                raise RuntimeError('offline_write_outside_scratch')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned(path, expected):
    raw = path.read_bytes()
    assert digest(raw) == expected, path.name
    return raw


class RecordedClock:
    @staticmethod
    def now(tz=None):
        return MEMORY_TIME


class StopBeforeNative(BaseException):
    pass


def main():
    global scratch_root
    result_raw = pinned(CALLER / 'actual-capture1/PRIVATE_RESULT.json', RESULT_SHA)
    private = json.loads(result_raw)
    assert private['status'] == 'failed' and private['details']['exception_class'] == 'ValueError'
    task_input = json.loads(pinned(CALLER / 'bundle/preflight/INPUT.json', INPUT_SHA))
    raw_zip = pinned(ZIP, ZIP_SHA)
    manifest_raw = MANIFEST.read_bytes()
    manifest = json.loads(manifest_raw)
    observation_path = CALLER / 'actual-capture1/runlogs/capture-1/stdout'
    observation_raw = observation_path.read_bytes()
    projection = json.loads(observation_raw)
    claim = next(r['projection'] for r in projection['records'] if r['commit_seq'] == 7426
                 and r['projection']['status'] == 'claimed')
    test_task = copy.deepcopy(task_input)
    for name in ('claim_id', 'worker_generation', 'lease_expires_at'):
        test_task[name] = claim[name]
    test_task['lease_token'] = 'SYNTHETIC_LOCAL_ONLY_NEVER_A_REAL_LEASE'
    cases = []
    with tempfile.TemporaryDirectory(prefix='scratch-', dir=HERE) as directory:
        scratch_root = Path(directory)
        sys.addaudithook(audit)
        package = scratch_root / 'release'
        package.mkdir()
        with zipfile.ZipFile(ZIP) as archive:
            assert len(archive.infolist()) == 123
            rows = {r['path']: r for r in manifest['files']}
            for name in archive.namelist():
                assert not Path(name).is_absolute() and '..' not in Path(name).parts
                raw = archive.read(name)
                assert digest(raw) == rows[name]['sha256'] and len(raw) == rows[name]['size_bytes']
                target = package / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
        (package / 'worker_release_manifest.json').write_bytes(manifest_raw)
        sys.path.insert(0, str(package))
        pre = importlib.import_module('qf_d_ft2026_8_unadopted_preflight_v3')
        raw = (package / 'local_worker_client.py').read_bytes()
        tree = ast.parse(raw)
        klass = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
        methods = ('execute_task', '_write_active_task_state', '_research_d_atomic_active_state',
                   '_claim_context_for_task', '_ensure_autonomy_result_fields', '_autonomy_fields',
                   '_five_dimension_score')
        selected = [copy.deepcopy(n) for n in klass.body if isinstance(n, ast.FunctionDef) and n.name in methods]
        atomic = next(copy.deepcopy(n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'atomic_write_json')
        module = ast.Module(body=[atomic, ast.ClassDef(name='OriginalMethods', bases=[], keywords=[],
            body=selected, decorator_list=[])], type_ignores=[])
        env = {'Path': Path, 'os': os, 'json': json, 'uuid': uuid, 'traceback': traceback,
               'now_iso': lambda: MEMORY_TIME.isoformat()}
        exec(compile(ast.fix_missing_locations(module), str(package / 'local_worker_client.py'), 'exec'), env)
        worker = env['OriginalMethods']()
        worker.node_id = 'local-01'
        worker._runtime_instance_id = claim['worker_generation']
        worker._runtime_source_hash = digest(raw)
        worker.config = {}
        worker._research_d_io = None
        worker._research_d_state_lock = threading.RLock()
        worker._instance_lock_handle = SimpleNamespace(closed=False)
        worker._active_task_state_path = scratch_root / 'active.json'
        worker._current_claim_context = {k: test_task[k] for k in ('task_id', 'claim_id', 'worker_generation', 'lease_token')}
        worker.load_valve = SimpleNamespace(current_mode=SimpleNamespace(value='ISOLATED'))
        worker.logger = SimpleNamespace(info=lambda *a: None, error=lambda *a: None)
        worker._write_runtime_identity = lambda *a: None
        worker.immunity = SimpleNamespace(archive_error=lambda *a, **kw: None)
        temp = json.loads((package / pre.boot.POLICY_MEMBER).read_bytes())['rules']['L01_roots']['temp']
        reached = []

        def boundary(*args, **kwargs):
            reached.append('NATIVE_CONSTRUCTOR_NOT_RUN')
            raise StopBeforeNative()

        def native_temp_only(path):
            return True if str(path) == temp else REAL_PATH_IS_DIR(path)

        with patch.object(pre, 'datetime', RecordedClock), patch.object(Path, 'is_dir', native_temp_only), \
             patch.object(pre.readonly.actual_pages, 'NativePages', boundary):
            try:
                value = worker.execute_task(copy.deepcopy(test_task))
            except StopBeforeNative:
                cases.append({'name': 'actual_methods_and_exact_package_to_native_boundary', 'status': 'PASS',
                              'reached': list(reached)})
            else:
                cases.append({'name': 'actual_methods_and_exact_package_to_native_boundary', 'status': 'REFUSED',
                              'result': value})
            # Call the original body directly only to expose allowlisted local code, not a Windows invocation.
            try:
                pre.run(worker, copy.deepcopy(test_task))
            except StopBeforeNative:
                cases.append({'name': 'same_direct_body_boundary', 'status': 'PASS'})
            except ValueError as error:
                cases.append({'name': 'same_direct_body_boundary', 'status': 'REFUSED', 'code': str(error)})

            original_context = dict(worker._current_claim_context)
            for name, mutate in (
                ('claim_context_drift', lambda: worker._current_claim_context.update(claim_id='synthetic-drift')),
                ('closed_instance_lock', lambda: setattr(worker._instance_lock_handle, 'closed', True)),
            ):
                worker._current_claim_context = dict(original_context)
                worker._instance_lock_handle.closed = False
                mutate()
                try:
                    pre.custody(worker, test_task)
                except ValueError as error:
                    code = str(error)
                    assert code == 'D_FT_claimed_preflight:actual_claim_body_or_custody_CHANGED'
                    held = worker.execute_task(copy.deepcopy(test_task))
                    cases.append({'name': name, 'status': 'EXPECTED_REJECTION', 'code': code,
                                  'held_details': held['details']})
                else:
                    raise AssertionError(name + '_accepted')
            worker._current_claim_context = original_context
            worker._instance_lock_handle.closed = False
            bad = copy.deepcopy(test_task)
            bad['params']['D_readonly_bundle_ref']['manifest_identity_hash'] = '0' * 64
            worker._write_active_task_state(bad, 'RUNNING')
            try:
                pre.run(worker, bad)
            except ValueError as error:
                assert str(error) == 'installed_manifest_identity_mismatch'
                held = worker.execute_task(bad)
                cases.append({'name': 'manifest_pin_drift', 'status': 'EXPECTED_REJECTION',
                              'code': str(error), 'held_details': held['details']})
            else:
                raise AssertionError('manifest_drift_accepted')
            collision = [c['held_details'] for c in cases if 'held_details' in c]
            assert len(collision) == 3 and all(v == collision[0] for v in collision)
            merged = worker._ensure_autonomy_result_fields(test_task['task_id'], 'failed',
                'D_claimed_source_preflight_held', collision[0])
            assert merged == private['details']
            cases.append({'name': 'different_causes_exact_same_actual_private_details', 'status': 'PASS',
                          'compared_sha256': private['details_hash'], 'raw_details_exported': False})
            worker._write_active_task_state(test_task, 'RUNNING')
            worker._research_d_io = object()
            try:
                pre.run(worker, test_task)
            except ValueError as error:
                assert str(error) == 'D_FT_claimed_preflight:unadopted_only_no_admission_change'
                cases.append({'name': 'already_bound_DIO_not_a_bypass', 'status': 'EXPECTED_REJECTION',
                              'code': str(error)})
            else:
                raise AssertionError('bound_io_accepted')
            finally:
                worker._research_d_io = None
            binding = pre.readonly.package(worker, test_task)
            with patch.object(pre.original_process.ProcessScope, 'launch', lambda *a, **kw: None):
                try:
                    pre.shared_sources(binding)
                except ValueError as error:
                    assert str(error) == 'D_FT_claimed_preflight:original180_process_class_body_CHANGED'
                    cases.append({'name': 'loaded_process_method_drift', 'status': 'EXPECTED_REJECTION',
                                  'code': str(error)})
                else:
                    raise AssertionError('loaded_method_drift_accepted')
        # Exact child-wrapper code, but no process: prove an independent downstream cause
        # also collapses to the same parent ValueError without reading arbitrary stderr.
        child_result = {'returncode': 1, 'tree_exit_confirmed': True, 'timeout': False,
                        '_stdout_full': '', '_stderr_full': 'SYNTHETIC_NONSECRET_CHILD_FAILURE'}
        with patch.object(pre.original_health, 'bounded_process', return_value=child_result), \
             patch.dict(os.environ, {'SystemRoot': r'C:\Windows'}):
            try:
                pre.readonly.actual_pages.NativePages(temp).call('head')
            except ValueError as error:
                assert str(error) == 'native_page_child_unproven'
                cases.append({'name': 'native_child_nonzero_without_timeout_collapses',
                              'status': 'EXPECTED_REJECTION', 'code': str(error),
                              'child_executed': False, 'actual_child_returncode_known': False})
            else:
                raise AssertionError('nonzero_child_accepted')
        assert not denials
    print(json.dumps({'schema': 'actual181_offline_source_probe_r1', 'cases': cases,
        'package_sha256': ZIP_SHA, 'manifest_sha256': digest(manifest_raw), 'request_sha256': INPUT_SHA,
        'private_result_sha256': RESULT_SHA, 'projection_sha256': digest(observation_raw),
        'actual_methods': list(methods), 'boundary_doubles': ['inert runtime-identity writer/logger',
            'synthetic lease token and held instance-lock object', 'clock fixed inside actual recorded lease',
            'D temp is_dir only (not actual D presence)', 'stop before NativePages constructor'],
        'Windows_executed': False, 'native_pages_executed': False, 'Provider_or_network': False,
        'frozen_inputs_modified': False, 'private_raw_exported': False, 'scratch_removed': True}, indent=2))


if __name__ == '__main__':
    main()
