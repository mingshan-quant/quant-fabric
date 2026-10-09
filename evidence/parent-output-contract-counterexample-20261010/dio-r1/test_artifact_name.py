"""Narrow author fixtures; never imports a strategy or starts Worker/FT/network."""
import ast
import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
B100 = HERE.parent
BASE = B100 / 'storage-managed-sampling-candidate'
PARENT = B100 / 'research-parent-context-candidate'
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def verify_base():
    raw = (BASE/'MANIFEST.json').read_bytes()
    assert sha(raw) == '348d1e2ffc9a212eac5145ff6969e66547331c9f635929301f594c0a878b6a2c'
    for row in json.loads(raw)['files']:
        data = (BASE/row['path']).read_bytes()
        assert len(data) == row['size_bytes'] and sha(data) == row['sha256']


verify_base()
sys.path.insert(0, str(BASE/'runtime'))
spec = importlib.util.spec_from_file_location('qf_research_d_io', HERE/'runtime/qf_research_d_io.py')
dio = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = dio
spec.loader.exec_module(dio)
import qf_research_d_owner as original_owner
import qf_research_d_live as original_live

worker_tree = ast.parse((BASE/'base/local_worker_client.py').read_bytes())
worker_class = next(n for n in worker_tree.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
method_names = {'_safe_identifier', '_safe_strategy_filename', '_research_artifact_identity_from_params',
                '_research_artifact_canonical_json', '_deploy_strategy_payload_file'}
methods = [n for n in worker_class.body if isinstance(n, ast.FunctionDef) and n.name in method_names]
assert len(methods) == len(method_names)
ns = dict(Path=Path, re=re, json=json, hashlib=hashlib, base64=base64)
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
    name='OriginalPureWorkerMethods', bases=[], keywords=[], body=methods, decorator_list=[])],
    type_ignores=[])), 'original_167_selected_methods', 'exec'), ns)
Worker = ns['OriginalPureWorkerMethods']
parent_raw = (PARENT/'inputs/parent-task.json').read_bytes()
assert sha(parent_raw) == '96a119fd3c6220fd7e3962782ebf5d59510464a8603ce8a1325a84b4821220ff'
ORIGINAL = json.loads(parent_raw)
fixture_task_path = PARENT/'fixture-package/11_packages/research_programs/fixture-throttle12-parent-improvement/trial.task.json'
assert sha(fixture_task_path.read_bytes()) == '4d4426b767c04f1e1bfd69fb26f961d87d30b615797a8cabd5b308a352b204bd'
FIXTURE = json.loads(fixture_task_path.read_bytes())


