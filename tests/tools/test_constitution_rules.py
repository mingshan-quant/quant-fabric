"""Check the current operator contract and preserve the loss controls through migration."""
import unittest
from pathlib import Path

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
MANUAL = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
LIMITS = MANUAL.split("\n## 硬护栏\n", 1)[1].split("\n## ", 1)[0]


class ConstitutionRulesTest(unittest.TestCase):
    def test_single_active_entry_and_explicit_authority(self):
        self.assertLessEqual(len(MANUAL.encode("utf-8")), 8192)
        self.assertEqual((ROOT / "CLAUDE.md").read_text().splitlines(), ["@AGENTS.md"])
        self.assertNotRegex(MANUAL, r"Duet|Dots|交叉求证|封存|\b(?:G1|O1|G2)\b")
        self.assertIn("明山", MANUAL)
        self.assertIn("2026-12-16 11:51–12:06 JST", MANUAL)
        self.assertIn("实盘开关、资金上限、密钥和资金归明山", LIMITS)

    def test_four_loss_guards_with_drawdown_net_of_transfers(self):
        for guard in ("20% 回撤熔断", "按净出入金调整后的权益算", "新策略最小额", "单写者", "逐仓单向"):
            self.assertIn(guard, LIMITS)

    def test_live_resume_and_open_positions_remain_guarded(self):
        self.assertIn("开关开着", MANUAL)
        self.assertIn("本机 Claude 完整盲审", MANUAL)
        self.assertIn("禁开新仓时继续平仓和止损", LIMITS)
        self.assertIn("AI 不手动下单", LIMITS)
        self.assertIn("未知订单先对账", LIMITS)

    def test_main_owns_integration_and_adoption_during_freeze(self):
        self.assertIn("Hub 与 Mac mini 的唯一部署者", MANUAL)
        self.assertIn("重塑期 Main 是唯一合入者", MANUAL)
        self.assertIn("合入、装载、首次消费、后效四项分别核证", MANUAL)
        self.assertIn("无豁免", MANUAL)

    def test_false_drawdown_lock_clears_itself(self):
        self.assertIn("外部资金流导致误锁，才由程序自动解除", LIMITS)
        self.assertIn("关一次再开一次复位", LIMITS)
        self.assertIn("暂停和熔断跨重启保持", LIMITS)

    def test_automation_requires_separate_system_identities(self):
        for login in ("qf-main[bot]", "qfl-mini-ant-dev[bot]", "qfl-mini-oai-dev[bot]"):
            self.assertIn(login, MANUAL)
        self.assertIn("系统账户权限强制", MANUAL)
        self.assertIn("核实后日常工作无需人手确认", MANUAL)
        self.assertIn("禁止共用长期令牌或回退到个人账号", MANUAL)

    def test_first_sample_not_reviewed_per_package(self):
        self.assertIn("只认注册公钥验签通过的签名制品", LIMITS)
        self.assertIn("已审执行逻辑", MANUAL)
        self.assertIn("常规包不逐包复审", MANUAL)
        self.assertIn("新增执行逻辑、资格规则、风险参数须在采用前完成盲审", MANUAL)
        self.assertIn("真实信号", MANUAL)
        self.assertIn("全部候选合计不超现有上限", LIMITS)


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
    sop = (ROOT / "docs/operations/SOP.md").read_text()
    assert "现役操作规则正本" not in sop
    assert "以宪法为准" in sop
