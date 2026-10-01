"""No systemd, paid calls, signing, production locks or deployment."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('fenced_adapter',Path(__file__).with_name('deploy_fenced.py'))
X=importlib.util.module_from_spec(spec);spec.loader.exec_module(X)

class FenceArgumentTests(unittest.TestCase):
    def test_stream_and_integer_skip_only_live_same_inode_fence(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'lock'
            with path.open('a') as held, path.open('a') as redundant:
                stat=os.fstat(held.fileno())
                shim=X.make_reentrant({path:(stat.st_dev,stat.st_ino,held)})
                with patch.object(X.os,'readlink',return_value=str(path)),patch.object(X.fcntl,'flock') as flock:
                    shim(redundant,X.fcntl.LOCK_EX|X.fcntl.LOCK_NB)
                    shim(redundant.fileno(),X.fcntl.LOCK_EX|X.fcntl.LOCK_NB)
                    flock.assert_not_called()

    def test_wrong_inode_and_closed_outer_descriptor_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'lock'
            other=Path(directory)/'different-inode'
            with path.open('a') as held, other.open('a') as wrong:
                stat=os.fstat(held.fileno())
                shim=X.make_reentrant({path:(stat.st_dev,stat.st_ino,held)})
                with patch.object(X.os,'readlink',return_value=str(path)),patch.object(X.fcntl,'flock') as flock:
                    with self.assertRaisesRegex(ValueError,'inode_changed'):
                        shim(wrong,X.fcntl.LOCK_EX|X.fcntl.LOCK_NB)
                    held.close()
                    with self.assertRaisesRegex(ValueError,'descriptor_closed'):
                        shim(wrong,X.fcntl.LOCK_EX|X.fcntl.LOCK_NB)
                    flock.assert_not_called()

    def test_unrelated_fence_and_nonredundant_operation_use_original_flock(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'lock'
            with path.open('a') as stream:
                shim=X.make_reentrant({})
                with patch.object(X.os,'readlink',return_value=str(path)),patch.object(X.fcntl,'flock') as flock:
                    shim(stream,X.fcntl.LOCK_EX|X.fcntl.LOCK_NB)
                    flock.assert_called_once_with(stream.fileno(),X.fcntl.LOCK_EX|X.fcntl.LOCK_NB)

if __name__=='__main__':
    unittest.main()
