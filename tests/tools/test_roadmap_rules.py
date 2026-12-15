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

    def test_layout_moves_need_reviewed_equivalence(self):
        # #1220 stage A replaced slice-by-slice review: a reviewed map, script and
        # equivalence proof allow a batch move; money-path deltas keep constitution 18;
        # no stage may sit on the live-restore or research-supply critical path.
        self.assertIn("映射、脚本和等价证明审过即可批量搬", TEXT)
        self.assertIn("逐 mode/type/blob 等价", TEXT)
        self.assertIn("钱路差额按宪法 18", TEXT)
        self.assertIn("任何阶段不进入实盘恢复或研究续供的关键路径", TEXT)

    def test_stage_b_moves_money_path_last(self):
        # docs/DIRECTORY_MAP.md keeps "money path last" for stage B; constitution 18 gates review, not order.
        row = next(line for line in TEXT.splitlines() if line.startswith("| 6 |"))
        stage_b = row[row.index("阶段 B"):]
        stage_b = stage_b[:stage_b.index("；")]
        self.assertIn("钱路最后迁", stage_b)
        self.assertNotRegex(stage_b, r"钱路[^，；。]*(最先|优先|首先|先行)迁")

    def test_drill_acceptance_keeps_identity_unknown_and_receipts(self):
        self.assertIn("保留原身份、未知状态与回执，且只产生一份终态", TEXT)


if __name__ == "__main__":
    unittest.main()
