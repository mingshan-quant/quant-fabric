import tempfile
import unittest
from pathlib import Path
from deploy_guidance_note import replace


class GuidanceCAS(unittest.TestCase):
    def test_write_readback_and_conditional_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'note'
            path.write_bytes(b'old')
            path.chmod(0o640)
            replace(path, b'old', b'new')
            self.assertEqual(path.read_bytes(), b'new')
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            replace(path, b'new', b'old')
            self.assertEqual(path.read_bytes(), b'old')

    def test_conflict_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'note'
            path.write_bytes(b'concurrent')
            with self.assertRaises(ValueError):
                replace(path, b'expected', b'replacement')
            self.assertEqual(path.read_bytes(), b'concurrent')
            self.assertEqual(list(Path(folder).glob('.guidance-cas-*')), [])

    def test_symlink_is_not_replaced(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'target'
            target.write_bytes(b'old')
            link = Path(folder) / 'note'
            link.symlink_to(target)
            with self.assertRaises(ValueError):
                replace(link, b'old', b'new')
            self.assertTrue(link.is_symlink())
            self.assertEqual(target.read_bytes(), b'old')


if __name__ == '__main__':
    unittest.main()
