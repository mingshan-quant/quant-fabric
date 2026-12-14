"""Checks on docs/ROADMAP.md that encode its binding rules. Old text must fail, new text must pass."""
import importlib.util, json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
TEXT = (ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")


class RoadmapRulesTest(unittest.TestCase):
    def test_pick_rule_is_single(self):
        # the entry rule and the ordering section must not disagree on what to pick next
        self.assertFalse("取第一条" in TEXT and "取影响最大" in TEXT, "two pick rules")

    def test_task_source_is_not_replaced_before_a_drill(self):
        self.assertIn("新来源经演练接替", TEXT)
        self.assertIn("只产生一份终态", TEXT)

    def test_layout_work_stays_off_the_live_restore_path(self):
        self.assertIn("任何阶段不进入实盘恢复或研究续供的关键路径", TEXT)


def _load(name, *candidates):
    path = next(ROOT / c for c in candidates if (ROOT / c).is_file())
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LayoutMoveBehaviour(unittest.TestCase):
    """The roadmap now lets reviewed maps move files in bulk (#1220 stage B). What it still protects is
    behaviour: an unreviewed or edited move is not waved through as a rename, and old readers and
    recovery keep the old names. These replace four text checks that the reworded roadmap made stale."""

    def setUp(self):
        self.budget = _load("budget_r1220", "tools/repository_checks/check_repository_budget.py",
                            "tools/check_repository_budget.py")
        self.layout = _load("layout_r1220", "tools/repository_layout.py")
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        (self.repo / "deploy").mkdir()
        (self.repo / "old").mkdir()
        (self.repo / "old" / "a.py").write_text("A = 1\n")
        (self.repo / "old" / "b.py").write_text("B = 2\n")
        self.write_map([{"from": "old/a.py", "to": "new/a.py"}])
        self.base = self.commit("base")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def write_map(self, rules):
        (self.repo / "deploy" / "layout_map.json").write_text(json.dumps({"schema": 1, "rules": rules}))

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def relocated(self, head):
        base_tree = self.budget.git_tree(str(self.repo), self.base)
        head_tree = self.budget.git_tree(str(self.repo), head)
        return self.budget.exact_layout_relocations(str(self.repo), self.base, base_tree, head_tree)

    def move(self, source, target, data=None):
        (self.repo / target).parent.mkdir(parents=True, exist_ok=True)
        self.git("mv", source, target)
        if data is not None:
            (self.repo / target).write_text(data)

    def test_only_a_reviewed_unchanged_move_counts_as_a_relocation(self):
        self.move("old/a.py", "new/a.py")
        self.assertEqual(self.relocated(self.commit("reviewed")), {"new/a.py"})

    def test_a_move_missing_from_the_reviewed_map_is_rejected(self):
        self.move("old/b.py", "new/b.py")
        self.assertEqual(self.relocated(self.commit("unreviewed")), set())

    def test_a_move_that_edits_or_rewrites_its_own_map_is_rejected(self):
        self.move("old/a.py", "new/a.py", "A = 3\n")
        self.assertEqual(self.relocated(self.commit("edited")), set())
        self.git("reset", "-q", "--hard", self.base)
        self.move("old/b.py", "new/b.py")
        self.write_map([{"from": "old/a.py", "to": "new/a.py"}, {"from": "old/b.py", "to": "new/b.py"}])
        self.assertEqual(self.relocated(self.commit("self-approved")), set())

    def test_old_readers_and_recovery_keep_the_old_names(self):
        self.move("old/a.py", "new/a.py")
        head = self.commit("reviewed")
        rules = self.layout.load_map(self.repo / "deploy" / "layout_map.json")
        proof = self.layout.prove(self.repo, rules, self.base, head)
        self.assertTrue(proof["equal"] and proof["complete"], proof)
        out = Path(self.tmp.name) / "view"
        self.layout.view(self.repo, rules, head, out)
        self.assertEqual((out / "old" / "a.py").read_text(), "A = 1\n")
        self.assertFalse((out / "new").exists())
        (self.repo / "new" / "a.py").write_text("A = 3\n")
        proof = self.layout.prove(self.repo, rules, self.base, self.commit("edit after move"))
        self.assertFalse(proof["equal"])
        self.assertEqual(proof["changed"], ["old/a.py"])


    def test_drill_acceptance_keeps_identity_unknown_and_receipts(self):
        self.assertIn("保留原身份、未知状态与回执，且只产生一份终态", TEXT)


if __name__ == "__main__":
    unittest.main()
