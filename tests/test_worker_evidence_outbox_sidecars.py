"""Replay the production flusher without starting a Worker or making requests."""
import ast
import json
import os
from pathlib import Path
import tempfile
import shutil
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock


SOURCE = Path(__file__).resolve().parents[1] / 'runtime/worker/local_worker_client.py'


class SidecarTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / 'outbox'
        self.out.mkdir()
        tree = ast.parse(SOURCE.read_text())
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                      and n.name == '_flush_evidence_outbox')
        ns = {'Path': Path, 'json': json, 'now_iso': lambda: 'fixed-new-attempt'}
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(SOURCE), 'exec'), ns)
        self.flush = ns[method.name]
        self.upload = Mock(return_value={'status': 'stored', 'file_id': 'one'})
        self.worker = SimpleNamespace(evidence_outbox_dir=self.out,
                                      _upload_evidence_once=self.upload,
                                      logger=Mock(), hub_valve=Mock())

    def pair(self, name='original.json'):
        payload = self.out / name
        raw = b'{"status_ok":true,"original":"bytes"}\r\n'
        payload.write_bytes(raw)
        sidecar = self.out / (name + '.json')
        meta = {'kind': 'evidence', 'task_id': 'original-claim-task', 'evidence_type': 'install',
                'queued_file': str(payload), 'attempts': 6,
                'claim_context': {'claim_id': 'original', 'lease_token': 'secret-fixture'}}
        sidecar.write_text(json.dumps(meta))
        return payload, sidecar, raw, meta

    def test_raw_json_not_rewritten_on_upload_failure(self):
        payload, sidecar, raw, _ = self.pair()
        self.upload.side_effect = RuntimeError('secret-must-not-be-persisted')
        self.flush(self.worker)
        self.assertEqual(payload.read_bytes(), raw)
        meta = json.loads(sidecar.read_text())
        self.assertEqual(meta['attempts'], 7)
        self.assertEqual(meta['last_error'], 'RuntimeError')
        self.assertNotIn('secret-must-not-be-persisted', sidecar.read_text())
        self.upload.assert_called_once()

    def test_success_uploaded_once_exact_original_claim_then_replay_noop(self):
        payload, sidecar, raw, meta = self.pair()
        self.upload.side_effect = lambda *args, **kw: (
            self.assertEqual(payload.read_bytes(), raw) or {'status': 'stored'})
        self.flush(self.worker)
        self.assertFalse(payload.exists())
        self.assertFalse(sidecar.exists())
        self.upload.assert_called_once_with(meta['task_id'], str(payload), 'install',
                                           claim_context=meta['claim_context'])
        self.flush(self.worker)
        self.upload.assert_called_once()

    def test_nonjson_payload_supported(self):
        self.pair('original.zip')
        self.flush(self.worker)
        self.upload.assert_called_once()

    def test_malformed_and_nonobject_json_unchanged(self):
        for i, raw in enumerate((b'{broken', b'null', b'[]', b'"raw"')):
            path = self.out / (str(i) + '.json')
            path.write_bytes(raw)
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        self.flush(self.worker)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.out.iterdir()})
        self.upload.assert_not_called()

    def test_missing_payload_preserves_retry_metadata(self):
        payload, sidecar, _, _ = self.pair()
        payload.unlink()
        self.flush(self.worker)
        self.assertTrue(sidecar.exists())
        self.assertEqual(json.loads(sidecar.read_text())['attempts'], 7)
        self.upload.assert_not_called()

    def test_directory_payload_not_uploaded(self):
        payload, sidecar, _, _ = self.pair()
        payload.unlink()
        payload.mkdir()
        self.flush(self.worker)
        self.assertTrue(payload.is_dir())
        self.assertTrue(sidecar.exists())
        self.upload.assert_not_called()

    def test_untrusted_paths_and_schema_do_not_drive_mutation(self):
        for field, value in [('kind', 'other'), ('queued_file', ''), ('queued_file', 'relative'),
                             ('queued_file', str(self.root/'outside.json')),
                             ('task_id', ''), ('task_id', 3), ('evidence_type', None)]:
            with self.subTest(field=field, value=value):
                for p in self.out.iterdir():
                    p.unlink()
                payload, sidecar, raw, meta = self.pair()
                meta[field] = value
                sidecar.write_text(json.dumps(meta))
                before = sidecar.read_bytes()
                self.flush(self.worker)
                self.assertEqual(sidecar.read_bytes(), before)
                self.assertEqual(payload.read_bytes(), raw)
        self.upload.assert_not_called()

    def test_payload_masquerading_as_metadata_not_used(self):
        payload, sidecar, _, meta = self.pair()
        payload.write_text(json.dumps(meta))
        raw = payload.read_bytes()
        self.upload.side_effect = RuntimeError('retry')
        self.flush(self.worker)
        self.assertEqual(payload.read_bytes(), raw)
        self.upload.assert_called_once()

    def test_sidecar_symlink_preserved(self):
        payload, sidecar, raw, _ = self.pair()
        target = self.root/'private-meta.json'
        sidecar.rename(target)
        sidecar.symlink_to(target)
        before = target.read_bytes()
        self.flush(self.worker)
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(payload.read_bytes(), raw)
        self.upload.assert_not_called()

    def test_payload_symlink_preserved(self):
        payload, sidecar, raw, _ = self.pair()
        outside = self.root/'private.json'
        payload.rename(outside)
        payload.symlink_to(outside)
        self.flush(self.worker)
        self.assertTrue(payload.is_symlink())
        self.assertEqual(outside.read_bytes(), raw)
        self.assertTrue(sidecar.exists())
        self.upload.assert_not_called()

    def test_unknown_server_response_does_not_delete(self):
        payload, sidecar, raw, _ = self.pair()
        self.upload.return_value = {'status': 'pending'}
        self.flush(self.worker)
        self.assertEqual(payload.read_bytes(), raw)
        self.assertTrue(sidecar.exists())

    def test_version_and_glue_are_narrow(self):
        source = SOURCE.read_text()
        tree = ast.parse(source)
        version = next(ast.literal_eval(n.value) for n in tree.body
                       if isinstance(n, ast.Assign) and any(
                           isinstance(t, ast.Name) and t.id == 'VERSION' for t in n.targets))
        self.assertEqual(version, '1.1.23.139')
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                      and n.name == '_execute_verify_freqtrade_install')
        self.assertIsInstance(method.body[0], ast.If)
        self.assertEqual(ast.unparse(method.body[0].test), "'candidate_observation' in params")
        self.assertIn('_finalize_light_evidence', ast.unparse(method.body[0]))

    def test_actual_relative_queue_failure_success_and_replay(self):
        old_cwd = Path.cwd()
        self.addCleanup(os.chdir, old_cwd)
        os.chdir(self.root)
        self.worker.evidence_outbox_dir = Path('outbox')
        self.worker.node_id = 'local-01'
        original_claim = {'claim_id': 'original', 'lease_token': 'secret-fixture'}
        self.worker._claim_context_for_task = lambda task: original_claim
        method = next(n for n in ast.walk(ast.parse(SOURCE.read_text()))
                      if isinstance(n, ast.FunctionDef) and n.name == '_queue_evidence_outbox')
        ns = {'Path': Path, 'json': json, 'shutil': shutil, 'time': time, 'now_iso': lambda: 'queued'}
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(SOURCE), 'exec'), ns)
        source = self.root/'source.json'
        raw = b'{"original":true}\r\n'
        source.write_bytes(raw)
        queued = ns[method.name](self.worker, 'original-task', source, 'install', 'old-error')
        self.assertEqual(queued['status'], 'queued_outbox')
        payload, meta = Path(queued['queued_file']), Path(queued['outbox_meta'])
        self.assertFalse(payload.is_absolute())
        self.upload.side_effect = RuntimeError('temporary')
        self.flush(self.worker)
        self.assertEqual(payload.read_bytes(), raw)
        self.assertEqual(source.read_bytes(), raw)
        self.assertEqual(json.loads(meta.read_text())['attempts'], 1)
        self.upload.side_effect = None
        self.flush(self.worker)
        self.assertEqual(self.upload.call_count, 2)
        self.assertEqual(self.upload.call_args.kwargs['claim_context'], original_claim)
        self.assertFalse(payload.exists())
        self.assertFalse(meta.exists())
        self.flush(self.worker)
        self.assertEqual(self.upload.call_count, 2)
        self.assertEqual(source.read_bytes(), raw)


if __name__ == '__main__':
    unittest.main()
