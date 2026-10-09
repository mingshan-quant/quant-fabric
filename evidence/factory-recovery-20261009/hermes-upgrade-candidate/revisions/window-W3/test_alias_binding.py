import copy
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

B = Path(__file__).resolve().parent
s = importlib.util.spec_from_file_location('window_w2_alias', B / 'maintenance_window.py')
w = importlib.util.module_from_spec(s)
s.loader.exec_module(w)


class AliasTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=B)
        self.root = Path(self.temp.name).resolve()
        self.alias = self.root / '10_scripts/canonical_delivery_notification_dispatch.py'
        self.target = self.root / '09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py'
        self.alias.parent.mkdir(parents=True)
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(b'HERMES = "fixture"\n')
        self.target.chmod(0o755)
        self.link = '../09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py'
        self.alias.symlink_to(self.link)
        st = self.target.stat()
        self.binding = {'link_text': self.link, 'physical_target': str(self.target),
                        'sha256': w.digest(self.target), 'target_identity': {
                            'kind': 'regular-file', 'mode': 0o755,
                            'uid': st.st_uid, 'gid': st.st_gid, 'nlink': 1}}
        self.rows = {str(self.alias): w.digest(self.target)}
        self.bindings = {str(self.alias): self.binding}
        self.patcher = patch.object(w, 'KNOWN_ALIAS', {str(self.alias): {
            'link_text': self.link, 'physical_target': str(self.target)}})
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.temp.cleanup()

    def verify(self):
        w.verify_files(self.rows, self.bindings)

    def test_exact_alias_and_target_pass_without_modification(self):
        before = w.stat_identity(self.target.stat())
        self.verify()
        self.assertEqual(w.stat_identity(self.target.stat()), before)
        self.assertEqual(os.readlink(self.alias), self.link)

    def test_link_text_drift_even_equivalent_absolute_target(self):
        self.alias.unlink()
        self.alias.symlink_to(self.target)
        with self.assertRaisesRegex(RuntimeError, 'ALIAS_LINK_DRIFT'):
            self.verify()

    def test_hash_drift(self):
        self.target.write_bytes(b'changed\n')
        with self.assertRaisesRegex(RuntimeError, 'ALIAS_TARGET_HASH'):
            self.verify()

    def test_physical_target_binding_drift(self):
        self.binding['physical_target'] = str(self.root / 'elsewhere')
        with self.assertRaisesRegex(RuntimeError, 'BINDING_NOT_ALLOWED'):
            self.verify()

    def test_target_mode_drift(self):
        self.target.chmod(0o644)
        with self.assertRaisesRegex(RuntimeError, 'TARGET_IDENTITY_DRIFT'):
            self.verify()

    def test_target_becomes_symlink(self):
        actual = self.root / 'outside.py'
        self.target.rename(actual)
        self.target.symlink_to(actual)
        with self.assertRaises((RuntimeError, OSError)):
            self.verify()

    def test_directory_escape_target_parent(self):
        scripts = self.target.parent
        outside = self.root / 'redirected-scripts'
        scripts.rename(outside)
        scripts.symlink_to(outside)
        with self.assertRaisesRegex(RuntimeError, 'DIRECTORY_ESCAPE'):
            self.verify()

    def test_directory_escape_alias_parent(self):
        scripts = self.alias.parent
        outside = self.root / 'redirected-entry'
        scripts.rename(outside)
        scripts.symlink_to(outside)
        with self.assertRaisesRegex(RuntimeError, 'DIRECTORY_ESCAPE'):
            self.verify()

    def test_unknown_symlink_cannot_be_whitelisted_in_permit(self):
        other = self.root / 'other'
        other.symlink_to(self.target)
        with self.assertRaisesRegex(RuntimeError, 'UNKNOWN_ALIAS'):
            w.verify_files({str(other): w.digest(self.target)}, {str(other): self.binding})
        with self.assertRaisesRegex(RuntimeError, 'IDENTITY_DRIFT'):
            w.verify_files({str(other): w.digest(self.target)})

    def test_missing_binding_or_hash_disagreement(self):
        with self.assertRaisesRegex(RuntimeError, 'BINDING_REQUIRED'):
            w.verify_files(self.rows)
        self.binding['sha256'] = '0' * 64
        with self.assertRaisesRegex(RuntimeError, 'HASH_BINDING_MISMATCH'):
            self.verify()

    def test_alias_replaced_by_regular_file(self):
        self.alias.unlink()
        self.alias.write_bytes(self.target.read_bytes())
        with self.assertRaisesRegex(RuntimeError, 'LINK_DRIFT'):
            self.verify()


if __name__ == '__main__':
    unittest.main(verbosity=2)
