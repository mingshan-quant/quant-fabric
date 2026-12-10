import tempfile
import unittest
from pathlib import Path

from tools import money_path_ci as ci

JUNIT = """<testsuites><testsuite>
<testcase classname="tests.test_a.A" name="test_ok"/>
<testcase classname="tests.test_a.A" name="test_old"><failure/></testcase>
<testcase classname="tests.test_b.B" name="test_new"><error/></testcase>
</testsuite></testsuites>"""


class MoneyPathCiTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_failures_are_read_from_junit(self):
        (self.dir / "j.xml").write_text(JUNIT)
        self.assertEqual(ci.failed_ids(self.dir / "j.xml"),
                         {"tests.test_a.A::test_old", "tests.test_b.B::test_new"})

    def test_known_list_ignores_owner_and_comments(self):
        (self.dir / "k.txt").write_text("# header\ntests.test_a.A::test_old\tMac mini Codex\n\n")
        self.assertEqual(ci.known_ids(self.dir / "k.txt"), {"tests.test_a.A::test_old"})

    def test_only_modules_importing_the_money_path_are_selected(self):
        tests = self.dir / "tests"
        tests.mkdir()
        (tests / "test_x.py").write_text("import executor.position_policy\n")
        (tests / "test_y.py").write_text("def f():\n    from runtime.hub import x\n")
        (tests / "test_z.py").write_text("import json  # executor\n")
        self.assertEqual(ci.money_path_tests(self.dir), ["tests/test_x.py", "tests/test_y.py"])


if __name__ == "__main__":
    unittest.main()
