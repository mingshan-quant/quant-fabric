"""Run revised fixtures with preexisting duplicate editable registrations."""
from pathlib import Path
import subprocess
import sys
import unittest

CHILD = r'''
import sys, unittest
from types import ModuleType
from editable_observation import MODULE,PLACEHOLDER
old = ModuleType(MODULE)
exec('class _EditableNamespaceFinder:\n @classmethod\n def _path_hook(cls,path):\n  raise ImportError\n', old.__dict__)
sys.modules[MODULE]=old
sys.path.extend([PLACEHOLDER,PLACEHOLDER])
sys.path_hooks.extend([old._EditableNamespaceFinder._path_hook]*2)
before_path=list(sys.path); before_hooks=list(sys.path_hooks)
suite=unittest.defaultTestLoader.loadTestsFromName('test_editable_observation')
result=unittest.TextTestRunner(verbosity=2).run(suite)
assert sys.path==before_path and sys.path_hooks==before_hooks
assert sys.modules[MODULE] is old
sys.exit(not result.wasSuccessful())
'''

class PreexistingEditable(unittest.TestCase):
    def test_duplicate_inherited_registration_is_isolated_and_restored(self):
        run=subprocess.run([sys.executable,'-B','-c',CHILD], cwd=Path(__file__).parent,
                           capture_output=True,text=True,timeout=10)
        self.assertEqual(run.returncode,0,run.stdout+run.stderr)
        self.assertIn('Ran 6 tests',run.stderr)

if __name__=='__main__':unittest.main()
