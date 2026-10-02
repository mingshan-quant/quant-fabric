"""Read-only documentation checks; no project imports, credentials or network."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
DOC_PATHS = ("README.md", "AGENTS.md", "docs/OPERATING_BOUNDARIES.md")


class CurrentHandoffBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = {
            name: (ROOT / name).read_text(encoding="utf-8")
            for name in DOC_PATHS
        }

    def test_local_handoff_links_exist_and_stay_in_repository(self):
        required = {
            "SOP-2.15.md",
            "OPERATING_PROFILE_SOP-2.16.md",
            "R72_RECOVERY_AND_RESEARCH_HANDOFF.md",
            "R72_PRODUCTION_RECEIVING_20261002.md",
            "STATUS_20261002_0324_BJT.md",
            "CLOUD_ENGINEERING.md",
        }
        for name, text in self.docs.items():
            with self.subTest(document=name):
                linked = set()
                for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                    if "://" in target or target.startswith("#"):
                        continue
                    path = (ROOT / name).parent / target.split("#", 1)[0]
                    resolved = path.resolve()
                    self.assertTrue(resolved.is_relative_to(ROOT))
                    self.assertTrue(resolved.is_file(), target)
                    linked.add(resolved.name)
                self.assertTrue(required <= linked, required - linked)

    def test_current_authorization_supersedes_historical_scope_only(self):
        for name, text in self.docs.items():
            with self.subTest(document=name):
                for phrase in (
                    "最新明确任务授权优先于旧基线范围条目",
                    "G1/G2 工程、Cloud / Dots 工程交接",
                    "不是永久规则",
                    "新服务 / 模型调用 / 生产",
                ):
                    self.assertIn(phrase, text)
                self.assertIn("也不自动", text)

    def test_current_sop_and_archival_copy_are_distinguished(self):
        for name, text in self.docs.items():
            with self.subTest(document=name):
                self.assertIn("现行 SOP-2.16", text)
                self.assertIn("SOP-2.15 归档副本", text)
                self.assertIn("2026-10-02T07:59:21.701Z", text)

    def test_persistent_delegation_and_review_phase_order_remain(self):
        for name, text in self.docs.items():
            with self.subTest(document=name):
                self.assertIn("持续委托持续至 Owner 撤销或实质改范围", text)
                self.assertIn("有限单任务 grant 到期自动撤销", text)
                self.assertIn("有限单任务 grant 仍按实际对象", text)
                self.assertIn("自身 receipt / signature / Registry 消费", text)
                self.assertIn("不是本轮启动/审阅的循环前提", text)

    def test_dot_message_acceptance_does_not_prove_cloud_task_creation(self):
        for name, text in self.docs.items():
            with self.subTest(document=name):
                self.assertIn("01a0f1a4-492a-7010-a3dd-900d27fb90f7", text)
                self.assertIn("已识别且消息已接受", text)
                self.assertIn("Cloud 任务尚未证明，不宣称已创建或运行", text)

    def test_archival_baseline_is_not_the_latest_recorded_status(self):
        for name, text in self.docs.items():
            with self.subTest(document=name):
                self.assertIn("03:24 归档基线", text)
                self.assertIn("最新已记录 R72 状态", text)
                self.assertIn("ACK", text)
                self.assertIn("正式签署", text)
                self.assertIn("Source24", text)
                self.assertIn("未证", text)

    def test_governance_grants_do_not_renew_spent65_or_h65(self):
        for name, text in self.docs.items():
            with self.subTest(document=name):
                for phrase in (
                    "实际有效的治理 grant",
                    "资源账目、期限、范围",
                    "`spent65` / H65 不续杯、不退款、不重置",
                    "不复活已耗或过期子票",
                    "Hermes 治理链",
                ):
                    self.assertIn(phrase, text)

    def test_platform_denials_and_write_ownership_remain(self):
        for name, text in self.docs.items():
            with self.subTest(document=name):
                for phrase in (
                    "`02` / `403`",
                    "不走 Cloud 直连绕过拒绝",
                    "R13 关键路径",
                ):
                    self.assertIn(phrase, text)
        self.assertIn("不竞争其写面", self.docs["AGENTS.md"])
        self.assertNotIn("当前 docs worker 写权", self.docs["AGENTS.md"])
        self.assertIn("不执行全仓库测试发现", self.docs["AGENTS.md"])

    def test_freeze_economics_secrets_and_acceptance_gates_remain(self):
        for name in ("AGENTS.md", "docs/OPERATING_BOUNDARIES.md"):
            with self.subTest(document=name):
                text = self.docs[name]
                for phrase in (
                    "冻结研究不事后改输入、成本、条件或评价协议",
                    "[SET]", "[MISSING]", "不自签",
                    "06:00", "06:05", "未用于调优", "浮盈",
                ):
                    self.assertIn(phrase, text)
        boundaries = self.docs["docs/OPERATING_BOUNDARIES.md"]
        self.assertIn("Owner 控制", boundaries)
        self.assertIn("明确规则与限额", boundaries)
        self.assertIn("项目净贡献", boundaries)
        self.assertIn("不重复扣减", boundaries)


if __name__ == "__main__":
    unittest.main()
