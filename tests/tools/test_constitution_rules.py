"""Rule-level checks on the constitution in AGENTS.md. The old wording must fail; the current wording must pass."""
import unittest
from pathlib import Path

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
CONST = (ROOT / "AGENTS.md").read_text(encoding="utf-8").split("\n## 宪法\n", 1)[1]


class ConstitutionRulesTest(unittest.TestCase):
    def test_one_page_of_thirty_numbered_rules(self):
        numbered = [l for l in CONST.splitlines() if l.split(". ")[0].isdigit()]
        self.assertEqual([int(l.split(". ")[0]) for l in numbered], list(range(1, 31)))

    def test_four_loss_guards_with_drawdown_net_of_transfers(self):
        money = CONST.split("## 钱与风险")[1].split("## ")[0]
        for guard in ("20% 回撤熔断", "按净出入金调整后的权益算", "新策略最小额", "单写者", "逐仓"):
            self.assertIn(guard, money)

    def test_live_resumes_after_cross_review_without_asking(self):
        self.assertIn("实盘不要找我开实盘，实盘早已经开了。修好了直接实盘。", CONST)
        self.assertIn("开关开着时", CONST)
        self.assertIn("交叉审 GO 后直接恢复新开仓，不再请示", CONST)
        self.assertIn("开关、资金上限、密钥和资金仍归明山", CONST)

    def test_main_alone_deploys_merges_not_serialised(self):
        self.assertIn("Main 是 Hub 与 Mac mini 的唯一部署者", CONST)
        self.assertNotIn("Main 是唯一合入者", CONST)
        self.assertIn("通过门禁的自动合入", CONST)
        self.assertIn("任一非作者席位", CONST)
        self.assertIn("合入不等于采用", CONST)
        self.assertNotIn("切实盘须明山开关", CONST)

    def test_false_drawdown_lock_clears_itself(self):
        rule = [l for l in CONST.splitlines() if l.startswith("8. ")][0]
        self.assertNotIn("只按授权解除", rule)
        self.assertIn("程序自动解除", rule)
        self.assertIn("关一次再开一次复位", rule)

    def test_seats_run_without_permission_prompts(self):
        rule = [l for l in CONST.splitlines() if l.startswith("13. ")][0]
        self.assertIn("须由系统账户权限强制", rule)
        self.assertIn("强制读回后", rule)
        self.assertIn("既有授权与席位隔离内", rule)
        self.assertIn("不需要人点允许", rule)

    def test_first_sample_not_reviewed_per_package(self):
        rule = [l for l in CONST.splitlines() if l.startswith("15. ")][0]
        self.assertNotIn("制品经另一家族 GO", rule)
        self.assertIn("不再逐包审", rule)
        self.assertIn("已审执行逻辑", rule)
        self.assertIn("新增执行逻辑、资格规则或超出范围的差额仍按第 18 条事前另一家族 GO", rule)
        self.assertNotIn("产包代码已经另一家族 GO，不再逐包审", rule)

if __name__ == "__main__":
    unittest.main()


def test_no_live_doc_cites_missing_agents_chapters():
    # AGENTS.md numbers its chapters ①–⑦ again; a citation must name a chapter that exists.
    import re
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    live = set(re.findall(r"^## ([\u2460-\u246b])", agents, re.M))
    pat = re.compile(r"AGENTS[^\n|]{0,12}([\u2460-\u246b])")
    def missing(line):
        return [m.group(1) for m in pat.finditer(line) if m.group(1) not in live]
    assert "②" in live, "AGENTS.md must keep its numbered chapters"
    assert not missing("读 AGENTS.md，按第②章执行")
    assert missing("见 AGENTS.md ⑫ 一节"), "a citation of a chapter that does not exist must be caught"
    hits = []
    for f in ROOT.rglob("*"):
        if f.suffix not in {".md", ".py"} or not f.is_file():
            continue
        rel = f.relative_to(ROOT).as_posix()
        if rel.startswith(("archive/", "tests/", ".git/")):
            continue
        for n, line in enumerate(f.read_text(errors="ignore").splitlines(), 1):
            if missing(line):
                hits.append(f"{rel}:{n}")
    assert not hits, hits


def test_sop_defers_to_constitution():
    sop = (ROOT / "SOP.md").read_text()
    assert "现役操作规则正本" not in sop
    assert "以宪法为准" in sop
