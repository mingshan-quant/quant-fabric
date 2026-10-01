import contextlib
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import handoff as H


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=H.HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source.py'
        self.source.write_bytes(b'PINNED_TEST_SOURCE\n')
        self.pin = H.digest(H.read(self.source))
        self.config = dict(native_dir=str(self.root / H.HUB_REL / 'native'),
                           a1=str(self.root / H.HUB_REL / 'a1.json'),
                           correction_custody=str(self.root / H.HUB_REL / 'correction.json'),
                           correction_sha256='b' * 64,
                           packing_sha256='a' * 64, run_id='unit-test')
        self.bindings = {key: {'fixture': key} for key in H.BINDINGS}
        self.validation = patch.object(H, 'validate', side_effect=self.validate_fixture)
        self.validation.start()
        self.addCleanup(self.validation.stop)

    def validate_fixture(self, root, config):
        raw = H.read(self.source, self.pin)
        return self.bindings, [dict(path=str(self.source), sha256=self.pin, bytes=len(raw))]

    def prepared(self):
        result = H.prepare(self.root, self.config)
        self.manifest = self.root / result['manifest']['path']
        self.manifest_sha = result['manifest']['sha256']
        self.prepared_sha = result['prepared']['sha256']
        return result

    def launch(self):
        return H.launch(self.root, self.manifest, self.manifest_sha, self.prepared_sha)

    def test_default_prepares_exact_seven_without_subprocess(self):
        args = ['handoff.py', '--native-dir', self.config['native_dir'], '--packing-sha256',
                self.config['packing_sha256'], '--a1', self.config['a1'], '--run-id', 'unit-test',
                '--correction-custody', self.config['correction_custody'], '--correction-sha256', 'b' * 64]
        with patch.object(H, 'ROOT', self.root), patch.object(H.socket, 'gethostname', return_value='cloud-hub-01'), \
                patch.object(H.sys, 'argv', args), patch.object(H.subprocess, 'run') as run, \
                contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(H.main(), 0)
        result = json.loads(stdout.getvalue())
        manifest = H.decode(H.read(self.root / result['manifest']['path']))
        self.assertEqual(set(manifest['qualification_bindings']), H.BINDINGS)
        self.assertFalse(manifest['independent_acceptance'])
        self.assertIn('request', result)
        self.assertIn('--property=MemoryMax=768M', result['argv'])
        run.assert_not_called()

    def test_exact_r6_argv_only_identity_locations_change(self):
        result = self.prepared()
        original = H.decode(H.read(H.HERE / 'r6-invocation.json', H.PINS['template']))['args']
        current = result['argv']
        old_out = str(H.ROOT / H.HUB_REL / 'deployment-contract-r6/acceptor-disposition-continuation')
        new_out = str(self.manifest.parent / 'acceptor')
        values = {'--run-id', '--attempt-id', '--authorization-ref'}
        self.assertEqual(len(current), len(original))
        for index, arg in enumerate(original):
            if index and original[index - 1] in values:
                continue
            expected = arg.replace(old_out, new_out).replace('qf-contract-disposition-r6-20260928',
                                                            'qf-r9-accept-unit-test')
            self.assertEqual(current[index], expected)
        self.assertEqual(current[current.index('--run-budget') + 1], '240')
        self.assertEqual(current[current.index('--model') + 1], 'deepseek-flash')

    def test_fresh_only_and_explicit_launch_identity(self):
        self.prepared()
        with self.assertRaisesRegex(ValueError, 'fresh_output_required'):
            H.prepare(self.root, self.config)
        with patch.object(H.socket, 'gethostname', return_value='cloud-hub-01'), \
                patch.object(H.sys, 'argv', ['handoff.py', '--launch', str(self.manifest)]), \
                patch.object(H.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'launch_identity_required'):
                H.main()
            run.assert_not_called()

    def test_input_or_request_drift_refuses_before_submission(self):
        self.prepared()
        with patch.object(H.subprocess, 'run') as run:
            self.source.write_bytes(b'DRIFT')
            with self.assertRaisesRegex(ValueError, 'hash:'):
                self.launch()
            self.source.write_bytes(b'PINNED_TEST_SOURCE\n')
            request = self.manifest.parent / 'acceptor/request.txt'
            request.write_bytes(b'CHANGED_REQUEST')
            with self.assertRaisesRegex(ValueError, 'hash:'):
                self.launch()
            run.assert_not_called()
        self.assertFalse((self.manifest.parent / 'launch-intent.json').exists())

    def test_failed_submission_preserved_and_cannot_retry(self):
        self.prepared()
        with patch.object(H.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, b'raw-out', b'raw-error')) as run, \
                contextlib.redirect_stdout(io.StringIO()):
            result = self.launch()
            self.assertEqual(result['status'], 'SUBMISSION_FAILED_OR_UNKNOWN_NOT_ACCEPTED')
            self.assertFalse(result['acceptance'])
            self.assertEqual(result['stderr'], 'raw-error')
            with self.assertRaisesRegex(ValueError, 'existing_launch_outputs'):
                self.launch()
            self.assertEqual(run.call_count, 1)
        self.assertTrue((self.manifest.parent / 'launch-intent.json').is_file())

    def test_receipt_write_failure_keeps_raw_outputs_and_intent(self):
        self.prepared()
        original_save = H.save

        def fail_receipt(path, value):
            if path.name == 'launch-receipt.json':
                raise OSError('TEST_DISK_FULL')
            original_save(path, value)

        def submitted(args, **kwargs):
            native = self.manifest.parent / 'acceptor/capture'
            native.mkdir()
            (native / 'stdout.raw').write_bytes(b'RETAIN_NATIVE')
            return subprocess.CompletedProcess(args, 0, b'submitted', b'')

        with patch.object(H, 'save', side_effect=fail_receipt), \
                patch.object(H.subprocess, 'run', side_effect=submitted), \
                contextlib.redirect_stdout(io.StringIO()) as stdout:
            with self.assertRaisesRegex(OSError, 'TEST_DISK_FULL'):
                self.launch()
        self.assertIn('NATIVE_SUBMITTED_NOT_ACCEPTED', stdout.getvalue())
        self.assertEqual((self.manifest.parent / 'acceptor/capture/stdout.raw').read_bytes(), b'RETAIN_NATIVE')
        self.assertTrue((self.manifest.parent / 'launch-intent.json').is_file())

    def test_frozen_external_pins_and_readonly_ref_boundary(self):
        r9 = H.HERE.parent.parent
        H.read(r9 / 'jev-evaluation-review/actual-run03-code-qualification.json', H.PINS['a1'])
        H.read(r9 / 'allocation-integration-r1/intake-release.json', H.PINS['release'])
        H.read(r9 / 'allocation-integration-r1/prepare_native_intake.py', H.PINS['intake_helper'])
        H.read(H.HERE / 'r6-invocation.json', H.PINS['template'])
        for path in ('../escape', '/absolute', '09_configs/hermes/.env', '15_hub_acceptance/key.pem', 'db.sqlite'):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'reference_scope'):
                H.checked_ref(self.root, dict(path=path, sha256='a' * 64))

    def test_actual_run03_a1_corrected_native_prepare_and_drift(self):
        self.validation.stop()
        r9 = H.HERE.parent.parent
        actual = r9 / 'actual-native-correction-r1'
        old = r9 / 'actual-hub-run03'
        original_read = H.read
        intake = H.decode(H.read(old / 'installed-finite-intake-r1/intake.json', H.PINS['intake']))
        source_pins = intake['source_pins']
        self.assertEqual(len(source_pins), 17)
        self.assertTrue(all(re.fullmatch(r'[a-z0-9_]+\.py', name) for name in source_pins))
        helper = r9 / 'allocation-integration-r1/prepare_native_intake.py'
        custody = H.custody_reader(helper)
        policy = H.decode(H.read(actual / 'installed-finite-intake-r1/native/policy.json'))
        resource = H.decode(H.read(actual / 'installed-finite-intake-r1/native/resource.json'))
        # Only unavailable host dependencies are stubs. All 17 sources, A1,
        # run03, intake, corrected packing and both raw captures are real bytes.
        external = {intake['predecessor_policy']['path'], resource['owner_source']['path'],
                    *(ref['path'] for ref in resource['source_references'])}
        stubs = {str(self.root / rel): b'TEST_ONLY_UNAVAILABLE_HOST_DEPENDENCY' for rel in external}
        stubs[str(self.root / '10_scripts/hub_canonical_accept.py')] = b'TEST_ONLY_NO_SIGNER'
        stubs[str(self.root / '00_root_seed/test-only-root.json')] = b'TEST_ONLY_ROOT'
        stubs[str(self.root / '00_root_seed/current_root_package.json')] = H.encoded(dict(
            path=str(self.root / '00_root_seed/test-only-root.json'), sha256=H.PINS['active_root']))
        overrides = {}

        def mapped_read(path, expected=None):
            path = Path(path)
            if str(path) in stubs:
                return stubs[str(path)]
            if path in overrides:
                data = overrides[path]
            elif path.exists():
                return original_read(path, expected)
            else:
                rel = path.relative_to(self.root)
                candidates = []
                if rel.is_relative_to(H.HUB_REL):
                    tail = rel.relative_to(H.HUB_REL)
                    candidates = [actual / tail, old / tail, r9 / tail]
                    if str(tail) == 'native-capture-r4/native_run.py':
                        candidates.append(r9.parent / 'native-run/native_run.py')
                elif rel.parts[0] == '10_scripts':
                    candidates = [r9 / base / rel for base in
                        ('allocation-integration-r1', 'versioned-integration-r2', 'hub-versioned-source/snapshot')]
                found = [p for p in candidates if p.is_file()
                         and (expected is None or H.digest(original_read(p)) == expected)]
                self.assertTrue(found, 'MISSING_REAL_FIXTURE:' + str(rel))
                data = original_read(found[0])
            H.require(expected is None or H.digest(data) == expected, 'hash:' + str(path))
            return data

        correction = actual / 'allocation-integration-r1/native-identity-repair-r1/correction-custody-r1.json'
        self.assertEqual(H.digest(H.read(correction)), '0be8d7e4056ee38284342504b559dd63b59844d285d64a8f2ace8fbaaab2d200')
        config = dict(native_dir=str(self.root / H.HUB_REL / 'installed-finite-intake-r1/native'),
            packing_sha256='99c1d97652157227ef452ec362ecf841c71754411b6904127d90379c53f6f9da',
            a1=str(self.root / H.HUB_REL / 'jev-evaluation-review/actual-run03-code-qualification.json'),
            correction_custody=str(self.root / H.HUB_REL / correction.relative_to(actual)),
            correction_sha256=H.digest(H.read(correction)), run_id='actual-structure-only')
        with patch.object(H, 'read', side_effect=mapped_read), \
                patch.object(H, 'custody_reader', return_value=custody), \
                patch.object(custody, 'raw', side_effect=lambda path, limit=1048576: mapped_read(path)), \
                patch.object(H.subprocess, 'run') as run:
            result = H.prepare(self.root, config)
            manifest_path = self.root / result['manifest']['path']
            manifest = H.decode(original_read(manifest_path))
            self.assertEqual(set(manifest['qualification_bindings']), H.BINDINGS)
            self.assertEqual(manifest['qualification_bindings']['source_pins'], source_pins)
            self.assertEqual(manifest['qualification_bindings']['decision']['sha256'],
                             '7332b95772b027d33293240ad322c12711d6515bf2228412ce5a4ba53a43a3e3')
            names = {row['path'] for row in manifest['files']}
            chain = H.decode(original_read(correction))
            required = [chain['supersedes']['choices'], chain['corrected_choices']]
            for capture in (chain['supersedes']['native_capture'], chain['corrected_native_capture']):
                required.extend(capture['files'].values())
            self.assertIn(config['correction_custody'], names)
            self.assertTrue(all(str(self.root / ref['path']) in names for ref in required))
            self.assertEqual(policy['budget']['max_model_seconds'], 300)
            overrides[self.root / '10_scripts/research_development_finite_allocation.py'] = b'DRIFT'
            with self.assertRaisesRegex(ValueError, 'hash:'):
                H.launch(self.root, manifest_path, result['manifest']['sha256'], result['prepared']['sha256'])
            run.assert_not_called()
        print('ACTUAL_STRUCTURE: 17 real source pins + A1/run03/intake/corrected packing + both complete native captures; prepare OK; source drift refused; no native launch. Host-only root/signer/Owner/predecessor reads stubbed.')


if __name__ == '__main__':
    unittest.main(verbosity=2)
