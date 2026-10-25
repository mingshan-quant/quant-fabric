"""Execute the staged read-only functions; no bot, market or credential IO."""
from datetime import timezone
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build_input_support import build, PIN


class SupportClosure(unittest.TestCase):
    def test_staged_utc_accepts_only_real_utc_and_keeps_readonly_surface(self):
        with tempfile.TemporaryDirectory(prefix='qf-input-support-') as directory:
            output = Path(directory).resolve() / 'support'
            build(ROOT, output)
            spec = importlib.util.spec_from_file_location('staged_support', output / 'qf_daily_readonly_support.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertEqual(module.utc('2026-10-25T15:08:24.514Z').tzinfo, timezone.utc)
            for value in ('2026-10-25T23:08:24+08:00', '2026-02-30T00:00:00Z', None):
                with self.subTest(value=value), self.assertRaises(module.ContractError):
                    module.utc(value)
            self.assertTrue(callable(module.collect_native))
            self.assertTrue(callable(module.public_quotes))
            self.assertNotIn('executor/account_native_root.py', {str(p.relative_to(output)) for p in output.rglob('*.py')})

    def test_source_drift_is_rejected_before_output_even_after_pin_update(self):
        with tempfile.TemporaryDirectory(prefix='qf-support-source-') as directory:
            source = Path(directory).resolve() / 'source'
            for relative in PIN:
                path = source / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((ROOT / relative).read_bytes())
            path = source / 'executor/freqtrade_supervisor.py'
            path.write_bytes(path.read_bytes() + b'\n# SYNTHETIC_SOURCE_DRIFT\n')
            output = Path(directory).resolve() / 'support'
            with self.assertRaisesRegex(ValueError, 'pinned_source_changed:executor/freqtrade_supervisor.py'):
                build(source, output)
            self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
