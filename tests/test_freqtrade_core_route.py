"""Main-only AST route tests. No Worker/API import, startup, network or Core execution."""
import ast
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from types import MethodType, ModuleType, SimpleNamespace
import unittest
from unittest import mock
import uuid

REPO = Path(__file__).resolve().parents[1]
REVIEW = os.environ.get('QF_CORE_ROUTE_REVIEW_DIR')
SOURCE = REPO / 'runtime/worker/local_worker_client.py'
CORE = REPO / 'runtime/worker/qf_freqtrade_core_maintenance.py'
TREE = ast.parse(SOURCE.read_bytes())
CORE_TREE = ast.parse(CORE.read_bytes())
CORE_ROUTE_NAMES = {'upload_receipt_matches', 'maintenance_settlement_matches', '_validated_tree_receipt',
                    'canonical', 'document', 'need', 'digest', '_read', '_write_once', 'CoreMaintenanceError'}
CORE_ROUTE_AST_SHA256 = '849ff255de8e65351b83c2a587b2a69511ccef1215a995b79544d6249d1dc635'
CURRENT_POLICY_AST_SHA256 = '136e558261982f8a4863cdd34a72f49f321f3c1a9658ca6e3819b562e6011499'
ORIGINAL_VERIFY_AST_SHA256 = 'ec04e0c9b928184e839fa6cc48a5ac3d6e06fac746dc651b9f52071e1cbf262c'
# Exact clone inputs, not a qualification of the changed diagnostic/prepare scope.
SUPPORTED_SOURCE_PAIRS = {
    '1.1.23.145': (
        '3e7ae3726b180df44cb43fce365463ecfff303537e825cdd04eda7cda9392cad',
        '7d6be07ec882dedff9031c680b7ffe35948eaf4d56048b5db4847063ce362b4a',
    ),
    '1.1.23.146': (
        '8232e27a082a5e904cf2e545950dbae85363b4064f4d9eac519e8ffa6aa8a4fc',
        '97c89ec3912c5ebd4b866cd63935e7815248d04c04708c49236ba08cf75ca559',
    ),
    # Independently qualified package/typed/route identities, not runtime approval.
    '1.1.23.148': (
        '254d95d0ae0e7ee9f15b488125dd59043744394b642d5b1fb9be36889774433f',
        '340ca68310e91d8c1ce08e2178b371d6229c8fb1d4106be64d0cee6567afdc98',
    ),
}
METHOD = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef)
              and n.name == '_execute_freqtrade_core_maintenance')
VERIFY = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef)
              and n.name == '_execute_verify_freqtrade_install')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def ast_digest(node):
    node = copy.deepcopy(node)
    for item in ast.walk(node):
        if getattr(item, 'type_params', None) == []:
            item._fields = tuple(field for field in item._fields if field != 'type_params')
    return sha(ast.dump(node).encode())


def selected_ast(tree, names, constants):
    nodes = [node for node in tree.body
             if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names
             or isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
                and target.id in constants for target in node.targets)]
    return ast.Module(body=nodes, type_ignores=[])


def extracted_main():
    names = {'_execute_freqtrade_core_maintenance', '_safe_write_json', 'file_hash'}
    nodes = [n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name in names]
    branch = copy.deepcopy(VERIFY)
    branch.body = [branch.body[0], ast.Raise(exc=ast.Call(func=ast.Name(id='AssertionError', ctx=ast.Load()),
        args=[ast.Constant('non_core_route_must_not_execute')], keywords=[]), cause=None)]
    nodes.append(ast.fix_missing_locations(branch))
    namespace = {'Path': Path, 'hashlib': hashlib, 'json': json, 'uuid': uuid,
                 'now_iso': lambda: '2026-10-08T00:00:00+00:00'}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), 'exec'), namespace)
    return namespace


