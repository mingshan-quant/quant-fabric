"""Checks on docs/ROADMAP.md that encode its binding rules. Old text must fail, new text must pass."""
import sys, unittest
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

    def test_layout_moves_wait_for_acceptance(self):
        self.assertIn("过审前不搬任何文件", TEXT)
        # independent audit ruling: one read-back slice at a time, money path last, off the live-restore path
        self.assertIn("每次只迁一个切片", TEXT)
        self.assertIn("钱路最后迁", TEXT)
        self.assertIn("不得进入实盘恢复的关键路径", TEXT)

    def test_drill_acceptance_keeps_identity_unknown_and_receipts(self):
        self.assertIn("保留原身份、未知状态与回执，且只产生一份终态", TEXT)


if __name__ == "__main__":
    unittest.main()
