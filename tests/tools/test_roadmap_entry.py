"""The active handbook and the previous roadmap must agree on the reshape handoff."""
import re
import unittest
from pathlib import Path

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
ORDER = ["0", "A", "B", "C", "D", "E", "F", "G", "7"]


class RoadmapEntryTest(unittest.TestCase):
    def setUp(self):
        self.agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.roadmap = (ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")

    def test_every_wake_uses_the_same_completion_record(self):
        receipt = ROOT / "docs" / "RESHAPE_DONE.md"
        startup = self.agents.split("## ②", 1)[0]
        self.assertIn("复工先取 JST", startup)
        self.assertIn("(docs/RESHAPE_DONE.md)", startup)
        self.assertIn("(RESHAPE_DONE.md)", self.roadmap.split("## 一、")[0])
        self.assertTrue(receipt.is_file())
        self.assertIn("# 重塑验收", receipt.read_text(encoding="utf-8"))

    def test_only_the_handbook_orders_work_while_frozen(self):
        entry = self.roadmap.split("## 一、")[0]
        self.assertIn("停止按本表派工", entry)
        self.assertIn("(../AGENTS.md)", entry)
        self.assertNotIn("预期影响最大", self.agents + entry)
        self.assertNotIn("取第一条", self.agents + entry)
        steps = self.agents.split("## ③", 1)[1].split("## ④", 1)[0]
        order, = [line for line in steps.splitlines() if "→" in line]
        self.assertEqual([step.split()[0] for step in order.split("→")], ORDER)
        self.assertTrue(self.agents.startswith("重塑期：除 qf-main 外各席不推分支"))
        self.assertIn("重塑期 Main 是唯一合入者", self.agents)

    def test_no_second_task_list_is_named_authoritative(self):
        self.assertNotIn("唯一任务总表", self.agents)

    def test_every_work_item_names_owner_reviewer_metric_and_status(self):
        rows = [l for l in self.roadmap.splitlines() if re.match(r"^\| \d+ \|", l)]
        self.assertGreaterEqual(len(rows), 10)
        for row in rows:
            cells = [c.strip() for c in row.strip("|").split("|")]
            self.assertEqual(len(cells), 7, row)
            self.assertRegex(cells[2], r"M[1-5]", row)
            self.assertTrue(all(cells[3:7]), row)


if __name__ == "__main__":
    unittest.main()