def receipt_module():
    # Review binds the consumed helpers, not unrelated delivery/provider declarations.
    shape = selected_ast(CORE_TREE, CORE_ROUTE_NAMES, {'CONTRACT', 'MAX_FILE', 'MAX_CAPSULE'})
    if ast_digest(shape) != CORE_ROUTE_AST_SHA256:
        raise AssertionError('unreviewed_core_route_helper_AST')
    module = ModuleType('qf_freqtrade_core_maintenance')
    staged = ModuleType('pure_staged_json_dependency')
    staged_tree = ast.parse((REPO / 'runtime/worker/qf_freqtrade_staged_upgrade.py').read_bytes())
    staged.__dict__.update(stat=stat, os=os, Path=Path)
    staged_nodes = [n for n in staged_tree.body if isinstance(n, ast.FunctionDef)
                    and n.name in {'_unique_json', '_need', '_assert_plain'}]
    exec(compile(ast.Module(body=staged_nodes, type_ignores=[]), 'pure_staged_json_dependency', 'exec'), staged.__dict__)
    module.__dict__.update(re=re, json=json, math=math, os=os, stat=stat, Path=Path, hashlib=hashlib,
        staged=staged, CONTRACT='freqtrade-core-maintenance-20261008-r1')
    constants = [n for n in CORE_TREE.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id in
                         {'MAX_FILE', 'MAX_CAPSULE', 'MAX_TOTAL', 'INPUT_ID', 'PREFIX'} for t in n.targets)]
    exec(compile(ast.Module(body=constants, type_ignores=[]), str(CORE), 'exec'), module.__dict__)
    names = {'upload_receipt_matches', 'maintenance_settlement_matches', '_validated_tree_receipt',
             'canonical', 'document', 'need', 'digest', '_read', '_write_once',
             'validate_params', '_manifest_members'}
    nodes = [n for n in CORE_TREE.body if isinstance(n, ast.FunctionDef) and n.name in names]
    classes = [n for n in CORE_TREE.body if isinstance(n, ast.ClassDef) and n.name == 'CoreMaintenanceError']
    exec(compile(ast.Module(body=classes + nodes, type_ignores=[]), str(CORE), 'exec'), module.__dict__)
    return module


