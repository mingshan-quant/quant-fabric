"""Runner preparation only. Never launch Hermes or invoke acceptance helpers."""
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import run_review as runner


class PrepTests(unittest.TestCase):
    def setUp(self):
        self.bindings = json.loads((runner.HERE/'bindings.template.json').read_bytes())
        def replace(value):
            if isinstance(value, dict):
                return {k: replace(v) for k, v in value.items()}
            if isinstance(value, list):
                return [replace(v) for v in value]
            return 'a'*64 if value == 'MAIN_SUPPLIES_AFTER_COMBINED_FREEZE' else value
        self.bindings = replace(self.bindings)

    def test_complete_bindings(self):
        refs, deadline = runner.validate(self.bindings)
        self.assertEqual(len(refs), 11)
        self.assertIsNotNone(deadline.tzinfo)

    def test_unfilled_template_cannot_launch(self):
        with self.assertRaises(ValueError):
            runner.validate(json.loads((runner.HERE/'bindings.template.json').read_bytes()))

    def test_exact_six_modules(self):
        self.bindings['modules'].pop()
        with self.assertRaisesRegex(ValueError, 'exactly_six'):
            runner.validate(self.bindings)

    def test_wrong_worker(self):
        self.bindings['worker']['version'] = '1.1.23.131'
        with self.assertRaisesRegex(ValueError, 'worker132'):
            runner.validate(self.bindings)

    def test_secret_and_nonpublic_paths_rejected_before_read(self):
        for path in ['/opt/quant-fabric/09_configs/hermes/keys/unknown',
                     '/opt/quant-fabric/04_reports/signing_key.json', '/tmp/manifest.json',
                     '/opt/quant-fabric/04_reports/../09_configs/secret']:
            with self.subTest(path=path):
                value = copy.deepcopy(self.bindings)
                value['manifest']['path'] = path
                with self.assertRaises(ValueError):
                    runner.validate(value)

    def test_native_bounds(self):
        cmd = runner.command(Path('/explicit/request.md'))
        self.assertIn('600s', cmd)
        self.assertEqual(cmd[cmd.index('--max-turns')+1], '30')
        self.assertEqual(cmd[cmd.index('--run-budget')+1], '570')
        self.assertNotIn('--yolo', cmd)

    def test_dry_run_never_launches_or_reads_remote_inputs(self):
        with tempfile.TemporaryDirectory(dir=runner.HERE) as temporary:
            path = Path(temporary)/'bindings.json'
            path.write_text(json.dumps(self.bindings))
            with patch.object(sys, 'argv', ['run_review.py', '--bindings', str(path)]), \
                    patch.object(runner.subprocess, 'Popen', side_effect=AssertionError('forbidden launch')), \
                    patch.object(runner.subprocess, 'check_output', side_effect=AssertionError('forbidden process')), \
                    patch.object(runner, 'digest_file', side_effect=AssertionError('forbidden remote read')), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                runner.main()
            result = json.loads(output.getvalue())
            self.assertFalse(result['launched'])
            self.assertTrue(result['prepared_only'])
            self.assertNotIn('{{BINDINGS_JSON}}', result['request'])

    def test_prompt_commands_and_reserve(self):
        text = (runner.HERE/'REVIEW_REQUEST.template.md').read_text()
        self.assertIn('canonical_delivery_registry.py --refresh', text)
        self.assertIn('--decision "$DECISION" --notes "$NOTES" --validate-only', text)
        self.assertIn('final 120 seconds AND at least eight turns', text)
        self.assertIn('PARTIAL/REJECT remains unsigned', text)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(PrepTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    receipt = dict(passed=result.wasSuccessful(), tests=result.testsRun, optimized=bool(sys.flags.optimize),
                   hermes_launches=0, model_calls=0, key_reads=0, implementation_changes=0,
                   signatures=0, registry_writes=0, acceptance=False)
    (runner.HERE/('tests-O.json' if sys.flags.optimize else 'tests.json')).write_text(json.dumps(receipt,indent=2)+'\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
