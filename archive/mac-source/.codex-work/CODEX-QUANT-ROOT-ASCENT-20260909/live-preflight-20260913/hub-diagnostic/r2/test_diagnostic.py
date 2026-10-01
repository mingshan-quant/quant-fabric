"""Isolated actual AST claim-path diagnostics; no application/SSH import."""
import ast
import copy
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'candidate/06_services/cloud-hub-api/main.py'
PREIMAGE = HERE / 'preimage/main.py'
sys.dont_write_bytecode = True


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def functions(path):
    return {n.name: n for n in ast.parse(path.read_bytes()).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


class DiagnosticTests(unittest.TestCase):
    def normal_reason(self, reason):
        response = self.reject(Mock(side_effect=ValueError(reason)))
        self.assertEqual(response['blockers'], [reason])
        self.assertEqual(response['diagnostic']['reason'], reason)
        self.assertNotIn('paired_live_preflight', self.task['params'])

    def test_normal_wrong_allocation_exact(self):
        self.normal_reason('paired_owner_allocation_scope')

    def test_normal_wrong_version_exact(self):
        self.normal_reason('paired_worker_version_binding')

    def test_normal_wrong_fee_exact(self):
        self.normal_reason('paired_frozen_cost:fee_rate')

    def test_normal_wrong_time_exact(self):
        self.normal_reason('paired_time_limit')
        self.normal_reason('paired_allocation_limit:max_task_seconds')

    def test_paired_prefix_not_a_permission_to_echo(self):
        response = self.reject(Mock(side_effect=ValueError('paired_owner_allocation_scope:private-secret')))
        self.assertEqual(response['blockers'], ['VALUE_ERROR'])
        self.assertNotIn('private-secret', json.dumps(response))

    def test_successor_changes_only_static_allowlist(self):
        old = functions(HERE.parent / 'candidate/06_services/cloud-hub-api/main.py')
        new = functions(SOURCE)
        helper = copy.deepcopy(new['paired_claim_rejection_diagnostic'])
        codes = ast.literal_eval(helper.body[1].value)
        provenance = json.loads((HERE / 'allowlist-provenance.json').read_bytes())
        self.assertEqual(codes, set(provenance['codes']))
        helper.body[1] = copy.deepcopy(old['paired_claim_rejection_diagnostic'].body[1])
        self.assertEqual(ast.dump(helper), ast.dump(old['paired_claim_rejection_diagnostic']))
        for name in old.keys() - {'paired_claim_rejection_diagnostic'}:
            self.assertEqual(ast.dump(old[name]), ast.dump(new[name]), name)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.root = Path(self.temp.name)
        self.task = {'task_id': 'original-1', 'task_type': 'research_paired_calibration',
                     'status': 'pending', 'params': {'paired_input': {'sha256': 'a' * 64},
                     'require_cashflow_worker_identity': {'version': '1.1.23.117'}}}
        self.uuid, self.secret, self.submit = Mock(), Mock(), Mock()
        self.ns = dict(hashlib=hashlib, json=json, re=re, sqlite3=sqlite3, fcntl=fcntl,
                       TASK_CLAIM_LOCK=self.root / 'claim.lock', PROJECT_ROOT=self.root,
                       latest_task_states=lambda: {'original-1': self.task},
                       task_matches_worker=lambda *_: True, uuid=SimpleNamespace(uuid4=self.uuid),
                       secrets=SimpleNamespace(token_hex=self.secret), v8_submit_command=self.submit,
                       now_iso=Mock(side_effect=AssertionError('must reject before claim preparation')))
        f = functions(SOURCE)
        exec(compile(ast.Module(body=[f['paired_claim_rejection_diagnostic'], f['claim_task_atomically']],
                                type_ignores=[]), str(SOURCE), 'exec'), self.ns)

    def tearDown(self):
        self.temp.cleanup()

    def reject(self, validator, preflight=False):
        if preflight:
            self.task['params']['paired_live_preflight'] = {'fixture': True}
        controller = ModuleType('research_program_controller')
        controller.validate_registered_task = validator
        gate = ModuleType('paired_research_contract')
        gate.validate_live_preflight_task = validator
        with patch.dict(sys.modules, research_program_controller=controller, paired_research_contract=gate):
            response = self.ns['claim_task_atomically']('original-1', 'local-01', 'generation-117')
        for mock in (self.uuid, self.secret, self.submit, self.ns['now_iso']):
            mock.assert_not_called()
        self.assertEqual(response['status'], 'no_task')
        self.assertFalse(response['new_claim_created'])
        self.assertFalse(response['can_claim_task'])
        self.assertNotIn('lease_token', response)
        self.assertNotIn('claim_id', response)
        self.assertEqual(response['diagnostic']['failed_stage'], 'HUB_CLAIM_AUTHORITY')
        self.assertFalse(response['diagnostic']['request_context']['worker_execution_proven'])
        return response

    def test_real_sqlite_missing_database_both_paths(self):
        def missing(*args, **kwargs):
            return sqlite3.connect((self.root / 'missing.sqlite').as_uri() + '?mode=ro', uri=True)
        for preflight in (False, True):
            with self.subTest(preflight=preflight):
                response = self.reject(missing, preflight)
                self.assertEqual(response['blockers'], ['SQLITE_ERROR'])
                self.assertNotIn(str(self.root), json.dumps(response))

    def test_real_unreadable_source_and_permission_error(self):
        def missing(*args, **kwargs):
            (self.root / 'missing-source').read_bytes()
        self.assertEqual(self.reject(missing)['blockers'], ['OS_ERROR'])
        response = self.reject(Mock(side_effect=PermissionError('private path credentials')))
        self.assertEqual(response['blockers'], ['PERMISSION_ERROR'])
        self.assertNotIn('credentials', json.dumps(response))

    def test_runtime_mismatch_static_reason_and_exact_bindings(self):
        reason = 'paired_preflight_published_runtime_mismatch'
        response = self.reject(Mock(side_effect=ValueError(reason)), True)
        self.assertEqual(response['blockers'], [reason])
        values = {'task': self.task, 'params': self.task['params'],
                  'input': self.task['params']['paired_input'],
                  'required_runtime': self.task['params']['require_cashflow_worker_identity']}
        for key, value in values.items():
            digest = hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()
            self.assertEqual(response['diagnostic']['bindings'][key], {'status': 'BOUND', 'sha256': digest})

    def test_unknown_exception_payload_never_echoed_and_bounded(self):
        secret = 'DO_NOT_ECHO_' * 10000
        for kind in (ValueError, KeyError, TypeError, sqlite3.DatabaseError):
            with self.subTest(kind=kind.__name__):
                response = self.reject(Mock(side_effect=kind(secret)))
                raw = json.dumps(response)
                self.assertNotIn('DO_NOT_ECHO', raw)
                self.assertLess(len(raw), 3000)

    def test_missing_bindings_and_repeat_are_honest(self):
        self.task['params'] = {}
        error = Mock(side_effect=ValueError('not allowlisted'))
        first = self.reject(error)
        self.assertEqual(first, self.reject(error))
        self.assertEqual(first['diagnostic']['bindings']['input']['status'], 'MISSING')
        self.assertEqual(first['diagnostic']['bindings']['required_runtime']['status'], 'MISSING')

    def test_all_positive_ast_unchanged_except_exact_catch_and_helper(self):
        before, after = functions(PREIMAGE), functions(SOURCE)
        self.assertEqual(set(after) - set(before), {'paired_claim_rejection_diagnostic'})
        old = before['claim_task_atomically']
        new = copy.deepcopy(after['claim_task_atomically'])
        old_handler = next(n for n in ast.walk(old) if isinstance(n, ast.ExceptHandler))
        new_handler = next(n for n in ast.walk(new) if isinstance(n, ast.ExceptHandler))
        self.assertEqual(len(new_handler.body), 1)
        self.assertEqual(new_handler.body[0].value.func.id, 'paired_claim_rejection_diagnostic')
        self.assertEqual(ast.unparse(new_handler.type), '(ValueError, OSError, KeyError, TypeError, sqlite3.Error)')
        new_handler.type, new_handler.body = copy.deepcopy(old_handler.type), copy.deepcopy(old_handler.body)
        self.assertEqual(ast.dump(old), ast.dump(new))
        for name in before.keys() - {'claim_task_atomically'}:
            self.assertEqual(ast.dump(before[name]), ast.dump(after[name]), name)
        endpoint = after['task_claim']
        calls = [n for n in ast.walk(endpoint) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        auth = next(n for n in calls if n.func.id == 'require_node_auth')
        claim = next(n for n in calls if n.func.id == 'claim_task_atomically')
        self.assertLess(auth.lineno, claim.lineno)


if __name__ == '__main__':
    before = sha(PREIMAGE)
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(DiagnosticTests))
    receipt = {'at': datetime.now(timezone.utc).isoformat(), 'tests': result.testsRun,
               'pass': result.wasSuccessful(), 'failures': len(result.failures), 'errors': len(result.errors),
               'raw_output': log.getvalue(), 'preimage_sha256': before, 'source_sha256': sha(SOURCE),
               'preimage_unchanged': before == sha(PREIMAGE), 'hub_writes': False, 'independent_acceptance': False,
               'proof_scope': 'Actual AST claim function; controlled validator failures; real missing SQLite/file; positive AST equality, not live Worker execution'}
    with (HERE / 'test-receipt.json').open('x') as out:
        json.dump(receipt, out, indent=2)
    print(log.getvalue())
    if result.wasSuccessful():
        root = HERE.parent.parent / 'hub-integration/r3/root_pointer.json'
        plan = {'batch': 'paired-claim-diagnostic', 'root_pointer_sha256': sha(root),
                'existing_locks': json.loads((HERE.parent.parent / 'hub-integration/r3/plan.json').read_bytes())['existing_locks'],
                'files': [{'target': '06_services/cloud-hub-api/main.py',
                           'source': 'candidate/06_services/cloud-hub-api/main.py',
                           'before_sha256': before, 'after_sha256': sha(SOURCE)}]}
        with (HERE / 'plan.json').open('x') as out:
            json.dump(plan, out, indent=2)
        manifest = {'status': 'READY_FOR_MAIN_CAS', 'no_self_acceptance': True, 'hub_writes': False,
                    'original_r1_api_unchanged': before == sha(HERE.parent.parent / 'hub/candidate/06_services/cloud-hub-api/main.py'),
                    'supersedes_manifest_sha256': sha(HERE.parent / 'manifest.json'),
                    'positive_wire_proof': 'Unchanged AST only; previous live proof not a new diagnostic live test',
                    'files': [{'path': str(p.relative_to(HERE)), 'sha256': sha(p), 'bytes': p.stat().st_size}
                              for p in sorted(HERE.rglob('*')) if p.is_file()]}
        with (HERE / 'manifest.json').open('x') as out:
            json.dump(manifest, out, indent=2)
        print(json.dumps({'source_sha256': sha(SOURCE), 'manifest_sha256': sha(HERE / 'manifest.json')}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
