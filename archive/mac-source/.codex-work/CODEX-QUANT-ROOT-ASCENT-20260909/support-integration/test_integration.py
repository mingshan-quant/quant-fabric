"""Execute the actual observer CLI epilogue with isolated business stubs."""
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'candidate/observer_candidate_bridge.py'


class Epilogue(unittest.TestCase):
    def run_cli(self, args, env_dry=False, helper='ok', source=SOURCE):
        tree = ast.parse(source.read_text())
        epilogue = tree.body[-1]
        calls = []
        def capacity(dry_run):
            calls.append(('capacity', dry_run))
            return {'pressure': 'OK', 'history_mutation': not dry_run}
        def main():
            calls.append(('main', os.environ.get('OBSERVER_BRIDGE_DRY_RUN')))
            return {'status': 'fixture_business_unchanged', 'tasks': 0}
        def project(**kwargs):
            calls.append(('lifecycle', kwargs))
            return {'lifecycle_state': 'WAIT'}
        def run(*a, **kw):
            calls.append(('helper', kw['timeout']))
            if helper == 'timeout':
                raise subprocess.TimeoutExpired(a[0], kw['timeout'])
            body = {'status': 'UPDATED', 'canonical': False, 'readback_verified': True,
                    'revision': 5, 'sha256': 'a'*64}
            if helper == 'malformed':
                body['sha256'] = 'not-a-hash'
            return subprocess.CompletedProcess(a[0], 0, json.dumps(body), '')
        namespace = dict(__name__='__main__', main=main, observer_capacity_snapshot=capacity,
                         project_research_lifecycle_truth=project, record_failure_pattern=lambda *a, **kw: None,
                         os=os, sys=sys, json=json, subprocess=subprocess, re=re)
        output = io.StringIO()
        with patch.dict(os.environ, {'OBSERVER_BRIDGE_DRY_RUN': '1' if env_dry else '0'}), \
                patch.object(sys, 'argv', ['observer', *args]), patch.object(subprocess, 'run', run), \
                contextlib.redirect_stdout(output):
            exec(compile(ast.Module(body=[epilogue], type_ignores=[]), str(source), 'exec'), namespace)
        return json.loads(output.getvalue()), calls

    def test_cli_dry_is_read_only(self):
        value, calls = self.run_cli(['--dry-run'])
        self.assertEqual([x[0] for x in calls], ['capacity', 'main'])
        self.assertFalse(value['capacity']['history_mutation'])

    def test_environment_dry_is_read_only(self):
        value, calls = self.run_cli([], env_dry=True)
        self.assertEqual([x[0] for x in calls], ['capacity', 'main'])
        self.assertNotIn('knowledge_publication', value)

    def test_real_epilogue_preserves_business_result(self):
        value, calls = self.run_cli([])
        self.assertEqual(value['status'], 'fixture_business_unchanged')
        self.assertEqual(value['tasks'], 0)
        self.assertEqual(value['knowledge_publication']['status'], 'UPDATED')
        self.assertEqual([x[0] for x in calls], ['capacity', 'main', 'lifecycle', 'helper'])

    def test_helper_failure_not_business_failure(self):
        for mode in ('timeout', 'malformed'):
            value, _ = self.run_cli([], helper=mode)
            self.assertEqual(value['status'], 'fixture_business_unchanged')
            self.assertEqual(value['knowledge_publication']['status'], 'DEGRADED_LOCAL_PROJECTION')

    def test_isolated_preimage_restore_behavior(self):
        old = SOURCE.parents[1] / 'storage/capacity-integration/live/observer_candidate_bridge.py'
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'observer.py'
            target.write_bytes(old.read_bytes())
            before = target.read_bytes()
            target.write_bytes(SOURCE.read_bytes())
            self.assertIn('capacity', self.run_cli(['--dry-run'], source=target)[0])
            target.write_bytes(before)
            restored, _ = self.run_cli(['--dry-run'], source=target)
            self.assertEqual(restored, {'status': 'fixture_business_unchanged', 'tasks': 0})
            self.assertEqual(target.read_bytes(), old.read_bytes())


if __name__ == '__main__':
    unittest.main(verbosity=2)
