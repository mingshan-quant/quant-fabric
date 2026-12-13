"""The roadmap is the one place for roles, standing rules and the work order.

Every agent's entry (AGENTS.md) must send it there with the same pick rule, so the
two cannot drift apart again (Codex finding 4869638509 on #1146).
"""
import re
import unittest
from pathlib import Path

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
PICK = "预期影响最大"


class RoadmapEntryTest(unittest.TestCase):
    def setUp(self):
        self.agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.roadmap = (ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")

    def test_entry_points_every_wake_to_the_roadmap(self):
        self.assertIn("(docs/ROADMAP.md)", self.agents)

    def test_entry_and_roadmap_use_the_same_pick_rule(self):
        self.assertIn(PICK, self.agents)
        self.assertIn(PICK, self.roadmap.split("## 一、")[0])
        self.assertNotIn("取第一条", self.agents)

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
