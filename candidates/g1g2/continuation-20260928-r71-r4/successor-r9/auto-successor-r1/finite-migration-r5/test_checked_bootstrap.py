import hashlib
import importlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "10_scripts"))
import research_consumer_bootstrap as guard


class CheckedBootstrap(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        folder = self.root / "10_scripts"
        folder.mkdir()
        self.path = folder / "isolated_qf_guard_probe.py"
        self.path.write_bytes(b"answer = 42\n")
        self.pin = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.addCleanup(sys.modules.pop, "isolated_qf_guard_probe", None)

    def install(self):
        finder = guard.install(self.root, {self.path.name: self.pin})
        self.addCleanup(sys.meta_path.remove, finder)
        return finder

    def test_checked_source_load_carries_actual_identity(self):
        self.install()
        value = importlib.import_module(self.path.stem)
        self.assertEqual(value.answer, 42)
        self.assertEqual(value._QF_VERIFIED_SOURCE_SHA, self.pin)
        self.assertEqual(Path(value.__file__), self.path)

    def test_mutation_rejected_before_execution(self):
        self.install()
        marker = self.root / "must-not-exist"
        self.path.write_text("from pathlib import Path\nPath(" + repr(str(marker)) + ").touch()\n")
        with self.assertRaisesRegex(RuntimeError, "source_identity"):
            importlib.import_module(self.path.stem)
        self.assertFalse(marker.exists())

    def test_preloaded_module_refused_not_relabelled(self):
        sys.modules[self.path.stem] = type(sys)(self.path.stem)
        with self.assertRaisesRegex(RuntimeError, "module_already_loaded"):
            self.install()

    def test_shadow_search_path_never_executes(self):
        shadow = self.root / "shadow"
        shadow.mkdir()
        marker = self.root / "shadow-executed"
        (shadow / self.path.name).write_text("from pathlib import Path\nPath(" + repr(str(marker)) + ").touch()\n")
        sys.path.insert(0, str(shadow))
        self.addCleanup(sys.path.remove, str(shadow))
        self.install()
        self.assertEqual(importlib.import_module(self.path.stem).answer, 42)
        self.assertFalse(marker.exists())

    def test_unpinned_owner_entry_never_executes(self):
        with self.assertRaisesRegex(RuntimeError, 'entry_not_pinned'):
            guard.execute_entry(self.root, self.path, {}, [])

    def test_mutated_owner_entry_never_executes(self):
        owners={'entrypoints':{str(self.path):self.pin}}
        self.path.write_text('raise AssertionError("executed")\n')
        with self.assertRaisesRegex(RuntimeError, 'source_identity'):
            guard.execute_entry(self.root, self.path, owners, [])

    def test_owner_import_origin_ignores_shadow(self):
        folder=self.root/'api';folder.mkdir()
        app=folder/'main.py';app.write_text('answer=19\n')
        owners={'main':{'path':str(app),'sha256':hashlib.sha256(app.read_bytes()).hexdigest()}}
        finder=guard.install(self.root,{self.path.name:self.pin}, owners)
        self.addCleanup(sys.meta_path.remove,finder)
        self.addCleanup(sys.modules.pop,'main',None)
        self.assertEqual(importlib.import_module('main').answer,19)


if __name__ == "__main__":
    unittest.main(verbosity=2)
