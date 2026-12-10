"""Rule-level checks on charter/. The old wording must fail; the current wording must pass."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "charter" / "README.md").read_text(encoding="utf-8")
CONST = (ROOT / "charter" / "CONSTITUTION.md").read_text(encoding="utf-8")


class ConstitutionRulesTest(unittest.TestCase):
    def test_write_rule_does_not_claim_the_whole_folder_for_the_owner(self):
        self.assertNotIn("谁能写：只有明山", README)
        self.assertIn("宪法“修改”一节", README)

    def test_only_the_three_rules_and_four_loss_guards(self):
        rules = CONST.split("## 三条规则")[1].split("## ")[0]
        self.assertEqual(len([l for l in rules.splitlines() if l[:3] in ("1. ", "2. ", "3. ")]), 3)
        for guard in ("20% 回撤熔断", "按扣外部资金流后的权益算", "交易所最小额", "单写者", "逐仓"):
            self.assertIn(guard, rules)

    def test_live_switch_stays_on_once_open(self):
        self.assertIn("开关开着就一直有效", CONST)

if __name__ == "__main__":
    unittest.main()
