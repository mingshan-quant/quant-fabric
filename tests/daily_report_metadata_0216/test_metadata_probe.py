"""Pure local metadata tests; fixed production path literals remapped to a temp root."""
import ast
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
PREFIX = '/opt/quant-fabric'


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.identity = json.loads((HERE/'SOURCE_IDENTITY.json').read_text())
        self.expected = self.root/Path(self.identity['physical_source']).relative_to(PREFIX)
        self.expected.mkdir(parents=True)
        self.stamp = self.expected/'install-stamp.json'
        self.raw = (HERE/'qualified-stamp.fixture.json').read_bytes()
        self.stamp.write_bytes(self.raw)
        self.pointer = self.root/'06_services/hermes/hermes-agent'
        self.pointer.parent.mkdir(parents=True)
        self.pointer.symlink_to(self.expected, target_is_directory=True)
        root = self.root
        class RemapPathConstants(ast.NodeTransformer):
            def visit_Constant(self, node):
                if isinstance(node.value, str) and node.value.startswith(PREFIX):
                    node.value = str(root)+node.value[len(PREFIX):]
                return node
        tree = RemapPathConstants().visit(ast.parse((HERE/'candidate_function.py').read_text()))
        self.env = {'ROOT': self.root, 'Path': Path, 'os': os, 'json': json, 'hashlib': hashlib,
                    'subprocess': Mock(side_effect=AssertionError('CLI_FORBIDDEN'))}
        exec(compile(ast.fix_missing_locations(tree), 'candidate_namespace_fixture', 'exec'), self.env)
        self.active = False
        self.opens = []
        def audit(event, args):
            if not self.active:
                return
            if event == 'open':
                self.assertFalse(args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
                if not isinstance(args[0], int):
                    self.assertEqual(Path(args[0]), self.stamp)
                    self.opens.append(str(args[0]))
            self.assertNotIn(event, ('subprocess.Popen', 'os.system', 'socket.connect', 'socket.sendto',
                                     'socket.getaddrinfo', 'sqlite3.connect'))
        sys.addaudithook(audit)

    def probe(self):
        self.active = True
        try:
            return self.env['hermes_runtime_version']()
        finally:
            self.active = False

    def test_exact_qualified_metadata_without_CLI(self):
        self.assertEqual(hashlib.sha256(self.raw).hexdigest(), self.identity['stamp_sha256'])
        self.assertEqual(self.probe(), 'v0.21.6 [SOURCE_METADATA]')
        self.assertEqual(self.opens, [str(self.stamp)])
        self.env['subprocess'].assert_not_called()

    def test_cross_generation_launcher_is_never_read_or_executed(self):
        old = self.root/'old/venv/bin/hermes'; old.parent.mkdir(parents=True); old.touch()
        launcher = self.expected/'.hermes/bin/hermes'; launcher.parent.mkdir(parents=True)
        launcher.symlink_to(old)
        self.assertEqual(self.probe(), 'v0.21.6 [SOURCE_METADATA]')
        self.assertEqual(self.opens, [str(self.stamp)])
        self.env['subprocess'].assert_not_called()

    def test_no_launcher_needed(self):
        self.assertFalse((self.expected/'.hermes').exists())
        self.assertEqual(self.probe(), 'v0.21.6 [SOURCE_METADATA]')

    def test_unknown_or_legacy_pointer(self):
        old = self.root/'old'; old.mkdir()
        self.pointer.unlink(); self.pointer.symlink_to(old, target_is_directory=True)
        self.assertEqual(self.probe(), 'UNKNOWN [SOURCE_METADATA]')
        self.assertFalse(self.opens)

    def test_source_directory_alias_rejected(self):
        moved = self.expected.with_name('moved-source')
        self.expected.rename(moved); self.expected.symlink_to(moved, target_is_directory=True)
        self.assertEqual(self.probe(), 'UNKNOWN [SOURCE_METADATA]')
        self.assertFalse(self.opens)

    def test_stamp_symlink_rejected(self):
        target = self.root/'other-stamp.json'; self.stamp.rename(target); self.stamp.symlink_to(target)
        self.assertEqual(self.probe(), 'UNKNOWN [SOURCE_METADATA]')

    def test_stamp_hardlink_rejected(self):
        os.link(self.stamp, self.root/'extra-link.json')
        self.assertEqual(self.probe(), 'UNKNOWN [SOURCE_METADATA]')

    def test_missing_stamp(self):
        self.stamp.unlink()
        self.assertEqual(self.probe(), 'UNKNOWN [SOURCE_METADATA]')

    def test_changed_bytes_version_or_commit(self):
        for field, value in (('displayVersion', '0.21.5'), ('commit', '0'*40)):
            with self.subTest(field=field):
                stamp = json.loads(self.raw); stamp[field] = value
                self.stamp.write_text(json.dumps(stamp))
                self.assertEqual(self.probe(), 'UNKNOWN [SOURCE_METADATA]')

    def test_malformed_or_oversized_stamp(self):
        for raw in (b'{invalid-json', b'x'*65537):
            with self.subTest(size=len(raw)):
                self.stamp.write_bytes(raw)
                self.assertEqual(self.probe(), 'UNKNOWN [SOURCE_METADATA]')

    def test_pointer_drift_after_read(self):
        loads = json.loads
        def drift(raw):
            self.active = False
            try:
                self.pointer.unlink(); self.pointer.symlink_to(self.root, target_is_directory=True)
            finally:
                self.active = True
            return loads(raw)
        with patch.object(json, 'loads', side_effect=drift):
            self.assertEqual(self.probe(), 'UNKNOWN [SOURCE_METADATA]')

    def test_changed_report_root_rejected(self):
        self.env['ROOT'] = self.root/'foreign'
        self.assertEqual(self.probe(), 'UNKNOWN [SOURCE_METADATA]')
        self.assertFalse(self.opens)

    def test_only_stdlib_import_and_no_process_network_application_calls(self):
        tree = ast.parse((HERE/'candidate_function.py').read_text())
        imports = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
        self.assertEqual(imports, ['stat'])
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        self.assertTrue(names.isdisjoint({'subprocess', 'socket', 'sqlite3', 'runpy', 'eval', 'exec', '__import__'}))

    def test_patch_only_changes_original_function(self):
        original = json.loads((HERE/'ACTUAL_CALLER_SOURCE.json').read_text())
        prefix = '# untouched\n'*(original['function_start']-1)
        suffix = '\n\ndef other_report_logic():\n    return "UNCHANGED"\n'
        target = self.root/'daily_report_v6.py'
        target.write_text(prefix+original['function']+suffix)
        subprocess.run(['patch', '-p0', '--batch', '--fuzz=0', '-i', str(HERE/'daily_report_v6.py.patch')],
                       cwd=self.root, check=True, capture_output=True, timeout=5)
        self.assertEqual(target.read_text(), prefix+(HERE/'candidate_function.py').read_text()+suffix)
        compile(target.read_text(), str(target), 'exec')

    def test_repository_function_matches_reviewed_candidate(self):
        source = HERE.parents[1] / 'runtime/hub/daily_report_v6.py'
        tree = ast.parse(source.read_text())
        actual = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name == 'hermes_runtime_version']
        self.assertEqual(len(actual), 1)
        candidate = ast.parse((HERE/'candidate_function.py').read_text()).body[0]
        self.assertEqual(ast.dump(actual[0]), ast.dump(candidate))


if __name__ == '__main__':
    unittest.main()
