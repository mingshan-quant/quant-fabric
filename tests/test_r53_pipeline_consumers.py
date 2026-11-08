"""Actual current PIPELINE consumers; only synthetic observations in a temp board.

No Hub, keys, server, producer or service is invoked. This checks parser/render
compatibility, not field adoption, registration, research or economic acceptance.
"""
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = Path(os.environ.get("QF_PIPELINE_CONSUMERS_PATH", ROOT / "PIPELINE.md"))
DASHBOARD = ROOT / "core/dashboard"


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


view = module("e4_view_contract", DASHBOARD / "view_contract.py")
with patch.dict(sys.modules, {"view_contract": view}):
    board = module("e4_board", DASHBOARD / "board.py")
status = module("e4_status", ROOT / "producer/status_v1.py")
SCHEMA = json.loads((ROOT / "producer/status_v1.schema.json").read_bytes())


class CurrentPipelineConsumers(unittest.TestCase):
    def test_four_production_phases_preserve_existing_machine_keys(self):
        visible=PIPELINE.read_text().split('<!--',1)[0]
        rows=[line for line in visible.splitlines()if re.match(r'[1-4]\. ',line)]
        self.assertEqual([line.split('：',1)[0]for line in rows],
            ['1. 假说与数据','2. 实验与评价','3. 发布/Hub执行对账','4. 反馈再决策'])
        expected=[{'candidate_generation'},{'cost_verdict'},
            {'package_signing','hub_intake','strategy_simulation','reconciliation_feedback'},
            {'reconciliation_feedback','candidate_generation'}]
        self.assertEqual([set(re.findall(r'`([a-z_]+)`',line))for line in rows],expected)
        self.assertIn('[管理职责](ROLES_SCOREBOARD.md)',visible)

    def test_all_consumers_keep_thirteen_machine_ids_and_current_mini_hub_owners(self):
        text = PIPELINE.read_text()
        self.assertIn("## 命名对照", text)
        self.assertIn("|研究工蜂一号|", text)
        registry = status.parse_pipeline(PIPELINE)
        definition = view.pipeline_definition(PIPELINE)
        self.assertEqual(len(registry["stations"]), 13)
        self.assertEqual(definition["machines"], registry["stations"])
        self.assertEqual(len(definition["views"]), 12)
        self.assertEqual([sum(v["line"] == line for v in definition["views"]) for line in ("生产", "管理")], [7, 5])
        owners = {r["station_id"]: r["owner"] for r in definition["machines"]}
        self.assertIn("Mini", owners["candidate_generation"])
        self.assertIn("Hub", owners["hub_intake"])
        self.assertIn("Mini", owners["reconciliation_feedback"])
        self.assertIn("Hub", owners["reconciliation_feedback"])
        self.assertNotIn("research-01", owners)  # naming metadata is never an extra machine station.
        with patch.object(board, "PIPE", str(PIPELINE)):
            self.assertEqual(board.stations(), definition["views"])
        self.assertEqual(definition["sha256"], hashlib.sha256(PIPELINE.read_bytes()).hexdigest())

    def test_status_projection_uses_same_definition_and_preserves_station_schema(self):
        value = status.project_status([], generated_at="2026-10-29T00:00:00Z", pipeline_path=PIPELINE)
        self.assertEqual(len(value["stations"]), 13)
        self.assertEqual(value["floor"]["passed"], 0)
        self.assertTrue(all(s["color"] != "green" for s in value["stations"]))
        self.assertTrue(all(s["last_evidence_at"] is None and s["activity"] == "unknown" for s in value["stations"]))
        self.assertEqual(value["pipeline"]["sha256"], hashlib.sha256(PIPELINE.read_bytes()).hexdigest())
        station_schema = SCHEMA["$defs"]["station"]
        for row in value["stations"]:
            self.assertTrue(set(station_schema["required"]) <= set(row))
            self.assertTrue(set(row) <= set(station_schema["properties"]))
        self.assertEqual(set(value),{'schema_version','generated_at','source_list','stations','dispatch','floor','pipeline'})
        from jsonschema import Draft202012Validator
        validator=Draft202012Validator(SCHEMA);validator.validate(value)
        value['resources']={}
        self.assertTrue(list(validator.iter_errors(value)))

    def test_board_build_and_html_parse_naming_table_without_business_observations(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("dashboard", "items", "records", "inbox", "state", "handoff", "producer"):
                (root / name).mkdir()
            (root / "dashboard/PIPELINE.md").write_bytes(PIPELINE.read_bytes())
            fake = SimpleNamespace(cpu_percent=lambda **_: 10,
                virtual_memory=lambda: SimpleNamespace(available=8, total=10),
                disk_usage=lambda _: SimpleNamespace(free=100 * 1024**3))
            patchers = [patch.object(board, key, str(root / relative)) for key, relative in (
                ("ROOT", ""), ("DASH", "dashboard"), ("STATUS", "dashboard/status.json"),
                ("PAGE", "dashboard/index.html"), ("PIPE", "dashboard/PIPELINE.md"),
                ("STATE", "dashboard/board_state.json"), ("LOCK", "dashboard/board.lock"),
                ("CFG", "dashboard/board_config.json"), ("ITEMS", "items"))]
            patchers.append(patch.dict(sys.modules, {"psutil": fake}))
            for item in patchers: item.start()
            try:
                value = board.build()
            finally:
                for item in reversed(patchers): item.stop()
            self.assertEqual(len(value["stations"]), 13)
            self.assertEqual(len(value["display_stations"]), 12)
            self.assertIsNone(value["pairing"]["registered"])
            self.assertEqual(value["current"]["execution"]["color"], "gray")
            expected = {row["station_id"]: row["owner"] for row in view.pipeline_definition(PIPELINE)["machines"]}
            self.assertEqual({row["station_id"]: row["owner"] for row in value["stations"]}, expected)
            html = (root / "dashboard/index.html").read_text()
            self.assertIn("Mini", html)
            self.assertIn("Hub", html)
            self.assertFalse((root / "dashboard/board.lock").exists())


if __name__ == "__main__":
    raw = PIPELINE.read_bytes()
    print(json.dumps({"pipeline": str(PIPELINE), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                      "consumer_sources": ["core/dashboard/view_contract.py", "core/dashboard/board.py", "producer/status_v1.py"],
                      "business_execution": False, "board_observations": "SYNTHETIC_TEMP_ONLY"}, sort_keys=True), flush=True)
    unittest.main(verbosity=2)
