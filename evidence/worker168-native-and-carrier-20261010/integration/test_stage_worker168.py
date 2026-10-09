"""Pure staging identity negatives; no transport or publisher invocation."""
import hashlib
import json
from pathlib import Path
import unittest

from stage_worker168 import validate_manifest_bindings


class StagingManifestBindingTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).parent / 'worker168-readonly-diagnostic/built/prepared/local-worker-client_windows_v1.1.23.168_manifest.json'
        self.manifest = json.loads(path.read_bytes())
        self.review = {
            'source_hash': self.manifest['source_hash'],
            'manifest_identity_hash': hashlib.sha256(json.dumps(
                self.manifest, sort_keys=True, ensure_ascii=False,
                separators=(',', ':')).encode()).hexdigest(),
        }

    def test_exact_bindings(self):
        validate_manifest_bindings(self.review, self.manifest)

    def test_missing_source(self):
        self.review.pop('source_hash')
        with self.assertRaisesRegex(ValueError, 'source_hash'):
            validate_manifest_bindings(self.review, self.manifest)

    def test_wrong_source(self):
        self.review['source_hash'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'source_hash'):
            validate_manifest_bindings(self.review, self.manifest)

    def test_missing_manifest_identity(self):
        self.review.pop('manifest_identity_hash')
        with self.assertRaisesRegex(ValueError, 'manifest_identity_hash'):
            validate_manifest_bindings(self.review, self.manifest)

    def test_wrong_manifest_identity(self):
        self.review['manifest_identity_hash'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'manifest_identity_hash'):
            validate_manifest_bindings(self.review, self.manifest)

    def test_raw_manifest_hash_is_not_canonical_identity(self):
        self.review['manifest_identity_hash'] = hashlib.sha256(
            json.dumps(self.manifest, indent=2).encode()).hexdigest()
        with self.assertRaisesRegex(ValueError, 'manifest_identity_hash'):
            validate_manifest_bindings(self.review, self.manifest)


if __name__ == '__main__':
    unittest.main(verbosity=2)
