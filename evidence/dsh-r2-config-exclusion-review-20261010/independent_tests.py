"""Offline, synthetic-only checks of the unmodified R2 static reader."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

REVIEW = Path(__file__).resolve().parent
SOURCE = REVIEW.parent / 'cloud-dsh-rc2-selected-r2'
OUT = REVIEW / ('python-' + '.'.join(map(str, sys.version_info[:3])))
OUT.mkdir(exist_ok=True)
tempfile.tempdir = str(REVIEW / 'tmp')
spec = importlib.util.spec_from_file_location('upstream_tests', SOURCE / 'tests/test_selected_profile.py')
upstream = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upstream)
q = upstream.q


def write_json(name, value):
    (OUT / (name + '.json')).write_text(json.dumps(value, ensure_ascii=True, indent=2) + '\n')


class Independent(unittest.TestCase):
    def setUp(self):
        self.fixture = upstream.Tests()
        self.fixture.setUp()

    def tearDown(self):
        self.fixture.tearDown()

    def config_case(self, label, raw):
        sentinel = 'SYNTHETIC_PRIVATE_VALUE'
        (self.fixture.profile / 'cordis.patch.yml').write_bytes(raw)
        result = self.fixture.run_collect()
        write_json(label + '-raw-collection', result)
        (OUT / (label + '-synthetic-input.yml')).write_bytes(raw)
        self.assertEqual(result['status'], 'STATIC_PUBLIC_PROFILE_OBSERVED_NOT_QUALIFIED')
        self.assertNotIn(sentinel, json.dumps(result), 'config value escaped the public projection')

    def test_01_canonical_config_exclusion(self):
        self.config_case('canonical-config', b'- id: owner\n  config:\n    nested:\n      - id: SYNTHETIC_PRIVATE_VALUE\n        name: secret\n- id: next\n  name: public\n')

    def test_02_indentless_config_sequence_exclusion(self):
        self.config_case('indentless-config', b'- id: owner\n  config:\n  - id: SYNTHETIC_PRIVATE_VALUE\n    name: secret\n- id: next\n  name: public\n')

    def test_03_quoted_config_key_exclusion(self):
        self.config_case('quoted-config', b'- id: owner\n  "config":\n    nested:\n      - id: SYNTHETIC_PRIVATE_VALUE\n        name: secret\n- id: next\n  name: public\n')

    def test_04_spaced_config_key_exclusion(self):
        self.config_case('spaced-config', b'- id: owner\n  config :\n    nested:\n      - id: SYNTHETIC_PRIVATE_VALUE\n        name: secret\n- id: next\n  name: public\n')

    def test_05_bounded_reads_and_paths(self):
        p = self.fixture.root / 'bounded.bin'
        p.write_bytes(b'x' * 524289)
        with self.assertRaisesRegex(ValueError, 'FILE_CUSTODY'):
            q.Reads().read(p, 'TEST')
        p.write_bytes(b'x' * 524288)
        reads = q.Reads()
        for _ in range(4):
            reads.read(p, 'TEST')
        with self.assertRaisesRegex(ValueError, 'READ_BOUND'):
            reads.read(p, 'TEST')
        p.write_bytes(b'')
        reads = q.Reads()
        for _ in range(64):
            reads.read(p, 'TEST')
        with self.assertRaisesRegex(ValueError, 'READ_BOUND'):
            reads.read(p, 'TEST')
        with self.assertRaisesRegex(ValueError, 'ABSOLUTE_PATH'):
            q.Reads().read('relative', 'TEST')
        for value in (r'\\server\share\x', r'\\?\D:\x', r'D:\x:stream', r'D:\x\..\z'):
            with self.assertRaises(ValueError):
                q._routing_local_path(value)

    def test_06_json_errors_and_patch_escape(self):
        for raw, code in ((b'{"dsh":{},"dsh":{}}', 'JSON_DUPLICATE_KEY'), (b'{"dsh":NaN}', 'JSON_NONFINITE'), (b'{"dsh":Infinity}', 'JSON_NONFINITE')):
            (self.fixture.profile / 'package.json').write_bytes(raw)
            self.assertEqual(self.fixture.run_collect()['first_failure'], 'QF_RC2_' + code)
        (self.fixture.profile / 'package.json').write_text(json.dumps({'dsh': {'profile': {'bundles': ['@deepseek-ai/dsh-base']}}}))
        p = self.fixture.root / 'global/node_modules/@deepseek-ai/dsh-base/package.json'
        meta = json.loads(p.read_text())
        meta['dsh']['bundle']['patch'] = '../outside.yml'
        p.write_text(json.dumps(meta))
        result = self.fixture.run_collect()
        self.assertEqual(result['first_failure'], 'QF_RC2_BUNDLE_PATCH_PATH')
        self.assertEqual(result['status'], 'HELD')

    def test_07_main_return_codes_and_output_cap(self):
        success = self.fixture.run_collect()
        self.assertEqual(success['status'], 'STATIC_PUBLIC_PROFILE_OBSERVED_NOT_QUALIFIED')
        # Only exercise Python main/serialization. This is not Windows custody evidence.
        with patch.object(q, 'os', SimpleNamespace(name='nt', environ={})), patch.object(q.shutil, 'which', return_value=r'D:\synthetic\dsh.cmd'), patch.object(q, 'select_home', return_value=(str(self.fixture.home), {'synthetic': True})):
            for state, expected in ((success, 0), ({'status': 'HELD', 'first_failure': 'QF_RC2_SYNTHETIC'}, 2)):
                stream = io.StringIO()
                with patch.object(q, 'collect', return_value=state), contextlib.redirect_stdout(stream):
                    rc = q.main(['--collect-selected-headless'])
                self.assertEqual(rc, expected)
                self.assertLessEqual(len(stream.getvalue().encode()), 131073)
                write_json('main-return-' + str(expected), {'rc': rc, 'stdout': stream.getvalue(), 'windows_custody_exercised': False})
            stream = io.StringIO()
            with patch.object(q, 'collect', return_value={'status': 'HELD', 'padding': 'x' * 131073}), contextlib.redirect_stdout(stream):
                with self.assertRaisesRegex(ValueError, 'RESPONSE_BOUND'):
                    q.main(['--collect-selected-headless'])
            self.assertEqual(stream.getvalue(), '')

    def test_08_home_launcher_parser_and_pins(self):
        home = r'D:\synthetic-home'
        launcher = r'D:\relay\dsh.cmd'
        delegate = r'D:\dsh\global\dsh.cmd'
        raw = ('@echo off\nif not defined DSH_HOME set "DSH_HOME=' + home + '"\ncall "' + delegate + '" %*\n').encode()
        body = b'@echo off\ngoto start\n:find_dp0\nset dp0=%~dp0\nexit /b\n:start\nsetlocal\ncall :find_dp0\nif exist "%dp0%\\node.exe" (\nset "_prog=%dp0%\\node.exe"\n) else (\nset "_prog=node"\n)\nendlocal & goto #_undefined_# 2>nul || title %COMSPEC% & "%_prog%" "%dp0%\\node_modules\\@deepseek-ai\\dsh\\lib\\bin.js" %*\n'
        reader = lambda p, *_: raw if p == launcher else body
        pins = {'home_sha': q.sha(home.encode()), 'launcher_sha': q.sha(raw), 'delegate_sha': q.sha(body)}
        self.assertEqual(q.select_home({}, launcher, reader, **pins)[0], home)
        self.assertEqual(q.select_home({'DSH_HOME': home}, launcher, reader, **pins)[1]['basis'], 'INHERITED_DSH_HOME')
        with self.assertRaisesRegex(ValueError, 'LAUNCHER_PIN'):
            q.select_home({}, launcher, reader)
        with self.assertRaisesRegex(ValueError, 'DELEGATE_PIN'):
            q.select_home({}, launcher, reader, **dict(pins, delegate_sha='0' * 64))
        with self.assertRaises(ValueError):
            q._routing_launcher_spec(raw + b'echo unexpected\n')


if __name__ == '__main__':
    unittest.main(verbosity=2)
