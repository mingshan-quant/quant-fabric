"""Author fixtures only. No Hub, app imports, DB, application execution or network."""
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch


HERE = Path(__file__).parent
SPEC = importlib.util.spec_from_file_location("author_collector", HERE / "collect_current986.py")
collector = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(collector)

MAIN = '''from pathlib import Path
import sys
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
TERMINAL_TASK_STATUSES = {"completed", "failed"}
STATE_STALE_TASK_STATUSES = {"partial"}
PREENGINE_READER_SHA = "source_fixture_pin"
def helper(value):
    return value
def deco(fn):
    return fn
@deco
def claim_task_atomically(task):
    local = task
    return helper(local), TERMINAL_TASK_STATUSES
def renew_worker_task_lease(task):
    return helper(task), STATE_STALE_TASK_STATUSES
def canonical():
    from deterministic_preengine_snapshot import task_snapshot, node_snapshot
    return task_snapshot(), node_snapshot()
'''
READER = '''def original_helper():
    return "fixture_only"
def task_snapshot():
    return original_helper()
def node_snapshot():
    return original_helper()
'''


class CollectorFixtures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fixture-", dir=HERE)
        self.root = Path(self.tmp.name)
        self.main = self.root / "main.py"
        self.reader = self.root / "scripts" / "deterministic_preengine_snapshot.py"
        self.reader.parent.mkdir()
        self.main.write_text(MAIN, encoding="utf-8")
        self.reader.write_text(READER, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def collect(self, expected=None):
        digest = hashlib.sha256(self.main.read_bytes()).hexdigest() if expected is None else expected
        return collector.collect(str(self.main), digest, str(self.root), time.monotonic() + 10)

    def test_fixed_source_and_reader_packet(self):
        result = self.collect()
        self.assertEqual(result["status"], "SOURCE_PACKET_ONLY_NOT_LOADED_IDENTITY_OR_AUTHORITY")
        self.assertEqual(result["main_source"]["sha256_before"], result["main_source"]["sha256_after"])
        self.assertEqual(result["reader_source"]["path"], str(self.reader))
        self.assertEqual(result["actual_loaded_api_identity"], "UNVERIFIED")
        self.assertIn("UNVERIFIED", result["reader_binding"]["actual_loaded_reader_identity"])
        segment = result["definitions"]["claim_task_atomically"]
        self.assertTrue(segment["source_utf8"].startswith("@deco\ndef claim_task_atomically"))
        index = {r["name"]: r for r in result["dependency_index"]}
        self.assertIn("helper", index)
        self.assertNotIn("local", index)
        self.assertNotIn("task", index)
        self.assertNotIn("source_utf8", json.dumps(index))
        self.assertIn("original_helper", {r["name"] for r in result["reader_helper_identity_index"]})

    def test_pin_mismatch_no_source_export(self):
        result = self.collect("0" * 64)
        self.assertEqual(result["missing"][0]["code"], "MAIN_SOURCE_PIN_MISMATCH")
        self.assertNotIn("definitions", result)
        self.assertNotIn("source_utf8", json.dumps(result))

    def test_dynamic_root_keeps_exact_missing_no_default_substitution(self):
        self.main.write_text(MAIN.replace("Path(__file__).parent", 'Path(os.environ.get("QUANT_FABRIC_ROOT", "/opt/quant-fabric"))'))
        result = self.collect()
        self.assertEqual(result["status"], "SOURCE_PACKET_WITH_EXPLICIT_MISSING")
        binding = result["reader_binding"]
        self.assertEqual(binding["explicit_missing_binding"]["code"], "READER_PATH_DYNAMIC_EXPRESSION")
        self.assertIn("expression_identity", binding["explicit_missing_binding"])
        self.assertNotIn("selected_source_path", binding)
        self.assertNotIn("reader_source", result)
        constants = {r["name"]: r for r in binding["path_or_pin_constant_segments"]}
        self.assertIn("os.environ.get", constants["PROJECT_ROOT"]["source_utf8"])

    def test_duplicate_required_definition_held(self):
        self.main.write_text(MAIN + '\ndef claim_task_atomically(task):\n    return None\n')
        result = self.collect()
        missing = [m for m in result["missing"] if m.get("name") == "claim_task_atomically"]
        self.assertEqual(missing[0]["occurrences"], 2)
        self.assertNotIn("claim_task_atomically", result["definitions"])

    def test_missing_reader_and_physical_path(self):
        self.reader.unlink()
        result = self.collect()
        self.assertEqual(result["status"], "HELD")
        self.assertEqual(result["missing"][-1]["required_path"], str(self.reader))

    def test_leaf_symlink_rejected(self):
        actual = self.root / "actual.py"
        self.reader.rename(actual)
        self.reader.symlink_to(actual)
        result = self.collect()
        self.assertEqual(result["missing"][-1]["code"], "NONPLAIN_PATH_COMPONENT")

    def test_ancestor_symlink_rejected(self):
        actual = self.root / "real_scripts"
        self.reader.parent.rename(actual)
        (self.root / "scripts").symlink_to(actual, target_is_directory=True)
        self.assertEqual(self.collect()["missing"][-1]["code"], "NONPLAIN_PATH_COMPONENT")

    def test_outside_owned_root_rejected_without_read(self):
        self.main.write_text(MAIN.replace('PROJECT_ROOT / "scripts"', 'Path("/outside/fixture")'))
        result = self.collect()
        self.assertEqual(result["reader_binding"]["explicit_missing_binding"]["code"], "READER_PATH_OUTSIDE_SOURCE_TREE")
        self.assertNotIn("reader_source", result)

    def test_append_and_conditional_search_not_selected(self):
        self.main.write_text(MAIN.replace('sys.path.insert(0, str(PROJECT_ROOT / "scripts"))', 'sys.path.append(str(PROJECT_ROOT / "scripts"))'))
        self.assertEqual(self.collect()["missing"][-1]["code"], "READER_SEARCH_PATH_NOT_OWNED_FRONT_INSERTION")
        self.main.write_text(MAIN.replace('sys.path.insert(0, str(PROJECT_ROOT / "scripts"))', 'if enabled:\n    sys.path.insert(0, str(PROJECT_ROOT / "scripts"))'))
        self.assertEqual(self.collect()["missing"][-1]["code"], "READER_SEARCH_PATH_NONUNIQUE_OR_CONDITIONAL")

    def test_utf8_byte_offsets_and_no_same_line_leak(self):
        text = 'label = "\u4e2d"; TERMINAL_TASK_STATUSES = {"done"}; other = "not_requested"\n'
        source = collector.SourceAST(text.encode(), time.monotonic() + 10)
        result = source.segment(source.index["TERMINAL_TASK_STATUSES"][0])
        self.assertEqual(result["source_utf8"], 'TERMINAL_TASK_STATUSES = {"done"}')
        self.assertEqual(result["sha256"], hashlib.sha256(result["source_utf8"].encode()).hexdigest())

    def test_source_bound_and_invalid_utf8(self):
        with patch.object(collector, "SOURCE_BOUND", 8):
            with self.assertRaises(collector.Held) as caught:
                collector.SourceFile(str(self.main), time.monotonic() + 10, maximum=8)
            self.assertEqual(caught.exception.record["code"], "SOURCE_BYTE_BOUND")
        self.main.write_bytes(b"\xff")
        self.assertEqual(self.collect()["missing"][-1]["code"], "SOURCE_PARSE_HELD")

    def test_object_or_hash_changed_held(self):
        opened = collector.SourceFile(str(self.main), time.monotonic() + 10)
        try:
            self.main.write_text(MAIN + "\n")
            with self.assertRaises(collector.Held) as caught:
                opened.verify()
            self.assertEqual(caught.exception.record["code"], "SOURCE_PATH_OR_OBJECT_CHANGED")
        finally:
            opened.close()

    def test_deadline_and_output_not_truncated(self):
        result = collector.collect(str(self.main), "0" * 64, str(self.root), time.monotonic() - 1)
        self.assertEqual(result["missing"][0]["code"], "COMPLETION_DEADLINE")
        packet = {"schema": "fixture", "status": "SOURCE_PACKET_ONLY", "raw": "x" * 800}
        with patch.object(collector, "OUTPUT_BOUND", 500):
            raw = collector.encode(packet)
        projected = json.loads(raw)
        self.assertEqual(projected["missing"][0]["code"], "OUTPUT_BYTE_BOUND")
        self.assertEqual(packet["status"], "HELD")
        self.assertNotIn("raw", projected)

    def test_shadowed_path_and_mutated_import_selection(self):
        self.main.write_text(MAIN.replace("PROJECT_ROOT =", "Path = arbitrary\nPROJECT_ROOT ="))
        self.assertEqual(self.collect()["missing"][-1]["code"], "PATH_CONSTRUCTOR_BINDING_UNPROVEN")
        self.main.write_text(MAIN + "\nsys.modules['deterministic_preengine_snapshot'] = substitute\n")
        self.assertEqual(self.collect()["missing"][-1]["code"], "READER_IMPORT_SELECTION_MUTATED")

    def test_no_application_evaluation(self):
        self.main.write_text(MAIN + '\nraise RuntimeError("must_not_execute")\n')
        self.reader.write_text(READER + '\nraise RuntimeError("must_not_import")\n')
        self.assertEqual(self.collect()["status"], "SOURCE_PACKET_ONLY_NOT_LOADED_IDENTITY_OR_AUTHORITY")
        tree = ast.parse((HERE / "collect_current986.py").read_text())
        calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertFalse(calls & {"eval", "exec", "compile", "__import__"})
        self.assertFalse(any(isinstance(n, (ast.Import, ast.ImportFrom)) and any(a.name in {"subprocess", "sqlite3", "socket", "requests"} for a in n.names) for n in ast.walk(tree)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
