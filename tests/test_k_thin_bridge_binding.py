"""Narrow real-source comparison for R2 -> R3 binding; no runtime authority."""
from pathlib import Path
import ast
import hashlib
import importlib.util
import json
import tempfile
import unittest
from unittest.mock import patch

W = Path(__file__).resolve().parents[1]
D = W/'tools/root_ops/owned_governed_thin_bridge/r3'
R2 = W/'tools/root_ops/owned_governed_thin_bridge/r2/generated'
spec = importlib.util.spec_from_file_location('fixed_actual_profile_binding', D/'bind_actual_RUN517_profile.Source.py')
binder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(binder)
# Explicit temporary Source-profile fixture; no Root configuration.
_CI_profile = tempfile.TemporaryDirectory(prefix='qf-thin-profile-SYNTHETIC-only-')
_CI_run = Path(_CI_profile.name).resolve()
(_CI_run/'profile.json').write_bytes((W/'evidence/k-published-recovery/RUN-profile.original.json').read_bytes())
binder.R2 = W/'tools/root_ops/owned_governed_thin_bridge/r2'
binder.RUN = _CI_run


class ActualProfileBinding(unittest.TestCase):
    def test_three_literal_only_complete_module_AST(self):
        before = (R2/'observer_owned_governed_entry.Source.py').read_text()
        after = (D/'generated/observer_owned_governed_entry.Source.py').read_text()
        replaced = before
        for old, new in ((binder.OLD_ENTRY,binder.NEW_ENTRY),(binder.OLD_PROFILE,binder.NEW_PROFILE),
                         (binder.OLD_SHA,binder.NEW_SHA)):
            self.assertEqual(replaced.count(old),1)
            replaced = replaced.replace(old,new,1)
        self.assertEqual(after,replaced)
        self.assertFalse('import ast\n' in after or 'import symtable\n' in after)
        def dump_functions(text):
            return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(text).body
                    if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
        self.assertEqual(dump_functions(before),dump_functions(after))

    def test_create_only_rebuild_and_owner_pin_exact(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)/'new'
            with patch.object(binder,'OUT',output):
                binder.main()
                for source in (D/'generated').iterdir():
                    self.assertEqual(source.read_bytes(),(output/source.name).read_bytes())
                with self.assertRaises(FileExistsError):
                    binder.main()
        owner=json.loads((D/'generated/RUN-owner-scope.json').read_bytes())
        old_owner=json.loads((R2/'RUN-owner-scope.json').read_bytes())
        self.assertEqual(owner['import_modules'],old_owner['import_modules'])
        self.assertEqual(set(owner['import_modules']),{'main'})
        raw=(D/'generated/observer_owned_governed_entry.Source.py').read_bytes()
        self.assertEqual(owner['entrypoints'],{'/opt/quant-fabric/'+binder.NEW_ENTRY:
                                             hashlib.sha256(raw).hexdigest()})


if __name__ == '__main__':
    unittest.main(verbosity=2)
