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
        # #1225 replaced slice-by-slice moves with one reviewed batch rename; what stays is
        # review before moving, money-path diffs under rule 18, and no live-restore dependency.
        self.assertIn("映射、脚本和等价证明审过即可批量搬", TEXT)
        self.assertIn("钱路差额按宪法 18", TEXT)
        self.assertIn("任何阶段不进入实盘恢复或研究续供的关键路径", TEXT)

    def test_drill_acceptance_keeps_identity_unknown_and_receipts(self):
        self.assertIn("保留原身份、未知状态与回执，且只产生一份终态", TEXT)


if __name__ == "__main__":
    unittest.main()
