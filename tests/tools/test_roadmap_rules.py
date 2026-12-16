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
        manual = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        migration = manual.split("### 布局迁移", 1)[1].split("## ⑤", 1)[0]
        for rule in ("先迁消费者，实测后再退役旧入口", "每次只迁一个目录",
                     "干净检出跑全测和钱路矩阵", "布局与行为分开上线",
                     "旁路安装", "同一输入核对决策摘要，一致才切换",
                     "保留上一可运行版", "不得延误故障恢复和续供"):
            self.assertIn(rule, migration)

    def test_drill_acceptance_keeps_identity_unknown_and_receipts(self):
        self.assertIn("保留原身份、未知状态与回执，且只产生一份终态", TEXT)


if __name__ == "__main__":
    unittest.main()
