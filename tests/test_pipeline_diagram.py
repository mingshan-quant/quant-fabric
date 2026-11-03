"""Freeze R36's compatibility boundary and test graph drift/corruption, offline."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE = Path(os.environ.get("QF_PIPELINE_BASE", ROOT))


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


diagram = module("pipeline_diagram", ROOT / "tools/pipeline_diagram.py")
status = module("pipeline_status", BASE / "producer/status_v1.py")
PRODUCTION = {"candidate_generation", "cost_verdict", "package_signing", "hub_intake",
              "strategy_simulation", "reconciliation_feedback"}
MANAGEMENT = {"intake_feedback", "gpt_claude_review", "engineering_claim", "release_regression",
              "evidence_followup", "knowledge_adoption", "next_improvement"}


class PipelineProjection(unittest.TestCase):
    def test_four_production_phases_use_existing_keys_and_management_is_in_roles(self):
        visible=(ROOT/'PIPELINE.md').read_text().split('<!--',1)[0]
        rows=[line for line in visible.splitlines() if re.match(r'[1-4]\. ',line)]
        self.assertEqual([line.split('：',1)[0] for line in rows],
          ['1. 假说与数据','2. 实验与评价','3. 发布/Hub执行对账','4. 反馈再决策'])
        expected=[{'candidate_generation'},{'cost_verdict'},
          {'package_signing','hub_intake','strategy_simulation','reconciliation_feedback'},
          {'reconciliation_feedback','candidate_generation'}]
        self.assertEqual([set(re.findall(r'`([a-z_]+)`',line)) for line in rows],expected)
        self.assertIn('[管理职责](ROLES_SCOREBOARD.md)',visible)
        self.assertNotIn('## 管理',visible)

    def test_thirteen_original_machine_records_and_five_metadata_columns_survive(self):
        raw, stations, _, _ = diagram.definition(ROOT / "PIPELINE.md")
        self.assertEqual(set(stations), PRODUCTION | MANAGEMENT)
        self.assertLessEqual(len(raw), 3000)
        registry = status.parse_pipeline(ROOT / "PIPELINE.md", "b" * 40)
        self.assertEqual([row["station_id"] for row in registry["stations"]], ["candidate_generation", "cost_verdict",
            "package_signing", "hub_intake", "strategy_simulation", "reconciliation_feedback", "intake_feedback",
            "gpt_claude_review", "engineering_claim", "release_regression", "evidence_followup", "knowledge_adoption", "next_improvement"])
        self.assertEqual(registry["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(len(registry["stations"]), 13)
        self.assertEqual(registry["floor_mapping"], {1: ["candidate_generation"], 2: ["hub_intake"],
            3: ["strategy_simulation"], 4: ["reconciliation_feedback"], 5: ["strategy_simulation"]})
        for row in registry["stations"]:
            self.assertTrue(all(row[key] for key in ("owner", "input", "output", "done", "source")))

    def test_exact_chinese_display_mapping_and_three_required_back_edges(self):
        _, _, views, edges = diagram.definition(ROOT / "PIPELINE.md")
        self.assertEqual([view["name"] for view in views], ["数据与假说", "成本回测", "验证裁决", "策略封装",
            "中枢验收", "执行与风控", "对账与反馈", "需求立项", "施工联调", "独立审计", "发布上线", "知识沉淀"])
        self.assertEqual(views[1]["members"], [("cost_verdict", "backtest")])
        self.assertEqual(views[2]["members"], [("cost_verdict", "verdict")])
        self.assertEqual(views[10]["members"], [("release_regression", None), ("evidence_followup", None)])
        self.assertEqual(views[11]["members"], [("knowledge_adoption", None), ("next_improvement", None)])
        self.assertTrue({("p3", "p1", "淘汰"), ("p7", "p1", "反馈"), ("p7", "p6", "独立运行")} <= set(edges))
        self.assertTrue({(f"p{i}", "m1", "首断点") for i in range(1, 8)} <= set(edges))
        self.assertTrue({("m4", f"p{i}", "受影响复验") for i in range(1, 8)} <= set(edges))

    def test_release_impacts_map_actual_machine_ids_and_absence_stays_unknown(self):
        self.assertIsNone(diagram.affected_views(ROOT / "PIPELINE.md", None))
        self.assertEqual(diagram.affected_views(ROOT / "PIPELINE.md", ["cost_verdict", "hub_intake"]), ["p2", "p3", "p5"])
        self.assertEqual(diagram.affected_views(ROOT / "PIPELINE.md", ["release_regression"]), ["m4"])
        for ids in (["p2"], ["unknown"], ["hub_intake", "hub_intake"], "hub_intake"):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                diagram.affected_views(ROOT / "PIPELINE.md", ids)

    def test_required_cross_line_mapping_cannot_be_missing_or_renamed(self):
        for before, after in (("<!-- bridges p*>m1:首断点,m4>p*:受影响复验 -->", ""),
                              ("p*>m1:首断点", "p*>m2:首断点"), ("m4>p*:受影响复验", "m3>p*:受影响复验")):
            with self.subTest(after=after), self.assertRaisesRegex(ValueError, "cross_line"):
                self.mutated(before, after)

    def test_status_remains_strict_original_top_level_and_does_not_invent_business_passes(self):
        value = status.project_status([], generated_at="2026-10-23T02:00:00Z",
            pipeline_path=ROOT / "PIPELINE.md", pipeline_commit="b" * 40)
        self.assertEqual(set(value), {"schema_version", "generated_at", "source_list", "stations", "dispatch", "floor", "pipeline"})
        self.assertEqual(len(value["stations"]), 13)
        self.assertEqual(value["floor"]["passed"], 0)
        self.assertTrue(all(row["last_evidence_at"] is None for row in value["stations"]))
        if importlib.util.find_spec("jsonschema"):
            import jsonschema
            schema = json.loads((BASE / "producer/status_v1.schema.json").read_text())
            validator = jsonschema.Draft202012Validator(schema)
            validator.validate(value)
            value["resources"] = {}
            self.assertTrue(list(validator.iter_errors(value)))

    def test_regeneration_is_deterministic_and_homepage_has_one_machine_graph(self):
        fragment = diagram.render(ROOT / "PIPELINE.md")
        self.assertEqual(fragment, diagram.render(ROOT / "PIPELINE.md"))
        self.assertEqual(fragment.count("flowchart LR"), 1)
        self.assertEqual(fragment.count("  click "), 0)
        self.assertIn("[工位定义](PIPELINE.md)", fragment)
        self.assertNotIn("SHA256", fragment)
        readme = (ROOT / "README.md").read_text()
        self.assertEqual(readme, diagram.replace_block(readme, fragment))
        corrupt = readme.replace("flowchart LR", "flowchart TD")
        self.assertNotEqual(corrupt, diagram.replace_block(corrupt, fragment))

    def mutated(self, before, after):
        source = (ROOT / "PIPELINE.md").read_text()
        self.assertIn(before, source, "negative fixture must mutate the current definition")
        raw = source.replace(before, after)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "PIPELINE.md"
            path.write_text(raw)
            return diagram.definition(path)

    def test_unknown_member_and_graph_node_fail_before_regeneration(self):
        for before, after in (("cost_verdict/backtest", "unknown_id/backtest"), ("p3>p1:淘汰", "p3>p9:淘汰")):
            with self.subTest(after=after), self.assertRaises(ValueError):
                self.mutated(before, after)

    def test_dropped_link_ambiguous_split_and_missing_metadata_fail(self):
        for before, after in (("p1>p2,", ""), ("cost_verdict/verdict", "cost_verdict/backtest"),
                              ("| 去重/恢复 |", "| |")):
            with self.subTest(after=after), self.assertRaises(ValueError):
                self.mutated(before, after)

    def test_missing_or_duplicate_managed_markers_fail(self):
        for text in ("", diagram.START + diagram.END + diagram.END):
            with self.assertRaisesRegex(ValueError, "markers"):
                diagram.replace_block(text, "candidate")

    def test_naming_table_cannot_hide_later_graph_blocks_or_sections(self):
        source=(ROOT / "PIPELINE.md").read_text()
        prefix=source[:source.index("## 命名对照")]
        table="## 命名对照\n\n|展示名|机器键|误写/边界|\n|---|---|---|\n"
        # Use a compact naming table so every actual graph counterexample is
        # inside the unchanged 3000-byte cap, rather than failing on size first.
        for tail,reason in (("<!-- edges p1>p2 -->\n","duplicate_edge_block"),
                ("<!-- bridges p*>m1:首断点,m4>p*:受影响复验 -->\n","duplicate_bridge_block"),
                ("<!-- views 生产 p9:隐藏:candidate_generation -->\n","unexpected_content_after_naming_table"),
                ("## 生产\n","unexpected_content_after_naming_table"),
                ("## 命名对照\n","duplicate_naming_table")):
            with self.subTest(tail=tail), tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/"PIPELINE.md";raw=(prefix+table+tail).encode()
                self.assertLessEqual(len(raw),3000);path.write_bytes(raw)
                with self.assertRaisesRegex(ValueError,reason):
                    diagram.definition(path)

    def test_homepage_render_does_not_require_legacy_station_views_or_edges(self):
        source=(ROOT/"PIPELINE.md").read_text()
        # Retiring the old display metadata must not break the current graph.
        current="\n".join(line for line in source.splitlines()
                          if not line.startswith(("<!-- views ","<!-- edges ","<!-- bridges ")))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"PIPELINE.md";path.write_text(current)
            fragment=diagram.render(path)
            self.assertIn("签名HTTPS上行",fragment)
            self.assertNotIn("7生产/5管理",fragment)
        self.assertLessEqual(len((ROOT/"README.md").read_bytes()),4096)

    def test_machine_transport_and_main_dashed_are_generated_from_source(self):
        raw=(ROOT/"PIPELINE.md").read_text()
        edges=diagram.machine_topology(raw)
        self.assertEqual(len(edges),7)
        self.assertTrue(all(style=="~" for a,style,b,label in edges if a=="main"))
        self.assertEqual([(style,label)for a,style,b,label in edges if a=="hub"and b=="mini"],[(">","GET游标响应")])
        fragment=diagram.render(ROOT/"PIPELINE.md")
        for needle in ("签名HTTPS上行","GET游标响应","持久处置后ACK","hermes[","main -.->", "Hub：独立"):
            self.assertIn(needle,fragment)
        self.assertNotIn("QQ",fragment)
        for before,after in (("main~hub","main>hub"),("mini>hub:签名HTTPS","hub>mini:签名HTTPS"),
                             ("hub>hermes","hub>qq"),("hub>mini:GET游标响应","hub>mini:主动连接")):
            with self.subTest(after=after),self.assertRaises(ValueError):
                diagram.machine_topology(raw.replace(before,after))
        with self.assertRaisesRegex(ValueError,"block"):
            diagram.machine_topology(raw+"\n"+next(l for l in raw.splitlines() if l.startswith("<!-- topology ")))


if __name__ == "__main__":
    unittest.main()
