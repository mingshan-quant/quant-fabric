"""Reachability report on a small committed tree (#1190)."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "AGENTS.md").is_file())
sys.path.insert(0, str(ROOT / "tools/repository_checks"))
import reachability  # noqa: E402

TREE = {
    ".github/workflows/ci.yml": "run: python -m unittest tests/test_only.py\n",
    "deploy/run.sh": "exec python pkg/alive.py\nexec python old/legacy.py\n",
    "deploy/layout_map.json": json.dumps({"schema": 1, "rules": [
        {"from": "old/legacy.py", "to": "pkg/renamed.py"}]}),
    "README.md": "Code lives in pkg/.\n",
    "pkg/__init__.py": "",
    "pkg/alive.py": '"""Mirrors spec_v1.schema.json."""\nfrom pkg import helper\n',
    "schemas/spec_v1.schema.json": "{}\n",
    "pkg/helper.py": "VALUE = 1\n",
    "pkg/renamed.py": "VALUE = 2\n",
    "pkg/only_tested.py": "VALUE = 3\n",
    "pkg/orphan.py": "VALUE = 4\n",
    "pkg/orphan_user.py": "import pkg.orphan\n",
    "pkg/loaded.py": "VALUE = 5\n",
    "tests/test_alive.py": "import pkg.alive\n",
    "tests/test_only.py": "import pkg.only_tested\n",
    "tests/test_loader.py": "from pathlib import Path\nP = Path(__file__).parents[1] / 'pkg' / 'loaded.py'\n",
    "deploy/use_loaded.sh": "cat pkg/loaded.py\n",
    "deploy/paper.json": '{"strategy": "QFPaperStrategy"}\n',
    "pkg/by_class_name.py": "class QFPaperStrategy:\n    pass\n",
}


def build(tree):
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    for name, text in tree.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    run = lambda *a: subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)
    run("init", "-q")
    run("add", "-A")
    run("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "t")
    return tmp


class Reachability(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        for name, text in TREE.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text)
        run = lambda *a: subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)
        run("init", "-q")
        run("add", "-A")
        run("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "t")
        self.result = reachability.report(root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_transitive_dead_code_and_test_only_code(self):
        r = self.result
        # A grep finds pkg.orphan in orphan_user.py; the closure sees both are dead.
        self.assertEqual(r["unreached"], ["pkg/orphan.py", "pkg/orphan_user.py"])
        self.assertEqual(r["test_only"], ["pkg/only_tested.py"])
        self.assertEqual(r["tests_without_active_target"], ["tests/test_only.py"])

    def test_live_roots_follow_imports_renames_and_path_chains(self):
        r = self.result
        self.assertEqual(r["counts"]["none"], 2)
        self.assertNotIn("pkg/helper.py", r["unreached"] + r["test_only"])
        self.assertNotIn("pkg/renamed.py", r["unreached"] + r["test_only"])
        self.assertNotIn("schemas/spec_v1.schema.json", r["unreached"] + r["test_only"])
        self.assertNotIn("tests/test_loader.py", r["tests_without_active_target"])

    def test_config_loading_a_class_by_name_reaches_its_module(self):
        # #1333: the paper config names QFPaperStrategy, never pkg/by_class_name.py.
        self.assertNotIn("pkg/by_class_name.py", self.result["unreached"] + self.result["test_only"])

    def test_bad_commit_is_an_input_error(self):
        code = reachability.main(["--root", self.tmp.name, "--commit", "0" * 40])
        self.assertEqual(code, 2)


class FirstScreen(unittest.TestCase):
    """#1220 stage B: every tracked path gets one row with its digest, class and evidence."""
    EXTRA = {
        "pkg/scan.py": "import os\nNAMES = os.listdir('fixtures')\n",
        "deploy/scan.sh": "python pkg/scan.py\n",
        "data/fixtures/sample.json": "{}\n",
        "third_party/LICENSE": "MIT\n",
        "deploy/assemble.sh": "python pkg/assemble.py\n",
        "pkg/assemble.py": "SOURCE = 'pkg/piece.py'\nexec(open(SOURCE).read())\n",
        "pkg/piece.py": "X = 1\n",
        "tests/test_assemble.py": "import pkg.assemble\n",
        "tools/repository_checks/path_manifest.json": json.dumps({"entries": [
            {"path": "old/", "goal": "G1", "owner": "qf", "status": "keep"},
            {"path": "pkg/", "goal": "G1", "owner": "pkg", "status": "keep"}]}),
    }

    def setUp(self):
        self.tmp = build(TREE | self.EXTRA)
        self.result = reachability.inventory(self.tmp.name)
        self.rows = {r["path"]: r for r in self.result["paths"]}

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_path_has_one_row_and_classes_add_up(self):
        r = self.result
        self.assertEqual(len(r["paths"]), r["files"])
        self.assertEqual(sum(r["classes"].values()), r["files"])
        self.assertEqual(sorted(self.rows), sorted(TREE | self.EXTRA))
        row = self.rows["pkg/helper.py"]
        self.assertEqual(row["sha256"], hashlib.sha256(b"VALUE = 1\n").hexdigest())
        self.assertEqual(row["class"], "reached")
        self.assertEqual(row["entry"]["kind"], "live")
        self.assertEqual(row["reader_sample"], ["pkg/alive.py"])
        self.assertEqual(row["test_sample"], ["tests/test_alive.py"])

    def test_dead_code_is_unreached_but_a_scanned_data_file_is_undecided(self):
        self.assertEqual(self.rows["pkg/orphan.py"]["class"], "unreached")
        data = self.rows["data/fixtures/sample.json"]
        self.assertEqual(data["class"], "undecided")
        self.assertIn("directory_named_in_code:fixtures", data["gaps"])

    def test_gaps_manifest_by_old_name_and_manual_review(self):
        self.assertIn("test_only", self.rows["pkg/only_tested.py"]["gaps"])
        self.assertIn("no_test", self.rows["pkg/scan.py"]["gaps"])
        self.assertIn("test_without_active_target", self.rows["tests/test_only.py"]["gaps"])
        self.assertEqual(self.rows["pkg/renamed.py"]["manifest"]["path"], "old/")
        self.assertIn("no_manifest_entry", self.rows["data/fixtures/sample.json"]["gaps"])
        self.assertEqual(self.rows["third_party/LICENSE"]["manual_review"], ["licence"])
        # a test that names a script by path counts as testing it
        self.assertEqual(self.rows["pkg/loaded.py"]["test_sample"], ["tests/test_loader.py"])
        # a module that loads a source by its exact name passes its tests on to it
        piece = self.rows["pkg/piece.py"]
        self.assertEqual(piece["test_sample"], ["tests/test_assemble.py"])
        self.assertNotIn("no_test", piece["gaps"])


if __name__ == "__main__":
    unittest.main()
