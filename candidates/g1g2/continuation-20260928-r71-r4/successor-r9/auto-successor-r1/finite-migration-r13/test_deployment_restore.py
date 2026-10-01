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
        self.out=r/'review';self.out.mkdir()
        self.out_patch=patch.object(D,'OUT',self.out);self.out_patch.start();self.addCleanup(self.out_patch.stop)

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

    def test_recovery_stop_failure_preserves_original_and_no_unsafe_restore(self):
        for writes_started in (False,True):
            with self.subTest(writes_started=writes_started),patch.object(D,'stop_owners',side_effect=TimeoutError('drain failed')),patch.object(D,'restore_files') as restore,patch.object(D,'command') as command:
                result=D.recover_after_failure(self.old,self.registry,b'before',b'after',writes_started,ValueError('original switch failure'))
            self.assertEqual(result['status'],'RECOVERY_REQUIRED')
            self.assertIn('original switch failure',result['original_error'])
            self.assertIn('drain failed',result['recovery_errors']['stop'])
            restore.assert_not_called();command.assert_not_called()
            self.assertTrue(Path(result['receipt_path']).exists())
            self.assertEqual(self.db.read_bytes(),b'later production database writes')

    def test_restore_conflict_does_not_restart_mixed_runtime(self):
        with patch.object(D,'stop_owners'),patch.object(D,'restore_files',side_effect=RuntimeError('CAS conflict')),patch.object(D,'command') as command:
            result=D.recover_after_failure(self.old,self.registry,b'before',b'after',True,ValueError('switch failure'))
        self.assertEqual(result['status'],'RECOVERY_REQUIRED')
        self.assertIn('CAS conflict',result['recovery_errors']['restore'])
        command.assert_not_called()

    def test_observed_recovery_restores_code_not_later_database(self):
        with patch.object(D,'stop_owners'),patch.object(D,'command'),patch.object(D,'owner_readiness_budget',return_value=90),patch.object(D,'start_owners_serialized',return_value={'ok':True}) as startup:
            result=D.recover_after_failure(self.old,self.registry,b'before',b'after',True,ValueError('switch failure'))
        startup.assert_called_once_with(90)
        self.assertEqual(result['status'],'AFFECTED_CODE_AND_OWNERS_RESTORED')
        self.assertEqual(self.code.read_bytes(),b'old healthy code')
        self.assertEqual(self.registry.read_bytes(),b'before')
        self.assertEqual(self.db.read_bytes(),b'later production database writes')

    def test_recovery_receipt_failure_does_not_mask_original(self):
        with patch.object(D,'stop_owners',side_effect=TimeoutError('drain failed')),patch.object(D,'atomic',side_effect=OSError('disk failure')):
            result=D.recover_after_failure(self.old,self.registry,b'before',b'after',True,ValueError('original switch failure'))
        self.assertEqual(result['status'],'RECOVERY_REQUIRED')
        self.assertIn('original switch failure',result['original_error'])
        self.assertIn('disk failure',result['receipt_persistence_error'])
