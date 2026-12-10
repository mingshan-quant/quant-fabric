"""Checks on docs/ROADMAP.md that encode its binding rules. Old text must fail, new text must pass."""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")


class RoadmapRulesTest(unittest.TestCase):
    def test_pick_rule_is_single(self):
        # the entry rule and the ordering section must not disagree on what to pick next
        self.assertFalse("取第一条" in TEXT and "取影响最大" in TEXT, "two pick rules")

    def test_task_source_is_not_replaced_before_a_drill(self):
        self.assertIn("直到新来源经演练接替", TEXT)

    def test_layout_moves_wait_for_acceptance(self):
        self.assertIn("过审前不搬任何文件", TEXT)
        self.assertIn("导航更少", TEXT)


if __name__ == "__main__":
    unittest.main()
