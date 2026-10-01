import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('scoped_deploy',Path(__file__).with_name('deploy_accepted.py'))
D=importlib.util.module_from_spec(spec);spec.loader.exec_module(D)


class Recovery(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        r=Path(self.t.name).resolve()
        self.registry=r/'registry.json';self.code=r/'code.py';self.extra=r/'added.py';self.db=r/'live.db'
        self.registry.write_bytes(b'after');self.code.write_bytes(b'new code')
        self.extra.write_bytes(b'new module');self.db.write_bytes(b'later production database writes')
        self.old={self.code:(b'old healthy code',0o640),self.extra:None}

    def test_restore_only_affected_files_preserves_later_database(self):
        D.restore_files(self.old,self.registry,b'before',b'after')
        self.assertEqual(self.code.read_bytes(),b'old healthy code')
        self.assertEqual(self.registry.read_bytes(),b'before')
        self.assertFalse(self.extra.exists())
        self.assertEqual(self.db.read_bytes(),b'later production database writes')
        self.assertEqual(self.code.stat().st_mode & 0o777,0o640)

    def test_concurrent_registry_change_stops_without_overwrite(self):
        self.registry.write_bytes(b'unrelated live change')
        with self.assertRaisesRegex(RuntimeError,'conflict'):
            D.restore_files(self.old,self.registry,b'before',b'after')
        self.assertEqual(self.registry.read_bytes(),b'unrelated live change')
        self.assertEqual(self.code.read_bytes(),b'new code')

    def test_atomic_fsync_failure_cannot_poison_rollback_temp(self):
        with patch.object(D.os,'fsync',side_effect=OSError('injected disk failure')):
            with self.assertRaises(OSError):D.atomic(self.code,b'failed partial change')
        self.assertEqual(list(self.code.parent.glob('.*consumer-migration-*')),[])
        D.restore_files(self.old,self.registry,b'before',b'after')
        self.assertEqual(self.code.read_bytes(),b'old healthy code')
        self.assertEqual(self.db.read_bytes(),b'later production database writes')

    def test_replace_failure_cannot_poison_rollback_temp(self):
        with patch.object(D.os,'replace',side_effect=OSError('injected replacement failure')):
            with self.assertRaises(OSError):D.atomic(self.code,b'failed change')
        D.restore_files(self.old,self.registry,b'before',b'after')
        self.assertEqual(self.code.read_bytes(),b'old healthy code')
