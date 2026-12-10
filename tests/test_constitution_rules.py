"""Rule-level checks on charter/. The old wording must fail; the current wording must pass."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "charter" / "README.md").read_text(encoding="utf-8")
CONST = (ROOT / "charter" / "CONSTITUTION.md").read_text(encoding="utf-8")


class ConstitutionRulesTest(unittest.TestCase):
    def test_write_rule_does_not_claim_the_whole_folder_for_the_owner(self):
        self.assertNotIn("谁能写：只有明山", README)
        self.assertIn("宪法 §七", README)

    def test_first_sample_needs_a_real_signal_and_the_live_switch(self):
        line = next(l for l in CONST.splitlines() if l.startswith("5. **首样不必等留出**"))
        self.assertIn("有真实信号", line)
        self.assertIn("明山实盘开关开启", line)


if __name__ == "__main__":
    unittest.main()
