import copy
import ast
import importlib
import io
import json
import contextlib
import types
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import consumer as subject
from qf_knowledge_publication import contract as c, native_backend as n, publisher as p

FILE = '1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg'


class Drive:
    def __init__(self, doc):
        self.doc = copy.deepcopy(doc)
        self.writes = 0
        self.account_id = n.ACCOUNT
        self.failure = None
        self.lost_response = False
        self.shared = False

    def refresh_readonly(self):
        if self.failure:
            raise self.failure

    def account(self):
        return self.account_id

    def metadata(self, key):
        x = dict(id=key, shared=self.shared, trashed=False,
                 permissions=[dict(type='user', role='owner')], capabilities=dict(canShare=True))
        if key == c.FOLDER:
            return dict(x, name=c.MISSION, mimeType='application/vnd.google-apps.folder')
        return dict(x, name='latest_handoff.md', parents=[c.FOLDER],
                    mimeType='text/markdown', size=len(self.doc['content']))

    def siblings(self, name):
        return {'files': [{'id': FILE}]}

    def read(self, key):
        return self.doc['content']

    def write(self, key, doc, create):
        assert key == FILE and create is False
        self.writes += 1
        self.doc = copy.deepcopy(doc)
        if self.lost_response:
            self.lost_response = False
            raise n.ApiFailure(0, True)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name).resolve()
        self.state = self.d / 'state'; self.state.mkdir()
        self.manifest = self.d / 'publication.json'
        self.version(1)
        self.api = Drive(c.load_projection(self.manifest)[1][0])
        self.version(2)
        self.gen = [1, 2, 3]
        self.now = 1000
        self.sleep = patch.object(p.time, 'sleep', lambda _: None)
        self.sleep.start(); self.addCleanup(self.sleep.stop)

    def version(self, revision):
        meta = dict(schema=c.SCHEMA, mission=c.MISSION, revision=revision,
                    classification='sanitized-publication', canonical=False, designated_by='main')
        raw = (c.HEADER + json.dumps(meta) + ' -->\nTest snapshot\n').encode()
        (self.d / 'latest_handoff.md').write_bytes(raw)
        c.write_json(self.manifest, dict(meta, drive_folder_id=c.FOLDER, documents=[dict(
            key='latest_handoff', path='latest_handoff.md', sha256=c.digest(raw), drive_file_id=FILE)]))

    def run_tick(self):
        return subject.tick(self.state, self.manifest, self.now,
                            lambda: self.gen, lambda: self.api)

    def test_no_grant_no_network_no_dispatch(self):
        self.gen = None
        self.api = None
        for _ in range(3):
            r = self.run_tick()
            self.assertEqual(r['status'], 'WAIT_GOOGLE_OFFLINE_GRANT')
            self.assertEqual(r['attempts'], 0)
        self.assertFalse(r['published'])

    def test_upload_same_id_duplicate_and_process_reload(self):
        self.assertEqual(self.run_tick()['status'], 'VERIFIED')
        importlib.reload(subject)
        r = self.run_tick()
        self.assertTrue(r['readback_verified'])
        self.assertFalse(r['published'])
        self.assertEqual(self.api.writes, 1)

    def test_interrupted_upload_reconciles_without_duplicate(self):
        self.api.lost_response = True
        self.assertEqual(self.run_tick()['status'], 'VERIFIED')
        self.assertEqual(self.api.writes, 1)

    def test_revocation_backoff_restart_and_recovery(self):
        self.api.failure = n.ApiFailure(401)
        self.assertEqual(self.run_tick()['status'], 'AUTH_OR_ACCESS_FAILURE')
        importlib.reload(subject)
        self.now += 600
        self.assertEqual(self.run_tick()['status'], 'BACKOFF')
        self.assertEqual(self.api.writes, 0)
        self.now += 3600; self.api.failure = None
        self.assertEqual(self.run_tick()['status'], 'VERIFIED')

    def test_changed_grant_rechecks_before_cooldown(self):
        self.api.failure = n.ApiFailure(403); self.run_tick()
        self.api.failure = None; self.gen = [1, 3, 3]; self.now += 1
        self.assertEqual(self.run_tick()['status'], 'VERIFIED')

    def test_wrong_account_and_public_file(self):
        self.api.account_id = 'wrong'
        self.assertEqual(self.run_tick()['status'], 'PUBLISH_FAILED')
        self.assertEqual(self.api.writes, 0)
        self.now += 4000; self.api.account_id = n.ACCOUNT; self.api.shared = True
        self.assertEqual(self.run_tick()['status'], 'PUBLISH_FAILED')
        self.assertEqual(self.api.writes, 0)

    def test_hash_mismatch_never_uploads(self):
        (self.d / 'latest_handoff.md').write_bytes(b'changed')
        self.assertEqual(self.run_tick()['status'], 'PUBLISH_FAILED')
        self.assertEqual(self.api.writes, 0)

    def test_old_snapshot_cannot_overwrite_new_remote(self):
        self.run_tick(); self.version(1)
        self.assertEqual(self.run_tick()['status'], 'PUBLISH_FAILED')
        self.assertEqual(self.api.writes, 1)

    def test_same_revision_mutation_fails(self):
        self.run_tick(); self.api.doc['content'] += b'changed'
        self.assertEqual(self.run_tick()['status'], 'PUBLISH_FAILED')
        self.assertEqual(self.api.writes, 1)

    def test_state_corruption_not_erased(self):
        path = self.state / 'consumer-state.json'; path.write_text('{broken')
        with self.assertRaises(ValueError): self.run_tick()
        self.assertEqual(path.read_text(), '{broken')

    def test_exceptions_redacted(self):
        self.api.failure = RuntimeError('SENSITIVE_FIXTURE_DO_NOT_EMIT')
        self.assertNotIn('SENSITIVE_FIXTURE', json.dumps(self.run_tick()))

    def test_writer_exclusion(self):
        with p.writer(self.state):
            with self.assertRaises(c.ContractError): self.run_tick()

    def test_observer_prefix_and_dry_run_preserved(self):
        root = Path(__file__).parent
        old = (root / 'preimage/observer_candidate_bridge.py').read_text()
        new = (root / 'observer_candidate_bridge.py').read_text()
        prefix, suffix = new.split('        # Publication is an epilogue,', 1)
        self.assertTrue(old.startswith(prefix))
        self.assertEqual(old[len(prefix):], '    print(json.dumps(result, indent=2, default=str))\n')
        self.assertIn('if not dry_run:', prefix)
        compile(new, 'candidate', 'exec'); compile(old, 'rollback', 'exec')

    def epilogue(self, name, dry=False, fail_cloud=False):
        tree = ast.parse((Path(__file__).parent / name).read_text())
        node = tree.body[-1]
        self.assertIsInstance(node, ast.If)
        calls = []
        def run(argv, **kwargs):
            calls.append(argv)
            if '-m' in argv:
                if fail_cloud: raise TimeoutError('fixture')
                return types.SimpleNamespace(returncode=0, stdout=json.dumps(dict(
                    status='WAIT_GOOGLE_OFFLINE_GRANT', canonical=False, published=False)))
            return types.SimpleNamespace(returncode=0, stdout=json.dumps(dict(
                status='DEDUP_NOOP', canonical=False, readback_verified=True, revision=1, sha256='a'*64)))
        import re
        ns = dict(__name__='__main__', sys=types.SimpleNamespace(argv=['test'] + (['--dry-run'] if dry else []), executable='python'),
                  os=types.SimpleNamespace(environ={}), json=json, re=re,
                  subprocess=types.SimpleNamespace(run=run, DEVNULL=-3, PIPE=-1, TimeoutExpired=TimeoutError),
                  observer_capacity_snapshot=lambda **kw: {}, main=lambda: {'control_completed': True},
                  project_research_lifecycle_truth=lambda **kw: {}, record_failure_pattern=lambda *a, **kw: None)
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(ast.Module(body=[node], type_ignores=[]), name, 'exec'), ns)
        return ns['result'], calls

    def test_behavioral_restore_original_epilogue(self):
        old, old_calls = self.epilogue('preimage/observer_candidate_bridge.py')
        new, new_calls = self.epilogue('observer_candidate_bridge.py')
        restored, restored_calls = self.epilogue('preimage/observer_candidate_bridge.py')
        self.assertEqual((old, old_calls), (restored, restored_calls))
        self.assertEqual(len(new_calls), len(old_calls) + 1)
        self.assertTrue(new['control_completed'])
        self.assertEqual(old['knowledge_publication'], new['knowledge_publication'])

    def test_cloud_failure_never_replays_main_or_blocks_local(self):
        result, calls = self.epilogue('observer_candidate_bridge.py', fail_cloud=True)
        self.assertTrue(result['control_completed'])
        self.assertEqual(result['knowledge_publication']['status'], 'DEDUP_NOOP')
        self.assertEqual(result['knowledge_cloud_publication']['status'], 'CONSUMER_FAILED')

    def test_dry_run_never_publishes(self):
        for name in ['observer_candidate_bridge.py', 'preimage/observer_candidate_bridge.py']:
            result, calls = self.epilogue(name, dry=True)
            self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