class ArtifactNameTests(unittest.TestCase):
    def setUp(self):
        self.task = deepcopy(ORIGINAL)
        self.worker = Worker()
        self.io = dio.ResearchDIO.__new__(dio.ResearchDIO)
        self.io.worker = self.worker

    def validate(self, task=None):
        return self.io._validate_task(self.task if task is None else task)

    def rejects(self, task, reason):
        with self.assertRaisesRegex(ValueError, '^'+reason+'$'):
            self.validate(task)

    def test_original_rejection_and_exact_parent_now_passes(self):
        tree = ast.parse((BASE/'runtime/qf_research_d_io.py').read_bytes())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ResearchDIO')
        method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '_validate_task')
        local = dict(c=dio.c, TASK_TYPES=dio.TASK_TYPES)
        exec(compile(ast.Module(body=[method], type_ignores=[]), 'original_validation', 'exec'), local)
        with self.assertRaisesRegex(ValueError, '^task_path_override_forbidden$'):
            local['_validate_task'](self.io, self.task)
        before = deepcopy(self.task)
        self.validate()
        self.assertEqual(before, self.task)

    def test_real_materializer_fixture_payload_but_old_path_overrides_stay_held(self):
        self.io._validate_strategy_artifact(FIXTURE['params'])
        self.rejects(deepcopy(FIXTURE), 'task_path_override_forbidden')

    def test_original_alias_task_types(self):
        for kind in sorted(dio.TASK_TYPES):
            with self.subTest(kind=kind):
                self.task['task_type'] = kind
                self.validate()

    def test_absolute_relative_ads_unicode_and_changed_basename_reject(self):
        for name in ['D:\\evil.py', 'C:\\evil.py', '/tmp/evil.py', '../x.py', '..\\x.py',
                     './QFBTCBasisThrottle12.py', 'sub/QFBTCBasisThrottle12.py',
                     '\\\\host\\share\\x.py', '\\\\?\\D:\\x.py', 'D:x.py',
                     'QFBTCBasisThrottle12.py:ads', 'QFBTCBasisThrottle12.py ',
                     'QFBTCBasisThrottle12.py.', 'Other.py', 'QFBTCBasisThrottle12.PY',
                     'QFBTCBasisThrottle12\u202e.py', '', None, []]:
            with self.subTest(name=name):
                task = deepcopy(ORIGINAL); task['params']['strategy_file_name'] = name
                self.rejects(task, 'strategy_artifact_basename_required')

    def test_reserved_and_sanitized_class_names_reject(self):
        for name in ['CON', 'NUL', 'COM1', 'LPT9', '../Bad', '_Bad', 'Bad_', '3Bad', 'X'*81]:
            with self.subTest(name=name):
                task = deepcopy(ORIGINAL); p = task['params']
                p.update(strategy_class=name, strategy=name, strategy_file_name=name+'.py')
                with self.assertRaises(ValueError):
                    self.validate(task)
        task = deepcopy(ORIGINAL); task['params']['class_name'] = 'Other'
        self.rejects(task, 'strategy_artifact_class_changed')

    def test_inline_change_and_wrong_hash_reject(self):
        for key, value in [('strategy_file_content', ORIGINAL['params']['strategy_file_content']+'# changed\n'),
                           ('strategy_file_sha256', 'a'*64), ('strategy_artifact_sha256', 'A'*64)]:
            with self.subTest(key=key):
                task = deepcopy(ORIGINAL); task['params'][key] = value
                self.rejects(task, 'strategy_artifact_content_changed')

    def test_worker_newline_normalization_cannot_change_accepted_bytes(self):
        for content in [ORIGINAL['params']['strategy_file_content'].rstrip('\n'), '', None, 42, '\ud800\n']:
            task = deepcopy(ORIGINAL); task['params']['strategy_file_content'] = content
            self.rejects(task, 'strategy_artifact_exact_content_required')

    def test_base64_precedence_and_fallback_sha_are_not_allowed(self):
        for key in ['strategy_file_base64', 'strategy_file_content_base64', 'sha256']:
            for value in ['', None, base64.b64encode(b'# fixture\n').decode()]:
                with self.subTest(key=key, empty=not value):
                    task = deepcopy(ORIGINAL); task['params'][key] = value
                    self.rejects(task, 'strategy_artifact_alternate_payload_forbidden')

    def test_unbound_inline_or_name_cannot_fall_back(self):
        for key in ['strategy_file_name', 'strategy_file_content']:
            task = deepcopy(ORIGINAL); task['params'].pop(key)
            with self.assertRaises(ValueError):
                self.validate(task)
        task = deepcopy(ORIGINAL)
        for key in ['strategy_file_name', 'strategy_file_content', 'strategy_class', 'strategy']:
            task['params'].pop(key)
        task['params']['strategy_file_base64'] = 'IyBmaXh0dXJlCg=='
        self.rejects(task, 'strategy_artifact_alternate_payload_forbidden')

    def test_original_artifact_identity_and_candidate_bindings_required(self):
        cases = [(['candidate_id'], 'other'), (['strategy_artifact_id'], 'other'),
                 (['strategy_contract_sha256'], '0'*64), (['execution_contract_sha256'], '1'*64),
                 (['timerange'], '20260101-20260102'), (['pair'], 'ETH/USDT:USDT'),
                 (['research_input_artifact', 'artifact_id'], 'other'),
                 (['research_input_artifact', 'manifest_sha256'], ''),
                 (['research_input_artifact', 'bundle_sha256'], 'Z'*64),
                 (['research_input_artifact', 'research_identity_sha256'], '0'*64),
                 (['research_input_artifact', 'research_identity', 'strategy_artifact_sha256'], '0'*64)]
        for path, value in cases:
            with self.subTest(path=path):
                task = deepcopy(ORIGINAL); dst = task['params']
                for key in path[:-1]: dst = dst[key]
                dst[path[-1]] = value
                with self.assertRaises(ValueError): self.validate(task)

    def test_other_path_runtime_and_scope_gates_unchanged(self):
        for key in ['install_path', 'venv_path', 'user_data_path', 'data_path', 'logs_path',
                    'reports_path', 'strategy_file', 'strategy_path', 'strategy_file_url',
                    'strategy_url', 'config_override']:
            task = deepcopy(ORIGINAL); task['params'][key] = 'fixture-forbidden'
            self.rejects(task, 'task_path_override_forbidden')
        task = deepcopy(ORIGINAL); task['params']['freqtrade_version'] = '2026.9'
        self.rejects(task, '2026_9_branch_not_covered')
        task = deepcopy(ORIGINAL); task['params']['research_only'] = False
        self.rejects(task, 'research_only_required')

    def test_actual_original_deploy_writes_only_same_bound_fixture_bytes(self):
        self.validate()
        with tempfile.TemporaryDirectory(dir=HERE) as name:
            root = Path(name)
            result = self.worker._deploy_strategy_payload_file({'strategies_path': root},
                self.task['params'], self.task['params']['strategy_class'])
            target = root/self.task['params']['strategy_file_name']
            self.assertEqual(list(root.iterdir()), [target])
            self.assertEqual(target.read_bytes(), self.task['params']['strategy_file_content'].encode())
            self.assertTrue(result['sha256_ok'])

    def test_coordinated_self_rehash_is_not_authority_original_guard_rejects(self):
        forged = deepcopy(ORIGINAL); p = forged['params']
        p['strategy_file_content'] += '# not in canonical claimed task\n'
        p['strategy_file_sha256'] = p['strategy_artifact_sha256'] = sha(p['strategy_file_content'].encode())
        spec = p['research_input_artifact']
        spec['research_identity'] = self.worker._research_artifact_identity_from_params(p)
        spec['research_identity_sha256'] = sha(self.worker._research_artifact_canonical_json(spec['research_identity']))
        self.validate(forged)  # Self-consistency is deliberately NOT provenance/admission.
        canonical = deepcopy(ORIGINAL)
        context = dict(task_id=canonical['task_id'], claim_id='fixture-claim',
                       worker_generation='fixture-generation', lease_token='fixture-not-a-secret')
        canonical.update(context, lease_expires_at=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat())
        forged.update(context, lease_expires_at=canonical['lease_expires_at'])
        with tempfile.TemporaryDirectory(dir=HERE) as name:
            state = Path(name)/'active.json'
            state.write_text(json.dumps({'task': canonical, 'phase': 'RUNNING'}))
            self.worker._active_task_state_path = state
            self.worker._instance_lock_handle = SimpleNamespace(closed=False)
            self.worker._claim_context_for_task = lambda task_id: context
            owner = original_owner.LocalStorageOwner.__new__(original_owner.LocalStorageOwner)
            owner.worker = self.worker; owner.scope_hash = 'f'*64
            with owner.guard(canonical): pass
            with self.assertRaisesRegex(ValueError, '^original_claimed_task_body_changed$'):
                with owner.guard(forged): self.fail('forged canonical task admitted')

    def test_live_execution_still_held_and_other_methods_ast_unchanged(self):
        live = original_live.LiveResearchDIO.__new__(original_live.LiveResearchDIO)
        live.worker = self.worker
        with self.assertRaisesRegex(ValueError, '^FT_CHILD_ALLOCATED_OUTPUT_BOUND_UNPROVEN$'):
            with live.execution(self.task): self.fail('engine enabled')
        def surface(path):
            tree = ast.parse(path.read_bytes())
            cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ResearchDIO')
            return {n.name: ast.dump(n, include_attributes=False) for n in cls.body if isinstance(n, ast.FunctionDef)}
        old, new = surface(BASE/'runtime/qf_research_d_io.py'), surface(HERE/'runtime/qf_research_d_io.py')
        self.assertEqual(set(new)-set(old), {'_validate_strategy_artifact'})
        self.assertEqual([name for name in old if old[name] != new[name]], ['_validate_task'])


if __name__ == '__main__':
    stream = io.StringIO()
    with patch.object(socket, 'socket', side_effect=AssertionError('network forbidden')), \
         patch.object(subprocess, 'Popen', side_effect=AssertionError('child process forbidden')):
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(ArtifactNameTests))
    verify_base()
    with (HERE/'TEST_OUTPUT.txt').open('x') as f: f.write(stream.getvalue())
    receipt = dict(tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        passed=result.wasSuccessful(), source_sha256=sha((HERE/'runtime/qf_research_d_io.py').read_bytes()),
        test_sha256=sha(Path(__file__).read_bytes()), original_files_unchanged=True,
        original_P2_rejection_reproduced=True, independent_acceptance=False,
        Windows_execution=False, Hub_calls=0, Provider_calls=0, network_calls=0,
        production_writes=0, engine_runs=0, fixture_strategy_imported=False)
    with (HERE/'TEST_RESULT.json').open('x') as f: f.write(json.dumps(receipt, indent=2, sort_keys=True)+'\n')
    print(stream.getvalue(), end='')
    print(json.dumps(receipt, sort_keys=True))
    raise SystemExit(not result.wasSuccessful())