class CoreRouteTests(unittest.TestCase):
    def setUp(self):
        fixtures = Path(REVIEW) / 'fixtures' if REVIEW else None
        if fixtures is not None:
            fixtures.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=fixtures)
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.archive = self.base / 'attempt/artifacts.zip'
        self.archive.parent.mkdir()
        self.raw = b'original retained synthetic capsule bytes'
        self.archive.write_bytes(self.raw)
        receipt = {'schema': 'qf_process_scope_exit_v1', 'platform': 'windows_job', 'status': 'CONFIRMED',
            'tree_exit_confirmed': True, 'containment_established': True, 'root_returncode': 0,
            'root_exit_confirmed': True, 'active_processes': 0,
            'query_method': 'QueryInformationJobObject:JobObjectBasicAccountingInformation.ActiveProcesses',
            'query_count': 1, 'query_error': None, 'termination_requested': True,
            'termination_succeeded': True, 'termination_error': None, 'close_succeeded': True,
            'close_error': None, 'cleanup_timeout_seconds': 2, 'cleanup_elapsed_seconds': 0.01,
            'cleanup_timed_out': False}
        self.body = {'contract': 'freqtrade-core-maintenance-20261008-r1',
            'status_ok': False, 'phase': 'HELD_ORIGINAL_TRANSFER', 'comparison_compatible': True,
            'tree_exit_confirmed': True, 'pipe_exit_confirmed': True, 'inventory_complete': True,
            'execution_checks_passed': True, 'outcome_kind': 'RETURN', 'returncode': 0, 'timeout': False,
            'local_result_persisted': True,
            'qualification_gaps': ['ORIGINAL_UPLOADER_RECEIPT_NOT_YET_SUPPLIED'],
            'errors': [], 'process_result': {'tree_exit_confirmed': True, 'tree_exit_receipt': receipt,
                'returncode': 0, 'timeout': False}, 'workspace_attempt': str(self.archive.parent),
            'artifact_capsule': {'path': str(self.archive), 'size_bytes': len(self.raw), 'sha256': sha(self.raw),
                'inventory_complete': True, 'snapshot_only': False},
            'runtime_qualified': False, 'economic_evidence': False, 'financial_gate_passed': False}
        self.module = receipt_module()
        self.module.run_maintenance = mock.Mock(side_effect=lambda *args, **kwargs: self.body)
        patch = mock.patch.dict(sys.modules, {'qf_freqtrade_core_maintenance': self.module})
        patch.start()
        self.addCleanup(patch.stop)
        ns = extracted_main()
        self.worker = SimpleNamespace(node_id='local-01', evidence_dir=self.base / 'evidence')
        self.worker.evidence_dir.mkdir()
        self.worker._execute_freqtrade_core_maintenance = MethodType(ns['_execute_freqtrade_core_maintenance'], self.worker)
        self.worker._execute_verify_freqtrade_install = MethodType(ns['_execute_verify_freqtrade_install'], self.worker)
        self.worker._safe_write_json = MethodType(ns['_safe_write_json'], self.worker)
        self.worker._finalize_light_evidence = mock.Mock(side_effect=AssertionError('global_finalizer_called'))
        self.calls = []
        self.ack_override = {}
        self.raw_receipts = {}
        self.mutate_after_read = {}
        self.upload_errors = {}
        def upload(task, filename, kind):
            path = Path(filename)
            raw = path.read_bytes()
            self.calls.append({'task_id': task, 'path': path, 'kind': kind, 'raw': raw})
            index = len(self.calls)
            if index in self.upload_errors:
                raise self.upload_errors[index]
            if index in self.mutate_after_read:
                path.write_bytes(self.mutate_after_read[index])
            ack = {'status': 'stored', 'file_id': 'stored-file-' + str(index),
                   'content_sha256': sha(raw), 'size_bytes': len(raw)}
            ack.update(self.ack_override.get(index, {}))
            return self.raw_receipts.get(index, ack)
        self.worker.upload_evidence = mock.Mock(side_effect=upload)
        self.task = 'qf-ft-upgrade-capacity-20261007-core-route-review-fixture'
        self.params = {'core_maintenance': self.module.CONTRACT, 'input_id': self.module.INPUT_ID,
                       'live_forbidden': True, 'deploy_forbidden': True}

    def call(self):
        return self.worker._execute_verify_freqtrade_install(self.task, self.params)

    def test_success_requires_two_stored_bytes_and_never_global_finalizer(self):
        result = self.call()
        self.assertEqual(result['status'], 'success')
        self.assertTrue(result['final_report_transfer_confirmed'])
        self.assertTrue(result['engineering_settlement_confirmed'])
        self.assertEqual(result['details']['phase'], 'HELD_ORIGINAL_TRANSFER')
        self.assertEqual(result['evidence_count'], 2)
        self.assertEqual([call['kind'] for call in self.calls], ['freqtrade_core_originals', 'freqtrade_core_maintenance'])
        self.assertEqual(self.archive.read_bytes(), self.raw)
        report = Path(result['evidence_file']).read_bytes()
        self.assertEqual(report, self.calls[1]['raw'])
        self.assertEqual(sha(report), result['final_report_sha256'])
        self.assertEqual(len(report), result['final_report_bytes'])
        self.assertNotIn('final_report_transfer_confirmed', json.loads(report))
        self.assertFalse(result['details']['runtime_qualified'])
        self.assertFalse(result['details']['economic_evidence'])
        self.worker._finalize_light_evidence.assert_not_called()

    def test_each_missing_execution_precondition_cannot_succeed(self):
        for field in ('comparison_compatible', 'tree_exit_confirmed', 'inventory_complete'):
            with self.subTest(field=field):
                self.body[field] = False
                self.assertNotEqual(self.call()['status'], 'success')
                self.body[field] = True
        self.body['errors'] = ['CORE:invalid_inventory']
        self.assertNotEqual(self.call()['status'], 'success')

    def test_each_ack_rejects_queue_duplicate_hash_size_and_malformed(self):
        variants = ({'status': 'queued'}, {'status': 'skipped_duplicate', 'evidence_id': 'duplicate_local'},
            {'status': 'stored', 'file_id': 'duplicate_local'}, {'file_id': ''}, {'file_id': '  '},
            {'content_sha256': 'f' * 64}, {'size_bytes': True}, {'size_bytes': -1})
        for position in (1, 2):
            for override in variants:
                with self.subTest(position=position, override=override):
                    self.calls.clear()
                    self.ack_override = {position: override}
                    self.body['errors'] = []
                    result = self.call()
                    self.assertNotEqual(result['status'], 'success')
                    self.assertEqual(self.archive.read_bytes(), self.raw)

    def test_bad_archive_size_or_hash_never_uploads_original(self):
        for field, bad in (('size_bytes', len(self.raw) + 1), ('sha256', 'f' * 64)):
            with self.subTest(field=field):
                old = self.body['artifact_capsule'][field]
                self.body['artifact_capsule'][field] = bad
                self.calls.clear()
                self.body['errors'] = []
                result = self.call()
                self.assertNotEqual(result['status'], 'success')
                self.assertEqual([call['kind'] for call in self.calls], ['freqtrade_core_maintenance'])
                self.body['artifact_capsule'][field] = old

    def test_non_dict_archive_and_report_ack_are_classified_not_success(self):
        for position in (1, 2):
            for receipt in (None, [], 'stored', 2):
                with self.subTest(position=position, receipt=receipt):
                    self.calls.clear()
                    self.raw_receipts = {position: receipt}
                    result = self.call()
                    self.assertNotEqual(result['status'], 'success')
                    self.assertEqual(self.archive.read_bytes(), self.raw)

    def test_r3_actual_settlement_rejects_shallow_execution_flags(self):
        initial = copy.deepcopy(self.body)
        for field, value in (('pipe_exit_confirmed', False), ('outcome_kind', 'EXCEPTION'),
                             ('returncode', 1), ('timeout', True)):
            self.calls.clear()
            self.body = dict(copy.deepcopy(initial), **{field: value})
            result = self.call()
            self.assertNotEqual(result['status'], 'success')
            self.assertFalse(result.get('engineering_settlement_confirmed', False))
        self.body = copy.deepcopy(initial)
        self.body['artifact_capsule']['snapshot_only'] = True
        self.calls.clear()
        self.assertNotEqual(self.call()['status'], 'success')
        self.body = copy.deepcopy(initial)
        self.body['process_result']['tree_exit_receipt']['active_processes'] = 1
        self.calls.clear()
        self.assertNotEqual(self.call()['status'], 'success')

    def test_r4_exact_persistence_phase_failure_and_gap_are_required(self):
        initial = copy.deepcopy(self.body)
        for delta in ({'local_result_persisted': False}, {'local_result_persisted': 1},
                      {'phase': 'UNKNOWN_EXECUTION'}, {'failure_reason': 'OSError'},
                      {'qualification_gaps': []},
                      {'qualification_gaps': ['LOCAL_RESULT_PERSISTENCE_FAILED']},
                      {'qualification_gaps': ('ORIGINAL_UPLOADER_RECEIPT_NOT_YET_SUPPLIED',)}):
            with self.subTest(delta=delta):
                self.body = dict(copy.deepcopy(initial), **delta)
                self.calls.clear()
                result = self.call()
                self.assertNotEqual(result['status'], 'success')
                self.assertFalse(result['engineering_settlement_confirmed'])
                self.assertEqual(result['details']['phase'], self.body['phase'])
                self.assertEqual(self.archive.read_bytes(), self.raw)

    def test_report_preupload_change_blocks_transfer_without_overwriting(self):
        original = self.module._write_once
        changed = b'{"changed_before_upload":true}'
        def change_after_write(path, raw, *args, **kwargs):
            original(path, raw, *args, **kwargs)
            path.write_bytes(changed)
        with mock.patch.object(self.module, '_write_once', side_effect=change_after_write):
            result = self.call()
        self.assertNotEqual(result['status'], 'success')
        self.assertFalse(result['engineering_settlement_confirmed'])
        self.assertFalse(result['final_report_transfer_confirmed'])
        self.assertEqual([call['kind'] for call in self.calls], ['freqtrade_core_originals'])
        self.assertEqual(Path(result['evidence_file']).read_bytes(), changed)
        self.assertEqual(self.archive.read_bytes(), self.raw)

    def test_exclusive_report_collision_retains_prior_bytes_and_first_ack(self):
        identifier = 'fixturecollision'
        path = self.worker.evidence_dir / ('freqtrade_core_maintenance_' + identifier + '.json')
        original = b'{"original_unrelated_report":"retained"}'
        path.write_bytes(original)
        with mock.patch.object(uuid, 'uuid4', return_value=SimpleNamespace(hex=identifier)):
            result = self.call()
        self.assertNotEqual(result['status'], 'success')
        self.assertFalse(result['engineering_settlement_confirmed'])
        self.assertFalse(result['final_report_transfer_confirmed'])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.assertEqual(result['details']['archive_upload']['content_sha256'], sha(self.raw))
        self.assertEqual([call['kind'] for call in self.calls], ['freqtrade_core_originals'])

    def test_archive_race_preserves_old_byte_ack_but_revokes_local_transfer(self):
        changed = b'changed local archive after upload read'
        self.mutate_after_read[1] = changed
        result = self.call()
        self.assertNotEqual(result['status'], 'success')
        self.assertFalse(result['engineering_settlement_confirmed'])
        self.assertFalse(result['details']['original_transfer_confirmed'])
        self.assertEqual(result['details']['archive_upload']['content_sha256'], sha(self.raw))
        self.assertEqual(self.calls[0]['raw'], self.raw)
        self.assertEqual(self.archive.read_bytes(), changed)
        self.assertTrue(Path(result['evidence_file']).exists())

    def test_leaf_symlink_not_uploaded(self):
        alias = self.archive.parent / 'alias.zip'
        alias.symlink_to(self.archive)
        self.body['artifact_capsule']['path'] = str(alias)
        result = self.call()
        self.assertNotEqual(result['status'], 'success')
        self.assertEqual([call['kind'] for call in self.calls], ['freqtrade_core_maintenance'])

    def test_P1_actual_helper_post_bundle_failure_must_not_be_success(self):
        # Real helper: result.json write fails after artifact_capsule assignment.
        # run_maintenance revokes execution_checks but keeps earlier flags/errors.
        self.body.update(execution_checks_passed=False, phase='UNKNOWN_EXECUTION',
                         failure_reason='OSError', originals_retained=True)
        result = self.call()
        self.assertNotEqual(result['status'], 'success', 'revoked Core proof was promoted to success')
        self.assertNotEqual(result['details']['phase'], 'COMPLETED_SYNTHETIC_MAINTENANCE_NOT_ACCEPTANCE')

    def test_P1_archive_post_upload_mutation_must_not_be_success(self):
        self.mutate_after_read[1] = b'changed after uploader captured original bytes'
        result = self.call()
        self.assertNotEqual(result['status'], 'success', 'stored old-byte ACK hid local original mutation')

    def test_P1_report_post_upload_mutation_must_not_be_success(self):
        self.mutate_after_read[2] = b'{"changed_after_upload":true}'
        result = self.call()
        self.assertNotEqual(result['status'], 'success', 'stored old-byte ACK hid final report mutation')

    def test_P2_ancestor_symlink_rejected_before_original_upload(self):
        alias = self.base / 'linked_attempt'
        alias.symlink_to(self.archive.parent, target_is_directory=True)
        self.body['artifact_capsule']['path'] = str(alias / self.archive.name)
        result = self.call()
        self.assertNotEqual(result['status'], 'success', 'ancestor plain-path validation missing')

    def test_P2_final_report_is_compact_json_without_global_writer_change(self):
        result = self.call()
        raw = Path(result['evidence_file']).read_bytes()
        compact = self.module.canonical(json.loads(raw))
        self.assertEqual(raw, compact, 'route does not retain exact Core canonical bytes')

    def test_archive_upload_error_retains_files_and_never_succeeds(self):
        self.upload_errors[1] = OSError('SYNTHETIC_UPLOAD_ERROR')
        result = self.call()
        self.assertNotEqual(result['status'], 'success')
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.assertTrue(Path(result['evidence_file']).is_file())
        self.assertNotIn('SYNTHETIC_UPLOAD_ERROR', json.dumps(result))

    def test_P2_final_report_upload_error_returns_classified_result_and_preserves_original(self):
        self.upload_errors[2] = OSError('SYNTHETIC_REPORT_UPLOAD_ERROR')
        result = self.call()
        self.assertNotEqual(result['status'], 'success')
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.assertTrue(Path(result['evidence_file']).is_file())

    def test_existing_verify_route_remainder_equals144(self):
        current = copy.deepcopy(VERIFY)
        current.body = current.body[1:]
        self.assertEqual(ast_digest(current), ORIGINAL_VERIFY_AST_SHA256)

    def test_clone_relevant_helper_AST_and_current_policy_bound(self):
        shape = selected_ast(CORE_TREE, CORE_ROUTE_NAMES, {'CONTRACT', 'MAX_FILE', 'MAX_CAPSULE'})
        self.assertEqual(ast_digest(shape), CORE_ROUTE_AST_SHA256)
        policy = selected_ast(CORE_TREE, {'validate_params', '_manifest_members'}, {'INPUT_ID', 'PREFIX', 'MAX_TOTAL'})
        self.assertEqual(ast_digest(policy), CURRENT_POLICY_AST_SHA256)
        raw = ast.get_source_segment(SOURCE.read_text(), METHOD) + '\n'
        self.assertEqual(sha(raw.encode()), 'ef0f681ea37c48dffe3c1feee3ae958141b1e85831708a495de564d9d4bb65d8')
        version = next(node.value.value for node in TREE.body if isinstance(node, ast.Assign)
                       and isinstance(node.value, ast.Constant) and any(isinstance(target, ast.Name)
                       and target.id == 'VERSION' for target in node.targets))
        self.assertIn(version, SUPPORTED_SOURCE_PAIRS)
        self.assertEqual((sha(SOURCE.read_bytes()), sha(CORE.read_bytes())), SUPPORTED_SOURCE_PAIRS[version])
        if version == '1.1.23.146':
            declaration = b'VERSION = "1.1.23.146"'
            source = SOURCE.read_bytes()
            self.assertEqual(source.count(declaration), 1)
            rendered_preimage = source.replace(declaration, b'VERSION = "1.1.23.145"', 1)
            self.assertEqual(sha(rendered_preimage), SUPPORTED_SOURCE_PAIRS['1.1.23.145'][0])

    def test_current_delivery32_bound_does_not_expand_task_options(self):
        prefix = self.module.PREFIX
        def manifest(count):
            return {'total_files': count, 'total_bytes': count,
                    'files': [{'path': prefix + 'docs/fixture' + str(index) + '.json',
                               'size_bytes': 1, 'sha256': 'a' * 64} for index in range(count)]}
        self.assertEqual(len(self.module._manifest_members(manifest(32), prefix)), 32)
        with self.assertRaises(ValueError):
            self.module._manifest_members(manifest(33), prefix)
        self.module.validate_params(self.params)
        for extra in ({'path': 'untrusted_task_path'}, {'max_files': 32}, {'rows': 32}, {'live_forbidden': False}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.module.validate_params(dict(self.params, **extra))


if __name__ == '__main__':
    unittest.main()
