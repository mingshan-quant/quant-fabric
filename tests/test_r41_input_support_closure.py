"""Execute the staged read-only functions; no bot, market or credential IO."""
from datetime import timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build_input_support import build, PIN
from tools import build_input_support as support


class SupportClosure(unittest.TestCase):
    def source(self, root, *, frozen=True):
        source = root / 'source'
        for relative in PIN:
            path = source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((ROOT / relative).read_bytes())
        if frozen:
            path = source / support.FROZEN_CONSUMER
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((ROOT / support.FROZEN_CONSUMER).read_bytes())
        return source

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

    def test_old_and_reviewed_current_sources_generate_identical_complete_support(self):
        with tempfile.TemporaryDirectory(prefix='qf-support-compat-') as directory:
            root = Path(directory).resolve()
            source = self.source(root)
            current = source / support.CONSUMER
            frozen = source / support.FROZEN_CONSUMER
            self.assertEqual(support.CURRENT_CONSUMER_SHA256,
                             '75802551c9c9241d2425d960da3d13179e0c6089c5047f0ca1f3c7a2560c1b64')
            self.assertEqual(support.FT10_CONSUMER_SHA256,
                             'ba703448e6e774e1f54ee65bc5bc6c0db268b5e53e06e02c281f62f87fb51c63')
            current_sha = hashlib.sha256(current.read_bytes()).hexdigest()
            self.assertIn(current_sha, (support.CURRENT_CONSUMER_SHA256,
                                       support.FT10_CONSUMER_SHA256))
            new_output, old_output = root / 'new-support', root / 'old-support'
            new_manifest = build(source, new_output)
            current.write_bytes(frozen.read_bytes())
            old_manifest = build(source, old_output)
            self.assertEqual(new_manifest, old_manifest)
            def files(path):
                return {p.relative_to(path).as_posix(): p.read_bytes() for p in path.rglob('*')
                        if p.is_file() and p.name != 'BUILD_RECEIPT.json'}
            self.assertEqual(files(new_output), files(old_output))
            new_receipt = json.loads((new_output / 'BUILD_RECEIPT.json').read_bytes())
            old_receipt = json.loads((old_output / 'BUILD_RECEIPT.json').read_bytes())
            new_source = new_receipt.pop('consumer_source')
            old_source = old_receipt.pop('consumer_source')
            self.assertEqual(new_receipt, old_receipt)
            self.assertEqual(new_receipt['source_sha256'], PIN)
            self.assertEqual(new_receipt['daily_support_sha256'], new_manifest)
            for receipt in (new_source, old_source):
                self.assertEqual(receipt['current_path'], str(current))
                self.assertEqual(receipt['selected_sha256'], PIN[support.CONSUMER])
                self.assertEqual(receipt['selected_commit'], support.FROZEN_CONSUMER_COMMIT)
            self.assertEqual(new_source['current_sha256'], current_sha)
            self.assertEqual(new_source['selection'], 'frozen_f583_json_compat')
            self.assertEqual(new_source['selected_path'], str(frozen))
            self.assertEqual(old_source['current_sha256'], PIN[support.CONSUMER])
            self.assertEqual(old_source['selection'], 'current_pinned')
            self.assertEqual(old_source['selected_path'], str(current))

    def test_original_current_source_needs_no_compatibility_fixture(self):
        with tempfile.TemporaryDirectory(prefix='qf-support-original-') as directory:
            root = Path(directory).resolve()
            source = self.source(root, frozen=False)
            (source / support.CONSUMER).write_bytes((ROOT / support.FROZEN_CONSUMER).read_bytes())
            self.assertFalse((source / support.FROZEN_CONSUMER).exists())
            build(source, root / 'support')

    def test_unreviewed_current_source_cannot_fall_back_to_valid_fixture(self):
        with tempfile.TemporaryDirectory(prefix='qf-support-current-drift-') as directory:
            root = Path(directory).resolve()
            source = self.source(root)
            current = source / support.CONSUMER
            current.write_bytes(current.read_bytes() + b'\n# SYNTHETIC_CURRENT_DRIFT\n')
            output = root / 'support'
            with self.assertRaisesRegex(ValueError, '^pinned_source_changed:executor/freqtrade_consumer.py$'):
                build(source, output)
            self.assertFalse(output.exists())

    def test_current_consumer_symlink_is_not_an_accepted_source(self):
        with tempfile.TemporaryDirectory(prefix='qf-support-current-link-') as directory:
            root = Path(directory).resolve()
            source = self.source(root)
            current = source / support.CONSUMER
            target = root / 'reviewed-consumer.py'; target.write_bytes(current.read_bytes())
            current.unlink(); current.symlink_to(target)
            output = root / 'support'
            with self.assertRaisesRegex(ValueError, '^physical_source_required$'):
                build(source, output)
            self.assertFalse(output.exists())

    def test_changed_missing_or_linked_frozen_source_is_not_used(self):
        for kind in ('changed', 'missing', 'symlink'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory(prefix='qf-support-frozen-') as directory:
                root = Path(directory).resolve()
                source = self.source(root)
                frozen = source / support.FROZEN_CONSUMER
                raw = frozen.read_bytes()
                if kind == 'changed':
                    frozen.write_bytes(raw + b'\n')
                    message = '^frozen_consumer_source_changed$'
                elif kind == 'missing':
                    frozen.unlink()
                    message = '^physical_source_required$'
                else:
                    target = root / 'original-consumer.py'; target.write_bytes(raw)
                    frozen.unlink(); frozen.symlink_to(target)
                    message = '^physical_source_required$'
                output = root / 'support'
                with self.assertRaisesRegex(ValueError, message):
                    build(source, output)
                self.assertFalse(output.exists())

    def test_reviewed_hash_alone_cannot_bypass_exact_json_function_comparison(self):
        with tempfile.TemporaryDirectory(prefix='qf-support-function-drift-') as directory:
            root = Path(directory).resolve()
            source = self.source(root)
            current = source / support.CONSUMER
            raw = current.read_bytes()
            self.assertIn(b'ensure_ascii=False', raw)
            changed = raw.replace(b'ensure_ascii=False', b'ensure_ascii=True', 1)
            current.write_bytes(changed)
            output = root / 'support'
            with patch.object(support, 'CURRENT_CONSUMER_SHA256', hashlib.sha256(changed).hexdigest()):
                with self.assertRaisesRegex(ValueError, '^consumer_json_source_changed$'):
                    build(source, output)
            self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
